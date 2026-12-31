//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering 8 uncovered native error
//! clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #1021..#1080 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 cards matched; see `w8_reports/w8p_02_tail_n.json`).
//!
//! Covered clusters (8 total blocked_native findings across 8 unique cards):
//! 1. Rank #1022 (1 card): `choose_objects` with
//!    `token_entry_resolution_ordinal` (`TokenEntryResolutionOrdinalSpec`).
//! 2. Rank #1026 (1 card): `combat.declaration` restriction template
//!    `intrinsic-source-power-block-prohibition-v1`
//!    (`IntrinsicSourcePowerBlockProhibitionSpec`).
//! 3. Rank #1027 (1 card): `first_spell_reveal_top` opcode
//!    (`FirstSpellRevealTopSpec`).
//! 4. Rank #1035 (1 card): `fixed_library_selection` with
//!    `attacking_entry`, `entry_tapped`, `indestructible_eot`,
//!    `selected_destination`, and `schema_version`
//!    (`FixedLibrarySelectionAttackingEntrySpec`).
//! 5. Rank #1049 (1 card): `grant_turn_spell_source_color_protection` opcode
//!    (`GrantTurnSpellSourceColorProtectionSpec`).
//! 6. Rank #1051 (1 card): `exile_public_graveyard_targets` with
//!    `linked_graveyard_mana_pair` and `linked_graveyard_mana_source`
//!    (`ExilePublicGraveyardLinkedManaSpec`).
//! 7. Rank #1078 (1 card): `combat.declaration` restriction template
//!    `opponent-goaded-creature-block-prohibition-v1`
//!    (`OpponentGoadedCreatureBlockProhibitionSpec`).
//! 8. Rank #1080 (1 card): `move_public_zone_set` with
//!    `state_predicate.counter_absence`
//!    (`MovePublicZoneSetCounterAbsenceSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_n;` alongside sibling `w8_*` modules.
//! 2. Rank #1022 (`token_entry_resolution_ordinal`): in `choose_objects` lowering
//!    when `ctx.schema_version >= 6` and key `token_entry_resolution_ordinal` is present,
//!    validate via `super::w8_tail_clusters_n::parse_token_entry_resolution_ordinal_spec(ctx.schema_version, node)`.
//! 3. Rank #1026 (`intrinsic-source-power-block-prohibition-v1`): in static
//!    declaration restriction lowering when `ctx.schema_version >= 6`,
//!    validate via `super::w8_tail_clusters_n::parse_intrinsic_source_power_block_prohibition_spec(ctx.schema_version, value)`.
//! 4. Rank #1027 (`first_spell_reveal_top`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_n::parse_first_spell_reveal_top_spec(ctx.schema_version, node)`.
//! 5. Rank #1035 (`fixed_library_selection` attacking entry): in
//!    `fixed_library_selection` lowering when `ctx.schema_version >= 6` and
//!    `attacking_entry` is present, validate via
//!    `super::w8_tail_clusters_n::parse_fixed_library_selection_attacking_entry_spec(ctx.schema_version, node)`.
//! 6. Rank #1049 (`grant_turn_spell_source_color_protection`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_n::parse_grant_turn_spell_source_color_protection_spec(ctx.schema_version, node)`.
//! 7. Rank #1051 (`linked_graveyard_mana_pair`): in
//!    `exile_public_graveyard_targets` lowering when `ctx.schema_version >= 6`
//!    and key `linked_graveyard_mana_pair` is present, validate via
//!    `super::w8_tail_clusters_n::parse_exile_public_graveyard_linked_mana_spec(ctx.schema_version, node)`.
//! 8. Rank #1078 (`opponent-goaded-creature-block-prohibition-v1`): in static
//!    declaration restriction lowering when `ctx.schema_version >= 6`,
//!    validate via `super::w8_tail_clusters_n::parse_opponent_goaded_creature_block_prohibition_spec(ctx.schema_version, value)`.
//! 9. Rank #1080 (`counter_absence` state predicate): in `move_public_zone_set`
//!    lowering when `ctx.schema_version >= 6` and `query.state_predicate.counter_absence`
//!    is present, validate via
//!    `super::w8_tail_clusters_n::parse_move_public_zone_set_counter_absence_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_N_SCHEMA_VERSION: u16 = 6;

const TOKEN_ENTRY_RESOLUTION_ORDINAL_KEYS: &[&str] = &["op", "token_entry_resolution_ordinal"];

const DECLARATION_RESTRICTION_KEYS: &[&str] = &[
    "applies_when_condition",
    "condition",
    "count",
    "declarations",
    "includes_planeswalkers",
    "matching",
    "mode",
    "opposing",
    "option_relation",
    "scope",
    "subject",
    "template_id",
];

