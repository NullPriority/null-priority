#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use np_card_program::artifacts::ManaCost;
use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, exact_str, exact_u16, require_v6_version as require_v6,
};
use np_lowering_input::input::AbilityIR;
use crate::costs::announced_x::{expect_exact_keys, expect_obj, parse_exact_mana_map};

const MULTIKICKER_TARGET_COST_KEYS: [&str; 3] = ["instance_id", "requirements", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultikickerTargetCostSpec {
    pub instance_id: String,
    pub requirements: ManaCost,
    pub schema_version: u16,
}

impl MultikickerTargetCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.instance_id.trim().is_empty() {
            return Err(err("multikicker_target_cost.instance_id must be non-empty"));
        }
        if self.schema_version == 0 {
            return Err(err("multikicker_target_cost.schema_version must be >= 1"));
        }
        Ok(())
    }
}

pub fn parse_multikicker_target_cost(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MultikickerTargetCostSpec> {
    require_v6(schema_version, "multikicker_target_cost")?;
    let map = expect_obj(value, "multikicker_target_cost")?;
    expect_exact_keys(map, &MULTIKICKER_TARGET_COST_KEYS, "multikicker_target_cost")?;
    let spec = MultikickerTargetCostSpec {
        instance_id: exact_str(&map["instance_id"], "multikicker_target_cost.instance_id")?
            .to_string(),
        requirements: parse_exact_mana_map(
            &map["requirements"],
            "multikicker_target_cost.requirements",
        )?,
        schema_version: exact_u16(
            &map["schema_version"],
            "multikicker_target_cost.schema_version",
        )?,
    };
    spec.validate()?;
    Ok(spec)
}

/// Resolve the add-on slot index for a multikicker `instance_id`, checking
/// `ability.handlers` first and falling back to current-face abilities in
/// `ctx.program.abilities` (where corpus `casting.multikicker.fixed-mana.v1`
/// lives on `static:front:n1`).
pub fn resolve_multikicker_addon_slot(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    instance_id: &str,
) -> LoweringResult<u16> {
    let find_in = |handlers: &[Value], slot: &mut u16| -> LoweringResult<Option<u16>> {
        for handler in handlers {
            let Some(obj) = handler.as_object() else {
                continue;
            };
            if obj.get("handler_id").and_then(Value::as_str)
                == Some(super::MULTIKICKER_COST_HANDLER)
            {
                let matches = obj
                    .get("multikicker")
                    .or_else(|| obj.get("cost"))
                    .or_else(|| obj.get("addon"))
                    .and_then(Value::as_object)
                    .and_then(|c| c.get("instance_id").and_then(Value::as_str))
                    == Some(instance_id);
                if matches {
                    return Ok(Some(*slot));
                }
                *slot = slot
                    .checked_add(1)
                    .ok_or_else(|| err("repeatable addon slot overflow"))?;
            }
        }
        Ok(None)
    };
    let mut slot: u16 = 0;
    if let Some(found) = find_in(&ability.handlers, &mut slot)? {
        return Ok(found);
    }
    let mut face_slot: u16 = 0;
    for source in &ctx.program.abilities {
        if !ctx.is_current_face(source) {
            continue;
        }
        if let Some(found) = find_in(&source.handlers, &mut face_slot)? {
            return Ok(found);
        }
    }
    Err(err(format!(
        "multikicker target lacks its authenticated add-on slot for `{instance_id}`"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn multikicker_target_cost_comet_storm_and_fail_closed() {
        let comet = json!({
            "instance_id": "front:multikicker:line:1",
            "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
            "schema_version": 1
        });
        assert!(parse_multikicker_target_cost(5, &comet).is_err());
        let parsed = parse_multikicker_target_cost(6, &comet).unwrap();
        assert_eq!(parsed.instance_id, "front:multikicker:line:1");
        assert_eq!(parsed.requirements.generic, 1);
        assert_eq!(parsed.schema_version, 1);

        let mut extra = comet;
        extra["extra"] = json!(true);
        assert!(parse_multikicker_target_cost(6, &extra).is_err());
    }
}
