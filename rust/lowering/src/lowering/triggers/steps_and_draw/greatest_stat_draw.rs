//! Captured upkeep draw whose toughness check belongs to resolution.

use serde_json::{Map, Value, json};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::quantity::{EffectiveStat, PublicCondition};

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;

const CAPABILITY: &str = "trigger.upkeep.draw_if_control_greatest_toughness";

fn captured_effect() -> Value {
    json!({"op": "abzan_beastmaster_greatest_toughness_draw", "player": "$controller"})
}

pub(super) fn matches_upkeep_draw(ability: &AbilityIR) -> bool {
    ability.event == "step.begin"
        && ability.active_zone == "battlefield"
        && ability.has_capability(CAPABILITY)
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
        && ability.target_schema.as_ref().is_none_or(Value::is_null)
        && ability.cost_schema.as_ref().is_none_or(Value::is_null)
        && ability.trigger_limit.as_ref().is_none_or(Value::is_null)
        && ability.modes.is_empty()
        && ability.handlers.is_empty()
        && ability.destination.is_none()
        && !ability.has_coverage("intervening_condition")
        && ability.effects.as_slice() == [captured_effect()]
}

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || !targets.is_empty()
        || !ctx.current_ability.is_some_and(matches_upkeep_draw)
        || captured_effect().as_object() != Some(map)
    {
        return Err(LoweringError::native(
            "greatest toughness draw requires its exact battlefield upkeep frame",
        ));
    }
    Ok(Operation::Conditional {
        condition: EffectCondition::PublicCondition(
            PublicCondition::ControllerControlsGreatestCreatureStat {
                stat: EffectiveStat::Toughness,
            },
        ),
        then_body: vec![Operation::Draw { amount: 1 }],
        else_body: Vec::new(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::AbilityKind;
    use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
    use _np_rules_native::game::events::{
        Cardinality, SourceRoster, StepPlayer, Subscription, Timing,
    };
    use _np_rules_native::game::scheduler::Step;

    #[test]
    fn lowers_greatest_toughness_draw_as_resolution_condition() {
        let record = CardRecord {
            name: "Abzan Beastmaster".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base = LoweringContext::new(&record, &program, 6);
        let mut ability = AbilityIR {
            ability_id: "trigger:front:n1".into(),
            face_id: Some("front".into()),
            active_zone: "battlefield".into(),
            event: "step.begin".into(),
            trust_level: "trusted".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: vec![CAPABILITY.into()],
            effects: vec![captured_effect()],
            ..AbilityIR::default()
        };
        let ctx = base.for_ability(&ability).unwrap();
        assert_eq!(
            crate::lowering::triggers::lower_trigger(&ctx, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }),
        );
        assert_eq!(
            crate::lowering::instructions::lower_instruction(
                &ctx.for_instruction(0),
                &ability.effects[0],
                &[],
            )
            .unwrap(),
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerControlsGreatestCreatureStat {
                        stat: EffectiveStat::Toughness,
                    },
                ),
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            },
        );
        ability.effects[0]["player"] = json!("$opponent");
        let ctx = base.for_ability(&ability).unwrap();
        assert!(
            crate::lowering::triggers::lower_trigger(&ctx, &ability)
                .unwrap()
                .is_none()
        );
        assert!(
            crate::lowering::instructions::lower_instruction(
                &ctx.for_instruction(0),
                &ability.effects[0],
                &[],
            )
            .is_err()
        );
    }
}
