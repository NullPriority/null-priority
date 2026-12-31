//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_card_level_e;` alongside `w8_layout_specs` and `transform_layouts`.
//!   - Dispatch `modal_dfc`, `meld`, `flip`, `class`, `case`, `leveler`, and `prototype`
//!     specs through `w8_card_level_e::parse_card_level_layout_e_spec(value)` and
//!     `w8_card_level_e::validate_card_level_layout_e_spec(&spec)` when
//!     `schema_version >= 6` before lowering per-face abilities.
//! - `rust/rules-runtime/src/game/artifacts/`:
//!   - Admit `MeldRole::Result` derivative definitions (7 blocked_native cards:
//!     `Brisela, Voice of Nightmares`, `Chittering Host`, `Hanweir, the Writhing Township`,
//!     `Mishra, Lost to Phyrexia`, `Ragnarok, Divine Deliverance`, `Titania, Gaea Incarnate`,
//!     `Urza, Planeswalker`) into the derivative catalog.
//!   - Add `CardLevelLayout::Class { levels }`, `CardLevelLayout::Case { to_solve, solved }`,
//!     `CardLevelLayout::Leveler { level_up_cost, bands }`, and
//!     `CardLevelLayout::Prototype { mana_cost, power, toughness, colors }` metadata structs.
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Apply CR 712.8e / CR 710.1a front-face mana value derivation for `flip` back faces.
//!   - Apply CR 702.160a cast-as-prototype color/mana-cost/power/toughness overrides on stack
//!     and battlefield while preserving printed abilities and types.
//!   - Apply CR 702.87a level-counter band overrides for `leveler` creatures.
//! - `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!   - Expose both printed faces of `modal_dfc` (99 blocked_native / 98 CL) as mutually
//!     exclusive cast/play paths preserving printed face order.
//!   - Expose optional `Prototype` alternative cast path (21 blocked_native / 19 CL) and
//!     sorcery-speed `Level up` activation (14 blocked_native / 14 CL).
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Clear battlefield-scoped `class_level`, `case_solved`, `level_counters`, `flipped`,
//!     `cast_as_prototype`, and `melded_pair` state on zone departure.
//!
//! Wave 8Q ZERO-COMPILE card-level-native layout specification module mined from ALL
//! `blocked_native` records in `np_project_v6_wave7_final/results.jsonl` joined with
//! `corpus_enriched_jsonl` across 7 layouts (221 total blocked_native, 208 commander_legal,
//! 203 `card_level_native`):
//!
//! - `modal_dfc` (99 blocked_native / 98 CL / 99 card_level_native): 2 `printed.faces`,
//!   2 `program.faces`. Top pairs: Instant//Land (19), Legendary Creature//Legendary
//!   Creature (16), Sorcery//Land (16), Creature//Land (13), Land//Land (10).
//! - `meld` (11 blocked_native / 11 CL / 7 card_level_native, 4 solo_native): 7 meld
//!   result definitions needing derivative catalog admission + 4 meld components.
//! - `flip` (26 blocked_native / 19 CL / 26 card_level_native): 2 `printed.faces`,
//!   2 `program.faces`. Pairs: Creature//Legendary Creature (15), Token Enchantment
//!   (5), Legendary Creature//Legendary Enchantment (5), Enchantment//Creature (1).
//! - `class` (35 blocked_native / 34 CL / 35 card_level_native): Enchantment — Class,
//!   all 35 carry exactly 2 progressive level headers (`Level 2` and `Level 3`).
//! - `case` (15 blocked_native / 13 CL / 15 card_level_native): Enchantment — Case,
//!   all 15 carry both `To solve —` and `Solved —` clauses.
//! - `leveler` (14 blocked_native / 14 CL / 9 shared_native, 5 solo_native): all 14
//!   carry `Level up {cost}` and 2 level bands (`LEVEL A-B` and `LEVEL C+`).
//! - `prototype` (21 blocked_native / 19 CL / 21 card_level_native): all 21 carry
//!   `Prototype {cost} — P/T` alternate-characteristic line.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::fmt;

