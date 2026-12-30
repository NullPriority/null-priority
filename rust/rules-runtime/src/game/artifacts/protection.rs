//! Typed source qualities used by stage-specific protection and hexproof-from checks.

use super::continuous::HexproofQuality;
use super::object_predicate::ManaValueFilter;
use super::{CardType, ManaColor};
use crate::game::wire::{Error, ErrorCode};
use serde::ser::SerializeMap;
use serde::{Deserialize, Deserializer, Serialize, Serializer};

/// The five actual Magic colors, excluding colorless.
pub const ACTUAL_COLORS: [ManaColor; 5] = [
    ManaColor::White,
    ManaColor::Blue,
    ManaColor::Black,
    ManaColor::Red,
    ManaColor::Green,
];

/// Count distinct actual (non-colorless) colors present on a source.
pub fn actual_color_count(colors: &[ManaColor]) -> usize {
    ACTUAL_COLORS
        .into_iter()
        .filter(|color| colors.contains(color))
        .count()
}

/// Source facts evaluated against `ProtectionQuality` and `HexproofQuality`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct ProtectionSubject<'a> {
    pub card_types: &'a [CardType],
    pub colors: &'a [ManaColor],
    pub mana_value: Option<u32>,
    pub is_player: bool,
}

impl<'a> ProtectionSubject<'a> {
    pub const fn for_object(
        card_types: &'a [CardType],
        colors: &'a [ManaColor],
        mana_value: Option<u32>,
    ) -> Self {
        Self {
            card_types,
            colors,
            mana_value,
            is_player: false,
        }
    }

    pub const fn for_player() -> Self {
        Self {
            card_types: &[],
            colors: &[],
            mana_value: None,
            is_player: true,
        }
    }

    pub fn has_type(self, card_type: CardType) -> bool {
        !self.is_player && self.card_types.contains(&card_type)
    }

    pub fn has_color(self, color: ManaColor) -> bool {
        !self.is_player && color != ManaColor::Colorless && self.colors.contains(&color)
    }

