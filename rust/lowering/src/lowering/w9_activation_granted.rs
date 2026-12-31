//! Wave 9 standalone helpers for outer activation catalog blockers (`#13`, `#31`, `#39`).
//!
//! Ready to wire into `crate::lowering::activations` without duplicating policy:
//! - `#13`: [`lower_catalogless_granted_activation`] for `ability:granted:<face>:...`
//!   battlefield activations that carry typed `cost_schema` and `effects` with no
//!   `activation.catalog.pinned.v1` handler wrapper.
//! - `#31`: [`is_bound_granted_catalog_entry`] for `ability:granted:<face>:...`
//!   whose catalog carries canonical `ability_id == "abN"` and
//!   `builtin_semantic_key == ability.key`.
//! - `#39`: [`catalog_envelope_allows_complete_program`] and
//!   [`expected_catalog_envelope`] admitting optional
//!   `"requires_complete_card_program": true` on the outer catalog envelope
//!   while rejecting `false`, non-booleans, and extra outer keys.

use serde_json::{Map, Value, json};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    is_version_one,
};
use super::costs::checked_mana_vector;
use super::input::AbilityIR;
use super::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
};
use _np_rules_native::game::artifacts::activation_requirements::{
    ActivationRequirements, ActivationUseLimit, SourceCounterCost,
};

const CATALOG_HANDLER_ID: &str = "activation.catalog.pinned.v1";
const SOURCE_COUNTER_CAPABILITY: &str = "activation.source_counter_removal.fixed";
const ONCE_PER_TURN_CAPABILITY: &str = "activation.usage.once_per_turn";
const TWICE_PER_TURN_CAPABILITY: &str = "activation.usage.twice_per_turn";
const EXHAUST_ONCE_CAPABILITY: &str = "activation.exhaust.once_per_object";
const ONCE_PER_OBJECT_CAPABILITY: &str = "activation.usage.once_per_object";
const POWER_UP_ONCE_CAPABILITY: &str = "activation.usage.power_up_once";

const REQUIRES_COMPLETE_KEY: &str = "requires_complete_card_program";

const ALLOWED_CATALOG_ENVELOPE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "ability",
    REQUIRES_COMPLETE_KEY,
];

const ALLOWED_GRANTED_COST_KEYS: &[&str] = &[
    "mana",
    "tap_source",
    "sacrifice_source",
    "exile_source",
    "discard_source",
    "untap_source",
    "life_payment",
    "energy_payment",
    "loyalty_delta",
    "complex_symbols",
    "choices",
    "uncompiled_costs",
    "text",
    "source_counter_removal_cost",
    "activation_limit",
    "activation_conditions",
    "sorcery_speed",
    "mana_ability",
];

fn is_canonical_ab_suffix(suffix: &str) -> bool {
    suffix
        .strip_prefix("ab")
        .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
}