/// Minimum supported schema version for all Wave 8Q card-level layout specs.
pub const MIN_W8_CARD_LEVEL_E_SCHEMA_VERSION: u16 = 6;

const MODAL_DFC_EXACT_KEYS: &[&str] = &["faces", "layout", "oracle_id", "schema_version"];
const MODAL_DFC_FACE_EXACT_KEYS: &[&str] = &[
    "colors",
    "face_index",
    "mana_cost",
    "name",
    "oracle_text",
    "power",
    "toughness",
    "type_line",
];

const MELD_EXACT_KEYS: &[&str] = &[
    "layout",
    "oracle_id",
    "partner_or_result_names",
    "requires_derivative_catalog",
    "role",
    "schema_version",
    "type_line",
];

const FLIP_EXACT_KEYS: &[&str] = &["faces", "layout", "oracle_id", "schema_version"];
const FLIP_FACE_EXACT_KEYS: &[&str] = &[
    "face_index",
    "mana_cost",
    "name",
    "oracle_text",
    "power",
    "toughness",
    "type_line",
];

const CLASS_EXACT_KEYS: &[&str] = &[
    "layout",
    "level_1_text",
    "levels",
    "oracle_id",
    "schema_version",
];
const CLASS_LEVEL_EXACT_KEYS: &[&str] = &["ability_text", "cost", "level"];

const CASE_EXACT_KEYS: &[&str] = &[
    "layout",
    "oracle_id",
    "schema_version",
    "solved_text",
    "to_solve_text",
];

const LEVELER_EXACT_KEYS: &[&str] = &[
    "bands",
    "layout",
    "level_up_cost",
    "oracle_id",
    "schema_version",
];
const LEVEL_BAND_EXACT_KEYS: &[&str] = &["ability_text", "max_level", "min_level", "power", "toughness"];

const PROTOTYPE_EXACT_KEYS: &[&str] = &[
    "layout",
    "oracle_id",
    "prototype_colors",
    "prototype_mana_cost",
    "prototype_power",
    "prototype_toughness",
    "schema_version",
];

/// Typed validation error returned by Wave 8Q card-level layout spec parsers.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CardLevelLayoutEError {
    pub message: String,
}

impl CardLevelLayoutEError {
    fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for CardLevelLayoutEError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for CardLevelLayoutEError {}

pub type LayoutEResult<T> = Result<T, CardLevelLayoutEError>;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LayoutEResult<()> {
    if schema_version < MIN_W8_CARD_LEVEL_E_SCHEMA_VERSION {
        return Err(CardLevelLayoutEError::new(format!(
            "{label} requires schema_version >= {MIN_W8_CARD_LEVEL_E_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LayoutEResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| CardLevelLayoutEError::new(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(CardLevelLayoutEError::new(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(map)
}

fn require_non_empty(raw: &str, label: &str) -> LayoutEResult<()> {
    if raw.trim().is_empty() {
        return Err(CardLevelLayoutEError::new(format!("{label} must be non-empty")));
    }
    Ok(())
}

fn require_layout_tag(actual: &str, expected: &str, label: &str) -> LayoutEResult<()> {
    if actual != expected {
        return Err(CardLevelLayoutEError::new(format!(
            "{label} requires layout \"{expected}\", got \"{actual}\""
        )));
    }
    Ok(())
}

/// One printed face of a `modal_dfc` card (CR 712.4).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModalDfcFaceSpec {
    pub face_index: u8,
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub colors: Vec<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub oracle_text: String,
}

/// Complete specification for a `modal_dfc` card (99 blocked_native / 98 CL).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModalDfcSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub faces: Vec<ModalDfcFaceSpec>,
}

/// Role of a card in a meld pair/result (CR 712.4, CR 701.42).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MeldRole {
    Component,
    Result,
}

/// Complete specification for a `meld` card (11 blocked_native / 11 CL).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MeldSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub role: MeldRole,
    pub type_line: String,
    pub partner_or_result_names: Vec<String>,
    pub requires_derivative_catalog: bool,
}

/// One printed face of a `flip` card (CR 710).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FlipFaceSpec {
    pub face_index: u8,
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub oracle_text: String,
}

