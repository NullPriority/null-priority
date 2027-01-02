//! Strict lowering for `choose_option` `venture` and `take_initiative` markers
//! (CR 309 / CR 701.46 / CR 725).
//!
//! Reuses the existing strict payload parsers in `modes_emblems_choice` and
//! `instructions::control_stack_turns::initiative`, enforces empty target lists,
//! and emits `Operation::VentureIntoDungeon` / `Operation::TakeInitiative`.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;

use crate::ChooseOptionHooks;
use crate::modes_emblems_choice::parse_choose_option_venture;
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;

/// Lower `{"op": "choose_option", "player": "$controller", "venture": {"mode": "ordinary", "schema_version": 1}}`
/// into [`Operation::VentureIntoDungeon`].
pub fn lower_choose_option_venture(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_choose_option_venture(ctx.schema_version, map)?;
    if !targets.is_empty()
        && !ctx.current_ability.is_some_and(|source| {
            ctx.instruction_child_depth == 0 && ctx.current_mode.is_none()
                && source.event == "resolve" && source.active_zone == "stack"
                && source.effects.len() == 2 && ctx.current_instruction_index == Some(1)
                && matches!(source.effects[0].get("op").and_then(Value::as_str),
                    Some("counter_stack_target" | "return_graveyard_targets_to_owner_hand"))
        })
    {
        return Err(LoweringError::native(
            "choose_option `venture` does not accept unrelated target slots",
        ));
    }
    Ok(Operation::VentureIntoDungeon)
}

/// Lower `{"op": "choose_option", "player": "$controller", "take_initiative": {"schema_version": 1}}`
/// into [`Operation::TakeInitiative`].
pub fn lower_choose_option_take_initiative(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &ChooseOptionHooks,
) -> LoweringResult<Operation> {
    (hooks.lower_take_initiative_instruction)(ctx, map)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "choose_option `take_initiative` does not accept target slots",
        ));
    }
    Ok(Operation::TakeInitiative)
}

