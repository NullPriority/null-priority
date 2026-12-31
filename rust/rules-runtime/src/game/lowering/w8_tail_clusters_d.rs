//! W8_HOOKLIST:
//! Additive Wave 8N zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #421..#480 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (see `w8_reports/w8n_13_tail_d.json`).
//!
//! Covered clusters (42 blocked_native findings across 42 unique cards):
//! 1. Rank #421 (6 cards): `ability.static.storied.v1` continuous handler
//!    envelope (`StoriedStaticHandlerSpec`).
//! 2. Rank #425 (6 cards): `controller_life_above_starting` public-fact
//!    condition (`ControllerLifeAboveStartingSpec`).
//! 3. Rank #427 (5 cards): `replacement.zone.keyword-counter-entry-choice.v1`
//!    entry handler (`KeywordCounterEntryChoiceSpec`).
//! 4. Rank #431 (5 cards): `replacement.zone.entry-card-name.v1` entry handler
//!    (`EntryCardNameReplacementSpec`).
//! 5. Rank #439 (5 cards): `choose_option` with `collective_source_damage`
//!    marker subsystem (`CollectiveSourceDamageChooseSpec`).
//! 6. Rank #443 (5 cards): `exchange_two_life_totals` effect opcode
//!    (`ExchangeTwoLifeTotalsSpec`).
//! 7. Rank #444 (5 cards): `remove_chosen_counter` effect opcode v1/v2
//!    (`RemoveChosenCounterSpec`).
//! 8. Rank #445 (5 cards): `replacement.zone.entry-color-exclusion.v2` entry
//!    handler (`EntryColorExclusionV2Spec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, local 2-arg
//! `has_exact_keys` exact-key checks on every parsed JSON object, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_d;` alongside sibling `w8_*` modules.
//! 2. Rank #421 (`ability.static.storied.v1`): in continuous handler envelope
//!    lowering when `ctx.schema_version >= 6`, dispatch through:
//!      `super::w8_tail_clusters_d::parse_storied_static_handler_spec(ctx.schema_version, node)`.
//! 3. Rank #425 (`controller_life_above_starting`): in public-fact /
//!    turn-history condition lowering when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_controller_life_above_starting_spec(ctx.schema_version, node)`.
//! 4. Rank #427 (`replacement.zone.keyword-counter-entry-choice.v1`): in
//!    `entry.rs` zone.change handler dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_keyword_counter_entry_choice_spec(ctx.schema_version, node)`.
//! 5. Rank #431 (`replacement.zone.entry-card-name.v1`): in `entry.rs`
//!    zone.change handler dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_entry_card_name_replacement_spec(ctx.schema_version, node)`.
//! 6. Rank #439 (`collective_source_damage`): in `choose_option.rs` when
//!    `ctx.schema_version >= 6` and key `collective_source_damage` is present, validate via:
//!      `super::w8_tail_clusters_d::parse_collective_source_damage_choose_spec(ctx.schema_version, node)`.
//! 7. Rank #443 (`exchange_two_life_totals`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_exchange_two_life_totals_spec(ctx.schema_version, node)`.
//! 8. Rank #444 (`remove_chosen_counter`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_remove_chosen_counter_spec(ctx.schema_version, node)`.
//! 9. Rank #445 (`replacement.zone.entry-color-exclusion.v2`): in `entry.rs`
//!    zone.change handler dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_d::parse_entry_color_exclusion_v2_spec(ctx.schema_version, node)`.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Strict JSON Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_D_SCHEMA_VERSION: u16 = 6;

const STORIED_HANDLER_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];

const LIFE_ABOVE_STARTING_EXACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const KEYWORD_COUNTER_ENTRY_EXACT_KEYS: &[&str] = &[
    "counter_names",
    "event",
    "handler_id",
    "rule_id",
    "schema_version",
];

const ENTRY_CARD_NAME_EXACT_KEYS: &[&str] = &["event", "handler_id", "nonland", "schema_version"];

const COLLECTIVE_CHOOSE_EXACT_KEYS: &[&str] = &[
    "collective_source_damage",
    "op",
    "options",
    "player",
    "prompt",
    "result",
];

const COLLECTIVE_MARKER_EXACT_KEYS: &[&str] = &["amount", "audience", "schema_version"];

const COLLECTIVE_OPTION_EXACT_KEYS: &[&str] = &["id", "label"];

const EXCHANGE_LIFE_EXACT_KEYS: &[&str] = &["exchange", "op", "players"];

