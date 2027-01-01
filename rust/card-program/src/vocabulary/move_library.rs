//! Immutable move library program contracts.

use np_game_types::object::LibraryPosition;
use np_game_types::object::Zone;

pub fn is_end_step_source_shuffle(
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::{AbilityKind, Operation};
    use crate::artifacts::trigger::PlayerRelation;
    use crate::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
    use np_game_types::turn::Step;
    ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(), [Operation::MoveSourceToOwnerZone {
            destination: Zone::Library, position: Some(LibraryPosition::Shuffle),
        }])
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && sub.timing == (Timing::Step {
                        step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    })))
}

pub fn is_graveyard_death_source_exile(ability: &crate::artifacts::AbilityDefinition) -> bool {
    use crate::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::event_spec::{InterveningCondition, SourceRoster};
    use crate::event_spec::death_observers::{DiesObserverFilter, DiesOwnerRelation};
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.instructions == [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard, filter,
                intervening: Some(InterveningCondition::SourceInZone { zone: Zone::Graveyard }),
            },
        } if *filter == (DiesObserverFilter { require_creature: true, owner: DiesOwnerRelation::NotSourceOwner,
            ..Default::default() }))
}

pub fn is_opponent_death_battlefield_source_exile(
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::event_spec::SourceRoster;
    use crate::event_spec::death_observers::{DiesObserverFilter, DiesOwnerRelation};
    direct_source_exile(ability)
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield, filter, intervening: None,
            },
        } if *filter == (DiesObserverFilter {
            owner: DiesOwnerRelation::NotSourceController, ..Default::default()
        }))
}

pub fn is_opponent_target_source_exile(
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::{AbilityKind, trigger::PlayerRelation};
    use crate::event_spec::{BecameTargetSubject, Cardinality, SourceRoster, Timing};
    direct_source_exile(ability)
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::BecameTarget {
                        subject: BecameTargetSubject::Source,
                        stack_controller: PlayerRelation::Opponent,
                        stack_kinds, first_time_each_turn: false,
                    } if stack_kinds.is_empty())))
}

fn direct_source_exile(ability: &crate::artifacts::AbilityDefinition) -> bool {
    use crate::artifacts::Operation;
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.instructions == [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
}

pub fn is_counter_reset_source_exile(
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::{AbilityKind, ObjectPredicate, Operation, RecipientRef};
    use crate::artifacts::instruction::RecycleLibraryPlacement;
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing};
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(), [
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller, include_hand: true, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            },
            Operation::Draw { amount: 7 },
            Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
        ])
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::CounterPlaced {
                        subject: SubjectRelation::Source, predicate, counter: Some(counter),
                        per_counter: false, threshold: Some(12), actor_controller: false,
                    } if counter == "hour" && *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], ..ObjectPredicate::default()
                    }))))
}
