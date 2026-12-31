//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_cost_channel_level;`
//! 2. In `lowering/activations.rs`:
//!      - `random_discard_payment` cost field inside `activation.catalog.pinned.v1`
//!        (`lower_activation_catalog_cost` / `lower_activation`):
//!          When `ctx.schema_version >= 6` and `costs` or `handler.ability` contains
//!          `"random_discard_payment"`, call:
//!            `super::w8_cost_channel_level::parse_random_discard_catalog_handler(ctx.schema_version, costs_obj, handler_obj)`
//!          (requires `CostSpec` random-discard payment field and runtime random-discard execution).
//!      - Channel / Transmute hand activation (`zones == ["hand"]`, `discard_source == true`):
//!          When `ctx.schema_version >= 6`, dispatch to:
//!            `super::w8_cost_channel_level::parse_channel_hand_activation(ctx.schema_version, costs_obj, handler_obj)`
//!          (requires nonzero mana or nonzero `life_payment`; zero-cost hand discards like
//!          *Faerie Macabre* fail closed here unless given a dedicated path).
//!      - Scavenge (`ability.activated.fixed-counter-keyword.v1` + `activation.catalog.pinned.v1`,
//!        currently surfaced as `Level up activation catalog retains an unported field`):
//!          When `ctx.schema_version >= 6`, dispatch to:
//!            `super::w8_cost_channel_level::parse_scavenge_activation_catalog(ctx.schema_version, fixed_handler_obj, catalog_handler_obj)`
//!      - Granted Equip activation (`builtin_semantic_key == "builtin:equip"`,
//!        `ability:granted:*` on tokens/quoted objects):
//!          When `ctx.schema_version >= 6`, dispatch to:
//!            `super::w8_cost_channel_level::parse_granted_equip_activation(ctx.schema_version, costs_obj, effect_node_obj, handler_obj)`
//! 3. In `lowering/cast_permissions.rs`:
//!      - `"casting.morph.fixed-nonmana.v1"` (`event: "morph.action"`):
//!          When `ctx.schema_version >= 6`, dispatch to:
//!            `super::w8_cost_channel_level::parse_nonmana_morph_handler(ctx.schema_version, handler_obj)`
//!          (requires nonmana additional-cost field on `CastPermission::Morph`).
//! 4. In `lowering/mod.rs` / `lowering/static_rules` envelope dispatch:
//!      - `event: "deck.construction"` (`deck.construction.copy-limit.v1` and
//!        `deck.construction.designated.v1`):
//!          When `ctx.schema_version >= 6`, dispatch to:
//!            `super::w8_cost_channel_level::parse_deck_construction_handler(ctx.schema_version, handler_obj)`
//!          (requires deck-construction rule carrier on `CardDefinition`).
//! 5. In `artifacts/cost.rs`, `artifacts/cast_permission.rs`, `artifacts/activation.rs`:
//!      - Add v6-gated typed fields to store the parsed specs once runtime semantics
//!        are wired for each family.
//!
//! Wave 8I additive zero-compile submodule covering six families mined from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//! 1. `random_discard_payment` (14 commander-legal cards; counts 1 or 2)
//! 2. `Channel hand activation` (15 cards: 14 Transmute + 1 zero-cost outlier *Faerie Macabre*)
//! 3. `Level up activation catalog` / Scavenge (12 commander-legal cards)
//! 4. `Nonmana Morph` (10 commander-legal cards: discard, return, reveal, life)
//! 5. `Granted Equip activation` (10 cards, 9 commander-legal; `builtin:equip` on tokens/quotes)
//! 6. `deck.construction` (21 commander-legal cards: 13 copy-limit + 8 designated)
//!
//! Zero shortcuts, zero no-ops, zero `todo!()`/`unimplemented!()`, zero card-name dispatch.
//! Strict `#[serde(deny_unknown_fields)]` on every typed spec and explicit `schema_version >= 6`
//! gating on every public parser entrypoint.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::ManaCost;

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const CATALOG_PINNED_HANDLER_ID: &str = "activation.catalog.pinned.v1";
pub const FIXED_COUNTER_KEYWORD_HANDLER_ID: &str = "ability.activated.fixed-counter-keyword.v1";
pub const NONMANA_MORPH_HANDLER_ID: &str = "casting.morph.fixed-nonmana.v1";
pub const DECK_COPY_LIMIT_HANDLER_ID: &str = "deck.construction.copy-limit.v1";
pub const DECK_DESIGNATED_HANDLER_ID: &str = "deck.construction.designated.v1";
pub const BUILTIN_EQUIP_SEMANTIC_KEY: &str = "builtin:equip";

const MANA_KEYS: [&str; 7] = ["B", "C", "G", "GENERIC", "R", "U", "W"];

const CATALOG_ABILITY_BASE_KEYS: [&str; 32] = [
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_spend_restriction",
    "oracle_line",
    "sacrifice_source",
    "schema_version",
    "sorcery_speed",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
];

const CATALOG_ABILITY_RANDOM_DISCARD_KEYS: [&str; 33] = [
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_spend_restriction",
    "oracle_line",
    "random_discard_payment",
    "sacrifice_source",
    "schema_version",
    "sorcery_speed",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
];

const CATALOG_HANDLER_KEYS: [&str; 4] = ["ability", "event", "handler_id", "schema_version"];
const CATALOG_HANDLER_RCCP_KEYS: [&str; 5] = [
    "ability",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];
