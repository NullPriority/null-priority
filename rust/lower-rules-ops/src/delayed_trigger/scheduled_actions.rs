//! Lowering for `schedule_fixed_object_action` delayed triggers.

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, Operation,
};
use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_game_types::object::Zone;
use np_card_program::artifacts::instruction_path::InstructionBranch;
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{LoweringContext, LoweringResult, as_u16, err, str_field};
use np_lower_queries::quantities::lower_counter_kind;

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


fn graveyard_return_pair(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    lower_trigger: crate::LowerTriggerFn<'_>,
) -> Option<(DelayedObjectBinding, DelayedFixedObjectAction)> {
    let ability = ctx.current_ability?;
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || !ctx.has_capability("trigger.delayed.fixed_object_action")
        || map.len() != 5 || str_field(map, "op") != Some("schedule_fixed_object_action")
        || str_field(map, "timing") != Some("next_end_step")
    {
        return None;
    }
    match (str_field(map, "action")?, str_field(map, "object")?, map.get("schema_version")?.as_u64()?) {
        ("return_source_death_to_owner_hand", "$context.death_battlefield_arrivals", 12)
            if ability.event == "permanent.graveyard.self"
                && ctx.has_capability("trigger.delayed.source_death_owner_hand") =>
            Some((DelayedObjectBinding::SourceDeathArrival, DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand)),
        ("return_source_death_to_owner_hand", "$context.death_battlefield_arrivals", 12)
            if ability.event == "permanent.graveyard"
                && ctx.has_capability("trigger.delayed.source_death_owner_hand")
                && (ctx.has_capability("trigger.delayed.other_controlled_death_owner_hand")
                    || ctx.has_capability("trigger.delayed.other_multicolored_death_owner_hand"))
                && matches!(lower_trigger(ctx, ability).ok().flatten(),
                    Some(np_card_program::artifacts::AbilityKind::Triggered { event })
                        if event.is_observed_death_owner_hand()) =>
            Some((DelayedObjectBinding::ObservedCreatureDeathArrival, DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand)),
        ("return_paid_sacrifice_to_owner", "$context.paid_sacrifice_arrivals", 17)
            if ability.event == "activate"
                && ctx.has_capability("activation.sacrifice_nontoken.delayed_end_step_return") =>
            Some((DelayedObjectBinding::PaidSacrificeArrival, DelayedFixedObjectAction::ReturnSacrificeArrivalToOwnerBattlefield)),
        _ => None,
    }
}

pub(super) fn source_bound_return(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> bool {
    ctx.schema_version >= 6 && ctx.current_ability.is_some_and(|ab| {
        ab.event == "permanent.graveyard" && ab.active_zone == "battlefield"
            && ab.target_schema.is_none() && ab.effects.len() == 1
            && ab.has_capability("trigger.delayed.source_bound_graveyard_return")
            && ab.has_capability("effect.choice.optional_fixed")
            && ab.has_capability("trigger.delayed.fixed_object_action")
            && ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                {"all":[{"field":"types","op":"contains_any","value":["creature"]},
                         {"field":"power","op":"lte","value":1}]},
                {"field":"owner","op":"eq","value":"$source.controller"}
            ]}))
    }) && serde_json::json!({
        "op":"schedule_fixed_object_action", "action":"source_bound_return",
        "object":"$context.small_creature_death_arrivals", "source":"$source.zone_object",
        "schema_version":8, "timing":"next_end_step"
    }).as_object() == Some(map)
}

