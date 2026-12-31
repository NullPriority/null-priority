//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #1261..#1320 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 cards matched; see `w8_reports/w8p_06_tail_r.json`).
//!
//! Covered clusters (8 total blocked_native findings across 8 unique cards):
//! 1. Rank #1261 (1 card): combat declaration restriction template
//!    `intrinsic-defending-player-rad-unblockable-v1`
//!    (`DefendingPlayerRadUnblockableSpec`).
//! 2. Rank #1265 (1 card): `move_public_zone_set` with `hand_size_power_exile`
//!    (`HandSizePowerExileSpec`, covering `greater_than` and `less_than`).
//! 3. Rank #1269 (1 card): activation cost payment field `exile_library_top`
//!    (`ExileLibraryTopActivationCostSpec`).
//! 4. Rank #1273 (1 card): `counter_stack_target` with
//!    `counter_if_mana_value_equals_announced_x`
//!    (`CounterIfManaValueEqualsAnnouncedXSpec`).
//! 5. Rank #1282 (1 card): `draw` with `post_return_creature_subtype_draw`
//!    (`PostReturnCreatureSubtypeDrawSpec`).
//! 6. Rank #1285 (1 card): combat declaration restriction template
//!    `intrinsic-color-block-prohibition-v1`
//!    (`ColorBlockProhibitionSpec`).
//! 7. Rank #1298 (1 card): `create_token` with `cast_x_created_tokens_sweep`
//!    (`CastXCreatedTokensSweepSpec`).
//! 8. Rank #1299 (1 card): `amass` with `cast_amass_version`
//!    (`CastAmassSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_r;` alongside sibling `w8_*` modules.
//! 2. Rank #1261 (`intrinsic-defending-player-rad-unblockable-v1`): in combat
//!    declaration restriction lowering when `ctx.schema_version >= 6` and
//!    `template_id == "intrinsic-defending-player-rad-unblockable-v1"`, validate via
//!    `super::w8_tail_clusters_r::parse_defending_player_rad_unblockable_spec(ctx.schema_version, node)`.
//! 3. Rank #1265 (`hand_size_power_exile`): in `move_public_zone_set` lowering
//!    when `ctx.schema_version >= 6` and key `hand_size_power_exile` is present,
//!    validate via `super::w8_tail_clusters_r::parse_hand_size_power_exile_spec(ctx.schema_version, node)`.
//! 4. Rank #1269 (`exile_library_top`): in activation cost lowering when
//!    `ctx.schema_version >= 6` and `exile_library_top == true`, validate via
//!    `super::w8_tail_clusters_r::parse_exile_library_top_cost_spec(ctx.schema_version, node)`.
//! 5. Rank #1273 (`counter_if_mana_value_equals_announced_x`): in
//!    `counter_stack_target` lowering when `ctx.schema_version >= 6` and key
//!    `counter_if_mana_value_equals_announced_x` is present, validate via
//!    `super::w8_tail_clusters_r::parse_counter_if_mv_equals_announced_x_spec(ctx.schema_version, node)`.
//! 6. Rank #1282 (`post_return_creature_subtype_draw`): in `draw` instruction
//!    lowering when `ctx.schema_version >= 6` and key
//!    `post_return_creature_subtype_draw` is present, validate via
//!    `super::w8_tail_clusters_r::parse_post_return_creature_subtype_draw_spec(ctx.schema_version, node)`.
//! 7. Rank #1285 (`intrinsic-color-block-prohibition-v1`): in combat
//!    declaration restriction lowering when `ctx.schema_version >= 6` and
//!    `template_id == "intrinsic-color-block-prohibition-v1"`, validate via
//!    `super::w8_tail_clusters_r::parse_color_block_prohibition_spec(ctx.schema_version, node)`.
//! 8. Rank #1298 (`cast_x_created_tokens_sweep`): in `tokens.rs` when
//!    `ctx.schema_version >= 6` and key `cast_x_created_tokens_sweep` is present,
//!    validate via `super::w8_tail_clusters_r::parse_cast_x_created_tokens_sweep_spec(ctx.schema_version, node)`.
//! 9. Rank #1299 (`cast_amass_version`): in `amass` instruction lowering when
//!    `ctx.schema_version >= 6` and key `cast_amass_version` is present,
//!    validate via `super::w8_tail_clusters_r::parse_cast_amass_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_R_SCHEMA_VERSION: u16 = 6;

