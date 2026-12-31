//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering 8 uncovered native error
//! clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #961..#1020 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 cards matched; see `w8_reports/w8p_01_tail_m.json`).
//!
//! Covered clusters (8 total blocked_native findings across 8 unique cards):
//! 1. Rank #961 (1 card): `casting.lifecycle.fixed-public.v1` hybrid Warp
//!    (`lifecycle.schema_version = 8`) (`HybridWarpLifecycleSpec`).
//! 2. Rank #965 (1 card): `modification.cast-cost.untapped-mana-floor.v1`
//!    (`floor.minimum_mana`) (`MinimumManaFloorHandlerSpec`).
//! 3. Rank #967 (1 card): `permission.cast.self-zone-controlled-subtype.v1`
//!    (`controlled_subtypes_any`) (`SelfZoneControlledSubtypeSpec`).
//! 4. Rank #968 (1 card): `casting.morph.variable-x.v1`
//!    (`morph.schema_version = 4`, `x_symbols >= 1`) (`MorphVariableXHandlerSpec`).
//! 5. Rank #969 (1 card): `choose_objects` with `affected_player_resolving_copy`
//!    (`AffectedPlayerResolvingCopySpec`).
//! 6. Rank #972 (1 card): `choose_objects` with `choose_exiled_void_counter_card`
//!    (`ChooseExiledVoidCounterCardSpec`).
//! 7. Rank #1007 (1 card): `choose_objects` with `controlled_return` v2 and
//!    empty `predicate.types_any` (`ControlledReturnSharedTypeSpec`).
//! 8. Rank #1012 (1 card): `exile_all` with `controlled_exile_creature_reveal`
//!    (`ControlledExileCreatureRevealSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_m;` alongside sibling `w8_*` modules.
//! 2. Rank #961 (`HybridWarpLifecycleSpec`): in fixed-public cast lifecycle
//!    handler lowering when `ctx.schema_version >= 6` and `lifecycle.kind == "warp"`
//!    with `lifecycle.schema_version == 8`, validate via
//!    `super::w8_tail_clusters_m::parse_hybrid_warp_lifecycle_spec(ctx.schema_version, node)`.
//! 3. Rank #965 (`MinimumManaFloorHandlerSpec`): in `cast.cost.modify` handler
//!    lowering when `ctx.schema_version >= 6` and `handler_id == "modification.cast-cost.untapped-mana-floor.v1"`,
//!    validate via
//!    `super::w8_tail_clusters_m::parse_minimum_mana_floor_handler_spec(ctx.schema_version, node)`.
//! 4. Rank #967 (`SelfZoneControlledSubtypeSpec`): in `cast.zone.permission`
//!    handler lowering when `ctx.schema_version >= 6` and key `controlled_subtypes_any`
//!    is present, validate via
//!    `super::w8_tail_clusters_m::parse_self_zone_controlled_subtype_spec(ctx.schema_version, node)`.
//! 5. Rank #968 (`MorphVariableXHandlerSpec`): in `morph.action` handler lowering
//!    when `ctx.schema_version >= 6` and `handler_id == "casting.morph.variable-x.v1"`,
//!    validate via
//!    `super::w8_tail_clusters_m::parse_morph_variable_x_handler_spec(ctx.schema_version, node)`.
//! 6. Rank #969 (`AffectedPlayerResolvingCopySpec`): in `choose_objects`
//!    lowering when `ctx.schema_version >= 6` and key `affected_player_resolving_copy`
//!    is present, validate via
//!    `super::w8_tail_clusters_m::parse_affected_player_resolving_copy_spec(ctx.schema_version, node)`.
//! 7. Rank #972 (`ChooseExiledVoidCounterCardSpec`): in `choose_objects`
//!    lowering when `ctx.schema_version >= 6` and key `choose_exiled_void_counter_card`
//!    is present, validate via
//!    `super::w8_tail_clusters_m::parse_choose_exiled_void_counter_card_spec(ctx.schema_version, node)`.
//! 8. Rank #1007 (`ControlledReturnSharedTypeSpec`): in `choose_objects`
//!    lowering when `ctx.schema_version >= 6` and key `controlled_return` is
//!    present with `schema_version == 2` and empty `predicate.types_any`,
//!    validate via
//!    `super::w8_tail_clusters_m::parse_controlled_return_shared_type_spec(ctx.schema_version, node)`.
//! 9. Rank #1012 (`ControlledExileCreatureRevealSpec`): in `exile_all` lowering
//!    when `ctx.schema_version >= 6` and key `controlled_exile_creature_reveal`
//!    is present, validate via
//!    `super::w8_tail_clusters_m::parse_controlled_exile_creature_reveal_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_M_SCHEMA_VERSION: u16 = 6;

