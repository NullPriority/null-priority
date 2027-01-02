//! Create loadable derivative objects and publish their committed arrivals.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use self::attacking::AttackingTokenRequestExt;

use crate::artifacts::instruction::{
    AttackingTokenSource, CopySpecOrigin, GraveyardExileCopies, InvestigateCount, TokenCleanup,
    TokenCopyBatchSubjects, TokenCopyException, TokenKeywordDuration, TokenPlayerMeasure,
};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::quantity::{AmountExpr, BoundAmountRef, ObjectRead, QueryDomain};
use crate::artifacts::recipient::RecipientRef;
use crate::artifacts::{CardDefinition, CardId, CardType, Catalog, CounterKind, Keyword, Operation};
use crate::combat::{AttackRecipient, AttackedPermanentKind};
use crate::events::{EventId, EventKind, PaidDepartureKind, TriggerContext, TriggerSpec, ZoneArrival};
use crate::host::{
    CounterDirection, EffectsPermanentsHost, Modifier, ResolvedCounterLeg, TokenBatchEntry,
    TokenDescriptor,
};
use crate::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::state::{CopiedTokenForm, ObjectKind, ObjectRef, PlayerCounterName, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};
use crate::{EffectProgress, PendingInstruction, completed, effect_error, invalid_artifact, invalid_state, pending_effect};

pub mod attacking;
pub mod declared_attack;
pub mod copy_batch;
pub mod encore;

/// Resolved CR 707.2 copy plan backed by state invariants accepted by
/// `state::object_forms::valid_synthetic_form`.
enum CopyPlan {
    BattlefieldPermanent { source: ObjectRef, additional_type: Option<CardType>, exception: Option<TokenCopyException> },
    GraveyardCopiedForm(CopiedTokenForm),
}

fn is_permanent_card_type(kind: CardType) -> bool {
    matches!(kind, CardType::Land | CardType::Creature | CardType::Artifact | CardType::Enchantment | CardType::Planeswalker | CardType::Battle)
}

fn validate_unique_keywords(keywords: &[Keyword]) -> Result<(), Error> {
    for (idx, keyword) in keywords.iter().enumerate() {
        if keywords[..idx].contains(keyword) {
            return Err(Error::new(ErrorCode::InvalidArtifact, "copy_spec temporary_keywords contains duplicate keyword"));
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
        if !exception.add_card_types.iter().copied().all(is_permanent_card_type) {
            return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec exception add_card_types must be permanent card types"));
        }
    }
    validate_unique_keywords(temporary_keywords)?;
    if temporary_keywords.is_empty() {
        return Ok((copy_exception.cloned().and_then(TokenCopyException::into_option), None));
    }
    match keyword_duration.unwrap_or_default() {
        TokenKeywordDuration::ZoneObject => {
            let mut merged = copy_exception.cloned().unwrap_or_default();
            for &keyword in temporary_keywords {
                if !merged.add_keywords.contains(&keyword) { merged.add_keywords.push(keyword); }
            }
            merged.validate()?;
            Ok((merged.into_option(), None))
        }
        TokenKeywordDuration::UntilEndOfTurn => Ok((copy_exception.cloned().and_then(TokenCopyException::into_option), Some(temporary_keywords.to_vec()))),
    }
}

fn require_token<'a>(catalog: &'a Catalog, definition: &CardId) -> Result<&'a CardDefinition, Error> {
    catalog.token(definition).ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, format!("missing token definition {definition}")))
}

fn require_predefined_ability_token<'a>(catalog: &'a Catalog, definition: &CardId) -> Result<&'a CardDefinition, Error> {
    let token_def = require_token(catalog, definition)?;
    let subtype = match token_def.subtypes.as_slice() {
        [subtype] if !subtype.is_empty() => subtype.as_str(),
        [] => "",
        _ => return Err(Error::new(ErrorCode::InvalidArtifact, format!("token definition {definition} is not an exact predefined ability token"))),
    };
    let Some(spec) = crate::artifacts::token::predefined_ability_token_by_subtype(subtype) else {
        return Err(Error::new(ErrorCode::InvalidArtifact, format!("token definition {definition} is not an exact predefined ability token")));
    };
    if catalog.schema_version() < spec.min_version || !crate::artifacts::is_exact_ability_token(token_def) {
        return Err(Error::new(ErrorCode::InvalidArtifact, format!("token definition {definition} is not an admitted schema-v{} predefined ability token", spec.min_version)));
    }
    Ok(token_def)
}

pub fn validate_creation_flags(catalog: &Catalog, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<(), Error> {
    if cleanup == Some(TokenCleanup::SacrificeCreatedGroupAtEndStep) {
        return Err(invalid_state("group cleanup requires its attacking-token trigger"));
    }
    if (tapped || attacking || cleanup.is_some()) && catalog.schema_version() < 6 {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "tapped, attacking, or cleanup token creation flags require catalog schema v6 or newer"));
    }
    Ok(())
}

fn token_cleanup_due_turn(state: &State, cleanup: TokenCleanup) -> u64 {
    let current = &state.scheduler.turn;
    let base_turn = current.number.max(1);
    let past_step = if cleanup.is_end_of_combat() {
        matches!(current.step, Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup)
    } else {
        matches!(current.step, Step::End | Step::Cleanup)
    };
    if past_step { base_turn.saturating_add(1) } else { base_turn }
}

fn schedule_token_cleanups(host: &dyn EffectsPermanentsHost, state: &mut State, created: &[ObjectRef], cleanup: TokenCleanup) -> Result<(), Error> {
    let kind = host.delayed_cleanup_for_token(cleanup);
    let due_turn = token_cleanup_due_turn(state, cleanup);
    let mut to_schedule = Vec::with_capacity(created.len());
    for &token in created {
        if let Ok(card) = state.object(token) {
            if card.zone == Zone::Battlefield && state.player(card.controller).is_ok_and(|player| player.in_game) {
                to_schedule.push((token, card.controller));
            }
        }
    }
    for (token, controller) in to_schedule {
        host.schedule_copy_token_cleanup(state, token, controller, due_turn, kind, None)?;
    }
    Ok(())
}

pub fn attacking_aim_is_live(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, actor: SeatId, aim: AttackRecipient) -> Result<bool, Error> {
    if aim.defending_player() == actor { return Ok(false); }
    match aim {
        AttackRecipient::Player(seat) => Ok(state.player(seat).is_ok_and(|player| player.in_game)),
        AttackRecipient::Object(object) => {
            if !state.player(object.defending_player).is_ok_and(|player| player.in_game) { return Ok(false); }
            let Ok(card) = state.object(object.permanent.object) else { return Ok(false); };
            if card.zone != Zone::Battlefield || card.phased_out { return Ok(false); }
            let required = match object.permanent.kind {
                AttackedPermanentKind::Planeswalker if card.controller == object.defending_player => CardType::Planeswalker,
                AttackedPermanentKind::Battle if card.battle_protector == Some(object.defending_player) => CardType::Battle,
                _ => return Ok(false),
            };
            Ok(host.current_characteristics(state, catalog, object.permanent.object)?.is_some_and(|facts| facts.has_type(required)))
        }
    }
}

