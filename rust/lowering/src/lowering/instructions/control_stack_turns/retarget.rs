//! Exact authoring for a mandatory change of one announced stack target.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{Operation, TargetRequirement};
use serde_json::{Map, Value, json};

pub(crate) fn lower_single_change(
    ctx: &LoweringContext<'_>,
    node: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if node.contains_key("optional_stack_target_change") {
        return Err(err(
            "optional stack target change requires replayable coupled target groups",
        ));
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
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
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
    fn optional_stack_retarget_waits_for_coupled_group_support() {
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
            assert!(lower_single_change(&ctx, node.as_object().unwrap(), &targets).is_err());
        }
    }
}
