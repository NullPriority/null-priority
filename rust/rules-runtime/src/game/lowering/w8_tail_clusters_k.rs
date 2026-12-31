//! W8_HOOKLIST:
//! Additive Wave 8O zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #841..#900 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 selected cards matched; 17/17 blocked_native
//! cards in window joined; see `w8_reports/w8o_14_tail_k.json`).
//!
//! Covered clusters (8 uncovered native findings across 8 unique cards):
//! 1. Rank #843: `self_zone_move` with `self_entry_counter`
//!    (`SelfZoneMoveEntryCounterSpec`).
//! 2. Rank #854: `continuous.attached.fixed-characteristics.v1` with
//!    `type_operations` (`card_types` / `subtypes` `set_types`)
//!    (`AttachedFixedCharacteristicsSpec`).
//! 3. Rank #860: `continuous.characteristics.fixed-public-state.v1` with
//!    `fact = "any_library_count_at_most"` and numeric `fact_parameter`
//!    (`AnyLibraryCountAtMostSpec`).
//! 4. Rank #867: `damage` targeting `$context.player` with `scalar_effect_amount`
//!    (`origin = "upkeep_participant_hand_difference"`, `hand_difference`)
//!    (`UpkeepHandDifferenceDamageSpec`).
//! 5. Rank #875: `tap` targeting `source_attachment` (`enchanted_object`)
//!    (`TapSourceAttachmentSpec`).
//! 6. Rank #876: `choose_option` with `reselect_attack_batch` on
//!    `permanent.enter.self` (`ReselectAttackBatchSpec`).
//! 7. Rank #886: `choose_option` with `graveyard_creature_entry_copy` on
//!    `permanent.enter` with `trigger_limit` (`once_per_turn`)
//!    (`GraveyardCreatureEntryCopySpec`).
//! 8. Rank #895: `damage_target_player_or_planeswalker_discard_sacrifice`
//!    (`DamageMixedTargetDiscardSacrificeSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_k;` alongside sibling `w8_*` modules.
//! 2. Rank #843 (`self_zone_move` + `self_entry_counter`): in
//!    `w8_other_zone_act.rs` / other-zone activation lowering when
//!    `ctx.schema_version >= 6` and `self_entry_counter` is present, validate via
//!    `super::w8_tail_clusters_k::parse_self_zone_move_entry_counter_spec(ctx.schema_version, node)`.
//! 3. Rank #854 (`attached_type_operations`): in attached continuous modifier
//!    lowering when `ctx.schema_version >= 6` and `type_operations` contains
//!    `subtypes`/`card_types` with `set_types`, validate via
//!    `super::w8_tail_clusters_k::parse_attached_fixed_characteristics_spec(ctx.schema_version, node)`.
//! 4. Rank #860 (`any_library_count_at_most`): in public-state continuous
//!    lowering when `ctx.schema_version >= 6` and `source_condition.fact == "any_library_count_at_most"`,
//!    validate via `super::w8_tail_clusters_k::parse_any_library_count_at_most_spec(ctx.schema_version, node)`.
//! 5. Rank #867 (`upkeep_participant_hand_difference_damage`): in `instructions.rs`
//!    damage lowering when `ctx.schema_version >= 6` and `target == "$context.player"`,
//!    validate via `super::w8_tail_clusters_k::parse_upkeep_hand_difference_damage_spec(ctx.schema_version, node)`.
//! 6. Rank #875 (`tap_source_attachment`): in `instructions.rs` tap lowering when
//!    `ctx.schema_version >= 6` and `card` is a `source_attachment` object, validate
//!    via `super::w8_tail_clusters_k::parse_tap_source_attachment_spec(ctx.schema_version, node)`.
//! 7. Rank #876 (`reselect_attack_batch`): in `choose_option` lowering when
//!    `ctx.schema_version >= 6` and key `reselect_attack_batch` is present, validate
//!    via `super::w8_tail_clusters_k::parse_reselect_attack_batch_spec(ctx.schema_version, node)`.
//! 8. Rank #886 (`graveyard_creature_entry_copy`): in `choose_option` lowering
//!    when `ctx.schema_version >= 6` and key `graveyard_creature_entry_copy` is
//!    present, validate via
//!    `super::w8_tail_clusters_k::parse_graveyard_creature_entry_copy_spec(ctx.schema_version, node)`.
//! 9. Rank #895 (`damage_target_player_or_planeswalker_discard_sacrifice`): in
//!    `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`, validate
//!    via `super::w8_tail_clusters_k::parse_damage_mixed_target_discard_sacrifice_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_K_SCHEMA_VERSION: u16 = 6;

const SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &[
    "destination",
    "op",
    "origin",
    "self_entry_counter",
    "source_form",
    "tapped",
];
const SELF_ENTRY_COUNTER_EXACT_KEYS: &[&str] = &["amount", "counter_name", "version"];

const ATTACHED_FIXED_HANDLER_EXACT_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "modifier",
    "schema_version",
];
const ATTACHED_CONDITION_EXACT_KEYS: &[&str] = &["relation", "types_all"];
const ATTACHED_MODIFIER_EXACT_KEYS: &[&str] = &[
    "add_abilities",
    "add_ability_fragments",
    "add_rules_text",
    "base_power",
    "base_toughness",
    "color_operations",
    "power",
    "quantity",
    "quantity_power",
    "quantity_toughness",
    "remove_abilities",
    "remove_all_abilities",
    "toughness",
    "type_operations",
];
const TYPE_OPERATION_EXACT_KEYS: &[&str] = &["field", "op", "values"];

const ANY_LIBRARY_HANDLER_EXACT_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "schema_version",
    "source_condition",
    "target",
];
const SIMPLE_PT_MODIFIER_EXACT_KEYS: &[&str] = &["add_abilities", "power", "toughness"];
const PUBLIC_STATE_CONDITION_EXACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];
const CONTINUOUS_TARGET_EXACT_KEYS: &[&str] = &[
    "exclude_source",
    "kind",
    "predicate",
    "target_controller",
    "types_all",
];

const UPKEEP_HAND_DIFF_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const SCALAR_EFFECT_AMOUNT_EXACT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "hand_difference",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const HAND_DIFFERENCE_EXACT_KEYS: &[&str] = &["constant", "direction", "schema_version"];

const TAP_SOURCE_ATTACHMENT_EXACT_KEYS: &[&str] = &["card", "op"];
const SOURCE_ATTACHMENT_REF_EXACT_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "schema_version",
];

const RESELECT_ATTACK_BATCH_EXACT_KEYS: &[&str] = &["op", "player", "reselect_attack_batch"];

const GY_CREATURE_ENTRY_COPY_EXACT_KEYS: &[&str] = &[
    "graveyard_creature_entry_copy",
    "op",
    "player",
];

const DAMAGE_MIXED_DISCARD_SAC_EXACT_KEYS: &[&str] = &[
    "op",
    "player",
    "schema_version",
    "source",
    "target",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_K_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_K_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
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
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))?;
    i32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32")))
}

fn exact_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        _ => Err(LoweringError::native(format!("{label}.{key} must be null"))),
    }
}

fn exact_opt_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<i32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Number(n)) => {
            let v = n
                .as_i64()
                .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))?;
            i32::try_from(v)
                .map(Some)
                .map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32")))
        }
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be an integer or null"
        ))),
    }
}

fn exact_opt_nonempty_str(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) => {
            if s.trim().is_empty() {
                return Err(LoweringError::native(format!(
                    "{label}.{key} must not be empty when present"
                )));
            }
            Ok(Some(s.clone()))
        }
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be a string or null"
        ))),
    }
}

