//! CR 701.39a `fabricate` instruction lowering split from `w7_inst_misc_tail.rs`.

#[allow(unused_imports)]
use np_card_program::TokenValidateExt;
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::fmt::Write as _;

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use np_card_program::artifacts::instruction_path::InstructionBranch;
use np_card_program::artifacts::{CardType, TokenDefinition};

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    op_name: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{op_name} has unexpected field `{key}`")));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(err(format!("{op_name} missing required field `{key}`")));
        }
    }
    Ok(())
}

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            let sorted: BTreeMap<&String, &Value> = map.iter().collect();
            bytes.push(b'{');
            for (index, (key, val)) in sorted.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                canonical_write(val, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                canonical_write(val, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

fn compute_sha256_canonical(payload: &Value) -> LoweringResult<String> {
    let mut canonical = Vec::new();
    canonical_write(payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize token payload: {e}")))?;
    let hash = crate::sha256::sha256(&canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.iter() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

/// Lower CR 701.39a `fabricate` (17/17 corpus occurrences; all share exact shape
/// `{"op": "fabricate", "amount": <positive int>}`) into [`Operation::ChooseOption`]:
/// - Option 0: put `N` +1/+1 counters on this permanent (`Operation::AddSourceCounters`).
/// - Option 1: create `N` 1/1 colorless Servo artifact creature tokens
///   (`Operation::CreateToken`) addressed at `InstructionBranch::OptionBranch { index: 1 }`.
pub fn lower_fabricate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("fabricate requires schema version 6+"));
    }
    if str_field(map, "op") != Some("fabricate") {
        return Err(err("expected opcode `fabricate`"));
    }
    if !targets.is_empty() {
        return Err(err("fabricate does not accept announced targets"));
    }
    require_exact_keys(map, &["op", "amount"], "fabricate")?;

    let amount_u64 = map
        .get("amount")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("fabricate `amount` must be a positive integer"))?;
    if amount_u64 == 0 || amount_u64 > u32::MAX as u64 {
        return Err(err("fabricate `amount` must be in 1..=u32::MAX"));
    }
    let amount = amount_u64 as u32;

    let ability = ctx
        .current_ability
        .ok_or_else(|| err("fabricate requires an active parent ability"))?;
    let parent_ability = ability.key.clone();
    let parent_path = ctx
        .instruction_path()
        .ok_or_else(|| err("fabricate instruction path exceeds supported bounds"))?;
    let token_path = parent_path
        .child(InstructionBranch::OptionBranch { index: 1 }, 0)
        .ok_or_else(|| err("fabricate nested Servo token path exceeds supported bounds"))?;

    // Matches `artifacts::derivative_address::derivative_id` byte-for-byte.
    let address = serde_json::json!({
        "kind": "native-nested-token-v4",
        "ability": parent_ability.as_str(),
        "path": &token_path,
    });
    let digest = compute_sha256_canonical(&address)?;
    let token_id = format!("token:v4:{digest}");

    let mut token = TokenDefinition {
        id: token_id.clone(),
        parent_card: ctx.record.oracle_id.clone(),
        parent_ability,
        instruction_path: Some(token_path),
        definition_sha256: String::new(),
        name: "Servo".to_string(),
        card_types: vec![CardType::Artifact, CardType::Creature],
        legendary: false,
        subtypes: vec!["Servo".to_string()],
        colors: Vec::new(),
        power: Some(1),
        toughness: Some(1),
        keywords: Vec::new(),
        abilities: Vec::new(),
    };
    if !token.validate_for_pack(ctx.schema_version) {
        return Err(err(
            "fabricate Servo token failed artifacts::token::validate_for_pack",
        ));
    }
    let mut payload = serde_json::to_value(&token)
        .map_err(|e| err(format!("cannot serialize fabricate Servo token: {e}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    token.definition_sha256 = compute_sha256_canonical(&payload)?;
    derivatives.push(token);

    Ok(Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: vec![
            vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: amount,
            }],
            vec![Operation::CreateToken {
                token: token_id,
                count: amount,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        ],
        target: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;
    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-w7:resolve:front:n1".to_string(),
            ability_id: "card-w7:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test W7 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Artificer".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn fabricate_lowers_choose_option_and_servo_token_and_rejects_adjacent() {
        let payload = json!({ "op": "fabricate", "amount": 2 });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let op = lower_fabricate(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert_eq!(derivs.len(), 1);
        let token = &derivs[0];
        assert_eq!(token.name, "Servo");
        assert_eq!(
            token.card_types,
            vec![CardType::Artifact, CardType::Creature]
        );
        assert_eq!(token.subtypes, vec!["Servo".to_string()]);
        assert!(token.colors.is_empty());
        assert_eq!(token.power, Some(1));
        assert_eq!(token.toughness, Some(1));
        assert!(token.id.starts_with("token:v4:"));
        assert_eq!(token.definition_sha256.len(), 64);

        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    }],
                    vec![Operation::CreateToken {
                        token: token.id.clone(),
                        count: 2,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }
        );

        // Zero amount rejected.
        let zero = json!({ "op": "fabricate", "amount": 0 });
        assert!(lower_fabricate(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Negative / non-integer amount rejected.
        let neg = json!({ "op": "fabricate", "amount": -1 });
        assert!(lower_fabricate(&ctx, as_map(&neg), &[], &mut derivs).is_err());
        let dyn_amt = json!({ "op": "fabricate", "amount": { "kind": "scalar" } });
        assert!(lower_fabricate(&ctx, as_map(&dyn_amt), &[], &mut derivs).is_err());

        // Extra field rejected.
        let extra = json!({ "op": "fabricate", "amount": 1, "extra": true });
        assert!(lower_fabricate(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Targets rejected.
        assert!(
            lower_fabricate(
                &ctx,
                as_map(&payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Schema < 6 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fabricate(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }
}
