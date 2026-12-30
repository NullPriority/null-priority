//! Closed instructions applied to a permanent as it enters.

use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EntryRule {
    Tapped,
    PlusOneCounters {
        amount: u32,
    },
    Counters {
        counter: super::CounterKind,
        amount: u32,
    },
    TappedUnlessLifePaid {
        amount: u32,
    },
    TappedUnlessControlledBasicType {
        basic_land_types: [BasicLandType; 2],
    },
    ChooseColor,
    ChooseSiegeMode,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum EntryAxis {
    Tapped,
    Counters,
    Color,
    SiegeMode,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandType {
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
}

impl BasicLandType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Plains => "plains",
            Self::Island => "island",
            Self::Swamp => "swamp",
            Self::Mountain => "mountain",
            Self::Forest => "forest",
        }
    }
}

impl EntryRule {
    pub fn stacking_axis(self) -> EntryAxis {
        match self {
            Self::Tapped
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. } => EntryAxis::Tapped,
            Self::PlusOneCounters { .. } | Self::Counters { .. } => EntryAxis::Counters,
            Self::ChooseColor => EntryAxis::Color,
            Self::ChooseSiegeMode => EntryAxis::SiegeMode,
        }
    }

    pub fn requires_entry_choice_carrier(self) -> bool {
        !matches!(self, Self::Tapped | Self::PlusOneCounters { .. })
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Tapped | Self::PlusOneCounters { amount: 1.. } => Ok(()),
            Self::Counters { amount: 1.., .. } => Ok(()),
            Self::TappedUnlessLifePaid { amount } if (1..=i32::MAX as u32).contains(amount) => {
                Ok(())
            }
            Self::TappedUnlessControlledBasicType { basic_land_types }
                if basic_land_types[0] != basic_land_types[1] =>
            {
                Ok(())
            }
            Self::ChooseColor => Ok(()),
            Self::ChooseSiegeMode => Err(Error::new(ErrorCode::UnsupportedCapability,
                "named siege entry choice is not implemented in this executable source")),
            Self::TappedUnlessLifePaid { .. } | Self::TappedUnlessControlledBasicType { .. } => {
                Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "invalid entry life or land-type operand",
                ))
            }
            Self::PlusOneCounters { amount: 0 } | Self::Counters { amount: 0, .. } => {
                Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "entry counter amount must be positive",
                ))
            }
        }
    }
}
