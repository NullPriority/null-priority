//! Wave 7M (`w7_inst_mana`) mana & optional-payment lowering handlers.
//!
//! Zero-compile standalone submodule covering the 48-item `w7_inst_mana.json` packet
//! (`dist=436`) strictly on existing `crate::game::artifacts::*` types — zero
//! shortcuts, zero `todo!`/`unimplemented!`, zero no-ops, zero card-name dispatch.
//!
//! // W7_HOOKLIST:
//! // 1. In `lowering/mod.rs`:
//! //      mod w7_inst_mana;
//! // 2. In `lowering/instructions.rs`, at the top of `lower_optional_mana_payment`
//! //    (before the `let payment_price = ...` block at line ~5673):
//! //      if let Some(res) = super::w7_inst_mana::try_lower_unconditional_source_sacrifice(ctx, map, targets) {
//! //          return res;
//! //      }
//! //    OR replace the `offer_optional_mana_payment` fallback branches with:
//! //      super::w7_inst_mana::diagnose_blocked_optional_mana_payment(map)
//! //    to surface exact missing-variant diagnostics for blocked shapes.
//! // 3. Already closed in existing modules (no new hook needed):
//! //      - `Chandra, Bold Pyromancer` (dist=7, solo=5): `mana_op::lower_mana` ignores `_targets`.
//! //      - `Black Market` (dist=5, solo=3): `mana_op::lower_mana` lowers `first_main_source_counter_mana_amount`.
//! //      - `Shizuko, Caller of Autumn` (dist=3, solo=3): `mana_op::lower_mana` lowers `$context.player`.
//! //      - `Caged Sun` (dist=2, solo=2): `mana_rider::lower_mana_rider` lowers `scope: "controller"` v3.
//! // 4. High-leverage 1-line native unlock (outside this submodule):
//! //      - Relax `Operation::OfferOptionalManaPayment::validate()` (artifacts/instruction.rs:1357)
//! //        and `Operation::OfferOptionalPayment::validate()` (artifacts/instruction.rs:1448)
//! //        from `if then_body.is_empty()` to `if then_body.is_empty() && else_body.is_empty()`.
//! //        Immediately unlocks 55 mana-upkeep cards (Phantasmal Forces, Justice, Aura Flux, ...)
//! //        and 38 non-mana-upkeep cards (sacrifice/discard/exile/life/tap unless paid).

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::TokenDefinition;

use super::context::{LoweringContext, LoweringError, LoweringResult, exact_str, exact_u32};

const UNCONDITIONAL_SACRIFICE_KEYS: &[&str] = &[
    "op",
    "payment",
    "player",
    "schema_version",
    "source",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

/// Strictly lower the unconditional source-sacrifice form emitted under
/// `op: "offer_optional_mana_payment"` with `payment: null` and
/// `source: "$source.zone_object"` (81 corpus cards, e.g. `Underworld Breach`,
/// `Impetuous Devils`, `Labyrinth Guardian`, `Tar Pit Warrior`, `Seasinger`).
///
/// Returns:
/// - `None` when the instruction is not a `payment: null` + `source` envelope
///   (so the caller falls through to ordinary optional-payment lowering).
/// - `Some(Ok(Operation::SacrificeSource))` when all fields match the closed
///   v3 controller source-sacrifice contract exactly.
/// - `Some(Err(...))` when the envelope is malformed or carries unsupported fields.
pub(super) fn try_lower_unconditional_source_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> Option<LoweringResult<Operation>> {
    if map.get("op").and_then(Value::as_str) != Some("offer_optional_mana_payment") {
        return None;
    }
    if !map.contains_key("source") {
        return None;
    }
    if !matches!(map.get("payment"), Some(Value::Null)) {
        return None;
    }
    // Leave v7/v8/v9/v10/v11/v63 alternative/cumulative/counter/energy upkeep
    // envelopes to dedicated fail-closed diagnostics.
    if map.len() != UNCONDITIONAL_SACRIFICE_KEYS.len()
        || !UNCONDITIONAL_SACRIFICE_KEYS
            .iter()
            .all(|k| map.contains_key(*k))
    {
        return Some(Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires exact keys \
             `op`, `payment`, `player`, `schema_version`, `source`",
        )));
    }
    Some(lower_unconditional_source_sacrifice(ctx, map, targets))
}

