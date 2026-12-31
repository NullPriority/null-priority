//! W8_HOOKLIST:
//! Additive Wave 8O zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #901..#960 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (16/16 cards matched; see `w8_reports/w8o_15_tail_l.json`).
//!
//! Covered clusters (16 total blocked_native findings across 16 unique cards):
//! 1. Rank #905 (2 cards): `place_chosen_counter` (`PlaceChosenCounterSpec`).
//! 2. Rank #907 (2 cards): `resolve_library_bottom_creature_result`
//!    (`ResolveLibraryBottomCreatureResultSpec` covering
//!    `target_player_creature_token` and `controller_source_power_entry`).
//! 3. Rank #908 (2 cards): `adjust_each_counter_kind_on_target`
//!    (`AdjustEachCounterKindOnTargetSpec`).
//! 4. Rank #909 (2 cards): `opponent_choose_lone_blocker`
//!    (`OpponentChooseLoneBlockerSpec`).
//! 5. Rank #916 (2 cards): `choose_cards_apnap` with
//!    `apnap_counter_attack_truce_version` (`ApnapCounterAttackTruceSpec`).
//! 6. Rank #923 (2 cards): `reanimate` with `reanimation_subtype_counters`
//!    (`ReanimationSubtypeCountersSpec`).
//! 7. Rank #924 (2 cards): `counter_stack_target` / `destroy` with
//!    `resolution_target_color` (`ResolutionTargetColorSpec`).
//! 8. Rank #926 (2 cards): `modify_all_matching_permanents_until_end_of_turn`
//!    with `combat_keyword_share_version` (`CombatKeywordShareSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_l;` alongside sibling `w8_*` modules.
//! 2. Rank #905 (`place_chosen_counter`): in `instructions.rs` opcode dispatch
//!    when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_l::parse_place_chosen_counter_spec(ctx.schema_version, node)`.
//! 3. Rank #907 (`resolve_library_bottom_creature_result`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_l::parse_resolve_library_bottom_creature_result_spec(ctx.schema_version, node)`.
//! 4. Rank #908 (`adjust_each_counter_kind_on_target`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_l::parse_adjust_each_counter_kind_on_target_spec(ctx.schema_version, node)`.
//! 5. Rank #909 (`opponent_choose_lone_blocker`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_l::parse_opponent_choose_lone_blocker_spec(ctx.schema_version, node)`.
//! 6. Rank #916 (`apnap_counter_attack_truce_version`): in `choose_cards_apnap`
//!    lowering when `ctx.schema_version >= 6` and key
//!    `apnap_counter_attack_truce_version` is present, validate via
//!    `super::w8_tail_clusters_l::parse_apnap_counter_attack_truce_spec(ctx.schema_version, node)`.
//! 7. Rank #923 (`reanimation_subtype_counters`): in `w9_reanimate_gy.rs` when
//!    `ctx.schema_version >= 6` and key `reanimation_subtype_counters` is
//!    present, validate via
//!    `super::w8_tail_clusters_l::parse_reanimation_subtype_counters_spec(ctx.schema_version, node)`.
//! 8. Rank #924 (`resolution_target_color`): in `counter_stack_target` and
//!    `destroy` lowering when `ctx.schema_version >= 6` and key
//!    `resolution_target_color` is present, validate via
//!    `super::w8_tail_clusters_l::parse_resolution_target_color_spec(ctx.schema_version, node)`.
//! 9. Rank #926 (`combat_keyword_share_version`): in
//!    `modify_all_matching_permanents_until_end_of_turn` lowering when
//!    `ctx.schema_version >= 6` and key `combat_keyword_share_version` is
//!    present, validate via
//!    `super::w8_tail_clusters_l::parse_combat_keyword_share_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_L_SCHEMA_VERSION: u16 = 6;

const PLACE_CHOSEN_COUNTER_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];

const RESOLVE_LIB_BOTTOM_EXACT_KEYS: &[&str] = &["op", "player", "result", "schema_version"];
const LIB_BOTTOM_TOKEN_RESULT_KEYS: &[&str] = &["kind", "token"];
const LIB_BOTTOM_TOKEN_EXACT_KEYS: &[&str] =
    &["characteristics", "controller", "name", "op", "quantity"];
