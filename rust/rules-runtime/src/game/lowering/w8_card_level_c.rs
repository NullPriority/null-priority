//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Declare `pub mod w8_card_level_c;` alongside `w8_layout_specs`.
//!   - Dispatch `split` layout cards (`plain_split`, `fuse`, `aftermath`, `room`)
//!     through `w8_card_level_c::parse_split_*_spec` / `validate_split_*_spec`
//!     once card-level multi-face lowering is enabled for `schema_version >= 6`.
//! - `rust/rules-runtime/src/game/artifacts/`:
//!   - Persist ordered `faces` (preserving printed face order 0..N, supporting 2..=5
//!     faces for silver-bordered/playtest splits such as `Who // What // When //
//!     Where // Why`).
//!   - Add `CastPermission::Fuse` (CR 702.102), `CastPermission::Aftermath`
//!     (CR 702.127), and `CastPermission::RoomDoor` + `SpecialAction::UnlockDoor`
//!     (CR 709.5e) when exiting fail-closed card-level gating.
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Derive off-stack mana value as the sum of all face mana values (CR 709.4b,
//!     CR 709.5b), on-stack mana value from the cast half(s) (CR 709.4a), and
//!     on-battlefield Room mana value from unlocked doors only (CR 709.5d).
//! - `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!   - Enforce `SplitCastZone::HandOnly` for Fuse halves and fused dual casts,
//!     `SplitCastZone::GraveyardOnly` for Aftermath face 1, and
//!     `SplitCastZone::HandCastUnlocksDoor` for Room doors.
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Enforce `SplitZoneExit::ExileOnAftermathResolve` (replacement exile on
//!     resolution or zone leave for Aftermath spells cast from graveyard) and
//!     `SplitZoneExit::ClearUnlockedDoorsOnLeave` for Room permanents.
//!
//! Additive Wave 8Q zero-compile card-level specification module for all 137
//! `blocked_native` `split` cards in `np_project_v6_wave7_final/results.jsonl`
//! joined with `corpus_enriched_jsonl` (123 Commander-legal, 14 non-CL):
//!
//! - `plain_split`: 58 cards (51 CL, 7 non-CL; 55 two-face, 2 three-face, 1 five-face)
//! - `room`: 30 cards (28 CL, 2 non-CL; all 30 two-face `Enchantment — Room`, 30 unlock-trigger faces)
//! - `aftermath`: 27 cards (27 CL, 0 non-CL; all 27 two-face Instant/Sorcery)
//! - `fuse`: 22 cards (17 CL, 5 non-CL; all 22 two-face Instant/Sorcery)
//!
//! Note: All 137 cards currently carry `blocker_class = "card_level_native"` and
//! `card_issue = "multi-face layout \"split\" lacks a verified primary face"`
//! with `program.schema_version = 2` in the current corpus. The validators below
//! enforce `schema_version >= 6` strictly for the Wave 8 lowered envelope.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::BTreeSet;

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Exact-Key Validation Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_CARD_LEVEL_C_SCHEMA_VERSION: u16 = 6;
pub const MAX_SPLIT_FACES: usize = 5;

const SPLIT_FACE_EXACT_KEYS: &[&str] = &[
    "cast_zone",
    "face_id",
    "face_index",
    "mana_cost",
    "mana_value",
    "name",
    "oracle_text_hash",
    "type_line",
    "zone_exit",
];

const SPLIT_PLAIN_EXACT_KEYS: &[&str] = &[
    "combined_mana_value",
    "commander_legal",
    "faces",
    "name",
    "op",
    "oracle_id",
    "schema_version",
];

const SPLIT_FUSE_EXACT_KEYS: &[&str] = &[
    "allow_fused_cast_from_hand_only",
    "combined_mana_value",
    "commander_legal",
    "faces",
    "name",
    "op",
    "oracle_id",
    "schema_version",
];

const SPLIT_AFTERMATH_EXACT_KEYS: &[&str] = &[
    "aftermath_face_index",
    "combined_mana_value",
    "commander_legal",
    "exile_if_cast_from_graveyard",
    "faces",
    "name",
    "op",
    "oracle_id",
    "primary_face_index",
    "schema_version",
];

const ROOM_DOOR_EXACT_KEYS: &[&str] = &[
    "face_id",
    "face_index",
    "initially_unlocked_when_cast",
    "mana_cost",
    "mana_value",
    "name",
    "unlock_method",
    "unlock_trigger_present",
];

const SPLIT_ROOM_EXACT_KEYS: &[&str] = &[
    "battlefield_mv_from_unlocked_doors",
    "combined_mana_value",
    "commander_legal",
    "doors",
    "faces",
    "name",
    "off_battlefield_uses_combined_mv",
    "op",
    "oracle_id",
    "schema_version",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_CARD_LEVEL_C_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_CARD_LEVEL_C_SCHEMA_VERSION}, got {schema_version}"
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
            "{label} has unexpected keys: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn validate_nested_face_objects(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let faces = map
        .get("faces")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.faces must be a JSON array")))?;
    for (idx, face) in faces.iter().enumerate() {
        expect_exact_object(face, SPLIT_FACE_EXACT_KEYS, &format!("{label}.faces[{idx}]"))?;
    }
    Ok(())
}

fn validate_nested_door_objects(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let doors = map
        .get("doors")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.doors must be a JSON array")))?;
    for (idx, door) in doors.iter().enumerate() {
        expect_exact_object(door, ROOM_DOOR_EXACT_KEYS, &format!("{label}.doors[{idx}]"))?;
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Core CR 709 Enums
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitLayoutKind {
    Plain,
    Fuse,
    Aftermath,
    Room,
}

impl SplitLayoutKind {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Plain => "plain",
            Self::Fuse => "fuse",
            Self::Aftermath => "aftermath",
            Self::Room => "room",
        }
    }

    pub const fn cr_rule_ref(self) -> &'static str {
        match self {
            Self::Plain => "CR 709.1-709.4",
            Self::Fuse => "CR 702.102",
            Self::Aftermath => "CR 702.127",
            Self::Room => "CR 709.5",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitCastZone {
    AnyLegalZone,
    HandOnly,
    GraveyardOnly,
    HandCastUnlocksDoor,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitZoneExit {
    Normal,
    ExileOnAftermathResolve,
    ClearUnlockedDoorsOnLeave,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitDoorUnlockKind {
    CastHalf,
    SpecialActionPayDoorCost,
}

// ---------------------------------------------------------------------------
// Strict Typed Specs (#[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitFaceSpec {
    pub face_index: usize,
    pub face_id: String,
    pub name: String,
    pub mana_cost: String,
    pub mana_value: u32,
    pub type_line: String,
    pub cast_zone: SplitCastZone,
    pub zone_exit: SplitZoneExit,
    pub oracle_text_hash: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitPlainSpec {
    pub schema_version: u16,
    pub op: String,
    pub oracle_id: String,
    pub name: String,
    pub combined_mana_value: u32,
    pub commander_legal: bool,
    pub faces: Vec<SplitFaceSpec>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitFuseSpec {
    pub schema_version: u16,
    pub op: String,
    pub oracle_id: String,
    pub name: String,
    pub combined_mana_value: u32,
    pub commander_legal: bool,
    pub allow_fused_cast_from_hand_only: bool,
    pub faces: Vec<SplitFaceSpec>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitAftermathSpec {
    pub schema_version: u16,
    pub op: String,
    pub oracle_id: String,
    pub name: String,
    pub combined_mana_value: u32,
    pub commander_legal: bool,
    pub primary_face_index: usize,
    pub aftermath_face_index: usize,
    pub exile_if_cast_from_graveyard: bool,
    pub faces: Vec<SplitFaceSpec>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RoomDoorSpec {
    pub face_index: usize,
    pub face_id: String,
    pub name: String,
    pub mana_cost: String,
    pub mana_value: u32,
    pub unlock_trigger_present: bool,
    pub initially_unlocked_when_cast: bool,
    pub unlock_method: SplitDoorUnlockKind,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitRoomSpec {
    pub schema_version: u16,
    pub op: String,
    pub oracle_id: String,
    pub name: String,
    pub combined_mana_value: u32,
    pub commander_legal: bool,
    pub faces: Vec<SplitFaceSpec>,
    pub doors: Vec<RoomDoorSpec>,
    pub off_battlefield_uses_combined_mv: bool,
    pub battlefield_mv_from_unlocked_doors: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "split_kind", rename_all = "snake_case")]
pub enum SplitCardSpec {
    Plain(SplitPlainSpec),
    Fuse(SplitFuseSpec),
    Aftermath(SplitAftermathSpec),
    Room(SplitRoomSpec),
}

impl SplitCardSpec {
    pub const fn kind(&self) -> SplitLayoutKind {
        match self {
            Self::Plain(_) => SplitLayoutKind::Plain,
            Self::Fuse(_) => SplitLayoutKind::Fuse,
            Self::Aftermath(_) => SplitLayoutKind::Aftermath,
            Self::Room(_) => SplitLayoutKind::Room,
        }
    }

    pub const fn combined_mana_value(&self) -> u32 {
        match self {
            Self::Plain(spec) => spec.combined_mana_value,
            Self::Fuse(spec) => spec.combined_mana_value,
            Self::Aftermath(spec) => spec.combined_mana_value,
            Self::Room(spec) => spec.combined_mana_value,
        }
    }
}

pub const fn off_stack_mana_value_rule(kind: SplitLayoutKind) -> &'static str {
    match kind {
        SplitLayoutKind::Room => "CR 709.5b (sum of both doors outside battlefield; unlocked doors only on battlefield per CR 709.5d)",
        SplitLayoutKind::Plain | SplitLayoutKind::Fuse | SplitLayoutKind::Aftermath => {
            "CR 709.4b (sum of all face mana values in all zones except the stack)"
        }
    }
}

// ---------------------------------------------------------------------------
// Shared Face & Identity Validators
// ---------------------------------------------------------------------------

fn validate_common_identity(
    schema_version: u16,
    oracle_id: &str,
    name: &str,
    op: &str,
    expected_op: &str,
    label: &str,
) -> LoweringResult<()> {
    require_schema_v6(schema_version, label)?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}.op must be {expected_op:?}, got {op:?}"
        )));
    }
    if oracle_id.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.oracle_id must be non-empty"
        )));
    }
    if name.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.name must be non-empty"
        )));
    }
    Ok(())
}

