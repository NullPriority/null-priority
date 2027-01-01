//! Immutable dungeon program contracts.

use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

use crate::artifacts::AbilityKind;
use crate::artifacts::TriggerEvent;
use crate::artifacts::instruction::TombChoiceRoom;
use crate::artifacts::trigger::PlayerRelation;
use crate::event_spec::Cardinality;
use crate::event_spec::SourceRoster;
use crate::event_spec::StepPlayer;
use crate::event_spec::Timing;
use np_game_types::turn::Step;

pub fn tomb_room_reference(room: TombChoiceRoom) -> DungeonRoomRef {
    DungeonRoomRef::new(
        DungeonId::Tomb,
        match room {
            TombChoiceRoom::VeilsOfFear => 1,
            TombChoiceRoom::SandfallCell => 2,
            TombChoiceRoom::Oubliette => 3,
        },
    )
}

pub fn is_opponent_upkeep(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
    if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
        && sub.intervening.is_none() && sub.limit.is_none()
        && matches!(sub.timing, Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Opponent),
            only_first_postcombat_main: false,
        }))
}

/// Static definition of one room within a pinned traditional dungeon card.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DungeonRoomDef {
    pub label: &'static str,
    pub exits: &'static [u8],
}

/// Pinned traditional dungeon card identities (CR 309.2 / CR 701.46).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DungeonId {
    LostMine,
    MadMage,
    Tomb,
    Undercity,
}

/// Mode of venturing into a dungeon (ordinary vs. "venture into Undercity").
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VentureMode {
    Ordinary,
    Undercity,
}

const LOST_MINE_ROOMS: &[DungeonRoomDef] = &[
    DungeonRoomDef {
        label: "Cave Entrance",
        exits: &[1, 2],
    },
    DungeonRoomDef {
        label: "Goblin Lair",
        exits: &[3, 4],
    },
    DungeonRoomDef {
        label: "Mine Tunnels",
        exits: &[4, 5],
    },
    DungeonRoomDef {
        label: "Storeroom",
        exits: &[6],
    },
    DungeonRoomDef {
        label: "Dark Pool",
        exits: &[6],
    },
    DungeonRoomDef {
        label: "Fungi Cavern",
        exits: &[6],
    },
    DungeonRoomDef {
        label: "Temple of Dumathoin",
        exits: &[],
    },
];

const MAD_MAGE_ROOMS: &[DungeonRoomDef] = &[
    DungeonRoomDef {
        label: "Yawning Portal",
        exits: &[1],
    },
    DungeonRoomDef {
        label: "Dungeon Level",
        exits: &[2, 3],
    },
    DungeonRoomDef {
        label: "Goblin Bazaar",
        exits: &[4],
    },
    DungeonRoomDef {
        label: "Twisted Caverns",
        exits: &[4],
    },
    DungeonRoomDef {
        label: "Lost Level",
        exits: &[5, 6],
    },
    DungeonRoomDef {
        label: "Runestone Caverns",
        exits: &[7],
    },
    DungeonRoomDef {
        label: "Muiral's Graveyard",
        exits: &[7],
    },
    DungeonRoomDef {
        label: "Deep Mines",
        exits: &[8],
    },
    DungeonRoomDef {
        label: "Mad Wizard's Lair",
        exits: &[],
    },
];

const TOMB_ROOMS: &[DungeonRoomDef] = &[
    DungeonRoomDef {
        label: "Trapped Entry",
        exits: &[1, 3],
    },
    DungeonRoomDef {
        label: "Veils of Fear",
        exits: &[2],
    },
    DungeonRoomDef {
        label: "Sandfall Cell",
        exits: &[4],
    },
    DungeonRoomDef {
        label: "Oubliette",
        exits: &[4],
    },
    DungeonRoomDef {
        label: "Cradle of the Death God",
        exits: &[],
    },
];

const UNDERCITY_ROOMS: &[DungeonRoomDef] = &[
    DungeonRoomDef {
        label: "Secret Entrance",
        exits: &[1, 2],
    },
    DungeonRoomDef {
        label: "Forge",
        exits: &[3, 4],
    },
    DungeonRoomDef {
        label: "Lost Well",
        exits: &[4, 5],
    },
    DungeonRoomDef {
        label: "Trap!",
        exits: &[6],
    },
    DungeonRoomDef {
        label: "Arena",
        exits: &[6, 7],
    },
    DungeonRoomDef {
        label: "Stash",
        exits: &[7],
    },
    DungeonRoomDef {
        label: "Archives",
        exits: &[8],
    },
    DungeonRoomDef {
        label: "Catacombs",
        exits: &[8],
    },
    DungeonRoomDef {
        label: "Throne of the Dead Three",
        exits: &[],
    },
];

