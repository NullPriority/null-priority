//! Strict spec parsing and lowering for `extort` (CR 702.101a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64,
};

const EXTORT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];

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
// 3. extort (CR 702.101a — 14 blocked_native, 20 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `extort`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ExtortSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u64,
    pub(crate) source: String,
    pub(crate) stage: String,
}

pub(crate) fn parse_extort_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ExtortSpec> {
    require_v6(ctx, "extort")?;
    if !targets.is_empty() {
        return Err(LoweringError::native("extort does not accept targets"));
    }
    require_exact_object_keys(map, EXTORT_KEYS, "extort")?;
    if exact_str(&map["op"], "extort.op")? != "extort" {
        return Err(LoweringError::native("extort requires `op: \"extort\"`"));
    }
    let sv = exact_u64(&map["schema_version"], "extort.schema_version")?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "extort requires schema_version 1, got {sv}"
        )));
    }
    let spec: ExtortSpec = deserialize_strict(map, "extort")?;
    if spec.player != "$controller" || spec.source != "$source" || spec.stage != "pay" {
        return Err(LoweringError::native(format!(
            "extort requires player `$controller`, source `$source`, stage `pay` (got `{}`, `{}`, `{}`)",
            spec.player, spec.source, spec.stage
        )));
    }
    Ok(spec)
}

pub(crate) fn lower_extort_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_extort_spec(ctx, map, targets)?;
    Ok(Operation::Extort)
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
    fn extort_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "extort",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source",
            "stage": "pay",
        });

        let spec = parse_extort_spec(&ctx, as_map(&payload), &[]).unwrap();
        assert_eq!(spec.schema_version, 1);
        assert_eq!(spec.stage, "pay");
        assert_eq!(
            serde_json::from_value::<ExtortSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        assert_eq!(
            lower_extort_remaining(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::Extort
        );

        let mut bad_sv = payload.clone();
        bad_sv
            .as_object_mut()
            .unwrap()
            .insert("schema_version".into(), json!(2));
        assert!(parse_extort_spec(&ctx, as_map(&bad_sv), &[]).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_extort_spec(&ctx_v5, as_map(&payload), &[]).is_err());
    }
}
