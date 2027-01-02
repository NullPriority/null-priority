use crate::AdmissionCatalog;
use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ObjectPredicate, Operation, TargetRequirement,
    TriggerEvent,
};
use np_program_events::event_spec as events;
use np_game_types::object::Zone;

pub(super) fn adjust_target_counter_kinds(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
) -> bool {
    catalog.schema_version() == 6
        && !ability.has_mode_shape()
        && ability.costs.is_none()
        && instructions == [Operation::AdjustTargetCounterKinds]
        && matches!(&ability.kind, AbilityKind::Triggered { event }
        if matches!(event, TriggerEvent::SelfEnteredBattlefield)
            || matches!(event, TriggerEvent::Subscription(sub)
                if sub.source == events::SourceRoster::Battlefield
                    && sub.cardinality == events::Cardinality::EachMember
                    && sub.intervening.is_none() && sub.limit.is_none()
                    && matches!(sub.timing, events::Timing::Zone {
                        transition: events::ZoneTiming::Enter,
                        subject: events::SubjectRelation::Source, ..
                    })))
        && target_groups.is_empty()
        && matches!(targets, [TargetRequirement::Object { predicate }]
        if *predicate == ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        })
}

pub(super) fn modal_time_counter_adjustment(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    source: bool,
) -> bool {
    use np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    let valid = |mode: &np_program_mechanics::artifacts::ModeDefinition, add, battlefield| {
        mode.target_groups.is_empty()
            && mode.targets == [TargetRequirement::PermanentOrSuspended { battlefield }]
            && mode.instructions == [Operation::AdjustTargetTimeCountersWithX { add }]
    };
    catalog.schema_version() == 6
        && source
        && !ability.allow_repeat_modes
        && ability.effective_mode_bounds() == Some((1, 1))
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && ability.instructions.is_empty()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
        && matches!(ability.modes.as_slice(), [remove, add]
            if valid(remove, false, Branch::AnyPermanent)
                && valid(add, true, Branch::PermanentWithTimeCounter))
}
