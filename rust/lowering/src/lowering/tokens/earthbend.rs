//! Wave-9 `earthbend_land` closed validator (CR 701.66; split from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::{ObjectPredicate, TokenDefinition};

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::tokens::copy_overrides::lower_copy_quantity;
use crate::lowering::tokens::creation::{
    EarthbendAmountSpec, EarthbendTargetRef, parse_earthbend_land,
};

/// Validates `earthbend_land` (CR 701.66) under schema v6+ using the canonical
/// parser in `tokens::creation` and fails closed with the exact missing
/// `rules-runtime` artifact addition diagnostic.
///
/// Corpus: 27 cards / 28 hits (all `blocked_native`), all with exact keys
/// `["amount", "op", "target"]` (`target`: `"$target.0"`,
/// `"$target_group.target_0.0"`, `"$target_group.target_1.0"`).
///
/// Why existing `Operation::*` variants cannot represent this losslessly:
/// - `Operation::ModifyTargetCharacteristics` is hardcoded to
///   `layers::set_source_characteristics_until_end_of_turn` (not indefinite).
/// - `DelayedScheduleTiming` only supports `NextAnyUpkeep`, `EndOfCombat`, and
///   `NextEndStep` (no target-bound die-or-exile return-to-battlefield-tapped
///   delayed zone-change trigger).
///
/// Minimal artifact addition:
/// `Operation::Earthbend { target: u8, amount: AmountExpr }` plus a continuous
/// indefinite 0/0 haste land-creature animation layer (preserving land types),
/// `+1/+1` counters, and a delayed return-to-battlefield-tapped zone-change
/// trigger on die or exile.
/// Maps the closed `earthbend_land` target binding to its positional target slot.
pub(crate) const fn earthbend_target_slot(target: EarthbendTargetRef) -> u8 {
    match target {
        EarthbendTargetRef::Target0 | EarthbendTargetRef::TargetGroup0 => 0,
        EarthbendTargetRef::TargetGroup1 => 1,
    }
}

