//! W8_HOOKLIST:
//! Additive Wave 8H zero-compile submodule providing strict `#[serde(deny_unknown_fields)]`
//! typed specs, exact-key validators, `program_schema_version >= 6` gating, and focused unit
//! tests for eight library-selection and impulsive-exile lowering opcodes.
//!
//! Corpus audit (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl` [77 shards]):
//! - `variable_library_selection`:
//!     * results.jsonl: 22 cards (`blocked_native`: 21, `blocked_upstream`: 1), 22 findings.
//!     * corpus_enriched_jsonl: 25 nodes / 24 distinct cards across 5 exact key sets
//!       (node `schema_version` in `1..=10`).
//!     * Exemplars: *Worldly Counsel*, *Thassa's Oracle*, *Garruk's Harbinger*,
//!       *Stirring Honormancer*, *Machinate*, *Nael, Avizoa Aeronaut*.
//! - `discard_hands_then_draw`:
//!     * results.jsonl: 20 cards (`blocked_native`: 20), 20 findings.
//!     * corpus_enriched_jsonl: 22 nodes / 21 distinct cards across 2 exact key sets
//!       (node `schema_version` in `1..=10`).
//!     * Exemplars: *Heartwarming Redemption*, *Windfall*, *Chandra, Flamecaller*,
//!       *Robber Fly*, *Decaying Time Loop*, *Tolarian Winds*.
//! - `fixed_library_selection`:
//!     * results.jsonl: 39 cards (`blocked_native`: 37, `blocked_upstream`: 2), 39 findings
//!       (22 minimum-0 / non-`$controller` / policy gap, 15 untargeted V5+ resolving spell gap,
//!       2 unsupported `remainder_destination`).
//!     * corpus_enriched_jsonl: 303 nodes / 286 distinct cards across 21 exact key sets.
//!     * Exemplars: *Benefaction of Rhonas*, *Beast Hunt*, *Kiora, Master of the Depths*,
//!       *Mulch*, *In the Presence of Ages*, *Traveling Botanist*.
//! - `reveal_until_library_selection`:
//!     * results.jsonl: 19 cards (`blocked_native`: 18, `blocked_upstream`: 1), 19 findings.
//!     * corpus_enriched_jsonl: 26 nodes / 26 distinct cards across 4 exact key sets
//!       (node `schema_version` in `1..=7`).
//!     * Exemplars: *Treasure Hunt*, *Hermit Druid*, *The Regalia*,
//!       *Yuna's Whistle*, *Tezzeret, Master of Metal*, *Clifftop Lookout*.
//! - `exile_fixed_library_tops_and_cast`:
//!     * results.jsonl: 18 cards (`blocked_native`: 17, `blocked_upstream`: 1), 18 findings.
//!     * corpus_enriched_jsonl: 29 nodes / 26 distinct cards across 10 exact key sets
//!       (node `schema_version` in `1..=8`, plus `wand_of_wonder_d20_version=1`).
//!     * Exemplars: *Party Thrasher*, *Etali, Primal Storm*, *Chandra, Torch of Defiance*,
//!       *Jaya, Fiery Negotiator*, *Magmatic Channeler*, *Heroes' Hangout*.
//! - `choose_owner_library_position`:
//!     * results.jsonl: 17 cards (`blocked_native`: 17), 17 findings.
//!     * corpus_enriched_jsonl: 24 nodes / 21 distinct cards, 1 exact key set (`schema_version=1`).
//!     * Exemplars: *Misleading Motes*, *Vanish from Sight*, *Uneasy Partings*,
//!       *Uncharted Voyage*, *Guidance Failure*, *Run Behind*.
//! - `discover`:
//!     * results.jsonl: 18 cards (`blocked_native`: 17, `blocked_upstream`: 1), 18 findings.
//!     * corpus_enriched_jsonl: 24 nodes / 24 distinct cards, 1 exact key set (`schema_version` 1..=2).
//!     * Exemplars: *Chimil, the Inner Sun*, *U.S.S. Discovery, at Black Alert*, *Hidden Nursery*,
//!       *Zoetic Glyph*, *Long-Range Sensor*, *Primordial Gnawer*.
//! - `exile_top_library_card`:
//!     * results.jsonl: 15 cards (`blocked_native`: 15), 16 findings.
//!     * corpus_enriched_jsonl: 20 nodes / 18 distinct cards across 6 exact key sets.
//!     * Exemplars: *Fathom Feeder*, *Ruination Guide*, *Dominator Drone*,
//!       *Vile Aggregate*, *Nightveil Specter*, *Mystic Forge*.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_lib_impulsive;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs` (`OPCODE_TABLE`):
//!    - `"fixed_library_selection"` (existing entry at line 134 -> `lower_fixed_library_selection` at line 4279,
//!      fallback to `w9_scry_surveil_mill::lower_fixed_library_selection` at line 4288):
//!      Validate unlowered V6+ shapes via `w8_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)`.
//!    - `"variable_library_selection"` (currently unhooked in `OPCODE_TABLE`):
//!      Validate via `w8_lib_impulsive::parse_variable_library_selection(map, ctx.schema_version)`.
//!    - `"discard_hands_then_draw"` (currently unhooked in `OPCODE_TABLE`):
//!      Validate via `w8_lib_impulsive::parse_discard_hands_then_draw(map, ctx.schema_version)`.
//!    - `"reveal_until_library_selection"` (currently unhooked; fail-closed stub at `w9_scry_surveil_mill.rs:905`):
//!      Validate via `w8_lib_impulsive::parse_reveal_until_library_selection(map, ctx.schema_version)`.
//!    - `"exile_fixed_library_tops_and_cast"` (currently unhooked in `OPCODE_TABLE`):
//!      Validate via `w8_lib_impulsive::parse_exile_fixed_library_tops_and_cast(map, ctx.schema_version)`.
//!    - `"choose_owner_library_position"` (currently unhooked in `OPCODE_TABLE`):
//!      Validate via `w8_lib_impulsive::parse_choose_owner_library_position(map, ctx.schema_version)`.
//!    - `"discover"` (currently unhooked in `OPCODE_TABLE`):
//!      Validate via `w8_lib_impulsive::parse_discover(map, ctx.schema_version)`.
//!    - `"exile_top_library_card"` (currently unhooked; fail-closed stub at `w9_scry_surveil_mill.rs:892`):
//!      Validate via `w8_lib_impulsive::parse_exile_top_library_card(map, ctx.schema_version)`.
//!
//! 3. Runtime unlocks required outside this standalone submodule:
//!    - Library-selection runtime ops covering variable look counts, battlefield/exile/top destinations,
//!      `all_matching`/`optional_slots`/`random_matching` policies, `total_mana_value_max`, and top-card reveal life branches.
//!    - Wheel / hand-cycle runtime op (`discard_hands_then_draw`) with `own`/`greatest`/`none` reductions and prompt variant.
//!    - Reveal-until runtime op with `stop_count` (`u16 | "$x"`), `all_revealed`, `exile_count`, and `grouped_assimilation`.
//!    - Impulsive-exile cast/play runtime ops (`exile_fixed_library_tops_and_cast`, `exile_top_library_card`)
//!      with linked-exile permissions, supplier scopes, decline followups, and duration tracking.
//!    - Owner-library placement choice (`choose_owner_library_position`) and keyword action `discover`.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero placeholder macros, zero edits to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Opcode constants & minimum program schema version
// ---------------------------------------------------------------------------

pub const MIN_PROGRAM_SCHEMA_VERSION: u16 = 6;

pub const OP_VARIABLE_LIBRARY_SELECTION: &str = "variable_library_selection";
pub const OP_DISCARD_HANDS_THEN_DRAW: &str = "discard_hands_then_draw";
pub const OP_FIXED_LIBRARY_SELECTION: &str = "fixed_library_selection";
pub const OP_REVEAL_UNTIL_LIBRARY_SELECTION: &str = "reveal_until_library_selection";
pub const OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST: &str = "exile_fixed_library_tops_and_cast";
pub const OP_CHOOSE_OWNER_LIBRARY_POSITION: &str = "choose_owner_library_position";
pub const OP_DISCOVER: &str = "discover";
pub const OP_EXILE_TOP_LIBRARY_CARD: &str = "exile_top_library_card";

// ---------------------------------------------------------------------------
// Strict validation helpers
// ---------------------------------------------------------------------------

fn require_program_schema_v6(program_schema_version: u16, op: &str) -> LoweringResult<()> {
    if program_schema_version < MIN_PROGRAM_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires program schema version >= {MIN_PROGRAM_SCHEMA_VERSION}, got {program_schema_version}"
        )));
    }
    Ok(())
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    let raw = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("`{expected_op}` missing field `op`")))?;
    let op = exact_str(raw, &format!("`{expected_op}`.op"))?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "expected op `{expected_op}`, got `{op}`"
        )));
    }
    Ok(())
}

