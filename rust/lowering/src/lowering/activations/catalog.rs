//! Activation catalog constants, metadata records, envelope helpers, and diagnostics.

#[cfg(test)]
mod granted_binding;

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32, is_version_one};
use crate::lowering::costs::{checked_mana_vector, parse_printed_mana_cost};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaBundle};
use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
use _np_rules_native::game::artifacts::cost::CostSpec;
use _np_rules_native::game::artifacts::{AbilityKind, ManaColor, ManaCost};

pub(super) const CATALOG: &str = "activation.catalog.pinned.v1";

pub(super) const FIXED: &str = "ability.activated.mana.fixed-output.v1";

pub(super) const FIXED_RESULT: &str = "ability.activated.mana.fixed-result.v2";

pub(super) const HAND_EXILE_MANA: &str = "ability.activated.mana.hand-exile-source.v6";

pub(super) const PUBLIC_QUANTITY: &str = "ability.activated.mana.public-quantity.v1";

pub(super) const IDENTITY: &str = "ability.activated.mana.commander-identity.v1";

pub(super) const CHOSEN_COLOR: &str = "ability.activated.mana.source-chosen-color.v1";

pub(super) const CYCLING: &str = "ability.activated.cycling.v1";

pub(super) const TYPECYCLING: &str = "ability.activated.typecycling.v1";

pub(super) const CREW: &str = "ability.activated.crew.v1";

pub(super) const FIXED_COUNTER_KEYWORD: &str = "ability.activated.fixed-counter-keyword.v1";

pub(super) const UNEARTH: &str = "ability.activated.unearth.v1";

pub(super) const ENCORE: &str = "ability.activated.encore.v1";

pub(super) const GRAVEYARD_COPY: &str = "ability.activated.graveyard-copy-keyword.v1";

pub(super) const SELF_ZONE_MOVE: &str = "ability.activated.self-zone-move.v1";

pub(super) const EQUIP_CAPABILITY: &str = "attachment.equip.fixed_mana";

pub(super) const RESTRICTED_EQUIP_CAPABILITY: &str = "attachment.equip.fixed_restricted";

pub(super) const PLANESWALKER_EQUIP_CAPABILITY: &str = "attachment.equip.planeswalker";

pub(super) const RECONFIGURE_CAPABILITY: &str = "attachment.reconfigure.fixed_mana";

pub(super) const SELECTED_ZONE_CHANGE_CAPABILITY: &str = "activation.selected_zone_change.fixed";

pub(super) const NAMED_CREATURE_SACRIFICE_CAPABILITY: &str =
    "activation.selected_zone_change.named_creature_sacrifice";

pub(super) const BLIGHT_ACTIVATION_CAPABILITY: &str = "activation.blight.fixed";

pub(super) const SELECTED_TAP_CAPABILITY: &str = "activation.selected_tap.fixed";

pub(super) const SELECTED_COUNTER_COST_CAPABILITY: &str = "activation.selected_counter_removal.fixed";

pub(super) const SELECTED_PERMANENT_COUNTER_COST_CAPABILITY: &str = "activation.selected_counter_removal.any_kind";

pub(super) const DISTRIBUTED_PLUS_COUNTER_COST_CAPABILITY: &str = "activation.selected_counter_removal.distributed_two";

pub(super) const SOURCE_COUNTER_CAPABILITY: &str = "activation.source_counter_removal.fixed";

pub(super) const SOURCE_COUNTER_ANY_KIND_CAPABILITY: &str = "activation.source_counter_removal.any_kind";

pub(super) const ONCE_PER_TURN_CAPABILITY: &str = "activation.usage.once_per_turn";

pub(super) const TWICE_PER_TURN_CAPABILITY: &str = "activation.usage.twice_per_turn";

pub(super) const EXHAUST_ONCE_CAPABILITY: &str = "activation.exhaust.once_per_object";

pub(super) const ONCE_PER_OBJECT_CAPABILITY: &str = "activation.usage.once_per_object";

pub(super) const MANA_COST_OPTIONS_CAPABILITY: &str = "activation.mana_cost.fixed_complex";

pub(super) const FIXED_MANA_RESULT_CAPABILITY: &str = "mana.activated.fixed_result";

pub(super) const FIXED_MANA_OUTPUT_CAPABILITY: &str = "mana.activated.fixed_output";

pub(super) const HAND_EXILE_MANA_CAPABILITY: &str = "mana.activated.hand_exile_source";

pub(super) const PUBLIC_QUANTITY_MANA_CAPABILITY: &str = "mana.production.public_quantity";

pub(super) const CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY: &str =
    "mana.production.controlled_land_subtype_pair";

pub(super) const CONTROLLED_CREATURE_THRESHOLD_CAPABILITY: &str =
    "mana.production.controlled_creature_threshold";

pub(super) const CREW_CAPABILITY: &str = "activation.crew.fixed_power";

pub(super) const SADDLE_CAPABILITY: &str = "activation.saddle.fixed_power";

pub(super) const COUNTER_KEYWORD_CAPABILITY: &str = "activation.counter_keyword.fixed";

pub(super) const TYPECYCLING_CAPABILITY: &str = "activation.typecycling.hand";

pub(super) const UNEARTH_CAPABILITY: &str = "activation.unearth.fixed_mana";

