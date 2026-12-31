#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::ManaCost;
use crate::lowering::context::{
    LoweringResult, err, exact_str, exact_u16, require_v6_version as require_v6,
};
use crate::lowering::costs::announced_x::{expect_exact_keys, expect_obj, parse_exact_mana_map};

const MULTIKICKER_TARGET_COST_KEYS: [&str; 3] = ["instance_id", "requirements", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct MultikickerTargetCostSpec {
    pub(crate) instance_id: String,
    pub(crate) requirements: ManaCost,
    pub(crate) schema_version: u16,
}

impl MultikickerTargetCostSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.instance_id.trim().is_empty() {
            return Err(err("multikicker_target_cost.instance_id must be non-empty"));
        }
        if self.schema_version == 0 {
            return Err(err("multikicker_target_cost.schema_version must be >= 1"));
        }
        Ok(())
    }
}

pub(crate) fn parse_multikicker_target_cost(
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