const EXCHANGE_LIFE_INNER_EXACT_KEYS: &[&str] = &["schema_version", "scope"];

const REMOVE_CHOSEN_COUNTER_V1_EXACT_KEYS: &[&str] = &["card", "op", "schema_version", "source"];

const REMOVE_CHOSEN_COUNTER_V2_EXACT_KEYS: &[&str] =
    &["card", "maximum", "op", "schema_version", "source"];

const ENTRY_COLOR_EXCL_V2_EXACT_KEYS: &[&str] = &[
    "designation",
    "event",
    "excluded_color",
    "handler_id",
    "schema_version",
];

/// Local 2-arg exact-key checker (distinct from `context::has_exact_keys`).
fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(lowering_schema_version: u16, label: &str) -> LoweringResult<()> {
    if lowering_schema_version < MIN_W8_TAIL_D_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires lowering schema_version >= {MIN_W8_TAIL_D_SCHEMA_VERSION}, got {lowering_schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(raw: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    raw.as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn expect_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let val = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if val.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(val.to_string())
}

fn expect_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn expect_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        _ => Err(LoweringError::native(format!("{label}.{key} must be null"))),
    }
}

fn expect_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a u16 integer")))?;
    u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {raw}")))
}

fn expect_positive_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a positive u32")))?;
    let val = u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {raw}")))?;
    if val == 0 {
        return Err(LoweringError::native(format!("{label}.{key} must be > 0")));
    }
    Ok(val)
}

