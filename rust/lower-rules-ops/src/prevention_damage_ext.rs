//! Split from `w8_inst_damage_ext.rs`: prevent-all scope `target_ref`
//! (`$source` | `$attached` | `$target.0`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringError, LoweringResult, exact_keys as has_exact_keys, exact_str, require_keys,
};

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const SOURCE_SELF_TOKEN: &str = "$source";
pub const TARGET_0_TOKEN: &str = "$target.0";
pub const TARGET_ATTACHED_TOKEN: &str = "$attached";

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_key_set(
    map: &Map<String, Value>,
    expected: &[&str],
    feature: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(LoweringError::native(format!(
            "{feature} requires exact keys {expected:?}"
        )));
    }
    Ok(())
}

fn parse_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array of strings")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (i, item) in arr.iter().enumerate() {
        out.push(exact_str(item, &format!("{label}[{i}]"))?.to_owned());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 5. Prevent-all scope `target_ref` (`$source` | `$attached`) (25 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum PreventAllTargetRefKind {
    Source,
    Attached,
    Target0,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum PreventAllDamageKindExt {
    Any,
    Combat,
    Noncombat,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PreventAllTargetRefSpec {
    pub(crate) damage_kind: PreventAllDamageKindExt,
    pub(crate) target_ref: PreventAllTargetRefKind,
    pub(crate) source_characteristics_all: Vec<String>,
    pub(crate) source_characteristics_any: Vec<String>,
    pub(crate) source_colors_any: Vec<String>,
    pub(crate) source_controller_relation: String,
    pub(crate) target_controller_relation: String,
}

pub(crate) fn parse_prevent_all_target_ref_v6(
    schema_version: u16,
    entry: &Map<String, Value>,
) -> LoweringResult<PreventAllTargetRefSpec> {
    const FEATURE: &str = "prevent-all scope target_ref";
    require_schema_v6(schema_version, FEATURE)?;
    require_keys(
        &Value::Object(entry.clone()),
        &["damage_kind", "scope"],
        FEATURE,
    )?;

    let damage_kind = match exact_str(
        entry.get("damage_kind").unwrap_or(&Value::Null),
        "entry.damage_kind",
    )? {
        "any" | "all" => PreventAllDamageKindExt::Any,
        "combat" => PreventAllDamageKindExt::Combat,
        "noncombat" => PreventAllDamageKindExt::Noncombat,
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported damage_kind `{other}`"
            )));
        }
    };

    let scope = entry
        .get("scope")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} scope must be an object")))?;
    require_exact_key_set(
        scope,
        &[
            "excluded_source_ref",
            "excluded_target_ref",
            "source_characteristics_all",
            "source_characteristics_any",
            "source_characteristics_none",
            "source_colors_any",
            "source_colors_none",
            "source_controller_relation",
            "source_ref",
            "target_characteristics_all",
            "target_characteristics_any",
            "target_characteristics_none",
            "target_controller_relation",
            "target_kinds",
            "target_ref",
        ],
        "prevent-all scope",
    )?;

    for must_be_null in ["excluded_source_ref", "excluded_target_ref", "source_ref"] {
        if !matches!(scope.get(must_be_null), Some(Value::Null)) {
            return Err(LoweringError::native(format!(
                "{FEATURE} expects `{must_be_null}` to be null"
            )));
        }
    }
    for must_be_empty in [
        "source_characteristics_none",
        "source_colors_none",
        "target_characteristics_all",
        "target_characteristics_any",
        "target_characteristics_none",
        "target_kinds",
    ] {
        let arr = scope
            .get(must_be_empty)
            .and_then(Value::as_array)
            .ok_or_else(|| {
                LoweringError::native(format!("{FEATURE} `{must_be_empty}` must be an array"))
            })?;
        if !arr.is_empty() {
            return Err(LoweringError::native(format!(
                "{FEATURE} `{must_be_empty}` must be empty"
            )));
        }
    }

    let target_ref = match exact_str(
        scope.get("target_ref").unwrap_or(&Value::Null),
        "scope.target_ref",
    )? {
        SOURCE_SELF_TOKEN => PreventAllTargetRefKind::Source,
        TARGET_ATTACHED_TOKEN => PreventAllTargetRefKind::Attached,
        TARGET_0_TOKEN => PreventAllTargetRefKind::Target0,
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported target_ref `{other}` (expected `$source`, `$attached`, or `$target.0`)"
            )));
        }
    };

    Ok(PreventAllTargetRefSpec {
        damage_kind,
        target_ref,
        source_characteristics_all: parse_string_vec(
            scope
                .get("source_characteristics_all")
                .unwrap_or(&Value::Null),
            "scope.source_characteristics_all",
        )?,
        source_characteristics_any: parse_string_vec(
            scope
                .get("source_characteristics_any")
                .unwrap_or(&Value::Null),
            "scope.source_characteristics_any",
        )?,
        source_colors_any: parse_string_vec(
            scope.get("source_colors_any").unwrap_or(&Value::Null),
            "scope.source_colors_any",
        )?,
        source_controller_relation: exact_str(
            scope
                .get("source_controller_relation")
                .unwrap_or(&Value::Null),
            "scope.source_controller_relation",
        )?
        .to_owned(),
        target_controller_relation: exact_str(
            scope
                .get("target_controller_relation")
                .unwrap_or(&Value::Null),
            "scope.target_controller_relation",
        )?
        .to_owned(),
    })
}

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn prevent_all_target_ref_accepts_source_and_attached_only() {
        let entry = json!({
            "damage_kind": "combat",
            "scope": {
                "excluded_source_ref": null,
                "excluded_target_ref": null,
                "source_characteristics_all": [],
                "source_characteristics_any": [],
                "source_characteristics_none": [],
                "source_colors_any": [],
                "source_colors_none": [],
                "source_controller_relation": "any",
                "source_ref": null,
                "target_characteristics_all": [],
                "target_characteristics_any": [],
                "target_characteristics_none": [],
                "target_controller_relation": "any",
                "target_kinds": [],
                "target_ref": "$attached"
            }
        });
        let spec = parse_prevent_all_target_ref_v6(6, entry.as_object().unwrap()).unwrap();
        assert_eq!(spec.damage_kind, PreventAllDamageKindExt::Combat);
        assert_eq!(spec.target_ref, PreventAllTargetRefKind::Attached);

        let mut bad = entry.clone();
        bad["scope"]["target_ref"] = json!("$opponent");
        assert!(parse_prevent_all_target_ref_v6(6, bad.as_object().unwrap()).is_err());
        assert!(parse_prevent_all_target_ref_v6(5, entry.as_object().unwrap()).is_err());
    }
}
