//! Extracted pure data types from `rules-runtime/src/game/actions/rules.rs`.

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
    pub legendary_sorcery: LegendarySorceryRule,
    pub cast_source_placement: CastSourcePlacement,
    pub target_announcements: AnnouncementTiming,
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
}

impl Default for ActionRuleModes {
    fn default() -> Self {
        Self::established()
    }
}
