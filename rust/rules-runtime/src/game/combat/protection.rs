//! Common quality matching after the caller establishes current or retained source facts.

use crate::game::artifacts::ManaColor;
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::events::SourceColors;
use crate::game::layers::CharacteristicFacts;
use crate::game::state::SeatId;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProtectionSource {
    creature: bool,
    colors: SourceColors,
}

impl ProtectionSource {
    pub fn new(creature: bool, colors: SourceColors) -> Self {
        Self { creature, colors }
    }

    pub fn from_facts(facts: &CharacteristicFacts) -> Self {
        Self::new(
            facts.has_type(crate::game::artifacts::CardType::Creature),
            SourceColors::from_colors(&facts.colors),
        )
    }

    pub fn matches_color(self, color: ManaColor) -> bool {
        self.colors.contains(color)
    }

    pub fn matches(self, quality: ProtectionQuality) -> bool {
        match quality {
            ProtectionQuality::Creature => self.creature,
            ProtectionQuality::Multicolored => ManaColor::ALL
                .into_iter()
                .filter(|color| self.colors.contains(*color))
                .nth(1)
                .is_some(),
            ProtectionQuality::Color(color) => self.matches_color(color),
        }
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