pub(super) const ENCORE_CAPABILITY: &str = "combat.entry.lifecycle.fixed_public";

pub(super) const GRAVEYARD_COPY_CAPABILITY: &str = "activation.graveyard_copy_keyword.fixed_mana";

pub(super) const CHOSEN_COLOR_CAPABILITY: &str = "mana.production.source_chosen_color";

pub(super) const RESTRICTED_MANA_CAPABILITY: &str = "mana.activated.restricted_fixed_output";

pub(super) const GRANTED_EQUIP_CAPABILITIES: &[&str] = &[
    "attachment.action.fixed_source",
    EQUIP_CAPABILITY,
    "target.revalidate_resolution",
];

const SOURCE_FIELDS: &[&str] = &[
    "ability_id",
    "line_index",
    "oracle_line",
    "cost_text",
    "effect_text",
];

const ACTIVATION_BOOL_FLAGS: &[&str] = &[
    "tap_source",
    "sacrifice_source",
    "mana_ability",
    "sorcery_speed",
];

pub(super) const COLOR_KEYS: &[(&str, ManaColor)] = &[
    ("W", ManaColor::White),
    ("U", ManaColor::Blue),
    ("B", ManaColor::Black),
    ("R", ManaColor::Red),
    ("G", ManaColor::Green),
    ("C", ManaColor::Colorless),
];

pub(super) const TWO_COLOR_HYBRIDS: &[&str] = &[
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
];

pub(super) const MAX_COMPLEX_OPTIONS: usize = 128;

pub(super) const BASE_CHOICE_KEYS: &[&str] = &["kind", "count", "zone", "card_type", "another"];

#[derive(Clone, Debug)]
pub(super) struct SourceMeta {
    pub(super) ability_id: String,
    pub(super) line_index: u32,
    pub(super) oracle_line: String,
    pub(super) cost_text: String,
    pub(super) effect_text: String,
}

#[derive(Clone, Copy, Debug)]
pub(super) struct ActivationFlags {
    pub(super) tap_source: bool,
    pub(super) sacrifice_source: bool,
    pub(super) mana_ability: bool,
    pub(super) sorcery_speed: bool,
}

