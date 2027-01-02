//! Typed action semantics selected by the admitted native or historical profile.

pub use np_rules_state_data::actions::rules::{
    ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule,
};

pub trait ActionRuleModesExt: Sized {
    fn established() -> Self;
    fn current() -> Self;
    fn is_established(&self) -> bool;
    fn is_current(&self) -> bool;
    fn requires_legendary_enabler(&self) -> bool;
    fn places_cast_source_before_payment(&self) -> bool;
    fn places_all_cast_sources_before_payment(&self) -> bool;
    fn announces_targets_before_payment(&self) -> bool;
    fn validate(&self) -> Result<(), &'static str>;
    fn legendary_sorcery(&self) -> LegendarySorceryRule;
    fn cast_source_placement(&self) -> CastSourcePlacement;
    fn target_announcements(&self) -> AnnouncementTiming;
}

impl ActionRuleModesExt for ActionRuleModes {
    fn established() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::LegacyUnqualified,
            cast_source_placement: CastSourcePlacement::PhysicalBeforePayment,
            target_announcements: AnnouncementTiming::AfterPayment,
        }
    }
    fn current() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::ControlledLegendaryEnabler,
            cast_source_placement: CastSourcePlacement::BeforePayment,
            target_announcements: AnnouncementTiming::BeforePayment,
        }
    }
    fn is_established(&self) -> bool {
        *self == Self::established()
    }
    fn is_current(&self) -> bool {
        *self == Self::current()
    }
    fn requires_legendary_enabler(&self) -> bool {
        matches!(
            self.legendary_sorcery,
            LegendarySorceryRule::ControlledLegendaryEnabler
        )
    }
    fn places_cast_source_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::PhysicalBeforePayment | CastSourcePlacement::BeforePayment
        )
    }
    fn places_all_cast_sources_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::BeforePayment
        )
    }
    fn announces_targets_before_payment(&self) -> bool {
        matches!(self.target_announcements, AnnouncementTiming::BeforePayment)
    }
    fn validate(&self) -> Result<(), &'static str> {
        if self.announces_targets_before_payment() && !self.places_all_cast_sources_before_payment()
        {
            return Err(
                "target announcements before payment require cast source placement before payment",
            );
        }
        Ok(())
    }
    fn legendary_sorcery(&self) -> LegendarySorceryRule {
        self.legendary_sorcery
    }
    fn cast_source_placement(&self) -> CastSourcePlacement {
        self.cast_source_placement
    }
    fn target_announcements(&self) -> AnnouncementTiming {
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
