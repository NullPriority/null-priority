//! Strict spec parsing and lowering for `fading` and shared `fixed_self_counter_keyword_action`
//! dispatch (CR 702.63a / 702.32a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    CounterKind, Operation, OptionalPaymentCost, RecipientRef,
};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64,
};
use np_lower_triggers::steps_and_draw::time_counters::{
    parse_vanishing_sacrifice_spec, parse_vanishing_upkeep_spec,
};

const FIXED_SELF_COUNTER_KEYS: &[&str] = &["op", "action", "amount", "source"];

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

pub(crate) fn deserialize_strict<T: for<'de> Deserialize<'de>>(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<T> {
    serde_json::from_value(Value::Object(map.clone()))
        .map_err(|e| LoweringError::native(format!("{label} strict schema decode failed: {e}")))
}

// ---------------------------------------------------------------------------
// 4-6. vanishing_upkeep, vanishing_sacrifice, fading
//      (CR 702.63a / 702.32a — fixed_self_counter_keyword_action)
// ---------------------------------------------------------------------------

/// Strict typed specification for `fading` (`fading-fixed-upkeep-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FadingSpec {
    pub(crate) op: String,
    pub(crate) action: String,
    pub(crate) amount: u64,
    pub(crate) source: String,
}

pub fn validate_fixed_self_counter_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    expected_action: &str,
) -> LoweringResult<()> {
    require_v6(ctx, expected_action)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(format!(
            "{expected_action} does not accept targets"
        )));
    }
    require_exact_object_keys(map, FIXED_SELF_COUNTER_KEYS, expected_action)?;
    if exact_str(&map["op"], "fixed_self_counter_keyword_action.op")?
        != "fixed_self_counter_keyword_action"
    {
        return Err(LoweringError::native(format!(
            "{expected_action} requires `op: \"fixed_self_counter_keyword_action\"`"
        )));
    }
    let action = exact_str(&map["action"], "fixed_self_counter_keyword_action.action")?;
    if action != expected_action {
        return Err(LoweringError::native(format!(
            "expected action `{expected_action}`, got `{action}`"
        )));
    }
    let amount = exact_u64(&map["amount"], "fixed_self_counter_keyword_action.amount")?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "{expected_action} requires amount 1, got {amount}"
        )));
    }
    if exact_str(&map["source"], "fixed_self_counter_keyword_action.source")? != "$source" {
        return Err(LoweringError::native(format!(
            "{expected_action} requires `source: \"$source\"`"
        )));
    }
    Ok(())
}

pub(crate) fn parse_fading_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<FadingSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "fading")?;
    deserialize_strict(map, "fading")
}