pub(super) fn zero_mana() -> ManaCost {
    ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

pub(super) fn base_cost(mana: ManaCost, tap_source: bool, sacrifice_source: bool) -> ActivationCost {
    ActivationCost {
        mana,
        tap_source,
        untap_source: false,
        sacrifice_source,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    }
}

pub(super) fn mana_is_nonzero(mana: ManaCost) -> bool {
    mana.generic > 0 || mana.colored.iter().any(|&amount| amount != 0)
}

fn common_activation_cost_defaults(map: &mut Map<String, Value>) {
    map.insert("complex_symbols".into(), json!([]));
    map.insert("discard_source".into(), json!(false));
    map.insert("exile_source".into(), json!(false));
    map.insert("untap_source".into(), json!(false));
    map.insert("life_payment".into(), json!(0));
    map.insert("energy_payment".into(), json!(0));
    map.insert("loyalty_delta".into(), Value::Null);
    map.insert("choices".into(), json!([]));
    map.insert("uncompiled_costs".into(), json!([]));
}

pub(super) fn expected_catalog_map(
    meta: &SourceMeta,
    mana: &Value,
    flags: ActivationFlags,
    raw: &Map<String, Value>,
) -> Map<String, Value> {
    let mut expected = Map::new();
    common_activation_cost_defaults(&mut expected);
    expected.insert("ability_id".into(), json!(meta.ability_id));
    expected.insert("line_index".into(), json!(meta.line_index));
    expected.insert("oracle_line".into(), json!(meta.oracle_line));
    expected.insert("cost_text".into(), json!(meta.cost_text));
    expected.insert("effect_text".into(), json!(meta.effect_text));
    expected.insert("mana".into(), mana.clone());
    expected.insert("tap_source".into(), json!(flags.tap_source));
    expected.insert("sacrifice_source".into(), json!(flags.sacrifice_source));
    expected.insert("mana_ability".into(), json!(flags.mana_ability));
    expected.insert("sorcery_speed".into(), json!(flags.sorcery_speed));
    expected.insert("activation_conditions".into(), json!([]));
    expected.insert("activation_limit".into(), Value::Null);
    expected.insert("crew_threshold".into(), Value::Null);
    expected.insert("dynamic_mana_output".into(), Value::Null);
    expected.insert("generic_reduction_per_legendary_creature".into(), json!(0));
    expected.insert("library_search_types".into(), json!([]));
    expected.insert(
        "mana_spend_restriction".into(),
        raw.get("mana_spend_restriction")
            .cloned()
            .unwrap_or(Value::Null),
    );
    // Older schema-v1 catalogs include `source_counter_removal_cost: null` explicitly;
    // oracle-ir-v1301 omits it when absent (keeping it on `costs` instead).
    if raw.contains_key("source_counter_removal_cost") {
        expected.insert("source_counter_removal_cost".into(), Value::Null);
    }
    expected.insert("schema_version".into(), json!(1));
    expected.insert("zones".into(), json!(["battlefield"]));
    expected.insert(
        "target_schema".into(),
        raw.get("target_schema").cloned().unwrap_or(Value::Null),
    );
    expected.insert(
        "builtin_semantic_key".into(),
        raw.get("builtin_semantic_key")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected.insert(
        "fixed_mana_outputs".into(),
        raw.get("fixed_mana_outputs")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected.insert(
        "color_set_mana_output".into(),
        raw.get("color_set_mana_output")
            .cloned()
            .unwrap_or(Value::Null),
    );
    expected
}

pub(super) fn catalog_envelope(ability_payload: Value) -> Value {
    json!({
        "handler_id": CATALOG,
        "schema_version": 1,
        "event": "activate",
        "ability": ability_payload,
    })
}

/// Exact structural match for a pinned activation catalog envelope, permitting
/// an optional `requires_complete_card_program: true` marker emitted by `oracle-ir-v1301`.
pub(super) fn catalog_matches(catalog: &Value, expected_ability: Value) -> bool {
    let Some(map) = catalog.as_object() else {
        return false;
    };
    let has_rccp = map.contains_key("requires_complete_card_program");
    let rccp_ok = !has_rccp || map.get("requires_complete_card_program") == Some(&json!(true));
    let expected_len = if has_rccp { 5 } else { 4 };
    map.len() == expected_len
        && rccp_ok
        && map.get("handler_id").and_then(Value::as_str) == Some(CATALOG)
        && map.get("schema_version").and_then(Value::as_u64) == Some(1)
        && map.get("event").and_then(Value::as_str) == Some("activate")
        && map.get("ability") == Some(&expected_ability)
}

pub(super) fn is_valid_public_activation_marker(value: &Value, sorcery_speed: bool) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    let expected_timing = if sorcery_speed { "sorcery" } else { "priority" };
    map.len() == 2
        && is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        && map.get("timing").and_then(Value::as_str) == Some(expected_timing)
}

#[allow(clippy::too_many_arguments)]
pub(super) fn expected_cost_schema(
    mana: &Value,
    cost_text: &str,
    tap_source: bool,
    sacrifice_source: bool,
    discard_source: bool,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    source_counter_removal_cost: Option<&Value>,
    choices: Option<&Value>,
    complex_symbols: Option<&Value>,
    mana_cost_options: Option<&Value>,
    activation_limit: Option<&str>,
) -> Value {
    let mut schema = Map::new();
    common_activation_cost_defaults(&mut schema);
    schema.insert("mana".into(), mana.clone());
    schema.insert("tap_source".into(), json!(tap_source));
    schema.insert("sacrifice_source".into(), json!(sacrifice_source));
    schema.insert("discard_source".into(), json!(discard_source));
    schema.insert("exile_source".into(), json!(exile_source));
    schema.insert("life_payment".into(), json!(life_payment));
    schema.insert(
        "loyalty_delta".into(),
        loyalty_delta.map_or(Value::Null, Value::from),
    );
    schema.insert("text".into(), json!(cost_text));
    schema.insert(
        "source_counter_removal_cost".into(),
        source_counter_removal_cost.cloned().unwrap_or(Value::Null),
    );
    if let Some(value) = choices {
        schema.insert("choices".into(), value.clone());
    }
    if let Some(value) = complex_symbols {
        schema.insert("complex_symbols".into(), value.clone());
    }
    if let Some(value) = mana_cost_options {
        schema.insert("mana_cost_options".into(), value.clone());
    }
    if let Some(value) = activation_limit {
        schema.insert("activation_limit".into(), json!(value));
    }
    Value::Object(schema)
}

pub(super) fn handler_id(handler: &Value) -> Option<&str> {
    handler.get("handler_id").and_then(Value::as_str)
}

pub(super) fn partition_handlers(ability: &AbilityIR) -> (Vec<&Value>, Vec<&Value>) {
    let mut catalogs = Vec::new();
    let mut authorities = Vec::new();
    for handler in &ability.handlers {
        if handler_id(handler) == Some(CATALOG) {
            catalogs.push(handler);
        } else {
            authorities.push(handler);
        }
    }
    (catalogs, authorities)
}

pub(super) fn parse_handler_envelope<'a>(
    descriptor: &'a Value,
    expected_id: &str,
    expected_version: u64,
    require_complete: Option<bool>,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native(format!("{label} descriptor must be a JSON object"))
    })?;
    let expected_len = if require_complete.is_some() { 5 } else { 4 };
    if map.len() != expected_len
        || map.get("handler_id").and_then(Value::as_str) != Some(expected_id)
        || map.get("schema_version").and_then(Value::as_u64) != Some(expected_version)
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || require_complete.is_some_and(|expected| {
            map.get("requires_complete_card_program") != Some(&json!(expected))
        })
    {
        return Err(LoweringError::native(format!(
            "{label} requires its closed v{expected_version} handler envelope"
        )));
    }
    map.get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{label} descriptor missing ability body")))
}

pub(super) fn parse_catalog_context<'a>(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &'a Value,
    label: &str,
) -> LoweringResult<(
    &'a Map<String, Value>,
    SourceMeta,
    ManaCost,
    ActivationFlags,
    Map<String, Value>,
)> {
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("malformed {label} catalog operands")))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let mana = checked_mana_vector(
        raw.get("mana")
            .ok_or_else(|| LoweringError::native(format!("{label} catalog missing mana")))?,
        true,
        &format!("{label} mana"),
    )?;
    let flags = parse_flags(raw)?;
    let expected = expected_catalog_map(&meta, &mana_cost_to_json(mana), flags, raw);
    Ok((raw, meta, mana, flags, expected))
}

