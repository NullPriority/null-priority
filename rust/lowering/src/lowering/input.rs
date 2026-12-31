//! Lossless serde inputs for captured `CardRecord` and `CardProgram` JSON payloads.
//!
//! `quorune/oracle_ir` remains in Python; this module only deserializes already-captured
//! V4/V5/V6 descriptors while preserving dynamic subtrees as `serde_json::Value`.

use _np_rules_native::game::artifacts::{ManaColor, ManaCost};
use serde::{Deserialize, Serialize};
use serde_json::Value;

const TWO_COLOR_HYBRIDS: [&str; 10] = [
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
];

fn default_layout() -> String {
    "normal".to_string()
}

fn default_trust_level() -> String {
    "trusted".to_string()
}

fn default_object() -> Value {
    Value::Object(serde_json::Map::new())
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default)]
pub struct RelatedPartIR {
    pub id: String,
    pub component: String,
    pub name: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default)]
pub struct CardRecord {
    pub oracle_id: String,
    pub name: String,
    #[serde(default = "default_layout")]
    pub layout: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub colors: Vec<String>,
    pub color_identity: Vec<String>,
    pub keywords: Vec<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
    pub defense: Option<String>,
    pub commander_legal: bool,
    pub faces: Vec<FaceIR>,
    pub oracle_text: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub produced_mana: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color_indicator: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub side: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub all_parts: Vec<RelatedPartIR>,
}

impl CardRecord {
    pub fn is_multiface(&self) -> bool {
        !self.faces.is_empty()
            || matches!(
                self.layout.as_str(),
                "transform"
                    | "modal_dfc"
                    | "split"
                    | "adventure"
                    | "flip"
                    | "meld"
                    | "reversible_card"
                    | "double_faced_token"
            )
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default)]
pub struct FaceIR {
    pub face_id: String,
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub oracle_text: String,
    pub oracle_text_hash: Option<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
    pub defense: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color_indicator: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub produced_mana: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub layout: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub side: Option<String>,
}

#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(default)]
pub struct CardProgram {
    pub oracle_id: String,
    pub compiler_version: String,
    #[serde(default = "default_trust_level")]
    pub trust_level: String,
    pub requires_arbiter: bool,
    pub abilities: Vec<AbilityIR>,
    pub residuals: Vec<Value>,
    pub faces: Vec<FaceIR>,
    pub oracle_source_hash: String,
    pub rulings_source_hash: String,
    pub fingerprint: String,
}

#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(default)]
pub struct AbilityIR {
    pub key: String,
    pub ability_id: String,
    pub face_id: Option<String>,
    pub event: String,
    pub active_zone: String,
    pub destination: Option<String>,
    #[serde(default = "default_trust_level")]
    pub trust_level: String,
    pub requires_arbiter: bool,
    pub coverage: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub effects: Vec<Value>,
    #[serde(default)]
    pub modes: Vec<Value>,
    pub handlers: Vec<Value>,
    pub target_schema: Option<Value>,
    pub cost_schema: Option<Value>,
    pub event_condition: Option<Value>,
    pub trigger_limit: Option<Value>,
    #[serde(default = "default_object")]
    pub provenance: Value,
}

impl AbilityIR {
    pub fn template_id(&self) -> Option<&str> {
        self.provenance
            .get("template_id")
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
    }

    pub fn source_line(&self) -> Option<u32> {
        self.provenance
            .get("source_span")
            .and_then(|span| span.get("line"))
            .and_then(Value::as_u64)
            .and_then(|line| u32::try_from(line).ok())
    }

