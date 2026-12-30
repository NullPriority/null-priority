//! Create loadable derivative objects and publish their committed arrivals.

use super::effect_error;
use crate::game::artifacts::instruction::TokenCleanup;
use crate::game::artifacts::recipient::RecipientRef;
use crate::game::artifacts::{CardDefinition, CardId, CardType, Catalog};
use crate::game::combat::{
    self, AttackRecipient, AttackedPermanentKind, EnteringAttack, EntryAim,
};
use crate::game::events::{self, EventId};
use crate::game::scheduler::{self, StackEntry, Step};
use crate::game::state::{CopiedTokenForm, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Resolved CR 707.2 copy plan backed by state invariants accepted by
/// `state::object_forms::valid_synthetic_form`.
enum CopyPlan {
    BattlefieldPermanent {
        source: ObjectRef,
        additional_type: Option<CardType>,
    },
    GraveyardCopiedForm(CopiedTokenForm),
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
    let [subtype] = token_def.subtypes.as_slice() else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("token definition {definition} is not an exact predefined ability token"),
        ));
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

fn validate_creation_flags(
    catalog: &Catalog,
    tapped: bool,
    attacking: bool,
    cleanup: Option<TokenCleanup>,
) -> Result<(), Error> {
    if (tapped || attacking || cleanup.is_some()) && catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "tapped, attacking, or cleanup token creation flags require catalog schema v6 or newer",
        ));
    }
    if attacking && !tapped {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "entering the battlefield attacking without entering tapped is not supported by combat::aims::prepare_attacking_entry",
        ));
    }
    if let Some(cleanup) = cleanup {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "token cleanup {cleanup:?} requires a persisted cleanup-tag/delayed-trigger registry and scheduler end-of-combat/end-step execution"
            ),
        ));
    }
    Ok(())
}

fn attacking_aim_is_live(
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

fn plan_graveyard_copy(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    form: CopiedTokenForm,
) -> Result<CopyPlan, Error> {
    let origin = state
        .object(form.source)
        .map_err(|error| effect_error(entry, error))?;
    if origin.zone != Zone::Graveyard
        || origin.kind != ObjectKind::Card
        || origin.face_down
        || origin.definition != form.definition
        || !matches!(form.additional_type, None | Some(CardType::Artifact))
    {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "token copy source does not satisfy state::create_copied_token graveyard creature invariants",
        ));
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

fn plan_token_copy(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
) -> Result<CopyPlan, Error> {
    let card = state
        .object(source)
        .map_err(|error| effect_error(entry, error))?;
    if card.face_down {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copying a face-down object as a token requires a face-down copiable token form",
        ));
    }
    match card.zone {
        Zone::Graveyard => {
            if card.kind != ObjectKind::Card {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "graveyard token copy requires a card object",
                ));
            }
            let form = CopiedTokenForm {
                definition: card.definition.clone(),
                source,
                additional_type: None,
            };
            plan_graveyard_copy(state, catalog, entry, form)
        }
        Zone::Battlefield => {
            if card.phased_out {
                return Err(super::invalid_state(
                    "token copy source must be a phased-in battlefield permanent",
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
            if !definition.card_types.iter().any(|kind| {
                matches!(
                    kind,
                    CardType::Land
                        | CardType::Creature
                        | CardType::Artifact
                        | CardType::Enchantment
                        | CardType::Planeswalker
                        | CardType::Battle
                )
            }) {
                return Err(super::invalid_state(
                    "token copy source must be a permanent definition",
                ));
            }
            let additional_type = state
                .copied_token_form(source)
                .and_then(|form| form.additional_type);
            if !matches!(additional_type, None | Some(CardType::Artifact)) {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "battlefield token copy carries an unsupported additional card type",
                ));
            }
            Ok(CopyPlan::BattlefieldPermanent {
                source,
                additional_type,
            })
        }
        _ => Err(super::invalid_state(
            "token copy target must be on the battlefield or in a graveyard",
        )),
    }
}

fn finalize_created_tokens(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    created: Vec<ObjectRef>,
    mark_tapped: bool,
    attacking_entry: Option<(EventId, AttackRecipient)>,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    if created.is_empty() {
        return Ok(Vec::new());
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
    // Commit the complete group before any of its entry facts are observed.
    let arrival_events = if catalog.schema_version() >= 5 {
        events::publish_created_token_entries(state, catalog, actor, &created)
            .map_err(|error| effect_error(entry, error))?
    } else {
        events::publish_token_entries(state, catalog, &created)
            .map_err(|error| effect_error(entry, error))?
    };
    if let Some((combat_epoch, aim)) = attacking_entry {
        if arrival_events.len() != created.len() {
            return Err(super::invalid_state(
                "attacking token entry publication count mismatch",
            ));
        }
        for (&arrival, &arrival_event) in created.iter().zip(arrival_events.iter()) {
            combat::commit_attacking_entry(
                state,
                catalog,
                EnteringAttack {
                    controller: actor,
                    arrival,
                    arrival_event,
                    combat: combat_epoch,
                    aim: EntryAim::Chosen(aim),
                },
            )?;
        }
    }
    Ok(created)
}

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
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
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
        created.push(
            state
                .create_token(definition.clone(), actor)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    finalize_created_tokens(
        state,
        catalog,
        entry,
        actor,
        created,
        tapped,
        attacking_entry,
        attack_this_combat,
    )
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
    require_token(catalog, definition)?;
    create_checked(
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
    let Some(controller) = super::batch::token_controller(state, catalog, entry, recipient)? else {
        return Ok(Vec::new());
    };
    create_checked(
        state, catalog, entry, definition, controller, count, tapped, attacking, cleanup, false,
    )
}

/// Create token copies of an exact battlefield permanent or graveyard creature
/// card (CR 707.2) through the shared token-creation pipeline.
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
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "token copy creation requires catalog schema v6 or newer",
        ));
    }
    validate_creation_flags(catalog, tapped, attacking, cleanup)?;
    let plan = plan_token_copy(state, catalog, entry, source)?;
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
            } => state
                .create_token_copy_of_permanent(
                    catalog,
                    controller,
                    controller,
                    *permanent,
                    tapped,
                    *additional_type,
                )
                .map_err(|error| effect_error(entry, error))?,
            CopyPlan::GraveyardCopiedForm(form) => state
                .create_copied_token(catalog, controller, controller, form.clone())
                .map_err(|error| effect_error(entry, error))?,
        };
        created.push(token);
    }
    finalize_created_tokens(
        state,
        catalog,
        entry,
        controller,
        created,
        mark_tapped,
        attacking_entry,
        false,
    )
}
