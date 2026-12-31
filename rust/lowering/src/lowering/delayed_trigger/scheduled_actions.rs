//! Lowering for `schedule_fixed_object_action` delayed triggers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{DelayedScheduleTiming, Operation};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};
use crate::lowering::quantities::lower_counter_kind;

fn require_allowed_keys(
    map: &Map<String, Value>,
    required: &[&str],
    allowed: &[&str],
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}


/// Lower `schedule_fixed_object_action` for closed `end_of_combat` and
/// `next_end_step` `bind_source: true` shapes to
/// `Operation::ScheduleDelayedTrigger`.
///
/// Fails closed on unported `$event.*` / non-source `DelayedObjectBinding`,
/// non-`end_of_combat`/`next_end_step` timings, and unported action payloads.
/// Note: sibling companion `AbilityDefinition` synthesis in
/// `delayed_trigger.rs::collect_from_effect_value` handles both
/// `end_of_combat` and `next_end_step` for `place_counters`, `sacrifice`,
/// and `bounce`, and `end_of_combat` for `remove_counters`.
pub(crate) fn lower_schedule_fixed_object_action(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "schedule_fixed_object_action requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") != Some("schedule_fixed_object_action") {
        return Err(err("expected op `schedule_fixed_object_action`"));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version", "action", "object", "timing"],
        &[
            "op",
            "schema_version",
            "action",
            "object",
            "timing",
            "source",
            "amount",
            "counter",
        ],
    )?;
    let _sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("schedule_fixed_object_action requires integer `schema_version`"))?;
    let action = str_field(map, "action")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `action`"))?;
    let object = str_field(map, "object")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `object`"))?;
    let timing = str_field(map, "timing")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `timing`"))?;

    let schedule_timing = match timing {
        "end_of_combat" => DelayedScheduleTiming::EndOfCombat,
        "next_end_step" => DelayedScheduleTiming::NextEndStep,
        _ => {
            return Err(err(format!(
                "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedScheduleTiming variant for `{timing}`"
            )));
        }
    };
    if object.starts_with("$event.") {
        return Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedObjectBinding for `$event.*` reference"
        )));
    }
    let source_ok = map
        .get("source")
        .and_then(Value::as_str)
        .is_none_or(|src| src == "$source");
    if !matches!(object, "$source" | "$source.zone_object") || !source_ok {
        return Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): only `$source` / `$source.zone_object` bindings are supported"
        )));
    }

    match action {
        "place_counters" => {
            let amount = map
                .get("amount")
                .and_then(Value::as_u64)
                .filter(|&n| n >= 1 && u32::try_from(n).is_ok())
                .ok_or_else(|| {
                    err("schedule_fixed_object_action `place_counters` requires positive integer `amount`")
                })?;
            let _ = amount;
            let counter = str_field(map, "counter").ok_or_else(|| {
                err("schedule_fixed_object_action `place_counters` requires string `counter`")
            })?;
            let _ = lower_counter_kind(counter, ctx.schema_version)?;
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
            })
        }
        "remove_counters" => {
            if schedule_timing != DelayedScheduleTiming::EndOfCombat {
                return Err(err(format!(
                    "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): `remove_counters` is only supported for `end_of_combat`"
                )));
            }
            let amount = map
                .get("amount")
                .and_then(Value::as_u64)
                .filter(|&n| n >= 1 && u32::try_from(n).is_ok())
                .ok_or_else(|| {
                    err("schedule_fixed_object_action `remove_counters` requires positive integer `amount`")
                })?;
            let _ = amount;
            let counter = str_field(map, "counter").ok_or_else(|| {
                err("schedule_fixed_object_action `remove_counters` requires string `counter`")
            })?;
            let _ = lower_counter_kind(counter, ctx.schema_version)?;
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
            })
        }
        "sacrifice" | "bounce" => {
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
            })
        }
        _ => Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing fixed-object action payload for `{action}`"
        ))),
    }
}

fn schedule_fixed_object_companion_id(ctx: &LoweringContext<'_>) -> LoweringResult<String> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("schedule_fixed_object_action requires an active ability context"))?;
    let base = if ability.key.trim().is_empty() {
        ability.ability_id.trim()
    } else {
        ability.key.trim()
    };
    if base.is_empty() {
        return Err(err(
            "schedule_fixed_object_action requires a non-empty ability id",
        ));
    }
    let idx = ctx.current_instruction_index.unwrap_or(0);
    let mut id = format!("{base}:delayed:{idx}");
    if let Some(mode) = ctx.current_mode {
        id.push_str(&format!(":m{mode}"));
    }
    let depth = usize::from(ctx.instruction_child_depth).min(ctx.instruction_children.len());
    for child in ctx.instruction_children[..depth].iter().flatten() {
        let tag = match child.branch {
            InstructionBranch::Sequence => "s".to_string(),
            InstructionBranch::Optional => "o".to_string(),
            InstructionBranch::Then => "t".to_string(),
            InstructionBranch::Else => "e".to_string(),
            InstructionBranch::OptionBranch { index } => format!("b{index}"),
        };
        id.push_str(&format!(":{tag}{}", child.slot));
    }
    Ok(id)
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn schedule_fixed_object_action_end_of_combat_and_rejects() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();


        let sfoa = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        let sfoa_event = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$event.damaged_permanent",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_event, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedObjectBinding")
        );

        let sfoa_timing = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_turn"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_timing, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );
    }

    #[test]
    fn schedule_fixed_object_action_next_end_step_shapes() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Wired: next_end_step + bounce (Mangara's Blessing, Sakashima the Impostor)
        let sfoa_bounce_end = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 5,
            "action": "bounce",
            "object": "$source.zone_object",
            "timing": "next_end_step"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_bounce_end, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        // Wired: next_end_step + sacrifice (Brackwater Elemental)
        let sfoa_sac_end = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "sacrifice",
            "object": "$source.zone_object",
            "timing": "next_end_step"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_sac_end, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        // Missing AST: if_target_dies_this_turn timing (Together Forever / Saffi Eriksdotter / Kelsien)
        let sfoa_dies = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 9,
            "action": "return_to_owner_hand",
            "object": "$target.0",
            "timing": "if_target_dies_this_turn"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_dies, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );

        // Missing AST: destroy on $source.zone_object (Cinder Wall)
        let sfoa_destroy = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$source.zone_object",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_destroy, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("missing fixed-object action payload")
        );

        // Wired: end_of_combat + remove_counters on $source.zone_object (Clockwork Dragon)
        let sfoa_remove = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "remove_counters",
            "amount": 1,
            "counter": "+1/+1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        // Reject: remove_counters with non-end_of_combat timing, zero amount, or unknown counter
        let sfoa_remove_end_step = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "remove_counters",
            "amount": 1,
            "counter": "+1/+1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "next_end_step"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_end_step, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("only supported for `end_of_combat`")
        );

        let sfoa_remove_zero = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "remove_counters",
            "amount": 0,
            "counter": "+1/+1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_zero, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("positive integer `amount`")
        );

        let sfoa_remove_bad_counter = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "remove_counters",
            "amount": 1,
            "counter": "nonexistent_counter_xyz",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_bad_counter, &[], &mut derivs)
                .is_err()
        );

        // Schema v6 gate on schedule_fixed_object_action
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_schedule_fixed_object_action(&ctx_v5, &sfoa_bounce_end, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );
    }
}
