use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

/// `choose_option` with `reselect_attack_batch` (Tuvok, Chief Tactical Officer,
/// `dist=2` / `solo=2`) — fails closed until a native
/// `Operation::ReselectAttackBatch` variant exists.
pub(crate) fn lower_reselect_attack_batch(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let batch = str_field(map, "reselect_attack_batch").unwrap_or("<missing>");
    Err(err(format!(
        "`choose_option` has unsupported field or marker subsystem `reselect_attack_batch` ({batch:?}); requires Operation::ReselectAttackBatch"
    )))
}

/// `choose_option` with `attacking_card_entry` (Yore-Tiller Nephilim, `dist=2`
/// / `solo=1`) — fails closed until a native `Operation::MoveCardAttacking`
/// variant exists.
pub(crate) fn lower_attacking_card_entry(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`choose_option` has unsupported field or marker subsystem `attacking_card_entry`; requires Operation::MoveCardAttacking",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: Vec::new(),
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test Card".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            other => panic!("expected JSON object, got {other:?}"),
        }
    }

    #[test]
    fn reselect_attackers_fail_closed_handlers_report_exact_missing_variants() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let tuvok = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "reselect_attack_batch": "targets"
        }));
        assert!(
            lower_reselect_attack_batch(&ctx, &tuvok, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::ReselectAttackBatch")
        );

        let yore = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "attacking_card_entry": { "op": "move" }
        }));
        assert!(
            lower_attacking_card_entry(&ctx, &yore, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::MoveCardAttacking")
        );
    }
}