fn resolve_attacking_entry_context(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, actor: SeatId) -> Result<(EventId, AttackRecipient), Error> {
    let Some(combat_epoch) = host.beginning_combat_receipt(state) else { return Err(invalid_state("attacking token creation requires an active combat")); };
    if !matches!(state.scheduler.turn.step, Step::BeginningCombat | Step::DeclareAttackers | Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat) {
        return Err(invalid_state("attacking token creation requires an active combat step"));
    }
    if matches!(entry.trigger_context, TriggerContext::Attack { .. }) {
        if let Some(aim) = host.attack_recipient_for_trigger(state, entry.trigger_context) {
            if attacking_aim_is_live(host, state, catalog, actor, aim)? { return Ok((combat_epoch, aim)); }
        }
    }
    let defenders = host.defending_players(state);
    match defenders.as_slice() {
        [defender] => {
            if *defender == actor { return Err(invalid_state("attacking token controller must be the attacking player")); }
            Ok((combat_epoch, AttackRecipient::Player(*defender)))
        }
        [] => Err(invalid_state("attacking token creation has no live defending player")),
        _ => Err(Error::new(ErrorCode::UnsupportedCapability, "attacking token creation in multiplayer without a live attack-trigger aim requires a defending recipient choice")),
    }
}

fn verified_graveyard_exile_departure<'a>(host: &dyn EffectsPermanentsHost, state: &'a State, entry: &StackEntry) -> Option<&'a crate::events::DepartureReceipt> {
    let source = entry.object.source?;
    let paid = entry.paid_cost.as_ref()?;
    if paid.payer != entry.object.controller || entry.object.program.ability.as_deref() != Some(paid.ability.as_str()) || paid.announced_source != source {
        return None;
    }
    let payment = paid.departure_for_source()?;
    if payment.object != source { return None; }
    let receipt = host.paid_departure(state, source, payment.departure_event, paid.payer, &paid.ability, payment.slot, PaidDepartureKind::Exile)?;
    let expected_arrival = source.incarnation.checked_add(1)?;
    (receipt.before.object == source && receipt.before.origin == Zone::Graveyard && receipt.destination == Zone::Exile && receipt.arrival.id == source.id && receipt.arrival.incarnation == expected_arrival)
        .then_some(receipt)
}

fn is_verified_graveyard_exile_copy_source(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, form: &CopiedTokenForm) -> bool {
    let Some(receipt) = verified_graveyard_exile_departure(host, state, entry) else { return false; };
    if form.source != receipt.before.object && form.source != receipt.arrival { return false; }
    if receipt.before.definition != form.definition { return false; }
    state.object(receipt.arrival).is_ok_and(|exiled| exiled.zone == Zone::Exile && exiled.kind == ObjectKind::Card && !exiled.face_down && exiled.definition == form.definition)
}

fn plan_graveyard_copy(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, form: CopiedTokenForm) -> Result<CopyPlan, Error> {
    let in_graveyard = state.object(form.source).is_ok_and(|origin| origin.zone == Zone::Graveyard && origin.kind == ObjectKind::Card && !origin.face_down && origin.definition == form.definition);
    let valid_source = in_graveyard || is_verified_graveyard_exile_copy_source(host, state, entry, &form);
    if !valid_source || !matches!(form.additional_type, None | Some(CardType::Artifact)) {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "token copy source does not satisfy state::create_copied_token graveyard creature invariants"));
    }
    if let Some(exception) = &form.exception {
        exception.validate()?;
        if !exception.add_card_types.iter().copied().all(is_permanent_card_type) {
            return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec exception add_card_types must be permanent card types"));
        }
    }
    let Some(definition) = catalog.card(&form.definition) else {
        return Err(Error::new(ErrorCode::InvalidArtifact, format!("missing definition {} for token copy", form.definition)));
    };
    if definition.token || !definition.has_type(CardType::Creature) {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "graveyard token copies currently require a non-token creature card definition"));
    }
    Ok(CopyPlan::GraveyardCopiedForm(form))
}

fn resolve_event_object_copy_source(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
    let raw = match entry.trigger_context {
        TriggerContext::Entry { permanent } => permanent,
        TriggerContext::SubscribedZone { subject, .. } => subject,
        TriggerContext::Attack { attacker, .. } => attacker,
        TriggerContext::CounterPlaced { subject, .. } | TriggerContext::CounterRemoved { subject, .. } => subject,
        TriggerContext::AttachmentChanged { attachment, .. } => attachment,
        TriggerContext::Mutated { permanent, .. } | TriggerContext::TurnedFaceUp { permanent, .. } | TriggerContext::ClassLevelChanged { permanent, .. } => permanent,
        TriggerContext::Tap { event } => match host.event_at(state, event).map(|row| &row.kind) {
            Some(EventKind::TapChanged { before, .. }) => before.reference,
            _ => return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=event_object tap trigger has no TapChanged event object")),
        },
        _ => return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=event_object is not supported for this trigger context")),
    };
    let Ok(card) = state.object(raw) else {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=event_object requires a live phased-in battlefield permanent (departed LKI copy requires state support)"));
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=event_object requires a live phased-in battlefield permanent (departed LKI copy requires state support)"));
    }
    Ok(raw)
}

