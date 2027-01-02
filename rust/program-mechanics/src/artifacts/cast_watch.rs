//! Source-sealed recurring cast watchers attached to a resolved Saga chapter.

use crate::artifacts::instruction::{DelayedScheduleTiming, NextCastSpellScope};
use crate::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ControllerRelation, CounterKind, Keyword,
    ObjectPredicate, Operation, TargetRequirement, TriggerEvent,
};
use crate::layer_spec::Modifier;
use np_game_types::object::Zone;

pub use np_program_ir::artifacts::cast_watch::SagaCastRider;

/// Extension methods for [`SagaCastRider`] requiring full `np-program-ir` instruction types.
pub trait SagaCastRiderExt: Copy {
    fn scope(self) -> NextCastSpellScope;
    fn target(self) -> TargetRequirement;
    fn effect(self) -> Operation;
    fn capability(self) -> &'static str;
    fn valid_chapter(self, chapter: u8) -> bool;
    fn matches_pair(self, parent: &AbilityDefinition, child: &AbilityDefinition) -> bool;
}

impl SagaCastRiderExt for SagaCastRider {
    fn scope(self) -> NextCastSpellScope {
        match self {
            Self::Counter => NextCastSpellScope::Any,
            Self::DoubleStrike => NextCastSpellScope::Noncreature,
        }
    }

    fn target(self) -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
        }
    }

    fn effect(self) -> Operation {
        match self {
            Self::Counter => Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Self::DoubleStrike => Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    keywords: vec![Keyword::DoubleStrike],
                    ..Default::default()
                },
                condition: None,
            },
        }
    }

    fn capability(self) -> &'static str {
        match self {
            Self::Counter => "saga.chapter.multi_delayed_cast_plus1_counter_target",
            Self::DoubleStrike => "trigger.delayed.same_turn_noncreature_keyword",
        }
    }

    fn valid_chapter(self, chapter: u8) -> bool {
        match self {
            Self::Counter => matches!(chapter, 2 | 3),
            Self::DoubleStrike => chapter == 3,
        }
    }

    fn matches_pair(self, parent: &AbilityDefinition, child: &AbilityDefinition) -> bool {
        matches!(parent.kind, AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter } }
                if self.valid_chapter(chapter))
            && parent.targets.is_empty()
            && parent.target_groups.is_empty()
            && !parent.has_mode_shape()
            && parent.costs.is_none()
            && child.costs.is_none()
            && !child.has_mode_shape()
            && child.target_groups.is_empty()
            && child.targets == [self.target()]
            && child.id == format!("{}:delayed:0", parent.id)
            && matches!(parent.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SagaCastRider { rider }, ability_id, bind_source: false, object_binding: None
            }] if *rider == self && *ability_id == child.id)
            && child.kind
                == (AbilityKind::Triggered {
                    event: TriggerEvent::DelayedBoundary,
                })
            && child.instructions == [self.effect()]
    }
}

/// Verify the exact cast-copy work synthesized by an untargeted Saga chapter.
pub fn saga_next_cast_copy_pair(parent: &AbilityDefinition, child: &AbilityDefinition) -> Option<u8> {
    use crate::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
    let AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: chapter @ (2 | 3) } }
        = parent.kind else { return None; };
    if parent.costs.is_some() || parent.has_mode_shape() || !parent.targets.is_empty()
        || !parent.target_groups.is_empty() || child.costs.is_some() || child.has_mode_shape()
        || !child.targets.is_empty() || !child.target_groups.is_empty()
        || child.id != format!("{}:delayed:0", parent.id)
        || child.kind != (AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        || !matches!(parent.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
            }, ability_id, bind_source: false, object_binding: None,
        }] if *ability_id == child.id)
        || child.instructions.len() != usize::from(chapter - 1)
        || !child.instructions.iter().all(|op| matches!(op, Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
        }))
    {
        return None;
    }
    Some(chapter)
}

/// The closed tap-and-remove-charge activation that schedules one retargetable
/// copy of the next instant or sorcery the activator casts this turn.
pub fn charge_next_cast_copy_pair(parent: &AbilityDefinition, child: &AbilityDefinition) -> bool {
    use super::activation_requirements::{ActivationRequirements, SourceCounterCost};
    use super::instruction::{StackCopySource, StackCopyTargetMode};
    use super::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaCost};
    let expected = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements {
            source_counter: Some(SourceCounterCost {
                counter: CounterKind::Charge, amount: 3, any_kind: false,
            }),
            ..Default::default()
        },
        cost: ActivationCost {
            mana: ManaCost { generic: 0, colored: [0; 6] },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            energy_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            selected_cost: None,
            station: None,
        },
    };
    matches!(&parent.kind, AbilityKind::Activated { activation } if *activation == expected)
        && parent.costs.is_none() && !parent.has_mode_shape()
        && parent.targets.is_empty() && parent.target_groups.is_empty()
        && child.costs.is_none() && !child.has_mode_shape()
        && child.targets.is_empty() && child.target_groups.is_empty()
        && child.id == format!("{}:delayed:0", parent.id)
        && child.kind == (AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        && matches!(parent.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
            },
            ability_id, bind_source: false, object_binding: None,
        }] if *ability_id == child.id)
        && child.instructions == [Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource,
            target_mode: StackCopyTargetMode::Retarget,
        }]
}