/// Complete specification for a `flip` card (26 blocked_native / 19 CL).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FlipSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub faces: Vec<FlipFaceSpec>,
}

/// A single level step (Level 2 or Level 3) on an `Enchantment — Class` card (CR 716).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassLevelSpec {
    pub level: u8,
    pub cost: String,
    pub ability_text: String,
}

/// Complete specification for a `class` card (35 blocked_native / 34 CL).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub level_1_text: String,
    pub levels: Vec<ClassLevelSpec>,
}

/// Complete specification for a `case` card (15 blocked_native / 13 CL, CR 719).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CaseSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub to_solve_text: String,
    pub solved_text: String,
}

/// One level-counter band (`LEVEL A-B` or `LEVEL C+`) on a `leveler` creature (CR 711).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelBandSpec {
    pub min_level: u8,
    pub max_level: Option<u8>,
    pub power: String,
    pub toughness: String,
    pub ability_text: String,
}

/// Complete specification for a `leveler` card (14 blocked_native / 14 CL).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelerSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub level_up_cost: String,
    pub bands: Vec<LevelBandSpec>,
}

/// Complete specification for a `prototype` artifact creature (21 blocked_native / 19 CL, CR 702.160).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrototypeSpec {
    pub schema_version: u16,
    pub layout: String,
    pub oracle_id: String,
    pub prototype_mana_cost: String,
    pub prototype_colors: Vec<String>,
    pub prototype_power: String,
    pub prototype_toughness: String,
}

/// Unified typed envelope for all 7 Wave 8Q card-level layouts.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "layout", rename_all = "snake_case")]
pub enum CardLevelLayoutESpec {
    ModalDfc(ModalDfcSpec),
    Meld(MeldSpec),
    Flip(FlipSpec),
    Class(ClassSpec),
    Case(CaseSpec),
    Leveler(LevelerSpec),
    Prototype(PrototypeSpec),
}

pub fn validate_modal_dfc_spec(spec: &ModalDfcSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "modal_dfc")?;
    require_layout_tag(&spec.layout, "modal_dfc", "modal_dfc")?;
    require_non_empty(&spec.oracle_id, "modal_dfc.oracle_id")?;
    if spec.faces.len() != 2 {
        return Err(CardLevelLayoutEError::new(format!(
            "modal_dfc requires exactly 2 faces, got {}",
            spec.faces.len()
        )));
    }
    for (idx, face) in spec.faces.iter().enumerate() {
        if face.face_index as usize != idx {
            return Err(CardLevelLayoutEError::new(format!(
                "modal_dfc.faces[{idx}].face_index must equal {idx}, got {}",
                face.face_index
            )));
        }
        require_non_empty(&face.name, "modal_dfc.face.name")?;
        require_non_empty(&face.type_line, "modal_dfc.face.type_line")?;
    }
    Ok(())
}

pub fn validate_meld_spec(spec: &MeldSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "meld")?;
    require_layout_tag(&spec.layout, "meld", "meld")?;
    require_non_empty(&spec.oracle_id, "meld.oracle_id")?;
    require_non_empty(&spec.type_line, "meld.type_line")?;
    if spec.role == MeldRole::Result && !spec.requires_derivative_catalog {
        return Err(CardLevelLayoutEError::new(
            "meld result cards must set requires_derivative_catalog = true",
        ));
    }
    if spec.partner_or_result_names.is_empty() {
        return Err(CardLevelLayoutEError::new(
            "meld.partner_or_result_names must be non-empty",
        ));
    }
    for name in &spec.partner_or_result_names {
        require_non_empty(name, "meld.partner_or_result_names[]")?;
    }
    Ok(())
}

