//! Immutable conditional counter program contracts.


pub fn is_post_counter_power_tax(
    ability: &crate::artifacts::AbilityDefinition,
    groups: &[crate::artifacts::action_targets::TargetGroup],
) -> bool {
    use crate::artifacts::{AbilityKind, CardType, ControllerRelation, CounterKind, ObjectPredicate, Operation};
    use crate::artifacts::action_targets::TargetGroup;
    use crate::artifacts::quantity::{
        AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity, QueryReduction
    };
    use np_game_types::object::Zone;

    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape() && ability.targets.is_empty()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
        && groups == TargetGroup::creature_and_optional_counter_spell()
        && matches!(ability.instructions.as_slice(), [
            Operation::AddCountersAmount { target: 0, kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
            Operation::CounterUnlessPaidAmount { target: 1, result: None,
                amount: AmountExpr::PublicQuery {
                    read: ObjectRead::Current, quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield, reduction: QueryReduction::Maximum(EffectiveStat::Power),
                        predicate,
                    }
                },
            },
        ] if predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        })
}