fn push_limit(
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

fn parse_granted_source_counter_cost(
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
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || !map.contains_key("amount")
        || !map.contains_key("counter_name")
        || !ability.has_capability(SOURCE_COUNTER_CAPABILITY)
    {
        return Err(LoweringError::native(
            "source counter price lacks its exact verified removal declaration",
        ));
    }
    let amount = exact_u32(&map["amount"], "source counter removal amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "source counter removal amount must be positive",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "source counter_name")?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
    Ok(Some(SourceCounterCost { counter, amount , any_kind: false }))
}

fn parse_granted_activation_limit(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_limit: &Value,
) -> LoweringResult<Option<ActivationUseLimit>> {
    if raw_limit.is_null() {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "granted activation_limit requires schema-v6",
        ));
    }
    let limit = exact_str(raw_limit, "activation_limit")?;
    match limit {
        "once_per_turn" => {
            if !ability.has_capability(ONCE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerTurn))
        }
        "twice_per_turn" => {
            if !ability.has_capability(TWICE_PER_TURN_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"twice_per_turn\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::TwicePerTurn))
        }
        "your_turn_only" => Ok(Some(ActivationUseLimit::YourTurnOnly)),
        "combat_only" => Ok(Some(ActivationUseLimit::CombatOnly)),
        "sorcery_timing" => Ok(Some(ActivationUseLimit::SorceryTiming)),
        "your_turn_before_attackers" => Ok(Some(ActivationUseLimit::YourTurnBeforeAttackers)),
        "your_upkeep_only" => Ok(Some(ActivationUseLimit::YourUpkeepOnly)),
        "exhaust_once" => {
            if !ability.has_capability(EXHAUST_ONCE_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"exhaust_once\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::ExhaustOnce))
        }
        "once_per_object" => {
            if !ability.has_capability(ONCE_PER_OBJECT_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"once_per_object\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::OncePerObject))
        }
        "power_up_once" => {
            if !ability.has_capability(POWER_UP_ONCE_CAPABILITY) {
                return Err(LoweringError::native(
                    "activation use limit \"power_up_once\" requires schema-v6 capability proof",
                ));
            }
            Ok(Some(ActivationUseLimit::PowerUpOnce))
        }
        other => Err(LoweringError::native(format!(
            "unsupported granted activation_limit {other:?}"
        ))),
    }
}

fn parse_granted_timing_conditions(
    raw_conditions: &Value,
    requirements: &mut ActivationRequirements,
) -> LoweringResult<()> {
    let list = raw_conditions.as_array().ok_or_else(|| {
        LoweringError::native("granted activation_conditions must be a JSON array")
    })?;
    for entry in list {
        let Some(obj) = entry.as_object() else {
            return Err(LoweringError::native(
                "catalogless granted activation only admits closed timing conditions",
            ));
        };
        if obj.len() != 1 {
            return Err(LoweringError::native(
                "catalogless granted activation only admits closed timing conditions",
            ));
        }
        let (key, val) = obj.iter().next().expect("checked len == 1");
        let limit = match key.as_str() {
            "your_turn" if val == &json!(true) => ActivationUseLimit::YourTurnOnly,
            "combat_only" if val == &json!(true) => ActivationUseLimit::CombatOnly,
            "sorcery_timing" if val == &json!(true) => ActivationUseLimit::SorceryTiming,
            "controllers_turn_before_attackers" if val == &json!(true) => {
                ActivationUseLimit::YourTurnBeforeAttackers
            }
            "controllers_upkeep" if val == &json!(true) => ActivationUseLimit::YourUpkeepOnly,
            _ => {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation does not admit condition {key:?}"
                )));
            }
        };
        push_limit(requirements, limit)?;
    }
    Ok(())
}

fn require_empty_array_if_present(cost_map: &Map<String, Value>, key: &str) -> LoweringResult<()> {
    match cost_map.get(key) {
        None | Some(Value::Null) => Ok(()),
        Some(Value::Array(items)) if items.is_empty() => Ok(()),
        Some(_) => Err(LoweringError::native(format!(
            "catalogless granted activation retains unported cost field {key:?}"
        ))),
    }
}

fn require_false_if_present(cost_map: &Map<String, Value>, key: &str) -> LoweringResult<()> {
    match cost_map.get(key) {
        None | Some(Value::Null) => Ok(()),
        Some(value) => {
            if exact_bool(value, key)? {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation does not admit {key:?} = true"
                )));
            }
            Ok(())
        }
    }
}

