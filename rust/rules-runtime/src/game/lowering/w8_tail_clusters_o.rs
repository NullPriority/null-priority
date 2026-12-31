//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #1081..#1140 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 cards matched; see `w8_reports/w8p_03_tail_o.json`).
//!
//! Covered clusters (9 total blocked_native findings across 8 unique cards):
//! 1. Rank #1099 (1 card, 1 finding): `choose_myriad_token_destinations`
//!    (`ChooseMyriadTokenDestinationsSpec`).
//! 2. Rank #1112 (1 card, 2 findings): `linked_exile_return` covering both
//!    `exile` and `return` phases with nested `spec`
//!    (`LinkedExileReturnSpec`, `LinkedExileReturnInnerSpec`).
//! 3. Rank #1116 (1 card, 1 finding): `exile_each_opponent_library_top`
//!    (`ExileEachOpponentLibraryTopSpec`).
//! 4. Rank #1122 (1 card, 1 finding): `return_graveyard_card_to_owner_hand`
//!    with `graveyard_return_subtype_draw`
//!    (`GraveyardReturnSubtypeDrawSpec`, `GraveyardReturnSubtypeDrawRuleSpec`).
//! 5. Rank #1123 (1 card, 1 finding): `p2_b2_26_dalek_emperor_choice`
//!    (`DalekEmperorChoiceSpec`).
//! 6. Rank #1128 (1 card, 1 finding): `discard_draw_up_to`
//!    (`DiscardDrawUpToSpec`).
//! 7. Rank #1129 (1 card, 1 finding): `exile_fixed_library_tops_and_cast`
//!    (`ExileFixedLibraryTopsAndCastSpec`).
//! 8. Rank #1136 (1 card, 1 finding): `variable_library_selection`
//!    (`VariableLibrarySelectionSpec`, `VariableLibraryLookCountSpec`,
//!    `PublicQueryAmountSpec`, `PublicQueryFilterSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_o;` alongside sibling `w8_*` modules.
//! 2. Rank #1099 (`choose_myriad_token_destinations`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_choose_myriad_token_destinations_spec(ctx.schema_version, node)`.
//! 3. Rank #1112 (`linked_exile_return`): in `instructions.rs` opcode dispatch
//!    when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_linked_exile_return_spec(ctx.schema_version, node)`.
//! 4. Rank #1116 (`exile_each_opponent_library_top`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_exile_each_opponent_library_top_spec(ctx.schema_version, node)`.
//! 5. Rank #1122 (`graveyard_return_subtype_draw`): in
//!    `return_graveyard_card_to_owner_hand` lowering when `ctx.schema_version >= 6`
//!    and key `graveyard_return_subtype_draw` is present, validate via
//!    `super::w8_tail_clusters_o::parse_graveyard_return_subtype_draw_spec(ctx.schema_version, node)`.
//! 6. Rank #1123 (`p2_b2_26_dalek_emperor_choice`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_dalek_emperor_choice_spec(ctx.schema_version, node)`.
//! 7. Rank #1128 (`discard_draw_up_to`): in `instructions.rs` opcode dispatch
//!    when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_discard_draw_up_to_spec(ctx.schema_version, node)`.
//! 8. Rank #1129 (`exile_fixed_library_tops_and_cast`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_exile_fixed_library_tops_and_cast_spec(ctx.schema_version, node)`.
//! 9. Rank #1136 (`variable_library_selection`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_o::parse_variable_library_selection_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_O_SCHEMA_VERSION: u16 = 6;

const MYRIAD_TOKEN_DEST_EXACT_KEYS: &[&str] = &[
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "op",
    "player",
];

const LINKED_EXILE_RETURN_EXILE_KEYS: &[&str] =
    &["binding_id", "cards", "op", "phase", "spec"];
const LINKED_EXILE_RETURN_RETURN_KEYS: &[&str] = &["binding_id", "op", "phase", "spec"];
const LINKED_EXILE_RETURN_SPEC_KEYS: &[&str] = &[
    "controller",
    "entry_counters",
    "keywords",
    "schema_version",
    "tapped",
    "timing",
];

const EXILE_EACH_OPPONENT_TOP_KEYS: &[&str] = &["controller", "op", "schema_version"];

const GY_RETURN_SUBTYPE_DRAW_KEYS: &[&str] = &["card", "graveyard_return_subtype_draw", "op"];
const GY_RETURN_SUBTYPE_DRAW_INNER_KEYS: &[&str] = &["schema_version", "subtype"];

