//! Life/loyalty/counter costs, usage limits, activation conditions, and local mana adjustments.

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_str, exact_u16, exact_u32, has_exact_keys, is_version_one};
use crate::lowering::costs::checked_mana_vector;
use crate::lowering::input::{AbilityIR, parse_type_line};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::{lower_counter_kind, lower_public_condition, lower_public_query};
use _np_rules_native::game::artifacts::activation_requirements::{ActivationManaAdjustment, ActivationManaScaling, ActivationRequirements, ActivationUseLimit, ManaAdjustmentDirection, SourceCounterCost};
use _np_rules_native::game::artifacts::quantity::{ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
use _np_rules_native::game::artifacts::{CardType, ControllerRelation, CounterKind, ManaCost, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::catalog::{EXHAUST_ONCE_CAPABILITY, ONCE_PER_OBJECT_CAPABILITY, ONCE_PER_TURN_CAPABILITY, SOURCE_COUNTER_ANY_KIND_CAPABILITY, SOURCE_COUNTER_CAPABILITY, TWICE_PER_TURN_CAPABILITY, mana_is_nonzero};

pub(super) fn checked_life_payment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<u32> {
    let raw_life = match raw.get("life_payment") {
        None => return Ok(0),
        Some(value) => exact_u32(value, "activation life_payment")?,
    };
    if raw_life == 0 {
        return Ok(0);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "activation life_payment requires schema-v6",
        ));
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("life_payment"))
        != Some(&json!(raw_life))
    {
        return Err(LoweringError::native(
            "activation life_payment differs from its bound cost_schema",
        ));
    }
    Ok(raw_life)
}

pub(super) fn loyalty_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    mana: ManaCost,
) -> LoweringResult<Option<i32>> {
    let Some(raw_delta) = raw.get("loyalty_delta").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let delta = exact_i32(raw_delta, "loyalty_delta")?;
    let is_planeswalker_face = ctx.face.is_some_and(|face| {
        let (_, types, _) = parse_type_line(&face.type_line);
        types.iter().any(|t| t == "planeswalker")
    });
    // `oracle-ir-v1301` emits `sorcery_speed: false` on printed planeswalker loyalty
    // abilities; CR 606.3 always forces sorcery timing, which `lower_activation` emits
    // unconditionally and `artifacts/validation.rs` + `actions/activation.rs` enforce.
    let sorcery_flag_ok = raw.get("sorcery_speed") == Some(&json!(true))
        || (raw.get("sorcery_speed") == Some(&json!(false)) && is_planeswalker_face);
    if ctx.schema_version < 6
        || ability.active_zone != "battlefield"
        || raw.get("zones") != Some(&json!(["battlefield"]))
        || !sorcery_flag_ok
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || mana_is_nonzero(mana)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|schema| schema.get("loyalty_delta"))
            != Some(&json!(delta))
        || (ability.effects.is_empty() && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
    {
        return Err(LoweringError::native(
            "loyalty activation requires schema-v6 sorcery-speed loyalty-only cost",
        ));
    }
    Ok(Some(delta))
}

pub(super) fn source_counter_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    receipt: &Value,
) -> LoweringResult<Option<SourceCounterCost>> {
    if receipt.is_null() {
        return Ok(None);
    }
    let map = receipt.as_object().ok_or_else(|| {
        LoweringError::native("source counter price lacks its exact verified removal declaration")
    })?;
    if map.len() != 3
        || !map.contains_key("amount")
        || !map.contains_key("counter_name")
        || ability
            .cost_schema
            .as_ref()
            .and_then(|schema| schema.get("source_counter_removal_cost"))
            != Some(receipt)
    {
        return Err(LoweringError::native(
            "source counter price lacks its exact verified removal declaration",
        ));
    }
    let schema_version = map.get("schema_version").unwrap_or(&Value::Null);
    let amount = exact_u32(&map["amount"], "source counter removal amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "source counter removal amount must be positive",
        ));
    }
    if is_version_one(schema_version) {
        if !ability.has_capability(SOURCE_COUNTER_CAPABILITY) {
            return Err(LoweringError::native(
                "source counter price lacks its exact verified removal declaration",
            ));
        }
        let counter_name = exact_str(&map["counter_name"], "source counter_name")?;
        if ctx.schema_version < 6 && (counter_name != "page" || amount != 1) {
            return Err(LoweringError::native(
                "source counter price outside page/1 requires schema-v6",
            ));
        }
        let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
        return Ok(Some(SourceCounterCost {
            counter,
            amount,
            any_kind: false,
        }));
    }
    if schema_version.as_u64() == Some(2) && map["counter_name"].is_null() {
        if ctx.schema_version < 6 || !ability.has_capability(SOURCE_COUNTER_ANY_KIND_CAPABILITY) {
            return Err(LoweringError::native(
                "any-kind source counter price requires schema-v6 capability proof",
            ));
        }
        return Ok(Some(SourceCounterCost {
            counter: CounterKind::Charge,
            amount,
            any_kind: true,
        }));
    }
    Err(LoweringError::native(
        "source counter price lacks its exact verified removal declaration",
    ))
}

pub(super) fn push_activation_limit(
    requirements: &mut ActivationRequirements,
    limit: ActivationUseLimit,
) -> LoweringResult<()> {
    if requirements.limit.is_none() {
        requirements.limit = Some(limit);
    } else if requirements.limit != Some(limit) && !requirements.extra_limits.contains(&limit) {
        requirements.extra_limits.push(limit);
    }
    requirements
        .validate_limits()
        .map_err(|err| LoweringError::native(err.detail))
}

pub(super) fn activation_limit_value(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_limit: &Value,
) -> LoweringResult<Option<ActivationUseLimit>> {
    if raw_limit.is_null() {
        return Ok(None);
    }
    let limit = exact_str(raw_limit, "activation_limit")?;
    match limit {
        "once_per_turn" => {
            if ctx.schema_version < 6 || !ability.has_capability(ONCE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerTurn))
        }
        "twice_per_turn" => {
            if ctx.schema_version < 6 || !ability.has_capability(TWICE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"twice_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::TwicePerTurn))
        }
        "your_turn_only" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"your_turn_only\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::YourTurnOnly))
        }
        "combat_only" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"combat_only\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::CombatOnly))
        }
        "sorcery_timing" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"sorcery_timing\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::SorceryTiming))
        }
        "exhaust_once" => {
            if ctx.schema_version < 6 || !ability.has_capability(EXHAUST_ONCE_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"exhaust_once\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::ExhaustOnce))
        }
        "once_per_object" => {
            if ctx.schema_version < 6 || !ability.has_capability(ONCE_PER_OBJECT_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_object\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerObject))
        }
        "power_up_once" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "activation use limit \"power_up_once\" requires schema-v6",
                ));
            }
            Ok(Some(ActivationUseLimit::PowerUpOnce))
        }
        other => Err(LoweringError::native(format!(
            "unsupported activation_limit {other:?}"
        ))),
    }
}

/// Capability required to lower a card-printed Boast activation descriptor.
const BOAST_FIXED_RESTRICTIONS_CAPABILITY: &str = "activation.boast.fixed_restrictions";

