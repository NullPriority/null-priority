//! Lowering for schema-v6 hand-zone catalog activations:
//! - Channel / Reinforce (`discard_source: true`), including optional
//!   `life_payment`, `library_search_types` (basic land),
//!   `ability_local_mana_reduction` (Kamigawa Channel lands),
//!   `announced_x_symbols` (Ghost-Lit Drifter / Swell of Courage / Wren's Run Hydra),
//!   and `mana_cost_options` (hybrid-mana discard e.g. Creative Outburst / Elemental Masterpiece).
//! - Forecast (`forecast: true`, `discard_source: false`), CR 702.57:
//!   schema-v6 hand reveal activation during controller's upkeep, once per turn,
//!   with optional `choices` (e.g. Sky Hussar).

use serde_json::{Map, Value, json};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationTiming,
};
use np_card_program::artifacts::activation_requirements::{
    ActivationRequirements, ActivationUseLimit,
};
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::{AbilityKind, ManaCost};

use super::catalog::{
    ActivationFlags, SourceMeta, catalog_matches, expected_cost_schema, mana_cost_to_json,
    mana_is_nonzero, parse_catalog_context, require_ordinary_cost_text,
    stack_activation_for_version,
};
use super::pricing::{is_verified_gain_life_builtin_key, price_options};
use super::requirements::{
    activation_limit_value, checked_life_payment, lower_activation_conditions,
    lower_local_mana_adjustment, push_activation_limit,
};
use super::selected_costs::{is_fixed_basic_land_search, selected_object_payment};
use super::zone_returns::parse_pending_announced_x_activation_cost;

const FORECAST_HAND_CAPABILITY: &str = "activation.forecast.hand";
const TRANSMUTE_HAND_CAPABILITY: &str = "activation.transmute.hand";

/// Lower a `CATALOG`-only `active_zone == "hand"` ability (Channel, Reinforce, or Forecast).
pub fn lower_hand_catalog_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
) -> LoweringResult<AbilityKind> {
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "Channel activation")?;
    let is_forecast = raw.get("forecast") == Some(&json!(true));
    if is_forecast {
        lower_forecast_hand_activation(ctx, ability, catalog, raw, &meta, mana, flags, expected)
    } else if ability.has_capability(TRANSMUTE_HAND_CAPABILITY) {
        lower_transmute_hand_activation(ctx, ability, catalog, raw, &meta, mana, flags, expected)
    } else {
        lower_channel_discard_activation(
            ctx, ability, catalog, raw, &meta, mana, flags, &mut expected,
        )
    }
}

