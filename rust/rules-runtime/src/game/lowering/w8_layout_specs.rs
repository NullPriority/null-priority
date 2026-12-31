//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_layout_specs;` alongside `layouts_extra` and `transform_layouts`.
//!   - Optionally call `w8_layout_specs::parse_multi_face_spec(record)` and
//!     `w8_layout_specs::validate_multi_face_spec(&spec)` inside `lower_card_record`
//!     for layouts `split`, `prepare`, `class`, `case`, `transform`, `modal_dfc`,
//!     `adventure`, and `flip` before lowering individual face abilities.
//! - `rust/rules-runtime/src/game/artifacts/`:
//!   - When `CardDefinition.faces: Vec<CardFaceDefinition>` is introduced, convert
//!     `CardFaceSpec` into `CardFaceDefinition` preserving printed face order (never
//!     `program.faces[0]`).
//!   - Add `CastPermission::Fuse`, `CastPermission::RoomDoor`, `EntryRule::EntersPrepared`,
//!     `Operation::PrepareSource`, `Operation::GainClassLevel`, `Operation::SolveCase`,
//!     and `Operation::FlipSource` as each layout family exits fail-closed gating.
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Use `LayoutKind::uses_front_mana_value_on_back()` for CR 712.8e / CR 709.4 back-face
//!     mana value derivation and `MultiFaceSpec::combined_base_mana_value()` for CR 709.4b
//!     off-stack split mana value rollup.
//! - `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!   - Gate face casting strictly by `CardFaceSpec::cast_zone` (e.g., `Aftermath` face 1
//!     `GraveyardOnly`, `Fuse` hand-only dual cast, `Adventure`/`Omen` stack-only secondary
//!     face, `Prepare` battlefield prepared copy).
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Clear stack-/battlefield-scoped multi-face state (`cast_face`, `fused`, `prepared`,
//!     `unlocked_doors`, `case_solved`, `flipped`) on zone departure.
//!
//! Additive Wave 8 Batch 2C zero-compile specification module for multi-face and
//! structured-layout Magic cards profiled from `corpus_enriched_jsonl`:
//!
//! - `split` (123 CL / 137 total): `Plain` (51 CL), `Room` (28 CL), `Aftermath` (27 CL),
//!   `Fuse` (17 CL); 3 non-CL 3/5-face silver-bordered/playtest splits supported.
//! - `prepare` (67 CL / 73 total): Creature primary + Instant/Sorcery inset face.
//! - `class` (34 CL / 35 total): `Enchantment — Class` with progressive Level 2/3 abilities.
//! - `case` (13 CL / 15 total): `Enchantment — Case` with `To solve` and `Solved` clauses.
//! - `transform` (388 CL / 394 total): double-faced transforming cards (CR 712).
//! - `modal_dfc` (98 CL / 99 total): modal double-faced cards (CR 712).
//! - `adventure` (151 CL / 167 total): Adventure (138 CL) and Omen (13 CL) cards, including
//!   the 5 `Land — Town` primary-face adventure cards (CR 715).
//! - `flip` (19 CL / 26 total): single-card flip cards (CR 710).

use super::input::{CardRecord, FaceIR, parse_printed_mana_cost, parse_type_line};
use crate::game::artifacts::ManaCost;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeSet;
use std::fmt;

/// All layout kinds modeled by `MultiFaceSpec`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LayoutKind {
    Split,
    Prepare,
    Class,
    Case,
    Transform,
    ModalDfc,
    Adventure,
    Flip,
}

impl LayoutKind {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim() {
            "split" => Some(Self::Split),
            "prepare" => Some(Self::Prepare),
            "class" => Some(Self::Class),
            "case" => Some(Self::Case),
            "transform" => Some(Self::Transform),
            "modal_dfc" => Some(Self::ModalDfc),
            "adventure" => Some(Self::Adventure),
            "flip" => Some(Self::Flip),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Split => "split",
            Self::Prepare => "prepare",
            Self::Class => "class",
            Self::Case => "case",
            Self::Transform => "transform",
            Self::ModalDfc => "modal_dfc",
            Self::Adventure => "adventure",
            Self::Flip => "flip",
        }
    }

    /// True for layouts with two or more printed face records.
    pub const fn is_multiface(self) -> bool {
        !matches!(self, Self::Class | Self::Case)
    }

    /// True for double-faced cards under CR 712.
    pub const fn is_dfc(self) -> bool {
        matches!(self, Self::Transform | Self::ModalDfc)
    }

    /// True when the back face derives its mana value from the front face (CR 712.8e, CR 709.4).
    pub const fn uses_front_mana_value_on_back(self) -> bool {
        matches!(self, Self::Transform | Self::Flip)
    }

    /// True when the secondary face only exposes its characteristics on the stack (CR 715.4).
    pub const fn secondary_characteristics_stack_only(self) -> bool {
        matches!(self, Self::Adventure | Self::Prepare)
    }
}

/// Sub-classification for `split` cards (CR 709, CR 702.102, CR 702.127, CR 709.5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitVariant {
    Plain,
    Fuse,
    Aftermath,
    Room,
}

impl SplitVariant {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Plain => "plain",
            Self::Fuse => "fuse",
            Self::Aftermath => "aftermath",
            Self::Room => "room",
        }
    }
}

/// Sub-classification for `adventure`-layout cards (CR 715 and Omen variant).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdventureSubtype {
    Adventure,
    Omen,
}

impl AdventureSubtype {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Adventure => "adventure",
            Self::Omen => "omen",
        }
    }
}

/// Zone/permission rule governing how a face may be cast or played.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceCastZone {
    /// Normal spell/land cast or play from hand (or other permitted zone).
    AnyLegalZone,
    /// Castable from hand only (e.g., Fuse half or fused cast, CR 702.102).
    HandOnly,
    /// Castable only from the graveyard (Aftermath secondary face, CR 702.127).
    GraveyardOnly,
    /// Castable from hand as an Adventure/Omen; resolves to exile/shuffle per subtype.
    StackOnlySecondary,
    /// Castable only as a copy while the source permanent is prepared (CR 722/723).
    BattlefieldPreparedCopy,
    /// Not independently castable (transform back face, CR 712).
    NoneTransformBack,
    /// Not independently castable (flip bottom face, CR 710).
    NoneFlipBack,
}

/// Parsed mana cost summary retaining both the fixed `artifacts::ManaCost` and
/// any complex CR 107.4 symbols (`X`, `Y`, `Z`, hybrid, Phyrexian, snow, twobrid).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ParsedManaCostSummary {
    pub raw: String,
    pub fixed: ManaCost,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub complex_symbols: Vec<String>,
    /// Sum of `generic + colored[0..6]`; hybrid/twobrid/X symbols are tracked in `complex_symbols`.
    pub base_mana_value: u16,
}

impl ParsedManaCostSummary {
    pub fn parse(raw: Option<&str>) -> Result<Self, String> {
        let trimmed = raw.unwrap_or("").trim().to_string();
        let (fixed, complex_symbols) = parse_printed_mana_cost(Some(&trimmed))?;
        let mut base = fixed.generic;
        for count in fixed.colored {
            base = base.saturating_add(count);
        }
        Ok(Self {
            raw: trimmed,
            fixed,
            complex_symbols,
            base_mana_value: base,
        })
    }