fn validate_faces_ordered(
    faces: &[SplitFaceSpec],
    min_faces: usize,
    max_faces: usize,
    combined_mv: u32,
    label: &str,
) -> LoweringResult<()> {
    if faces.len() < min_faces || faces.len() > max_faces {
        return Err(LoweringError::native(format!(
            "{label}.faces length must be in {min_faces}..={max_faces}, got {}",
            faces.len()
        )));
    }
    let mut seen_ids = BTreeSet::new();
    let mut sum_mv: u32 = 0;
    for (idx, face) in faces.iter().enumerate() {
        if face.face_index != idx {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].face_index must be {idx}, got {}",
                face.face_index
            )));
        }
        if face.face_id.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].face_id must be non-empty"
            )));
        }
        if !seen_ids.insert(face.face_id.as_str()) {
            return Err(LoweringError::native(format!(
                "{label}.faces contains duplicate face_id {:?}",
                face.face_id
            )));
        }
        if face.name.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].name must be non-empty"
            )));
        }
        if face.type_line.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].type_line must be non-empty"
            )));
        }
        sum_mv = sum_mv
            .checked_add(face.mana_value)
            .ok_or_else(|| LoweringError::native(format!("{label} combined mana value overflow")))?;
    }
    if sum_mv != combined_mv {
        return Err(LoweringError::native(format!(
            "{label}.combined_mana_value mismatch: declared {combined_mv}, sum of faces is {sum_mv}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Parsers & Validators
// ---------------------------------------------------------------------------

pub fn parse_split_plain_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SplitPlainSpec> {
    let label = "split_plain";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SPLIT_PLAIN_EXACT_KEYS, label)?;
    validate_nested_face_objects(map, label)?;
    let spec: SplitPlainSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} decode error: {err}")))?;
    validate_split_plain_spec(&spec)?;
    Ok(spec)
}

pub fn validate_split_plain_spec(spec: &SplitPlainSpec) -> LoweringResult<()> {
    let label = "split_plain";
    validate_common_identity(
        spec.schema_version,
        &spec.oracle_id,
        &spec.name,
        &spec.op,
        "split_plain",
        label,
    )?;
    validate_faces_ordered(
        &spec.faces,
        2,
        MAX_SPLIT_FACES,
        spec.combined_mana_value,
        label,
    )?;
    for (idx, face) in spec.faces.iter().enumerate() {
        if face.type_line.contains("Room") {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}] has Room subtype; use split_room"
            )));
        }
        if face.cast_zone != SplitCastZone::AnyLegalZone {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].cast_zone must be any_legal_zone"
            )));
        }
        if face.zone_exit != SplitZoneExit::Normal {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].zone_exit must be normal"
            )));
        }
    }
    Ok(())
}

