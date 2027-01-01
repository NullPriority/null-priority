//! Create loadable derivative objects and publish their committed arrivals.

use super::{EffectProgress, PendingInstruction, completed, effect_error, pending_effect};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::instruction::{
    TokenCopyBatchSubjects, CopySpecOrigin, InvestigateCount, TokenCleanup, TokenCopyException,
    TokenKeywordDuration,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::recipient::RecipientRef;
use crate::game::artifacts::{CardDefinition, CardId, CardType, Catalog, CounterKind, Keyword};
use crate::game::combat::{
    self, AttackRecipient, AttackedPermanentKind, EnteringAttack, EntryAim,
};
use crate::game::events::{
    self, CounterDirection, EventId, PaidDepartureKind, ResolvedCounterLeg,
};
use crate::game::layers;
use crate::game::scheduler::{self, StackEntry, Step};
use crate::game::state::{CopiedTokenForm, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub(super) mod attacking;
pub(super) mod declared_attack;
mod copy_batch;
pub(crate) mod encore;

/// Resolved CR 707.2 copy plan backed by state invariants accepted by
/// `state::object_forms::valid_synthetic_form`.
enum CopyPlan {
    BattlefieldPermanent {
        source: ObjectRef,
        additional_type: Option<CardType>,
        exception: Option<TokenCopyException>,
    },
    GraveyardCopiedForm(CopiedTokenForm),
}

fn is_permanent_card_type(kind: CardType) -> bool {
    matches!(
        kind,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

fn validate_unique_keywords(keywords: &[Keyword]) -> Result<(), Error> {
    for (idx, keyword) in keywords.iter().enumerate() {
        if keywords[..idx].contains(keyword) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "copy_spec temporary_keywords contains duplicate keyword",
            ));
        }
    }
    Ok(())
}

fn resolve_copy_exception_and_keywords(
    copy_exception: Option<&TokenCopyException>,
    temporary_keywords: &[Keyword],
    keyword_duration: Option<TokenKeywordDuration>,
) -> Result<(Option<TokenCopyException>, Option<Vec<Keyword>>), Error> {
    if let Some(exception) = copy_exception {
        exception.validate()?;
        if !exception
            .add_card_types
            .iter()
            .copied()
            .all(is_permanent_card_type)
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "copy_spec exception add_card_types must be permanent card types",
            ));
        }
    }
    validate_unique_keywords(temporary_keywords)?;
    if temporary_keywords.is_empty() {
        return Ok((
            copy_exception
                .cloned()
                .and_then(TokenCopyException::into_option),
            None,
        ));
    }
    match keyword_duration.unwrap_or_default() {
        TokenKeywordDuration::ZoneObject => {
            let mut merged = copy_exception.cloned().unwrap_or_default();
            for &keyword in temporary_keywords {
                if !merged.add_keywords.contains(&keyword) {
                    merged.add_keywords.push(keyword);
                }
            }
            merged.validate()?;
            Ok((merged.into_option(), None))
        }
        TokenKeywordDuration::UntilEndOfTurn => Ok((
            copy_exception
                .cloned()
                .and_then(TokenCopyException::into_option),
            Some(temporary_keywords.to_vec()),
        )),
    }
}

fn require_token<'a>(catalog: &'a Catalog, definition: &CardId) -> Result<&'a CardDefinition, Error> {
    catalog.token(definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            format!("missing token definition {definition}"),
        )
    })
}

fn require_predefined_ability_token<'a>(
    catalog: &'a Catalog,
    definition: &CardId,
) -> Result<&'a CardDefinition, Error> {
    let token_def = require_token(catalog, definition)?;
    let subtype = match token_def.subtypes.as_slice() {
        [subtype] if !subtype.is_empty() => subtype.as_str(),
        [] => "",
        _ => return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("token definition {definition} is not an exact predefined ability token"),
        )),
    };
    let Some(spec) = crate::game::artifacts::token::predefined_ability_token_by_subtype(subtype)
    else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("token definition {definition} is not an exact predefined ability token"),
        ));
    };
    if catalog.schema_version() < spec.min_version
        || !crate::game::artifacts::token::is_exact_ability_token(token_def)
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!(
                "token definition {definition} is not an admitted schema-v{} predefined ability token",
                spec.min_version
            ),
        ));
    }
    Ok(token_def)
}

pub(super) fn validate_creation_flags(
    catalog: &Catalog,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<(), Error> {
    if cleanup == Some(TokenCleanup::SacrificeCreatedGroupAtEndStep) {
        return Err(super::invalid_state("group cleanup requires its attacking-token trigger"));
    }
    if (tapped || attacking || cleanup.is_some()) && catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "tapped, attacking, or cleanup token creation flags require catalog schema v6 or newer",
        ));
    }
    Ok(())
}

fn token_cleanup_due_turn(state: &State, cleanup: TokenCleanup) -> u64 {
    let current = scheduler::turn(state);
    let base_turn = current.number.max(1);
    let past_step = if cleanup.is_end_of_combat() {
        matches!(
            current.step,
            Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup
        )
    } else {
        matches!(current.step, Step::End | Step::Cleanup)
    };
    if past_step {
        base_turn.saturating_add(1)
    } else {
        base_turn
    }
}

fn schedule_token_cleanups(
    state: &mut State,
    created: &[ObjectRef],
    cleanup: TokenCleanup,
) -> Result<(), Error> {
    let kind = scheduler::delayed_cleanup_for_token(cleanup);
    let due_turn = token_cleanup_due_turn(state, cleanup);
    let mut to_schedule = Vec::with_capacity(created.len());
    for &token in created {
        if let Ok(card) = state.object(token) {
            if card.zone == Zone::Battlefield
                && state.player(card.controller).is_ok_and(|player| player.in_game)
            {
                to_schedule.push((token, card.controller));
            }
        }
    }
    let live: Vec<SeatId> = state
        .players()
        .iter()
        .filter(|player| player.in_game)
        .map(|player| player.id)
        .collect();
    for (token, controller) in to_schedule {
        state.scheduler.end_cleanups.schedule(
            token,
            controller,
            due_turn,
            kind,
            None,
            |seat| live.contains(&seat),
        )?;
    }
    Ok(())
}

pub(super) fn attacking_aim_is_live(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    aim: AttackRecipient,
) -> Result<bool, Error> {
    if aim.defending_player() == actor {
        return Ok(false);
    }
    match aim {
        AttackRecipient::Player(seat) => Ok(state.player(seat).is_ok_and(|player| player.in_game)),
        AttackRecipient::Object(object) => {
            if !state
                .player(object.defending_player)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            let Ok(card) = state.object(object.permanent.object) else {
                return Ok(false);
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(false);
            }
            let required = match object.permanent.kind {
                AttackedPermanentKind::Planeswalker
                    if card.controller == object.defending_player =>
                {
                    CardType::Planeswalker
                }
                AttackedPermanentKind::Battle
                    if card.battle_protector == Some(object.defending_player) =>
                {
                    CardType::Battle
                }
                _ => return Ok(false),
            };
            Ok(
                crate::game::layers::current_characteristics(
                    state,
                    catalog,
                    object.permanent.object,
                )?
                .is_some_and(|facts| facts.has_type(required)),
            )
        }
    }
}

fn resolve_attacking_entry_context(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
) -> Result<(EventId, AttackRecipient), Error> {
    let Some(combat_epoch) = combat::beginning_combat_receipt(state) else {
        return Err(super::invalid_state(
            "attacking token creation requires an active combat",
        ));
    };
    if !matches!(
        scheduler::turn(state).step,
        Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat
    ) {
        return Err(super::invalid_state(
            "attacking token creation requires an active combat step",
        ));
    }
    if matches!(entry.trigger_context, events::TriggerContext::Attack { .. }) {
        if let Some(aim) = events::attack_recipient_for_trigger(state, &entry.trigger_context)
            .map_err(|error| effect_error(entry, error))?
        {
            if attacking_aim_is_live(state, catalog, actor, aim)? {
                return Ok((combat_epoch, aim));
            }
        }
    }
    let defenders = combat::defending_players(state);
    match defenders.as_slice() {
        [defender] => {
            if *defender == actor {
                return Err(super::invalid_state(
                    "attacking token controller must be the attacking player",
                ));
            }
            Ok((combat_epoch, AttackRecipient::Player(*defender)))
        }
        [] => Err(super::invalid_state(
            "attacking token creation has no live defending player",
        )),
        _ => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "attacking token creation in multiplayer without a live attack-trigger aim requires a defending recipient choice",
        )),
    }
}

/// Return the authoritative `PaidDepartureKind::Exile` receipt when `entry`
/// is an activated ability whose `entry.object.source` departed
/// `Zone::Graveyard` to `Zone::Exile` as part of paying its own cost (e.g.
/// Embalm / Eternalize / graveyard-copy abilities with `exile_source: true`).
fn verified_graveyard_exile_departure<'a>(
    state: &'a State,
    entry: &StackEntry,
) -> Option<&'a events::DepartureReceipt> {
    let source = entry.object.source?;
    let paid = entry.paid_cost.as_ref()?;
    if paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source
    {
        return None;
    }
    let payment = paid.departure_for_source()?;
    if payment.object != source {
        return None;
    }
    let receipt = events::paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        PaidDepartureKind::Exile,
    )
    .ok()?;
    let expected_arrival = source.incarnation.checked_add(1)?;
    (receipt.before.object == source
        && receipt.before.origin == Zone::Graveyard
        && receipt.destination == Zone::Exile
        && receipt.arrival.id == source.id
        && receipt.arrival.incarnation == expected_arrival)
        .then_some(receipt)
}

fn is_verified_graveyard_exile_copy_source(
    state: &State,
    entry: &StackEntry,
    form: &CopiedTokenForm,
) -> bool {
    let Some(receipt) = verified_graveyard_exile_departure(state, entry) else {
        return false;
    };
    if form.source != receipt.before.object && form.source != receipt.arrival {
        return false;
    }
    if receipt.before.definition != form.definition {
        return false;
    }
    state.object(receipt.arrival).is_ok_and(|exiled| {
        exiled.zone == Zone::Exile
            && exiled.kind == ObjectKind::Card
            && !exiled.face_down
            && exiled.definition == form.definition
    })
}

fn plan_graveyard_copy(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    form: CopiedTokenForm,
) -> Result<CopyPlan, Error> {
    let in_graveyard = state.object(form.source).is_ok_and(|origin| {
        origin.zone == Zone::Graveyard
            && origin.kind == ObjectKind::Card
            && !origin.face_down
            && origin.definition == form.definition
    });
    let valid_source =
        in_graveyard || is_verified_graveyard_exile_copy_source(state, entry, &form);
    if !valid_source || !matches!(form.additional_type, None | Some(CardType::Artifact)) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "token copy source does not satisfy state::create_copied_token graveyard creature invariants",
        ));
    }
    if let Some(exception) = &form.exception {
        exception.validate()?;
        if !exception
            .add_card_types
            .iter()
            .copied()
            .all(is_permanent_card_type)
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "copy_spec exception add_card_types must be permanent card types",
            ));
        }
    }
    let Some(definition) = catalog.card(&form.definition) else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("missing definition {} for token copy", form.definition),
        ));
    };
    if definition.token || !definition.has_type(CardType::Creature) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "graveyard token copies currently require a non-token creature card definition",
        ));
    }
    Ok(CopyPlan::GraveyardCopiedForm(form))
}

fn resolve_event_object_copy_source(
    state: &State,
    entry: &StackEntry,
) -> Result<ObjectRef, Error> {
    let raw = match entry.trigger_context {
        events::TriggerContext::Entry { permanent } => permanent,
        events::TriggerContext::SubscribedZone { subject, .. } => subject,
        events::TriggerContext::Attack { attacker, .. } => attacker,
        events::TriggerContext::CounterPlaced { subject, .. }
        | events::TriggerContext::CounterRemoved { subject, .. } => subject,
        events::TriggerContext::AttachmentChanged { attachment, .. } => attachment,
        events::TriggerContext::Mutated { permanent, .. }
        | events::TriggerContext::TurnedFaceUp { permanent, .. }
        | events::TriggerContext::ClassLevelChanged { permanent, .. } => permanent,
        events::TriggerContext::Tap { event } => match events::event_at(state, event).map(|row| &row.kind) {
            Some(events::EventKind::TapChanged { before, .. }) => before.reference,
            _ => {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "copy_spec origin=event_object tap trigger has no TapChanged event object",
                ));
            }
        },
        _ => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "copy_spec origin=event_object is not supported for this trigger context",
            ));
        }
    };
    let Ok(card) = state.object(raw) else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_spec origin=event_object requires a live phased-in battlefield permanent (departed LKI copy requires state support)",
        ));
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_spec origin=event_object requires a live phased-in battlefield permanent (departed LKI copy requires state support)",
        ));
    }
    Ok(raw)
}

fn resolve_source_attachment_copy_source(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<ObjectRef, Error> {
    let Some(attachment_source) = entry.object.source else {
        return Err(super::invalid_state(
            "copy_spec origin=source_attachment requires a source object on the stack entry",
        ));
    };
    let Some(host) =
        super::attached_permanent::resolve_attached_permanent(state, catalog, attachment_source, &[], None)?
    else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_spec origin=source_attachment requires a live phased-in battlefield host (detached/departed LKI copy requires state support)",
        ));
    };
    Ok(host)
}

