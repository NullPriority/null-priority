//! Strict spec parsing for `vanishing_upkeep` and `vanishing_sacrifice` (CR 702.63a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};

fn deserialize_strict<T: for<'de> Deserialize<'de>>(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<T> {
    serde_json::from_value(Value::Object(map.clone()))
        .map_err(|e| LoweringError::native(format!("{label} strict schema decode failed: {e}")))
}

/// Strict typed specification for `vanishing_upkeep` (`vanishing-upkeep-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VanishingUpkeepSpec {
    pub op: String,
    pub action: String,
    pub amount: u64,
    pub source: String,
}

/// Strict typed specification for `vanishing_sacrifice` (`vanishing-sacrifice-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VanishingSacrificeSpec {
    pub op: String,
    pub action: String,
    pub amount: u64,
    pub source: String,
}

pub fn parse_vanishing_upkeep_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    validate_fixed_self_counter_base: impl FnOnce(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &str,
    ) -> LoweringResult<()>,
) -> LoweringResult<VanishingUpkeepSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_upkeep")?;
    deserialize_strict(map, "vanishing_upkeep")
}

pub fn parse_vanishing_sacrifice_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    validate_fixed_self_counter_base: impl FnOnce(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &str,
    ) -> LoweringResult<()>,
) -> LoweringResult<VanishingSacrificeSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_sacrifice")?;
    deserialize_strict(map, "vanishing_sacrifice")
}