    pub fn is_empty(&self) -> bool {
        self.raw.is_empty()
    }

    pub fn has_variable_symbol(&self) -> bool {
        self.complex_symbols
            .iter()
            .any(|s| matches!(s.as_str(), "X" | "Y" | "Z"))
    }
}

/// Typed structural representation of a single printed card face.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CardFaceSpec {
    pub face_index: usize,
    pub face_id: String,
    pub name: String,
    pub mana_cost: ParsedManaCostSummary,
    pub type_line: String,
    pub supertypes: Vec<String>,
    pub card_types: Vec<String>,
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub loyalty: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub defense: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color_indicator: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<String>,
    pub oracle_text: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub side: Option<String>,
    pub cast_zone: FaceCastZone,
}

impl CardFaceSpec {
    pub fn has_type(&self, card_type: &str) -> bool {
        self.card_types
            .iter()
            .any(|t| t.eq_ignore_ascii_case(card_type))
    }

    pub fn has_subtype(&self, subtype: &str) -> bool {
        self.subtypes
            .iter()
            .any(|s| s.eq_ignore_ascii_case(subtype))
    }

    pub fn has_keyword(&self, keyword: &str) -> bool {
        self.keywords
            .iter()
            .any(|k| k.eq_ignore_ascii_case(keyword))
    }

    pub fn is_land(&self) -> bool {
        self.has_type("Land")
    }

    pub fn is_instant_or_sorcery(&self) -> bool {
        self.has_type("Instant") || self.has_type("Sorcery")
    }
}

/// Parsed progressive level entry on a `class` enchantment (CR 716).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassLevelSpec {
    pub level: u8,
    pub cost_raw: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_cost: Option<ParsedManaCostSummary>,
    pub ability_text: String,
}

/// Parsed `To solve` / `Solved` clauses on a `case` enchantment (CR 719).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseSpec {
    pub to_solve_text: String,
    pub solved_text: String,
    pub has_reminder_text: bool,
}

/// Complete typed specification for a multi-face or structured-layout card.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct MultiFaceSpec {
    pub oracle_id: String,
    pub name: String,
    pub layout: LayoutKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub split_variant: Option<SplitVariant>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub adventure_subtype: Option<AdventureSubtype>,
    pub commander_legal: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printed_mana_value: Option<u16>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<String>,
    pub faces: Vec<CardFaceSpec>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub class_levels: Vec<ClassLevelSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub case_spec: Option<CaseSpec>,
}

impl MultiFaceSpec {
    /// Sum of base mana values across all faces (CR 709.4b for off-stack split cards).
    pub fn combined_base_mana_value(&self) -> u16 {
        self.faces
            .iter()
            .fold(0u16, |acc, face| acc.saturating_add(face.mana_cost.base_mana_value))
    }

    pub fn has_any_complex_mana_symbol(&self) -> bool {
        self.faces
            .iter()
            .any(|face| !face.mana_cost.complex_symbols.is_empty())
    }
}

/// Structural parse or CR-invariant violation for a multi-face/structured layout spec.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum FaceSpecError {
    UnsupportedLayout(String),
    MissingField {
        field: &'static str,
    },
    InvalidFaceCount {
        layout: LayoutKind,
        expected: &'static str,
        found: usize,
    },
    EmptyFaceName {
        face_index: usize,
    },
    FaceNameContainsDelimiter {
        face_index: usize,
        name: String,
    },
    EmptyTypeLine {
        face_index: usize,
    },
    InvalidManaCost {
        face_index: usize,
        raw: String,
        reason: String,
    },
    UnexpectedEmptyManaCost {
        face_index: usize,
        layout: LayoutKind,
        reason: &'static str,
    },
    UnexpectedNonEmptyManaCost {
        face_index: usize,
        layout: LayoutKind,
        reason: &'static str,
    },
    InvalidFaceCastZone {
        face_index: usize,
        expected: FaceCastZone,
        found: FaceCastZone,
    },
    SplitInvariantViolation {
        variant: SplitVariant,
        detail: String,
    },
    PrepareInvariantViolation(String),
    ClassInvariantViolation(String),
    CaseInvariantViolation(String),
    AdventureInvariantViolation(String),
    TransformInvariantViolation(String),
    ModalDfcInvariantViolation(String),
    FlipInvariantViolation(String),
}

impl fmt::Display for FaceSpecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedLayout(raw) => write!(f, "unsupported layout {raw:?}"),
            Self::MissingField { field } => write!(f, "missing required field {field:?}"),
            Self::InvalidFaceCount {
                layout,
                expected,
                found,
            } => write!(
                f,
                "layout {:?} expected {expected} faces, found {found}",
                layout.as_str()
            ),
            Self::EmptyFaceName { face_index } => {
                write!(f, "face[{face_index}] has empty name")
            }
            Self::FaceNameContainsDelimiter { face_index, name } => {
                write!(f, "face[{face_index}] name {name:?} contains ' // ' delimiter")
            }
            Self::EmptyTypeLine { face_index } => {
                write!(f, "face[{face_index}] has empty type_line")
            }
            Self::InvalidManaCost {
                face_index,
                raw,
                reason,
            } => write!(f, "face[{face_index}] invalid mana_cost {raw:?}: {reason}"),
            Self::UnexpectedEmptyManaCost {
                face_index,
                layout,
                reason,
            } => write!(
                f,
                "face[{face_index}] ({}) unexpectedly has empty mana_cost: {reason}",
                layout.as_str()
            ),
            Self::UnexpectedNonEmptyManaCost {
                face_index,
                layout,
                reason,
            } => write!(
                f,
                "face[{face_index}] ({}) unexpectedly has non-empty mana_cost: {reason}",
                layout.as_str()
            ),
            Self::InvalidFaceCastZone {
                face_index,
                expected,
                found,
            } => write!(
                f,
                "face[{face_index}] cast_zone expected {expected:?}, found {found:?}"
            ),
            Self::SplitInvariantViolation { variant, detail } => {
                write!(f, "split ({}) invariant violation: {detail}", variant.as_str())
            }
            Self::PrepareInvariantViolation(detail) => {
                write!(f, "prepare invariant violation: {detail}")
            }
            Self::ClassInvariantViolation(detail) => {
                write!(f, "class invariant violation: {detail}")
            }
            Self::CaseInvariantViolation(detail) => {
                write!(f, "case invariant violation: {detail}")
            }
            Self::AdventureInvariantViolation(detail) => {
                write!(f, "adventure invariant violation: {detail}")
            }
            Self::TransformInvariantViolation(detail) => {
                write!(f, "transform invariant violation: {detail}")
            }
            Self::ModalDfcInvariantViolation(detail) => {
                write!(f, "modal_dfc invariant violation: {detail}")
            }
            Self::FlipInvariantViolation(detail) => {
                write!(f, "flip invariant violation: {detail}")
            }
        }
    }
}

impl std::error::Error for FaceSpecError {}

