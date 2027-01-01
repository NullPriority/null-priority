//! Scoped lowering context, error/result types, projection outputs, and strict JSON helpers.
//!
//! Directly reuses `np_card_program::artifacts::*` as the single source of truth.

pub use np_card_program::artifacts::instruction_path::MAX_CHILD_DEPTH;
use np_card_program::artifacts::instruction_path::{
    InstructionBranch, InstructionChild, InstructionPath,
};
use np_card_program::artifacts::{
    CardDefinition, CardType, Keyword, ManaColor, TokenDefinition,
};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Number, Value};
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
    pub instruction_children: [Option<InstructionChild>; MAX_CHILD_DEPTH],
    pub instruction_child_depth: u8,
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
            instruction_children: [None; MAX_CHILD_DEPTH],
            instruction_child_depth: 0,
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
            instruction_children: [None; MAX_CHILD_DEPTH],
            instruction_child_depth: 0,
            current_mode: None,
        })
    }

    pub fn for_instruction(&self, index: usize) -> Self {
        Self {
            current_instruction_index: Some(index),
            instruction_children: [None; MAX_CHILD_DEPTH],
            instruction_child_depth: 0,
            ..*self
        }
    }

    pub fn with_instruction_child(&self, branch: InstructionBranch, index: usize) -> Self {
        let mut next = *self;
        let depth = usize::from(self.instruction_child_depth);
        if depth < MAX_CHILD_DEPTH {
            if let Ok(slot) = u16::try_from(index) {
                next.instruction_children[depth] = Some(InstructionChild { branch, slot });
                next.instruction_child_depth = self.instruction_child_depth + 1;
            }
        }
        next
    }

    pub fn instruction_path(&self) -> Option<InstructionPath> {
        let root = self.current_instruction_index?;
        let mut path = InstructionPath::flat(root)?;
        let depth = usize::from(self.instruction_child_depth).min(MAX_CHILD_DEPTH);
        for child in self.instruction_children[..depth].iter().flatten() {
            path = path.child(child.branch, usize::from(child.slot))?;
        }
        Some(path)
    }

    pub fn has_instruction_children(&self) -> bool {
        self.instruction_child_depth > 0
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

    /// Printed mana authority belongs to the current face on a multi-face card.
    /// Never inherit the front price or trust a mismatched program face.
    pub fn active_printed_mana_cost(&self) -> Option<&'a str> {
        if !self.record.is_multiface() {
            return self.record.mana_cost.as_deref();
        }
        let face = self.face?;
        let ability = self.current_ability?;
        if !self.is_current_face(ability) {
            return None;
        }
        let mut matching = self
            .record
            .faces
            .iter()
            .filter(|candidate| candidate.face_id == face.face_id);
        let printed = matching.next()?;
        if matching.next().is_some() || printed.mana_cost != face.mana_cost {
            return None;
        }
        printed.mana_cost.as_deref()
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
            let card_type = card_type_from_name(raw)
                .ok_or_else(|| LoweringError::native(format!("unsupported card type {raw:?}")))?;
            if matches!(
                card_type,
                CardType::Planeswalker | CardType::Battle | CardType::Kindred
            ) && self.schema_version < 6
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

    pub fn parse_keywords(
        names: impl IntoIterator<Item = impl AsRef<str>>,
    ) -> LoweringResult<Vec<Keyword>> {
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
            let color = mana_color_from_symbol(raw)
                .ok_or_else(|| LoweringError::native(format!("unsupported mana color {raw:?}")))?;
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

/// Return true when `name` refers to the CR `Kindred` card type (formerly `Tribal`).
pub fn is_kindred_type_name(name: &str) -> bool {
    matches!(
        name.trim().to_ascii_lowercase().as_str(),
        "kindred" | "tribal"
    )
}

/// Map a normalized lowercase card type token to `artifacts::CardType`.
///
/// `"planeswalker"`, `"battle"`, and `"kindred"` / `"tribal"` are gated for
/// schema-v6 in `LoweringContext::parse_card_types`.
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
        "kindred" | "tribal" => Some(CardType::Kindred),
        _ => None,
    }
}

/// Normalized CR evergreen/deciduous keyword names queued for S01 `artifacts::Keyword`
/// alignment. Emptied once all 40 variants are mapped in `keyword_from_name`.
pub const S01_PENDING_KEYWORDS: &[(&str, &str)] = &[];

