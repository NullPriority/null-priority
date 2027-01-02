use crate::{AdmissionCatalog, invalid_artifact};
use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ControllerRelation, CounterKind,
    ObjectPredicate, Operation, RecipientRef, TargetRequirement, TriggerEvent,
};
use np_program_events::event_spec as events;
use np_game_types::{object::Zone, error::Error};

pub(super) fn attached_player_attack_reward(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    instructions: &[Operation],
) -> bool {
    use np_program_mechanics::artifacts::attachment::PlayerEnchant;
    catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
        && instructions == ability.instructions
        && catalog.face_for_ability(&ability.id).and_then(|face| face.aura_enchant)
            .is_some_and(|enchant| enchant.player == Some(PlayerEnchant::Any))
        && np_program_mechanics::vocabulary::attachment_events::attached_player_attack_reward(ability).is_some()
}

pub(super) fn draw_after_attacking_creature_death(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    otherwise_damage: &u32,
) -> bool {
    use np_program_events::event_spec::death_observers::{DiesControllerRelation, DiesObserverFilter};
    let filter = DiesObserverFilter {
        require_creature: true,
        exclude_self: true,
        controller: DiesControllerRelation::SourceController,
        ..Default::default()
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..Default::default()
    };
    catalog.schema_version() == 6
        && targets.is_empty()
        && target_groups.is_empty()
        && instructions == std::slice::from_ref(operation)
        && !ability.has_mode_shape()
        && *otherwise_damage > 0
        && matches!(&ability.kind, AbilityKind::Triggered { event }
        if matches!(event, TriggerEvent::DiesObserverFiltered {
            source: events::SourceRoster::Battlefield, filter: actual, intervening: None,
        } if *actual == filter)
        || matches!(event.subscriptions(), [sub]
            if sub.cardinality == events::Cardinality::EachMember
                && sub.source == events::SourceRoster::Battlefield
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(&sub.timing, events::Timing::Zone {
                    transition: events::ZoneTiming::Dies,
                    subject: events::SubjectRelation::Other,
                    predicate: actual, token: None, mana_value_at_most: None, equipped: None,
                } if *actual == predicate || *actual == (ObjectPredicate {
                    types_any: vec![CardType::Creature], types_all: Vec::new(), ..predicate
                }))))
}

pub(super) fn combat_participant_damage(
    ability: &AbilityDefinition,
    amount: &u32,
    single_occurrence_result: &impl Fn() -> bool,
) -> bool {
    let closed = |sub: &events::Subscription| {
        sub.source == events::SourceRoster::Battlefield
            && sub.cardinality == events::Cardinality::EachMember
            && sub.limit.is_none()
            && sub.intervening.is_none()
    };
    let attack = |sub: &events::Subscription| {
        closed(sub)
            && matches!(&sub.timing, events::Timing::Attack {
                subject: events::AttackSubject::QualifiedBatch { predicate, controller_only: false },
            } if predicate == &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })
    };
    *amount > 0
        && single_occurrence_result()
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event, TriggerEvent::Subscription(sub) if attack(sub))
                || matches!(event, TriggerEvent::Subscriptions(subs) if
                    matches!(subs.as_slice(), [attacker, blocker] if attack(attacker)
                        && closed(blocker)
                        && matches!(blocker.timing, events::Timing::Block { subject: events::BlockSubject::Any }))))
}

pub(super) fn defending_player_creature_modifier(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    predicate: &ObjectPredicate,
) -> bool {
    use np_program_mechanics::artifacts::{
        CardType, ControllerRelation, ControllerSeatBinding, ObjectPredicate,
    };
    use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Timing};
    use np_game_types::object::Zone;
    let attacker = match &ability.kind {
        AbilityKind::Triggered { event: TriggerEvent::SelfAttacked } => Some(&AttackSubject::Source),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } if subscription.source == SourceRoster::Battlefield
            && subscription.cardinality == Cardinality::EachMember
            && subscription.limit.is_none()
            && subscription.intervening.is_none() =>
        {
            match &subscription.timing {
                Timing::Attack { subject } => Some(subject),
                _ => None,
            }
        }
        _ => None,
    };
    catalog.schema_version() >= 6
        && !ability.has_mode_shape()
        && targets.is_empty()
        && target_groups.is_empty()
        && instructions == std::slice::from_ref(operation)
        && *predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
                ..ObjectPredicate::default()
            })
        && match (operation, attacker) {
            (
                Operation::SetPublicTapState {
                    tapped: false,
                    exclude_source: false,
                    target_player: None,
                    ..
                },
                Some(AttackSubject::Source),
            ) => true,
            (
                Operation::ModifySelection { modifier, .. },
                Some(AttackSubject::QualifiedControlled { predicate: cohort }),
            ) => {
                *cohort
                    == (ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        subtypes_any: vec!["dragon".into()],
                        ..ObjectPredicate::default()
                    })
                    && *modifier
                        == np_program_ir::layer_spec::Modifier {
                            power: -1,
                            toughness: -1,
                            ..Default::default()
                        }
            }
            _ => false,
        }
}