fn resolve_source_attachment_copy_source(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ObjectRef, Error> {
    let Some(attachment_source) = entry.object.source else { return Err(invalid_state("copy_spec origin=source_attachment requires a source object on the stack entry")); };
    let Some(host_obj) = crate::attached_permanent::resolve_attached_permanent(host, state, catalog, attachment_source, &[], None)? else {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=source_attachment requires a live phased-in battlefield host (detached/departed LKI copy requires state support)"));
    };
    Ok(host_obj)
}

fn plan_token_copy(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, origin: CopySpecOrigin, exception: Option<TokenCopyException>) -> Result<CopyPlan, Error> {
    let resolved_source = match origin {
        CopySpecOrigin::Source => {
            if entry.object.source.is_none() { return Err(invalid_state("copy_spec origin=source requires a source object on the stack entry")); }
            if let Some(live) = host.live_battlefield_source(state, entry) {
                live
            } else if let Some(receipt) = verified_graveyard_exile_departure(host, state, entry) {
                let exiled = state.object(receipt.arrival).map_err(|error| effect_error(entry, error))?;
                if exiled.zone != Zone::Exile || exiled.kind != ObjectKind::Card || exiled.face_down || exiled.definition != receipt.before.definition {
                    return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=source departed graveyard card is no longer available in exile"));
                }
                let form = CopiedTokenForm { definition: exiled.definition.clone(), source: receipt.arrival, additional_type: None, exception };
                return plan_graveyard_copy(host, state, catalog, entry, form);
            } else {
                return Err(Error::new(ErrorCode::UnsupportedCapability, "copy_spec origin=source requires a live phased-in battlefield source (departed LKI copy requires state support)"));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => source,
        CopySpecOrigin::EventObject => resolve_event_object_copy_source(host, state, entry)?,
        CopySpecOrigin::SourceAttachment => resolve_source_attachment_copy_source(host, state, catalog, entry)?,
    };
    let card = state.object(resolved_source).map_err(|error| effect_error(entry, error))?;
    if card.face_down { return Err(Error::new(ErrorCode::UnsupportedCapability, "copying a face-down object as a token requires a face-down copiable token form")); }
    match origin {
        CopySpecOrigin::GraveyardTarget => {
            if card.zone != Zone::Graveyard { return Err(invalid_state("graveyard token copy target must be in a graveyard")); }
            if card.kind != ObjectKind::Card { return Err(Error::new(ErrorCode::UnsupportedCapability, "graveyard token copy requires a card object")); }
            let form = CopiedTokenForm { definition: card.definition.clone(), source: resolved_source, additional_type: None, exception };
            plan_graveyard_copy(host, state, catalog, entry, form)
        }
        CopySpecOrigin::Target | CopySpecOrigin::Source | CopySpecOrigin::EventObject | CopySpecOrigin::SourceAttachment => {
            if card.zone != Zone::Battlefield { return Err(invalid_state("token copy target must be on the battlefield")); }
            if card.phased_out { return Err(invalid_state("token copy source must be a phased-in battlefield permanent")); }
            if state.synthetic_token_form(resolved_source).is_some() {
                return Err(Error::new(ErrorCode::UnsupportedCapability, "copying a synthetic Army token is not yet supported without cloning SyntheticTokenForm"));
            }
            let Some(definition) = catalog.card(&card.definition) else {
                return Err(Error::new(ErrorCode::InvalidArtifact, format!("missing definition {} for battlefield token copy", card.definition)));
            };
            if !definition.card_types.iter().copied().any(is_permanent_card_type) {
                return Err(invalid_state("token copy source must be a permanent definition"));
            }
            let additional_type = state.copied_token_form(resolved_source).and_then(|form| form.additional_type);
            if !matches!(additional_type, None | Some(CardType::Artifact)) {
                return Err(Error::new(ErrorCode::UnsupportedCapability, "battlefield token copy carries an unsupported additional card type"));
            }
            let inherited = state.copied_token_form(resolved_source).and_then(|form| form.exception.as_ref());
            let exception = match (inherited, exception) {
                (Some(prior), None) => Some(prior.clone()),
                (None, requested) => requested,
                (Some(_), Some(_)) => return Err(Error::new(ErrorCode::UnsupportedCapability, "composing two token-copy exceptions requires a merged copiable form")),
            };
            Ok(CopyPlan::BattlefieldPermanent { source: resolved_source, additional_type, exception })
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn finalize_created_tokens_with_aims(
    host: &dyn EffectsPermanentsHost,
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
    if created.is_empty() { return Ok(Vec::new()); }
    if combat_epoch.is_some() && aims.len() != created.len() { return Err(invalid_state("attacking token aim assignment count mismatch")); }
    if mark_tapped {
        for &token in &created {
            host.mark_arrival_tapped(state, token).map_err(|error| effect_error(entry, error))?;
        }
    }
    if attack_this_combat {
        let TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
            return Err(invalid_state("token attack grant has no actual beginning-combat occurrence"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            || !host.event_at(state, event).is_some_and(|row| {
                matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::BeginningCombat }) if active == actor)
            })
        {
            return Err(invalid_state("token attack grant belongs to another combat"));
        }
        host.install_created_attack_grants(state, catalog, event, actor, &created)?;
    }
    let before_publication = host.tail(state);
    let arrival_events = if catalog.schema_version() >= 5 {
        host.publish_created_token_entries(state, catalog, actor, &created).map_err(|error| effect_error(entry, error))?
    } else {
        host.publish_token_entries(state, catalog, &created).map_err(|error| effect_error(entry, error))?
    };
    if let Some(combat_epoch) = combat_epoch {
        if arrival_events.len() != created.len() { return Err(invalid_state("attacking token entry publication count mismatch")); }
        for ((&arrival, &arrival_event), aim) in created.iter().zip(arrival_events.iter()).zip(aims.iter().copied()) {
            if let Some(aim) = aim {
                host.commit_entering_attack(state, catalog, actor, arrival, arrival_event, combat_epoch, aim, require_tapped)?;
            }
        }
    }
    if let Some(cleanup) = cleanup {
        if cleanup == TokenCleanup::SacrificeCreatedGroupAtEndStep {
            let companion = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .and_then(|ability| ability.created_group_sacrifice_companion())
                .ok_or_else(|| invalid_state("created group has no exact delayed companion"))?;
            let announcement = entry.public_announcement.ok_or_else(|| invalid_state("created group lacks its parent announcement"))?;
            let mut records = host.events_after(state, before_publication).iter().filter(|row|
                matches!(&row.kind, EventKind::TokensCreated { creator, objects, .. } if *creator == actor && objects.as_slice() == created.as_slice()));
            let creation = records.next().filter(|_| records.next().is_none()).map(|row| row.id)
                .ok_or_else(|| invalid_state("created group lacks its unique publication"))?;
            let cause = host.emit_caused(state, creation, EventKind::Scheduler(SchedulerEvent::CreatedTokenGroupCleanup { announcement }))
                .map_err(|error| effect_error(entry, error))?;
            host.schedule_token_group_cleanup(state, catalog, actor, &created, cleanup, cause,
                Some(TriggerSpec { source: entry.object.source, controller: actor, card: entry.object.program.card.clone(), ability: companion }))
                .map_err(|error| effect_error(entry, error))?;
        } else {
            schedule_token_cleanups(host, state, &created, cleanup)?;
        }
    }
    Ok(created)
}

#[allow(clippy::too_many_arguments)]
fn finalize_created_tokens(
    host: &dyn EffectsPermanentsHost,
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
    finalize_created_tokens_with_aims(host, state, catalog, entry, actor, created, mark_tapped, mark_tapped, combat_epoch, &aims, cleanup, attack_this_combat)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_attacking_tokens_with_aims(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    source: &AttackingTokenSource,
    copy_target: Option<ObjectRef>,
    combat_epoch: EventId,
    aims: &[Option<AttackRecipient>],
    tapped: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<Vec<ObjectRef>, Error> {
    validate_creation_flags(catalog, tapped, true, cleanup.filter(|k| *k != TokenCleanup::SacrificeCreatedGroupAtEndStep))?;
    if aims.is_empty() { return Ok(Vec::new()); }
    let count = aims.len();
    let (created, mark_tapped) = match source {
        AttackingTokenSource::Fixed { token } => {
            require_token(catalog, token)?;
            let mut created = Vec::with_capacity(count);
            for _ in 0..count {
                created.push(host.create_token(state, token.clone(), actor).map_err(|error| effect_error(entry, error))?);
            }
            (created, tapped)
        }
        AttackingTokenSource::CopyOf { copy_exception, .. } => {
            let Some(target) = copy_target else { return Err(invalid_state("attacking token copy requires a bound target object")); };
            let (resolved_exception, _) = resolve_copy_exception_and_keywords(copy_exception.as_ref(), &[], None)?;
            let plan = plan_token_copy(host, state, catalog, entry, target, CopySpecOrigin::Target, resolved_exception)?;
            let mark_tapped = match &plan { CopyPlan::BattlefieldPermanent { .. } => false, CopyPlan::GraveyardCopiedForm(_) => tapped };
            let mut created = Vec::with_capacity(count);
            for _ in 0..count {
                let token = match &plan {
                    CopyPlan::BattlefieldPermanent { source: permanent, additional_type, exception } =>
                        host.create_token_copy_of_permanent_with_exception(state, catalog, actor, actor, *permanent, tapped, *additional_type, exception.clone()).map_err(|e| effect_error(entry, e))?,
                    CopyPlan::GraveyardCopiedForm(form) =>
                        host.create_copied_token(state, catalog, actor, actor, form.clone()).map_err(|e| effect_error(entry, e))?,
                };
                created.push(token);
            }
            (created, mark_tapped)
        }
    };
    finalize_created_tokens_with_aims(host, state, catalog, entry, actor, created, mark_tapped, tapped, Some(combat_epoch), aims, cleanup, false)
}

pub fn player_total_count(host: &dyn EffectsPermanentsHost, state: &State, actor: SeatId, measure: TokenPlayerMeasure) -> Result<u32, Error> {
    let life = state.player(actor)?.life;
    let mut count = 0u32;
    for seat in state.live_seats() {
        let contribution = match measure {
            TokenPlayerMeasure::TotalRadCounters => host.player_counter(state, seat, &PlayerCounterName::rad())?,
            TokenPlayerMeasure::OpponentsWithLessLife => u32::from(seat != actor && state.player(seat)?.life < life),
        };
        count = count.checked_add(contribution).ok_or_else(|| invalid_state("token quantity overflow"))?;
    }
    Ok(count)
}

pub fn token_base_stat(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, expression: &AmountExpr) -> Result<i32, Error> {
    if let AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } = expression
        && let QueryDomain::SourceCounter { counter } = quantity.domain
        && let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
        && Some(subject) == entry.object.source
        && matches!(host.event_at(state, event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged { from: Some(prior), origin: Zone::Battlefield, destination: Zone::Graveyard, .. }) if *prior == subject)
    {
        quantity.validate()?;
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility || !entry.trigger_occurrence.is_some_and(|r| r.cause == event) {
            return Err(invalid_state("token counter read lost its death trigger"));
        }
        let counters = host.departure(state, subject).filter(|r| r.event == event && r.left_battlefield_to_graveyard()).and_then(|r| r.counters_before())
            .ok_or_else(|| invalid_state("token counter read lacks exact departure facts"))?;
        let value = counters.get(counter.name()).copied().unwrap_or(0);
        return i32::try_from(value).map_err(|_| invalid_state("token base stat exceeds i32"));
    }
    host.signed_amount(state, catalog, entry, expression)
}

pub fn create_by_source_counter_threshold(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, counter: CounterKind, minimum: u32) -> Result<EffectProgress, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("threshold tokens require an exact source"))?;
    let counters = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield => &card.counters,
        _ => host.departure(state, source).and_then(|r| r.counters_before())
            .ok_or_else(|| invalid_state("threshold tokens lack the source's departure counters"))?,
    };
    let count = if counters.get(counter.name()).copied().unwrap_or(0) >= minimum { 2 } else { 1 };
    create_token_for(host, state, catalog, entry, token, count, None, false, false, None)
}

#[allow(clippy::too_many_arguments)]
fn create_token_for(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, count: u32, recipient: Option<&RecipientRef>, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<EffectProgress, Error> {
    create_token_for_with_base_pt(host, state, catalog, entry, token, count, recipient, tapped, attacking, cleanup, None)
}

#[allow(clippy::too_many_arguments)]
fn create_token_for_with_base_pt(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, count: u32, recipient: Option<&RecipientRef>, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, base_pt: Option<(i32, i32)>) -> Result<EffectProgress, Error> {
    if count == 0 { return Ok(completed(false)); }
    if base_pt.is_none() && catalog.schema_version() >= 5 && catalog.token(token).is_some_and(crate::artifacts::is_exact_ability_token) {
        let created = create_predefined_ability_tokens_with_flags(host, state, catalog, entry, token, recipient, count, tapped, attacking, cleanup)?;
        return Ok(completed(!created.is_empty()));
    }
    let controllers = host.token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() { return Ok(completed(false)); }
    let mut created_any = false;
    for controller in controllers {
        let created = create_with_flags_and_base_pt(host, state, catalog, entry, token, controller, count, tapped, attacking, cleanup, false, base_pt)?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

pub fn create_for_controllers(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, controllers: Vec<SeatId>) -> Result<EffectProgress, Error> {
    let definition = require_token(catalog, token)?;
    let mut plans = Vec::new();
    for actor in host.apnap_order(state) {
        let requested = controllers.iter().filter(|&&seat| seat == actor).count();
        if requested == 0 { continue; }
        let requested = u32::try_from(requested).map_err(|_| invalid_state("controller count overflow"))?;
        let count = resolve_token_creation_count(host, state, catalog, actor, requested, definition.card_types.clone(), definition.subtypes.clone())?;
        plans.push((actor, count));
    }
    let mut created = Vec::new();
    for (actor, count) in plans {
        for _ in 0..count { created.push(host.create_token(state, token.clone(), actor)?); }
    }
    if created.is_empty() { return Ok(completed(false)); }
    host.publish_distributed_token_entries(state, catalog, &created).map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub fn create_entry_x_cohort(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation]) -> Result<EffectProgress, Error> {
    let declared = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
    let count = host.magnitude_amount(state, catalog, entry, &declared)?;
    create_token_cohort(host, state, catalog, entry, body, count)
}

pub fn create_token_cohort(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], count: u32) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let mut definitions = Vec::with_capacity(body.len());
    let mut batch = Vec::with_capacity(body.len());
    for (index, operation) in body.iter().enumerate() {
        let Operation::CreateTokenAmount { token, .. } = operation else { return Err(invalid_state("entry-X cohort lost its indexed token definition")); };
        let definition = require_token(catalog, token)?;
        definitions.push(token);
        batch.push(TokenBatchEntry { controller: actor, descriptor: TokenDescriptor::Original(index), count, card_types: definition.card_types.clone(), subtypes: definition.subtypes.clone() });
    }
    if count == 0 { return Ok(completed(false)); }
    let batch = resolve_token_creation_batch(host, state, catalog, crate::cause(entry).unwrap_or(EventId(1)), batch)?;
    let mut arrivals = Vec::new();
    for group in batch {
        let TokenDescriptor::Original(index) = group.descriptor else { return Err(invalid_state("entry-X cohort received an unmaterialized replacement")); };
        let token = definitions.get(index).ok_or_else(|| invalid_state("entry-X cohort replacement lost its descriptor address"))?;
        for _ in 0..group.count { arrivals.push(host.create_token(state, (*token).clone(), group.controller).map_err(|e| effect_error(entry, e))?); }
    }
    if arrivals.is_empty() { return Ok(completed(false)); }
    host.publish_distributed_token_entries(state, catalog, &arrivals).map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

pub fn create_one_definition_batch(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, groups: &[(SeatId, u32)]) -> Result<bool, Error> {
    let definition = require_token(catalog, token)?;
    let proposed: Vec<TokenBatchEntry> = groups.iter().filter(|(_, c)| *c != 0).map(|(seat, count)|
        TokenBatchEntry { controller: *seat, count: *count, descriptor: TokenDescriptor::Original(0), card_types: definition.card_types.clone(), subtypes: definition.subtypes.clone() }).collect();
    if proposed.is_empty() { return Ok(false); }
    let cause = crate::cause(entry).ok_or_else(|| invalid_state("token offer lost its resolving cause"))?;
    let batch = resolve_token_creation_batch(host, state, catalog, cause, proposed)?;
    let mut arrivals = Vec::new();
    for group in batch {
        if !matches!(group.descriptor, TokenDescriptor::Original(0)) { return Err(invalid_state("token offer replacement changed its definition")); }
        for _ in 0..group.count { arrivals.push(host.create_token(state, token.clone(), group.controller).map_err(|e| effect_error(entry, e))?); }
    }
    if arrivals.is_empty() { return Ok(false); }
    host.publish_distributed_token_entries(state, catalog, &arrivals).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn resolve_token_creation_count(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, actor: SeatId, count: u32, card_types: Vec<CardType>, subtypes: Vec<String>) -> Result<u32, Error> {
    if catalog.schema_version() < 6 || count == 0 { return Ok(count); }
    let entries = resolve_token_creation_batch(host, state, catalog, EventId(1), vec![TokenBatchEntry {
        controller: actor, descriptor: TokenDescriptor::Original(0), count, card_types, subtypes,
    }])?;
    entries.into_iter().try_fold(0u32, |total, entry| {
        if entry.descriptor != TokenDescriptor::Original(0) { return Err(invalid_state("unexpected scalar token descriptor")); }
        total.checked_add(entry.count).ok_or_else(|| invalid_state("token creation quantity overflow"))
    })
}

fn resolve_token_creation_batch(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, root: EventId, entries: Vec<TokenBatchEntry>) -> Result<Vec<TokenBatchEntry>, Error> {
    host.resolve_token_creation_batch(state, catalog, root, entries)
}

fn resolve_grouped_attack_token_count(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, token: &CardId, count: u32) -> Result<u32, Error> {
    let definition = require_token(catalog, token)?;
    let cause = crate::cause(entry).filter(|&e| host.event_at(state, e).is_some())
        .ok_or_else(|| invalid_state("attacking token batch lacks a committed occurrence"))?;
    let entries = resolve_token_creation_batch(host, state, catalog, cause, vec![TokenBatchEntry {
        controller: entry.object.controller, descriptor: TokenDescriptor::Original(0), count,
        card_types: definition.card_types.clone(), subtypes: definition.subtypes.clone(),
    }])?;
    entries.into_iter().try_fold(0u32, |total, group| {
        if group.controller != entry.object.controller || group.descriptor != TokenDescriptor::Original(0) {
            return Err(invalid_state("attacking token replacement changed the recorded cohort"));
        }
        total.checked_add(group.count).ok_or_else(|| invalid_state("attacking token count overflow"))
    })
}

pub fn create_controlled_token_copies(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, subjects: TokenCopyBatchSubjects) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let mut plans = Vec::new();
    let mut proposed = Vec::new();
    let sources = if subjects == TokenCopyBatchSubjects::AnnouncedOpposingCreatures {
        opposing_creature_copy_sources(host, state, catalog, entry)?
    } else {
        copy_batch::subjects(host, state, catalog, entry, subjects)?
    };
    let copies = if subjects == TokenCopyBatchSubjects::AnnouncedPermanentMulticopies {
        host.paid_announced_x(state, catalog, entry)?
    } else { 1 };
    if copies == 0 { return Ok(completed(false)); }
    for source in sources {
        let card = state.object(source)?;
        if card.face_state.is_back() || card.kind == ObjectKind::Copy || host.continuous_effect_overrides_copiable(state, source) {
            return Err(Error::new(ErrorCode::UnsupportedCapability, "token batch source has a copiable form that requires a persistent copy snapshot"));
        }
        let exception = match subjects {
            TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary => Some(TokenCopyException { remove_legendary: true, ..Default::default() }),
            TokenCopyBatchSubjects::AnnouncedControlledHastyCopies => Some(TokenCopyException { add_keywords: vec![Keyword::Haste], ..Default::default() }),
            _ => None,
        };
        let plan = plan_token_copy(host, state, catalog, entry, source, CopySpecOrigin::Target, exception)?;
        let Some(copiable) = host.copy_values_from_object(state, catalog, source)? else { return Err(invalid_state("token batch lost its selected copy source")); };
        proposed.push(TokenBatchEntry {
            controller: actor, descriptor: TokenDescriptor::Original(plans.len()), count: copies,
            card_types: copiable.card_types.unwrap_or_default(), subtypes: copiable.subtypes.unwrap_or_default(),
        });
        plans.push(plan);
    }
    if proposed.is_empty() { return Ok(completed(false)); }
    let cause = crate::cause(entry).filter(|&e| host.event_at(state, e).is_some())
        .ok_or_else(|| invalid_state("token batch lacks its resolving occurrence"))?;
    let replaced = resolve_token_creation_batch(host, state, catalog, cause, proposed)?;
    let mut created = Vec::new();
    for group in replaced {
        let TokenDescriptor::Original(index) = group.descriptor else { return Err(invalid_state("token batch replacement returned a new form")); };
        let Some(CopyPlan::BattlefieldPermanent { source, additional_type, exception }) = plans.get(index) else { return Err(invalid_state("token batch has a mismatched copy plan")); };
        for _ in 0..group.count {
            created.push(host.create_token_copy_of_permanent_with_exception(state, catalog, group.controller, group.controller, *source, false, *additional_type, exception.clone()).map_err(|e| effect_error(entry, e))?);
        }
    }
    let cleanup = matches!(subjects, TokenCopyBatchSubjects::AnnouncedControlledHastyCopies | TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies).then_some(TokenCleanup::ExileAtEndStep);
    if subjects == TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies {
        for &token in &created { host.add_zone_object_keywords(state, catalog, token, vec![Keyword::Haste])?; }
    }
    let entered = finalize_created_tokens(host, state, catalog, entry, actor, created, false, None, cleanup, false)?;
    Ok(completed(!entered.is_empty()))
}

fn opposing_creature_copy_sources(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error> {
    if !entry.targets_checked { return Err(invalid_state("opposing copy batch target preflight is missing")); }
    let group = TokenCopyBatchSubjects::opposing_creature_group();
    let [declared] = host.effective_target_groups(state, entry)? else { return Err(invalid_state("opposing copy batch lost its declaration")); };
    let targets = host.bound_target_group(entry, group.id.0)?;
    if declared.group != group.id || declared.controllers.len() != targets.len() || !group.validates_controllers(&declared.controllers) || declared.controllers.contains(&entry.object.controller) {
        return Err(invalid_state("opposing copy batch lost its distinct opposing controller roles"));
    }
    let mut sources = Vec::new();
    for (target, &controller) in targets.iter().zip(&declared.controllers) {
        let Target::Object { object } = *target else { return Err(invalid_state("opposing copy batch requires object targets")); };
        if state.object(object).is_ok_and(|c| c.controller == controller) && host.target_is_legal(state, catalog, host.target_context(entry), &group.requirement, target)? {
            sources.push(object);
        }
    }
    Ok(sources)
}

pub fn create_grouped_role(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16) -> Result<bool, Error> {
    match host.bound_target_group(entry, group)? {
        [] => return Ok(false),
        [Target::Object { .. }] => {}
        _ => return Err(invalid_state("Role lost its declared optional creature group")),
    }
    let Some(host_obj) = host.legal_target_object(state, catalog, entry, usize::from(group))? else { return Ok(false); };
    create_attached_role(host, state, catalog, entry, token, host_obj)
}

pub fn create_attached_role(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, target_host: ObjectRef) -> Result<bool, Error> {
    let role = require_token(catalog, definition)?;
    if catalog.schema_version() < 6 || (role.subtypes != ["aura", "role"] && role.subtypes != ["aura"]) || role.aura_enchant.is_none() {
        return Err(invalid_artifact("missing exact Role derivative"));
    }
    if !state.object(target_host).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    let actor = entry.object.controller;
    let count = resolve_token_creation_count(host, state, catalog, actor, 1, role.card_types.clone(), role.subtypes.clone())?;
    if count == 0 { return Ok(false); }
    let mut draft = state.clone();
    let mut created = Vec::new();
    for _ in 0..count {
        let token = host.create_token(&mut draft, definition.clone(), actor)?;
        host.attach_to_object(&mut draft, token, target_host)?;
        created.push(token);
    }
    for &token in &created {
        if host.current_characteristics(&draft, catalog, token)?.is_none() { return Ok(false); }
        if !host.ongoing_attachment_is_legal(&draft, catalog, token)? { return Ok(false); }
    }
    finalize_created_tokens(host, &mut draft, catalog, entry, actor, created, false, None, None, false)?;
    *state = draft;
    Ok(true)
}

#[allow(clippy::too_many_arguments)]
fn create_checked(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool) -> Result<Vec<ObjectRef>, Error> {
    create_checked_with_base_pt(host, state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, None)
}

#[allow(clippy::too_many_arguments)]
fn create_checked_with_base_pt(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>) -> Result<Vec<ObjectRef>, Error> {
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
    if count == 0 { return Ok(Vec::new()); }
    let (card_types, subtypes) = catalog.token(definition).map(|d| (d.card_types.clone(), d.subtypes.clone())).unwrap_or_default();
    let count = resolve_token_creation_count(host, state, catalog, actor, count, card_types, subtypes)?;
    if count == 0 { return Ok(Vec::new()); }
    let attacking_entry = if attacking { Some(resolve_attacking_entry_context(host, state, catalog, entry, actor)?) } else { None };
    let mut created = Vec::with_capacity(usize::try_from(count).unwrap_or(0));
    for _ in 0..count {
        let token_ref = host.create_token(state, definition.clone(), actor).map_err(|error| effect_error(entry, error))?;
        if let Some((base_power, base_toughness)) = base_pt {
            host.set_base_pt_persistent(state, catalog, token_ref, base_power, base_toughness)?;
        }
        created.push(token_ref);
    }
    finalize_created_tokens(host, state, catalog, entry, actor, created, tapped, attacking_entry, cleanup, attack_this_combat)
}

pub fn copy_departed_squad(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32) -> Result<Vec<ObjectRef>, Error> {
    let TriggerContext::SubscribedZone { event, subject } = entry.trigger_context else { return Err(invalid_state("squad requires a paid entry occurrence")); };
    let controller = entry.object.controller;
    let receipt = host.departure(state, subject).ok_or_else(|| invalid_state("squad lacks its original departure"))?;
    let definition = catalog.card(&receipt.before.definition).ok_or_else(|| invalid_state("squad lacks its original definition"))?;
    if entry.object.source != Some(subject) || !receipt.facts.ordinary_squad_source
        || !entry.trigger_occurrence.is_some_and(|t| t.cause == event)
        || entry.object.program.card != receipt.before.definition
        || !definition.abilities.iter().any(|ab| ab.costs.as_ref().is_some_and(|cost|
            cost.squad_discard_slot().is_some() && cost.paid_entry_copy.as_ref().is_some_and(|b| Some(b.instance_id.as_str()) == entry.object.program.ability.as_deref())))
    {
        return Err(invalid_state("squad copy lost its exact paid source"));
    }
    let count = resolve_token_creation_count(host, state, catalog, controller, count, definition.card_types.clone(), definition.subtypes.clone())?;
    let mut copies = Vec::new();
    for _ in 0..count {
        copies.push(host.copy_departed_squad_source(state, catalog, controller, subject, event).map_err(|e| effect_error(entry, e))?);
    }
    finalize_created_tokens(host, state, catalog, entry, controller, copies, false, None, None, false)
}

pub fn create(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, attack_this_combat: bool) -> Result<Vec<ObjectRef>, Error> {
    create_with_flags(host, state, catalog, entry, definition, actor, count, false, false, None, attack_this_combat)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_with_flags(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool) -> Result<Vec<ObjectRef>, Error> {
    create_with_flags_and_base_pt(host, state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, None)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_with_flags_and_base_pt(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>) -> Result<Vec<ObjectRef>, Error> {
    require_token(catalog, definition)?;
    create_checked_with_base_pt(host, state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, base_pt)
}

pub fn create_then_attach(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId) -> Result<(), Error> {
    let created = create(host, state, catalog, entry, definition, entry.object.controller, 1, false)?;
    let [germ] = created.as_slice() else { return Err(invalid_state("ordered attachment requires its exact one created token")); };
    crate::modifiers::attach_source(host, state, catalog, entry, *germ)?;
    Ok(())
}

#[allow(dead_code)]
pub fn create_predefined_ability_tokens(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32) -> Result<Vec<ObjectRef>, Error> {
    create_predefined_ability_tokens_with_flags(host, state, catalog, entry, definition, recipient, count, false, false, None)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_predefined_ability_tokens_with_flags(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<Vec<ObjectRef>, Error> {
    require_predefined_ability_token(catalog, definition)?;
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
    if count == 0 { return Ok(Vec::new()); }
    let controllers = host.token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() { return Ok(Vec::new()); }
    let mut created = Vec::new();
    for controller in controllers {
        created.extend(create_checked(host, state, catalog, entry, definition, controller, count, tapped, attacking, cleanup, false)?);
    }
    Ok(created)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_token_copy(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<Vec<ObjectRef>, Error> {
    create_token_copy_extended(host, state, catalog, entry, source, controller, count, tapped, attacking, cleanup, CopySpecOrigin::Target, None, &[], None)
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn create_token_copy_extended(
    host: &dyn EffectsPermanentsHost,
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
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "token copy creation requires catalog schema v6 or newer")); }
    let populate_cleanup = cleanup == Some(TokenCleanup::SacrificeCreatedGroupAtEndStep)
        && count == 1 && !tapped && !attacking && origin == CopySpecOrigin::Target
        && copy_exception.is_none() && temporary_keywords.is_empty() && keyword_duration.is_none()
        && entry.object.kind == StackKind::TriggeredAbility
        && matches!(entry.public_announcement.and_then(|id| host.event_at(state, id)).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller: seat, disclosure: Some(disclosure) }))
            if *stack == entry.id && *seat == controller && entry.object.source == Some(disclosure.source) && disclosure.program == entry.object.program)
        && matches!(entry.trigger_context, TriggerContext::ActualStep { event, turn, .. }
            if turn == state.turn_sequence() && matches!(host.event_at(state, event).map(|row| &row.kind),
                Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::BeginningCombat })) if *active == controller))
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(|ability|
            ability.is_combat_populate_cleanup() && ability.created_group_sacrifice_companion().and_then(|id| catalog.ability(&id)).is_some_and(|c| c.is_created_group_sacrifice()));
    validate_creation_flags(catalog, tapped, attacking, if populate_cleanup { None } else { cleanup })?;
    let (resolved_exception, eot_keywords) = resolve_copy_exception_and_keywords(copy_exception, temporary_keywords, keyword_duration)?;
    let plan = plan_token_copy(host, state, catalog, entry, source, origin, resolved_exception)?;
    if count == 0 { return Ok(Vec::new()); }
    let (card_types, subtypes) = match &plan {
        CopyPlan::BattlefieldPermanent { source: permanent, additional_type, .. } => {
            let (mut types, subs) = host.current_characteristics(state, catalog, *permanent)?.map(|f| (f.types, f.subtypes)).unwrap_or_default();
            if let Some(extra) = additional_type && !types.contains(extra) { types.push(*extra); }
            (types, subs)
        }
        CopyPlan::GraveyardCopiedForm(form) => {
            let (mut types, subs) = catalog.card(&form.definition).map(|d| (d.card_types.clone(), d.subtypes.clone())).unwrap_or_default();
            if let Some(extra) = form.additional_type && !types.contains(&extra) { types.push(extra); }
            (types, subs)
        }
    };
    let count = resolve_token_creation_count(host, state, catalog, controller, count, card_types, subtypes)?;
    if count == 0 { return Ok(Vec::new()); }
    let attacking_entry = if attacking { Some(resolve_attacking_entry_context(host, state, catalog, entry, controller)?) } else { None };
    let mut created = Vec::with_capacity(usize::try_from(count).unwrap_or(0));
    let mark_tapped = match &plan { CopyPlan::BattlefieldPermanent { .. } => false, CopyPlan::GraveyardCopiedForm(_) => tapped };
    for _ in 0..count {
        let token = match &plan {
            CopyPlan::BattlefieldPermanent { source: permanent, additional_type, exception } =>
                host.create_token_copy_of_permanent_with_exception(state, catalog, controller, controller, *permanent, tapped, *additional_type, exception.clone()).map_err(|e| effect_error(entry, e))?,
            CopyPlan::GraveyardCopiedForm(form) =>
                host.create_copied_token(state, catalog, controller, controller, form.clone()).map_err(|e| effect_error(entry, e))?,
        };
        created.push(token);
    }
    let created = finalize_created_tokens(host, state, catalog, entry, controller, created, mark_tapped, attacking_entry, cleanup, false)?;
    if let Some(keywords) = eot_keywords && !created.is_empty() {
        host.add_until_end_of_turn_set(state, catalog, &created, Modifier { granted_abilities: Vec::new(), power: 0, toughness: 0, keywords, remove_keywords: Vec::new(), protection: Vec::new() })?;
    }
    Ok(created)
}

pub fn copy_committed_graveyard_exiles(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], copies: GraveyardExileCopies) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let exception = copies.exception();
    let mut created = Vec::new();
    for arrival in arrivals.iter().filter(|a| a.destination == Zone::Exile) {
        let departure = host.departure(state, arrival.previous).filter(|r|
            r.event == arrival.event && r.arrival == arrival.object && r.destination == Zone::Exile
                && r.before.origin == Zone::Graveyard && r.before.is_physical_card()
                && entry.object.targets.contains(&Target::Object { object: arrival.previous }))
            .ok_or_else(|| invalid_state("token copy lost its committed graveyard departure"))?;
        let definition = catalog.card(&departure.before.definition).ok_or_else(|| invalid_state("exiled copy source is absent from the catalog"))?;
        let mut subtypes = definition.subtypes.clone();
        subtypes.retain(|s| host.is_non_creature_subtype(s));
        subtypes.extend(exception.set_creature_subtypes.iter().flatten().cloned());
        let count = resolve_token_creation_count(host, state, catalog, controller, 1, definition.card_types.clone(), subtypes)?;
        let form = CopiedTokenForm { definition: definition.id.clone(), source: arrival.object, additional_type: None, exception: Some(exception.clone()) };
        for _ in 0..count {
            created.push(host.create_copied_token(state, catalog, controller, controller, form.clone()).map_err(|e| effect_error(entry, e))?);
        }
    }
    let created = finalize_created_tokens(host, state, catalog, entry, controller, created, false, None, None, false)?;
    Ok(completed(!created.is_empty()))
}

pub fn populate_candidates(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Vec<ObjectRef>, Error> {
    let mut candidates = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out && c.controller == controller && c.kind.is_token()) {
        let reference = card.reference();
        if host.current_characteristics(state, catalog, reference)?.is_some_and(|f| f.has_type(CardType::Creature)) {
            candidates.push(reference);
        }
    }
    candidates.sort_unstable();
    Ok(candidates)
}

pub fn copy_populate_choice(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, chosen: ObjectRef) -> Result<EffectProgress, Error> {
    let cleanup = match operation {
        Operation::Populate => None,
        Operation::PopulateWithHasteAndCleanup => Some(TokenCleanup::SacrificeCreatedGroupAtEndStep),
        _ => return Err(invalid_state("populate choice lost its exact authored operation")),
    };
    let controller = entry.object.controller;
    if !populate_candidates(host, state, catalog, controller)?.contains(&chosen) {
        return Err(invalid_state("populate requires its current controlled creature token"));
    }
    let created = create_token_copy_extended(host, state, catalog, entry, chosen, controller, 1, false, false, cleanup, CopySpecOrigin::Target, None, &[], None)?;
    if cleanup.is_some() {
        for token in &created { host.add_zone_object_keywords(state, catalog, *token, vec![Keyword::Haste])?; }
    }
    Ok(completed(!created.is_empty()))
}

pub fn populate(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let candidates = populate_candidates(host, state, catalog, actor)?;
    match candidates.as_slice() {
        [] => Ok(completed(false)),
        [chosen] => copy_populate_choice(host, state, catalog, entry, operation, *chosen),
        _ => Ok(pending_effect(entry, PendingInstruction::PopulateChoice { actor, candidates, path: path.clone() })),
    }
}

#[allow(dead_code)]
pub fn investigate_sequential(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, clue_token: &CardId, count: &InvestigateCount) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "investigate_sequential requires catalog schema v6 or newer")); }
    let controller = entry.object.controller;
    let repetitions = match count {
        InvestigateCount::Amount { expr } => host.magnitude_amount(state, catalog, entry, expr)?,
        InvestigateCount::OpponentsWithLargerHands => {
            let controller_hand = state.objects_in(controller, Zone::Hand).len();
            let raw = state.players().iter().filter(|p| p.in_game && p.id != controller).filter(|p| state.objects_in(p.id, Zone::Hand).len() > controller_hand).count();
            u32::try_from(raw).map_err(|_| Error::new(ErrorCode::InvalidState, "investigate count overflow"))?
        }
        InvestigateCount::GoadedCreaturesThenClear => crate::goad::count_goaded_creatures(host, state, catalog, controller)?,
    };
    let mut created_any = false;
    for _ in 0..repetitions {
        let created = create_predefined_ability_tokens(host, state, catalog, entry, clue_token, None, 1)?;
        host.publish_investigation(state, catalog, controller, crate::cause(entry)).map_err(|e| effect_error(entry, e))?;
        if !created.is_empty() { created_any = true; }
    }
    if matches!(count, InvestigateCount::GoadedCreaturesThenClear) {
        created_any |= crate::goad::clear_controlled_creature_goads(host, state, catalog, entry)?;
    }
    Ok(completed(created_any))
}

