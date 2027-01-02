//! Strict lowering for unconditional source-sacrifice emitted under
//! `op: "offer_optional_mana_payment"` with `payment: null` and
//! `source: "$source.zone_object"` (split from `w7_inst_mana.rs`).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, exact_str, exact_u32};

const UNCONDITIONAL_SACRIFICE_KEYS: &[&str] =
    &["op", "payment", "player", "schema_version", "source"];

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
pub fn try_lower_unconditional_source_sacrifice(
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
pub fn lower_unconditional_source_sacrifice(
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
    let sv = exact_u32(
        &map["schema_version"],
        "offer_optional_mana_payment.schema_version",
    )?;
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
    op.validate().map_err(|e| {
        err(format!(
            "invalid unconditional source sacrifice operation: {e}"
        ))
    })?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
}
