//! Immutable land animation program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::ActivationAccess;
use crate::artifacts::ActivationResult;
use crate::artifacts::ActivationTiming;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::CostSpec;
use crate::artifacts::Operation;
use crate::artifacts::TargetGroup;
use crate::artifacts::TargetRequirement;
use crate::artifacts::instruction::LandAnimationBase;
use np_game_types::error::Error;
use np_game_types::object::Zone;

pub fn admit(
    catalog: &impl MechanicsCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
    base: LandAnimationBase,
    validate_op: impl Fn(&Operation) -> Result<(), Error>,
) -> Result<bool, Error> {
    validate_op(operation)?;
    let AbilityKind::Activated { activation } = &ability.kind else {
        return Ok(false);
    };
    if catalog.schema_version() < 6
        || !catalog
            .face_for_ability(&ability.id)
            .is_some_and(|face| face.has_type(CardType::Land))
        || activation.access != ActivationAccess::BattlefieldController
        || activation.result != ActivationResult::Stack
        || activation.timing != ActivationTiming::Priority
        || activation.cost.reserves_source()
        || activation.cost.has_non_mana_payment()
        || activation.spend_restriction.is_some()
        || !activation.requirements.is_empty()
        || !targets.is_empty()
        || !groups.is_empty()
        || ability.has_mode_shape()
        || instructions != std::slice::from_ref(operation)
    {
        return Ok(false);
    }
    Ok(match base {
        LandAnimationBase::PaidX => {
            activation.cost.costs_mana()
                && ability.costs.as_ref()
                    == Some(&CostSpec {
                        x_units: 1,
                        x_min: 1,
                        ..Default::default()
                    })
        }
        LandAnimationBase::GreatestOwnedCommanderManaValue => {
            activation.cost.costs_mana() && ability.costs.is_none()
        }
    })
}

pub fn admits_combat_step(ability: &AbilityDefinition) -> bool {
    use crate::artifacts::TriggerEvent;
    use crate::artifacts::trigger::PlayerRelation;
    use crate::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;
    matches!(
        ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
                timing: Timing::Step {
                    step: Step::BeginningCombat,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false
                },
            })
        }
    )
}

pub fn admit_announced(
    catalog: &impl MechanicsCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
    validate_op: impl Fn(&Operation) -> Result<(), Error>,
) -> Result<bool, Error> {
    use crate::artifacts::action_targets::{TargetCount, TargetGroupId};
    use crate::artifacts::{ControllerRelation, ObjectPredicate};
    validate_op(operation)?;
    Ok(catalog.schema_version() >= 6
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && targets.is_empty()
        && instructions == std::slice::from_ref(operation)
        && admits_combat_step(ability)
        && matches!(groups, [group] if *group == TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Land], ..Default::default()
            }}, TargetCount::up_to(1)
        )))
}