pub fn validate_flip_spec(spec: &FlipSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "flip")?;
    require_layout_tag(&spec.layout, "flip", "flip")?;
    require_non_empty(&spec.oracle_id, "flip.oracle_id")?;
    if spec.faces.len() != 2 {
        return Err(CardLevelLayoutEError::new(format!(
            "flip requires exactly 2 faces, got {}",
            spec.faces.len()
        )));
    }
    for (idx, face) in spec.faces.iter().enumerate() {
        if face.face_index as usize != idx {
            return Err(CardLevelLayoutEError::new(format!(
                "flip.faces[{idx}].face_index must equal {idx}, got {}",
                face.face_index
            )));
        }
        require_non_empty(&face.name, "flip.face.name")?;
        require_non_empty(&face.type_line, "flip.face.type_line")?;
    }
    Ok(())
}

pub fn validate_class_spec(spec: &ClassSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "class")?;
    require_layout_tag(&spec.layout, "class", "class")?;
    require_non_empty(&spec.oracle_id, "class.oracle_id")?;
    require_non_empty(&spec.level_1_text, "class.level_1_text")?;
    if spec.levels.len() != 2 {
        return Err(CardLevelLayoutEError::new(format!(
            "class requires exactly 2 progressive levels (Level 2 and Level 3), got {}",
            spec.levels.len()
        )));
    }
    for (idx, step) in spec.levels.iter().enumerate() {
        let expected_level = (idx + 2) as u8;
        if step.level != expected_level {
            return Err(CardLevelLayoutEError::new(format!(
                "class.levels[{idx}].level must be {expected_level}, got {}",
                step.level
            )));
        }
        require_non_empty(&step.cost, "class.level.cost")?;
        require_non_empty(&step.ability_text, "class.level.ability_text")?;
    }
    Ok(())
}

pub fn validate_case_spec(spec: &CaseSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "case")?;
    require_layout_tag(&spec.layout, "case", "case")?;
    require_non_empty(&spec.oracle_id, "case.oracle_id")?;
    require_non_empty(&spec.to_solve_text, "case.to_solve_text")?;
    require_non_empty(&spec.solved_text, "case.solved_text")?;
    Ok(())
}

pub fn validate_leveler_spec(spec: &LevelerSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "leveler")?;
    require_layout_tag(&spec.layout, "leveler", "leveler")?;
    require_non_empty(&spec.oracle_id, "leveler.oracle_id")?;
    require_non_empty(&spec.level_up_cost, "leveler.level_up_cost")?;
    if spec.bands.len() != 2 {
        return Err(CardLevelLayoutEError::new(format!(
            "leveler requires exactly 2 level bands, got {}",
            spec.bands.len()
        )));
    }
    let first = &spec.bands[0];
    let second = &spec.bands[1];
    let first_max = first.max_level.ok_or_else(|| {
        CardLevelLayoutEError::new("leveler.bands[0].max_level must be bounded")
    })?;
    if first.min_level == 0 || first_max < first.min_level {
        return Err(CardLevelLayoutEError::new(
            "leveler.bands[0] must satisfy 1 <= min_level <= max_level",
        ));
    }
    if second.max_level.is_some() {
        return Err(CardLevelLayoutEError::new(
            "leveler.bands[1].max_level must be None (open-ended LEVEL C+)",
        ));
    }
    if second.min_level != first_max.saturating_add(1) {
        return Err(CardLevelLayoutEError::new(
            "leveler.bands[1].min_level must immediately follow bands[0].max_level",
        ));
    }
    for band in &spec.bands {
        require_non_empty(&band.power, "leveler.band.power")?;
        require_non_empty(&band.toughness, "leveler.band.toughness")?;
    }
    Ok(())
}