fn exact_string_vec(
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
            "{label}.{key} must be empty in this spec, got {} items",
            arr.len()
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. Rank #843 — self_zone_move with self_entry_counter
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfEntryCounterSpec {
    pub amount: u32,
    pub counter_name: String,
    pub version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveEntryCounterSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub self_entry_counter: SelfEntryCounterSpec,
    pub source_form: String,
    pub tapped: bool,
}

pub fn parse_self_zone_move_entry_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SelfZoneMoveEntryCounterSpec> {
    const LABEL: &str = "self_zone_move.entry_counter";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, SELF_ZONE_MOVE_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"self_zone_move\", got {op:?}"
        )));
    }
    let origin = exact_nonempty_str(map, "origin", LABEL)?;
    if origin != "graveyard" {
        return Err(LoweringError::native(format!(
            "{LABEL}.origin must be \"graveyard\", got {origin:?}"
        )));
    }
    let destination = exact_nonempty_str(map, "destination", LABEL)?;
    if destination != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL}.destination must be \"battlefield\", got {destination:?}"
        )));
    }
    let source_form = exact_nonempty_str(map, "source_form", LABEL)?;
    if source_form != "card" {
        return Err(LoweringError::native(format!(
            "{LABEL}.source_form must be \"card\", got {source_form:?}"
        )));
    }
    let tapped = exact_bool(map, "tapped", LABEL)?;
    let entry_map = expect_exact_object(
        map.get("self_entry_counter")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.self_entry_counter missing")))?,
        SELF_ENTRY_COUNTER_EXACT_KEYS,
        "self_zone_move.self_entry_counter",
    )?;
    let amount = exact_u32(entry_map, "amount", "self_zone_move.self_entry_counter")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "self_zone_move.self_entry_counter.amount must be >= 1",
        ));
    }
    let counter_name = exact_nonempty_str(
        entry_map,
        "counter_name",
        "self_zone_move.self_entry_counter",
    )?;
    let version = exact_u16(entry_map, "version", "self_zone_move.self_entry_counter")?;
    if version != 1 {
        return Err(LoweringError::native(format!(
            "self_zone_move.self_entry_counter.version must be 1, got {version}"
        )));
    }
    Ok(SelfZoneMoveEntryCounterSpec {
        destination,
        op,
        origin,
        self_entry_counter: SelfEntryCounterSpec {
            amount,
            counter_name,
            version,
        },
        source_form,
        tapped,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #854 — attached fixed characteristics with type_operations
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedTypeOperationSpec {
    pub field: String,
    pub op: String,
    pub values: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedObjectConditionSpec {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedFixedModifierSpec {
    pub add_abilities: Vec<String>,
    pub base_power: Option<i32>,
    pub base_toughness: Option<i32>,
    pub power: i32,
    pub quantity_power: i32,
    pub quantity_toughness: i32,
    pub remove_abilities: Vec<String>,
    pub remove_all_abilities: bool,
    pub toughness: i32,
    pub type_operations: Vec<AttachedTypeOperationSpec>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedFixedCharacteristicsSpec {
    pub condition: AttachedObjectConditionSpec,
    pub event: String,
    pub handler_id: String,
    pub modifier: AttachedFixedModifierSpec,
    pub schema_version: u16,
}

pub fn parse_attached_fixed_characteristics_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AttachedFixedCharacteristicsSpec> {
    const LABEL: &str = "attached_fixed_characteristics";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ATTACHED_FIXED_HANDLER_EXACT_KEYS, LABEL)?;
    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"characteristics.evaluate\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "continuous.attached.fixed-characteristics.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"continuous.attached.fixed-characteristics.v1\", got {handler_id:?}"
        )));
    }
    let inner_version = exact_u16(map, "schema_version", LABEL)?;
    if inner_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {inner_version}"
        )));
    }

    let cond_map = expect_exact_object(
        map.get("condition")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.condition missing")))?,
        ATTACHED_CONDITION_EXACT_KEYS,
        "attached_fixed_characteristics.condition",
    )?;
    let relation = exact_nonempty_str(cond_map, "relation", "attached_fixed_characteristics.condition")?;
    if relation != "source_attached_object" {
        return Err(LoweringError::native(format!(
            "{LABEL}.condition.relation must be \"source_attached_object\", got {relation:?}"
        )));
    }
    let types_all = exact_string_vec(cond_map, "types_all", "attached_fixed_characteristics.condition")?;

    let mod_map = expect_exact_object(
        map.get("modifier")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.modifier missing")))?,
        ATTACHED_MODIFIER_EXACT_KEYS,
        "attached_fixed_characteristics.modifier",
    )?;
    exact_empty_array(mod_map, "add_ability_fragments", "attached_fixed_characteristics.modifier")?;
    exact_empty_array(mod_map, "add_rules_text", "attached_fixed_characteristics.modifier")?;
    exact_empty_array(mod_map, "color_operations", "attached_fixed_characteristics.modifier")?;
    exact_null(mod_map, "quantity", "attached_fixed_characteristics.modifier")?;

    let type_ops_raw = mod_map
        .get("type_operations")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native(format!("{LABEL}.modifier.type_operations must be an array"))
        })?;
    if type_ops_raw.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}.modifier.type_operations must be non-empty"
        )));
    }
    let mut type_operations = Vec::with_capacity(type_ops_raw.len());
    for (idx, item) in type_ops_raw.iter().enumerate() {
        let item_label = format!("{LABEL}.modifier.type_operations[{idx}]");
        let op_map = expect_exact_object(item, TYPE_OPERATION_EXACT_KEYS, &item_label)?;
        let field = exact_nonempty_str(op_map, "field", &item_label)?;
        if field != "card_types" && field != "subtypes" {
            return Err(LoweringError::native(format!(
                "{item_label}.field must be \"card_types\" or \"subtypes\", got {field:?}"
            )));
        }
        let op = exact_nonempty_str(op_map, "op", &item_label)?;
        if op != "set_types" {
            return Err(LoweringError::native(format!(
                "{item_label}.op must be \"set_types\", got {op:?}"
            )));
        }
        let values = exact_string_vec(op_map, "values", &item_label)?;
        if values.is_empty() {
            return Err(LoweringError::native(format!(
                "{item_label}.values must be non-empty"
            )));
        }
        type_operations.push(AttachedTypeOperationSpec { field, op, values });
    }

    Ok(AttachedFixedCharacteristicsSpec {
        condition: AttachedObjectConditionSpec {
            relation,
            types_all,
        },
        event,
        handler_id,
        modifier: AttachedFixedModifierSpec {
            add_abilities: exact_string_vec(mod_map, "add_abilities", "attached_fixed_characteristics.modifier")?,
            base_power: exact_opt_i32(mod_map, "base_power", "attached_fixed_characteristics.modifier")?,
            base_toughness: exact_opt_i32(mod_map, "base_toughness", "attached_fixed_characteristics.modifier")?,
            power: exact_i32(mod_map, "power", "attached_fixed_characteristics.modifier")?,
            quantity_power: exact_i32(mod_map, "quantity_power", "attached_fixed_characteristics.modifier")?,
            quantity_toughness: exact_i32(mod_map, "quantity_toughness", "attached_fixed_characteristics.modifier")?,
            remove_abilities: exact_string_vec(mod_map, "remove_abilities", "attached_fixed_characteristics.modifier")?,
            remove_all_abilities: exact_bool(mod_map, "remove_all_abilities", "attached_fixed_characteristics.modifier")?,
            toughness: exact_i32(mod_map, "toughness", "attached_fixed_characteristics.modifier")?,
            type_operations,
        },
        schema_version: inner_version,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #860 — any_library_count_at_most public-state continuous modifier
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SimplePtModifierSpec {
    pub add_abilities: Vec<String>,
    pub power: i32,
    pub toughness: i32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnyLibraryCountConditionSpec {
    pub amount: u32,
    pub fact: String,
    pub fact_parameter: u32,
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousTargetRefSpec {
    pub exclude_source: bool,
    pub kind: String,
    pub target_controller: Option<String>,
    pub types_all: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnyLibraryCountAtMostSpec {
    pub event: String,
    pub handler_id: String,
    pub modifier: SimplePtModifierSpec,
    pub schema_version: u16,
    pub source_condition: AnyLibraryCountConditionSpec,
    pub target: ContinuousTargetRefSpec,
}

pub fn parse_any_library_count_at_most_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AnyLibraryCountAtMostSpec> {
    const LABEL: &str = "any_library_count_at_most";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ANY_LIBRARY_HANDLER_EXACT_KEYS, LABEL)?;
    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"characteristics.evaluate\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"continuous.characteristics.fixed-public-state.v1\", got {handler_id:?}"
        )));
    }
    let inner_version = exact_u16(map, "schema_version", LABEL)?;
    if inner_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {inner_version}"
        )));
    }

    let mod_map = expect_exact_object(
        map.get("modifier")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.modifier missing")))?,
        SIMPLE_PT_MODIFIER_EXACT_KEYS,
        "any_library_count_at_most.modifier",
    )?;
    let modifier = SimplePtModifierSpec {
        add_abilities: exact_string_vec(mod_map, "add_abilities", "any_library_count_at_most.modifier")?,
        power: exact_i32(mod_map, "power", "any_library_count_at_most.modifier")?,
        toughness: exact_i32(mod_map, "toughness", "any_library_count_at_most.modifier")?,
    };

    let cond_map = expect_exact_object(
        map.get("source_condition")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.source_condition missing")))?,
        PUBLIC_STATE_CONDITION_EXACT_KEYS,
        "any_library_count_at_most.source_condition",
    )?;
    exact_null(cond_map, "counter_name", "any_library_count_at_most.source_condition")?;
    exact_null(cond_map, "predicate", "any_library_count_at_most.source_condition")?;
    exact_null(cond_map, "quantity", "any_library_count_at_most.source_condition")?;
    let fact = exact_nonempty_str(cond_map, "fact", "any_library_count_at_most.source_condition")?;
    if fact != "any_library_count_at_most" {
        return Err(LoweringError::native(format!(
            "{LABEL}.source_condition.fact must be \"any_library_count_at_most\", got {fact:?}"
        )));
    }
    let kind = exact_nonempty_str(cond_map, "kind", "any_library_count_at_most.source_condition")?;
    if kind != "public_fact_at_least" {
        return Err(LoweringError::native(format!(
            "{LABEL}.source_condition.kind must be \"public_fact_at_least\", got {kind:?}"
        )));
    }
    let fact_param_raw = exact_nonempty_str(
        cond_map,
        "fact_parameter",
        "any_library_count_at_most.source_condition",
    )?;
    let fact_parameter = fact_param_raw.parse::<u32>().map_err(|_| {
        LoweringError::native(format!(
            "{LABEL}.source_condition.fact_parameter must be a non-negative integer string, got {fact_param_raw:?}"
        ))
    })?;
    let cond_version = exact_u16(
        cond_map,
        "schema_version",
        "any_library_count_at_most.source_condition",
    )?;
    if cond_version < 4 {
        return Err(LoweringError::native(format!(
            "{LABEL}.source_condition.schema_version must be >= 4, got {cond_version}"
        )));
    }

    let tgt_map = expect_exact_object(
        map.get("target")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.target missing")))?,
        CONTINUOUS_TARGET_EXACT_KEYS,
        "any_library_count_at_most.target",
    )?;
    exact_null(tgt_map, "predicate", "any_library_count_at_most.target")?;
    let target = ContinuousTargetRefSpec {
        exclude_source: exact_bool(tgt_map, "exclude_source", "any_library_count_at_most.target")?,
        kind: exact_nonempty_str(tgt_map, "kind", "any_library_count_at_most.target")?,
        target_controller: exact_opt_nonempty_str(
            tgt_map,
            "target_controller",
            "any_library_count_at_most.target",
        )?,
        types_all: exact_string_vec(tgt_map, "types_all", "any_library_count_at_most.target")?,
    };

    Ok(AnyLibraryCountAtMostSpec {
        event,
        handler_id,
        modifier,
        schema_version: inner_version,
        source_condition: AnyLibraryCountConditionSpec {
            amount: exact_u32(cond_map, "amount", "any_library_count_at_most.source_condition")?,
            fact,
            fact_parameter,
            kind,
            schema_version: cond_version,
        },
        target,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #867 — upkeep_participant_hand_difference damage to $context.player
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandDifferenceSpec {
    pub constant: u32,
    pub direction: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepHandDifferenceAmountSpec {
    pub coefficient: i32,
    pub hand_difference: HandDifferenceSpec,
    pub kind: String,
    pub origin: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepHandDifferenceDamageSpec {
    pub amount: UpkeepHandDifferenceAmountSpec,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_upkeep_hand_difference_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UpkeepHandDifferenceDamageSpec> {
    const LABEL: &str = "upkeep_hand_difference_damage";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, UPKEEP_HAND_DIFF_DAMAGE_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "damage" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"damage\", got {op:?}"
        )));
    }
    let source = exact_nonempty_str(map, "source", LABEL)?;
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "{LABEL}.source must be \"$source\", got {source:?}"
        )));
    }
    let target = exact_nonempty_str(map, "target", LABEL)?;
    if target != "$context.player" {
        return Err(LoweringError::native(format!(
            "{LABEL}.target must be \"$context.player\", got {target:?}"
        )));
    }

    let amt_map = expect_exact_object(
        map.get("amount")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.amount missing")))?,
        SCALAR_EFFECT_AMOUNT_EXACT_KEYS,
        "upkeep_hand_difference_damage.amount",
    )?;
    exact_null(amt_map, "binding_id", "upkeep_hand_difference_damage.amount")?;
    exact_null(amt_map, "characteristic", "upkeep_hand_difference_damage.amount")?;
    exact_null(amt_map, "history_fact", "upkeep_hand_difference_damage.amount")?;

    let kind = exact_nonempty_str(amt_map, "kind", "upkeep_hand_difference_damage.amount")?;
    if kind != "scalar_effect_amount" {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.kind must be \"scalar_effect_amount\", got {kind:?}"
        )));
    }
    let origin = exact_nonempty_str(amt_map, "origin", "upkeep_hand_difference_damage.amount")?;
    if origin != "upkeep_participant_hand_difference" {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.origin must be \"upkeep_participant_hand_difference\", got {origin:?}"
        )));
    }
    let amt_version = exact_u16(amt_map, "schema_version", "upkeep_hand_difference_damage.amount")?;
    if amt_version < 14 {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.schema_version must be >= 14, got {amt_version}"
        )));
    }
    let coefficient = exact_i32(amt_map, "coefficient", "upkeep_hand_difference_damage.amount")?;
    if coefficient <= 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.coefficient must be positive, got {coefficient}"
        )));
    }

    let hd_map = expect_exact_object(
        amt_map
            .get("hand_difference")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.amount.hand_difference missing")))?,
        HAND_DIFFERENCE_EXACT_KEYS,
        "upkeep_hand_difference_damage.amount.hand_difference",
    )?;
    let direction = exact_nonempty_str(
        hd_map,
        "direction",
        "upkeep_hand_difference_damage.amount.hand_difference",
    )?;
    if direction != "hand_minus_constant" && direction != "constant_minus_hand" {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.hand_difference.direction unsupported: {direction:?}"
        )));
    }
    let hd_version = exact_u16(
        hd_map,
        "schema_version",
        "upkeep_hand_difference_damage.amount.hand_difference",
    )?;
    if hd_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount.hand_difference.schema_version must be 1, got {hd_version}"
        )));
    }

    Ok(UpkeepHandDifferenceDamageSpec {
        amount: UpkeepHandDifferenceAmountSpec {
            coefficient,
            hand_difference: HandDifferenceSpec {
                constant: exact_u32(
                    hd_map,
                    "constant",
                    "upkeep_hand_difference_damage.amount.hand_difference",
                )?,
                direction,
                schema_version: hd_version,
            },
            kind,
            origin,
            schema_version: amt_version,
        },
        op,
        source,
        target,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #875 — tap source_attachment (enchanted_object)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAttachmentRefSpec {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSourceAttachmentSpec {
    pub card: SourceAttachmentRefSpec,
    pub op: String,
}

pub fn parse_tap_source_attachment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TapSourceAttachmentSpec> {
    const LABEL: &str = "tap_source_attachment";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, TAP_SOURCE_ATTACHMENT_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "tap" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"tap\", got {op:?}"
        )));
    }
    let card_map = expect_exact_object(
        map.get("card")
            .ok_or_else(|| LoweringError::native(format!("{LABEL}.card missing")))?,
        SOURCE_ATTACHMENT_REF_EXACT_KEYS,
        "tap_source_attachment.card",
    )?;
    let kind = exact_nonempty_str(card_map, "kind", "tap_source_attachment.card")?;
    if kind != "source_attachment" {
        return Err(LoweringError::native(format!(
            "{LABEL}.card.kind must be \"source_attachment\", got {kind:?}"
        )));
    }
    let relation = exact_nonempty_str(card_map, "relation", "tap_source_attachment.card")?;
    if relation != "enchanted_object" && relation != "equipped_object" {
        return Err(LoweringError::native(format!(
            "{LABEL}.card.relation unsupported: {relation:?}"
        )));
    }
    let required_card_type =
        exact_nonempty_str(card_map, "required_card_type", "tap_source_attachment.card")?;
    let card_version = exact_u16(card_map, "schema_version", "tap_source_attachment.card")?;
    if card_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.card.schema_version must be 1, got {card_version}"
        )));
    }
    Ok(TapSourceAttachmentSpec {
        card: SourceAttachmentRefSpec {
            kind,
            relation,
            required_card_type,
            schema_version: card_version,
        },
        op,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #876 — choose_option with reselect_attack_batch
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReselectAttackBatchSpec {
    pub op: String,
    pub player: String,
    pub reselect_attack_batch: String,
}

pub fn parse_reselect_attack_batch_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReselectAttackBatchSpec> {
    const LABEL: &str = "reselect_attack_batch";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, RESELECT_ATTACK_BATCH_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_option" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_option\", got {op:?}"
        )));
    }
    let player = exact_nonempty_str(map, "player", LABEL)?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}.player must be \"$controller\", got {player:?}"
        )));
    }
    let reselect_attack_batch = exact_nonempty_str(map, "reselect_attack_batch", LABEL)?;
    if reselect_attack_batch != "targets" {
        return Err(LoweringError::native(format!(
            "{LABEL}.reselect_attack_batch must be \"targets\", got {reselect_attack_batch:?}"
        )));
    }
    Ok(ReselectAttackBatchSpec {
        op,
        player,
        reselect_attack_batch,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #886 — choose_option with graveyard_creature_entry_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardCreatureEntryCopySpec {
    pub graveyard_creature_entry_copy: u16,
    pub op: String,
    pub player: String,
}

pub fn parse_graveyard_creature_entry_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GraveyardCreatureEntryCopySpec> {
    const LABEL: &str = "graveyard_creature_entry_copy";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GY_CREATURE_ENTRY_COPY_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_option" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_option\", got {op:?}"
        )));
    }
    let player = exact_nonempty_str(map, "player", LABEL)?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}.player must be \"$controller\", got {player:?}"
        )));
    }
    let copy_version = exact_u16(map, "graveyard_creature_entry_copy", LABEL)?;
    if copy_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.graveyard_creature_entry_copy must be 1, got {copy_version}"
        )));
    }
    Ok(GraveyardCreatureEntryCopySpec {
        graveyard_creature_entry_copy: copy_version,
        op,
        player,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #895 — damage_target_player_or_planeswalker_discard_sacrifice
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageMixedTargetDiscardSacrificeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_mixed_target_discard_sacrifice_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageMixedTargetDiscardSacrificeSpec> {
    const LABEL: &str = "damage_target_player_or_planeswalker_discard_sacrifice";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, DAMAGE_MIXED_DISCARD_SAC_EXACT_KEYS, LABEL)?;
    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "damage_target_player_or_planeswalker_discard_sacrifice" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"damage_target_player_or_planeswalker_discard_sacrifice\", got {op:?}"
        )));
    }
    let player = exact_nonempty_str(map, "player", LABEL)?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}.player must be \"$controller\", got {player:?}"
        )));
    }
    let source = exact_nonempty_str(map, "source", LABEL)?;
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "{LABEL}.source must be \"$source\", got {source:?}"
        )));
    }
    let target = exact_nonempty_str(map, "target", LABEL)?;
    if target != "$target.0" {
        return Err(LoweringError::native(format!(
            "{LABEL}.target must be \"$target.0\", got {target:?}"
        )));
    }
    let inner_version = exact_u16(map, "schema_version", LABEL)?;
    if inner_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {inner_version}"
        )));
    }
    Ok(DamageMixedTargetDiscardSacrificeSpec {
        op,
        player,
        schema_version: inner_version,
        source,
        target,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_six_across_all_entrypoints() {
        let payload = json!({});
        assert!(parse_self_zone_move_entry_counter_spec(5, &payload).is_err());
        assert!(parse_attached_fixed_characteristics_spec(5, &payload).is_err());
        assert!(parse_any_library_count_at_most_spec(5, &payload).is_err());
        assert!(parse_upkeep_hand_difference_damage_spec(5, &payload).is_err());
        assert!(parse_tap_source_attachment_spec(5, &payload).is_err());
        assert!(parse_reselect_attack_batch_spec(5, &payload).is_err());
        assert!(parse_graveyard_creature_entry_copy_spec(5, &payload).is_err());
        assert!(parse_damage_mixed_target_discard_sacrifice_spec(5, &payload).is_err());
    }

    #[test]
    fn parses_self_zone_move_entry_counter_and_rejects_extra_keys() {
        let valid = json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": true,
            "self_entry_counter": {
                "amount": 2,
                "counter_name": "+1/+1",
                "version": 1
            }
        });
        let parsed = parse_self_zone_move_entry_counter_spec(6, &valid).expect("valid ok");
        assert_eq!(parsed.self_entry_counter.amount, 2);
        assert!(parsed.tapped);

        let extra = json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": true,
            "self_entry_counter": {
                "amount": 2,
                "counter_name": "+1/+1",
                "version": 1
            },
            "unexpected": true
        });
        assert!(parse_self_zone_move_entry_counter_spec(6, &extra).is_err());
    }

    #[test]
    fn parses_attached_fixed_characteristics_and_any_library_count() {
        let attached = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.attached.fixed-characteristics.v1",
            "schema_version": 1,
            "condition": {
                "relation": "source_attached_object",
                "types_all": ["creature"]
            },
            "modifier": {
                "add_abilities": ["Indestructible"],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": 0,
                "base_toughness": 1,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": true,
                "toughness": 0,
                "type_operations": [
                    { "field": "card_types", "op": "set_types", "values": ["Artifact", "Creature"] },
                    { "field": "subtypes", "op": "set_types", "values": ["Insect"] }
                ]
            }
        });
        let parsed_att = parse_attached_fixed_characteristics_spec(6, &attached).expect("att ok");
        assert_eq!(parsed_att.modifier.type_operations.len(), 2);
        assert!(parsed_att.modifier.remove_all_abilities);

        let lib = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.fixed-public-state.v1",
            "schema_version": 1,
            "modifier": { "add_abilities": [], "power": 4, "toughness": 8 },
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "any_library_count_at_most",
                "fact_parameter": "20",
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            }
        });
        let parsed_lib = parse_any_library_count_at_most_spec(6, &lib).expect("lib ok");
        assert_eq!(parsed_lib.source_condition.fact_parameter, 20);
        assert_eq!(parsed_lib.modifier.toughness, 8);
    }

    #[test]
    fn parses_upkeep_hand_diff_damage_and_tap_source_attachment() {
        let dmg = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "hand_difference": {
                    "constant": 4,
                    "direction": "hand_minus_constant",
                    "schema_version": 1
                },
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "upkeep_participant_hand_difference",
                "schema_version": 14
            }
        });
        let parsed_dmg = parse_upkeep_hand_difference_damage_spec(6, &dmg).expect("dmg ok");
        assert_eq!(parsed_dmg.amount.hand_difference.constant, 4);

        let tap = json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        });
        let parsed_tap = parse_tap_source_attachment_spec(6, &tap).expect("tap ok");
        assert_eq!(parsed_tap.card.relation, "enchanted_object");
    }

    #[test]
    fn parses_choose_option_markers_and_mixed_target_damage_discard_sac() {
        let reselect = json!({
            "op": "choose_option",
            "player": "$controller",
            "reselect_attack_batch": "targets"
        });
        let parsed_reselect = parse_reselect_attack_batch_spec(6, &reselect).expect("reselect ok");
        assert_eq!(parsed_reselect.reselect_attack_batch, "targets");

        let gy_copy = json!({
            "op": "choose_option",
            "player": "$controller",
            "graveyard_creature_entry_copy": 1
        });
        let parsed_gy = parse_graveyard_creature_entry_copy_spec(6, &gy_copy).expect("gy ok");
        assert_eq!(parsed_gy.graveyard_creature_entry_copy, 1);

        let mixed = json!({
            "op": "damage_target_player_or_planeswalker_discard_sacrifice",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source",
            "target": "$target.0"
        });
        let parsed_mixed =
            parse_damage_mixed_target_discard_sacrifice_spec(6, &mixed).expect("mixed ok");
        assert_eq!(parsed_mixed.target, "$target.0");
    }
}
