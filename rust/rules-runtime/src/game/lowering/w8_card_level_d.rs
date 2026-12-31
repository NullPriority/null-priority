//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile card-level-native layout specification module
//! covering ALL `adventure`, `omen`, and `prepare` `blocked_native` cards mined
//! from `np_project_v6_wave7_final/results.jsonl` joined with
//! `corpus_enriched_jsonl` (see `w8_reports/w8q_09_card_level_d.json`).
//!
//! Mined corpus coverage (240 unique `blocked_native` cards, 100% `card_level_native`):
//! - `adventure` (excluding `Omen` subtype): 151 cards (138 CL, 13 non-CL)
//!   - 150 with secondary subtype `Adventure`, 1 non-CL with `Vengeance`
//!     (`Hela, Mistress of Darkness // Dark Tutor`).
//!   - 6 `Land — Town` primary-face adventures (5 CL + 1 non-CL) with empty
//!     primary `mana_cost`.
//!   - 1 card with `color_indicator` on primary face
//!     (`Keeper of the Crown // Coronation of the Wilds`).
//!   - 1 `Sorcery // Sorcery — Adventure` card
//!     (`Twice Upon a Time // Unlikely Meeting`).
//!   - Wave 7 `card_issue` breakdown across `layout == "adventure"` (167 total):
//!     139 unlowered secondary-face ability, 28 unlowered oracle text.
//! - `omen` (`layout == "adventure"` with secondary subtype `Omen`): 16 cards
//!   (13 CL, 3 non-CL); 11 `Creature // Sorcery`, 5 `Creature // Instant`.
//! - `prepare` (`layout == "prepare"`): 73 cards (67 CL, 6 non-CL); 54
//!   `Creature // Sorcery`, 11 `Creature // Instant`, 7 `Legendary Creature // Sorcery`,
//!   1 `Legendary Creature // Instant`.
//!   - Wave 7 `card_issue`: all 73 fail closed on unsupported printed layout `"prepare"`.
//!
//! Critical structural invariant mined from `corpus_enriched_jsonl`:
//! - `program.faces` ordering does NOT reliably match `printed.faces` ordering:
//!   - `adventure` (167): 86 aligned, 81 reversed.
//!   - `prepare` (73): 37 aligned, 36 reversed.
//!   Callers MUST match `program.faces` to `printed.faces` by `name`, never by index.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    - Add `pub mod w8_card_level_d;` alongside `w8_layout_specs`.
//!    - When `ctx.schema_version >= 6` and `record.layout` is `"adventure"` or
//!      `"prepare"`, validate card-level layout metadata via
//!      `super::w8_card_level_d::parse_cr715_card_spec(ctx.schema_version, node)`.
//! 2. `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!    - Gate Adventure casting by `Cr715SecondaryResolution::ExileOnAdventure` (CR 715.3d).
//!    - Gate Omen casting by `Cr715SecondaryResolution::ShuffleIntoLibrary`.
//!    - Gate Prepare casting by `Cr715SecondaryResolution::ResolvePreparedCopy`.
//! 3. `rust/rules-runtime/src/game/layers/facts.rs`:
//!    - Enforce `Cr715OffStackMode::PrimaryCharacteristicsOnly` (CR 715.4) in all
//!      zones except the stack while cast as the secondary face.
//! 4. `rust/rules-runtime/src/game/events/zone.rs`:
//!    - Clear `cast_as_secondary` and `prepared` flags on zone departure via
//!      `validate_cr715_zone_transition`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_CARD_LEVEL_D_SCHEMA_VERSION: u16 = 6;

const PRINTED_OBJECT_EXACT_KEYS: &[&str] = &[
    "color_identity",
    "colors",
    "defense",
    "faces",
    "keywords",
    "layout",
    "loyalty",
    "mana_cost",
    "mana_value",
    "power",
    "produced_mana",
    "toughness",
    "type_line",
];

const PRINTED_FACE_BASE_KEYS: &[&str] = &[
    "defense",
    "loyalty",
    "mana_cost",
    "name",
    "oracle_text",
    "power",
    "toughness",
    "type_line",
];

const PRINTED_FACE_WITH_COLOR_INDICATOR_KEYS: &[&str] = &[
    "color_indicator",
    "defense",
    "loyalty",
    "mana_cost",
    "name",
    "oracle_text",
    "power",
    "toughness",
    "type_line",
];

