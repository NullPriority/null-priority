//! Fail-closed phasing and blink gap handlers extracted verbatim from
//! `w9_copy_clone_phase`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// Fail-closed handler for `phase_out` (0 exact corpus rows; corpus uses
/// `phase_out_permanent` [34]).
pub(crate) fn lower_phase_out(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `phase_out` is not supported; use `phase_out_permanent` for Operation::PhaseOutPermanent / Operation::PhaseOutSource",
    ))
}

/// Fail-closed handler for `phase_in` (0 exact corpus rows).
pub(crate) fn lower_phase_in(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `phase_in` requires a new Operation::PhaseIn variant",
    ))
}

/// Fail-closed handler for `blink` (0 exact corpus rows; corpus uses card-specific
/// `p2_b3_15_gilraen_blink` [1] and `p2_b2_10_blink_*` [2]).
pub(crate) fn lower_blink(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `blink` requires a dedicated exile-and-return Operation or linked-exile decomposition",
    ))
}