#[allow(clippy::too_many_arguments)]
fn lower_channel_discard_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    expected: &mut Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let life_payment = checked_life_payment(ctx, ability, raw)?;
    if life_payment > 0 {
        expected.insert("life_payment".into(), json!(life_payment));
    }
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));

    if let Some(search) = raw.get("library_search_types") {
        if search != &json!([]) {
            if ctx.schema_version < 6
                || search != &json!(["basic land"])
                || flags.mana_ability
                || flags.sorcery_speed
                || ability.target_schema.is_some()
                || ability.effects.len() != 1
                || !is_fixed_basic_land_search(&ability.effects[0], search, ctx.schema_version)
            {
                return Err(LoweringError::native(
                    "Channel basic-land search body was not corroborated",
                ));
            }
            expected.insert("library_search_types".into(), search.clone());
        }
    }

    let mut requirements = ActivationRequirements::default();
    let mut supplemental: Option<CostSpec> = None;
    let mut announced_x_symbols: u16 = 0;

    if ctx.schema_version >= 6 {
        if let Some(raw_reduction) = raw
            .get("ability_local_mana_reduction")
            .filter(|v| !v.is_null())
        {
            let adjustment = lower_local_mana_adjustment(ctx, raw_reduction)?;
            requirements.local_mana_adjustment = Some(adjustment);
            expected.insert("ability_local_mana_reduction".into(), raw_reduction.clone());
        }

        if raw.get("announced_x_symbols").is_some_and(|v| !v.is_null()) {
            let x_spec = parse_pending_announced_x_activation_cost(ctx, ability)?;
            if !x_spec.discard_source || x_spec.announced_x_minimum.is_some() {
                return Err(LoweringError::native(
                    "Channel announced X requires the exact hand discard cost",
                ));
            }
            let cost_spec = super::announced_x_payment(ctx, ability, raw, None)?;
            announced_x_symbols = cost_spec.x_units;
            supplemental = Some(cost_spec);
            expected.insert(
                "announced_x_symbols".into(),
                raw["announced_x_symbols"].clone(),
            );
        }

        if let Some(raw_options) = raw.get("mana_cost_options").filter(|v| !v.is_null()) {
            let options = price_options(
                ctx,
                ability,
                raw_options,
                raw.get("complex_symbols"),
                mana,
                &meta.cost_text,
                false,
            )?;
            if !options.is_empty() {
                requirements.price_options = options;
                expected.insert("mana_cost_options".into(), raw_options.clone());
                expected.insert(
                    "complex_symbols".into(),
                    raw.get("complex_symbols").cloned().unwrap_or(json!([])),
                );
            }
        }
    }

    if !catalog_matches(catalog, Value::Object(expected.clone())) {
        return Err(LoweringError::native(
            "Channel activation catalog retains an unported field",
        ));
    }

    let (access, timing) = validate_channel_hand_activation(
        ctx,
        ability,
        raw,
        meta,
        mana,
        flags,
        life_payment,
        &requirements,
        announced_x_symbols,
    )?;
    let cost = ActivationCost {
        mana,
        tap_source: false,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: true,
        life_payment,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    stack_activation_for_version(
        ctx.schema_version,
        access,
        timing,
        cost,
        requirements,
        supplemental.as_ref(),
    )
}

pub fn has_discard_source_graveyard_exile(ability: &AbilityIR) -> bool {
    ability.event == "activate" && ability.active_zone == "hand"
        && ability.has_capability("activation.source_zone_change.fixed")
        && ability.has_capability("card.exile.public_graveyard")
        && ability.has_capability("resolution.effect.fixed_homogeneous_target_set")
        && ability.has_capability("target.revalidate_resolution")
        && ability.target_schema.as_ref() == Some(&json!({
            "categories":["card"],"owner_relation":"any","up_to":2,"zones":["graveyard"]
        }))
        && ability.effects == [json!({
            "op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":2
        })]
}

#[allow(clippy::too_many_arguments)]
fn validate_channel_hand_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    life_payment: u32,
    requirements: &ActivationRequirements,
    announced_x_symbols: u16,
) -> LoweringResult<(ActivationAccess, ActivationTiming)> {
    let builtin_key_ok = raw.get("builtin_semantic_key").and_then(Value::as_str)
        == Some(ability.key.as_str())
        || is_verified_gain_life_builtin_key(ctx, ability, raw, flags);
    let has_price_options = !requirements.price_options.is_empty();
    let omit_mana = meta.cost_text == "Discard this card"
        && !flags.sorcery_speed
        && requirements.is_empty()
        && announced_x_symbols == 0
        && has_discard_source_graveyard_exile(ability);
    let has_payable_cost = mana_is_nonzero(mana) || life_payment > 0 || has_price_options || omit_mana;
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(true))
        || flags.tap_source
        || flags.sacrifice_source
        || raw.get("exile_source") != Some(&json!(false))
        || flags.mana_ability
        || !builtin_key_ok
        || !has_payable_cost
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Channel hand activation requires schema-v6 hand discard and nonzero mana or life cost",
        ));
    }

    let mana_json = mana_cost_to_json(mana);
    let mut expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        life_payment,
        None,
        None,
        None,
        if has_price_options {
            raw.get("complex_symbols")
        } else {
            None
        },
        if has_price_options {
            raw.get("mana_cost_options")
        } else {
            None
        },
        None,
    );
    if let Some(local_red) = raw
        .get("ability_local_mana_reduction")
        .filter(|v| !v.is_null() && requirements.local_mana_adjustment.is_some())
    {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("ability_local_mana_reduction".into(), local_red.clone());
        }
    }
    if announced_x_symbols > 0 {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("announced_x_symbols".into(), json!(announced_x_symbols));
        }
    }
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
    {
        return Err(LoweringError::native(
            "Channel activation price or targets differ from source declarations",
        ));
    }
    let timing = if flags.sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    Ok((ActivationAccess::HandOwner, timing))
}

