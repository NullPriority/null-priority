use crate::AdmissionCatalog;
use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::instruction::UntapSnapshotScope;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, Operation, TargetRequirement, TriggerEvent,
};
use np_game_types::object::Zone;

pub(super) fn untap_snapshot(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    scope: &UntapSnapshotScope,
) -> bool {
    use np_program_mechanics::artifacts::instruction::{
        DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject, UntapSnapshotScope,
    };
    catalog.schema_version() >= 6
        && matches!(ability.kind, AbilityKind::Spell)
        && !ability.has_mode_shape()
        && target_groups.is_empty()
        && match scope {
            UntapSnapshotScope::AttackingCreatures => {
                targets.is_empty()
                    && matches!(instructions, [
                    Operation::CreateDamagePreventionShield { subject: DamagePreventionSubject::Any,
                        mode: DamagePreventionMode::All, damage_kind: DamagePreventionKind::Combat,
                        application_group: None, scope: None, aftermath: None },
                    freeze,
                ] if freeze == operation)
            }
            UntapSnapshotScope::TargetPlayerLands => {
                targets == [TargetRequirement::Player]
                    && instructions == std::slice::from_ref(operation)
            }
            UntapSnapshotScope::TargetOpponentCreaturesAndLands => {
                targets == [TargetRequirement::OpponentPlayer]
                    && instructions == std::slice::from_ref(operation)
            }
        }
}

pub(super) fn untap_tapped_entrant(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> bool {
    use np_program_mechanics::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use np_program_events::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        tapped: Some(true),
        ..Default::default()
    };
    catalog.schema_version() == 6
        && targets.is_empty()
        && target_groups.is_empty()
        && ability.costs.is_none()
        && instructions == std::slice::from_ref(operation)
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(&sub.timing, Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                token: None, mana_value_at_most: None, equipped: None,
            } if *predicate == expected || *predicate == (ObjectPredicate {
                types_all: vec![CardType::Land], ..expected.clone()
            })))
}