pub fn amass(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, subtype: &str, path: &InstructionPath) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "amass requires catalog schema v6 or newer")); }
    if subtype.is_empty() || subtype.trim() != subtype { return Err(Error::new(ErrorCode::InvalidArtifact, "amass requires a non-empty trimmed creature subtype")); }
    let Some(source) = entry.object.source else { return Err(invalid_state("amass requires source provenance")); };
    let count = host.magnitude_amount(state, catalog, entry, amount)?;
    let controller = entry.object.controller;
    let armies = amass_options(host, state, catalog, controller)?;
    if armies.len() > 1 {
        return Ok(pending_effect(entry, PendingInstruction::AmassArmy { actor: controller, candidates: armies, path: path.clone() }));
    }
    let army = match armies.as_slice() {
        [] => {
            let token = host.create_synthetic_army_token(state, catalog, controller, controller, source, subtype.to_string()).map_err(|e| effect_error(entry, e))?;
            let created = finalize_created_tokens(host, state, catalog, entry, controller, vec![token], false, None, None, false)?;
            let [army] = created.as_slice() else { return Err(invalid_state("amass requires its exact one created Army token")); };
            *army
        }
        [army] => *army,
        _ => return Err(invalid_state("amass lost its unique Army choice")),
    };
    apply_amass_to_army(host, state, catalog, entry, army, count, subtype)
}