    pub fn color_count(self) -> usize {
        if self.is_player {
            0
        } else {
            actual_color_count(self.colors)
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProtectionQuality {
    Creature,
    Multicolored,
    Monocolored,
    AllColors,
    Artifact,
    Instant,
    Sorcery,
    Planeswalker,
    Player,
    Color(ManaColor),
    ManaValue(ManaValueFilter),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawProtectionQuality {
    kind: String,
    #[serde(default)]
    color: Option<ManaColor>,
    #[serde(default)]
    filter: Option<ManaValueFilter>,
}

impl Serialize for ProtectionQuality {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let len = match self {
            Self::Color(_) | Self::ManaValue(_) => 2,
            _ => 1,
        };
        let mut map = serializer.serialize_map(Some(len))?;
        let kind = match self {
            Self::Creature => "creature",
            Self::Multicolored => "multicolored",
            Self::Monocolored => "monocolored",
            Self::AllColors => "all_colors",
            Self::Artifact => "artifact",
            Self::Instant => "instant",
            Self::Sorcery => "sorcery",
            Self::Planeswalker => "planeswalker",
            Self::Player => "player",
            Self::Color(_) => "color",
            Self::ManaValue(_) => "mana_value",
        };
        map.serialize_entry("kind", kind)?;
        match self {
            Self::Color(color) => map.serialize_entry("color", color)?,
            Self::ManaValue(filter) => map.serialize_entry("filter", filter)?,
            _ => {}
        }
        map.end()
    }
}

impl<'de> Deserialize<'de> for ProtectionQuality {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let raw = RawProtectionQuality::deserialize(deserializer)?;
        let unit = |quality: Self| -> Result<Self, D::Error> {
            if raw.color.is_some() || raw.filter.is_some() {
                return Err(serde::de::Error::custom(
                    "unit protection quality cannot carry color or filter",
                ));
            }
            Ok(quality)
        };
        match raw.kind.as_str() {
            "creature" => unit(Self::Creature),
            "multicolored" => unit(Self::Multicolored),
            "monocolored" => unit(Self::Monocolored),
            "all_colors" => unit(Self::AllColors),
            "artifact" => unit(Self::Artifact),
            "instant" => unit(Self::Instant),
            "sorcery" => unit(Self::Sorcery),
            "planeswalker" => unit(Self::Planeswalker),
            "player" => unit(Self::Player),
            "color" => {
                if raw.filter.is_some() {
                    return Err(serde::de::Error::custom(
                        "color protection quality cannot carry filter",
                    ));
                }
                let color = raw
                    .color
                    .ok_or_else(|| serde::de::Error::missing_field("color"))?;
                Ok(Self::Color(color))
            }
            "mana_value" => {
                if raw.color.is_some() {
                    return Err(serde::de::Error::custom(
                        "mana_value protection quality cannot carry color",
                    ));
                }
                let filter = raw
                    .filter
                    .ok_or_else(|| serde::de::Error::missing_field("filter"))?;
                Ok(Self::ManaValue(filter))
            }
            other => Err(serde::de::Error::unknown_variant(
                other,
                &[
                    "creature",
                    "multicolored",
                    "monocolored",
                    "all_colors",
                    "artifact",
                    "instant",
                    "sorcery",
                    "planeswalker",
                    "player",
                    "color",
                    "mana_value",
                ],
            )),
        }
    }
}

impl ProtectionQuality {
    pub fn validate(self) -> Result<(), Error> {
        if self == Self::Color(ManaColor::Colorless) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Colorless is not an actual color for this Protection quality",
            ));
        }
        Ok(())
    }

    pub const fn requires_v6(self) -> bool {
        !matches!(self, Self::Creature | Self::Multicolored | Self::Color(_))
    }

    pub fn matches_subject(self, subject: ProtectionSubject<'_>) -> bool {
        match self {
            Self::Creature => subject.has_type(CardType::Creature),
            Self::Artifact => subject.has_type(CardType::Artifact),
            Self::Instant => subject.has_type(CardType::Instant),
            Self::Sorcery => subject.has_type(CardType::Sorcery),
            Self::Planeswalker => subject.has_type(CardType::Planeswalker),
            Self::Multicolored => subject.color_count() >= 2,
            Self::Monocolored => subject.color_count() == 1,
            Self::AllColors => subject.color_count() >= 1,
            Self::Color(color) => subject.has_color(color),
            Self::Player => subject.is_player,
            Self::ManaValue(filter) => {
                !subject.is_player
                    && subject
                        .mana_value
                        .is_some_and(|value| filter.matches(value))
            }
        }
    }

    pub fn matches(self, subject: ProtectionSubject<'_>) -> bool {
        self.matches_subject(subject)
    }

    pub fn applies_to(self, subject: ProtectionSubject<'_>) -> bool {
        self.matches_subject(subject)
    }
}

/// Evaluate whether any granted `ProtectionQuality` matches `subject`, ignoring
/// non-colorless-irrelevant `Color(Colorless)` entries.
pub fn protected_from_subject(
    qualities: &[ProtectionQuality],
    subject: ProtectionSubject<'_>,
) -> bool {
    qualities
        .iter()
        .copied()
        .filter(|&quality| quality != ProtectionQuality::Color(ManaColor::Colorless))
        .any(|quality| quality.matches_subject(subject))
}

/// Fail-closed protection check matching `combat::protection::protected_from`:
/// returns `UnsupportedCapability` when a relevant quality is present and the
/// caller lacks exact source facts.
pub fn eval_protection(
    qualities: &[ProtectionQuality],
    subject: Option<ProtectionSubject<'_>>,
) -> Result<bool, Error> {
    let relevant: Vec<ProtectionQuality> = qualities
        .iter()
        .copied()
        .filter(|&quality| quality != ProtectionQuality::Color(ManaColor::Colorless))
        .collect();
    if relevant.is_empty() {
        return Ok(false);
    }
    let Some(subject) = subject else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Protection requires exact current or retained source facts",
        ));
    };
    Ok(relevant
        .into_iter()
        .any(|quality| quality.matches_subject(subject)))
}

