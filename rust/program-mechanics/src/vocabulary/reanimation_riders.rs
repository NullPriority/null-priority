//! Immutable reanimation riders program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::ObjectPredicate;
use crate::artifacts::Operation;
use crate::artifacts::TargetRequirement;
use crate::artifacts::TriggerEvent;
use crate::artifacts::action_targets::TargetGroup;
use crate::artifacts::instruction::ReanimateCreatureRider;
use crate::artifacts::trigger::PlayerRelation;
use crate::event_spec::Cardinality;
use crate::event_spec::SourceRoster;
use crate::event_spec::StepPlayer;
use crate::event_spec::Subscription;
use crate::event_spec::Timing;
use np_game_types::object::Zone;
use np_game_types::turn::Step;

pub fn admitted(
    catalog: &impl MechanicsCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
    rider: ReanimateCreatureRider,
) -> bool {
    catalog.schema_version() == 6
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && groups.is_empty()
        && instructions == std::slice::from_ref(operation)
        && targets == [if rider == ReanimateCreatureRider::ChosenCreatureTypeFinality {
            TargetRequirement::source_chosen_type_graveyard_creature()
        } else {
            TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature],
                    legendary: (rider == ReanimateCreatureRider::LegendaryKeywordChoice).then_some(true),
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }
        }]
        && match rider {
            ReanimateCreatureRider::LegendaryKeywordChoice => matches!(ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 2 } }),
            ReanimateCreatureRider::AngelCounters
            | ReanimateCreatureRider::DragonCounters
            | ReanimateCreatureRider::Suspect => ability.kind == AbilityKind::Spell,
            ReanimateCreatureRider::ExperienceThreshold
            | ReanimateCreatureRider::ChosenCreatureTypeFinality => matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::End,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                }
            ),
        }
}
