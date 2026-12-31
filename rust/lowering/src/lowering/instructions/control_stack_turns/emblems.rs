//! Fail-closed handler for `create_compiled_emblem`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult};

/// Fail-closed handler for `create_compiled_emblem`.
///
/// Delegates to `w8_inst_emblems_choice::lower_create_compiled_emblem` so all
/// three schema-v6 corpus envelopes (`Standard`, `OpponentDrawLoss`,
/// `EachOpponentUpkeepDamage`), controller bindings, target arity, and compiled
/// emblem ability payloads are strictly validated before failing closed on the
/// missing `Operation::CreateEmblem` runtime variant.
///
/// Note: `w8_inst_emblems_choice.rs:153` has a pre-existing latent compile
/// defect (`has_exact_keys` arity/return mismatch) tracked outside this file.
pub(crate) fn lower_create_compiled_emblem(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    crate::lowering::instructions::control_stack_turns::emblems_emblems_choice::lower_create_compiled_emblem(ctx, map, targets, derivatives)
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn create_compiled_emblem_validates_and_rejects_adjacent() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let emblem = parse_obj(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {
                "schema_version": 1,
                "oracle_id": "05e6b243-48a6-4a42-bc5f-413441de9c33",
                "abilities": [{
                    "capabilities": ["combat.block.flying", "object.emblem.compiled_abilities"],
                    "event": "characteristics.evaluate",
                    "kind": "static",
                    "semantic_key": "05e6b243:static:granted:1",
                    "text": "Creatures you control get +2/+2 and have flying."
                }]
            }
        }));
        assert!(matches!(
            lower_create_compiled_emblem(&ctx, &emblem, &[], &mut derivs),
            Ok(Operation::CreateEmblem(_))
        ));

        // Adjacent reject: malformed emblem payload fails strict w8_inst_emblems_choice validator
        let bad_emblem = parse_obj(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {"name": "Soldier Emblem"}
        }));
        assert!(lower_create_compiled_emblem(&ctx, &bad_emblem, &[], &mut derivs).is_err());

        // Adjacent reject: opponent draw-loss variant requires a target requirement
        let mut opp_emblem = emblem.clone();
        opp_emblem.insert("controller".into(), json!("$target.0"));
        opp_emblem.insert("opponent_draw_loss_emblem_version".into(), json!(1));
        assert!(
            lower_create_compiled_emblem(&ctx, &opp_emblem, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("target requirement")
        );

        // Adjacent reject: pre-v6 emblem rejected
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_create_compiled_emblem(&ctx_v5, &emblem, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );
    }
}
