//! Fail-closed keep-permanents power-limit lowering helpers split from `w7_inst_modifiers_pump`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

pub(crate) fn lower_slaughter_the_strong_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let power_limit = map.get("power_limit").and_then(Value::as_i64);
    Err(err(format!(
        "opcode `slaughter_the_strong_keep_power` (power_limit={power_limit:?}) requires a total-power-bounded creature selection sacrifice Operation"
    )))
}