const COMBAT_RESTRICTION_TEMPLATE_EXACT_KEYS: &[&str] = &[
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

const PLAYER_STATE_CONDITION_EXACT_KEYS: &[&str] = &["kind", "player", "state"];

const RESTRICTION_FILTER_EXACT_KEYS: &[&str] = &[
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

const HAND_SIZE_POWER_EXILE_EXACT_KEYS: &[&str] = &["hand_size_power_exile", "op", "set", "source"];
const HAND_SIZE_POWER_EXILE_INNER_KEYS: &[&str] = &["comparison", "schema_version"];
const PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &[
    "destination",
    "exclude_source",
    "origin",
    "query",
    "relation_axis",
    "schema_version",
    "seat_relation",
    "target_seat",
];
const PUBLIC_ZONE_QUERY_EXACT_KEYS: &[&str] = &[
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

const EXILE_LIBRARY_TOP_COST_EXACT_KEYS: &[&str] = &[
    "choices",
    "complex_symbols",
    "discard_source",
    "energy_payment",
    "exile_library_top",
    "exile_source",
    "life_payment",
    "loyalty_delta",
    "mana",
    "sacrifice_source",
    "source_counter_removal_cost",
    "tap_source",
    "text",
    "uncompiled_costs",
    "untap_source",
];
const MANA_COST_EXACT_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const COUNTER_IF_MV_X_EXACT_KEYS: &[&str] = &[
    "counter_if_mana_value_equals_announced_x",
    "op",
    "stack",
];
const CAST_X_AMOUNT_EXACT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const POST_RETURN_SUBTYPE_DRAW_EXACT_KEYS: &[&str] = &[
    "count",
    "op",
    "player",
    "post_return_creature_subtype_draw",
    "private",
];

const CAST_X_TOKENS_SWEEP_EXACT_KEYS: &[&str] = &[
    "cast_x_created_tokens_sweep",
    "characteristics",
    "controller",
    "name",
    "op",
    "quantity",
];
const CAST_X_SWEEP_INNER_KEYS: &[&str] = &["minimum", "schema_version"];
const TOKEN_CHARACTERISTICS_EXACT_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];

const CAST_AMASS_EXACT_KEYS: &[&str] = &["amount", "cast_amass_version", "op", "subtype"];
const SCALAR_EFFECT_AMOUNT_EXACT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_R_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_R_SCHEMA_VERSION}, got {schema_version}"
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
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {want:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let raw = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if raw.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(raw.to_string())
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
    u16::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))
}

fn exact_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i32> {
    let n = map
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a signed integer")))?;
    i32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32")))
}

fn exact_opt_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<i32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(v) => {
            let n = v.as_i64().ok_or_else(|| {
                LoweringError::native(format!("{label}.{key} must be null or an integer"))
            })?;
            i32::try_from(n)
                .map(Some)
                .map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32")))
        }
        None => Err(LoweringError::native(format!("{label}.{key} missing"))),
    }
}

fn exact_str_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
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

