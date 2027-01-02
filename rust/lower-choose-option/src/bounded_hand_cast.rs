//! Terminal resolution cast with a fixed, announced, or combat-bound ceiling.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    BoundedHandCastLimit, BoundedHandCastOrigin, Operation,
};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::CardType;
#[cfg(test)]
use np_card_program::artifacts::quantity::{
    AmountArithmetic, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
#[cfg(test)]
use np_card_program::artifacts::{
    ControllerRelation, ObjectPredicate, TokenDefinition,
};
#[cfg(test)]
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};

#[cfg(test)]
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
    if limit.len() != 2 || limit.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(err("bounded_hand_cast mana_value_limit requires schema_version 1"));
    }
    limit
        .get("maximum")
        .ok_or_else(|| err("bounded_hand_cast mana_value_limit missing maximum"))
}

pub(super) fn lower_attacking_instant_or_sorcery(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    use serde_json::json;

    let ability = ctx.current_ability.ok_or_else(|| err("hand cast requires its attack trigger"))?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || !["casting.resolution.fixed_bounded_hand", "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack", "trigger.placement.apnap"]
            .iter().all(|cap| ctx.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || Value::Object(map.clone()) != json!({
            "op":"choose_objects", "player":"$controller",
            "free_hand_spell_attack":{"optional":true,"origin":"hand","schema_version":1,
                "spell_types":["instant","sorcery"]},
        })
        || !matches!(np_lower_triggers::combat::lower_v6_attack_subscription(ctx.schema_version, ability)?,
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::Source },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) }))
    {
        return Err(err("free instant or sorcery requires its exact source attack and private hand"));
    }
    Ok(Operation::BoundedHandCast {
        origin: BoundedHandCastOrigin::ControllerHand,
        limit: BoundedHandCastLimit::None,
        types_any: vec![CardType::Instant, CardType::Sorcery],
        exclude_land: true,
        or_put_land_onto_battlefield: false,
    })
}

pub(super) fn lower_bounded_hand_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    hooks: &crate::ChooseOptionHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version != 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !ctx.has_capability("casting.resolution.fixed_bounded_hand")
        || !ctx.current_ability.zip(ctx.current_instruction_index).is_some_and(|(ability, index)| {
            ability.modes.is_empty() && index.checked_add(1) == Some(ability.effects.len())
        })
    {
        return Err(err("BoundedHandCast requires a terminal v6 instruction casting during resolution"));
    }
    require_controller_player(map)?;
    let spec = map.get("bounded_hand_cast").and_then(Value::as_object)
        .ok_or_else(|| err("BoundedHandCast needs an exact descriptor"))?;
    let ability = ctx.current_ability.ok_or_else(|| err("BoundedHandCast lacks a resolving source"))?;
    if str_field(map, "op") != Some("choose_objects")
        || ability.effects.last().and_then(Value::as_object) != Some(map)
    {
        return Err(err("BoundedHandCast requires the last authored effects node"));
    }
    let combat_source = ability.event == "damage.dealt.self" && ability.active_zone == "battlefield"
        && ability.has_capability("casting.resolution.own_hand_after_source_combat_damage")
        && ability.has_capability("trigger.event.normalized_damage");
    let equipment = ability.event == "damage.dealt" && ability.active_zone == "battlefield"
        && ability.has_capability("casting.resolution.equipped_combat_damage_hand_cast")
        && ability.has_capability("attachment.reference.current_or_lki")
        && ability.has_capability("trigger.event.normalized_damage");
    let hand = BoundedHandCastOrigin::ControllerHand;
    let version = spec.get("schema_version").and_then(Value::as_u64);
    let (origin, limit, types_any) = match version {
        Some(1) => {
            let maximum = extract_mana_value_limit(spec)?.as_u64().and_then(|n| i32::try_from(n).ok())
                .ok_or_else(|| err("BoundedHandCast needs a nonnegative fixed mana value"))?;
            (hand, BoundedHandCastLimit::Amount(AmountExpr::Fixed(maximum)), Vec::new())
        }
        Some(5) if ability.event == "resolve" && ability.active_zone == "stack"
            && ability.has_capability("casting.resolution.announced_x_hand_cast_after_damage")
            && ability.has_capability("quantity_expression.declared_effect_amount")
            && extract_mana_value_limit(spec)?.as_str() == Some("$x") =>
            (hand, BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)), Vec::new()),
        Some(6 | 9) if equipment && extract_mana_value_limit(spec)?.as_str() == Some("$context.amount") => {
            use np_card_program::artifacts::AbilityKind;
            use np_card_program::event_spec::Timing;
            let canonical = matches!((hooks.lower_trigger)(ctx, ability)?,
                Some(AbilityKind::Triggered { event }) if matches!(event.subscriptions(), [sub]
                    if sub.timing == Timing::EquippedCombatDamageToPlayer));
            if !canonical {
                return Err(err("bounded hand cast requires the committed equipped-creature combat damage trigger"));
            }
            let types = if version == Some(9) { vec![CardType::Instant, CardType::Sorcery] } else { Vec::new() };
            (hand, BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)), types)
        }
        Some(8) if combat_source && spec.len() == 1 => (hand, BoundedHandCastLimit::None, Vec::new()),
        Some(10) if combat_source && spec.len() == 1 =>
            (BoundedHandCastOrigin::ControllerCommandCommander, BoundedHandCastLimit::None, Vec::new()),
        _ => return Err(err("BoundedHandCast requires a closed immediate ceiling and source")),
    };
    Ok(Operation::BoundedHandCast { origin, limit, types_any, exclude_land: true,
        or_put_land_onto_battlefield: false })
}

