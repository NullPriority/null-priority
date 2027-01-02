//! Immutable game-format vocabulary and its authored capability profile.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GameFormat {
    Traditional,
    Constructed,
    #[default]
    Commander,
}

impl GameFormat {
    pub fn is_commander(value: &Self) -> bool {
        *value == Self::Commander
    }

    pub const fn capability_profile(self) -> crate::artifacts::CapabilityProfile {
        use crate::artifacts::CapabilityProfile;
        match self {
            Self::Traditional => CapabilityProfile::Traditional,
            Self::Commander | Self::Constructed => CapabilityProfile::CommanderReview,
        }
    }
}