fn plan_token_copy(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    origin: CopySpecOrigin,
    exception: Option<TokenCopyException>,
) -> Result<CopyPlan, Error> {
    let resolved_source = match origin {
        CopySpecOrigin::Source => {
            if entry.object.source.is_none() {
                return Err(super::invalid_state(
                    "copy_spec origin=source requires a source object on the stack entry",
                ));
            }
            if let Some(live) = super::bindings::live_battlefield_source(state, entry) {
                live
            } else if let Some(receipt) = verified_graveyard_exile_departure(state, entry) {
                let exiled = state
                    .object(receipt.arrival)
                    .map_err(|error| effect_error(entry, error))?;
                if exiled.zone != Zone::Exile
                    || exiled.kind != ObjectKind::Card
                    || exiled.face_down
                    || exiled.definition != receipt.before.definition
                {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "copy_spec origin=source departed graveyard card is no longer available in exile",
                    ));
                }
                let form = CopiedTokenForm {
                    definition: exiled.definition.clone(),
                    source: receipt.arrival,
                    additional_type: None,
                    exception,
                };
                return plan_graveyard_copy(state, catalog, entry, form);
            } else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "copy_spec origin=source requires a live phased-in battlefield source (departed LKI copy requires state support)",
                ));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => source,
        CopySpecOrigin::EventObject => resolve_event_object_copy_source(state, entry)?,
        CopySpecOrigin::SourceAttachment => {
            resolve_source_attachment_copy_source(state, catalog, entry)?
        }
    };
    let card = state
        .object(resolved_source)
        .map_err(|error| effect_error(entry, error))?;
    if card.face_down {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copying a face-down object as a token requires a face-down copiable token form",
        ));
    }
    match origin {
        CopySpecOrigin::GraveyardTarget => {
            if card.zone != Zone::Graveyard {
                return Err(super::invalid_state(
                    "graveyard token copy target must be in a graveyard",
                ));
            }
            if card.kind != ObjectKind::Card {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "graveyard token copy requires a card object",
                ));
            }
            let form = CopiedTokenForm {
                definition: card.definition.clone(),
                source: resolved_source,
                additional_type: None,
                exception,
            };
            plan_graveyard_copy(state, catalog, entry, form)
        }
        CopySpecOrigin::Target
        | CopySpecOrigin::Source
        | CopySpecOrigin::EventObject
        | CopySpecOrigin::SourceAttachment => {
            if card.zone != Zone::Battlefield {
                return Err(super::invalid_state(
                    "token copy target must be on the battlefield",
                ));
            }
            if card.phased_out {
                return Err(super::invalid_state(
                    "token copy source must be a phased-in battlefield permanent",
                ));
            }
            if state.synthetic_token_form(resolved_source).is_some() {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "copying a synthetic Army token is not yet supported without cloning SyntheticTokenForm",
                ));
            }
            let Some(definition) = catalog.card(&card.definition) else {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    format!(
                        "missing definition {} for battlefield token copy",
                        card.definition
                    ),
                ));
            };
            if !definition
                .card_types
                .iter()
                .copied()
                .any(is_permanent_card_type)
            {
                return Err(super::invalid_state(
                    "token copy source must be a permanent definition",
                ));
            }
            let additional_type = state
                .copied_token_form(resolved_source)
                .and_then(|form| form.additional_type);
            if !matches!(additional_type, None | Some(CardType::Artifact)) {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "battlefield token copy carries an unsupported additional card type",
                ));
            }
            // Copy exceptions belong to the original token's copiable values.
            // Inherit the stored form, never counters or temporary layer changes.
            let inherited = state.copied_token_form(resolved_source)
                .and_then(|form| form.exception.as_ref());
            let exception = match (inherited, exception) {
                (Some(prior), None) => Some(prior.clone()),
                (None, requested) => requested,
                (Some(_), Some(_)) => return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "composing two token-copy exceptions requires a merged copiable form",
                )),
            };
            Ok(CopyPlan::BattlefieldPermanent {
                source: resolved_source,
                additional_type,
                exception,
            })
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn finalize_created_tokens_with_aims(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    created: Vec<ObjectRef>,
    mark_tapped: bool,
    require_tapped: bool,
    combat_epoch: Option<EventId>,
    aims: &[Option<AttackRecipient>],
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    if created.is_empty() {
        return Ok(Vec::new());
    }
    if combat_epoch.is_some() && aims.len() != created.len() {
        return Err(super::invalid_state(
            "attacking token aim assignment count mismatch",
        ));
    }
    if mark_tapped {
        for &token in &created {
            state
                .mark_arrival_tapped(token)
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    if attack_this_combat {
        let events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
            return Err(super::invalid_state(
                "token attack grant has no actual beginning-combat occurrence",
            ));
        };
        if !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
            || !events::event_at(state, event).is_some_and(|row| {
                matches!(row.kind,
                events::EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                    active, step: Step::BeginningCombat
                }) if active == actor)
            })
        {
            return Err(super::invalid_state(
                "token attack grant belongs to another combat",
            ));
        }
        combat::install_created_attack_grants(state, catalog, event, actor, &created)?;
    }
    let before_publication = events::tail(state);
    // Commit the complete group before any of its entry facts are observed.
    let arrival_events = if catalog.schema_version() >= 5 {
        events::publish_created_token_entries(state, catalog, actor, &created)
            .map_err(|error| effect_error(entry, error))?
    } else {
        events::publish_token_entries(state, catalog, &created)
            .map_err(|error| effect_error(entry, error))?
    };
    if let Some(combat_epoch) = combat_epoch {
        if arrival_events.len() != created.len() {
            return Err(super::invalid_state(
                "attacking token entry publication count mismatch",
            ));
        }
        for ((&arrival, &arrival_event), aim) in created
            .iter()
            .zip(arrival_events.iter())
            .zip(aims.iter().copied())
        {
            if let Some(aim) = aim {
                EnteringAttack {
                    controller: actor,
                    arrival,
                    arrival_event,
                    combat: combat_epoch,
                    aim: EntryAim::Chosen(aim),
                }
                .commit_with_tap_requirement(state, catalog, require_tapped)?;
            }
        }
    }
    if let Some(cleanup) = cleanup {
        if cleanup == TokenCleanup::SacrificeCreatedGroupAtEndStep {
            let companion = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .and_then(|ability| ability.created_group_sacrifice_companion())
                .ok_or_else(|| super::invalid_state("created group has no exact delayed companion"))?;
            let announcement = entry.public_announcement
                .ok_or_else(|| super::invalid_state("created group lacks its parent announcement"))?;
            let mut records = events::events_after(state, before_publication).iter().filter(|row|
                matches!(&row.kind, events::EventKind::TokensCreated { creator, objects, .. }
                    if *creator == actor && objects.as_slice() == created.as_slice()));
            let creation = records.next().filter(|_| records.next().is_none()).map(|row| row.id)
                .ok_or_else(|| super::invalid_state("created group lacks its unique publication"))?;
            let cause = events::emit_caused(state, creation, events::EventKind::Scheduler(
                scheduler::SchedulerEvent::CreatedTokenGroupCleanup { announcement }))
                .map_err(|error| effect_error(entry, error))?;
            super::delayed::schedule_token_cleanup(state, catalog, actor, &created, cleanup, cause,
                Some(events::TriggerSpec { source: entry.object.source, controller: actor,
                    card: entry.object.program.card.clone(), ability: companion }))
                .map_err(|error| effect_error(entry, error))?;
        } else {
            schedule_token_cleanups(state, &created, cleanup)?;
        }
    }
    Ok(created)
}

#[allow(clippy::too_many_arguments)]
fn finalize_created_tokens(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    created: Vec<ObjectRef>,
    mark_tapped: bool,
    attacking_entry: Option<(EventId, AttackRecipient)>,
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    let (combat_epoch, aims) = match attacking_entry {
        Some((epoch, aim)) => (Some(epoch), vec![Some(aim); created.len()]),
        None => (None, Vec::new()),
    };
    finalize_created_tokens_with_aims(
        state,
        catalog,
        entry,
        actor,
        created,
        mark_tapped,
        mark_tapped,
        combat_epoch,
        &aims,
        cleanup,
        attack_this_combat,
    )
}

/// Create a batch of fixed or copied attacking tokens simultaneously with
/// ordinal-aligned combat destinations. `None` aims keep the created token on
/// the battlefield without a combat assignment (CR 506.3). Splits the
/// constructor's `mark_tapped` flag from `require_tapped` so battlefield
/// copies that were already tapped during construction satisfy combat invariants.
#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn create_attacking_tokens_with_aims(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    source: &crate::game::artifacts::instruction::AttackingTokenSource,
    copy_target: Option<ObjectRef>,
    combat_epoch: EventId,
    aims: &[Option<AttackRecipient>],
    tapped: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::artifacts::instruction::AttackingTokenSource;
    validate_creation_flags(catalog, tapped, true,
        cleanup.filter(|kind| *kind != TokenCleanup::SacrificeCreatedGroupAtEndStep))?;
    if aims.is_empty() {
        return Ok(Vec::new());
    }
    let count = aims.len();
    let (created, mark_tapped) = match source {
        AttackingTokenSource::Fixed { token } => {
            require_token(catalog, token)?;
            let mut created = Vec::with_capacity(count);
            for _ in 0..count {
                created.push(
                    state
                        .create_token(token.clone(), actor)
                        .map_err(|error| effect_error(entry, error))?,
                );
            }
            (created, tapped)
        }
        AttackingTokenSource::CopyOf {
            copy_exception, ..
        } => {
            let Some(target) = copy_target else {
                return Err(super::invalid_state(
                    "attacking token copy requires a bound target object",
                ));
            };
            let (resolved_exception, _) =
                resolve_copy_exception_and_keywords(copy_exception.as_ref(), &[], None)?;
            let plan = plan_token_copy(
                state,
                catalog,
                entry,
                target,
                CopySpecOrigin::Target,
                resolved_exception,
            )?;
            let mark_tapped = match &plan {
                CopyPlan::BattlefieldPermanent { .. } => false,
                CopyPlan::GraveyardCopiedForm(_) => tapped,
            };
            let mut created = Vec::with_capacity(count);
            for _ in 0..count {
                let token = match &plan {
                    CopyPlan::BattlefieldPermanent {
                        source: permanent,
                        additional_type,
                        exception,
                    } => state
                        .create_token_copy_of_permanent_with_exception(
                            catalog,
                            actor,
                            actor,
                            *permanent,
                            tapped,
                            *additional_type,
                            exception.clone(),
                        )
                        .map_err(|error| effect_error(entry, error))?,
                    CopyPlan::GraveyardCopiedForm(form) => state
                        .create_copied_token(catalog, actor, actor, form.clone())
                        .map_err(|error| effect_error(entry, error))?,
                };
                created.push(token);
            }
            (created, mark_tapped)
        }
    };
    finalize_created_tokens_with_aims(
        state,
        catalog,
        entry,
        actor,
        created,
        mark_tapped,
        tapped,
        Some(combat_epoch),
        aims,
        cleanup,
        false,
    )
}

pub(super) fn player_total_count(
    state: &State, actor: SeatId, measure: crate::game::artifacts::instruction::TokenPlayerMeasure,
) -> Result<u32, Error> {
    use crate::game::artifacts::instruction::TokenPlayerMeasure;
    let life = state.player(actor)?.life;
    let mut count = 0u32;
    for seat in state.live_seats() {
        let contribution = match measure {
            TokenPlayerMeasure::TotalRadCounters =>
                state.player_counter(seat,&crate::game::state::PlayerCounterName::rad())?,
            TokenPlayerMeasure::OpponentsWithLessLife =>
                u32::from(seat != actor && state.player(seat)?.life < life),
        };
        count = count.checked_add(contribution)
            .ok_or_else(|| super::invalid_state("token quantity overflow"))?;
    }
    Ok(count)
}

pub(super) fn token_base_stat(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expression: &AmountExpr,
) -> Result<i32, Error> {
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain};
    use crate::game::events::{EventKind, TriggerContext};
    // Only the token base characteristic of a self-death trigger may use
    // the counter seal. Ordinary current-state queries retain their contract.
    if let AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } = expression
        && let QueryDomain::SourceCounter { counter } = quantity.domain
        && let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
        && Some(subject) == entry.object.source
        && matches!(events::event_at(state, event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged {
                from: Some(prior), origin: Zone::Battlefield, destination: Zone::Graveyard, ..
            }) if *prior == subject)
    {
        quantity.validate()?;
        if catalog.schema_version() < 6
            || entry.object.kind != scheduler::StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(super::invalid_state("token counter read lost its death trigger"));
        }
        let counters = events::departure(state, subject)
            .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
            .and_then(|receipt| receipt.counters_before())
            .ok_or_else(|| super::invalid_state("token counter read lacks exact departure facts"))?;
        let value = counters.get(events::counter_name(counter)).copied().unwrap_or(0);
        return i32::try_from(value).map_err(|_| super::invalid_state("token base stat exceeds i32"));
    }
    super::amounts::signed_value(state, catalog, entry, expression)
}

/// Read the same permanent after its preceding placement. A departed source
/// contributes the counters captured on its original battlefield incarnation.
pub(super) fn create_by_source_counter_threshold(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId,
    counter: crate::game::artifacts::CounterKind, minimum: u32,
) -> Result<EffectProgress, Error> {
    let source = entry.object.source.ok_or_else(|| super::invalid_state("threshold tokens require an exact source"))?;
    let counters = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield => &card.counters,
        _ => events::departure(state, source).and_then(|receipt| receipt.counters_before())
            .ok_or_else(|| super::invalid_state("threshold tokens lack the source's departure counters"))?,
    };
    let count = if counters.get(counter.name()).copied().unwrap_or(0) >= minimum { 2 } else { 1 };
    super::create_token_for(state, catalog, entry, token, count, None, false, false, None)
}

