//! Optional tap-state choices bound to one fixed battlefield target group member.

use super::{LoweringContext, LoweringResult, Operation, RecipientRef, TargetRequirement, err};
use crate::lowering::instructions::damage_life::resolve_target_group_slot_ref;
use crate::lowering::targets::is_permanent_target_list;
use serde_json::{Map, Value, json};

pub(crate) fn has_distinct_pair(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.event == "resolve" && ability.active_zone == "stack" && ability.modes.is_empty()
        && (matches!(ability.effects.as_slice(), [first, second] if first["op"] == "choose_option"
            && second["op"] == "choose_option") || matches!(ability.effects.as_slice(), [first, second, cipher]
                if first["op"] == "choose_option" && second["op"] == "choose_option"
                    && *cipher == json!({"op":"encode_cipher"})))
        && ability.effects[..2].iter().all(|operation| {
            operation["target"].as_str().is_some_and(|reference| reference.starts_with("$target_group."))
                && operation.pointer("/then_by_choice/tap").is_some()
                && operation.pointer("/then_by_choice/untap").is_some()
        })
}

pub(crate) fn lower_pair_group(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<_np_rules_native::game::artifacts::TargetGroup>> {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    let mut groups = crate::lowering::targets::lower_target_groups(ctx, schema)?;
    for group in &mut groups {
        if group.count == (TargetCount::Range { minimum: 1, maximum: 1 }) {
            group.count = TargetCount::Fixed(1);
        }
    }
    if groups != _np_rules_native::game::artifacts::TargetGroup::distinct_permanent_pair() {
        return Err(err("Paired tap-state choices require two distinct permanent targets"));
    }
    Ok(groups)
}

pub(crate) fn lower_pair_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    groups: &[_np_rules_native::game::artifacts::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::TargetGroup;
    if groups != TargetGroup::distinct_permanent_pair() {
        return Err(err("Paired tap-state choices lost their distinct roles"));
    }
    let requirements = groups.iter().map(|group| group.requirement.clone()).collect::<Vec<_>>();
    let reference = map.get("target").and_then(Value::as_str)
        .ok_or_else(|| err("Missing paired tap-state target"))?;
    let operation = lower_grouped_choice(ctx, map, &requirements, reference)?;
    if !matches!(&operation, Operation::ChooseOption { target: Some(slot), .. }
        if Some(usize::from(*slot)) == ctx.current_instruction_index)
    {
        return Err(err("Each tap-state choice must resolve its own target in printed order"));
    }
    Ok(operation)
}

pub(super) fn lower_grouped_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    reference: &str,
) -> LoweringResult<Operation> {
    let invalid = || err("Grouped tap-state choice must preserve its target, three choices and controller");
    if ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(|ability| ability.event == "resolve"
            && ability.active_zone == "stack" && ability.modes.is_empty())
        || !["permanent.tap_state.optional_choice", "permanent.tap.effect",
             "permanent.untap.effect", "target.revalidate_resolution"]
            .iter().all(|capability| ctx.has_capability(capability))
        || json!({
            "op":"choose_option", "player":"$controller",
            "prompt":"Tap, untap, or leave the target unchanged.", "target":reference,
            "options":[{"id":"tap","label":"Tap"},{"id":"untap","label":"Untap"},
                       {"id":"decline","label":"Leave unchanged"}],
            "then_by_choice":{"tap":[{"op":"tap","card":reference}],
                              "untap":[{"op":"untap","card":reference}],"decline":[]}
        }).as_object() != Some(map)
    {
        return Err(invalid());
    }
    let target = resolve_target_group_slot_ref(ctx, reference, targets)?;
    if !targets.get(usize::from(target))
        .is_some_and(|requirement| is_permanent_target_list(std::slice::from_ref(requirement)))
    {
        return Err(invalid());
    }
    Ok(Operation::ChooseOption {
        player: RecipientRef::Controller,
        target: Some(target),
        options: vec![vec![Operation::TapTarget { target }],
                      vec![Operation::UntapTarget { target }], vec![]],
    })
}
