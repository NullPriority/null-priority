//! Wave 9 misc-tail `endure N` lowering (CR 701.63a).

#[allow(unused_imports)]
use np_card_program::TokenValidateExt;
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};
use std::fmt::Write as _;

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use np_card_program::artifacts::instruction_path::InstructionBranch;
use np_card_program::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::{CardType, ManaColor, ObjectPredicate, TokenDefinition};

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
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

/// Lower closed `endure N` instructions (8/9 corpus cards; CR 701.63a) into
/// [`Operation::ChooseOption`] with:
/// - Option 0: [`Operation::AddSourceCounters`] (`+1/+1`, `N`)
/// - Option 1: [`Operation::CreateToken`] (`1` N/N white Spirit creature token)
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "amount", "schema_version"]`
/// - `schema_version`: `1` (version `2` dynamic `"original_source_counter_total"`
///   fails closed with an explicit diagnostic)
/// - `amount`: positive integer fitting in `i32` / `u32`
/// - `targets`: empty
///
/// Matches `artifacts::derivative_address::derivative_id` byte-for-byte for the
/// nested token at `OptionBranch { index: 1 }, slot: 0`.
pub fn lower_endure(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("endure requires schema version 6+ (ChooseOption)"));
    }
    if str_field(map, "op") != Some("endure") {
        return Err(err("expected opcode `endure`"));
    }
    if !targets.is_empty() {
        return Err(err("endure does not accept announced targets"));
    }
    require_exact_keys(map, &["op", "amount", "schema_version"], "endure")?;

    let schema_ver = map.get("schema_version").and_then(Value::as_u64);
    if schema_ver == Some(2) {
        if str_field(map, "amount") != Some("original_source_counter_total") {
            return Err(err(
                "endure schema_version 2 requires `amount: \"original_source_counter_total\"`",
            ));
        }
        let op = Operation::Endure {
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceTotalCounters,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
        };
        op.validate()
            .map_err(|e| err(format!("endure schema_version 2 failed validation: {e}")))?;
        return Ok(op);
    }
    if schema_ver != Some(1) {
        return Err(err("endure requires `schema_version: 1`"));
    }

    let amount_u64 = map
        .get("amount")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("endure `amount` must be a positive integer"))?;
    if amount_u64 == 0 || amount_u64 > i32::MAX as u64 {
        return Err(err(
            "endure `amount` must be in 1..=i32::MAX for Spirit token P/T",
        ));
    }
    let amount = amount_u64 as u32;
    let pt = amount_u64 as i32;

    let ability = ctx
        .current_ability
        .ok_or_else(|| err("endure requires an active parent ability"))?;
    let parent_ability = ability.key.clone();
    let parent_path = ctx
        .instruction_path()
        .ok_or_else(|| err("endure instruction path exceeds supported bounds"))?;
    let token_path = parent_path
        .child(InstructionBranch::OptionBranch { index: 1 }, 0)
        .ok_or_else(|| err("endure nested Spirit token path exceeds supported bounds"))?;

    // Matches `artifacts::derivative_address::{derivative_id, derivative_id_for_mode}` byte-for-byte.
    let token_id = if let Some(mode) = ctx.current_mode {
        let address = serde_json::json!({
            "kind": "native-modal-token-v6",
            "ability": parent_ability.as_str(),
            "mode_index": usize::from(mode),
            "path": &token_path,
        });
        let digest = compute_sha256_canonical(&address)?;
        format!("token:v6m:{digest}")
    } else {
        let address = serde_json::json!({
            "kind": "native-nested-token-v4",
            "ability": parent_ability.as_str(),
            "path": &token_path,
        });
        let digest = compute_sha256_canonical(&address)?;
        format!("token:v4:{digest}")
    };

    let mut token = TokenDefinition {
        id: token_id.clone(),
        parent_card: ctx.record.oracle_id.clone(),
        parent_ability,
        instruction_path: Some(token_path),
        definition_sha256: String::new(),
        name: "Spirit".to_string(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec!["Spirit".to_string()],
        colors: vec![ManaColor::White],
        power: Some(pt),
        toughness: Some(pt),
        keywords: Vec::new(),
        abilities: Vec::new(),
    };
    if !token.validate_for_pack(ctx.schema_version) {
        return Err(err(
            "endure Spirit token failed artifacts::token::validate_for_pack",
        ));
    }
    let mut payload = serde_json::to_value(&token)
        .map_err(|e| err(format!("cannot serialize endure Spirit token: {e}")))?;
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
                count: 1,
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
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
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
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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
    fn endure_lowers_static_int_to_choose_option_and_spirit_derivative() {
        let payload = json!({
            "op": "endure",
            "amount": 3,
            "schema_version": 1
        });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let op = lower_endure(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert_eq!(derivs.len(), 1);
        let tok = &derivs[0];
        assert!(tok.id.starts_with("token:v4:"));
        assert_eq!(tok.definition_sha256.len(), 64);
        assert_eq!(tok.name, "Spirit");
        assert_eq!(tok.card_types, vec![CardType::Creature]);
        assert_eq!(tok.subtypes, vec!["Spirit".to_string()]);
        assert_eq!(tok.colors, vec![ManaColor::White]);
        assert_eq!(tok.power, Some(3));
        assert_eq!(tok.toughness, Some(3));
        assert!(tok.validate_for_pack(6));
        let path = tok.instruction_path.as_ref().expect("nested token path");
        assert_eq!(path.root(), 0);
        assert_eq!(path.children().len(), 1);
        assert_eq!(
            path.children()[0].branch,
            InstructionBranch::OptionBranch { index: 1 }
        );
        assert_eq!(path.children()[0].slot, 0);

        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 3,
                    }],
                    vec![Operation::CreateToken {
                        token: tok.id.clone(),
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }
        );

        // Dynamic v2 shape (Warden of the Grove) lowers to Operation::Endure.
        let dynamic = json!({
            "op": "endure",
            "amount": "original_source_counter_total",
            "schema_version": 2
        });
        assert_eq!(
            lower_endure(&ctx, as_map(&dynamic), &[], &mut derivs).unwrap(),
            Operation::Endure {
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceTotalCounters,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
            }
        );

        // Zero amount fails closed.
        let zero = json!({ "op": "endure", "amount": 0, "schema_version": 1 });
        assert!(lower_endure(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Stray target fails closed.
        assert!(
            lower_endure(
                &ctx,
                as_map(&payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Unknown field fails closed.
        let extra = json!({ "op": "endure", "amount": 1, "schema_version": 1, "extra": true });
        assert!(lower_endure(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_endure(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }
}
