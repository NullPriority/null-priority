//! Common quality matching after the caller establishes current or retained source facts.

use crate::game::artifacts::ManaColor;
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::events::SourceColors;
use crate::game::layers::CharacteristicFacts;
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

    pub fn matches(self, quality: ProtectionQuality) -> bool {
        match quality {
            ProtectionQuality::Creature => self.creature,
            ProtectionQuality::Multicolored => ManaColor::ALL
                .into_iter()
                .filter(|color| self.colors.contains(*color))
                .nth(1)
                .is_some(),
            ProtectionQuality::Color(color) => self.colors.contains(color),
        }
    }
}

/// Applies only the typed quality. The action, attachment, combat, or
/// damage owner decides what that quality means at its current stage.
/// A missing stage fact is explicit when a grant could matter.
pub fn protected_from(
    grants: &[ProtectionQuality],
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    if grants.is_empty() {
        return Ok(false);
    }
    let source = source.ok_or_else(|| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            "Protection requires the exact current or retained source facts",
        )
    })?;
    Ok(grants
        .iter()
        .copied()
        .any(|quality| source.matches(quality)))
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
        assert_eq!(
            protected_from(&[ProtectionQuality::Creature], None)
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability,
        );
    }
}