const DALEK_EMPEROR_CHOICE_KEYS: &[&str] = &["op", "p2_b2_26_version", "player"];

const DISCARD_DRAW_UP_TO_KEYS: &[&str] = &["draw_offset", "maximum", "op", "schema_version"];

const EXILE_FIXED_LIB_TOPS_CAST_KEYS: &[&str] = &[
    "decline",
    "op",
    "player",
    "schema_version",
    "scope",
    "supplier",
];

const VAR_LIB_SELECTION_KEYS: &[&str] = &[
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
    "selected_reveal",
    "selection_policy",
];
const VAR_LIB_LOOK_COUNT_KEYS: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];
const PUBLIC_QUERY_AMOUNT_KEYS: &[&str] = &[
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
];
const PUBLIC_QUERY_FILTER_KEYS: &[&str] = &[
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

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_O_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_O_SCHEMA_VERSION}, got {schema_version}"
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
        let mut want = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {want:?}"
        )));
    }
    Ok(map)
}

fn require_non_empty_string<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let value = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be a non-empty string"
        )));
    }
    Ok(value)
}

fn require_op<'a>(
    map: &'a Map<String, Value>,
    expected_op: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let op = require_non_empty_string(map, "op", label)?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}.op must be \"{expected_op}\", got \"{op}\""
        )));
    }
    Ok(op)
}

fn require_u64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u64> {
    map.get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))
}

fn require_i64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i64> {
    map.get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))
}

fn require_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

// ---------------------------------------------------------------------------
// 1. Rank #1099: choose_myriad_token_destinations
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseMyriadTokenDestinationsSpec {
    pub op: String,
    pub player: String,
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
}

pub fn parse_choose_myriad_token_destinations_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseMyriadTokenDestinationsSpec> {
    const LABEL: &str = "choose_myriad_token_destinations";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, MYRIAD_TOKEN_DEST_EXACT_KEYS, LABEL)?;
    let op = require_op(map, "choose_myriad_token_destinations", LABEL)?.to_string();
    let player = require_non_empty_string(map, "player", LABEL)?.to_string();
    let copy_of = require_non_empty_string(map, "copy_of", LABEL)?.to_string();
    let copy_snapshot = require_non_empty_string(map, "copy_snapshot", LABEL)?.to_string();
    let defending_player = require_non_empty_string(map, "defending_player", LABEL)?.to_string();
    Ok(ChooseMyriadTokenDestinationsSpec {
        op,
        player,
        copy_of,
        copy_snapshot,
        defending_player,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #1112: linked_exile_return (exile & return phases)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnInnerSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<String>,
    pub schema_version: u64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub op: String,
    pub binding_id: String,
    pub phase: String,
    pub cards: Option<String>,
    pub spec: LinkedExileReturnInnerSpec,
}

fn parse_linked_exile_return_inner(
    value: &Value,
    label: &str,
) -> LoweringResult<LinkedExileReturnInnerSpec> {
    let inner_label = format!("{label}.spec");
    let map = expect_exact_object(value, LINKED_EXILE_RETURN_SPEC_KEYS, &inner_label)?;
    let controller = require_non_empty_string(map, "controller", &inner_label)?.to_string();
    let entry_counters = map
        .get("entry_counters")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{inner_label}.entry_counters must be an array")))?
        .clone();
    let keywords_arr = map
        .get("keywords")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{inner_label}.keywords must be an array")))?;
    let mut keywords = Vec::with_capacity(keywords_arr.len());
    for kw in keywords_arr {
        let s = kw
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{inner_label}.keywords entries must be strings")))?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{inner_label}.keywords entries must be non-empty"
            )));
        }
        keywords.push(s.to_string());
    }
    let inner_schema = require_u64(map, "schema_version", &inner_label)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{inner_label}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    let tapped = require_bool(map, "tapped", &inner_label)?;
    let timing = require_non_empty_string(map, "timing", &inner_label)?.to_string();
    Ok(LinkedExileReturnInnerSpec {
        controller,
        entry_counters,
        keywords,
        schema_version: inner_schema,
        tapped,
        timing,
    })
}

