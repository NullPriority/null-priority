//! Strict lowering for `choose_option` `venture` and `take_initiative` markers
//! (CR 309 / CR 701.46 / CR 725).
//!
//! Reuses the existing strict payload parsers in `modes_emblems_choice` and
//! `instructions::control_stack_turns::initiative`, enforces empty target lists,
//! and emits `Operation::VentureIntoDungeon` / `Operation::TakeInitiative`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::choose_option::modes_emblems_choice::parse_choose_option_venture;
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::instructions::control_stack_turns::initiative::lower_take_initiative_instruction;

/// Lower `{"op": "choose_option", "player": "$controller", "venture": {"mode": "ordinary", "schema_version": 1}}`
/// into [`Operation::VentureIntoDungeon`].
pub(crate) fn lower_choose_option_venture(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_choose_option_venture(ctx.schema_version, map)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "choose_option `venture` does not accept target slots",
        ));
    }
    Ok(Operation::VentureIntoDungeon)
}

/// Lower `{"op": "choose_option", "player": "$controller", "take_initiative": {"schema_version": 1}}`
/// into [`Operation::TakeInitiative`].
pub(crate) fn lower_choose_option_take_initiative(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = lower_take_initiative_instruction(ctx, map)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "choose_option `take_initiative` does not accept target slots",
        ));
    }
    Ok(Operation::TakeInitiative)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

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
            lower_choose_option_take_initiative(&v6_init, as_map(&valid), &[], &mut derivatives)
                .unwrap(),
            Operation::TakeInitiative
        );

        // Missing capability rejected.
        let cap_err =
            lower_choose_option_take_initiative(&v6_plain, as_map(&valid), &[], &mut derivatives)
                .unwrap_err();
        assert!(cap_err.message.contains("variant.initiative.take"));

        // Schema < 6 rejected.
        assert!(
            lower_choose_option_take_initiative(&v5_init, as_map(&valid), &[], &mut derivatives)
                .is_err()
        );

        // Unexpected targets rejected.
        assert!(
            lower_choose_option_take_initiative(
                &v6_init,
                as_map(&valid),
                &[TargetRequirement::Player],
                &mut derivatives,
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
                lower_choose_option_take_initiative(&v6_init, as_map(&bad), &[], &mut derivatives)
                    .is_err(),
                "expected rejection for {bad}"
            );
        }
    }
}
