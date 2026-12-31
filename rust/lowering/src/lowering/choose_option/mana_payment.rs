//! Fail-closed diagnostics and Wave 7M adapter for `offer_optional_mana_payment`
//! sub-shapes (split from `w7_inst_mana.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, err};

/// Produce precise fail-closed diagnostics for the blocked `offer_optional_mana_payment`
/// sub-shapes in Wave 7M (`w7_inst_mana.json`).
///
/// Never emits fake no-ops or inverted branches.
pub(crate) fn diagnose_blocked_optional_mana_payment(map: &Map<String, Value>) -> LoweringError {
    if map.contains_key("reflexive_program") {
        return err(
            "offer_optional_mana_payment `reflexive_program` requires native reflexive trigger \
             program support on Operation::OfferOptionalManaPayment",
        );
    }
    if map.contains_key("action") {
        return err(
            "offer_optional_mana_payment `action` requires a dedicated native Operation variant \
             (e.g. `etb_discard_draw_nonland_tokens`)",
        );
    }
    if map.contains_key("energy_result") || map.contains_key("target_value_energy") {
        return err(
            "offer_optional_mana_payment energy payment/result fields require native energy cost \
             support on Operation::OfferOptionalPayment",
        );
    }
    if map.contains_key("beneficiary") {
        return err(
            "offer_optional_mana_payment `beneficiary` with `$context.player` requires \
             RecipientRef::ContextPlayer admission in artifacts::instruction::is_player_recipient",
        );
    }
    if map.get("player").and_then(Value::as_str) == Some("$context.player") {
        return err(
            "offer_optional_mana_payment player `$context.player` requires \
             RecipientRef::ContextPlayer admission in artifacts::instruction::is_player_recipient",
        );
    }
    if map.contains_key("source") {
        if let Some(payment) = map.get("payment").and_then(Value::as_object) {
            return match payment.get("kind").and_then(Value::as_str) {
                Some("mana") => err(
                    "offer_optional_mana_payment (sacrifice source unless mana paid) requires \
                     Operation::OfferOptionalManaPayment::validate() (artifacts/instruction.rs:1357) \
                     to allow empty `then_body` with non-empty `else_body`",
                ),
                Some(kind) => err(format!(
                    "offer_optional_mana_payment (sacrifice source unless `{kind}` paid) requires \
                     Operation::OfferOptionalPayment::validate() (artifacts/instruction.rs:1448) \
                     to allow empty `then_body` with non-empty `else_body`"
                )),
                None => {
                    err("offer_optional_mana_payment with `source` requires string `payment.kind`")
                }
            };
        }
    }
    if let Some(payment) = map.get("payment").and_then(Value::as_object) {
        if payment.get("kind").and_then(Value::as_str) == Some("hybrid_mana") {
            return err(
                "offer_optional_mana_payment `hybrid_mana` requires hybrid ManaCost representation \
                 on Operation::OfferOptionalManaPayment",
            );
        }
    }
    err("offer_optional_mana_payment shape is not expressible on existing Operation variants")
}

/// Unified `OPCODE_TABLE`-compatible adapter for Wave 7M testing and optional direct dispatch.
#[allow(dead_code)]
pub(crate) fn lower_offer_optional_mana_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(result) = crate::lowering::instructions::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice(ctx, map, targets) {
        return result;
    }
    Err(diagnose_blocked_optional_mana_payment(map))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(_schema_version: u16) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:trigger:front:n1".to_string(),
            ability_id: "card-1:trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Permanent".to_string(),
            layout: "normal".to_string(),
            type_line: "Enchantment".to_string(),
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

    fn run(
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> Option<LoweringResult<Operation>> {
        let (record, program) = make_ctx(schema_version);
        let ctx = LoweringContext::new(&record, &program, schema_version)
            .for_ability(&program.abilities[0])
            .expect("for_ability should succeed");
        let map = effect.as_object().expect("effect must be object");
        crate::lowering::instructions::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice(&ctx, map, targets)
    }

    #[test]
    fn leaves_mana_upkeep_to_fail_closed_diagnostic_and_never_inverts_branches() {
        let phantasmal_forces = json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        assert!(run(6, phantasmal_forces.clone(), &[]).is_none());
        let diag = diagnose_blocked_optional_mana_payment(phantasmal_forces.as_object().unwrap());
        assert!(diag.message.contains("artifacts/instruction.rs:1357"));
    }

    #[test]
    fn diagnoses_blocked_wave7m_optional_payment_variants() {
        let cases = [
            (
                json!({ "op": "offer_optional_mana_payment", "reflexive_program": {} }),
                "reflexive_program",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "action": "etb_discard_draw_nonland_tokens" }),
                "action",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "energy_result": {} }),
                "energy",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "target_value_energy": {} }),
                "energy",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "beneficiary": "$controller" }),
                "beneficiary",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "player": "$context.player" }),
                "ContextPlayer",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "hybrid_mana" } }),
                "hybrid_mana",
            ),
            (
                json!({
                    "op": "offer_optional_mana_payment",
                    "source": "$source.zone_object",
                    "payment": { "kind": "sacrifice" }
                }),
                "artifacts/instruction.rs:1448",
            ),
        ];
        for (val, expected_substr) in cases {
            let err = diagnose_blocked_optional_mana_payment(val.as_object().unwrap());
            assert!(
                err.message.contains(expected_substr),
                "expected `{expected_substr}` in `{}`",
                err.message
            );
        }
    }
}