const DECLARATION_FILTER_KEYS: &[&str] = &[
    "additional_stats",
    "colors_any",
    "colors_none",
    "enchanted",
    "goaded",
    "has_any_counter",
    "keywords_any",
    "keywords_none",
    "stat",
    "subtypes_any",
    "subtypes_none",
    "supertypes_any",
    "supertypes_none",
    "tapped",
    "token",
    "types_any",
    "types_none",
];

const STAT_COMPARISON_KEYS: &[&str] = &["operand", "operator", "stat", "value"];

const FIRST_SPELL_REVEAL_TOP_KEYS: &[&str] = &["op", "player", "schema_version"];

const FIXED_LIBRARY_SELECTION_ATTACKING_KEYS: &[&str] = &[
    "attacking_entry",
    "entry_tapped",
    "indestructible_eot",
    "look_count",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
];

const LIBRARY_PREDICATE_KEYS: &[&str] = &[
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

const GRANT_TURN_COLOR_PROTECTION_KEYS: &[&str] = &["colors", "op", "player", "schema_version"];

const EXILE_GY_LINKED_MANA_KEYS: &[&str] = &[
    "cards",
    "linked_graveyard_mana_pair",
    "linked_graveyard_mana_source",
    "maximum_targets",
    "op",
];

const MOVE_PUBLIC_ZONE_SET_KEYS: &[&str] = &["op", "set", "source"];

const PUBLIC_ZONE_SET_KEYS: &[&str] = &[
    "destination",
    "exclude_source",
    "origin",
    "query",
    "relation_axis",
    "schema_version",
    "seat_relation",
    "target_seat",
];

const PUBLIC_ZONE_QUERY_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const COUNTER_ABSENCE_PREDICATE_KEYS: &[&str] = &["counter_absence"];
const COUNTER_ABSENCE_INNER_KEYS: &[&str] = &["counter_name"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_N_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_N_SCHEMA_VERSION}, got {schema_version}"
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
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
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
    Ok(s.to_string())
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a bool")))
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {raw}")))
}

fn exact_opt_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) if !s.trim().is_empty() => Ok(Some(s.clone())),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a non-empty string"
        ))),
    }
}

fn exact_opt_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Bool(b)) => Ok(Some(*b)),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a bool"
        ))),
    }
}

fn exact_str_vec(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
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
        out.push(s.to_string());
    }
    Ok(out)
}

fn exact_empty_str_vec(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let out = exact_str_vec(map, key, label)?;
    Ok(out)
}

fn parse_stat_comparison(value: &Value, label: &str) -> LoweringResult<Option<StatComparisonSpec>> {
    if value.is_null() {
        return Ok(None);
    }
    let map = expect_exact_object(value, STAT_COMPARISON_KEYS, label)?;
    let operand = exact_nonempty_str(map, "operand", label)?;
    let operator = exact_nonempty_str(map, "operator", label)?;
    let stat = exact_nonempty_str(map, "stat", label)?;
    let num_value = match map.get("value") {
        Some(Value::Null) => None,
        Some(Value::Number(n)) => n
            .as_i64()
            .ok_or_else(|| LoweringError::native(format!("{label}.value must be an integer")))
            .map(Some)?,
        _ => {
            return Err(LoweringError::native(format!(
                "{label}.value must be null or an integer"
            )))
        }
    };
    Ok(Some(StatComparisonSpec {
        operand,
        operator,
        stat,
        value: num_value,
    }))
}