const PROGRAM_FACE_EXACT_KEYS: &[&str] = &["face_id", "name", "oracle_text_hash", "type_line"];

const CARD_PAYLOAD_EXACT_KEYS: &[&str] = &["printed", "program_faces"];

const ZONE_TRANSITION_EXACT_KEYS: &[&str] = &[
    "cast_as_secondary",
    "clears_on_departure",
    "layout_kind",
    "prepared",
    "zone_from",
    "zone_to",
];

/// Local strict 2-arg exact-key check against a JSON object map.
fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    if obj.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| obj.contains_key(*key))
}

fn ensure_min_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_CARD_LEVEL_D_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_CARD_LEVEL_D_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let obj = require_object(value, label)?;
    if !has_exact_keys(obj, expected) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(obj)
}

fn require_printed_face_object<'a>(
    value: &'a Value,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let obj = require_object(value, label)?;
    if has_exact_keys(obj, PRINTED_FACE_BASE_KEYS)
        || has_exact_keys(obj, PRINTED_FACE_WITH_COLOR_INDICATOR_KEYS)
    {
        return Ok(obj);
    }
    let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
    got.sort_unstable();
    Err(LoweringError::native(format!(
        "{label} has unexpected printed face keys: got {got:?}"
    )))
}

fn extract_subtype_segment(type_line: &str) -> Option<&str> {
    type_line.split_once('—').map(|(_, rhs)| rhs.trim())
}

fn has_subtype_token(type_line: &str, target: &str) -> bool {
    extract_subtype_segment(type_line)
        .map(|rhs| rhs.split_whitespace().any(|tok| tok == target))
        .unwrap_or(false)
}

fn is_land_primary_type(type_line: &str) -> bool {
    let lhs = type_line.split('—').next().unwrap_or(type_line);
    lhs.split_whitespace().any(|tok| tok == "Land")
}

fn is_spell_secondary_type(type_line: &str) -> bool {
    let lhs = type_line.split('—').next().unwrap_or(type_line);
    lhs.split_whitespace()
        .any(|tok| tok == "Instant" || tok == "Sorcery")
}

// ---------------------------------------------------------------------------
// Strict Typed CR 715 Layout Specs
// ---------------------------------------------------------------------------

/// High-level CR 715 / inset-spell card-level layout classification.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Cr715LayoutKind {
    Adventure,
    Omen,
    Prepare,
}

impl Cr715LayoutKind {
    pub const fn expected_raw_layout(self) -> &'static str {
        match self {
            Self::Adventure | Self::Omen => "adventure",
            Self::Prepare => "prepare",
        }
    }

    pub const fn default_resolution(self) -> Cr715SecondaryResolution {
        match self {
            Self::Adventure => Cr715SecondaryResolution::ExileOnAdventure,
            Self::Omen => Cr715SecondaryResolution::ShuffleIntoLibrary,
            Self::Prepare => Cr715SecondaryResolution::ResolvePreparedCopy,
        }
    }
}

/// Subtype classification on the secondary inset spell face.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Cr715SecondarySubtype {
    Adventure,
    Omen,
    Vengeance,
    None,
}

impl Cr715SecondarySubtype {
    pub fn classify(raw_layout: &str, secondary_type_line: &str) -> LoweringResult<Self> {
        match raw_layout {
            "adventure" => {
                if has_subtype_token(secondary_type_line, "Omen") {
                    Ok(Self::Omen)
                } else if has_subtype_token(secondary_type_line, "Adventure") {
                    Ok(Self::Adventure)
                } else if has_subtype_token(secondary_type_line, "Vengeance") {
                    Ok(Self::Vengeance)
                } else {
                    Err(LoweringError::native(format!(
                        "adventure secondary face missing recognized subtype (Adventure/Omen/Vengeance): {secondary_type_line}"
                    )))
                }
            }
            "prepare" => Ok(Self::None),
            other => Err(LoweringError::native(format!(
                "unsupported CR 715 raw layout {other:?}"
            ))),
        }
    }
}