/// Validate a pinned `boast: true` catalog descriptor against the closed
/// CR 702.142a contract: schema-v6+, both boast and once-per-turn capabilities,
/// matching `cost_schema.boast`, `activation_limit == "once_per_turn"`,
/// non-mana/non-sorcery timing, and `PublicCondition::SourceAttackedThisTurn`.
pub(super) fn checked_boast_descriptor(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    requirements: &mut ActivationRequirements,
) -> LoweringResult<bool> {
    let Some(raw_boast) = raw.get("boast").filter(|v| !v.is_null()) else {
        return Ok(false);
    };
    let is_boast = exact_bool(raw_boast, "boast")?;
    if !is_boast {
        return Ok(false);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "activation boast requires schema-v6",
        ));
    }
    if !ability.has_capability(BOAST_FIXED_RESTRICTIONS_CAPABILITY)
        || !ability.has_capability(ONCE_PER_TURN_CAPABILITY)
    {
        return Err(LoweringError::native(
            "activation boast requires boast and once_per_turn capability proofs",
        ));
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("boast"))
        != Some(&json!(true))
    {
        return Err(LoweringError::native(
            "activation boast differs from its bound cost_schema",
        ));
    }
    if raw.get("activation_limit").and_then(Value::as_str) != Some("once_per_turn") {
        return Err(LoweringError::native(
            "activation boast requires activation_limit \"once_per_turn\"",
        ));
    }
    if raw.get("mana_ability") == Some(&json!(true)) {
        return Err(LoweringError::native(
            "activation boast cannot be a mana ability",
        ));
    }
    if raw.get("sorcery_speed") == Some(&json!(true)) {
        return Err(LoweringError::native(
            "activation boast cannot require sorcery speed",
        ));
    }
    if requirements.condition != Some(PublicCondition::SourceAttackedThisTurn) {
        return Err(LoweringError::native(
            "activation boast requires PublicCondition::SourceAttackedThisTurn",
        ));
    }
    push_activation_limit(requirements, ActivationUseLimit::OncePerTurn)?;
    requirements.boast = true;
    Ok(true)
}

/// Validate a pinned `power_up` catalog descriptor against the closed
/// `PowerUpSpec { schema_version: 1 }` wire contract and bind it to
/// `ActivationUseLimit::PowerUpOnce`.
pub(super) fn checked_power_up_descriptor(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    requirements: &mut ActivationRequirements,
) -> LoweringResult<Option<Value>> {
    let Some(raw_power_up) = raw.get("power_up").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "activation power_up requires schema-v6",
        ));
    }
    let obj = has_exact_keys(raw_power_up, &["schema_version"], "power_up")?;
    if !is_version_one(&obj["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported power_up schema_version; expected 1",
        ));
    }
    if ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("power_up"))
        != Some(raw_power_up)
    {
        return Err(LoweringError::native(
            "activation power_up differs from its bound cost_schema",
        ));
    }
    if raw.get("activation_limit").and_then(Value::as_str) != Some("power_up_once") {
        return Err(LoweringError::native(
            "activation power_up requires activation_limit \"power_up_once\"",
        ));
    }
    push_activation_limit(requirements, ActivationUseLimit::PowerUpOnce)?;
    Ok(Some(raw_power_up.clone()))
}

fn is_current_combat_condition(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.get("kind").and_then(Value::as_str) == Some("public_fact_at_least")
        && exact_u32(
            map.get("schema_version").unwrap_or(&Value::Null),
            "condition.schema_version",
        )
        .ok()
            == Some(4)
        && map.get("fact").and_then(Value::as_str) == Some("current_combat")
        && is_version_one(map.get("amount").unwrap_or(&Value::Null))
        && map.get("fact_parameter").is_none_or(Value::is_null)
        && map.get("counter_name").is_none_or(Value::is_null)
        && map.get("predicate").is_none_or(Value::is_null)
        && map.get("quantity").is_none_or(Value::is_null)
}

#[cfg(test)]
#[test]
fn checked_phase_windows_derive_only_the_exact_controlled_step() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::ActivationTiming;
    let record=CardRecord::default();
    let program=CardProgram::default();
    let ctx=LoweringContext::new(&record,&program,6);
    for (kind, cap, expected) in [
        ("any_upkeep","activation.condition.phase_window",ActivationTiming::AnyUpkeep),
        ("end_of_combat_step","activation.condition.end_combat_step",ActivationTiming::EndCombat),
    ] {
        let mut ability=AbilityIR { event:"activate".into(), active_zone:"battlefield".into(),
            capability_dependencies:vec![cap.into()], ..AbilityIR::default() };
        let mut raw=json!({"kind":kind,"card_type":null,"minimum":null});
        assert_eq!(controlled_step_window(&ctx,&ability,&[raw.clone()]).unwrap(),Some(expected));
        raw["minimum"]=json!(1);
        assert!(controlled_step_window(&ctx,&ability,&[raw.clone()]).is_err());
        raw["minimum"]=Value::Null;
        ability.active_zone="hand".into();
        assert!(controlled_step_window(&ctx,&ability,&[raw]).is_err());
    }
}

/// The catalog condition selects one exact step and preserves controller-only access.
pub(super) fn controlled_step_window(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    conditions: &[Value],
) -> LoweringResult<Option<_np_rules_native::game::artifacts::ActivationTiming>> {
    use _np_rules_native::game::artifacts::ActivationTiming;

    let [value] = conditions else { return Ok(None); };
    let (timing, capability) = match value.get("kind").and_then(Value::as_str) {
        Some("any_upkeep") => (ActivationTiming::AnyUpkeep, "activation.condition.phase_window"),
        Some("end_of_combat_step") => (ActivationTiming::EndCombat, "activation.condition.end_combat_step"),
        _ => return Ok(None),
    };
    if ctx.schema_version < 6 || ability.active_zone != "battlefield" || ability.event != "activate"
        || !ability.has_capability(capability)
        || value.as_object().is_none_or(|object| object.len() != 3
            || object.get("card_type") != Some(&Value::Null)
            || object.get("minimum") != Some(&Value::Null))
    {
        return Err(LoweringError::native("unsupported exact activation step condition"));
    }
    Ok(Some(timing))
}

