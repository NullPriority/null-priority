//! Bind additional creature subtypes with their precise duration and stat layer.

use super::{LoweringContext, LoweringResult, Map, Operation, TargetRequirement, Value, err};
use _np_rules_native::game::artifacts::{CardType, ControllerRelation, Keyword, ObjectPredicate};
use _np_rules_native::game::state::Zone;
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Map<String, Value>,
    characteristics: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let version = effect.get("schema_version").and_then(Value::as_u64);
    let is_base_set = version == Some(12) && characteristics.contains_key("base_power_toughness");
    if !is_base_set && version != Some(43) {
        return Ok(None);
    }
    let invalid = || err("subtype-and-form change requires its exact authored activation");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version != 6
        || ctx.has_instruction_children()
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || effect.len() != 4
        || effect.get("op").and_then(Value::as_str)
            != Some("apply_source_characteristics_until_end_of_turn")
    {
        return Err(invalid());
    }
    if is_base_set {
        if !targets.is_empty()
            || !ability.has_capability("continuous.resolution.fixed_base_with_added_creature_type")
            || ctx.current_instruction_index != Some(0)
            || !matches!(ability.effects.as_slice(), [only] if only.as_object() == Some(effect))
            || characteristics
                != json!({"schema_version":3,"base_power_toughness":[5,5],
                "subtype":"Dinosaur","keywords":[]})
                .as_object()
                .unwrap()
        {
            return Err(invalid());
        }
        let raw = effect.get("predicate").ok_or_else(invalid)?;
        let predicate = crate::lowering::predicates::lower_object_predicate_ext(
            raw,
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            true,
            true,
            true,
        )?;
        if predicate
            != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                subtypes_all: vec!["elf".into()],
                ..Default::default()
            })
        {
            return Err(invalid());
        }
        return Ok(Some(Operation::ModifySelectionCharacteristics {
            predicate,
            target_player: None,
            until_controller_next_turn: false,
            base_power: Some(5),
            base_toughness: Some(5),
            card_types: None,
            colors: None,
            subtypes: Some(vec!["dinosaur".into()]),
            keywords: Vec::new(),
            retain_types: true,
            retain_creature_subtypes: true,
            remove_all_abilities: false,
        }));
    }
    if !crate::lowering::targets::is_creature_target_list(targets)
        || !ability.has_capability("activation.loyalty.fixed_spell_results")
        || !ability.has_capability("continuous.resolution.fixed_keyword_zone_object")
        || !ability.has_capability("continuous.resolution.locked_creature_subtype_addition")
        || effect.get("card").and_then(Value::as_str) != Some("$target.0")
        || ctx.current_instruction_index != Some(1)
        || !matches!(ability.effects.as_slice(), [counters, authored]
            if *counters == json!({"amount":2,"card":"$target.0","counter":"+1/+1",
                "op":"place_counters","source":"$source"}) && authored.as_object() == Some(effect))
        || characteristics
            != json!({"schema_version":3,"subtype":"Angel","keywords":["Flying"]})
                .as_object()
                .unwrap()
    {
        return Err(invalid());
    }
    Ok(Some(Operation::ModifyTargetCharacteristics {
        until_controller_next_turn: false,
        target: 0,
        derived_base: None,
        persistent: true,
        base_power: None,
        base_toughness: None,
        card_types: None,
        colors: None,
        subtypes: Some(vec!["angel".into()]),
        keywords: vec![Keyword::Flying],
        retain_types: true,
        retain_creature_subtypes: true,
        remove_all_abilities: false,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn subtype_forms_preserve_additions_and_their_exact_duration() {
        let effect = json!({"op":"apply_source_characteristics_until_end_of_turn",
            "card":"$target.0","schema_version":43,
            "characteristics":{"schema_version":3,"subtype":"Angel","keywords":["Flying"]}});
        let mut ability = AbilityIR {
            event: "activate".into(),
            active_zone: "battlefield".into(),
            effects: vec![
                json!({"amount":2,"card":"$target.0","counter":"+1/+1",
                "op":"place_counters","source":"$source"}),
                effect.clone(),
            ],
            capability_dependencies: vec![
                "activation.loyalty.fixed_spell_results".into(),
                "continuous.resolution.fixed_keyword_zone_object".into(),
                "continuous.resolution.locked_creature_subtype_addition".into(),
            ],
            ..Default::default()
        };
        let (record, program) = (CardRecord::default(), CardProgram::default());
        let apply =
            |ability: &AbilityIR, effect: &Value, slot: usize, targets: &[TargetRequirement]| {
                let mut ctx = LoweringContext::new(&record, &program, 6);
                ctx.current_ability = Some(ability);
                ctx.current_instruction_index = Some(slot);
                lower(
                    &ctx,
                    effect.as_object().unwrap(),
                    effect["characteristics"].as_object().unwrap(),
                    targets,
                )
            };
        assert!(
            matches!(apply(&ability,&effect,1,&[TargetRequirement::Creature]).unwrap(),
            Some(Operation::ModifyTargetCharacteristics { persistent:true,
                retain_creature_subtypes:true, subtypes:Some(subtypes), keywords,.. })
                if subtypes.as_slice() == ["angel"] && keywords == [Keyword::Flying])
        );
        assert!(apply(&ability, &effect, 1, &[TargetRequirement::Player]).is_err());
        let effect = json!({"op":"apply_source_characteristics_until_end_of_turn","schema_version":12,
            "predicate":{"zones":["battlefield"],"types_all":["creature"],"subtypes_all":["elf"],
                "controller":"$controller"},
            "characteristics":{"schema_version":3,"base_power_toughness":[5,5],"subtype":"Dinosaur","keywords":[]}});
        ability.effects = vec![effect.clone()];
        ability
            .capability_dependencies
            .push("continuous.resolution.fixed_base_with_added_creature_type".into());
        assert!(matches!(apply(&ability,&effect,0,&[]).unwrap(),
            Some(Operation::ModifySelectionCharacteristics { base_power:Some(5),
                base_toughness:Some(5), subtypes:Some(subtypes), retain_creature_subtypes:true,.. })
                if subtypes.as_slice() == ["dinosaur"]));
        let mut wrong = effect.clone();
        wrong["predicate"]["controller"] = json!("$opponent");
        ability.effects = vec![wrong.clone()];
        assert!(apply(&ability, &wrong, 0, &[]).is_err());
    }
}