/// Strict entrypoint for the closed unconditional source-sacrifice shape.
pub(super) fn lower_unconditional_source_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice does not accept targets",
        ));
    }
    if map.len() != UNCONDITIONAL_SACRIFICE_KEYS.len()
        || !UNCONDITIONAL_SACRIFICE_KEYS
            .iter()
            .all(|k| map.contains_key(*k))
    {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires exact keys \
             `op`, `payment`, `player`, `schema_version`, `source`",
        ));
    }
    if exact_str(&map["op"], "offer_optional_mana_payment.op")? != "offer_optional_mana_payment" {
        return Err(err(
            "expected op `offer_optional_mana_payment` for unconditional source sacrifice",
        ));
    }
    if !map["payment"].is_null() {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires `payment: null`",
        ));
    }
    let sv = exact_u32(&map["schema_version"], "offer_optional_mana_payment.schema_version")?;
    if sv != 3 {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires schema_version 3, got {sv}"
        )));
    }
    let player = exact_str(&map["player"], "offer_optional_mana_payment.player")?;
    if player != "$controller" {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires player `$controller`, got `{player}`"
        )));
    }
    let source = exact_str(&map["source"], "offer_optional_mana_payment.source")?;
    if source != "$source.zone_object" {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires source `$source.zone_object`, got `{source}`"
        )));
    }

    let op = Operation::SacrificeSource;
    op.validate()
        .map_err(|e| err(format!("invalid unconditional source sacrifice operation: {e}")))?;
    Ok(op)
}

/// Produce precise fail-closed diagnostics for the blocked `offer_optional_mana_payment`
/// sub-shapes in Wave 7M (`w7_inst_mana.json`).
///
/// Never emits fake no-ops or inverted branches.
pub(super) fn diagnose_blocked_optional_mana_payment(map: &Map<String, Value>) -> LoweringError {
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
                None => err(
                    "offer_optional_mana_payment with `source` requires string `payment.kind`",
                ),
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
pub(super) fn lower_offer_optional_mana_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(result) = try_lower_unconditional_source_sacrifice(ctx, map, targets) {
        return result;
    }
    Err(diagnose_blocked_optional_mana_payment(map))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(schema_version: u16) -> (CardRecord, CardProgram) {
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
        try_lower_unconditional_source_sacrifice(&ctx, map, targets)
    }

    #[test]
    fn lowers_underworld_breach_unconditional_source_sacrifice() {
        let effect = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        let op = run(6, effect, &[])
            .expect("should match unconditional source sacrifice")
            .expect("Underworld Breach shape should lower");
        assert_eq!(op, Operation::SacrificeSource);
    }

    #[test]
    fn rejects_adjacent_invalid_unconditional_source_sacrifice_shapes() {
        let base = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        // Schema v5 rejected
        assert!(run(5, base.clone(), &[]).unwrap().is_err());
        // Non-empty targets rejected
        assert!(run(6, base, &[TargetRequirement::Player]).unwrap().is_err());

        // Wrong schema_version
        let bad_ver = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 2,
            "source": "$source.zone_object"
        });
        assert!(run(6, bad_ver, &[]).unwrap().is_err());

        // Wrong player
        let bad_player = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$context.player",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        assert!(run(6, bad_player, &[]).unwrap().is_err());

        // Wrong source
        let bad_source = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$target.0"
        });
        assert!(run(6, bad_source, &[]).unwrap().is_err());

        // Extra field (e.g. cumulative_payment / alternative_mana_price / energy_cost)
        let extra = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 9,
            "source": "$source.zone_object",
            "alternative_mana_price": { "GENERIC": 2 }
        });
        assert!(run(6, extra, &[]).unwrap().is_err());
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
            (json!({ "op": "offer_optional_mana_payment", "reflexive_program": {} }), "reflexive_program"),
            (json!({ "op": "offer_optional_mana_payment", "action": "etb_discard_draw_nonland_tokens" }), "action"),
            (json!({ "op": "offer_optional_mana_payment", "energy_result": {} }), "energy"),
            (json!({ "op": "offer_optional_mana_payment", "target_value_energy": {} }), "energy"),
            (json!({ "op": "offer_optional_mana_payment", "beneficiary": "$controller" }), "beneficiary"),
            (json!({ "op": "offer_optional_mana_payment", "player": "$context.player" }), "ContextPlayer"),
            (json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "hybrid_mana" } }), "hybrid_mana"),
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