/// Map a keyword name (spaces, hyphens, or underscores, case-insensitive) to `artifacts::Keyword`.
pub fn keyword_from_name(name: &str) -> Option<Keyword> {
    let normalized = name.trim().to_ascii_lowercase().replace(['-', ' '], "_");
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
        "annihilator" => Some(Keyword::Annihilator),
        "battle_cry" => Some(Keyword::BattleCry),
        "cascade" => Some(Keyword::Cascade),
        "changeling" => Some(Keyword::Changeling),
        "convoke" => Some(Keyword::Convoke),
        "decayed" => Some(Keyword::Decayed),
        "delve" => Some(Keyword::Delve),
        "dethrone" => Some(Keyword::Dethrone),
        "devoid" => Some(Keyword::Devoid),
        "exalted" => Some(Keyword::Exalted),
        "extort" => Some(Keyword::Extort),
        "fear" => Some(Keyword::Fear),
        "flanking" => Some(Keyword::Flanking),
        "flash" => Some(Keyword::Flash),
        "forestwalk" => Some(Keyword::Forestwalk),
        "horsemanship" => Some(Keyword::Horsemanship),
        "infect" => Some(Keyword::Infect),
        "intimidate" => Some(Keyword::Intimidate),
        "islandwalk" => Some(Keyword::Islandwalk),
        "artifact_landwalk" => Some(Keyword::ArtifactLandwalk),
        "legendary_landwalk" => Some(Keyword::LegendaryLandwalk),
        "nonbasic_landwalk" => Some(Keyword::NonbasicLandwalk),
        "snow_landwalk" => Some(Keyword::SnowLandwalk),
        "snow_forestwalk" => Some(Keyword::SnowForestwalk),
        "snow_swampwalk" => Some(Keyword::SnowSwampwalk),
        "desertwalk" => Some(Keyword::Desertwalk),
        "melee" => Some(Keyword::Melee),
        "modular" => Some(Keyword::Modular),
        "mountainwalk" => Some(Keyword::Mountainwalk),
        "myriad" => Some(Keyword::Myriad),
        "persist" => Some(Keyword::Persist),
        "plainswalk" => Some(Keyword::Plainswalk),
        "protection" => Some(Keyword::Protection),
        "prowess" => Some(Keyword::Prowess),
        "rebound" => Some(Keyword::Rebound),
        "riot" => Some(Keyword::Riot),
        "shadow" => Some(Keyword::Shadow),
        "skulk" => Some(Keyword::Skulk),
        "split_second" => Some(Keyword::SplitSecond),
        "storm" => Some(Keyword::Storm),
        "sunburst" => Some(Keyword::Sunburst),
        "swampwalk" => Some(Keyword::Swampwalk),
        "toxic" => Some(Keyword::Toxic),
        "training" => Some(Keyword::Training),
        "undying" => Some(Keyword::Undying),
        "ward" => Some(Keyword::Ward),
        "wither" => Some(Keyword::Wither),
        _ => None,
    }
}

/// Look up the planned S01 `artifacts::Keyword` variant name for an unported keyword string.
pub fn pending_s01_keyword_variant(name: &str) -> Option<&'static str> {
    let normalized = name.trim().to_ascii_lowercase().replace(['-', ' '], "_");
    S01_PENDING_KEYWORDS
        .iter()
        .find(|(key, _)| *key == normalized)
        .map(|(_, variant)| *variant)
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

pub fn exact_nonempty_str<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a str> {
    let text = exact_str(value, label)?;
    if text.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty string"
        )));
    }
    Ok(text)
}

pub fn exact_str_list<'a>(value: &'a Value, label: &str) -> LoweringResult<Vec<&'a str>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON array")))?;
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        out.push(exact_str(item, &format!("{label}[{index}]"))?);
    }
    Ok(out)
}

fn exact_number_eq(left: &Number, right: &Number) -> bool {
    match (left.as_u64(), right.as_u64()) {
        (Some(a), Some(b)) => return a == b,
        (Some(_), None) | (None, Some(_)) => return false,
        (None, None) => {}
    }
    match (left.as_i64(), right.as_i64()) {
        (Some(a), Some(b)) => return a == b,
        (Some(_), None) | (None, Some(_)) => return false,
        (None, None) => {}
    }
    let ls = left.to_string();
    let rs = right.to_string();
    let l_float = ls.contains(['.', 'e', 'E']);
    let r_float = rs.contains(['.', 'e', 'E']);
    if l_float != r_float {
        return false;
    }
    if l_float {
        match (ls.parse::<f64>(), rs.parse::<f64>()) {
            (Ok(a), Ok(b)) if a.is_finite() && b.is_finite() => a == b,
            _ => ls == rs,
        }
    } else {
        // Exact integer outside i64/u64 range under serde_json arbitrary_precision.
        ls == rs
    }
}