fn lower_stock_activation_condition(
    ctx: &LoweringContext<'_>,
    cond_obj: &Map<String, Value>,
    requirements: &mut ActivationRequirements,
) -> LoweringResult<bool> {
    let has_base_keys = cond_obj.len() == 3
        && cond_obj.contains_key("kind")
        && cond_obj.contains_key("minimum")
        && cond_obj.contains_key("card_type");
    let has_query_keys = cond_obj.len() == 5
        && cond_obj.contains_key("kind")
        && cond_obj.contains_key("minimum")
        && cond_obj.contains_key("card_type")
        && cond_obj.contains_key("maximum")
        && cond_obj.contains_key("query");
    if !has_base_keys && !has_query_keys {
        return Ok(false);
    }
    let kind = exact_str(&cond_obj["kind"], "activation_conditions[].kind")?;
    let set_condition =
        |reqs: &mut ActivationRequirements, cond: PublicCondition| -> LoweringResult<()> {
            if reqs.condition.is_some() {
                return Err(LoweringError::native(
                    "activation requires at most one PublicCondition in ActivationRequirements",
                ));
            }
            cond.validate()
                .map_err(|err| LoweringError::native(err.detail))?;
            reqs.condition = Some(cond);
            Ok(())
        };
    match kind {
        "controllers_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_turn activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourTurnOnly)?;
            Ok(true)
        }
        "controllers_turn_before_attackers"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_turn_before_attackers activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourTurnBeforeAttackers)?;
            Ok(true)
        }
        "controllers_upkeep"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controllers_upkeep activation limit requires schema-v6",
                ));
            }
            push_activation_limit(requirements, ActivationUseLimit::YourUpkeepOnly)?;
            Ok(true)
        }
        "token_created_this_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            set_condition(
                requirements,
                PublicCondition::ControllerCreatedTokenThisTurn,
            )?;
            Ok(true)
        }
        "controls_three_same_named_lands"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::MaximumNameCount,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum: 3,
                },
            )?;
            Ok(true)
        }
        "controls_type" if has_base_keys => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controls_type activation condition requires schema-v6",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "controls_type.minimum")?;
            let type_name = exact_str(&cond_obj["card_type"], "controls_type.card_type")?;
            let card_type = card_type_from_name(type_name).ok_or_else(|| {
                LoweringError::native(format!(
                    "controls_type activation condition type {type_name:?} is unsupported"
                ))
            })?;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![card_type],
                ..ObjectPredicate::default()
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::Count,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
            )?;
            Ok(true)
        }
        "graveyard_distinct_permanent_types" if has_base_keys && cond_obj["card_type"].is_null() => {
            let minimum = exact_i32(&cond_obj["minimum"], "graveyard_distinct_permanent_types.minimum")?;
            if ctx.schema_version < 6
                || !(1..=6).contains(&minimum)
                || !ctx.has_capability("activation.condition.graveyard_distinct_permanent_types")
            {
                return Err(LoweringError::native("permanent-type threshold requires an exact V6 activation"));
            }
            set_condition(requirements, PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                    predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
                    reduction: QueryReduction::DistinctPermanentTypes,
                },
                minimum,
            })?;
            Ok(true)
        }
        "graveyard_distinct_types" if has_base_keys && cond_obj["card_type"].is_null() => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "graveyard_distinct_types activation condition requires schema-v6",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "graveyard_distinct_types.minimum")?;
            let quantity = QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctTypes,
            };
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
            )?;
            Ok(true)
        }
        "public_query_count" if has_query_keys && cond_obj["card_type"].is_null() => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "public_query_count activation condition requires schema-v6",
                ));
            }
            let minimum = exact_i32(&cond_obj["minimum"], "public_query_count.minimum")?;
            let maximum = if cond_obj["maximum"].is_null() {
                None
            } else {
                let max = exact_i32(&cond_obj["maximum"], "public_query_count.maximum")?;
                if minimum < 0 || max < minimum {
                    return Err(LoweringError::native(
                        "public_query_count bounds must satisfy 0 <= minimum <= maximum",
                    ));
                }
                Some(max)
            };
            let query_map = cond_obj["query"].as_object().ok_or_else(|| {
                LoweringError::native("public_query_count query must be a JSON object")
            })?;
            let zones = query_map
                .get("zones")
                .and_then(Value::as_array)
                .ok_or_else(|| LoweringError::native("public_query_count query missing zones"))?;
            if zones.len() != 1 {
                return Err(LoweringError::native(
                    "public_query_count requires exactly one zone",
                ));
            }
            let zone_name = exact_str(&zones[0], "public_query_count.query.zones[0]")?;
            let (domain, zone, controller) = match zone_name {
                "battlefield" => (
                    QueryDomain::Battlefield,
                    Zone::Battlefield,
                    ControllerRelation::ContextController,
                ),
                "graveyard" => (
                    QueryDomain::Graveyard {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Graveyard,
                    ControllerRelation::Any,
                ),
                "hand" => (
                    QueryDomain::Hand {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Hand,
                    ControllerRelation::Any,
                ),
                other => {
                    return Err(LoweringError::native(format!(
                        "public_query_count zone {other:?} is unsupported"
                    )));
                }
            };
            let predicate = lower_object_predicate_ext(
                &cond_obj["query"],
                Some(&[zone]),
                Some(controller),
                Some(false),
                ctx.schema_version,
                true,
                ctx.has_capability("activation.condition.public_query") && zone == Zone::Battlefield,
                false,
            )?;
            let quantity = QueryQuantity {
                domain,
                predicate,
                reduction: QueryReduction::Count,
            };
            let condition = match maximum {
                None => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
                Some(max) if minimum == 0 => PublicCondition::QuantityAtMost {
                    quantity,
                    maximum: max,
                },
                Some(max) => PublicCondition::All {
                    conditions: vec![
                        PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: quantity.clone(),
                            minimum,
                        },
                        PublicCondition::QuantityAtMost {
                            quantity,
                            maximum: max,
                        },
                    ],
                },
            };
            if ctx.has_capability("activation.condition.public_query")
                && ActivationRequirements::activation_flyer_query(&condition).is_some()
            {
                if requirements.condition.is_some() {
                    return Err(LoweringError::native("duplicate public activation prerequisite"));
                }
                requirements.condition = Some(condition);
                return Ok(true);
            }
            set_condition(requirements, condition)?;
            Ok(true)
        }
        "not_controllers_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "not_controllers_turn activation condition requires schema-v6",
                ));
            }
            set_condition(requirements, PublicCondition::OtherTurn)?;
            Ok(true)
        }
        "controller_has_citys_blessing"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controller_has_citys_blessing activation condition requires schema-v6",
                ));
            }
            set_condition(requirements, PublicCondition::ControllerHasCitysBlessing)?;
            Ok(true)
        }
        "opponent_lost_life_this_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "opponent_lost_life_this_turn activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                            scope: ZoneScope::Opponent,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            )?;
            Ok(true)
        }
        "controller_cast_instant_sorcery_this_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "controller_cast_instant_sorcery_this_turn activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            )?;
            Ok(true)
        }
        "source_attacked_this_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "source_attacked_this_turn activation condition requires schema-v6",
                ));
            }
            set_condition(requirements, PublicCondition::SourceAttackedThisTurn)?;
            Ok(true)
        }
        "source_no_charge_counters"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "source_no_charge_counters activation condition requires schema-v6",
                ));
            }
            set_condition(
                requirements,
                PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter {
                            counter: CounterKind::Charge,
                        },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
                },
            )?;
            Ok(true)
        }
        other => Err(LoweringError::native(format!(
            "activation condition {other:?} is not yet represented in artifacts::PublicCondition or ActivationUseLimit"
        ))),
    }
}