pub fn validate_prototype_spec(spec: &PrototypeSpec) -> LayoutEResult<()> {
    require_schema_v6(spec.schema_version, "prototype")?;
    require_layout_tag(&spec.layout, "prototype", "prototype")?;
    require_non_empty(&spec.oracle_id, "prototype.oracle_id")?;
    require_non_empty(&spec.prototype_mana_cost, "prototype.prototype_mana_cost")?;
    require_non_empty(&spec.prototype_power, "prototype.prototype_power")?;
    require_non_empty(&spec.prototype_toughness, "prototype.prototype_toughness")?;
    if spec.prototype_colors.is_empty() {
        return Err(CardLevelLayoutEError::new(
            "prototype.prototype_colors must be non-empty",
        ));
    }
    Ok(())
}

pub fn parse_modal_dfc_spec(value: &Value) -> LayoutEResult<ModalDfcSpec> {
    let map = expect_exact_object(value, MODAL_DFC_EXACT_KEYS, "modal_dfc")?;
    let faces = map
        .get("faces")
        .and_then(Value::as_array)
        .ok_or_else(|| CardLevelLayoutEError::new("modal_dfc.faces must be an array"))?;
    for (idx, face) in faces.iter().enumerate() {
        expect_exact_object(face, MODAL_DFC_FACE_EXACT_KEYS, &format!("modal_dfc.faces[{idx}]"))?;
    }
    let spec: ModalDfcSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("modal_dfc decode failed: {err}")))?;
    validate_modal_dfc_spec(&spec)?;
    Ok(spec)
}

pub fn parse_meld_spec(value: &Value) -> LayoutEResult<MeldSpec> {
    expect_exact_object(value, MELD_EXACT_KEYS, "meld")?;
    let spec: MeldSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("meld decode failed: {err}")))?;
    validate_meld_spec(&spec)?;
    Ok(spec)
}

pub fn parse_flip_spec(value: &Value) -> LayoutEResult<FlipSpec> {
    let map = expect_exact_object(value, FLIP_EXACT_KEYS, "flip")?;
    let faces = map
        .get("faces")
        .and_then(Value::as_array)
        .ok_or_else(|| CardLevelLayoutEError::new("flip.faces must be an array"))?;
    for (idx, face) in faces.iter().enumerate() {
        expect_exact_object(face, FLIP_FACE_EXACT_KEYS, &format!("flip.faces[{idx}]"))?;
    }
    let spec: FlipSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("flip decode failed: {err}")))?;
    validate_flip_spec(&spec)?;
    Ok(spec)
}

pub fn parse_class_spec(value: &Value) -> LayoutEResult<ClassSpec> {
    let map = expect_exact_object(value, CLASS_EXACT_KEYS, "class")?;
    let levels = map
        .get("levels")
        .and_then(Value::as_array)
        .ok_or_else(|| CardLevelLayoutEError::new("class.levels must be an array"))?;
    for (idx, step) in levels.iter().enumerate() {
        expect_exact_object(step, CLASS_LEVEL_EXACT_KEYS, &format!("class.levels[{idx}]"))?;
    }
    let spec: ClassSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("class decode failed: {err}")))?;
    validate_class_spec(&spec)?;
    Ok(spec)
}

pub fn parse_case_spec(value: &Value) -> LayoutEResult<CaseSpec> {
    expect_exact_object(value, CASE_EXACT_KEYS, "case")?;
    let spec: CaseSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("case decode failed: {err}")))?;
    validate_case_spec(&spec)?;
    Ok(spec)
}

pub fn parse_leveler_spec(value: &Value) -> LayoutEResult<LevelerSpec> {
    let map = expect_exact_object(value, LEVELER_EXACT_KEYS, "leveler")?;
    let bands = map
        .get("bands")
        .and_then(Value::as_array)
        .ok_or_else(|| CardLevelLayoutEError::new("leveler.bands must be an array"))?;
    for (idx, band) in bands.iter().enumerate() {
        expect_exact_object(band, LEVEL_BAND_EXACT_KEYS, &format!("leveler.bands[{idx}]"))?;
    }
    let spec: LevelerSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("leveler decode failed: {err}")))?;
    validate_leveler_spec(&spec)?;
    Ok(spec)
}

