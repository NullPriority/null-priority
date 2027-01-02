//! Captured upkeep draw whose toughness check belongs to resolution.

use serde_json::{Map, Value, json};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::EffectCondition;
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;

const CAPABILITY: &str = "trigger.upkeep.draw_if_control_greatest_toughness";

fn captured_effect() -> Value {
    json!({"op": "abzan_beastmaster_greatest_toughness_draw", "player": "$controller"})
}

pub fn matches_upkeep_draw(ability: &AbilityIR) -> bool {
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

pub fn lower(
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

// Full trigger + instruction test (`lowers_greatest_toughness_draw_as_resolution_condition`)
// lives in `np-lowering` because it invokes `instructions::lower_instruction`.