/// Post-resolution handling for the secondary face.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Cr715SecondaryResolution {
    /// CR 715.3d: Adventure resolves to exile and grants cast permission for the primary face.
    ExileOnAdventure,
    /// Omen resolves and shuffles the card into its owner's library.
    ShuffleIntoLibrary,
    /// Prepare casts a copy of the inset spell face while the permanent is prepared.
    ResolvePreparedCopy,
}

/// Characteristic visibility rule outside the stack (CR 715.4).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Cr715OffStackMode {
    PrimaryCharacteristicsOnly,
}

/// Strict typed representation of one printed face in `corpus_enriched_jsonl`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedLayoutFaceSpec {
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub oracle_text: String,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
    pub defense: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color_indicator: Option<Vec<String>>,
}

/// Strict typed representation of one `program.faces` entry in `corpus_enriched_jsonl`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProgramFaceRefSpec {
    pub face_id: String,
    pub name: String,
    pub oracle_text_hash: String,
    pub type_line: String,
}

/// Strict typed card-level specification for `adventure`, `omen`, and `prepare` cards.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Cr715CardLevelSpec {
    pub schema_version: u16,
    pub layout_kind: Cr715LayoutKind,
    pub raw_layout: String,
    pub primary_face: PrintedLayoutFaceSpec,
    pub secondary_face: PrintedLayoutFaceSpec,
    pub secondary_subtype: Cr715SecondarySubtype,
    pub secondary_resolution: Cr715SecondaryResolution,
    pub off_stack_mode: Cr715OffStackMode,
    pub primary_program_face_id: String,
    pub secondary_program_face_id: String,
    pub primary_is_land: bool,
}

/// Strict typed zone-transition record for CR 715 stack/exile/library/battlefield state.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Cr715ZoneTransitionSpec {
    pub layout_kind: Cr715LayoutKind,
    pub zone_from: String,
    pub zone_to: String,
    pub cast_as_secondary: bool,
    pub prepared: bool,
    pub clears_on_departure: bool,
}

// ---------------------------------------------------------------------------
// Parsing & Validation Entrypoints
// ---------------------------------------------------------------------------