/// Synthesize the companion `DelayedBoundary` operation for supported
/// `schedule_fixed_object_action` shapes so `delayed_trigger.rs` and
/// `lower_schedule_fixed_object_action` share one contract.
pub fn companion_op_for_schedule_fixed_object_action(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    timing: Option<&str>,
    lower_trigger: crate::LowerTriggerFn<'_>,
) -> Option<Operation> {
    if source_bound_return(ctx, map) {
        return Some(Operation::OptionalControlled {
            optional: np_card_program::artifacts::recipient::OptionalControlled {
                actor: np_card_program::artifacts::RecipientRef::Controller,
                body: vec![Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                }],
            },
        });
    }
    if let Some((_, action)) = graveyard_return_pair(ctx, map, lower_trigger) {
        return Some(Operation::ApplyDelayedReferredObject { action });
    }
    let object = map.get("object").and_then(Value::as_str)?;
    let action = map.get("action").and_then(Value::as_str)?;
    let is_source = matches!(object, "$source" | "$source.zone_object");
    let is_event = matches!(
        object,
        "$event.block_counterpart" | "$event.damaged_permanent" | "$event.permanent_object"
    );
    if !is_source && !is_event {
        return None;
    }
    match action {
        "place_counters" if is_source => map
            .get("amount")
            .and_then(Value::as_u64)
            .and_then(|n| u32::try_from(n).ok())
            .filter(|&n| n >= 1)
            .zip(map.get("counter").and_then(Value::as_str))
            .and_then(|(count, counter)| {
                np_lower_queries::quantities::lower_counter_kind(counter, ctx.schema_version)
                    .ok()
                    .map(|kind| Operation::AddSourceCounters { kind, count })
            }),
        "remove_counters" if is_source && timing == Some("end_of_combat") => map
            .get("amount")
            .and_then(Value::as_u64)
            .and_then(|n| u32::try_from(n).ok())
            .filter(|&n| n >= 1)
            .zip(map.get("counter").and_then(Value::as_str))
            .and_then(|(count, counter)| {
                np_lower_queries::quantities::lower_counter_kind(counter, ctx.schema_version)
                    .ok()
                    .map(|kind| Operation::RemoveCounters {
                        target: None,
                        kind,
                        count,
                    })
            }),
        "sacrifice" if is_source => Some(Operation::SacrificeSource),
        "bounce" if is_source => Some(Operation::MoveSourceToOwnerZone {
            destination: Zone::Hand,
            position: None,
        }),
        "destroy" => Some(Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::Destroy {
                regeneration: RegenerationPolicy::Allowed,
            },
        }),
        "exile" => Some(Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::Exile,
        }),
        "sacrifice" => Some(Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::Sacrifice,
        }),
        "bounce" | "return_to_owner_hand" => Some(Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::ReturnToOwnerHand,
        }),
        "phase_out" => Some(Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::PhaseOut,
        }),
        _ => None,
    }
}

