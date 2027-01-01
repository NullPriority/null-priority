//! Authenticate the ceiling against immutable casting or combat receipts.

use crate::game::artifacts::instruction::BoundedHandCastLimit;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{AbilityDefinition, AbilityKind, Operation};
use crate::game::events::{self, DamageTarget, EventId, EventKind, Timing};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

pub(crate) fn admits_parent(operation: &Operation, ability: &AbilityDefinition) -> bool {
    let Some(origin) = operation.bounded_cast_origin() else {
        return false;
    };
    let Operation::BoundedHandCast { limit, .. } = operation else {
        return false;
    };
    let timing = |predicate: fn(&Timing) -> bool| {
        matches!(&ability.kind,
        AbilityKind::Triggered { event } if matches!(event.subscriptions(), [sub]
            if sub.source == events::SourceRoster::Battlefield && predicate(&sub.timing)))
    };
    match (origin, limit) {
        (Zone::Command, _) => timing(|timing| {
            matches!(
                timing,
                Timing::SelfCombatDamage {
                    recipient: events::SelfCombatDamageRecipient::Player,
                    ..
                } | Timing::SelfDamageDealt {
                    recipient: events::DamageRecipientKind::Player,
                    combat: Some(true),
                    ..
                }
            )
        }),
        (
            Zone::Hand,
            BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
        ) => {
            matches!(ability.kind, AbilityKind::Spell)
                && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
        }
        (
            Zone::Hand,
            BoundedHandCastLimit::Amount(AmountExpr::Captured(
                BoundAmountRef::CommittedEventAmount,
            )),
        ) => timing(|timing| matches!(timing, Timing::EquippedCombatDamageToPlayer)),
        (Zone::Hand, _) => matches!(
            ability.kind,
            AbilityKind::Spell
                | AbilityKind::Triggered { .. }
                | AbilityKind::Activated { .. }
                | AbilityKind::GrantedEquip { .. }
        ),
        _ => false,
    }
}

pub(super) fn announced_bound(
    state: &State,
    announcement: EventId,
    operation: &Operation,
) -> Option<(Zone, u32)> {
    let origin = operation.bounded_cast_origin()?;
    if let Some(limit) = operation.bounded_hand_cast_limit() {
        return Some((origin, limit));
    }
    let parent = events::event_at(state, announcement)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        controller,
        disclosure: Some(source),
        ..
    }) = &parent.kind
    else {
        return None;
    };
    let cause = events::event_at(state, parent.cause?)?;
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

pub(super) fn equipped_damage_bound(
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

pub(super) fn live_bound(
    state: &State,
    entry: &StackEntry,
    operation: &Operation,
) -> Option<(Zone, u32)> {
    let bound = announced_bound(state, entry.public_announcement?, operation)?;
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
    use super::*;
    use crate::game::attachments::AttachedCombatObserver;
    use crate::game::events::DamageSource;
    use crate::game::state::ObjectId;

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
