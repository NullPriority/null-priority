//! Immutable, closed mana producers observing a committed paid tap.

use super::ManaBundle;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ImmediateManaRider {
    AttachedLand { fixed_bundle: ManaBundle },
}

impl ImmediateManaRider {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::AttachedLand { fixed_bundle }
                if fixed_bundle.iter().any(|&amount| amount > 0) =>
            {
                Ok(())
            }
            _ => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "immediate mana rider requires positive fixed output",
            )),
        }
    }
}
