//! Return-permanent-targets-to-hand lowerer split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult};


/// Lower single-target `return_permanent_targets_to_owner_hand` into
/// [`Operation::ReturnToHand`], delegating strict schema-v6 validation of all
/// corpus shapes (single-target, fixed multi-target, `selected_target_count`,
/// `cast_x_effect_amount`, `target_roles`, and `$target_group.<id>`) to
/// [`crate::lowering::w8_bounce_multi::lower_return_permanent_targets_to_hand_if_single`].
///
/// Corpus (`corpus_enriched_jsonl`, 80 occurrences / 79 commander-legal; 72 blocked in
/// `np_project_v6_wave7_final/results.jsonl`):
/// - 34 single-target occurrences (`cards: "$targets"`, `maximum_targets: 1`, 1
///   battlefield permanent slot) lower losslessly to `Operation::ReturnToHand { target: 0 }`
/// - 46 non-single / dynamic / role-tagged / group-bound occurrences fail closed
///   citing `Operation::ReturnToHandTargets` without dropping target slots or clauses.
///
/// Note: `Operation::ReturnToHand` carries only `target: u8`, and
/// `effects/admission.rs::validate_ordered_leaf` rejects `Operation::ReturnToHand`
/// inside `Operation::Sequence`. Therefore multi-target (`maximum_targets >= 2`),
/// dynamic-count, `target_roles`, and `$target_group.*` shapes MUST fail closed
/// until native `Operation::ReturnToHandTargets` (and target-group binding) lands.
pub(crate) fn lower_return_permanent_targets_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    crate::lowering::instructions::zone_moves::bounce_bounce_multi::lower_return_permanent_targets_to_hand_if_single(
        ctx,
        map,
        targets,
        derivatives,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    fn make_ctx(
        schema_version: u16,
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
        mode: Option<u8>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card:{event}:front:n0"),
            ability_id: format!("card:{event}:front:n0"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = (schema_version, mode);
        (record, program)
    }

    fn bf_pred() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        }
    }

    fn gy_pred() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..Default::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn return_permanent_targets_to_owner_hand_single_ok_and_multi_fails_closed() {
        let single = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        let (r, p) = make_ctx(
            6,
            "permanent.enter.self",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Wrong zone target rejected
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .is_err()
        );

        // Empty targets rejected
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[],
                &mut d
            )
            .is_err()
        );

        // Multi-target (Counterintelligence shape) lowers to ReturnToHandTargets
        let multi = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                multi.as_object().unwrap(),
                &[bf_pred(), bf_pred()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }
        );

        // max_targets=2 with only 1 flat slot must also fail closed (no silent clause drop)
        let partial_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            multi.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{partial_err:?}").contains("ReturnToHandTargets"));

        // announced_target_count + selected_target_count (Scapegoat shape)
        let scapegoat = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        let sg_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            scapegoat.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{sg_err:?}").contains("ReturnToHandTargets"));

        // target_roles (Aether Tradewinds shape) now lowers losslessly to ReturnToHandTargets
        let roles = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
        });
        let roles_op = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            roles.as_object().unwrap(),
            &[bf_pred(), bf_pred()],
            &mut d,
        )
        .unwrap();
        assert_eq!(
            roles_op,
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );

        // target_roles with partial slot count must fail closed (cannot drop role slot)
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                roles.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // $target_group.* binding (Karn's Temporal Sundering shape)
        let group = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$target_group.clause_1",
            "maximum_targets": 1,
        });
        let group_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            group.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{group_err:?}").contains("ReturnToHandTargets"));

        // Invalid $target_group.* id rejected strictly by w8_bounce_multi
        let bad_group = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$target_group.bad-id!",
            "maximum_targets": 1,
        });
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                bad_group.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Dynamic cast_x_effect_amount (Aether Tide / Distorting Wake shape)
        let dyn_x = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
        });
        let dyn_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            dyn_x.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{dyn_err:?}").contains("ReturnToHandTargets"));

        // Dynamic maximum_targets missing announced_target_count rejected strictly
        let dyn_x_no_flag = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
        });
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                dyn_x_no_flag.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Schema-v5 gate rejected
        let base_v5 = LoweringContext::new(&r, &p, 5);
        let ctx_v5 = base_v5
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx_v5,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Non-resolving ability rejected
        let (r2, p2) = make_ctx(
            6,
            "static",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base2 = LoweringContext::new(&r2, &p2, 6);
        let ctx2 = base2
            .for_ability(&p2.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx2,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .is_err()
        );
    }
}
