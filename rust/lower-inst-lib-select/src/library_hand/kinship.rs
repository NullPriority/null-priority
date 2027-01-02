//! Lowering for `look_top_shared_type_reveal` (Kinship, CR 207.2c).
//!
//! Lowers schema_version 1 controller-upkeep Kinship instructions whose nested
//! `result.effects` list consists of already-lowerable closed instructions into
//! `Operation::KinshipReveal { followup }`.
//!
//! Fails closed (returns `Err`) for:
//! - non-`$controller` players
//! - `result.schema_version != 1` (e.g. Descendants' Path mandatory reveal/bottom)
//! - `play_revealed_shared_type_library_card` (e.g. Leaf-Crowned Elder / Descendants' Path
//!   requiring separate resolving free-play/cast authority)
//! - empty or oversized (> 3) followup effect lists
//! - any nested effect that fails closed in `lower_instruction_with_derivatives`.

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::InstructionBranch;
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, exact_keys, req_field, str_field};

const MAX_KINSHIP_FOLLOWUP_EFFECTS: usize = 3;
const PLAY_REVEALED_OPCODE: &str = "play_revealed_shared_type_library_card";

/// Lower one `look_top_shared_type_reveal` effect node into `Operation::KinshipReveal`.
pub fn lower_look_top_shared_type_reveal(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_instruction_with_derivatives: crate::LowerInstructionWithDerivativesFn,
) -> LoweringResult<Operation> {
    if !exact_keys(map, &["op", "player", "result"]) {
        return Err(err("look_top_shared_type_reveal has unexpected keys"));
    }
    let player = str_field(map, "player")
        .ok_or_else(|| err("look_top_shared_type_reveal missing string player"))?;
    if player != "$controller" {
        return Err(err(
            "look_top_shared_type_reveal only supports player=\"$controller\"",
        ));
    }
    let result_obj = req_field(map, "result")?
        .as_object()
        .ok_or_else(|| err("look_top_shared_type_reveal.result must be an object"))?;
    if !exact_keys(result_obj, &["schema_version", "effects", "mechanics"]) {
        return Err(err("look_top_shared_type_reveal.result has unexpected keys"));
    }
    let schema_version = req_field(result_obj, "schema_version")?
        .as_u64()
        .ok_or_else(|| err("look_top_shared_type_reveal.result.schema_version must be an integer"))?;
    if schema_version != 1 {
        return Err(err(
            "look_top_shared_type_reveal only admits schema_version 1 optional kinship reveal (mandatory/cast-or-bottom variants are held out)",
        ));
    }
    let effects = req_field(result_obj, "effects")?
        .as_array()
        .ok_or_else(|| err("look_top_shared_type_reveal.result.effects must be an array"))?;
    if effects.is_empty() || effects.len() > MAX_KINSHIP_FOLLOWUP_EFFECTS {
        return Err(err(
            "look_top_shared_type_reveal.result.effects must contain 1 to 3 instructions",
        ));
    }
    let mut followup = Vec::with_capacity(effects.len());
    for (idx, child) in effects.iter().enumerate() {
        let child_op = child
            .as_object()
            .and_then(|obj| obj.get("op"))
            .and_then(Value::as_str)
            .ok_or_else(|| err("look_top_shared_type_reveal followup effect missing op"))?;
        if child_op == PLAY_REVEALED_OPCODE {
            return Err(err(
                "look_top_shared_type_reveal followup play_revealed_shared_type_library_card requires resolving free-play/cast authority (held out)",
            ));
        }
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        let lowered = lower_instruction_with_derivatives(&child_ctx, child, targets, derivatives)?;
        followup.push(lowered);
    }
    Ok(Operation::KinshipReveal { followup })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "trigger:front:n1".to_string(),
            ability_id: "trigger:front:n1".to_string(),
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["token.creation.fixed_definition".to_string()],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = "Creature — Giant".to_string();
        let record = CardRecord {
            oracle_id: "kinship-test".to_string(),
            name: "Test Kinship".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{3}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Kinship".to_string(),
            type_line,
            mana_cost: Some("{3}{W}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: Some("3".to_string()),
            toughness: Some("3".to_string()),
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "kinship-test".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn run_lower(payload: Value) -> LoweringResult<(Operation, Vec<TokenDefinition>)> {
        let (record, program) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = payload.as_object().unwrap();
        let mut derivatives = Vec::new();
        fn test_lower_child(
            ctx: &LoweringContext<'_>,
            value: &Value,
            _targets: &[TargetRequirement],
            derivatives: &mut Vec<TokenDefinition>,
        ) -> LoweringResult<Operation> {
            match value.get("op").and_then(Value::as_str) {
                Some("life") => Ok(Operation::GainLife {
                    amount: value.get("delta").and_then(Value::as_u64).unwrap_or(0) as u32,
                }),
                Some("create_token") => {
                    let token = np_lower_tokens::tokens::lower_fixed_token(
                        ctx,
                        value,
                        &|_, _| false,
                        &|_| Err(err("unused")),
                        &|_| Err(err("unused")),
                        &|_, _| Ok(None),
                        &|_, _, _| Err(err("unused")),
                        &|_, _, _, _| Err(err("unused")),
                        &|_, _| Ok(None),
                        &|_, _, _| Err(err("unused")),
                    )?;
                    let id = np_lower_tokens::tokens::register_token(derivatives, token);
                    Ok(Operation::CreateToken {
                        token: id,
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    })
                }
                other => Err(err(format!("unexpected test child op {other:?}"))),
            }
        }
        let op = lower_look_top_shared_type_reveal(&ctx, map, &[], &mut derivatives, test_lower_child)?;
        Ok((op, derivatives))
    }

    #[test]
    fn lowers_wandering_graybeard_life_gain_shape() {
        let (op, derivatives) = run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 1,
                "effects": [
                    { "op": "life", "delta": 4, "player": "$controller" }
                ],
                "mechanics": ["cr-119-life"]
            }
        }))
        .expect("should lower simple life-gain kinship");
        match op {
            Operation::KinshipReveal { followup } => assert_eq!(followup.len(), 1),
            other => panic!("expected KinshipReveal, got {other:?}"),
        }
        assert!(derivatives.is_empty());
    }

    #[test]
    fn lowers_wolf_skull_shaman_with_token_derivative() {
        let (op, derivatives) = run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 1,
                "effects": [
                    {
                        "op": "create_token",
                        "controller": "$controller",
                        "name": "Wolf Token",
                        "quantity": 1,
                        "characteristics": {
                            "colors": ["G"],
                            "literal_token_name_version": 1,
                            "power": "2",
                            "toughness": "2",
                            "type_line": "Token Creature — Wolf"
                        }
                    }
                ],
                "mechanics": ["cr-111-tokens"]
            }
        }))
        .expect("should lower token-creating kinship with derivative");
        match op {
            Operation::KinshipReveal { followup } => assert_eq!(followup.len(), 1),
            other => panic!("expected KinshipReveal, got {other:?}"),
        }
        assert_eq!(derivatives.len(), 1);
    }

    #[test]
    fn rejects_play_revealed_followup() {
        let err = run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 1,
                "effects": [
                    { "op": "play_revealed_shared_type_library_card" }
                ],
                "mechanics": ["private-top-shared-type-play"]
            }
        }))
        .expect_err("must hold out play_revealed_shared_type_library_card");
        assert!(format!("{err:?}").contains("play_revealed_shared_type_library_card"));
    }

    #[test]
    fn rejects_schema_version_2_mandatory_reveal() {
        let err = run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 2,
                "effects": [
                    { "op": "play_revealed_shared_type_library_card" }
                ],
                "mechanics": ["private-top-shared-type-play"]
            }
        }))
        .expect_err("must reject schema_version 2");
        assert!(format!("{err:?}").contains("schema_version 1"));
    }

    #[test]
    fn rejects_non_controller_player() {
        assert!(run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$target.0",
            "result": {
                "schema_version": 1,
                "effects": [
                    { "op": "life", "delta": 4, "player": "$controller" }
                ],
                "mechanics": ["cr-119-life"]
            }
        }))
        .is_err());
    }

    #[test]
    fn rejects_empty_followup() {
        assert!(run_lower(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 1,
                "effects": [],
                "mechanics": []
            }
        }))
        .is_err());
    }
}
