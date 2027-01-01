//! Split verbatim from `w8_lib_impulsive.rs`: library selection and owner-library position specs/validators
//! plus shared V6 strict validation helpers and `DynamicAmountSpec`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u16,
    exact_u32,
};

// ---------------------------------------------------------------------------
// Opcode constants & minimum program schema version
// ---------------------------------------------------------------------------

pub(crate) const MIN_PROGRAM_SCHEMA_VERSION: u16 = 6;

pub(crate) const OP_VARIABLE_LIBRARY_SELECTION: &str = "variable_library_selection";
pub(crate) const OP_FIXED_LIBRARY_SELECTION: &str = "fixed_library_selection";
pub(crate) const OP_REVEAL_UNTIL_LIBRARY_SELECTION: &str = "reveal_until_library_selection";
pub(crate) const OP_CHOOSE_OWNER_LIBRARY_POSITION: &str = "choose_owner_library_position";

// ---------------------------------------------------------------------------
// Strict validation helpers
// ---------------------------------------------------------------------------

pub(crate) fn require_program_schema_v6(program_schema_version: u16, op: &str) -> LoweringResult<()> {
    if program_schema_version < MIN_PROGRAM_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires program schema version >= {MIN_PROGRAM_SCHEMA_VERSION}, got {program_schema_version}"
        )));
    }
    Ok(())
}

pub(crate) fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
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

pub(crate) fn has_exact_key_set(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

pub(crate) fn require_exact_map_keys(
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

pub(crate) fn match_key_set(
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

pub(crate) fn required_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

pub(crate) fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))
}

pub(crate) fn require_positive_u16(value: &Value, label: &str) -> LoweringResult<u16> {
    let n = exact_u16(value, label)?;
    if n == 0 {
        return Err(LoweringError::native(format!("{label} must be >= 1")));
    }
    Ok(n)
}

pub(crate) fn require_exact_u32_in_range(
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

pub(crate) fn require_one_of<'a>(value: &'a Value, allowed: &[&str], label: &str) -> LoweringResult<&'a str> {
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
pub(crate) struct DynamicAmountSpec {
    pub(crate) kind: String,
    pub(crate) schema_version: u16,
    pub(crate) payload: Value,
}

