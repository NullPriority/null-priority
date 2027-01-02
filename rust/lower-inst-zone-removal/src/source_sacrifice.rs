//! Lower source sacrifices that schedule a search or Spirit creation.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use np_lower_inst_helpers::helpers::*;
use np_lowering_input::context::{LoweringContext, LoweringResult, as_u16, err, str_field};
use serde_json::{Map, Value};

pub fn lower_source_sacrifice_spirit_group(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_fixed_token: crate::LowerFixedTokenFn<'_>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let condition = serde_json::json!({"all":[
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"types","op":"contains_any","value":["creature"]},
    ]});
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.graveyard", "battlefield")
        || ability.effects.len() != 1
        || ability.event_condition.as_ref() != Some(&condition)
        || !has_all_caps(
            ctx,
            &[
                "permanent.sacrifice.fixed_source",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "token.creation.fixed_definition",
            ],
        )
        || Some(map)
            != serde_json::json!({
                "op":"self_zone_move","destination":"graveyard","origin":"battlefield",
                "source_form":"permanent","tapped":false,"fixed_source_sacrifice_version":7
            })
            .as_object()
    {
        return Err(err(
            "sacrifice token result requires its exact controlled creature death",
        ));
    }
    // Version 7's producer specifies one atomic, unconditional four-Spirit group
    // following a committed sacrifice. The group is invariant in the typed schema.
    let authored_token = serde_json::json!({
        "op":"create_token","controller":"$controller","quantity":4,"name":"Spirit Token",
        "characteristics":{"type_line":"Token Creature — Spirit","literal_token_name_version":1,
            "colors":[],"power":"1","toughness":"1"}
    });
    let definition = lower_fixed_token(ctx, &authored_token)?;
    let token = np_lower_tokens::tokens::register_token(derivatives, definition);
    Ok(Operation::SacrificeSourceForTokens { token, count: 4 })
}

pub fn lower_source_sacrifice_reflexive_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || {
        err(
            "source sacrifice requires its exact reflexive tapped basic-land search and life effect",
        )
    };
    require_exact_keys(
        map,
        &[
            "op",
            "destination",
            "origin",
            "source_form",
            "tapped",
            "fixed_source_sacrifice_version",
            "source_sacrifice_reflexive_search",
        ],
    )?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || ability.effects.len() != 1
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || str_field(map, "op") != Some("self_zone_move")
        || str_field(map, "origin") != Some("battlefield")
        || str_field(map, "destination") != Some("graveyard")
        || str_field(map, "source_form") != Some("permanent")
        || map["tapped"].as_bool() != Some(false)
        || as_u16(&map["fixed_source_sacrifice_version"]) != Some(4)
        || !has_all_caps(
            ctx,
            &[
                "library.search.fixed_to_battlefield",
                "life.change.effect",
                "permanent.sacrifice.fixed_source",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "trigger.reflexive.fixed_action_result",
                "trigger.reflexive.source_sacrifice_basic_land_search",
                "zone.self_move.activated",
            ],
        )
    {
        return Err(fail());
    }
    let payload = map["source_sacrifice_reflexive_search"]
        .as_object()
        .ok_or_else(fail)?;
    require_exact_keys(
        payload,
        &[
            "effects",
            "kind",
            "mechanic_ids",
            "schema_version",
            "target_schema",
        ],
    )?;
    if str_field(payload, "kind") != Some("reflexive_trigger_program")
        || as_u16(&payload["schema_version"]) != Some(2)
        || !payload["target_schema"].is_null()
        || payload["mechanic_ids"]
            != serde_json::json!(["fixed-library-search-to-battlefield", "cr-119-life"])
    {
        return Err(fail());
    }
    let [search, life] = payload["effects"].as_array().ok_or_else(fail)?.as_slice() else {
        return Err(fail());
    };
    let subtypes = search
        .pointer("/selector/subtypes_any")
        .and_then(Value::as_array)
        .ok_or_else(fail)?
        .iter()
        .map(|item| item.as_str().map(str::to_owned).ok_or_else(fail))
        .collect::<LoweringResult<Vec<_>>>()?;
    if search
        != &serde_json::json!({
            "op":"search","zone":"library","destination":"battlefield","enters_tapped_override":true,
            "count":{"minimum":1,"maximum":1},"shuffle_after":true,
            "selector":{"types":["land"],"supertypes":["basic"],"subtypes_any":subtypes}
        })
        || life != &serde_json::json!({"op":"life","player":"$controller","delta":1})
    {
        return Err(fail());
    }
    let mut subtypes = subtypes;
    subtypes.sort();
    let op = Operation::SacrificeSourceForLandSearch { subtypes };
    op.validate().map_err(|error| err(error.detail))?;
    Ok(op)
}