fn parse_declaration_filter(value: &Value, label: &str) -> LoweringResult<DeclarationFilterSpec> {
    let map = expect_exact_object(value, DECLARATION_FILTER_KEYS, label)?;
    let additional_stats = map
        .get("additional_stats")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.additional_stats must be an array")))?;
    let mut parsed_additional = Vec::with_capacity(additional_stats.len());
    for entry in additional_stats {
        let Some(spec) = parse_stat_comparison(entry, &format!("{label}.additional_stats[]"))? else {
            return Err(LoweringError::native(format!(
                "{label}.additional_stats entries must not be null"
            )));
        };
        parsed_additional.push(spec);
    }
    let stat = match map.get("stat") {
        Some(v) => parse_stat_comparison(v, &format!("{label}.stat"))?,
        None => {
            return Err(LoweringError::native(format!(
                "{label}.stat is required"
            )))
        }
    };
    Ok(DeclarationFilterSpec {
        additional_stats: parsed_additional,
        colors_any: exact_empty_str_vec(map, "colors_any", label)?,
        colors_none: exact_empty_str_vec(map, "colors_none", label)?,
        enchanted: exact_opt_bool(map, "enchanted", label)?,
        goaded: exact_opt_bool(map, "goaded", label)?,
        has_any_counter: exact_opt_bool(map, "has_any_counter", label)?,
        keywords_any: exact_empty_str_vec(map, "keywords_any", label)?,
        keywords_none: exact_empty_str_vec(map, "keywords_none", label)?,
        stat,
        subtypes_any: exact_empty_str_vec(map, "subtypes_any", label)?,
        subtypes_none: exact_empty_str_vec(map, "subtypes_none", label)?,
        supertypes_any: exact_empty_str_vec(map, "supertypes_any", label)?,
        supertypes_none: exact_empty_str_vec(map, "supertypes_none", label)?,
        tapped: exact_opt_bool(map, "tapped", label)?,
        token: exact_opt_bool(map, "token", label)?,
        types_any: exact_empty_str_vec(map, "types_any", label)?,
        types_none: exact_empty_str_vec(map, "types_none", label)?,
    })
}

// ---------------------------------------------------------------------------
// Shared Declaration Restriction Sub-Structs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StatComparisonSpec {
    pub operand: String,
    pub operator: String,
    pub stat: String,
    pub value: Option<i64>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeclarationFilterSpec {
    pub additional_stats: Vec<StatComparisonSpec>,
    pub colors_any: Vec<String>,
    pub colors_none: Vec<String>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub has_any_counter: Option<bool>,
    pub keywords_any: Vec<String>,
    pub keywords_none: Vec<String>,
    pub stat: Option<StatComparisonSpec>,
    pub subtypes_any: Vec<String>,
    pub subtypes_none: Vec<String>,
    pub supertypes_any: Vec<String>,
    pub supertypes_none: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_any: Vec<String>,
    pub types_none: Vec<String>,
}

// ---------------------------------------------------------------------------
// 1. Rank #1022 — `choose_objects` with `token_entry_resolution_ordinal`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenEntryResolutionOrdinalSpec {
    pub op: String,
    pub token_entry_resolution_ordinal: u16,
}