/// Lower `schedule_fixed_object_action` for closed `end_of_combat` and
/// `next_end_step` shapes to `Operation::ScheduleDelayedTrigger`.
///
/// Supports `$source` / `$source.zone_object` as well as exact incarnation
/// `DelayedObjectBinding` references (`$event.block_counterpart`,
/// `$event.damaged_permanent`, `$event.permanent_object`) for `destroy`,
/// `exile`, `sacrifice`, `bounce`/`return_to_owner_hand`, and `phase_out`.
/// Fails closed on unported timings (e.g. `if_target_dies_this_turn`),
/// `$context.*`/`$target.*`/unknown `$event.*` bindings, and counter actions
/// on event bindings.
pub fn lower_schedule_fixed_object_action(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: crate::LowerTriggerFn<'_>,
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
    if source_bound_return(ctx, map) && _targets.is_empty() {
        return Ok(Operation::ScheduleDelayedTrigger {
            timing: schedule_timing, ability_id: schedule_fixed_object_companion_id(ctx)?,
            bind_source: true, object_binding: Some(DelayedObjectBinding::SmallOwnedDeathArrival),
        });
    }
    if let Some((binding, _)) = graveyard_return_pair(ctx, map, lower_trigger) {
        if !_targets.is_empty() {
            return Err(err("delayed graveyard return cannot carry targets"));
        }
        return Ok(Operation::ScheduleDelayedTrigger {
            timing: schedule_timing,
            ability_id: schedule_fixed_object_companion_id(ctx)?,
            bind_source: false,
            object_binding: Some(binding),
        });
    }
    let source_ok = map
        .get("source")
        .and_then(Value::as_str)
        .is_none_or(|src| src == "$source");
    if !source_ok {
        return Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): only `$source` source binding is supported"
        )));
    }
    let event_binding = match object {
        "$source" | "$source.zone_object" => None,
        "$event.block_counterpart" => Some(DelayedObjectBinding::EventBlockCounterpart),
        "$event.damaged_permanent" => Some(DelayedObjectBinding::EventDamagedPermanent),
        "$event.permanent_object" => Some(DelayedObjectBinding::EventPermanentObject),
        _ if object.starts_with("$event.") => {
            return Err(err(format!(
                "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedObjectBinding for `$event.*` reference"
            )));
        }
        _ => {
            return Err(err(format!(
                "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): only `$source`, `$source.zone_object`, `$event.block_counterpart`, `$event.damaged_permanent`, and `$event.permanent_object` bindings are supported"
            )));
        }
    };

    match action {
        "place_counters" => {
            if event_binding.is_some() {
                return Err(err(format!(
                    "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedObjectBinding for `place_counters` on `$event.*`"
                )));
            }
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
                object_binding: None,
            })
        }
        "remove_counters" => {
            if event_binding.is_some() {
                return Err(err(format!(
                    "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedObjectBinding for `remove_counters` on `$event.*`"
                )));
            }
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
                object_binding: None,
            })
        }
        "sacrifice" | "bounce" if event_binding.is_none() => {
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
                object_binding: None,
            })
        }
        "destroy" | "exile" | "sacrifice" | "bounce" | "return_to_owner_hand" | "phase_out" => {
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            let (bind_source, object_binding) = match event_binding {
                Some(DelayedObjectBinding::EventPermanentObject) => {
                    (false, Some(DelayedObjectBinding::EventPermanentObject))
                }
                Some(binding) => (true, Some(binding)),
                None => (true, Some(DelayedObjectBinding::Source)),
            };
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source,
                object_binding,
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
    const NO_TRIGGER: crate::LowerTriggerFn<'_> = &|_ctx, _ab| Ok(None);

    use super::*;
    use serde_json::json;

    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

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
            lower_schedule_fixed_object_action(&ctx, &sfoa, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: None,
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_event, &[], &mut derivs, NO_TRIGGER)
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_timing, &[], &mut derivs, NO_TRIGGER)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );
    }

    #[test]
    fn delayed_graveyard_return_requires_matching_binding_and_companion() {
        let (record, program) = make_record_and_program();
        for (event, cap, sv, action, object, expected) in [
            ("permanent.graveyard.self", "trigger.delayed.source_death_owner_hand", 12,
             "return_source_death_to_owner_hand", "$context.death_battlefield_arrivals", DelayedObjectBinding::SourceDeathArrival),
            ("activate", "activation.sacrifice_nontoken.delayed_end_step_return", 17,
             "return_paid_sacrifice_to_owner", "$context.paid_sacrifice_arrivals", DelayedObjectBinding::PaidSacrificeArrival),
        ] {
            let ab = make_ability(event, "battlefield", &[], &["trigger.delayed.fixed_object_action", cap]);
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ab);
            let mut map = parse_obj(json!({
                "op":"schedule_fixed_object_action","schema_version":sv,"timing":"next_end_step",
                "object":object,"action":action
            }));
            assert!(matches!(
                lower_schedule_fixed_object_action(&ctx, &map, &[], &mut vec![], NO_TRIGGER).unwrap(),
                Operation::ScheduleDelayedTrigger { timing: DelayedScheduleTiming::NextEndStep,
                    bind_source: false, object_binding: Some(binding), .. } if binding == expected
            ));
            assert!(companion_op_for_schedule_fixed_object_action(&ctx, &map, Some("next_end_step"), NO_TRIGGER).is_some());
            map.insert("schema_version".into(), json!(11));
            assert!(lower_schedule_fixed_object_action(&ctx, &map, &[], &mut vec![], NO_TRIGGER).is_err());
        }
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_bounce_end, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: None,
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_sac_end, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: None,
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_dies, &[], &mut derivs, NO_TRIGGER)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );

        // Wired: destroy on $source.zone_object (Cinder Wall)
        let sfoa_destroy = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$source.zone_object",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_destroy, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: Some(DelayedObjectBinding::Source),
            }
        );
        assert_eq!(
            companion_op_for_schedule_fixed_object_action(&ctx, &sfoa_destroy, Some("end_of_combat"), NO_TRIGGER),
            Some(Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::Destroy {
                    regeneration: RegenerationPolicy::Allowed,
                },
            })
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: None,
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_end_step, &[], &mut derivs, NO_TRIGGER)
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_zero, &[], &mut derivs, NO_TRIGGER)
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
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove_bad_counter, &[], &mut derivs, NO_TRIGGER)
                .is_err()
        );

        // Schema v6 gate on schedule_fixed_object_action
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_schedule_fixed_object_action(&ctx_v5, &sfoa_bounce_end, &[], &mut derivs, NO_TRIGGER)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );
    }

    #[test]
    fn schedule_fixed_object_action_event_bindings_and_rejects() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("creature.blocks", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Deathgazer: block counterpart destroy at end_of_combat
        let block_destroy = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$event.block_counterpart",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &block_destroy, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: Some(DelayedObjectBinding::EventBlockCounterpart),
            }
        );
        assert_eq!(
            companion_op_for_schedule_fixed_object_action(&ctx, &block_destroy, Some("end_of_combat"), NO_TRIGGER),
            Some(Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::Destroy {
                    regeneration: RegenerationPolicy::Allowed,
                },
            })
        );

        // Wall of Tears: block counterpart bounce at end_of_combat
        let block_bounce = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "bounce",
            "object": "$event.block_counterpart",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &block_bounce, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: Some(DelayedObjectBinding::EventBlockCounterpart),
            }
        );
        assert_eq!(
            companion_op_for_schedule_fixed_object_action(&ctx, &block_bounce, Some("end_of_combat"), NO_TRIGGER),
            Some(Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::ReturnToOwnerHand,
            })
        );

        // Sosuke, Son of Seshiro: damaged permanent destroy at end_of_combat
        let dmg_destroy = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$event.damaged_permanent",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &dmg_destroy, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
                object_binding: Some(DelayedObjectBinding::EventDamagedPermanent),
            }
        );

        // Teferi's Veil: attacking permanent phase_out at end_of_combat
        let attack_phase = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 7,
            "action": "phase_out",
            "object": "$event.permanent_object",
            "timing": "end_of_combat"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &attack_phase, &[], &mut derivs, NO_TRIGGER).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: false,
                object_binding: Some(DelayedObjectBinding::EventPermanentObject),
            }
        );
        assert_eq!(
            companion_op_for_schedule_fixed_object_action(&ctx, &attack_phase, Some("end_of_combat"), NO_TRIGGER),
            Some(Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::PhaseOut,
            })
        );

        // Exile & sacrifice event bindings at next_end_step
        for (action, expected_companion) in [
            ("exile", DelayedFixedObjectAction::Exile),
            ("sacrifice", DelayedFixedObjectAction::Sacrifice),
            ("return_to_owner_hand", DelayedFixedObjectAction::ReturnToOwnerHand),
        ] {
            let op = parse_obj(json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 1,
                "action": action,
                "object": "$event.damaged_permanent",
                "timing": "next_end_step"
            }));
            assert_eq!(
                lower_schedule_fixed_object_action(&ctx, &op, &[], &mut derivs, NO_TRIGGER).unwrap(),
                Operation::ScheduleDelayedTrigger {
                    timing: DelayedScheduleTiming::NextEndStep,
                    ability_id: "test:ab1:delayed:0".to_string(),
                    bind_source: true,
                    object_binding: Some(DelayedObjectBinding::EventDamagedPermanent),
                }
            );
            assert_eq!(
                companion_op_for_schedule_fixed_object_action(&ctx, &op, Some("next_end_step"), NO_TRIGGER),
                Some(Operation::ApplyDelayedReferredObject {
                    action: expected_companion,
                })
            );
        }

        // Malformed / unported rejections remain fail-closed.
        let unknown_event = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$event.unknown_ref",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &unknown_event, &[], &mut derivs, NO_TRIGGER)
                .unwrap_err()
                .message
                .contains("DelayedObjectBinding")
        );
        let context_ref = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 12,
            "action": "return_source_death_to_owner_hand",
            "object": "$context.death_battlefield_arrivals",
            "timing": "next_end_step"
        }));
        assert!(lower_schedule_fixed_object_action(&ctx, &context_ref, &[], &mut derivs, NO_TRIGGER).is_err());
        let bad_action = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "teleport",
            "object": "$event.block_counterpart",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &bad_action, &[], &mut derivs, NO_TRIGGER)
                .unwrap_err()
                .message
                .contains("missing fixed-object action payload")
        );
    }
}