/// The optional target belongs to the earlier return clause, not to Venture.
pub fn has_optional_creature_return_and_venture(source: &AbilityIR) -> bool {
    source.event == "resolve" && source.active_zone == "stack"
        && source.has_capability("card.return.own_graveyard_to_owner_hand")
        && source.has_capability("target.revalidate_resolution")
        && source.has_capability("variant.dungeon.venture")
        && source.target_schema.as_ref() == Some(&serde_json::json!({
            "categories":["card"], "owner_relation":"you", "types_any":["creature"],
            "up_to":1,"zones":["graveyard"],
        }))
        && matches!(source.effects.as_slice(), [head, tail]
            if *head == serde_json::json!({"op":"return_graveyard_targets_to_owner_hand","cards":"$targets","maximum_targets":1})
                && tail.as_object().is_some_and(|node| parse_choose_option_venture(6, node).is_ok()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn optional_creature_return_and_venture_requires_its_exact_own_graveyard_group() {
        let mut source = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            capability_dependencies: vec![
                "card.return.own_graveyard_to_owner_hand".into(),
                "target.revalidate_resolution".into(),
                "variant.dungeon.venture".into(),
            ],
            target_schema: Some(json!({
                "categories":["card"], "owner_relation":"you", "types_any":["creature"],
                "up_to":1, "zones":["graveyard"],
            })),
            effects: vec![
                json!({"op":"return_graveyard_targets_to_owner_hand","cards":"$targets","maximum_targets":1}),
                json!({"op":"choose_option","player":"$controller","venture":{"mode":"ordinary","schema_version":1}}),
            ],
            ..Default::default()
        };
        assert!(has_optional_creature_return_and_venture(&source));
        source.target_schema.as_mut().unwrap()["owner_relation"] = json!("any");
        assert!(!has_optional_creature_return_and_venture(&source));
        source.target_schema.as_mut().unwrap()["owner_relation"] = json!("you");
        source.effects[1]["player"] = json!("$opponent");
        assert!(!has_optional_creature_return_and_venture(&source));
    }

    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("dungeon:{event}:front:n1"),
            ability_id: format!("dungeon:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "dungeon-card-1".to_string(),
            name: "Dungeon Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "dungeon-card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn lowers_venture_into_dungeon_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data("permanent.enter.self", "battlefield", vec![]);
        let v6 = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let valid = json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": { "mode": "ordinary", "schema_version": 1 }
        });
        assert_eq!(
            lower_choose_option_venture(&v6, as_map(&valid), &[], &mut derivatives).unwrap(),
            Operation::VentureIntoDungeon
        );

        // Schema < 6 rejected.
        assert!(lower_choose_option_venture(&v5, as_map(&valid), &[], &mut derivatives).is_err());

        // Unexpected targets rejected.
        assert!(
            lower_choose_option_venture(
                &v6,
                as_map(&valid),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .is_err()
        );

        // Non-ordinary mode, wrong player, extra key, bad schema_version rejected.
        for bad in [
            json!({
                "op": "choose_option",
                "player": "$controller",
                "venture": { "mode": "initiative", "schema_version": 1 }
            }),
            json!({
                "op": "choose_option",
                "player": "$target.0",
                "venture": { "mode": "ordinary", "schema_version": 1 }
            }),
            json!({
                "op": "choose_option",
                "player": "$controller",
                "venture": { "mode": "ordinary", "schema_version": 2 }
            }),
            json!({
                "op": "choose_option",
                "player": "$controller",
                "venture": { "mode": "ordinary", "schema_version": 1 },
                "extra": true
            }),
        ] {
            assert!(
                lower_choose_option_venture(&v6, as_map(&bad), &[], &mut derivatives).is_err(),
                "expected rejection for {bad}"
            );
        }
    }

    #[test]
    #[ignore = "requires np-lowering hook: lower_take_initiative_instruction"]
    fn lowers_take_initiative_and_rejects_invalid_shapes() {
        let (record_init, program_init) = make_ctx_data(
            "resolve",
            "stack",
            vec!["variant.initiative.take"],
        );
        let v6_init = LoweringContext::new(&record_init, &program_init, 6)
            .for_ability(&program_init.abilities[0])
            .unwrap();
        let v5_init = LoweringContext::new(&record_init, &program_init, 5)
            .for_ability(&program_init.abilities[0])
            .unwrap();
        let (record_plain, program_plain) = make_ctx_data("resolve", "stack", vec![]);
        let v6_plain = LoweringContext::new(&record_plain, &program_plain, 6)
            .for_ability(&program_plain.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let valid = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 1 }
        });
        assert_eq!(
            lower_choose_option_take_initiative(&v6_init, as_map(&valid), &[], &mut derivatives, &crate::noop_hooks())
                .unwrap(),
            Operation::TakeInitiative
        );

        // Missing capability rejected.
        let cap_err =
            lower_choose_option_take_initiative(&v6_plain, as_map(&valid), &[], &mut derivatives, &crate::noop_hooks())
                .unwrap_err();
        assert!(cap_err.message.contains("variant.initiative.take"));

        // Schema < 6 rejected.
        assert!(
            lower_choose_option_take_initiative(&v5_init, as_map(&valid), &[], &mut derivatives, &crate::noop_hooks())
                .is_err()
        );

        // Unexpected targets rejected.
        assert!(
            lower_choose_option_take_initiative(
                &v6_init,
                as_map(&valid),
                &[TargetRequirement::Player],
                &mut derivatives, &crate::noop_hooks()
            )
            .is_err()
        );

        // Bad player, bad schema_version, extra field rejected.
        for bad in [
            json!({
                "op": "choose_option",
                "player": "$target.0",
                "take_initiative": { "schema_version": 1 }
            }),
            json!({
                "op": "choose_option",
                "player": "$controller",
                "take_initiative": { "schema_version": 2 }
            }),
            json!({
                "op": "choose_option",
                "player": "$controller",
                "take_initiative": { "schema_version": 1 },
                "extra": 1
            }),
        ] {
            assert!(
                lower_choose_option_take_initiative(&v6_init, as_map(&bad), &[], &mut derivatives, &crate::noop_hooks())
                    .is_err(),
                "expected rejection for {bad}"
            );
        }
    }
}