    pub fn resolved_face_id(&self) -> Option<&str> {
        if let Some(face_id) = self
            .face_id
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            return Some(face_id);
        }
        self.provenance
            .get("face_id")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
    }

    pub fn effect_ops(&self) -> Vec<String> {
        self.effects
            .iter()
            .filter_map(|effect| effect.get("op").and_then(Value::as_str).map(str::to_string))
            .collect()
    }

    pub fn handler_ids(&self) -> Vec<String> {
        self.handlers
            .iter()
            .filter_map(|handler| {
                handler
                    .get("handler_id")
                    .and_then(Value::as_str)
                    .map(str::to_string)
            })
            .collect()
    }

    pub fn has_capability(&self, capability: &str) -> bool {
        self.capability_dependencies
            .iter()
            .any(|item| item == capability)
    }

    pub fn has_coverage(&self, tag: &str) -> bool {
        self.coverage.iter().any(|item| item == tag)
    }
}

const KNOWN_SUPERTYPES: &[&str] = &["basic", "legendary", "snow", "world", "ongoing"];

/// Split a printed type line on `—` / `–` / `-` into `(supertypes, types, subtypes)`.
///
/// Tokens are lowercased and trimmed in source order. Unrecognized header words remain in
/// `types` so header validation can fail closed instead of silently dropping them.
pub fn parse_type_line(type_line: &str) -> (Vec<String>, Vec<String>, Vec<String>) {
    let (header, tail) = match type_line.split_once(['—', '–', '-']) {
        Some((left, right)) => (left, Some(right)),
        None => (type_line, None),
    };

    let mut supertypes = Vec::new();
    let mut types = Vec::new();
    for token in header.split_whitespace() {
        let lower = token.to_ascii_lowercase();
        if KNOWN_SUPERTYPES.contains(&lower.as_str()) {
            supertypes.push(lower);
        } else {
            types.push(lower);
        }
    }

    let subtypes = tail
        .map(|raw| {
            raw.split_whitespace()
                .map(|token| token.to_ascii_lowercase())
                .collect()
        })
        .unwrap_or_default();

    (supertypes, types, subtypes)
}

/// Structured classification of a single CR 107.4 mana symbol token from inside `{...}`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ManaSymbolKind {
    /// Ordinary colored or colorless pip: `W`, `U`, `B`, `R`, `G`, or `C`.
    Colored(ManaColor),
    /// Canonical ordinary generic mana integer (`0`, `1`, `2`, ...).
    Generic(u16),
    /// Two-color hybrid symbol (e.g. `W/U`, `B/G`).
    Hybrid,
    /// Two-brid or colorless-hybrid symbol (`2/W`..`2/G`, `C/W`..`C/G`).
    TwoBrid,
    /// Mono-color or two-color hybrid Phyrexian symbol (`U/P`, `W/U/P`, ...).
    Phyrexian,
    /// Snow mana symbol (`S`).
    Snow,
    /// Variable mana symbol (`X`, `Y`, `Z`).
    Variable,
}

impl ManaSymbolKind {
    pub const fn is_complex(self) -> bool {
        !matches!(self, Self::Colored(_) | Self::Generic(_))
    }
}

fn is_canonical_generic_token(token: &str) -> bool {
    token == "0"
        || (!token.is_empty()
            && token.as_bytes()[0].is_ascii_digit()
            && token.as_bytes()[0] != b'0'
            && token.bytes().all(|byte| byte.is_ascii_digit()))
}