/// Strict recursive JSON equality that avoids conflating booleans, strings,
/// integers, floats, and out-of-range arbitrary-precision numbers.
pub fn exact_json_eq(left: &Value, right: &Value) -> bool {
    match (left, right) {
        (Value::Null, Value::Null) => true,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::String(a), Value::String(b)) => a == b,
        (Value::Number(a), Value::Number(b)) => exact_number_eq(a, b),
        (Value::Array(a), Value::Array(b)) => {
            a.len() == b.len() && a.iter().zip(b).all(|(x, y)| exact_json_eq(x, y))
        }
        (Value::Object(a), Value::Object(b)) => {
            a.len() == b.len()
                && a.iter()
                    .all(|(k, v)| b.get(k).is_some_and(|rv| exact_json_eq(v, rv)))
        }
        _ => false,
    }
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

pub fn has_exact_keys<'a>(
    value: &'a Value,
    keys: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let object = require_keys(value, keys, label)?;
    allow_keys(value, keys, label)?;
    Ok(object)
}

pub fn is_version_one(value: &Value) -> bool {
    value.as_u64() == Some(1)
}

pub fn require_version_one(value: &Value, label: &str) -> LoweringResult<()> {
    if is_version_one(value) {
        Ok(())
    } else {
        Err(LoweringError::native(format!(
            "{label} must be schema version 1"
        )))
    }
}

/// Shared native lowering error constructor consolidated from duplicate module-local helpers.
pub fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

/// Borrow a string field from a JSON object map without coercing non-string values.
pub fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

/// Extract a JSON unsigned integer that fits exactly in `u16`.
pub fn as_u16(val: &Value) -> Option<u16> {
    val.as_u64().and_then(|n| u16::try_from(n).ok())
}

/// Require a named key to be present on a JSON object map.
pub fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required field `{key}`")))
}

/// Return true when a JSON object map has exactly the listed keys.
pub fn exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

pub fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

/// Return true when lowering a resolving spell on the stack.
pub fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

/// Fail closed unless the lowering context targets schema version 6 or newer.
pub fn require_v6(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!("{op} requires schema version 6+")));
    }
    Ok(())
}

/// Fail closed unless `schema_version >= 6` (error wording: `"{label} requires schema_version >= 6, got {schema_version}"`).
pub fn require_v6_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!(
            "{label} requires schema_version >= 6, got {schema_version}"
        )));
    }
    Ok(())
}

/// Fail closed unless `schema_version >= 6` (error wording: `"{label} requires schema version 6+"`).
pub fn require_v6_version_plus(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!("{label} requires schema version 6+")));
    }
    Ok(())
}

/// Fail closed unless `schema_version >= 6` (error wording: `"{label} requires schema_version >= 6 (got {schema_version})"`).
pub fn require_v6_version_paren(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!(
            "{label} requires schema_version >= 6 (got {schema_version})"
        )));
    }
    Ok(())
}

/// Require a JSON object map to have exactly `expected` keys (`"{label} has unsupported field ..."` / `"{label} missing required field ..."`).
pub fn require_exact_fields_labeled(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Require a JSON object map to have exactly `expected` instruction fields (`"unexpected instruction fields: got ..., expected ..."`).
pub fn require_exact_instruction_fields(
    map: &Map<String, Value>,
    expected: &[&str],
) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "unexpected instruction fields: got {:?}, expected {:?}",
            map.keys().collect::<std::collections::BTreeSet<_>>(),
            expected
        )))
    }
}

/// Require a JSON object map to have exactly `expected` keys (`"unexpected key ... in {label}"` / `"missing required key ... in {label}"`).
pub fn require_exact_keys_in_label(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected key `{key}` in {label}")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key `{key}` in {label}")));
        }
    }
    Ok(())
}

/// Reject any field on `map` not listed in `allowed` (`"unsupported field `{key}` in `{op}`"`).
pub fn require_allowed_keys_in_op(
    map: &Map<String, Value>,
    allowed: &[&str],
    op: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unsupported field `{key}` in `{op}`")));
        }
    }
    Ok(())
}

