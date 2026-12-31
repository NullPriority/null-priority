use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// `temporary_protected_attack_payment` (Forbidding Spirit, `dist=2` / `solo=1`)
/// — fails closed until a native `Operation::TemporaryProtectedAttackPayment`
/// variant exists.
pub(crate) fn lower_temporary_protected_attack_payment(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let template = map
        .get("cost")
        .and_then(Value::as_object)
        .and_then(|c| c.get("template_id"))
        .and_then(Value::as_str)
        .unwrap_or("<missing>");
    Err(err(format!(
        "temporary_protected_attack_payment (template_id={template:?}) requires missing variant Operation::TemporaryProtectedAttackPayment"
    )))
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
    fn temporary_protected_attack_payment_reports_missing_variant() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let forbidding = as_map(json!({
            "op": "temporary_protected_attack_payment",
            "schema_version": 1,
            "cost": {
                "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1"
            }
        }));
        assert!(
            lower_temporary_protected_attack_payment(&ctx, &forbidding, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::TemporaryProtectedAttackPayment")
        );
    }
}