/// Classify a single braced mana symbol token (case-insensitive ASCII) without dropping
/// or flattening complex CR 107.4 symbols.
pub fn classify_mana_symbol(symbol: &str) -> Result<ManaSymbolKind, String> {
    if symbol.is_empty() {
        return Err("empty symbol".to_string());
    }
    if !symbol.is_ascii() {
        return Err(format!("non-ASCII mana symbol {symbol:?}"));
    }
    let token = symbol.to_ascii_uppercase();
    match token.as_str() {
        "W" => Ok(ManaSymbolKind::Colored(ManaColor::White)),
        "U" => Ok(ManaSymbolKind::Colored(ManaColor::Blue)),
        "B" => Ok(ManaSymbolKind::Colored(ManaColor::Black)),
        "R" => Ok(ManaSymbolKind::Colored(ManaColor::Red)),
        "G" => Ok(ManaSymbolKind::Colored(ManaColor::Green)),
        "C" => Ok(ManaSymbolKind::Colored(ManaColor::Colorless)),
        "S" => Ok(ManaSymbolKind::Snow),
        "X" | "Y" | "Z" => Ok(ManaSymbolKind::Variable),
        other if is_canonical_generic_token(other) => other
            .parse::<u16>()
            .map(ManaSymbolKind::Generic)
            .map_err(|_| format!("generic mana overflow in {symbol:?}")),
        other if TWO_COLOR_HYBRIDS.contains(&other) => Ok(ManaSymbolKind::Hybrid),
        other => {
            if let Some(base) = other.strip_suffix("/P")
                && (matches!(base, "W" | "U" | "B" | "R" | "G")
                    || TWO_COLOR_HYBRIDS.contains(&base))
            {
                return Ok(ManaSymbolKind::Phyrexian);
            }
            if let Some(color) = other
                .strip_prefix("2/")
                .or_else(|| other.strip_prefix("C/"))
                && matches!(color, "W" | "U" | "B" | "R" | "G")
            {
                return Ok(ManaSymbolKind::TwoBrid);
            }
            Err(format!("invalid printed mana symbol {symbol:?}"))
        }
    }
}