const LIB_BOTTOM_TOKEN_CHARS_EXACT_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const LIB_BOTTOM_SOURCE_POWER_RESULT_KEYS: &[&str] = &["kind", "source_power"];
const SCALAR_SOURCE_POWER_EXACT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

const ADJUST_EACH_COUNTER_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];

const OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS: &[&str] = &[
    "op",
    "opponent_choose_lone_blocker_version",
    "player",
    "restriction",
];

const APNAP_TRUCE_EXACT_KEYS: &[&str] = &[
    "actor",
    "apnap_counter_attack_truce_version",
    "count",
    "op",
    "players",
    "predicate",
    "prompt",
    "then",
    "zone",
];
const PREDICATE_EXACT_KEYS: &[&str] = &[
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

const REANIMATE_SUBTYPE_COUNTERS_EXACT_KEYS: &[&str] = &[
    "card",
    "controller",
    "op",
    "reanimation_subtype_counters",
    "schema_version",
    "tapped",
];
const SUBTYPE_COUNTERS_INNER_EXACT_KEYS: &[&str] =
    &["amount", "counter", "schema_version", "subtype"];

const RESOLUTION_COLOR_COUNTER_KEYS: &[&str] = &["op", "resolution_target_color", "stack"];
const RESOLUTION_COLOR_DESTROY_KEYS: &[&str] = &["card", "op", "resolution_target_color"];
const RESOLUTION_COLOR_INNER_EXACT_KEYS: &[&str] = &["color", "schema_version"];

const COMBAT_KEYWORD_SHARE_EXACT_KEYS: &[&str] =
    &["combat_keyword_share_version", "op", "predicate"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_L_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_L_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} key mismatch: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let s = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if s.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(s.to_owned())
}

fn exact_opt_str(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) if !s.trim().is_empty() => Ok(Some(s.clone())),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a non-empty string"
        ))),
    }
}

fn exact_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key} entries must be strings"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key} entries must be non-empty"
            )));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_opt_bool(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Bool(b)) => Ok(Some(*b)),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a boolean"
        ))),
    }
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {n}")))
}

fn exact_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i32> {
    let n = map
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a signed integer")))?;
    i32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32: {n}")))
}

fn parse_strict_predicate(value: &Value, label: &str) -> LoweringResult<W8TailLPredicateSpec> {
    let map = expect_exact_object(value, PREDICATE_EXACT_KEYS, label)?;
    let zones = exact_str_list(map, "zones", label)?;
    if zones.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.zones must be non-empty"
        )));
    }
    Ok(W8TailLPredicateSpec {
        colors_all: exact_str_list(map, "colors_all", label)?,
        colors_any: exact_str_list(map, "colors_any", label)?,
        controller: exact_opt_str(map, "controller", label)?,
        exclude_ref: exact_opt_str(map, "exclude_ref", label)?,
        excluded_types: exact_str_list(map, "excluded_types", label)?,
        include_phased_out: exact_bool(map, "include_phased_out", label)?,
        keywords_all: exact_str_list(map, "keywords_all", label)?,
        known_to_actor: exact_opt_bool(map, "known_to_actor", label)?,
        owner: exact_opt_str(map, "owner", label)?,
        subtypes_all: exact_str_list(map, "subtypes_all", label)?,
        supertypes_all: exact_str_list(map, "supertypes_all", label)?,
        tapped: exact_opt_bool(map, "tapped", label)?,
        token: exact_opt_bool(map, "token", label)?,
        types_all: exact_str_list(map, "types_all", label)?,
        types_any: exact_str_list(map, "types_any", label)?,
        zones,
    })
}

// ---------------------------------------------------------------------------
// Shared Strict Predicate Spec
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8TailLPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

// ---------------------------------------------------------------------------
// 1. Rank #905: `place_chosen_counter`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceChosenCounterSpec {
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub target: String,
}

