//! Self-attack game win from the source counter total or public hand size.

use super::invalid_state;
use crate::game::artifacts::{AbilityDefinition, AbilityKind, Catalog, Operation, TriggerEvent};
use crate::game::combat::CombatEvent;
use crate::game::events::{
    self, AttackSubject, Cardinality, EventKind, SourceRoster, Subscription, Timing, TriggerContext,
};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(super) fn valid(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    catalog.schema_version() == 6
        && ability.instructions == [Operation::WinOnAttackTotals]
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && !ability.has_mode_shape()
        && ability.costs.is_none()
        && matches!(
            &ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked
                    | TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::Source
                        },
                        cardinality: Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }),
            }
        )
}

pub(super) fn threshold_met(state: &State, entry: &StackEntry) -> Result<bool, Error> {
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
    })) = events::event_at(state, declaration).map(|row| &row.kind)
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
    } else if let Some(counters) =
        events::departure(state, attacker).and_then(|row| row.counters_before())
    {
        count(counters)
    } else {
        count(&state.object_lki(attacker)?.counters)
    };
    Ok(total >= 20)
}
