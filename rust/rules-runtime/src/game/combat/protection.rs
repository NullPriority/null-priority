//! Common quality matching after the caller establishes current or retained source facts.

use crate::game::artifacts::protection::{ACTUAL_COLORS, ProtectionQuality, ProtectionSubject};
use crate::game::artifacts::{CardType, ManaColor};
use crate::game::events::SourceColors;
use crate::game::layers::CharacteristicFacts;
use crate::game::state::SeatId;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProtectionSource {
    creature: bool,
    artifact: bool,
    instant: bool,
    sorcery: bool,
    planeswalker: bool,
    player: bool,
    mana_value: Option<u32>,
    colors: SourceColors,
}

impl ProtectionSource {
    pub fn new(creature: bool, colors: SourceColors) -> Self {
        Self {
            creature,
            artifact: false,
            instant: false,
            sorcery: false,
            planeswalker: false,
            player: false,
            mana_value: None,
            colors,
        }
    }

    pub fn from_object(
        card_types: &[CardType],
        colors: SourceColors,
        mana_value: Option<u32>,
    ) -> Self {
        Self {
            creature: card_types.contains(&CardType::Creature),
            artifact: card_types.contains(&CardType::Artifact),
            instant: card_types.contains(&CardType::Instant),
            sorcery: card_types.contains(&CardType::Sorcery),
            planeswalker: card_types.contains(&CardType::Planeswalker),
            player: false,
            mana_value,
            colors,
        }
    }

    pub fn from_player() -> Self {
        Self {
            creature: false,
            artifact: false,
            instant: false,
            sorcery: false,
            planeswalker: false,
            player: true,
            mana_value: None,
            colors: SourceColors::default(),
        }
    }

    pub fn from_subject(subject: ProtectionSubject<'_>) -> Self {
        if subject.is_player {
            Self::from_player()
        } else {
            Self::from_object(
                subject.card_types,
                SourceColors::from_colors(subject.colors),
                subject.mana_value,
            )
        }
    }

    pub fn from_facts(facts: &CharacteristicFacts) -> Self {
        Self::from_object(
            &facts.types,
            SourceColors::from_colors(&facts.colors),
            facts.mana_value,
        )
    }

    pub fn matches_color(self, color: ManaColor) -> bool {
        !self.player && self.colors.contains(color)
    }

    pub fn matches(self, quality: ProtectionQuality) -> bool {
        if self.player {
            return quality.matches_subject(ProtectionSubject::for_player());
        }
        let mut card_types = [CardType::Creature; 5];
        let mut type_len = 0;
        for (present, card_type) in [
            (self.creature, CardType::Creature),
            (self.artifact, CardType::Artifact),
            (self.instant, CardType::Instant),
            (self.sorcery, CardType::Sorcery),
            (self.planeswalker, CardType::Planeswalker),
        ] {
            if present {
                card_types[type_len] = card_type;
                type_len += 1;
            }
        }
        let mut colors = [ManaColor::Colorless; 5];
        let mut color_len = 0;
        for color in ACTUAL_COLORS {
            if self.colors.contains(color) {
                colors[color_len] = color;
                color_len += 1;
            }
        }
        quality.matches_subject(ProtectionSubject::for_object(
            &card_types[..type_len],
            &colors[..color_len],
            self.mana_value,
        ))
    }
}

fn is_relevant_quality(quality: ProtectionQuality) -> bool {
    !matches!(quality, ProtectionQuality::Color(ManaColor::Colorless))
}

fn format_qualities(qualities: &[ProtectionQuality]) -> String {
    qualities
        .iter()
        .map(|quality| format!("{quality:?}"))
        .collect::<Vec<_>>()
        .join(", ")
}

fn format_colors(colors: &[ManaColor]) -> String {
    colors
        .iter()
        .map(|color| format!("{color:?}"))
        .collect::<Vec<_>>()
        .join(", ")
}