/// Compute all replacement counts on the same post-destruction state, then
/// publish a single simultaneous arrival cohort with per-creator receipts.
pub(super) fn create_for_controllers(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    token: &CardId, controllers: Vec<SeatId>,
) -> Result<EffectProgress, Error> {
    let definition = require_token(catalog, token)?;
    let mut plans = Vec::new();
    for actor in scheduler::apnap_order(state) {
        let requested = controllers.iter().filter(|&&seat| seat == actor).count();
        if requested == 0 { continue; }
        let requested = u32::try_from(requested).map_err(|_| super::invalid_state("controller count overflow"))?;
        let count = resolve_token_creation_count(
            state, catalog, actor, requested, definition.card_types.clone(), definition.subtypes.clone(),
        )?;
        plans.push((actor, count));
    }
    let mut created = Vec::new();
    for (actor, count) in plans {
        for _ in 0..count {
            created.push(state.create_token(token.clone(), actor)?);
        }
    }
    if created.is_empty() { return Ok(completed(false)); }
    events::publish_distributed_token_entries(state, catalog, &created)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub(super) fn create_entry_x_cohort(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[super::Operation],
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let declared = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
    let count = super::amounts::magnitude(state, catalog, entry, &declared)?;
    create_token_cohort(state, catalog, entry, body, count)
}

pub(super) fn create_token_cohort(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[super::Operation], count: u32,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let mut definitions = Vec::with_capacity(body.len());
    let mut batch = Vec::with_capacity(body.len());
    for (index, operation) in body.iter().enumerate() {
        let super::Operation::CreateTokenAmount { token, .. } = operation else {
            return Err(super::invalid_state("entry-X cohort lost its indexed token definition"));
        };
        let definition = require_token(catalog, token)?;
        definitions.push(token);
        batch.push(events::TokenBatchEntry {
            controller: actor, descriptor: events::TokenDescriptor::Original(index),
            count, card_types: definition.card_types.clone(), subtypes: definition.subtypes.clone(),
        });
    }
    if count == 0 { return Ok(completed(false)); }
    let batch = resolve_token_creation_batch(state, catalog, super::cause(entry).unwrap_or(EventId(1)), batch)?;
    let mut arrivals = Vec::new();
    for group in batch {
        let events::TokenDescriptor::Original(index) = group.descriptor else {
            return Err(super::invalid_state("entry-X cohort received an unmaterialized replacement"));
        };
        let token = definitions.get(index).ok_or_else(||
            super::invalid_state("entry-X cohort replacement lost its descriptor address"))?;
        for _ in 0..group.count {
            arrivals.push(state.create_token((*token).clone(), group.controller)
                .map_err(|error| effect_error(entry, error))?);
        }
    }
    if arrivals.is_empty() { return Ok(completed(false)); }
    events::publish_distributed_token_entries(state, catalog, &arrivals)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub(super) fn create_one_definition_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    groups: &[(SeatId, u32)],
) -> Result<bool, Error> {
    let definition = require_token(catalog, token)?;
    let proposed = groups.iter().filter(|(_, count)| *count != 0).map(|(seat, count)|
        events::TokenBatchEntry {
            controller: *seat, count: *count, descriptor: events::TokenDescriptor::Original(0),
            card_types: definition.card_types.clone(), subtypes: definition.subtypes.clone(),
        }).collect::<Vec<_>>();
    if proposed.is_empty() {
        return Ok(false);
    }
    let cause = super::cause(entry).ok_or_else(|| super::invalid_state("token offer lost its resolving cause"))?;
    let batch = resolve_token_creation_batch(state, catalog, cause, proposed)?;
    let mut arrivals = Vec::new();
    for group in batch {
        if !matches!(group.descriptor, events::TokenDescriptor::Original(0)) {
            return Err(super::invalid_state("token offer replacement changed its definition"));
        }
        for _ in 0..group.count {
            arrivals.push(state.create_token(token.clone(), group.controller)
                .map_err(|error| effect_error(entry, error))?);
        }
    }
    if arrivals.is_empty() {
        return Ok(false);
    }
    events::publish_distributed_token_entries(state, catalog, &arrivals)
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn resolve_token_creation_count(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    count: u32,
    card_types: Vec<CardType>,
    subtypes: Vec<String>,
) -> Result<u32, Error> {
    if catalog.schema_version() < 6 || count == 0 {
        return Ok(count);
    }
    let entries = resolve_token_creation_batch(state, catalog, EventId(1), vec![
        events::TokenBatchEntry {
            controller: actor,
            descriptor: events::TokenDescriptor::Original(0),
            count,
            card_types,
            subtypes,
        },
    ])?;
    entries.into_iter().try_fold(0u32, |total, entry| {
        if entry.descriptor != events::TokenDescriptor::Original(0) {
            return Err(super::invalid_state("unexpected scalar token descriptor"));
        }
        total.checked_add(entry.count)
            .ok_or_else(|| super::invalid_state("token creation quantity overflow"))
    })
}

fn resolve_token_creation_batch(
    state: &State,
    catalog: &Catalog,
    root: EventId,
    entries: Vec<events::TokenBatchEntry>,
) -> Result<Vec<events::TokenBatchEntry>, Error> {
    let read = layers::CharacteristicRead::new(state, catalog);
    let mut rules = Vec::new();
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        let Some(abilities) = layers::active_source_abilities(&read, source_ref)? else {
            continue;
        };
        for ability in abilities.programs {
            if let crate::game::artifacts::AbilityKind::TokenCreationReplacement { rule } =
                &ability.kind
            {
                rules.push(events::TokenReplacementRuleRef {
                    provider: source_ref,
                    provider_controller: permanent.controller,
                    ability: ability.id.clone(),
                    rule: rule.clone(),
                });
            }
        }
    }
    if rules.is_empty() {
        return Ok(entries);
    }
    rules.sort_by(|left, right| {
        (left.provider, &left.ability).cmp(&(right.provider, &right.ability))
    });
    let apnap = crate::game::scheduler::apnap_order(state);
    let outcome = events::apply_token_creation_replacements(
        root,
        true,
        entries,
        &rules,
        &apnap,
        &std::collections::BTreeSet::new(),
        &std::collections::BTreeMap::new(),
    )?;
    match outcome {
        events::TokenBatchOutcome::NeedsCreatureChoice { .. } => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "optional token definition choice requires a PendingInstruction choice API",
        )),
        events::TokenBatchOutcome::Applied { entries, .. } => {
            if entries.iter().any(|entry| matches!(entry.descriptor, events::TokenDescriptor::Replaced(_))) {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "token replacement descriptor materialization requires catalog/synthetic token storage",
                ));
            }
            Ok(entries)
        }
    }
}

/// Resolve the single fixed arrival proposal before offering individual attack
/// destinations. The final registered sacrifice refers to this resulting cohort.
fn resolve_grouped_attack_token_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
) -> Result<u32, Error> {
    let definition = require_token(catalog, token)?;
    let cause = super::cause(entry)
        .filter(|&event| events::event_at(state, event).is_some())
        .ok_or_else(|| super::invalid_state("attacking token batch lacks a committed occurrence"))?;
    let entries = resolve_token_creation_batch(state, catalog, cause, vec![events::TokenBatchEntry {
        controller: entry.object.controller,
        descriptor: events::TokenDescriptor::Original(0),
        count,
        card_types: definition.card_types.clone(),
        subtypes: definition.subtypes.clone(),
    }])?;
    entries.into_iter().try_fold(0u32, |total, group| {
        if group.controller != entry.object.controller || group.descriptor != events::TokenDescriptor::Original(0) {
            return Err(super::invalid_state("attacking token replacement changed the recorded cohort"));
        }
        total.checked_add(group.count).ok_or_else(|| super::invalid_state("attacking token count overflow"))
    })
}

/// Select the controller's current permanent occurrences before creating any token.
/// Read current creature membership separately from the characteristic copy plan.
pub(super) fn create_controlled_token_copies(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subjects: TokenCopyBatchSubjects,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let mut plans = Vec::new();
    let mut proposed = Vec::new();
    let sources = if subjects == TokenCopyBatchSubjects::AnnouncedOpposingCreatures {
        opposing_creature_copy_sources(state, catalog, entry)?
    } else {
        copy_batch::subjects(state, catalog, entry, subjects)?
    };
    let copies = if subjects == TokenCopyBatchSubjects::AnnouncedPermanentMulticopies {
        super::bindings::paid_announced_x(state, catalog, entry)?
    } else {
        1
    };
    if copies == 0 { return Ok(completed(false)); }
    for source in sources {
        let card = state.object(source)?;
        if card.face_state().is_back() || card.kind == ObjectKind::Copy
            || state.continuous_effects.iter().any(|effect| effect.overrides_copiable_values_on(source))
        {
            return Err(Error::new(ErrorCode::UnsupportedCapability,
                "token batch source has a copiable form that requires a persistent copy snapshot"));
        }
        let exception = match subjects {
            TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary =>
                Some(TokenCopyException { remove_legendary: true, ..Default::default() }),
            TokenCopyBatchSubjects::AnnouncedControlledHastyCopies =>
                Some(TokenCopyException { add_keywords: vec![Keyword::Haste], ..Default::default() }),
            _ => None,
        };
        let plan = plan_token_copy(state, catalog, entry, source, CopySpecOrigin::Target, exception)?;
        let Some(copiable) = layers::copy_values_from_object(state, catalog, source)? else {
            return Err(super::invalid_state("token batch lost its selected copy source"));
        };
        proposed.push(events::TokenBatchEntry {
            controller: actor,
            descriptor: events::TokenDescriptor::Original(plans.len()),
            count: copies,
            card_types: copiable.card_types.unwrap_or_default(),
            subtypes: copiable.subtypes.unwrap_or_default(),
        });
        plans.push(plan);
    }
    if proposed.is_empty() {
        return Ok(completed(false));
    }
    let cause = super::cause(entry)
        .filter(|&event| events::event_at(state, event).is_some())
        .ok_or_else(|| super::invalid_state("token batch lacks its resolving occurrence"))?;
    let replaced = resolve_token_creation_batch(state, catalog, cause, proposed)?;
    let mut created = Vec::new();
    for group in replaced {
        let events::TokenDescriptor::Original(index) = group.descriptor else {
            return Err(super::invalid_state("token batch replacement returned a new form"));
        };
        let Some(CopyPlan::BattlefieldPermanent { source, additional_type, exception }) = plans.get(index) else {
            return Err(super::invalid_state("token batch has a mismatched copy plan"));
        };
        for _ in 0..group.count {
            created.push(state.create_token_copy_of_permanent_with_exception(
                catalog, group.controller, group.controller, *source, false,
                *additional_type, exception.clone(),
            ).map_err(|error| effect_error(entry, error))?);
        }
    }
    let cleanup = matches!(subjects,
        TokenCopyBatchSubjects::AnnouncedControlledHastyCopies
        | TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies)
        .then_some(TokenCleanup::ExileAtEndStep);
    if subjects == TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies {
        for &token in &created {
            layers::add_zone_object_keywords(state, catalog, token, vec![Keyword::Haste])?;
        }
    }
    let entered = finalize_created_tokens(
        state, catalog, entry, actor, created, false, None, cleanup, false,
    )?;
    Ok(completed(!entered.is_empty()))
}

/// Bind each copy to the same opponent that supplied the announced target.
fn opposing_creature_copy_sources(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::wire::Target;
    if !entry.targets_checked {
        return Err(super::invalid_state("opposing copy batch target preflight is missing"));
    }
    let group = TokenCopyBatchSubjects::opposing_creature_group();
    let [declared] = super::bindings::effective_target_groups(state, entry)? else {
        return Err(super::invalid_state("opposing copy batch lost its declaration"));
    };
    let targets = super::bindings::bound_target_group(entry, group.id.0)?;
    if declared.group != group.id || declared.controllers.len() != targets.len()
        || !group.validates_controllers(&declared.controllers)
        || declared.controllers.contains(&entry.object.controller)
    {
        return Err(super::invalid_state("opposing copy batch lost its distinct opposing controller roles"));
    }
    let mut sources = Vec::new();
    for (target, &controller) in targets.iter().zip(&declared.controllers) {
        let Target::Object { object } = *target else {
            return Err(super::invalid_state("opposing copy batch requires object targets"));
        };
        if state.object(object).is_ok_and(|card| card.controller == controller)
            && crate::game::actions::target_is_legal(
                state, catalog, super::bindings::target_context(entry), &group.requirement, target,
            )?
        {
            sources.push(object);
        }
    }
    Ok(sources)
}

pub(super) fn create_grouped_role(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16,
) -> Result<bool, Error> {
    match super::bindings::bound_target_group(entry, group)? {
        [] => return Ok(false),
        [crate::game::wire::Target::Object { .. }] => {}
        _ => return Err(super::invalid_state("Role lost its declared optional creature group")),
    }
    let Some(host) = super::bindings::legal_target_object(state, catalog, entry, usize::from(group))? else {
        return Ok(false);
    };
    create_attached_role(state, catalog, entry, token, host)
}

/// CR 303.4 and 111. Stage each Role with its attachment already in place.
/// No empty/illegal Aura is published if the recipient cannot be enchanted.
pub(super) fn create_attached_role(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    definition: &CardId, host: ObjectRef,
) -> Result<bool, Error> {
    let role = require_token(catalog, definition)?;
    if catalog.schema_version() < 6
        || (role.subtypes != ["aura", "role"] && role.subtypes != ["aura"])
        || role.aura_enchant.is_none()
    {
        return Err(super::invalid_artifact("missing exact Role derivative"));
    }
    if !state.object(host).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) {
        return Ok(false);
    }
    let actor = entry.object.controller;
    let count = resolve_token_creation_count(
        state, catalog, actor, 1, role.card_types.clone(), role.subtypes.clone(),
    )?;
    if count == 0 { return Ok(false); }
    let mut draft = state.clone();
    let mut created = Vec::new();
    for _ in 0..count {
        let token = draft.create_token(definition.clone(), actor)?;
        draft.attach_to_object(token, host)?;
        created.push(token);
    }
    {
        let read = layers::CharacteristicRead::new(&draft, catalog);
        for &token in &created {
            let Some(facts) = read.current(token)? else { return Ok(false) };
            if !crate::game::attachments::ongoing_attachment_is_legal_in(&read, &facts)? {
                return Ok(false);
            }
        }
    }
    finalize_created_tokens(&mut draft, catalog, entry, actor, created, false, None, None, false)?;
    *state = draft;
    Ok(true)
}

#[allow(clippy::too_many_arguments)]
fn create_checked(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    create_checked_with_base_pt(
        state,
        catalog,
        entry,
        definition,
        actor,
        count,
        tapped,
        attacking,
        cleanup,
        attack_this_combat,
        None,
    )
}

#[allow(clippy::too_many_arguments)]
fn create_checked_with_base_pt(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
    base_pt: Option<(i32, i32)>,
) -> Result<Vec<ObjectRef>, Error> {
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
    if count == 0 {
        return Ok(Vec::new());
    }
    let (card_types, subtypes) = catalog
        .token(definition)
        .map(|def| (def.card_types.clone(), def.subtypes.clone()))
        .unwrap_or_default();
    let count = resolve_token_creation_count(state, catalog, actor, count, card_types, subtypes)?;
    if count == 0 {
        return Ok(Vec::new());
    }
    let attacking_entry = if attacking {
        Some(resolve_attacking_entry_context(state, catalog, entry, actor)?)
    } else {
        None
    };
    let mut created = Vec::with_capacity(usize::try_from(count).unwrap_or(0));
    for _ in 0..count {
        let token_ref = state
            .create_token(definition.clone(), actor)
            .map_err(|error| effect_error(entry, error))?;
        // Install persistent Layer 7b base P/T before ETB publication, combat, or SBA.
        if let Some((base_power, base_toughness)) = base_pt {
            layers::set_base_pt_persistent(state, catalog, token_ref, base_power, base_toughness)?;
        }
        created.push(token_ref);
    }
    finalize_created_tokens(
        state,
        catalog,
        entry,
        actor,
        created,
        tapped,
        attacking_entry,
        cleanup,
        attack_this_combat,
    )
}

pub(super) fn copy_departed_squad(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32,
) -> Result<Vec<ObjectRef>, Error> {
    let events::TriggerContext::SubscribedZone { event, subject } = entry.trigger_context else {
        return Err(super::invalid_state("squad requires a paid entry occurrence"));
    };
    let controller = entry.object.controller;
    let receipt = events::departure(state, subject)
        .ok_or_else(|| super::invalid_state("squad lacks its original departure"))?;
    let definition = catalog.card(&receipt.before.definition)
        .ok_or_else(|| super::invalid_state("squad lacks its original definition"))?;
    if entry.object.source != Some(subject) || !receipt.facts.ordinary_squad_source
        || !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == event)
        || entry.object.program.card != receipt.before.definition
        || !definition.abilities.iter().any(|ab| ab.costs.as_ref().is_some_and(|cost|
            cost.squad_discard_slot().is_some() && cost.paid_entry_copy.as_ref().is_some_and(|binding|
                Some(binding.instance_id.as_str()) == entry.object.program.ability.as_deref())))
    {
        return Err(super::invalid_state("squad copy lost its exact paid source"));
    }
    let count = resolve_token_creation_count(state, catalog, controller, count,
        definition.card_types.clone(), definition.subtypes.clone())?;
    let mut copies = Vec::new();
    for _ in 0..count {
        copies.push(state.copy_departed_squad_source(catalog, controller, subject, event)
            .map_err(|error| effect_error(entry, error))?);
    }
    finalize_created_tokens(state, catalog, entry, controller, copies, false, None, None, false)
}