fn expect_nonempty_str_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key}[{idx}] must be a string"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key}[{idx}] must be non-empty"
            )));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 1. Rank #421 (6 cards): `ability.static.storied.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StoriedStaticHandlerSpec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_storied_static_handler_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<StoriedStaticHandlerSpec> {
    const LABEL: &str = "ability.static.storied.v1";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, STORIED_HANDLER_EXACT_KEYS, LABEL)?;

    let event = expect_nonempty_str(map, "event", LABEL)?;
    if event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"characteristics.evaluate\", got \"{event}\""
        )));
    }
    let handler_id = expect_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "ability.static.storied.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"ability.static.storied.v1\", got \"{handler_id}\""
        )));
    }
    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {schema_version}"
        )));
    }

    Ok(StoriedStaticHandlerSpec {
        event,
        handler_id,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #425 (6 cards): `controller_life_above_starting`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerLifeAboveStartingSpec {
    pub amount: u32,
    pub fact: String,
    pub kind: String,
    pub schema_version: u16,
}

pub fn parse_controller_life_above_starting_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<ControllerLifeAboveStartingSpec> {
    const LABEL: &str = "controller_life_above_starting";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, LIFE_ABOVE_STARTING_EXACT_KEYS, LABEL)?;

    let amount = expect_positive_u32(map, "amount", LABEL)?;
    expect_null(map, "counter_name", LABEL)?;
    let fact = expect_nonempty_str(map, "fact", LABEL)?;
    if fact != "controller_life_above_starting" {
        return Err(LoweringError::native(format!(
            "{LABEL}.fact must be \"controller_life_above_starting\", got \"{fact}\""
        )));
    }
    expect_null(map, "fact_parameter", LABEL)?;
    let kind = expect_nonempty_str(map, "kind", LABEL)?;
    if kind != "public_fact_at_least" {
        return Err(LoweringError::native(format!(
            "{LABEL}.kind must be \"public_fact_at_least\", got \"{kind}\""
        )));
    }
    expect_null(map, "predicate", LABEL)?;
    expect_null(map, "quantity", LABEL)?;
    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    if schema_version != 4 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 4, got {schema_version}"
        )));
    }

    Ok(ControllerLifeAboveStartingSpec {
        amount,
        fact,
        kind,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #427 (5 cards): `replacement.zone.keyword-counter-entry-choice.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KeywordCounterEntryChoiceSpec {
    pub counter_names: Vec<String>,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: u16,
}

pub fn parse_keyword_counter_entry_choice_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<KeywordCounterEntryChoiceSpec> {
    const LABEL: &str = "replacement.zone.keyword-counter-entry-choice.v1";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, KEYWORD_COUNTER_ENTRY_EXACT_KEYS, LABEL)?;

    let counter_names = expect_nonempty_str_list(map, "counter_names", LABEL)?;
    if counter_names.len() < 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.counter_names must contain at least 2 choices"
        )));
    }
    let unique: BTreeSet<&str> = counter_names.iter().map(String::as_str).collect();
    if unique.len() != counter_names.len() {
        return Err(LoweringError::native(format!(
            "{LABEL}.counter_names must not contain duplicate entries"
        )));
    }
    let event = expect_nonempty_str(map, "event", LABEL)?;
    if event != "zone.change" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"zone.change\", got \"{event}\""
        )));
    }
    let handler_id = expect_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "replacement.zone.keyword-counter-entry-choice.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"replacement.zone.keyword-counter-entry-choice.v1\", got \"{handler_id}\""
        )));
    }
    let rule_id = expect_nonempty_str(map, "rule_id", LABEL)?;
    if rule_id != "122.1b" {
        return Err(LoweringError::native(format!(
            "{LABEL}.rule_id must be \"122.1b\", got \"{rule_id}\""
        )));
    }
    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {schema_version}"
        )));
    }

    Ok(KeywordCounterEntryChoiceSpec {
        counter_names,
        event,
        handler_id,
        rule_id,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #431 (5 cards): `replacement.zone.entry-card-name.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryCardNameReplacementSpec {
    pub event: String,
    pub handler_id: String,
    pub nonland: bool,
    pub schema_version: u16,
}

pub fn parse_entry_card_name_replacement_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<EntryCardNameReplacementSpec> {
    const LABEL: &str = "replacement.zone.entry-card-name.v1";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, ENTRY_CARD_NAME_EXACT_KEYS, LABEL)?;

    let event = expect_nonempty_str(map, "event", LABEL)?;
    if event != "zone.change" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"zone.change\", got \"{event}\""
        )));
    }
    let handler_id = expect_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "replacement.zone.entry-card-name.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"replacement.zone.entry-card-name.v1\", got \"{handler_id}\""
        )));
    }
    let nonland = expect_bool(map, "nonland", LABEL)?;
    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {schema_version}"
        )));
    }

    Ok(EntryCardNameReplacementSpec {
        event,
        handler_id,
        nonland,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #439 (5 cards): `choose_option` + `collective_source_damage`
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CollectiveDamageAudience {
    Players,
    Opponents,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CollectiveDamageMarkerSpec {
    pub amount: u32,
    pub audience: CollectiveDamageAudience,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CollectiveDamageOptionSpec {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CollectiveSourceDamageChooseSpec {
    pub collective_source_damage: CollectiveDamageMarkerSpec,
    pub op: String,
    pub options: Vec<CollectiveDamageOptionSpec>,
    pub player: String,
    pub prompt: String,
    pub result_op: String,
    pub result: Value,
}

pub fn parse_collective_source_damage_choose_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<CollectiveSourceDamageChooseSpec> {
    const LABEL: &str = "choose_option.collective_source_damage";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, COLLECTIVE_CHOOSE_EXACT_KEYS, LABEL)?;

    let op = expect_nonempty_str(map, "op", LABEL)?;
    if op != "choose_option" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_option\", got \"{op}\""
        )));
    }
    let player = expect_nonempty_str(map, "player", LABEL)?;
    let prompt = expect_nonempty_str(map, "prompt", LABEL)?;

    let marker_val = map
        .get("collective_source_damage")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.collective_source_damage missing")))?;
    let marker_map = expect_object(marker_val, "collective_source_damage")?;
    require_exact_keys(
        marker_map,
        COLLECTIVE_MARKER_EXACT_KEYS,
        "collective_source_damage",
    )?;
    let amount = expect_positive_u32(marker_map, "amount", "collective_source_damage")?;
    let audience = match expect_nonempty_str(marker_map, "audience", "collective_source_damage")?
        .as_str()
    {
        "players" => CollectiveDamageAudience::Players,
        "opponents" => CollectiveDamageAudience::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "collective_source_damage.audience must be \"players\" or \"opponents\", got \"{other}\""
            )));
        }
    };
    let marker_schema = expect_u16(marker_map, "schema_version", "collective_source_damage")?;
    if marker_schema != 1 {
        return Err(LoweringError::native(format!(
            "collective_source_damage.schema_version must be 1, got {marker_schema}"
        )));
    }

    let options_arr = map
        .get("options")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.options must be an array")))?;
    if options_arr.len() != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.options must contain exactly 2 options, got {}",
            options_arr.len()
        )));
    }
    let mut options = Vec::with_capacity(2);
    for (idx, item) in options_arr.iter().enumerate() {
        let opt_label = format!("{LABEL}.options[{idx}]");
        let opt_map = expect_object(item, &opt_label)?;
        require_exact_keys(opt_map, COLLECTIVE_OPTION_EXACT_KEYS, &opt_label)?;
        options.push(CollectiveDamageOptionSpec {
            id: expect_nonempty_str(opt_map, "id", &opt_label)?,
            label: expect_nonempty_str(opt_map, "label", &opt_label)?,
        });
    }
    if options[0].id != "accept_damage" || options[1].id != "decline_damage" {
        return Err(LoweringError::native(format!(
            "{LABEL}.options ids must be [\"accept_damage\", \"decline_damage\"], got [\"{}\", \"{}\"]",
            options[0].id, options[1].id
        )));
    }

    let result_val = map
        .get("result")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.result missing")))?;
    let result_map = expect_object(result_val, "choose_option.result")?;
    let result_op = expect_nonempty_str(result_map, "op", "choose_option.result")?;

    Ok(CollectiveSourceDamageChooseSpec {
        collective_source_damage: CollectiveDamageMarkerSpec {
            amount,
            audience,
            schema_version: marker_schema,
        },
        op,
        options,
        player,
        prompt,
        result_op,
        result: result_val.clone(),
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #443 (5 cards): `exchange_two_life_totals`
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeTotalExchangeScope {
    TwoTargets,
    ControllerAndOpponent,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeTwoLifeTotalsMetaSpec {
    pub schema_version: u16,
    pub scope: LifeTotalExchangeScope,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeTwoLifeTotalsSpec {
    pub exchange: ExchangeTwoLifeTotalsMetaSpec,
    pub op: String,
    pub players: [String; 2],
}

pub fn parse_exchange_two_life_totals_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<ExchangeTwoLifeTotalsSpec> {
    const LABEL: &str = "exchange_two_life_totals";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, EXCHANGE_LIFE_EXACT_KEYS, LABEL)?;

    let op = expect_nonempty_str(map, "op", LABEL)?;
    if op != "exchange_two_life_totals" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"exchange_two_life_totals\", got \"{op}\""
        )));
    }
    let ex_val = map
        .get("exchange")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.exchange missing")))?;
    let ex_map = expect_object(ex_val, "exchange_two_life_totals.exchange")?;
    require_exact_keys(
        ex_map,
        EXCHANGE_LIFE_INNER_EXACT_KEYS,
        "exchange_two_life_totals.exchange",
    )?;
    let schema_version = expect_u16(ex_map, "schema_version", "exchange_two_life_totals.exchange")?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.exchange.schema_version must be 1, got {schema_version}"
        )));
    }
    let scope = match expect_nonempty_str(ex_map, "scope", "exchange_two_life_totals.exchange")?
        .as_str()
    {
        "two_targets" => LifeTotalExchangeScope::TwoTargets,
        "controller_and_opponent" => LifeTotalExchangeScope::ControllerAndOpponent,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.exchange.scope unsupported value \"{other}\""
            )));
        }
    };

    let players_vec = expect_nonempty_str_list(map, "players", LABEL)?;
    if players_vec.len() != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.players must contain exactly 2 references, got {}",
            players_vec.len()
        )));
    }
    let expected_pair: (&str, &str) = match scope {
        LifeTotalExchangeScope::TwoTargets => ("$target.0", "$target.1"),
        LifeTotalExchangeScope::ControllerAndOpponent => ("$controller", "$target.0"),
    };
    if players_vec[0] != expected_pair.0 || players_vec[1] != expected_pair.1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.players must be {:?} for scope {:?}, got {:?}",
            expected_pair, scope, players_vec
        )));
    }

    Ok(ExchangeTwoLifeTotalsSpec {
        exchange: ExchangeTwoLifeTotalsMetaSpec {
            schema_version,
            scope,
        },
        op,
        players: [players_vec[0].clone(), players_vec[1].clone()],
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #444 (5 cards): `remove_chosen_counter`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveChosenCounterSpec {
    pub card: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum: Option<u32>,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_remove_chosen_counter_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<RemoveChosenCounterSpec> {
    const LABEL: &str = "remove_chosen_counter";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;

    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    let maximum = match schema_version {
        1 => {
            require_exact_keys(map, REMOVE_CHOSEN_COUNTER_V1_EXACT_KEYS, LABEL)?;
            None
        }
        2 => {
            require_exact_keys(map, REMOVE_CHOSEN_COUNTER_V2_EXACT_KEYS, LABEL)?;
            Some(expect_positive_u32(map, "maximum", LABEL)?)
        }
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.schema_version must be 1 or 2, got {other}"
            )));
        }
    };

    let op = expect_nonempty_str(map, "op", LABEL)?;
    if op != "remove_chosen_counter" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"remove_chosen_counter\", got \"{op}\""
        )));
    }
    let card = expect_nonempty_str(map, "card", LABEL)?;
    let source = expect_nonempty_str(map, "source", LABEL)?;

    Ok(RemoveChosenCounterSpec {
        card,
        maximum,
        op,
        schema_version,
        source,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #445 (5 cards): `replacement.zone.entry-color-exclusion.v2`
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ExcludedManaColor {
    W,
    U,
    B,
    R,
    G,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryColorExclusionV2Spec {
    pub designation: String,
    pub event: String,
    pub excluded_color: ExcludedManaColor,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_entry_color_exclusion_v2_spec(
    lowering_schema_version: u16,
    raw: &Value,
) -> LoweringResult<EntryColorExclusionV2Spec> {
    const LABEL: &str = "replacement.zone.entry-color-exclusion.v2";
    require_schema_v6(lowering_schema_version, LABEL)?;
    let map = expect_object(raw, LABEL)?;
    require_exact_keys(map, ENTRY_COLOR_EXCL_V2_EXACT_KEYS, LABEL)?;

    let designation = expect_nonempty_str(map, "designation", LABEL)?;
    if designation != "color" {
        return Err(LoweringError::native(format!(
            "{LABEL}.designation must be \"color\", got \"{designation}\""
        )));
    }
    let event = expect_nonempty_str(map, "event", LABEL)?;
    if event != "zone.change" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"zone.change\", got \"{event}\""
        )));
    }
    let excluded_color = match expect_nonempty_str(map, "excluded_color", LABEL)?.as_str() {
        "W" => ExcludedManaColor::W,
        "U" => ExcludedManaColor::U,
        "B" => ExcludedManaColor::B,
        "R" => ExcludedManaColor::R,
        "G" => ExcludedManaColor::G,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.excluded_color must be one of W/U/B/R/G, got \"{other}\""
            )));
        }
    };
    let handler_id = expect_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "replacement.zone.entry-color-exclusion.v2" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"replacement.zone.entry-color-exclusion.v2\", got \"{handler_id}\""
        )));
    }
    let schema_version = expect_u16(map, "schema_version", LABEL)?;
    if schema_version != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 2, got {schema_version}"
        )));
    }

    Ok(EntryColorExclusionV2Spec {
        designation,
        event,
        excluded_color,
        handler_id,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6_for_all_parsers() {
        let empty = json!({});
        assert!(parse_storied_static_handler_spec(5, &empty).is_err());
        assert!(parse_controller_life_above_starting_spec(5, &empty).is_err());
        assert!(parse_keyword_counter_entry_choice_spec(5, &empty).is_err());
        assert!(parse_entry_card_name_replacement_spec(5, &empty).is_err());
        assert!(parse_collective_source_damage_choose_spec(5, &empty).is_err());
        assert!(parse_exchange_two_life_totals_spec(5, &empty).is_err());
        assert!(parse_remove_chosen_counter_spec(5, &empty).is_err());
        assert!(parse_entry_color_exclusion_v2_spec(5, &empty).is_err());
    }

    #[test]
    fn parses_storied_life_and_entry_replacement_specs() {
        let storied = json!({
            "event": "characteristics.evaluate",
            "handler_id": "ability.static.storied.v1",
            "schema_version": 1
        });
        let s = parse_storied_static_handler_spec(6, &storied).expect("storied spec");
        assert_eq!(s.handler_id, "ability.static.storied.v1");

        let life = json!({
            "amount": 7,
            "counter_name": null,
            "fact": "controller_life_above_starting",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        let l = parse_controller_life_above_starting_spec(6, &life).expect("life spec");
        assert_eq!(l.amount, 7);

        let kw = json!({
            "counter_names": ["reach", "vigilance"],
            "event": "zone.change",
            "handler_id": "replacement.zone.keyword-counter-entry-choice.v1",
            "rule_id": "122.1b",
            "schema_version": 1
        });
        let k = parse_keyword_counter_entry_choice_spec(6, &kw).expect("kw counter spec");
        assert_eq!(k.counter_names, vec!["reach", "vigilance"]);

        let cname = json!({
            "event": "zone.change",
            "handler_id": "replacement.zone.entry-card-name.v1",
            "nonland": true,
            "schema_version": 1
        });
        let c = parse_entry_card_name_replacement_spec(6, &cname).expect("card name spec");
        assert!(c.nonland);

        let excl = json!({
            "designation": "color",
            "event": "zone.change",
            "excluded_color": "W",
            "handler_id": "replacement.zone.entry-color-exclusion.v2",
            "schema_version": 2
        });
        let e = parse_entry_color_exclusion_v2_spec(6, &excl).expect("color excl spec");
        assert_eq!(e.excluded_color, ExcludedManaColor::W);
    }

    #[test]
    fn parses_collective_source_damage_and_rejects_bad_options() {
        let valid = json!({
            "collective_source_damage": {
                "amount": 5,
                "audience": "players",
                "schema_version": 1
            },
            "op": "choose_option",
            "options": [
                { "id": "accept_damage", "label": "Allow 5 damage" },
                { "id": "decline_damage", "label": "Decline damage" }
            ],
            "player": "$controller",
            "prompt": "Allow this source to deal damage to you?",
            "result": {
                "count": 3,
                "op": "draw",
                "player": "$target.0",
                "private": true
            }
        });
        let spec =
            parse_collective_source_damage_choose_spec(6, &valid).expect("collective damage spec");
        assert_eq!(spec.collective_source_damage.amount, 5);
        assert_eq!(
            spec.collective_source_damage.audience,
            CollectiveDamageAudience::Players
        );
        assert_eq!(spec.result_op, "draw");

        let mut swapped = valid.clone();
        swapped["options"] = json!([
            { "id": "decline_damage", "label": "Decline damage" },
            { "id": "accept_damage", "label": "Allow 5 damage" }
        ]);
        assert!(parse_collective_source_damage_choose_spec(6, &swapped).is_err());
    }

    #[test]
    fn parses_exchange_two_life_totals_and_enforces_scope_players() {
        let two = json!({
            "exchange": { "schema_version": 1, "scope": "two_targets" },
            "op": "exchange_two_life_totals",
            "players": ["$target.0", "$target.1"]
        });
        let t = parse_exchange_two_life_totals_spec(6, &two).expect("two targets exchange");
        assert_eq!(t.exchange.scope, LifeTotalExchangeScope::TwoTargets);

        let opp = json!({
            "exchange": { "schema_version": 1, "scope": "controller_and_opponent" },
            "op": "exchange_two_life_totals",
            "players": ["$controller", "$target.0"]
        });
        let o = parse_exchange_two_life_totals_spec(6, &opp).expect("controller/opponent exchange");
        assert_eq!(
            o.exchange.scope,
            LifeTotalExchangeScope::ControllerAndOpponent
        );

        let mismatched = json!({
            "exchange": { "schema_version": 1, "scope": "controller_and_opponent" },
            "op": "exchange_two_life_totals",
            "players": ["$target.0", "$target.1"]
        });
        assert!(parse_exchange_two_life_totals_spec(6, &mismatched).is_err());
    }

    #[test]
    fn parses_remove_chosen_counter_v1_and_v2_and_rejects_unknown_keys() {
        let v1 = json!({
            "card": "$target.0",
            "op": "remove_chosen_counter",
            "schema_version": 1,
            "source": "$source"
        });
        let r1 = parse_remove_chosen_counter_spec(6, &v1).expect("remove counter v1");
        assert_eq!(r1.maximum, None);

        let v2 = json!({
            "card": "$target.0",
            "maximum": 3,
            "op": "remove_chosen_counter",
            "schema_version": 2,
            "source": "$source"
        });
        let r2 = parse_remove_chosen_counter_spec(6, &v2).expect("remove counter v2");
        assert_eq!(r2.maximum, Some(3));

        let extra_key = json!({
            "card": "$target.0",
            "maximum": 3,
            "op": "remove_chosen_counter",
            "schema_version": 2,
            "source": "$source",
            "unexpected": true
        });
        assert!(parse_remove_chosen_counter_spec(6, &extra_key).is_err());

        let v1_with_max = json!({
            "card": "$target.0",
            "maximum": 1,
            "op": "remove_chosen_counter",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(parse_remove_chosen_counter_spec(6, &v1_with_max).is_err());
    }
}
