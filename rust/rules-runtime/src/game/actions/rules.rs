//! Typed action semantics selected by the admitted native or historical profile.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LegendarySorceryRule {
    LegacyUnqualified,
    ControlledLegendaryEnabler,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncementTiming {
    AfterPayment,
    BeforePayment,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastSourcePlacement {
    AfterPayment,
    PhysicalBeforePayment,
    BeforePayment,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActionRuleModes {
    legendary_sorcery: LegendarySorceryRule,
    cast_source_placement: CastSourcePlacement,
    target_announcements: AnnouncementTiming,
}

impl Default for ActionRuleModes {
    fn default() -> Self {
        Self::established()
    }
}

impl ActionRuleModes {
    pub const fn established() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::LegacyUnqualified,
            cast_source_placement: CastSourcePlacement::PhysicalBeforePayment,
            target_announcements: AnnouncementTiming::AfterPayment,
        }
    }

    pub const fn current() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::ControlledLegendaryEnabler,
            cast_source_placement: CastSourcePlacement::BeforePayment,
            target_announcements: AnnouncementTiming::BeforePayment,
        }
    }

    pub fn is_established(&self) -> bool {
        *self == Self::established()
    }

    pub fn is_current(&self) -> bool {
        *self == Self::current()
    }

    pub const fn requires_legendary_enabler(&self) -> bool {
        matches!(
            self.legendary_sorcery,
            LegendarySorceryRule::ControlledLegendaryEnabler
        )
    }

    pub const fn places_cast_source_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::PhysicalBeforePayment | CastSourcePlacement::BeforePayment
        )
    }

    pub const fn places_all_cast_sources_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::BeforePayment
        )
    }

    pub const fn announces_targets_before_payment(&self) -> bool {
        matches!(self.target_announcements, AnnouncementTiming::BeforePayment)
    }

    /// Reject incoherent CR 601.2 timing combinations where targets are
    /// announced before payment without full pre-payment stack placement.
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.announces_targets_before_payment() && !self.places_all_cast_sources_before_payment()
        {
            return Err(
                "target announcements before payment require cast source placement before payment",
            );
        }
        Ok(())
    }

    pub const fn legendary_sorcery(&self) -> LegendarySorceryRule {
        self.legendary_sorcery
    }
    pub const fn cast_source_placement(&self) -> CastSourcePlacement {
        self.cast_source_placement
    }
    pub const fn target_announcements(&self) -> AnnouncementTiming {
        self.target_announcements
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn action_rule_modes_presets_and_validation_are_coherent() {
        let established = ActionRuleModes::established();
        assert!(established.is_established());
        assert!(!established.is_current());
        assert_eq!(ActionRuleModes::default(), established);
        assert!(established.validate().is_ok());
        assert!(!established.requires_legendary_enabler());
        assert!(established.places_cast_source_before_payment());
        assert!(!established.places_all_cast_sources_before_payment());
        assert!(!established.announces_targets_before_payment());

        let current = ActionRuleModes::current();
        assert!(current.is_current());
        assert!(!current.is_established());
        assert!(current.validate().is_ok());
        assert!(current.requires_legendary_enabler());
        assert!(current.places_cast_source_before_payment());
        assert!(current.places_all_cast_sources_before_payment());
        assert!(current.announces_targets_before_payment());

        let invalid_after = ActionRuleModes {
            legendary_sorcery: LegendarySorceryRule::ControlledLegendaryEnabler,
            cast_source_placement: CastSourcePlacement::AfterPayment,
            target_announcements: AnnouncementTiming::BeforePayment,
        };
        assert!(invalid_after.validate().is_err());

        let invalid_physical = ActionRuleModes {
            legendary_sorcery: LegendarySorceryRule::LegacyUnqualified,
            cast_source_placement: CastSourcePlacement::PhysicalBeforePayment,
            target_announcements: AnnouncementTiming::BeforePayment,
        };
        assert!(invalid_physical.validate().is_err());

        let json = serde_json::to_string(&current).unwrap();
        let decoded: ActionRuleModes = serde_json::from_str(&json).unwrap();
        assert_eq!(decoded, current);
        assert!(
            serde_json::from_str::<ActionRuleModes>(
                r#"{"legendary_sorcery":"controlled_legendary_enabler","cast_source_placement":"before_payment","target_announcements":"before_payment","extra":true}"#
            )
            .is_err()
        );
    }
}