pub(crate) fn lower_earthbend_land(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let raw = Value::Object(map.clone());
    let spec = parse_earthbend_land(&raw, ctx.schema_version)?;
    let slot = earthbend_target_slot(spec.target);
    if !targets.is_empty() && usize::from(slot) >= targets.len() {
        return Err(err(format!(
            "earthbend_land target slot {slot} is out of range for {} target requirement(s)",
            targets.len()
        )));
    }
    let amount = match &spec.amount {
        EarthbendAmountSpec::Fixed { value } => {
            let count = i32::try_from(*value)
                .map_err(|_| err("earthbend_land fixed amount exceeds i32::MAX"))?;
            if count <= 0 {
                return Err(err("earthbend_land fixed amount must be positive"));
            }
            AmountExpr::Fixed(count)
        }
        EarthbendAmountSpec::ControllerPublicCounter {
            counter,
            coefficient,
            ..
        } => {
            if counter != "experience" {
                return Err(err(format!(
                    "unsupported earthbend_land controller public counter `{counter}`"
                )));
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::ControllerExperienceCounters,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|error| err(error.to_string()))?;
            let base = AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            };
            if *coefficient == 1 {
                base
            } else {
                let multiplier = i32::try_from(*coefficient).map_err(|_| {
                    err("earthbend_land counter coefficient exceeds i32::MAX")
                })?;
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: AmountArithmetic {
                        multiplier,
                        ..AmountArithmetic::default()
                    },
                }
            }
        }
        EarthbendAmountSpec::PublicQuery(_) => {
            lower_copy_quantity(&map["amount"], ctx.schema_version)?
        }
    };
    let op = Operation::Earthbend {
        target: slot,
        amount,
    };
    op.validate().map_err(|error| err(error.detail))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "earthbend-test".to_string(),
            ability_id: "earthbend-test".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "test-earthbend".to_string(),
            name: "Test Earthbend".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Earthbend".to_string(),
            type_line: "Sorcery".to_string(),
            ..Default::default()
        };
        let program = CardProgram {
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn lower_with_version(version: u16, payload: Value) -> LoweringResult<Operation> {
        let (record, program) = make_record_and_program();
        let base = LoweringContext::new(&record, &program, version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .expect("ability context")
            .for_instruction(0);
        lower_earthbend_land(&ctx, payload.as_object().expect("object payload"), &[], &mut Vec::new())
    }

    #[test]
    fn schema_v6_gate_rejects_pre_v6_and_reports_earthbend_semantics_on_v6() {
        let payload = json!({
            "op": "earthbend_land",
            "target": "$target.0",
            "amount": 2
        });

        let v5_err = lower_with_version(5, payload.clone()).unwrap_err();
        assert!(
            v5_err.message.contains("schema-v6"),
            "expected v6 gate error, got: {}",
            v5_err.message
        );

        let op = lower_with_version(6, payload).expect("v6 earthbend lowers");
        assert!(matches!(
            op,
            Operation::Earthbend {
                target: 0,
                amount: AmountExpr::Fixed(2),
            }
        ));
    }

    #[test]
    fn validates_all_closed_target_bindings_and_supported_amount_forms() {
        let op0 = lower_with_version(
            6,
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": 2 }),
        )
        .expect("target.0 fixed");
        assert!(matches!(
            op0,
            Operation::Earthbend { target: 0, amount: AmountExpr::Fixed(2) }
        ));

        let op_g0 = lower_with_version(
            6,
            json!({ "op": "earthbend_land", "target": "$target_group.target_0.0", "amount": 4 }),
        )
        .expect("target_group.target_0.0 fixed");
        assert!(matches!(
            op_g0,
            Operation::Earthbend { target: 0, amount: AmountExpr::Fixed(4) }
        ));

        let op_g1 = lower_with_version(
            6,
            json!({
                "op": "earthbend_land",
                "target": "$target_group.target_1.0",
                "amount": {
                    "kind": "controller_public_counter_count",
                    "counter": "experience",
                    "coefficient": 1,
                    "schema_version": 1
                }
            }),
        )
        .expect("target_group.target_1.0 experience");
        assert!(matches!(
            op_g1,
            Operation::Earthbend {
                target: 1,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerExperienceCounters,
                        ..
                    },
                    read: ObjectRead::Current,
                },
            }
        ));
    }

    #[test]
    fn rejects_malformed_op_keys_targets_and_amounts() {
        let cases = [
            json!({ "op": "other_op", "target": "$target.0", "amount": 2 }),
            json!({ "op": "earthbend_land", "target": "$target.0" }),
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": 2, "extra": true }),
            json!({ "op": "earthbend_land", "target": "$target.1", "amount": 2 }),
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": 0 }),
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": -1 }),
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": "two" }),
            json!({ "op": "earthbend_land", "target": "$target.0", "amount": {} }),
            json!({
                "op": "earthbend_land",
                "target": "$target.0",
                "amount": { "kind": "unknown_kind" }
            }),
            json!({
                "op": "earthbend_land",
                "target": "$target.0",
                "amount": {
                    "kind": "controller_public_counter_count",
                    "counter": "",
                    "coefficient": 1,
                    "schema_version": 1
                }
            }),
            json!({
                "op": "earthbend_land",
                "target": "$target.0",
                "amount": {
                    "kind": "controller_public_counter_count",
                    "counter": "experience",
                    "coefficient": 0,
                    "schema_version": 1
                }
            }),
        ];

        for payload in cases {
            let err = lower_with_version(6, payload.clone()).unwrap_err();
            assert!(
                !err.message.contains("Operation::Earthbend"),
                "malformed payload {payload} bypassed validation: {}",
                err.message
            );
        }
    }

    #[test]
    fn maps_target_slots_and_rejects_out_of_range_target_requirements() {
        assert_eq!(earthbend_target_slot(EarthbendTargetRef::Target0), 0);
        assert_eq!(earthbend_target_slot(EarthbendTargetRef::TargetGroup0), 0);
        assert_eq!(earthbend_target_slot(EarthbendTargetRef::TargetGroup1), 1);

        let (record, program) = make_record_and_program();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .expect("ability context")
            .for_instruction(0);
        let payload = json!({
            "op": "earthbend_land",
            "target": "$target_group.target_1.0",
            "amount": 2
        });
        let single_target = vec![TargetRequirement::AnyTarget];
        let err = lower_earthbend_land(
            &ctx,
            payload.as_object().expect("object payload"),
            &single_target,
            &mut Vec::new(),
        )
        .unwrap_err();
        assert!(
            err.message.contains("out of range"),
            "expected out-of-range error, got: {}",
            err.message
        );
    }
}