/// `#13`: Lower a schema-v6+ `ability:granted:<face>:...` battlefield stack activation
/// that carries typed `cost_schema` and `effects` with no pinned catalog wrapper.
///
/// Returns `Ok(None)` when the ability is not a catalogless granted battlefield
/// activation for the current face (so the caller falls through to existing paths).
/// Returns `Err(...)` (fail closed) when it *is* a catalogless granted battlefield
/// activation whose `cost_schema` or `effects` are missing, malformed, or carry any
/// unported field.
pub fn lower_catalogless_granted_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
        || !ability.handlers.is_empty()
    {
        return Ok(None);
    }

    let Some(face) = ctx.face else {
        return Ok(None);
    };
    let granted_prefix = format!("ability:granted:{}:", face.face_id);
    if !ctx.is_current_face(ability)
        || !ability.ability_id.starts_with(&granted_prefix)
        || ability.ability_id.len() == granted_prefix.len()
    {
        return Ok(None);
    }

    if ability.effects.is_empty() {
        return Err(LoweringError::native(
            "catalogless granted activation requires non-empty effects",
        ));
    }

    let cost_map = ability
        .cost_schema
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "catalogless granted activation requires a typed cost_schema object",
            )
        })?;

    for key in cost_map.keys() {
        if !ALLOWED_GRANTED_COST_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "catalogless granted activation cost_schema retains unported field {key:?}"
            )));
        }
    }

    let mana = checked_mana_vector(
        cost_map
            .get("mana")
            .ok_or_else(|| LoweringError::native("granted activation cost_schema missing mana"))?,
        true,
        "granted activation mana",
    )?;
    let tap_source = exact_bool(
        cost_map.get("tap_source").ok_or_else(|| {
            LoweringError::native("granted activation cost_schema missing tap_source")
        })?,
        "tap_source",
    )?;
    let sacrifice_source = exact_bool(
        cost_map.get("sacrifice_source").ok_or_else(|| {
            LoweringError::native("granted activation cost_schema missing sacrifice_source")
        })?,
        "sacrifice_source",
    )?;
    let exile_source = match cost_map.get("exile_source") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "exile_source")?,
    };
    if exile_source && sacrifice_source {
        return Err(LoweringError::native(
            "catalogless granted activation cannot set both exile_source and sacrifice_source",
        ));
    }

    require_false_if_present(cost_map, "discard_source")?;
    require_false_if_present(cost_map, "untap_source")?;
    require_false_if_present(cost_map, "mana_ability")?;
    require_empty_array_if_present(cost_map, "complex_symbols")?;
    require_empty_array_if_present(cost_map, "choices")?;
    require_empty_array_if_present(cost_map, "uncompiled_costs")?;

    let loyalty_delta = match cost_map.get("loyalty_delta") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_i32(value, "loyalty_delta")?),
    };

    if let Some(energy) = cost_map.get("energy_payment").filter(|v| !v.is_null()) {
        if exact_u32(energy, "energy_payment")? > 0 {
            return Err(LoweringError::native(
                "catalogless granted activation does not admit energy_payment",
            ));
        }
    }

    let life_payment = match cost_map.get("life_payment") {
        None | Some(Value::Null) => 0,
        Some(value) => exact_u32(value, "life_payment")?,
    };

    if loyalty_delta.is_some()
        && (tap_source
            || sacrifice_source
            || exile_source
            || life_payment > 0
            || mana.generic > 0
            || mana.colored.iter().any(|&amount| amount != 0))
    {
        return Err(LoweringError::native(
            "catalogless granted loyalty activation requires a loyalty-only cost",
        ));
    }

    if let Some(text) = cost_map.get("text").filter(|v| !v.is_null()) {
        let _ = exact_str(text, "cost_schema.text")?;
    }

    let sorcery_speed = match cost_map.get("sorcery_speed") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "sorcery_speed")?,
    };

    let mut requirements = ActivationRequirements::default();
    if let Some(raw_counter) = cost_map.get("source_counter_removal_cost") {
        requirements.source_counter = parse_granted_source_counter_cost(ctx, ability, raw_counter)?;
    }
    if let Some(raw_limit) = cost_map.get("activation_limit") {
        if let Some(limit) = parse_granted_activation_limit(ctx, ability, raw_limit)? {
            push_limit(&mut requirements, limit)?;
        }
    }
    if let Some(raw_conditions) = cost_map
        .get("activation_conditions")
        .filter(|v| !v.is_null())
    {
        parse_granted_timing_conditions(raw_conditions, &mut requirements)?;
    }

    // CR 606.3: loyalty abilities always activate at sorcery speed.
    let timing = if loyalty_delta.is_some()
        || sorcery_speed
        || requirements.limit == Some(ActivationUseLimit::SorceryTiming)
        || requirements
            .extra_limits
            .contains(&ActivationUseLimit::SorceryTiming)
    {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing,
        cost: ActivationCost {
            mana,
            tap_source,
            sacrifice_source,
            exile_source,
            life_payment,
            loyalty_delta,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    };
    activation.validate(None).map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::Activated { activation }))
}