const HYBRID_WARP_HANDLER_EXACT_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "lifecycle",
    "requires_complete_card_program",
    "schema_version",
];
const HYBRID_WARP_LIFECYCLE_EXACT_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "counter_count",
    "kind",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];

const MANA_FLOOR_HANDLER_EXACT_KEYS: &[&str] = &[
    "event",
    "floor",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];
const MANA_FLOOR_INNER_EXACT_KEYS: &[&str] = &["minimum_mana", "schema_version"];

const SELF_ZONE_SUBTYPE_HANDLER_EXACT_KEYS: &[&str] = &[
    "controlled_subtypes_any",
    "event",
    "handler_id",
    "schema_version",
    "source_zone",
];

const MORPH_VAR_X_HANDLER_EXACT_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "morph",
    "requires_complete_card_program",
    "schema_version",
];
const MORPH_VAR_X_INNER_EXACT_KEYS: &[&str] = &["requirements", "schema_version", "x_symbols"];
const MANA_REQUIREMENTS_EXACT_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const AFFECTED_PLAYER_COPY_EXACT_KEYS: &[&str] = &[
    "affected_player_resolving_copy",
    "op",
    "player",
];

const EXILED_VOID_COUNTER_EXACT_KEYS: &[&str] = &[
    "choose_exiled_void_counter_card",
    "op",
    "player",
    "source",
];
const EXILED_VOID_COUNTER_INNER_EXACT_KEYS: &[&str] = &["schema_version"];

const CONTROLLED_RETURN_OP_EXACT_KEYS: &[&str] = &["controlled_return", "op"];
const CONTROLLED_RETURN_INNER_EXACT_KEYS: &[&str] = &[
    "maximum",
    "minimum",
    "predicate",
    "schema_version",
];
const CONTROLLED_RETURN_PREDICATE_EXACT_KEYS: &[&str] = &[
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

const CONTROLLED_EXILE_REVEAL_EXACT_KEYS: &[&str] = &[
    "controlled_exile_creature_reveal",
    "op",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_M_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_M_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_binding_ref(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let raw = exact_nonempty_str(map, key, label)?;
    if !raw.starts_with('$') {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be a $-prefixed binding ref, got {raw:?}"
        )));
    }
    Ok(raw)
}

fn exact_optional_str(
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

fn exact_optional_bool(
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

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a non-negative integer")))?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {raw}")))
}

fn exact_optional_u32(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<u32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Number(n)) => {
            let raw = n.as_u64().ok_or_else(|| {
                LoweringError::native(format!("{label}.{key} must be a non-negative integer or null"))
            })?;
            let val = u32::try_from(raw)
                .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {raw}")))?;
            Ok(Some(val))
        }
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a non-negative integer"
        ))),
    }
}

