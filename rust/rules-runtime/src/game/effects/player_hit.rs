//! Resolution access to the exact published damage receipt.
use super::invalid_state;
use crate::game::events::{self, DamageTarget, EventKind, TriggerContext};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::Error;

pub(super) fn player_hit(
    state: &State,
    entry: &StackEntry,
    self_combat: bool,
) -> Result<(ObjectRef, SeatId), Error> {
    let TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state(
            "player damage result requires a committed damage context",
        ));
    };
    let Some(EventKind::Damage {
        source,
        target: DamageTarget::Player(seat),
        dealt: 1..,
        combat,
        ..
    }) = events::event_at(state, event).map(|row| &row.kind)
    else {
        return Err(invalid_state(
            "player damage result lacks a positive player hit",
        ));
    };
    let dealer = source
        .object
        .ok_or_else(|| invalid_state("player damage result lost its original dealer"))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || if self_combat {
            !combat || entry.object.source != Some(dealer)
        } else {
            *seat != entry.object.controller
        }
    {
        return Err(invalid_state(
            "player damage result changed its actor or exact hit cause",
        ));
    }
    Ok((dealer, *seat))
}

pub(super) fn grouped_player_hit(state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
    let TriggerContext::CombatHits { event, recipient } = entry.trigger_context else {
        return Err(invalid_state("grouped combat result lost its player hit"));
    };
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || !events::controlled_player_hit(state, event, entry.object.controller, recipient)
            .map_err(|error| super::effect_error(entry, error))?
    {
        return Err(invalid_state(
            "grouped combat result changed its receipt or player",
        ));
    }
    Ok(recipient)
}

pub(super) fn resolve_received_combat_life(
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    entry: &StackEntry,
    controller_gains: bool,
) -> Result<super::EffectProgress, Error> {
    use super::{cause, completed, effect_error};
    let TriggerContext::CombatHits { event, recipient } = entry.trigger_context else {
        return Err(invalid_state(
            "received combat life lost its damage receipt",
        ));
    };
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("received combat life lost its struck source"))?;
    let (attacker, amount) = events::received_combat_damage(state, event, source)
        .map_err(|error| effect_error(entry, error))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || attacker != recipient
        || amount == 0
    {
        return Err(invalid_state(
            "received combat life changed its damage source or attacking player",
        ));
    }
    let attribution = super::bindings::source_facts(state, catalog, entry)?;
    if controller_gains {
        events::apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: vec![],
                gain: events::LifeGainPlan::Fixed {
                    seat: entry.object.controller,
                    amount,
                },
                source: attribution,
                cause: cause(entry),
            },
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    }
    if !state.player(attacker)?.in_game {
        return Ok(completed(false));
    }
    events::lose_life(state, catalog, attacker, amount, attribution, cause(entry))
        .map(|loss| completed(loss.is_some()))
        .map_err(|error| effect_error(entry, error))
}