/// `#31`: Return `true` when a catalog entry with local `ability_id == "abN"` is
/// uniquely bound to the current face's `ability:granted:<face>:...` ability via
/// `builtin_semantic_key == ability.key`.
pub fn is_bound_granted_catalog_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    suffix: &str,
    builtin_key: Option<&str>,
) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    if !ctx.is_current_face(ability) || ability.key.is_empty() || !is_canonical_ab_suffix(suffix) {
        return false;
    }
    let granted_prefix = format!("ability:granted:{}:", face.face_id);
    ability.ability_id.starts_with(&granted_prefix)
        && ability.ability_id.len() > granted_prefix.len()
        && builtin_key == Some(ability.key.as_str())
}

/// `#39`: Validate the outer `activation.catalog.pinned.v1` envelope and report whether
/// it carries optional `"requires_complete_card_program": true`.
///
/// Fails closed on non-objects, unknown outer keys, `false`, or non-boolean values of
/// `requires_complete_card_program`.
pub fn catalog_envelope_allows_complete_program(catalog: &Value) -> LoweringResult<bool> {
    let map = catalog.as_object().ok_or_else(|| {
        LoweringError::native("activation catalog envelope must be a JSON object")
    })?;
    for key in map.keys() {
        if !ALLOWED_CATALOG_ENVELOPE_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "activation catalog envelope retains unexpected outer field {key:?}"
            )));
        }
    }
    match map.get(REQUIRES_COMPLETE_KEY) {
        None => Ok(false),
        Some(Value::Bool(true)) => Ok(true),
        Some(_) => Err(LoweringError::native(
            "activation catalog requires_complete_card_program must be boolean true when present",
        )),
    }
}