pub fn parse_split_fuse_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SplitFuseSpec> {
    let label = "split_fuse";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SPLIT_FUSE_EXACT_KEYS, label)?;
    validate_nested_face_objects(map, label)?;
    let spec: SplitFuseSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} decode error: {err}")))?;
    validate_split_fuse_spec(&spec)?;
    Ok(spec)
}

pub fn validate_split_fuse_spec(spec: &SplitFuseSpec) -> LoweringResult<()> {
    let label = "split_fuse";
    validate_common_identity(
        spec.schema_version,
        &spec.oracle_id,
        &spec.name,
        &spec.op,
        "split_fuse",
        label,
    )?;
    if !spec.allow_fused_cast_from_hand_only {
        return Err(LoweringError::native(
            "split_fuse.allow_fused_cast_from_hand_only must be true (CR 702.102a)",
        ));
    }
    validate_faces_ordered(&spec.faces, 2, 2, spec.combined_mana_value, label)?;
    for (idx, face) in spec.faces.iter().enumerate() {
        if face.cast_zone != SplitCastZone::HandOnly {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].cast_zone must be hand_only (CR 702.102a)"
            )));
        }
        if face.zone_exit != SplitZoneExit::Normal {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].zone_exit must be normal"
            )));
        }
    }
    Ok(())
}