const FIXED_COUNTER_KEYWORD_ABILITY_KEYS: [&str; 7] = [
    "ability_id",
    "amount",
    "cost_text",
    "line_index",
    "mana_cost",
    "mechanic",
    "oracle_line",
];
const EQUIP_ATTACH_EFFECT_KEYS: [&str; 4] = ["attachment_kind", "op", "source", "target"];
const EQUIP_TARGET_SCHEMA_KEYS: [&str; 5] =
    ["categories", "controller", "count", "creature", "zones"];
const SCAVENGE_TARGET_SCHEMA_KEYS: [&str; 4] = ["categories", "count", "types_any", "zones"];

const NONMANA_MORPH_HANDLER_KEYS: [&str; 5] = [
    "event",
    "handler_id",
    "morph",
    "requires_complete_card_program",
    "schema_version",
];
const NONMANA_MORPH_PAYLOAD_KEYS: [&str; 3] = ["nonmana_cost", "requirements", "schema_version"];
const NONMANA_MORPH_COST_KEYS: [&str; 5] =
    ["color", "count", "kind", "schema_version", "subtype"];

const DECK_CONSTRUCTION_HANDLER_KEYS: [&str; 4] =
    ["event", "fragment", "handler_id", "schema_version"];
const DECK_FRAGMENT_KEYS: [&str; 2] = ["kind", "value"];
const DECK_COPY_LIMIT_VALUE_KEYS: [&str; 2] = ["card_name", "maximum"];
const DECK_DESIGNATED_VALUE_KEYS: [&str; 1] = ["grant"];

// ---------------------------------------------------------------------------
// Strict validation helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected key \"{key}\"")));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(err(format!("{label} is missing required key \"{key}\"")));
        }
    }
    Ok(())
}

fn req_obj<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    map.get(key)
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{label}.{key} must be a JSON object")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn req_nonempty_str<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let s = req_str(map, key, label)?;
    if s.trim().is_empty() {
        return Err(err(format!("{label}.{key} must be a non-empty string")));
    }
    Ok(s)
}

fn req_opt_nonempty_str(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) if !s.trim().is_empty() => Ok(Some(s.clone())),
        Some(Value::String(_)) => Err(err(format!("{label}.{key} must not be empty when present"))),
        Some(_) => Err(err(format!("{label}.{key} must be a string or null"))),
        None => Err(err(format!("{label} is missing required key \"{key}\""))),
    }
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn req_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("{label}.{key} must be a non-negative integer")))?;
    u32::try_from(raw).map_err(|_| err(format!("{label}.{key} overflows u32: {raw}")))
}

fn req_pos_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let v = req_u32(map, key, label)?;
    if v == 0 {
        return Err(err(format!("{label}.{key} must be > 0")));
    }
    Ok(v)
}

fn req_opt_pos_u32(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<u32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Number(n)) => {
            let raw = n
                .as_u64()
                .ok_or_else(|| err(format!("{label}.{key} must be a positive integer or null")))?;
            let v = u32::try_from(raw)
                .map_err(|_| err(format!("{label}.{key} overflows u32: {raw}")))?;
            if v == 0 {
                return Err(err(format!("{label}.{key} must be >= 1 when non-null")));
            }
            Ok(Some(v))
        }
        Some(_) => Err(err(format!("{label}.{key} must be a positive integer or null"))),
        None => Err(err(format!("{label} is missing required key \"{key}\""))),
    }
}

fn req_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("{label}.{key} must be a non-negative integer")))?;
    u16::try_from(raw).map_err(|_| err(format!("{label}.{key} overflows u16: {raw}")))
}

fn req_single_str_array(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<()> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| err(format!("{label}.{key} must be an array")))?;
    if arr.len() != 1 || arr[0].as_str() != Some(expected) {
        return Err(err(format!("{label}.{key} must be [\"{expected}\"]")));
    }
    Ok(())
}

fn req_empty_array(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| err(format!("{label}.{key} must be an array")))?;
    if !arr.is_empty() {
        return Err(err(format!("{label}.{key} must be empty")));
    }
    Ok(())
}

fn parse_mana_map(map: &Map<String, Value>, label: &str) -> LoweringResult<ManaCost> {
    expect_exact_keys(map, &MANA_KEYS, label)?;
    Ok(ManaCost {
        generic: req_u16(map, "GENERIC", label)?,
        colored: [
            req_u16(map, "W", label)?,
            req_u16(map, "U", label)?,
            req_u16(map, "B", label)?,
            req_u16(map, "R", label)?,
            req_u16(map, "G", label)?,
            req_u16(map, "C", label)?,
        ],
    })
}

fn mana_is_nonzero(mana: ManaCost) -> bool {
    mana.generic != 0 || mana.colored.iter().any(|&c| c != 0)
}

