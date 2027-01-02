//! Source-bound search of the departed permanent controller's three zones.

use np_lower_inst_helpers::helpers::require_ability;
use np_lowering_input::context::{exact_keys, str_field};
use np_lowering_input::context::{LoweringContext, LoweringResult, err, is_spell_source};
use np_card_program::artifacts::{Operation, TargetRequirement};
use serde_json::{Map, Value};

pub fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let all_matches = !map.contains_key("any_number");
    let exact_keys_ok = if all_matches {
        exact_keys(
            map,
            &[
                "op",
                "name_target",
                "schema_version",
                "searching_player",
                "target_qualifier",
            ],
        )
    } else {
        exact_keys(
            map,
            &[
                "op",
                "name_target",
                "schema_version",
                "searching_player",
                "target_qualifier",
                "any_number",
            ],
        ) && map["any_number"].as_bool() == Some(true)
    };
    let ability = require_ability(ctx)?;
    let expected = match str_field(map, "target_qualifier") {
        Some("nonbasic land") => serde_json::json!({
            "categories":["permanent"],"count":1,"supertypes_none":["basic"],"types_any":["land"],"zones":["battlefield"]
        }),
        Some("nonblack creature") => serde_json::json!({
            "categories":["permanent"],"count":1,"colors_none":["B"],"types_any":["creature"],"zones":["battlefield"]
        }),
        Some("artifact") => serde_json::json!({
            "categories":["permanent"],"count":1,"types_any":["artifact"],"zones":["battlefield"]
        }),
        Some("enchantment") => serde_json::json!({
            "categories":["permanent"],"count":1,"types_any":["enchantment"],"zones":["battlefield"]
        }),
        _ => {
            return Err(err(
                "named exile search requires a checked target qualifier",
            ));
        }
    };
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.current_mode.is_some()
        || ctx.instruction_child_depth != 0
        || !exact_keys_ok
        || str_field(map, "name_target") != Some("$target.0")
        || str_field(map, "searching_player") != Some("$controller")
        || map["schema_version"].as_u64() != Some(19)
        || ability.target_schema.as_ref() != Some(&expected)
        || !matches!(targets, [target] if target.is_battlefield_object())
        || !ability.has_capability("library.search.target_name_multizone_exile")
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
    {
        return Err(err(
            "named exile search requires the exact solitary spell and prior permanent target",
        ));
    }
    Ok(Operation::Sequence {
        body: vec![
            Operation::Exile { target: 0 },
            Operation::SearchDepartedNameAcrossZones { all_matches },
        ],
    })
}
