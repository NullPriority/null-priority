//! Wave-9 `populate` lowering helper (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};

///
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
