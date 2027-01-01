//! Immutable timing for a reveal-scheduled opening-hand trigger.

use serde::{Deserialize, Serialize};
use np_game_types::identity::SeatId;
use np_game_types::error::Error;

pub const HANDLER_OPENING_HAND_REVEAL: &str = "permission.action.opening-hand-reveal.v1";
pub const CAP_OPENING_HAND_REVEAL: &str = "game.opening_hand.reveal_scheduled";

/// Closed timing window for a delayed trigger scheduled by revealing a card
/// from a player's opening hand (CR 103.6b).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpeningRevealTiming {
    /// "at the beginning of the first upkeep"
    FirstUpkeep,
    /// "at the beginning of your first upkeep"
    YourFirstUpkeep,
    /// "at the beginning of your first main phase of the game"
    YourFirstMain,
}

impl OpeningRevealTiming {
    pub fn from_wire(value: &str) -> Option<Self> {
        match value {
            "first_upkeep" => Some(Self::FirstUpkeep),
            "your_first_upkeep" => Some(Self::YourFirstUpkeep),
            "your_first_main" => Some(Self::YourFirstMain),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::FirstUpkeep => "first_upkeep",
            Self::YourFirstUpkeep => "your_first_upkeep",
            Self::YourFirstMain => "your_first_main",
        }
    }

    pub const fn validate(self) -> Result<(), Error> {
        Ok(())
    }

    /// True when this scheduled trigger fires at the beginning of an upkeep
    /// step owned by `turn_owner` for a revealing `controller`.
    pub const fn matches_upkeep(self, turn_owner: SeatId, controller: SeatId) -> bool {
        match self {
            Self::FirstUpkeep => true,
            Self::YourFirstUpkeep => turn_owner.0 == controller.0,
            Self::YourFirstMain => false,
        }
    }

    /// True when this scheduled trigger fires at the beginning of the first
    /// main phase owned by `turn_owner` for a revealing `controller`.
    pub const fn matches_first_main(self, turn_owner: SeatId, controller: SeatId) -> bool {
        match self {
            Self::FirstUpkeep | Self::YourFirstUpkeep => false,
            Self::YourFirstMain => turn_owner.0 == controller.0,
        }
    }
}