/// Parse a printed mana cost string (e.g. `"{2}{W}{U}"`, `"{X}{R}"`, `"{2/W}{U/P}{S}"`)
/// into a fixed `artifacts::ManaCost` plus any valid non-fixed CR 107.4 complex symbols
/// preserved in source order (canonical ASCII uppercase).
///
/// Color array order matches `_np_rules_native::game::artifacts::ManaColor`: `[W, U, B, R, G, C]`.
pub fn parse_printed_mana_cost(raw: Option<&str>) -> Result<(ManaCost, Vec<String>), String> {
    let text = raw.unwrap_or("").trim();
    let mut cost = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let mut complex = Vec::new();
    if text.is_empty() {
        return Ok((cost, complex));
    }
    if !text.is_ascii() {
        return Err(format!(
            "malformed printed mana price {text:?}: non-ASCII symbol"
        ));
    }

    let mut rest = text;
    while !rest.is_empty() {
        let after_open = rest
            .strip_prefix('{')
            .ok_or_else(|| format!("malformed printed mana price {text:?}: expected '{{'"))?;
        let (symbol_raw, after_close) = after_open
            .split_once('}')
            .ok_or_else(|| format!("malformed printed mana price {text:?}: unclosed '{{'"))?;
        if symbol_raw.is_empty() {
            return Err(format!(
                "malformed printed mana price {text:?}: empty symbol"
            ));
        }
        if symbol_raw.contains('{') {
            return Err(format!(
                "malformed printed mana price {text:?}: invalid symbol delimiters"
            ));
        }
        let kind = classify_mana_symbol(symbol_raw)
            .map_err(|reason| format!("malformed printed mana price {text:?}: {reason}"))?;
        match kind {
            ManaSymbolKind::Colored(color) => {
                let slot = &mut cost.colored[color.index()];
                *slot = slot
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            ManaSymbolKind::Generic(amount) => {
                cost.generic = cost
                    .generic
                    .checked_add(amount)
                    .ok_or_else(|| format!("generic mana overflow in {text:?}"))?;
            }
            ManaSymbolKind::Hybrid
            | ManaSymbolKind::TwoBrid
            | ManaSymbolKind::Phyrexian
            | ManaSymbolKind::Snow
            | ManaSymbolKind::Variable => {
                complex.push(symbol_raw.to_ascii_uppercase());
            }
        }
        rest = after_close;
    }
    Ok((cost, complex))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mana(generic: u16, colored: [u16; 6]) -> ManaCost {
        ManaCost { generic, colored }
    }

    #[test]
    fn classify_mana_symbol_covers_all_cr_107_4_categories() {
        assert_eq!(
            classify_mana_symbol("W"),
            Ok(ManaSymbolKind::Colored(ManaColor::White))
        );
        assert_eq!(
            classify_mana_symbol("c"),
            Ok(ManaSymbolKind::Colored(ManaColor::Colorless))
        );
        assert_eq!(classify_mana_symbol("0"), Ok(ManaSymbolKind::Generic(0)));
        assert_eq!(classify_mana_symbol("12"), Ok(ManaSymbolKind::Generic(12)));
        assert_eq!(classify_mana_symbol("W/U"), Ok(ManaSymbolKind::Hybrid));
        assert_eq!(classify_mana_symbol("b/g"), Ok(ManaSymbolKind::Hybrid));
        assert_eq!(classify_mana_symbol("2/W"), Ok(ManaSymbolKind::TwoBrid));
        assert_eq!(classify_mana_symbol("C/G"), Ok(ManaSymbolKind::TwoBrid));
        assert_eq!(classify_mana_symbol("U/P"), Ok(ManaSymbolKind::Phyrexian));
        assert_eq!(classify_mana_symbol("W/U/P"), Ok(ManaSymbolKind::Phyrexian));
        assert_eq!(classify_mana_symbol("S"), Ok(ManaSymbolKind::Snow));
        assert_eq!(classify_mana_symbol("X"), Ok(ManaSymbolKind::Variable));
        assert_eq!(classify_mana_symbol("Y"), Ok(ManaSymbolKind::Variable));
        assert_eq!(classify_mana_symbol("Z"), Ok(ManaSymbolKind::Variable));

        assert!(ManaSymbolKind::Hybrid.is_complex());
        assert!(ManaSymbolKind::TwoBrid.is_complex());
        assert!(ManaSymbolKind::Phyrexian.is_complex());
        assert!(ManaSymbolKind::Snow.is_complex());
        assert!(ManaSymbolKind::Variable.is_complex());
        assert!(!ManaSymbolKind::Colored(ManaColor::Red).is_complex());
        assert!(!ManaSymbolKind::Generic(3).is_complex());
    }

    #[test]
    fn parse_printed_mana_cost_preserves_complex_symbols_in_order() {
        assert_eq!(parse_printed_mana_cost(None), Ok((mana(0, [0; 6]), vec![])));
        assert_eq!(
            parse_printed_mana_cost(Some("   ")),
            Ok((mana(0, [0; 6]), vec![]))
        );
        assert_eq!(
            parse_printed_mana_cost(Some("{2}{W}{U}")),
            Ok((mana(2, [1, 1, 0, 0, 0, 0]), vec![]))
        );
        assert_eq!(
            parse_printed_mana_cost(Some("{X}{Y}{Z}{1}{R}{G}{C}")),
            Ok((
                mana(1, [0, 0, 0, 1, 1, 1]),
                vec!["X".to_string(), "Y".to_string(), "Z".to_string()]
            ))
        );
        assert_eq!(
            parse_printed_mana_cost(Some("{2/W}{C/G}{W/U}{B/G}{U/P}{W/U/P}{S}")),
            Ok((
                mana(0, [0; 6]),
                vec![
                    "2/W".to_string(),
                    "C/G".to_string(),
                    "W/U".to_string(),
                    "B/G".to_string(),
                    "U/P".to_string(),
                    "W/U/P".to_string(),
                    "S".to_string(),
                ]
            ))
        );
        assert_eq!(
            parse_printed_mana_cost(Some("{w/u}{s}{x}{3}")),
            Ok((
                mana(3, [0; 6]),
                vec!["W/U".to_string(), "S".to_string(), "X".to_string()]
            ))
        );
        assert_eq!(
            parse_printed_mana_cost(Some("{2}{3}{B}{B}")),
            Ok((mana(5, [0, 0, 2, 0, 0, 0]), vec![]))
        );
    }

    #[test]
    fn parse_printed_mana_cost_rejects_malformed_and_overflowing_inputs() {
        for bad in [
            "{}",
            "{W",
            "W}",
            "{{W}}",
            "{2} {W}",
            "{2}junk{W}",
            "{01}",
            "{00}",
            "{Q}",
            "{W/W}",
            "{U/W}",
            "{2/2}",
            "{2/C}",
            "{C/P}",
            "{W/U/B}",
            "{65536}",
            "{65535}{1}",
            "{☃}",
        ] {
            assert!(
                parse_printed_mana_cost(Some(bad)).is_err(),
                "expected error for {bad:?}"
            );
        }
    }

    #[test]
    fn parse_type_line_handles_kindred_saga_battle_planeswalker_and_dashes() {
        assert_eq!(
            parse_type_line("Kindred Instant — Goblin"),
            (
                Vec::<String>::new(),
                vec!["kindred".to_string(), "instant".to_string()],
                vec!["goblin".to_string()]
            )
        );
        assert_eq!(
            parse_type_line("Legendary Enchantment — Saga"),
            (
                vec!["legendary".to_string()],
                vec!["enchantment".to_string()],
                vec!["saga".to_string()]
            )
        );
        assert_eq!(
            parse_type_line("Battle — Siege"),
            (
                Vec::<String>::new(),
                vec!["battle".to_string()],
                vec!["siege".to_string()]
            )
        );
        assert_eq!(
            parse_type_line("Legendary Planeswalker — Jace"),
            (
                vec!["legendary".to_string()],
                vec!["planeswalker".to_string()],
                vec!["jace".to_string()]
            )
        );
        assert_eq!(
            parse_type_line("Snow Basic Land – Island"),
            (
                vec!["snow".to_string(), "basic".to_string()],
                vec!["land".to_string()],
                vec!["island".to_string()]
            )
        );
        assert_eq!(
            parse_type_line("Artifact Creature - Assembly-Worker"),
            (
                Vec::<String>::new(),
                vec!["artifact".to_string(), "creature".to_string()],
                vec!["assembly-worker".to_string()]
            )
        );
    }

    #[test]
    fn card_record_and_face_ir_preserve_backwards_compatible_serde() {
        let minimal: CardRecord = serde_json::from_str(r#"{"name":"Lightning Bolt"}"#).unwrap();
        assert_eq!(minimal.layout, "normal");
        assert!(minimal.produced_mana.is_empty());
        assert!(minimal.color_indicator.is_none());
        assert!(minimal.side.is_none());
        assert!(minimal.all_parts.is_empty());
        assert!(!minimal.is_multiface());

        let mdfc: CardRecord = serde_json::from_str(
            r#"{
                "oracle_id": "abc",
                "name": "Front // Back",
                "layout": "modal_dfc",
                "side": "a",
                "produced_mana": ["G"],
                "color_indicator": ["G"],
                "all_parts": [{"id": "tok1", "component": "token", "name": "Plant", "type_line": "Token Creature — Plant", "extra": true}],
                "faces": [
                    {
                        "face_id": "front",
                        "name": "Front",
                        "type_line": "Creature — Elf",
                        "colors": ["G"],
                        "keywords": ["Reach"],
                        "produced_mana": ["G"],
                        "layout": "modal_dfc",
                        "side": "a"
                    }
                ]
            }"#,
        )
        .unwrap();
        assert!(mdfc.is_multiface());
        assert_eq!(mdfc.all_parts.len(), 1);
        assert_eq!(mdfc.all_parts[0].component, "token");
        assert_eq!(mdfc.faces[0].colors, vec!["G"]);
        assert_eq!(mdfc.faces[0].keywords, vec!["Reach"]);
        assert_eq!(mdfc.faces[0].produced_mana, vec!["G"]);
        assert_eq!(mdfc.faces[0].side.as_deref(), Some("a"));
    }
}