pub(super) fn require_ordinary_cost_text(
    cost_text: &str,
    expected: ManaCost,
    label: &str,
) -> LoweringResult<()> {
    let (parsed, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if !complex.is_empty() || parsed != expected {
        return Err(LoweringError::native(format!(
            "{label} mana vector does not match its cost text {cost_text:?}"
        )));
    }
    Ok(())
}

pub(super) fn stack_activation_for_version(
    schema_version: u16,
    access: ActivationAccess,
    timing: ActivationTiming,
    cost: ActivationCost,
    requirements: ActivationRequirements,
    supplemental: Option<&CostSpec>,
) -> LoweringResult<AbilityKind> {
    let activation = ActivationSpec {
        access,
        timing,
        cost,
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    };
    activation
        .validate_for_version(supplemental, schema_version)
        .map_err(LoweringError::native)?;
    Ok(AbilityKind::Activated { activation })
}

pub(super) fn stack_activation(
    access: ActivationAccess,
    timing: ActivationTiming,
    cost: ActivationCost,
    requirements: ActivationRequirements,
    supplemental: Option<&CostSpec>,
) -> LoweringResult<AbilityKind> {
    let activation = ActivationSpec {
        access,
        timing,
        cost,
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    };
    activation
        .validate(supplemental)
        .map_err(LoweringError::native)?;
    Ok(AbilityKind::Activated { activation })
}

pub(super) fn mana_cost_to_json(cost: ManaCost) -> Value {
    json!({
        "GENERIC": cost.generic,
        "W": cost.colored[0],
        "U": cost.colored[1],
        "B": cost.colored[2],
        "R": cost.colored[3],
        "G": cost.colored[4],
        "C": cost.colored[5],
    })
}

pub(super) fn parse_color_bundle(value: &Value) -> LoweringResult<ManaBundle> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("expected a complete colored mana vector"))?;
    if map.len() != COLOR_KEYS.len() || !COLOR_KEYS.iter().all(|(sym, _)| map.contains_key(*sym)) {
        return Err(LoweringError::native(
            "expected a complete colored mana vector",
        ));
    }
    let mut bundle = [0u32; 6];
    for (symbol, color) in COLOR_KEYS {
        bundle[color.index()] = exact_u32(&map[*symbol], "mana bundle quantity")?;
    }
    Ok(bundle)
}

fn parse_flags(raw: &Map<String, Value>) -> LoweringResult<ActivationFlags> {
    for key in ACTIVATION_BOOL_FLAGS {
        if !raw.contains_key(*key) {
            return Err(LoweringError::native(
                "activation catalog flags must be booleans",
            ));
        }
    }
    Ok(ActivationFlags {
        tap_source: exact_bool(&raw["tap_source"], "tap_source")?,
        sacrifice_source: exact_bool(&raw["sacrifice_source"], "sacrifice_source")?,
        mana_ability: exact_bool(&raw["mana_ability"], "mana_ability")?,
        sorcery_speed: exact_bool(&raw["sorcery_speed"], "sorcery_speed")?,
    })
}

pub(super) fn extract_metadata(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<SourceMeta> {
    for field in SOURCE_FIELDS {
        if !raw.contains_key(*field) {
            return Err(LoweringError::native(
                "activation catalog does not name the bound source ability",
            ));
        }
    }
    let suffix = exact_str(&raw["ability_id"], "ability_id")?;
    if suffix.is_empty() {
        return Err(LoweringError::native(
            "activation catalog does not name the bound source ability",
        ));
    }
    let line_index = exact_u32(&raw["line_index"], "line_index")?;
    let oracle_line = exact_str(&raw["oracle_line"], "oracle_line")?;
    let cost_text = exact_str(&raw["cost_text"], "cost_text")?;
    let effect_text = exact_str(&raw["effect_text"], "effect_text")?;

    let builtin_key = raw.get("builtin_semantic_key").and_then(Value::as_str);
    let mut identity = ability.ability_id == format!("ability:{suffix}")
        || (matches!(
            builtin_key,
            Some("builtin:equip") | Some("builtin:equip-planeswalker")
        ) && ctx.face.is_some_and(|face| face.face_id == "front")
            && ability.ability_id == format!("ability:catalog:front:{suffix}"));

    if !identity && ctx.schema_version >= 6 && builtin_key == Some("builtin:equip")
        && raw.get("target_schema") == Some(&super::equipment::equip_target_schema())
        && let Some(face) = ctx.face
        && face.face_id != "front"
        && ctx.is_current_face(ability)
        && ability.provenance.get("face_id").and_then(Value::as_str) == Some(face.face_id.as_str())
        && line_index.checked_add(1).is_some_and(|line| suffix == format!("ab{line}"))
    {
        identity = ability.ability_id == format!("ability:catalog:{}:{suffix}", face.face_id)
            && ability.key == format!("{}:catalog:{}:ability:{suffix}", ctx.record.oracle_id, face.face_id);
    }

    let is_ab_suffix = suffix
        .strip_prefix("ab")
        .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()));

    if !identity && ctx.schema_version >= 6 {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability)
                && ability
                    .ability_id
                    .starts_with(&format!("ability:granted:{}:", face.face_id))
                && (GRANTED_EQUIP_CAPABILITIES
                    .iter()
                    .all(|cap| ability.has_capability(cap))
                    || (is_ab_suffix && builtin_key == Some(ability.key.as_str())))
            {
                identity = true;
            }
        }
    }

    if !identity
        && ctx.schema_version >= 4
        && matches!(ctx.record.layout.as_str(), "modal_dfc" | "transform")
    {
        if let Some(face) = ctx.face {
            if ctx.is_current_face(ability) && is_ab_suffix {
                let qualified = format!("ability:{suffix}:face:{}", face.face_id);
                let expected_key = format!("{}:{qualified}", ctx.record.oracle_id);
                identity = ability.ability_id == qualified
                    && ability.key == expected_key
                    && builtin_key == Some(ability.key.as_str());
            }
        }
    }

    if !identity {
        return Err(LoweringError::native(
            "activation catalog does not name the bound source ability",
        ));
    }

    Ok(SourceMeta {
        ability_id: suffix.to_string(),
        line_index,
        oracle_line: oracle_line.to_string(),
        cost_text: cost_text.to_string(),
        effect_text: effect_text.to_string(),
    })
}

