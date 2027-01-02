//! Authenticate the ceiling against immutable casting or combat receipts.

use crate::event_reads;
use np_card_program::artifacts::instruction::BoundedHandCastLimit;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::{AbilityDefinition, AbilityKind, Operation};
use np_rules_state_data::events::{DamageTarget, EventId, EventKind, TriggerContext};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};

use np_card_program::vocabulary::bounded_hand_cast::is_unbounded_instant_or_sorcery;

pub use np_card_program::vocabulary::bounded_hand_cast::admits_parent;

pub fn announced_bound(
    state: &State,
    announcement: EventId,
    operation: &Operation,
) -> Option<(Zone, u32)> {
    let origin = operation.bounded_cast_origin()?;
    if is_unbounded_instant_or_sorcery(operation) {
        let parent = event_reads::event_at(state, announcement)?;
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            controller, disclosure: Some(source), ..
        }) = &parent.kind else { return None };
        let cause = event_reads::event_at(state, parent.cause?)?;
        let EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
            declaration: Some(batch), ..
        }) = &cause.kind else { return None };
        return batch.members.iter().any(|row| {
            row.facts.reference == source.source && row.facts.controller == *controller
        }).then_some((origin, u32::MAX));
    }
    if let Some(limit) = operation.bounded_hand_cast_limit() {
        return Some((origin, limit));
    }
    let parent = event_reads::event_at(state, announcement)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        controller,
        disclosure: Some(source),
        ..
    }) = &parent.kind
    else {
        return None;
    };
    let cause = event_reads::event_at(state, parent.cause?)?;
    let Operation::BoundedHandCast { limit, .. } = operation else {
        return None;
    };
    match (&cause.kind, origin, limit) {
        (
            EventKind::SpellCast {
                seat,
                source: spell,
                ability,
                announced_x: Some(x),
                ..
            },
            Zone::Hand,
            BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
        ) if seat == controller
            && *spell == source.source
            && source.program.ability.as_ref() == Some(ability) =>
        {
            Some((origin, *x))
        }
        (
            EventKind::Damage {
                source: damage,
                target: DamageTarget::Player(_),
                combat: true,
                dealt: 1..,
                ..
            },
            Zone::Command,
            BoundedHandCastLimit::None,
        ) if damage.object == Some(source.source) && damage.controller == *controller => {
            Some((origin, u32::MAX))
        }
        (
            event,
            Zone::Hand,
            BoundedHandCastLimit::Amount(AmountExpr::Captured(
                BoundAmountRef::CommittedEventAmount,
            )),
        ) => equipped_damage_bound(event, source.source, *controller).map(|dealt| (origin, dealt)),
        _ => None,
    }
}

pub fn equipped_damage_bound(
    kind: &EventKind,
    source: ObjectRef,
    controller: SeatId,
) -> Option<u32> {
    let EventKind::Damage {
        source: damage,
        target: DamageTarget::Player(_),
        combat: true,
        dealt,
        equipment,
        ..
    } = kind
    else {
        return None;
    };
    (*dealt > 0
        && equipment.iter().any(|observer| {
            observer.equipment == source
                && observer.controller == controller
                && damage.object == Some(observer.wearer)
        }))
    .then_some(*dealt)
}

pub fn live_bound(
    state: &State,
    entry: &StackEntry,
    operation: &Operation,
) -> Option<(Zone, u32)> {
    let bound = announced_bound(state, entry.public_announcement?, operation)?;
    if is_unbounded_instant_or_sorcery(operation) {
        let TriggerContext::Attack { declaration, member, attacker, recipient } =
            entry.trigger_context else { return None };
        if entry.object.source != Some(attacker)
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration)
        {
            return None;
        }
        let cause = event_reads::event_at(state, declaration)?;
        let EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
            declaration: Some(batch), ..
        }) = &cause.kind else { return None };
        let row = batch.members.get(member as usize)?;
        if row.facts.reference != attacker || row.recipient != recipient
            || row.facts.controller != entry.object.controller
        {
            return None;
        }
    }
    if let Operation::BoundedHandCast {
        limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
        ..
    } = operation
        && entry
            .paid_cost
            .as_ref()
            .and_then(|paid| paid.declaration.announced_x)
            != Some(bound.1)
    {
        return None;
    }
    Some(bound)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::attachments::AttachedCombatObserver;
    use np_rules_state_data::events::DamageSource;
    use np_rules_state_data::state::ObjectId;

    #[test]
    fn bounded_equipped_ceiling_uses_damage_dealt_and_exact_wearer_receipt() {
        let actor = SeatId(0);
        let other = SeatId(1);
        let equipment = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let wearer = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let mut event = EventKind::Damage {
            source: DamageSource {
                object: Some(wearer),
                controller: other,
                keywords: Default::default(),
                colors: Default::default(),
                protection_creature: Some(true),
            },
            target: DamageTarget::Player(other),
            attempted: 5,
            dealt: 3,
            combat: true,
            assigned_target: None,
            combat_source: None,
            affected: None,
            equipment: vec![AttachedCombatObserver {
                equipment,
                controller: actor,
                wearer,
                timestamp: 7,
            }],
        };
        assert_eq!(equipped_damage_bound(&event, equipment, actor), Some(3));
        assert_eq!(equipped_damage_bound(&event, equipment, other), None);
        assert_eq!(
            equipped_damage_bound(
                &event,
                ObjectRef {
                    incarnation: 2,
                    ..equipment
                },
                actor
            ),
            None
        );
        let EventKind::Damage {
            equipment: observers,
            ..
        } = &mut event
        else {
            unreachable!()
        };
        observers[0].wearer.incarnation += 1;
        assert_eq!(equipped_damage_bound(&event, equipment, actor), None);
    }
}