/// Applies only the typed quality. The action, attachment, combat, or
/// damage owner decides what that quality means at its current stage.
/// A missing stage fact is explicit when a grant could matter.
pub fn protected_from(
    grants: &[ProtectionQuality],
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    let relevant: Vec<ProtectionQuality> = grants
        .iter()
        .copied()
        .filter(|&quality| is_relevant_quality(quality))
        .collect();
    if relevant.is_empty() {
        return Ok(false);
    }
    let source = source.ok_or_else(|| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Protection requires the exact current or retained source facts (relevant qualities: {})",
                format_qualities(&relevant)
            ),
        )
    })?;
    Ok(relevant.into_iter().any(|quality| source.matches(quality)))
}

/// CR 702.11d: color-qualified hexproof blocks only opposing actors' spells
/// or abilities from sources matching at least one granted color.
/// A missing source fact is explicit when the grant could matter.
#[allow(dead_code)]
pub fn hexproof_from_blocks(
    grants: &[ManaColor],
    controller: SeatId,
    actor: SeatId,
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    if grants.is_empty() || actor == controller {
        return Ok(false);
    }
    let relevant: Vec<ManaColor> = grants
        .iter()
        .copied()
        .filter(|&color| color != ManaColor::Colorless)
        .collect();
    if relevant.is_empty() {
        return Ok(false);
    }
    let source = source.ok_or_else(|| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Hexproof from a color requires the exact current or retained source facts (controller={controller:?}, actor={actor:?}, relevant colors: {})",
                format_colors(&relevant)
            ),
        )
    })?;
    Ok(relevant
        .into_iter()
        .any(|color| source.matches_color(color)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quality_uses_types_and_distinct_actual_source_colors() {
        let colorless_creature = ProtectionSource::new(true, SourceColors::default());
        assert!(protected_from(&[ProtectionQuality::Creature], Some(colorless_creature)).unwrap());
        assert!(
            !protected_from(&[ProtectionQuality::Multicolored], Some(colorless_creature)).unwrap()
        );

        let blue_artifact = ProtectionSource::new(
            false,
            SourceColors::from_colors(&[ManaColor::Blue, ManaColor::Blue, ManaColor::Colorless]),
        );
        assert!(!blue_artifact.matches(ProtectionQuality::Creature));
        assert!(!blue_artifact.matches(ProtectionQuality::Multicolored));
        assert!(blue_artifact.matches(ProtectionQuality::Color(ManaColor::Blue)));

        let two_colors = ProtectionSource::new(
            false,
            SourceColors::from_colors(&[ManaColor::White, ManaColor::Blue]),
        );
        assert!(two_colors.matches(ProtectionQuality::Multicolored));
    }

    #[test]
    fn all_extended_protection_qualities_match_accurately() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;

        let mono_white_creature = ProtectionSource::from_object(
            &[CardType::Creature],
            SourceColors::from_colors(&[ManaColor::White]),
            Some(2),
        );
        assert!(protected_from(&[ProtectionQuality::Monocolored], Some(mono_white_creature)).unwrap());
        assert!(protected_from(&[ProtectionQuality::AllColors], Some(mono_white_creature)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Multicolored], Some(mono_white_creature)).unwrap());
        assert!(
            protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::Equal(2))],
                Some(mono_white_creature)
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(3))],
                Some(mono_white_creature)
            )
            .unwrap()
        );
        assert!(!protected_from(&[ProtectionQuality::Player], Some(mono_white_creature)).unwrap());

        let colorless_artifact = ProtectionSource::from_object(
            &[CardType::Artifact],
            SourceColors::default(),
            Some(0),
        );
        assert!(protected_from(&[ProtectionQuality::Artifact], Some(colorless_artifact)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::AllColors], Some(colorless_artifact)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Monocolored], Some(colorless_artifact)).unwrap());
        assert!(
            protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtMost(0))],
                Some(colorless_artifact)
            )
            .unwrap()
        );

        let instant = ProtectionSource::from_object(
            &[CardType::Instant],
            SourceColors::from_colors(&[ManaColor::Red]),
            Some(1),
        );
        assert!(protected_from(&[ProtectionQuality::Instant], Some(instant)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Sorcery], Some(instant)).unwrap());

        let sorcery = ProtectionSource::from_object(
            &[CardType::Sorcery],
            SourceColors::from_colors(&[ManaColor::Green]),
            Some(3),
        );
        assert!(protected_from(&[ProtectionQuality::Sorcery], Some(sorcery)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Instant], Some(sorcery)).unwrap());

        let pw = ProtectionSource::from_object(
            &[CardType::Planeswalker],
            SourceColors::from_colors(&[ManaColor::Blue, ManaColor::Black]),
            Some(4),
        );
        assert!(protected_from(&[ProtectionQuality::Planeswalker], Some(pw)).unwrap());
        assert!(protected_from(&[ProtectionQuality::AllColors], Some(pw)).unwrap());
        assert!(protected_from(&[ProtectionQuality::Multicolored], Some(pw)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Monocolored], Some(pw)).unwrap());

        let player = ProtectionSource::from_player();
        assert!(protected_from(&[ProtectionQuality::Player], Some(player)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::AllColors], Some(player)).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Creature], Some(player)).unwrap());
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::Equal(0))],
                Some(player)
            )
            .unwrap()
        );

        let missing_mv = ProtectionSource::new(true, SourceColors::default());
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtMost(10))],
                Some(missing_mv)
            )
            .unwrap()
        );

        let from_subj = ProtectionSource::from_subject(ProtectionSubject::for_object(
            &[CardType::Artifact, CardType::Creature],
            &[ManaColor::White, ManaColor::Green],
            Some(3),
        ));
        assert!(from_subj.matches(ProtectionQuality::Artifact));
        assert!(from_subj.matches(ProtectionQuality::Creature));
        assert!(from_subj.matches(ProtectionQuality::Multicolored));
        assert!(from_subj.matches(ProtectionQuality::AllColors));
        assert!(from_subj.matches(ProtectionQuality::ManaValue(ManaValueFilter::Equal(3))));
    }

    #[test]
    fn relevant_missing_source_is_an_explicit_failure() {
        assert!(!protected_from(&[], None).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Color(ManaColor::Colorless)], None).unwrap());
        let err = protected_from(&[ProtectionQuality::Creature], None).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        assert!(err.detail.contains("Creature"));
    }

    #[test]
    fn hexproof_from_blocks_only_matching_opposing_sources() {
        let (owner, opponent) = (SeatId(0), SeatId(1));
        let black = ProtectionSource::new(false, SourceColors::from_colors(&[ManaColor::Black]));
        let green_black = ProtectionSource::new(
            true,
            SourceColors::from_colors(&[ManaColor::Green, ManaColor::Black]),
        );
        let green = ProtectionSource::new(true, SourceColors::from_colors(&[ManaColor::Green]));
        let colorless = ProtectionSource::new(false, SourceColors::default());

        assert!(!hexproof_from_blocks(&[ManaColor::Black], owner, owner, None).unwrap());
        assert!(hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(black)).unwrap());
        assert!(
            hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(green_black)).unwrap()
        );
        assert!(!hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(green)).unwrap());
        assert!(
            !hexproof_from_blocks(&[ManaColor::Colorless], owner, opponent, Some(colorless))
                .unwrap()
        );
        assert!(!hexproof_from_blocks(&[ManaColor::Colorless], owner, opponent, None).unwrap());
        assert!(!hexproof_from_blocks(&[], owner, opponent, None).unwrap());
        let err = hexproof_from_blocks(&[ManaColor::Black], owner, opponent, None).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        assert!(err.detail.contains("Black"));
    }
}
