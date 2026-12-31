#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::TargetDivisionTotal;
use crate::lowering::context::{
    LoweringResult, err, exact_str, exact_u16, exact_u32, require_v6_version as require_v6,
};
use crate::lowering::costs::announced_x::{expect_exact_keys, expect_obj};

const DAMAGE_ALLOC_KEYS: [&str; 2] = ["amount", "schema_version"];
const DAMAGE_ALLOC_AMOUNT_KEYS: [&str; 3] = ["double_from", "increment", "kind"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DamageAllocationAmountKind {
    X,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DamageAllocationAmountSpec {
    pub(crate) double_from: Option<String>,
    pub(crate) increment: u32,
    pub(crate) kind: DamageAllocationAmountKind,
}

impl DamageAllocationAmountSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if let Some(df) = &self.double_from {
            if df.is_empty() {
                return Err(err(
                    "damage_allocation.amount.double_from must be non-empty when set",
                ));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DamageAllocationSpec {
    pub(crate) amount: DamageAllocationAmountSpec,
    pub(crate) schema_version: u16,
}

impl DamageAllocationSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version == 0 {
            return Err(err("damage_allocation.schema_version must be >= 1"));
        }
        self.amount.validate()
    }

    /// Lower this announced-X damage allocation to the existing runtime `TargetDivisionTotal::AnnouncedX`.
    pub(crate) fn to_target_division_total(&self) -> LoweringResult<TargetDivisionTotal> {
        self.validate()?;
        let double_from = match &self.amount.double_from {
            None => None,
            Some(raw) => {
                let threshold = raw.parse::<u32>().map_err(|_| {
                    err(format!(
                        "damage_allocation.amount.double_from {raw:?} is not a positive u32 threshold"
                    ))
                })?;
                if threshold == 0 {
                    return Err(err(
                        "damage_allocation.amount.double_from must be >= 1 when set",
                    ));
                }
                if self.amount.increment != 0 {
                    return Err(err(
                        "damage_allocation.amount cannot combine double_from with a nonzero increment",
                    ));
                }
                Some(threshold)
            }
        };
        Ok(TargetDivisionTotal::AnnouncedX {
            increment: self.amount.increment,
            double_from,
        })
    }
}

pub(crate) fn parse_damage_allocation_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageAllocationSpec> {
    require_v6(schema_version, "damage_allocation")?;
    let map = expect_obj(value, "damage_allocation")?;
    expect_exact_keys(map, &DAMAGE_ALLOC_KEYS, "damage_allocation")?;
    let sv = exact_u16(&map["schema_version"], "damage_allocation.schema_version")?;
    let amt_map = expect_obj(&map["amount"], "damage_allocation.amount")?;
    expect_exact_keys(
        amt_map,
        &DAMAGE_ALLOC_AMOUNT_KEYS,
        "damage_allocation.amount",
    )?;
    let double_from = match &amt_map["double_from"] {
        Value::Null => None,
        Value::Number(_) => {
            let threshold = exact_u32(
                &amt_map["double_from"],
                "damage_allocation.amount.double_from",
            )?;
            if threshold == 0 {
                return Err(err(
                    "damage_allocation.amount.double_from must be >= 1 when set",
                ));
            }
            Some(threshold.to_string())
        }
        other => Some(exact_str(other, "damage_allocation.amount.double_from")?.to_string()),
    };
    let increment = exact_u32(&amt_map["increment"], "damage_allocation.amount.increment")?;
    let kind = match exact_str(&amt_map["kind"], "damage_allocation.amount.kind")? {
        "x" => DamageAllocationAmountKind::X,
        other => {
            return Err(err(format!(
                "damage_allocation.amount.kind has unsupported value {other:?}"
            )));
        }
    };
    let spec = DamageAllocationSpec {
        amount: DamageAllocationAmountSpec {
            double_from,
            increment,
            kind,
        },
        schema_version: sv,
    };
    spec.validate()?;
    Ok(spec)
}
