//! Fail-closed gain-control gap handlers split from `w7_inst_life.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

pub(crate) fn lower_gain_control_set_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "gain_control_set")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::GainControlSet` variant (19 corpus occ)"
    )))
}

pub(crate) fn lower_gain_control_stack_spell_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("stack_spell_control") {
        return Err(err(
            "gain_control_stack_spell_gap_w7 called without `stack_spell_control`",
        ));
    }
    Err(err(
        "gain_control `stack_spell_control` requires a new `Operation::GainControlStackSpell` variant (3 corpus occ)",
    ))
}
