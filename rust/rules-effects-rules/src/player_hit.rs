//! Resolution access to the exact published damage receipt.

use crate::event_reads;
use crate::invalid_state;
use np_rules_state_data::events::{DamageTarget, EventKind, TriggerContext};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::Error;

pub fn player_hit(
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
    }) = event_reads::event_at(state, event).map(|row| &row.kind)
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

pub fn grouped_player_hit(
    state: &State,
    entry: &StackEntry,
    validate_hit: impl FnOnce(&State, np_rules_state_data::events::EventId, SeatId, SeatId) -> Result<bool, Error>,
) -> Result<SeatId, Error> {
    let TriggerContext::CombatHits { event, recipient } = entry.trigger_context else {
        return Err(invalid_state("grouped combat result lost its player hit"));
    };
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.object.targets.is_empty()
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || !validate_hit(state, event, entry.object.controller, recipient)?
    {
        return Err(invalid_state(
            "grouped combat result changed its receipt or player",
        ));
    }
    Ok(recipient)
}

pub fn received_combat_hit(
    state: &State,
    entry: &StackEntry,
    read_received: impl FnOnce(
        &State,
        np_rules_state_data::events::EventId,
        ObjectRef,
    ) -> Result<(SeatId, u32), Error>,
) -> Result<(SeatId, u32), Error> {
    let TriggerContext::CombatHits { event, recipient } = entry.trigger_context else {
        return Err(invalid_state(
            "received combat life lost its damage receipt",
        ));
    };
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("received combat life lost its struck source"))?;
    let (attacker, amount) = read_received(state, event, source)?;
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
    Ok((attacker, amount))
}
