//! Exact authoring for a mandatory change of one announced stack target.

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_card_program::artifacts::{Operation, TargetRequirement};
use serde_json::{Map, Value, json};

pub fn lower_single_change(
    ctx: &LoweringContext<'_>,
    node: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if node.contains_key("source_directed_redirect_version") {
        use serde_json::Value;
        let version = node["source_directed_redirect_version"].as_u64();
        let optional = node["optional"].as_bool();
        let raw = Value::Object(node.clone());
        if ctx.schema_version >= 6 && ctx.current_mode.is_none() && !ctx.has_instruction_children()
            && ctx.has_capability("stack.target.change.source_directed")
            && ctx.has_capability("target.revalidate_resolution")
            && ctx.has_capability("trigger.event.normalized_target_announcement")
            && ctx.current_ability.is_some_and(|ability| ability.active_zone == "battlefield"
                && ability.effects.as_slice() == [raw.clone()] && match optional {
                    Some(true) => ability.event == "permanent.enter.self",
                    Some(false) => ability.event == "activate",
                    None => false,
                })
            && raw == json!({"op":"retarget_stack_item","optional":optional,
                "recipient":"$source.zone_object","source_directed_redirect_version":version,"stack":"$target.0"})
            && (matches!(version, Some(1)) && matches!(targets, [TargetRequirement::StackSpellOrAbility {
                exclude_self: true, predicate: None,
            }]) || version == Some(2) && optional == Some(true)
                && targets == [TargetRequirement::single_target_instant_or_sorcery()])
        {
            return Ok(Operation::RedirectStackTargetToSource { optional: optional.unwrap() });
        }
        return Err(err("source-directed retarget requires its exact entry or activated stack role"));
    }
    if node.contains_key("optional_stack_target_change") {
        let exact = json!({"op":"retarget_stack_item","stack":"$target.0","optional_stack_target_change":1});
        if ctx.schema_version >= 6 && ctx.current_mode.is_none() && !ctx.has_instruction_children()
            && exact.as_object() == Some(node)
            && ctx.has_capability("target.revalidate_resolution")
            && ctx.has_capability("trigger.event.normalized_target_announcement")
            && ctx.current_ability.is_some_and(|ability| ability.event == "resolve"
                && ability.active_zone == "stack" && ability.effects == [exact])
            && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }
                | TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None }])
        {
            return Ok(Operation::ChooseNewStackTargets);
        }
        return Err(err("optional stack target change requires one exact other stack item"));
    }
    let captured = |field: &str| {
        json!({
            "op": "retarget_stack_item", "stack": "$target.0", (field): 1,
        })
    };
    if ctx.current_mode.is_some()
        && ctx
            .current_ability
            .and_then(|ability| ability.target_schema.as_ref())
            .and_then(|schema| schema.get("max_modes").or_else(|| schema.get("mode_count")))
            .and_then(Value::as_u64)
            .is_some_and(|maximum| maximum > 1)
    {
        return Err(err(
            "multi-mode mandatory retarget requires its selected target slot after prior mode reactions",
        ));
    }
    let supported = ctx.current_ability.is_some_and(|ability| {
        let surface = Value::Object(node.clone());
        match (ability.event.as_str(), ability.active_zone.as_str()) {
            ("resolve", "stack") => surface == captured("mandatory_single_stack_target_change"),
            ("permanent.turned_face_up", "battlefield") => {
                surface == captured("source_turn_up_retarget")
                    && ability.has_capability("trigger.turn_face_up.retarget_single_target")
                    && ability.event_condition.as_ref()
                        == Some(&json!({
                            "field": "card", "op": "eq", "value": "$source.ref",
                        }))
            }
            _ => false,
        }
    });
    if ctx.schema_version >= 6
        && supported
        && ctx.has_capability("target.revalidate_resolution")
        && ctx.has_capability("trigger.event.normalized_target_announcement")
        && matches!(targets, [target] if target.is_single_stack_item())
    {
        return Ok(Operation::ChangeSingleStackTarget);
    }
    Err(err(
        "retarget_stack_item requires unimplemented runtime variant Operation::RetargetStackItem",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    #[ignore = "requires unextracted np-lowering::targets::lower_targets"]
    fn mandatory_change_lowers_captured_spell_and_source_turn_up_nodes() {
        panic!("deferred to np-lowering integration test");
    }

    // UNIQUE-DEFERRED-TO-RUNTIME: mandatory_change_lowers_captured_spell_and_source_turn_up_nodes, optional_stack_retarget_admits_exact_spell_and_ability_roles (require np-lowering::targets::lower_targets)
    #[cfg(any())]
    mod _deferred_retarget_lower_targets_tests {
        use super::*;
        use crate::lowering::targets::lower_targets;

    #[test]
    fn mandatory_change_lowers_captured_spell_and_source_turn_up_nodes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let schema = json!({
            "categories": ["spell", "ability"], "count": 1,
            "predicate": "single_announced_stack_target", "zones": ["stack"],
        });
        let mut ability = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            capability_dependencies: vec![
                "target.revalidate_resolution".into(),
                "trigger.event.normalized_target_announcement".into(),
            ],
            ..Default::default()
        };
        let spell = json!({
            "op": "retarget_stack_item", "stack": "$target.0",
            "mandatory_single_stack_target_change": 1,
        });
        let assert_node = |ability: &AbilityIR, payload: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            let targets = lower_targets(&ctx, &schema).unwrap();
            assert_eq!(
                lower_single_change(&ctx, payload.as_object().unwrap(), &targets).unwrap(),
                Operation::ChangeSingleStackTarget
            );
            let mut malformed = payload.clone();
            malformed["stack"] = json!("$target.1");
            assert!(lower_single_change(&ctx, malformed.as_object().unwrap(), &targets).is_err());
            let mut broad = schema.clone();
            broad.as_object_mut().unwrap().remove("predicate");
            broad["source_exclusion"] = json!(true);
            let broad = lower_targets(&ctx, &broad).unwrap();
            assert!(lower_single_change(&ctx, payload.as_object().unwrap(), &broad).is_err());
        };
        // Bolt Bend and Redirect Lightning share this source node.
        assert_node(&ability, &spell);
        ability.event = "permanent.turned_face_up".into();
        ability.active_zone = "battlefield".into();
        ability.event_condition =
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"}));
        ability
            .capability_dependencies
            .push("trigger.turn_face_up.retarget_single_target".into());
        // Willbender's captured turn-up effect binds its own trigger.
        let turn_up = json!({
            "op": "retarget_stack_item", "stack": "$target.0", "source_turn_up_retarget": 1,
        });
        assert_node(&ability, &turn_up);
        ability.event_condition = None;
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        let targets = lower_targets(&ctx, &schema).unwrap();
        assert!(lower_single_change(&ctx, turn_up.as_object().unwrap(), &targets).is_err());
    }

    #[test]
    fn optional_stack_retarget_admits_exact_spell_and_ability_roles() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let target = |categories: &[&str], types: &[&str]| {
            let mut schema = json!({"categories":categories,"count":1,"source_exclusion":true,"zones":["stack"]});
            if !types.is_empty() { schema["types_any"] = json!(types); }
            schema
        };
        for (schema, copy) in [
            (target(&["spell"], &[]), false),
            (target(&["spell", "ability"], &[]), false),
            (target(&["spell"], &["instant", "sorcery"]), true),
        ] {
            let node = json!({"op":"retarget_stack_item","stack":"$target.0","optional_stack_target_change":1});
            let mut ability = AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                capability_dependencies: vec![
                    "target.revalidate_resolution".into(),
                    "trigger.event.normalized_target_announcement".into(),
                ],
                target_schema: Some(schema.clone()),
                effects: vec![node.clone()],
                ..Default::default()
            };
            if copy {
                ability.capability_dependencies.push("stack.copy.fixed_instant_or_sorcery".into());
                ability.effects.push(json!({"op":"copy_stack_item","stack":"$target.0"}));
            }
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(&ability);
            let targets = lower_targets(&ctx, &schema).unwrap();
            let lowered = lower_single_change(&ctx, node.as_object().unwrap(), &targets);
            if copy {
                assert!(lowered.is_err());
            } else {
                assert_eq!(lowered.unwrap(), Operation::ChooseNewStackTargets);
            }
        }
    }
    }

    #[test]
    fn source_directed_retarget_binds_the_source_and_exact_stack_role() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        for (event, version, optional, target) in [
            ("permanent.enter.self", 1, true, TargetRequirement::StackSpellOrAbility {
                exclude_self: true, predicate: None,
            }),
            ("activate", 1, false, TargetRequirement::StackSpellOrAbility {
                exclude_self: true, predicate: None,
            }),
            ("permanent.enter.self", 2, true, TargetRequirement::single_target_instant_or_sorcery()),
        ] {
            let raw = json!({"op":"retarget_stack_item","optional":optional,
                "recipient":"$source.zone_object","source_directed_redirect_version":version,"stack":"$target.0"});
            let mut ability = AbilityIR {
                event: event.into(), active_zone: "battlefield".into(),
                effects: vec![raw],
                capability_dependencies: ["stack.target.change.source_directed", "target.revalidate_resolution",
                    "trigger.event.normalized_target_announcement"].into_iter().map(str::to_owned).collect(),
                ..Default::default()
            };
            let lower = |ability: &AbilityIR| {
                let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
                ctx.current_ability = Some(ability);
                lower_single_change(&ctx, ability.effects[0].as_object().unwrap(), std::slice::from_ref(&target))
            };
            assert_eq!(lower(&ability).unwrap(), Operation::RedirectStackTargetToSource { optional });
            ability.effects[0]["recipient"] = json!("$controller");
            assert!(lower(&ability).is_err());
        }
    }
}