fn has_exact_key_set(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_key_set(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn match_key_set(
    map: &Map<String, Value>,
    variants: &[&[&str]],
    label: &str,
) -> LoweringResult<usize> {
    if let Some(idx) = variants
        .iter()
        .position(|keys| has_exact_key_set(map, keys))
    {
        return Ok(idx);
    }
    let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
    got.sort_unstable();
    Err(LoweringError::native(format!(
        "{label} has unexpected key set: {got:?}"
    )))
}

fn required_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))
}

fn require_positive_u16(value: &Value, label: &str) -> LoweringResult<u16> {
    let n = exact_u16(value, label)?;
    if n == 0 {
        return Err(LoweringError::native(format!("{label} must be >= 1")));
    }
    Ok(n)
}

fn require_exact_u32_in_range(
    value: &Value,
    min: u32,
    max: u32,
    label: &str,
) -> LoweringResult<u32> {
    let n = exact_u32(value, label)?;
    if n < min || n > max {
        return Err(LoweringError::native(format!(
            "{label} must be in {min}..={max}, got {n}"
        )));
    }
    Ok(n)
}

fn require_one_of<'a>(value: &'a Value, allowed: &[&str], label: &str) -> LoweringResult<&'a str> {
    let s = exact_str(value, label)?;
    if allowed.contains(&s) {
        Ok(s)
    } else {
        Err(LoweringError::native(format!(
            "{label} has unsupported value `{s}` (expected one of {allowed:?})"
        )))
    }
}

fn require_predicate_groups(value: &Value, label: &str) -> LoweringResult<Vec<Vec<Value>>> {
    let outer = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut groups = Vec::with_capacity(outer.len());
    for (gi, entry) in outer.iter().enumerate() {
        let inner = entry.as_array().ok_or_else(|| {
            LoweringError::native(format!(
                "{label}[{gi}] must be an array of predicate objects"
            ))
        })?;
        let mut group = Vec::with_capacity(inner.len());
        for (pi, pred) in inner.iter().enumerate() {
            if !pred.is_object() {
                return Err(LoweringError::native(format!(
                    "{label}[{gi}][{pi}] must be an object"
                )));
            }
            group.push(pred.clone());
        }
        groups.push(group);
    }
    Ok(groups)
}

// ---------------------------------------------------------------------------
// Shared closed amount & reference enums
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicAmountSpec {
    pub kind: String,
    pub schema_version: u16,
    pub payload: Value,
}

fn parse_dynamic_amount(value: &Value, label: &str) -> LoweringResult<DynamicAmountSpec> {
    let map = require_obj(value, label)?;
    let kind = exact_str(
        required_field(map, "kind", label)?,
        &format!("{label}.kind"),
    )?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    match kind {
        "public_query_effect_amount" => {
            if !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "coefficient",
                    "kind",
                    "quantity",
                    "schema_version",
                ],
            ) && !has_exact_key_set(map, &["coefficient", "kind", "quantity", "schema_version"])
            {
                return Err(LoweringError::native(format!(
                    "{label} public_query_effect_amount has unexpected keys"
                )));
            }
            if !required_field(map, "quantity", label)?.is_object() {
                return Err(LoweringError::native(format!(
                    "{label}.quantity must be an object"
                )));
            }
        }
        "cast_x_effect_amount" => {
            require_exact_map_keys(map, &["coefficient", "kind", "schema_version"], label)?;
        }
        "scalar_effect_amount" => {
            if !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "characteristic",
                    "coefficient",
                    "history_fact",
                    "kind",
                    "origin",
                    "schema_version",
                ],
            ) && !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "characteristic",
                    "coefficient",
                    "counter_name",
                    "history_fact",
                    "kind",
                    "origin",
                    "schema_version",
                ],
            ) {
                return Err(LoweringError::native(format!(
                    "{label} scalar_effect_amount has unexpected keys"
                )));
            }
            let _ = exact_nonempty_str(
                required_field(map, "origin", label)?,
                &format!("{label}.origin"),
            )?;
        }
        "actual_cast_mana_total" => {
            require_exact_map_keys(map, &["kind", "schema_version"], label)?;
        }
        other => {
            return Err(LoweringError::native(format!(
                "{label} has unsupported dynamic amount kind `{other}`"
            )));
        }
    }
    Ok(DynamicAmountSpec {
        kind: kind.to_owned(),
        schema_version,
        payload: value.clone(),
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum SelectionMaxSpec {
    Fixed(u16),
    AllLooked,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum SelectionPolicy {
    FixedAny,
    UpToAny,
    UpToMatching,
    AllMatching,
    OptionalSlots,
    RandomMatching,
}

fn parse_selection_policy(value: &Value, label: &str) -> LoweringResult<SelectionPolicy> {
    match exact_str(value, label)? {
        "fixed_any" => Ok(SelectionPolicy::FixedAny),
        "up_to_any" => Ok(SelectionPolicy::UpToAny),
        "up_to_matching" => Ok(SelectionPolicy::UpToMatching),
        "all_matching" => Ok(SelectionPolicy::AllMatching),
        "optional_slots" => Ok(SelectionPolicy::OptionalSlots),
        "random_matching" => Ok(SelectionPolicy::RandomMatching),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported selection_policy `{other}`"
        ))),
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RemainderOrder {
    Chosen,
    Random,
}

fn parse_remainder_order(value: &Value, label: &str) -> LoweringResult<RemainderOrder> {
    match exact_str(value, label)? {
        "chosen" => Ok(RemainderOrder::Chosen),
        "random" => Ok(RemainderOrder::Random),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported remainder_order `{other}`"
        ))),
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum SelectedDestination {
    Hand,
    LibraryTop,
    Battlefield,
    ExileFaceDown,
    ExileFaceDownHideaway,
    ExileFaceDownCast,
    ExileThenResolvingCast,
}

fn parse_selected_destination(value: &Value, label: &str) -> LoweringResult<SelectedDestination> {
    match exact_str(value, label)? {
        "hand" => Ok(SelectedDestination::Hand),
        "library_top" => Ok(SelectedDestination::LibraryTop),
        "battlefield" => Ok(SelectedDestination::Battlefield),
        "exile_face_down" => Ok(SelectedDestination::ExileFaceDown),
        "exile_face_down_hideaway" => Ok(SelectedDestination::ExileFaceDownHideaway),
        "exile_face_down_cast" => Ok(SelectedDestination::ExileFaceDownCast),
        "exile_then_resolving_cast" => Ok(SelectedDestination::ExileThenResolvingCast),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported selected_destination `{other}`"
        ))),
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RemainderDestination {
    LibraryBottom,
    Graveyard,
    OptionalGraveyard,
    KeepTop,
    Hand,
    OptionalBottom,
    LibraryTopThenBottom,
    LibraryShuffle,
    LibraryTop,
    Exile,
    LibraryBottomThenExilePlay,
}

