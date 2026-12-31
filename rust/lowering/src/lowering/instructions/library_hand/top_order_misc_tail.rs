//! Wave 9 misc-tail `put_hand_cards_on_library_top` lowering.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{HandSelection, TokenDefinition};

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

/// Lower closed `put_hand_cards_on_library_top` instructions (12/12 corpus
/// cards: Brainstorm, Brainsurge, Jace the Mind Sculptor, Aminatou, Cavalier of
/// Gales, Hidetsugu and Kairi, Riverwise Augur, Brainstone, Conch Horn,
/// Survivor of the Unseen, Gustha Ebbasdotter, Harmonized Trio // Brainstorm)
/// into [`Operation::SelectFromHand`] with
/// [`HandSelection::PutCardToLibraryTop`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player", "count"]`
/// - `player`: `"$controller"`
/// - `count`: positive integer fitting in `u16`
/// - `targets`: empty
///
/// Note: matches `instructions.rs` (`put_card_from_hand` with
/// `destination: "library_top"`). Admission requires `HandSelection::is_closed`
/// in `artifacts/private_selection.rs` to admit `PutCardToLibraryTop`.
pub(crate) fn lower_put_hand_cards_on_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "put_hand_cards_on_library_top requires schema version 6+",
        ));
    }
    if str_field(map, "op") != Some("put_hand_cards_on_library_top") {
        return Err(err("expected opcode `put_hand_cards_on_library_top`"));
    }
    if !targets.is_empty() {
        return Err(err(
            "put_hand_cards_on_library_top does not accept announced targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "count"],
        "put_hand_cards_on_library_top",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "put_hand_cards_on_library_top requires `player: \"$controller\"`",
        ));
    }
    let count_u64 = map
        .get("count")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("put_hand_cards_on_library_top `count` must be a positive integer"))?;
    if count_u64 == 0 || count_u64 > u16::MAX as u64 {
        return Err(err(
            "put_hand_cards_on_library_top `count` must be in 1..=u16::MAX",
        ));
    }
    let count = count_u64 as u16;

    Ok(Operation::SelectFromHand {
        instruction: HandSelection::PutCardToLibraryTop { count },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
    fn put_hand_cards_on_library_top_lowers_and_fails_closed() {
        let two = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 2
        });
        let (rec, prog) = make_ctx_data(vec![two.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&two), &[], &mut derivs).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCardToLibraryTop { count: 2 },
            }
        );

        let one = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 1
        });
        assert_eq!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&one), &[], &mut derivs).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCardToLibraryTop { count: 1 },
            }
        );

        // Zero count fails closed.
        let zero = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 0
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&zero), &[], &mut derivs).is_err()
        );

        // Overflow count fails closed.
        let overflow = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 65536
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&overflow), &[], &mut derivs).is_err()
        );

        // Non-controller player fails closed.
        let opponent = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$target.0",
            "count": 2
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&opponent), &[], &mut derivs).is_err()
        );

        // Stray target fails closed.
        assert!(
            lower_put_hand_cards_on_library_top(
                &ctx,
                as_map(&two),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Extra key fails closed.
        let extra = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 2,
            "extra": true
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&extra), &[], &mut derivs).is_err()
        );

        // Wrong opcode fails closed.
        let wrong_op = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "count": 2
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&wrong_op), &[], &mut derivs).is_err()
        );

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_put_hand_cards_on_library_top(&ctx_v5, as_map(&two), &[], &mut derivs).is_err()
        );
    }
}