pub fn parse_linked_exile_return_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LinkedExileReturnSpec> {
    const LABEL: &str = "linked_exile_return";
    require_schema_v6(schema_version, LABEL)?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} must be a JSON object")))?;
    let phase = obj
        .get("phase")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.phase must be a string")))?;
    let (map, cards) = match phase {
        "exile" => {
            let map = expect_exact_object(value, LINKED_EXILE_RETURN_EXILE_KEYS, LABEL)?;
            let cards = require_non_empty_string(map, "cards", LABEL)?.to_string();
            (map, Some(cards))
        }
        "return" => {
            let map = expect_exact_object(value, LINKED_EXILE_RETURN_RETURN_KEYS, LABEL)?;
            (map, None)
        }
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.phase must be \"exile\" or \"return\", got \"{other}\""
            )));
        }
    };
    let op = require_op(map, "linked_exile_return", LABEL)?.to_string();
    let binding_id = require_non_empty_string(map, "binding_id", LABEL)?.to_string();
    let spec_val = map
        .get("spec")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.spec is required")))?;
    let spec = parse_linked_exile_return_inner(spec_val, LABEL)?;
    Ok(LinkedExileReturnSpec {
        op,
        binding_id,
        phase: phase.to_string(),
        cards,
        spec,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #1116: exile_each_opponent_library_top
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileEachOpponentLibraryTopSpec {
    pub op: String,
    pub controller: String,
    pub schema_version: u64,
}

pub fn parse_exile_each_opponent_library_top_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileEachOpponentLibraryTopSpec> {
    const LABEL: &str = "exile_each_opponent_library_top";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, EXILE_EACH_OPPONENT_TOP_KEYS, LABEL)?;
    let op = require_op(map, "exile_each_opponent_library_top", LABEL)?.to_string();
    let controller = require_non_empty_string(map, "controller", LABEL)?.to_string();
    let inner_schema = require_u64(map, "schema_version", LABEL)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    Ok(ExileEachOpponentLibraryTopSpec {
        op,
        controller,
        schema_version: inner_schema,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #1122: return_graveyard_card_to_owner_hand + graveyard_return_subtype_draw
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnSubtypeDrawRuleSpec {
    pub schema_version: u64,
    pub subtype: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnSubtypeDrawSpec {
    pub op: String,
    pub card: String,
    pub graveyard_return_subtype_draw: GraveyardReturnSubtypeDrawRuleSpec,
}

pub fn parse_graveyard_return_subtype_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GraveyardReturnSubtypeDrawSpec> {
    const LABEL: &str = "graveyard_return_subtype_draw";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GY_RETURN_SUBTYPE_DRAW_KEYS, LABEL)?;
    let op = require_op(map, "return_graveyard_card_to_owner_hand", LABEL)?.to_string();
    let card = require_non_empty_string(map, "card", LABEL)?.to_string();
    let inner_val = map
        .get("graveyard_return_subtype_draw")
        .ok_or_else(|| {
            LoweringError::native(format!("{LABEL}.graveyard_return_subtype_draw is required"))
        })?;
    let inner_map = expect_exact_object(
        inner_val,
        GY_RETURN_SUBTYPE_DRAW_INNER_KEYS,
        "graveyard_return_subtype_draw.graveyard_return_subtype_draw",
    )?;
    let inner_schema = require_u64(
        inner_map,
        "schema_version",
        "graveyard_return_subtype_draw.graveyard_return_subtype_draw",
    )?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.graveyard_return_subtype_draw.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    let subtype = require_non_empty_string(
        inner_map,
        "subtype",
        "graveyard_return_subtype_draw.graveyard_return_subtype_draw",
    )?
    .to_string();
    Ok(GraveyardReturnSubtypeDrawSpec {
        op,
        card,
        graveyard_return_subtype_draw: GraveyardReturnSubtypeDrawRuleSpec {
            schema_version: inner_schema,
            subtype,
        },
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #1123: p2_b2_26_dalek_emperor_choice
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DalekEmperorChoiceSpec {
    pub op: String,
    pub p2_b2_26_version: u64,
    pub player: String,
}

pub fn parse_dalek_emperor_choice_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DalekEmperorChoiceSpec> {
    const LABEL: &str = "p2_b2_26_dalek_emperor_choice";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, DALEK_EMPEROR_CHOICE_KEYS, LABEL)?;
    let op = require_op(map, "p2_b2_26_dalek_emperor_choice", LABEL)?.to_string();
    let version = require_u64(map, "p2_b2_26_version", LABEL)?;
    if version < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.p2_b2_26_version must be >= 1, got {version}"
        )));
    }
    let player = require_non_empty_string(map, "player", LABEL)?.to_string();
    Ok(DalekEmperorChoiceSpec {
        op,
        p2_b2_26_version: version,
        player,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #1128: discard_draw_up_to
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardDrawUpToSpec {
    pub op: String,
    pub draw_offset: i64,
    pub maximum: String,
    pub schema_version: u64,
}

pub fn parse_discard_draw_up_to_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiscardDrawUpToSpec> {
    const LABEL: &str = "discard_draw_up_to";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, DISCARD_DRAW_UP_TO_KEYS, LABEL)?;
    let op = require_op(map, "discard_draw_up_to", LABEL)?.to_string();
    let draw_offset = require_i64(map, "draw_offset", LABEL)?;
    if draw_offset < 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}.draw_offset must be non-negative, got {draw_offset}"
        )));
    }
    let maximum = require_non_empty_string(map, "maximum", LABEL)?.to_string();
    let inner_schema = require_u64(map, "schema_version", LABEL)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    Ok(DiscardDrawUpToSpec {
        op,
        draw_offset,
        maximum,
        schema_version: inner_schema,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #1129: exile_fixed_library_tops_and_cast
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFixedLibraryTopsAndCastSpec {
    pub op: String,
    pub player: String,
    pub scope: String,
    pub schema_version: u64,
    pub decline: Option<Value>,
    pub supplier: Option<Value>,
}

pub fn parse_exile_fixed_library_tops_and_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileFixedLibraryTopsAndCastSpec> {
    const LABEL: &str = "exile_fixed_library_tops_and_cast";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, EXILE_FIXED_LIB_TOPS_CAST_KEYS, LABEL)?;
    let op = require_op(map, "exile_fixed_library_tops_and_cast", LABEL)?.to_string();
    let player = require_non_empty_string(map, "player", LABEL)?.to_string();
    let scope = require_non_empty_string(map, "scope", LABEL)?.to_string();
    let inner_schema = require_u64(map, "schema_version", LABEL)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    let decline = match map.get("decline") {
        Some(Value::Null) => None,
        Some(other) => Some(other.clone()),
        None => {
            return Err(LoweringError::native(format!(
                "{LABEL}.decline must be present"
            )))
        }
    };
    let supplier = match map.get("supplier") {
        Some(Value::Null) => None,
        Some(other) => Some(other.clone()),
        None => {
            return Err(LoweringError::native(format!(
                "{LABEL}.supplier must be present"
            )))
        }
    };
    Ok(ExileFixedLibraryTopsAndCastSpec {
        op,
        player,
        scope,
        schema_version: inner_schema,
        decline,
        supplier,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #1136: variable_library_selection
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicQueryFilterSpec {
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicQueryAmountSpec {
    pub counter_name: Option<String>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<String>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: PublicQueryFilterSpec,
    pub reduction: String,
    pub schema_version: u64,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibraryLookCountSpec {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: PublicQueryAmountSpec,
    pub schema_version: u64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpec {
    pub op: String,
    pub player: String,
    pub look_count: VariableLibraryLookCountSpec,
    pub minimum: u64,
    pub maximum: u64,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: u64,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

fn require_string_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{label}.{key} entries must be strings")))?;
        out.push(s.to_string());
    }
    Ok(out)
}

fn require_opt_string(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) => Ok(Some(s.clone())),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be a string or null"
        ))),
    }
}

fn require_opt_bool(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Bool(b)) => Ok(Some(*b)),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be a boolean or null"
        ))),
    }
}