pub(crate) fn parse_dynamic_amount(value: &Value, label: &str) -> LoweringResult<DynamicAmountSpec> {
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

pub(crate) enum SelectionMaxSpec {
    Fixed(u16),
    AllLooked,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum SelectionPolicy {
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
pub(crate) enum RemainderOrder {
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
pub(crate) enum SelectedDestination {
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
pub(crate) enum RemainderDestination {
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
pub(crate) struct VariableLibrarySelectionSpec {
    pub(crate) schema_version: u16,
    pub(crate) player: String,
    pub(crate) look_count: DynamicAmountSpec,
    pub(crate) minimum: u16,
    pub(crate) maximum: SelectionMaxSpec,
    pub(crate) predicate_groups: Vec<Vec<Value>>,
    pub(crate) public_reveal: bool,
    pub(crate) selected_reveal: bool,
    pub(crate) selection_policy: SelectionPolicy,
    pub(crate) remainder_destination: RemainderDestination,
    pub(crate) remainder_order: RemainderOrder,
    pub(crate) selected_destination: Option<SelectedDestination>,
    pub(crate) entry_tapped: Option<bool>,
    pub(crate) mana_value_limit: Option<Value>,
    pub(crate) stage: Option<String>,
    pub(crate) kicked: Option<String>,
}

pub(crate) fn parse_variable_library_selection(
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
pub(crate) struct FixedSelectionCore {
    pub(crate) schema_version: Option<u16>,
    pub(crate) player: String,
    pub(crate) look_count: u16,
    pub(crate) minimum: u16,
    pub(crate) maximum: u16,
    pub(crate) predicate_groups: Vec<Vec<Value>>,
    pub(crate) public_reveal: bool,
    pub(crate) selected_reveal: bool,
    pub(crate) selection_policy: SelectionPolicy,
    pub(crate) remainder_destination: RemainderDestination,
    pub(crate) remainder_order: RemainderOrder,
    pub(crate) selected_destination: Option<SelectedDestination>,
    pub(crate) nonland_source: Option<bool>,
    pub(crate) entry_tapped: Option<bool>,
    pub(crate) mana_value_limit: Option<Value>,
    pub(crate) entry_followup: Option<Value>,
    pub(crate) total_mana_value_max: Option<u16>,
    pub(crate) attacking_entry: Option<bool>,
    pub(crate) indestructible_eot: Option<bool>,
    pub(crate) entry_trigger: Option<Value>,
    pub(crate) otherwise_token: Option<Value>,
    pub(crate) committed_graveyard_treasure: Option<u32>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedTopRevealSpec {
    pub(crate) schema_version: u16,
    pub(crate) player: String,
    pub(crate) look_count: Option<u16>,
    pub(crate) life_loss: Option<String>,
    pub(crate) life_gain: Option<String>,
    pub(crate) life_result: Option<String>,
    pub(crate) saddled_opponent_life_branch: Option<u32>,
    pub(crate) repeat_revealed_top_hand_life: Option<Value>,
    pub(crate) entry_counter: Option<String>,
    pub(crate) hand_subtype: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum FixedLibrarySelectionSpec {
    Selection(FixedSelectionCore),
    TopReveal(FixedTopRevealSpec),
}

pub(crate) fn parse_fixed_library_selection(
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
pub(crate) enum StopCountSpec {
    Fixed(u16),
    X,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum RevealUntilSelection {
    Matching,
    AllRevealed,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum RevealUntilLibrarySelectionSpec {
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

pub(crate) fn parse_reveal_until_library_selection(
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
// 6. choose_owner_library_position (17 wave7 cards; 24 corpus nodes / 1 keyset)
// ---------------------------------------------------------------------------

const CHOOSE_LIB_POS_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const TARGET_OWNER_INFO_KEYS: &[&str] = &["index", "kind", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetOwnerInformationRef {
    pub(crate) schema_version: u16,
    pub(crate) kind: String,
    pub(crate) index: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChooseOwnerLibraryPositionSpec {
    pub(crate) schema_version: u16,
    pub(crate) card: String,
    pub(crate) player: TargetOwnerInformationRef,
}

pub(crate) fn parse_choose_owner_library_position(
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


#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::lowering::cast_permissions::impulse::{
        ExileTopLibraryCardSpec, parse_discover, parse_exile_fixed_library_tops_and_cast,
        parse_exile_top_library_card,
    };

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

        // Reject controller-kind player ref (must be owner, never controller).
        let bad_kind = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_controller_information",
                "index": 0
            }
        });
        assert!(parse_choose_owner_library_position(bad_kind.as_object().unwrap(), 6).is_err());

        // Reject non-`$target.0` card binding.
        let bad_card = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$controller",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        assert!(parse_choose_owner_library_position(bad_card.as_object().unwrap(), 6).is_err());

        // Reject extra field on `player` object.
        let mut bad_extra = pos;
        bad_extra["player"]
            .as_object_mut()
            .unwrap()
            .insert("extra".to_owned(), json!(true));
        assert!(parse_choose_owner_library_position(bad_extra.as_object().unwrap(), 6).is_err());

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
}


/// The reveal, division and choice all resolve in one instruction.
pub(crate) fn lower_public_library_piles(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    map: &serde_json::Map<String, serde_json::Value>,
    targets: &[_np_rules_native::game::artifacts::action_targets::TargetRequirement],
    _derivatives: &mut Vec<_np_rules_native::game::artifacts::TokenDefinition>,
) -> crate::lowering::context::LoweringResult<_np_rules_native::game::artifacts::Operation> {
    use crate::lowering::context::{err, require_exact_fields_labeled, str_field};
    use _np_rules_native::game::artifacts::Operation;
    require_exact_fields_labeled(map, &["op", "player", "schema_version", "look_count", "opponent_role"], "public_library_piles")?;
    let opponent_divides = match str_field(map, "opponent_role") {
        Some("divider") => true,
        Some("chooser") => false,
        _ => return Err(err("public library piles require an opponent to divide or choose")),
    };
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || str_field(map, "player") != Some("$controller")
        || map["schema_version"].as_u64() != Some(1) || map["look_count"].as_u64() != Some(5)
        || !ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1
            && matches!((ability.event.as_str(), ability.active_zone.as_str()),
                ("resolve", "stack") | ("permanent.enter.self", "battlefield")))
    {
        return Err(err("public library piles require an exact top-five spell or self-entry body"));
    }
    Ok(Operation::PublicLibraryPiles { opponent_divides })
}
