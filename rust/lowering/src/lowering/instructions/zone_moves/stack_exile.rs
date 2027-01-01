//! Exact exile scopes for spells on the stack.

use serde_json::{Map, Value, json};
use _np_rules_native::game::artifacts::{Operation, TargetGroup, TargetRequirement};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};

pub(crate) fn lower_opponent_abilities(
    ctx: &LoweringContext<'_>,
    node: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<_np_rules_native::game::artifacts::TokenDefinition>,
) -> LoweringResult<Operation> {
    let expected = json!({"op":"counter_opponent_abilities","player":"$controller","schema_version":1});
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || expected.as_object() != Some(node)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.turned_face_up" && ability.active_zone == "battlefield"
                && ability.target_schema.is_none() && ability.modes.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({
                    "field":"card","op":"eq","value":"$source.ref"
                }))
                && ability.effects == [expected]
                && ["stack.counter.effect","stack.counter.opponent_abilities",
                    "trigger.effect.fixed_event","trigger.event.normalized_public_action",
                    "trigger.placement.apnap"].into_iter().all(|cap| ability.has_capability(cap))
        })
    {
        return Err(LoweringError::native("opponent ability sweep requires its exact source face-up trigger"));
    }
    if ctx.program.abilities.iter().any(|ability|
        ability.has_capability("casting.megamorph.fixed_mana"))
    {
        return Err(LoweringError::native("opponent ability sweep source still needs the native megamorph cast route"));
    }
    Ok(Operation::CounterOpponentsStackAbilities)
}

#[cfg(test)]
#[test]
fn face_up_ability_sweep_rejects_a_different_occurrence_binding() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    let record = CardRecord::default();
    let program = CardProgram::default();
    let node = json!({"op":"counter_opponent_abilities","player":"$controller","schema_version":1});
    let mut ability = AbilityIR {
        event: "permanent.turned_face_up".into(), active_zone: "battlefield".into(),
        effects: vec![node.clone()],
        event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
        capability_dependencies: ["stack.counter.effect","stack.counter.opponent_abilities",
            "trigger.effect.fixed_event","trigger.event.normalized_public_action","trigger.placement.apnap"]
            .map(str::to_owned).to_vec(),
        ..Default::default()
    };
    let lower = |program: &CardProgram, ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        lower_opponent_abilities(&ctx, node.as_object().unwrap(), &[], &mut vec![])
    };
    assert_eq!(lower(&program, &ability).unwrap(), Operation::CounterOpponentsStackAbilities);
    let mut blocked = program.clone();
    blocked.abilities.push(AbilityIR {
        capability_dependencies: vec!["casting.megamorph.fixed_mana".into()],
        ..Default::default()
    });
    assert!(lower(&blocked, &ability).unwrap_err().message.contains("native megamorph cast route"));
    ability.event_condition.as_mut().unwrap()["op"] = json!("ne");
    assert!(lower(&program, &ability).is_err());
}

fn selected_body() -> Value {
    json!({"op":"exile","stack_spell_exile":{"schema_version":1,"scope":"selected_spells"},
        "stacks":"$targets"})
}

pub(crate) fn has_announced_spell_group(schema: &Value, effects: &[Value]) -> bool {
    effects == [selected_body()] && *schema == json!({
        "categories":["spell"],"count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
        "source_exclusion":true,"zones":["stack"]
    })
}

fn exact_spell(ctx: &LoweringContext<'_>, node: &Map<String, Value>, targeted: bool) -> bool {
    ctx.schema_version >= 6 && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability|
            ability.event == "resolve" && ability.active_zone == "stack"
                && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(node))
                && ability.target_schema.is_some() == targeted)
        && ctx.has_capability("zone.change.destination_replacement")
}

pub(crate) fn lower_announced(
    ctx: &LoweringContext<'_>, node: &Value, targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    if let Some(map) = node.as_object() && exact_spell(ctx, map, true) && targets.is_empty()
        && groups == [TargetGroup::any_number_of_other_spells()]
        && ctx.current_ability.and_then(|ab| ab.target_schema.as_ref())
            .is_some_and(|schema| has_announced_spell_group(schema, std::slice::from_ref(node)))
        && ["resolution.effect.fixed_homogeneous_target_set", "target.cardinality.any_number",
            "target.revalidate_resolution"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Ok(Operation::ExileAnnouncedSpells);
    }
    Err(LoweringError::native("stack spell exile requires its exact announced spell targets"))
}

pub(super) fn lower_untargeted(
    ctx: &LoweringContext<'_>, node: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if exact_spell(ctx, node, false) && targets.is_empty() && ctx.has_capability("stack.counter.effect")
        && Some(node) == json!({"op":"exile","stack_spell_exile":{
            "schema_version":1,"scope":"other_spells_then_all_abilities"
        }}).as_object()
    {
        return Ok(Operation::ExileOtherSpellsThenCounterAbilities);
    }
    Err(LoweringError::native("stack-wide exile requires the exact untargeted spell and ability scopes"))
}