pub(super) fn describe_unported_catalog_field(raw: &Map<String, Value>) -> Option<&'static str> {
    // Note: `exile_source` is already represented on `ActivationCost` and handled
    // before `catalog_matches`; do not mask the real downstream blocker (e.g.
    // `energy_payment` on Gonti's Aether Heart or `announced_x_symbols`).
    if raw.get("discard_source") == Some(&json!(true)) {
        return Some("discard_source (battlefield discard-self cost is unsupported; ActivationCost.discard_source is HandOwner-only)");
    }
    if raw
        .get("energy_payment")
        .and_then(Value::as_u64)
        .is_some_and(|v| v > 0)
    {
        return Some("energy_payment (missing from ActivationCost)");
    }
    if raw
        .get("ticket_payment")
        .and_then(Value::as_u64)
        .is_some_and(|v| v > 0)
    {
        return Some("ticket_payment (missing from ActivationCost)");
    }
    if raw
        .get("random_discard_payment")
        .and_then(Value::as_u64)
        .is_some_and(|v| v > 0)
    {
        return Some("random_discard_payment (requires schema-v6 battlefield stack activation without conflicting sibling costs)");
    }
    if raw
        .get("mill_library_cost")
        .and_then(Value::as_u64)
        .is_some_and(|v| v > 0)
    {
        return Some("mill_library_cost (missing from ActivationCost)");
    }
    if raw.get("exert_source") == Some(&json!(true)) {
        return Some("exert_source (missing from ActivationCost)");
    }
    if raw.get("discard_hand") == Some(&json!(true)) {
        return Some("discard_hand (missing from ActivationCost)");
    }
    if raw.get("exile_library_top") == Some(&json!(true)) {
        return Some("exile_library_top (missing from ActivationCost)");
    }
    if raw.get("loyalty_x") == Some(&json!(true)) {
        return Some("loyalty_x (missing from ActivationCost)");
    }
    if raw.get("boast") == Some(&json!(true)) {
        return Some("boast (missing from ActivationRequirements)");
    }
    if raw.get("forecast") == Some(&json!(true)) {
        return Some("forecast (missing from ActivationAccess/ActivationRequirements)");
    }
    if raw.get("power_up").is_some_and(|v| !v.is_null()) {
        return Some("power_up (missing from ActivationRequirements)");
    }
    if raw.get("waterbend").is_some_and(|v| !v.is_null()) {
        return Some("waterbend (missing from ActivationCost)");
    }
    if raw
        .get("fractional_life_payment")
        .is_some_and(|v| !v.is_null())
    {
        return Some("fractional_life_payment (missing from ActivationCost)");
    }
    if raw
        .get("source_counter_placement_cost")
        .is_some_and(|v| !v.is_null())
    {
        return Some("source_counter_placement_cost (missing from ActivationRequirements)");
    }
    if raw
        .get("uncompiled_costs")
        .and_then(Value::as_array)
        .is_some_and(|a| !a.is_empty())
    {
        return Some("uncompiled_costs (non-empty uncompiled cost tokens)");
    }
    if raw
        .get("generic_reduction_per_legendary_creature")
        .and_then(Value::as_u64)
        .is_some_and(|v| v > 0)
    {
        return Some(
            "generic_reduction_per_legendary_creature (missing from ActivationRequirements)",
        );
    }
    if raw
        .get("ability_local_mana_reduction")
        .is_some_and(|v| !v.is_null())
    {
        return Some("ability_local_mana_reduction (missing from ActivationRequirements)");
    }
    if let Some(result) = raw.get("fixed_mana_result").and_then(Value::as_object) {
        let kind = result.get("kind").and_then(Value::as_str);
        if !matches!(kind, Some("damage_controller" | "skip_actor_untap"))
            && !(kind == Some("gain_controller_life")
                && raw.get("mana_ability") == Some(&Value::Bool(true))
                && raw.get("fixed_mana_outputs").and_then(Value::as_array).is_some_and(|a| !a.is_empty()))
        {
            return Some(match kind {
                Some("gain_controller_life") => {
                    "fixed_mana_result.gain_controller_life (missing from ActivationResult)"
                }
                Some("exert_mana_source") => {
                    "fixed_mana_result.exert_mana_source (missing from ActivationResult)"
                }
                Some("next_cast_library_access") => {
                    "fixed_mana_result.next_cast_library_access (missing from ActivationResult)"
                }
                Some("double_unspent_mana") => {
                    "fixed_mana_result.double_unspent_mana (missing from ActivationResult)"
                }
                Some("whole_hand_mana_cost") => {
                    "fixed_mana_result.whole_hand_mana_cost (missing from ActivationResult)"
                }
                _ => "fixed_mana_result (missing from ActivationResult)",
            });
        }
    }
    if raw.get("source_hand_return") == Some(&json!(true)) {
        return Some("source_hand_return (missing from ActivationCost)");
    }
    if raw
        .get("variable_colored_reveal_price")
        .is_some_and(|v| !v.is_null())
    {
        return Some("variable_colored_reveal_price (missing from ActivationCost)");
    }
    if raw.get("linked_exile_mana_value") == Some(&json!(true)) {
        return Some("linked_exile_mana_value (missing from ActivationCost)");
    }
    if raw.get("announced_energy_reanimation") == Some(&json!(true)) {
        return Some("announced_energy_reanimation (missing from ActivationCost)");
    }
    if raw.get("source_library_bottom") == Some(&json!(true)) {
        return Some("source_library_bottom (missing from ActivationCost)");
    }
    if raw
        .get("granting_attachment_payment")
        .is_some_and(|v| !v.is_null())
    {
        return Some("granting_attachment_payment (missing from ActivationCost)");
    }
    if raw
        .get("complex_symbols")
        .and_then(Value::as_array)
        .is_some_and(|a| !a.is_empty())
        && raw
            .get("mana_cost_options")
            .is_none_or(|v| v.is_null() || v.as_array().is_some_and(Vec::is_empty))
    {
        return Some("complex_symbols (missing from ActivationCost)");
    }
    None
}