/// Classify a `split` card's CR variant from its keywords, face type lines, and oracle text.
pub fn classify_split_variant(
    card_keywords: &[String],
    faces: &[FaceIR],
    fallback_oracle_text: &str,
) -> SplitVariant {
    let mut kw_lower: BTreeSet<String> = card_keywords
        .iter()
        .map(|k| k.trim().to_ascii_lowercase())
        .collect();
    for face in faces {
        for kw in &face.keywords {
            kw_lower.insert(kw.trim().to_ascii_lowercase());
        }
    }

    let combined_text = if faces.is_empty() {
        fallback_oracle_text.to_string()
    } else {
        faces
            .iter()
            .map(|f| f.oracle_text.as_str())
            .collect::<Vec<_>>()
            .join("\n")
    };

    let all_room = !faces.is_empty()
        && faces.iter().all(|f| {
            let (_, _, subtypes) = parse_type_line(&f.type_line);
            subtypes.iter().any(|s| s.eq_ignore_ascii_case("Room"))
        });

    if kw_lower.contains("aftermath") || has_standalone_keyword_line(&combined_text, "Aftermath") {
        SplitVariant::Aftermath
    } else if kw_lower.contains("fuse") || has_standalone_keyword_line(&combined_text, "Fuse") {
        SplitVariant::Fuse
    } else if all_room {
        SplitVariant::Room
    } else {
        SplitVariant::Plain
    }
}

/// Classify an `adventure`-layout card as `Adventure` or `Omen` from face 1's subtype.
pub fn classify_adventure_subtype(faces: &[FaceIR]) -> Option<AdventureSubtype> {
    let secondary = faces.get(1)?;
    let (_, _, subtypes) = parse_type_line(&secondary.type_line);
    if subtypes.iter().any(|s| s.eq_ignore_ascii_case("Omen")) {
        Some(AdventureSubtype::Omen)
    } else if subtypes
        .iter()
        .any(|s| s.eq_ignore_ascii_case("Adventure"))
    {
        Some(AdventureSubtype::Adventure)
    } else {
        None
    }
}

fn has_standalone_keyword_line(oracle_text: &str, keyword: &str) -> bool {
    let kw_lower = keyword.to_ascii_lowercase();
    oracle_text.lines().any(|raw_line| {
        let line = raw_line.trim().to_ascii_lowercase();
        line == kw_lower
            || line
                .strip_prefix(&kw_lower)
                .map(|rest| rest.starts_with(" ("))
                .unwrap_or(false)
    })
}

fn default_cast_zone(
    layout: LayoutKind,
    split_variant: Option<SplitVariant>,
    face_index: usize,
) -> FaceCastZone {
    match layout {
        LayoutKind::Split => match split_variant.unwrap_or(SplitVariant::Plain) {
            SplitVariant::Aftermath if face_index == 1 => FaceCastZone::GraveyardOnly,
            SplitVariant::Fuse => FaceCastZone::HandOnly,
            _ => FaceCastZone::AnyLegalZone,
        },
        LayoutKind::Prepare => {
            if face_index == 0 {
                FaceCastZone::AnyLegalZone
            } else {
                FaceCastZone::BattlefieldPreparedCopy
            }
        }
        LayoutKind::Adventure => {
            if face_index == 0 {
                FaceCastZone::AnyLegalZone
            } else {
                FaceCastZone::StackOnlySecondary
            }
        }
        LayoutKind::Transform => {
            if face_index == 0 {
                FaceCastZone::AnyLegalZone
            } else {
                FaceCastZone::NoneTransformBack
            }
        }
        LayoutKind::Flip => {
            if face_index == 0 {
                FaceCastZone::AnyLegalZone
            } else {
                FaceCastZone::NoneFlipBack
            }
        }
        LayoutKind::ModalDfc | LayoutKind::Class | LayoutKind::Case => FaceCastZone::AnyLegalZone,
    }
}

/// Parse a single `FaceIR` into a typed `CardFaceSpec`.
pub fn parse_card_face_spec(
    face_index: usize,
    face: &FaceIR,
    cast_zone: FaceCastZone,
) -> Result<CardFaceSpec, FaceSpecError> {
    let name = face.name.trim();
    if name.is_empty() {
        return Err(FaceSpecError::EmptyFaceName { face_index });
    }
    let type_line = face.type_line.trim();
    if type_line.is_empty() {
        return Err(FaceSpecError::EmptyTypeLine { face_index });
    }
    let raw_mc = face.mana_cost.as_deref().unwrap_or("");
    let mana_cost =
        ParsedManaCostSummary::parse(Some(raw_mc)).map_err(|reason| FaceSpecError::InvalidManaCost {
            face_index,
            raw: raw_mc.to_string(),
            reason,
        })?;
    let (supertypes, card_types, subtypes) = parse_type_line(type_line);
    let face_id = if face.face_id.trim().is_empty() {
        format!("face_{face_index}")
    } else {
        face.face_id.trim().to_string()
    };
    Ok(CardFaceSpec {
        face_index,
        face_id,
        name: name.to_string(),
        mana_cost,
        type_line: type_line.to_string(),
        supertypes,
        card_types,
        subtypes,
        power: face.power.clone().filter(|s| !s.trim().is_empty()),
        toughness: face.toughness.clone().filter(|s| !s.trim().is_empty()),
        loyalty: face.loyalty.clone().filter(|s| !s.trim().is_empty()),
        defense: face.defense.clone().filter(|s| !s.trim().is_empty()),
        colors: face.colors.clone(),
        color_indicator: face.color_indicator.clone(),
        keywords: face.keywords.clone(),
        oracle_text: face.oracle_text.clone(),
        side: face.side.clone().filter(|s| !s.trim().is_empty()),
        cast_zone,
    })
}

/// Parse progressive `{cost}: Level N` entries from a `class` enchantment's oracle text (CR 716).
pub fn parse_class_levels(oracle_text: &str) -> Result<Vec<ClassLevelSpec>, FaceSpecError> {
    let lines: Vec<&str> = oracle_text.lines().map(str::trim).collect();
    let mut levels = Vec::new();
    let mut i = 0usize;
    while i < lines.len() {
        let line = lines[i];
        if let Some((cost_part, level_part)) = line.split_once(": Level ") {
            let level_str = level_part.trim();
            if let Ok(level) = level_str.parse::<u8>() {
                let cost_raw = cost_part.trim().to_string();
                let mana_cost = if cost_raw.starts_with('{') && !cost_raw.contains(' ') {
                    ParsedManaCostSummary::parse(Some(&cost_raw)).ok()
                } else {
                    None
                };
                let mut ability_lines = Vec::new();
                let mut j = i + 1;
                while j < lines.len() {
                    if lines[j].contains(": Level ") {
                        break;
                    }
                    if !lines[j].is_empty() {
                        ability_lines.push(lines[j]);
                    }
                    j += 1;
                }
                levels.push(ClassLevelSpec {
                    level,
                    cost_raw,
                    mana_cost,
                    ability_text: ability_lines.join("\n"),
                });
                i = j;
                continue;
            }
        }
        i += 1;
    }
    if levels.is_empty() {
        return Err(FaceSpecError::ClassInvariantViolation(
            "no '<cost>: Level N' lines found in class oracle_text".to_string(),
        ));
    }
    Ok(levels)
}

