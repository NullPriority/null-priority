#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringResult, exact_str, has_exact_keys, require_version_one, err,
};

const TARGET_ZERO_BINDING: &str = "$target.0";

fn require_schema_v6(schema_version: u32, feature: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!("{feature} requires schema_version >= 6")));
    }
    Ok(())
}

fn check_map_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{label}: unexpected fields; expected {expected:?}"
        )));
    }
    Ok(())
}

const GRANT_PROTECTION_KEYS: &[&str] = &["op", "card", "keyword", "ability_fragment"];
const ABILITY_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const PROTECTION_VALUE_KEYS: &[&str] = &["schema_version", "quality_kind", "quality"];

// ---------------------------------------------------------------------------
// 3. grant_keyword_until_end_of_turn with ability_fragment (Protection)
// ---------------------------------------------------------------------------

/// Admitted protection colors in mined corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ProtectionColor {
    W,
    U,
    B,
    R,
    G,
}

/// Admitted protection card types in mined corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProtectionCardType {
    Artifact,
}

/// Typed protection quality inside `ability_fragment.value`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "quality_kind", content = "quality", rename_all = "snake_case")]
pub enum ProtectionQuality {
    Color(ProtectionColor),
    CardType(ProtectionCardType),
}

/// Typed `ability_fragment` payload for parameterized Protection grants.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionAbilityFragmentSpec {
    pub schema_version: u64,
    pub quality: ProtectionQuality,
}

/// Strictly typed specification for `grant_keyword_until_end_of_turn` with `ability_fragment`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantProtectionUntilEotSpec {
    pub card_binding: String,
    pub fragment: ProtectionAbilityFragmentSpec,
}

/// Validates and lowers `grant_keyword_until_end_of_turn` carrying `ability_fragment`
/// (`schema_version >= 6`).
pub fn lower_grant_protection_fragment_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<GrantProtectionUntilEotSpec> {
    require_schema_v6(
        schema_version,
        "grant_keyword_until_end_of_turn.ability_fragment",
    )?;
    check_map_exact_keys(
        map,
        GRANT_PROTECTION_KEYS,
        "grant_keyword_until_end_of_turn",
    )?;
    let op = exact_str(&map["op"], "grant_protection.op")?;
    if op != "grant_keyword_until_end_of_turn" {
        return Err(err(format!(
            "expected op `grant_keyword_until_end_of_turn`, got `{op}`"
        )));
    }
    let card = exact_str(&map["card"], "grant_protection.card")?;
    if card != TARGET_ZERO_BINDING {
        return Err(err("grant_protection requires `$target.0` card binding"));
    }
    let keyword = exact_str(&map["keyword"], "grant_protection.keyword")?;
    if keyword != "Protection" {
        return Err(err(format!(
            "ability_fragment only supports keyword `Protection`, got `{keyword}`"
        )));
    }
    let frag = has_exact_keys(
        &map["ability_fragment"],
        ABILITY_FRAGMENT_KEYS,
        "ability_fragment",
    )?;
    let kind = exact_str(&frag["kind"], "ability_fragment.kind")?;
    if kind != "protection" {
        return Err(err(format!("unsupported ability_fragment.kind `{kind}`")));
    }
    let val = has_exact_keys(
        &frag["value"],
        PROTECTION_VALUE_KEYS,
        "ability_fragment.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "ability_fragment.value.schema_version",
    )?;
    let quality_kind = exact_str(&val["quality_kind"], "ability_fragment.value.quality_kind")?;
    let quality_str = exact_str(&val["quality"], "ability_fragment.value.quality")?;
    let quality = match (quality_kind, quality_str) {
        ("color", "W") => ProtectionQuality::Color(ProtectionColor::W),
        ("color", "U") => ProtectionQuality::Color(ProtectionColor::U),
        ("color", "B") => ProtectionQuality::Color(ProtectionColor::B),
        ("color", "R") => ProtectionQuality::Color(ProtectionColor::R),
        ("color", "G") => ProtectionQuality::Color(ProtectionColor::G),
        ("card_type", "artifact") => ProtectionQuality::CardType(ProtectionCardType::Artifact),
        _ => {
            return Err(err(format!(
                "unsupported protection quality ({quality_kind}, {quality_str})"
            )));
        }
    };
    Ok(GrantProtectionUntilEotSpec {
        card_binding: card.to_string(),
        fragment: ProtectionAbilityFragmentSpec {
            schema_version: 1,
            quality,
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_grant_protection_fragment_color_and_card_type() {
        let color = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$target.0",
            "keyword": "Protection",
            "ability_fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "color", "quality": "W" }
            }
        });
        let s1 = lower_grant_protection_fragment_ext(6, color.as_object().unwrap()).unwrap();
        assert_eq!(
            s1.fragment.quality,
            ProtectionQuality::Color(ProtectionColor::W)
        );

        let art = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$target.0",
            "keyword": "Protection",
            "ability_fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "artifact" }
            }
        });
        let s2 = lower_grant_protection_fragment_ext(6, art.as_object().unwrap()).unwrap();
        assert_eq!(
            s2.fragment.quality,
            ProtectionQuality::CardType(ProtectionCardType::Artifact)
        );
        assert!(lower_grant_protection_fragment_ext(5, art.as_object().unwrap()).is_err());
    }
}
