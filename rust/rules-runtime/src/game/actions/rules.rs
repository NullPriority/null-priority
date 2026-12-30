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