/// Parse and strictly validate a CR 715 (`adventure`, `omen`, or `prepare`) card payload.
///
/// Expected payload shape:
/// `{ "printed": <corpus printed object>, "program_faces": [<ProgramFaceRefSpec>, <ProgramFaceRefSpec>] }`.
pub fn parse_cr715_card_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Cr715CardLevelSpec> {
    ensure_min_schema_version(schema_version, "parse_cr715_card_spec")?;
    let root = require_exact_object(node, CARD_PAYLOAD_EXACT_KEYS, "cr715_card_payload")?;

    let printed_val = &root["printed"];
    let printed_obj = require_exact_object(printed_val, PRINTED_OBJECT_EXACT_KEYS, "printed")?;

    let raw_layout = printed_obj["layout"]
        .as_str()
        .ok_or_else(|| LoweringError::native("printed.layout must be a string"))?
        .trim()
        .to_string();

    if raw_layout != "adventure" && raw_layout != "prepare" {
        return Err(LoweringError::native(format!(
            "unsupported printed.layout {raw_layout:?}; expected \"adventure\" or \"prepare\""
        )));
    }

    let printed_faces_arr = printed_obj["faces"]
        .as_array()
        .ok_or_else(|| LoweringError::native("printed.faces must be an array"))?;
    if printed_faces_arr.len() != 2 {
        return Err(LoweringError::native(format!(
            "CR 715 layout {raw_layout:?} requires exactly 2 printed.faces, got {}",
            printed_faces_arr.len()
        )));
    }

    let _ = require_printed_face_object(&printed_faces_arr[0], "printed.faces[0]")?;
    let _ = require_printed_face_object(&printed_faces_arr[1], "printed.faces[1]")?;

    let primary_face: PrintedLayoutFaceSpec =
        serde_json::from_value(printed_faces_arr[0].clone())
            .map_err(|err| LoweringError::native(format!("printed.faces[0] decode failed: {err}")))?;
    let secondary_face: PrintedLayoutFaceSpec =
        serde_json::from_value(printed_faces_arr[1].clone())
            .map_err(|err| LoweringError::native(format!("printed.faces[1] decode failed: {err}")))?;

    let program_faces_arr = root["program_faces"]
        .as_array()
        .ok_or_else(|| LoweringError::native("program_faces must be an array"))?;
    if program_faces_arr.len() != 2 {
        return Err(LoweringError::native(format!(
            "CR 715 layout {raw_layout:?} requires exactly 2 program_faces, got {}",
            program_faces_arr.len()
        )));
    }

    let mut prog_refs = Vec::with_capacity(2);
    for (idx, item) in program_faces_arr.iter().enumerate() {
        let label = format!("program_faces[{idx}]");
        let _ = require_exact_object(item, PROGRAM_FACE_EXACT_KEYS, &label)?;
        let parsed: ProgramFaceRefSpec = serde_json::from_value(item.clone())
            .map_err(|err| LoweringError::native(format!("{label} decode failed: {err}")))?;
        prog_refs.push(parsed);
    }

    // Match program_faces by name rather than index because ~48% of corpus entries
    // list program.faces in reversed order relative to printed.faces.
    let primary_prog = prog_refs
        .iter()
        .find(|pf| pf.name == primary_face.name)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "no program_faces entry matches primary face name {:?}",
                primary_face.name
            ))
        })?;
    let secondary_prog = prog_refs
        .iter()
        .find(|pf| pf.name == secondary_face.name)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "no program_faces entry matches secondary face name {:?}",
                secondary_face.name
            ))
        })?;

    let secondary_subtype = Cr715SecondarySubtype::classify(&raw_layout, &secondary_face.type_line)?;
    let layout_kind = match (raw_layout.as_str(), secondary_subtype) {
        ("prepare", _) => Cr715LayoutKind::Prepare,
        ("adventure", Cr715SecondarySubtype::Omen) => Cr715LayoutKind::Omen,
        ("adventure", _) => Cr715LayoutKind::Adventure,
        _ => {
            return Err(LoweringError::native(format!(
                "invalid layout/subtype combination ({raw_layout:?}, {secondary_subtype:?})"
            )));
        }
    };

    let primary_is_land = is_land_primary_type(&primary_face.type_line);
    let spec = Cr715CardLevelSpec {
        schema_version,
        layout_kind,
        raw_layout,
        primary_face,
        secondary_face,
        secondary_subtype,
        secondary_resolution: layout_kind.default_resolution(),
        off_stack_mode: Cr715OffStackMode::PrimaryCharacteristicsOnly,
        primary_program_face_id: primary_prog.face_id.clone(),
        secondary_program_face_id: secondary_prog.face_id.clone(),
        primary_is_land,
    };

    validate_cr715_card_spec(&spec)?;
    Ok(spec)
}

/// Parse an `adventure` (non-Omen) card payload.
pub fn parse_cr715_adventure_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Cr715CardLevelSpec> {
    let spec = parse_cr715_card_spec(schema_version, node)?;
    if spec.layout_kind != Cr715LayoutKind::Adventure {
        return Err(LoweringError::native(format!(
            "expected layout_kind Adventure, got {:?}",
            spec.layout_kind
        )));
    }
    Ok(spec)
}

/// Parse an `omen` card payload (`layout == "adventure"` with subtype `Omen`).
pub fn parse_cr715_omen_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Cr715CardLevelSpec> {
    let spec = parse_cr715_card_spec(schema_version, node)?;
    if spec.layout_kind != Cr715LayoutKind::Omen {
        return Err(LoweringError::native(format!(
            "expected layout_kind Omen, got {:?}",
            spec.layout_kind
        )));
    }
    Ok(spec)
}

/// Parse a `prepare` card payload (`layout == "prepare"`).
pub fn parse_cr715_prepare_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Cr715CardLevelSpec> {
    let spec = parse_cr715_card_spec(schema_version, node)?;
    if spec.layout_kind != Cr715LayoutKind::Prepare {
        return Err(LoweringError::native(format!(
            "expected layout_kind Prepare, got {:?}",
            spec.layout_kind
        )));
    }
    Ok(spec)
}

