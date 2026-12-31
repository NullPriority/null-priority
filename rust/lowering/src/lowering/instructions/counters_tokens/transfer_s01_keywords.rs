#![allow(dead_code)]

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_keys as has_exact_keys, exact_str,
};

const MODULAR_TRANSFER_KEYS: &[&str] = &[
    "op",
    "amount",
    "card",
    "counter_snapshot",
    "player",
    "rule_id",
    "source",
];

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected keys: expected {expected:?}"
        )));
    }
    Ok(())
}

// ===========================================================================
// 3. MODULAR (CR 702.43a) — 21 blocked_native / 23 corpus transfer nodes
// ===========================================================================

/// Typed specification for the CR 702.43a `offer_modular_counter_transfer` opcode
/// emitted by `modular-lki-counter-transfer-v1`.
///
/// Note: the static entry replacement half (`replacement.zone.self-entry-counter.v1`
/// and `replacement.zone.sunburst.v1`) is already lowered in `lowering/entry.rs`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ModularCounterTransferSpec {
    pub(crate) rule_id: String,
    pub(crate) amount_binding: String,
    pub(crate) target_binding: String,
    pub(crate) counter_snapshot_binding: String,
    pub(crate) player: String,
    pub(crate) source: String,
}

/// Strictly validate an `offer_modular_counter_transfer` envelope against the
/// CR 702.43a target contract (exactly 1 battlefield artifact creature target).
pub(crate) fn parse_modular_counter_transfer_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ModularCounterTransferSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_modular_counter_transfer requires schema version 6+",
        ));
    }
    require_exact_object_keys(map, MODULAR_TRANSFER_KEYS, "offer_modular_counter_transfer")?;
    if exact_str(&map["op"], "modular.op")? != "offer_modular_counter_transfer" {
        return Err(err(
            "offer_modular_counter_transfer requires `op: \"offer_modular_counter_transfer\"`",
        ));
    }
    let rule_id = exact_str(&map["rule_id"], "modular.rule_id")?;
    let amount = exact_str(&map["amount"], "modular.amount")?;
    let card = exact_str(&map["card"], "modular.card")?;
    let snapshot = exact_str(&map["counter_snapshot"], "modular.counter_snapshot")?;
    let player = exact_str(&map["player"], "modular.player")?;
    let source = exact_str(&map["source"], "modular.source")?;

    if rule_id != "702.43a"
        || amount != "$context.modular_counter_count"
        || card != "$target.0"
        || snapshot != "$context.modular_counter_snapshot"
        || player != "$controller"
        || source != "$stack"
    {
        return Err(err(
            "offer_modular_counter_transfer requires exact CR 702.43a bindings \
             (rule_id=702.43a, amount=$context.modular_counter_count, card=$target.0, \
             counter_snapshot=$context.modular_counter_snapshot, player=$controller, source=$stack)",
        ));
    }

    // CR 702.43a: target artifact creature on the battlefield.
    if targets.len() != 1 {
        return Err(err(format!(
            "offer_modular_counter_transfer requires exactly 1 target, got {}",
            targets.len()
        )));
    }
    match &targets[0] {
        TargetRequirement::Object { predicate }
            if predicate.zones == [Zone::Battlefield]
                && predicate.types_all.contains(&CardType::Artifact)
                && predicate.types_all.contains(&CardType::Creature)
                && predicate.types_all.len() == 2 => {}
        other => {
            return Err(err(format!(
                "offer_modular_counter_transfer target must be a battlefield artifact creature, got {other:?}"
            )));
        }
    }

    Ok(ModularCounterTransferSpec {
        rule_id: rule_id.to_string(),
        amount_binding: amount.to_string(),
        target_binding: card.to_string(),
        counter_snapshot_binding: snapshot.to_string(),
        player: player.to_string(),
        source: source.to_string(),
    })
}

/// `OPCODE_TABLE`-compatible handler for `offer_modular_counter_transfer` (CR 702.43a).
///
/// Validates the exact closed corpus envelope (schema v6+, 1 battlefield artifact
/// creature target) and lowers to `Operation::OfferModularCounterTransfer { target: 0 }`.
#[allow(dead_code)]
pub(crate) fn lower_offer_modular_counter_transfer(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_modular_counter_transfer_spec(ctx, map, targets)?;
    Ok(Operation::OfferModularCounterTransfer { target: 0 })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8-s01:ab1".to_string(),
            ability_id: "w8-s01:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                COVERAGE_FRAGMENT.to_string(),
            ],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-s01".to_string(),
            name: "Test S01 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Test".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-s01".to_string(),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test payload must be object")
    }

    #[test]
    fn modular_spec_validates_and_fails_closed() {
        let modular = json!({
            "op": "offer_modular_counter_transfer",
            "amount": "$context.modular_counter_count",
            "card": "$target.0",
            "counter_snapshot": "$context.modular_counter_snapshot",
            "player": "$controller",
            "rule_id": "702.43a",
            "source": "$stack",
        });
        let (rec_m, prog_m) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![modular.clone()],
        );
        let base_m = LoweringContext::new(&rec_m, &prog_m, 6);
        let ctx_m = base_m
            .for_ability(&prog_m.abilities[0])
            .unwrap()
            .for_instruction(0);
        let artifact_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact, CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        assert!(
            parse_modular_counter_transfer_spec(
                &ctx_m,
                as_map(&modular),
                &[artifact_creature.clone()]
            )
            .is_ok()
        );
        assert!(
            parse_modular_counter_transfer_spec(
                &ctx_m,
                as_map(&modular),
                &[TargetRequirement::Creature]
            )
            .is_err()
        );
        let mut derivs = Vec::new();
        assert_eq!(
            lower_offer_modular_counter_transfer(
                &ctx_m,
                as_map(&modular),
                &[artifact_creature],
                &mut derivs
            )
            .unwrap(),
            Operation::OfferModularCounterTransfer { target: 0 }
        );
    }
}
