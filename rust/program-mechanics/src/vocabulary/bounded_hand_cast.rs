//! Immutable bounded hand cast program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::Operation;
use crate::artifacts::instruction::BoundedHandCastLimit;
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::quantity::BoundAmountRef;
use crate::event_spec as events;
use crate::event_spec::Timing;
use np_game_types::object::Zone;

pub fn is_unbounded_instant_or_sorcery(operation: &Operation) -> bool {
    use crate::artifacts::CardType;
    matches!(operation, Operation::BoundedHandCast {
        origin: crate::artifacts::instruction::BoundedHandCastOrigin::ControllerHand,
        limit: BoundedHandCastLimit::None,
        types_any, exclude_land: true, or_put_land_onto_battlefield: false,
    } if *types_any == [CardType::Instant, CardType::Sorcery])
}

pub fn admits_parent(operation: &Operation, ability: &AbilityDefinition) -> bool {
    if is_unbounded_instant_or_sorcery(operation) {
        return matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == events::SourceRoster::Battlefield
                    && sub.cardinality == events::Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(sub.timing, Timing::Attack { subject: events::AttackSubject::Source })))
            && ability.targets.is_empty() && ability.target_groups.is_empty()
            && !ability.has_mode_shape()
            && ability.instructions.as_slice() == std::slice::from_ref(operation);
    }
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