pub fn amass_options(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Vec<ObjectRef>, Error> {
    let permanent_refs: Vec<ObjectRef> = state.battlefield().filter(|c| !c.phased_out && c.controller == controller).map(|c| c.reference()).collect();
    let mut armies = Vec::new();
    for permanent in permanent_refs {
        if host.current_characteristics(state, catalog, permanent)?.is_some_and(|f|
            f.has_type(CardType::Creature) && (f.all_creature_types || f.subtypes.iter().any(|s| s.eq_ignore_ascii_case("army"))))
        {
            armies.push(permanent);
        }
    }
    armies.sort();
    Ok(armies)
}

pub fn apply_amass_to_army(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, army: ObjectRef, count: u32, subtype: &str) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let needs_subtype = host.current_characteristics(state, catalog, army)?.is_some_and(|f| !f.all_creature_types && !f.subtypes.iter().any(|s| s.eq_ignore_ascii_case(subtype)));
    if count > 0 {
        let prepared = host.prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
            object: army, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount: count, cause: crate::cause(entry),
        }], Some(controller)).map_err(|e| effect_error(entry, e))?;
        host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?;
    }
    if needs_subtype { host.add_creature_subtype_persistent(state, catalog, army, subtype.to_string())?; }
    Ok(completed(true))
}