pub(super) fn lower_activation_conditions(
    ctx: &LoweringContext<'_>,
    cond_list: &[Value],
    requirements: &mut ActivationRequirements,
) -> LoweringResult<()> {
    for entry in cond_list {
        if let Some(cond_obj) = entry.as_object() {
            if cond_obj.len() == 1 {
                if let Some((key, val)) = cond_obj.iter().next() {
                    match key.as_str() {
                        "your_turn" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "your_turn activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::YourTurnOnly)?;
                            continue;
                        }
                        "combat_only" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "combat_only activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::CombatOnly)?;
                            continue;
                        }
                        "sorcery_timing" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "sorcery_timing activation limit requires schema-v6",
                                ));
                            }
                            push_activation_limit(requirements, ActivationUseLimit::SorceryTiming)?;
                            continue;
                        }
                        "not_your_turn" if val == &json!(true) => {
                            if ctx.schema_version < 6 {
                                return Err(LoweringError::native(
                                    "not_your_turn activation condition requires schema-v6",
                                ));
                            }
                            if requirements.condition.is_some() {
                                return Err(LoweringError::native(
                                    "activation requires at most one PublicCondition in ActivationRequirements",
                                ));
                            }
                            requirements.condition = Some(PublicCondition::OtherTurn);
                            continue;
                        }
                        _ => {}
                    }
                }
            }
            if cond_obj.len() == 3
                && cond_obj.get("kind").and_then(Value::as_str) == Some("fixed_public_state")
                && exact_u32(
                    cond_obj.get("schema_version").unwrap_or(&Value::Null),
                    "activation_conditions[].schema_version",
                )
                .ok()
                    == Some(2)
            {
                let inner = cond_obj.get("condition").unwrap_or(&Value::Null);
                if ctx.schema_version >= 6 && is_current_combat_condition(inner) {
                    push_activation_limit(requirements, ActivationUseLimit::CombatOnly)?;
                    continue;
                }
                if requirements.condition.is_some() {
                    return Err(LoweringError::native(
                        "activation requires at most one PublicCondition in ActivationRequirements",
                    ));
                }
                // This is an announcement check, never a stable continuous condition.
                if ctx.schema_version >= 6
                    && inner.get("kind").and_then(Value::as_str) == Some("source_matches_query")
                    && inner.get("predicate").and_then(|v| v.get("numeric_characteristic")).is_some()
                {
                    let obj = has_exact_keys(inner, &[
                        "kind", "schema_version", "amount", "counter_name", "predicate", "quantity"
                    ], "source power condition")?;
                    let raw = &obj["predicate"];
                    let predicate = lower_object_predicate_ext(
                        raw, Some(&[Zone::Battlefield]), None, None, ctx.schema_version, false, false, false,
                    )?;
                    use _np_rules_native::game::artifacts::object_predicate::PowerBound;
                    let Some(PowerBound::AtLeast(minimum @ (3 | 4))) = predicate.power else {
                        return Err(LoweringError::native("unsupported activation power threshold"));
                    };
                    let expected = ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        power: Some(PowerBound::AtLeast(minimum)),
                        ..ObjectPredicate::default()
                    };
                    if cond_list.len() != 1 || !requirements.is_empty()
                        || obj["schema_version"] != json!(2)
                        || !obj["amount"].is_null() || !obj["counter_name"].is_null()
                        || !obj["quantity"].is_null()
                        || raw.get("zones") != Some(&json!(["battlefield"]))
                        || predicate != expected
                        || raw["numeric_characteristic"] != json!({
                            "characteristic": "power", "comparison": "at_least", "value": minimum
                        })
                    {
                        return Err(LoweringError::native("unsupported activation power predicate"));
                    }
                    requirements.minimum_source_power = Some(minimum);
                    continue;
                }
                if ctx.schema_version >= 6
                    && ctx.has_capability("activation.condition.fixed_public_state")
                    && ctx.has_capability("quantity_expression.keyword_layer_count")
                    && inner.as_object().is_some_and(|map| map.len() == 6)
                    && inner.get("kind") == Some(&json!("query_count_at_least"))
                    && inner.get("schema_version") == Some(&json!(2))
                    && inner.get("amount") == Some(&json!(1))
                    && inner.get("predicate").is_some_and(Value::is_null)
                    && inner.get("counter_name").is_some_and(Value::is_null)
                    && let Some(raw) = inner.get("quantity")
                {
                    let condition = PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: lower_public_query(raw, ctx.schema_version)?,
                        minimum: 1,
                    };
                    if ActivationRequirements::activation_flyer_query(&condition)
                        .is_some_and(|q| q.predicate.controller == ControllerRelation::Opponent)
                    {
                        requirements.condition = Some(condition);
                        continue;
                    }
                }
                let condition = lower_public_condition(inner, ctx.schema_version)?;
                requirements.condition = Some(condition);
                continue;
            }
            if lower_stock_activation_condition(ctx, cond_obj, requirements)? {
                continue;
            }
        }
        if requirements.condition.is_some() {
            return Err(LoweringError::native(
                "activation requires at most one PublicCondition in ActivationRequirements",
            ));
        }
        let condition = lower_public_condition(entry, ctx.schema_version)?;
        requirements.condition = Some(condition);
    }
    Ok(())
}

