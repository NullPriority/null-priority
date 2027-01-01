//! Resolve a mandatory blight choice through the existing public counter selection.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{ApnapSelection, Operation, TargetRequirement, TokenDefinition};
use serde_json::{Map, Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let invalid = || err("blight needs the exact controller end-step draw and counter choice");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let blight = json!({"op":"blight","player":"$controller","schema_version":1,"amount":1});
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.current_instruction_index != Some(1)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || blight.as_object() != Some(map)
        || ability.effects != [json!({"op":"draw","player":"$controller","private":true,"count":1}), blight]
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end_step"}
        ]}))
        || !["keyword_action.blight.fixed","resolution.effect_sequence.fixed_clauses",
            "trigger.effect.fixed_event","trigger.placement.apnap","zone.draw.library_to_hand"]
            .into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(invalid());
    }
    Ok(Operation::ChooseCardsApnap { selection: ApnapSelection::controller_blight_one() })
}
