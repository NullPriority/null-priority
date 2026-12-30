//! Closed instructions applied to a permanent as it enters.

use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EntryRule {
    Tapped,
    PlusOneCounters { amount: u32 },
}

impl EntryRule {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Tapped | Self::PlusOneCounters { amount: 1.. } => Ok(()),
            Self::PlusOneCounters { amount: 0 } => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "entry counter amount must be positive",
            )),
        }
    }
}
