//! CR 305.7 static basic land type override helpers and validation.
//!
//! When an effect sets a land's subtype to one or more basic land types
//! (e.g. Blood Moon, Magus of the Moon, Harbinger of the Seas, Conversion,
//! Glaciers, Evil Presence, Sea's Claim, Lush Growth, Spreading Seas,
//! Tainted Well, Lingering Mirage, Song of the Dryads), existing land
//! subtypes are replaced while non-land subtypes (such as `dryad`) are
//! preserved, and the land's rules-text abilities are lost in Layer 6
//! while intrinsic mana abilities for the new basic land types apply.

use crate::land_types::BasicLandType;
use np_game_types::error::{Error, ErrorCode};

fn invalid(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

/// Validates a non-empty, duplicate-free set of basic land types for CR 305.7 replacement.
pub fn validate_basic_land_type_set(basic_types: &[BasicLandType]) -> Result<(), Error> {
    if basic_types.is_empty() {
        return Err(invalid("basic land type override cannot be empty"));
    }
    for (index, item) in basic_types.iter().enumerate() {
        if basic_types[..index].contains(item) {
            return Err(invalid("duplicate basic land type in override"));
        }
    }
    Ok(())
}

/// Closed nonbasic land types from CR 205.3i.
pub const NONBASIC_LAND_SUBTYPES: &[&str] = &[
    "cave",
    "desert",
    "gate",
    "lair",
    "locus",
    "mine",
    "planet",
    "power-plant",
    "sphere",
    "town",
    "tower",
    "urza's",
];

/// True for closed CR 205.3i land subtypes (basic and nonbasic).
pub fn is_land_subtype_token(subtype: &str) -> bool {
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
        "plains" | "island" | "swamp" | "mountain" | "forest"
    ) || NONBASIC_LAND_SUBTYPES.contains(&lower.as_str())
}

/// CR 305.7: replaces all existing land subtypes with `basic_types` while preserving
/// non-land subtypes (such as creature subtypes on a land creature).
pub fn replace_land_subtypes_with_basic(subtypes: &mut Vec<String>, basic_types: &[BasicLandType]) {
    subtypes.retain(|subtype| !is_land_subtype_token(subtype));
    for &basic_type in basic_types {
        let token = basic_type.as_str();
        if !subtypes
            .iter()
            .any(|existing| existing.eq_ignore_ascii_case(token))
        {
            subtypes.push(token.to_owned());
        }
    }
}

/// True when a Layer 6 ability-loss timestamp was introduced solely by a CR 305.7
/// basic land type override rather than a later `RemoveAllAbilities` effect.
pub const fn intrinsic_mana_survives_ability_loss(
    ability_loss_at: Option<u64>,
    basic_land_type_override_at: Option<u64>,
) -> bool {
    match (ability_loss_at, basic_land_type_override_at) {
        (None, _) => true,
        (Some(loss), Some(override_at)) => loss <= override_at,
        (Some(_), None) => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_non_empty_unique_basic_land_types() {
        assert!(validate_basic_land_type_set(&[BasicLandType::Mountain]).is_ok());
        assert!(
            validate_basic_land_type_set(&[
                BasicLandType::Forest,
                BasicLandType::Mountain,
                BasicLandType::Plains,
            ])
            .is_ok()
        );
        assert!(validate_basic_land_type_set(&[]).is_err());
        assert!(
            validate_basic_land_type_set(&[BasicLandType::Island, BasicLandType::Island]).is_err()
        );
    }

    #[test]
    fn replaces_land_subtypes_and_preserves_non_land_subtypes() {
        let mut subtypes = vec![
            "Forest".to_owned(),
            "Dryad".to_owned(),
            "Lair".to_owned(),
            "Cave".to_owned(),
        ];
        replace_land_subtypes_with_basic(&mut subtypes, &[BasicLandType::Mountain]);
        assert_eq!(subtypes, vec!["Dryad".to_owned(), "mountain".to_owned()]);
    }

    #[test]
    fn replaces_with_multiple_basic_land_types_idempotently() {
        let mut subtypes = vec!["Swamp".to_owned(), "Desert".to_owned()];
        let target = [
            BasicLandType::Forest,
            BasicLandType::Mountain,
            BasicLandType::Plains,
        ];
        replace_land_subtypes_with_basic(&mut subtypes, &target);
        assert_eq!(
            subtypes,
            vec![
                "forest".to_owned(),
                "mountain".to_owned(),
                "plains".to_owned()
            ]
        );
        replace_land_subtypes_with_basic(&mut subtypes, &target);
        assert_eq!(
            subtypes,
            vec![
                "forest".to_owned(),
                "mountain".to_owned(),
                "plains".to_owned()
            ]
        );
    }

    #[test]
    fn intrinsic_mana_survives_only_when_no_later_ability_loss_exists() {
        assert!(intrinsic_mana_survives_ability_loss(None, None));
        assert!(intrinsic_mana_survives_ability_loss(Some(10), Some(10)));
        assert!(intrinsic_mana_survives_ability_loss(Some(8), Some(10)));
        assert!(!intrinsic_mana_survives_ability_loss(Some(12), Some(10)));
        assert!(!intrinsic_mana_survives_ability_loss(Some(10), None));
    }
}