/// Parse `To solve — ...` and `Solved — ...` clauses from a `case` enchantment's oracle text (CR 719).
pub fn parse_case_spec(oracle_text: &str) -> Result<CaseSpec, FaceSpecError> {
    let mut to_solve: Option<String> = None;
    let mut solved: Vec<String> = Vec::new();
    let mut has_reminder_text = false;

    for raw_line in oracle_text.lines() {
        let line = raw_line.trim();
        if let Some(rest) = line
            .strip_prefix("To solve — ")
            .or_else(|| line.strip_prefix("To solve - "))
        {
            if rest.contains("(If unsolved, solve at the beginning of your end step.)") {
                has_reminder_text = true;
            }
            let cleaned = rest
                .split(" (If unsolved,")
                .next()
                .unwrap_or(rest)
                .trim()
                .to_string();
            to_solve = Some(cleaned);
        } else if let Some(rest) = line
            .strip_prefix("Solved — ")
            .or_else(|| line.strip_prefix("Solved - "))
        {
            solved.push(rest.trim().to_string());
        }
    }

    let to_solve_text = to_solve.ok_or_else(|| {
        FaceSpecError::CaseInvariantViolation("missing 'To solve — ...' clause".to_string())
    })?;
    if solved.is_empty() {
        return Err(FaceSpecError::CaseInvariantViolation(
            "missing 'Solved — ...' clause".to_string(),
        ));
    }

    Ok(CaseSpec {
        to_solve_text,
        solved_text: solved.join("\n"),
        has_reminder_text,
    })
}

/// Parse a `CardRecord` into a typed `MultiFaceSpec`.
pub fn parse_multi_face_spec(record: &CardRecord) -> Result<MultiFaceSpec, FaceSpecError> {
    let layout = LayoutKind::parse(&record.layout)
        .ok_or_else(|| FaceSpecError::UnsupportedLayout(record.layout.clone()))?;

    let split_variant = if layout == LayoutKind::Split {
        Some(classify_split_variant(
            &record.keywords,
            &record.faces,
            &record.oracle_text,
        ))
    } else {
        None
    };

    let adventure_subtype = if layout == LayoutKind::Adventure {
        classify_adventure_subtype(&record.faces)
    } else {
        None
    };

    let mut faces = Vec::new();
    if layout.is_multiface() {
        for (idx, face) in record.faces.iter().enumerate() {
            let cast_zone = default_cast_zone(layout, split_variant, idx);
            faces.push(parse_card_face_spec(idx, face, cast_zone)?);
        }
    } else {
        let synthetic_face = FaceIR {
            face_id: "face_0".to_string(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            mana_cost: record.mana_cost.clone(),
            oracle_text: record.oracle_text.clone(),
            oracle_text_hash: None,
            power: record.power.clone(),
            toughness: record.toughness.clone(),
            loyalty: record.loyalty.clone(),
            defense: record.defense.clone(),
            colors: record.colors.clone(),
            color_indicator: record.color_indicator.clone(),
            keywords: record.keywords.clone(),
            produced_mana: record.produced_mana.clone(),
            layout: Some(record.layout.clone()),
            side: record.side.clone(),
        };
        faces.push(parse_card_face_spec(
            0,
            &synthetic_face,
            FaceCastZone::AnyLegalZone,
        )?);
    }

    let class_levels = if layout == LayoutKind::Class {
        parse_class_levels(&record.oracle_text)?
    } else {
        Vec::new()
    };

    let case_spec = if layout == LayoutKind::Case {
        Some(parse_case_spec(&record.oracle_text)?)
    } else {
        None
    };

    Ok(MultiFaceSpec {
        oracle_id: record.oracle_id.clone(),
        name: record.name.clone(),
        layout,
        split_variant,
        adventure_subtype,
        commander_legal: record.commander_legal,
        printed_mana_value: None,
        keywords: record.keywords.clone(),
        faces,
        class_levels,
        case_spec,
    })
}

/// Parse a `MultiFaceSpec` directly from a `corpus_enriched_jsonl` row JSON object
/// (shape: `{ oracle_id, name, commander_legal, oracle_text, printed: { layout, type_line,
/// mana_cost, mana_value, keywords, faces: [...] } }`).
pub fn parse_multi_face_spec_from_enriched_json(row: &Value) -> Result<MultiFaceSpec, FaceSpecError> {
    let obj = row
        .as_object()
        .ok_or(FaceSpecError::MissingField { field: "root" })?;
    let printed = obj
        .get("printed")
        .and_then(Value::as_object)
        .ok_or(FaceSpecError::MissingField { field: "printed" })?;

    let opt_str = |map: &serde_json::Map<String, Value>, key: &str| -> Option<String> {
        map.get(key)
            .and_then(Value::as_str)
            .map(|s| s.to_string())
    };
    let str_vec = |map: &serde_json::Map<String, Value>, key: &str| -> Vec<String> {
        map.get(key)
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(Value::as_str)
                    .map(|s| s.to_string())
                    .collect()
            })
            .unwrap_or_default()
    };

    let mut faces = Vec::new();
    if let Some(raw_faces) = printed.get("faces").and_then(Value::as_array) {
        for (idx, val) in raw_faces.iter().enumerate() {
            if let Some(fmap) = val.as_object() {
                faces.push(FaceIR {
                    face_id: opt_str(fmap, "face_id").unwrap_or_else(|| format!("face_{idx}")),
                    name: opt_str(fmap, "name").unwrap_or_default(),
                    type_line: opt_str(fmap, "type_line").unwrap_or_default(),
                    mana_cost: opt_str(fmap, "mana_cost"),
                    oracle_text: opt_str(fmap, "oracle_text").unwrap_or_default(),
                    oracle_text_hash: None,
                    power: opt_str(fmap, "power"),
                    toughness: opt_str(fmap, "toughness"),
                    loyalty: opt_str(fmap, "loyalty"),
                    defense: opt_str(fmap, "defense"),
                    colors: str_vec(fmap, "colors"),
                    color_indicator: fmap.get("color_indicator").and_then(Value::as_array).map(
                        |arr| {
                            arr.iter()
                                .filter_map(Value::as_str)
                                .map(|s| s.to_string())
                                .collect()
                        },
                    ),
                    keywords: str_vec(fmap, "keywords"),
                    produced_mana: str_vec(fmap, "produced_mana"),
                    layout: opt_str(fmap, "layout"),
                    side: opt_str(fmap, "side"),
                });
            }
        }
    }

    let record = CardRecord {
        oracle_id: opt_str(obj, "oracle_id").unwrap_or_default(),
        name: opt_str(obj, "name").unwrap_or_default(),
        layout: opt_str(printed, "layout").unwrap_or_default(),
        type_line: opt_str(printed, "type_line").unwrap_or_default(),
        mana_cost: opt_str(printed, "mana_cost"),
        colors: str_vec(printed, "colors"),
        color_identity: str_vec(printed, "color_identity"),
        keywords: str_vec(printed, "keywords"),
        power: opt_str(printed, "power"),
        toughness: opt_str(printed, "toughness"),
        loyalty: opt_str(printed, "loyalty"),
        defense: opt_str(printed, "defense"),
        commander_legal: obj
            .get("commander_legal")
            .and_then(Value::as_bool)
            .unwrap_or(false),
        faces,
        oracle_text: opt_str(obj, "oracle_text").unwrap_or_default(),
        produced_mana: str_vec(printed, "produced_mana"),
        color_indicator: None,
        side: None,
        all_parts: Vec::new(),
    };

    let mut spec = parse_multi_face_spec(&record)?;
    spec.printed_mana_value = printed
        .get("mana_value")
        .and_then(Value::as_f64)
        .filter(|v| *v >= 0.0 && *v <= f64::from(u16::MAX))
        .map(|v| v.round() as u16);
    Ok(spec)
}