pub(super) fn create(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    create_with_flags(
        state,
        catalog,
        entry,
        definition,
        actor,
        count,
        false,
        false,
        None,
        attack_this_combat,
    )
}

#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn create_with_flags(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    create_with_flags_and_base_pt(
        state,
        catalog,
        entry,
        definition,
        actor,
        count,
        tapped,
        attacking,
        cleanup,
        attack_this_combat,
        None,
    )
}

#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn create_with_flags_and_base_pt(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
    attack_this_combat: bool,
    base_pt: Option<(i32, i32)>,
) -> Result<Vec<ObjectRef>, Error> {
    require_token(catalog, definition)?;
    create_checked_with_base_pt(
        state,
        catalog,
        entry,
        definition,
        actor,
        count,
        tapped,
        attacking,
        cleanup,
        attack_this_combat,
        base_pt,
    )
}

/// Living Weapon observes a genuine Germ entry before attaching. Both
/// operations complete inside one instruction before the next SBA boundary.
pub(super) fn create_then_attach(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
) -> Result<(), Error> {
    let created = create(state, catalog, entry, definition, entry.object.controller, 1, false)?;
    let [germ] = created.as_slice() else {
        return Err(super::invalid_state(
            "ordered attachment requires its exact one created token",
        ));
    };
    // A departed Equipment produces no attachment. The Germ was nevertheless
    // created, and normal SBA determines its later fate.
    super::modifiers::attach_source(state, catalog, entry, *germ)?;
    Ok(())
}

/// Create exact predefined ability tokens (Treasure, Gold, Food, Clue, Map,
/// and V6 Shard) for any resolved recipient controller without card-name
/// dispatch.
#[allow(dead_code)]
pub(super) fn create_predefined_ability_tokens(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    recipient: Option<&RecipientRef>,
    count: u32,
) -> Result<Vec<ObjectRef>, Error> {
    create_predefined_ability_tokens_with_flags(
        state, catalog, entry, definition, recipient, count, false, false, None,
    )
}

/// Create exact predefined ability tokens (Treasure, Gold, Food, Clue, Map,
/// and V6 Shard) with entry flags through the shared token-creation pipeline.
#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn create_predefined_ability_tokens_with_flags(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    recipient: Option<&RecipientRef>,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<Vec<ObjectRef>, Error> {
    require_predefined_ability_token(catalog, definition)?;
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
    if count == 0 {
        return Ok(Vec::new());
    }
    let controllers = super::batch::token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(Vec::new());
    }
    let mut created = Vec::new();
    for controller in controllers {
        created.extend(create_checked(
            state, catalog, entry, definition, controller, count, tapped, attacking, cleanup,
            false,
        )?);
    }
    Ok(created)
}

/// Create token copies of an exact battlefield permanent (CR 707.2) through
/// the shared token-creation pipeline with default copy-spec options.
#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn create_token_copy(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    controller: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<Vec<ObjectRef>, Error> {
    create_token_copy_extended(
        state,
        catalog,
        entry,
        source,
        controller,
        count,
        tapped,
        attacking,
        cleanup,
        CopySpecOrigin::Target,
        None,
        &[],
        None,
    )
}

/// Create token copies of an exact battlefield permanent or graveyard creature
/// card (CR 707.2) with explicit `CopySpecOrigin`, CR 707.9
/// `TokenCopyException`, and temporary keyword duration handling.
#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_token_copy_extended(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    controller: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
    origin: CopySpecOrigin,
    copy_exception: Option<&TokenCopyException>,
    temporary_keywords: &[Keyword],
    keyword_duration: Option<TokenKeywordDuration>,
) -> Result<Vec<ObjectRef>, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "token copy creation requires catalog schema v6 or newer",
        ));
    }
    let populate_cleanup = cleanup == Some(TokenCleanup::SacrificeCreatedGroupAtEndStep)
        && count == 1 && !tapped && !attacking && origin == CopySpecOrigin::Target
        && copy_exception.is_none() && temporary_keywords.is_empty() && keyword_duration.is_none()
        && entry.object.kind == scheduler::StackKind::TriggeredAbility
        && matches!(entry.public_announcement.and_then(|id| events::event_at(state, id))
            .map(|row| &row.kind), Some(events::EventKind::Scheduler(
                scheduler::SchedulerEvent::StackAdded { stack, controller: seat, disclosure: Some(disclosure) },
            )) if *stack == entry.id && *seat == controller
                && entry.object.source == Some(disclosure.source)
                && disclosure.program == entry.object.program)
        && matches!(entry.trigger_context, events::TriggerContext::ActualStep { event, turn, .. }
            if turn == state.turn_sequence() && matches!(events::event_at(state, event).map(|row| &row.kind),
                Some(events::EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                    active, step: Step::BeginningCombat,
                })) if *active == controller))
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| ability.is_combat_populate_cleanup()
                && ability.created_group_sacrifice_companion()
                    .and_then(|id| catalog.ability(&id))
                    .is_some_and(|child| child.is_created_group_sacrifice()));
    validate_creation_flags(catalog, tapped, attacking, if populate_cleanup { None } else { cleanup })?;
    let (resolved_exception, eot_keywords) =
        resolve_copy_exception_and_keywords(copy_exception, temporary_keywords, keyword_duration)?;
    let plan = plan_token_copy(state, catalog, entry, source, origin, resolved_exception)?;
    if count == 0 {
        return Ok(Vec::new());
    }
    let (card_types, subtypes) = match &plan {
        CopyPlan::BattlefieldPermanent {
            source: permanent,
            additional_type,
            ..
        } => {
            let (mut types, subs) = layers::current_characteristics(state, catalog, *permanent)?
                .map(|facts| (facts.types, facts.subtypes))
                .unwrap_or_default();
            if let Some(extra) = additional_type
                && !types.contains(extra)
            {
                types.push(*extra);
            }
            (types, subs)
        }
        CopyPlan::GraveyardCopiedForm(form) => {
            let (mut types, subs) = catalog
                .card(&form.definition)
                .map(|def| (def.card_types.clone(), def.subtypes.clone()))
                .unwrap_or_default();
            if let Some(extra) = form.additional_type
                && !types.contains(&extra)
            {
                types.push(extra);
            }
            (types, subs)
        }
    };
    let count = resolve_token_creation_count(
        state,
        catalog,
        controller,
        count,
        card_types,
        subtypes,
    )?;
    if count == 0 {
        return Ok(Vec::new());
    }
    let attacking_entry = if attacking {
        Some(resolve_attacking_entry_context(state, catalog, entry, controller)?)
    } else {
        None
    };
    let mut created = Vec::with_capacity(usize::try_from(count).unwrap_or(0));
    let mark_tapped = match &plan {
        CopyPlan::BattlefieldPermanent { .. } => false,
        CopyPlan::GraveyardCopiedForm(_) => tapped,
    };
    for _ in 0..count {
        let token = match &plan {
            CopyPlan::BattlefieldPermanent {
                source: permanent,
                additional_type,
                exception,
            } => state
                .create_token_copy_of_permanent_with_exception(
                    catalog,
                    controller,
                    controller,
                    *permanent,
                    tapped,
                    *additional_type,
                    exception.clone(),
                )
                .map_err(|error| effect_error(entry, error))?,
            CopyPlan::GraveyardCopiedForm(form) => state
                .create_copied_token(catalog, controller, controller, form.clone())
                .map_err(|error| effect_error(entry, error))?,
        };
        created.push(token);
    }
    let created = finalize_created_tokens(
        state,
        catalog,
        entry,
        controller,
        created,
        mark_tapped,
        attacking_entry,
        cleanup,
        false,
    )?;
    if let Some(keywords) = eot_keywords {
        if !created.is_empty() {
            layers::add_until_end_of_turn_set(
                state,
                catalog,
                &created,
                layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: 0,
                    keywords,
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )?;
        }
    }
    Ok(created)
}

/// Copy only physical cards moved by this exact resolving graveyard instruction.
pub(super) fn copy_committed_graveyard_exiles(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[events::ZoneArrival],
    copies: crate::game::artifacts::instruction::GraveyardExileCopies,
) -> Result<super::EffectProgress, Error> {
    let controller = entry.object.controller;
    let exception = copies.exception();
    let mut created = Vec::new();
    for arrival in arrivals.iter().filter(|arrival| arrival.destination == Zone::Exile) {
        let departure = events::departure(state, arrival.previous).filter(|receipt| {
            receipt.event == arrival.event && receipt.arrival == arrival.object
                && receipt.destination == Zone::Exile && receipt.before.origin == Zone::Graveyard
                && receipt.before.is_physical_card()
                && entry.object.targets.contains(&crate::game::wire::Target::Object { object: arrival.previous })
        }).ok_or_else(|| super::invalid_state("token copy lost its committed graveyard departure"))?;
        let definition = catalog.card(&departure.before.definition)
            .ok_or_else(|| super::invalid_state("exiled copy source is absent from the catalog"))?;
        let mut subtypes = definition.subtypes.clone();
        subtypes.retain(|subtype| layers::is_non_creature_subtype(subtype));
        subtypes.extend(exception.set_creature_subtypes.iter().flatten().cloned());
        let count = resolve_token_creation_count(
            state, catalog, controller, 1, definition.card_types.clone(), subtypes,
        )?;
        let form = CopiedTokenForm {
            definition: definition.id.clone(), source: arrival.object,
            additional_type: None, exception: Some(exception.clone()),
        };
        for _ in 0..count {
            created.push(state.create_copied_token(catalog, controller, controller, form.clone())
                .map_err(|error| effect_error(entry, error))?);
        }
    }
    let created = finalize_created_tokens(
        state, catalog, entry, controller, created, false, None, None, false,
    )?;
    Ok(super::completed(!created.is_empty()))
}

/// Populate chooses from the current controlled creature tokens without targeting.
pub(super) fn populate_candidates(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut candidates = Vec::new();
    for card in state.battlefield().filter(|card|
        !card.phased_out && card.controller == controller && card.kind.is_token())
    {
        let reference = card.reference();
        if layers::current_characteristics(state, catalog, reference)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            candidates.push(reference);
        }
    }
    candidates.sort_unstable();
    Ok(candidates)
}

pub(super) fn copy_populate_choice(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &crate::game::artifacts::Operation,
    chosen: ObjectRef,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::Operation;
    let cleanup = match operation {
        Operation::Populate => None,
        Operation::PopulateWithHasteAndCleanup => Some(TokenCleanup::SacrificeCreatedGroupAtEndStep),
        _ => return Err(super::invalid_state("populate choice lost its exact authored operation")),
    };
    let controller = entry.object.controller;
    if !populate_candidates(state, catalog, controller)?.contains(&chosen) {
        return Err(super::invalid_state("populate requires its current controlled creature token"));
    }
    let created = create_token_copy_extended(
        state, catalog, entry, chosen, controller, 1, false, false, cleanup,
        CopySpecOrigin::Target, None, &[], None,
    )?;
    if cleanup.is_some() {
        for token in &created {
            layers::add_zone_object_keywords(state, catalog, *token, vec![Keyword::Haste])?;
        }
    }
    Ok(completed(!created.is_empty()))
}

pub(super) fn populate(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &crate::game::artifacts::Operation,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let candidates = populate_candidates(state, catalog, actor)?;
    match candidates.as_slice() {
        [] => Ok(completed(false)),
        [chosen] => copy_populate_choice(state, catalog, entry, operation, *chosen),
        _ => Ok(pending_effect(entry, PendingInstruction::PopulateChoice {
            actor, candidates, path: path.clone(),
        })),
    }
}

/// CR 701.35 (Investigate sequentially): investigate N separate times.
///
/// Each repetition executes `create_predefined_ability_tokens` with `count = 1`,
/// so token-creation replacements evaluate once per investigate and each Clue
/// commits as its own distinct `TokensCreated` + `ZoneChanged` event pair.
#[allow(dead_code)]
pub(super) fn investigate_sequential(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    clue_token: &CardId,
    count: &InvestigateCount,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "investigate_sequential requires catalog schema v6 or newer",
        ));
    }
    let controller = entry.object.controller;
    let repetitions = match count {
        InvestigateCount::Amount { expr } => {
            super::amounts::magnitude(state, catalog, entry, expr)?
        }
        InvestigateCount::OpponentsWithLargerHands => {
            let controller_hand = state.objects_in(controller, Zone::Hand).len();
            let raw = state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
                .filter(|player| state.objects_in(player.id, Zone::Hand).len() > controller_hand)
                .count();
            u32::try_from(raw)
                .map_err(|_| Error::new(ErrorCode::InvalidState, "investigate count overflow"))?
        }
        InvestigateCount::GoadedCreaturesThenClear =>
            super::goad::count_goaded_creatures(state, catalog, controller)?,
    };
    let mut created_any = false;
    for _ in 0..repetitions {
        let created =
            create_predefined_ability_tokens(state, catalog, entry, clue_token, None, 1)?;
        crate::game::events::investigations::publish(state, catalog, controller, super::cause(entry))
            .map_err(|error| super::effect_error(entry, error))?;
        if !created.is_empty() {
            created_any = true;
        }
    }
    if matches!(count, InvestigateCount::GoadedCreaturesThenClear) {
        created_any |= super::goad::clear_controlled_creature_goads(state, catalog, entry)?;
    }
    Ok(completed(created_any))
}