pub fn parse_split_aftermath_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SplitAftermathSpec> {
    let label = "split_aftermath";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SPLIT_AFTERMATH_EXACT_KEYS, label)?;
    validate_nested_face_objects(map, label)?;
    let spec: SplitAftermathSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} decode error: {err}")))?;
    validate_split_aftermath_spec(&spec)?;
    Ok(spec)
}

pub fn validate_split_aftermath_spec(spec: &SplitAftermathSpec) -> LoweringResult<()> {
    let label = "split_aftermath";
    validate_common_identity(
        spec.schema_version,
        &spec.oracle_id,
        &spec.name,
        &spec.op,
        "split_aftermath",
        label,
    )?;
    if spec.primary_face_index != 0 || spec.aftermath_face_index != 1 {
        return Err(LoweringError::native(
            "split_aftermath requires primary_face_index == 0 and aftermath_face_index == 1 (CR 702.127a)",
        ));
    }
    if !spec.exile_if_cast_from_graveyard {
        return Err(LoweringError::native(
            "split_aftermath.exile_if_cast_from_graveyard must be true (CR 702.127a)",
        ));
    }
    validate_faces_ordered(&spec.faces, 2, 2, spec.combined_mana_value, label)?;
    let primary = &spec.faces[0];
    let aftermath = &spec.faces[1];
    if primary.cast_zone != SplitCastZone::AnyLegalZone || primary.zone_exit != SplitZoneExit::Normal {
        return Err(LoweringError::native(
            "split_aftermath primary face must use any_legal_zone and normal zone_exit",
        ));
    }
    if aftermath.cast_zone != SplitCastZone::GraveyardOnly {
        return Err(LoweringError::native(
            "split_aftermath aftermath face must use graveyard_only cast_zone (CR 702.127a)",
        ));
    }
    if aftermath.zone_exit != SplitZoneExit::ExileOnAftermathResolve {
        return Err(LoweringError::native(
            "split_aftermath aftermath face must use exile_on_aftermath_resolve zone_exit (CR 702.127a)",
        ));
    }
    Ok(())
}

