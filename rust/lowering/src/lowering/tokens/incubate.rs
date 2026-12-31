//! Wave-9 `incubate` lowering helper (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext,
    LoweringResult,
    allow_keys,
    err,
    is_version_one,
    require_keys,
    str_field,
};
use crate::lowering::tokens::copy_overrides::lower_copy_quantity;

// ============================================================================

/// Lower an `incubate` instruction (CR 701.51) into
/// `Operation::Incubate { amount, repetitions }` (schema v6+).
///
/// Corpus: 22 cards, all with exact keys
/// `["amount", "controller", "op", "repetitions", "schema_version", "source"]`.
/// `Operation::Incubate` is validated in `artifacts::instruction`, admitted in
/// `effects/admission/result_operands.rs:792`, and executed in `effects.rs:4655`.
pub(crate) fn lower_incubate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "incubate")?;
    if str_field(map, "op") != Some("incubate") {
        return Err(err("incubate received unexpected `op`"));
    }
    if !targets.is_empty() {
        return Err(err("incubate does not accept targets"));
    }
    let raw = Value::Object(map.clone());
    require_keys(
        &raw,
        &[
            "op",
            "schema_version",
            "controller",
            "source",
            "amount",
            "repetitions",
        ],
        "incubate",
    )?;
    allow_keys(
        &raw,
        &[
            "op",
            "schema_version",
            "controller",
            "source",
            "amount",
            "repetitions",
        ],
        "incubate",
    )?;
    if !is_version_one(&map["schema_version"]) {
        return Err(err("incubate requires `schema_version == 1`"));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err("incubate requires `controller == \"$controller\"`"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("incubate requires `source == \"$source\"`"));
    }
    let repetitions = map
        .get("repetitions")
        .and_then(Value::as_u64)
        .and_then(|n| (n >= 1).then(|| u32::try_from(n).ok()).flatten())
        .ok_or_else(|| err("incubate `repetitions` must be a positive u32"))?;
    let amount = lower_copy_quantity(&map["amount"], ctx.schema_version)?;
    Ok(Operation::Incubate {
        amount,
        repetitions,
    })
}
