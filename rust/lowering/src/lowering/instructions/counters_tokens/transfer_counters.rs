//! Counter transfer fail-closed lowering helpers split from `w7_inst_counters`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

// ============================================================================
// Verified fail-closed helpers (not hooked into OPCODE_TABLE)
// ============================================================================

/// Fail-closed diagnostic helper for `offer_modular_counter_transfer` (dist=20).
#[allow(dead_code)]
pub(crate) fn reject_offer_modular_counter_transfer(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "offer_modular_counter_transfer requires an LKI modular counter-transfer Operation variant",
    ))
}