pub fn parse_prototype_spec(value: &Value) -> LayoutEResult<PrototypeSpec> {
    expect_exact_object(value, PROTOTYPE_EXACT_KEYS, "prototype")?;
    let spec: PrototypeSpec = serde_json::from_value(value.clone())
        .map_err(|err| CardLevelLayoutEError::new(format!("prototype decode failed: {err}")))?;
    validate_prototype_spec(&spec)?;
    Ok(spec)
}

pub fn parse_card_level_layout_e_spec(value: &Value) -> LayoutEResult<CardLevelLayoutESpec> {
    let layout = value
        .get("layout")
        .and_then(Value::as_str)
        .ok_or_else(|| CardLevelLayoutEError::new("layout tag must be a string"))?;
    match layout {
        "modal_dfc" => parse_modal_dfc_spec(value).map(CardLevelLayoutESpec::ModalDfc),
        "meld" => parse_meld_spec(value).map(CardLevelLayoutESpec::Meld),
        "flip" => parse_flip_spec(value).map(CardLevelLayoutESpec::Flip),
        "class" => parse_class_spec(value).map(CardLevelLayoutESpec::Class),
        "case" => parse_case_spec(value).map(CardLevelLayoutESpec::Case),
        "leveler" => parse_leveler_spec(value).map(CardLevelLayoutESpec::Leveler),
        "prototype" => parse_prototype_spec(value).map(CardLevelLayoutESpec::Prototype),
        other => Err(CardLevelLayoutEError::new(format!(
            "unsupported card_level_e layout \"{other}\""
        ))),
    }
}

