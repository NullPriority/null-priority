//! Small single-target helpers shared by `bounce` and `tuck`, composing
//! `np_lower_inst_helpers::helpers` to avoid duplicating target-slot grammar.

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_lower_inst_helpers::helpers::{
    is_graveyard_target_list, is_permanent_or_alternatives_target_list, parse_target_slot_ref,
};
use np_lowering_input::context::{LoweringResult, err, str_field};
use serde_json::{Map, Value};

pub(crate) fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

pub(crate) fn require_target_slot<'a>(
    raw: &str,
    targets: &'a [TargetRequirement],
    op: &str,
) -> LoweringResult<(u8, &'a TargetRequirement)> {
    let slot = parse_target_slot_ref(raw).ok_or_else(|| {
        err(format!(
            "`{op}` does not support target binding `{raw}` (expected `$target.<slot>`)"
        ))
    })?;
    let target = targets.get(usize::from(slot)).ok_or_else(|| {
        err(format!(
            "`{op}` target slot {slot} is out of bounds for {} target requirement(s)",
            targets.len()
        ))
    })?;
    Ok((slot, target))
}

pub(crate) fn is_graveyard_target(target: &TargetRequirement) -> bool {
    is_graveyard_target_list(std::slice::from_ref(target))
}

pub(crate) fn is_battlefield_object_target(target: &TargetRequirement) -> bool {
    matches!(target, TargetRequirement::MentorAttackingCreature)
        || is_permanent_or_alternatives_target_list(std::slice::from_ref(target), 6)
}

pub(crate) fn is_source_binding(raw: &str) -> bool {
    matches!(raw, "$source" | "$source.zone_object")
}