fn exact_string_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
    require_nonempty: bool,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a JSON array")))?;
    if require_nonempty && arr.is_empty() {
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
// 1. Rank #961: Hybrid Warp lifecycle (schema_version 8)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HybridWarpLifecycleBodySpec {
    pub ability_id: String,
    pub cost_text: String,
    pub counter_count: Option<u32>,
    pub kind: String,
    pub line_index: u32,
    pub mana_cost: Option<Value>,
    pub oracle_line: String,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HybridWarpLifecycleSpec {
    pub event: String,
    pub handler_id: String,
    pub lifecycle: HybridWarpLifecycleBodySpec,
    pub requires_complete_card_program: bool,
    pub schema_version: u32,
}

pub fn parse_hybrid_warp_lifecycle_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<HybridWarpLifecycleSpec> {
    const LABEL: &str = "hybrid_warp_lifecycle";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, HYBRID_WARP_HANDLER_EXACT_KEYS, LABEL)?;

    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "cast.cost" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"cast.cost\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "casting.lifecycle.fixed-public.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"casting.lifecycle.fixed-public.v1\", got {handler_id:?}"
        )));
    }
    let requires_complete_card_program = exact_bool(map, "requires_complete_card_program", LABEL)?;
    let outer_sv = exact_u32(map, "schema_version", LABEL)?;
    if outer_sv != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {outer_sv}"
        )));
    }

    let lc_val = map
        .get("lifecycle")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.lifecycle is required")))?;
    let lc_map = expect_exact_object(lc_val, HYBRID_WARP_LIFECYCLE_EXACT_KEYS, "hybrid_warp_lifecycle.lifecycle")?;
    let ability_id = exact_nonempty_str(lc_map, "ability_id", "lifecycle")?;
    let cost_text = exact_nonempty_str(lc_map, "cost_text", "lifecycle")?;
    if !cost_text.contains('/') || !cost_text.contains('{') || !cost_text.contains('}') {
        return Err(LoweringError::native(format!(
            "lifecycle.cost_text must contain a hybrid mana symbol, got {cost_text:?}"
        )));
    }
    let counter_count = exact_optional_u32(lc_map, "counter_count", "lifecycle")?;
    let kind = exact_nonempty_str(lc_map, "kind", "lifecycle")?;
    if kind != "warp" {
        return Err(LoweringError::native(format!(
            "lifecycle.kind must be \"warp\", got {kind:?}"
        )));
    }
    let line_index = exact_u32(lc_map, "line_index", "lifecycle")?;
    let mana_cost = match lc_map.get("mana_cost") {
        Some(Value::Null) => None,
        Some(obj @ Value::Object(_)) => Some(obj.clone()),
        _ => {
            return Err(LoweringError::native(
                "lifecycle.mana_cost must be null or a JSON object",
            ));
        }
    };
    let oracle_line = exact_nonempty_str(lc_map, "oracle_line", "lifecycle")?;
    let lc_sv = exact_u32(lc_map, "schema_version", "lifecycle")?;
    if lc_sv != 8 {
        return Err(LoweringError::native(format!(
            "lifecycle.schema_version must be 8 for hybrid Warp, got {lc_sv}"
        )));
    }

    Ok(HybridWarpLifecycleSpec {
        event,
        handler_id,
        lifecycle: HybridWarpLifecycleBodySpec {
            ability_id,
            cost_text,
            counter_count,
            kind,
            line_index,
            mana_cost,
            oracle_line,
            schema_version: lc_sv,
        },
        requires_complete_card_program,
        schema_version: outer_sv,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #965: Minimum spell mana floor (untapped source)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MinimumManaFloorInnerSpec {
    pub minimum_mana: u32,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MinimumManaFloorHandlerSpec {
    pub event: String,
    pub floor: MinimumManaFloorInnerSpec,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: u32,
}

pub fn parse_minimum_mana_floor_handler_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MinimumManaFloorHandlerSpec> {
    const LABEL: &str = "minimum_mana_floor";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, MANA_FLOOR_HANDLER_EXACT_KEYS, LABEL)?;

    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "cast.cost.modify" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"cast.cost.modify\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "modification.cast-cost.untapped-mana-floor.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"modification.cast-cost.untapped-mana-floor.v1\", got {handler_id:?}"
        )));
    }
    let requires_complete_card_program = exact_bool(map, "requires_complete_card_program", LABEL)?;
    let outer_sv = exact_u32(map, "schema_version", LABEL)?;
    if outer_sv != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {outer_sv}"
        )));
    }

    let floor_val = map
        .get("floor")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.floor is required")))?;
    let floor_map = expect_exact_object(floor_val, MANA_FLOOR_INNER_EXACT_KEYS, "minimum_mana_floor.floor")?;
    let minimum_mana = exact_u32(floor_map, "minimum_mana", "floor")?;
    if minimum_mana == 0 {
        return Err(LoweringError::native(
            "floor.minimum_mana must be >= 1",
        ));
    }
    let floor_sv = exact_u32(floor_map, "schema_version", "floor")?;
    if floor_sv != 1 {
        return Err(LoweringError::native(format!(
            "floor.schema_version must be 1, got {floor_sv}"
        )));
    }

    Ok(MinimumManaFloorHandlerSpec {
        event,
        floor: MinimumManaFloorInnerSpec {
            minimum_mana,
            schema_version: floor_sv,
        },
        handler_id,
        requires_complete_card_program,
        schema_version: outer_sv,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #967: Self-zone cast permission with controlled_subtypes_any
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneControlledSubtypeSpec {
    pub controlled_subtypes_any: Vec<String>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u32,
    pub source_zone: String,
}

pub fn parse_self_zone_controlled_subtype_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SelfZoneControlledSubtypeSpec> {
    const LABEL: &str = "self_zone_controlled_subtype";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, SELF_ZONE_SUBTYPE_HANDLER_EXACT_KEYS, LABEL)?;

    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "cast.zone.permission" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"cast.zone.permission\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "permission.cast.self-zone-controlled-subtype.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"permission.cast.self-zone-controlled-subtype.v1\", got {handler_id:?}"
        )));
    }
    let outer_sv = exact_u32(map, "schema_version", LABEL)?;
    if outer_sv != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {outer_sv}"
        )));
    }
    let source_zone = exact_nonempty_str(map, "source_zone", LABEL)?;
    let controlled_subtypes_any = exact_string_vec(map, "controlled_subtypes_any", LABEL, true)?;

    Ok(SelfZoneControlledSubtypeSpec {
        controlled_subtypes_any,
        event,
        handler_id,
        schema_version: outer_sv,
        source_zone,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #968: Variable-X morph face-down special action
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRequirementsSpec {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorphVariableXInnerSpec {
    pub requirements: ManaRequirementsSpec,
    pub schema_version: u32,
    pub x_symbols: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorphVariableXHandlerSpec {
    pub event: String,
    pub handler_id: String,
    pub morph: MorphVariableXInnerSpec,
    pub requires_complete_card_program: bool,
    pub schema_version: u32,
}

pub fn parse_morph_variable_x_handler_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MorphVariableXHandlerSpec> {
    const LABEL: &str = "morph_variable_x";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, MORPH_VAR_X_HANDLER_EXACT_KEYS, LABEL)?;

    let event = exact_nonempty_str(map, "event", LABEL)?;
    if event != "morph.action" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"morph.action\", got {event:?}"
        )));
    }
    let handler_id = exact_nonempty_str(map, "handler_id", LABEL)?;
    if handler_id != "casting.morph.variable-x.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id must be \"casting.morph.variable-x.v1\", got {handler_id:?}"
        )));
    }
    let requires_complete_card_program = exact_bool(map, "requires_complete_card_program", LABEL)?;
    let outer_sv = exact_u32(map, "schema_version", LABEL)?;
    if outer_sv != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be 1, got {outer_sv}"
        )));
    }

    let morph_val = map
        .get("morph")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.morph is required")))?;
    let morph_map = expect_exact_object(morph_val, MORPH_VAR_X_INNER_EXACT_KEYS, "morph_variable_x.morph")?;
    let morph_sv = exact_u32(morph_map, "schema_version", "morph")?;
    if morph_sv != 4 {
        return Err(LoweringError::native(format!(
            "morph.schema_version must be 4, got {morph_sv}"
        )));
    }
    let x_symbols = exact_u32(morph_map, "x_symbols", "morph")?;
    if x_symbols == 0 {
        return Err(LoweringError::native("morph.x_symbols must be >= 1"));
    }

    let req_val = morph_map
        .get("requirements")
        .ok_or_else(|| LoweringError::native("morph.requirements is required"))?;
    let req_map = expect_exact_object(req_val, MANA_REQUIREMENTS_EXACT_KEYS, "morph.requirements")?;
    let requirements = ManaRequirementsSpec {
        b: exact_u32(req_map, "B", "requirements")?,
        c: exact_u32(req_map, "C", "requirements")?,
        g: exact_u32(req_map, "G", "requirements")?,
        generic: exact_u32(req_map, "GENERIC", "requirements")?,
        r: exact_u32(req_map, "R", "requirements")?,
        u: exact_u32(req_map, "U", "requirements")?,
        w: exact_u32(req_map, "W", "requirements")?,
    };

    Ok(MorphVariableXHandlerSpec {
        event,
        handler_id,
        morph: MorphVariableXInnerSpec {
            requirements,
            schema_version: morph_sv,
            x_symbols,
        },
        requires_complete_card_program,
        schema_version: outer_sv,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #969: choose_objects with affected_player_resolving_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AffectedPlayerResolvingCopySpec {
    pub affected_player_resolving_copy: u32,
    pub op: String,
    pub player: String,
}

pub fn parse_affected_player_resolving_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AffectedPlayerResolvingCopySpec> {
    const LABEL: &str = "affected_player_resolving_copy";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, AFFECTED_PLAYER_COPY_EXACT_KEYS, LABEL)?;

    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_objects\", got {op:?}"
        )));
    }
    let marker = exact_u32(map, "affected_player_resolving_copy", LABEL)?;
    if marker != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.affected_player_resolving_copy must be 1, got {marker}"
        )));
    }
    let player = exact_binding_ref(map, "player", LABEL)?;

    Ok(AffectedPlayerResolvingCopySpec {
        affected_player_resolving_copy: marker,
        op,
        player,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #972: choose_objects with choose_exiled_void_counter_card
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExiledVoidCounterMarkerSpec {
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseExiledVoidCounterCardSpec {
    pub choose_exiled_void_counter_card: ExiledVoidCounterMarkerSpec,
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_choose_exiled_void_counter_card_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseExiledVoidCounterCardSpec> {
    const LABEL: &str = "choose_exiled_void_counter_card";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, EXILED_VOID_COUNTER_EXACT_KEYS, LABEL)?;

    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_objects\", got {op:?}"
        )));
    }
    let player = exact_binding_ref(map, "player", LABEL)?;
    let source = exact_binding_ref(map, "source", LABEL)?;

    let marker_val = map
        .get("choose_exiled_void_counter_card")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.choose_exiled_void_counter_card is required")))?;
    let marker_map = expect_exact_object(
        marker_val,
        EXILED_VOID_COUNTER_INNER_EXACT_KEYS,
        "choose_exiled_void_counter_card.marker",
    )?;
    let marker_sv = exact_u32(marker_map, "schema_version", "marker")?;
    if marker_sv != 1 {
        return Err(LoweringError::native(format!(
            "marker.schema_version must be 1, got {marker_sv}"
        )));
    }

    Ok(ChooseExiledVoidCounterCardSpec {
        choose_exiled_void_counter_card: ExiledVoidCounterMarkerSpec {
            schema_version: marker_sv,
        },
        op,
        player,
        source,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #1007: controlled_return v2 with empty predicate.types_any
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledReturnPredicateSpec {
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

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledReturnInnerSpec {
    pub maximum: u32,
    pub minimum: u32,
    pub predicate: ControlledReturnPredicateSpec,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledReturnSharedTypeSpec {
    pub controlled_return: ControlledReturnInnerSpec,
    pub op: String,
}

pub fn parse_controlled_return_shared_type_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ControlledReturnSharedTypeSpec> {
    const LABEL: &str = "controlled_return_shared_type";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CONTROLLED_RETURN_OP_EXACT_KEYS, LABEL)?;

    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"choose_objects\", got {op:?}"
        )));
    }

    let inner_val = map
        .get("controlled_return")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.controlled_return is required")))?;
    let inner_map = expect_exact_object(inner_val, CONTROLLED_RETURN_INNER_EXACT_KEYS, "controlled_return")?;
    let minimum = exact_u32(inner_map, "minimum", "controlled_return")?;
    let maximum = exact_u32(inner_map, "maximum", "controlled_return")?;
    if maximum == 0 || minimum > maximum {
        return Err(LoweringError::native(format!(
            "controlled_return bounds invalid: minimum={minimum}, maximum={maximum}"
        )));
    }
    let cr_sv = exact_u32(inner_map, "schema_version", "controlled_return")?;
    if cr_sv != 2 {
        return Err(LoweringError::native(format!(
            "controlled_return.schema_version must be 2, got {cr_sv}"
        )));
    }

    let pred_val = inner_map
        .get("predicate")
        .ok_or_else(|| LoweringError::native("controlled_return.predicate is required"))?;
    let pred_map = expect_exact_object(pred_val, CONTROLLED_RETURN_PREDICATE_EXACT_KEYS, "controlled_return.predicate")?;
    let predicate = ControlledReturnPredicateSpec {
        colors_all: exact_string_vec(pred_map, "colors_all", "predicate", false)?,
        colors_any: exact_string_vec(pred_map, "colors_any", "predicate", false)?,
        controller: exact_optional_str(pred_map, "controller", "predicate")?,
        exclude_ref: exact_optional_str(pred_map, "exclude_ref", "predicate")?,
        excluded_types: exact_string_vec(pred_map, "excluded_types", "predicate", false)?,
        include_phased_out: exact_bool(pred_map, "include_phased_out", "predicate")?,
        keywords_all: exact_string_vec(pred_map, "keywords_all", "predicate", false)?,
        known_to_actor: exact_optional_bool(pred_map, "known_to_actor", "predicate")?,
        owner: exact_optional_str(pred_map, "owner", "predicate")?,
        subtypes_all: exact_string_vec(pred_map, "subtypes_all", "predicate", false)?,
        supertypes_all: exact_string_vec(pred_map, "supertypes_all", "predicate", false)?,
        tapped: exact_optional_bool(pred_map, "tapped", "predicate")?,
        token: exact_optional_bool(pred_map, "token", "predicate")?,
        types_all: exact_string_vec(pred_map, "types_all", "predicate", false)?,
        types_any: exact_string_vec(pred_map, "types_any", "predicate", false)?,
        zones: exact_string_vec(pred_map, "zones", "predicate", true)?,
    };

    Ok(ControlledReturnSharedTypeSpec {
        controlled_return: ControlledReturnInnerSpec {
            maximum,
            minimum,
            predicate,
            schema_version: cr_sv,
        },
        op,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #1012: exile_all with controlled_exile_creature_reveal
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledExileCreatureRevealSpec {
    pub controlled_exile_creature_reveal: u32,
    pub op: String,
}

pub fn parse_controlled_exile_creature_reveal_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ControlledExileCreatureRevealSpec> {
    const LABEL: &str = "controlled_exile_creature_reveal";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CONTROLLED_EXILE_REVEAL_EXACT_KEYS, LABEL)?;

    let op = exact_nonempty_str(map, "op", LABEL)?;
    if op != "exile_all" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"exile_all\", got {op:?}"
        )));
    }
    let marker = exact_u32(map, "controlled_exile_creature_reveal", LABEL)?;
    if marker != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.controlled_exile_creature_reveal must be 1, got {marker}"
        )));
    }

    Ok(ControlledExileCreatureRevealSpec {
        controlled_exile_creature_reveal: marker,
        op,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 clusters + negative guards)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_hybrid_warp_lifecycle_and_rejects_old_schema() {
        let node = json!({
            "event": "cast.cost",
            "handler_id": "casting.lifecycle.fixed-public.v1",
            "lifecycle": {
                "ability_id": "ab2",
                "cost_text": "{U/R}",
                "counter_count": null,
                "kind": "warp",
                "line_index": 1,
                "mana_cost": null,
                "oracle_line": "Warp {U/R}",
                "schema_version": 8
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let parsed = parse_hybrid_warp_lifecycle_spec(6, &node).expect("hybrid warp ok");
        assert_eq!(parsed.lifecycle.cost_text, "{U/R}");
        assert_eq!(parsed.lifecycle.schema_version, 8);
        assert!(parse_hybrid_warp_lifecycle_spec(5, &node).is_err());

        let mut bad = node.clone();
        bad["extra"] = json!(true);
        assert!(parse_hybrid_warp_lifecycle_spec(6, &bad).is_err());
    }

    #[test]
    fn parses_minimum_mana_floor_and_self_zone_subtype() {
        let floor = json!({
            "event": "cast.cost.modify",
            "floor": { "minimum_mana": 3, "schema_version": 1 },
            "handler_id": "modification.cast-cost.untapped-mana-floor.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let parsed_floor = parse_minimum_mana_floor_handler_spec(6, &floor).expect("floor ok");
        assert_eq!(parsed_floor.floor.minimum_mana, 3);

        let zero_floor = json!({
            "event": "cast.cost.modify",
            "floor": { "minimum_mana": 0, "schema_version": 1 },
            "handler_id": "modification.cast-cost.untapped-mana-floor.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        assert!(parse_minimum_mana_floor_handler_spec(6, &zero_floor).is_err());

        let subtype = json!({
            "controlled_subtypes_any": ["zombie"],
            "event": "cast.zone.permission",
            "handler_id": "permission.cast.self-zone-controlled-subtype.v1",
            "schema_version": 1,
            "source_zone": "graveyard"
        });
        let parsed_sub = parse_self_zone_controlled_subtype_spec(6, &subtype).expect("subtype ok");
        assert_eq!(parsed_sub.controlled_subtypes_any, vec!["zombie".to_string()]);
    }

    #[test]
    fn parses_variable_x_morph_and_rejects_zero_x() {
        let morph = json!({
            "event": "morph.action",
            "handler_id": "casting.morph.variable-x.v1",
            "morph": {
                "requirements": {
                    "B": 2, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0
                },
                "schema_version": 4,
                "x_symbols": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let parsed = parse_morph_variable_x_handler_spec(6, &morph).expect("morph ok");
        assert_eq!(parsed.morph.x_symbols, 1);
        assert_eq!(parsed.morph.requirements.b, 2);

        let mut bad = morph.clone();
        bad["morph"]["x_symbols"] = json!(0);
        assert!(parse_morph_variable_x_handler_spec(6, &bad).is_err());
    }

    #[test]
    fn parses_resolving_copy_and_void_counter_exile_markers() {
        let copy_node = json!({
            "affected_player_resolving_copy": 1,
            "op": "choose_objects",
            "player": "$target.0"
        });
        let parsed_copy =
            parse_affected_player_resolving_copy_spec(6, &copy_node).expect("copy marker ok");
        assert_eq!(parsed_copy.player, "$target.0");

        let bad_copy = json!({
            "affected_player_resolving_copy": 1,
            "op": "choose_objects",
            "player": "target.0"
        });
        assert!(parse_affected_player_resolving_copy_spec(6, &bad_copy).is_err());

        let void_node = json!({
            "choose_exiled_void_counter_card": { "schema_version": 1 },
            "op": "choose_objects",
            "player": "$controller",
            "source": "$source"
        });
        let parsed_void =
            parse_choose_exiled_void_counter_card_spec(6, &void_node).expect("void marker ok");
        assert_eq!(parsed_void.choose_exiled_void_counter_card.schema_version, 1);
    }

    #[test]
    fn parses_controlled_return_v2_and_controlled_exile_reveal() {
        let ret_node = json!({
            "controlled_return": {
                "maximum": 1,
                "minimum": 0,
                "predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": "$controller",
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 2
            },
            "op": "choose_objects"
        });
        let parsed_ret =
            parse_controlled_return_shared_type_spec(6, &ret_node).expect("controlled return ok");
        assert!(parsed_ret.controlled_return.predicate.types_any.is_empty());
        assert_eq!(parsed_ret.controlled_return.predicate.zones, vec!["battlefield".to_string()]);

        let exile_node = json!({
            "controlled_exile_creature_reveal": 1,
            "op": "exile_all"
        });
        let parsed_exile =
            parse_controlled_exile_creature_reveal_spec(6, &exile_node).expect("exile reveal ok");
        assert_eq!(parsed_exile.controlled_exile_creature_reveal, 1);
    }
}
