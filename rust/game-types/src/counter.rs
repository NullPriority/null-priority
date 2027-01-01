//! Canonical names for player counters shared by authored programs and state.

use serde::{Deserialize, Serialize};

use crate::error::StateError;

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct PlayerCounterName(String);

impl PlayerCounterName {
    pub const POISON: &'static str = "poison";
    pub const ENERGY: &'static str = "energy";
    pub const EXPERIENCE: &'static str = "experience";
    pub const RAD: &'static str = "rad";
    pub const TICKET: &'static str = "ticket";
    pub const ACORN: &'static str = "acorn";
    pub const VELOCITY: &'static str = "velocity";
    /// CR 704.5c: Standard poison counter loss threshold.
    pub const POISON_LETHAL_THRESHOLD: u32 = 10;

    pub fn is_valid_canonical_name(name: &str) -> bool {
        !name.is_empty()
            && name.trim() == name
            && !name.chars().any(char::is_control)
            && name.to_lowercase() == name
            && name.split_whitespace().collect::<Vec<_>>().join(" ") == name
    }

    pub fn new(name: &str) -> Result<Self, StateError> {
        let name = name
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        if name.is_empty() || name.chars().any(char::is_control) {
            return Err(StateError::InvalidMutation("counter name is invalid"));
        }
        Ok(Self(name))
    }

    pub fn poison() -> Self {
        Self(Self::POISON.to_owned())
    }

    pub fn energy() -> Self {
        Self(Self::ENERGY.to_owned())
    }

    pub fn experience() -> Self {
        Self(Self::EXPERIENCE.to_owned())
    }

    pub fn rad() -> Self {
        Self(Self::RAD.to_owned())
    }

    pub fn ticket() -> Self {
        Self(Self::TICKET.to_owned())
    }

    pub fn acorn() -> Self {
        Self(Self::ACORN.to_owned())
    }

    pub fn velocity() -> Self {
        Self(Self::VELOCITY.to_owned())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }

    pub fn is_dedicated_field(&self) -> bool {
        matches!(self.0.as_str(), Self::POISON | Self::ENERGY)
    }

    pub fn is_known_player_counter(&self) -> bool {
        matches!(
            self.0.as_str(),
            Self::POISON
                | Self::ENERGY
                | Self::EXPERIENCE
                | Self::RAD
                | Self::TICKET
                | Self::ACORN
                | Self::VELOCITY
        )
    }

    /// CR 704.5c: A player with ten or more poison counters loses the game.
    pub fn is_lethal_at_ten(&self) -> bool {
        self.0 == Self::POISON
    }

    /// CR 704.5c: Check whether `amount` meets a positive lethal poison threshold.
    pub const fn is_lethal_poison(amount: u32, threshold: u32) -> bool {
        threshold > 0 && amount >= threshold
    }
}

impl TryFrom<String> for PlayerCounterName {
    type Error = StateError;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let name = Self::new(&value)?;
        if name.0 != value {
            return Err(StateError::InvalidSnapshot(
                "player counter name is not canonical",
            ));
        }
        Ok(name)
    }
}

impl From<PlayerCounterName> for String {
    fn from(value: PlayerCounterName) -> Self {
        value.0
    }
}
