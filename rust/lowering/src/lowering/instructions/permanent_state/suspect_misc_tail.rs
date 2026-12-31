//! Wave 9 misc-tail `suspect_permanent` delegation helper (CR 701.60).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

/// Delegate `suspect_permanent` (CR 701.60) to [`crate::lowering::instructions::permanent_state::suspect::lower_suspect`]
/// so [`Operation::Suspect`] lowering is never duplicated across modules.
///
/// Admits schema v6+ with exact keys `["op", "card"]`, `card: "$target.0"`, and
/// a single creature target (Caught Red-Handed, It Doesn't Add Up). Attachment
/// (`source_attachment`), self (`$source.zone_object`), batch (`$targets` /
/// `$target_group.clause_1`), and `clear` shapes fail closed.
pub(crate) fn lower_suspect_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("suspect_permanent") {
        return Err(err("expected opcode `suspect_permanent`"));
    }
    crate::lowering::instructions::permanent_state::suspect::lower_suspect(ctx, map, targets, derivatives)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};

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
    fn suspect_permanent_delegates_to_w9_combat_extra_and_fails_closed() {
        let plain = json!({ "op": "suspect_permanent", "card": "$target.0" });
        let (rec, prog) = make_ctx_data(vec![plain.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_suspect_permanent(
                &ctx,
                as_map(&plain),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Suspect { target: 0 }
        );

        // Convenient Target shape (source_attachment enchanted_object) fails closed.
        let attachment = json!({
            "op": "suspect_permanent",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        });
        assert!(
            lower_suspect_permanent(
                &ctx,
                as_map(&attachment),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Absolving Lammasu clear shape lowers to Operation::ClearSuspected.
        let clear = json!({ "op": "suspect_permanent", "clear": "suspected_creatures" });
        assert_eq!(
            lower_suspect_permanent(&ctx, as_map(&clear), &[], &mut derivs).unwrap(),
            Operation::ClearSuspected {
                predicate: Some(ObjectPredicate {
                    zones: vec![_np_rules_native::game::state::Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }
        );

        // Batch shape delegates to w9_combat_extra and lowers cleanly.
        let batch = json!({ "op": "suspect_permanent", "cards": "$targets" });
        assert_eq!(
            lower_suspect_permanent(
                &ctx,
                as_map(&batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Suspect { target: 0 }
        );

        // Wrong opcode fails closed.
        let wrong_op = json!({ "op": "suspect", "card": "$target.0" });
        assert!(
            lower_suspect_permanent(
                &ctx,
                as_map(&wrong_op),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_suspect_permanent(
                &ctx_v5,
                as_map(&plain),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
    }
}