fn parse_remainder_destination(value: &Value, label: &str) -> LoweringResult<RemainderDestination> {
    match exact_str(value, label)? {
        "library_bottom" => Ok(RemainderDestination::LibraryBottom),
        "graveyard" => Ok(RemainderDestination::Graveyard),
        "optional_graveyard" => Ok(RemainderDestination::OptionalGraveyard),
        "keep_top" => Ok(RemainderDestination::KeepTop),
        "hand" => Ok(RemainderDestination::Hand),
        "optional_bottom" => Ok(RemainderDestination::OptionalBottom),
        "library_top_then_bottom" => Ok(RemainderDestination::LibraryTopThenBottom),
        "library_shuffle" => Ok(RemainderDestination::LibraryShuffle),
        "library_top" => Ok(RemainderDestination::LibraryTop),
        "exile" => Ok(RemainderDestination::Exile),
        "library_bottom_then_exile_play" => Ok(RemainderDestination::LibraryBottomThenExilePlay),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported remainder_destination `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 1. variable_library_selection (22 wave7 cards; 25 corpus nodes / 5 keysets)
// ---------------------------------------------------------------------------

const VAR_LIB_KEYS_BASE: &[&str] = &[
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
const VAR_LIB_KEYS_DEST: &[&str] = &[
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
const VAR_LIB_KEYS_BATTLEFIELD: &[&str] = &[
    "entry_tapped",
    "look_count",
    "mana_value_limit",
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
const VAR_LIB_KEYS_STAGE: &[&str] = &[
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
    "stage",
];
const VAR_LIB_KEYS_KICKED: &[&str] = &[
    "kicked",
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpec {
    pub schema_version: u16,
    pub player: String,
    pub look_count: DynamicAmountSpec,
    pub minimum: u16,
    pub maximum: SelectionMaxSpec,
    pub predicate_groups: Vec<Vec<Value>>,
    pub public_reveal: bool,
    pub selected_reveal: bool,
    pub selection_policy: SelectionPolicy,
    pub remainder_destination: RemainderDestination,
    pub remainder_order: RemainderOrder,
    pub selected_destination: Option<SelectedDestination>,
    pub entry_tapped: Option<bool>,
    pub mana_value_limit: Option<Value>,
    pub stage: Option<String>,
    pub kicked: Option<String>,
}

pub fn parse_variable_library_selection(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<VariableLibrarySelectionSpec> {
    require_program_schema_v6(program_schema_version, OP_VARIABLE_LIBRARY_SELECTION)?;
    require_exact_op(map, OP_VARIABLE_LIBRARY_SELECTION)?;
    let variant = match_key_set(
        map,
        &[
            VAR_LIB_KEYS_BASE,
            VAR_LIB_KEYS_DEST,
            VAR_LIB_KEYS_BATTLEFIELD,
            VAR_LIB_KEYS_STAGE,
            VAR_LIB_KEYS_KICKED,
        ],
        OP_VARIABLE_LIBRARY_SELECTION,
    )?;

    let schema_version = require_positive_u16(
        required_field(map, "schema_version", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.schema_version",
    )?;
    if schema_version > 10 {
        return Err(LoweringError::native(format!(
            "variable_library_selection.schema_version out of supported range 1..=10: {schema_version}"
        )));
    }
    let player = require_one_of(
        required_field(map, "player", OP_VARIABLE_LIBRARY_SELECTION)?,
        &["$controller"],
        "variable_library_selection.player",
    )?
    .to_owned();
    let look_count = parse_dynamic_amount(
        required_field(map, "look_count", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.look_count",
    )?;
    let minimum = exact_u16(
        required_field(map, "minimum", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.minimum",
    )?;
    let maximum = match required_field(map, "maximum", OP_VARIABLE_LIBRARY_SELECTION)? {
        Value::String(s) if s == "all_looked" => SelectionMaxSpec::AllLooked,
        other => SelectionMaxSpec::Fixed(require_positive_u16(
            other,
            "variable_library_selection.maximum",
        )?),
    };
    if let SelectionMaxSpec::Fixed(max) = maximum {
        if minimum > max {
            return Err(LoweringError::native(format!(
                "variable_library_selection minimum ({minimum}) exceeds maximum ({max})"
            )));
        }
    }
    let predicate_groups = require_predicate_groups(
        required_field(map, "predicate_groups", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.predicate_groups",
    )?;
    let public_reveal = exact_bool(
        required_field(map, "public_reveal", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.public_reveal",
    )?;
    let selected_reveal = exact_bool(
        required_field(map, "selected_reveal", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.selected_reveal",
    )?;
    let selection_policy = parse_selection_policy(
        required_field(map, "selection_policy", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.selection_policy",
    )?;
    let remainder_destination = parse_remainder_destination(
        required_field(map, "remainder_destination", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.remainder_destination",
    )?;
    let remainder_order = parse_remainder_order(
        required_field(map, "remainder_order", OP_VARIABLE_LIBRARY_SELECTION)?,
        "variable_library_selection.remainder_order",
    )?;

    let selected_destination = if matches!(variant, 1 | 2 | 3) {
        Some(parse_selected_destination(
            required_field(map, "selected_destination", OP_VARIABLE_LIBRARY_SELECTION)?,
            "variable_library_selection.selected_destination",
        )?)
    } else {
        None
    };
    let entry_tapped = if variant == 2 {
        Some(exact_bool(
            required_field(map, "entry_tapped", OP_VARIABLE_LIBRARY_SELECTION)?,
            "variable_library_selection.entry_tapped",
        )?)
    } else {
        None
    };
    let mana_value_limit = if variant == 2 {
        let mv = required_field(map, "mana_value_limit", OP_VARIABLE_LIBRARY_SELECTION)?;
        if !mv.is_null() && !mv.is_object() {
            return Err(LoweringError::native(
                "variable_library_selection.mana_value_limit must be null or object",
            ));
        }
        Some(mv.clone())
    } else {
        None
    };
    let stage = if variant == 3 {
        Some(
            require_one_of(
                required_field(map, "stage", OP_VARIABLE_LIBRARY_SELECTION)?,
                &["inspect"],
                "variable_library_selection.stage",
            )?
            .to_owned(),
        )
    } else {
        None
    };
    let kicked = if variant == 4 {
        Some(
            require_one_of(
                required_field(map, "kicked", OP_VARIABLE_LIBRARY_SELECTION)?,
                &["$context.kicked"],
                "variable_library_selection.kicked",
            )?
            .to_owned(),
        )
    } else {
        None
    };

    Ok(VariableLibrarySelectionSpec {
        schema_version,
        player,
        look_count,
        minimum,
        maximum,
        predicate_groups,
        public_reveal,
        selected_reveal,
        selection_policy,
        remainder_destination,
        remainder_order,
        selected_destination,
        entry_tapped,
        mana_value_limit,
        stage,
        kicked,
    })
}

// ---------------------------------------------------------------------------
// 2. discard_hands_then_draw (20 wave7 cards; 22 corpus nodes / 2 keysets)
// ---------------------------------------------------------------------------

const WHEEL_KEYS_STANDARD: &[&str] = &[
    "actor",
    "offset",
    "op",
    "players",
    "reduction",
    "schema_version",
];
const WHEEL_KEYS_PROMPT: &[&str] = &[
    "actor",
    "count",
    "op",
    "players",
    "prompt",
    "schema_version",
];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum WheelPlayers {
    All,
    Opponents,
    Explicit(Vec<String>),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum WheelReduction {
    Own,
    Greatest,
    None,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DiscardHandsThenDrawSpec {
    Standard {
        schema_version: u16,
        actor: String,
        players: WheelPlayers,
        reduction: WheelReduction,
        offset: i32,
    },
    PromptedCount {
        schema_version: u16,
        actor: String,
        players: WheelPlayers,
        count: DynamicAmountSpec,
        prompt: String,
    },
}

fn parse_wheel_players(value: &Value, label: &str) -> LoweringResult<WheelPlayers> {
    match value {
        Value::String(s) if s == "all" => Ok(WheelPlayers::All),
        Value::String(s) if s == "opponents" => Ok(WheelPlayers::Opponents),
        Value::Array(_) => {
            let list = exact_str_list(value, label)?;
            if list.is_empty() {
                return Err(LoweringError::native(format!(
                    "{label} array must be non-empty"
                )));
            }
            for entry in &list {
                if !matches!(
                    *entry,
                    "$controller"
                        | "$target.0"
                        | "$context.player"
                        | "$context.target"
                        | "$context.defending_player"
                ) {
                    return Err(LoweringError::native(format!(
                        "{label} contains unsupported player ref `{entry}`"
                    )));
                }
            }
            Ok(WheelPlayers::Explicit(
                list.into_iter().map(ToOwned::to_owned).collect(),
            ))
        }
        _ => Err(LoweringError::native(format!(
            "{label} must be `all`, `opponents`, or non-empty player-ref array"
        ))),
    }
}

pub fn parse_discard_hands_then_draw(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<DiscardHandsThenDrawSpec> {
    require_program_schema_v6(program_schema_version, OP_DISCARD_HANDS_THEN_DRAW)?;
    require_exact_op(map, OP_DISCARD_HANDS_THEN_DRAW)?;
    let variant = match_key_set(
        map,
        &[WHEEL_KEYS_STANDARD, WHEEL_KEYS_PROMPT],
        OP_DISCARD_HANDS_THEN_DRAW,
    )?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", OP_DISCARD_HANDS_THEN_DRAW)?,
        "discard_hands_then_draw.schema_version",
    )?;
    let actor = require_one_of(
        required_field(map, "actor", OP_DISCARD_HANDS_THEN_DRAW)?,
        &["$controller"],
        "discard_hands_then_draw.actor",
    )?
    .to_owned();
    let players = parse_wheel_players(
        required_field(map, "players", OP_DISCARD_HANDS_THEN_DRAW)?,
        "discard_hands_then_draw.players",
    )?;

    if variant == 0 {
        let reduction = match exact_str(
            required_field(map, "reduction", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.reduction",
        )? {
            "own" => WheelReduction::Own,
            "greatest" => WheelReduction::Greatest,
            "none" => WheelReduction::None,
            other => {
                return Err(LoweringError::native(format!(
                    "discard_hands_then_draw.reduction has unsupported value `{other}`"
                )));
            }
        };
        let offset = exact_i32(
            required_field(map, "offset", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.offset",
        )?;
        Ok(DiscardHandsThenDrawSpec::Standard {
            schema_version,
            actor,
            players,
            reduction,
            offset,
        })
    } else {
        let count = parse_dynamic_amount(
            required_field(map, "count", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.count",
        )?;
        let prompt = exact_nonempty_str(
            required_field(map, "prompt", OP_DISCARD_HANDS_THEN_DRAW)?,
            "discard_hands_then_draw.prompt",
        )?
        .to_owned();
        Ok(DiscardHandsThenDrawSpec::PromptedCount {
            schema_version,
            actor,
            players,
            count,
            prompt,
        })
    }
}

// ---------------------------------------------------------------------------
// 3. fixed_library_selection (39 wave7 cards; 303 corpus nodes / 21 keysets)
// ---------------------------------------------------------------------------

const FIX_BASE_KEYS: &[&str] = &[
    "look_count",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "selected_reveal",
    "selection_policy",
];
const FIX_BASE_SV_KEYS: &[&str] = &[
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
const FIX_DEST_KEYS: &[&str] = &[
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
const FIX_NONLAND_SRC_KEYS: &[&str] = &[
    "look_count",
    "maximum",
    "minimum",
    "nonland_source",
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
const FIX_ENTRY_TAPPED_KEYS: &[&str] = &[
    "entry_tapped",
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
const FIX_MV_LIMIT_KEYS: &[&str] = &[
    "entry_tapped",
    "look_count",
    "mana_value_limit",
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
const FIX_ENTRY_FOLLOWUP_KEYS: &[&str] = &[
    "entry_followup",
    "entry_tapped",
    "look_count",
    "mana_value_limit",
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
const FIX_TOTAL_MV_KEYS: &[&str] = &[
    "entry_tapped",
    "look_count",
    "mana_value_limit",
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
    "total_mana_value_max",
];
const FIX_ATTACKING_KEYS: &[&str] = &[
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
const FIX_ENTRY_TRIGGER_KEYS: &[&str] = &[
    "entry_tapped",
    "entry_trigger",
    "look_count",
    "mana_value_limit",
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
const FIX_OTHERWISE_TOKEN_KEYS: &[&str] = &[
    "entry_tapped",
    "look_count",
    "maximum",
    "minimum",
    "op",
    "otherwise_token",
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
const FIX_COMMITTED_GY_TREASURE_KEYS: &[&str] = &[
    "committed_graveyard_treasure",
    "look_count",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "selected_reveal",
    "selection_policy",
];
const FIX_TOP_BARE_KEYS: &[&str] = &["op", "player", "schema_version"];
const FIX_TOP_LIFE_LOSS_KEYS: &[&str] = &["life_loss", "op", "player", "schema_version"];
const FIX_TOP_LIFE_GAIN_KEYS: &[&str] = &["life_gain", "op", "player", "schema_version"];
const FIX_TOP_LIFE_RESULT_KEYS: &[&str] = &["life_result", "op", "player", "schema_version"];
const FIX_TOP_SADDLED_KEYS: &[&str] = &[
    "life_loss",
    "op",
    "player",
    "saddled_opponent_life_branch",
    "schema_version",
];
const FIX_TOP_REPEAT_KEYS: &[&str] = &[
    "life_loss",
    "op",
    "player",
    "repeat_revealed_top_hand_life",
    "schema_version",
];
const FIX_TOP_LOOK_KEYS: &[&str] = &["look_count", "op", "player", "schema_version"];
const FIX_TOP_ENTRY_COUNTER_KEYS: &[&str] = &[
    "entry_counter",
    "look_count",
    "op",
    "player",
    "schema_version",
];
const FIX_TOP_HAND_SUBTYPE_KEYS: &[&str] = &[
    "hand_subtype",
    "look_count",
    "op",
    "player",
    "schema_version",
];

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelectionCore {
    pub schema_version: Option<u16>,
    pub player: String,
    pub look_count: u16,
    pub minimum: u16,
    pub maximum: u16,
    pub predicate_groups: Vec<Vec<Value>>,
    pub public_reveal: bool,
    pub selected_reveal: bool,
    pub selection_policy: SelectionPolicy,
    pub remainder_destination: RemainderDestination,
    pub remainder_order: RemainderOrder,
    pub selected_destination: Option<SelectedDestination>,
    pub nonland_source: Option<bool>,
    pub entry_tapped: Option<bool>,
    pub mana_value_limit: Option<Value>,
    pub entry_followup: Option<Value>,
    pub total_mana_value_max: Option<u16>,
    pub attacking_entry: Option<bool>,
    pub indestructible_eot: Option<bool>,
    pub entry_trigger: Option<Value>,
    pub otherwise_token: Option<Value>,
    pub committed_graveyard_treasure: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTopRevealSpec {
    pub schema_version: u16,
    pub player: String,
    pub look_count: Option<u16>,
    pub life_loss: Option<String>,
    pub life_gain: Option<String>,
    pub life_result: Option<String>,
    pub saddled_opponent_life_branch: Option<u32>,
    pub repeat_revealed_top_hand_life: Option<Value>,
    pub entry_counter: Option<String>,
    pub hand_subtype: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum FixedLibrarySelectionSpec {
    Selection(FixedSelectionCore),
    TopReveal(FixedTopRevealSpec),
}

pub fn parse_fixed_library_selection(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    require_program_schema_v6(program_schema_version, OP_FIXED_LIBRARY_SELECTION)?;
    require_exact_op(map, OP_FIXED_LIBRARY_SELECTION)?;

    const SELECTION_VARIANTS: &[&[&str]] = &[
        FIX_BASE_KEYS,
        FIX_BASE_SV_KEYS,
        FIX_DEST_KEYS,
        FIX_NONLAND_SRC_KEYS,
        FIX_ENTRY_TAPPED_KEYS,
        FIX_MV_LIMIT_KEYS,
        FIX_ENTRY_FOLLOWUP_KEYS,
        FIX_TOTAL_MV_KEYS,
        FIX_ATTACKING_KEYS,
        FIX_ENTRY_TRIGGER_KEYS,
        FIX_OTHERWISE_TOKEN_KEYS,
        FIX_COMMITTED_GY_TREASURE_KEYS,
    ];
    const TOP_VARIANTS: &[&[&str]] = &[
        FIX_TOP_BARE_KEYS,
        FIX_TOP_LIFE_LOSS_KEYS,
        FIX_TOP_LIFE_GAIN_KEYS,
        FIX_TOP_LIFE_RESULT_KEYS,
        FIX_TOP_SADDLED_KEYS,
        FIX_TOP_REPEAT_KEYS,
        FIX_TOP_LOOK_KEYS,
        FIX_TOP_ENTRY_COUNTER_KEYS,
        FIX_TOP_HAND_SUBTYPE_KEYS,
    ];

    let player = require_one_of(
        required_field(map, "player", OP_FIXED_LIBRARY_SELECTION)?,
        &[
            "$controller",
            "$target.0",
            "$context.defending_player",
            "$context.target",
        ],
        "fixed_library_selection.player",
    )?
    .to_owned();

    if SELECTION_VARIANTS
        .iter()
        .any(|keys| has_exact_key_set(map, keys))
    {
        let schema_version = match map.get("schema_version") {
            Some(v) => Some(require_positive_u16(
                v,
                "fixed_library_selection.schema_version",
            )?),
            None => None,
        };
        let look_count = require_positive_u16(
            required_field(map, "look_count", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.look_count",
        )?;
        let minimum = exact_u16(
            required_field(map, "minimum", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.minimum",
        )?;
        let maximum = require_positive_u16(
            required_field(map, "maximum", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.maximum",
        )?;
        if minimum > maximum {
            return Err(LoweringError::native(format!(
                "fixed_library_selection minimum ({minimum}) exceeds maximum ({maximum})"
            )));
        }
        let predicate_groups = require_predicate_groups(
            required_field(map, "predicate_groups", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.predicate_groups",
        )?;
        let public_reveal = exact_bool(
            required_field(map, "public_reveal", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.public_reveal",
        )?;
        let selected_reveal = exact_bool(
            required_field(map, "selected_reveal", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.selected_reveal",
        )?;
        let selection_policy = parse_selection_policy(
            required_field(map, "selection_policy", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.selection_policy",
        )?;
        let remainder_destination = parse_remainder_destination(
            required_field(map, "remainder_destination", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.remainder_destination",
        )?;
        let remainder_order = parse_remainder_order(
            required_field(map, "remainder_order", OP_FIXED_LIBRARY_SELECTION)?,
            "fixed_library_selection.remainder_order",
        )?;
        let selected_destination = match map.get("selected_destination") {
            Some(v) => Some(parse_selected_destination(
                v,
                "fixed_library_selection.selected_destination",
            )?),
            None => None,
        };
        let nonland_source = match map.get("nonland_source") {
            Some(v) => Some(exact_bool(v, "fixed_library_selection.nonland_source")?),
            None => None,
        };
        let entry_tapped = match map.get("entry_tapped") {
            Some(v) => Some(exact_bool(v, "fixed_library_selection.entry_tapped")?),
            None => None,
        };
        let mana_value_limit = match map.get("mana_value_limit") {
            Some(v) => {
                if !v.is_null() && !v.is_object() && v.as_str() != Some("controlled_land_count") {
                    return Err(LoweringError::native(
                        "fixed_library_selection.mana_value_limit must be null, object, or `controlled_land_count`",
                    ));
                }
                Some(v.clone())
            }
            None => None,
        };
        let entry_followup = match map.get("entry_followup") {
            Some(v) => {
                let obj = require_obj(v, "fixed_library_selection.entry_followup")?;
                if !has_exact_key_set(obj, &["counters"])
                    && !has_exact_key_set(obj, &["counters", "mana_value_max", "schema_version"])
                {
                    return Err(LoweringError::native(
                        "fixed_library_selection.entry_followup has unexpected keys",
                    ));
                }
                Some(v.clone())
            }
            None => None,
        };
        let total_mana_value_max = match map.get("total_mana_value_max") {
            Some(v) => Some(require_positive_u16(
                v,
                "fixed_library_selection.total_mana_value_max",
            )?),
            None => None,
        };
        let attacking_entry = match map.get("attacking_entry") {
            Some(v) => Some(exact_bool(v, "fixed_library_selection.attacking_entry")?),
            None => None,
        };
        let indestructible_eot = match map.get("indestructible_eot") {
            Some(v) => Some(exact_bool(v, "fixed_library_selection.indestructible_eot")?),
            None => None,
        };
        let entry_trigger = match map.get("entry_trigger") {
            Some(v) => {
                let obj = require_obj(v, "fixed_library_selection.entry_trigger")?;
                require_exact_map_keys(
                    obj,
                    &["kind", "value"],
                    "fixed_library_selection.entry_trigger",
                )?;
                Some(v.clone())
            }
            None => None,
        };
        let otherwise_token = match map.get("otherwise_token") {
            Some(v) => {
                let obj = require_obj(v, "fixed_library_selection.otherwise_token")?;
                require_exact_op(obj, "create_token")?;
                Some(v.clone())
            }
            None => None,
        };
        let committed_graveyard_treasure = match map.get("committed_graveyard_treasure") {
            Some(v) => Some(require_exact_u32_in_range(
                v,
                1,
                1,
                "fixed_library_selection.committed_graveyard_treasure",
            )?),
            None => None,
        };

        return Ok(FixedLibrarySelectionSpec::Selection(FixedSelectionCore {
            schema_version,
            player,
            look_count,
            minimum,
            maximum,
            predicate_groups,
            public_reveal,
            selected_reveal,
            selection_policy,
            remainder_destination,
            remainder_order,
            selected_destination,
            nonland_source,
            entry_tapped,
            mana_value_limit,
            entry_followup,
            total_mana_value_max,
            attacking_entry,
            indestructible_eot,
            entry_trigger,
            otherwise_token,
            committed_graveyard_treasure,
        }));
    }

    let _ = match_key_set(map, TOP_VARIANTS, OP_FIXED_LIBRARY_SELECTION)?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", OP_FIXED_LIBRARY_SELECTION)?,
        "fixed_library_selection.schema_version",
    )?;
    let look_count = match map.get("look_count") {
        Some(v) => Some(require_positive_u16(
            v,
            "fixed_library_selection.look_count",
        )?),
        None => None,
    };
    let life_loss = match map.get("life_loss") {
        Some(v) => Some(
            require_one_of(
                v,
                &["revealed_top_mana_value"],
                "fixed_library_selection.life_loss",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let life_gain = match map.get("life_gain") {
        Some(v) => Some(
            require_one_of(
                v,
                &["revealed_top_mana_value"],
                "fixed_library_selection.life_gain",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let life_result = match map.get("life_result") {
        Some(v) => Some(
            require_one_of(
                v,
                &["drain_each_opponent", "lose_life_each_opponent"],
                "fixed_library_selection.life_result",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let saddled_opponent_life_branch = match map.get("saddled_opponent_life_branch") {
        Some(v) => Some(require_exact_u32_in_range(
            v,
            1,
            1,
            "fixed_library_selection.saddled_opponent_life_branch",
        )?),
        None => None,
    };
    let repeat_revealed_top_hand_life = match map.get("repeat_revealed_top_hand_life") {
        Some(v) => {
            let obj = require_obj(v, "fixed_library_selection.repeat_revealed_top_hand_life")?;
            require_exact_map_keys(
                obj,
                &["schema_version", "stage"],
                "fixed_library_selection.repeat_revealed_top_hand_life",
            )?;
            Some(v.clone())
        }
        None => None,
    };
    let entry_counter = match map.get("entry_counter") {
        Some(v) => Some(exact_nonempty_str(v, "fixed_library_selection.entry_counter")?.to_owned()),
        None => None,
    };
    let hand_subtype = match map.get("hand_subtype") {
        Some(v) => Some(exact_nonempty_str(v, "fixed_library_selection.hand_subtype")?.to_owned()),
        None => None,
    };

    Ok(FixedLibrarySelectionSpec::TopReveal(FixedTopRevealSpec {
        schema_version,
        player,
        look_count,
        life_loss,
        life_gain,
        life_result,
        saddled_opponent_life_branch,
        repeat_revealed_top_hand_life,
        entry_counter,
        hand_subtype,
    }))
}

// ---------------------------------------------------------------------------
// 4. reveal_until_library_selection (19 wave7 cards; 26 corpus nodes / 4 keysets)
// ---------------------------------------------------------------------------

const REV_UNTIL_STANDARD_KEYS: &[&str] = &[
    "entry_tapped",
    "op",
    "player",
    "predicate_groups",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selection",
    "stop_count",
];
const REV_UNTIL_EXILE_COUNT_KEYS: &[&str] = &["exile_count", "op", "player", "schema_version"];
const REV_UNTIL_BARE_KEYS: &[&str] = &["op", "player", "schema_version"];
const REV_UNTIL_ASSIM_KEYS: &[&str] = &["grouped_assimilation", "op", "player", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum StopCountSpec {
    Fixed(u16),
    X,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RevealUntilSelection {
    Matching,
    AllRevealed,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RevealUntilLibrarySelectionSpec {
    Standard {
        schema_version: u16,
        player: String,
        predicate_groups: Vec<Vec<Value>>,
        selection: RevealUntilSelection,
        stop_count: StopCountSpec,
        selected_destination: SelectedDestination,
        entry_tapped: bool,
        remainder_destination: RemainderDestination,
        remainder_order: RemainderOrder,
    },
    ExileCount {
        schema_version: u16,
        player: String,
        exile_count: u16,
    },
    Bare {
        schema_version: u16,
        player: String,
    },
    GroupedAssimilation {
        schema_version: u16,
        player: String,
        grouped_assimilation: u32,
    },
}

pub fn parse_reveal_until_library_selection(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    require_program_schema_v6(program_schema_version, OP_REVEAL_UNTIL_LIBRARY_SELECTION)?;
    require_exact_op(map, OP_REVEAL_UNTIL_LIBRARY_SELECTION)?;
    let variant = match_key_set(
        map,
        &[
            REV_UNTIL_STANDARD_KEYS,
            REV_UNTIL_EXILE_COUNT_KEYS,
            REV_UNTIL_BARE_KEYS,
            REV_UNTIL_ASSIM_KEYS,
        ],
        OP_REVEAL_UNTIL_LIBRARY_SELECTION,
    )?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
        "reveal_until_library_selection.schema_version",
    )?;
    let player = require_one_of(
        required_field(map, "player", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
        &["$controller"],
        "reveal_until_library_selection.player",
    )?
    .to_owned();

    match variant {
        0 => {
            let predicate_groups = require_predicate_groups(
                required_field(map, "predicate_groups", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
                "reveal_until_library_selection.predicate_groups",
            )?;
            let selection = match exact_str(
                required_field(map, "selection", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
                "reveal_until_library_selection.selection",
            )? {
                "matching" => RevealUntilSelection::Matching,
                "all_revealed" => RevealUntilSelection::AllRevealed,
                other => {
                    return Err(LoweringError::native(format!(
                        "reveal_until_library_selection.selection has unsupported value `{other}`"
                    )));
                }
            };
            let stop_count =
                match required_field(map, "stop_count", OP_REVEAL_UNTIL_LIBRARY_SELECTION)? {
                    Value::String(s) if s == "$x" => StopCountSpec::X,
                    other => StopCountSpec::Fixed(require_positive_u16(
                        other,
                        "reveal_until_library_selection.stop_count",
                    )?),
                };
            let selected_destination = parse_selected_destination(
                required_field(
                    map,
                    "selected_destination",
                    OP_REVEAL_UNTIL_LIBRARY_SELECTION,
                )?,
                "reveal_until_library_selection.selected_destination",
            )?;
            if !matches!(
                selected_destination,
                SelectedDestination::Hand | SelectedDestination::Battlefield
            ) {
                return Err(LoweringError::native(
                    "reveal_until_library_selection.selected_destination must be `hand` or `battlefield`",
                ));
            }
            let entry_tapped = exact_bool(
                required_field(map, "entry_tapped", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
                "reveal_until_library_selection.entry_tapped",
            )?;
            let remainder_destination = parse_remainder_destination(
                required_field(
                    map,
                    "remainder_destination",
                    OP_REVEAL_UNTIL_LIBRARY_SELECTION,
                )?,
                "reveal_until_library_selection.remainder_destination",
            )?;
            let remainder_order = parse_remainder_order(
                required_field(map, "remainder_order", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
                "reveal_until_library_selection.remainder_order",
            )?;
            Ok(RevealUntilLibrarySelectionSpec::Standard {
                schema_version,
                player,
                predicate_groups,
                selection,
                stop_count,
                selected_destination,
                entry_tapped,
                remainder_destination,
                remainder_order,
            })
        }
        1 => Ok(RevealUntilLibrarySelectionSpec::ExileCount {
            schema_version,
            player,
            exile_count: require_positive_u16(
                required_field(map, "exile_count", OP_REVEAL_UNTIL_LIBRARY_SELECTION)?,
                "reveal_until_library_selection.exile_count",
            )?,
        }),
        2 => Ok(RevealUntilLibrarySelectionSpec::Bare {
            schema_version,
            player,
        }),
        _ => Ok(RevealUntilLibrarySelectionSpec::GroupedAssimilation {
            schema_version,
            player,
            grouped_assimilation: require_exact_u32_in_range(
                required_field(
                    map,
                    "grouped_assimilation",
                    OP_REVEAL_UNTIL_LIBRARY_SELECTION,
                )?,
                1,
                1,
                "reveal_until_library_selection.grouped_assimilation",
            )?,
        }),
    }
}

// ---------------------------------------------------------------------------
// 5. exile_fixed_library_tops_and_cast (18 wave7 cards; 29 corpus nodes / 10 keysets)
// ---------------------------------------------------------------------------

const EXILE_TOPS_VARIANTS: &[&[&str]] = &[
    &[
        "count",
        "duration",
        "op",
        "player",
        "schema_version",
        "scope",
    ],
    &[
        "decline",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["count", "op", "player", "schema_version", "scope"],
    &[
        "count",
        "duration",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["op", "player", "schema_version", "scope"],
    &[
        "count",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["op", "player", "schema_version", "scope", "supplier"],
    &["op", "player", "scope", "wand_of_wonder_d20_version"],
    &[
        "op",
        "player",
        "schema_version",
        "scope",
        "source",
        "supplier",
    ],
    &["minimum_total", "op", "player", "schema_version", "scope"],
];

const ALLOWED_EXILE_TOPS_SCOPES: &[&str] = &[
    "controller_chosen_impulse",
    "opponent_chosen_impulse",
    "each_library",
    "announced_instant_sorcery_subset",
    "controller_library",
    "controller_resolving_play",
    "each_library_nonland_resolving_casts",
    "opponent_spell_exile_die_limit",
    "announced_opponent_resolving_free_play",
    "each_library_nonland_opponent_election",
    "targeted_exiled_land_source_return",
    "targeted_exile_land_entry",
    "cast_event_library",
    "opponent_prefix_distinct_lands_one_spell",
    "controller_total_mana_value",
    "top_exile_one_per_type",
    "target_opponent_nonland_end_turn_free_cast",
];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ExileTopsCountSpec {
    Fixed(u16),
    X,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFixedLibraryTopsAndCastSpec {
    pub schema_version: Option<u16>,
    pub player: String,
    pub scope: String,
    pub count: Option<ExileTopsCountSpec>,
    pub duration: Option<String>,
    pub supplier: Option<Option<String>>,
    pub decline: Option<Option<Value>>,
    pub source: Option<String>,
    pub minimum_total: Option<u16>,
    pub wand_of_wonder_d20_version: Option<u32>,
}

pub fn parse_exile_fixed_library_tops_and_cast(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<ExileFixedLibraryTopsAndCastSpec> {
    require_program_schema_v6(program_schema_version, OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?;
    require_exact_op(map, OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?;
    let _ = match_key_set(
        map,
        EXILE_TOPS_VARIANTS,
        OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST,
    )?;

    let schema_version = match map.get("schema_version") {
        Some(v) => Some(require_positive_u16(
            v,
            "exile_fixed_library_tops_and_cast.schema_version",
        )?),
        None => None,
    };
    let player = require_one_of(
        required_field(map, "player", OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?,
        &["$controller"],
        "exile_fixed_library_tops_and_cast.player",
    )?
    .to_owned();
    let scope = require_one_of(
        required_field(map, "scope", OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?,
        ALLOWED_EXILE_TOPS_SCOPES,
        "exile_fixed_library_tops_and_cast.scope",
    )?
    .to_owned();
    let count = match map.get("count") {
        Some(Value::String(s)) if s == "$x" => Some(ExileTopsCountSpec::X),
        Some(other) => Some(ExileTopsCountSpec::Fixed(require_positive_u16(
            other,
            "exile_fixed_library_tops_and_cast.count",
        )?)),
        None => None,
    };
    let duration = match map.get("duration") {
        Some(v) => Some(
            require_one_of(
                v,
                &["until_end_of_turn", "until_end_of_next_turn"],
                "exile_fixed_library_tops_and_cast.duration",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let supplier = match map.get("supplier") {
        Some(Value::Null) => Some(None),
        Some(v) => Some(Some(
            require_one_of(
                v,
                &["$target.0", "$context.player"],
                "exile_fixed_library_tops_and_cast.supplier",
            )?
            .to_owned(),
        )),
        None => None,
    };
    let decline = match map.get("decline") {
        Some(Value::Null) => Some(None),
        Some(v) => {
            let obj = require_obj(v, "exile_fixed_library_tops_and_cast.decline")?;
            require_exact_map_keys(
                obj,
                &["amount", "op", "source"],
                "exile_fixed_library_tops_and_cast.decline",
            )?;
            let _ = exact_nonempty_str(
                required_field(obj, "op", "decline")?,
                "exile_fixed_library_tops_and_cast.decline.op",
            )?;
            Some(Some(v.clone()))
        }
        None => None,
    };
    let source = match map.get("source") {
        Some(v) => Some(
            require_one_of(
                v,
                &["$source.zone_object"],
                "exile_fixed_library_tops_and_cast.source",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let minimum_total = match map.get("minimum_total") {
        Some(v) => Some(require_positive_u16(
            v,
            "exile_fixed_library_tops_and_cast.minimum_total",
        )?),
        None => None,
    };
    let wand_of_wonder_d20_version = match map.get("wand_of_wonder_d20_version") {
        Some(v) => Some(require_exact_u32_in_range(
            v,
            1,
            1,
            "exile_fixed_library_tops_and_cast.wand_of_wonder_d20_version",
        )?),
        None => None,
    };

    Ok(ExileFixedLibraryTopsAndCastSpec {
        schema_version,
        player,
        scope,
        count,
        duration,
        supplier,
        decline,
        source,
        minimum_total,
        wand_of_wonder_d20_version,
    })
}

// ---------------------------------------------------------------------------
// 6. choose_owner_library_position (17 wave7 cards; 24 corpus nodes / 1 keyset)
// ---------------------------------------------------------------------------

const CHOOSE_LIB_POS_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const TARGET_OWNER_INFO_KEYS: &[&str] = &["index", "kind", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetOwnerInformationRef {
    pub schema_version: u16,
    pub kind: String,
    pub index: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOwnerLibraryPositionSpec {
    pub schema_version: u16,
    pub card: String,
    pub player: TargetOwnerInformationRef,
}

pub fn parse_choose_owner_library_position(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<ChooseOwnerLibraryPositionSpec> {
    require_program_schema_v6(program_schema_version, OP_CHOOSE_OWNER_LIBRARY_POSITION)?;
    require_exact_op(map, OP_CHOOSE_OWNER_LIBRARY_POSITION)?;
    require_exact_map_keys(map, CHOOSE_LIB_POS_KEYS, OP_CHOOSE_OWNER_LIBRARY_POSITION)?;

    let schema_version = require_exact_u32_in_range(
        required_field(map, "schema_version", OP_CHOOSE_OWNER_LIBRARY_POSITION)?,
        1,
        1,
        "choose_owner_library_position.schema_version",
    )? as u16;
    let card = require_one_of(
        required_field(map, "card", OP_CHOOSE_OWNER_LIBRARY_POSITION)?,
        &["$target.0"],
        "choose_owner_library_position.card",
    )?
    .to_owned();
    let p_obj = require_obj(
        required_field(map, "player", OP_CHOOSE_OWNER_LIBRARY_POSITION)?,
        "choose_owner_library_position.player",
    )?;
    require_exact_map_keys(
        p_obj,
        TARGET_OWNER_INFO_KEYS,
        "choose_owner_library_position.player",
    )?;
    let p_sv = require_exact_u32_in_range(
        required_field(
            p_obj,
            "schema_version",
            "choose_owner_library_position.player",
        )?,
        1,
        1,
        "choose_owner_library_position.player.schema_version",
    )? as u16;
    let kind = require_one_of(
        required_field(p_obj, "kind", "choose_owner_library_position.player")?,
        &["target_owner_information"],
        "choose_owner_library_position.player.kind",
    )?
    .to_owned();
    let index = exact_u16(
        required_field(p_obj, "index", "choose_owner_library_position.player")?,
        "choose_owner_library_position.player.index",
    )?;

    Ok(ChooseOwnerLibraryPositionSpec {
        schema_version,
        card,
        player: TargetOwnerInformationRef {
            schema_version: p_sv,
            kind,
            index,
        },
    })
}

// ---------------------------------------------------------------------------
// 7. discover (18 wave7 cards; 24 corpus nodes / 1 keyset)
// ---------------------------------------------------------------------------

const DISCOVER_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DiscoverAmountSpec {
    Fixed(u16),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverSpec {
    pub schema_version: u16,
    pub player: String,
    pub amount: DiscoverAmountSpec,
}

pub fn parse_discover(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<DiscoverSpec> {
    require_program_schema_v6(program_schema_version, OP_DISCOVER)?;
    require_exact_op(map, OP_DISCOVER)?;
    require_exact_map_keys(map, DISCOVER_KEYS, OP_DISCOVER)?;

    let schema_version = require_exact_u32_in_range(
        required_field(map, "schema_version", OP_DISCOVER)?,
        1,
        2,
        "discover.schema_version",
    )? as u16;
    let player = require_one_of(
        required_field(map, "player", OP_DISCOVER)?,
        &["$controller"],
        "discover.player",
    )?
    .to_owned();
    let amount = match required_field(map, "amount", OP_DISCOVER)? {
        Value::Object(_) => DiscoverAmountSpec::Dynamic(parse_dynamic_amount(
            required_field(map, "amount", OP_DISCOVER)?,
            "discover.amount",
        )?),
        other => DiscoverAmountSpec::Fixed(require_positive_u16(other, "discover.amount")?),
    };

    Ok(DiscoverSpec {
        schema_version,
        player,
        amount,
    })
}

// ---------------------------------------------------------------------------
// 8. exile_top_library_card (15 wave7 cards; 20 corpus nodes / 6 keysets)
// ---------------------------------------------------------------------------

const EXILE_TOP_BASE_KEYS: &[&str] = &["op", "player"];
const EXILE_TOP_LINKED_PLAY_KEYS: &[&str] = &["linked_exile_play", "op", "player"];
const EXILE_TOP_PLAY_UNTIL_KEYS: &[&str] = &["op", "play_until_next_exile_by_actor", "player"];
const EXILE_TOP_LINKED_COLOR_KEYS: &[&str] = &["linked_color_cast_exile", "op", "player"];
const EXILE_TOP_SHARED_TURN_KEYS: &[&str] =
    &["binding_id", "op", "schema_version", "shared_turn_exile"];
const EXILE_TOP_LANDFALL_KEYS: &[&str] = &["linked_landfall_play", "op", "player"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExilePlayRef {
    pub schema_version: u16,
    pub binding_id: String,
    pub mode: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedColorCastExileRef {
    pub schema_version: u16,
    pub binding_id: String,
    pub color: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ExileTopLibraryCardSpec {
    Plain {
        player: String,
    },
    LinkedExilePlay {
        player: String,
        linked_exile_play: LinkedExilePlayRef,
    },
    PlayUntilNextExile {
        player: String,
        play_until_next_exile_by_actor: u32,
    },
    LinkedColorCastExile {
        player: String,
        linked_color_cast_exile: LinkedColorCastExileRef,
    },
    SharedTurnExile {
        schema_version: u16,
        binding_id: String,
        shared_turn_exile: String,
    },
    LinkedLandfallPlay {
        player: String,
        linked_landfall_play: u32,
    },
}

fn parse_exile_top_player(map: &Map<String, Value>) -> LoweringResult<String> {
    Ok(require_one_of(
        required_field(map, "player", OP_EXILE_TOP_LIBRARY_CARD)?,
        &[
            "$context.target",
            "$controller",
            "$target.0",
            "$context.player",
        ],
        "exile_top_library_card.player",
    )?
    .to_owned())
}

pub fn parse_exile_top_library_card(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<ExileTopLibraryCardSpec> {
    require_program_schema_v6(program_schema_version, OP_EXILE_TOP_LIBRARY_CARD)?;
    require_exact_op(map, OP_EXILE_TOP_LIBRARY_CARD)?;
    let variant = match_key_set(
        map,
        &[
            EXILE_TOP_BASE_KEYS,
            EXILE_TOP_LINKED_PLAY_KEYS,
            EXILE_TOP_PLAY_UNTIL_KEYS,
            EXILE_TOP_LINKED_COLOR_KEYS,
            EXILE_TOP_SHARED_TURN_KEYS,
            EXILE_TOP_LANDFALL_KEYS,
        ],
        OP_EXILE_TOP_LIBRARY_CARD,
    )?;

    match variant {
        0 => Ok(ExileTopLibraryCardSpec::Plain {
            player: parse_exile_top_player(map)?,
        }),
        1 => {
            let obj = require_obj(
                required_field(map, "linked_exile_play", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.linked_exile_play",
            )?;
            require_exact_map_keys(
                obj,
                &["binding_id", "mode", "schema_version"],
                "exile_top_library_card.linked_exile_play",
            )?;
            Ok(ExileTopLibraryCardSpec::LinkedExilePlay {
                player: parse_exile_top_player(map)?,
                linked_exile_play: LinkedExilePlayRef {
                    schema_version: require_exact_u32_in_range(
                        required_field(obj, "schema_version", "linked_exile_play")?,
                        1,
                        1,
                        "linked_exile_play.schema_version",
                    )? as u16,
                    binding_id: exact_nonempty_str(
                        required_field(obj, "binding_id", "linked_exile_play")?,
                        "linked_exile_play.binding_id",
                    )?
                    .to_owned(),
                    mode: exact_nonempty_str(
                        required_field(obj, "mode", "linked_exile_play")?,
                        "linked_exile_play.mode",
                    )?
                    .to_owned(),
                },
            })
        }
        2 => Ok(ExileTopLibraryCardSpec::PlayUntilNextExile {
            player: parse_exile_top_player(map)?,
            play_until_next_exile_by_actor: require_exact_u32_in_range(
                required_field(
                    map,
                    "play_until_next_exile_by_actor",
                    OP_EXILE_TOP_LIBRARY_CARD,
                )?,
                1,
                2,
                "exile_top_library_card.play_until_next_exile_by_actor",
            )?,
        }),
        3 => {
            let obj = require_obj(
                required_field(map, "linked_color_cast_exile", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.linked_color_cast_exile",
            )?;
            require_exact_map_keys(
                obj,
                &["binding_id", "color", "schema_version"],
                "exile_top_library_card.linked_color_cast_exile",
            )?;
            Ok(ExileTopLibraryCardSpec::LinkedColorCastExile {
                player: parse_exile_top_player(map)?,
                linked_color_cast_exile: LinkedColorCastExileRef {
                    schema_version: require_exact_u32_in_range(
                        required_field(obj, "schema_version", "linked_color_cast_exile")?,
                        1,
                        1,
                        "linked_color_cast_exile.schema_version",
                    )? as u16,
                    binding_id: exact_nonempty_str(
                        required_field(obj, "binding_id", "linked_color_cast_exile")?,
                        "linked_color_cast_exile.binding_id",
                    )?
                    .to_owned(),
                    color: require_one_of(
                        required_field(obj, "color", "linked_color_cast_exile")?,
                        &["W", "U", "B", "R", "G"],
                        "linked_color_cast_exile.color",
                    )?
                    .to_owned(),
                },
            })
        }
        4 => Ok(ExileTopLibraryCardSpec::SharedTurnExile {
            schema_version: require_exact_u32_in_range(
                required_field(map, "schema_version", OP_EXILE_TOP_LIBRARY_CARD)?,
                1,
                1,
                "exile_top_library_card.schema_version",
            )? as u16,
            binding_id: exact_nonempty_str(
                required_field(map, "binding_id", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.binding_id",
            )?
            .to_owned(),
            shared_turn_exile: require_one_of(
                required_field(map, "shared_turn_exile", OP_EXILE_TOP_LIBRARY_CARD)?,
                &["each", "refill"],
                "exile_top_library_card.shared_turn_exile",
            )?
            .to_owned(),
        }),
        _ => Ok(ExileTopLibraryCardSpec::LinkedLandfallPlay {
            player: parse_exile_top_player(map)?,
            linked_landfall_play: require_exact_u32_in_range(
                required_field(map, "linked_landfall_play", OP_EXILE_TOP_LIBRARY_CARD)?,
                1,
                1,
                "exile_top_library_card.linked_landfall_play",
            )?,
        }),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests, zero-compile verified by construction)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn variable_library_selection_parses_all_variants_and_gates_v6() {
        let base = json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "minimum": 0,
            "maximum": "all_looked",
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(parse_variable_library_selection(base.as_object().unwrap(), 5).is_err());
        let parsed = parse_variable_library_selection(base.as_object().unwrap(), 6).unwrap();
        assert_eq!(parsed.maximum, SelectionMaxSpec::AllLooked);
        assert_eq!(parsed.selection_policy, SelectionPolicy::UpToAny);
    }

    #[test]
    fn discard_hands_then_draw_validates_standard_and_prompt_shapes() {
        let std_node = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 1,
            "actor": "$controller",
            "players": "all",
            "reduction": "greatest",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(std_node.as_object().unwrap(), 6).unwrap();
        assert!(matches!(spec, DiscardHandsThenDrawSpec::Standard { .. }));

        let prompt_node = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 2,
            "actor": "$controller",
            "players": ["$controller"],
            "count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "prompt": "Choose cards to discard."
        });
        let spec = parse_discard_hands_then_draw(prompt_node.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::PromptedCount { .. }
        ));
    }

    #[test]
    fn fixed_library_selection_validates_selection_and_top_reveal_variants() {
        let sel = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 4,
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [[]],
            "public_reveal": false,
            "selected_reveal": true,
            "selection_policy": "up_to_matching",
            "remainder_destination": "graveyard",
            "remainder_order": "random"
        });
        let parsed = parse_fixed_library_selection(sel.as_object().unwrap(), 6).unwrap();
        assert!(matches!(parsed, FixedLibrarySelectionSpec::Selection(_)));

        let top = json!({
            "op": "fixed_library_selection",
            "schema_version": 31,
            "player": "$controller",
            "life_result": "drain_each_opponent"
        });
        let parsed = parse_fixed_library_selection(top.as_object().unwrap(), 6).unwrap();
        assert!(matches!(parsed, FixedLibrarySelectionSpec::TopReveal(_)));
    }

    #[test]
    fn reveal_until_and_exile_fixed_tops_enforce_exact_keys() {
        let rev = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let parsed = parse_reveal_until_library_selection(rev.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            parsed,
            RevealUntilLibrarySelectionSpec::Standard { .. }
        ));

        let tops = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 2,
            "player": "$controller",
            "scope": "controller_chosen_impulse",
            "count": 2,
            "duration": "until_end_of_next_turn"
        });
        let parsed = parse_exile_fixed_library_tops_and_cast(tops.as_object().unwrap(), 6).unwrap();
        assert_eq!(parsed.scope, "controller_chosen_impulse");

        let mut bad = tops;
        bad.as_object_mut()
            .unwrap()
            .insert("extra".to_owned(), json!(true));
        assert!(parse_exile_fixed_library_tops_and_cast(bad.as_object().unwrap(), 6).is_err());
    }

    #[test]
    fn choose_position_discover_and_exile_top_reject_unknown_fields_and_bad_v6() {
        let pos = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        assert!(parse_choose_owner_library_position(pos.as_object().unwrap(), 5).is_err());
        assert!(parse_choose_owner_library_position(pos.as_object().unwrap(), 6).is_ok());

        let disc = json!({
            "op": "discover",
            "schema_version": 1,
            "player": "$controller",
            "amount": 4
        });
        assert!(parse_discover(disc.as_object().unwrap(), 6).is_ok());

        let mut bad_disc = disc;
        bad_disc
            .as_object_mut()
            .unwrap()
            .insert("unknown".to_owned(), json!(1));
        assert!(parse_discover(bad_disc.as_object().unwrap(), 6).is_err());

        let exile_top = json!({
            "op": "exile_top_library_card",
            "player": "$context.target",
            "linked_exile_play": {
                "schema_version": 1,
                "binding_id": "ability-exile:cd3bdabc61de178c12ef4f06",
                "mode": "combat_damage_player_top"
            }
        });
        let parsed = parse_exile_top_library_card(exile_top.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            parsed,
            ExileTopLibraryCardSpec::LinkedExilePlay { .. }
        ));
    }

    #[test]
    fn discard_hands_then_draw_accepts_defending_player_and_context_target() {
        let robber_fly = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 3,
            "actor": "$controller",
            "players": ["$context.defending_player"],
            "reduction": "own",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(robber_fly.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::Standard {
                players: WheelPlayers::Explicit(ref refs),
                reduction: WheelReduction::Own,
                offset: 0,
                ..
            } if refs == &["$context.defending_player"]
        ));

        let shocker = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 3,
            "actor": "$controller",
            "players": ["$context.target"],
            "reduction": "own",
            "offset": 0
        });
        let spec = parse_discard_hands_then_draw(shocker.as_object().unwrap(), 6).unwrap();
        assert!(matches!(
            spec,
            DiscardHandsThenDrawSpec::Standard {
                players: WheelPlayers::Explicit(ref refs),
                ..
            } if refs == &["$context.target"]
        ));
    }

    #[test]
    fn exile_fixed_library_tops_accepts_target_opponent_nonland_end_turn_free_cast() {
        let bolas = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 1,
            "player": "$controller",
            "scope": "target_opponent_nonland_end_turn_free_cast",
            "supplier": "$target.0"
        });
        let parsed = parse_exile_fixed_library_tops_and_cast(bolas.as_object().unwrap(), 6).unwrap();
        assert_eq!(parsed.scope, "target_opponent_nonland_end_turn_free_cast");
        assert_eq!(parsed.supplier, Some(Some("$target.0".to_owned())));
        assert!(parse_exile_fixed_library_tops_and_cast(bolas.as_object().unwrap(), 5).is_err());
    }

    #[test]
    fn exile_top_library_card_parses_all_corpus_variants_and_rejects_bad_values() {
        let play_until = json!({
            "op": "exile_top_library_card",
            "player": "$controller",
            "play_until_next_exile_by_actor": 2
        });
        assert!(matches!(
            parse_exile_top_library_card(play_until.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::PlayUntilNextExile {
                play_until_next_exile_by_actor: 2,
                ..
            }
        ));

        let color_cast = json!({
            "op": "exile_top_library_card",
            "player": "$target.0",
            "linked_color_cast_exile": {
                "schema_version": 1,
                "binding_id": "ability-exile:87c4084140d399698d4f5d7d",
                "color": "U"
            }
        });
        assert!(matches!(
            parse_exile_top_library_card(color_cast.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::LinkedColorCastExile { .. }
        ));

        let mut bad_color = color_cast;
        bad_color["linked_color_cast_exile"]["color"] = json!("C");
        assert!(parse_exile_top_library_card(bad_color.as_object().unwrap(), 6).is_err());

        let shared_each = json!({
            "op": "exile_top_library_card",
            "schema_version": 1,
            "binding_id": "ability-exile:c29dfd0172d807eeb5fb554c",
            "shared_turn_exile": "each"
        });
        assert!(matches!(
            parse_exile_top_library_card(shared_each.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::SharedTurnExile { ref shared_turn_exile, .. }
                if shared_turn_exile == "each"
        ));

        let landfall = json!({
            "op": "exile_top_library_card",
            "player": "$controller",
            "linked_landfall_play": 1
        });
        assert!(matches!(
            parse_exile_top_library_card(landfall.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::LinkedLandfallPlay {
                linked_landfall_play: 1,
                ..
            }
        ));

        let bad_shared = json!({
            "op": "exile_top_library_card",
            "schema_version": 1,
            "binding_id": "ability-exile:c29dfd0172d807eeb5fb554c",
            "shared_turn_exile": "invalid"
        });
        assert!(parse_exile_top_library_card(bad_shared.as_object().unwrap(), 6).is_err());
    }
}