/// Validate semantic invariants across a decoded `Cr715CardLevelSpec`.
pub fn validate_cr715_card_spec(spec: &Cr715CardLevelSpec) -> LoweringResult<()> {
    ensure_min_schema_version(spec.schema_version, "validate_cr715_card_spec")?;

    if spec.raw_layout != spec.layout_kind.expected_raw_layout() {
        return Err(LoweringError::native(format!(
            "raw_layout {:?} does not match layout_kind {:?}",
            spec.raw_layout, spec.layout_kind
        )));
    }

    if spec.primary_face.name.trim().is_empty() || spec.secondary_face.name.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 715 faces must have non-empty printed names",
        ));
    }
    if spec.primary_program_face_id.trim().is_empty()
        || spec.secondary_program_face_id.trim().is_empty()
    {
        return Err(LoweringError::native(
            "CR 715 program face ids must be non-empty",
        ));
    }
    if spec.primary_program_face_id == spec.secondary_program_face_id {
        return Err(LoweringError::native(
            "CR 715 primary and secondary program face ids must differ",
        ));
    }

    if !is_spell_secondary_type(&spec.secondary_face.type_line) {
        return Err(LoweringError::native(format!(
            "CR 715 secondary face must be Instant or Sorcery, got {:?}",
            spec.secondary_face.type_line
        )));
    }

    let secondary_cost_present = spec
        .secondary_face
        .mana_cost
        .as_deref()
        .map(|s| !s.trim().is_empty())
        .unwrap_or(false);
    if !secondary_cost_present {
        return Err(LoweringError::native(
            "CR 715 secondary spell face must carry a non-empty mana_cost",
        ));
    }

    if !spec.primary_is_land {
        let primary_cost_present = spec
            .primary_face
            .mana_cost
            .as_deref()
            .map(|s| !s.trim().is_empty())
            .unwrap_or(false);
        if !primary_cost_present {
            return Err(LoweringError::native(format!(
                "non-land CR 715 primary face {:?} must carry a non-empty mana_cost",
                spec.primary_face.name
            )));
        }
    }

    if spec.secondary_resolution != spec.layout_kind.default_resolution() {
        return Err(LoweringError::native(format!(
            "secondary_resolution {:?} invalid for layout_kind {:?}",
            spec.secondary_resolution, spec.layout_kind
        )));
    }

    if spec.off_stack_mode != Cr715OffStackMode::PrimaryCharacteristicsOnly {
        return Err(LoweringError::native(
            "CR 715 off_stack_mode must be PrimaryCharacteristicsOnly",
        ));
    }

    match (spec.layout_kind, spec.secondary_subtype) {
        (Cr715LayoutKind::Omen, Cr715SecondarySubtype::Omen)
        | (
            Cr715LayoutKind::Adventure,
            Cr715SecondarySubtype::Adventure | Cr715SecondarySubtype::Vengeance,
        )
        | (Cr715LayoutKind::Prepare, Cr715SecondarySubtype::None) => Ok(()),
        other => Err(LoweringError::native(format!(
            "invalid CR 715 (layout_kind, secondary_subtype) pair: {other:?}"
        ))),
    }
}

/// Strictly parse and validate a `Cr715ZoneTransitionSpec` JSON payload.
pub fn parse_cr715_zone_transition(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Cr715ZoneTransitionSpec> {
    ensure_min_schema_version(schema_version, "parse_cr715_zone_transition")?;
    let _ = require_exact_object(node, ZONE_TRANSITION_EXACT_KEYS, "cr715_zone_transition")?;
    let spec: Cr715ZoneTransitionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("cr715_zone_transition decode failed: {err}")))?;
    validate_cr715_zone_transition(schema_version, &spec)?;
    Ok(spec)
}

