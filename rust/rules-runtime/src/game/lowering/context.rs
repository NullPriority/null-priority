//! Scoped lowering context, error/result types, projection outputs, and strict JSON helpers.
//!
//! Directly reuses `crate::game::artifacts::*` as the single source of truth.

use crate::game::artifacts::{CardDefinition, CardType, Keyword, ManaColor, TokenDefinition};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::fmt;

use super::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LoweringError {
    pub message: String,
    pub upstream: bool,
}

impl LoweringError {
    pub fn native(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            upstream: false,
        }
    }

    pub fn upstream(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            upstream: true,
        }
    }
}

impl fmt::Display for LoweringError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.message)
    }
}

impl std::error::Error for LoweringError {}

pub type LoweringResult<T> = Result<T, LoweringError>;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CardStatus {
    Lowered,
    BlockedNative,
    BlockedUpstream,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct AbilityFinding {
    pub key: String,
    pub ability_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub line: Option<u32>,
    pub event: String,
    pub active_zone: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub template_id: Option<String>,
    pub capabilities: Vec<String>,
    pub effect_ops: Vec<String>,
    pub handler_ids: Vec<String>,
    pub status: CardStatus,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub native_kind: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub native_ops: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub qualified_keyword_tags: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub nonfunctional_ability_word: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CardProjection {
    pub oracle_id: String,
    pub name: String,
    pub status: CardStatus,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub card: Option<CardDefinition>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub derivatives: Vec<TokenDefinition>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub findings: Vec<AbilityFinding>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub card_issue: Option<String>,
}

#[derive(Clone, Copy, Debug)]
pub struct LoweringContext<'a> {
    pub record: &'a CardRecord,
    pub program: &'a CardProgram,
    pub face: Option<&'a FaceIR>,
    pub schema_version: u16,
    pub current_ability: Option<&'a AbilityIR>,
    pub current_instruction_index: Option<usize>,
    pub current_mode: Option<u8>,
}

impl<'a> LoweringContext<'a> {
    pub fn new(record: &'a CardRecord, program: &'a CardProgram, schema_version: u16) -> Self {
        let default_face = (program.faces.len() == 1).then(|| &program.faces[0]);
        Self {
            record,
            program,
            face: default_face,
            schema_version,
            current_ability: None,
            current_instruction_index: None,
            current_mode: None,
        }
    }

    pub fn for_ability(&self, ability: &'a AbilityIR) -> LoweringResult<Self> {
        let face = match ability.resolved_face_id() {
            Some(face_id) => self
                .program
                .faces
                .iter()
                .find(|candidate| candidate.face_id == face_id)
                .ok_or_else(|| {
                    LoweringError::native(format!(
                        "ability {:?} references unknown face {face_id:?}",
                        ability.key
                    ))
                })?,
            None => {
                if self.record.faces.is_empty() && self.program.faces.len() == 1 {
                    &self.program.faces[0]
                } else {
                    return Err(LoweringError::native(
                        "ability has no unambiguous verified original printed face",
                    ));
                }
            }
        };
        Ok(Self {
            record: self.record,
            program: self.program,
            face: Some(face),
            schema_version: self.schema_version,
            current_ability: Some(ability),
            current_instruction_index: None,
            current_mode: None,
        })
    }

    pub fn for_instruction(&self, index: usize) -> Self {
        Self {
            current_instruction_index: Some(index),
            ..*self
        }
    }

    pub fn for_mode(&self, mode: u8) -> LoweringResult<Self> {
        if self.schema_version < 4 {
            return Err(LoweringError::native(
                "modal instruction scoping requires schema-v4 or newer",
            ));
        }
        Ok(Self {
            current_mode: Some(mode),
            ..*self
        })
    }

    pub fn with_face(&self, face: &'a FaceIR) -> Self {
        Self {
            face: Some(face),
            ..*self
        }
    }

    pub fn is_current_face(&self, ability: &AbilityIR) -> bool {
        let Some(current) = self.face else {
            return false;
        };
        match ability.resolved_face_id() {
            Some(face_id) => face_id == current.face_id,
            None => self.record.faces.is_empty() && self.program.faces.len() == 1,
        }
    }

    pub fn has_capability(&self, capability: &str) -> bool {
        self.current_ability
            .is_some_and(|ability| ability.has_capability(capability))
    }

    pub fn require_version(&self, min_version: u16, feature: &str) -> LoweringResult<()> {
        if self.schema_version < min_version {
            return Err(LoweringError::native(format!(
                "{feature} requires schema-v{min_version} (got v{})",
                self.schema_version
            )));
        }
        Ok(())
    }

    pub fn parse_card_types(&self, raw_types: &[String]) -> LoweringResult<Vec<CardType>> {
        let mut parsed = Vec::with_capacity(raw_types.len());
        for raw in raw_types {
            let card_type = card_type_from_name(raw).ok_or_else(|| {
                LoweringError::native(format!("unsupported card type {raw:?}"))
            })?;
            if matches!(card_type, CardType::Planeswalker | CardType::Battle)
                && self.schema_version < 6
            {
                return Err(LoweringError::native(format!(
                    "card type {raw:?} requires schema-v6"
                )));
            }
            if !parsed.contains(&card_type) {
                parsed.push(card_type);
            }
        }
        parsed.sort();
        Ok(parsed)
    }

    pub fn parse_keywords(names: impl IntoIterator<Item = impl AsRef<str>>) -> LoweringResult<Vec<Keyword>> {
        let mut parsed = Vec::new();
        for name in names {
            let raw = name.as_ref();
            let keyword = keyword_from_name(raw).ok_or_else(|| {
                LoweringError::native(format!("unsupported compiled printed keyword {raw:?}"))
            })?;
            if !parsed.contains(&keyword) {
                parsed.push(keyword);
            }
        }
        parsed.sort();
        Ok(parsed)
    }

    pub fn parse_colors(
        symbols: impl IntoIterator<Item = impl AsRef<str>>,
        allow_colorless: bool,
    ) -> LoweringResult<Vec<ManaColor>> {
        let mut parsed = Vec::new();
        for symbol in symbols {
            let raw = symbol.as_ref();
            let color = mana_color_from_symbol(raw).ok_or_else(|| {
                LoweringError::native(format!("unsupported mana color {raw:?}"))
            })?;
            if color == ManaColor::Colorless && !allow_colorless {
                return Err(LoweringError::native(
                    "colorless cannot appear in printed color or color identity lists",
                ));
            }
            if !parsed.contains(&color) {
                parsed.push(color);
            }
        }
        Ok(parsed)
    }
}

/// Map a normalized lowercase card type token to `artifacts::CardType`.
pub fn card_type_from_name(name: &str) -> Option<CardType> {
    match name.trim().to_ascii_lowercase().as_str() {
        "land" => Some(CardType::Land),
        "creature" => Some(CardType::Creature),
        "artifact" => Some(CardType::Artifact),
        "enchantment" => Some(CardType::Enchantment),
        "instant" => Some(CardType::Instant),
        "sorcery" => Some(CardType::Sorcery),
        "planeswalker" => Some(CardType::Planeswalker),
        "battle" => Some(CardType::Battle),
        _ => None,
    }
}

/// Map a keyword name (spaces, hyphens, or underscores, case-insensitive) to `artifacts::Keyword`.
pub fn keyword_from_name(name: &str) -> Option<Keyword> {
    let normalized = name
        .trim()
        .to_ascii_lowercase()
        .replace(['-', ' '], "_");
    match normalized.as_str() {
        "flying" => Some(Keyword::Flying),
        "reach" => Some(Keyword::Reach),
        "vigilance" => Some(Keyword::Vigilance),
        "haste" => Some(Keyword::Haste),
        "defender" => Some(Keyword::Defender),
        "first_strike" => Some(Keyword::FirstStrike),
        "double_strike" => Some(Keyword::DoubleStrike),
        "trample" => Some(Keyword::Trample),
        "deathtouch" => Some(Keyword::Deathtouch),
        "lifelink" => Some(Keyword::Lifelink),
        "menace" => Some(Keyword::Menace),
        "hexproof" => Some(Keyword::Hexproof),
        "shroud" => Some(Keyword::Shroud),
        "indestructible" => Some(Keyword::Indestructible),
        "phasing" => Some(Keyword::Phasing),
        "banding" => Some(Keyword::Banding),
        _ => None,
    }
}

/// Map a color symbol (`W`, `U`, `B`, `R`, `G`, `C`) or name to `artifacts::ManaColor`.
pub fn mana_color_from_symbol(symbol: &str) -> Option<ManaColor> {
    match symbol.trim().to_ascii_lowercase().as_str() {
        "w" | "white" => Some(ManaColor::White),
        "u" | "blue" => Some(ManaColor::Blue),
        "b" | "black" => Some(ManaColor::Black),
        "r" | "red" => Some(ManaColor::Red),
        "g" | "green" => Some(ManaColor::Green),
        "c" | "colorless" => Some(ManaColor::Colorless),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Strict JSON value helpers (reject floats, booleans, strings for ints, etc.)
// ---------------------------------------------------------------------------

pub fn exact_u64(value: &Value, label: &str) -> LoweringResult<u64> {
    value
        .as_u64()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an unsigned integer")))
}

pub fn exact_u32(value: &Value, label: &str) -> LoweringResult<u32> {
    let raw = exact_u64(value, label)?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label} exceeds u32 range ({raw})")))
}

pub fn exact_u16(value: &Value, label: &str) -> LoweringResult<u16> {
    let raw = exact_u64(value, label)?;
    u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label} exceeds u16 range ({raw})")))
}

pub fn exact_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    let raw = value
        .as_i64()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an integer")))?;
    i32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label} exceeds i32 range ({raw})")))
}

pub fn exact_bool(value: &Value, label: &str) -> LoweringResult<bool> {
    value
        .as_bool()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a boolean")))
}

pub fn exact_str<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a str> {
    value
        .as_str()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a string")))
}

pub fn require_keys<'a>(
    value: &'a Value,
    required: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let object = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    for key in required {
        if !object.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key {key:?}"
            )));
        }
    }
    Ok(object)
}

pub fn allow_keys<'a>(
    value: &'a Value,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let object = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    for key in object.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected key {key:?}"
            )));
        }
    }
    Ok(object)
}

pub fn is_version_one(value: &Value) -> bool {
    value.as_u64() == Some(1)
}
