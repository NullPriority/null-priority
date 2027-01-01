//! Immutable counter placement program contracts.

use crate::artifacts::ObjectPredicate;
use crate::event_spec as events;
use np_game_types::object::Zone;

pub fn qualified_counter_attack_predicate(
    ability: &crate::artifacts::AbilityDefinition,
) -> Option<&ObjectPredicate> {
    use crate::artifacts::{AbilityKind, CardType};
    let AbilityKind::Triggered { event } = &ability.kind else { return None; };
    let [subscription] = event.subscriptions() else { return None; };
    let events::Timing::Attack { subject: events::AttackSubject::QualifiedBatch {
        predicate, controller_only: true,
    }} = &subscription.timing else { return None; };
    (subscription.source == events::SourceRoster::Battlefield
        && subscription.cardinality == events::Cardinality::OneOrMore
        && subscription.limit.is_none() && subscription.intervening.is_none()
        && predicate.subtypes_all.len() == 1
        && *predicate == (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            subtypes_all: predicate.subtypes_all.clone(), ..ObjectPredicate::default()
        })).then_some(predicate)
}