fn exact_empty_array(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if !arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be empty in closed v6 spec, got {} item(s)",
            arr.len()
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Shared Sub-Specs (Combat Restriction Filters, Zone Queries, Mana, Cast X)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictionObjectFilterSpec {
    pub colors_any: Vec<String>,
    pub colors_none: Vec<String>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub has_any_counter: Option<bool>,
    pub keywords_any: Vec<String>,
    pub keywords_none: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub subtypes_none: Vec<String>,
    pub supertypes_any: Vec<String>,
    pub supertypes_none: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_any: Vec<String>,
    pub types_none: Vec<String>,
}

fn parse_restriction_filter(
    value: &Value,
    label: &str,
) -> LoweringResult<RestrictionObjectFilterSpec> {
    let map = expect_exact_object(value, RESTRICTION_FILTER_EXACT_KEYS, label)?;
    exact_empty_array(map, "additional_stats", label)?;
    if !map.get("stat").is_some_and(Value::is_null) {
        return Err(LoweringError::native(format!(
            "{label}.stat must be null in closed v6 spec"
        )));
    }
    Ok(RestrictionObjectFilterSpec {
        colors_any: exact_str_list(map, "colors_any", label)?,
        colors_none: exact_str_list(map, "colors_none", label)?,
        enchanted: exact_opt_bool(map, "enchanted", label)?,
        goaded: exact_opt_bool(map, "goaded", label)?,
        has_any_counter: exact_opt_bool(map, "has_any_counter", label)?,
        keywords_any: exact_str_list(map, "keywords_any", label)?,
        keywords_none: exact_str_list(map, "keywords_none", label)?,
        subtypes_any: exact_str_list(map, "subtypes_any", label)?,
        subtypes_none: exact_str_list(map, "subtypes_none", label)?,
        supertypes_any: exact_str_list(map, "supertypes_any", label)?,
        supertypes_none: exact_str_list(map, "supertypes_none", label)?,
        tapped: exact_opt_bool(map, "tapped", label)?,
        token: exact_opt_bool(map, "token", label)?,
        types_any: exact_str_list(map, "types_any", label)?,
        types_none: exact_str_list(map, "types_none", label)?,
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXEffectAmountSpec {
    pub coefficient: i32,
    pub kind: String,
    pub schema_version: u16,
}

fn parse_cast_x_amount(value: &Value, label: &str) -> LoweringResult<CastXEffectAmountSpec> {
    let map = expect_exact_object(value, CAST_X_AMOUNT_EXACT_KEYS, label)?;
    let coefficient = exact_i32(map, "coefficient", label)?;
    if coefficient == 0 {
        return Err(LoweringError::native(format!(
            "{label}.coefficient must be non-zero"
        )));
    }
    let kind = exact_nonempty_str(map, "kind", label)?;
    if kind != "cast_x_effect_amount" {
        return Err(LoweringError::native(format!(
            "{label}.kind expected cast_x_effect_amount, got {kind}"
        )));
    }
    let schema_version = exact_u16(map, "schema_version", label)?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version expected 1, got {schema_version}"
        )));
    }
    Ok(CastXEffectAmountSpec {
        coefficient,
        kind,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// 1. Rank #1261 — `intrinsic-defending-player-rad-unblockable-v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerStateConditionSpec {
    pub kind: String,
    pub player: String,
    pub state: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DefendingPlayerRadUnblockableSpec {
    pub applies_when_condition: bool,
    pub condition: PlayerStateConditionSpec,
    pub count: u32,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: RestrictionObjectFilterSpec,
    pub mode: String,
    pub opposing: RestrictionObjectFilterSpec,
    pub option_relation: Option<String>,
    pub scope: String,
    pub subject: RestrictionObjectFilterSpec,
    pub template_id: String,
}

pub fn parse_defending_player_rad_unblockable_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DefendingPlayerRadUnblockableSpec> {
    let label = "intrinsic_defending_player_rad_unblockable";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, COMBAT_RESTRICTION_TEMPLATE_EXACT_KEYS, label)?;
    let template_id = exact_nonempty_str(map, "template_id", label)?;
    if template_id != "intrinsic-defending-player-rad-unblockable-v1" {
        return Err(LoweringError::native(format!(
            "{label}.template_id expected intrinsic-defending-player-rad-unblockable-v1, got {template_id}"
        )));
    }
    let cond_map = expect_exact_object(
        map.get("condition")
            .ok_or_else(|| LoweringError::native(format!("{label}.condition missing")))?,
        PLAYER_STATE_CONDITION_EXACT_KEYS,
        &format!("{label}.condition"),
    )?;
    let condition = PlayerStateConditionSpec {
        kind: exact_nonempty_str(cond_map, "kind", &format!("{label}.condition"))?,
        player: exact_nonempty_str(cond_map, "player", &format!("{label}.condition"))?,
        state: exact_nonempty_str(cond_map, "state", &format!("{label}.condition"))?,
    };
    if condition.kind != "player_state"
        || condition.player != "defending_player"
        || condition.state != "rad_counter"
    {
        return Err(LoweringError::native(format!(
            "{label}.condition must be player_state(defending_player, rad_counter)"
        )));
    }
    let declarations = exact_str_list(map, "declarations", label)?;
    if declarations != ["block"] {
        return Err(LoweringError::native(format!(
            "{label}.declarations expected [\"block\"], got {declarations:?}"
        )));
    }
    let mode = exact_nonempty_str(map, "mode", label)?;
    if mode != "prohibit" {
        return Err(LoweringError::native(format!(
            "{label}.mode expected prohibit, got {mode}"
        )));
    }
    Ok(DefendingPlayerRadUnblockableSpec {
        applies_when_condition: exact_bool(map, "applies_when_condition", label)?,
        condition,
        count: exact_u32(map, "count", label)?,
        declarations,
        includes_planeswalkers: exact_bool(map, "includes_planeswalkers", label)?,
        matching: parse_restriction_filter(
            map.get("matching").unwrap_or(&Value::Null),
            &format!("{label}.matching"),
        )?,
        mode,
        opposing: parse_restriction_filter(
            map.get("opposing").unwrap_or(&Value::Null),
            &format!("{label}.opposing"),
        )?,
        option_relation: exact_opt_str(map, "option_relation", label)?,
        scope: exact_nonempty_str(map, "scope", label)?,
        subject: parse_restriction_filter(
            map.get("subject").unwrap_or(&Value::Null),
            &format!("{label}.subject"),
        )?,
        template_id,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #1265 — `move_public_zone_set` with `hand_size_power_exile`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandSizePowerComparisonSpec {
    pub comparison: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneQuerySpec {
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

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneSetSpec {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: PublicZoneQuerySpec,
    pub relation_axis: String,
    pub schema_version: u16,
    pub seat_relation: String,
    pub target_seat: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandSizePowerExileSpec {
    pub hand_size_power_exile: HandSizePowerComparisonSpec,
    pub op: String,
    pub set: PublicZoneSetSpec,
    pub source: String,
}

pub fn parse_hand_size_power_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<HandSizePowerExileSpec> {
    let label = "hand_size_power_exile";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, HAND_SIZE_POWER_EXILE_EXACT_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "{label}.op expected move_public_zone_set, got {op}"
        )));
    }
    let cmp_map = expect_exact_object(
        map.get("hand_size_power_exile").unwrap_or(&Value::Null),
        HAND_SIZE_POWER_EXILE_INNER_KEYS,
        &format!("{label}.hand_size_power_exile"),
    )?;
    let comparison = exact_nonempty_str(cmp_map, "comparison", &format!("{label}.inner"))?;
    if !matches!(comparison.as_str(), "greater_than" | "less_than") {
        return Err(LoweringError::native(format!(
            "{label}.comparison expected greater_than or less_than, got {comparison}"
        )));
    }
    let inner_sv = exact_u16(cmp_map, "schema_version", &format!("{label}.inner"))?;
    if inner_sv != 1 {
        return Err(LoweringError::native(format!(
            "{label}.inner.schema_version expected 1, got {inner_sv}"
        )));
    }
    let set_map = expect_exact_object(
        map.get("set").unwrap_or(&Value::Null),
        PUBLIC_ZONE_SET_EXACT_KEYS,
        &format!("{label}.set"),
    )?;
    let q_label = format!("{label}.set.query");
    let q_map = expect_exact_object(
        set_map.get("query").unwrap_or(&Value::Null),
        PUBLIC_ZONE_QUERY_EXACT_KEYS,
        &q_label,
    )?;
    let query = PublicZoneQuerySpec {
        colors_all: exact_str_list(q_map, "colors_all", &q_label)?,
        colors_any: exact_str_list(q_map, "colors_any", &q_label)?,
        controller: exact_opt_str(q_map, "controller", &q_label)?,
        exclude_ref: exact_opt_str(q_map, "exclude_ref", &q_label)?,
        excluded_types: exact_str_list(q_map, "excluded_types", &q_label)?,
        include_phased_out: exact_bool(q_map, "include_phased_out", &q_label)?,
        keywords_all: exact_str_list(q_map, "keywords_all", &q_label)?,
        known_to_actor: exact_opt_bool(q_map, "known_to_actor", &q_label)?,
        owner: exact_opt_str(q_map, "owner", &q_label)?,
        subtypes_all: exact_str_list(q_map, "subtypes_all", &q_label)?,
        supertypes_all: exact_str_list(q_map, "supertypes_all", &q_label)?,
        tapped: exact_opt_bool(q_map, "tapped", &q_label)?,
        token: exact_opt_bool(q_map, "token", &q_label)?,
        types_all: exact_str_list(q_map, "types_all", &q_label)?,
        types_any: exact_str_list(q_map, "types_any", &q_label)?,
        zones: exact_str_list(q_map, "zones", &q_label)?,
    };
    let destination = exact_nonempty_str(set_map, "destination", &format!("{label}.set"))?;
    if destination != "exile" {
        return Err(LoweringError::native(format!(
            "{label}.set.destination expected exile, got {destination}"
        )));
    }
    Ok(HandSizePowerExileSpec {
        hand_size_power_exile: HandSizePowerComparisonSpec {
            comparison,
            schema_version: inner_sv,
        },
        op,
        set: PublicZoneSetSpec {
            destination,
            exclude_source: exact_bool(set_map, "exclude_source", &format!("{label}.set"))?,
            origin: exact_nonempty_str(set_map, "origin", &format!("{label}.set"))?,
            query,
            relation_axis: exact_nonempty_str(set_map, "relation_axis", &format!("{label}.set"))?,
            schema_version: exact_u16(set_map, "schema_version", &format!("{label}.set"))?,
            seat_relation: exact_nonempty_str(set_map, "seat_relation", &format!("{label}.set"))?,
            target_seat: exact_opt_str(set_map, "target_seat", &format!("{label}.set"))?,
        },
        source: exact_nonempty_str(map, "source", label)?,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #1269 — activation cost field `exile_library_top`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaPipCostSpec {
    #[serde(rename = "B")]
    pub black: u16,
    #[serde(rename = "C")]
    pub colorless: u16,
    #[serde(rename = "G")]
    pub green: u16,
    #[serde(rename = "GENERIC")]
    pub generic: u16,
    #[serde(rename = "R")]
    pub red: u16,
    #[serde(rename = "U")]
    pub blue: u16,
    #[serde(rename = "W")]
    pub white: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileLibraryTopActivationCostSpec {
    pub discard_source: bool,
    pub energy_payment: u32,
    pub exile_library_top: bool,
    pub exile_source: bool,
    pub life_payment: u32,
    pub loyalty_delta: Option<i32>,
    pub mana: ManaPipCostSpec,
    pub sacrifice_source: bool,
    pub tap_source: bool,
    pub text: String,
    pub untap_source: bool,
}

pub fn parse_exile_library_top_cost_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileLibraryTopActivationCostSpec> {
    let label = "exile_library_top";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, EXILE_LIBRARY_TOP_COST_EXACT_KEYS, label)?;
    exact_empty_array(map, "choices", label)?;
    exact_empty_array(map, "complex_symbols", label)?;
    exact_empty_array(map, "uncompiled_costs", label)?;
    if !map
        .get("source_counter_removal_cost")
        .is_some_and(Value::is_null)
    {
        return Err(LoweringError::native(format!(
            "{label}.source_counter_removal_cost must be null in closed v6 spec"
        )));
    }
    let exile_library_top = exact_bool(map, "exile_library_top", label)?;
    if !exile_library_top {
        return Err(LoweringError::native(format!(
            "{label}.exile_library_top must be true"
        )));
    }
    let mana_map = expect_exact_object(
        map.get("mana").unwrap_or(&Value::Null),
        MANA_COST_EXACT_KEYS,
        &format!("{label}.mana"),
    )?;
    let mana = ManaPipCostSpec {
        black: exact_u16(mana_map, "B", &format!("{label}.mana"))?,
        colorless: exact_u16(mana_map, "C", &format!("{label}.mana"))?,
        green: exact_u16(mana_map, "G", &format!("{label}.mana"))?,
        generic: exact_u16(mana_map, "GENERIC", &format!("{label}.mana"))?,
        red: exact_u16(mana_map, "R", &format!("{label}.mana"))?,
        blue: exact_u16(mana_map, "U", &format!("{label}.mana"))?,
        white: exact_u16(mana_map, "W", &format!("{label}.mana"))?,
    };
    Ok(ExileLibraryTopActivationCostSpec {
        discard_source: exact_bool(map, "discard_source", label)?,
        energy_payment: exact_u32(map, "energy_payment", label)?,
        exile_library_top,
        exile_source: exact_bool(map, "exile_source", label)?,
        life_payment: exact_u32(map, "life_payment", label)?,
        loyalty_delta: exact_opt_i32(map, "loyalty_delta", label)?,
        mana,
        sacrifice_source: exact_bool(map, "sacrifice_source", label)?,
        tap_source: exact_bool(map, "tap_source", label)?,
        text: exact_nonempty_str(map, "text", label)?,
        untap_source: exact_bool(map, "untap_source", label)?,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #1273 — `counter_if_mana_value_equals_announced_x`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterIfManaValueEqualsAnnouncedXSpec {
    pub counter_if_mana_value_equals_announced_x: CastXEffectAmountSpec,
    pub op: String,
    pub stack: String,
}

pub fn parse_counter_if_mv_equals_announced_x_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterIfManaValueEqualsAnnouncedXSpec> {
    let label = "counter_if_mana_value_equals_announced_x";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, COUNTER_IF_MV_X_EXACT_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "{label}.op expected counter_stack_target, got {op}"
        )));
    }
    let counter_if_mana_value_equals_announced_x = parse_cast_x_amount(
        map.get("counter_if_mana_value_equals_announced_x")
            .unwrap_or(&Value::Null),
        &format!("{label}.inner"),
    )?;
    Ok(CounterIfManaValueEqualsAnnouncedXSpec {
        counter_if_mana_value_equals_announced_x,
        op,
        stack: exact_nonempty_str(map, "stack", label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #1282 — `post_return_creature_subtype_draw`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PostReturnCreatureSubtypeDrawSpec {
    pub count: u32,
    pub op: String,
    pub player: String,
    pub post_return_creature_subtype_draw: String,
    pub private: bool,
}

pub fn parse_post_return_creature_subtype_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PostReturnCreatureSubtypeDrawSpec> {
    let label = "post_return_creature_subtype_draw";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, POST_RETURN_SUBTYPE_DRAW_EXACT_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "draw" {
        return Err(LoweringError::native(format!(
            "{label}.op expected draw, got {op}"
        )));
    }
    let count = exact_u32(map, "count", label)?;
    if count == 0 {
        return Err(LoweringError::native(format!(
            "{label}.count must be positive"
        )));
    }
    let marker = exact_nonempty_str(map, "post_return_creature_subtype_draw", label)?;
    if marker != "blink:post-return-animalfolk-draw" {
        return Err(LoweringError::native(format!(
            "{label}.post_return_creature_subtype_draw unexpected marker: {marker}"
        )));
    }
    Ok(PostReturnCreatureSubtypeDrawSpec {
        count,
        op,
        player: exact_nonempty_str(map, "player", label)?,
        post_return_creature_subtype_draw: marker,
        private: exact_bool(map, "private", label)?,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #1285 — `intrinsic-color-block-prohibition-v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColorBlockProhibitionSpec {
    pub applies_when_condition: bool,
    pub count: u32,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: RestrictionObjectFilterSpec,
    pub mode: String,
    pub opposing: RestrictionObjectFilterSpec,
    pub option_relation: Option<String>,
    pub scope: String,
    pub subject: RestrictionObjectFilterSpec,
    pub template_id: String,
}

pub fn parse_color_block_prohibition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ColorBlockProhibitionSpec> {
    let label = "intrinsic_color_block_prohibition";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, COMBAT_RESTRICTION_TEMPLATE_EXACT_KEYS, label)?;
    let template_id = exact_nonempty_str(map, "template_id", label)?;
    if template_id != "intrinsic-color-block-prohibition-v1" {
        return Err(LoweringError::native(format!(
            "{label}.template_id expected intrinsic-color-block-prohibition-v1, got {template_id}"
        )));
    }
    if !map.get("condition").is_some_and(Value::is_null) {
        return Err(LoweringError::native(format!(
            "{label}.condition must be null"
        )));
    }
    let declarations = exact_str_list(map, "declarations", label)?;
    if declarations != ["block"] {
        return Err(LoweringError::native(format!(
            "{label}.declarations expected [\"block\"], got {declarations:?}"
        )));
    }
    let mode = exact_nonempty_str(map, "mode", label)?;
    if mode != "prohibit" {
        return Err(LoweringError::native(format!(
            "{label}.mode expected prohibit, got {mode}"
        )));
    }
    let opposing = parse_restriction_filter(
        map.get("opposing").unwrap_or(&Value::Null),
        &format!("{label}.opposing"),
    )?;
    if opposing.colors_any.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.opposing.colors_any must be non-empty"
        )));
    }
    Ok(ColorBlockProhibitionSpec {
        applies_when_condition: exact_bool(map, "applies_when_condition", label)?,
        count: exact_u32(map, "count", label)?,
        declarations,
        includes_planeswalkers: exact_bool(map, "includes_planeswalkers", label)?,
        matching: parse_restriction_filter(
            map.get("matching").unwrap_or(&Value::Null),
            &format!("{label}.matching"),
        )?,
        mode,
        opposing,
        option_relation: exact_opt_str(map, "option_relation", label)?,
        scope: exact_nonempty_str(map, "scope", label)?,
        subject: parse_restriction_filter(
            map.get("subject").unwrap_or(&Value::Null),
            &format!("{label}.subject"),
        )?,
        template_id,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #1298 — `cast_x_created_tokens_sweep`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXCreatedTokensSweepThresholdSpec {
    pub minimum: u32,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXCreatedTokensSweepSpec {
    pub cast_x_created_tokens_sweep: CastXCreatedTokensSweepThresholdSpec,
    pub characteristics: TokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: CastXEffectAmountSpec,
}

pub fn parse_cast_x_created_tokens_sweep_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastXCreatedTokensSweepSpec> {
    let label = "cast_x_created_tokens_sweep";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CAST_X_TOKENS_SWEEP_EXACT_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "create_token" {
        return Err(LoweringError::native(format!(
            "{label}.op expected create_token, got {op}"
        )));
    }
    let sweep_map = expect_exact_object(
        map.get("cast_x_created_tokens_sweep")
            .unwrap_or(&Value::Null),
        CAST_X_SWEEP_INNER_KEYS,
        &format!("{label}.sweep"),
    )?;
    let minimum = exact_u32(sweep_map, "minimum", &format!("{label}.sweep"))?;
    if minimum == 0 {
        return Err(LoweringError::native(format!(
            "{label}.sweep.minimum must be positive"
        )));
    }
    let sweep_sv = exact_u16(sweep_map, "schema_version", &format!("{label}.sweep"))?;
    if sweep_sv != 1 {
        return Err(LoweringError::native(format!(
            "{label}.sweep.schema_version expected 1, got {sweep_sv}"
        )));
    }
    let ch_label = format!("{label}.characteristics");
    let ch_map = expect_exact_object(
        map.get("characteristics").unwrap_or(&Value::Null),
        TOKEN_CHARACTERISTICS_EXACT_KEYS,
        &ch_label,
    )?;
    let characteristics = TokenCharacteristicsSpec {
        colors: exact_str_list(ch_map, "colors", &ch_label)?,
        literal_token_name_version: exact_u16(ch_map, "literal_token_name_version", &ch_label)?,
        power: exact_nonempty_str(ch_map, "power", &ch_label)?,
        toughness: exact_nonempty_str(ch_map, "toughness", &ch_label)?,
        type_line: exact_nonempty_str(ch_map, "type_line", &ch_label)?,
    };
    let quantity = parse_cast_x_amount(
        map.get("quantity").unwrap_or(&Value::Null),
        &format!("{label}.quantity"),
    )?;
    Ok(CastXCreatedTokensSweepSpec {
        cast_x_created_tokens_sweep: CastXCreatedTokensSweepThresholdSpec {
            minimum,
            schema_version: sweep_sv,
        },
        characteristics,
        controller: exact_nonempty_str(map, "controller", label)?,
        name: exact_nonempty_str(map, "name", label)?,
        op,
        quantity,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #1299 — `cast_amass_version`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScalarEffectAmountSpec {
    pub binding_id: Option<String>,
    pub characteristic: String,
    pub coefficient: i32,
    pub history_fact: Option<String>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastAmassSpec {
    pub amount: ScalarEffectAmountSpec,
    pub cast_amass_version: u16,
    pub op: String,
    pub subtype: String,
}

pub fn parse_cast_amass_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastAmassSpec> {
    let label = "cast_amass_version";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CAST_AMASS_EXACT_KEYS, label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "amass" {
        return Err(LoweringError::native(format!(
            "{label}.op expected amass, got {op}"
        )));
    }
    let cast_amass_version = exact_u16(map, "cast_amass_version", label)?;
    if cast_amass_version != 1 {
        return Err(LoweringError::native(format!(
            "{label}.cast_amass_version expected 1, got {cast_amass_version}"
        )));
    }
    let amt_label = format!("{label}.amount");
    let amt_map = expect_exact_object(
        map.get("amount").unwrap_or(&Value::Null),
        SCALAR_EFFECT_AMOUNT_EXACT_KEYS,
        &amt_label,
    )?;
    let kind = exact_nonempty_str(amt_map, "kind", &amt_label)?;
    if kind != "scalar_effect_amount" {
        return Err(LoweringError::native(format!(
            "{amt_label}.kind expected scalar_effect_amount, got {kind}"
        )));
    }
    let amt_sv = exact_u16(amt_map, "schema_version", &amt_label)?;
    if amt_sv < MIN_W8_TAIL_R_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{amt_label}.schema_version must be >= {MIN_W8_TAIL_R_SCHEMA_VERSION}, got {amt_sv}"
        )));
    }
    let amount = ScalarEffectAmountSpec {
        binding_id: exact_opt_str(amt_map, "binding_id", &amt_label)?,
        characteristic: exact_nonempty_str(amt_map, "characteristic", &amt_label)?,
        coefficient: exact_i32(amt_map, "coefficient", &amt_label)?,
        history_fact: exact_opt_str(amt_map, "history_fact", &amt_label)?,
        kind,
        origin: exact_nonempty_str(amt_map, "origin", &amt_label)?,
        schema_version: amt_sv,
    };
    Ok(CastAmassSpec {
        amount,
        cast_amass_version,
        op,
        subtype: exact_nonempty_str(map, "subtype", label)?,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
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
    fn rejects_schema_version_below_v6() {
        let obj = json!({});
        assert!(parse_defending_player_rad_unblockable_spec(5, &obj).is_err());
        assert!(parse_hand_size_power_exile_spec(5, &obj).is_err());
        assert!(parse_exile_library_top_cost_spec(5, &obj).is_err());
        assert!(parse_counter_if_mv_equals_announced_x_spec(5, &obj).is_err());
        assert!(parse_post_return_creature_subtype_draw_spec(5, &obj).is_err());
        assert!(parse_color_block_prohibition_spec(5, &obj).is_err());
        assert!(parse_cast_x_created_tokens_sweep_spec(5, &obj).is_err());
        assert!(parse_cast_amass_spec(5, &obj).is_err());
    }

    #[test]
    fn parses_rad_unblockable_and_color_block_prohibition() {
        let rad = json!({
            "applies_when_condition": true,
            "condition": { "kind": "player_state", "player": "defending_player", "state": "rad_counter" },
            "count": 0,
            "declarations": ["block"],
            "includes_planeswalkers": false,
            "matching": empty_filter(),
            "mode": "prohibit",
            "opposing": empty_filter(),
            "option_relation": null,
            "scope": "source_option",
            "subject": empty_filter(),
            "template_id": "intrinsic-defending-player-rad-unblockable-v1"
        });
        let spec = parse_defending_player_rad_unblockable_spec(6, &rad).unwrap();
        assert_eq!(spec.condition.state, "rad_counter");

        let mut opposing = empty_filter();
        opposing["colors_any"] = json!(["B"]);
        let blk = json!({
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
            "template_id": "intrinsic-color-block-prohibition-v1"
        });
        let blk_spec = parse_color_block_prohibition_spec(6, &blk).unwrap();
        assert_eq!(blk_spec.opposing.colors_any, vec!["B"]);
        let mut bad = blk.clone();
        bad["extra"] = json!(1);
        assert!(parse_color_block_prohibition_spec(6, &bad).is_err());
    }

    #[test]
    fn parses_hand_size_power_exile_and_counter_if_mv_equals_x() {
        let exile = json!({
            "hand_size_power_exile": { "comparison": "greater_than", "schema_version": 1 },
            "op": "move_public_zone_set",
            "set": {
                "destination": "exile",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                    "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": null, "types_all": ["creature"], "types_any": [],
                    "zones": ["battlefield"]
                },
                "relation_axis": "controller",
                "schema_version": 1,
                "seat_relation": "any",
                "target_seat": null
            },
            "source": "$source"
        });
        let spec = parse_hand_size_power_exile_spec(6, &exile).unwrap();
        assert_eq!(spec.hand_size_power_exile.comparison, "greater_than");

        let counter = json!({
            "counter_if_mana_value_equals_announced_x": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "op": "counter_stack_target",
            "stack": "$target.0"
        });
        let c_spec = parse_counter_if_mv_equals_announced_x_spec(6, &counter).unwrap();
        assert_eq!(c_spec.stack, "$target.0");
    }

    #[test]
    fn parses_exile_library_top_cost_and_post_return_subtype_draw() {
        let cost = json!({
            "choices": [], "complex_symbols": [], "discard_source": false, "energy_payment": 0,
            "exile_library_top": true, "exile_source": false, "life_payment": 0, "loyalty_delta": null,
            "mana": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
            "sacrifice_source": false, "source_counter_removal_cost": null, "tap_source": false,
            "text": "Exile the top card of your library", "uncompiled_costs": [], "untap_source": false
        });
        let c_spec = parse_exile_library_top_cost_spec(6, &cost).unwrap();
        assert!(c_spec.exile_library_top);
        let mut false_cost = cost.clone();
        false_cost["exile_library_top"] = json!(false);
        assert!(parse_exile_library_top_cost_spec(6, &false_cost).is_err());

        let draw = json!({
            "count": 1, "op": "draw", "player": "$controller",
            "post_return_creature_subtype_draw": "blink:post-return-animalfolk-draw",
            "private": true
        });
        let d_spec = parse_post_return_creature_subtype_draw_spec(6, &draw).unwrap();
        assert_eq!(d_spec.count, 1);
    }

    #[test]
    fn parses_cast_x_created_tokens_sweep_and_cast_amass() {
        let sweep = json!({
            "cast_x_created_tokens_sweep": { "minimum": 5, "schema_version": 1 },
            "characteristics": {
                "colors": ["W"], "literal_token_name_version": 1, "power": "1",
                "toughness": "1", "type_line": "Token Creature — Soldier"
            },
            "controller": "$controller",
            "name": "Soldier Token",
            "op": "create_token",
            "quantity": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 }
        });
        let s_spec = parse_cast_x_created_tokens_sweep_spec(6, &sweep).unwrap();
        assert_eq!(s_spec.cast_x_created_tokens_sweep.minimum, 5);

        let amass = json!({
            "amount": {
                "binding_id": null, "characteristic": "mana_value", "coefficient": 1,
                "history_fact": null, "kind": "scalar_effect_amount",
                "origin": "committed_cast_spell_mana_value", "schema_version": 8
            },
            "cast_amass_version": 1,
            "op": "amass",
            "subtype": "Orc"
        });
        let a_spec = parse_cast_amass_spec(6, &amass).unwrap();
        assert_eq!(a_spec.subtype, "Orc");
        assert_eq!(a_spec.amount.schema_version, 8);
    }
}