pub(super) const ACTIVATION_PERMISSION_EVENT: &str = "activation.permission";

pub(super) const HANDLER_ACTIVATION_FIXED_PUBLIC: &str = "restriction.activation.fixed-public.v1";

pub(super) const HANDLER_ACTIVATION_CHOSEN_NAME_NONMANA: &str =
    "restriction.activation.chosen-name-nonmana.v1";

pub(super) const CAP_ACTIVATION_FIXED_PUBLIC: &str = "activation.restriction.fixed_public_query";

pub(super) const CAP_ACTIVATION_CHOSEN_NAME_NONMANA: &str =
    "activation.restriction.chosen_name_nonmana";

pub(super) const CAP_ACTIONS_STATIC_PLAYER: &str = "actions.restriction.static_player";

pub(super) const CAP_UNTAP_STEP_STATIC: &str = "untap.step.static_participation";

const FIXED_PUBLIC_BAN_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "event",
    "handler_id",
    "predicate",
    "prevents_untap",
    "schema_version",
    "subject_relation",
];

const FIXED_PUBLIC_BAN_KEYS_WITH_PLAYER: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "event",
    "handler_id",
    "player_restriction",
    "predicate",
    "prevents_untap",
    "schema_version",
    "subject_relation",
];

const CHOSEN_NAME_NONMANA_KEYS: &[&str] = &[
    "ability_scope",
    "event",
    "handler_id",
    "schema_version",
    "source_name_relation",
];

const PLAYER_RESTRICTION_KEYS: &[&str] = &["kind", "schema_version"];

const PREDICATE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const VALID_CARD_TYPES: &[&str] = &[
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "instant",
    "kindred",
    "land",
    "planeswalker",
    "sorcery",
];

/// Closed scope of activated abilities prohibited by an `activation.permission` rule.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanScope {
    All,
    Nonmana,
    NonmanaNonloyalty,
    Loyalty,
    Cycling,
}

impl ActivationBanScope {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "all" => Ok(Self::All),
            "nonmana" => Ok(Self::Nonmana),
            "nonmana_nonloyalty" => Ok(Self::NonmanaNonloyalty),
            "loyalty" => Ok(Self::Loyalty),
            "cycling" => Ok(Self::Cycling),
            other => Err(LoweringError::native(format!(
                "unsupported activation.permission ability_scope {other:?}"
            ))),
        }
    }
}

/// Controller relation checked between the affected source and the ban source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanControllerRelation {
    Any,
    SourceOpponents,
}

impl ActivationBanControllerRelation {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "any" => Ok(Self::Any),
            "source_opponents" => Ok(Self::SourceOpponents),
            other => Err(LoweringError::native(format!(
                "unsupported activation.permission controller_relation {other:?}"
            ))),
        }
    }
}

/// Subject relation selecting which activated ability source or actor is restricted.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanSubjectRelation {
    Query,
    EnchantedObject,
    EnchantedPlayer,
    Actor,
    CyclingPlayers,
    ChosenName,
}

