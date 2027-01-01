//! Catalogless granted battlefield activation lowering and compact choice translation.

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32};
use crate::lowering::costs::checked_mana_vector;
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationTiming};
use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
use _np_rules_native::game::artifacts::cost::CostSpec;
use _np_rules_native::game::artifacts::AbilityKind;

use super::catalog::stack_activation;
use super::selected_costs::lower_single_selected_choice;

mod catalogless;
pub(super) use self::catalogless::lower_catalogless_granted_activation;

const ALLOWED_GRANTED_CHOICE_KEYS: &[&str] = &["k", "n", "z", "t", "other", "q"];

const ALLOWED_GRANTED_COST_SCHEMA_KEYS: &[&str] = &[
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

pub(super) fn is_catalogless_granted_battlefield_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> bool {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
        || !ability.handlers.is_empty()
    {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    let granted_prefix = format!("ability:granted:{}:", face.face_id);
    ctx.is_current_face(ability)
        && ability.ability_id.starts_with(&granted_prefix)
        && ability.ability_id.len() > granted_prefix.len()
}

fn compact_choice_to_verbose(compact: &Map<String, Value>) -> LoweringResult<Map<String, Value>> {
    if compact
        .keys()
        .any(|key| !ALLOWED_GRANTED_CHOICE_KEYS.contains(&key.as_str()))
        || !compact.contains_key("k")
        || !compact.contains_key("n")
        || !compact.contains_key("z")
    {
        return Err(LoweringError::native(
            "catalogless granted activation choice retains an unported or missing field",
        ));
    }
    let another = match compact.get("other") {
        None | Some(Value::Null) => false,
        Some(Value::Bool(flag)) => *flag,
        Some(value) if value == &json!(1) => true,
        Some(_) => {
            return Err(LoweringError::native(
                "catalogless granted activation choice 'other' must be 1 or boolean",
            ));
        }
    };
    let mut verbose = Map::new();
    verbose.insert("kind".into(), compact["k"].clone());
    verbose.insert("count".into(), compact["n"].clone());
    verbose.insert("zone".into(), compact["z"].clone());
    verbose.insert(
        "card_type".into(),
        compact.get("t").cloned().unwrap_or(Value::Null),
    );
    verbose.insert("another".into(), json!(another));
    if let Some(predicate) = compact.get("q") {
        verbose.insert("predicate".into(), predicate.clone());
    }
    Ok(verbose)
}

pub(super) fn lower_compact_granted_choices(
    ability: &AbilityIR,
    cost_map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Option<CostSpec>> {
    let Some(choices_value) = cost_map.get("choices").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let list = choices_value.as_array().ok_or_else(|| {
        LoweringError::native("catalogless granted activation choices must be a JSON array")
    })?;
    if list.is_empty() {
        return Ok(None);
    }
    let mut objects = Vec::with_capacity(list.len());
    for entry in list {
        let compact = entry.as_object().ok_or_else(|| {
            LoweringError::native("catalogless granted activation choice must be an object")
        })?;
        let verbose = compact_choice_to_verbose(compact)?;
        let (roundtrip, object_cost) =
            lower_single_selected_choice(ability, &verbose, schema_version)?;
        if &roundtrip != entry {
            return Err(LoweringError::native(
                "catalogless granted activation choice differs from canonical compact encoding",
            ));
        }
        objects.push(object_cost);
    }
    let spec = CostSpec {
        objects,
        x_units: 0,
        kicker: None,
        addons: Vec::new(),
        payment_modifiers: Vec::new(),
        extended_mana: None,
        ..Default::default()
    };
    spec.validate_for_activation()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(spec))
}

pub(super) fn lower_catalogless_granted_with_choices(
    ability: &AbilityIR,
    cost_map: &Map<String, Value>,
    supplemental: &CostSpec,
) -> LoweringResult<AbilityKind> {
    if ability.effects.is_empty() {
        return Err(LoweringError::native(
            "catalogless granted activation requires non-empty effects",
        ));
    }
    for key in cost_map.keys() {
        if !ALLOWED_GRANTED_COST_SCHEMA_KEYS.contains(&key.as_str()) {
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
    for flag_key in ["discard_source", "untap_source", "mana_ability"] {
        if let Some(value) = cost_map.get(flag_key).filter(|v| !v.is_null()) {
            if exact_bool(value, flag_key)? {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation does not admit {flag_key:?} = true"
                )));
            }
        }
    }
    for list_key in [
        "complex_symbols",
        "uncompiled_costs",
        "activation_conditions",
    ] {
        match cost_map.get(list_key) {
            None | Some(Value::Null) => {}
            Some(Value::Array(items)) if items.is_empty() => {}
            Some(_) => {
                return Err(LoweringError::native(format!(
                    "catalogless granted activation with choices retains unported cost field {list_key:?}"
                )));
            }
        }
    }
    for null_key in [
        "loyalty_delta",
        "source_counter_removal_cost",
        "activation_limit",
    ] {
        if cost_map.get(null_key).is_some_and(|v| !v.is_null()) {
            return Err(LoweringError::native(format!(
                "catalogless granted activation with choices does not admit {null_key:?}"
            )));
        }
    }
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
    if let Some(text) = cost_map.get("text").filter(|v| !v.is_null()) {
        let _ = exact_str(text, "cost_schema.text")?;
    }
    let sorcery_speed = match cost_map.get("sorcery_speed") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "sorcery_speed")?,
    };
    let timing = if sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    let cost = ActivationCost {
        mana,
        tap_source,
        untap_source: false,
        sacrifice_source,
        exile_source,
        discard_source: false,
        life_payment,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    stack_activation(
        ActivationAccess::BattlefieldController,
        timing,
        cost,
        ActivationRequirements::default(),
        Some(supplemental),
    )
}
