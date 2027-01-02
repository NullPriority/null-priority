//! Immutable death combat program contracts.

pub fn is_reflexive_own_death_power(
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::instruction::OptionalPaymentCost;
    use crate::artifacts::{
        AbilityKind, Operation, RecipientRef, TargetRequirement,
    };
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let AbilityKind::Triggered { event } = &ability.kind else {
        return false;
    };
    let self_death = matches!(event.subscriptions(), [sub]
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(sub.timing, Timing::Zone {
                transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
            } | Timing::ZoneFiltered { transition: ZoneTiming::Dies, subject: SubjectRelation::Source, .. }));
    self_death
        && !ability.has_mode_shape()
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergy { amount: 3 },
                mandatory: false, then_body, else_body,
            },
        ] if else_body.is_empty() && matches!(then_body.as_slice(), [
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller, targets, target_groups, body,
                target_schema_present: true, paid_x_binding: false, ..
            },
        ] if targets == &[TargetRequirement::AnyTarget] && target_groups.is_empty()
            && body == &[Operation::ReflexiveOwnDeathPowerDamage { target: 0 }]))
}
