use crate::{AdmissionCatalog, invalid_artifact, predicates::battlefield_only};
use np_program_mechanics::vocabulary::activation::stack_activation;
use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CardType, HandSelection, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement, TriggerEvent,
};
use np_program_events::event_spec as events;
use np_game_types::{object::Zone, error::Error};

pub(super) fn exile_hands_and_graveyards(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    source: bool,
    include_artifacts_creatures_and_lands: &bool,
) -> bool {
    catalog.schema_version() >= 6
        && source
        && targets.is_empty()
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && if *include_artifacts_creatures_and_lands {
            instructions == std::slice::from_ref(operation)
        } else {
            matches!(instructions, [Operation::MovePublicZoneSet {
                selection: np_program_mechanics::artifacts::instruction::PublicZoneSelection::Filtered {
                    origin: Zone::Battlefield, destination: Zone::Exile, predicate, ..
                },
            }, mixed, Operation::SetLifeTotal {
                recipient: RecipientRef::AllPlayers,
                value: np_program_mechanics::artifacts::instruction::SetLifeTotalValue::Fixed(1),
            }]
                if mixed == operation && *predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                })
        }
}

pub(super) fn set_target_basic_land_type(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> bool {
    let temporary_activation =
        stack_activation(&ability.kind) && instructions == std::slice::from_ref(operation);
    let self_death = matches!(&ability.kind, AbilityKind::Triggered { event }
    if matches!(event.subscriptions(), [sub]
        if sub.source == events::SourceRoster::Battlefield
            && sub.cardinality == events::Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(sub.timing, events::Timing::Zone {
                transition: events::ZoneTiming::Dies, subject: events::SubjectRelation::Source, ..
            } | events::Timing::ZoneFiltered {
                transition: events::ZoneTiming::Dies, subject: events::SubjectRelation::Source, ..
            })))
        && matches!(instructions, [first @ Operation::SetTargetBasicLandType {
            target: 0, basic: np_program_mechanics::artifacts::entry::BasicLandType::Swamp,
            duration: np_program_ir::layer_spec::Duration::ZoneObject,
        }, Operation::ExileDeathArrivals] if first == operation);
    use np_program_mechanics::artifacts::entry::BasicLandType;
    use np_program_ir::layer_spec::Duration;
    let bound_land_change = match (&ability.kind, operation, instructions) {
        (AbilityKind::Triggered { event }, Operation::SetTargetBasicLandType {
            target: 0, basic: BasicLandType::Island, duration: Duration::UntilSourceLeaves,
        }, [change]) if change == operation => matches!(event.subscriptions(), [sub]
            if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && sub.timing == events::Timing::KickedEntry
                && sub.limit.is_none() && sub.intervening.is_none()),
        (AbilityKind::Triggered { event }, Operation::SetTargetBasicLandType {
            target: 0, basic: BasicLandType::Plains, duration: Duration::UntilSourceBattlefieldExit,
        }, [Operation::OptionalControlled { optional }])
            if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation) =>
            matches!(event.subscriptions(), [sub]
                if sub.source == events::SourceRoster::Battlefield
                    && sub.cardinality == events::Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && sub.timing == (events::Timing::SelfCombatDamage {
                        recipient: events::SelfCombatDamageRecipient::Player, opponents_only: false,
                    })),
        _ => false,
    };
    let source_duration = matches!(operation, Operation::SetTargetBasicLandType {
        duration: Duration::UntilSourceLeaves | Duration::UntilSourceBattlefieldExit, ..
    });
    catalog.schema_version() >= 6
        && (if source_duration { bound_land_change } else { temporary_activation || self_death })
        && !ability.has_mode_shape()
        && target_groups.is_empty()
        && matches!(targets,[TargetRequirement::Object {predicate}]
            if battlefield_only(predicate) && (predicate.types_any == [CardType::Land]
                || predicate.types_all.contains(&CardType::Land)))
}

