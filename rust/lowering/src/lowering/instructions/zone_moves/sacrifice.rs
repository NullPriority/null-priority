//! Closed lowering helpers for `sacrifice`, `sacrifice_all`, and `edict`
//! (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err,
    require_exact_keys_for_op as require_exact_keys,
};

use super::destruction::{is_source_binding, req_str};

/// Closed lowerer for `"sacrifice"`.
///
/// Only source self-sacrifice (`card == "$source" | "$source.zone_object"`) is
/// representable on `Operation::SacrificeSource`. All other targets, player-chosen
/// sacrifices, and reveal followups fail closed.
pub(crate) fn lower_sacrifice(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "sacrifice")?;
    let card = req_str(map, "card", "sacrifice")?;
    if is_source_binding(card) && targets.is_empty() {
        return Ok(Operation::SacrificeSource);
    }
    Err(err(format!(
        "`sacrifice` only supports source self-sacrifice (`Operation::SacrificeSource`); binding `{card}` has no native Operation variant"
    )))
}

/// Fail-closed lowerer for `"sacrifice_all"`.
///
/// No native mass-sacrifice `Operation` variant exists yet.
pub(crate) fn lower_sacrifice_all(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`sacrifice_all` is blocked: no native mass-sacrifice Operation variant exists",
    ))
}

/// Fail-closed lowerer for `"edict"`.
///
/// No native opponent/player-chooses-permanent-to-sacrifice `Operation` variant exists yet.
pub(crate) fn lower_edict(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`edict` is blocked: no native player-choice sacrifice Operation variant exists",
    ))
}