pub(super) fn lower_local_mana_adjustment(
    ctx: &LoweringContext<'_>,
    raw_adj: &Value,
) -> LoweringResult<ActivationManaAdjustment> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "ability_local_mana_reduction requires schema version 6+",
        ));
    }
    let map = raw_adj.as_object().ok_or_else(|| {
        LoweringError::native("ability_local_mana_reduction must be a JSON object")
    })?;
    let schema_version = exact_u32(
        map.get("schema_version").unwrap_or(&Value::Null),
        "ability_local_mana_reduction.schema_version",
    )?;
    let adjustment = match schema_version {
        4 => {
            let carrier=has_exact_keys(raw_adj,&["generic","minimum","opponent_controlled_query","schema_version"],
                "opponent nonbasic land activation reduction")?;
            let query=json!({
                "colorless":null,"colors_all":[],"colors_any":[],"commander":null,"controller":null,
                "exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],
                "excluded_supertypes":["basic"],"excluded_types":[],"include_phased_out":false,
                "keywords_all":[],"keywords_none":[],"known_to_actor":null,"minimum_color_count":null,
                "numeric_characteristic":null,"owner":null,"state_predicate":null,"subtypes_all":[],
                "subtypes_any":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["land"],
                "types_any":[],"zones":["battlefield"],
            });
            if carrier["opponent_controlled_query"]!=query
                || !ctx.has_capability("activation.mana_cost.ability_local_public_value")
                || !ctx.has_capability("activation.mana_cost.opponent_controlled_count")
            {
                return Err(LoweringError::native("opponent nonbasic land reduction lacks its exact per-opponent query"));
            }
            ActivationManaAdjustment {
                direction:ManaAdjustmentDirection::Reduce,
                mana:ManaCost {
                    generic:exact_u16(&carrier["generic"],"opponent nonbasic land generic reduction")?,
                    colored:[0;6],
                },
                scaling:ActivationManaScaling::AnyOpponentNonbasicLandThreshold {
                    minimum:exact_u16(&carrier["minimum"],"opponent nonbasic land minimum")?,
                },
            }
        }
        3 => {
            let obj = has_exact_keys(
                raw_adj, &["generic", "maximum_power", "schema_version", "target_metric"],
                "targeted activation mana reduction",
            )?;
            if exact_u16(&obj["generic"], "targeted activation mana reduction.generic")? != 1 {
                return Err(LoweringError::native("target power reduction requires its printed unit discount"));
            }
            let scaling = match exact_str(&obj["target_metric"], "targeted activation mana reduction.target_metric")? {
                "power" if obj["maximum_power"].is_null() => ActivationManaScaling::TargetCreaturePower,
                "power_at_most" => ActivationManaScaling::TargetCreaturePowerAtMost {
                    maximum: exact_i32(&obj["maximum_power"], "targeted activation mana reduction.maximum_power")?,
                },
                _ => return Err(LoweringError::native("unsupported target power reduction parameter")),
            };
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost { generic: 1, colored: [0; 6] },
                scaling,
            }
        }
        2 if map.contains_key("direction") => {
            let obj = has_exact_keys(
                raw_adj,
                &["condition", "direction", "mana", "quantity", "schema_version"],
                "ability_local_mana_reduction",
            )?;
            let direction = match exact_str(&obj["direction"], "ability_local_mana_reduction.direction")? {
                "reduce" => ManaAdjustmentDirection::Reduce,
                "increase" => ManaAdjustmentDirection::Increase,
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported ability_local_mana_reduction direction `{other}`"
                    )));
                }
            };
            let mana = checked_mana_vector(&obj["mana"], false, "ability_local_mana_reduction")?;
            let scaling = match (!obj["condition"].is_null(), !obj["quantity"].is_null()) {
                (true, false) => ActivationManaScaling::PublicCondition {
                    condition: lower_public_condition(&obj["condition"], ctx.schema_version)?,
                },
                (false, true) => {
                    let quantity = lower_public_query(&obj["quantity"], ctx.schema_version)?;
                    if quantity
                        .predicate
                        .state_predicate
                        .as_ref()
                        .is_some_and(|sp| sp.modified.is_some() || sp.monstrous.is_some())
                    {
                        return Err(LoweringError::native(
                            "ability_local_mana_reduction quantity uses unprojected state_predicate",
                        ));
                    }
                    ActivationManaScaling::QueryQuantity { quantity }
                }
                _ => {
                    return Err(LoweringError::native(
                        "ability_local_mana_reduction v2 requires exactly one of condition or quantity",
                    ));
                }
            };
            ActivationManaAdjustment {
                direction,
                mana,
                scaling,
            }
        }
        2 if map.contains_key("reduction") => {
            let obj = has_exact_keys(
                raw_adj,
                &[
                    "counter_name",
                    "exclude_attached_object",
                    "exclude_source",
                    "mana_colors",
                    "multiplier",
                    "offset",
                    "query",
                    "reduction",
                    "schema_version",
                    "scope",
                ],
                "ability_local_mana_reduction",
            )?;
            if !obj["counter_name"].is_null()
                || exact_bool(
                    &obj["exclude_attached_object"],
                    "ability_local_mana_reduction.exclude_attached_object",
                )?
                || exact_bool(
                    &obj["exclude_source"],
                    "ability_local_mana_reduction.exclude_source",
                )?
                || obj["mana_colors"].as_array().is_none_or(|a| !a.is_empty())
                || exact_i32(&obj["multiplier"], "ability_local_mana_reduction.multiplier")? != 1
                || exact_i32(&obj["offset"], "ability_local_mana_reduction.offset")? != 0
                || exact_str(&obj["scope"], "ability_local_mana_reduction.scope")?
                    != "controller_zone"
            {
                return Err(LoweringError::native(
                    "unsupported ability_local_mana_reduction v2 reduction parameters",
                ));
            }
            let expected_land_predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            };
            let scaling = match exact_str(&obj["reduction"], "ability_local_mana_reduction.reduction")? {
                "distinct_basic_land_types" => {
                    let quantity = lower_public_query(raw_adj, ctx.schema_version)?;
                    if quantity.domain
                        != (QueryDomain::BasicLandTypes {
                            scope: ZoneScope::Controller,
                        })
                        || quantity.predicate != expected_land_predicate
                        || quantity.reduction != QueryReduction::Count
                    {
                        return Err(LoweringError::native(
                            "ability_local_mana_reduction distinct_basic_land_types requires unfiltered controlled lands",
                        ));
                    }
                    ActivationManaScaling::DistinctBasicLandTypes
                }
                "distinct_public_names" => {
                    let predicate = lower_object_predicate_ext(
                        &obj["query"],
                        Some(&[Zone::Battlefield]),
                        None,
                        Some(false),
                        ctx.schema_version,
                        false,
                        false,
                        false,
                    )?;
                    if predicate != expected_land_predicate {
                        return Err(LoweringError::native(
                            "ability_local_mana_reduction distinct_public_names requires unfiltered controlled lands",
                        ));
                    }
                    ActivationManaScaling::DistinctPublicNames
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported ability_local_mana_reduction reduction `{other}`"
                    )));
                }
            };
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                scaling,
            }
        }
        1 if map.contains_key("characteristic") => {
            let obj = has_exact_keys(
                raw_adj,
                &["characteristic", "controller_relation", "query", "reduction", "schema_version"],
                "ability_local_mana_reduction",
            )?;
            let mut predicate = lower_object_predicate_ext(
                &obj["query"],
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::ContextController),
                None,
                ctx.schema_version,
                false,
                false,
                false,
            )?;
            // Only the unfiltered singleton subtype query has a defined power
            // collection here. In particular, never price from all creatures.
            if obj["characteristic"] != "power"
                || obj["reduction"] != "maximum"
                || obj["controller_relation"] != "source_controller"
                || predicate.subtypes_all.len() != 1
                || predicate != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_all: predicate.subtypes_all.clone(),
                    ..ObjectPredicate::default()
                })
            {
                return Err(LoweringError::native("unsupported activation power reduction"));
            }
            // A noncreature Kindred permanent with the subtype has no power.
            predicate.types_all.push(CardType::Creature);
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost { generic: 1, colored: [0; 6] },
                scaling: ActivationManaScaling::QueryQuantity {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate,
                        reduction: QueryReduction::Maximum(EffectiveStat::Power),
                    },
                },
            }
        }
        1 if map.contains_key("condition") => {
            let obj = has_exact_keys(
                raw_adj,
                &["condition", "generic", "schema_version"],
                "ability_local_mana_reduction",
            )?;
            let generic = exact_u16(&obj["generic"], "ability_local_mana_reduction.generic")?;
            if generic == 0 {
                return Err(LoweringError::native(
                    "ability_local_mana_reduction.generic must be positive",
                ));
            }
            let raw_condition = &obj["condition"];
            let condition = if raw_condition.get("fact").and_then(Value::as_str)
                == Some("controller_graveyard_distinct_mana_values")
            {
                let fact = has_exact_keys(
                    raw_condition,
                    &["amount", "counter_name", "fact", "fact_parameter", "kind", "predicate", "quantity", "schema_version"],
                    "activation graveyard fact",
                )?;
                let minimum = exact_i32(&fact["amount"], "activation graveyard threshold")?;
                if minimum <= 0
                    || fact["kind"] != "public_fact_at_least"
                    || exact_u32(&fact["schema_version"], "activation fact version")? != 4
                    || ["counter_name", "fact_parameter", "predicate", "quantity"]
                        .iter().any(|key| !fact[*key].is_null())
                {
                    return Err(LoweringError::native("unsupported activation graveyard fact"));
                }
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::DistinctManaValues,
                    },
                    minimum,
                }
            } else {
                lower_public_condition(raw_condition, ctx.schema_version)?
            };
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost {
                    generic,
                    colored: [0; 6],
                },
                scaling: ActivationManaScaling::PublicCondition { condition },
            }
        }
        5 if raw_adj == &json!({"schema_version":5, "per_player_counter":"rad"}) => {
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost { generic: 1, colored: [0; 6] },
                scaling: ActivationManaScaling::ControllerRadCounters,
            }
        }
        1 if map.contains_key("scope") => {
            let obj = has_exact_keys(
                raw_adj,
                &[
                    "counter_name",
                    "exclude_attached_object",
                    "exclude_source",
                    "query",
                    "schema_version",
                    "scope",
                ],
                "ability_local_mana_reduction",
            )?;
            if exact_bool(
                &obj["exclude_attached_object"],
                "ability_local_mana_reduction.exclude_attached_object",
            )? {
                return Err(LoweringError::native(
                    "ability_local_mana_reduction exclude_attached_object is not supported",
                ));
            }
            let scaling = match exact_str(&obj["scope"], "ability_local_mana_reduction.scope")? {
                "source_counter" => {
                    if exact_bool(
                        &obj["exclude_source"],
                        "ability_local_mana_reduction.exclude_source",
                    )? || !obj["query"].is_null()
                    {
                        return Err(LoweringError::native(
                            "ability_local_mana_reduction source_counter must not carry a query or exclude_source",
                        ));
                    }
                    let name = exact_str(
                        &obj["counter_name"],
                        "ability_local_mana_reduction.counter_name",
                    )?;
                    let counter = lower_counter_kind(name, ctx.schema_version)?;
                    ActivationManaScaling::SourceCounter { counter }
                }
                "controller_zone" => {
                    if !obj["counter_name"].is_null() || obj["query"].is_null() {
                        return Err(LoweringError::native(
                            "ability_local_mana_reduction controller_zone requires a query without counter_name",
                        ));
                    }
                    let quantity = lower_public_query(raw_adj, ctx.schema_version)?;
                    let modified = ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        state_predicate: Some(_np_rules_native::game::artifacts::ObjectStatePredicate {
                            modified: Some(true),
                            ..Default::default()
                        }),
                        ..ObjectPredicate::default()
                    };
                    if quantity.domain == QueryDomain::Battlefield
                        && quantity.reduction == QueryReduction::Count
                        && quantity.predicate == modified
                    {
                        ActivationManaScaling::ControllerModifiedCreatures
                    } else {
                        if quantity.predicate.state_predicate.as_ref()
                            .is_some_and(|sp| sp.modified.is_some() || sp.monstrous.is_some())
                        {
                            return Err(LoweringError::native(
                                "ability_local_mana_reduction quantity uses unprojected state_predicate",
                            ));
                        }
                        ActivationManaScaling::QueryQuantity { quantity }
                    }
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported ability_local_mana_reduction scope `{other}`"
                    )));
                }
            };
            ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                scaling,
            }
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported ability_local_mana_reduction shape",
            ));
        }
    };
    adjustment
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(adjustment)
}