/// Match one `HexproofQuality` (CR 702.11d) against a spell or ability source.
pub fn matches_hexproof_quality(quality: HexproofQuality, subject: ProtectionSubject<'_>) -> bool {
    if subject.is_player {
        return false;
    }
    match quality {
        HexproofQuality::Color { color } => subject.has_color(color),
        HexproofQuality::CardType { card_type } => subject.has_type(card_type),
        HexproofQuality::Multicolored => subject.color_count() >= 2,
        HexproofQuality::Monocolored => subject.color_count() == 1,
        HexproofQuality::Colorless => subject.color_count() == 0,
    }
}

/// Evaluate color- and quality-qualified hexproof from grants for an actor/source pair.
/// A controller's own spells and abilities are never blocked by hexproof from (CR 702.11d).
pub fn hexproof_from_matches_subject(
    colors_from: &[ManaColor],
    qualities_from: &[HexproofQuality],
    controller_is_actor: bool,
    subject: ProtectionSubject<'_>,
) -> bool {
    if controller_is_actor {
        return false;
    }
    colors_from
        .iter()
        .copied()
        .any(|color| subject.has_color(color))
        || qualities_from
            .iter()
            .copied()
            .any(|quality| matches_hexproof_quality(quality, subject))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn protection_quality_serde_keeps_legacy_wire_shape() {
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Creature).unwrap(),
            r#"{"kind":"creature"}"#
        );
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Color(ManaColor::White)).unwrap(),
            r#"{"kind":"color","color":"white"}"#
        );
        let mv = ProtectionQuality::ManaValue(ManaValueFilter::AtMost(3));
        let json = serde_json::to_string(&mv).unwrap();
        assert_eq!(json, r#"{"kind":"mana_value","filter":{"at_most":3}}"#);
        assert_eq!(serde_json::from_str::<ProtectionQuality>(&json).unwrap(), mv);

        // Key-order independent deserialization.
        let reordered: ProtectionQuality =
            serde_json::from_str(r#"{"color":"blue","kind":"color"}"#).unwrap();
        assert_eq!(reordered, ProtectionQuality::Color(ManaColor::Blue));

        // Reject malformed combinations.
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"creature","color":"red"}"#).is_err());
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"mana_value"}"#).is_err());
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"color","filter":{"equal":2}}"#).is_err());
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"unknown"}"#).is_err());
        assert!(ProtectionQuality::Color(ManaColor::Colorless).validate().is_err());
    }

    #[test]
    fn protection_quality_matches_all_widened_qualities() {
        let mono_white = ProtectionSubject::for_object(
            &[CardType::Creature],
            &[ManaColor::White],
            Some(2),
        );
        assert!(ProtectionQuality::Creature.matches_subject(mono_white));
        assert!(ProtectionQuality::Monocolored.matches_subject(mono_white));
        assert!(!ProtectionQuality::Multicolored.matches_subject(mono_white));
        assert!(ProtectionQuality::AllColors.matches_subject(mono_white));
        assert!(ProtectionQuality::Color(ManaColor::White).matches_subject(mono_white));
        assert!(!ProtectionQuality::Color(ManaColor::Black).matches_subject(mono_white));
        assert!(ProtectionQuality::ManaValue(ManaValueFilter::Equal(2)).matches_subject(mono_white));
        assert!(!ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(3)).matches_subject(mono_white));
        assert!(!ProtectionQuality::Player.matches_subject(mono_white));

        let multi_pw = ProtectionSubject::for_object(
            &[CardType::Planeswalker],
            &[ManaColor::Blue, ManaColor::Red, ManaColor::Colorless],
            Some(5),
        );
        assert!(ProtectionQuality::Planeswalker.matches_subject(multi_pw));
        assert!(ProtectionQuality::Multicolored.matches_subject(multi_pw));
        assert!(!ProtectionQuality::Monocolored.matches_subject(multi_pw));
        assert!(ProtectionQuality::AllColors.matches_subject(multi_pw));
        assert!(ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(4)).matches_subject(multi_pw));

        let colorless_artifact = ProtectionSubject::for_object(&[CardType::Artifact], &[], Some(0));
        assert!(ProtectionQuality::Artifact.matches_subject(colorless_artifact));
        assert!(!ProtectionQuality::AllColors.matches_subject(colorless_artifact));
        assert!(!ProtectionQuality::Monocolored.matches_subject(colorless_artifact));
        assert!(ProtectionQuality::ManaValue(ManaValueFilter::AtMost(0)).matches_subject(colorless_artifact));

        let instant = ProtectionSubject::for_object(&[CardType::Instant], &[ManaColor::Red], Some(1));
        assert!(ProtectionQuality::Instant.matches_subject(instant));
        assert!(!ProtectionQuality::Sorcery.matches_subject(instant));

        let sorcery = ProtectionSubject::for_object(&[CardType::Sorcery], &[ManaColor::Green], Some(3));
        assert!(ProtectionQuality::Sorcery.matches_subject(sorcery));
        assert!(!ProtectionQuality::Instant.matches_subject(sorcery));

        let player = ProtectionSubject::for_player();
        assert!(ProtectionQuality::Player.matches_subject(player));
        assert!(!ProtectionQuality::AllColors.matches_subject(player));
        assert!(!ProtectionQuality::ManaValue(ManaValueFilter::Equal(0)).matches_subject(player));
    }

    #[test]
    fn hexproof_from_matches_colors_and_qualities_for_opponents_only() {
        let colorless_artifact =
            ProtectionSubject::for_object(&[CardType::Artifact], &[ManaColor::Colorless], Some(2));
        let mono_black =
            ProtectionSubject::for_object(&[CardType::Instant], &[ManaColor::Black], Some(2));
        let azorius = ProtectionSubject::for_object(
            &[CardType::Creature],
            &[ManaColor::White, ManaColor::Blue],
            Some(3),
        );

        assert!(!hexproof_from_matches_subject(
            &[ManaColor::Black],
            &[HexproofQuality::Colorless],
            true,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[ManaColor::Black],
            &[],
            false,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Colorless],
            false,
            colorless_artifact,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::CardType {
                card_type: CardType::Artifact
            }],
            false,
            colorless_artifact,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Monocolored],
            false,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Multicolored],
            false,
            azorius,
        ));
        assert!(!hexproof_from_matches_subject(
            &[ManaColor::Colorless],
            &[],
            false,
            colorless_artifact,
        ));
        assert!(!matches_hexproof_quality(
            HexproofQuality::Colorless,
            ProtectionSubject::for_player()
        ));
    }

    #[test]
    fn requires_v6_preserves_legacy_variants() {
        for q in [
            ProtectionQuality::Creature,
            ProtectionQuality::Multicolored,
            ProtectionQuality::Color(ManaColor::Green),
        ] {
            assert!(!q.requires_v6());
        }
        for q in [
            ProtectionQuality::Monocolored,
            ProtectionQuality::AllColors,
            ProtectionQuality::Artifact,
            ProtectionQuality::Instant,
            ProtectionQuality::Sorcery,
            ProtectionQuality::Planeswalker,
            ProtectionQuality::Player,
            ProtectionQuality::ManaValue(ManaValueFilter::AtMost(3)),
        ] {
            assert!(q.requires_v6());
        }
    }

    #[test]
    fn eval_protection_fails_closed_without_source_facts() {
        let artifact = ProtectionSubject::for_object(&[CardType::Artifact], &[], Some(2));
        assert!(ProtectionQuality::Artifact.matches(artifact));
        assert!(ProtectionQuality::Artifact.applies_to(artifact));
        assert!(protected_from_subject(&[ProtectionQuality::Artifact], artifact));
        assert!(!protected_from_subject(
            &[ProtectionQuality::Color(ManaColor::Colorless)],
            artifact
        ));
        assert_eq!(
            eval_protection(&[ProtectionQuality::Color(ManaColor::Colorless)], None).unwrap(),
            false
        );
        assert!(eval_protection(&[ProtectionQuality::Artifact], None).is_err());
        assert_eq!(
            eval_protection(&[ProtectionQuality::Artifact], Some(artifact)).unwrap(),
            true
        );
    }
}
