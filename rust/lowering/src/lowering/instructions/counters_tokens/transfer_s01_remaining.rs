//! Strict spec parsing and lowering for `offer_modular_counter_transfer` (CR 702.43a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_str};

const MODULAR_TRANSFER_KEYS: &[&str] = &[
    "op",
    "amount",
    "card",
    "counter_snapshot",
    "player",
    "rule_id",
    "source",
];

fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected key `{key}`"
            )));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key `{key}`"
            )));
        }
    }
    Ok(())
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<T> {
    serde_json::from_value(Value::Object(map.clone()))
        .map_err(|e| LoweringError::native(format!("{label} strict schema decode failed: {e}")))
}

// ---------------------------------------------------------------------------
// 2. offer_modular_counter_transfer (CR 702.43a — 20 blocked_native, 24 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `offer_modular_counter_transfer`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ModularCounterTransferSpec {
    pub(crate) op: String,
    pub(crate) amount: String,
    pub(crate) card: String,
    pub(crate) counter_snapshot: String,
    pub(crate) player: String,
    pub(crate) rule_id: String,
    pub(crate) source: String,
}

pub(crate) fn parse_modular_counter_transfer_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ModularCounterTransferSpec> {
    require_v6(ctx, "offer_modular_counter_transfer")?;
    if targets.len() != 1 {
        return Err(LoweringError::native(format!(
            "offer_modular_counter_transfer requires exactly 1 target slot, got {}",
            targets.len()
        )));
    }
    require_exact_object_keys(map, MODULAR_TRANSFER_KEYS, "offer_modular_counter_transfer")?;
    if exact_str(&map["op"], "offer_modular_counter_transfer.op")?
        != "offer_modular_counter_transfer"
    {
        return Err(LoweringError::native(
            "offer_modular_counter_transfer requires `op: \"offer_modular_counter_transfer\"`",
        ));
    }
    let spec: ModularCounterTransferSpec =
        deserialize_strict(map, "offer_modular_counter_transfer")?;
    if spec.amount != "$context.modular_counter_count"
        || spec.card != "$target.0"
        || spec.counter_snapshot != "$context.modular_counter_snapshot"
        || spec.player != "$controller"
        || spec.rule_id != "702.43a"
        || spec.source != "$stack"
    {
        return Err(LoweringError::native(format!(
            "offer_modular_counter_transfer binding mismatch (rule_id=`{}`, card=`{}`, player=`{}`, source=`{}`)",
            spec.rule_id, spec.card, spec.player, spec.source
        )));
    }
    Ok(spec)
}

pub(crate) fn lower_offer_modular_counter_transfer_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_modular_counter_transfer_spec(ctx, map, targets)?;
    Ok(Operation::OfferModularCounterTransfer { target: 0 })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn make_ctx(schema_version: u64) -> (CardRecord, CardProgram) {
        let rec = CardRecord::default();
        let prog = CardProgram {
            abilities: vec![AbilityIR::default()],
            ..CardProgram::default()
        };
        let _ = schema_version;
        (rec, prog)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("json object")
    }

    #[test]
    fn modular_transfer_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "offer_modular_counter_transfer",
            "amount": "$context.modular_counter_count",
            "card": "$target.0",
            "counter_snapshot": "$context.modular_counter_snapshot",
            "player": "$controller",
            "rule_id": "702.43a",
            "source": "$stack",
        });

        let target = [TargetRequirement::Player];
        let spec = parse_modular_counter_transfer_spec(&ctx, as_map(&payload), &target).unwrap();
        assert_eq!(spec.rule_id, "702.43a");
        assert_eq!(
            serde_json::from_value::<ModularCounterTransferSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        assert_eq!(
            lower_offer_modular_counter_transfer_remaining(
                &ctx,
                as_map(&payload),
                &target,
                &mut derivs
            )
            .unwrap(),
            Operation::OfferModularCounterTransfer { target: 0 }
        );

        // Rejects missing target, extra key, and v5 context.
        assert!(parse_modular_counter_transfer_spec(&ctx, as_map(&payload), &[]).is_err());
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("bogus".into(), json!(true));
        assert!(parse_modular_counter_transfer_spec(&ctx, as_map(&extra), &target).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_modular_counter_transfer_spec(&ctx_v5, as_map(&payload), &target).is_err());
    }
}