pub fn execute_choose_myriad_token_destinations(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "myriad requires catalog schema v6 or newer")); }
    let Some(source) = entry.object.source else { return Err(invalid_state("myriad requires source provenance")); };
    let Some(combat_epoch) = host.beginning_combat_receipt(state) else { return Err(invalid_state("myriad token creation requires an active combat")); };
    if !matches!(state.scheduler.turn.step, Step::BeginningCombat | Step::DeclareAttackers | Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat) {
        return Err(invalid_state("myriad token creation requires an active combat step"));
    }
    let TriggerContext::Attack { recipient, .. } = entry.trigger_context else { return Err(invalid_state("myriad requires an attack trigger context")); };
    let actor = entry.object.controller;
    let excluded_defender = recipient.defending_player();
    let other_defenders: Vec<SeatId> = host.defending_players(state).into_iter().filter(|&s| s != actor && s != excluded_defender && state.player(s).is_ok_and(|p| p.in_game)).collect();
    if other_defenders.is_empty() { return Ok(completed(false)); }
    let plan = if let Some(live) = host.live_battlefield_source(state, entry) {
        plan_token_copy(host, state, catalog, entry, live, CopySpecOrigin::Source, None)?
    } else {
        let (definition, face_down, has_synthetic) = host.object_lki_copy_info(state, source).map_err(|e| effect_error(entry, e))?;
        if face_down { return Err(Error::new(ErrorCode::UnsupportedCapability, "myriad cannot copy a face-down departed source")); }
        if has_synthetic { return Err(Error::new(ErrorCode::UnsupportedCapability, "myriad cannot copy a synthetic Army token")); }
        let Some(arrival) = host.departure(state, source).map(|r| r.arrival) else {
            return Err(Error::new(ErrorCode::UnsupportedCapability, "myriad copying a departed source without a departure receipt requires State LKI token copy support"));
        };
        let is_admitted_card = state.object(arrival).is_ok_and(|c| matches!(c.zone, Zone::Graveyard | Zone::Exile) && c.kind == ObjectKind::Card && !c.face_down && c.definition == definition)
            && catalog.card(&definition).is_some_and(|d| !d.token && d.has_type(CardType::Creature));
        if !is_admitted_card { return Err(Error::new(ErrorCode::UnsupportedCapability, "myriad copying a departed source outside graveyard/exile requires State LKI token copy support")); }
        CopyPlan::GraveyardCopiedForm(CopiedTokenForm { definition, source: arrival, additional_type: None, exception: None })
    };
    let tapped = true;
    let cleanup = Some(TokenCleanup::ExileAtEndOfCombat);
    let mark_tapped = match &plan { CopyPlan::BattlefieldPermanent { .. } => false, CopyPlan::GraveyardCopiedForm(_) => tapped };
    let mut created_any = false;
    for defender in other_defenders {
        let token = match &plan {
            CopyPlan::BattlefieldPermanent { source: permanent, additional_type, exception } =>
                host.create_token_copy_of_permanent_with_exception(state, catalog, actor, actor, *permanent, tapped, *additional_type, exception.clone()).map_err(|e| effect_error(entry, e))?,
            CopyPlan::GraveyardCopiedForm(form) =>
                host.create_copied_token(state, catalog, actor, actor, form.clone()).map_err(|e| effect_error(entry, e))?,
        };
        let created = finalize_created_tokens(host, state, catalog, entry, actor, vec![token], mark_tapped, Some((combat_epoch, AttackRecipient::Player(defender))), cleanup, false)?;
        if !created.is_empty() { created_any = true; }
    }
    Ok(completed(created_any))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn validate_creation_flags_admits_token_cleanup_on_v6_and_rejects_v3() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn player_total_tokens_count_rad_and_strictly_lower_opponents_at_resolution() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn token_cleanup_due_turn_rolls_over_when_already_in_or_past_step() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn artifact_departure_damage_needs_a_single_source_leave_trigger() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn armor_derivative_requires_exact_color_enchantment_and_umbra_armor() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn grouped_wicked_role_uses_the_optional_announced_host_independently() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cursed_role_uses_the_source_incarnation_after_its_entry_trigger() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn role_creation_publishes_an_attached_modifier_and_rejects_a_noncreature() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn triggered_role_creation_publishes_an_attached_modifier_and_rejects_a_noncreature() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entry_x_cohort_publishes_both_groups_once_from_the_paid_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn distributed_tokens_publish_each_controllers_own_cohort_and_replay() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn schedule_token_cleanups_persists_valid_entries_and_executes_at_exact_step() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn announced_opponent_copies_skip_a_target_that_changes_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn grouped_attacking_token_count_applies_controller_replacements_before_choices() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn overloaded_copy_batch_checks_both_types_and_its_paired_normal_spell() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controlled_token_copies_publish_one_current_cohort_and_preserve_copy_sources() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn plan_graveyard_copy_accepts_source_exiled_from_graveyard_via_paid_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn copying_a_token_keeps_its_copy_exception_but_not_its_counters() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn plan_graveyard_copy_rejects_arbitrary_exiled_card_without_paid_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn self_death_token_base_uses_only_matching_departure_counters() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn dynamic_base_pt_tokens_distinct_persist_roundtrip_and_zero_dies_to_sba() {}

}