pub fn parse_place_chosen_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceChosenCounterSpec> {
    const LABEL: &str = "place_chosen_counter";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, PLACE_CHOSEN_COUNTER_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "place_chosen_counter" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected place_chosen_counter, got {op}"
        )));
    }
    let node_schema = exact_u16(map, "schema_version", LABEL)?;
    if node_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {node_schema}"
        )));
    }
    Ok(PlaceChosenCounterSpec {
        op,
        schema_version: node_schema,
        source: exact_nonempty_str(map, "source", LABEL)?,
        target: exact_nonempty_str(map, "target", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #907: `resolve_library_bottom_creature_result`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryBottomTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryBottomTokenSpec {
    pub characteristics: LibraryBottomTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScalarSourcePowerSpec {
    pub binding_id: Option<String>,
    pub characteristic: String,
    pub coefficient: i32,
    pub history_fact: Option<String>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum LibraryBottomCreatureResultSpec {
    TargetPlayerCreatureToken { token: LibraryBottomTokenSpec },
    ControllerSourcePowerEntry { source_power: ScalarSourcePowerSpec },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveLibraryBottomCreatureResultSpec {
    pub op: String,
    pub player: String,
    pub result: LibraryBottomCreatureResultSpec,
    pub schema_version: u16,
}

pub fn parse_resolve_library_bottom_creature_result_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ResolveLibraryBottomCreatureResultSpec> {
    const LABEL: &str = "resolve_library_bottom_creature_result";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, RESOLVE_LIB_BOTTOM_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "resolve_library_bottom_creature_result" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected resolve_library_bottom_creature_result, got {op}"
        )));
    }
    let player = exact_nonempty_str(map, "player", LABEL)?;
    let node_schema = exact_u16(map, "schema_version", LABEL)?;
    if node_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {node_schema}"
        )));
    }
    let result_val = map.get("result").unwrap_or(&Value::Null);
    let result_map = result_val
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.result must be an object")))?;
    let kind = exact_nonempty_str(result_map, "kind", &format!("{LABEL}.result"))?;
    let result = match kind.as_str() {
        "target_player_creature_token" => {
            expect_exact_object(result_val, LIB_BOTTOM_TOKEN_RESULT_KEYS, &format!("{LABEL}.result"))?;
            let tok_val = result_map.get("token").unwrap_or(&Value::Null);
            let tok_map = expect_exact_object(
                tok_val,
                LIB_BOTTOM_TOKEN_EXACT_KEYS,
                &format!("{LABEL}.result.token"),
            )?;
            let tok_op = exact_nonempty_str(tok_map, "op", &format!("{LABEL}.result.token"))?;
            if tok_op != "create_token" {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.token.op expected create_token, got {tok_op}"
                )));
            }
            let quantity = exact_u16(tok_map, "quantity", &format!("{LABEL}.result.token"))?;
            if quantity < 1 {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.token.quantity must be >= 1"
                )));
            }
            let chars_map = expect_exact_object(
                tok_map.get("characteristics").unwrap_or(&Value::Null),
                LIB_BOTTOM_TOKEN_CHARS_EXACT_KEYS,
                &format!("{LABEL}.result.token.characteristics"),
            )?;
            let lit_ver = exact_u16(
                chars_map,
                "literal_token_name_version",
                &format!("{LABEL}.result.token.characteristics"),
            )?;
            if lit_ver < 1 {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.token.characteristics.literal_token_name_version must be >= 1"
                )));
            }
            LibraryBottomCreatureResultSpec::TargetPlayerCreatureToken {
                token: LibraryBottomTokenSpec {
                    characteristics: LibraryBottomTokenCharacteristicsSpec {
                        colors: exact_str_list(
                            chars_map,
                            "colors",
                            &format!("{LABEL}.result.token.characteristics"),
                        )?,
                        literal_token_name_version: lit_ver,
                        power: exact_nonempty_str(
                            chars_map,
                            "power",
                            &format!("{LABEL}.result.token.characteristics"),
                        )?,
                        toughness: exact_nonempty_str(
                            chars_map,
                            "toughness",
                            &format!("{LABEL}.result.token.characteristics"),
                        )?,
                        type_line: exact_nonempty_str(
                            chars_map,
                            "type_line",
                            &format!("{LABEL}.result.token.characteristics"),
                        )?,
                    },
                    controller: exact_nonempty_str(
                        tok_map,
                        "controller",
                        &format!("{LABEL}.result.token"),
                    )?,
                    name: exact_nonempty_str(tok_map, "name", &format!("{LABEL}.result.token"))?,
                    op: tok_op,
                    quantity,
                },
            }
        }
        "controller_source_power_entry" => {
            expect_exact_object(
                result_val,
                LIB_BOTTOM_SOURCE_POWER_RESULT_KEYS,
                &format!("{LABEL}.result"),
            )?;
            let sp_map = expect_exact_object(
                result_map.get("source_power").unwrap_or(&Value::Null),
                SCALAR_SOURCE_POWER_EXACT_KEYS,
                &format!("{LABEL}.result.source_power"),
            )?;
            let sp_schema = exact_u16(
                sp_map,
                "schema_version",
                &format!("{LABEL}.result.source_power"),
            )?;
            if sp_schema < 1 {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.source_power.schema_version must be >= 1"
                )));
            }
            let sp_kind =
                exact_nonempty_str(sp_map, "kind", &format!("{LABEL}.result.source_power"))?;
            if sp_kind != "scalar_effect_amount" {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.source_power.kind expected scalar_effect_amount, got {sp_kind}"
                )));
            }
            let characteristic = exact_nonempty_str(
                sp_map,
                "characteristic",
                &format!("{LABEL}.result.source_power"),
            )?;
            if characteristic != "power" {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.source_power.characteristic expected power, got {characteristic}"
                )));
            }
            let origin =
                exact_nonempty_str(sp_map, "origin", &format!("{LABEL}.result.source_power"))?;
            if origin != "source_characteristic" {
                return Err(LoweringError::native(format!(
                    "{LABEL}.result.source_power.origin expected source_characteristic, got {origin}"
                )));
            }
            LibraryBottomCreatureResultSpec::ControllerSourcePowerEntry {
                source_power: ScalarSourcePowerSpec {
                    binding_id: exact_opt_str(
                        sp_map,
                        "binding_id",
                        &format!("{LABEL}.result.source_power"),
                    )?,
                    characteristic,
                    coefficient: exact_i32(
                        sp_map,
                        "coefficient",
                        &format!("{LABEL}.result.source_power"),
                    )?,
                    history_fact: exact_opt_str(
                        sp_map,
                        "history_fact",
                        &format!("{LABEL}.result.source_power"),
                    )?,
                    kind: sp_kind,
                    origin,
                    schema_version: sp_schema,
                },
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.result.kind unsupported variant: {other}"
            )));
        }
    };
    Ok(ResolveLibraryBottomCreatureResultSpec {
        op,
        player,
        result,
        schema_version: node_schema,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #908: `adjust_each_counter_kind_on_target`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdjustEachCounterKindOnTargetSpec {
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub target: String,
}

pub fn parse_adjust_each_counter_kind_on_target_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AdjustEachCounterKindOnTargetSpec> {
    const LABEL: &str = "adjust_each_counter_kind_on_target";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ADJUST_EACH_COUNTER_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "adjust_each_counter_kind_on_target" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected adjust_each_counter_kind_on_target, got {op}"
        )));
    }
    let node_schema = exact_u16(map, "schema_version", LABEL)?;
    if node_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {node_schema}"
        )));
    }
    Ok(AdjustEachCounterKindOnTargetSpec {
        op,
        schema_version: node_schema,
        source: exact_nonempty_str(map, "source", LABEL)?,
        target: exact_nonempty_str(map, "target", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #909: `opponent_choose_lone_blocker`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentChooseLoneBlockerSpec {
    pub op: String,
    pub opponent_choose_lone_blocker_version: u16,
    pub player: String,
    pub restriction: String,
}

pub fn parse_opponent_choose_lone_blocker_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OpponentChooseLoneBlockerSpec> {
    const LABEL: &str = "opponent_choose_lone_blocker";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "opponent_choose_lone_blocker" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected opponent_choose_lone_blocker, got {op}"
        )));
    }
    let ver = exact_u16(map, "opponent_choose_lone_blocker_version", LABEL)?;
    if ver < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.opponent_choose_lone_blocker_version must be >= 1, got {ver}"
        )));
    }
    let restriction = exact_nonempty_str(map, "restriction", LABEL)?;
    if restriction != "cant_block" {
        return Err(LoweringError::native(format!(
            "{LABEL}.restriction expected cant_block, got {restriction}"
        )));
    }
    Ok(OpponentChooseLoneBlockerSpec {
        op,
        opponent_choose_lone_blocker_version: ver,
        player: exact_nonempty_str(map, "player", LABEL)?,
        restriction,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #916: `choose_cards_apnap` with `apnap_counter_attack_truce_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapCounterAttackTruceSpec {
    pub actor: String,
    pub apnap_counter_attack_truce_version: u16,
    pub count: u16,
    pub op: String,
    pub players: String,
    pub predicate: W8TailLPredicateSpec,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_apnap_counter_attack_truce_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApnapCounterAttackTruceSpec> {
    const LABEL: &str = "apnap_counter_attack_truce";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, APNAP_TRUCE_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected choose_cards_apnap, got {op}"
        )));
    }
    let ver = exact_u16(map, "apnap_counter_attack_truce_version", LABEL)?;
    if !matches!(ver, 1 | 2) {
        return Err(LoweringError::native(format!(
            "{LABEL}.apnap_counter_attack_truce_version expected 1 or 2, got {ver}"
        )));
    }
    let count = exact_u16(map, "count", LABEL)?;
    if count < 1 {
        return Err(LoweringError::native(format!("{LABEL}.count must be >= 1")));
    }
    let then = exact_nonempty_str(map, "then", LABEL)?;
    if then != "counter_attack_truce" {
        return Err(LoweringError::native(format!(
            "{LABEL}.then expected counter_attack_truce, got {then}"
        )));
    }
    let predicate = parse_strict_predicate(
        map.get("predicate").unwrap_or(&Value::Null),
        &format!("{LABEL}.predicate"),
    )?;
    Ok(ApnapCounterAttackTruceSpec {
        actor: exact_nonempty_str(map, "actor", LABEL)?,
        apnap_counter_attack_truce_version: ver,
        count,
        op,
        players: exact_nonempty_str(map, "players", LABEL)?,
        predicate,
        prompt: exact_nonempty_str(map, "prompt", LABEL)?,
        then,
        zone: exact_nonempty_str(map, "zone", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #923: `reanimate` with `reanimation_subtype_counters`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimationSubtypeCountersInnerSpec {
    pub amount: u16,
    pub counter: String,
    pub schema_version: u16,
    pub subtype: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimationSubtypeCountersSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub reanimation_subtype_counters: ReanimationSubtypeCountersInnerSpec,
    pub schema_version: u16,
    pub tapped: bool,
}

pub fn parse_reanimation_subtype_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReanimationSubtypeCountersSpec> {
    const LABEL: &str = "reanimation_subtype_counters";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, REANIMATE_SUBTYPE_COUNTERS_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "reanimate" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected reanimate, got {op}"
        )));
    }
    let node_schema = exact_u16(map, "schema_version", LABEL)?;
    if node_schema < 113 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 113, got {node_schema}"
        )));
    }
    let inner_map = expect_exact_object(
        map.get("reanimation_subtype_counters").unwrap_or(&Value::Null),
        SUBTYPE_COUNTERS_INNER_EXACT_KEYS,
        &format!("{LABEL}.inner"),
    )?;
    let amount = exact_u16(inner_map, "amount", &format!("{LABEL}.inner"))?;
    if amount < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.inner.amount must be >= 1"
        )));
    }
    let inner_schema = exact_u16(inner_map, "schema_version", &format!("{LABEL}.inner"))?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.inner.schema_version must be >= 1"
        )));
    }
    Ok(ReanimationSubtypeCountersSpec {
        card: exact_nonempty_str(map, "card", LABEL)?,
        controller: exact_nonempty_str(map, "controller", LABEL)?,
        op,
        reanimation_subtype_counters: ReanimationSubtypeCountersInnerSpec {
            amount,
            counter: exact_nonempty_str(inner_map, "counter", &format!("{LABEL}.inner"))?,
            schema_version: inner_schema,
            subtype: exact_nonempty_str(inner_map, "subtype", &format!("{LABEL}.inner"))?,
        },
        schema_version: node_schema,
        tapped: exact_bool(map, "tapped", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #924: `resolution_target_color` on `counter_stack_target` / `destroy`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionTargetColorInnerSpec {
    pub color: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "op", rename_all = "snake_case")]
pub enum ResolutionTargetColorSpec {
    CounterStackTarget {
        resolution_target_color: ResolutionTargetColorInnerSpec,
        stack: String,
    },
    Destroy {
        card: String,
        resolution_target_color: ResolutionTargetColorInnerSpec,
    },
}

fn parse_resolution_color_inner(
    value: &Value,
    label: &str,
) -> LoweringResult<ResolutionTargetColorInnerSpec> {
    let map = expect_exact_object(value, RESOLUTION_COLOR_INNER_EXACT_KEYS, label)?;
    let color = exact_nonempty_str(map, "color", label)?;
    if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G") {
        return Err(LoweringError::native(format!(
            "{label}.color expected W/U/B/R/G, got {color}"
        )));
    }
    let inner_schema = exact_u16(map, "schema_version", label)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    Ok(ResolutionTargetColorInnerSpec {
        color,
        schema_version: inner_schema,
    })
}