fn parse_public_query_filter(value: &Value, label: &str) -> LoweringResult<PublicQueryFilterSpec> {
    let map = expect_exact_object(value, PUBLIC_QUERY_FILTER_KEYS, label)?;
    let zones = require_string_vec(map, "zones", label)?;
    if zones.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.zones must be non-empty"
        )));
    }
    Ok(PublicQueryFilterSpec {
        colors_all: require_string_vec(map, "colors_all", label)?,
        colors_any: require_string_vec(map, "colors_any", label)?,
        controller: require_opt_string(map, "controller", label)?,
        exclude_ref: require_opt_string(map, "exclude_ref", label)?,
        excluded_types: require_string_vec(map, "excluded_types", label)?,
        include_phased_out: require_bool(map, "include_phased_out", label)?,
        keywords_all: require_string_vec(map, "keywords_all", label)?,
        known_to_actor: require_opt_string(map, "known_to_actor", label)?,
        owner: require_opt_string(map, "owner", label)?,
        subtypes_all: require_string_vec(map, "subtypes_all", label)?,
        supertypes_all: require_string_vec(map, "supertypes_all", label)?,
        tapped: require_opt_bool(map, "tapped", label)?,
        token: require_opt_bool(map, "token", label)?,
        types_all: require_string_vec(map, "types_all", label)?,
        types_any: require_string_vec(map, "types_any", label)?,
        zones,
    })
}

