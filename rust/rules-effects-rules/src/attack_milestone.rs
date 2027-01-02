//! Self-attack game win from the source counter total or public hand size.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::event_reads;
use crate::invalid_state;
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::events::{EventKind, TriggerContext};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::Error;

pub use np_card_program::vocabulary::attack_milestone::valid;

pub fn threshold_met(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    let TriggerContext::Attack {
        declaration,
        member,
        attacker,
        ..
    } = entry.trigger_context
    else {
        return Err(invalid_state("attack win has no declared attacker"));
    };
    if entry.object.source != Some(attacker)
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == declaration)
    {
        return Err(invalid_state(
            "attack win changed its original source or occurrence",
        ));
    }
    let Some(EventKind::Combat(CombatEvent::AttackersDeclared {
        declaration: Some(original),
        ..
    })) = event_reads::event_at(state, declaration).map(|row| &row.kind)
    else {
        return Err(invalid_state("attack win has no sealed declaration"));
    };
    if !original
        .members
        .get(member as usize)
        .is_some_and(|row| row.facts.reference == attacker)
    {
        return Err(invalid_state("attack win changed its declared member"));
    }
    if state.objects_in(entry.object.controller, Zone::Hand).len() >= 20 {
        return Ok(true);
    }
    let count = |counters: &std::collections::BTreeMap<String, u32>| {
        counters.values().copied().fold(0u32, u32::saturating_add)
    };
    let total = if let Ok(card) = state.object(attacker)
        && card.zone == Zone::Battlefield
    {
        count(&card.counters)
    } else if let Some(counters) = event_reads::departure_counters_before(state, attacker) {
        count(counters)
    } else if let Some(last) = state.tombstones.get(&attacker.id)
        && last.reference == attacker
    {
        count(&last.counters)
    } else {
        return Err(invalid_state("attack win lost attacker LKI counters"));
    };
    Ok(total >= 20)
}