fn validate_no_unported_catalog_flags(
    ability: &Map<String, Value>,
    label: &str,
) -> LoweringResult<()> {
    req_empty_array(ability, "activation_conditions", label)?;
    req_empty_array(ability, "choices", label)?;
    req_empty_array(ability, "complex_symbols", label)?;
    req_empty_array(ability, "fixed_mana_outputs", label)?;
    req_empty_array(ability, "library_search_types", label)?;
    req_empty_array(ability, "uncompiled_costs", label)?;
    if req_u32(ability, "energy_payment", label)? != 0 {
        return Err(err(format!("{label}.energy_payment must be 0")));
    }
    if req_u32(ability, "generic_reduction_per_legendary_creature", label)? != 0 {
        return Err(err(format!(
            "{label}.generic_reduction_per_legendary_creature must be 0"
        )));
    }
    if req_bool(ability, "mana_ability", label)? {
        return Err(err(format!("{label}.mana_ability must be false")));
    }
    if req_bool(ability, "untap_source", label)? {
        return Err(err(format!("{label}.untap_source must be false")));
    }
    for nullable in [
        "activation_limit",
        "color_set_mana_output",
        "crew_threshold",
        "dynamic_mana_output",
        "loyalty_delta",
        "mana_spend_restriction",
    ] {
        if ability.get(nullable) != Some(&Value::Null) {
            return Err(err(format!("{label}.{nullable} must be null")));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. random_discard_payment (14 commander-legal cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RandomDiscardPaymentSpec {
    pub ability_id: String,
    pub count: u32,
    pub mana: ManaCost,
    pub tap_source: bool,
    pub sacrifice_source: bool,
}

pub fn parse_random_discard_catalog_handler(
    schema_version: u16,
    costs: &Map<String, Value>,
    handler: &Map<String, Value>,
) -> LoweringResult<RandomDiscardPaymentSpec> {
    require_v6(schema_version, "random_discard_payment")?;
    let handler_label = "random_discard_payment.handler";
    if handler.contains_key("requires_complete_card_program") {
        expect_exact_keys(handler, &CATALOG_HANDLER_RCCP_KEYS, handler_label)?;
        let _ = req_bool(handler, "requires_complete_card_program", handler_label)?;
    } else {
        expect_exact_keys(handler, &CATALOG_HANDLER_KEYS, handler_label)?;
    }
    if req_str(handler, "event", handler_label)? != "activate" {
        return Err(err("random_discard_payment handler event must be \"activate\""));
    }
    if req_str(handler, "handler_id", handler_label)? != CATALOG_PINNED_HANDLER_ID {
        return Err(err(format!(
            "random_discard_payment handler_id must be \"{CATALOG_PINNED_HANDLER_ID}\""
        )));
    }
    if req_u16(handler, "schema_version", handler_label)? != 1 {
        return Err(err("random_discard_payment handler schema_version must be 1"));
    }

    let ability = req_obj(handler, "ability", handler_label)?;
    let ab_label = "random_discard_payment.handler.ability";
    expect_exact_keys(ability, &CATALOG_ABILITY_RANDOM_DISCARD_KEYS, ab_label)?;
    if req_u16(ability, "schema_version", ab_label)? != 1 {
        return Err(err("random_discard_payment ability schema_version must be 1"));
    }

    let count_from_costs = req_pos_u32(costs, "random_discard_payment", "random_discard_payment.costs")?;
    let count_from_handler = req_pos_u32(ability, "random_discard_payment", ab_label)?;
    if count_from_costs != count_from_handler {
        return Err(err(format!(
            "random_discard_payment mismatch between costs ({count_from_costs}) and handler ({count_from_handler})"
        )));
    }

    let mana = parse_mana_map(req_obj(ability, "mana", ab_label)?, "random_discard_payment.mana")?;
    let costs_mana = parse_mana_map(req_obj(costs, "mana", "random_discard_payment.costs")?, "random_discard_payment.costs.mana")?;
    if mana != costs_mana {
        return Err(err("random_discard_payment mana mismatch between costs and handler"));
    }

    let tap_source = req_bool(ability, "tap_source", ab_label)?;
    let sacrifice_source = req_bool(ability, "sacrifice_source", ab_label)?;
    if req_bool(ability, "discard_source", ab_label)? || req_bool(ability, "exile_source", ab_label)? {
        return Err(err("random_discard_payment cannot also discard_source or exile_source"));
    }
    validate_no_unported_catalog_flags(ability, ab_label)?;

    Ok(RandomDiscardPaymentSpec {
        ability_id: req_nonempty_str(ability, "ability_id", ab_label)?.to_owned(),
        count: count_from_handler,
        mana,
        tap_source,
        sacrifice_source,
    })
}

// ---------------------------------------------------------------------------
// 2. Channel / Transmute hand activation (14 Transmute + 1 zero-cost outlier)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChannelHandActivationSpec {
    pub ability_id: String,
    pub mana: ManaCost,
    pub life_payment: u32,
    pub sorcery_speed: bool,
    pub requires_complete_card_program: bool,
    pub cost_text: String,
    pub effect_text: String,
}

pub fn parse_channel_hand_activation(
    schema_version: u16,
    costs: &Map<String, Value>,
    handler: &Map<String, Value>,
) -> LoweringResult<ChannelHandActivationSpec> {
    require_v6(schema_version, "channel_hand_activation")?;
    let handler_label = "channel_hand_activation.handler";
    let requires_complete_card_program = if handler.contains_key("requires_complete_card_program") {
        expect_exact_keys(handler, &CATALOG_HANDLER_RCCP_KEYS, handler_label)?;
        req_bool(handler, "requires_complete_card_program", handler_label)?
    } else {
        expect_exact_keys(handler, &CATALOG_HANDLER_KEYS, handler_label)?;
        false
    };
    if req_str(handler, "event", handler_label)? != "activate" {
        return Err(err("channel_hand_activation event must be \"activate\""));
    }
    if req_str(handler, "handler_id", handler_label)? != CATALOG_PINNED_HANDLER_ID {
        return Err(err(format!(
            "channel_hand_activation handler_id must be \"{CATALOG_PINNED_HANDLER_ID}\""
        )));
    }
    if req_u16(handler, "schema_version", handler_label)? != 1 {
        return Err(err("channel_hand_activation handler schema_version must be 1"));
    }

    let ability = req_obj(handler, "ability", handler_label)?;
    let ab_label = "channel_hand_activation.handler.ability";
    expect_exact_keys(ability, &CATALOG_ABILITY_BASE_KEYS, ab_label)?;
    if req_u16(ability, "schema_version", ab_label)? != 1 {
        return Err(err("channel_hand_activation ability schema_version must be 1"));
    }
    req_single_str_array(ability, "zones", "hand", ab_label)?;
    if !req_bool(ability, "discard_source", ab_label)? || !req_bool(costs, "discard_source", "channel_hand_activation.costs")? {
        return Err(err("channel_hand_activation requires discard_source = true in costs and handler"));
    }
    if req_bool(ability, "tap_source", ab_label)?
        || req_bool(ability, "sacrifice_source", ab_label)?
        || req_bool(ability, "exile_source", ab_label)?
    {
        return Err(err("channel_hand_activation forbids tap_source, sacrifice_source, and exile_source"));
    }
    validate_no_unported_catalog_flags(ability, ab_label)?;

    let mana = parse_mana_map(req_obj(ability, "mana", ab_label)?, "channel_hand_activation.mana")?;
    let costs_mana = parse_mana_map(req_obj(costs, "mana", "channel_hand_activation.costs")?, "channel_hand_activation.costs.mana")?;
    if mana != costs_mana {
        return Err(err("channel_hand_activation mana mismatch between costs and handler"));
    }
    let life_payment = req_u32(ability, "life_payment", ab_label)?;
    let costs_life = req_u32(costs, "life_payment", "channel_hand_activation.costs")?;
    if life_payment != costs_life {
        return Err(err("channel_hand_activation life_payment mismatch between costs and handler"));
    }
    if !mana_is_nonzero(mana) && life_payment == 0 {
        return Err(err(
            "Channel hand activation requires schema-v6 hand discard and nonzero mana or life cost",
        ));
    }

    Ok(ChannelHandActivationSpec {
        ability_id: req_nonempty_str(ability, "ability_id", ab_label)?.to_owned(),
        mana,
        life_payment,
        sorcery_speed: req_bool(ability, "sorcery_speed", ab_label)?,
        requires_complete_card_program,
        cost_text: req_nonempty_str(ability, "cost_text", ab_label)?.to_owned(),
        effect_text: req_nonempty_str(ability, "effect_text", ab_label)?.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// 3. Level up activation catalog / Scavenge (12 commander-legal cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScavengeCatalogSpec {
    pub ability_id: String,
    pub amount: u32,
    pub mana: ManaCost,
    pub cost_text: String,
    pub oracle_line: String,
    pub sorcery_speed: bool,
}

pub fn parse_scavenge_activation_catalog(
    schema_version: u16,
    fixed_handler: &Map<String, Value>,
    catalog_handler: &Map<String, Value>,
) -> LoweringResult<ScavengeCatalogSpec> {
    require_v6(schema_version, "scavenge_activation_catalog")?;

    let fixed_label = "scavenge.fixed_handler";
    expect_exact_keys(fixed_handler, &CATALOG_HANDLER_KEYS, fixed_label)?;
    if req_str(fixed_handler, "event", fixed_label)? != "activate" {
        return Err(err("scavenge fixed handler event must be \"activate\""));
    }
    if req_str(fixed_handler, "handler_id", fixed_label)? != FIXED_COUNTER_KEYWORD_HANDLER_ID {
        return Err(err(format!(
            "scavenge fixed handler_id must be \"{FIXED_COUNTER_KEYWORD_HANDLER_ID}\""
        )));
    }
    if req_u16(fixed_handler, "schema_version", fixed_label)? != 1 {
        return Err(err("scavenge fixed handler schema_version must be 1"));
    }
    let fixed_ab = req_obj(fixed_handler, "ability", fixed_label)?;
    let fixed_ab_label = "scavenge.fixed_handler.ability";
    expect_exact_keys(fixed_ab, &FIXED_COUNTER_KEYWORD_ABILITY_KEYS, fixed_ab_label)?;
    if req_str(fixed_ab, "mechanic", fixed_ab_label)? != "scavenge" {
        return Err(err("scavenge fixed handler mechanic must be \"scavenge\""));
    }
    let amount = req_pos_u32(fixed_ab, "amount", fixed_ab_label)?;
    let fixed_mana = parse_mana_map(req_obj(fixed_ab, "mana_cost", fixed_ab_label)?, "scavenge.fixed.mana_cost")?;
    let fixed_id = req_nonempty_str(fixed_ab, "ability_id", fixed_ab_label)?;
    let fixed_line = req_u32(fixed_ab, "line_index", fixed_ab_label)?;
    let fixed_cost_text = req_nonempty_str(fixed_ab, "cost_text", fixed_ab_label)?;
    let fixed_oracle = req_nonempty_str(fixed_ab, "oracle_line", fixed_ab_label)?;

    let cat_label = "scavenge.catalog_handler";
    expect_exact_keys(catalog_handler, &CATALOG_HANDLER_KEYS, cat_label)?;
    if req_str(catalog_handler, "event", cat_label)? != "activate" {
        return Err(err("scavenge catalog handler event must be \"activate\""));
    }
    if req_str(catalog_handler, "handler_id", cat_label)? != CATALOG_PINNED_HANDLER_ID {
        return Err(err(format!(
            "scavenge catalog handler_id must be \"{CATALOG_PINNED_HANDLER_ID}\""
        )));
    }
    if req_u16(catalog_handler, "schema_version", cat_label)? != 1 {
        return Err(err("scavenge catalog handler schema_version must be 1"));
    }
    let cat_ab = req_obj(catalog_handler, "ability", cat_label)?;
    let cat_ab_label = "scavenge.catalog_handler.ability";
    expect_exact_keys(cat_ab, &CATALOG_ABILITY_BASE_KEYS, cat_ab_label)?;
    if req_u16(cat_ab, "schema_version", cat_ab_label)? != 1 {
        return Err(err("scavenge catalog ability schema_version must be 1"));
    }
    if req_nonempty_str(cat_ab, "ability_id", cat_ab_label)? != fixed_id
        || req_u32(cat_ab, "line_index", cat_ab_label)? != fixed_line
        || req_nonempty_str(cat_ab, "oracle_line", cat_ab_label)? != fixed_oracle
    {
        return Err(err("scavenge paired handlers disagree on ability identity or oracle_line"));
    }
    let cat_mana = parse_mana_map(req_obj(cat_ab, "mana", cat_ab_label)?, "scavenge.catalog.mana")?;
    if cat_mana != fixed_mana {
        return Err(err("scavenge paired handlers disagree on mana cost"));
    }
    req_single_str_array(cat_ab, "zones", "graveyard", cat_ab_label)?;
    if !req_bool(cat_ab, "exile_source", cat_ab_label)? {
        return Err(err("scavenge requires exile_source = true"));
    }
    if !req_bool(cat_ab, "sorcery_speed", cat_ab_label)? {
        return Err(err("scavenge requires sorcery_speed = true"));
    }
    if req_bool(cat_ab, "discard_source", cat_ab_label)?
        || req_bool(cat_ab, "tap_source", cat_ab_label)?
        || req_bool(cat_ab, "sacrifice_source", cat_ab_label)?
    {
        return Err(err("scavenge forbids discard_source, tap_source, and sacrifice_source"));
    }
    if req_u32(cat_ab, "life_payment", cat_ab_label)? != 0 {
        return Err(err("scavenge requires life_payment == 0"));
    }
    validate_no_unported_catalog_flags(cat_ab, cat_ab_label)?;

    let target = req_obj(cat_ab, "target_schema", cat_ab_label)?;
    let tgt_label = "scavenge.catalog.target_schema";
    expect_exact_keys(target, &SCAVENGE_TARGET_SCHEMA_KEYS, tgt_label)?;
    req_single_str_array(target, "categories", "permanent", tgt_label)?;
    req_single_str_array(target, "types_any", "creature", tgt_label)?;
    req_single_str_array(target, "zones", "battlefield", tgt_label)?;
    if req_u32(target, "count", tgt_label)? != 1 {
        return Err(err("scavenge target_schema.count must be 1"));
    }

    Ok(ScavengeCatalogSpec {
        ability_id: fixed_id.to_owned(),
        amount,
        mana: cat_mana,
        cost_text: fixed_cost_text.to_owned(),
        oracle_line: fixed_oracle.to_owned(),
        sorcery_speed: true,
    })
}

// ---------------------------------------------------------------------------
// 4. Nonmana Morph (10 commander-legal cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum MorphNonmanaCostKind {
    Discard,
    Return,
    Reveal,
    Life,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorphNonmanaCostSpec {
    pub kind: MorphNonmanaCostKind,
    pub count: u32,
    pub color: Option<String>,
    pub subtype: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NonmanaMorphHandlerSpec {
    pub morph_schema_version: u16,
    pub nonmana_cost: MorphNonmanaCostSpec,
}

pub fn parse_nonmana_morph_handler(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<NonmanaMorphHandlerSpec> {
    require_v6(schema_version, "nonmana_morph")?;
    let label = "nonmana_morph.handler";
    expect_exact_keys(handler, &NONMANA_MORPH_HANDLER_KEYS, label)?;
    if req_str(handler, "event", label)? != "morph.action" {
        return Err(err("nonmana_morph event must be \"morph.action\""));
    }
    if req_str(handler, "handler_id", label)? != NONMANA_MORPH_HANDLER_ID {
        return Err(err(format!(
            "nonmana_morph handler_id must be \"{NONMANA_MORPH_HANDLER_ID}\""
        )));
    }
    if req_u16(handler, "schema_version", label)? != 1 {
        return Err(err("nonmana_morph handler schema_version must be 1"));
    }
    if !req_bool(handler, "requires_complete_card_program", label)? {
        return Err(err("nonmana_morph requires_complete_card_program must be true"));
    }

    let morph = req_obj(handler, "morph", label)?;
    let morph_label = "nonmana_morph.morph";
    expect_exact_keys(morph, &NONMANA_MORPH_PAYLOAD_KEYS, morph_label)?;
    let morph_schema_version = req_u16(morph, "schema_version", morph_label)?;
    if morph_schema_version != 3 {
        return Err(err(format!(
            "nonmana_morph morph.schema_version must be 3, got {morph_schema_version}"
        )));
    }
    let requirements = parse_mana_map(req_obj(morph, "requirements", morph_label)?, "nonmana_morph.requirements")?;
    if mana_is_nonzero(requirements) {
        return Err(err("nonmana_morph requires zeroed mana requirements map"));
    }

    let cost = req_obj(morph, "nonmana_cost", morph_label)?;
    let cost_label = "nonmana_morph.morph.nonmana_cost";
    expect_exact_keys(cost, &NONMANA_MORPH_COST_KEYS, cost_label)?;
    if req_u16(cost, "schema_version", cost_label)? != 1 {
        return Err(err("nonmana_morph nonmana_cost.schema_version must be 1"));
    }
    let count = req_pos_u32(cost, "count", cost_label)?;
    let color = req_opt_nonempty_str(cost, "color", cost_label)?;
    let subtype = req_opt_nonempty_str(cost, "subtype", cost_label)?;

    let kind = match req_str(cost, "kind", cost_label)? {
        "discard" => {
            if color.is_some() {
                return Err(err("nonmana_morph discard cost must have color = null"));
            }
            MorphNonmanaCostKind::Discard
        }
        "return" => {
            if color.is_some() || subtype.is_none() {
                return Err(err("nonmana_morph return cost requires color = null and non-empty subtype"));
            }
            MorphNonmanaCostKind::Return
        }
        "reveal" => {
            match color.as_deref() {
                Some("W" | "U" | "B" | "R" | "G") if subtype.is_none() => {}
                _ => {
                    return Err(err(
                        "nonmana_morph reveal cost requires color in {W,U,B,R,G} and subtype = null",
                    ));
                }
            }
            MorphNonmanaCostKind::Reveal
        }
        "life" => {
            if color.is_some() || subtype.is_some() {
                return Err(err("nonmana_morph life cost requires color = null and subtype = null"));
            }
            MorphNonmanaCostKind::Life
        }
        other => {
            return Err(err(format!("unsupported nonmana_morph cost kind \"{other}\"")));
        }
    };

    Ok(NonmanaMorphHandlerSpec {
        morph_schema_version,
        nonmana_cost: MorphNonmanaCostSpec {
            kind,
            count,
            color,
            subtype,
        },
    })
}

// ---------------------------------------------------------------------------
// 5. Granted Equip activation (10 cards, 9 commander-legal)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantedEquipActivationSpec {
    pub ability_id: String,
    pub mana: ManaCost,
    pub cost_text: String,
    pub oracle_line: String,
}

pub fn parse_granted_equip_activation(
    schema_version: u16,
    costs: &Map<String, Value>,
    effect_node: &Map<String, Value>,
    handler: &Map<String, Value>,
) -> LoweringResult<GrantedEquipActivationSpec> {
    require_v6(schema_version, "granted_equip_activation")?;
    let handler_label = "granted_equip.handler";
    expect_exact_keys(handler, &CATALOG_HANDLER_RCCP_KEYS, handler_label)?;
    if req_str(handler, "event", handler_label)? != "activate" {
        return Err(err("granted_equip event must be \"activate\""));
    }
    if req_str(handler, "handler_id", handler_label)? != CATALOG_PINNED_HANDLER_ID {
        return Err(err(format!(
            "granted_equip handler_id must be \"{CATALOG_PINNED_HANDLER_ID}\""
        )));
    }
    if req_u16(handler, "schema_version", handler_label)? != 1 {
        return Err(err("granted_equip handler schema_version must be 1"));
    }
    if !req_bool(handler, "requires_complete_card_program", handler_label)? {
        return Err(err("granted_equip requires_complete_card_program must be true"));
    }

    let ability = req_obj(handler, "ability", handler_label)?;
    let ab_label = "granted_equip.handler.ability";
    expect_exact_keys(ability, &CATALOG_ABILITY_BASE_KEYS, ab_label)?;
    if req_u16(ability, "schema_version", ab_label)? != 1 {
        return Err(err("granted_equip ability schema_version must be 1"));
    }
    if req_str(ability, "builtin_semantic_key", ab_label)? != BUILTIN_EQUIP_SEMANTIC_KEY {
        return Err(err(format!(
            "granted_equip builtin_semantic_key must be \"{BUILTIN_EQUIP_SEMANTIC_KEY}\""
        )));
    }
    req_single_str_array(ability, "zones", "battlefield", ab_label)?;
    if !req_bool(ability, "sorcery_speed", ab_label)? {
        return Err(err("granted_equip requires sorcery_speed = true"));
    }
    if req_bool(ability, "discard_source", ab_label)?
        || req_bool(ability, "exile_source", ab_label)?
        || req_bool(ability, "sacrifice_source", ab_label)?
        || req_bool(ability, "tap_source", ab_label)?
    {
        return Err(err("granted_equip forbids non-mana source payments"));
    }
    if req_u32(ability, "life_payment", ab_label)? != 0 {
        return Err(err("granted_equip requires life_payment == 0"));
    }
    validate_no_unported_catalog_flags(ability, ab_label)?;

    let mana = parse_mana_map(req_obj(ability, "mana", ab_label)?, "granted_equip.mana")?;
    let costs_mana = parse_mana_map(req_obj(costs, "mana", "granted_equip.costs")?, "granted_equip.costs.mana")?;
    if mana != costs_mana || !mana_is_nonzero(mana) {
        return Err(err("granted_equip requires matching nonzero mana cost"));
    }

    let target = req_obj(ability, "target_schema", ab_label)?;
    let tgt_label = "granted_equip.target_schema";
    expect_exact_keys(target, &EQUIP_TARGET_SCHEMA_KEYS, tgt_label)?;
    req_single_str_array(target, "categories", "permanent", tgt_label)?;
    req_single_str_array(target, "zones", "battlefield", tgt_label)?;
    if req_str(target, "controller", tgt_label)? != "you"
        || req_u32(target, "count", tgt_label)? != 1
        || !req_bool(target, "creature", tgt_label)?
    {
        return Err(err("granted_equip target_schema must target 1 creature you control"));
    }

    let eff_label = "granted_equip.effect_node";
    expect_exact_keys(effect_node, &EQUIP_ATTACH_EFFECT_KEYS, eff_label)?;
    if req_str(effect_node, "attachment_kind", eff_label)? != "equipment"
        || req_str(effect_node, "op", eff_label)? != "attach"
        || req_str(effect_node, "source", eff_label)? != "$source.zone_object"
        || req_str(effect_node, "target", eff_label)? != "$target.0"
    {
        return Err(err("granted_equip effect_node must be exact equipment attach payload"));
    }

    Ok(GrantedEquipActivationSpec {
        ability_id: req_nonempty_str(ability, "ability_id", ab_label)?.to_owned(),
        mana,
        cost_text: req_nonempty_str(ability, "cost_text", ab_label)?.to_owned(),
        oracle_line: req_nonempty_str(ability, "oracle_line", ab_label)?.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// 6. deck.construction (21 commander-legal cards: 13 copy-limit + 8 designated)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DesignatedConstructionGrant {
    LargeCreature,
    Land,
    SharedSpellColor,
    UnboundedMaximum,
    Phyrexian,
    ArtifactCreatureOrEquipment,
    Aura,
    Angel,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DeckConstructionSpec {
    CopyLimit {
        card_name: String,
        maximum: Option<u32>,
    },
    Designated {
        grant: DesignatedConstructionGrant,
    },
}

pub fn parse_deck_construction_handler(
    schema_version: u16,
    handler: &Map<String, Value>,
) -> LoweringResult<DeckConstructionSpec> {
    require_v6(schema_version, "deck_construction")?;
    let label = "deck_construction.handler";
    expect_exact_keys(handler, &DECK_CONSTRUCTION_HANDLER_KEYS, label)?;
    if req_str(handler, "event", label)? != "deck.construction" {
        return Err(err("deck_construction event must be \"deck.construction\""));
    }
    if req_u16(handler, "schema_version", label)? != 1 {
        return Err(err("deck_construction handler schema_version must be 1"));
    }
    let handler_id = req_str(handler, "handler_id", label)?;
    let fragment = req_obj(handler, "fragment", label)?;
    let frag_label = "deck_construction.fragment";
    expect_exact_keys(fragment, &DECK_FRAGMENT_KEYS, frag_label)?;
    let kind = req_str(fragment, "kind", frag_label)?;
    let value = req_obj(fragment, "value", frag_label)?;

    match (handler_id, kind) {
        (DECK_COPY_LIMIT_HANDLER_ID, "deck_copy_limit") => {
            expect_exact_keys(value, &DECK_COPY_LIMIT_VALUE_KEYS, "deck_copy_limit.value")?;
            let card_name = req_nonempty_str(value, "card_name", "deck_copy_limit.value")?.to_owned();
            let maximum = req_opt_pos_u32(value, "maximum", "deck_copy_limit.value")?;
            Ok(DeckConstructionSpec::CopyLimit { card_name, maximum })
        }
        (DECK_DESIGNATED_HANDLER_ID, "designated_construction") => {
            expect_exact_keys(value, &DECK_DESIGNATED_VALUE_KEYS, "designated_construction.value")?;
            let grant = match req_str(value, "grant", "designated_construction.value")? {
                "large_creature" => DesignatedConstructionGrant::LargeCreature,
                "land" => DesignatedConstructionGrant::Land,
                "shared_spell_color" => DesignatedConstructionGrant::SharedSpellColor,
                "unbounded_maximum" => DesignatedConstructionGrant::UnboundedMaximum,
                "phyrexian" => DesignatedConstructionGrant::Phyrexian,
                "artifact_creature_or_equipment" => {
                    DesignatedConstructionGrant::ArtifactCreatureOrEquipment
                }
                "aura" => DesignatedConstructionGrant::Aura,
                "angel" => DesignatedConstructionGrant::Angel,
                other => {
                    return Err(err(format!(
                        "unsupported deck.construction designated grant \"{other}\""
                    )));
                }
            };
            Ok(DeckConstructionSpec::Designated { grant })
        }
        _ => Err(err(format!(
            "unsupported deck.construction handler/kind pair: ({handler_id}, {kind})"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit tests (5 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_obj(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("expected JSON object")
    }

    fn base_catalog_ability(ability_id: &str, zones: Value, mana: Value) -> Value {
        json!({
            "ability_id": ability_id,
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": null,
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": "{2}",
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "Effect",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": [],
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": 0,
            "line_index": 0,
            "loyalty_delta": null,
            "mana": mana,
            "mana_ability": false,
            "mana_spend_restriction": null,
            "oracle_line": "Line",
            "sacrifice_source": false,
            "schema_version": 1,
            "sorcery_speed": false,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": zones
        })
    }

    #[test]
    fn parses_random_discard_payment_and_rejects_mismatch_or_pre_v6() {
        let mana = json!({"W": 0, "U": 0, "B": 0, "R": 1, "G": 1, "C": 0, "GENERIC": 2});
        let mut ab = base_catalog_ability("ab1", json!(["battlefield"]), mana.clone());
        ab["random_discard_payment"] = json!(2);
        let handler = json!({
            "event": "activate",
            "handler_id": CATALOG_PINNED_HANDLER_ID,
            "schema_version": 1,
            "ability": ab
        });
        let costs = json!({"mana": mana, "random_discard_payment": 2});

        let parsed = parse_random_discard_catalog_handler(6, as_obj(&costs), as_obj(&handler))
            .expect("valid v6 random_discard_payment");
        assert_eq!(parsed.count, 2);
        assert_eq!(parsed.mana.generic, 2);
        assert!(parse_random_discard_catalog_handler(5, as_obj(&costs), as_obj(&handler)).is_err());

        let bad_costs = json!({"mana": {"W": 0, "U": 0, "B": 0, "R": 1, "G": 1, "C": 0, "GENERIC": 2}, "random_discard_payment": 1});
        assert!(parse_random_discard_catalog_handler(6, as_obj(&bad_costs), as_obj(&handler)).is_err());
    }

    #[test]
    fn parses_transmute_hand_activation_and_rejects_zero_cost_outlier() {
        let mana = json!({"W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1});
        let mut ab = base_catalog_ability("ab2", json!(["hand"]), mana.clone());
        ab["discard_source"] = json!(true);
        ab["sorcery_speed"] = json!(true);
        let handler = json!({
            "event": "activate",
            "handler_id": CATALOG_PINNED_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "ability": ab
        });
        let costs = json!({"mana": mana, "discard_source": true, "life_payment": 0});
        let parsed = parse_channel_hand_activation(6, as_obj(&costs), as_obj(&handler))
            .expect("valid transmute hand activation");
        assert!(parsed.sorcery_speed);
        assert_eq!(parsed.mana.colored[1], 2);

        let zero = json!({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0});
        let mut zero_ab = base_catalog_ability("ab2", json!(["hand"]), zero.clone());
        zero_ab["discard_source"] = json!(true);
        let zero_handler = json!({
            "event": "activate",
            "handler_id": CATALOG_PINNED_HANDLER_ID,
            "schema_version": 1,
            "ability": zero_ab
        });
        let zero_costs = json!({"mana": zero, "discard_source": true, "life_payment": 0});
        assert!(parse_channel_hand_activation(6, as_obj(&zero_costs), as_obj(&zero_handler)).is_err());
    }

    #[test]
    fn parses_scavenge_paired_catalog_handlers() {
        let mana = json!({"W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 6});
        let fixed = json!({
            "event": "activate",
            "handler_id": FIXED_COUNTER_KEYWORD_HANDLER_ID,
            "schema_version": 1,
            "ability": {
                "ability_id": "ab1",
                "amount": 5,
                "cost_text": "{6}{B}",
                "line_index": 0,
                "mana_cost": mana,
                "mechanic": "scavenge",
                "oracle_line": "Scavenge {6}{B}"
            }
        });
        let mut ab = base_catalog_ability("ab1", json!(["graveyard"]), mana);
        ab["exile_source"] = json!(true);
        ab["sorcery_speed"] = json!(true);
        ab["oracle_line"] = json!("Scavenge {6}{B}");
        ab["target_schema"] = json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let catalog = json!({
            "event": "activate",
            "handler_id": CATALOG_PINNED_HANDLER_ID,
            "schema_version": 1,
            "ability": ab
        });
        let parsed = parse_scavenge_activation_catalog(6, as_obj(&fixed), as_obj(&catalog))
            .expect("valid paired scavenge catalog");
        assert_eq!(parsed.amount, 5);
        assert_eq!(parsed.mana.colored[2], 1);
    }

    #[test]
    fn parses_nonmana_morph_variants_and_rejects_invalid_reveal() {
        let zero = json!({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0});
        let reveal = json!({
            "event": "morph.action",
            "handler_id": NONMANA_MORPH_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "morph": {
                "schema_version": 3,
                "requirements": zero,
                "nonmana_cost": {
                    "schema_version": 1,
                    "kind": "reveal",
                    "count": 1,
                    "color": "W",
                    "subtype": null
                }
            }
        });
        let spec = parse_nonmana_morph_handler(6, as_obj(&reveal)).expect("valid reveal morph");
        assert_eq!(spec.nonmana_cost.kind, MorphNonmanaCostKind::Reveal);
        assert_eq!(spec.nonmana_cost.color.as_deref(), Some("W"));

        let mut bad = reveal.clone();
        bad["morph"]["nonmana_cost"]["color"] = json!(null);
        assert!(parse_nonmana_morph_handler(6, as_obj(&bad)).is_err());
    }

    #[test]
    fn parses_granted_equip_and_deck_construction_variants() {
        let mana = json!({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 2});
        let mut ab = base_catalog_ability("ab1", json!(["battlefield"]), mana.clone());
        ab["builtin_semantic_key"] = json!(BUILTIN_EQUIP_SEMANTIC_KEY);
        ab["sorcery_speed"] = json!(true);
        ab["target_schema"] = json!({
            "categories": ["permanent"],
            "controller": "you",
            "count": 1,
            "creature": true,
            "zones": ["battlefield"]
        });
        let eq_handler = json!({
            "event": "activate",
            "handler_id": CATALOG_PINNED_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "ability": ab
        });
        let eq_eff = json!({
            "attachment_kind": "equipment",
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0"
        });
        let eq_costs = json!({"mana": mana});
        let eq = parse_granted_equip_activation(6, as_obj(&eq_costs), as_obj(&eq_eff), as_obj(&eq_handler))
            .expect("valid granted equip");
        assert_eq!(eq.mana.generic, 2);

        let copy_limit = json!({
            "event": "deck.construction",
            "handler_id": DECK_COPY_LIMIT_HANDLER_ID,
            "schema_version": 1,
            "fragment": {
                "kind": "deck_copy_limit",
                "value": {"card_name": "Example Card", "maximum": 9}
            }
        });
        assert_eq!(
            parse_deck_construction_handler(6, as_obj(&copy_limit)).expect("valid copy limit"),
            DeckConstructionSpec::CopyLimit {
                card_name: "Example Card".to_owned(),
                maximum: Some(9),
            }
        );

        let bad_grant = json!({
            "event": "deck.construction",
            "handler_id": DECK_DESIGNATED_HANDLER_ID,
            "schema_version": 1,
            "fragment": {
                "kind": "designated_construction",
                "value": {"grant": "unknown_grant"}
            }
        });
        assert!(parse_deck_construction_handler(6, as_obj(&bad_grant)).is_err());
    }
}
