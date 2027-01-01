//! Test-only candidate lowering for `choose_objects` with `bounded_hand_cast` onto
//! `Operation::BoundedHandCast`.
//!
//! Production rejects these versions until casting during resolution is available.
//! Candidate schema versions:
//! - v1: Expertise / fixed-MV free cast from controller's hand (*Kari Zev's Expertise*,
//!   *Sram's Expertise*, *Yahenni's Expertise*, *Rishkar's Expertise*, plus *Baral's Expertise*
//!   and *Marvo, Deep Operative* once their preceding blockers clear).
//! - v3: *Gandalf, Party Guest* (instant or sorcery, MV <= 2 * legendary Wizards you control).
//! - v5: *Electrodominance* (any nonland spell, MV <= announced X).
//! - v6: *Buster Sword* (any nonland spell, MV <= committed combat damage).
//! - v7: *Lady Octopus, Inspired Inventor* (artifact spell, MV <= source ingenuity counters).
//! - v8: *Maelstrom Archangel* (any nonland spell, unbounded MV).
//! - v9: *Glamdring* (instant or sorcery, MV <= committed combat damage).
//! - v10: *Geode Golem* (owned commander from command zone, unbounded MV).
//! - v11: *Kellan, the Kid* (permanent spell from hand with MV <= triggering nonhand spell MV,
//!   or put a land card from hand onto the battlefield).
//!
//! Deferred fail-closed:
//! - v4: *Silent-Blade Oni* / *Mindleech Mass* (opponent hand inspection cast; requires
//!   cross-owner non-exile stack placement authority in `state/objects.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    BoundedHandCastLimit, BoundedHandCastOrigin, Operation,
};
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryQuantity,
    QueryReduction,
};
use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, ObjectPredicate, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_empty_targets_and_v6(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err("bounded_hand_cast requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("bounded_hand_cast cannot bind explicit spell targets"));
    }
    Ok(())
}

fn require_controller_player(map: &Map<String, Value>) -> LoweringResult<()> {
    if str_field(map, "player") != Some("$controller") {
        return Err(err("bounded_hand_cast requires player `$controller`"));
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "player" | "bounded_hand_cast") {
            return Err(err(format!(
                "bounded_hand_cast has unsupported sibling field `{key}`"
            )));
        }
    }
    Ok(())
}

fn extract_mana_value_limit(spec: &Map<String, Value>) -> LoweringResult<&Value> {
    if spec.len() != 2 {
        return Err(err(
            "bounded_hand_cast requires only schema_version and mana_value_limit",
        ));
    }
    let limit = spec
        .get("mana_value_limit")
        .and_then(Value::as_object)
        .ok_or_else(|| err("bounded_hand_cast requires mana_value_limit object"))?;
    if limit.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(err("bounded_hand_cast mana_value_limit requires schema_version 1"));
    }
    limit
        .get("maximum")
        .ok_or_else(|| err("bounded_hand_cast mana_value_limit missing maximum"))
}

fn lower_legendary_wizard_limit(maximum: &Value) -> LoweringResult<BoundedHandCastLimit> {
    let max_obj = maximum
        .as_object()
        .ok_or_else(|| err("bounded_hand_cast v3 maximum must be an object"))?;
    if str_field(max_obj, "kind") != Some("public_query_effect_amount")
        || max_obj.get("schema_version").and_then(Value::as_u64) != Some(1)
    {
        return Err(err(
            "bounded_hand_cast v3 requires public_query_effect_amount v1",
        ));
    }
    let coeff = max_obj
        .get("coefficient")
        .and_then(Value::as_i64)
        .ok_or_else(|| err("bounded_hand_cast v3 missing integer coefficient"))?;
    let multiplier = i32::try_from(coeff)
        .ok()
        .filter(|&v| v > 0)
        .ok_or_else(|| err("bounded_hand_cast v3 coefficient must be positive i32"))?;
    let quantity = max_obj
        .get("quantity")
        .and_then(Value::as_object)
        .ok_or_else(|| err("bounded_hand_cast v3 missing quantity object"))?;
    if str_field(quantity, "scope") != Some("controller_zone") {
        return Err(err("bounded_hand_cast v3 requires scope controller_zone"));
    }
    let query = quantity
        .get("query")
        .and_then(Value::as_object)
        .ok_or_else(|| err("bounded_hand_cast v3 missing query object"))?;
    let zones_ok = query
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
    let subtypes_ok = query
        .get("subtypes_any")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("wizard"));
    let supertypes_ok = query
        .get("supertypes_all")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("legendary"));
    if !zones_ok || !subtypes_ok || !supertypes_ok {
        return Err(err(
            "bounded_hand_cast v3 requires legendary Wizard battlefield query",
        ));
    }
    let inner = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                subtypes_any: vec!["wizard".into()],
                supertypes_all: vec!["legendary".into()],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        read: ObjectRead::Current,
    };
    let expr = if multiplier == 1 {
        inner
    } else {
        AmountExpr::Adjusted {
            expr: Box::new(inner),
            arithmetic: AmountArithmetic {
                multiplier,
                ..AmountArithmetic::default()
            },
        }
    };
    Ok(BoundedHandCastLimit::Amount(expr))
}