pub fn parse_token_entry_resolution_ordinal_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TokenEntryResolutionOrdinalSpec> {
    let label = "token_entry_resolution_ordinal";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, TOKEN_ENTRY_RESOLUTION_ORDINAL_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "{label}.op expected choose_objects, got {op}"
        )));
    }
    let ordinal = exact_u16(map, "token_entry_resolution_ordinal", label)?;
    if ordinal == 0 {
        return Err(LoweringError::native(format!(
            "{label}.token_entry_resolution_ordinal must be >= 1"
        )));
    }
    Ok(TokenEntryResolutionOrdinalSpec {
        op,
        token_entry_resolution_ordinal: ordinal,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #1026 — `intrinsic-source-power-block-prohibition-v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicSourcePowerBlockProhibitionSpec {
    pub applies_when_condition: bool,
    pub condition: Option<Value>,
    pub count: u16,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: DeclarationFilterSpec,
    pub mode: String,
    pub opposing: DeclarationFilterSpec,
    pub option_relation: Option<String>,
    pub scope: String,
    pub subject: DeclarationFilterSpec,
    pub template_id: String,
}

pub fn parse_intrinsic_source_power_block_prohibition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<IntrinsicSourcePowerBlockProhibitionSpec> {
    let label = "intrinsic_source_power_block_prohibition";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DECLARATION_RESTRICTION_KEYS, label)?;
    let template_id = exact_nonempty_str(map, "template_id", label)?;
    if template_id != "intrinsic-source-power-block-prohibition-v1" {
        return Err(LoweringError::native(format!(
            "{label}.template_id expected intrinsic-source-power-block-prohibition-v1, got {template_id}"
        )));
    }
    let mode = exact_nonempty_str(map, "mode", label)?;
    if mode != "prohibit" {
        return Err(LoweringError::native(format!(
            "{label}.mode expected prohibit, got {mode}"
        )));
    }
    let scope = exact_nonempty_str(map, "scope", label)?;
    if scope != "self" {
        return Err(LoweringError::native(format!(
            "{label}.scope expected self, got {scope}"
        )));
    }
    let declarations = exact_str_vec(map, "declarations", label)?;
    if declarations != vec!["block".to_string()] {
        return Err(LoweringError::native(format!(
            "{label}.declarations expected [\"block\"], got {declarations:?}"
        )));
    }
    let condition = match map.get("condition") {
        Some(Value::Null) => None,
        Some(v) => Some(v.clone()),
        None => {
            return Err(LoweringError::native(format!(
                "{label}.condition is required"
            )))
        }
    };
    let opposing = parse_declaration_filter(
        map.get("opposing")
            .ok_or_else(|| LoweringError::native(format!("{label}.opposing is required")))?,
        &format!("{label}.opposing"),
    )?;
    let stat = opposing.stat.as_ref().ok_or_else(|| {
        LoweringError::native(format!("{label}.opposing.stat must compare power against source"))
    })?;
    if stat.operand != "source" || stat.stat != "power" || stat.operator != "gt" {
        return Err(LoweringError::native(format!(
            "{label}.opposing.stat expected operand=source, stat=power, operator=gt"
        )));
    }
    Ok(IntrinsicSourcePowerBlockProhibitionSpec {
        applies_when_condition: exact_bool(map, "applies_when_condition", label)?,
        condition,
        count: exact_u16(map, "count", label)?,
        declarations,
        includes_planeswalkers: exact_bool(map, "includes_planeswalkers", label)?,
        matching: parse_declaration_filter(
            map.get("matching")
                .ok_or_else(|| LoweringError::native(format!("{label}.matching is required")))?,
            &format!("{label}.matching"),
        )?,
        mode,
        opposing,
        option_relation: exact_opt_str(map, "option_relation", label)?,
        scope,
        subject: parse_declaration_filter(
            map.get("subject")
                .ok_or_else(|| LoweringError::native(format!("{label}.subject is required")))?,
            &format!("{label}.subject"),
        )?,
        template_id,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #1027 — `first_spell_reveal_top`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FirstSpellRevealTopSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_first_spell_reveal_top_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FirstSpellRevealTopSpec> {
    let label = "first_spell_reveal_top";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, FIRST_SPELL_REVEAL_TOP_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "first_spell_reveal_top" {
        return Err(LoweringError::native(format!(
            "{label}.op expected first_spell_reveal_top, got {op}"
        )));
    }
    let player = exact_nonempty_str(map, "player", label)?;
    let node_schema_version = exact_u16(map, "schema_version", label)?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be >= 1"
        )));
    }
    Ok(FirstSpellRevealTopSpec {
        op,
        player,
        schema_version: node_schema_version,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #1035 — `fixed_library_selection` with attacking entry fields
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<String>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionAttackingEntrySpec {
    pub attacking_entry: bool,
    pub entry_tapped: bool,
    pub indestructible_eot: bool,
    pub look_count: u16,
    pub maximum: u16,
    pub minimum: u16,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Vec<LibraryPredicateSpec>>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: u16,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

fn parse_library_predicate(value: &Value, label: &str) -> LoweringResult<LibraryPredicateSpec> {
    let map = expect_exact_object(value, LIBRARY_PREDICATE_KEYS, label)?;
    let zones = exact_str_vec(map, "zones", label)?;
    if zones.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.zones must be non-empty"
        )));
    }
    Ok(LibraryPredicateSpec {
        colors_all: exact_str_vec(map, "colors_all", label)?,
        colors_any: exact_str_vec(map, "colors_any", label)?,
        controller: exact_opt_str(map, "controller", label)?,
        exclude_ref: exact_opt_str(map, "exclude_ref", label)?,
        excluded_types: exact_str_vec(map, "excluded_types", label)?,
        include_phased_out: exact_bool(map, "include_phased_out", label)?,
        keywords_all: exact_str_vec(map, "keywords_all", label)?,
        known_to_actor: exact_opt_str(map, "known_to_actor", label)?,
        owner: exact_opt_str(map, "owner", label)?,
        subtypes_all: exact_str_vec(map, "subtypes_all", label)?,
        supertypes_all: exact_str_vec(map, "supertypes_all", label)?,
        tapped: exact_opt_bool(map, "tapped", label)?,
        token: exact_opt_bool(map, "token", label)?,
        types_all: exact_str_vec(map, "types_all", label)?,
        types_any: exact_str_vec(map, "types_any", label)?,
        zones,
    })
}