/// CR 701.44a (Amass): if the controller controls no Army creature, create a
/// 0/0 black `[subtype]` Army creature token; choose an Army creature they
/// control, add `subtype` persistently if absent, and put `amount` `+1/+1`
/// counters on it.
pub(super) fn amass(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
    subtype: &str,
    path: &crate::game::artifacts::InstructionPath,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "amass requires catalog schema v6 or newer",
        ));
    }
    if subtype.is_empty() || subtype.trim() != subtype {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "amass requires a non-empty trimmed creature subtype",
        ));
    }
    let Some(source) = entry.object.source else {
        return Err(super::invalid_state("amass requires source provenance"));
    };
    let count = super::amounts::magnitude(state, catalog, entry, amount)?;
    let controller = entry.object.controller;
    let armies = amass_options(state, catalog, controller)?;
    if armies.len() > 1 {
        return Ok(super::pending_effect(entry, super::PendingInstruction::AmassArmy {
            actor: controller, candidates: armies, path: path.clone(),
        }));
    }
    let army = match armies.as_slice() {
        [] => {
            let token = state
                .create_synthetic_army_token(
                    catalog,
                    controller,
                    controller,
                    source,
                    subtype.to_string(),
                )
                .map_err(|error| effect_error(entry, error))?;
            let created = finalize_created_tokens(
                state,
                catalog,
                entry,
                controller,
                vec![token],
                false,
                None,
                None,
                false,
            )?;
            let [army] = created.as_slice() else {
                return Err(super::invalid_state(
                    "amass requires its exact one created Army token",
                ));
            };
            *army
        }
        [army] => *army,
        _ => return Err(super::invalid_state("amass lost its unique Army choice")),
    };
    apply_amass_to_army(state, catalog, entry, army, count, subtype)
}

pub(super) fn amass_options(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let permanent_refs: Vec<ObjectRef> = state
        .battlefield()
        .filter(|card| !card.phased_out && card.controller == controller)
        .map(|card| card.reference())
        .collect();
    let mut armies = Vec::new();
    for permanent in permanent_refs {
        if layers::current_characteristics(state, catalog, permanent)?.is_some_and(|facts| {
            facts.has_type(CardType::Creature)
                && (facts.all_creature_types
                    || facts
                        .subtypes
                        .iter()
                        .any(|s| s.eq_ignore_ascii_case("army")))
        }) {
            armies.push(permanent);
        }
    }
    armies.sort();
    Ok(armies)
}

pub(super) fn apply_amass_to_army(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    army: ObjectRef,
    count: u32,
    subtype: &str,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let needs_subtype = layers::current_characteristics(state, catalog, army)?.is_some_and(
        |facts| {
            !facts.all_creature_types
                && !facts
                    .subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case(subtype))
        },
    );
    if count > 0 {
        let prepared = events::prepare_resolved_counters_with_actor(
            state,
            vec![ResolvedCounterLeg {
                object: army,
                counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount: count,
                cause: super::cause(entry),
            }],
            Some(controller),
        )
        .map_err(|error| effect_error(entry, error))?;
        events::commit_counters_with_catalog(state, catalog, prepared)
            .map_err(|error| effect_error(entry, error))?;
    }
    if needs_subtype {
        layers::add_creature_subtype_persistent(state, catalog, army, subtype.to_string())?;
    }
    Ok(completed(true))
}

