//! Strict spec parsing and schema-v6 lowering for `encore_tokens` (CR 702.141a).

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_str};

const ENCORE_TOKENS_KEYS: &[&str] = &[
    "op",
    "copy_snapshot",
    "copy_source_logical_object_id",
    "source_zone",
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
// 1. encore_tokens (CR 702.141a — 21 blocked_native, 27 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `encore_tokens` (`fixed-encore-activation-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EncoreTokensSpec {
    pub(crate) op: String,
    pub(crate) copy_snapshot: String,
    pub(crate) copy_source_logical_object_id: String,
    pub(crate) source_zone: String,
}

pub(crate) fn parse_encore_tokens_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<EncoreTokensSpec> {
    require_v6(ctx, "encore_tokens")?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "encore_tokens does not accept targets",
        ));
    }
    require_exact_object_keys(map, ENCORE_TOKENS_KEYS, "encore_tokens")?;
    if exact_str(&map["op"], "encore_tokens.op")? != "encore_tokens" {
        return Err(LoweringError::native(
            "encore_tokens requires `op: \"encore_tokens\"`",
        ));
    }
    let spec: EncoreTokensSpec = deserialize_strict(map, "encore_tokens")?;
    if spec.copy_snapshot != "$context.encore_copy_snapshot"
        || spec.copy_source_logical_object_id != "$context.encore_copy_source_logical_object_id"
        || spec.source_zone != "$context.encore_source_zone"
    {
        return Err(LoweringError::native(format!(
            "encore_tokens context bindings mismatch: snapshot=`{}`, logical_id=`{}`, source_zone=`{}`",
            spec.copy_snapshot, spec.copy_source_logical_object_id, spec.source_zone
        )));
    }
    Ok(spec)
}

pub(crate) fn lower_encore_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_encore_tokens_spec(ctx, map, targets)?;
    Ok(Operation::EncoreTokens)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn make_ctx() -> (CardRecord, CardProgram) {
        let rec = CardRecord::default();
        let prog = CardProgram {
            abilities: vec![AbilityIR::default()],
            ..CardProgram::default()
        };
        (rec, prog)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("json object")
    }

    #[test]
    fn encore_tokens_lowers_valid_v6_spec_and_rejects_invalid_shapes() {
        let (rec, prog) = make_ctx();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "encore_tokens",
            "copy_snapshot": "$context.encore_copy_snapshot",
            "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id",
            "source_zone": "$context.encore_source_zone",
        });

        let spec = parse_encore_tokens_spec(&ctx, as_map(&payload), &[]).unwrap();
        assert_eq!(spec.op, "encore_tokens");
        assert_eq!(
            serde_json::from_value::<EncoreTokensSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        let op = lower_encore_tokens(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert_eq!(op, Operation::EncoreTokens);
        assert!(derivs.is_empty());

        // Rejects extra key, missing key, wrong op, mismatched binding, target, and schema v5.
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(parse_encore_tokens_spec(&ctx, as_map(&extra), &[]).is_err());
        assert!(serde_json::from_value::<EncoreTokensSpec>(extra).is_err());

        let mut missing = payload.clone();
        missing.as_object_mut().unwrap().remove("source_zone");
        assert!(lower_encore_tokens(&ctx, as_map(&missing), &[], &mut derivs).is_err());

        let mut wrong_op = payload.clone();
        wrong_op
            .as_object_mut()
            .unwrap()
            .insert("op".into(), json!("create_token"));
        assert!(lower_encore_tokens(&ctx, as_map(&wrong_op), &[], &mut derivs).is_err());

        let mut bad_binding = payload.clone();
        bad_binding
            .as_object_mut()
            .unwrap()
            .insert("copy_snapshot".into(), json!("$source"));
        assert!(lower_encore_tokens(&ctx, as_map(&bad_binding), &[], &mut derivs).is_err());

        assert!(
            lower_encore_tokens(&ctx, as_map(&payload), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_encore_tokens(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }
}
