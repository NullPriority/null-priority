//! Object, zone, face, and placement vocabulary without mutable game state.

use serde::{Deserialize, Serialize};

use crate::identity::{EventId, ObjectRef, SeatId};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Zone {
    Library,
    Hand,
    Battlefield,
    Graveyard,
    Exile,
    Command,
    Stack,
    Outside,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObjectKind {
    Card,
    Token,
    /// CR 704.5e / 707.10 / 707.12: a non-token copy of a spell or card
    /// (no physical card, distinct from both `Card` and `Token`).
    Copy,
}

impl ObjectKind {
    pub const fn is_card(self) -> bool {
        matches!(self, Self::Card)
    }

    pub const fn is_token(self) -> bool {
        matches!(self, Self::Token)
    }

    pub const fn is_copy(self) -> bool {
        matches!(self, Self::Copy)
    }

    /// True for non-physical objects (`Token` or `Copy`) that have no `PhysicalCardId`.
    pub const fn is_synthetic(self) -> bool {
        matches!(self, Self::Token | Self::Copy)
    }

    pub const fn has_physical_card(self) -> bool {
        matches!(self, Self::Card)
    }

    /// CR 704.5d / 704.5e: returns `true` when this object kind must cease to exist
    /// in `zone` during state-based actions.
    pub const fn ceases_in_zone(self, zone: Zone) -> bool {
        match self {
            Self::Card => false,
            Self::Token => !matches!(zone, Zone::Battlefield | Zone::Outside),
            Self::Copy => !matches!(zone, Zone::Stack | Zone::Battlefield | Zone::Outside),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachmentTarget {
    Object(ObjectRef),
    Player(SeatId),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentEffect {
    RemoveCreatureType,
}

/// Relative insertion position when moving a card into a library.
/// Library vectors are ordered bottom = index `0`, top = index `len`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryPosition {
    #[default]
    Top,
    Bottom,
    /// 1-based ordinal from the top; values `>= 2` map to `len.saturating_sub(n - 1)`.
    FromTop(usize),
    /// Insert into the library, then shuffle the owner's library.
    Shuffle,
}

impl LibraryPosition {
    pub fn validate(self) -> Result<(), &'static str> {
        match self {
            Self::Top | Self::Bottom | Self::Shuffle => Ok(()),
            Self::FromTop(n) if n >= 2 => Ok(()),
            Self::FromTop(_) => Err("library ordinal position must be >= 2"),
        }
    }

    /// Exact parity with Python `ZoneTransitionModel.library_index`.
    pub fn insertion_index(self, library_len: usize) -> usize {
        match self {
            Self::Top | Self::Shuffle => library_len,
            Self::Bottom => 0,
            Self::FromTop(n) => library_len.saturating_sub(n.saturating_sub(1)),
        }
    }
}

/// Active face of a transforming double-faced object (CR 712).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceState {
    #[default]
    Front,
    Back,
}

impl FaceState {
    pub const fn is_default(&self) -> bool {
        matches!(self, Self::Front)
    }

    pub const fn is_back(self) -> bool {
        matches!(self, Self::Back)
    }

    pub const fn toggled(self) -> Self {
        match self {
            Self::Front => Self::Back,
            Self::Back => Self::Front,
        }
    }
}

/// Identifies one door (half) of a Room split permanent (CR 709.5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RoomDoor {
    Left,
    Right,
}

impl RoomDoor {
    pub const fn other(self) -> Self {
        match self {
            Self::Left => Self::Right,
            Self::Right => Self::Left,
        }
    }

    pub const fn index(self) -> usize {
        match self {
            Self::Left => 0,
            Self::Right => 1,
        }
    }

    pub const fn bit(self) -> u8 {
        match self {
            Self::Left => 0b01,
            Self::Right => 0b10,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SiegeMode {
    Khans,
    Dragons,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileLinkLifetime {
    ReturnOnSourceDeparture,
    LinkedSourceEffect,
    Champion { pair: ChampionPairKey },
    Encoded { choice: EventId },
}

/// The printed card identity and source line of one pair of champion abilities.
/// Zone occurrence identity remains in the containing exile link.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChampionPairKey {
    oracle: [u8; 16],
    line: u32,
}

impl ChampionPairKey {
    pub fn new(oracle_id: &str, line: u32) -> Option<Self> {
        let parts: Vec<_> = oracle_id.split('-').collect();
        if line == 0
            || parts.iter().map(|part| part.len()).ne([8, 4, 4, 4, 12])
            || !parts.iter().all(|part| part.bytes().all(|e| e.is_ascii_hexdigit()))
        {
            return None;
        }
        let uuid = u128::from_str_radix(&parts.concat(), 16).ok()?;
        Some(Self { oracle: uuid.to_be_bytes(), line })
    }

    pub fn line(self) -> u32 {
        self.line
    }
}
