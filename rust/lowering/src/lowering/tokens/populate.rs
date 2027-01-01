//! Wave-9 `populate` lowering helper (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};

///
/// Compiler shape for the untargeted controller combat trigger with a fixed aftermath.
pub(crate) fn lower_populate_with_cleanup(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    let node = json!({"op":"populate","schema_version":3});
    let condition = json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"beginning_combat"}
    ]});
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || node.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability|
            (ability.event.as_str(), ability.active_zone.as_str()) == ("step.begin", "battlefield")
            && ability.target_schema.is_none() && ability.cost_schema.is_none()
            && ability.event_condition.as_ref() == Some(&condition)
            && ability.effects.as_slice() == std::slice::from_ref(&node)
            && ["token.creation.fixed_copy", "continuous.resolution.fixed_keyword_zone_object",
                "trigger.delayed.fixed_object_action"].into_iter().all(|capability| ability.has_capability(capability)))
    {
        return Err(err("populate with haste and cleanup requires the controller's beginning-of-combat trigger"));
    }
    Ok(Operation::PopulateWithHasteAndCleanup)
}

/// Corpus: 27 hits / 25 cards (all `blocked_native` in w6):
/// - `["op"]` (24 hits): lowers directly to `Operation::Populate` (matches
///   `lowering/instructions.rs::lower_populate` and `artifacts/instruction.rs`).
/// - `["op", "schema_version", "count"]` (`schema_version == 2`, *Full Flowering*) — fails closed.
/// - `["op", "attacking"]` (*Ghired, Conclave Exile*) — fails closed.
/// - `["op", "schema_version"]` (`schema_version == 3`, *Determined Iteration*) — fails closed.
///
/// Extended shapes require extending `Operation::Populate` with
/// `{ amount: AmountExpr, attacking: bool, token_only_once: bool }`.
pub(crate) fn lower_populate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("populate") {
        return Err(err("populate received unexpected `op`"));
    }
    ctx.require_version(6, "populate")?;
    if !targets.is_empty() {
        return Err(err("populate does not accept targets"));
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "op" | "schema_version" | "count" | "attacking"
        ) {
            return Err(err(format!("populate has unsupported field `{key}`")));
        }
    }
    if map.len() == 1 {
        return Ok(Operation::Populate);
    }
    let ver = map.get("schema_version").and_then(as_u16).unwrap_or(1);
    if !matches!(ver, 1 | 2 | 3) {
        return Err(err(format!(
            "populate has unsupported schema_version {ver}"
        )));
    }
    if ver == 2 && !map.contains_key("count") {
        return Err(err("populate schema_version 2 requires `count`"));
    }
    if let Some(att) = map.get("attacking") {
        if att.as_bool() != Some(true) {
            return Err(err(
                "populate `attacking` flag must be boolean `true` when present",
            ));
        }
    }
    let attacking = map.get("attacking").and_then(Value::as_bool) == Some(true);
    Err(err(format!(
        "populate (schema_version={ver}, attacking={attacking}) is not representable on unit Operation::Populate; extend Operation::Populate with {{ amount, attacking, token_only_once }}"
    )))
}

// ============================================================================
// 7. create_distributed_tokens (closed validator — fails closed)
// ============================================================================
