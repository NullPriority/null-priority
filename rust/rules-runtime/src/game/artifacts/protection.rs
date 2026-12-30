//! Typed source qualities used by stage-specific protection checks.

use super::ManaColor;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "color",
    deny_unknown_fields
)]
pub enum ProtectionQuality {
    Creature,
    Multicolored,
    Color(ManaColor),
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
}
