//! Fail-closed handler for `grant_next_spell_cost_reduction`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};

fn require_allowed_keys(
    map: &Map<String, Value>,
    required: &[&str],
    allowed: &[&str],
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Fail-closed handler for `grant_next_spell_cost_reduction`.
pub(crate) fn lower_grant_next_spell_cost_reduction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "grant_next_spell_cost_reduction requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") != Some("grant_next_spell_cost_reduction") {
        return Err(err("expected op `grant_next_spell_cost_reduction`"));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version"],
        &[
            "op",
            "schema_version",
            "amount",
            "spell_query",
            "spell_queries",
            "face_down_only",
            "duration",
            "keyword",
        ],
    )?;
    let _sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("grant_next_spell_cost_reduction requires integer `schema_version`"))?;
    Err(err(
        "unsupported effect instruction opcode `grant_next_spell_cost_reduction`: requires one-shot delayed CastCostModifier Operation",
    ))
}