/// `#39`: Build the expected outer `activation.catalog.pinned.v1` envelope, echoing
/// `"requires_complete_card_program": true` only when validated by
/// [`catalog_envelope_allows_complete_program`].
pub fn expected_catalog_envelope(
    catalog: &Value,
    expected_ability: Value,
) -> LoweringResult<Value> {
    let requires_complete = catalog_envelope_allows_complete_program(catalog)?;
    let mut envelope = Map::new();
    envelope.insert("handler_id".into(), json!(CATALOG_HANDLER_ID));
    envelope.insert("schema_version".into(), json!(1));
    envelope.insert("event".into(), json!("activate"));
    envelope.insert("ability".into(), expected_ability);
    if requires_complete {
        envelope.insert(REQUIRES_COMPLETE_KEY.into(), json!(true));
    }
    Ok(Value::Object(envelope))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

    fn test_record_and_program() -> (CardRecord, CardProgram, FaceIR) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Granted Test".to_string(),
            type_line: "Creature — Human".to_string(),
            ..FaceIR::default()
        };
        let record = CardRecord {
            oracle_id: "oracle-test-1".to_string(),
            name: "Granted Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Human".to_string(),
            faces: vec![face.clone()],
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "oracle-test-1".to_string(),
            faces: vec![face.clone()],
            ..CardProgram::default()
        };
        (record, program, face)
    }

    fn zero_mana_json() -> Value {
        json!({"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0})
    }

    fn granted_ability(cost_schema: Option<Value>, effects: Vec<Value>) -> AbilityIR {
        AbilityIR {
            key: "oracle-test-1:ability:granted:front:ab1:0".to_string(),
            ability_id: "ability:granted:front:ab1:0".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            effects,
            cost_schema,
            ..AbilityIR::default()
        }
    }

    // ---- #13: lower_catalogless_granted_activation ----

    #[test]
    fn lowers_catalogless_granted_activation_with_typed_cost() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);
        let ability = granted_ability(
            Some(json!({
                "mana": {"GENERIC": 1, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0},
                "tap_source": true,
                "sacrifice_source": false,
                "exile_source": false,
                "discard_source": false,
                "untap_source": false,
                "life_payment": 0,
                "energy_payment": 0,
                "loyalty_delta": null,
                "complex_symbols": [],
                "choices": [],
                "uncompiled_costs": [],
                "text": "{1}{U}, {T}",
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );

        let lowered = lower_catalogless_granted_activation(&ctx, &ability)
            .expect("should lower")
            .expect("should match granted path");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.access, ActivationAccess::BattlefieldController);
                assert_eq!(activation.timing, ActivationTiming::Priority);
                assert_eq!(activation.result, ActivationResult::Stack);
                assert_eq!(activation.cost.mana.generic, 1);
                assert_eq!(activation.cost.mana.colored[1], 1);
                assert!(activation.cost.tap_source);
                assert!(!activation.cost.sacrifice_source);
                assert!(!activation.cost.exile_source);
            }
            other => panic!("expected Activated, got {other:?}"),
        }
    }

    #[test]
    fn lowers_catalogless_granted_activation_with_sorcery_and_once_per_turn() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);
        let mut ability = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": true,
                "activation_limit": "once_per_turn",
                "activation_conditions": [{"sorcery_timing": true}],
            })),
            vec![json!({"op": "life", "player": "$controller", "delta": 2})],
        );
        ability
            .capability_dependencies
            .push(ONCE_PER_TURN_CAPABILITY.to_string());

        let lowered = lower_catalogless_granted_activation(&ctx, &ability)
            .expect("should lower")
            .expect("should match granted path");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.timing, ActivationTiming::Sorcery);
                assert!(activation.cost.sacrifice_source);
                assert_eq!(
                    activation.requirements.limit,
                    Some(ActivationUseLimit::OncePerTurn)
                );
                assert_eq!(
                    activation.requirements.extra_limits,
                    vec![ActivationUseLimit::SorceryTiming]
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }
    }

    #[test]
    fn returns_none_for_non_granted_or_cataloged_or_v5() {
        let (record, program, face) = test_record_and_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6).with_face(&face);
        let ctx_v5 = LoweringContext::new(&record, &program, 5).with_face(&face);

        let non_granted = AbilityIR {
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            effects: vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            cost_schema: Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
            })),
            ..AbilityIR::default()
        };
        assert!(
            lower_catalogless_granted_activation(&ctx_v6, &non_granted)
                .unwrap()
                .is_none()
        );

        let mut with_handler = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        with_handler
            .handlers
            .push(json!({"handler_id": CATALOG_HANDLER_ID}));
        assert!(
            lower_catalogless_granted_activation(&ctx_v6, &with_handler)
                .unwrap()
                .is_none()
        );

        let granted = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(
            lower_catalogless_granted_activation(&ctx_v5, &granted)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn rejects_catalogless_granted_missing_or_unported_cost_fields() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        // Missing cost_schema
        let no_cost = granted_ability(
            None,
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &no_cost).is_err());

        // Empty effects
        let no_effects = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
            })),
            vec![],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &no_effects).is_err());

        // Unknown field on cost_schema
        let extra_field = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "boast": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &extra_field).is_err());

        // discard_source = true rejected
        let discard = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "discard_source": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &discard).is_err());

        // untap_source = true rejected
        let untap = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "untap_source": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &untap).is_err());

        // uncompiled_costs non-empty rejected
        let uncompiled = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "uncompiled_costs": ["{Q}"],
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &uncompiled).is_err());

        // exile_source + sacrifice_source together rejected
        let both_remove = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": true,
                "exile_source": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &both_remove).is_err());

        // once_per_turn without capability proof rejected
        let unproved_limit = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_limit": "once_per_turn",
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &unproved_limit).is_err());

        // mana_ability = true rejected
        let mana_ab = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "mana_ability": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &mana_ab).is_err());

        // granting_attachment_payment rejected (unported on ActivationCost)
        let granting_attachment = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "granting_attachment_payment": {"kind": "sacrifice"},
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &granting_attachment).is_err());

        // announced_x_symbols rejected (unported on ActivationCost)
        let announced_x = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "announced_x_symbols": 1,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &announced_x).is_err());
    }

    #[test]
    fn lowers_once_per_object_and_power_up_once_with_capability_proof() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        for (limit_name, cap, expected) in [
            (
                "once_per_object",
                ONCE_PER_OBJECT_CAPABILITY,
                ActivationUseLimit::OncePerObject,
            ),
            (
                "power_up_once",
                POWER_UP_ONCE_CAPABILITY,
                ActivationUseLimit::PowerUpOnce,
            ),
        ] {
            let mut ability = granted_ability(
                Some(json!({
                    "mana": zero_mana_json(),
                    "tap_source": true,
                    "sacrifice_source": false,
                    "activation_limit": limit_name,
                })),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            assert!(lower_catalogless_granted_activation(&ctx, &ability).is_err());

            ability.capability_dependencies.push(cap.to_string());
            match lower_catalogless_granted_activation(&ctx, &ability)
                .expect("should lower capability-proved limit")
                .expect("should match granted path")
            {
                AbilityKind::Activated { activation } => {
                    assert_eq!(activation.requirements.limit, Some(expected));
                }
                other => panic!("expected Activated, got {other:?}"),
            }
        }
    }

    #[test]
    fn lowers_catalogless_granted_loyalty_activation_at_sorcery_speed() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        for (delta, text) in [(1, "+1"), (0, "0"), (-3, "−3"), (-12, "−12")] {
            let ability = granted_ability(
                Some(json!({
                    "mana": zero_mana_json(),
                    "tap_source": false,
                    "sacrifice_source": false,
                    "exile_source": false,
                    "life_payment": 0,
                    "loyalty_delta": delta,
                    "sorcery_speed": false,
                    "text": text,
                })),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            let lowered = lower_catalogless_granted_activation(&ctx, &ability)
                .expect("should lower loyalty granted activation")
                .expect("should match granted path");
            match lowered {
                AbilityKind::Activated { activation } => {
                    assert_eq!(activation.timing, ActivationTiming::Sorcery);
                    assert_eq!(activation.cost.loyalty_delta, Some(delta));
                    assert!(!activation.cost.tap_source);
                    assert!(!activation.cost.sacrifice_source);
                    assert!(!activation.cost.exile_source);
                    assert_eq!(activation.cost.life_payment, 0);
                }
                other => panic!("expected Activated, got {other:?}"),
            }
        }

        // Mixed loyalty + non-loyalty costs fail closed.
        for bad_cost in [
            json!({
                "mana": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                "tap_source": false,
                "sacrifice_source": false,
                "loyalty_delta": -1,
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "loyalty_delta": 1,
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": true,
                "loyalty_delta": -2,
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 1,
                "loyalty_delta": 0,
            }),
        ] {
            let bad = granted_ability(
                Some(bad_cost),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            assert!(lower_catalogless_granted_activation(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn lowers_exhaust_once_upkeep_and_before_attackers_limits() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        let mut exhaust = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_limit": "exhaust_once",
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        // Without capability proof -> rejected.
        assert!(lower_catalogless_granted_activation(&ctx, &exhaust).is_err());

        exhaust
            .capability_dependencies
            .push(EXHAUST_ONCE_CAPABILITY.to_string());
        match lower_catalogless_granted_activation(&ctx, &exhaust)
            .unwrap()
            .unwrap()
        {
            AbilityKind::Activated { activation } => {
                assert_eq!(
                    activation.requirements.limit,
                    Some(ActivationUseLimit::ExhaustOnce)
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        let before_attackers = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_conditions": [{"controllers_turn_before_attackers": true}],
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        match lower_catalogless_granted_activation(&ctx, &before_attackers)
            .unwrap()
            .unwrap()
        {
            AbilityKind::Activated { activation } => {
                assert_eq!(
                    activation.requirements.limit,
                    Some(ActivationUseLimit::YourTurnBeforeAttackers)
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        let upkeep = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": true,
                "activation_conditions": [{"controllers_upkeep": true}],
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        match lower_catalogless_granted_activation(&ctx, &upkeep)
            .unwrap()
            .unwrap()
        {
            AbilityKind::Activated { activation } => {
                assert_eq!(
                    activation.requirements.limit,
                    Some(ActivationUseLimit::YourUpkeepOnly)
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }
    }

    #[test]
    fn lowers_source_counter_removal_cost_and_rejects_adjacent_malformed_shapes() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        let mut spore = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "source_counter_removal_cost": {
                    "schema_version": 1,
                    "amount": 2,
                    "counter_name": "spore",
                },
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        // Without capability proof -> rejected.
        assert!(lower_catalogless_granted_activation(&ctx, &spore).is_err());

        spore
            .capability_dependencies
            .push(SOURCE_COUNTER_CAPABILITY.to_string());
        match lower_catalogless_granted_activation(&ctx, &spore)
            .expect("should lower source counter removal cost")
            .expect("should match granted path")
        {
            AbilityKind::Activated { activation } => {
                let sc = activation
                    .requirements
                    .source_counter
                    .expect("source_counter should be set");
                assert_eq!(
                    sc.counter,
                    _np_rules_native::game::artifacts::CounterKind::Spore
                );
                assert_eq!(sc.amount, 2);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Adjacent malformed receipts fail closed even with capability proof.
        for bad_receipt in [
            json!({"schema_version": 1, "amount": 0, "counter_name": "spore"}),
            json!({"schema_version": 2, "amount": 2, "counter_name": "spore"}),
            json!({"schema_version": 1, "amount": 2, "counter_name": "spore", "extra": true}),
            json!("spore:2"),
        ] {
            let mut bad = granted_ability(
                Some(json!({
                    "mana": zero_mana_json(),
                    "tap_source": false,
                    "sacrifice_source": false,
                    "source_counter_removal_cost": bad_receipt,
                })),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            bad.capability_dependencies
                .push(SOURCE_COUNTER_CAPABILITY.to_string());
            assert!(lower_catalogless_granted_activation(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn lowers_life_payment_and_exile_source_and_rejects_energy_or_negative_life() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        let tap_life = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "life_payment": 1,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        match lower_catalogless_granted_activation(&ctx, &tap_life)
            .expect("should lower tap + life payment")
            .expect("should match granted path")
        {
            AbilityKind::Activated { activation } => {
                assert!(activation.cost.tap_source);
                assert_eq!(activation.cost.life_payment, 1);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        let life_only = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 2,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        match lower_catalogless_granted_activation(&ctx, &life_only)
            .expect("should lower life-only payment")
            .expect("should match granted path")
        {
            AbilityKind::Activated { activation } => {
                assert!(!activation.cost.tap_source);
                assert_eq!(activation.cost.life_payment, 2);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        let exile = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "exile_source": true,
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        match lower_catalogless_granted_activation(&ctx, &exile)
            .expect("should lower exile_source")
            .expect("should match granted path")
        {
            AbilityKind::Activated { activation } => {
                assert!(activation.cost.exile_source);
                assert!(!activation.cost.sacrifice_source);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Adjacent rejects: positive energy_payment, negative life_payment.
        for bad_cost in [
            json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "energy_payment": 1,
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": -1,
            }),
        ] {
            let bad = granted_ability(
                Some(bad_cost),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            assert!(lower_catalogless_granted_activation(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn lowers_twice_per_turn_and_rejects_contradictory_or_malformed_limits() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);

        let mut twice = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 1,
                "activation_limit": "twice_per_turn",
                "activation_conditions": [{"your_turn": true}, {"combat_only": true}],
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        // Without capability proof -> rejected.
        assert!(lower_catalogless_granted_activation(&ctx, &twice).is_err());

        twice
            .capability_dependencies
            .push(TWICE_PER_TURN_CAPABILITY.to_string());
        match lower_catalogless_granted_activation(&ctx, &twice)
            .expect("should lower twice_per_turn with compatible timing conditions")
            .expect("should match granted path")
        {
            AbilityKind::Activated { activation } => {
                assert_eq!(
                    activation.requirements.limit,
                    Some(ActivationUseLimit::TwicePerTurn)
                );
                assert_eq!(
                    activation.requirements.extra_limits,
                    vec![
                        ActivationUseLimit::YourTurnOnly,
                        ActivationUseLimit::CombatOnly,
                    ]
                );
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Contradictory timing limits (combat_only + sorcery_timing) rejected.
        let bad_timing = granted_ability(
            Some(json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_conditions": [{"combat_only": true}, {"sorcery_timing": true}],
            })),
            vec![json!({"op": "draw", "player": "$controller", "count": 1})],
        );
        assert!(lower_catalogless_granted_activation(&ctx, &bad_timing).is_err());

        // Malformed condition objects and unknown activation_limit rejected.
        for bad_cost in [
            json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_conditions": [{"your_turn": 1}],
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_conditions": [{"your_turn": true, "combat_only": true}],
            }),
            json!({
                "mana": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "activation_limit": "three_per_turn",
            }),
        ] {
            let bad = granted_ability(
                Some(bad_cost),
                vec![json!({"op": "draw", "player": "$controller", "count": 1})],
            );
            assert!(lower_catalogless_granted_activation(&ctx, &bad).is_err());
        }
    }

    // ---- #31: is_bound_granted_catalog_entry ----

    #[test]
    fn binds_granted_catalog_entry_only_on_exact_ab_n_and_key() {
        let (record, program, face) = test_record_and_program();
        let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);
        let ability = granted_ability(None, vec![]);

        assert!(is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "ab1",
            Some(ability.key.as_str())
        ));
        assert!(is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "ab42",
            Some(ability.key.as_str())
        ));

        // Fail-closed rejections:
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "ab1",
            Some("other:key")
        ));
        assert!(!is_bound_granted_catalog_entry(&ctx, &ability, "ab1", None));
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "ab",
            Some(ability.key.as_str())
        ));
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "ab1x",
            Some(ability.key.as_str())
        ));
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &ability,
            "equip",
            Some(ability.key.as_str())
        ));

        let ctx_v5 = LoweringContext::new(&record, &program, 5).with_face(&face);
        assert!(!is_bound_granted_catalog_entry(
            &ctx_v5,
            &ability,
            "ab1",
            Some(ability.key.as_str())
        ));

        let mut wrong_face = ability.clone();
        wrong_face.face_id = Some("back".to_string());
        wrong_face.ability_id = "ability:granted:back:ab1:0".to_string();
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &wrong_face,
            "ab1",
            Some(wrong_face.key.as_str())
        ));

        let mut non_granted = ability;
        non_granted.ability_id = "ability:ab2".to_string();
        assert!(!is_bound_granted_catalog_entry(
            &ctx,
            &non_granted,
            "ab1",
            Some(non_granted.key.as_str())
        ));
    }

    // ---- #39: catalog_envelope_allows_complete_program & expected_catalog_envelope ----

    #[test]
    fn admits_absent_or_true_requires_complete_card_program_and_rejects_others() {
        let base_ability = json!({"ability_id": "ab1"});
        let four_key = json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
        });
        assert_eq!(
            catalog_envelope_allows_complete_program(&four_key),
            Ok(false)
        );
        assert_eq!(
            expected_catalog_envelope(&four_key, base_ability.clone()).unwrap(),
            four_key
        );

        let five_key_true = json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "requires_complete_card_program": true,
        });
        assert_eq!(
            catalog_envelope_allows_complete_program(&five_key_true),
            Ok(true)
        );
        assert_eq!(
            expected_catalog_envelope(&five_key_true, base_ability.clone()).unwrap(),
            five_key_true
        );

        // Fail-closed rejections:
        for bad in [
            json!({
                "handler_id": CATALOG_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": base_ability,
                "requires_complete_card_program": false,
            }),
            json!({
                "handler_id": CATALOG_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": base_ability,
                "requires_complete_card_program": "true",
            }),
            json!({
                "handler_id": CATALOG_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": base_ability,
                "requires_complete_card_program": 1,
            }),
            json!({
                "handler_id": CATALOG_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": base_ability,
                "requires_complete_card_program": null,
            }),
            json!({
                "handler_id": CATALOG_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": base_ability,
                "unexpected_key": true,
            }),
            json!([]),
        ] {
            assert!(
                catalog_envelope_allows_complete_program(&bad).is_err(),
                "expected rejection for {bad}"
            );
            assert!(
                expected_catalog_envelope(&bad, base_ability.clone()).is_err(),
                "expected rejection for {bad}"
            );
        }
    }
}
