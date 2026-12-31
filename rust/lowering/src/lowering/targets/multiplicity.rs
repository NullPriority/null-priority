// Retained because `MaximumTargetsSpec` field reads are currently exercised only through
// derives (`PartialEq`/`Debug`/`Serialize`) and tests in `stat_changes_modify_multi.rs`.
#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_i32, exact_keys as has_exact_keys, exact_str,
    exact_u32,
};

const SELECTED_TARGET_COUNT_KEYS: &[&str] = &["kind", "schema_version"];
const CAST_X_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

pub(crate) fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} is missing required field `{key}`")))
}

/// Target count ceiling parsed from `maximum_targets`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum MaximumTargetsSpec {
    Fixed(u32),
    SelectedTargetCount {
        schema_version: u32,
    },
    CastXEffectAmount {
        coefficient: i32,
        schema_version: u32,
    },
}

/// Validate and parse `maximum_targets` JSON value.
pub(crate) fn parse_maximum_targets(value: &Value, label: &str) -> LoweringResult<MaximumTargetsSpec> {
    if let Some(raw) = value.as_u64() {
        let count = u32::try_from(raw)
            .map_err(|_| LoweringError::native(format!("{label} exceeds u32 range ({raw})")))?;
        if count == 0 {
            return Err(LoweringError::native(format!(
                "{label} must be a positive integer"
            )));
        }
        return Ok(MaximumTargetsSpec::Fixed(count));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!("{label} must be a positive integer or object"))
    })?;
    let kind = exact_str(require_field(obj, "kind", label)?, &format!("{label}.kind"))?;
    match kind {
        "selected_target_count" => {
            if !has_exact_keys(obj, SELECTED_TARGET_COUNT_KEYS) {
                return Err(LoweringError::native(format!(
                    "{label} selected_target_count has unexpected or missing keys"
                )));
            }
            let sv = exact_u32(
                require_field(obj, "schema_version", label)?,
                &format!("{label}.schema_version"),
            )?;
            if sv != 1 {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 for selected_target_count"
                )));
            }
            Ok(MaximumTargetsSpec::SelectedTargetCount { schema_version: sv })
        }
        "cast_x_effect_amount" => {
            if !has_exact_keys(obj, CAST_X_AMOUNT_KEYS) {
                return Err(LoweringError::native(format!(
                    "{label} cast_x_effect_amount has unexpected or missing keys"
                )));
            }
            let sv = exact_u32(
                require_field(obj, "schema_version", label)?,
                &format!("{label}.schema_version"),
            )?;
            if sv != 1 {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 for cast_x_effect_amount"
                )));
            }
            let coeff = exact_i32(
                require_field(obj, "coefficient", label)?,
                &format!("{label}.coefficient"),
            )?;
            if coeff <= 0 {
                return Err(LoweringError::native(format!(
                    "{label}.coefficient must be positive"
                )));
            }
            Ok(MaximumTargetsSpec::CastXEffectAmount {
                coefficient: coeff,
                schema_version: sv,
            })
        }
        other => Err(LoweringError::native(format!(
            "{label}.kind `{other}` is not supported for multi-target modifiers"
        ))),
    }
}