fn lower_source_counter_limit(maximum: &Value) -> LoweringResult<BoundedHandCastLimit> {
    let max_obj = maximum
        .as_object()
        .ok_or_else(|| err("bounded_hand_cast v7 maximum must be an object"))?;
    if str_field(max_obj, "kind") != Some("scalar_effect_amount")
        || max_obj.get("schema_version").and_then(Value::as_u64) != Some(2)
        || str_field(max_obj, "origin") != Some("source_characteristic")
        || max_obj.get("coefficient").and_then(Value::as_u64) != Some(1)
    {
        return Err(err(
            "bounded_hand_cast v7 requires scalar_effect_amount v2 source_characteristic",
        ));
    }
    let counter = str_field(max_obj, "counter_name")
        .filter(|name| !name.trim().is_empty())
        .ok_or_else(|| err("bounded_hand_cast v7 missing non-empty counter_name"))?;
    Ok(BoundedHandCastLimit::SourceCounter {
        counter: counter.to_string(),
    })
}

// Parsing the staged IR is test-only. A successfully parsed shape does
// not authorize execution or a permission that outlives resolution.
fn parse_bounded_hand_cast_shape(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_empty_targets_and_v6(ctx, targets)?;
    require_controller_player(map)?;
    let spec = map
        .get("bounded_hand_cast")
        .and_then(Value::as_object)
        .ok_or_else(|| err("bounded_hand_cast must be an object"))?;
    let version = spec
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(
                "choose_objects `bounded_hand_cast` requires unimplemented runtime variant Operation::BoundedHandCast",
            )
        })?;

    let op = match version {
        1 => {
            let max_val = extract_mana_value_limit(spec)?;
            let n = max_val
                .as_u64()
                .and_then(|v| i32::try_from(v).ok())
                .ok_or_else(|| err("bounded_hand_cast v1 requires non-negative integer maximum"))?;
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Fixed(n)),
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        3 => {
            let max_val = extract_mana_value_limit(spec)?;
            let limit = lower_legendary_wizard_limit(max_val)?;
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit,
                types_any: vec![CardType::Instant, CardType::Sorcery],
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        4 => {
            return Err(err(
                "bounded_hand_cast schema_version 4 (opponent hand inspection) requires cross-owner hand cast authority",
            ));
        }
        5 => {
            let max_val = extract_mana_value_limit(spec)?;
            if max_val.as_str() != Some("$x") {
                return Err(err("bounded_hand_cast v5 requires maximum `$x`"));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(
                    BoundAmountRef::AnnouncedX,
                )),
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        6 => {
            let max_val = extract_mana_value_limit(spec)?;
            if max_val.as_str() != Some("$context.amount") {
                return Err(err(
                    "bounded_hand_cast v6 requires maximum `$context.amount`",
                ));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(
                    BoundAmountRef::CommittedEventAmount,
                )),
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        7 => {
            let max_val = extract_mana_value_limit(spec)?;
            let limit = lower_source_counter_limit(max_val)?;
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit,
                types_any: vec![CardType::Artifact],
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        8 => {
            if spec.len() != 1 {
                return Err(err("bounded_hand_cast v8 accepts only schema_version"));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::None,
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        9 => {
            let max_val = extract_mana_value_limit(spec)?;
            if max_val.as_str() != Some("$context.amount") {
                return Err(err(
                    "bounded_hand_cast v9 requires maximum `$context.amount`",
                ));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(
                    BoundAmountRef::CommittedEventAmount,
                )),
                types_any: vec![CardType::Instant, CardType::Sorcery],
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        10 => {
            if spec.len() != 1 {
                return Err(err("bounded_hand_cast v10 accepts only schema_version"));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerCommandCommander,
                limit: BoundedHandCastLimit::None,
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            }
        }
        11 => {
            if spec.len() != 1 {
                return Err(err("bounded_hand_cast v11 accepts only schema_version"));
            }
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::CommittedCastManaValue,
                types_any: vec![
                    CardType::Artifact,
                    CardType::Battle,
                    CardType::Creature,
                    CardType::Enchantment,
                    CardType::Planeswalker,
                ],
                exclude_land: true,
                or_put_land_onto_battlefield: true,
            }
        }
        other => {
            return Err(err(format!(
                "unsupported bounded_hand_cast schema_version {other}"
            )));
        }
    };
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "bhc:resolve:front:n1".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "bhc-test".to_string(),
            name: "Bounded Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "bhc-test".to_string(),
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

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn parses_proposed_shapes_but_rejects_them_at_admission() {
        let (record, program) = make_ctx();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // v1 (Sram's Expertise)
        let v1 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 1,
                "mana_value_limit": { "schema_version": 1, "maximum": 3 }
            }
        });
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v1), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast {
                origin: BoundedHandCastOrigin::ControllerHand,
                limit: BoundedHandCastLimit::Amount(AmountExpr::Fixed(3)),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
                ..
            }
        ));

        let op = parse_bounded_hand_cast_shape(&ctx, as_map(&v1), &[], &mut derivatives).unwrap();
        assert!(op.validate().unwrap_err().to_string().contains("resolving child-cast continuation"));
        assert!(derivatives.is_empty());

        // v5 (Electrodominance)
        let v5 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 5,
                "mana_value_limit": { "schema_version": 1, "maximum": "$x" }
            }
        });
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v5), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast {
                limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                ..
            }
        ));

        // v6 (Buster Sword) and v9 (Glamdring)
        let v6 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 6,
                "mana_value_limit": { "schema_version": 1, "maximum": "$context.amount" }
            }
        });
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&v6), &[], &mut derivatives).is_ok());

        let v9 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 9,
                "mana_value_limit": { "schema_version": 1, "maximum": "$context.amount" }
            }
        });
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v9), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast { types_any, .. }
                if types_any == vec![CardType::Instant, CardType::Sorcery]
        ));

        // v7 (Lady Octopus)
        let v7 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 7,
                "mana_value_limit": {
                    "schema_version": 1,
                    "maximum": {
                        "kind": "scalar_effect_amount",
                        "schema_version": 2,
                        "origin": "source_characteristic",
                        "counter_name": "ingenuity",
                        "coefficient": 1,
                        "binding_id": null,
                        "characteristic": null,
                        "history_fact": null
                    }
                }
            }
        });
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v7), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast {
                limit: BoundedHandCastLimit::SourceCounter { counter },
                types_any,
                ..
            } if counter == "ingenuity" && types_any == vec![CardType::Artifact]
        ));

        // v8 (Maelstrom Archangel), v10 (Geode Golem), v11 (Kellan)
        let v8 = json!({"op": "choose_objects", "player": "$controller", "bounded_hand_cast": {"schema_version": 8}});
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&v8), &[], &mut derivatives).is_ok());
        let v10 = json!({"op": "choose_objects", "player": "$controller", "bounded_hand_cast": {"schema_version": 10}});
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v10), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast { origin: BoundedHandCastOrigin::ControllerCommandCommander, .. }
        ));
        let v11 = json!({"op": "choose_objects", "player": "$controller", "bounded_hand_cast": {"schema_version": 11}});
        assert!(matches!(
            parse_bounded_hand_cast_shape(&ctx, as_map(&v11), &[], &mut derivatives).unwrap(),
            Operation::BoundedHandCast {
                limit: BoundedHandCastLimit::CommittedCastManaValue,
                or_put_land_onto_battlefield: true,
                ..
            }
        ));

        // v3 (Gandalf, Party Guest)
        let v3 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 3,
                "mana_value_limit": {
                    "schema_version": 1,
                    "maximum": {
                        "kind": "public_query_effect_amount",
                        "schema_version": 1,
                        "coefficient": 2,
                        "quantity": {
                            "scope": "controller_zone",
                            "schema_version": 1,
                            "query": {
                                "zones": ["battlefield"],
                                "subtypes_any": ["wizard"],
                                "supertypes_all": ["legendary"]
                            }
                        }
                    }
                }
            }
        });
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&v3), &[], &mut derivatives).is_ok());

        // v4 (Silent-Blade Oni / Mindleech Mass) fails closed explicitly.
        let v4 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": { "schema_version": 4, "hand_owner": "$context.target" }
        });
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&v4), &[], &mut derivatives).is_err());

        // Wrong player / non-empty targets / schema v5 rejected.
        let bad_player = json!({
            "op": "choose_objects",
            "player": "$opponent",
            "bounded_hand_cast": { "schema_version": 8 }
        });
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&bad_player), &[], &mut derivatives).is_err());
        assert!(
            parse_bounded_hand_cast_shape(
                &ctx,
                as_map(&v8),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
        let ctx5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(parse_bounded_hand_cast_shape(&ctx5, as_map(&v8), &[], &mut derivatives).is_err());
    }
}
