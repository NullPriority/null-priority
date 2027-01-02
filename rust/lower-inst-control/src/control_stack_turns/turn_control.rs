//! Turn-control lowering (`control_next_turn`).
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use np_lowering_input::context::require_allowed_keys_in_op as require_allowed_keys;

/// Validated fail-closed handler for `control_next_turn` (3 corpus nodes).
pub fn lower_control_next_turn(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("control_next_turn") {
        return Err(err("expected `control_next_turn` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "source",
            "turn_control_lifetime_version",
            "turn_control_compensation_version",
        ],
        "control_next_turn",
    )?;
    Err(err(
        "unsupported effect instruction opcode `control_next_turn`: missing Operation::ControlNextTurn",
    ))
}