#[cfg(test)]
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

#[cfg(test)]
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
#[cfg(test)]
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
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn fixed_bounded_hand_cast_requires_terminal_parent_and_closed_bound() {
        let (record, mut program) = make_ctx();
        let effect = json!({
            "op": "choose_objects", "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 1,
                "mana_value_limit": {"schema_version": 1, "maximum": 4}
            },
        });
        let mut ability = program.abilities[0].clone();
        ability.capability_dependencies.push("casting.resolution.fixed_bounded_hand".into());
        ability.effects = vec![json!({"op": "return_permanent_targets_to_owner_hand"}), effect.clone()];
        program.abilities[0] = ability;
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let exact = effect.as_object().unwrap();
        assert!(matches!(lower_bounded_hand_cast(&ctx.for_instruction(1), exact, &crate::noop_hooks()).unwrap(),
            Operation::BoundedHandCast {
                limit: BoundedHandCastLimit::Amount(AmountExpr::Fixed(4)), ..
            }));
        assert!(lower_bounded_hand_cast(&ctx.for_instruction(0), exact, &crate::noop_hooks()).is_err());
        let mut reopened = effect.clone();
        reopened["bounded_hand_cast"]["mana_value_limit"]["unsupported"] = json!(true);
        assert!(lower_bounded_hand_cast(&ctx.for_instruction(1), reopened.as_object().unwrap(), &crate::noop_hooks()).is_err());
    }

    #[test]
    #[ignore = "requires np-lowering hook: lower_trigger"]
    fn native_bounded_cast_sources_bind_each_exact_announced_or_damage_ceiling() {
        for (version, event, zone, max, extra_caps) in [
            (5, "resolve", "stack", Some("$x"), vec!["casting.resolution.announced_x_hand_cast_after_damage",
                "quantity_expression.declared_effect_amount"]),
            (6, "damage.dealt", "battlefield", Some("$context.amount"), vec![
                "casting.resolution.equipped_combat_damage_hand_cast", "attachment.reference.current_or_lki",
                "trigger.event.normalized_damage"]),
            (9, "damage.dealt", "battlefield", Some("$context.amount"), vec![
                "casting.resolution.equipped_combat_damage_hand_cast", "attachment.reference.current_or_lki",
                "trigger.event.normalized_damage"]),
            (8, "damage.dealt.self", "battlefield", None, vec![
                "casting.resolution.own_hand_after_source_combat_damage", "trigger.event.normalized_damage"]),
            (10, "damage.dealt.self", "battlefield", None, vec![
                "casting.resolution.own_hand_after_source_combat_damage", "trigger.event.normalized_damage"]),
        ] {
            let (mut record, mut program) = make_ctx();
            if matches!(version, 6 | 9) {
                record.type_line = "Artifact — Equipment".into();
                program.faces[0].type_line = record.type_line.clone();
            }
            let mut spec = json!({"schema_version":version});
            if let Some(maximum) = max {
                spec["mana_value_limit"] = json!({"schema_version":1,"maximum":maximum});
            }
            let exact = json!({"op":"choose_objects","player":"$controller","bounded_hand_cast":spec});
            let ability = &mut program.abilities[0];
            ability.event = event.into();
            ability.active_zone = zone.into();
            if zone == "battlefield" {
                ability.destination = None;
            }
            if matches!(version, 6 | 9) {
                ability.event_condition = Some(json!({"all":[
                    {"field":"source_attachment_target_ref","op":"eq","value":"$context.source"},
                    {"field":"target_kind","op":"eq","value":"player"},
                    {"field":"combat","op":"truthy","value":true},
                    {"field":"source_types","op":"contains_any","value":["creature"]},
                ]}));
            }
            ability.capability_dependencies = extra_caps.into_iter()
                .chain(["casting.resolution.fixed_bounded_hand"]).map(str::to_owned).collect();
            ability.effects = vec![exact.clone()];
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let op = lower_bounded_hand_cast(&ctx, exact.as_object().unwrap(), &crate::noop_hooks()).unwrap();
            assert!(op.validate().is_ok());
            assert!(matches!(op, Operation::BoundedHandCast { origin, types_any, .. }
                if (origin == BoundedHandCastOrigin::ControllerCommandCommander) == (version == 10)
                    && types_any.len() == if version == 9 { 2 } else { 0 }));
            let mut wrong = exact;
            wrong["bounded_hand_cast"]["source"] = json!("$opponent");
            assert!(lower_bounded_hand_cast(&ctx, wrong.as_object().unwrap(), &crate::noop_hooks()).is_err());
            if matches!(version, 6 | 9) {
                let mut wrong_program = program.clone();
                wrong_program.abilities[0].event_condition.as_mut().unwrap()["all"][2]["value"] =
                    json!(false);
                let wrong_ctx = LoweringContext::new(&record, &wrong_program, 6)
                    .for_ability(&wrong_program.abilities[0]).unwrap().for_instruction(0);
                assert!(lower_bounded_hand_cast(&wrong_ctx, &program.abilities[0].effects[0]
                    .as_object().unwrap(), &crate::noop_hooks()).is_err());
            }
        }
    }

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
    fn bounded_hand_cast_validates_committed_bounds_and_holds_unsealed_shapes() {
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
        op.validate().expect("the exact fixed hand-cast operation is supported");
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

        let announced = parse_bounded_hand_cast_shape(&ctx, as_map(&v5), &[], &mut derivatives).unwrap();
        announced.validate().expect("the exact announced-X operand is supported");
        let mut wrong_ceiling = v5.clone();
        wrong_ceiling["bounded_hand_cast"]["mana_value_limit"]["maximum"] = json!("$context.amount");
        assert!(parse_bounded_hand_cast_shape(&ctx, as_map(&wrong_ceiling), &[], &mut derivatives).is_err());

        // v6 (Buster Sword) and v9 (Glamdring)
        let v6 = json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 6,
                "mana_value_limit": { "schema_version": 1, "maximum": "$context.amount" }
            }
        });
        let equipped_damage = parse_bounded_hand_cast_shape(&ctx, as_map(&v6), &[], &mut derivatives).unwrap();
        assert!(matches!(equipped_damage, Operation::BoundedHandCast {
            limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)),
            ..
        }));
        equipped_damage.validate().expect("the exact committed damage operand is supported");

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
        let board_quantity = parse_bounded_hand_cast_shape(&ctx, as_map(&v3), &[], &mut derivatives).unwrap();
        assert!(board_quantity.validate().is_err());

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