pub fn parse_resolution_target_color_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ResolutionTargetColorSpec> {
    const LABEL: &str = "resolution_target_color";
    require_schema_v6(schema_version, LABEL)?;
    let raw = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} must be a JSON object")))?;
    let op = exact_nonempty_str(raw, "op", LABEL)?;
    match op.as_str() {
        "counter_stack_target" => {
            let map = expect_exact_object(value, RESOLUTION_COLOR_COUNTER_KEYS, LABEL)?;
            Ok(ResolutionTargetColorSpec::CounterStackTarget {
                resolution_target_color: parse_resolution_color_inner(
                    map.get("resolution_target_color").unwrap_or(&Value::Null),
                    &format!("{LABEL}.inner"),
                )?,
                stack: exact_nonempty_str(map, "stack", LABEL)?,
            })
        }
        "destroy" => {
            let map = expect_exact_object(value, RESOLUTION_COLOR_DESTROY_KEYS, LABEL)?;
            Ok(ResolutionTargetColorSpec::Destroy {
                card: exact_nonempty_str(map, "card", LABEL)?,
                resolution_target_color: parse_resolution_color_inner(
                    map.get("resolution_target_color").unwrap_or(&Value::Null),
                    &format!("{LABEL}.inner"),
                )?,
            })
        }
        other => Err(LoweringError::native(format!(
            "{LABEL}.op expected counter_stack_target or destroy, got {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 8. Rank #926: `combat_keyword_share_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatKeywordShareSpec {
    pub combat_keyword_share_version: u16,
    pub op: String,
    pub predicate: W8TailLPredicateSpec,
}

pub fn parse_combat_keyword_share_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CombatKeywordShareSpec> {
    const LABEL: &str = "combat_keyword_share";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, COMBAT_KEYWORD_SHARE_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op expected modify_all_matching_permanents_until_end_of_turn, got {op}"
        )));
    }
    let ver = exact_u16(map, "combat_keyword_share_version", LABEL)?;
    if !matches!(ver, 1 | 2) {
        return Err(LoweringError::native(format!(
            "{LABEL}.combat_keyword_share_version expected 1 or 2, got {ver}"
        )));
    }
    let predicate = parse_strict_predicate(
        map.get("predicate").unwrap_or(&Value::Null),
        &format!("{LABEL}.predicate"),
    )?;
    Ok(CombatKeywordShareSpec {
        combat_keyword_share_version: ver,
        op,
        predicate,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 parsers + schema_v6/key gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let place = json!({
            "op": "place_chosen_counter",
            "schema_version": 1,
            "source": "$source",
            "target": "$target.0"
        });
        assert!(parse_place_chosen_counter_spec(5, &place).is_err());

        let extra = json!({
            "op": "place_chosen_counter",
            "schema_version": 1,
            "source": "$source",
            "target": "$target.0",
            "unexpected": true
        });
        assert!(parse_place_chosen_counter_spec(6, &extra).is_err());

        let ok = parse_place_chosen_counter_spec(6, &place).expect("valid place_chosen_counter");
        assert_eq!(ok.source, "$source");
        assert_eq!(ok.target, "$target.0");
    }

    #[test]
    fn parses_resolve_library_bottom_creature_result_variants() {
        let tok = json!({
            "op": "resolve_library_bottom_creature_result",
            "player": "$target.0",
            "schema_version": 1,
            "result": {
                "kind": "target_player_creature_token",
                "token": {
                    "op": "create_token",
                    "name": "Zombie Token",
                    "controller": "$controller",
                    "quantity": 1,
                    "characteristics": {
                        "colors": ["B"],
                        "literal_token_name_version": 1,
                        "power": "2",
                        "toughness": "2",
                        "type_line": "Token Creature — Zombie"
                    }
                }
            }
        });
        let parsed_tok =
            parse_resolve_library_bottom_creature_result_spec(6, &tok).expect("token ok");
        assert!(matches!(
            parsed_tok.result,
            LibraryBottomCreatureResultSpec::TargetPlayerCreatureToken { .. }
        ));

        let sp = json!({
            "op": "resolve_library_bottom_creature_result",
            "player": "$controller",
            "schema_version": 1,
            "result": {
                "kind": "controller_source_power_entry",
                "source_power": {
                    "binding_id": null,
                    "characteristic": "power",
                    "coefficient": 1,
                    "history_fact": null,
                    "kind": "scalar_effect_amount",
                    "origin": "source_characteristic",
                    "schema_version": 1
                }
            }
        });
        let parsed_sp =
            parse_resolve_library_bottom_creature_result_spec(6, &sp).expect("source_power ok");
        assert!(matches!(
            parsed_sp.result,
            LibraryBottomCreatureResultSpec::ControllerSourcePowerEntry { .. }
        ));
    }

    #[test]
    fn parses_adjust_counters_and_lone_blocker() {
        let adjust = json!({
            "op": "adjust_each_counter_kind_on_target",
            "schema_version": 1,
            "source": "$source",
            "target": "$target.0"
        });
        let parsed_adj =
            parse_adjust_each_counter_kind_on_target_spec(6, &adjust).expect("adjust ok");
        assert_eq!(parsed_adj.target, "$target.0");

        let blocker = json!({
            "op": "opponent_choose_lone_blocker",
            "opponent_choose_lone_blocker_version": 1,
            "player": "$target.0",
            "restriction": "cant_block"
        });
        let parsed_blk = parse_opponent_choose_lone_blocker_spec(6, &blocker).expect("blocker ok");
        assert_eq!(parsed_blk.restriction, "cant_block");

        let bad_blk = json!({
            "op": "opponent_choose_lone_blocker",
            "opponent_choose_lone_blocker_version": 1,
            "player": "$target.0",
            "restriction": "cant_attack"
        });
        assert!(parse_opponent_choose_lone_blocker_spec(6, &bad_blk).is_err());
    }

    #[test]
    fn parses_apnap_truce_and_reanimation_subtype_counters() {
        let pred = json!({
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
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        });
        let truce = json!({
            "actor": "$controller",
            "apnap_counter_attack_truce_version": 2,
            "count": 1,
            "op": "choose_cards_apnap",
            "players": "all",
            "predicate": pred,
            "prompt": "Choose a creature you control to receive two +1/+1 counters, or decline.",
            "then": "counter_attack_truce",
            "zone": "battlefield"
        });
        let parsed_truce = parse_apnap_counter_attack_truce_spec(6, &truce).expect("truce ok");
        assert_eq!(parsed_truce.apnap_counter_attack_truce_version, 2);

        let reanim = json!({
            "card": "$target.0",
            "controller": "$controller",
            "op": "reanimate",
            "reanimation_subtype_counters": {
                "amount": 2,
                "counter": "+1/+1",
                "schema_version": 1,
                "subtype": "dragon"
            },
            "schema_version": 113,
            "tapped": false
        });
        let parsed_reanim = parse_reanimation_subtype_counters_spec(6, &reanim).expect("reanim ok");
        assert_eq!(parsed_reanim.reanimation_subtype_counters.subtype, "dragon");
    }

    #[test]
    fn parses_resolution_target_color_and_combat_keyword_share() {
        let counter = json!({
            "op": "counter_stack_target",
            "resolution_target_color": { "color": "R", "schema_version": 1 },
            "stack": "$target.0"
        });
        let parsed_counter =
            parse_resolution_target_color_spec(6, &counter).expect("counter color ok");
        assert!(matches!(
            parsed_counter,
            ResolutionTargetColorSpec::CounterStackTarget { .. }
        ));

        let destroy = json!({
            "card": "$target.0",
            "op": "destroy",
            "resolution_target_color": { "color": "U", "schema_version": 1 }
        });
        let parsed_destroy =
            parse_resolution_target_color_spec(6, &destroy).expect("destroy color ok");
        assert!(matches!(
            parsed_destroy,
            ResolutionTargetColorSpec::Destroy { .. }
        ));

        let share = json!({
            "combat_keyword_share_version": 2,
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        });
        let parsed_share = parse_combat_keyword_share_spec(6, &share).expect("share ok");
        assert_eq!(parsed_share.combat_keyword_share_version, 2);
    }
}