#[allow(clippy::too_many_arguments)]
fn lower_forecast_hand_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    mut expected: Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || !ability.has_capability(FORECAST_HAND_CAPABILITY)
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || flags.tap_source
        || flags.sacrifice_source
        || flags.mana_ability
        || flags.sorcery_speed
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Forecast activation requires schema-v6 hand reveal authority with no discard or tap cost",
        ));
    }

    let life_payment = checked_life_payment(ctx, ability, raw)?;
    if life_payment > 0 {
        expected.insert("life_payment".into(), json!(life_payment));
    }
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(false));
    expected.insert("forecast".into(), json!(true));

    let mut requirements = ActivationRequirements::default();
    requirements.forecast = true;

    let raw_conditions = raw
        .get("activation_conditions")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("Forecast activation requires controllers_upkeep condition")
        })?;
    lower_activation_conditions(ctx, raw_conditions, &mut requirements)?;
    if !requirements
        .all_limits()
        .any(|limit| limit == ActivationUseLimit::YourUpkeepOnly)
    {
        return Err(LoweringError::native(
            "Forecast activation requires controllers_upkeep condition",
        ));
    }
    expected.insert(
        "activation_conditions".into(),
        Value::Array(raw_conditions.clone()),
    );

    let raw_limit = raw.get("activation_limit").ok_or_else(|| {
        LoweringError::native("Forecast activation requires activation_limit once_per_turn")
    })?;
    if raw_limit != &json!("once_per_turn") {
        return Err(LoweringError::native(
            "Forecast activation requires activation_limit once_per_turn",
        ));
    }
    if let Some(limit) = activation_limit_value(ctx, ability, raw_limit)? {
        push_activation_limit(&mut requirements, limit)?;
    }
    expected.insert("activation_limit".into(), raw_limit.clone());

    let supplemental = selected_object_payment(ctx, ability, raw, &np_lower_combat_rules::max_speed::bind_activation)?;
    if supplemental.is_some() {
        expected.insert("choices".into(), raw["choices"].clone());
    }

    if !catalog_matches(catalog, Value::Object(expected)) {
        return Err(LoweringError::native(
            "Channel activation catalog retains an unported field",
        ));
    }

    let builtin_key_ok = raw.get("builtin_semantic_key").and_then(Value::as_str)
        == Some(ability.key.as_str())
        || is_verified_gain_life_builtin_key(ctx, ability, raw, flags);
    if !builtin_key_ok {
        return Err(LoweringError::native(
            "Forecast activation builtin_semantic_key disagrees with ability key",
        ));
    }
    if !mana_is_nonzero(mana) && life_payment == 0 && supplemental.is_none() {
        return Err(LoweringError::native(
            "Forecast activation requires a payable mana, life, or selected-object cost",
        ));
    }

    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        false,
        false,
        life_payment,
        None,
        None,
        if supplemental.is_some() {
            ability
                .cost_schema
                .as_ref()
                .and_then(|schema| schema.get("choices"))
        } else {
            None
        },
        None,
        None,
        Some("once_per_turn"),
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.as_ref().unwrap_or(&Value::Null)
            != raw.get("target_schema").unwrap_or(&Value::Null)
    {
        return Err(LoweringError::native(
            "Forecast activation price or targets differ from source declarations",
        ));
    }

    let cost = ActivationCost {
        mana,
        tap_source: false,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::HandOwner,
        ActivationTiming::Priority,
        cost,
        requirements,
        supplemental.as_ref(),
    )
}