pub(super) fn lower_legendary_creature_reduction(
    ctx: &LoweringContext<'_>,
    per_legendary: u64,
) -> LoweringResult<ActivationManaAdjustment> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "generic_reduction_per_legendary_creature requires schema version 6+",
        ));
    }
    let generic = u16::try_from(per_legendary).map_err(|_| {
        LoweringError::native("generic_reduction_per_legendary_creature exceeds u16")
    })?;
    let adjustment = ActivationManaAdjustment {
        direction: ManaAdjustmentDirection::Reduce,
        mana: ManaCost {
            generic,
            colored: [0; 6],
        },
        scaling: ActivationManaScaling::QueryQuantity {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    supertypes_all: vec!["legendary".to_string()],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        },
    };
    adjustment
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(adjustment)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    fn test_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        LoweringContext::new(record, program, schema_version)
    }

    #[test]
    fn local_reduction_maximum_power_preserves_controller_and_subtype() {
        let record: CardRecord = serde_json::from_value(json!({})).unwrap();
        let program: CardProgram = serde_json::from_value(json!({"faces": []})).unwrap();
        let ctx = test_ctx(&record, &program, 6);
        let raw = json!({
            "characteristic":"power", "controller_relation":"source_controller",
            "reduction":"maximum", "schema_version":1,
            "query":{
                "colors_all":[], "colors_any":[], "controller":null, "exclude_ref":null,
                "excluded_types":[], "include_phased_out":false, "keywords_all":[],
                "known_to_actor":null, "owner":null, "subtypes_all":["wurm"],
                "supertypes_all":[], "tapped":null, "token":null, "types_all":[],
                "types_any":[], "zones":["battlefield"]
            }
        });
        let adj = lower_local_mana_adjustment(&ctx, &raw).unwrap();
        assert_eq!(adj.direction, ManaAdjustmentDirection::Reduce);
        assert_eq!(adj.mana, ManaCost { generic: 1, colored: [0; 6] });
        assert_eq!(adj.scaling, ActivationManaScaling::QueryQuantity {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Maximum(EffectiveStat::Power),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    subtypes_all: vec!["wurm".into()],
                    ..ObjectPredicate::default()
                },
            },
        });
        for (key, value) in [("controller_relation", "opponent"), ("reduction", "sum"),
                             ("characteristic", "toughness"), ("extra", "invalid")] {
            let mut bad = raw.clone();
            bad[key] = json!(value);
            assert!(lower_local_mana_adjustment(&ctx, &bad).is_err());
        }
        for (key, value) in [("subtypes_all", json!([])), ("zones", json!(["graveyard"])),
                             ("tapped", json!(true))] {
            let mut bad = raw.clone();
            bad["query"][key] = value;
            assert!(lower_local_mana_adjustment(&ctx, &bad).is_err());
        }
        assert!(lower_local_mana_adjustment(&test_ctx(&record, &program, 5), &raw).is_err());
    }

    #[test]
    fn local_reduction_counts_distinct_controller_graveyard_mana_values() {
        let record: CardRecord = serde_json::from_value(json!({})).unwrap();
        let program: CardProgram = serde_json::from_value(json!({"faces": []})).unwrap();
        let ctx = test_ctx(&record, &program, 6);
        let raw = json!({"generic":3, "schema_version":1, "condition":{
            "amount":5, "counter_name":null, "fact":"controller_graveyard_distinct_mana_values",
            "fact_parameter":null, "kind":"public_fact_at_least", "predicate":null,
            "quantity":null, "schema_version":4
        }});
        let adj = lower_local_mana_adjustment(&ctx, &raw).unwrap();
        assert_eq!(adj.direction, ManaAdjustmentDirection::Reduce);
        assert_eq!(adj.mana, ManaCost { generic: 3, colored: [0; 6] });
        assert_eq!(adj.scaling, ActivationManaScaling::PublicCondition {
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                minimum: 5,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctManaValues,
                },
            },
        });
        for (key, value) in [
            ("amount", json!(0)), ("amount", json!(true)), ("kind", json!("public_fact_at_most")),
            ("predicate", json!({})), ("schema_version", json!(3)), ("quantity", json!(1)),
            ("fact_parameter", json!("power")), ("counter_name", json!("rad")), ("extra", Value::Null),
        ] {
            let mut bad = raw.clone();
            bad["condition"][key] = value;
            assert!(lower_local_mana_adjustment(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn local_reduction_checks_rad_and_modified_creature_shape() {
        let record: CardRecord = serde_json::from_value(json!({})).unwrap();
        let program: CardProgram = serde_json::from_value(json!({"faces": []})).unwrap();
        let ctx = test_ctx(&record, &program, 6);
        let rad = json!({"schema_version":5,"per_player_counter":"rad"});
        assert_eq!(lower_local_mana_adjustment(&ctx, &rad).unwrap().scaling,
            ActivationManaScaling::ControllerRadCounters);
        for bad in [
            json!({"schema_version":5,"per_player_counter":"energy"}),
            json!({"schema_version":5,"per_player_counter":"rad","extra":true}),
            json!({"schema_version":4,"per_player_counter":"rad"}),
        ] {
            assert!(lower_local_mana_adjustment(&ctx, &bad).is_err());
        }
        let mut raw = json!({
            "counter_name":null, "exclude_source":false, "exclude_attached_object":false,
            "schema_version":1, "scope":"controller_zone", "query":{
                "zones":["battlefield"],"types_all":["creature"],
                "state_predicate":{"modified":true, "entered_this_turn":false}
            }
        });
        assert_eq!(lower_local_mana_adjustment(&ctx, &raw).unwrap().scaling,
            ActivationManaScaling::ControllerModifiedCreatures);
        raw["exclude_source"] = json!(true);
        assert!(lower_local_mana_adjustment(&ctx, &raw).is_err());
        raw["exclude_source"] = json!(false);
        raw["query"]["state_predicate"]["modified"] = json!(false);
        assert!(lower_local_mana_adjustment(&ctx, &raw).is_err());
    }

    #[test]
    fn activation_power_threshold_is_not_a_stable_public_condition() {
        let rec = CardRecord::default();
        let prog = CardProgram::default();
        let mut raw = json!({
            "kind": "fixed_public_state", "schema_version": 2,
            "condition": {
                "kind": "source_matches_query", "schema_version": 2,
                "amount": null, "counter_name": null, "quantity": null,
                "predicate": {"zones":["battlefield"], "types_all":["creature"],
                    "numeric_characteristic":{"characteristic":"power","comparison":"at_least","value":4}}
            }
        });
        let lower = |raw: &Value, version| {
            let mut req = ActivationRequirements::default();
            lower_activation_conditions(&test_ctx(&rec, &prog, version), std::slice::from_ref(raw), &mut req)?;
            Ok::<_, LoweringError>(req)
        };
        assert!(lower(&raw, 5).is_err());
        assert!(lower_public_condition(&raw["condition"], 6).is_err());
        for minimum in [3, 4] {
            raw["condition"]["predicate"]["numeric_characteristic"]["value"] = json!(minimum);
            let req = lower(&raw, 6).unwrap();
            assert_eq!(req.minimum_source_power, Some(minimum));
            assert!(req.requires_v6() && req.condition.is_none());
            let wire = serde_json::to_vec(&req).unwrap();
            assert_eq!(serde_json::from_slice::<ActivationRequirements>(&wire).unwrap(), req);
        }
        raw["condition"]["predicate"]["tapped"] = json!(true);
        assert!(lower(&raw, 6).is_err());
        raw["condition"]["predicate"]["tapped"] = Value::Null;
        raw["condition"]["predicate"]["numeric_characteristic"]["comparison"] = json!("at_most");
        assert!(lower(&raw, 6).is_err());
    }

    #[test]
    fn graveyard_permanent_type_threshold_requires_its_own_capability_and_positive_bound() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            capability_dependencies: vec!["activation.condition.graveyard_distinct_permanent_types".into()],
            ..Default::default()
        };
        let node = json!({"card_type": null, "kind": "graveyard_distinct_permanent_types", "minimum": 4});
        let lower = |ability: &AbilityIR, node: &Value| {
            let mut ctx = test_ctx(&record, &program, 6);
            ctx.current_ability = Some(ability);
            let mut requirements = ActivationRequirements::default();
            lower_activation_conditions(&ctx, std::slice::from_ref(node), &mut requirements)?;
            Ok::<_, LoweringError>(requirements)
        };
        let requirements = lower(&ability, &node).unwrap();
        assert_eq!(requirements.condition, Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
                reduction: QueryReduction::DistinctPermanentTypes,
            },
            minimum: 4,
        }));
        let mut invalid = node.clone();
        invalid["minimum"] = json!(7);
        assert!(lower(&ability, &invalid).is_err());
        ability.capability_dependencies.clear();
        assert!(lower(&ability, &node).is_err());
    }

    #[test]
    fn controlled_flyer_checks_only_at_announcement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = AbilityIR {
            capability_dependencies: vec!["activation.condition.public_query".into()],
            ..Default::default()
        };
        let mut ctx = test_ctx(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        let mut raw = json!({"card_type": null, "kind": "public_query_count", "maximum": null, "minimum": 1, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}});
        let mut reqs = ActivationRequirements::default();
        lower_activation_conditions(&ctx, &[raw.clone()], &mut reqs).unwrap();
        reqs.validate().unwrap();
        let condition = reqs.condition.as_ref().unwrap();
        assert_eq!(ActivationRequirements::activation_flyer_query(condition).unwrap()
            .predicate.controller, ControllerRelation::ContextController);
        assert!(condition.validate_stable().is_err());
        raw["minimum"] = json!(2);
        assert!(lower_activation_conditions(&ctx, &[raw], &mut ActivationRequirements::default()).is_err());
    }

    #[test]
    fn opposing_flyer_condition_is_activation_only() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = AbilityIR {
            capability_dependencies: vec![
                "activation.condition.fixed_public_state".into(),
                "quantity_expression.keyword_layer_count".into(),
            ],
            ..AbilityIR::default()
        };
        let mut ctx = test_ctx(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        let mut raw = json!({"condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "reduction": "object_count", "schema_version": 6, "scope": "opponent_zones"}, "schema_version": 2}, "kind": "fixed_public_state", "schema_version": 2});
        let mut reqs = ActivationRequirements::default();
        lower_activation_conditions(&ctx, &[raw.clone()], &mut reqs).unwrap();
        reqs.validate().unwrap();
        assert!(reqs.requires_v6());
        assert!(reqs.condition.as_ref().unwrap().validate_stable().is_err());
        let wire = serde_json::to_value(&reqs).unwrap();
        assert_eq!(serde_json::from_value::<ActivationRequirements>(wire).unwrap(), reqs);
        raw["condition"]["quantity"]["query"]["keywords_all"] = json!(["vigilance"]);
        assert!(lower_activation_conditions(&ctx, &[raw], &mut ActivationRequirements::default()).is_err());
    }

    #[test]
    fn source_attacked_this_turn_lowers_to_public_condition() {
        let record: CardRecord = serde_json::from_value(json!({})).expect("record");
        let program: CardProgram = serde_json::from_value(json!({ "faces": [] })).expect("program");
        let ctx = test_ctx(&record, &program, 6);
        let mut reqs = ActivationRequirements::default();
        let cond = json!({
            "kind": "source_attacked_this_turn",
            "minimum": null,
            "card_type": null
        });
        lower_activation_conditions(&ctx, &[cond], &mut reqs).expect("should lower");
        assert_eq!(reqs.condition, Some(PublicCondition::SourceAttackedThisTurn));
    }

    #[test]
    fn source_attacked_this_turn_requires_schema_v6() {
        let record: CardRecord = serde_json::from_value(json!({})).expect("record");
        let program: CardProgram = serde_json::from_value(json!({ "faces": [] })).expect("program");
        let ctx = test_ctx(&record, &program, 5);
        let mut reqs = ActivationRequirements::default();
        let cond = json!({
            "kind": "source_attacked_this_turn",
            "minimum": null,
            "card_type": null
        });
        let err = lower_activation_conditions(&ctx, &[cond], &mut reqs).unwrap_err();
        assert!(err.message.contains("source_attacked_this_turn"));
        assert!(err.message.contains("schema-v6"));
    }

    #[test]
    fn source_attacked_this_turn_rejects_duplicate_or_extra_fields() {
        let record: CardRecord = serde_json::from_value(json!({})).expect("record");
        let program: CardProgram = serde_json::from_value(json!({ "faces": [] })).expect("program");
        let ctx = test_ctx(&record, &program, 6);
        let mut reqs = ActivationRequirements::default();
        reqs.condition = Some(PublicCondition::OtherTurn);
        let cond = json!({
            "kind": "source_attacked_this_turn",
            "minimum": null,
            "card_type": null
        });
        assert!(lower_activation_conditions(&ctx, &[cond], &mut reqs).is_err());

        let mut reqs2 = ActivationRequirements::default();
        let bad_cond = json!({
            "kind": "source_attacked_this_turn",
            "minimum": 1,
            "card_type": null
        });
        assert!(lower_activation_conditions(&ctx, &[bad_cond], &mut reqs2).is_err());
    }

    #[test]
    fn checked_power_up_descriptor_binds_power_up_once_and_fails_closed() {
        let record: CardRecord = serde_json::from_value(json!({})).expect("record");
        let program: CardProgram = serde_json::from_value(json!({ "faces": [] })).expect("program");
        let v6 = test_ctx(&record, &program, 6);
        let v5 = test_ctx(&record, &program, 5);
        let valid_power_up = json!({ "schema_version": 1 });
        let ability = AbilityIR {
            cost_schema: Some(json!({
                "power_up": valid_power_up,
                "activation_limit": "power_up_once"
            })),
            ..AbilityIR::default()
        };

        // Positive: closed { schema_version: 1 } with matching cost_schema and power_up_once.
        let mut raw = Map::new();
        raw.insert("power_up".into(), valid_power_up.clone());
        raw.insert("activation_limit".into(), json!("power_up_once"));
        let mut reqs = ActivationRequirements::default();
        let lowered = checked_power_up_descriptor(&v6, &ability, &raw, &mut reqs)
            .expect("valid power_up should lower");
        assert_eq!(lowered, Some(valid_power_up.clone()));
        assert_eq!(reqs.limit, Some(ActivationUseLimit::PowerUpOnce));

        // Re-pushing power_up_once (as lower_activation does after checking activation_limit) is idempotent.
        push_activation_limit(&mut reqs, ActivationUseLimit::PowerUpOnce)
            .expect("idempotent push");
        assert_eq!(reqs.limit, Some(ActivationUseLimit::PowerUpOnce));
        assert!(reqs.extra_limits.is_empty());

        // Absent or null power_up is a clean no-op.
        let mut reqs_none = ActivationRequirements::default();
        assert_eq!(
            checked_power_up_descriptor(&v6, &ability, &Map::new(), &mut reqs_none).unwrap(),
            None
        );
        assert!(reqs_none.limit.is_none());

        let mut raw_null = Map::new();
        raw_null.insert("power_up".into(), Value::Null);
        assert_eq!(
            checked_power_up_descriptor(&v6, &ability, &raw_null, &mut reqs_none).unwrap(),
            None
        );

        // Rejects schema_version < 6.
        let mut reqs_v5 = ActivationRequirements::default();
        let err_v5 = checked_power_up_descriptor(&v5, &ability, &raw, &mut reqs_v5).unwrap_err();
        assert!(err_v5.message.contains("schema-v6"));

        // Rejects malformed neighbor shapes (wrong version, extra key, non-object, bool/string version).
        for bad_value in [
            json!({ "schema_version": 2 }),
            json!({ "schema_version": 0 }),
            json!({ "schema_version": 1.0 }),
            json!({ "schema_version": "1" }),
            json!({ "schema_version": true }),
            json!({ "schema_version": 1, "stage": 1 }),
            json!({ "stage": 1 }),
            json!({}),
            json!(true),
        ] {
            let bad_ability = AbilityIR {
                cost_schema: Some(json!({
                    "power_up": bad_value,
                    "activation_limit": "power_up_once"
                })),
                ..AbilityIR::default()
            };
            let mut bad_raw = Map::new();
            bad_raw.insert("power_up".into(), bad_value.clone());
            bad_raw.insert("activation_limit".into(), json!("power_up_once"));
            let mut bad_reqs = ActivationRequirements::default();
            assert!(
                checked_power_up_descriptor(&v6, &bad_ability, &bad_raw, &mut bad_reqs).is_err(),
                "expected malformed power_up {bad_value} to fail closed"
            );
        }

        // Rejects missing or mismatched cost_schema.power_up.
        let missing_cost_schema = AbilityIR::default();
        let mut reqs_missing = ActivationRequirements::default();
        assert!(
            checked_power_up_descriptor(&v6, &missing_cost_schema, &raw, &mut reqs_missing)
                .is_err()
        );
        let mismatched_cost_schema = AbilityIR {
            cost_schema: Some(json!({
                "power_up": { "schema_version": 2 },
                "activation_limit": "power_up_once"
            })),
            ..AbilityIR::default()
        };
        let mut reqs_mismatch = ActivationRequirements::default();
        assert!(
            checked_power_up_descriptor(&v6, &mismatched_cost_schema, &raw, &mut reqs_mismatch)
                .is_err()
        );

        // Rejects missing or wrong activation_limit (must be "power_up_once").
        for bad_limit in [None, Some(json!("once_per_turn")), Some(json!("exhaust_once"))] {
            let mut bad_raw = Map::new();
            bad_raw.insert("power_up".into(), valid_power_up.clone());
            if let Some(lim) = bad_limit {
                bad_raw.insert("activation_limit".into(), lim);
            }
            let mut bad_reqs = ActivationRequirements::default();
            assert!(
                checked_power_up_descriptor(&v6, &ability, &bad_raw, &mut bad_reqs).is_err(),
                "expected power_up without power_up_once limit to fail closed"
            );
        }
    }

    #[test]
    fn checked_boast_descriptor_binds_attack_condition_and_once_per_turn_and_fails_closed() {
        let record: CardRecord = serde_json::from_value(json!({})).expect("record");
        let program: CardProgram = serde_json::from_value(json!({ "faces": [] })).expect("program");
        let v6 = test_ctx(&record, &program, 6);
        let v5 = test_ctx(&record, &program, 5);
        let valid_ability = AbilityIR {
            capability_dependencies: vec![
                BOAST_FIXED_RESTRICTIONS_CAPABILITY.into(),
                ONCE_PER_TURN_CAPABILITY.into(),
            ],
            cost_schema: Some(json!({
                "boast": true,
                "activation_limit": "once_per_turn"
            })),
            ..AbilityIR::default()
        };
        let attack_cond = json!({
            "kind": "source_attacked_this_turn",
            "minimum": null,
            "card_type": null
        });
        let mut raw = Map::new();
        raw.insert("boast".into(), json!(true));
        raw.insert("activation_limit".into(), json!("once_per_turn"));
        raw.insert("mana_ability".into(), json!(false));
        raw.insert("sorcery_speed".into(), json!(false));

        // Positive: lowers condition then validates boast descriptor and binds OncePerTurn.
        let mut reqs = ActivationRequirements::default();
        lower_activation_conditions(&v6, &[attack_cond.clone()], &mut reqs)
            .expect("source_attacked_this_turn should lower");
        assert!(
            checked_boast_descriptor(&v6, &valid_ability, &raw, &mut reqs)
                .expect("valid boast should lower")
        );
        assert_eq!(reqs.condition, Some(PublicCondition::SourceAttackedThisTurn));
        assert_eq!(reqs.limit, Some(ActivationUseLimit::OncePerTurn));
        // Re-pushing OncePerTurn (as lower_activation does) is idempotent.
        push_activation_limit(&mut reqs, ActivationUseLimit::OncePerTurn)
            .expect("idempotent push");
        assert_eq!(reqs.limit, Some(ActivationUseLimit::OncePerTurn));
        assert!(reqs.extra_limits.is_empty());

        // Absent, null, or false boast is a clean no-op.
        for absent in [None, Some(Value::Null), Some(json!(false))] {
            let mut r = Map::new();
            if let Some(val) = absent {
                r.insert("boast".into(), val);
            }
            let mut empty_reqs = ActivationRequirements::default();
            assert!(!checked_boast_descriptor(&v6, &valid_ability, &r, &mut empty_reqs).unwrap());
            assert!(empty_reqs.limit.is_none());
        }

        // Rejects schema_version < 6.
        let mut reqs_v5 = ActivationRequirements {
            condition: Some(PublicCondition::SourceAttackedThisTurn),
            ..ActivationRequirements::default()
        };
        assert!(checked_boast_descriptor(&v5, &valid_ability, &raw, &mut reqs_v5).is_err());

        // Rejects missing capability proofs.
        for caps in [
            vec![],
            vec![BOAST_FIXED_RESTRICTIONS_CAPABILITY.into()],
            vec![ONCE_PER_TURN_CAPABILITY.into()],
        ] {
            let ab = AbilityIR {
                capability_dependencies: caps,
                ..valid_ability.clone()
            };
            let mut r = ActivationRequirements {
                condition: Some(PublicCondition::SourceAttackedThisTurn),
                ..ActivationRequirements::default()
            };
            assert!(checked_boast_descriptor(&v6, &ab, &raw, &mut r).is_err());
        }

        // Rejects missing or mismatched cost_schema.boast.
        for bad_cs in [None, Some(json!({})), Some(json!({ "boast": false }))] {
            let ab = AbilityIR {
                cost_schema: bad_cs,
                ..valid_ability.clone()
            };
            let mut r = ActivationRequirements {
                condition: Some(PublicCondition::SourceAttackedThisTurn),
                ..ActivationRequirements::default()
            };
            assert!(checked_boast_descriptor(&v6, &ab, &raw, &mut r).is_err());
        }

        // Rejects missing or wrong activation_limit.
        for bad_limit in [None, Some(json!("twice_per_turn")), Some(json!("exhaust_once"))] {
            let mut bad_raw = raw.clone();
            bad_raw.remove("activation_limit");
            if let Some(lim) = bad_limit {
                bad_raw.insert("activation_limit".into(), lim);
            }
            let mut r = ActivationRequirements {
                condition: Some(PublicCondition::SourceAttackedThisTurn),
                ..ActivationRequirements::default()
            };
            assert!(checked_boast_descriptor(&v6, &valid_ability, &bad_raw, &mut r).is_err());
        }

        // Rejects mana_ability or sorcery_speed boast.
        for flag in ["mana_ability", "sorcery_speed"] {
            let mut bad_raw = raw.clone();
            bad_raw.insert(flag.into(), json!(true));
            let mut r = ActivationRequirements {
                condition: Some(PublicCondition::SourceAttackedThisTurn),
                ..ActivationRequirements::default()
            };
            assert!(checked_boast_descriptor(&v6, &valid_ability, &bad_raw, &mut r).is_err());
        }

        // Rejects missing or non-boast condition.
        for bad_cond in [None, Some(PublicCondition::OtherTurn)] {
            let mut r = ActivationRequirements {
                condition: bad_cond,
                ..ActivationRequirements::default()
            };
            assert!(checked_boast_descriptor(&v6, &valid_ability, &raw, &mut r).is_err());
        }

        // Rejects non-boolean boast field.
        let mut bad_type_raw = raw;
        bad_type_raw.insert("boast".into(), json!(1));
        let mut r = ActivationRequirements {
            condition: Some(PublicCondition::SourceAttackedThisTurn),
            ..ActivationRequirements::default()
        };
        assert!(checked_boast_descriptor(&v6, &valid_ability, &bad_type_raw, &mut r).is_err());
    }
}