/// Ordered list of all pinned dungeons.
pub const ALL_DUNGEONS: &[DungeonId] = &[
    DungeonId::LostMine,
    DungeonId::MadMage,
    DungeonId::Tomb,
    DungeonId::Undercity,
];

/// Ordered list of ordinary-venture entry dungeons (excludes Undercity).
pub const ORDINARY_DUNGEONS: &[DungeonId] = &[
    DungeonId::LostMine,
    DungeonId::MadMage,
    DungeonId::Tomb,
];

impl DungeonId {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::LostMine => "lost_mine",
            Self::MadMage => "mad_mage",
            Self::Tomb => "tomb",
            Self::Undercity => "undercity",
        }
    }

    pub fn parse_id(raw: &str) -> Option<Self> {
        match raw {
            "lost_mine" => Some(Self::LostMine),
            "mad_mage" => Some(Self::MadMage),
            "tomb" => Some(Self::Tomb),
            "undercity" => Some(Self::Undercity),
            _ => None,
        }
    }

    pub const fn display_name(self) -> &'static str {
        match self {
            Self::LostMine => "Lost Mine of Phandelver",
            Self::MadMage => "Dungeon of the Mad Mage",
            Self::Tomb => "Tomb of Annihilation",
            Self::Undercity => "Undercity // The Initiative",
        }
    }

    pub const fn entry_mode(self) -> VentureMode {
        match self {
            Self::Undercity => VentureMode::Undercity,
            Self::LostMine | Self::MadMage | Self::Tomb => VentureMode::Ordinary,
        }
    }

    pub const fn rooms(self) -> &'static [DungeonRoomDef] {
        match self {
            Self::LostMine => LOST_MINE_ROOMS,
            Self::MadMage => MAD_MAGE_ROOMS,
            Self::Tomb => TOMB_ROOMS,
            Self::Undercity => UNDERCITY_ROOMS,
        }
    }

    pub const fn room_count(self) -> usize {
        self.rooms().len()
    }

    pub fn room(self, index: u8) -> Option<&'static DungeonRoomDef> {
        self.rooms().get(usize::from(index))
    }

    pub fn is_bottommost(self, index: u8) -> bool {
        self.room(index).is_some_and(|room| room.exits.is_empty())
    }
}

/// Reference to a single room in one of the pinned traditional dungeons.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonRoomRef {
    pub dungeon: DungeonId,
    pub index: u8,
}

impl DungeonRoomRef {
    pub const fn new(dungeon: DungeonId, index: u8) -> Self {
        Self { dungeon, index }
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.dungeon.room(self.index).is_none() {
            return Err(invalid_state(format!(
                "dungeon room index {} out of range for {}",
                self.index,
                self.dungeon.as_str()
            )));
        }
        Ok(())
    }

    pub fn label(&self) -> &'static str {
        self.dungeon
            .room(self.index)
            .map(|room| room.label)
            .unwrap_or("")
    }

    pub fn exits(&self) -> &'static [u8] {
        self.dungeon
            .room(self.index)
            .map(|room| room.exits)
            .unwrap_or(&[])
    }

    pub fn is_bottommost(&self) -> bool {
        self.dungeon.is_bottommost(self.index)
    }

    /// Canonical wire choice identifier matching `quorune/dungeon_progress.py`.
    pub fn choice_id(&self) -> String {
        format!("{}:{}", self.dungeon.as_str(), self.index)
    }

    /// Canonical compiled room-ability program key (`dungeon-room:{dungeon}:{index}`).
    pub fn program_key(&self) -> String {
        format!("dungeon-room:{}", self.choice_id())
    }

    /// Strictly parse `"{dungeon}:{index}"`, rejecting leading zeros or signs.
    pub fn parse_choice_id(raw: &str) -> Option<Self> {
        let (dungeon_str, index_str) = raw.split_once(':')?;
        let dungeon = DungeonId::parse_id(dungeon_str)?;
        let index = index_str.parse::<u8>().ok()?;
        if index_str != index.to_string() {
            return None;
        }
        let room = Self { dungeon, index };
        room.validate().ok()?;
        Some(room)
    }
}

fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub const THRONE_ROOM: DungeonRoomRef = DungeonRoomRef::new(DungeonId::Undercity, 8);