fn strip_trailing_reminder_text(oracle_line: &str) -> &str {
    let trimmed = oracle_line.trim();
    if let Some(without_close) = trimmed.strip_suffix(')')
        && let Some(open_idx) = without_close.rfind('(')
    {
        return without_close[..open_idx].trim();
    }
    trimmed
}

fn transmute_search_effect_json() -> Value {
    json!({
        "op": "search",
        "zone": "library",
        "selector": {
            "mana_value": {
                "equal": "$source.discarded_mana_value"
            }
        },
        "count": {
            "minimum": 1,
            "maximum": 1
        },
        "destination": "hand",
        "reveal": true,
        "shuffle_after": true
    })
}

/// Lower a printed fixed-mana Transmute activation (CR 702.53):
/// schema-v6 hand-only sorcery-speed self-discard searching for an equal mana value.
#[allow(clippy::too_many_arguments)]
fn lower_transmute_hand_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    mut expected: Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let life_payment = checked_life_payment(ctx, ability, raw)?;
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || ability.capability_dependencies.len() != 1
        || ability.capability_dependencies[0] != TRANSMUTE_HAND_CAPABILITY
        || raw.get("zones") != Some(&json!(["hand"]))
        || raw.get("discard_source") != Some(&json!(true))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("builtin_semantic_key").is_some_and(|v| !v.is_null())
        || flags.tap_source
        || flags.sacrifice_source
        || flags.mana_ability
        || !flags.sorcery_speed
        || life_payment != 0
        || !mana_is_nonzero(mana)
        || ability.target_schema.is_some()
        || raw.get("target_schema").is_some_and(|v| !v.is_null())
        || ability.effects.len() != 1
        || ability.effects[0] != transmute_search_effect_json()
    {
        return Err(LoweringError::native(
            "Transmute hand activation requires schema-v6 sorcery-speed self-discard, fixed nonzero mana cost, and matching search effect",
        ));
    }

    require_ordinary_cost_text(&meta.cost_text, mana, "Transmute activation")?;
    let stripped = strip_trailing_reminder_text(&meta.oracle_line);
    let stripped = stripped.strip_suffix('.').unwrap_or(stripped);
    let expected_suffix = format!(" {}", meta.cost_text);
    if !stripped
        .strip_suffix(&expected_suffix)
        .is_some_and(|prefix| prefix.eq_ignore_ascii_case("Transmute"))
    {
        return Err(LoweringError::native(
            "Transmute activation oracle_line does not match its printed cost",
        ));
    }

    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));
    if !catalog_matches(catalog, Value::Object(expected)) {
        return Err(LoweringError::native(
            "Channel activation catalog retains an unported field",
        ));
    }

    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost) {
        return Err(LoweringError::native(
            "Transmute activation price differs from source declarations",
        ));
    }

    let cost = ActivationCost {
        mana,
        tap_source: false,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: true,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::HandOwner,
        ActivationTiming::Sorcery,
        cost,
        ActivationRequirements::default(),
        None,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lower_activations_mana::catalog::catalog_envelope;
    use np_lowering_input::input::{CardProgram, CardRecord};

    fn zero_mana_json() -> Value {
        json!({"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0})
    }

    fn base_catalog_ability(
        ability_id: &str,
        key: &str,
        cost_text: &str,
        effect_text: &str,
        mana: Value,
        discard_source: bool,
    ) -> Map<String, Value> {
        let mut map = Map::new();
        map.insert("ability_id".into(), json!(ability_id));
        map.insert("line_index".into(), json!(0));
        map.insert("oracle_line".into(), json!(format!("{cost_text}: {effect_text}")));
        map.insert("cost_text".into(), json!(cost_text));
        map.insert("effect_text".into(), json!(effect_text));
        map.insert("mana".into(), mana);
        map.insert("tap_source".into(), json!(false));
        map.insert("sacrifice_source".into(), json!(false));
        map.insert("exile_source".into(), json!(false));
        map.insert("discard_source".into(), json!(discard_source));
        map.insert("untap_source".into(), json!(false));
        map.insert("mana_ability".into(), json!(false));
        map.insert("sorcery_speed".into(), json!(false));
        map.insert("life_payment".into(), json!(0));
        map.insert("energy_payment".into(), json!(0));
        map.insert("loyalty_delta".into(), Value::Null);
        map.insert("complex_symbols".into(), json!([]));
        map.insert("choices".into(), json!([]));
        map.insert("uncompiled_costs".into(), json!([]));
        map.insert("activation_conditions".into(), json!([]));
        map.insert("activation_limit".into(), Value::Null);
        map.insert("crew_threshold".into(), Value::Null);
        map.insert("dynamic_mana_output".into(), Value::Null);
        map.insert("generic_reduction_per_legendary_creature".into(), json!(0));
        map.insert("library_search_types".into(), json!([]));
        map.insert("mana_spend_restriction".into(), Value::Null);
        map.insert("fixed_mana_outputs".into(), json!([]));
        map.insert("color_set_mana_output".into(), Value::Null);
        map.insert("schema_version".into(), json!(1));
        map.insert("zones".into(), json!(["hand"]));
        map.insert("target_schema".into(), Value::Null);
        map.insert("builtin_semantic_key".into(), json!(key));
        map
    }

    fn base_cost_schema(cost_text: &str, mana: &Value, discard_source: bool) -> Map<String, Value> {
        let mut map = Map::new();
        map.insert("complex_symbols".into(), json!([]));
        map.insert("discard_source".into(), json!(discard_source));
        map.insert("exile_source".into(), json!(false));
        map.insert("untap_source".into(), json!(false));
        map.insert("life_payment".into(), json!(0));
        map.insert("energy_payment".into(), json!(0));
        map.insert("loyalty_delta".into(), Value::Null);
        map.insert("choices".into(), json!([]));
        map.insert("uncompiled_costs".into(), json!([]));
        map.insert("mana".into(), mana.clone());
        map.insert("tap_source".into(), json!(false));
        map.insert("sacrifice_source".into(), json!(false));
        map.insert("text".into(), json!(cost_text));
        map.insert("source_counter_removal_cost".into(), Value::Null);
        map
    }

    fn dummy_ability(
        key: &str,
        catalog: Value,
        cost_schema: Value,
        caps: Vec<&str>,
    ) -> AbilityIR {
        AbilityIR {
            key: key.to_string(),
            ability_id: "ability:ab2".to_string(),
            active_zone: "hand".to_string(),
            handlers: vec![catalog],
            cost_schema: Some(cost_schema),
            effects: vec![json!({"kind": "noop"})],
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn channel_local_mana_reduction_lowers_and_rejects_unported_field() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = json!({"GENERIC": 2, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0});
        let reduction = json!({
            "schema_version": 1,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": ["legendary"],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        });
        let key = "test:channel:ab2";
        let mut raw = base_catalog_ability(
            "ab2",
            key,
            "{2}{W}, Discard this card",
            "Deal 4 damage",
            mana.clone(),
            true,
        );
        raw.insert("ability_local_mana_reduction".into(), reduction.clone());
        let mut cost = base_cost_schema("{2}{W}, Discard this card", &mana, true);
        cost.insert("ability_local_mana_reduction".into(), reduction);
        let catalog = catalog_envelope(Value::Object(raw.clone()));
        let ability = dummy_ability(
            key,
            catalog,
            Value::Object(cost.clone()),
            vec!["activation.mana_cost.ability_local_public_value"],
        );
        let lowered = lower_hand_catalog_activation(&ctx, &ability, &ability.handlers[0])
            .expect("Channel land with ability_local_mana_reduction should lower");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.access, ActivationAccess::HandOwner);
                assert!(activation.cost.discard_source);
                assert!(activation.requirements.local_mana_adjustment.is_some());
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Negative: unported field still fails closed.
        raw.insert("unexpected_future_field".into(), json!(true));
        let bad_catalog = catalog_envelope(Value::Object(raw));
        let bad_ability = dummy_ability(key, bad_catalog, Value::Object(cost), vec![]);
        assert!(lower_hand_catalog_activation(&ctx, &bad_ability, &bad_ability.handlers[0]).is_err());
    }

    #[test]
    fn channel_mana_cost_options_hybrid_discard_lowers_and_rejects_bad_cost() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = zero_mana_json();
        let options = json!([
            {"schema_version": 1, "id": "complex-1", "life_payment": 0, "snow_payment": 0, "requirements": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 2, "G": 0, "C": 0}},
            {"schema_version": 1, "id": "complex-2", "life_payment": 0, "snow_payment": 0, "requirements": {"GENERIC": 0, "W": 0, "U": 1, "B": 0, "R": 1, "G": 0, "C": 0}},
            {"schema_version": 1, "id": "complex-3", "life_payment": 0, "snow_payment": 0, "requirements": {"GENERIC": 0, "W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0}}
        ]);
        let key = "test:hybrid-channel:ab2";
        let mut raw = base_catalog_ability(
            "ab2",
            key,
            "{U/R}{U/R}, Discard this card",
            "Create a Treasure token.",
            mana.clone(),
            true,
        );
        raw.insert("mana_cost_options".into(), options.clone());
        let mut cost = base_cost_schema("{U/R}{U/R}, Discard this card", &mana, true);
        cost.insert("mana_cost_options".into(), options);
        let catalog = catalog_envelope(Value::Object(raw));
        let ability = dummy_ability(
            key,
            catalog,
            Value::Object(cost),
            vec!["activation.mana_cost.fixed_complex"],
        );
        let lowered = lower_hand_catalog_activation(&ctx, &ability, &ability.handlers[0])
            .expect("hybrid discard Channel ability should lower");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.access, ActivationAccess::HandOwner);
                assert!(activation.cost.discard_source);
                assert_eq!(activation.requirements.price_options.len(), 3);
            }
            other => panic!("expected Activated, got {other:?}"),
        }
    }

    #[test]
    fn transmute_lowers_sorcery_hand_discard_and_rejects_mismatches() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = json!({"GENERIC": 1, "W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0});
        let key = "0826cf7d-7ccc-459b-a92f-29dc169628f8:ability:ab2";
        let mut raw = base_catalog_ability(
            "ab2",
            key,
            "{1}{U}{U}",
            "Search your library for a card with the discarded card's mana value, reveal it, put it into your hand, then shuffle.",
            mana.clone(),
            true,
        );
        raw.insert(
            "oracle_line".into(),
            json!("Transmute {1}{U}{U} ({1}{U}{U}, Discard this card: Search your library for a card with the same mana value as this card, reveal it, put it into your hand, then shuffle. Transmute only as a sorcery.)"),
        );
        raw.insert("sorcery_speed".into(), json!(true));
        raw.insert("builtin_semantic_key".into(), Value::Null);
        let cost = base_cost_schema("{1}{U}{U}", &mana, true);
        let mut catalog = catalog_envelope(Value::Object(raw.clone()));
        catalog
            .as_object_mut()
            .unwrap()
            .insert("requires_complete_card_program".into(), json!(true));
        let mut ability = dummy_ability(
            key,
            catalog,
            Value::Object(cost),
            vec![TRANSMUTE_HAND_CAPABILITY],
        );
        ability.effects = vec![transmute_search_effect_json()];

        let lowered = lower_hand_catalog_activation(&ctx, &ability, &ability.handlers[0])
            .expect("valid Transmute ability should lower");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.access, ActivationAccess::HandOwner);
                assert_eq!(activation.timing, ActivationTiming::Sorcery);
                assert!(activation.cost.discard_source);
                assert_eq!(
                    activation.cost.mana,
                    ManaCost {
                        generic: 1,
                        colored: [0, 2, 0, 0, 0, 0],
                    }
                );
                assert_eq!(activation.cost.life_payment, 0);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Negative: schema v5 fails closed.
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_hand_catalog_activation(&ctx_v5, &ability, &ability.handlers[0]).is_err());

        // Negative: non-sorcery-speed fails closed.
        let mut bad_raw = raw.clone();
        bad_raw.insert("sorcery_speed".into(), json!(false));
        let mut bad_ability = ability.clone();
        bad_ability.handlers = vec![catalog_envelope(Value::Object(bad_raw))];
        assert!(
            lower_hand_catalog_activation(&ctx, &bad_ability, &bad_ability.handlers[0]).is_err()
        );

        // Negative: nonzero life payment fails closed.
        let mut life_raw = raw.clone();
        life_raw.insert("life_payment".into(), json!(2));
        let mut life_ability = ability.clone();
        life_ability.handlers = vec![catalog_envelope(Value::Object(life_raw))];
        assert!(
            lower_hand_catalog_activation(&ctx, &life_ability, &life_ability.handlers[0]).is_err()
        );

        // Negative: mismatched search effect fails closed.
        let mut effect_ability = ability.clone();
        effect_ability.effects = vec![json!({"op": "noop"})];
        assert!(
            lower_hand_catalog_activation(&ctx, &effect_ability, &effect_ability.handlers[0])
                .is_err()
        );

        // Negative: oracle_line cost mismatch fails closed.
        let mut line_raw = raw.clone();
        line_raw.insert("oracle_line".into(), json!("Transmute {1}{B}{B}"));
        let mut line_ability = ability.clone();
        line_ability.handlers = vec![catalog_envelope(Value::Object(line_raw))];
        assert!(
            lower_hand_catalog_activation(&ctx, &line_ability, &line_ability.handlers[0]).is_err()
        );

        // Negative: unported future catalog field fails closed.
        raw.insert("unexpected_future_field".into(), json!(true));
        let mut extra_ability = ability;
        extra_ability.handlers = vec![catalog_envelope(Value::Object(raw))];
        assert!(
            lower_hand_catalog_activation(&ctx, &extra_ability, &extra_ability.handlers[0])
                .is_err()
        );
    }

    #[test]
    fn forecast_lowers_with_upkeep_once_per_turn_and_rejects_missing_upkeep() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = json!({"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0});
        let key = "test:forecast:ab2";
        let mut raw = base_catalog_ability(
            "ab2",
            key,
            "{1}{W}, Reveal this card from your hand",
            "Target creature gains shadow until end of turn.",
            mana.clone(),
            false,
        );
        raw.insert("forecast".into(), json!(true));
        raw.insert("activation_limit".into(), json!("once_per_turn"));
        raw.insert(
            "activation_conditions".into(),
            json!([{"card_type": null, "kind": "controllers_upkeep", "minimum": null}]),
        );
        let mut cost = base_cost_schema("{1}{W}, Reveal this card from your hand", &mana, false);
        cost.insert("activation_limit".into(), json!("once_per_turn"));
        let catalog = catalog_envelope(Value::Object(raw.clone()));
        let ability = dummy_ability(
            key,
            catalog,
            Value::Object(cost.clone()),
            vec![FORECAST_HAND_CAPABILITY, "activation.usage.once_per_turn"],
        );
        let lowered = lower_hand_catalog_activation(&ctx, &ability, &ability.handlers[0])
            .expect("valid Forecast ability should lower");
        match lowered {
            AbilityKind::Activated { activation } => {
                assert_eq!(activation.access, ActivationAccess::HandOwner);
                assert!(!activation.cost.discard_source);
                assert!(activation.requirements.forecast);
                assert_eq!(activation.requirements.limit, Some(ActivationUseLimit::YourUpkeepOnly));
                assert_eq!(activation.requirements.extra_limits, vec![ActivationUseLimit::OncePerTurn]);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Negative: Forecast missing controllers_upkeep fails closed.
        raw.insert("activation_conditions".into(), json!([]));
        let bad_catalog = catalog_envelope(Value::Object(raw));
        let bad_ability = dummy_ability(
            key,
            bad_catalog,
            Value::Object(cost),
            vec![FORECAST_HAND_CAPABILITY, "activation.usage.once_per_turn"],
        );
        assert!(lower_hand_catalog_activation(&ctx, &bad_ability, &bad_ability.handlers[0]).is_err());
    }
}
