//! Lossless serde inputs for captured `CardRecord` and `CardProgram` JSON payloads.
//!
//! `quorune/oracle_ir` remains in Python; this module only deserializes already-captured
//! V4/V5/V6 descriptors while preserving dynamic subtrees as `serde_json::Value`.

use crate::game::artifacts::ManaCost;
use serde::{Deserialize, Serialize};
use serde_json::Value;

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
        if let Some(face_id) = self.face_id.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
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

/// Parse a printed mana cost string (e.g. `"{2}{W}{U}"`, `"{X}{R}"`) into a fixed
/// `artifacts::ManaCost` plus any non-fixed complex symbols in source order.
///
/// Color array order matches `crate::game::artifacts::ManaColor`: `[W, U, B, R, G, C]`.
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

    let mut rest = text;
    while !rest.is_empty() {
        let after_open = rest
            .strip_prefix('{')
            .ok_or_else(|| format!("malformed printed mana price {text:?}: expected '{{'"))?;
        let (symbol, after_close) = after_open
            .split_once('}')
            .ok_or_else(|| format!("malformed printed mana price {text:?}: unclosed '{{'"))?;
        if symbol.is_empty() {
            return Err(format!("malformed printed mana price {text:?}: empty symbol"));
        }
        match symbol {
            "W" => {
                cost.colored[0] = cost.colored[0]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            "U" => {
                cost.colored[1] = cost.colored[1]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            "B" => {
                cost.colored[2] = cost.colored[2]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            "R" => {
                cost.colored[3] = cost.colored[3]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            "G" => {
                cost.colored[4] = cost.colored[4]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            "C" => {
                cost.colored[5] = cost.colored[5]
                    .checked_add(1)
                    .ok_or_else(|| format!("mana count overflow in {text:?}"))?;
            }
            other if other.bytes().all(|b| b.is_ascii_digit()) => {
                let amount: u16 = other
                    .parse()
                    .map_err(|_| format!("generic mana overflow in {text:?}"))?;
                cost.generic = cost
                    .generic
                    .checked_add(amount)
                    .ok_or_else(|| format!("generic mana overflow in {text:?}"))?;
            }
            other => {
                complex.push(other.to_string());
            }
        }
        rest = after_close.trim_start();
    }
    Ok((cost, complex))
}
