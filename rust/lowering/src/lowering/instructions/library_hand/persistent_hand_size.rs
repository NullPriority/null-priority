//! Source-bound player hand-size effects and their immediately preceding draw.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{Operation, TargetRequirement, TokenDefinition};
use serde_json::{Map, Value, json};

fn exact_grant() -> Value {
    json!({"op":"grant_controller_no_maximum_hand_size","player":"$controller","schema_version":1})
}

fn exact_die_draw() -> Value {
    json!({"op":"draw","player":"$controller","single_d20_draw_version":1})
}

fn die_frame(ctx:&LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ability| ability.event == "damage.dealt.self"
        && ability.active_zone == "battlefield" && ability.event_condition.as_ref() == Some(&json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]}))
        && ability.effects.as_slice() == [exact_die_draw(),exact_grant()]
        && ["random.die.single_d20_draw","trigger.effect.fixed_event","trigger.event.normalized_damage",
            "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap)))
}

fn exact_frame(ctx:&LoweringContext<'_>,targets:&[TargetRequirement]) -> bool {
    ctx.schema_version >= 6 && targets.is_empty() && ctx.current_mode.is_none()
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none() && ability.modes.is_empty()
            && ability.has_capability("hand.cleanup.no_maximum_for_game")
            && ability.has_capability("zone.draw.library_to_hand"))
}

pub(crate) fn lower_die_draw(ctx:&LoweringContext<'_>,map:&Map<String,Value>,targets:&[TargetRequirement])
    -> LoweringResult<Operation>
{
    if ctx.current_instruction_index != Some(0) || !exact_frame(ctx,targets)
        || !die_frame(ctx) || exact_die_draw().as_object()!=Some(map)
    {
        return Err(err("d20 draw requires its exact self combat hit and source body"));
    }
    Ok(Operation::DrawBySelfCombatD20)
}

pub(crate) fn lower_grant(ctx:&LoweringContext<'_>,map:&Map<String,Value>,targets:&[TargetRequirement],
    _:&mut Vec<TokenDefinition>) -> LoweringResult<Operation>
{
    let draw = json!({"op":"draw","player":"$controller","count":{"coefficient":1,"kind":"public_query_effect_amount",
        "quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"mana_colors":[],
            "multiplier":1,"offset":1,"query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},
            "reduction":"object_count","schema_version":2,"scope":"controller_zone"},"schema_version":1}});
    let spell = ctx.current_ability.is_some_and(|ability| ability.event == "resolve" && ability.active_zone == "stack"
        && ability.has_capability("quantity_expression.public_query_effect_amount")
        && ability.effects.as_slice() == [draw,exact_grant()]);
    if ctx.current_instruction_index != Some(1) || !exact_frame(ctx,targets)
        || !(spell || die_frame(ctx)) || exact_grant().as_object()!=Some(map)
    {
        return Err(err("permanent hand limit requires its exact draw source"));
    }
    Ok(Operation::GrantUnlimitedHandSizeForGame)
}