pub(super) fn draw_then_put_from_hand(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    instruction: &HandSelection,
) -> bool {
    let entry = matches!(
        instruction,
        np_program_mechanics::artifacts::HandSelection::PutLandWithSubtypeLife { .. }
    );
    catalog.schema_version() == 6
        && targets.is_empty()
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && matches!(instructions, [Operation::Draw { amount: 1 }, choice] if choice == operation)
        && matches!(&ability.kind, AbilityKind::Triggered { event }
        if (entry && matches!(event, TriggerEvent::SelfEnteredBattlefield))
        || matches!(event.subscriptions(), [sub]
            if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && match sub.timing {
                    events::Timing::Zone { subject: events::SubjectRelation::Source,
                        transition: events::ZoneTiming::Enter, .. } if entry => true,
                    events::Timing::Zone { subject: events::SubjectRelation::Source,
                        transition: events::ZoneTiming::Leave, .. } if !entry => true,
                    _ => false,
                }))
}

pub(super) fn destruction_followup(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    source: bool,
) -> Result<(), Error> {
    if let Operation::DestroyAllWithFollowup {
        batch, scope,
        followup: np_program_mechanics::artifacts::instruction::DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness,
    } = operation
    {
        use np_program_mechanics::artifacts::{CardType, ObjectPredicate};
        use np_program_mechanics::artifacts::recipient::RegenerationPolicy;
        use np_program_events::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
        use np_game_types::object::Zone;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let self_entry = matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source, .. })));
        if catalog.schema_version() == 6 && self_entry && target_groups.is_empty()
            && !ability.has_mode_shape()
            && *scope == expected
            && matches!(targets, [TargetRequirement::Object { predicate }]
                if *predicate == (ObjectPredicate { exclude_source: true, ..expected }))
            && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
            && batch.regeneration == RegenerationPolicy::Allowed
            && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation))
        {
            return Ok(());
        }
        return Err(invalid_artifact("destruction toughness requires its optional self-entry destruction of another creature"));
    }
    if let Operation::DestroyAllWithFollowup {
        batch,
        scope,
        followup,
    } = operation
        && matches!(batch.recipients, RecipientRef::AnnouncedTarget { .. })
    {
        use np_program_mechanics::artifacts::instruction::DestroyAllFollowup;
        use np_program_mechanics::artifacts::recipient::RegenerationPolicy;
        use np_program_mechanics::artifacts::{CardType, ObjectPredicate};
        let expected_target = ObjectPredicate {
            zones: vec![np_game_types::object::Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Land],
            ..ObjectPredicate::default()
        };
        let expected_scope = ObjectPredicate {
            zones: vec![np_game_types::object::Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        if catalog.schema_version() < 6
            || !source
            || ability.has_mode_shape()
            || !target_groups.is_empty()
            || instructions != std::slice::from_ref(operation)
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if matches!(predicate.types_any.as_slice(), [CardType::Land, CardType::Artifact] | [CardType::Artifact, CardType::Land])
                    && predicate == &ObjectPredicate { types_any: predicate.types_any.clone(), ..expected_target })
            || batch.recipients != (RecipientRef::AnnouncedTarget { slot: 0 })
            || batch.regeneration != RegenerationPolicy::Allowed
            || scope != &expected_scope
            || !matches!(followup, DestroyAllFollowup::CreateTokenPerDestroyed { token, tapped: false }
                if catalog.token(token).is_some_and(|definition|
                    definition.card_types == [CardType::Artifact]
                    && definition.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("treasure"))))
        {
            return Err(invalid_artifact(
                "targeted destruction followup needs the exact artifact result and Treasure",
            ));
        }
    }
    if let Operation::DestroyAllWithFollowup {
        batch,
        scope,
        followup,
    } = operation
        && let RecipientRef::BattlefieldControlledByTarget { slot, predicate } = &batch.recipients
    {
        use np_program_mechanics::artifacts::instruction::DestroyAllFollowup;
        if catalog.schema_version() < 6
            || !source
            || ability.has_mode_shape()
            || targets != [TargetRequirement::OpponentPlayer]
            || !target_groups.is_empty()
            || instructions != std::slice::from_ref(operation)
            || *slot != 0
            || predicate != scope
            || !matches!(followup, DestroyAllFollowup::LoseLifePerDestroyed { .. })
        {
            return Err(invalid_artifact(
                "targeted destruction followup requires exact opponent cohort and actor life loss",
            ));
        }
    }
    Ok(())
}