pub fn validate_card_level_layout_e_spec(spec: &CardLevelLayoutESpec) -> LayoutEResult<()> {
    match spec {
        CardLevelLayoutESpec::ModalDfc(inner) => validate_modal_dfc_spec(inner),
        CardLevelLayoutESpec::Meld(inner) => validate_meld_spec(inner),
        CardLevelLayoutESpec::Flip(inner) => validate_flip_spec(inner),
        CardLevelLayoutESpec::Class(inner) => validate_class_spec(inner),
        CardLevelLayoutESpec::Case(inner) => validate_case_spec(inner),
        CardLevelLayoutESpec::Leveler(inner) => validate_leveler_spec(inner),
        CardLevelLayoutESpec::Prototype(inner) => validate_prototype_spec(inner),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn modal_dfc_and_flip_require_two_ordered_faces_and_v6() {
        let valid_mdfc = json!({
            "schema_version": 6,
            "layout": "modal_dfc",
            "oracle_id": "test-mdfc",
            "faces": [
                {
                    "face_index": 0,
                    "name": "Front Spell",
                    "type_line": "Instant",
                    "mana_cost": "{1}{U}",
                    "colors": ["U"],
                    "power": null,
                    "toughness": null,
                    "oracle_text": "Draw a card."
                },
                {
                    "face_index": 1,
                    "name": "Back Land",
                    "type_line": "Land",
                    "mana_cost": null,
                    "colors": [],
                    "power": null,
                    "toughness": null,
                    "oracle_text": "{T}: Add {U}."
                }
            ]
        });
        assert!(parse_modal_dfc_spec(&valid_mdfc).is_ok());

        let old_schema = json!({
            "schema_version": 5,
            "layout": "flip",
            "oracle_id": "test-flip",
            "faces": [
                {
                    "face_index": 0,
                    "name": "Unflipped",
                    "type_line": "Creature — Human",
                    "mana_cost": "{1}{W}",
                    "power": "2",
                    "toughness": "2",
                    "oracle_text": "Flip."
                },
                {
                    "face_index": 1,
                    "name": "Flipped",
                    "type_line": "Legendary Creature — Human",
                    "mana_cost": null,
                    "power": "3",
                    "toughness": "3",
                    "oracle_text": "Vigilance"
                }
            ]
        });
        assert!(parse_flip_spec(&old_schema).is_err());
    }

    #[test]
    fn meld_result_requires_derivative_catalog_flag() {
        let bad = json!({
            "schema_version": 6,
            "layout": "meld",
            "oracle_id": "brisela-test",
            "role": "result",
            "type_line": "Legendary Creature — Eldrazi Angel",
            "partner_or_result_names": ["Bruna, the Fading Light", "Gisela, the Broken Blade"],
            "requires_derivative_catalog": false
        });
        assert!(parse_meld_spec(&bad).is_err());

        let ok = json!({
            "schema_version": 6,
            "layout": "meld",
            "oracle_id": "brisela-test",
            "role": "result",
            "type_line": "Legendary Creature — Eldrazi Angel",
            "partner_or_result_names": ["Bruna, the Fading Light", "Gisela, the Broken Blade"],
            "requires_derivative_catalog": true
        });
        assert!(parse_meld_spec(&ok).is_ok());
    }

    #[test]
    fn class_enforces_progressive_level_two_and_three() {
        let ok = json!({
            "schema_version": 6,
            "layout": "class",
            "oracle_id": "stormchasers-talent",
            "level_1_text": "When this Class enters, create a 1/1 blue Otter creature token with prowess.",
            "levels": [
                { "level": 2, "cost": "{3}{U}", "ability_text": "Return target instant or sorcery card from your graveyard to your hand." },
                { "level": 3, "cost": "{5}{U}", "ability_text": "Whenever you cast an instant or sorcery spell, create a 1/1 blue Otter creature token with prowess." }
            ]
        });
        assert!(parse_class_spec(&ok).is_ok());

        let wrong_order = json!({
            "schema_version": 6,
            "layout": "class",
            "oracle_id": "bad-class",
            "level_1_text": "Level 1.",
            "levels": [
                { "level": 3, "cost": "{3}{U}", "ability_text": "Wrong." },
                { "level": 2, "cost": "{5}{U}", "ability_text": "Wrong." }
            ]
        });
        assert!(parse_class_spec(&wrong_order).is_err());
    }

    #[test]
    fn case_and_prototype_reject_unknown_fields() {
        let case_ok = json!({
            "schema_version": 6,
            "layout": "case",
            "oracle_id": "case-uneaten-feast",
            "to_solve_text": "To solve — You've gained 5 or more life this turn.",
            "solved_text": "Solved — Sacrifice this Case: Cast creature cards from your graveyard until end of turn."
        });
        assert!(parse_case_spec(&case_ok).is_ok());

        let proto_extra = json!({
            "schema_version": 6,
            "layout": "prototype",
            "oracle_id": "goring-warplow",
            "prototype_mana_cost": "{1}{B}",
            "prototype_colors": ["B"],
            "prototype_power": "1",
            "prototype_toughness": "1",
            "extra": true
        });
        assert!(parse_prototype_spec(&proto_extra).is_err());
    }

    #[test]
    fn leveler_validates_contiguous_bands_and_open_ended_top() {
        let ok = json!({
            "schema_version": 6,
            "layout": "leveler",
            "oracle_id": "student-of-warfare",
            "level_up_cost": "{W}",
            "bands": [
                { "min_level": 2, "max_level": 6, "power": "3", "toughness": "3", "ability_text": "First strike" },
                { "min_level": 7, "max_level": null, "power": "4", "toughness": "4", "ability_text": "Double strike" }
            ]
        });
        assert!(parse_leveler_spec(&ok).is_ok());

        let gap = json!({
            "schema_version": 6,
            "layout": "leveler",
            "oracle_id": "student-of-warfare",
            "level_up_cost": "{W}",
            "bands": [
                { "min_level": 2, "max_level": 5, "power": "3", "toughness": "3", "ability_text": "First strike" },
                { "min_level": 7, "max_level": null, "power": "4", "toughness": "4", "ability_text": "Double strike" }
            ]
        });
        assert!(parse_leveler_spec(&gap).is_err());
    }
}