/// CR 702.116a (Myriad): when the source creature attacks, create a token copy
/// of it tapped and attacking each defending opponent other than the player it
/// is attacking, pinned for exile at end of combat (`TokenCleanup::ExileAtEndOfCombat`).
///
/// Mirrors `TokenCreationFlags::tapped_and_attacking().exile_at_end_of_turn()`
/// (`tapped = true`, `attacking = true`, `cleanup = Some(TokenCleanup::ExileAtEndOfCombat)`).
/// Because `artifacts::token_modes` (`TokenCreationFlags`) and
/// `events::combat_observers` (`other_defending_players`) are currently private
/// modules without parent re-exports, this helper computes the same opponent
/// list from `combat::defending_players(state)`.
///
/// NOTE: Myriad's optional "you may" per-opponent choice requires a
/// `PendingInstruction` seam in `effects.rs`; until wired, this creates a
/// tapped-and-attacking token copy for each other defending opponent.
pub(super) fn execute_choose_myriad_token_destinations(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "myriad requires catalog schema v6 or newer",
        ));
    }
    let Some(source) = entry.object.source else {
        return Err(super::invalid_state("myriad requires source provenance"));
    };
    let Some(combat_epoch) = combat::beginning_combat_receipt(state) else {
        return Err(super::invalid_state(
            "myriad token creation requires an active combat",
        ));
    };
    if !matches!(
        scheduler::turn(state).step,
        Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat
    ) {
        return Err(super::invalid_state(
            "myriad token creation requires an active combat step",
        ));
    }
    let events::TriggerContext::Attack { recipient, .. } = entry.trigger_context else {
        return Err(super::invalid_state(
            "myriad requires an attack trigger context",
        ));
    };
    let actor = entry.object.controller;
    let excluded_defender = recipient.defending_player();
    let other_defenders: Vec<SeatId> = combat::defending_players(state)
        .into_iter()
        .filter(|&seat| seat != actor && seat != excluded_defender)
        .filter(|&seat| state.player(seat).is_ok_and(|player| player.in_game))
        .collect();
    if other_defenders.is_empty() {
        return Ok(completed(false));
    }
    let plan = if let Some(live) = super::bindings::live_battlefield_source(state, entry) {
        plan_token_copy(state, catalog, entry, live, CopySpecOrigin::Source, None)?
    } else {
        let lki = state
            .object_lki(source)
            .map_err(|error| effect_error(entry, error))?;
        if lki.face_down {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "myriad cannot copy a face-down departed source",
            ));
        }
        if lki.synthetic_token_form.is_some() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "myriad cannot copy a synthetic Army token",
            ));
        }
        let Some(arrival) = events::departure(state, source).map(|receipt| receipt.arrival) else {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "myriad copying a departed source without a departure receipt requires State LKI token copy support",
            ));
        };
        let is_admitted_card = state.object(arrival).is_ok_and(|card| {
            matches!(card.zone, Zone::Graveyard | Zone::Exile)
                && card.kind == ObjectKind::Card
                && !card.face_down
                && card.definition == lki.definition
        }) && catalog
            .card(&lki.definition)
            .is_some_and(|def| !def.token && def.has_type(CardType::Creature));
        if !is_admitted_card {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "myriad copying a departed source outside graveyard/exile requires State LKI token copy support",
            ));
        }
        CopyPlan::GraveyardCopiedForm(CopiedTokenForm {
            definition: lki.definition,
            source: arrival,
            additional_type: None,
            exception: None,
        })
    };
    let tapped = true;
    let cleanup = Some(TokenCleanup::ExileAtEndOfCombat);
    let mark_tapped = match &plan {
        CopyPlan::BattlefieldPermanent { .. } => false,
        CopyPlan::GraveyardCopiedForm(_) => tapped,
    };
    let mut created_any = false;
    for defender in other_defenders {
        let token = match &plan {
            CopyPlan::BattlefieldPermanent {
                source: permanent,
                additional_type,
                exception,
            } => state
                .create_token_copy_of_permanent_with_exception(
                    catalog,
                    actor,
                    actor,
                    *permanent,
                    tapped,
                    *additional_type,
                    exception.clone(),
                )
                .map_err(|error| effect_error(entry, error))?,
            CopyPlan::GraveyardCopiedForm(form) => state
                .create_copied_token(catalog, actor, actor, form.clone())
                .map_err(|error| effect_error(entry, error))?,
        };
        let created = finalize_created_tokens(
            state,
            catalog,
            entry,
            actor,
            vec![token],
            mark_tapped,
            Some((combat_epoch, AttackRecipient::Player(defender))),
            cleanup,
            false,
        )?;
        if !created.is_empty() {
            created_any = true;
        }
    }
    Ok(completed(created_any))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        TokenDefinition, fixture_ability, fixture_catalog, fixture_catalog_v6,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{DelayedCleanupKind, ScheduledEndCleanupQueue};
    use crate::game::state::{Fixture, FixturePlayer, GameConfig};

    const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";

    fn dummy_card(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Dummy".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn elemental_token_def(token_id: &str) -> TokenDefinition {
        TokenDefinition {
            id: token_id.into(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Elemental".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["elemental".into()],
            colors: vec![ManaColor::Red],
            power: Some(3),
            toughness: Some(1),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        }
    }

    fn test_state(catalog: &Catalog, step: Step, turn_number: u64) -> State {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "token-cleanup-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        state.scheduler.turn.number = turn_number;
        state.scheduler.turn.step = step;
        state
    }

    #[test]
    fn validate_creation_flags_admits_token_cleanup_on_v6_and_rejects_v3() {
        let v3 = fixture_catalog(vec![dummy_card(SPELL_ID)]).unwrap();
        let v6 = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        for cleanup in [
            TokenCleanup::SacrificeAtEndStep,
            TokenCleanup::ExileAtEndStep,
            TokenCleanup::SacrificeAtEndOfCombat,
            TokenCleanup::ExileAtEndOfCombat,
        ] {
            let err = validate_creation_flags(&v3, false, false, Some(cleanup)).unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
            validate_creation_flags(&v6, false, false, Some(cleanup)).unwrap();
        }
        let err = validate_creation_flags(&v6, false, true, None);
        assert!(err.is_ok());
    }

    #[test]
    fn player_total_tokens_count_rad_and_strictly_lower_opponents_at_resolution() {
        use crate::game::artifacts::instruction::TokenPlayerMeasure::*;
        use crate::game::state::PlayerCounterName;
        let catalog=fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let mut state=test_state(&catalog,Step::PrecombatMain,3);
        let a=SeatId(0);
        let b=SeatId(1);
        assert_eq!(player_total_count(&state,a,OpponentsWithLessLife).unwrap(),0);
        state.player_mut(b).unwrap().life=38;
        assert_eq!(player_total_count(&state,a,OpponentsWithLessLife).unwrap(),1);
        assert_eq!(player_total_count(&state,b,OpponentsWithLessLife).unwrap(),0);
        state.add_player_counters(a,&PlayerCounterName::rad(),2).unwrap();
        state.add_player_counters(b,&PlayerCounterName::rad(),3).unwrap();
        assert_eq!(player_total_count(&state,a,TotalRadCounters).unwrap(),5);
    }

    #[test]
    fn token_cleanup_due_turn_rolls_over_when_already_in_or_past_step() {
        let catalog = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let main = test_state(&catalog, Step::PrecombatMain, 3);
        assert_eq!(
            token_cleanup_due_turn(&main, TokenCleanup::SacrificeAtEndStep),
            3
        );
        assert_eq!(
            token_cleanup_due_turn(&main, TokenCleanup::ExileAtEndOfCombat),
            3
        );

        let post = test_state(&catalog, Step::PostcombatMain, 3);
        assert_eq!(
            token_cleanup_due_turn(&post, TokenCleanup::SacrificeAtEndStep),
            3
        );
        assert_eq!(
            token_cleanup_due_turn(&post, TokenCleanup::ExileAtEndOfCombat),
            4
        );

        let end = test_state(&catalog, Step::End, 3);
        assert_eq!(
            token_cleanup_due_turn(&end, TokenCleanup::SacrificeAtEndStep),
            4
        );
        assert_eq!(
            token_cleanup_due_turn(&end, TokenCleanup::ExileAtEndOfCombat),
            4
        );
    }

    #[test]
    fn artifact_departure_damage_needs_a_single_source_leave_trigger() {
        use crate::game::artifacts::{Operation, TriggerEvent, TargetRequirement, ObjectPredicate};
        use crate::game::events::{Cardinality, Subscription, SourceRoster, SubjectRelation, Timing, ZoneTiming};
        let id = format!("token:{SPELL_ID}:spell:0");
        let mut artifact = elemental_token_def(&id);
        artifact.name = "Departure fixture".into();
        artifact.colors.clear();
        artifact.card_types = vec![CardType::Artifact];
        artifact.subtypes.clear();
        artifact.power = None;
        artifact.toughness = None;
        artifact.abilities = vec![fixture_ability(format!("{id}:departure"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source:SourceRoster::Battlefield, limit:None, intervening:None,
                cardinality:Cardinality::EachMember, timing:Timing::Zone {
                    transition:ZoneTiming::Leave, subject:SubjectRelation::Source,
                    predicate:ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
                    token:None, equipped:None, mana_value_at_most:None,
                }
            }) }, vec![TargetRequirement::AnyTarget], vec![Operation::Damage { target:0,amount:2 }])];
        assert!(artifact.validate_for_pack(6));
        assert!(!artifact.validate_for_pack(5));
        artifact.abilities[0].instructions.push(Operation::Draw { amount:1 });
        assert!(!artifact.validate_for_pack(6));
    }

    #[test]
    fn armor_derivative_requires_exact_color_enchantment_and_umbra_armor() {
        let id = format!("token:{SPELL_ID}:spell:0");
        let mut armor = elemental_token_def(&id);
        armor.name = "Armor".into();
        armor.card_types = vec![CardType::Enchantment];
        armor.subtypes = vec!["aura".into()];
        armor.colors = vec![ManaColor::White];
        armor.power = None;
        armor.toughness = None;
        armor.abilities = vec![fixture_ability(format!("{id}:armor"),AbilityKind::UmbraArmor,vec![],vec![])];
        assert!(armor.validate_for_pack(6));
        assert!(!armor.validate_for_pack(5));
        armor.colors.clear();
        assert!(!armor.validate_for_pack(6));
        armor.colors.push(ManaColor::White);
        armor.abilities.clear();
        assert!(!armor.validate_for_pack(6));
    }

    #[test]
    fn grouped_wicked_role_uses_the_optional_announced_host_independently() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
        use crate::game::artifacts::{Operation, ControllerRelation, ObjectPredicate, TargetRequirement, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use crate::game::wire::Target;

        let host_id = "30000000-0000-0000-0000-000000000002";
        let id = format!("token:{SPELL_ID}:spell:1");
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Sorcery];
        spell.power = None;
        spell.toughness = None;
        let leading = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature, CardType::Enchantment],
                ..Default::default()
            }},
            TargetCount::Range { minimum: 1, maximum: 1 },
        );
        let optional = TargetGroup::new(
            TargetGroupId(1),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, ..Default::default()
            }},
            TargetCount::Range { minimum: 0, maximum: 1 },
        );
        spell.abilities[0].target_groups = vec![leading, optional];
        let create = Operation::CreateAttachedRoleToken { token: id.clone(), target: 1 };
        spell.abilities[0].instructions = vec![Operation::Destroy { target: 0 }, create.clone()];
        let mut role = elemental_token_def(&id);
        role.name = "Wicked".into();
        role.card_types = vec![CardType::Enchantment];
        role.subtypes = vec!["aura".into(), "role".into()];
        role.colors.clear();
        role.power = None;
        role.toughness = None;
        role.abilities = vec![
            fixture_ability(
                format!("{id}:role:modifier"), AbilityKind::Continuous { modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: crate::game::artifacts::attachment::creature_predicate(ControllerRelation::Any, false),
                    },
                    modifier: layers::Modifier { power: 1, toughness: 1, ..Default::default() },
                }}, vec![], vec![],
            ),
            fixture_ability(
                format!("{id}:role:departure"), AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone { transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        token: None, mana_value_at_most: None, equipped: None },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                })}, vec![], vec![Operation::LifeBatch { batch: LifeBatch {
                    amount: AmountExpr::Fixed(1), losers: RecipientRef::Opponents, gain: CompanionGain::None,
                }}],
            ),
        ];
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[1].count = TargetCount::Fixed(1);
        assert!(fixture_catalog_v6_with_tokens(vec![wrong, dummy_card(host_id)], vec![role.clone()]).is_err());
        let mut wrong = spell.clone();
        wrong.abilities[0].instructions.swap(0, 1);
        assert!(fixture_catalog_v6_with_tokens(vec![wrong, dummy_card(host_id)], vec![role.clone()]).is_err());
        let mut optional_spell = spell.clone();
        let optional_ability = &mut optional_spell.abilities[0];
        let mut host = optional_ability.target_groups[1].clone();
        host.id = TargetGroupId(0);
        optional_ability.target_groups = vec![host];
        let optional_create = Operation::CreateAttachedRoleToken { token: id, target: 0 };
        let pay_and_draw = crate::game::artifacts::target_plan::optional_wicked_role_leading_effect(&optional_ability.target_groups).unwrap();
        optional_ability.instructions = vec![pay_and_draw, optional_create.clone()];
        let optional_catalog = fixture_catalog_v6_with_tokens(
            vec![optional_spell, dummy_card(host_id)], vec![role.clone()],
        ).unwrap();
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, dummy_card(host_id)], vec![role]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let insert = |state: &mut State, owner| state.insert_card(
            crate::game::state::FixtureCard {
                definition: host_id.into(), owner, controller: owner,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }, ObjectKind::Card,
        ).unwrap();
        let host = insert(&mut state, SeatId(0));
        let opponent_card = insert(&mut state, SeatId(1));
        let mut entry = graveyard_copy_entry(host, None);
        entry.object.kind = crate::game::scheduler::StackKind::Spell;
        entry.object.targets = vec![Target::Object { object: opponent_card }];
        entry.triggered_target_groups = vec![
            DeclaredTargetGroup { group: TargetGroupId(0), count: 1, controllers: vec![] },
            DeclaredTargetGroup { group: TargetGroupId(1), count: 0, controllers: vec![] },
        ];
        entry.instruction = 1;
        let path = crate::game::artifacts::instruction_path::InstructionPath::flat(1).unwrap();
        let before = state.clone();
        crate::game::effects::execute_instruction(&mut state, &catalog, &entry, &create, &path).unwrap();
        assert_eq!(state, before);

        entry.object.targets.push(Target::Object { object: host });
        entry.triggered_target_groups[1].count = 1;
        let mut transferred = state.clone();
        transferred.change_control(host, SeatId(1)).unwrap();
        let previous = transferred.clone();
        crate::game::effects::execute_instruction(&mut transferred, &catalog, &entry, &create, &path).unwrap();
        assert_eq!(transferred, previous);

        crate::game::effects::execute_instruction(&mut state, &catalog, &entry, &create, &path).unwrap();
        assert_eq!(state.object(host).unwrap().attachments.len(), 1);
        assert!(state.object(opponent_card).unwrap().attachments.is_empty());

        let mut optional_state = test_state(&optional_catalog, Step::PrecombatMain, 2);
        let optional_host = insert(&mut optional_state, SeatId(0));
        entry.object.source = Some(optional_host);
        entry.object.targets.clear();
        entry.triggered_target_groups = vec![
            DeclaredTargetGroup { group: TargetGroupId(0), count: 0, controllers: vec![] },
        ];
        let before = optional_state.clone();
        crate::game::effects::execute_instruction(&mut optional_state, &optional_catalog, &entry, &optional_create, &path).unwrap();
        assert_eq!(optional_state, before);

        entry.object.targets.push(Target::Object { object: optional_host });
        entry.triggered_target_groups[0].count = 1;
        crate::game::effects::execute_instruction(&mut optional_state, &optional_catalog, &entry, &optional_create, &path).unwrap();
        assert_eq!(optional_state.object(optional_host).unwrap().attachments.len(), 1);
    }

    #[test]
    fn cursed_role_uses_the_source_incarnation_after_its_entry_trigger() {
        use crate::game::artifacts::{Operation, ControllerRelation, TriggerEvent};
        use crate::game::artifacts::continuous::{
            AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::state::FixtureCard;

        let trigger = format!("{SPELL_ID}:trigger:front:n2");
        let id = format!("token:{trigger}:0");
        let mut source = dummy_card(SPELL_ID);
        source.power = Some(3);
        source.toughness = Some(3);
        let operation = Operation::CreateRoleOnSource { token: id.clone() };
        source.abilities.push(fixture_ability(
            trigger.clone(), AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            vec![], vec![operation.clone()],
        ));
        let mut role = elemental_token_def(&id);
        role.parent_ability = trigger.clone();
        role.name = "Cursed".into();
        role.card_types = vec![CardType::Enchantment];
        role.subtypes = vec!["aura".into(), "role".into()];
        role.colors.clear();
        role.power = None;
        role.toughness = None;
        role.abilities = vec![fixture_ability(
            format!("{id}:role:modifier"),
            AbilityKind::QualifiedContinuous { modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: crate::game::artifacts::attachment::creature_predicate(
                            ControllerRelation::Any, false),
                    },
                    modifier: layers::Modifier::default(),
                },
                condition: None, quantity: None, exclude_recipient_from_quantity: false,
                recipient_quantity: None, protection: vec![], declaration_rules: vec![],
                form: None,
                form_changes: vec![AttachedFormChange::SetBasePowerToughness {
                    base_power: 1, base_toughness: 1,
                }],
                hexproof_from: vec![], hexproof_from_qualities: vec![],
                granted_abilities: vec![], all_creature_types: false,
                leveler_bands: None, station_symbols: None, control_change: None,
            }},
            vec![], vec![],
        )];
        let mut wrong = source.clone();
        wrong.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        assert!(fixture_catalog_v6_with_tokens(vec![wrong], vec![role.clone()]).is_err());
        let catalog = fixture_catalog_v6_with_tokens(vec![source], vec![role]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let object = state.insert_card(FixtureCard {
            definition: SPELL_ID.into(), owner: SeatId(0), controller: SeatId(0),
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        let mut entry = graveyard_copy_entry(object, None);
        entry.object.kind = crate::game::scheduler::StackKind::TriggeredAbility;
        entry.object.program.ability = Some(trigger);
        let path = crate::game::artifacts::instruction_path::InstructionPath::flat(0).unwrap();

        let mut returned = state.clone();
        let departed = returned.move_object(object, Zone::Hand, Some(SeatId(0))).unwrap();
        let _new_source = returned.move_object(departed, Zone::Battlefield, Some(SeatId(0))).unwrap();
        let before = returned.clone();
        crate::game::effects::execute_instruction(&mut returned, &catalog, &entry, &operation, &path).unwrap();
        assert_eq!(returned, before);

        crate::game::effects::execute_instruction(&mut state, &catalog, &entry, &operation, &path).unwrap();
        assert_eq!(state.object(object).unwrap().attachments.len(), 1);
        let facts = layers::current_characteristics(&state, &catalog, object).unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(1), Some(1)));
    }

    #[test]
    fn role_creation_publishes_an_attached_modifier_and_rejects_a_noncreature() {
        use crate::game::artifacts::{ControllerRelation, Keyword, Operation, TargetRequirement};
        use crate::game::artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use crate::game::state::FixtureCard;
        let host_id = "30000000-0000-0000-0000-000000000002";
        let id = format!("token:{SPELL_ID}:spell:0");
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Instant];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![Operation::CreateAttachedRoleToken {
            token: id.clone(), target: 0,
        }];
        let mut role = elemental_token_def(&id);
        role.name = "Monster".into();
        role.card_types = vec![CardType::Enchantment];
        role.subtypes = vec!["aura".into(), "role".into()];
        role.colors.clear();
        role.power = None;
        role.toughness = None;
        role.abilities = vec![fixture_ability(
            format!("{id}:role:modifier"),
            AbilityKind::Continuous {
                modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: crate::game::artifacts::attachment::creature_predicate(
                            ControllerRelation::Any, false),
                    },
                    modifier: layers::Modifier {
                        power: 1, toughness: 1, keywords: vec![Keyword::Trample],
                        granted_abilities: vec![], remove_keywords: vec![], protection: vec![],
                    },
                },
            }, vec![], vec![],
        )];
        let mut wrong = role.clone();
        wrong.name = "Royal".into();
        assert!(!wrong.validate_for_pack(6));
        let catalog = fixture_catalog_v6_with_tokens(
            vec![spell, dummy_card(host_id)], vec![role],
        ).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "attached-role".into(), seed: 42, first_player: SeatId(0),
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![FixtureCard {
                definition: host_id.into(), owner: SeatId(0), controller: SeatId(0),
                zone: Zone::Battlefield, tapped: false, commander: false,
            }],
        }).unwrap();
        let host = state.battlefield().next().unwrap().reference();
        let entry = graveyard_copy_entry(host, None);
        assert!(create_attached_role(&mut state, &catalog, &entry, &id, host).unwrap());
        let aura = *state.object(host).unwrap().attachments.iter().next().unwrap();
        let facts = layers::current_characteristics(&state, &catalog, host).unwrap().unwrap();
        assert!(facts.has_keyword(Keyword::Trample));
        let before = state.clone();
        assert!(!create_attached_role(&mut state, &catalog, &entry, &id, aura).unwrap());
        assert_eq!(state, before);
    }

    #[test]
    fn triggered_role_creation_publishes_an_attached_modifier_and_rejects_a_noncreature() {
        use crate::game::artifacts::{ControllerRelation, Keyword, Operation, TargetRequirement, TriggerEvent};
        use crate::game::artifacts::instruction_path::InstructionPath;
        use crate::game::scheduler::StackKind;
        use crate::game::wire::Target;
        use crate::game::artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use crate::game::state::FixtureCard;
        let host_id = "30000000-0000-0000-0000-000000000002";
        let trigger = format!("{SPELL_ID}:trigger:front:n1");
        let id = format!("token:{trigger}:0");
        let mut spell = dummy_card(SPELL_ID);
        spell.abilities.push(fixture_ability(
            trigger.clone(),
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            vec![TargetRequirement::Creature],
            vec![Operation::CreateAttachedRoleToken { token: id.clone(), target: 0 }],
        ));
        let mut role = elemental_token_def(&id);
        role.parent_ability = trigger.clone();
        role.name = "Monster".into();
        role.card_types = vec![CardType::Enchantment];
        role.subtypes = vec!["aura".into(), "role".into()];
        role.colors.clear();
        role.power = None;
        role.toughness = None;
        role.abilities = vec![fixture_ability(
            format!("{id}:role:modifier"),
            AbilityKind::Continuous {
                modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: crate::game::artifacts::attachment::creature_predicate(
                            ControllerRelation::Any, false),
                    },
                    modifier: layers::Modifier {
                        power: 1, toughness: 1, keywords: vec![Keyword::Trample],
                        granted_abilities: vec![], remove_keywords: vec![], protection: vec![],
                    },
                },
            }, vec![], vec![],
        )];
        let mut wrong = role.clone();
        wrong.name = "Royal".into();
        assert!(!wrong.validate_for_pack(6));
        let mut invalid_creator = spell.clone();
        invalid_creator.abilities[1].targets = vec![TargetRequirement::Player];
        assert!(fixture_catalog_v6_with_tokens(
            vec![invalid_creator, dummy_card(host_id)], vec![role.clone()],
        ).is_err());
        let catalog = fixture_catalog_v6_with_tokens(
            vec![spell, dummy_card(host_id)], vec![role],
        ).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "attached-role".into(), seed: 42, first_player: SeatId(0),
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: [SPELL_ID, host_id].into_iter().map(|definition| FixtureCard {
                definition: definition.into(), owner: SeatId(0), controller: SeatId(0),
                zone: Zone::Battlefield, tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        let host = state.battlefield().find(|object| object.definition == host_id).unwrap().reference();
        let source = state.battlefield().find(|object| object.definition == SPELL_ID).unwrap().reference();
        let mut entry = graveyard_copy_entry(source, None);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.targets = vec![Target::Object { object: host }];
        entry.object.program.ability = Some(trigger.clone());
        let op = &catalog.ability(&trigger).unwrap().instructions[0];
        crate::game::effects::execute_instruction(&mut state, &catalog, &entry, op, &InstructionPath::flat(0).unwrap()).unwrap();
        let aura = *state.object(host).unwrap().attachments.iter().next().unwrap();
        let facts = layers::current_characteristics(&state, &catalog, host).unwrap().unwrap();
        assert!(facts.has_keyword(Keyword::Trample));
        let before = state.clone();
        assert!(!create_attached_role(&mut state, &catalog, &entry, &id, aura).unwrap());
        assert_eq!(state, before);
        let before = state.clone();
        entry.object.targets = vec![Target::Object { object: aura }];
        crate::game::effects::execute_instruction(&mut state, &catalog, &entry, op, &InstructionPath::flat(0).unwrap()).unwrap();
        assert_eq!(state, before);
    }

    #[test]
    fn entry_x_cohort_publishes_both_groups_once_from_the_paid_incarnation() {
        use crate::game::artifacts::{Operation, TriggerEvent};
        use crate::game::artifacts::derivative_id;
        use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
        use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let parent = format!("{SPELL_ID}:trigger:entry");
        let mut defs = Vec::new();
        let mut body = Vec::new();
        for (index, name) in ["Elemental", "Spirit"].into_iter().enumerate() {
            let path = InstructionPath::flat(0).unwrap().child(InstructionBranch::Sequence, index).unwrap();
            let id = derivative_id(&parent, &path).unwrap();
            let mut token = elemental_token_def(&id);
            token.parent_ability = parent.clone();
            token.instruction_path = Some(path);
            token.name = name.into();
            defs.push(token);
            body.push(Operation::CreateTokenAmount {
                token: id, amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX),
                recipient: None, tapped: false, attacking: false, cleanup: None,
            });
        }
        let mut source = dummy_card(SPELL_ID);
        source.abilities[0].costs = Some(crate::game::artifacts::CostSpec {
            x_units: 1, ..Default::default()
        });
        source.abilities.push(fixture_ability(parent.clone(),
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }, vec![],
            vec![Operation::EntryXTokenCohort { body }]));
        let catalog = fixture_catalog_v6_with_tokens(vec![source],defs.clone()).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let actor = SeatId(0);
        let spell = ObjectRef { id: crate::game::state::ObjectId(101), incarnation: 1 };
        let permanent = ObjectRef { incarnation: 2, ..spell };
        let cast = events::emit(&mut state, events::EventKind::SpellCast {
            seat: actor, source: spell, origin: Zone::Hand, ability: format!("{SPELL_ID}:spell"),
            targets: vec![], spent: [0; 6], spent_sources: vec![], kicker_paid: false,
            warped: false, evoked: false, offering: None, announced_x: Some(2), addons: vec![],
            default_destination: None, facts: None,
        }).unwrap();
        let event = events::emit_caused(&mut state, cast, events::EventKind::ZoneChanged {
            from: Some(spell), origin: Zone::Stack, to: Some(permanent),
            destination: Zone::Battlefield, entry: None, details: None,
        }).unwrap();
        let mut entry = graveyard_copy_entry(permanent, None);
        entry.object.source = Some(permanent);
        entry.object.kind = scheduler::StackKind::TriggeredAbility;
        entry.object.program.card = SPELL_ID.into();
        entry.object.program.ability = Some(parent);
        entry.trigger_context = events::TriggerContext::Entry { permanent };
        entry.trigger_occurrence = Some(events::TriggerReceiptId { id: events::TriggerId(1), cause: event, discovery: None });
        entry.targets_checked = true;
        let mut bad = entry.clone();
        bad.object.source = Some(spell);
        assert!(super::super::resolve_next_instruction(&mut state,&catalog,&bad).is_err());
        assert!(state.battlefield().next().is_none());
        super::super::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
        let created = events::journal(&state).iter().filter_map(|row| match &row.kind {
            events::EventKind::TokensCreated { creator, objects, .. } if *creator == actor => Some(objects),
            _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(created.len(),1);
        assert_eq!(created[0].len(),4);
        for definition in defs {
            assert_eq!(created[0].iter().filter(|&&reference|
                state.object(reference).unwrap().definition == definition.id).count(),2);
        }
    }

    #[test]
    fn distributed_tokens_publish_each_controllers_own_cohort_and_replay() {
        use crate::game::artifacts::{Operation,TargetRequirement};
        use crate::game::artifacts::action_targets::{TargetGroup,TargetGroupId,TargetCount};
        let id = format!("token:{SPELL_ID}:spell:0");
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Sorcery];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),TargetRequirement::Creature,TargetCount::AnyNumber { minimum:0 },
        )];
        spell.abilities[0].instructions = vec![Operation::DestroyForControllerTokens {
            token:id.clone(), destroyed_only:true, graveyard_only:false,
        }];
        let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![elemental_token_def(&id)]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let (a,b) = (SeatId(0),SeatId(1));
        let source = state.create_token(id.clone(), a).unwrap();
        let entry = graveyard_copy_entry(source,None);
        let mut replay = state.clone();
        for run in [&mut state,&mut replay] {
            create_for_controllers(run,&catalog,&entry,&id,vec![b,a,b]).unwrap();
            let groups = events::journal(run).iter().filter_map(|e| match &e.kind {
                events::EventKind::TokensCreated { creator, objects, .. } => Some((*creator,objects.len())),
                _ => None,
            }).collect::<Vec<_>>();
            assert_eq!(groups,vec![(a,1),(b,2)]);
        }
        assert_eq!(state,replay);
    }

    #[test]
    fn schedule_token_cleanups_persists_valid_entries_and_executes_at_exact_step() {
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let mut spawner = dummy_card(SPELL_ID);
        spawner.card_types = vec![CardType::Sorcery];
        spawner.power = None;
        spawner.toughness = None;
        spawner.abilities = vec![fixture_ability(
            format!("{SPELL_ID}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![crate::game::artifacts::instruction::Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
            }],
        )];
        let catalog = fixture_catalog_v6_with_tokens(
            vec![spawner],
            vec![elemental_token_def(&token_id)],
        )
        .unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let tok_end_sac = state.create_token(token_id.clone(), SeatId(0)).unwrap();
        let tok_end_exile = state.create_token(token_id.clone(), SeatId(0)).unwrap();
        let tok_eoc_sac = state.create_token(token_id.clone(), SeatId(0)).unwrap();
        let tok_eoc_exile = state.create_token(token_id, SeatId(0)).unwrap();

        schedule_token_cleanups(&mut state, &[tok_end_sac], TokenCleanup::SacrificeAtEndStep)
            .unwrap();
        schedule_token_cleanups(&mut state, &[tok_end_exile], TokenCleanup::ExileAtEndStep)
            .unwrap();
        schedule_token_cleanups(
            &mut state,
            &[tok_eoc_sac],
            TokenCleanup::SacrificeAtEndOfCombat,
        )
        .unwrap();
        schedule_token_cleanups(
            &mut state,
            &[tok_eoc_exile],
            TokenCleanup::ExileAtEndOfCombat,
        )
        .unwrap();

        state
            .scheduler
            .end_cleanups
            .validate(|seat| state.player(seat).is_ok_and(|p| p.in_game))
            .unwrap();
        assert_eq!(state.scheduler.end_cleanups.entries().len(), 4);
        assert_eq!(
            state.scheduler.end_cleanups.entries()[0].kind,
            DelayedCleanupKind::TokenSacrificeAtEndStep
        );
        assert_eq!(
            state.scheduler.end_cleanups.entries()[3].kind,
            DelayedCleanupKind::TokenExileAtEndOfCombat
        );

        let encoded = serde_json::to_vec(&state.scheduler.end_cleanups).unwrap();
        let restored: ScheduledEndCleanupQueue = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(restored, state.scheduler.end_cleanups);

        let eoc_due = state
            .scheduler
            .end_cleanups
            .drain_due_for_step(Step::EndCombat, 2, |_| true);
        assert_eq!(eoc_due.len(), 2);
        assert_eq!(eoc_due[0].object, tok_eoc_sac);
        assert_eq!(eoc_due[1].object, tok_eoc_exile);

        let end_due = state
            .scheduler
            .end_cleanups
            .drain_due_for_step(Step::End, 2, |_| true);
        assert_eq!(end_due.len(), 2);
        assert_eq!(end_due[0].object, tok_end_sac);
        assert_eq!(end_due[1].object, tok_end_exile);
        assert!(state.scheduler.end_cleanups.is_empty());
    }

    fn graveyard_card_state(catalog: &Catalog, zone: Zone) -> (State, ObjectRef) {
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "graveyard-copy-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![crate::game::state::FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let id = state.objects_in(SeatId(0), zone)[0];
        let object = state.card(id).unwrap().reference();
        (state, object)
    }

    fn graveyard_copy_entry(
        source: ObjectRef,
        paid_cost: Option<crate::game::artifacts::cost::PaidCostReceipt>,
    ) -> StackEntry {
        StackEntry {
            id: crate::game::state::StackId(1),
            note: None,
            public_announcement: None,
            paid_cost,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: crate::game::scheduler::StackObject {
                controller: SeatId(0),
                kind: crate::game::scheduler::StackKind::ActivatedAbility,
                source: Some(source),
                program: crate::game::scheduler::ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn announced_opponent_copies_skip_a_target_that_changes_controller() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
        use crate::game::state::FixtureCard;
        use crate::game::wire::Target;
        let catalog = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let (actor, opponent) = (SeatId(0), SeatId(1));
        let model = state.insert_card(FixtureCard {
            definition: SPELL_ID.into(), owner: opponent, controller: opponent,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        let mut entry = graveyard_copy_entry(model, None);
        entry.object.targets = vec![Target::Object { object: model }];
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 1, controllers: vec![opponent],
        }];
        assert_eq!(opposing_creature_copy_sources(&state, &catalog, &entry).unwrap(), [model]);
        state.change_control(model, actor).unwrap();
        assert!(opposing_creature_copy_sources(&state, &catalog, &entry).unwrap().is_empty());
        entry.triggered_target_groups[0].controllers[0] = actor;
        assert!(opposing_creature_copy_sources(&state, &catalog, &entry).is_err());
    }

    #[test]
    fn grouped_attacking_token_count_applies_controller_replacements_before_choices() {
        use crate::game::artifacts::{
            Operation, TokenCreationReplacementRule, TokenReplacementController,
            TokenReplacementEffect, TokenReplacementFilter,
        };
        use crate::game::state::FixtureCard;
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Instant];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].instructions = vec![Operation::CreateToken {
            token: token_id.clone(), count: 1, recipient: None, tapped: false,
            attacking: false, cleanup: None,
        }];
        let rule_id = "30000000-0000-0000-0000-000000000015";
        let mut replacement = dummy_card(rule_id);
        replacement.abilities.push(fixture_ability(
            format!("{rule_id}:replace"),
            AbilityKind::TokenCreationReplacement { rule: TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller: TokenReplacementController::SourceController,
                    types_all: vec![CardType::Creature],
                    subtypes_all: vec![],
                    effect_generated: true,
                },
                effect: TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
            }},
            vec![], vec![],
        ));
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, replacement], vec![elemental_token_def(&token_id)]).unwrap();
        let mut state = test_state(&catalog, Step::DeclareAttackers, 2);
        let actor = SeatId(0);
        let subject = state.create_token(token_id.clone(), actor).unwrap();
        let receipt = events::publish_created_token_entries(&mut state, &catalog, actor, &[subject]).unwrap()[0];
        let mut entry = graveyard_copy_entry(subject, None);
        assert!(resolve_grouped_attack_token_count(&state, &catalog, &entry, &token_id, 2).is_err());
        entry.action_announcement = Some(receipt);
        for (controller, expected) in [(SeatId(1), 2), (actor, 4)] {
            state.insert_card(FixtureCard {
                definition: rule_id.into(), owner: controller, controller, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }, ObjectKind::Card).unwrap();
            assert_eq!(resolve_grouped_attack_token_count(&state, &catalog, &entry, &token_id, 2).unwrap(), expected);
        }
    }

    #[test]
    fn overloaded_copy_batch_checks_both_types_and_its_paired_normal_spell() {
        use crate::game::artifacts::instruction::{Operation, TokenCopyBatchSubjects};
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
        use crate::game::state::FixtureCard;
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Sorcery];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature, CardType::Artifact], ..Default::default()
        }}];
        spell.abilities[0].instructions = vec![Operation::CreateTokenCopy {
            target: 0, amount: AmountExpr::Fixed(1), recipient: None, tapped: false,
            attacking: false, cleanup: None, origin: CopySpecOrigin::Target, copy_exception: None,
            temporary_keywords: vec![], keyword_duration: None,
        }];
        spell.abilities.push(fixture_ability(
            format!("{SPELL_ID}:overload"),
            AbilityKind::OverloadedSpell { mana: ManaCost { generic: 6, colored: [0; 6] } },
            vec![], vec![Operation::CreateTokenCopyBatch { subjects: TokenCopyBatchSubjects::ControlledArtifactCreatures }],
        ));
        let mut alien_normal = spell.clone();
        let TargetRequirement::Object { predicate } = &mut alien_normal.abilities[0].targets[0]
            else { panic!("expected exact object predicate"); };
        predicate.types_all.pop();
        assert!(fixture_catalog_v6(vec![alien_normal]).is_err());
        let mut wrongly_plain = spell.clone();
        wrongly_plain.abilities[1].kind = AbilityKind::Spell;
        assert!(fixture_catalog_v6(vec![wrongly_plain]).is_err());

        let artifact_creature = "30000000-0000-0000-0000-000000000016";
        let creature = "30000000-0000-0000-0000-000000000017";
        let artifact = "30000000-0000-0000-0000-000000000018";
        let mut both = dummy_card(artifact_creature);
        both.card_types = vec![CardType::Creature, CardType::Artifact];
        let mut only_artifact = dummy_card(artifact);
        only_artifact.card_types = vec![CardType::Artifact];
        only_artifact.power = None;
        only_artifact.toughness = None;
        let catalog = fixture_catalog_v6(vec![spell,both,dummy_card(creature),only_artifact]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let actor = SeatId(0);
        let mut add = |definition: &str, controller| state.insert_card(FixtureCard {
            definition: definition.into(), owner: controller, controller, zone: Zone::Battlefield,
            tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        let expected = add(artifact_creature, actor);
        let phased = add(artifact_creature, actor);
        add(creature, actor);
        add(artifact, actor);
        add(artifact_creature, SeatId(1));
        state.object_mut(phased).unwrap().phased_out = true;
        assert_eq!(copy_batch::controlled_sources(
            &state, &catalog, actor, TokenCopyBatchSubjects::ControlledArtifactCreatures,
        ).unwrap(), [expected]);
    }

    #[test]
    fn controlled_token_copies_publish_one_current_cohort_and_preserve_copy_sources() {
        use crate::game::artifacts::Operation;
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let mut spell = dummy_card(SPELL_ID);
        spell.card_types = vec![CardType::Instant];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].instructions = vec![Operation::CreateToken {
            token: token_id.clone(), count: 1, recipient: None, tapped: false,
            attacking: false, cleanup: None,
        }];
        let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![elemental_token_def(&token_id)]).unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let actor = SeatId(0);
        let opponent = SeatId(1);
        let model = state.create_token(token_id.clone(), actor).unwrap();
        let opponent_token = state.create_token(token_id, opponent).unwrap();
        let copy_with_exception = state.create_token_copy_of_permanent_with_exception(
            &catalog, actor, actor, model, false, None,
            Some(TokenCopyException { power: Some(7), ..Default::default() }),
        ).unwrap();
        let arrivals = events::publish_created_token_entries(
            &mut state, &catalog, actor, &[model, copy_with_exception],
        ).unwrap();
        let mut entry = graveyard_copy_entry(model, None);
        entry.object.kind = crate::game::scheduler::StackKind::Spell;
        entry.action_announcement = Some(arrivals[0]);
        let mut replay = state.clone();
        for run in [&mut state, &mut replay] {
            create_controlled_token_copies(run, &catalog, &entry, TokenCopyBatchSubjects::Tokens).unwrap();
            let (creator, created) = events::journal(run).iter().rev().find_map(|row| match &row.kind {
                events::EventKind::TokensCreated { creator, objects, .. } => Some((*creator, objects)),
                _ => None,
            }).unwrap();
            assert_eq!(creator, actor);
            assert_eq!(created.len(), 2);
            let sources = created.iter().map(|object| {
                run.copied_token_form(*object).unwrap().source
            }).collect::<Vec<_>>();
            assert_eq!(sources, vec![model, copy_with_exception]);
            assert!(!sources.contains(&opponent_token));
            assert_eq!(layers::current_characteristics(run, &catalog, created[1])
                .unwrap().unwrap().power, Some(7));
        }
        assert_eq!(state, replay);

        layers::add_copy_values_for_duration(
            &mut state, &catalog, &[model],
            layers::CopyValues { name: Some("Temporary Name".into()), ..Default::default() },
            layers::Duration::UntilEndOfTurn,
        ).unwrap();
        let unchanged = state.clone();
        assert!(create_controlled_token_copies(
            &mut state, &catalog, &entry, TokenCopyBatchSubjects::Tokens,
        ).is_err());
        assert_eq!(state, unchanged);
    }

    #[test]
    fn plan_graveyard_copy_accepts_source_exiled_from_graveyard_via_paid_departure() {
        let catalog = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let (mut state, grave_ref) = graveyard_card_state(&catalog, Zone::Graveyard);
        let ability = format!("{SPELL_ID}:spell");
        let arrivals = events::move_zones_for_cost(
            &mut state,
            &catalog,
            vec![(
                events::ZoneProposal {
                    object: grave_ref,
                    origin: Zone::Graveyard,
                    owner: SeatId(0),
                    destination: Zone::Exile,
                    controller: None,
                    discard_actor: None,
                },
                events::DepartureCause::PaidCost {
                    payer: SeatId(0),
                    ability: ability.clone(),
                    cost_slot: crate::game::artifacts::cost::CostSlotId::SOURCE,
                    operation: PaidDepartureKind::Exile,
                },
                events::DepartureDemand::default(),
            )],
        )
        .unwrap();
        let exiled = &arrivals[0];
        assert_eq!(exiled.destination, Zone::Exile);
        assert_eq!(exiled.previous, grave_ref);

        let paid = crate::game::artifacts::cost::PaidCostReceipt {
            payer: SeatId(0),
            announced_source: grave_ref,
            ability,
            declaration: crate::game::artifacts::cost::CostDeclaration::default(),
            mana_spent: [0; 6],
            spent_sources: vec![],
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: vec![],
            source_damage: None,
            source_payment: Some(crate::game::artifacts::cost::PaidObjectCost {
                slot: crate::game::artifacts::cost::CostSlotId::SOURCE,
                occurrence: 0,
                object: grave_ref,
                departure_event: exiled.event,
                tap_paid: false,
            }),
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        let entry = graveyard_copy_entry(grave_ref, Some(paid));

        // Departed graveyard incarnation is accepted via verified paid departure receipt.
        let plan_prior = plan_graveyard_copy(
            &state,
            &catalog,
            &entry,
            CopiedTokenForm {
                definition: SPELL_ID.into(),
                source: grave_ref,
                additional_type: None,
                exception: None,
            },
        )
        .expect("departed graveyard source with exile paid_departure must be accepted");
        assert!(matches!(plan_prior, CopyPlan::GraveyardCopiedForm(_)));

        // New exiled arrival incarnation is also accepted for the same verified entry.
        let plan_arrival = plan_graveyard_copy(
            &state,
            &catalog,
            &entry,
            CopiedTokenForm {
                definition: SPELL_ID.into(),
                source: exiled.object,
                additional_type: None,
                exception: None,
            },
        )
        .expect("exiled arrival matching verified paid_departure must be accepted");
        assert!(matches!(plan_arrival, CopyPlan::GraveyardCopiedForm(_)));

        // CopySpecOrigin::Source routes through plan_graveyard_copy using the exiled arrival incarnation.
        let plan_origin = plan_token_copy(
            &state,
            &catalog,
            &entry,
            grave_ref,
            CopySpecOrigin::Source,
            None,
        )
        .expect("origin=source graveyard-exile copy must plan as GraveyardCopiedForm");
        match plan_origin {
            CopyPlan::GraveyardCopiedForm(form) => {
                assert_eq!(
                    form.source, exiled.object,
                    "plan_token_copy must use receipt.arrival instead of stale graveyard ref"
                );
                assert_eq!(form.definition, SPELL_ID);
            }
            _ => panic!("expected CopyPlan::GraveyardCopiedForm"),
        }
    }

    #[test]
    fn copying_a_token_keeps_its_copy_exception_but_not_its_counters() {
        let catalog = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let (mut state, source) = graveyard_card_state(&catalog, Zone::Battlefield);
        let entry = graveyard_copy_entry(source, None);
        let exception = TokenCopyException {
            add_subtypes: vec!["zombie".into()],
            set_colors: Some(vec![ManaColor::Black]),
            power: Some(4), toughness: Some(4), remove_mana_cost: true,
            ..Default::default()
        };
        let first = state.create_token_copy_of_permanent_with_exception(
            &catalog, SeatId(0), SeatId(0), source, false, None, Some(exception.clone()),
        ).unwrap();
        let placed = events::prepare_resolved_counters(&state, vec![ResolvedCounterLeg {
            object: first, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place,
            amount: 2, cause: None,
        }]).unwrap();
        events::commit_counters(&mut state, placed).unwrap();
        let second = create_token_copy(
            &mut state, &catalog, &entry, first, SeatId(0), 1, false, false, None,
        ).unwrap();
        assert_eq!(second.len(), 1);
        let copy = second[0];
        let form = state.copied_token_form(copy).unwrap();
        assert_eq!(form.source, first);
        assert_eq!(form.exception.as_ref(), Some(&exception));
        assert!(!state.has_any_counter(copy));
        let facts = layers::current_characteristics(&state, &catalog, copy).unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
        assert_eq!(facts.colors, vec![ManaColor::Black]);
        assert!(facts.subtypes.iter().any(|s| s == "zombie"));
        assert_eq!(facts.mana_value, Some(0));
        assert!(plan_token_copy(
            &state, &catalog, &entry, copy, CopySpecOrigin::Target, Some(exception),
        ).is_err());
    }

    #[test]
    fn plan_graveyard_copy_rejects_arbitrary_exiled_card_without_paid_departure() {
        let catalog = fixture_catalog_v6(vec![dummy_card(SPELL_ID)]).unwrap();
        let (state, exiled_ref) = graveyard_card_state(&catalog, Zone::Exile);
        let entry = graveyard_copy_entry(exiled_ref, None);

        let err = plan_graveyard_copy(
            &state,
            &catalog,
            &entry,
            CopiedTokenForm {
                definition: SPELL_ID.into(),
                source: exiled_ref,
                additional_type: None,
                exception: None,
            },
        )
        .err()
        .expect("arbitrary exiled card without paid_departure must be rejected");
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        let origin_err = plan_token_copy(
            &state,
            &catalog,
            &entry,
            exiled_ref,
            CopySpecOrigin::Source,
            None,
        )
        .err()
        .expect("origin=source arbitrary exiled card must be rejected");
        assert_eq!(origin_err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn self_death_token_base_uses_only_matching_departure_counters() {
        use crate::game::artifacts::{ObjectPredicate, Operation, TriggerEvent};
        use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

        let expr = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter { counter: CounterKind::PlusOnePlusOne },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let mut card = dummy_card(SPELL_ID);
        let ability = format!("{SPELL_ID}:death");
        let token_id = format!("token:{ability}:0");
        let mut token = elemental_token_def(&token_id);
        token.parent_ability = ability.clone();
        token.power = Some(0);
        token.toughness = Some(0);
        card.abilities.push(fixture_ability(
            ability.clone(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        token: None, mana_value_at_most: None, equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                }),
            },
            vec![],
            vec![Operation::CreateTokenDynamicPT {
                token: token_id.clone(), amount: AmountExpr::Fixed(1),
                power_expr: Some(expr.clone()), toughness_expr: Some(expr.clone()),
                recipient: None, tapped: false, attacking: false, cleanup: None,
            }],
        ));
        let catalog = fixture_catalog_v6_with_tokens(vec![card], vec![token]).unwrap();
        for count in [0u32, 4] {
            let (mut state, source) = graveyard_card_state(&catalog, Zone::Battlefield);
            if count > 0 {
                let changes = events::prepare_resolved_counters(&state, vec![ResolvedCounterLeg {
                    object: source, counter: CounterKind::PlusOnePlusOne,
                    direction: CounterDirection::Place, amount: count, cause: None,
                }]).unwrap();
                events::commit_counters(&mut state, changes).unwrap();
            }
            let movement = events::ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
            let arrival = events::move_zone(&mut state, &catalog, movement).unwrap();
            let occurrence = events::journal(&state).iter().find_map(|row| match &row.kind {
                events::EventKind::TriggerDiscovered { occurrence } if occurrence.ability == ability =>
                    Some(occurrence.clone()),
                _ => None,
            }).unwrap();
            events::validate_trigger_receipt(&state, &catalog, &occurrence).unwrap();
            let mut entry = graveyard_copy_entry(source, None);
            entry.object.kind = scheduler::StackKind::TriggeredAbility;
            entry.object.program.ability = Some(ability.clone());
            entry.trigger_context = occurrence.context;
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: occurrence.id, cause: occurrence.cause, discovery: occurrence.discovery,
            });
            assert!(super::super::amounts::signed_value(&state, &catalog, &entry, &expr).is_err());
            let stat = token_base_stat(&state, &catalog, &entry, &expr).unwrap();
            assert_eq!(stat, count as i32);
            let tokens = create_with_flags_and_base_pt(
                &mut state, &catalog, &entry, &token_id, SeatId(0), 1,
                false, false, None, false, Some((stat, stat)),
            ).unwrap();
            let facts = layers::current_characteristics(&state, &catalog, tokens[0]).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness), (Some(stat), Some(stat)));
            entry.trigger_occurrence.as_mut().unwrap().cause = EventId(arrival.event.0 + 1);
            assert!(token_base_stat(&state, &catalog, &entry, &expr).is_err());
        }
    }

    #[test]
    fn dynamic_base_pt_tokens_distinct_persist_roundtrip_and_zero_dies_to_sba() {
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let mut ooze_def = elemental_token_def(&token_id);
        ooze_def.name = "Ooze Token".into();
        ooze_def.subtypes = vec!["ooze".into()];
        ooze_def.colors = vec![ManaColor::Green];
        ooze_def.power = Some(0);
        ooze_def.toughness = Some(0);

        // Operation::CreateTokenDynamicPT serde roundtrip omits absent optional fields.
        let op = crate::game::artifacts::Operation::CreateTokenDynamicPT {
            token: token_id.clone(),
            amount: AmountExpr::Fixed(1),
            power_expr: Some(AmountExpr::Fixed(5)),
            toughness_expr: None,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        };
        let mut spawner = dummy_card(SPELL_ID);
        spawner.card_types = vec![CardType::Sorcery];
        spawner.power = None;
        spawner.toughness = None;
        spawner.abilities = vec![fixture_ability(
            format!("{SPELL_ID}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![op.clone()],
        )];
        let catalog = fixture_catalog_v6_with_tokens(
            vec![spawner],
            vec![ooze_def],
        )
        .unwrap();
        let (mut state, source) = graveyard_card_state(&catalog, Zone::Battlefield);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        let entry = graveyard_copy_entry(source, None);
        let op_json = serde_json::to_value(&op).expect("serialize CreateTokenDynamicPT");
        assert!(op_json.get("toughness_expr").is_none());
        let op_round: crate::game::artifacts::Operation =
            serde_json::from_value(op_json).expect("deserialize CreateTokenDynamicPT");
        assert_eq!(op_round, op);

        // Create dynamic X/X token (X = 5).
        let five = create_with_flags_and_base_pt(
            &mut state,
            &catalog,
            &entry,
            &token_id,
            SeatId(0),
            1,
            false,
            false,
            None,
            false,
            Some((5, 5)),
        )
        .unwrap();
        let [tok_5] = five.as_slice() else {
            panic!("expected one 5/5 token");
        };
        let facts_5 = layers::current_characteristics(&state, &catalog, *tok_5)
            .unwrap()
            .unwrap();
        assert_eq!((facts_5.power, facts_5.toughness), (Some(5), Some(5)));

        // Different tokens from the same TokenDefinition keep distinct base P/T.
        let pair = create_with_flags_and_base_pt(
            &mut state,
            &catalog,
            &entry,
            &token_id,
            SeatId(0),
            1,
            false,
            false,
            None,
            false,
            Some((2, 7)),
        )
        .unwrap();
        let [tok_2_7] = pair.as_slice() else {
            panic!("expected one 2/7 token");
        };
        let facts_5_after = layers::current_characteristics(&state, &catalog, *tok_5)
            .unwrap()
            .unwrap();
        let facts_2_7 = layers::current_characteristics(&state, &catalog, *tok_2_7)
            .unwrap()
            .unwrap();
        assert_eq!(
            (facts_5_after.power, facts_5_after.toughness),
            (Some(5), Some(5))
        );
        assert_eq!((facts_2_7.power, facts_2_7.toughness), (Some(2), Some(7)));

        // Duration::ZoneObject persists across end-of-turn cleanup.
        layers::expire_end_of_turn(&mut state);
        let facts_5_eot = layers::current_characteristics(&state, &catalog, *tok_5)
            .unwrap()
            .unwrap();
        assert_eq!((facts_5_eot.power, facts_5_eot.toughness), (Some(5), Some(5)));

        // Snapshot roundtrip preserves continuous_effects and validates cleanly.
        let json = serde_json::to_string(&state).expect("serialize state");
        let restored: State = serde_json::from_str(&json).expect("deserialize state");
        layers::validate_journal(&restored, &catalog).expect("journal validates after roundtrip");
        let r5 = layers::current_characteristics(&restored, &catalog, *tok_5)
            .unwrap()
            .unwrap();
        let r27 = layers::current_characteristics(&restored, &catalog, *tok_2_7)
            .unwrap()
            .unwrap();
        assert_eq!((r5.power, r5.toughness), (Some(5), Some(5)));
        assert_eq!((r27.power, r27.toughness), (Some(2), Some(7)));

        // Dynamic 0/0 token dies to SBA (CR 704.5f).
        let zero = create_with_flags_and_base_pt(
            &mut state,
            &catalog,
            &entry,
            &token_id,
            SeatId(0),
            1,
            false,
            false,
            None,
            false,
            Some((0, 0)),
        )
        .unwrap();
        let [tok_0] = zero.as_slice() else {
            panic!("expected one 0/0 token");
        };
        let facts_0 = layers::current_characteristics(&state, &catalog, *tok_0)
            .unwrap()
            .unwrap();
        assert_eq!((facts_0.power, facts_0.toughness), (Some(0), Some(0)));
        let crate::game::sba::SbaProgress::Ready(plan) =
            crate::game::sba::prepare(&catalog, &state, &[SeatId(0), SeatId(1)]).unwrap()
        else {
            panic!("expected SBA to remove 0/0 dynamic token");
        };
        let commit = crate::game::sba::commit(&catalog, &mut state, plan).unwrap();
        assert!(commit.performed);
        assert!(
            !state.battlefield().any(|card| card.reference() == *tok_0),
            "0/0 dynamic token must leave the battlefield on SBA"
        );
        // Zone departure during SBA commit already prunes stale modifiers
        // (`events::zone` calls `layers::prune_stale_modifiers`).
        assert_eq!(layers::prune_stale_modifiers(&mut state), 0);
        layers::validate_journal(&state, &catalog).expect("journal validates after prune");
        assert_eq!(
            layers::current_characteristics(&state, &catalog, *tok_5)
                .unwrap()
                .unwrap()
                .power,
            Some(5)
        );
    }
}