pub fn parse_fixed_library_selection_attacking_entry_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedLibrarySelectionAttackingEntrySpec> {
    let label = "fixed_library_selection_attacking_entry";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, FIXED_LIBRARY_SELECTION_ATTACKING_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "{label}.op expected fixed_library_selection, got {op}"
        )));
    }
    let look_count = exact_u16(map, "look_count", label)?;
    let minimum = exact_u16(map, "minimum", label)?;
    let maximum = exact_u16(map, "maximum", label)?;
    if minimum > maximum {
        return Err(LoweringError::native(format!(
            "{label}: minimum ({minimum}) exceeds maximum ({maximum})"
        )));
    }
    if look_count == 0 {
        return Err(LoweringError::native(format!(
            "{label}.look_count must be >= 1"
        )));
    }
    let groups_raw = map
        .get("predicate_groups")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.predicate_groups must be an array")))?;
    if groups_raw.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.predicate_groups must be non-empty"
        )));
    }
    let mut predicate_groups = Vec::with_capacity(groups_raw.len());
    for (gi, group) in groups_raw.iter().enumerate() {
        let items = group.as_array().ok_or_else(|| {
            LoweringError::native(format!("{label}.predicate_groups[{gi}] must be an array"))
        })?;
        if items.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.predicate_groups[{gi}] must be non-empty"
            )));
        }
        let mut parsed_group = Vec::with_capacity(items.len());
        for (pi, pred) in items.iter().enumerate() {
            parsed_group.push(parse_library_predicate(
                pred,
                &format!("{label}.predicate_groups[{gi}][{pi}]"),
            )?);
        }
        predicate_groups.push(parsed_group);
    }
    let node_schema_version = exact_u16(map, "schema_version", label)?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be >= 1"
        )));
    }
    Ok(FixedLibrarySelectionAttackingEntrySpec {
        attacking_entry: exact_bool(map, "attacking_entry", label)?,
        entry_tapped: exact_bool(map, "entry_tapped", label)?,
        indestructible_eot: exact_bool(map, "indestructible_eot", label)?,
        look_count,
        maximum,
        minimum,
        op,
        player: exact_nonempty_str(map, "player", label)?,
        predicate_groups,
        public_reveal: exact_bool(map, "public_reveal", label)?,
        remainder_destination: exact_nonempty_str(map, "remainder_destination", label)?,
        remainder_order: exact_nonempty_str(map, "remainder_order", label)?,
        schema_version: node_schema_version,
        selected_destination: exact_nonempty_str(map, "selected_destination", label)?,
        selected_reveal: exact_bool(map, "selected_reveal", label)?,
        selection_policy: exact_nonempty_str(map, "selection_policy", label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #1049 — `grant_turn_spell_source_color_protection`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTurnSpellSourceColorProtectionSpec {
    pub colors: Vec<String>,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_grant_turn_spell_source_color_protection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantTurnSpellSourceColorProtectionSpec> {
    let label = "grant_turn_spell_source_color_protection";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GRANT_TURN_COLOR_PROTECTION_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "grant_turn_spell_source_color_protection" {
        return Err(LoweringError::native(format!(
            "{label}.op expected grant_turn_spell_source_color_protection, got {op}"
        )));
    }
    let colors = exact_str_vec(map, "colors", label)?;
    if colors.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.colors must be non-empty"
        )));
    }
    for color in &colors {
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G") {
            return Err(LoweringError::native(format!(
                "{label}.colors contains invalid color symbol {color}"
            )));
        }
    }
    let node_schema_version = exact_u16(map, "schema_version", label)?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be >= 1"
        )));
    }
    Ok(GrantTurnSpellSourceColorProtectionSpec {
        colors,
        op,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: node_schema_version,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #1051 — `exile_public_graveyard_targets` with `linked_graveyard_mana_pair`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardLinkedManaSpec {
    pub cards: String,
    pub linked_graveyard_mana_pair: String,
    pub linked_graveyard_mana_source: String,
    pub maximum_targets: u16,
    pub op: String,
}

pub fn parse_exile_public_graveyard_linked_mana_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExilePublicGraveyardLinkedManaSpec> {
    let label = "exile_public_graveyard_linked_mana";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, EXILE_GY_LINKED_MANA_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "exile_public_graveyard_targets" {
        return Err(LoweringError::native(format!(
            "{label}.op expected exile_public_graveyard_targets, got {op}"
        )));
    }
    let maximum_targets = exact_u16(map, "maximum_targets", label)?;
    if maximum_targets == 0 {
        return Err(LoweringError::native(format!(
            "{label}.maximum_targets must be >= 1"
        )));
    }
    Ok(ExilePublicGraveyardLinkedManaSpec {
        cards: exact_nonempty_str(map, "cards", label)?,
        linked_graveyard_mana_pair: exact_nonempty_str(map, "linked_graveyard_mana_pair", label)?,
        linked_graveyard_mana_source: exact_nonempty_str(
            map,
            "linked_graveyard_mana_source",
            label,
        )?,
        maximum_targets,
        op,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #1078 — `opponent-goaded-creature-block-prohibition-v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentGoadedCreatureBlockProhibitionSpec {
    pub applies_when_condition: bool,
    pub condition: Option<Value>,
    pub count: u16,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: DeclarationFilterSpec,
    pub mode: String,
    pub opposing: DeclarationFilterSpec,
    pub option_relation: Option<String>,
    pub scope: String,
    pub subject: DeclarationFilterSpec,
    pub template_id: String,
}

pub fn parse_opponent_goaded_creature_block_prohibition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OpponentGoadedCreatureBlockProhibitionSpec> {
    let label = "opponent_goaded_creature_block_prohibition";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DECLARATION_RESTRICTION_KEYS, label)?;
    let template_id = exact_nonempty_str(map, "template_id", label)?;
    if template_id != "opponent-goaded-creature-block-prohibition-v1" {
        return Err(LoweringError::native(format!(
            "{label}.template_id expected opponent-goaded-creature-block-prohibition-v1, got {template_id}"
        )));
    }
    let mode = exact_nonempty_str(map, "mode", label)?;
    if mode != "prohibit" {
        return Err(LoweringError::native(format!(
            "{label}.mode expected prohibit, got {mode}"
        )));
    }
    let scope = exact_nonempty_str(map, "scope", label)?;
    if scope != "source_opponents" {
        return Err(LoweringError::native(format!(
            "{label}.scope expected source_opponents, got {scope}"
        )));
    }
    let declarations = exact_str_vec(map, "declarations", label)?;
    if declarations != vec!["block".to_string()] {
        return Err(LoweringError::native(format!(
            "{label}.declarations expected [\"block\"], got {declarations:?}"
        )));
    }
    let condition = match map.get("condition") {
        Some(Value::Null) => None,
        Some(v) => Some(v.clone()),
        None => {
            return Err(LoweringError::native(format!(
                "{label}.condition is required"
            )))
        }
    };
    let subject = parse_declaration_filter(
        map.get("subject")
            .ok_or_else(|| LoweringError::native(format!("{label}.subject is required")))?,
        &format!("{label}.subject"),
    )?;
    if subject.goaded != Some(true) {
        return Err(LoweringError::native(format!(
            "{label}.subject.goaded must be true"
        )));
    }
    Ok(OpponentGoadedCreatureBlockProhibitionSpec {
        applies_when_condition: exact_bool(map, "applies_when_condition", label)?,
        condition,
        count: exact_u16(map, "count", label)?,
        declarations,
        includes_planeswalkers: exact_bool(map, "includes_planeswalkers", label)?,
        matching: parse_declaration_filter(
            map.get("matching")
                .ok_or_else(|| LoweringError::native(format!("{label}.matching is required")))?,
            &format!("{label}.matching"),
        )?,
        mode,
        opposing: parse_declaration_filter(
            map.get("opposing")
                .ok_or_else(|| LoweringError::native(format!("{label}.opposing is required")))?,
            &format!("{label}.opposing"),
        )?,
        option_relation: exact_opt_str(map, "option_relation", label)?,
        scope,
        subject,
        template_id,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #1080 — `move_public_zone_set` with `counter_absence`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterAbsenceFilterSpec {
    pub counter_name: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterAbsencePredicateSpec {
    pub counter_absence: CounterAbsenceFilterSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneCounterAbsenceQuerySpec {
    pub colorless: Option<bool>,
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_subtypes: Vec<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<String>,
    pub owner: Option<String>,
    pub state_predicate: CounterAbsencePredicateSpec,
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneCounterAbsenceSetSpec {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: PublicZoneCounterAbsenceQuerySpec,
    pub relation_axis: String,
    pub schema_version: u16,
    pub seat_relation: String,
    pub target_seat: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetCounterAbsenceSpec {
    pub op: String,
    pub set: PublicZoneCounterAbsenceSetSpec,
    pub source: String,
}

pub fn parse_move_public_zone_set_counter_absence_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MovePublicZoneSetCounterAbsenceSpec> {
    let label = "move_public_zone_set_counter_absence";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MOVE_PUBLIC_ZONE_SET_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "{label}.op expected move_public_zone_set, got {op}"
        )));
    }
    let set_map = expect_exact_object(
        map.get("set")
            .ok_or_else(|| LoweringError::native(format!("{label}.set is required")))?,
        PUBLIC_ZONE_SET_KEYS,
        &format!("{label}.set"),
    )?;
    let query_map = expect_exact_object(
        set_map
            .get("query")
            .ok_or_else(|| LoweringError::native(format!("{label}.set.query is required")))?,
        PUBLIC_ZONE_QUERY_KEYS,
        &format!("{label}.set.query"),
    )?;
    let pred_map = expect_exact_object(
        query_map
            .get("state_predicate")
            .ok_or_else(|| LoweringError::native(format!("{label}.set.query.state_predicate is required")))?,
        COUNTER_ABSENCE_PREDICATE_KEYS,
        &format!("{label}.set.query.state_predicate"),
    )?;
    let ca_map = expect_exact_object(
        pred_map
            .get("counter_absence")
            .ok_or_else(|| LoweringError::native(format!("{label}.set.query.state_predicate.counter_absence is required")))?,
        COUNTER_ABSENCE_INNER_KEYS,
        &format!("{label}.set.query.state_predicate.counter_absence"),
    )?;
    let counter_name = exact_nonempty_str(
        ca_map,
        "counter_name",
        &format!("{label}.set.query.state_predicate.counter_absence"),
    )?;
    let node_schema_version = exact_u16(set_map, "schema_version", &format!("{label}.set"))?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.set.schema_version must be >= 1"
        )));
    }
    let zones = exact_str_vec(query_map, "zones", &format!("{label}.set.query"))?;
    if zones.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.set.query.zones must be non-empty"
        )));
    }
    Ok(MovePublicZoneSetCounterAbsenceSpec {
        op,
        set: PublicZoneCounterAbsenceSetSpec {
            destination: exact_nonempty_str(set_map, "destination", &format!("{label}.set"))?,
            exclude_source: exact_bool(set_map, "exclude_source", &format!("{label}.set"))?,
            origin: exact_nonempty_str(set_map, "origin", &format!("{label}.set"))?,
            query: PublicZoneCounterAbsenceQuerySpec {
                colorless: exact_opt_bool(query_map, "colorless", &format!("{label}.set.query"))?,
                colors_all: exact_str_vec(query_map, "colors_all", &format!("{label}.set.query"))?,
                colors_any: exact_str_vec(query_map, "colors_any", &format!("{label}.set.query"))?,
                controller: exact_opt_str(query_map, "controller", &format!("{label}.set.query"))?,
                exclude_ref: exact_opt_str(query_map, "exclude_ref", &format!("{label}.set.query"))?,
                excluded_subtypes: exact_str_vec(query_map, "excluded_subtypes", &format!("{label}.set.query"))?,
                excluded_types: exact_str_vec(query_map, "excluded_types", &format!("{label}.set.query"))?,
                include_phased_out: exact_bool(query_map, "include_phased_out", &format!("{label}.set.query"))?,
                keywords_all: exact_str_vec(query_map, "keywords_all", &format!("{label}.set.query"))?,
                known_to_actor: exact_opt_str(query_map, "known_to_actor", &format!("{label}.set.query"))?,
                owner: exact_opt_str(query_map, "owner", &format!("{label}.set.query"))?,
                state_predicate: CounterAbsencePredicateSpec {
                    counter_absence: CounterAbsenceFilterSpec { counter_name },
                },
                subtypes_all: exact_str_vec(query_map, "subtypes_all", &format!("{label}.set.query"))?,
                subtypes_any: exact_str_vec(query_map, "subtypes_any", &format!("{label}.set.query"))?,
                supertypes_all: exact_str_vec(query_map, "supertypes_all", &format!("{label}.set.query"))?,
                tapped: exact_opt_bool(query_map, "tapped", &format!("{label}.set.query"))?,
                token: exact_opt_bool(query_map, "token", &format!("{label}.set.query"))?,
                types_all: exact_str_vec(query_map, "types_all", &format!("{label}.set.query"))?,
                types_any: exact_str_vec(query_map, "types_any", &format!("{label}.set.query"))?,
                zones,
            },
            relation_axis: exact_nonempty_str(set_map, "relation_axis", &format!("{label}.set"))?,
            schema_version: node_schema_version,
            seat_relation: exact_nonempty_str(set_map, "seat_relation", &format!("{label}.set"))?,
            target_seat: exact_opt_str(set_map, "target_seat", &format!("{label}.set"))?,
        },
        source: exact_nonempty_str(map, "source", label)?,
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (5 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn empty_filter() -> Value {
        json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        })
    }

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let ordinal = json!({
            "op": "choose_objects",
            "token_entry_resolution_ordinal": 1
        });
        assert!(parse_token_entry_resolution_ordinal_spec(5, &ordinal).is_err());
        let parsed = parse_token_entry_resolution_ordinal_spec(6, &ordinal).expect("ordinal ok");
        assert_eq!(parsed.token_entry_resolution_ordinal, 1);

        let extra_key = json!({
            "op": "choose_objects",
            "token_entry_resolution_ordinal": 1,
            "unexpected": true
        });
        assert!(parse_token_entry_resolution_ordinal_spec(6, &extra_key).is_err());
    }

    #[test]
    fn parses_both_combat_block_prohibition_templates() {
        let mut opposing = empty_filter();
        opposing["stat"] = json!({
            "operand": "source",
            "operator": "gt",
            "stat": "power",
            "value": null
        });
        let source_power = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["block"],
            "includes_planeswalkers": false,
            "matching": empty_filter(),
            "mode": "prohibit",
            "opposing": opposing,
            "option_relation": null,
            "scope": "self",
            "subject": empty_filter(),
            "template_id": "intrinsic-source-power-block-prohibition-v1"
        });
        let sp = parse_intrinsic_source_power_block_prohibition_spec(6, &source_power)
            .expect("source power block prohibition ok");
        assert_eq!(sp.scope, "self");

        let mut goaded_subject = empty_filter();
        goaded_subject["goaded"] = json!(true);
        let goaded = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["block"],
            "includes_planeswalkers": false,
            "matching": empty_filter(),
            "mode": "prohibit",
            "opposing": empty_filter(),
            "option_relation": null,
            "scope": "source_opponents",
            "subject": goaded_subject,
            "template_id": "opponent-goaded-creature-block-prohibition-v1"
        });
        let gp = parse_opponent_goaded_creature_block_prohibition_spec(6, &goaded)
            .expect("opponent goaded block prohibition ok");
        assert_eq!(gp.subject.goaded, Some(true));
    }

    #[test]
    fn parses_first_spell_reveal_and_color_protection() {
        let reveal = json!({
            "op": "first_spell_reveal_top",
            "player": "$controller",
            "schema_version": 1
        });
        let r = parse_first_spell_reveal_top_spec(6, &reveal).expect("first spell reveal ok");
        assert_eq!(r.player, "$controller");

        let prot = json!({
            "colors": ["U", "B"],
            "op": "grant_turn_spell_source_color_protection",
            "player": "$controller",
            "schema_version": 1
        });
        let p = parse_grant_turn_spell_source_color_protection_spec(6, &prot)
            .expect("color protection ok");
        assert_eq!(p.colors, vec!["U", "B"]);

        let bad_prot = json!({
            "colors": ["Z"],
            "op": "grant_turn_spell_source_color_protection",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_grant_turn_spell_source_color_protection_spec(6, &bad_prot).is_err());
    }

    #[test]
    fn parses_fixed_library_selection_attacking_entry() {
        let node = json!({
            "attacking_entry": true,
            "entry_tapped": true,
            "indestructible_eot": true,
            "look_count": 6,
            "maximum": 1,
            "minimum": 0,
            "op": "fixed_library_selection",
            "player": "$controller",
            "predicate_groups": [[{
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": ["human"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["library"]
            }]],
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "schema_version": 52,
            "selected_destination": "battlefield",
            "selected_reveal": true,
            "selection_policy": "up_to_matching"
        });
        let parsed = parse_fixed_library_selection_attacking_entry_spec(6, &node)
            .expect("fixed library selection attacking entry ok");
        assert_eq!(parsed.look_count, 6);
        assert!(parsed.attacking_entry);
        assert_eq!(parsed.selected_destination, "battlefield");
    }

    #[test]
    fn parses_linked_gy_mana_and_counter_absence_zone_move() {
        let gy = json!({
            "cards": "$targets",
            "linked_graveyard_mana_pair": "ability-exile:96e4e0cf9dbccdf955f128ad",
            "linked_graveyard_mana_source": "$context.linked_graveyard_mana_source",
            "maximum_targets": 3,
            "op": "exile_public_graveyard_targets"
        });
        let parsed_gy =
            parse_exile_public_graveyard_linked_mana_spec(6, &gy).expect("linked gy mana ok");
        assert_eq!(parsed_gy.maximum_targets, 3);

        let bounce = json!({
            "op": "move_public_zone_set",
            "set": {
                "destination": "hand",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": {
                        "counter_absence": { "counter_name": "+1/+1" }
                    },
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "relation_axis": "controller",
                "schema_version": 1,
                "seat_relation": "any",
                "target_seat": null
            },
            "source": "$source"
        });
        let parsed_bounce = parse_move_public_zone_set_counter_absence_spec(6, &bounce)
            .expect("counter absence zone move ok");
        assert_eq!(
            parsed_bounce.set.query.state_predicate.counter_absence.counter_name,
            "+1/+1"
        );
    }
}