impl ActivationBanSubjectRelation {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "query" => Ok(Self::Query),
            "enchanted_object" => Ok(Self::EnchantedObject),
            "enchanted_player" => Ok(Self::EnchantedPlayer),
            "actor" => Ok(Self::Actor),
            "cycling_players" => Ok(Self::CyclingPlayers),
            "chosen_name" => Ok(Self::ChosenName),
            other => Err(LoweringError::native(format!(
                "unsupported activation.permission subject_relation {other:?}"
            ))),
        }
    }
}

/// Closed player-turn restriction attached to `restriction.activation.fixed-public.v1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanPlayerRestriction {
    SourceTurnOpponents,
    ActorOtherTurn,
}

impl ActivationBanSpec {
    pub(crate) fn bans_opponent_permanent_activations(&self) -> bool {
        self.scope == ActivationBanScope::All
            && self.subject_relation == ActivationBanSubjectRelation::Query
            && self.controller_relation == ActivationBanControllerRelation::SourceOpponents
            && self.player_restriction == Some(ActivationBanPlayerRestriction::SourceTurnOpponents)
            && self.predicate_types_any == ["artifact", "creature", "enchantment"]
            && self.predicate_zones == ["battlefield"]
            && !self.prevents_untap
    }
}

impl ActivationBanPlayerRestriction {
    fn parse(value: &Value) -> LoweringResult<Self> {
        let map = value.as_object().ok_or_else(|| {
            LoweringError::native("activation.permission player_restriction must be an object")
        })?;
        check_exact_keys(map, PLAYER_RESTRICTION_KEYS, "player_restriction")?;
        if !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
            return Err(LoweringError::native(
                "activation.permission player_restriction requires schema_version == 1",
            ));
        }
        match exact_str(
            map.get("kind").unwrap_or(&Value::Null),
            "player_restriction.kind",
        )? {
            "source_turn_opponents" => Ok(Self::SourceTurnOpponents),
            "actor_other_turn" => Ok(Self::ActorOtherTurn),
            other => Err(LoweringError::native(format!(
                "unsupported activation.permission player_restriction.kind {other:?}"
            ))),
        }
    }
}

/// Typed static activation prohibition lowered from `event == "activation.permission"`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ActivationBanSpec {
    pub scope: ActivationBanScope,
    pub controller_relation: ActivationBanControllerRelation,
    pub subject_relation: ActivationBanSubjectRelation,
    pub predicate_types_any: Vec<String>,
    pub predicate_zones: Vec<String>,
    pub prevents_untap: bool,
    pub player_restriction: Option<ActivationBanPlayerRestriction>,
}

fn check_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|key| map.contains_key(*key)) {
        return Err(LoweringError::native(format!(
            "activation.permission {label} has unexpected keys"
        )));
    }
    Ok(())
}

fn require_capability(ability: &AbilityIR, capability: &str, handler: &str) -> LoweringResult<()> {
    if !ability
        .capability_dependencies
        .iter()
        .any(|dep| dep == capability)
    {
        return Err(LoweringError::native(format!(
            "{handler} requires capability {capability:?}"
        )));
    }
    Ok(())
}

fn require_empty_array(map: &Map<String, Value>, key: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Array(items)) if items.is_empty() => Ok(()),
        _ => Err(LoweringError::native(format!(
            "activation.permission predicate.{key} must be an empty array"
        ))),
    }
}

fn require_null_field(map: &Map<String, Value>, key: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        _ => Err(LoweringError::native(format!(
            "activation.permission predicate.{key} must be null"
        ))),
    }
}

fn parse_public_predicate(
    value: &Value,
    scope: ActivationBanScope,
    subject: ActivationBanSubjectRelation,
) -> LoweringResult<(Vec<String>, Vec<String>)> {
    let map = value.as_object().ok_or_else(|| {
        LoweringError::native("activation.permission predicate must be an object")
    })?;
    check_exact_keys(map, PREDICATE_KEYS, "predicate")?;
    for key in [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
    ] {
        require_empty_array(map, key)?;
    }
    for key in [
        "controller",
        "exclude_ref",
        "known_to_actor",
        "owner",
        "tapped",
        "token",
    ] {
        require_null_field(map, key)?;
    }
    if map.get("include_phased_out") != Some(&Value::Bool(false)) {
        return Err(LoweringError::native(
            "activation.permission predicate.include_phased_out must be false",
        ));
    }
    // An exact single required type is equivalent to an any-of singleton.
    let loyalty_planeswalker = scope == ActivationBanScope::Loyalty
        && subject == ActivationBanSubjectRelation::Query
        && map.get("types_all") == Some(&json!(["planeswalker"]));
    if !loyalty_planeswalker {
        require_empty_array(map, "types_all")?;
    }
    let mut types_any = map
        .get("types_any")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("activation.permission predicate.types_any must be an array")
        })?
        .iter()
        .map(|entry| {
            let ty = exact_str(entry, "predicate.types_any[]")?;
            if !VALID_CARD_TYPES.contains(&ty) {
                return Err(LoweringError::native(format!(
                    "unsupported activation.permission card type {ty:?}"
                )));
            }
            Ok(ty.to_string())
        })
        .collect::<LoweringResult<Vec<_>>>()?;
    if loyalty_planeswalker {
        require_empty_array(map, "types_any")?;
        types_any.push("planeswalker".into());
    }
    let zones = map
        .get("zones")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("activation.permission predicate.zones must be an array")
        })?
        .iter()
        .map(|entry| {
            let zone = exact_str(entry, "predicate.zones[]")?;
            if zone != "battlefield" {
                return Err(LoweringError::native(format!(
                    "unsupported activation.permission zone {zone:?}"
                )));
            }
            Ok(zone.to_string())
        })
        .collect::<LoweringResult<Vec<_>>>()?;
    Ok((types_any, zones))
}