pub fn parse_split_room_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SplitRoomSpec> {
    let label = "split_room";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SPLIT_ROOM_EXACT_KEYS, label)?;
    validate_nested_face_objects(map, label)?;
    validate_nested_door_objects(map, label)?;
    let spec: SplitRoomSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} decode error: {err}")))?;
    validate_split_room_spec(&spec)?;
    Ok(spec)
}

pub fn validate_split_room_spec(spec: &SplitRoomSpec) -> LoweringResult<()> {
    let label = "split_room";
    validate_common_identity(
        spec.schema_version,
        &spec.oracle_id,
        &spec.name,
        &spec.op,
        "split_room",
        label,
    )?;
    if !spec.off_battlefield_uses_combined_mv {
        return Err(LoweringError::native(
            "split_room.off_battlefield_uses_combined_mv must be true (CR 709.5b)",
        ));
    }
    if !spec.battlefield_mv_from_unlocked_doors {
        return Err(LoweringError::native(
            "split_room.battlefield_mv_from_unlocked_doors must be true (CR 709.5d)",
        ));
    }
    validate_faces_ordered(&spec.faces, 2, 2, spec.combined_mana_value, label)?;
    if spec.doors.len() != 2 {
        return Err(LoweringError::native(format!(
            "split_room.doors length must be 2, got {}",
            spec.doors.len()
        )));
    }
    for idx in 0..2 {
        let face = &spec.faces[idx];
        let door = &spec.doors[idx];
        if !face.type_line.contains("Room") {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].type_line must contain \"Room\" (CR 709.5a)"
            )));
        }
        if face.cast_zone != SplitCastZone::HandCastUnlocksDoor {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].cast_zone must be hand_cast_unlocks_door (CR 709.5e)"
            )));
        }
        if face.zone_exit != SplitZoneExit::ClearUnlockedDoorsOnLeave {
            return Err(LoweringError::native(format!(
                "{label}.faces[{idx}].zone_exit must be clear_unlocked_doors_on_leave"
            )));
        }
        if door.face_index != face.face_index
            || door.face_id != face.face_id
            || door.name != face.name
            || door.mana_cost != face.mana_cost
            || door.mana_value != face.mana_value
        {
            return Err(LoweringError::native(format!(
                "{label}.doors[{idx}] must match faces[{idx}] identity and mana cost"
            )));
        }
    }
    Ok(())
}