/// Require a JSON object map to have exactly `required` keys for `op`.
pub fn require_exact_keys_for_op(
    map: &Map<String, Value>,
    required: &[&str],
    op: &str,
) -> LoweringResult<()> {
    require_allowed_keys_in_op(map, required, op)?;
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Return whether every JSON field belongs to the admitted target or modal schema.
pub fn has_only_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.keys().all(|key| allowed.contains(&key.as_str()))
}

pub fn reject_unknown_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    message: &'static str,
) -> LoweringResult<()> {
    if has_only_keys(map, allowed) {
        Ok(())
    } else {
        Err(LoweringError::native(message))
    }
}

/// Validate the closed identifier alphabet used by captured cost instances.
pub fn is_valid_instance_id(value: &str) -> bool {
    !value.is_empty()
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'-'))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::collections::BTreeSet;

    fn sample_context<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        LoweringContext::new(record, program, schema_version)
    }

    #[test]
    fn card_type_parsing_gates_planeswalker_battle_and_kindred() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };

        let v5 = sample_context(&record, &program, 5);
        assert!(v5.parse_card_types(&["planeswalker".to_string()]).is_err());
        assert!(v5.parse_card_types(&["battle".to_string()]).is_err());
        assert!(
            v5.parse_card_types(&["kindred".to_string()])
                .unwrap_err()
                .message
                .contains("schema-v6")
        );
        assert!(is_kindred_type_name("Tribal"));
        assert!(is_kindred_type_name(" kindred "));
        assert!(!is_kindred_type_name("creature"));

        let v6 = sample_context(&record, &program, 6);
        assert_eq!(
            v6.parse_card_types(&["creature".to_string(), "artifact".to_string()])
                .unwrap(),
            vec![CardType::Creature, CardType::Artifact]
        );
        assert_eq!(
            v6.parse_card_types(&["planeswalker".to_string()]).unwrap(),
            vec![CardType::Planeswalker]
        );
        assert_eq!(
            v6.parse_card_types(&["battle".to_string()]).unwrap(),
            vec![CardType::Battle]
        );
        assert_eq!(
            v6.parse_card_types(&["tribal".to_string()]).unwrap(),
            vec![CardType::Kindred]
        );
        assert_eq!(
            v6.parse_card_types(&["kindred".to_string()]).unwrap(),
            vec![CardType::Kindred]
        );
    }

    #[test]
    fn keyword_tables_are_disjoint_and_unique() {
        assert!(S01_PENDING_KEYWORDS.is_empty());
        assert_eq!(
            keyword_from_name("First Strike"),
            Some(Keyword::FirstStrike)
        );
        assert_eq!(
            keyword_from_name("double-strike"),
            Some(Keyword::DoubleStrike)
        );
        assert_eq!(keyword_from_name("phasing"), Some(Keyword::Phasing));
        assert_eq!(keyword_from_name("Flash"), Some(Keyword::Flash));
        assert_eq!(
            keyword_from_name("split second"),
            Some(Keyword::SplitSecond)
        );
        assert_eq!(keyword_from_name("battle-cry"), Some(Keyword::BattleCry));
        assert_eq!(keyword_from_name("ward"), Some(Keyword::Ward));
        assert_eq!(keyword_from_name("wither"), Some(Keyword::Wither));
        assert_eq!(pending_s01_keyword_variant("Flash"), None);
        assert_eq!(pending_s01_keyword_variant("split second"), None);

        for name in [
            "annihilator",
            "battle_cry",
            "cascade",
            "changeling",
            "convoke",
            "decayed",
            "delve",
            "dethrone",
            "devoid",
            "exalted",
            "extort",
            "fear",
            "flanking",
            "flash",
            "forestwalk",
            "horsemanship",
            "infect",
            "intimidate",
            "islandwalk",
            "melee",
            "modular",
            "mountainwalk",
            "myriad",
            "persist",
            "plainswalk",
            "protection",
            "prowess",
            "rebound",
            "riot",
            "shadow",
            "skulk",
            "split_second",
            "storm",
            "sunburst",
            "swampwalk",
            "toxic",
            "training",
            "undying",
            "ward",
            "wither",
        ] {
            assert!(
                keyword_from_name(name).is_some(),
                "expected S01 keyword {name} to map to Keyword variant"
            );
        }

        let mut seen = BTreeSet::new();
        for (name, variant) in S01_PENDING_KEYWORDS {
            assert!(seen.insert(*name), "duplicate S01 keyword {name}");
            assert!(
                keyword_from_name(name).is_none(),
                "S01 pending keyword {name} already mapped to {variant}"
            );
            assert!(variant.starts_with("Keyword::"));
        }
    }

    #[test]
    fn strict_json_helpers_reject_coercion_and_empty_strings() {
        assert_eq!(exact_nonempty_str(&json!("ok"), "f").unwrap(), "ok");
        assert!(exact_nonempty_str(&json!("   "), "f").is_err());
        assert!(exact_nonempty_str(&json!(1), "f").is_err());

        assert_eq!(
            exact_str_list(&json!(["a", "b"]), "list").unwrap(),
            vec!["a", "b"]
        );
        assert!(exact_str_list(&json!(["a", 2]), "list").is_err());
        assert!(exact_str_list(&json!("a"), "list").is_err());

        let value = json!({"a": 1, "b": 2});
        let obj = has_exact_keys(&value, &["a", "b"], "obj").unwrap();
        assert_eq!(obj.len(), 2);
        assert!(has_exact_keys(&json!({"a": 1}), &["a", "b"], "obj").is_err());
        assert!(has_exact_keys(&json!({"a": 1, "b": 2, "c": 3}), &["a", "b"], "obj").is_err());

        assert!(require_version_one(&json!(1), "v").is_ok());
        assert!(require_version_one(&json!(true), "v").is_err());
        assert!(require_version_one(&json!(1.0), "v").is_err());
        assert!(require_version_one(&json!("1"), "v").is_err());
        assert!(require_version_one(&json!(2), "v").is_err());
    }

    #[test]
    fn exact_json_eq_avoids_arbitrary_precision_conflation() {
        assert!(exact_json_eq(&json!(1), &json!(1)));
        assert!(!exact_json_eq(&json!(1), &json!(1.0)));
        assert!(!exact_json_eq(&json!(-5), &json!(-5.0)));
        assert!(!exact_json_eq(&json!(1), &json!(true)));
        assert!(!exact_json_eq(&json!(1), &json!("1")));
        assert!(exact_json_eq(&json!(1.5), &json!(1.5)));
        assert!(exact_json_eq(
            &json!({"a": [1, {"b": true}]}),
            &json!({"a": [1, {"b": true}]})
        ));
        assert!(!exact_json_eq(
            &json!({"a": [1, {"b": true}]}),
            &json!({"a": [1.0, {"b": true}]})
        ));
        assert!(!exact_json_eq(
            &json!({"a": 1}),
            &json!({"a": 1, "b": null})
        ));

        let big_a: Value = serde_json::from_str("18446744073709551616").unwrap();
        let big_b: Value = serde_json::from_str("18446744073709551617").unwrap();
        let big_f: Value = serde_json::from_str("18446744073709551616.0").unwrap();
        assert!(exact_json_eq(&big_a, &big_a));
        assert!(!exact_json_eq(&big_a, &big_b));
        assert!(!exact_json_eq(&big_a, &big_f));
    }

    #[test]
    fn instruction_child_path_tracks_and_bounds_depth() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };

        let root = sample_context(&record, &program, 6).for_instruction(2);
        assert!(!root.has_instruction_children());
        assert_eq!(root.instruction_path(), InstructionPath::flat(2));

        let nested = root
            .with_instruction_child(InstructionBranch::Then, 0)
            .with_instruction_child(InstructionBranch::OptionBranch { index: 1 }, 3);
        assert!(nested.has_instruction_children());
        assert_eq!(
            nested.instruction_path(),
            InstructionPath::flat(2)
                .and_then(|p| p.child(InstructionBranch::Then, 0))
                .and_then(|p| p.child(InstructionBranch::OptionBranch { index: 1 }, 3))
        );

        let reset = nested.for_instruction(5);
        assert!(!reset.has_instruction_children());
        assert_eq!(reset.instruction_path(), InstructionPath::flat(5));

        let capped = nested
            .with_instruction_child(InstructionBranch::Sequence, 1)
            .with_instruction_child(InstructionBranch::Else, 2)
            .with_instruction_child(InstructionBranch::Optional, 4);
        assert_eq!(capped.instruction_child_depth as usize, MAX_CHILD_DEPTH);
        assert_eq!(
            capped.instruction_path().unwrap().children().len(),
            MAX_CHILD_DEPTH
        );
    }
}