/// Lower a schema-v6 `activation.permission` static prohibition handler envelope.
///
/// Returns `Ok(None)` when `ability.event` is not `"activation.permission"`.
pub fn parse_activation_permission_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ActivationBanSpec>> {
    if ability.event != ACTIVATION_PERMISSION_EVENT {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "activation.permission requires schema-v6",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "activation.permission requires a battlefield static ability",
        ));
    }
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "activation.permission requires exactly one handler",
        ));
    }
    let map = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("activation.permission handler must be an object")
    })?;
    if exact_str(map.get("event").unwrap_or(&Value::Null), "event")? != ACTIVATION_PERMISSION_EVENT
    {
        return Err(LoweringError::native(
            "activation.permission handler event mismatch",
        ));
    }
    if !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
        return Err(LoweringError::native(
            "activation.permission handler requires schema_version == 1",
        ));
    }
    let hid = exact_str(map.get("handler_id").unwrap_or(&Value::Null), "handler_id")?;
    match hid {
        HANDLER_ACTIVATION_FIXED_PUBLIC => {
            require_capability(ability, CAP_ACTIVATION_FIXED_PUBLIC, hid)?;
            let has_player = map.contains_key("player_restriction");
            let expected_keys = if has_player {
                FIXED_PUBLIC_BAN_KEYS_WITH_PLAYER
            } else {
                FIXED_PUBLIC_BAN_KEYS
            };
            check_exact_keys(map, expected_keys, hid)?;
            let scope = ActivationBanScope::parse(exact_str(
                map.get("ability_scope").unwrap_or(&Value::Null),
                "ability_scope",
            )?)?;
            let controller_relation = ActivationBanControllerRelation::parse(exact_str(
                map.get("controller_relation").unwrap_or(&Value::Null),
                "controller_relation",
            )?)?;
            let subject_relation = ActivationBanSubjectRelation::parse(exact_str(
                map.get("subject_relation").unwrap_or(&Value::Null),
                "subject_relation",
            )?)?;
            let prevents_untap = exact_bool(
                map.get("prevents_untap").unwrap_or(&Value::Null),
                "prevents_untap",
            )?;
            if prevents_untap {
                require_capability(ability, CAP_UNTAP_STEP_STATIC, hid)?;
            }
            let player_restriction = if let Some(raw) = map.get("player_restriction") {
                require_capability(ability, CAP_ACTIONS_STATIC_PLAYER, hid)?;
                Some(ActivationBanPlayerRestriction::parse(raw)?)
            } else {
                None
            };
            let (predicate_types_any, predicate_zones) =
                parse_public_predicate(
                    map.get("predicate").unwrap_or(&Value::Null), scope, subject_relation,
                )?;
            if subject_relation == ActivationBanSubjectRelation::Query
                && (predicate_types_any.is_empty() || predicate_zones.is_empty())
            {
                return Err(LoweringError::native(
                    "activation.permission query subject requires non-empty types_any and zones",
                ));
            }
            Ok(Some(ActivationBanSpec {
                scope,
                controller_relation,
                subject_relation,
                predicate_types_any,
                predicate_zones,
                prevents_untap,
                player_restriction,
            }))
        }
        HANDLER_ACTIVATION_CHOSEN_NAME_NONMANA => {
            require_capability(ability, CAP_ACTIVATION_CHOSEN_NAME_NONMANA, hid)?;
            check_exact_keys(map, CHOSEN_NAME_NONMANA_KEYS, hid)?;
            let scope = ActivationBanScope::parse(exact_str(
                map.get("ability_scope").unwrap_or(&Value::Null),
                "ability_scope",
            )?)?;
            if scope != ActivationBanScope::Nonmana {
                return Err(LoweringError::native(
                    "restriction.activation.chosen-name-nonmana.v1 requires ability_scope == \"nonmana\"",
                ));
            }
            if exact_str(
                map.get("source_name_relation").unwrap_or(&Value::Null),
                "source_name_relation",
            )? != "chosen_name"
            {
                return Err(LoweringError::native(
                    "restriction.activation.chosen-name-nonmana.v1 requires source_name_relation == \"chosen_name\"",
                ));
            }
            Ok(Some(ActivationBanSpec {
                scope: ActivationBanScope::Nonmana,
                controller_relation: ActivationBanControllerRelation::Any,
                subject_relation: ActivationBanSubjectRelation::ChosenName,
                predicate_types_any: Vec::new(),
                predicate_zones: Vec::new(),
                prevents_untap: false,
                player_restriction: None,
            }))
        }
        other => Err(LoweringError::native(format!(
            "unsupported activation.permission handler_id {other:?}"
        ))),
    }
}