fn parse_public_query_amount(value: &Value, label: &str) -> LoweringResult<PublicQueryAmountSpec> {
    let map = expect_exact_object(value, PUBLIC_QUERY_AMOUNT_KEYS, label)?;
    let query_val = map
        .get("query")
        .ok_or_else(|| LoweringError::native(format!("{label}.query is required")))?;
    let query = parse_public_query_filter(query_val, &format!("{label}.query"))?;
    let inner_schema = require_u64(map, "schema_version", label)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    Ok(PublicQueryAmountSpec {
        counter_name: require_opt_string(map, "counter_name", label)?,
        exclude_attached_object: require_bool(map, "exclude_attached_object", label)?,
        exclude_source: require_bool(map, "exclude_source", label)?,
        mana_colors: require_string_vec(map, "mana_colors", label)?,
        multiplier: require_i64(map, "multiplier", label)?,
        offset: require_i64(map, "offset", label)?,
        query,
        reduction: require_non_empty_string(map, "reduction", label)?.to_string(),
        schema_version: inner_schema,
        scope: require_non_empty_string(map, "scope", label)?.to_string(),
    })
}

pub fn parse_variable_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<VariableLibrarySelectionSpec> {
    const LABEL: &str = "variable_library_selection";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, VAR_LIB_SELECTION_KEYS, LABEL)?;
    let op = require_op(map, "variable_library_selection", LABEL)?.to_string();
    let player = require_non_empty_string(map, "player", LABEL)?.to_string();
    let look_val = map
        .get("look_count")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.look_count is required")))?;
    let look_map = expect_exact_object(
        look_val,
        VAR_LIB_LOOK_COUNT_KEYS,
        "variable_library_selection.look_count",
    )?;
    let look_schema = require_u64(
        look_map,
        "schema_version",
        "variable_library_selection.look_count",
    )?;
    if look_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.look_count.schema_version must be >= 1, got {look_schema}"
        )));
    }
    let quantity_val = look_map
        .get("quantity")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.look_count.quantity is required")))?;
    let quantity = parse_public_query_amount(
        quantity_val,
        "variable_library_selection.look_count.quantity",
    )?;
    let look_count = VariableLibraryLookCountSpec {
        binding_id: require_non_empty_string(
            look_map,
            "binding_id",
            "variable_library_selection.look_count",
        )?
        .to_string(),
        coefficient: require_i64(
            look_map,
            "coefficient",
            "variable_library_selection.look_count",
        )?,
        kind: require_non_empty_string(
            look_map,
            "kind",
            "variable_library_selection.look_count",
        )?
        .to_string(),
        quantity,
        schema_version: look_schema,
    };
    let minimum = require_u64(map, "minimum", LABEL)?;
    let maximum = require_u64(map, "maximum", LABEL)?;
    if minimum > maximum {
        return Err(LoweringError::native(format!(
            "{LABEL}.minimum ({minimum}) must be <= maximum ({maximum})"
        )));
    }
    let predicate_groups = map
        .get("predicate_groups")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.predicate_groups must be an array")))?
        .clone();
    let inner_schema = require_u64(map, "schema_version", LABEL)?;
    if inner_schema < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 1, got {inner_schema}"
        )));
    }
    Ok(VariableLibrarySelectionSpec {
        op,
        player,
        look_count,
        minimum,
        maximum,
        predicate_groups,
        public_reveal: require_bool(map, "public_reveal", LABEL)?,
        remainder_destination: require_non_empty_string(map, "remainder_destination", LABEL)?
            .to_string(),
        remainder_order: require_non_empty_string(map, "remainder_order", LABEL)?.to_string(),
        schema_version: inner_schema,
        selected_reveal: require_bool(map, "selected_reveal", LABEL)?,
        selection_policy: require_non_empty_string(map, "selection_policy", LABEL)?.to_string(),
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_myriad_and_rejects_pre_v6_or_extra_keys() {
        let node = json!({
            "op": "choose_myriad_token_destinations",
            "player": "$controller",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player"
        });
        assert!(parse_choose_myriad_token_destinations_spec(5, &node).is_err());
        let parsed =
            parse_choose_myriad_token_destinations_spec(6, &node).expect("myriad spec ok");
        assert_eq!(parsed.player, "$controller");
        assert_eq!(parsed.copy_of, "$source");

        let bad = json!({
            "op": "choose_myriad_token_destinations",
            "player": "$controller",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "extra": true
        });
        assert!(parse_choose_myriad_token_destinations_spec(6, &bad).is_err());
    }

    #[test]
    fn parses_linked_exile_return_exile_and_return_phases() {
        let exile = json!({
            "op": "linked_exile_return",
            "binding_id": "blink:f8cb88f731aeb11b4fc8c314",
            "cards": "$targets",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 2,
                "tapped": false,
                "timing": "source_departure"
            }
        });
        let ret = json!({
            "op": "linked_exile_return",
            "binding_id": "blink:f8cb88f731aeb11b4fc8c314",
            "phase": "return",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 2,
                "tapped": false,
                "timing": "source_departure"
            }
        });
        let p_exile = parse_linked_exile_return_spec(6, &exile).expect("exile ok");
        assert_eq!(p_exile.cards.as_deref(), Some("$targets"));
        let p_ret = parse_linked_exile_return_spec(6, &ret).expect("return ok");
        assert!(p_ret.cards.is_none());
        assert_eq!(p_ret.spec.timing, "source_departure");
    }

    #[test]
    fn parses_exile_each_opponent_top_and_gy_subtype_draw() {
        let top = json!({
            "op": "exile_each_opponent_library_top",
            "controller": "$controller",
            "schema_version": 1
        });
        let parsed_top =
            parse_exile_each_opponent_library_top_spec(6, &top).expect("exile top ok");
        assert_eq!(parsed_top.schema_version, 1);

        let gy = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": {
                "schema_version": 115,
                "subtype": "zombie"
            }
        });
        let parsed_gy = parse_graveyard_return_subtype_draw_spec(6, &gy).expect("gy subtype ok");
        assert_eq!(parsed_gy.graveyard_return_subtype_draw.subtype, "zombie");
    }

    #[test]
    fn parses_dalek_choice_discard_draw_and_etali_top_cast() {
        let dalek = json!({
            "op": "p2_b2_26_dalek_emperor_choice",
            "p2_b2_26_version": 1,
            "player": "$controller"
        });
        assert_eq!(
            parse_dalek_emperor_choice_spec(6, &dalek)
                .expect("dalek ok")
                .p2_b2_26_version,
            1
        );

        let dd = json!({
            "op": "discard_draw_up_to",
            "draw_offset": 1,
            "maximum": "hand_size",
            "schema_version": 3
        });
        let parsed_dd = parse_discard_draw_up_to_spec(6, &dd).expect("discard draw ok");
        assert_eq!(parsed_dd.draw_offset, 1);
        assert_eq!(parsed_dd.maximum, "hand_size");

        let etali = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "player": "$controller",
            "scope": "each_library",
            "schema_version": 1,
            "decline": null,
            "supplier": null
        });
        let parsed_etali =
            parse_exile_fixed_library_tops_and_cast_spec(6, &etali).expect("etali ok");
        assert_eq!(parsed_etali.scope, "each_library");
        assert!(parsed_etali.decline.is_none());
    }

    #[test]
    fn parses_variable_library_selection_and_rejects_inverted_bounds() {
        let node = json!({
            "op": "variable_library_selection",
            "player": "$controller",
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "chosen",
            "schema_version": 1,
            "selected_reveal": false,
            "selection_policy": "fixed_any",
            "look_count": {
                "binding_id": "front:front:n1:x:4bb7d6aad632cf531b332b5b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "schema_version": 2,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "reduction": "distinct_basic_land_types",
                    "schema_version": 2,
                    "scope": "controller_zone",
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
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    }
                }
            }
        });
        let parsed = parse_variable_library_selection_spec(6, &node).expect("var lib ok");
        assert_eq!(parsed.look_count.quantity.reduction, "distinct_basic_land_types");

        let mut bad = node;
        bad["minimum"] = json!(2);
        bad["maximum"] = json!(1);
        assert!(parse_variable_library_selection_spec(6, &bad).is_err());
    }
}
