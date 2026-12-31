//! Printed hexproof/banding qualifier parsers and fail-closed type/subtype
//! grant lowering helpers split from `w7_inst_modifiers_pump`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::HexproofQuality;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{CardType, ManaColor, TokenDefinition};
use _np_rules_native::game::combat::BandQuality;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

/// Strictly parse a printed hexproof qualification (`hexproof from <X>`) onto
/// the closed [`HexproofQuality`] enum.
///
/// Closes **Item 20 (`Eradicator Valkyrie`, d=9)**: `"planeswalkers"` /
/// `"hexproof from planeswalkers"` -> `HexproofQuality::CardType { card_type: CardType::Planeswalker }`.
pub(crate) fn parse_hexproof_qualification(raw: &str) -> LoweringResult<HexproofQuality> {
    let normalized = raw.trim().to_ascii_lowercase();
    let qualifier = normalized
        .strip_prefix("hexproof from ")
        .unwrap_or(&normalized)
        .trim();
    match qualifier {
        "white" => Ok(HexproofQuality::Color {
            color: ManaColor::White,
        }),
        "blue" => Ok(HexproofQuality::Color {
            color: ManaColor::Blue,
        }),
        "black" => Ok(HexproofQuality::Color {
            color: ManaColor::Black,
        }),
        "red" => Ok(HexproofQuality::Color {
            color: ManaColor::Red,
        }),
        "green" => Ok(HexproofQuality::Color {
            color: ManaColor::Green,
        }),
        "artifact" | "artifacts" => Ok(HexproofQuality::CardType {
            card_type: CardType::Artifact,
        }),
        "battle" | "battles" => Ok(HexproofQuality::CardType {
            card_type: CardType::Battle,
        }),
        "creature" | "creatures" => Ok(HexproofQuality::CardType {
            card_type: CardType::Creature,
        }),
        "enchantment" | "enchantments" => Ok(HexproofQuality::CardType {
            card_type: CardType::Enchantment,
        }),
        "instant" | "instants" => Ok(HexproofQuality::CardType {
            card_type: CardType::Instant,
        }),
        "kindred" => Ok(HexproofQuality::CardType {
            card_type: CardType::Kindred,
        }),
        "land" | "lands" => Ok(HexproofQuality::CardType {
            card_type: CardType::Land,
        }),
        "planeswalker" | "planeswalkers" => Ok(HexproofQuality::CardType {
            card_type: CardType::Planeswalker,
        }),
        "sorcery" | "sorceries" => Ok(HexproofQuality::CardType {
            card_type: CardType::Sorcery,
        }),
        "multicolored" => Ok(HexproofQuality::Multicolored),
        "monocolored" => Ok(HexproofQuality::Monocolored),
        "colorless" => Ok(HexproofQuality::Colorless),
        _ => Err(err(format!(
            "unsupported or incomplete printed hexproof qualification `{raw}`"
        ))),
    }
}

/// Strictly parse a native banding qualifier onto the closed [`BandQuality`] enum.
///
/// Closes **Item 29 (`Cathedral of Serra`, d=5)**:
/// `"bands with other legendary creatures"` -> `BandQuality::Legendary`.
pub(crate) fn parse_band_quality(raw: &str) -> LoweringResult<BandQuality> {
    let normalized = raw.trim().to_ascii_lowercase();
    match normalized.as_str() {
        "bands with other legendary creatures" | "legendary" => Ok(BandQuality::Legendary),
        "bands with other nonlegendary creatures" | "nonlegendary" => Ok(BandQuality::Nonlegendary),
        "bands with other white creatures" | "white" => Ok(BandQuality::Color(ManaColor::White)),
        "bands with other blue creatures" | "blue" => Ok(BandQuality::Color(ManaColor::Blue)),
        "bands with other black creatures" | "black" => Ok(BandQuality::Color(ManaColor::Black)),
        "bands with other red creatures" | "red" => Ok(BandQuality::Color(ManaColor::Red)),
        "bands with other green creatures" | "green" => Ok(BandQuality::Color(ManaColor::Green)),
        _ => Err(err(format!("unsupported native keyword qualifier `{raw}`"))),
    }
}

pub(crate) fn lower_add_types_until_end_of_turn_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let card = str_field(map, "card").unwrap_or("unknown");
    Err(err(format!(
        "opcode `add_types_until_end_of_turn` (card={card}) requires a layer-4 type-addition Operation/Modifier primitive"
    )))
}

pub(crate) fn lower_add_subtype_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let subtype = str_field(map, "subtype").unwrap_or("unknown");
    Err(err(format!(
        "opcode `add_subtype` (subtype={subtype}) requires a layer-4 subtype-addition Operation primitive"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hexproof_qualification_accepts_closed_variants() {
        assert_eq!(
            parse_hexproof_qualification("hexproof from planeswalkers").unwrap(),
            HexproofQuality::CardType {
                card_type: CardType::Planeswalker
            }
        );
        assert_eq!(
            parse_hexproof_qualification("artifacts").unwrap(),
            HexproofQuality::CardType {
                card_type: CardType::Artifact
            }
        );
        assert_eq!(
            parse_hexproof_qualification("hexproof from Black").unwrap(),
            HexproofQuality::Color {
                color: ManaColor::Black
            }
        );
        assert_eq!(
            parse_hexproof_qualification("multicolored").unwrap(),
            HexproofQuality::Multicolored
        );
        assert_eq!(
            parse_hexproof_qualification("monocolored").unwrap(),
            HexproofQuality::Monocolored
        );
        assert_eq!(
            parse_hexproof_qualification("colorless").unwrap(),
            HexproofQuality::Colorless
        );
    }

    #[test]
    fn hexproof_qualification_rejects_unsupported() {
        assert!(parse_hexproof_qualification("hexproof from each opponent").is_err());
        assert!(parse_hexproof_qualification("hexproof from monocolored spells").is_err());
        assert!(parse_hexproof_qualification("").is_err());
    }

    #[test]
    fn band_quality_accepts_closed_variants() {
        assert_eq!(
            parse_band_quality("bands with other legendary creatures").unwrap(),
            BandQuality::Legendary
        );
        assert_eq!(
            parse_band_quality("bands with other white creatures").unwrap(),
            BandQuality::Color(ManaColor::White)
        );
        assert_eq!(
            parse_band_quality("nonlegendary").unwrap(),
            BandQuality::Nonlegendary
        );
    }

    #[test]
    fn band_quality_rejects_unsupported() {
        assert!(parse_band_quality("bands with other snow creatures").is_err());
        assert!(parse_band_quality("bands with other Slivers").is_err());
    }

}
