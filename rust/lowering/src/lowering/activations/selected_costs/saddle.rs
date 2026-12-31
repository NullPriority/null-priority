//! Strict spec parsing and fail-closed rejection for `saddle_threshold` (CR 702.171a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_u64,
};

const SADDLE_MANA_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const SADDLE_ACTIVATION_KEYS: &[&str] = &[
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_spend_restriction",
    "oracle_line",
    "sacrifice_source",
    "saddle_threshold",
    "schema_version",
    "sorcery_speed",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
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
// 7. saddle_threshold (CR 702.171a — 19 blocked_native, 34 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict zero-mana envelope carried inside `ordinary-saddle-activation-v1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SaddleManaSpec {
    #[serde(rename = "B")]
    pub(crate) b: u64,
    #[serde(rename = "C")]
    pub(crate) c: u64,
    #[serde(rename = "G")]
    pub(crate) g: u64,
    #[serde(rename = "GENERIC")]
    pub(crate) generic: u64,
    #[serde(rename = "R")]
    pub(crate) r: u64,
    #[serde(rename = "U")]
    pub(crate) u: u64,
    #[serde(rename = "W")]
    pub(crate) w: u64,
}

/// Strict typed specification for the `ordinary-saddle-activation-v1` handler ability.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SaddleThresholdSpec {
    pub(crate) ability_id: String,
    pub(crate) activation_conditions: Vec<Value>,
    pub(crate) activation_limit: Option<Value>,
    pub(crate) builtin_semantic_key: Option<Value>,
    pub(crate) choices: Vec<Value>,
    pub(crate) color_set_mana_output: Option<Value>,
    pub(crate) complex_symbols: Vec<Value>,
    pub(crate) cost_text: String,
    pub(crate) crew_threshold: Option<u64>,
    pub(crate) discard_source: bool,
    pub(crate) dynamic_mana_output: Option<Value>,
    pub(crate) effect_text: String,
    pub(crate) energy_payment: u64,
    pub(crate) exile_source: bool,
    pub(crate) fixed_mana_outputs: Vec<Value>,
    pub(crate) generic_reduction_per_legendary_creature: u64,
    pub(crate) library_search_types: Vec<Value>,
    pub(crate) life_payment: u64,
    pub(crate) line_index: u64,
    pub(crate) loyalty_delta: Option<Value>,
    pub(crate) mana: SaddleManaSpec,
    pub(crate) mana_ability: bool,
    pub(crate) mana_spend_restriction: Option<Value>,
    pub(crate) oracle_line: String,
    pub(crate) sacrifice_source: bool,
    pub(crate) saddle_threshold: u64,
    pub(crate) schema_version: u64,
    pub(crate) sorcery_speed: bool,
    pub(crate) tap_source: bool,
    pub(crate) target_schema: Option<Value>,
    pub(crate) uncompiled_costs: Vec<Value>,
    pub(crate) untap_source: bool,
    pub(crate) zones: Vec<String>,
}

pub(crate) fn parse_saddle_threshold_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<SaddleThresholdSpec> {
    require_v6(ctx, "saddle_threshold")?;
    require_exact_object_keys(map, SADDLE_ACTIVATION_KEYS, "saddle_threshold")?;

    let mana_obj = map["mana"]
        .as_object()
        .ok_or_else(|| LoweringError::native("saddle_threshold.mana must be an object"))?;
    require_exact_object_keys(mana_obj, SADDLE_MANA_KEYS, "saddle_threshold.mana")?;

    let sv = exact_u64(&map["schema_version"], "saddle_threshold.schema_version")?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "saddle_threshold requires schema_version 1, got {sv}"
        )));
    }
    if !exact_bool(&map["sorcery_speed"], "saddle_threshold.sorcery_speed")? {
        return Err(LoweringError::native(
            "saddle_threshold requires `sorcery_speed: true` (CR 702.171a)",
        ));
    }
    let threshold = exact_u64(
        &map["saddle_threshold"],
        "saddle_threshold.saddle_threshold",
    )?;
    if threshold == 0 {
        return Err(LoweringError::native(
            "saddle_threshold must be positive (CR 702.171a)",
        ));
    }

    let spec: SaddleThresholdSpec = deserialize_strict(map, "saddle_threshold")?;
    if spec.zones != vec!["battlefield".to_string()] {
        return Err(LoweringError::native(
            "saddle_threshold requires `zones: [\"battlefield\"]`",
        ));
    }
    if !spec.activation_conditions.is_empty()
        || !spec.complex_symbols.is_empty()
        || !spec.uncompiled_costs.is_empty()
        || spec.crew_threshold.is_some()
        || spec.mana_ability
        || spec.tap_source
        || spec.untap_source
        || spec.sacrifice_source
        || spec.exile_source
        || spec.discard_source
        || spec.energy_payment != 0
        || spec.life_payment != 0
        || spec.generic_reduction_per_legendary_creature != 0
    {
        return Err(LoweringError::native(
            "saddle_threshold contains unsupported auxiliary activation cost/requirement fields",
        ));
    }
    if spec.mana.b != 0
        || spec.mana.c != 0
        || spec.mana.g != 0
        || spec.mana.generic != 0
        || spec.mana.r != 0
        || spec.mana.u != 0
        || spec.mana.w != 0
    {
        return Err(LoweringError::native(
            "saddle_threshold requires zero mana cost",
        ));
    }
    if spec.effect_text != "This permanent becomes saddled until end of turn." {
        return Err(LoweringError::native(format!(
            "saddle_threshold unexpected effect_text `{}`",
            spec.effect_text
        )));
    }
    Ok(spec)
}

pub(crate) fn reject_saddle_threshold(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    let _spec = parse_saddle_threshold_spec(ctx, map)?;
    Err(LoweringError::native(
        "saddle_threshold requires ActivationCost::saddle_threshold and saddled-until-end-of-turn designation (CR 702.171a)",
    ))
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
    fn saddle_threshold_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "ability_id": "ab2",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": null,
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": "Saddle 3",
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "This permanent becomes saddled until end of turn.",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": [],
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": 0,
            "line_index": 1,
            "loyalty_delta": null,
            "mana": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
            "mana_ability": false,
            "mana_spend_restriction": null,
            "oracle_line": "Saddle 3",
            "sacrifice_source": false,
            "saddle_threshold": 3,
            "schema_version": 1,
            "sorcery_speed": true,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": ["battlefield"],
        });

        let spec = parse_saddle_threshold_spec(&ctx, as_map(&payload)).unwrap();
        assert_eq!(spec.saddle_threshold, 3);
        assert_eq!(
            serde_json::from_value::<SaddleThresholdSpec>(payload.clone()).unwrap(),
            spec
        );
        assert!(reject_saddle_threshold(&ctx, as_map(&payload)).is_err());

        // Rejects extra key, non-sorcery speed, zero threshold, and v5 context.
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&extra)).is_err());

        let mut instant = payload.clone();
        instant
            .as_object_mut()
            .unwrap()
            .insert("sorcery_speed".into(), json!(false));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&instant)).is_err());

        let mut zero = payload.clone();
        zero.as_object_mut()
            .unwrap()
            .insert("saddle_threshold".into(), json!(0));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&zero)).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_saddle_threshold_spec(&ctx_v5, as_map(&payload)).is_err());
    }
}
