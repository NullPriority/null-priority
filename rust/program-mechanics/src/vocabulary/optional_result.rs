//! Immutable optional result program contracts.

use crate::artifacts::RecipientRef;
use crate::artifacts::instruction::Operation;
use crate::event_spec as events;

pub fn result_limit(ability: &crate::artifacts::AbilityDefinition) -> Option<&events::Subscription> {
    use crate::artifacts::AbilityKind;
    let AbilityKind::Triggered { event } = &ability.kind else { return None };
    event.subscriptions().iter().find(|sub| sub.limit == Some(events::UsageLimit::OncePerTurnOptionalResult))
}

pub fn valid_event_result(
    ability: &crate::artifacts::AbilityDefinition,
    subscription: &events::Subscription,
) -> bool {
    use crate::artifacts::{AbilityKind, CardType, ControllerRelation, CounterKind, ObjectPredicate, TriggerEvent};
    use crate::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::artifacts::trigger::{LifeDirection, PlayerRelation};
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing};
    use np_game_types::object::Zone;

    if !matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(one) }
        if one == subscription)
        || ability.has_mode_shape() || ability.costs.is_some() || !ability.targets.is_empty()
        || !ability.target_groups.is_empty() || subscription.source != SourceRoster::Battlefield
        || subscription.cardinality != Cardinality::EachMember || subscription.intervening.is_some()
    {
        return false;
    }
    let [Operation::OptionalControlled { optional }] = ability.instructions.as_slice() else { return false };
    if optional.actor != RecipientRef::Controller {
        return false;
    }
    let amount = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    let any = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let creature = ObjectPredicate { types_any: vec![CardType::Creature], ..any.clone() };
    let controlled_creature = ObjectPredicate {
        controller: ControllerRelation::ContextController, ..creature.clone()
    };
    match (&subscription.timing, optional.body.as_slice()) {
        (Timing::CounterPlaced { subject, predicate, counter, per_counter: false, threshold: None,
            actor_controller: true }, [Operation::DrawAmount { amount: count }]) =>
            counter.as_deref() == Some("+1/+1") && *count == amount
                && ((*subject == SubjectRelation::Source && *predicate == any)
                    || (*subject == SubjectRelation::Any && *predicate == controlled_creature)),
        (Timing::CounterPlaced { subject: SubjectRelation::Any, predicate, counter, per_counter: false,
            threshold: None, actor_controller: true },
            [Operation::GainLifeAmount { amount: count, recipient: RecipientRef::Controller }]) =>
            counter.as_deref() == Some("+1/+1") && *count == amount && *predicate == creature,
        (Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain },
            [Operation::PlaceCountersOnSetAmount { predicate, kind: CounterKind::PlusOnePlusOne,
                amount: count }]) => *count == amount && *predicate == (ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..any
                }),
        _ => false,
    }
}