/// Validate structural integrity and CR layout invariants for a parsed `MultiFaceSpec`.
///
/// Returns all discovered errors rather than stopping at the first failure.
pub fn validate_multi_face_spec(spec: &MultiFaceSpec) -> Result<(), Vec<FaceSpecError>> {
    let mut errors = Vec::new();

    for face in &spec.faces {
        if face.name.trim().is_empty() {
            errors.push(FaceSpecError::EmptyFaceName {
                face_index: face.face_index,
            });
        } else if face.name.contains(" // ") {
            errors.push(FaceSpecError::FaceNameContainsDelimiter {
                face_index: face.face_index,
                name: face.name.clone(),
            });
        }
        if face.type_line.trim().is_empty() {
            errors.push(FaceSpecError::EmptyTypeLine {
                face_index: face.face_index,
            });
        }
    }

    match spec.layout {
        LayoutKind::Split => validate_split(spec, &mut errors),
        LayoutKind::Prepare => validate_prepare(spec, &mut errors),
        LayoutKind::Class => validate_class(spec, &mut errors),
        LayoutKind::Case => validate_case(spec, &mut errors),
        LayoutKind::Transform => validate_transform(spec, &mut errors),
        LayoutKind::ModalDfc => validate_modal_dfc(spec, &mut errors),
        LayoutKind::Adventure => validate_adventure(spec, &mut errors),
        LayoutKind::Flip => validate_flip(spec, &mut errors),
    }

    if errors.is_empty() {
        Ok(())
    } else {
        Err(errors)
    }
}

fn validate_split(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    let variant = spec.split_variant.unwrap_or(SplitVariant::Plain);
    let n = spec.faces.len();
    let valid_count = if spec.commander_legal {
        n == 2
    } else {
        matches!(n, 2 | 3 | 5)
    };
    if !valid_count {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Split,
            expected: if spec.commander_legal {
                "2"
            } else {
                "2, 3, or 5"
            },
            found: n,
        });
        return;
    }

    // CR 709.2: Every half of a split card must have a mana cost.
    for face in &spec.faces {
        if face.mana_cost.is_empty() {
            errors.push(FaceSpecError::UnexpectedEmptyManaCost {
                face_index: face.face_index,
                layout: LayoutKind::Split,
                reason: "every half of a split card requires a mana cost (CR 709.2)",
            });
        }
    }

    // CR 709.4b: When no complex symbols are present, printed mana_value must equal sum of halves.
    if let Some(printed_mv) = spec.printed_mana_value {
        if !spec.has_any_complex_mana_symbol() {
            let expected_mv = spec.combined_base_mana_value();
            if printed_mv != expected_mv {
                errors.push(FaceSpecError::SplitInvariantViolation {
                    variant,
                    detail: format!(
                        "CR 709.4b mana value mismatch: printed={printed_mv}, sum(faces)={expected_mv}"
                    ),
                });
            }
        }
    }

    match variant {
        SplitVariant::Plain => {}
        SplitVariant::Aftermath => {
            if n != 2 {
                errors.push(FaceSpecError::SplitInvariantViolation {
                    variant,
                    detail: format!("Aftermath requires exactly 2 faces, found {n}"),
                });
            } else {
                let face1 = &spec.faces[1];
                if face1.cast_zone != FaceCastZone::GraveyardOnly {
                    errors.push(FaceSpecError::InvalidFaceCastZone {
                        face_index: 1,
                        expected: FaceCastZone::GraveyardOnly,
                        found: face1.cast_zone,
                    });
                }
                let has_aftermath = face1.has_keyword("Aftermath")
                    || has_standalone_keyword_line(&face1.oracle_text, "Aftermath");
                if !has_aftermath {
                    errors.push(FaceSpecError::SplitInvariantViolation {
                        variant,
                        detail: "Aftermath secondary face missing 'Aftermath' keyword (CR 702.127)"
                            .to_string(),
                    });
                }
            }
        }
        SplitVariant::Fuse => {
            if n != 2 {
                errors.push(FaceSpecError::SplitInvariantViolation {
                    variant,
                    detail: format!("Fuse requires exactly 2 faces, found {n}"),
                });
            } else {
                for face in &spec.faces {
                    if face.cast_zone != FaceCastZone::HandOnly {
                        errors.push(FaceSpecError::InvalidFaceCastZone {
                            face_index: face.face_index,
                            expected: FaceCastZone::HandOnly,
                            found: face.cast_zone,
                        });
                    }
                    if !face.is_instant_or_sorcery() {
                        errors.push(FaceSpecError::SplitInvariantViolation {
                            variant,
                            detail: format!(
                                "Fuse face[{}] ({}) must be Instant or Sorcery, got {:?}",
                                face.face_index, face.name, face.type_line
                            ),
                        });
                    }
                }
                let any_fuse_text = spec.faces.iter().any(|f| {
                    f.has_keyword("Fuse") || has_standalone_keyword_line(&f.oracle_text, "Fuse")
                });
                if !any_fuse_text {
                    errors.push(FaceSpecError::SplitInvariantViolation {
                        variant,
                        detail: "Fuse split card missing 'Fuse' keyword line (CR 702.102)"
                            .to_string(),
                    });
                }
            }
        }
        SplitVariant::Room => {
            if n != 2 {
                errors.push(FaceSpecError::SplitInvariantViolation {
                    variant,
                    detail: format!("Room requires exactly 2 faces, found {n}"),
                });
            } else {
                for face in &spec.faces {
                    if !face.has_type("Enchantment") {
                        errors.push(FaceSpecError::SplitInvariantViolation {
                            variant,
                            detail: format!(
                                "Room face[{}] ({}) must have type Enchantment (CR 709.5)",
                                face.face_index, face.name
                            ),
                        });
                    }
                    if !face.has_subtype("Room") {
                        errors.push(FaceSpecError::SplitInvariantViolation {
                            variant,
                            detail: format!(
                                "Room face[{}] ({}) must have subtype Room (CR 709.5)",
                                face.face_index, face.name
                            ),
                        });
                    }
                }
            }
        }
    }
}