pub fn validate_split_card_spec(spec: &SplitCardSpec) -> LoweringResult<()> {
    match spec {
        SplitCardSpec::Plain(inner) => validate_split_plain_spec(inner),
        SplitCardSpec::Fuse(inner) => validate_split_fuse_spec(inner),
        SplitCardSpec::Aftermath(inner) => validate_split_aftermath_spec(inner),
        SplitCardSpec::Room(inner) => validate_split_room_spec(inner),
    }
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests; zero-compile authored)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_face(
        idx: usize,
        face_id: &str,
        name: &str,
        mana_cost: &str,
        mana_value: u32,
        type_line: &str,
        cast_zone: &str,
        zone_exit: &str,
    ) -> Value {
        json!({
            "face_index": idx,
            "face_id": face_id,
            "name": name,
            "mana_cost": mana_cost,
            "mana_value": mana_value,
            "type_line": type_line,
            "cast_zone": cast_zone,
            "zone_exit": zone_exit,
            "oracle_text_hash": "0123456789abcdef"
        })
    }

    #[test]
    fn parses_and_validates_plain_split_two_and_five_faces() {
        let two_face = json!({
            "schema_version": 6,
            "op": "split_plain",
            "oracle_id": "oracle-assure-assemble",
            "name": "Assure // Assemble",
            "combined_mana_value": 8,
            "commander_legal": true,
            "faces": [
                sample_face(0, "left", "Assure", "{G/W}{G/W}", 2, "Instant", "any_legal_zone", "normal"),
                sample_face(1, "right", "Assemble", "{4}{G}{W}", 6, "Instant", "any_legal_zone", "normal")
            ]
        });
        let spec = parse_split_plain_spec(6, &two_face).expect("valid 2-face plain split");
        assert_eq!(spec.faces.len(), 2);
        assert_eq!(spec.combined_mana_value, 8);

        let five_face = json!({
            "schema_version": 6,
            "op": "split_plain",
            "oracle_id": "oracle-who-what-when-where-why",
            "name": "Who // What // When // Where // Why",
            "combined_mana_value": 12,
            "commander_legal": false,
            "faces": [
                sample_face(0, "f0", "Who", "{X}{W}", 1, "Instant", "any_legal_zone", "normal"),
                sample_face(1, "f1", "What", "{2}{R}", 3, "Instant", "any_legal_zone", "normal"),
                sample_face(2, "f2", "When", "{2}{U}", 3, "Instant", "any_legal_zone", "normal"),
                sample_face(3, "f3", "Where", "{3}{B}", 4, "Instant", "any_legal_zone", "normal"),
                sample_face(4, "f4", "Why", "{1}{G}", 1, "Instant", "any_legal_zone", "normal")
            ]
        });
        let five_spec = parse_split_plain_spec(6, &five_face).expect("valid 5-face plain split");
        assert_eq!(five_spec.faces.len(), 5);
    }

    #[test]
    fn parses_and_validates_fuse_spec_and_rejects_wrong_cast_zone() {
        let valid = json!({
            "schema_version": 6,
            "op": "split_fuse",
            "oracle_id": "oracle-breaking-entering",
            "name": "Breaking // Entering",
            "combined_mana_value": 8,
            "commander_legal": true,
            "allow_fused_cast_from_hand_only": true,
            "faces": [
                sample_face(0, "left", "Breaking", "{U}{B}", 2, "Sorcery", "hand_only", "normal"),
                sample_face(1, "right", "Entering", "{4}{B}{R}", 6, "Sorcery", "hand_only", "normal")
            ]
        });
        let spec = parse_split_fuse_spec(6, &valid).expect("valid fuse split");
        assert_eq!(
            SplitCardSpec::Fuse(spec).kind().cr_rule_ref(),
            "CR 702.102"
        );

        let bad_zone = json!({
            "schema_version": 6,
            "op": "split_fuse",
            "oracle_id": "oracle-breaking-entering",
            "name": "Breaking // Entering",
            "combined_mana_value": 8,
            "commander_legal": true,
            "allow_fused_cast_from_hand_only": true,
            "faces": [
                sample_face(0, "left", "Breaking", "{U}{B}", 2, "Sorcery", "any_legal_zone", "normal"),
                sample_face(1, "right", "Entering", "{4}{B}{R}", 6, "Sorcery", "hand_only", "normal")
            ]
        });
        assert!(parse_split_fuse_spec(6, &bad_zone).is_err());
    }

    #[test]
    fn parses_and_validates_aftermath_spec_and_enforces_cr702_127() {
        let valid = json!({
            "schema_version": 6,
            "op": "split_aftermath",
            "oracle_id": "oracle-heaven-earth",
            "name": "Heaven // Earth",
            "combined_mana_value": 3,
            "commander_legal": true,
            "primary_face_index": 0,
            "aftermath_face_index": 1,
            "exile_if_cast_from_graveyard": true,
            "faces": [
                sample_face(0, "front", "Heaven", "{X}{G}", 1, "Instant", "any_legal_zone", "normal"),
                sample_face(1, "aftermath", "Earth", "{X}{R}{R}", 2, "Sorcery", "graveyard_only", "exile_on_aftermath_resolve")
            ]
        });
        let spec = parse_split_aftermath_spec(6, &valid).expect("valid aftermath split");
        assert_eq!(spec.aftermath_face_index, 1);

        let bad_exit = json!({
            "schema_version": 6,
            "op": "split_aftermath",
            "oracle_id": "oracle-heaven-earth",
            "name": "Heaven // Earth",
            "combined_mana_value": 3,
            "commander_legal": true,
            "primary_face_index": 0,
            "aftermath_face_index": 1,
            "exile_if_cast_from_graveyard": true,
            "faces": [
                sample_face(0, "front", "Heaven", "{X}{G}", 1, "Instant", "any_legal_zone", "normal"),
                sample_face(1, "aftermath", "Earth", "{X}{R}{R}", 2, "Sorcery", "graveyard_only", "normal")
            ]
        });
        assert!(parse_split_aftermath_spec(6, &bad_exit).is_err());
    }

    #[test]
    fn parses_and_validates_room_spec_and_door_invariants() {
        let valid = json!({
            "schema_version": 6,
            "op": "split_room",
            "oracle_id": "oracle-cramped-vents-access-maze",
            "name": "Cramped Vents // Access Maze",
            "combined_mana_value": 11,
            "commander_legal": true,
            "off_battlefield_uses_combined_mv": true,
            "battlefield_mv_from_unlocked_doors": true,
            "faces": [
                sample_face(0, "door_0", "Cramped Vents", "{3}{B}", 4, "Enchantment — Room", "hand_cast_unlocks_door", "clear_unlocked_doors_on_leave"),
                sample_face(1, "door_1", "Access Maze", "{5}{B}{B}", 7, "Enchantment — Room", "hand_cast_unlocks_door", "clear_unlocked_doors_on_leave")
            ],
            "doors": [
                {
                    "face_index": 0,
                    "face_id": "door_0",
                    "name": "Cramped Vents",
                    "mana_cost": "{3}{B}",
                    "mana_value": 4,
                    "unlock_trigger_present": true,
                    "initially_unlocked_when_cast": true,
                    "unlock_method": "cast_half"
                },
                {
                    "face_index": 1,
                    "face_id": "door_1",
                    "name": "Access Maze",
                    "mana_cost": "{5}{B}{B}",
                    "mana_value": 7,
                    "unlock_trigger_present": false,
                    "initially_unlocked_when_cast": false,
                    "unlock_method": "special_action_pay_door_cost"
                }
            ]
        });
        let spec = parse_split_room_spec(6, &valid).expect("valid room split");
        assert_eq!(spec.doors.len(), 2);
        assert!(off_stack_mana_value_rule(SplitLayoutKind::Room).contains("CR 709.5b"));

        let mut bad_type = valid.clone();
        bad_type["faces"][0]["type_line"] = json!("Enchantment");
        assert!(parse_split_room_spec(6, &bad_type).is_err());
    }

    #[test]
    fn rejects_schema_below_v6_and_unknown_or_missing_keys() {
        let valid = json!({
            "schema_version": 6,
            "op": "split_plain",
            "oracle_id": "oracle-integrity-intervention",
            "name": "Integrity // Intervention",
            "combined_mana_value": 5,
            "commander_legal": true,
            "faces": [
                sample_face(0, "left", "Integrity", "{R/W}", 1, "Instant", "any_legal_zone", "normal"),
                sample_face(1, "right", "Intervention", "{2}{R}{W}", 4, "Instant", "any_legal_zone", "normal")
            ]
        });
        assert!(parse_split_plain_spec(5, &valid).is_err());

        let mut extra = valid.clone();
        extra["unexpected"] = json!(true);
        assert!(parse_split_plain_spec(6, &extra).is_err());

        let mut missing = valid;
        missing.as_object_mut().expect("object").remove("combined_mana_value");
        assert!(parse_split_plain_spec(6, &missing).is_err());
    }
}