pub(crate) fn lower_fixed_self_counter_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_v6(ctx, "fixed_self_counter_keyword_action")?;
    let action = map.get("action").and_then(Value::as_str).ok_or_else(|| {
        LoweringError::native("fixed_self_counter_keyword_action requires string `action`")
    })?;
    match action {
        "vanishing_upkeep" => {
            let spec = parse_vanishing_upkeep_spec(ctx, map, targets, &validate_fixed_self_counter_base)?;
            let count = u32::try_from(spec.amount)
                .map_err(|_| LoweringError::native("vanishing_upkeep amount exceeds u32"))?;
            Ok(Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count,
            })
        }
        "vanishing_sacrifice" => {
            let _spec = parse_vanishing_sacrifice_spec(ctx, map, targets, &validate_fixed_self_counter_base)?;
            Ok(Operation::SacrificeSource)
        }
        "fading" => {
            let spec = parse_fading_spec(ctx, map, targets)?;
            let amount = u16::try_from(spec.amount)
                .map_err(|_| LoweringError::native("fading amount exceeds u16"))?;
            Ok(Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::RemoveSourceCounter {
                    counter: CounterKind::Fade,
                    amount,
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: true,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported fixed_self_counter_keyword_action `{other}` in w8_s01_remaining"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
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
    fn vanishing_and_fading_specs_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let v_upkeep = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_upkeep",
            "amount": 1,
            "source": "$source",
        });
        let v_sac = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_sacrifice",
            "amount": 1,
            "source": "$source",
        });
        let fading = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "fading",
            "amount": 1,
            "source": "$source",
        });

        let s1 = parse_vanishing_upkeep_spec(&ctx, as_map(&v_upkeep), &[], &validate_fixed_self_counter_base).unwrap();
        let s2 = parse_vanishing_sacrifice_spec(&ctx, as_map(&v_sac), &[], &validate_fixed_self_counter_base).unwrap();
        let s3 = parse_fading_spec(&ctx, as_map(&fading), &[]).unwrap();
        assert_eq!(s1.action, "vanishing_upkeep");
        assert_eq!(s2.action, "vanishing_sacrifice");
        assert_eq!(s3.action, "fading");

        let v_upkeep_op = lower_fixed_self_counter_remaining(&ctx, as_map(&v_upkeep), &[]).unwrap();
        assert_eq!(
            v_upkeep_op,
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count: 1,
            }
        );
        assert!(v_upkeep_op.validate().is_ok());

        let v_sac_op = lower_fixed_self_counter_remaining(&ctx, as_map(&v_sac), &[]).unwrap();
        assert_eq!(v_sac_op, Operation::SacrificeSource);
        assert!(v_sac_op.validate().is_ok());

        let fading_op = lower_fixed_self_counter_remaining(&ctx, as_map(&fading), &[]).unwrap();
        assert_eq!(
            fading_op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::RemoveSourceCounter {
                    counter: CounterKind::Fade,
                    amount: 1,
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: true,
            }
        );
        assert!(fading_op.validate().is_ok());

        // Rejects wrong amount, mismatched action, and v5 context.
        let mut bad_amt = fading.clone();
        bad_amt
            .as_object_mut()
            .unwrap()
            .insert("amount".into(), json!(2));
        assert!(parse_fading_spec(&ctx, as_map(&bad_amt), &[]).is_err());
        assert!(parse_vanishing_upkeep_spec(&ctx, as_map(&v_sac), &[], &validate_fixed_self_counter_base).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_vanishing_upkeep_spec(&ctx_v5, as_map(&v_upkeep), &[], &validate_fixed_self_counter_base).is_err());
        assert!(lower_fixed_self_counter_remaining(&ctx_v5, as_map(&v_upkeep), &[]).is_err());
        assert!(lower_fixed_self_counter_remaining(&ctx_v5, as_map(&v_sac), &[]).is_err());
    }

    #[test]
    fn vanishing_zero_amount_and_malformed_payloads_fail_closed() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        for action in ["vanishing_upkeep", "vanishing_sacrifice"] {
            let zero_amt = json!({
                "op": "fixed_self_counter_keyword_action",
                "action": action,
                "amount": 0,
                "source": "$source",
            });
            assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&zero_amt), &[]).is_err());

            let extra_amt = json!({
                "op": "fixed_self_counter_keyword_action",
                "action": action,
                "amount": 2,
                "source": "$source",
            });
            assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&extra_amt), &[]).is_err());

            let bad_source = json!({
                "op": "fixed_self_counter_keyword_action",
                "action": action,
                "amount": 1,
                "source": "$target.0",
            });
            assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&bad_source), &[]).is_err());

            let extra_key = json!({
                "op": "fixed_self_counter_keyword_action",
                "action": action,
                "amount": 1,
                "source": "$source",
                "extra": true,
            });
            assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&extra_key), &[]).is_err());
        }

        let missing_action = json!({
            "op": "fixed_self_counter_keyword_action",
            "amount": 1,
            "source": "$source",
        });
        assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&missing_action), &[]).is_err());

        let unknown_action = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_other",
            "amount": 1,
            "source": "$source",
        });
        assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&unknown_action), &[]).is_err());

        let v_upkeep = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_upkeep",
            "amount": 1,
            "source": "$source",
        });
        assert!(
            lower_fixed_self_counter_remaining(
                &ctx,
                as_map(&v_upkeep),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
    }
}
