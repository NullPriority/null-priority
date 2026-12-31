//! Wave-9 `earthbend_land` closed validator (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext,
    LoweringResult,
    allow_keys,
    err,
    exact_str,
    require_keys,
    str_field,
};

/// exact minimal artifact addition needed.
///
/// Corpus: 26 cards / 28 hits (25 `blocked_native`), all with exact keys
/// `["amount", "op", "target"]` (`target`: `"$target.0"` [20],
/// `"$target_group.target_0.0"` [2], `"$target_group.target_1.0"` [2]).
///
/// Minimal artifact addition:
/// `Operation::Earthbend { target: u8, amount: AmountExpr }` plus a continuous
/// 0/0 haste land-creature animation layer and delayed return-to-battlefield-tapped
/// zone-change trigger on die/exile.
pub(crate) fn lower_earthbend_land(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("earthbend_land") {
        return Err(err("earthbend_land received unexpected `op`"));
    }
    let raw = Value::Object(map.clone());
    require_keys(&raw, &["op", "target", "amount"], "earthbend_land")?;
    allow_keys(&raw, &["op", "target", "amount"], "earthbend_land")?;
    let target = exact_str(&map["target"], "earthbend_land.target")?;
    if !matches!(
        target,
        "$target.0" | "$target_group.target_0.0" | "$target_group.target_1.0"
    ) {
        return Err(err(format!(
            "earthbend_land has unsupported target binding {target:?}"
        )));
    }
    let amount_ok = map["amount"].as_u64().is_some_and(|n| n >= 1)
        || map["amount"].get("kind").and_then(Value::as_str).is_some();
    if !amount_ok {
        return Err(err(
            "earthbend_land `amount` must be a positive integer or effect-amount object",
        ));
    }
    Err(err(format!(
        "earthbend_land (target={target}) is not representable on existing Operation::*; add Operation::Earthbend {{ target, amount }} with permanent 0/0 haste animation, +1/+1 counters, and delayed die/exile return-tapped trigger"
    )))
}
