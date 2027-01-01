//! Exact fixed reanimation forms that take effect as the graveyard card arrives.

use _np_rules_native::game::artifacts::instruction::{Operation, ReanimatedForm};
use serde_json::{Map, Value, json};

use crate::lowering::context::{LoweringContext, LoweringResult, err};

pub(super) fn lower(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> LoweringResult<Operation> {
    let invalid = || err("reanimation form requires its exact target, timing and entry characteristics");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let target = ability.target_schema.as_ref().ok_or_else(invalid)?;
    let source_attack = ability.event == "creature.attacks" && ability.active_zone == "battlefield"
        && ability.template_id() == Some("fixed-typed-effect-source-attacks-trigger-v1")
        && ability.event_condition == Some(json!({"field":"card","op":"eq","value":"$source.ref"}))
        && ["trigger.effect.fixed_event","trigger.event.normalized_self_attack","trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap));
    let own_creature = json!({"categories":["card"],"count":1,"owner_relation":"you",
        "types_any":["creature"],"zones":["graveyard"]});
    if ctx.schema_version != 6 || ability.requires_arbiter || ability.trust_level != "trusted"
        || ctx.current_mode.is_some() || !ability.modes.is_empty()
        || !["target.revalidate_resolution","zone.change.destination_replacement","zone.reanimate.fixed_target"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    let form = match map.get("schema_version").and_then(Value::as_u64) {
        Some(25) if !ctx.has_instruction_children()
            && ability.effects.as_slice() == [Value::Object(map.clone())]
            && ability.has_capability("zone.reanimate.fixed_entry_color_and_subtype")
            && (ability.event == "resolve" && ability.active_zone == "stack"
                && ability.template_id() == Some("reanimate-target-any-graveyard-permanent-v1-black_zombie-v1")
                && ability.has_capability("zone.reanimate.returned_creature_quality")
                && *target == json!({"categories":["card"],"count":1,"owner_relation":"any",
                    "types_any":["creature"],"zones":["graveyard"]})
                || ability.event == "activate" && ability.active_zone == "battlefield"
                && ability.template_id() == Some("loyalty-reanimate-add-black-zombie-v1")
                && ability.has_capability("activation.loyalty.fixed_spell_results")
                && target == &own_creature)
            && Some(map) == json!({"op":"reanimate","card":"$target.0","controller":"$controller",
                "tapped":false,"schema_version":25,"reanimation_entry_color":"B",
                "reanimation_entry_subtype":"zombie"}).as_object() => ReanimatedForm::BlackZombie,
        Some(23) if source_attack && ctx.has_instruction_children() && target == &own_creature
            && ["effect.choice.optional_fixed_mana_payment","trigger.reflexive.fixed_action_result",
                "zone.reanimate.fixed_entry_subtype"].iter().all(|cap| ability.has_capability(cap))
            && matches!(ability.effects.as_slice(), [parent]
                if parent.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
                    && parent.get("schema_version").and_then(Value::as_u64) == Some(4)
                    && parent.pointer("/reflexive_program/effects") == Some(&json!([map])))
            && Some(map) == json!({"op":"reanimate","card":"$target.0","controller":"$controller",
                "tapped":false,"schema_version":23,"reanimation_entry_subtype":"phyrexian"}).as_object()
                => ReanimatedForm::Phyrexian,
        Some(109) if source_attack && !ctx.has_instruction_children()
            && ability.effects.as_slice() == [Value::Object(map.clone())]
            && ["continuous.resolution.fixed_keyword_zone_object","counter.producer.effect_entry",
                "counter.rule.finality","zone.reanimate.entry_counters"].iter().all(|cap| ability.has_capability(cap))
            && *target == json!({"categories":["card"],"characteristic_forms_any":[
                {"subtypes_any":[],"supertypes_any":[],"types_all":["artifact"]},
                {"subtypes_any":[],"supertypes_any":[],"types_all":["creature"]},
                {"subtypes_any":[],"subtypes_none":["aura"],"supertypes_any":[],"types_all":["enchantment"]}
            ],"mana_value_max":3,"owner_relation":"you","up_to":1,"zones":["graveyard"]})
            && Some(map) == json!({"op":"reanimate","card":"$target.0","controller":"$controller",
                "tapped":false,"schema_version":109,"followup":{"base_stats":[1,1],
                    "entry_counter":{"amount":1,"counter_name":"finality"},"keyword":"Flying","subtype":"spirit"}
            }).as_object() => ReanimatedForm::FlyingSpiritCreature,
        _ => return Err(invalid()),
    };
    Ok(Operation::ReanimateWithForm { target: 0, form })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn additive_reanimation_lowers_only_the_exact_graveyard_and_form() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
            provenance:json!({"template_id":"reanimate-target-any-graveyard-permanent-v1-black_zombie-v1"}),
            capability_dependencies: ["target.revalidate_resolution","zone.change.destination_replacement",
                "zone.reanimate.fixed_target","zone.reanimate.fixed_entry_color_and_subtype",
                "zone.reanimate.returned_creature_quality"].map(str::to_owned).to_vec(),
            target_schema:Some(json!({"categories":["card"],"count":1,"owner_relation":"any",
                "types_any":["creature"],"zones":["graveyard"]})),
            effects:vec![json!({"op":"reanimate","card":"$target.0","controller":"$controller",
                "tapped":false,"schema_version":25,"reanimation_entry_color":"B",
                "reanimation_entry_subtype":"zombie"})],
            ..Default::default()
        };
        let check = |ability: &AbilityIR| {
            let ctx = LoweringContext { current_ability:Some(ability), ..LoweringContext::new(&record,&program,6) };
            lower(&ctx, ability.effects[0].as_object().unwrap())
        };
        assert_eq!(check(&ability).unwrap(), Operation::ReanimateWithForm { target:0, form:ReanimatedForm::BlackZombie });
        ability.effects[0]["reanimation_entry_color"] = json!("R");
        assert!(check(&ability).is_err());
        ability.effects[0]["reanimation_entry_color"] = json!("B");
        ability.target_schema.as_mut().unwrap()["zones"] = json!(["exile"]);
        assert!(check(&ability).is_err());
    }
}