/// Validate CR 715 zone transition invariants (stack/exile/library/battlefield cleanup).
pub fn validate_cr715_zone_transition(
    schema_version: u16,
    spec: &Cr715ZoneTransitionSpec,
) -> LoweringResult<()> {
    ensure_min_schema_version(schema_version, "validate_cr715_zone_transition")?;
    if spec.zone_from.trim().is_empty() || spec.zone_to.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 715 zone transition requires non-empty zone_from and zone_to",
        ));
    }
    if spec.zone_from != spec.zone_to && !spec.clears_on_departure {
        return Err(LoweringError::native(
            "CR 715 cross-zone transitions must set clears_on_departure = true",
        ));
    }
    if spec.prepared && spec.layout_kind != Cr715LayoutKind::Prepare {
        return Err(LoweringError::native(
            "only Prepare layout cards may carry prepared = true",
        ));
    }
    if spec.cast_as_secondary && spec.zone_to != "stack" {
        return Err(LoweringError::native(
            "cast_as_secondary may only be active when transitioning to stack",
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_printed(
        layout: &str,
        type_line: &str,
        mana_cost: &str,
        face0: Value,
        face1: Value,
    ) -> Value {
        json!({
            "color_identity": ["R"],
            "colors": [],
            "defense": null,
            "faces": [face0, face1],
            "keywords": [],
            "layout": layout,
            "loyalty": null,
            "mana_cost": mana_cost,
            "mana_value": 3.0,
            "power": null,
            "produced_mana": ["R"],
            "toughness": null,
            "type_line": type_line
        })
    }

    #[test]
    fn parses_adventure_with_land_primary_and_reversed_program_faces() {
        let payload = json!({
            "printed": sample_printed(
                "adventure",
                "Land — Town // Instant — Adventure",
                "",
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "",
                    "name": "Lindblum, Industrial Regency",
                    "oracle_text": "This land enters tapped.\n{T}: Add {R}.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Land — Town"
                }),
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{2}{R}",
                    "name": "Mage Siege",
                    "oracle_text": "Create a 0/1 black Wizard creature token.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Instant — Adventure"
                })
            ),
            "program_faces": [
                {
                    "face_id": "face_b",
                    "name": "Mage Siege",
                    "oracle_text_hash": "hash_b",
                    "type_line": "Instant — Adventure"
                },
                {
                    "face_id": "face_a",
                    "name": "Lindblum, Industrial Regency",
                    "oracle_text_hash": "hash_a",
                    "type_line": "Land — Town"
                }
            ]
        });

        let spec = parse_cr715_adventure_spec(6, &payload).expect("land adventure ok");
        assert_eq!(spec.layout_kind, Cr715LayoutKind::Adventure);
        assert!(spec.primary_is_land);
        assert_eq!(spec.secondary_subtype, Cr715SecondarySubtype::Adventure);
        assert_eq!(
            spec.secondary_resolution,
            Cr715SecondaryResolution::ExileOnAdventure
        );
        assert_eq!(spec.primary_program_face_id, "face_a");
        assert_eq!(spec.secondary_program_face_id, "face_b");
    }

    #[test]
    fn parses_adventure_with_color_indicator_on_primary_face() {
        let payload = json!({
            "printed": sample_printed(
                "adventure",
                "Creature — Human Noble // Sorcery — Adventure",
                "{1}{G}",
                json!({
                    "color_indicator": ["G"],
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{1}{G}",
                    "name": "Keeper of the Crown",
                    "oracle_text": "Vigilance",
                    "power": "2",
                    "toughness": "2",
                    "type_line": "Creature — Human Noble"
                }),
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{2}{G}",
                    "name": "Coronation of the Wilds",
                    "oracle_text": "Put a +1/+1 counter on target creature.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Sorcery — Adventure"
                })
            ),
            "program_faces": [
                {
                    "face_id": "p0",
                    "name": "Keeper of the Crown",
                    "oracle_text_hash": "h0",
                    "type_line": "Creature — Human Noble"
                },
                {
                    "face_id": "p1",
                    "name": "Coronation of the Wilds",
                    "oracle_text_hash": "h1",
                    "type_line": "Sorcery — Adventure"
                }
            ]
        });

        let spec = parse_cr715_adventure_spec(6, &payload).expect("color indicator ok");
        assert_eq!(
            spec.primary_face.color_indicator,
            Some(vec!["G".to_string()])
        );
        assert!(!spec.primary_is_land);
    }

    #[test]
    fn parses_omen_and_enforces_shuffle_resolution() {
        let payload = json!({
            "printed": sample_printed(
                "adventure",
                "Creature — Dragon // Instant — Omen",
                "{4}{U}{U}",
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{4}{U}{U}",
                    "name": "Marang River Regent",
                    "oracle_text": "Flying",
                    "power": "6",
                    "toughness": "7",
                    "type_line": "Creature — Dragon"
                }),
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{3}{U}",
                    "name": "Coil and Catch",
                    "oracle_text": "Draw three cards, then discard a card.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Instant — Omen"
                })
            ),
            "program_faces": [
                {
                    "face_id": "o0",
                    "name": "Marang River Regent",
                    "oracle_text_hash": "ho0",
                    "type_line": "Creature — Dragon"
                },
                {
                    "face_id": "o1",
                    "name": "Coil and Catch",
                    "oracle_text_hash": "ho1",
                    "type_line": "Instant — Omen"
                }
            ]
        });

        let mut spec = parse_cr715_omen_spec(6, &payload).expect("omen ok");
        assert_eq!(spec.secondary_subtype, Cr715SecondarySubtype::Omen);
        assert_eq!(
            spec.secondary_resolution,
            Cr715SecondaryResolution::ShuffleIntoLibrary
        );

        spec.secondary_resolution = Cr715SecondaryResolution::ExileOnAdventure;
        assert!(validate_cr715_card_spec(&spec).is_err());
    }

    #[test]
    fn parses_prepare_and_enforces_prepared_copy_semantics() {
        let payload = json!({
            "printed": sample_printed(
                "prepare",
                "Creature — Human Warlock // Sorcery",
                "{2}{B}",
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{2}{B}",
                    "name": "Adventurous Eater",
                    "oracle_text": "This creature enters prepared.",
                    "power": "3",
                    "toughness": "2",
                    "type_line": "Creature — Human Warlock"
                }),
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{B}",
                    "name": "Have a Bite",
                    "oracle_text": "Put a +1/+1 counter on target creature. You gain 1 life.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Sorcery"
                })
            ),
            "program_faces": [
                {
                    "face_id": "pr0",
                    "name": "Adventurous Eater",
                    "oracle_text_hash": "hp0",
                    "type_line": "Creature — Human Warlock"
                },
                {
                    "face_id": "pr1",
                    "name": "Have a Bite",
                    "oracle_text_hash": "hp1",
                    "type_line": "Sorcery"
                }
            ]
        });

        let spec = parse_cr715_prepare_spec(6, &payload).expect("prepare ok");
        assert_eq!(spec.layout_kind, Cr715LayoutKind::Prepare);
        assert_eq!(spec.secondary_subtype, Cr715SecondarySubtype::None);
        assert_eq!(
            spec.secondary_resolution,
            Cr715SecondaryResolution::ResolvePreparedCopy
        );

        let tx_ok = json!({
            "cast_as_secondary": false,
            "clears_on_departure": true,
            "layout_kind": "prepare",
            "prepared": true,
            "zone_from": "battlefield",
            "zone_to": "graveyard"
        });
        assert!(parse_cr715_zone_transition(6, &tx_ok).is_ok());

        let tx_bad = json!({
            "cast_as_secondary": false,
            "clears_on_departure": false,
            "layout_kind": "adventure",
            "prepared": true,
            "zone_from": "battlefield",
            "zone_to": "graveyard"
        });
        assert!(parse_cr715_zone_transition(6, &tx_bad).is_err());
    }

    #[test]
    fn rejects_schema_below_6_unknown_fields_and_bad_face_counts() {
        let minimal = json!({
            "printed": sample_printed(
                "prepare",
                "Creature — Wizard // Instant",
                "{1}{U}",
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{1}{U}",
                    "name": "Test Mage",
                    "oracle_text": "",
                    "power": "1",
                    "toughness": "2",
                    "type_line": "Creature — Wizard"
                }),
                json!({
                    "defense": null,
                    "loyalty": null,
                    "mana_cost": "{U}",
                    "name": "Test Spark",
                    "oracle_text": "Draw a card.",
                    "power": null,
                    "toughness": null,
                    "type_line": "Instant"
                })
            ),
            "program_faces": [
                {
                    "face_id": "a",
                    "name": "Test Mage",
                    "oracle_text_hash": "ha",
                    "type_line": "Creature — Wizard"
                },
                {
                    "face_id": "b",
                    "name": "Test Spark",
                    "oracle_text_hash": "hb",
                    "type_line": "Instant"
                }
            ]
        });

        assert!(parse_cr715_card_spec(5, &minimal).is_err());

        let mut extra = minimal.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("unexpected".to_string(), json!(true));
        assert!(parse_cr715_card_spec(6, &extra).is_err());

        let mut bad_count = minimal;
        bad_count["program_faces"]
            .as_array_mut()
            .unwrap()
            .pop();
        assert!(parse_cr715_card_spec(6, &bad_count).is_err());
    }
}
