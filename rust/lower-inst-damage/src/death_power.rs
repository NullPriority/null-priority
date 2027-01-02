//! Seal an optional energy payment that creates an independently targeted self-death damage trigger.

use np_lowering_input::{
    context::{LoweringContext, LoweringResult, err},
    input::AbilityIR,
};
use np_card_program::artifacts::{Operation, TargetRequirement};
use serde_json::{Map, Value, json};

pub fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if !ctx.has_instruction_children() || ability.event != "creature.dies.self" {
        return Ok(None);
    }
    let invalid =
        || err("reflexive self-death damage requires the exact energy payment, source and target");
    let damage = json!({"kind":"bite","op":"creature_power_damage","schema_version":3,
        "source":"$context.card","source_lki":"$context.occurrence_power_damage_lki",
        "target":"$target.0","target_must_be_creature":false});
    let target_schema = json!({"categories":["player","permanent"],"count":1,
        "predicate":"damageable","zones":["player","battlefield"]});
    let payment = json!({"op":"offer_optional_mana_payment","schema_version":4,"player":"$controller",
        "payment":{"amount":3,"kind":"energy","predicate":null,"requirements":null,"schema_version":2},
        "reflexive_program":{"effects":[damage],"kind":"reflexive_trigger_program",
            "mechanic_ids":["cr-120-damage","cr-115-targets","fixed-creature-power-damage"],"schema_version":2,
            "target_schema":target_schema}});
    if ctx.schema_version != 6
        || ability.active_zone != "battlefield"
        || targets != [TargetRequirement::AnyTarget]
        || ability.target_schema.as_ref() != Some(&target_schema)
        || ability.effects != [payment]
        || damage.as_object() != Some(map)
        || !ability.has_capability("cost.energy.fixed_resolution_payment")
        || !ability.has_capability("trigger.reflexive.fixed_action_result")
        || !ability.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(invalid());
    }
    Ok(Some(Operation::ReflexiveOwnDeathPowerDamage { target: 0 }))
}

#[cfg(test)]
#[test]
#[ignore = "requires np-lowering::lower_targets and lower_instruction callbacks for parse_reflexive_program_v4"]
fn reflexive_energy_damage_uses_the_scoped_child_target_after_payment() {
    use np_lowering_input::input::{CardRecord, CardProgram};
    let record = CardRecord::default();
    let program = CardProgram::default();
    let mut ability = AbilityIR {
        event: "creature.dies.self".into(), active_zone: "battlefield".into(),
        effects: serde_json::from_str::<Value>(r#"
            [{"op":"offer_optional_mana_payment","payment":{"amount":3,"kind":"energy","predicate":null,"requirements":
            null,"schema_version":2},"player":"$controller","reflexive_program":{"effects":[{"kind":"bite","op":"creature_power_damage",
            "schema_version":3,"source":"$context.card","source_lki":"$context.occurrence_power_damage_lki","target":
            "$target.0","target_must_be_creature":false}],"kind":"reflexive_trigger_program","mechanic_ids":["cr-120-damage",
            "cr-115-targets","fixed-creature-power-damage"],"schema_version":2,"target_schema":{"categories":["player",
            "permanent"],"count":1,"predicate":"damageable","zones":["player","battlefield"]}},"schema_version":4}]
            "#).unwrap().as_array().unwrap().clone(),
        capability_dependencies: ["cost.energy.fixed_resolution_payment", "trigger.reflexive.fixed_action_result", "damage.source.stack_current_or_lki"].into_iter().map(String::from).collect(),
        ..Default::default()
    };
    let parse = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        np_lower_triggers::reflexive::parse_reflexive_program_v4(
            &ctx,
            ability.effects[0]["reflexive_program"].as_object().unwrap(),
            &[],
            &mut Vec::new(),
            |_, _| Err(err("ignored test")),
            |_, _| false,
            |_, _, _, _, _| Err(err("ignored test")),
        )
    };
    assert!(matches!(parse(&ability).unwrap(), Operation::ReflexiveTrigger {
        targets, body, ..
    } if targets == [TargetRequirement::AnyTarget]
        && body == [Operation::ReflexiveOwnDeathPowerDamage {target:0}]));
    ability.effects[0]["payment"]["amount"] = json!(2);
    assert!(parse(&ability).is_err());
}
