//! Fail-closed cast-prohibition lowering helpers split from `w7_inst_modifiers_pump`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

pub(crate) fn lower_prohibit_casting_until_end_of_turn_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let player = str_field(map, "player").unwrap_or("unknown");
    Err(err(format!(
        "opcode `prohibit_casting_until_end_of_turn` (player={player}) requires a cast-prohibition Operation variant"
    )))
}