fn validate_prepare(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 2 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Prepare,
            expected: "2",
            found: spec.faces.len(),
        });
        return;
    }
    let primary = &spec.faces[0];
    let secondary = &spec.faces[1];
    if !primary.has_type("Creature") {
        errors.push(FaceSpecError::PrepareInvariantViolation(format!(
            "primary face ({}) must be a Creature, got {:?}",
            primary.name, primary.type_line
        )));
    }
    if !secondary.is_instant_or_sorcery() {
        errors.push(FaceSpecError::PrepareInvariantViolation(format!(
            "secondary face ({}) must be Instant or Sorcery, got {:?}",
            secondary.name, secondary.type_line
        )));
    }
    if primary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedEmptyManaCost {
            face_index: 0,
            layout: LayoutKind::Prepare,
            reason: "prepare creature face requires a mana cost",
        });
    }
    if secondary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedEmptyManaCost {
            face_index: 1,
            layout: LayoutKind::Prepare,
            reason: "prepare inset spell face requires a mana cost",
        });
    }
    if secondary.cast_zone != FaceCastZone::BattlefieldPreparedCopy {
        errors.push(FaceSpecError::InvalidFaceCastZone {
            face_index: 1,
            expected: FaceCastZone::BattlefieldPreparedCopy,
            found: secondary.cast_zone,
        });
    }
}

fn validate_class(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 1 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Class,
            expected: "1",
            found: spec.faces.len(),
        });
        return;
    }
    let face = &spec.faces[0];
    if !face.has_type("Enchantment") || !face.has_subtype("Class") {
        errors.push(FaceSpecError::ClassInvariantViolation(format!(
            "Class card must be Enchantment — Class, got {:?}",
            face.type_line
        )));
    }
    if spec.class_levels.is_empty() {
        errors.push(FaceSpecError::ClassInvariantViolation(
            "Class card must define at least one progressive level (CR 716)".to_string(),
        ));
        return;
    }
    let mut expected_level = 2u8;
    for lvl in &spec.class_levels {
        if lvl.level != expected_level {
            errors.push(FaceSpecError::ClassInvariantViolation(format!(
                "expected Class level {expected_level}, found {}",
                lvl.level
            )));
        }
        if lvl.cost_raw.trim().is_empty() {
            errors.push(FaceSpecError::ClassInvariantViolation(format!(
                "Class level {} has empty activation cost",
                lvl.level
            )));
        }
        expected_level = lvl.level.saturating_add(1);
    }
}

fn validate_case(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 1 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Case,
            expected: "1",
            found: spec.faces.len(),
        });
        return;
    }
    let face = &spec.faces[0];
    if !face.has_type("Enchantment") || !face.has_subtype("Case") {
        errors.push(FaceSpecError::CaseInvariantViolation(format!(
            "Case card must be Enchantment — Case, got {:?}",
            face.type_line
        )));
    }
    match &spec.case_spec {
        None => errors.push(FaceSpecError::CaseInvariantViolation(
            "missing parsed CaseSpec (CR 719)".to_string(),
        )),
        Some(cs) => {
            if cs.to_solve_text.trim().is_empty() {
                errors.push(FaceSpecError::CaseInvariantViolation(
                    "empty 'To solve' condition".to_string(),
                ));
            }
            if cs.solved_text.trim().is_empty() {
                errors.push(FaceSpecError::CaseInvariantViolation(
                    "empty 'Solved' ability text".to_string(),
                ));
            }
        }
    }
}

fn validate_transform(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 2 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Transform,
            expected: "2",
            found: spec.faces.len(),
        });
        return;
    }
    let back = &spec.faces[1];
    if !back.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedNonEmptyManaCost {
            face_index: 1,
            layout: LayoutKind::Transform,
            reason: "transform back face has no mana cost (CR 712.4/712.8e)",
        });
    }
    if back.cast_zone != FaceCastZone::NoneTransformBack {
        errors.push(FaceSpecError::InvalidFaceCastZone {
            face_index: 1,
            expected: FaceCastZone::NoneTransformBack,
            found: back.cast_zone,
        });
    }
}

fn validate_modal_dfc(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 2 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::ModalDfc,
            expected: "2",
            found: spec.faces.len(),
        });
        return;
    }
    for face in &spec.faces {
        if face.is_land() {
            if !face.mana_cost.is_empty() {
                errors.push(FaceSpecError::UnexpectedNonEmptyManaCost {
                    face_index: face.face_index,
                    layout: LayoutKind::ModalDfc,
                    reason: "Land face of modal_dfc must not have a mana cost",
                });
            }
        } else if face.mana_cost.is_empty() {
            errors.push(FaceSpecError::UnexpectedEmptyManaCost {
                face_index: face.face_index,
                layout: LayoutKind::ModalDfc,
                reason: "non-Land face of modal_dfc requires a mana cost",
            });
        }
    }
}

fn validate_adventure(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 2 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Adventure,
            expected: "2",
            found: spec.faces.len(),
        });
        return;
    }
    let primary = &spec.faces[0];
    let secondary = &spec.faces[1];
    // Primary face may be a Land (e.g., 5 Final Fantasy Town lands with Adventures).
    if !primary.is_land() && primary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedEmptyManaCost {
            face_index: 0,
            layout: LayoutKind::Adventure,
            reason: "non-Land primary face of adventure card requires a mana cost",
        });
    }
    if !secondary.is_instant_or_sorcery() {
        errors.push(FaceSpecError::AdventureInvariantViolation(format!(
            "secondary face ({}) must be Instant or Sorcery, got {:?}",
            secondary.name, secondary.type_line
        )));
    }
    if !(secondary.has_subtype("Adventure") || secondary.has_subtype("Omen")) {
        errors.push(FaceSpecError::AdventureInvariantViolation(format!(
            "secondary face ({}) must have subtype Adventure or Omen (CR 715), got {:?}",
            secondary.name, secondary.type_line
        )));
    }
    if secondary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedEmptyManaCost {
            face_index: 1,
            layout: LayoutKind::Adventure,
            reason: "Adventure/Omen secondary face requires a mana cost",
        });
    }
    if secondary.cast_zone != FaceCastZone::StackOnlySecondary {
        errors.push(FaceSpecError::InvalidFaceCastZone {
            face_index: 1,
            expected: FaceCastZone::StackOnlySecondary,
            found: secondary.cast_zone,
        });
    }
}

