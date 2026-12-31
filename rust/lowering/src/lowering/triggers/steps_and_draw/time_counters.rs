//! Strict spec parsing for `vanishing_upkeep` and `vanishing_sacrifice` (CR 702.63a).
//!
//! Extracted verbatim from `w8_s01_remaining.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;

use crate::lowering::context::{LoweringContext, LoweringResult};
use crate::lowering::instructions::counters_tokens::placement_s01_remaining::{
    deserialize_strict, validate_fixed_self_counter_base,
};

/// Strict typed specification for `vanishing_upkeep` (`vanishing-upkeep-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VanishingUpkeepSpec {
    pub(crate) op: String,
    pub(crate) action: String,
    pub(crate) amount: u64,
    pub(crate) source: String,
}

/// Strict typed specification for `vanishing_sacrifice` (`vanishing-sacrifice-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VanishingSacrificeSpec {
    pub(crate) op: String,
    pub(crate) action: String,
    pub(crate) amount: u64,
    pub(crate) source: String,
}

pub(crate) fn parse_vanishing_upkeep_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<VanishingUpkeepSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_upkeep")?;
    deserialize_strict(map, "vanishing_upkeep")
}

pub(crate) fn parse_vanishing_sacrifice_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<VanishingSacrificeSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_sacrifice")?;
    deserialize_strict(map, "vanishing_sacrifice")
}