pub(super) fn combat_hit_land_tap(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
) -> bool {
    use np_program_events::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    catalog.schema_version() >= 6
        && targets.is_empty()
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && instructions == Operation::combat_hit_land_tap_body().as_slice()
        && matches!(
            &ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ControlledCombatDamageToPlayer {
                        excluded_subtype: None,
                        required_subtype: None
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                })
            }
        )
}

pub(super) fn attack_subject_damage(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> bool {
    use np_program_mechanics::artifacts::object_predicate::{ObjectStatePredicate, PowerBound};
    let expected_goad = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        state_predicate: Some(ObjectStatePredicate {
            goaded: Some(true),
            ..Default::default()
        }),
        ..Default::default()
    };
    let expected_low_power = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        power: Some(PowerBound::AtMost(1)),
        ..Default::default()
    };
    catalog.schema_version() >= 6
        && targets.is_empty()
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && instructions == std::slice::from_ref(operation)
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == events::SourceRoster::Battlefield
            && sub.cardinality == events::Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && match (operation, &sub.timing) {
                (Operation::GoadedAttackerDamagesItsController, events::Timing::Attack {
                    subject: events::AttackSubject::QualifiedBatch { predicate, controller_only: false },
                }) => *predicate == expected_goad,
                (Operation::DamageAttackedPlayerOrPlaneswalker, events::Timing::Attack {
                    subject: events::AttackSubject::QualifiedControlled { predicate },
                }) => *predicate == expected_low_power,
                _ => false,
            })
}

pub(super) fn optional_combat_damage_replacement(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
) -> bool {
    use events::BecomesBlockedSubject;
    let envelope = matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    } if sub.source == events::SourceRoster::Battlefield
        && sub.cardinality == events::Cardinality::EachMember
        && sub.limit.is_none() && sub.intervening.is_none()
        && matches!(sub.timing, events::Timing::BecomesBlocked {
            subject: BecomesBlockedSubject::Source | BecomesBlockedSubject::AttachedCreature,
        }));
    let unblocked = matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == events::SourceRoster::Battlefield
            && sub.cardinality == events::Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(sub.timing, events::Timing::Unblocked { subject: events::AttackSubject::Source }));
    catalog.schema_version() >= 6
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && matches!(instructions, [Operation::OptionalControlled { optional }]
        if optional.actor == RecipientRef::Controller
            && ((targets.len() == 1 && envelope && matches!(optional.body.as_slice(), [
                Operation::DamageFromBlockedAttacker { target: 0 },
                Operation::SuppressOccurrenceCombatDamage,
            ]))
            || (targets.is_empty() && unblocked && matches!(optional.body.as_slice(), [
                Operation::Draw { amount: 1 },
                Operation::SuppressOccurrenceCombatDamage,
            ]))))
}

pub(super) fn combat_dealer_control_transfer(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    if let Operation::GiveControl {
        target,
        recipient: RecipientRef::OccurrenceController,
        duration,
    } = operation
    {
        use np_program_mechanics::artifacts::instruction::ControlTarget;
        use np_program_mechanics::artifacts::{DamageDealtFilter, DamageRecipientFilter};

        let expected = DamageDealtFilter {
            combat_only: Some(true),
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            }),
            recipient: DamageRecipientFilter::SourceController,
            ..Default::default()
        };
        if catalog.schema_version() < 6
            || *target != ControlTarget::Source
            || *duration != np_program_ir::layer_spec::Duration::ZoneObject
            || !targets.is_empty()
            || !target_groups.is_empty()
            || ability.has_mode_shape()
            || instructions != std::slice::from_ref(operation)
            || !matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None },
            } if filter == &expected)
        {
            return Err(invalid_artifact(
                "source control transfer needs its exact combat damage dealer",
            ));
        }
    }
    Ok(())
}

pub(super) fn grouped_attack_draw_and_counters(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    let grouped_life = matches!(
        &ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(events::Subscription {
                timing: events::Timing::Attack {
                    subject: events::AttackSubject::PlayerAttacked {
                        defender: events::PlayerAttackedDefender::OpponentWithMoreLife,
                        ..
                    }
                },
                ..
            })
        }
    );
    let mandatory_pair = |op: &Operation| {
        matches!(op, Operation::ChooseCardsApnap { selection }
        if selection.players == RecipientRef::Controller && selection.minimum == Some(1)
            && selection.action == (np_program_mechanics::artifacts::ApnapAction::PlaceCounters {
                kind: CounterKind::PlusOnePlusOne, amount: 2,
            }))
    };
    if grouped_life || mandatory_pair(operation) {
        if !grouped_life
            || !targets.is_empty()
            || !target_groups.is_empty()
            || catalog.schema_version() < 6
            || !matches!(instructions, [
                Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }, counters
            ] if mandatory_pair(counters))
        {
            return Err(invalid_artifact(
                "grouped attack requires attacker draw and mandatory counters",
            ));
        }
    }
    Ok(())
}