fn validate_flip(spec: &MultiFaceSpec, errors: &mut Vec<FaceSpecError>) {
    if spec.faces.len() != 2 {
        errors.push(FaceSpecError::InvalidFaceCount {
            layout: LayoutKind::Flip,
            expected: "2",
            found: spec.faces.len(),
        });
        return;
    }
    let primary = &spec.faces[0];
    let secondary = &spec.faces[1];
    if primary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedEmptyManaCost {
            face_index: 0,
            layout: LayoutKind::Flip,
            reason: "flip primary face requires a mana cost (CR 710)",
        });
    }
    if !secondary.mana_cost.is_empty() {
        errors.push(FaceSpecError::UnexpectedNonEmptyManaCost {
            face_index: 1,
            layout: LayoutKind::Flip,
            reason: "flip secondary face has no mana cost (CR 710.1b)",
        });
    }
    if secondary.cast_zone != FaceCastZone::NoneFlipBack {
        errors.push(FaceSpecError::InvalidFaceCastZone {
            face_index: 1,
            expected: FaceCastZone::NoneFlipBack,
            found: secondary.cast_zone,
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_and_validates_split_plain_hybrid() {
        let row = json!({
            "oracle_id": "test-assure",
            "name": "Assure // Assemble",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "split",
                "type_line": "Instant // Instant",
                "mana_cost": "{G/W}{G/W} // {4}{G}{W}",
                "mana_value": 8.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Assure",
                        "mana_cost": "{G/W}{G/W}",
                        "type_line": "Instant",
                        "oracle_text": "Put a +1/+1 counter on target creature. That creature gains indestructible until end of turn."
                    },
                    {
                        "name": "Assemble",
                        "mana_cost": "{4}{G}{W}",
                        "type_line": "Instant",
                        "oracle_text": "Create three 2/2 green and white Elf Knight creature tokens with vigilance."
                    }
                ]
            }
        });
        let spec = parse_multi_face_spec_from_enriched_json(&row).expect("parse Assure // Assemble");
        assert_eq!(spec.layout, LayoutKind::Split);
        assert_eq!(spec.split_variant, Some(SplitVariant::Plain));
        assert!(spec.has_any_complex_mana_symbol());
        assert_eq!(validate_multi_face_spec(&spec), Ok(()));
    }

    #[test]
    fn parses_and_validates_split_room() {
        let row = json!({
            "oracle_id": "test-room",
            "name": "Cramped Vents // Access Maze",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "split",
                "type_line": "Enchantment — Room // Enchantment — Room",
                "mana_cost": "{3}{B} // {5}{B}{B}",
                "mana_value": 11.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Cramped Vents",
                        "mana_cost": "{3}{B}",
                        "type_line": "Enchantment — Room",
                        "oracle_text": "When you unlock this door, this Room deals 6 damage to target creature an opponent controls."
                    },
                    {
                        "name": "Access Maze",
                        "mana_cost": "{5}{B}{B}",
                        "type_line": "Enchantment — Room",
                        "oracle_text": "Once during each of your turns, you may cast a spell from your hand by paying life."
                    }
                ]
            }
        });
        let spec = parse_multi_face_spec_from_enriched_json(&row).expect("parse Room");
        assert_eq!(spec.split_variant, Some(SplitVariant::Room));
        assert_eq!(spec.combined_base_mana_value(), 11);
        assert_eq!(validate_multi_face_spec(&spec), Ok(()));
    }

    #[test]
    fn parses_and_validates_split_aftermath_and_fuse() {
        let aftermath = json!({
            "oracle_id": "test-aftermath",
            "name": "Heaven // Earth",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "split",
                "type_line": "Instant // Sorcery",
                "mana_cost": "{X}{G} // {X}{R}{R}",
                "mana_value": 3.0,
                "keywords": ["Aftermath"],
                "faces": [
                    {
                        "name": "Heaven",
                        "mana_cost": "{X}{G}",
                        "type_line": "Instant",
                        "oracle_text": "Heaven deals X damage to each creature with flying."
                    },
                    {
                        "name": "Earth",
                        "mana_cost": "{X}{R}{R}",
                        "type_line": "Sorcery",
                        "oracle_text": "Aftermath (Cast this spell only from your graveyard. Then exile it.)\nEarth deals X damage to each creature without flying."
                    }
                ]
            }
        });
        let spec_a = parse_multi_face_spec_from_enriched_json(&aftermath).expect("parse Aftermath");
        assert_eq!(spec_a.split_variant, Some(SplitVariant::Aftermath));
        assert_eq!(spec_a.faces[1].cast_zone, FaceCastZone::GraveyardOnly);
        assert_eq!(validate_multi_face_spec(&spec_a), Ok(()));

        let fuse = json!({
            "oracle_id": "test-fuse",
            "name": "Breaking // Entering",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "split",
                "type_line": "Sorcery // Sorcery",
                "mana_cost": "{U}{B} // {4}{B}{R}",
                "mana_value": 8.0,
                "keywords": ["Mill", "Fuse"],
                "faces": [
                    {
                        "name": "Breaking",
                        "mana_cost": "{U}{B}",
                        "type_line": "Sorcery",
                        "oracle_text": "Target player mills eight cards.\nFuse (You may cast one or both halves of this card from your hand.)"
                    },
                    {
                        "name": "Entering",
                        "mana_cost": "{4}{B}{R}",
                        "type_line": "Sorcery",
                        "oracle_text": "Put a creature card from a graveyard onto the battlefield under your control.\nFuse (You may cast one or both halves of this card from your hand.)"
                    }
                ]
            }
        });
        let spec_f = parse_multi_face_spec_from_enriched_json(&fuse).expect("parse Fuse");
        assert_eq!(spec_f.split_variant, Some(SplitVariant::Fuse));
        assert_eq!(spec_f.faces[0].cast_zone, FaceCastZone::HandOnly);
        assert_eq!(spec_f.faces[1].cast_zone, FaceCastZone::HandOnly);
        assert_eq!(spec_f.combined_base_mana_value(), 8);
        assert_eq!(validate_multi_face_spec(&spec_f), Ok(()));
    }

    #[test]
    fn parses_and_validates_prepare_class_case() {
        let prepare = json!({
            "oracle_id": "test-prepare",
            "name": "Adventurous Eater // Have a Bite",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "prepare",
                "type_line": "Creature — Human Warlock // Sorcery",
                "mana_cost": "{2}{B} // {B}",
                "mana_value": 3.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Adventurous Eater",
                        "mana_cost": "{2}{B}",
                        "type_line": "Creature — Human Warlock",
                        "power": "3",
                        "toughness": "2",
                        "oracle_text": "This creature enters prepared."
                    },
                    {
                        "name": "Have a Bite",
                        "mana_cost": "{B}",
                        "type_line": "Sorcery",
                        "oracle_text": "Put a +1/+1 counter on target creature. You gain 1 life."
                    }
                ]
            }
        });
        let p = parse_multi_face_spec_from_enriched_json(&prepare).expect("parse prepare");
        assert_eq!(p.faces[1].cast_zone, FaceCastZone::BattlefieldPreparedCopy);
        assert_eq!(validate_multi_face_spec(&p), Ok(()));

        let class_row = json!({
            "oracle_id": "test-class",
            "name": "Stormchaser's Talent",
            "commander_legal": true,
            "oracle_text": "(Gain the next level as a sorcery to add its ability.)\nWhen this Class enters, create a 1/1 blue and red Otter creature token with prowess.\n{3}{U}: Level 2\nWhen this Class becomes level 2, return target instant or sorcery card from your graveyard to your hand.\n{5}{U}: Level 3\nWhenever you cast an instant or sorcery spell, create a 1/1 blue and red Otter creature token with prowess.",
            "printed": {
                "layout": "class",
                "type_line": "Enchantment — Class",
                "mana_cost": "{U}",
                "mana_value": 1.0,
                "keywords": [],
                "faces": []
            }
        });
        let c = parse_multi_face_spec_from_enriched_json(&class_row).expect("parse class");
        assert_eq!(c.class_levels.len(), 2);
        assert_eq!(c.class_levels[0].level, 2);
        assert_eq!(c.class_levels[1].level, 3);
        assert_eq!(validate_multi_face_spec(&c), Ok(()));

        let case_row = json!({
            "oracle_id": "test-case",
            "name": "Case of the Uneaten Feast",
            "commander_legal": true,
            "oracle_text": "Whenever a creature you control enters, you gain 1 life.\nTo solve — You've gained 5 or more life this turn. (If unsolved, solve at the beginning of your end step.)\nSolved — Sacrifice this Case: Creature cards in your graveyard gain \"You may cast this card from your graveyard\" until end of turn.",
            "printed": {
                "layout": "case",
                "type_line": "Enchantment — Case",
                "mana_cost": "{W}",
                "mana_value": 1.0,
                "keywords": ["Solved"],
                "faces": []
            }
        });
        let cs = parse_multi_face_spec_from_enriched_json(&case_row).expect("parse case");
        assert!(cs.case_spec.as_ref().expect("case_spec").has_reminder_text);
        assert_eq!(validate_multi_face_spec(&cs), Ok(()));
    }

    #[test]
    fn parses_and_validates_transform_mdfc_adventure_omen_land() {
        let transform = json!({
            "oracle_id": "test-transform",
            "name": "Ulvenwald Captive // Ulvenwald Abomination",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "transform",
                "type_line": "Creature — Werewolf Horror // Creature — Eldrazi Werewolf",
                "mana_cost": "{1}{G} // ",
                "mana_value": 2.0,
                "keywords": ["Transform", "Defender"],
                "faces": [
                    {
                        "name": "Ulvenwald Captive",
                        "mana_cost": "{1}{G}",
                        "type_line": "Creature — Werewolf Horror",
                        "power": "1",
                        "toughness": "2",
                        "oracle_text": "Defender\n{T}: Add {G}."
                    },
                    {
                        "name": "Ulvenwald Abomination",
                        "mana_cost": "",
                        "type_line": "Creature — Eldrazi Werewolf",
                        "power": "4",
                        "toughness": "6",
                        "oracle_text": "{T}: Add {C}{C}."
                    }
                ]
            }
        });
        let t = parse_multi_face_spec_from_enriched_json(&transform).expect("parse transform");
        assert_eq!(validate_multi_face_spec(&t), Ok(()));

        let mdfc = json!({
            "oracle_id": "test-mdfc",
            "name": "Witch Enchanter // Witch-Blessed Meadow",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "modal_dfc",
                "type_line": "Creature — Human Warlock // Land",
                "mana_cost": "{3}{W} // ",
                "mana_value": 4.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Witch Enchanter",
                        "mana_cost": "{3}{W}",
                        "type_line": "Creature — Human Warlock",
                        "power": "2",
                        "toughness": "2",
                        "oracle_text": "When this creature enters, destroy target artifact or enchantment."
                    },
                    {
                        "name": "Witch-Blessed Meadow",
                        "mana_cost": "",
                        "type_line": "Land",
                        "oracle_text": "{T}: Add {W}."
                    }
                ]
            }
        });
        let m = parse_multi_face_spec_from_enriched_json(&mdfc).expect("parse modal_dfc");
        assert_eq!(validate_multi_face_spec(&m), Ok(()));

        let town_adv = json!({
            "oracle_id": "test-town-adv",
            "name": "Lindblum, Industrial Regency // Mage Siege",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "adventure",
                "type_line": "Land — Town // Instant — Adventure",
                "mana_cost": " // {2}{R}",
                "mana_value": 0.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Lindblum, Industrial Regency",
                        "mana_cost": "",
                        "type_line": "Land — Town",
                        "oracle_text": "{T}: Add {R}."
                    },
                    {
                        "name": "Mage Siege",
                        "mana_cost": "{2}{R}",
                        "type_line": "Instant — Adventure",
                        "oracle_text": "Create a 0/1 black Wizard creature token."
                    }
                ]
            }
        });
        let ta = parse_multi_face_spec_from_enriched_json(&town_adv).expect("parse land adventure");
        assert_eq!(ta.adventure_subtype, Some(AdventureSubtype::Adventure));
        assert_eq!(validate_multi_face_spec(&ta), Ok(()));

        let omen = json!({
            "oracle_id": "test-omen",
            "name": "Marang River Regent // Coil and Catch",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "adventure",
                "type_line": "Creature — Dragon // Instant — Omen",
                "mana_cost": "{4}{U}{U} // {3}{U}",
                "mana_value": 6.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Marang River Regent",
                        "mana_cost": "{4}{U}{U}",
                        "type_line": "Creature — Dragon",
                        "power": "6",
                        "toughness": "7",
                        "oracle_text": "Flying"
                    },
                    {
                        "name": "Coil and Catch",
                        "mana_cost": "{3}{U}",
                        "type_line": "Instant — Omen",
                        "oracle_text": "Draw three cards, then discard a card."
                    }
                ]
            }
        });
        let o = parse_multi_face_spec_from_enriched_json(&omen).expect("parse omen");
        assert_eq!(o.adventure_subtype, Some(AdventureSubtype::Omen));
        assert_eq!(validate_multi_face_spec(&o), Ok(()));
    }

    #[test]
    fn validator_rejects_cr_invariant_violations() {
        let bad_split = json!({
            "oracle_id": "bad-split",
            "name": "Bad // Room",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "split",
                "type_line": "Enchantment — Room // Enchantment — Room",
                "mana_cost": "{1}{B} // {2}{B}",
                "mana_value": 9.0,
                "keywords": [],
                "faces": [
                    {
                        "name": "Bad",
                        "mana_cost": "{1}{B}",
                        "type_line": "Enchantment — Room",
                        "oracle_text": ""
                    },
                    {
                        "name": "Room",
                        "mana_cost": "{2}{B}",
                        "type_line": "Enchantment — Room",
                        "oracle_text": ""
                    }
                ]
            }
        });
        let spec = parse_multi_face_spec_from_enriched_json(&bad_split).expect("parse bad room");
        let errs = validate_multi_face_spec(&spec).expect_err("must reject bad CR 709.4b MV");
        assert!(errs
            .iter()
            .any(|e| matches!(e, FaceSpecError::SplitInvariantViolation { .. })));

        let bad_transform = json!({
            "oracle_id": "bad-transform",
            "name": "Front // Back",
            "commander_legal": true,
            "oracle_text": "",
            "printed": {
                "layout": "transform",
                "type_line": "Creature // Creature",
                "mana_cost": "{1}{G} // {2}{G}",
                "mana_value": 2.0,
                "keywords": ["Transform"],
                "faces": [
                    {
                        "name": "Front",
                        "mana_cost": "{1}{G}",
                        "type_line": "Creature",
                        "oracle_text": ""
                    },
                    {
                        "name": "Back",
                        "mana_cost": "{2}{G}",
                        "type_line": "Creature",
                        "oracle_text": ""
                    }
                ]
            }
        });
        let bt = parse_multi_face_spec_from_enriched_json(&bad_transform).expect("parse bad xform");
        let bt_errs = validate_multi_face_spec(&bt).expect_err("must reject transform back mc");
        assert!(bt_errs.iter().any(|e| matches!(
            e,
            FaceSpecError::UnexpectedNonEmptyManaCost {
                face_index: 1,
                layout: LayoutKind::Transform,
                ..
            }
        )));
    }
}
