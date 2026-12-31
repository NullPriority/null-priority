//! W8_HOOKLIST:
//! Wave 8T Runtime Implementation Module 01 (`w8_rt_impl_01`) — concrete,
//! self-contained, compile-clean Rust state machines, strict validators,
//! reversible undo/rollback journaling, canonical serde snapshot round-trip
//! checkers, and 10 focused unit tests covering three player-designation and
//! variant subsystems (~45 cards est., tier `10_49`):
//!   1. **Start Your Engines! / Speed / Max Speed** (CR 702.179 / CR 722)
//!      - `0..=4` strictly bounded, monotonic speed per seat (`0` = no speed,
//!        `1..=3` = active speed, `4` = max speed).
//!      - Once-per-turn loss-of-life triggered increase during the player's own
//!        turn when an opponent loses life (combat damage, non-combat damage,
//!        or direct life loss) and `1 <= speed < 4`.
//!   2. **City's Blessing / Ascend** (CR 702.131)
//!      - Permanent per-player designation granted when controlling `>= 10`
//!        qualifying (unphased, battlefield) permanents via static Ascend or
//!        spell/ability Ascend resolution.
//!      - Survives permanent count dropping below 10 (and loss of the Ascend
//!        source); still strictly reversible via engine undo/rollback tokens.
//!   3. **The Initiative & Venture into the Dungeon** (CR 309 / CR 725)
//!      - Canonical acyclic dungeon room graphs for `Undercity` (9 rooms),
//!        `LostMineOfPhandelver` (7 rooms), `DungeonOfTheMadMage` (9 rooms),
//!        and `TombOfAnnihilation` (5 rooms) with DAG/reachability validator.
//!      - CR 309.6 bottommost-room completion (`pending_bottom_room` +
//!        `resolve_bottom_room_completion`, plus immediate completion when
//!        venturing again while still on a terminal room).
//!      - Unique `initiative_holder: Option<SeatId>`, `take_initiative` always
//!        venturing into Undercity (or advancing the player's current dungeon
//!        per CR 725.4), upkeep trigger, and monarch-style combat damage steal.
//!
//! Integration hook targets for Wave 9 wiring (NO existing files modified in 8T):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    - Add `#[allow(dead_code)] pub mod w8_rt_impl_01;`
//! 2. `rust/rules-runtime/src/game/state.rs`:
//!    - Reconciliation: `Player::citys_blessing` (`has_citys_blessing(SeatId)`,
//!      `grant_citys_blessing(SeatId)`) ALREADY exists in `state.rs` (lines 413,
//!      1156, 1162). Wave 9 MUST reuse that field for `AscendState` instead of
//!      duplicating a second blessing boolean on `Player`.
//!    - Add `speed: SpeedState` and `dungeon_initiative: DungeonInitiativeState`
//!      (or thin field adapters) onto `GameState` with matching undo-journal
//!      hooks in `state/transaction.rs`.
//! 3. `rust/rules-runtime/src/game/lowering/w8_static_speed_exert.rs`:
//!    - Route `ability.static.start-your-engines.v1` SBA/static checks into
//!      `SpeedState::start_your_engines` and max-speed gates into `has_max_speed`.
//! 4. `rust/rules-runtime/src/game/lowering/w8_static_ascend_init.rs`:
//!    - Route `ability.static.ascend.v1` checks into `AscendState::evaluate_seat`
//!      and `take_initiative` instructions into `DungeonInitiativeState::take_initiative`.
//! 5. `rust/rules-runtime/src/game/combat/` & `rust/rules-runtime/src/game/scheduler/`:
//!    - On combat damage dealt to a player: notify both `record_life_loss`
//!      (for opponent life loss -> speed trigger) and `record_combat_damage`
//!      (for initiative steal).
//!    - On turn start: call `SpeedState::begin_turn`.
//!    - On upkeep step: call `DungeonInitiativeState::begin_upkeep`.
//!
//! Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero edits to
//! existing files, zero cargo/build/test invocations in Wave 8T.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::state::{ObjectRef, SeatId, Zone};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_RT_IMPL_SCHEMA_VERSION: u16 = 6;

/// CR 702.179: maximum player speed value ("max speed").
pub const MAX_SPEED: u8 = 4;
/// CR 702.179: speed value assigned when starting your engines from 0.
pub const INITIAL_ACTIVE_SPEED: u8 = 1;
/// CR 702.131: minimum number of battlefield permanents required to ascend.
pub const ASCEND_PERMANENT_THRESHOLD: usize = 10;

const TOP_LEVEL_STATE_KEYS: &[&str] = &[
    "active_seat",
    "ascend",
    "current_turn",
    "dungeon_initiative",
    "live_seats",
    "schema_version",
    "speed",
];

const TOP_LEVEL_STATE_KEYS_WITH_JOURNAL: &[&str] = &[
    "active_seat",
    "ascend",
    "current_turn",
    "dungeon_initiative",
    "live_seats",
    "schema_version",
    "speed",
    "undo_journal",
];

// ---------------------------------------------------------------------------
// Error & Result Types
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum W8RtImpl01Error {
    SchemaVersionTooLow { found: u16, min: u16 },
    InvalidJsonShape(String),
    UnknownSeat(SeatId),
    EmptyLiveSeats,
    ActiveSeatNotLive(SeatId),
    TurnRegression { current: u32, attempted: u32 },
    SpeedOutOfRange { seat: SeatId, value: u8 },
    SpeedInvariantViolation { seat: SeatId, detail: String },
    AscendInvariantViolation { seat: SeatId, detail: String },
    DungeonGraphInvalid { dungeon: DungeonId, detail: String },
    DungeonNotAllowedForNormalVenture(DungeonId),
    InvalidRoomTransition {
        dungeon: DungeonId,
        from: RoomId,
        to: RoomId,
    },
    MissingRoomChoice {
        dungeon: DungeonId,
        from: RoomId,
    },
    UnexpectedRoomChoice {
        dungeon: DungeonId,
        room: RoomId,
    },
    NoActiveDungeon(SeatId),
    BottomRoomNotPending(SeatId),
    DungeonInvariantViolation { detail: String },
    RollbackCheckpointOutOfBounds { checkpoint: usize, len: usize },
    RollbackMismatch(String),
    SerdeRoundTrip(String),
}

impl fmt::Display for W8RtImpl01Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::SchemaVersionTooLow { found, min } => {
                write!(f, "schema_version {found} is below minimum {min}")
            }
            Self::InvalidJsonShape(msg) => write!(f, "invalid JSON envelope: {msg}"),
            Self::UnknownSeat(seat) => write!(f, "seat {} is not in live_seats", seat.0),
            Self::EmptyLiveSeats => write!(f, "live_seats must not be empty"),
            Self::ActiveSeatNotLive(seat) => {
                write!(f, "active_seat {} is not in live_seats", seat.0)
            }
            Self::TurnRegression { current, attempted } => {
                write!(f, "turn regression from {current} to {attempted}")
            }
            Self::SpeedOutOfRange { seat, value } => {
                write!(f, "seat {} has out-of-range speed {value} (max {MAX_SPEED})", seat.0)
            }
            Self::SpeedInvariantViolation { seat, detail } => {
                write!(f, "speed invariant violated for seat {}: {detail}", seat.0)
            }
            Self::AscendInvariantViolation { seat, detail } => {
                write!(f, "ascend invariant violated for seat {}: {detail}", seat.0)
            }
            Self::DungeonGraphInvalid { dungeon, detail } => {
                write!(f, "dungeon graph {dungeon:?} invalid: {detail}")
            }
            Self::DungeonNotAllowedForNormalVenture(dungeon) => write!(
                f,
                "dungeon {dungeon:?} cannot be entered by normal venture_into_the_dungeon"
            ),
            Self::InvalidRoomTransition { dungeon, from, to } => write!(
                f,
                "invalid transition in {dungeon:?}: {from:?} -> {to:?}"
            ),
            Self::MissingRoomChoice { dungeon, from } => {
                write!(f, "missing next-room choice in {dungeon:?} from {from:?}")
            }
            Self::UnexpectedRoomChoice { dungeon, room } => write!(
                f,
                "unexpected room choice {room:?} in {dungeon:?} (not needed here)"
            ),
            Self::NoActiveDungeon(seat) => {
                write!(f, "seat {} is not currently in a dungeon", seat.0)
            }
            Self::BottomRoomNotPending(seat) => {
                write!(f, "seat {} has no pending bottommost room to complete", seat.0)
            }
            Self::DungeonInvariantViolation { detail } => {
                write!(f, "dungeon/initiative invariant violated: {detail}")
            }
            Self::RollbackCheckpointOutOfBounds { checkpoint, len } => write!(
                f,
                "rollback checkpoint {checkpoint} exceeds journal length {len}"
            ),
            Self::RollbackMismatch(detail) => write!(f, "rollback mismatch: {detail}"),
            Self::SerdeRoundTrip(detail) => write!(f, "serde round-trip failure: {detail}"),
        }
    }
}

impl std::error::Error for W8RtImpl01Error {}

pub type W8RtImpl01Result<T> = Result<T, W8RtImpl01Error>;

/// Local 2-arg exact-key helper.
pub fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// 1. Start Your Engines! / Speed / Max Speed (CR 702.179)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeLossSource {
    CombatDamage,
    NonCombatDamage,
    DirectLifeLoss,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerSpeedRecord {
    /// Current speed in `0..=4` (`0` = no speed yet, `4` = max speed).
    pub value: u8,
    /// Turn number when the player last triggered their once-per-turn
    /// opponent-loss-of-life speed increase (CR 702.179d).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_trigger_turn: Option<u32>,
    /// Turn number when the player first started their engines (`0 -> 1`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub started_turn: Option<u32>,
}

impl Default for PlayerSpeedRecord {
    fn default() -> Self {
        Self {
            value: 0,
            last_trigger_turn: None,
            started_turn: None,
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpeedState {
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub players: BTreeMap<SeatId, PlayerSpeedRecord>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpeedTransitionReason {
    StartYourEngines,
    OpponentLifeLossTrigger,
    AlreadyStarted,
    NotActiveTurn,
    NoSpeedYet,
    AlreadyMaxSpeed,
    AlreadyTriggeredThisTurn,
    SelfLifeLossIgnored,
    ZeroAmountIgnored,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpeedTransitionReceipt {
    pub seat: SeatId,
    pub previous: u8,
    pub current: u8,
    pub reason: SpeedTransitionReason,
    pub max_speed_reached: bool,
}

impl SpeedState {
    pub fn speed_of(&self, seat: SeatId) -> u8 {
        self.players.get(&seat).map_or(0, |r| r.value)
    }

    pub fn has_max_speed(&self, seat: SeatId) -> bool {
        self.speed_of(seat) == MAX_SPEED
    }

    pub fn has_started(&self, seat: SeatId) -> bool {
        self.speed_of(seat) >= INITIAL_ACTIVE_SPEED
    }

    pub fn record_of(&self, seat: SeatId) -> PlayerSpeedRecord {
        self.players.get(&seat).copied().unwrap_or_default()
    }
}

pub fn validate_speed_state(
    state: &SpeedState,
    live_seats: &BTreeSet<SeatId>,
    current_turn: u32,
) -> W8RtImpl01Result<()> {
    for (&seat, record) in &state.players {
        if !live_seats.contains(&seat) {
            return Err(W8RtImpl01Error::UnknownSeat(seat));
        }
        if record.value > MAX_SPEED {
            return Err(W8RtImpl01Error::SpeedOutOfRange {
                seat,
                value: record.value,
            });
        }
        if record.value == 0 {
            if record.started_turn.is_some() {
                return Err(W8RtImpl01Error::SpeedInvariantViolation {
                    seat,
                    detail: "speed is 0 but started_turn is set".to_string(),
                });
            }
            if record.last_trigger_turn.is_some() {
                return Err(W8RtImpl01Error::SpeedInvariantViolation {
                    seat,
                    detail: "speed is 0 but last_trigger_turn is set".to_string(),
                });
            }
        } else if let Some(started) = record.started_turn {
            if started > current_turn {
                return Err(W8RtImpl01Error::SpeedInvariantViolation {
                    seat,
                    detail: format!(
                        "started_turn {started} exceeds current_turn {current_turn}"
                    ),
                });
            }
            if let Some(triggered) = record.last_trigger_turn {
                if triggered < started {
                    return Err(W8RtImpl01Error::SpeedInvariantViolation {
                        seat,
                        detail: format!(
                            "last_trigger_turn {triggered} precedes started_turn {started}"
                        ),
                    });
                }
                if triggered > current_turn {
                    return Err(W8RtImpl01Error::SpeedInvariantViolation {
                        seat,
                        detail: format!(
                            "last_trigger_turn {triggered} exceeds current_turn {current_turn}"
                        ),
                    });
                }
            }
        } else {
            return Err(W8RtImpl01Error::SpeedInvariantViolation {
                seat,
                detail: format!("speed is {} but started_turn is missing", record.value),
            });
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 2. City's Blessing / Ascend (CR 702.131)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AscendCheckSource {
    StaticAbility,
    SpellOrAbilityResolution,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentAuditEntry {
    pub object: ObjectRef,
    pub controller: SeatId,
    pub zone: Zone,
    pub phased_out: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerAscendRecord {
    pub citys_blessing: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub granted_turn: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub granted_by: Option<AscendCheckSource>,
}

impl Default for PlayerAscendRecord {
    fn default() -> Self {
        Self {
            citys_blessing: false,
            granted_turn: None,
            granted_by: None,
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AscendState {
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub players: BTreeMap<SeatId, PlayerAscendRecord>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AscendEvaluationReceipt {
    pub seat: SeatId,
    pub qualifying_permanents: usize,
    pub gained_blessing: bool,
    pub has_blessing_after: bool,
}

impl AscendState {
    pub fn has_citys_blessing(&self, seat: SeatId) -> bool {
        self.players.get(&seat).is_some_and(|r| r.citys_blessing)
    }

    pub fn record_of(&self, seat: SeatId) -> PlayerAscendRecord {
        self.players.get(&seat).copied().unwrap_or_default()
    }
}

/// Counts battlefield permanents controlled by `seat` that are not phased out.
pub fn count_qualifying_permanents(seat: SeatId, board: &[PermanentAuditEntry]) -> usize {
    board
        .iter()
        .filter(|item| item.zone == Zone::Battlefield && !item.phased_out && item.controller == seat)
        .count()
}

pub fn validate_ascend_state(
    state: &AscendState,
    live_seats: &BTreeSet<SeatId>,
    current_turn: u32,
) -> W8RtImpl01Result<()> {
    for (&seat, record) in &state.players {
        if !live_seats.contains(&seat) {
            return Err(W8RtImpl01Error::UnknownSeat(seat));
        }
        if record.citys_blessing {
            let Some(turn) = record.granted_turn else {
                return Err(W8RtImpl01Error::AscendInvariantViolation {
                    seat,
                    detail: "citys_blessing is true but granted_turn is missing".to_string(),
                });
            };
            if turn > current_turn {
                return Err(W8RtImpl01Error::AscendInvariantViolation {
                    seat,
                    detail: format!(
                        "granted_turn {turn} exceeds current_turn {current_turn}"
                    ),
                });
            }
            if record.granted_by.is_none() {
                return Err(W8RtImpl01Error::AscendInvariantViolation {
                    seat,
                    detail: "citys_blessing is true but granted_by is missing".to_string(),
                });
            }
        } else if record.granted_turn.is_some() || record.granted_by.is_some() {
            return Err(W8RtImpl01Error::AscendInvariantViolation {
                seat,
                detail: "citys_blessing is false but grant metadata is populated".to_string(),
            });
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 3. The Initiative & Venture into the Dungeon (CR 309 / CR 725)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DungeonId {
    Undercity,
    LostMineOfPhandelver,
    DungeonOfTheMadMage,
    TombOfAnnihilation,
}

impl DungeonId {
    pub const ALL: &'static [DungeonId] = &[
        Self::Undercity,
        Self::LostMineOfPhandelver,
        Self::DungeonOfTheMadMage,
        Self::TombOfAnnihilation,
    ];

    /// CR 725.4 / CR 309.4a: Undercity may only be entered by taking the
    /// initiative or venturing into Undercity, never via normal venture.
    pub const fn allowed_for_normal_venture(self) -> bool {
        !matches!(self, Self::Undercity)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RoomId {
    // Undercity (9 rooms)
    SecretEntrance,
    Forge,
    LostWell,
    Trap,
    Arena,
    Stash,
    Archives,
    Catacombs,
    ThroneOfTheDeadThree,
    // Lost Mine of Phandelver (7 rooms)
    CaveEntrance,
    GoblinLair,
    MineTunnels,
    Storeroom,
    DarkPool,
    FungiCavern,
    TempleOfDumathoin,
    // Dungeon of the Mad Mage (9 rooms)
    YawningPortal,
    DungeonLevel,
    GoblinBazaar,
    TwistedCaverns,
    LostLevel,
    RunestoneCaverns,
    MuiralsGraveyard,
    DeepMines,
    MadWizardLair,
    // Tomb of Annihilation (5 rooms)
    TrappedEntry,
    VeilsOfFear,
    Oubliette,
    SandfallCell,
    CradleOfTheDeathGod,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RoomNode {
    pub id: RoomId,
    pub label: &'static str,
    pub effect_key: &'static str,
    pub exits: &'static [RoomId],
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DungeonGraph {
    pub id: DungeonId,
    pub entry_room: RoomId,
    pub rooms: &'static [RoomNode],
}

impl DungeonGraph {
    pub fn find_room(&self, room: RoomId) -> Option<&'static RoomNode> {
        self.rooms.iter().find(|node| node.id == room)
    }

    pub fn is_terminal(&self, room: RoomId) -> bool {
        self.find_room(room).is_some_and(|node| node.exits.is_empty())
    }
}

const UNDERCITY_ROOMS: &[RoomNode] = &[
    RoomNode {
        id: RoomId::SecretEntrance,
        label: "Secret Entrance",
        effect_key: "undercity.secret_entrance.search_basic_land",
        exits: &[RoomId::Forge, RoomId::LostWell],
    },
    RoomNode {
        id: RoomId::Forge,
        label: "Forge",
        effect_key: "undercity.forge.two_plus_one_counters",
        exits: &[RoomId::Trap, RoomId::Arena],
    },
    RoomNode {
        id: RoomId::LostWell,
        label: "Lost Well",
        effect_key: "undercity.lost_well.scry_2",
        exits: &[RoomId::Arena, RoomId::Stash],
    },
    RoomNode {
        id: RoomId::Trap,
        label: "Trap!",
        effect_key: "undercity.trap.target_player_loses_5_life",
        exits: &[RoomId::Archives],
    },
    RoomNode {
        id: RoomId::Arena,
        label: "Arena",
        effect_key: "undercity.arena.goad_target_creature",
        exits: &[RoomId::Archives, RoomId::Catacombs],
    },
    RoomNode {
        id: RoomId::Stash,
        label: "Stash",
        effect_key: "undercity.stash.create_treasure_token",
        exits: &[RoomId::Catacombs],
    },
    RoomNode {
        id: RoomId::Archives,
        label: "Archives",
        effect_key: "undercity.archives.draw_a_card",
        exits: &[RoomId::ThroneOfTheDeadThree],
    },
    RoomNode {
        id: RoomId::Catacombs,
        label: "Catacombs",
        effect_key: "undercity.catacombs.create_4_1_skeleton_menace",
        exits: &[RoomId::ThroneOfTheDeadThree],
    },
    RoomNode {
        id: RoomId::ThroneOfTheDeadThree,
        label: "Throne of the Dead Three",
        effect_key: "undercity.throne.reveal_10_put_creature_3_counters_hexproof",
        exits: &[],
    },
];

const LOST_MINE_ROOMS: &[RoomNode] = &[
    RoomNode {
        id: RoomId::CaveEntrance,
        label: "Cave Entrance",
        effect_key: "lmop.cave_entrance.scry_1",
        exits: &[RoomId::GoblinLair, RoomId::MineTunnels],
    },
    RoomNode {
        id: RoomId::GoblinLair,
        label: "Goblin Lair",
        effect_key: "lmop.goblin_lair.create_1_1_goblin",
        exits: &[RoomId::Storeroom, RoomId::DarkPool],
    },
    RoomNode {
        id: RoomId::MineTunnels,
        label: "Mine Tunnels",
        effect_key: "lmop.mine_tunnels.create_treasure",
        exits: &[RoomId::DarkPool, RoomId::FungiCavern],
    },
    RoomNode {
        id: RoomId::Storeroom,
        label: "Storeroom",
        effect_key: "lmop.storeroom.one_plus_one_counter",
        exits: &[RoomId::TempleOfDumathoin],
    },
    RoomNode {
        id: RoomId::DarkPool,
        label: "Dark Pool",
        effect_key: "lmop.dark_pool.opponents_lose_1_you_gain_1",
        exits: &[RoomId::TempleOfDumathoin],
    },
    RoomNode {
        id: RoomId::FungiCavern,
        label: "Fungi Cavern",
        effect_key: "lmop.fungi_cavern.target_creature_minus_4_0",
        exits: &[RoomId::TempleOfDumathoin],
    },
    RoomNode {
        id: RoomId::TempleOfDumathoin,
        label: "Temple of Dumathoin",
        effect_key: "lmop.temple.draw_a_card",
        exits: &[],
    },
];

const MAD_MAGE_ROOMS: &[RoomNode] = &[
    RoomNode {
        id: RoomId::YawningPortal,
        label: "Yawning Portal",
        effect_key: "mad_mage.yawning_portal.gain_1_life",
        exits: &[RoomId::DungeonLevel],
    },
    RoomNode {
        id: RoomId::DungeonLevel,
        label: "Dungeon Level",
        effect_key: "mad_mage.dungeon_level.scry_1",
        exits: &[RoomId::GoblinBazaar, RoomId::TwistedCaverns],
    },
    RoomNode {
        id: RoomId::GoblinBazaar,
        label: "Goblin Bazaar",
        effect_key: "mad_mage.goblin_bazaar.create_treasure",
        exits: &[RoomId::LostLevel],
    },
    RoomNode {
        id: RoomId::TwistedCaverns,
        label: "Twisted Caverns",
        effect_key: "mad_mage.twisted_caverns.target_cannot_attack",
        exits: &[RoomId::LostLevel],
    },
    RoomNode {
        id: RoomId::LostLevel,
        label: "Lost Level",
        effect_key: "mad_mage.lost_level.scry_2",
        exits: &[RoomId::RunestoneCaverns, RoomId::MuiralsGraveyard],
    },
    RoomNode {
        id: RoomId::RunestoneCaverns,
        label: "Runestone Caverns",
        effect_key: "mad_mage.runestone_caverns.exile_top_2_play",
        exits: &[RoomId::DeepMines],
    },
    RoomNode {
        id: RoomId::MuiralsGraveyard,
        label: "Muiral's Graveyard",
        effect_key: "mad_mage.muirals_graveyard.create_two_1_1_skeletons",
        exits: &[RoomId::DeepMines],
    },
    RoomNode {
        id: RoomId::DeepMines,
        label: "Deep Mines",
        effect_key: "mad_mage.deep_mines.scry_3",
        exits: &[RoomId::MadWizardLair],
    },
    RoomNode {
        id: RoomId::MadWizardLair,
        label: "Mad Wizard's Lair",
        effect_key: "mad_mage.lair.draw_3_cast_one_free",
        exits: &[],
    },
];

const TOMB_OF_ANNIHILATION_ROOMS: &[RoomNode] = &[
    RoomNode {
        id: RoomId::TrappedEntry,
        label: "Trapped Entry",
        effect_key: "toa.trapped_entry.each_player_loses_1_life",
        exits: &[RoomId::VeilsOfFear, RoomId::Oubliette],
    },
    RoomNode {
        id: RoomId::VeilsOfFear,
        label: "Veils of Fear",
        effect_key: "toa.veils_of_fear.lose_2_or_discard",
        exits: &[RoomId::SandfallCell],
    },
    RoomNode {
        id: RoomId::Oubliette,
        label: "Oubliette",
        effect_key: "toa.oubliette.discard_sac_creature_artifact_land",
        exits: &[RoomId::CradleOfTheDeathGod],
    },
    RoomNode {
        id: RoomId::SandfallCell,
        label: "Sandfall Cell",
        effect_key: "toa.sandfall_cell.lose_2_or_sac_creature_artifact_land",
        exits: &[RoomId::CradleOfTheDeathGod],
    },
    RoomNode {
        id: RoomId::CradleOfTheDeathGod,
        label: "Cradle of the Death God",
        effect_key: "toa.cradle.create_4_4_atropal_deathtouch",
        exits: &[],
    },
];

pub fn dungeon_graph(id: DungeonId) -> DungeonGraph {
    match id {
        DungeonId::Undercity => DungeonGraph {
            id,
            entry_room: RoomId::SecretEntrance,
            rooms: UNDERCITY_ROOMS,
        },
        DungeonId::LostMineOfPhandelver => DungeonGraph {
            id,
            entry_room: RoomId::CaveEntrance,
            rooms: LOST_MINE_ROOMS,
        },
        DungeonId::DungeonOfTheMadMage => DungeonGraph {
            id,
            entry_room: RoomId::YawningPortal,
            rooms: MAD_MAGE_ROOMS,
        },
        DungeonId::TombOfAnnihilation => DungeonGraph {
            id,
            entry_room: RoomId::TrappedEntry,
            rooms: TOMB_OF_ANNIHILATION_ROOMS,
        },
    }
}

/// Validates uniqueness, entry membership, valid exits, acyclicity (DAG),
/// and reachability to a terminal room for every node.
pub fn validate_dungeon_graph(graph: &DungeonGraph) -> W8RtImpl01Result<()> {
    if graph.rooms.is_empty() {
        return Err(W8RtImpl01Error::DungeonGraphInvalid {
            dungeon: graph.id,
            detail: "dungeon has no rooms".to_string(),
        });
    }
    let mut by_id: BTreeMap<RoomId, &'static RoomNode> = BTreeMap::new();
    for node in graph.rooms {
        if by_id.insert(node.id, node).is_some() {
            return Err(W8RtImpl01Error::DungeonGraphInvalid {
                dungeon: graph.id,
                detail: format!("duplicate room id {:?}", node.id),
            });
        }
        if node.label.is_empty() || node.effect_key.is_empty() {
            return Err(W8RtImpl01Error::DungeonGraphInvalid {
                dungeon: graph.id,
                detail: format!("empty label or effect_key on {:?}", node.id),
            });
        }
    }
    if !by_id.contains_key(&graph.entry_room) {
        return Err(W8RtImpl01Error::DungeonGraphInvalid {
            dungeon: graph.id,
            detail: format!("entry_room {:?} missing from rooms", graph.entry_room),
        });
    }
    for (&room_id, node) in &by_id {
        let mut seen_exits = BTreeSet::new();
        for &exit in node.exits {
            if !by_id.contains_key(&exit) {
                return Err(W8RtImpl01Error::DungeonGraphInvalid {
                    dungeon: graph.id,
                    detail: format!("room {:?} exits to unknown room {:?}", room_id, exit),
                });
            }
            if !seen_exits.insert(exit) {
                return Err(W8RtImpl01Error::DungeonGraphInvalid {
                    dungeon: graph.id,
                    detail: format!("room {:?} has duplicate exit {:?}", room_id, exit),
                });
            }
        }
    }

    // 3-color DFS cycle check (0 = unvisited, 1 = visiting, 2 = done) + terminal reachability
    fn dfs(
        dungeon: DungeonId,
        room: RoomId,
        by_id: &BTreeMap<RoomId, &'static RoomNode>,
        color: &mut BTreeMap<RoomId, u8>,
        reaches_terminal: &mut BTreeMap<RoomId, bool>,
    ) -> W8RtImpl01Result<bool> {
        match color.get(&room).copied().unwrap_or(0) {
            1 => {
                return Err(W8RtImpl01Error::DungeonGraphInvalid {
                    dungeon,
                    detail: format!("cycle detected involving room {:?}", room),
                });
            }
            2 => return Ok(reaches_terminal.get(&room).copied().unwrap_or(false)),
            _ => {}
        }
        color.insert(room, 1);
        let node = by_id[&room];
        let can_finish = if node.exits.is_empty() {
            true
        } else {
            let mut any = false;
            for &exit in node.exits {
                if dfs(dungeon, exit, by_id, color, reaches_terminal)? {
                    any = true;
                }
            }
            any
        };
        color.insert(room, 2);
        reaches_terminal.insert(room, can_finish);
        Ok(can_finish)
    }

    let mut color = BTreeMap::new();
    let mut reaches_terminal = BTreeMap::new();
    for &room_id in by_id.keys() {
        let ok = dfs(graph.id, room_id, &by_id, &mut color, &mut reaches_terminal)?;
        if !ok {
            return Err(W8RtImpl01Error::DungeonGraphInvalid {
                dungeon: graph.id,
                detail: format!("room {:?} cannot reach a terminal room", room_id),
            });
        }
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActiveDungeonProgress {
    pub dungeon: DungeonId,
    pub current_room: RoomId,
    /// True once the player has entered the bottommost room and its room
    /// ability is still pending resolution (CR 309.6).
    #[serde(default)]
    pub pending_bottom_room: bool,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerDungeonRecord {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active: Option<ActiveDungeonProgress>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub completed: Vec<DungeonId>,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonInitiativeState {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initiative_holder: Option<SeatId>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub players: BTreeMap<SeatId, PlayerDungeonRecord>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DungeonEvent {
    InitiativeChanged {
        previous: Option<SeatId>,
        current: SeatId,
        stolen: bool,
    },
    RoomEntered {
        seat: SeatId,
        dungeon: DungeonId,
        room: RoomId,
        effect_key: String,
        is_bottom_room: bool,
    },
    DungeonCompleted {
        seat: SeatId,
        dungeon: DungeonId,
        total_completed: usize,
    },
    UpkeepInitiativeTriggered {
        seat: SeatId,
    },
    CombatDamageIgnoredNotInitiativeHolder {
        damaged_seat: SeatId,
    },
    NonCombatDamageDidNotStealInitiative {
        damaged_seat: SeatId,
    },
}

impl DungeonInitiativeState {
    pub fn initiative_holder(&self) -> Option<SeatId> {
        self.initiative_holder
    }

    pub fn active_dungeon(&self, seat: SeatId) -> Option<ActiveDungeonProgress> {
        self.players.get(&seat).and_then(|r| r.active)
    }

    pub fn completed_count(&self, seat: SeatId) -> usize {
        self.players.get(&seat).map_or(0, |r| r.completed.len())
    }
}

pub fn validate_dungeon_initiative_state(
    state: &DungeonInitiativeState,
    live_seats: &BTreeSet<SeatId>,
) -> W8RtImpl01Result<()> {
    if let Some(holder) = state.initiative_holder {
        if !live_seats.contains(&holder) {
            return Err(W8RtImpl01Error::UnknownSeat(holder));
        }
    }
    for (&seat, record) in &state.players {
        if !live_seats.contains(&seat) {
            return Err(W8RtImpl01Error::UnknownSeat(seat));
        }
        if let Some(active) = record.active {
            let graph = dungeon_graph(active.dungeon);
            let Some(node) = graph.find_room(active.current_room) else {
                return Err(W8RtImpl01Error::DungeonInvariantViolation {
                    detail: format!(
                        "seat {} active room {:?} does not belong to {:?}",
                        seat.0, active.current_room, active.dungeon
                    ),
                });
            };
            if active.pending_bottom_room && !node.exits.is_empty() {
                return Err(W8RtImpl01Error::DungeonInvariantViolation {
                    detail: format!(
                        "seat {} has pending_bottom_room on non-terminal room {:?}",
                        seat.0, active.current_room
                    ),
                });
            }
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 4. Unified State, Reversible Undo Journal, Rollback & Serde Round-Trip
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum W8RtImpl01UndoEntry {
    TurnChanged {
        previous_turn: u32,
        previous_active_seat: SeatId,
    },
    SpeedUpdated {
        seat: SeatId,
        previous: Option<PlayerSpeedRecord>,
    },
    AscendUpdated {
        seat: SeatId,
        previous: Option<PlayerAscendRecord>,
    },
    InitiativeUpdated {
        previous: Option<SeatId>,
    },
    DungeonPlayerUpdated {
        seat: SeatId,
        previous: Option<PlayerDungeonRecord>,
    },
    /// Groups multiple primitive undo records into one atomic step so a single
    /// `rollback_last()` reverts e.g. `take_initiative` + `venture_into_undercity`.
    Batch {
        entries: Vec<W8RtImpl01UndoEntry>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct W8RtImpl01State {
    pub schema_version: u16,
    pub live_seats: BTreeSet<SeatId>,
    pub current_turn: u32,
    pub active_seat: SeatId,
    pub speed: SpeedState,
    pub ascend: AscendState,
    pub dungeon_initiative: DungeonInitiativeState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub undo_journal: Vec<W8RtImpl01UndoEntry>,
}

impl W8RtImpl01State {
    pub fn new(seats: impl IntoIterator<Item = SeatId>, starting_seat: SeatId) -> W8RtImpl01Result<Self> {
        let live_seats: BTreeSet<SeatId> = seats.into_iter().collect();
        let state = Self {
            schema_version: MIN_W8_RT_IMPL_SCHEMA_VERSION,
            live_seats,
            current_turn: 1,
            active_seat: starting_seat,
            speed: SpeedState::default(),
            ascend: AscendState::default(),
            dungeon_initiative: DungeonInitiativeState::default(),
            undo_journal: Vec::new(),
        };
        validate_state(&state)?;
        Ok(state)
    }

    pub fn checkpoint(&self) -> usize {
        self.undo_journal.len()
    }

    fn require_live(&self, seat: SeatId) -> W8RtImpl01Result<()> {
        if self.live_seats.contains(&seat) {
            Ok(())
        } else {
            Err(W8RtImpl01Error::UnknownSeat(seat))
        }
    }

    pub fn begin_turn(&mut self, turn_number: u32, active_seat: SeatId) -> W8RtImpl01Result<()> {
        self.require_live(active_seat)?;
        if turn_number < self.current_turn {
            return Err(W8RtImpl01Error::TurnRegression {
                current: self.current_turn,
                attempted: turn_number,
            });
        }
        self.undo_journal.push(W8RtImpl01UndoEntry::TurnChanged {
            previous_turn: self.current_turn,
            previous_active_seat: self.active_seat,
        });
        self.current_turn = turn_number;
        self.active_seat = active_seat;
        Ok(())
    }

    // --- Speed (CR 702.179) ---

    pub fn start_your_engines(&mut self, seat: SeatId) -> W8RtImpl01Result<SpeedTransitionReceipt> {
        self.require_live(seat)?;
        let prev_opt = self.speed.players.get(&seat).copied();
        let prev = prev_opt.unwrap_or_default();
        if prev.value >= INITIAL_ACTIVE_SPEED {
            return Ok(SpeedTransitionReceipt {
                seat,
                previous: prev.value,
                current: prev.value,
                reason: SpeedTransitionReason::AlreadyStarted,
                max_speed_reached: prev.value == MAX_SPEED,
            });
        }
        let next = PlayerSpeedRecord {
            value: INITIAL_ACTIVE_SPEED,
            last_trigger_turn: None,
            started_turn: Some(self.current_turn),
        };
        self.undo_journal.push(W8RtImpl01UndoEntry::SpeedUpdated {
            seat,
            previous: prev_opt,
        });
        self.speed.players.insert(seat, next);
        Ok(SpeedTransitionReceipt {
            seat,
            previous: 0,
            current: INITIAL_ACTIVE_SPEED,
            reason: SpeedTransitionReason::StartYourEngines,
            max_speed_reached: false,
        })
    }

    /// Processes a life-loss event for `loser` and evaluates the active
    /// player's once-per-turn speed trigger (CR 702.179d).
    pub fn record_life_loss_for_speed(
        &mut self,
        controller_seat: SeatId,
        loser: SeatId,
        amount: u32,
        _source: LifeLossSource,
    ) -> W8RtImpl01Result<SpeedTransitionReceipt> {
        self.require_live(controller_seat)?;
        self.require_live(loser)?;
        let prev_opt = self.speed.players.get(&controller_seat).copied();
        let prev = prev_opt.unwrap_or_default();
        let reject = |reason: SpeedTransitionReason| SpeedTransitionReceipt {
            seat: controller_seat,
            previous: prev.value,
            current: prev.value,
            reason,
            max_speed_reached: prev.value == MAX_SPEED,
        };
        if amount == 0 {
            return Ok(reject(SpeedTransitionReason::ZeroAmountIgnored));
        }
        if loser == controller_seat {
            return Ok(reject(SpeedTransitionReason::SelfLifeLossIgnored));
        }
        if self.active_seat != controller_seat {
            return Ok(reject(SpeedTransitionReason::NotActiveTurn));
        }
        if prev.value == 0 {
            return Ok(reject(SpeedTransitionReason::NoSpeedYet));
        }
        if prev.value >= MAX_SPEED {
            return Ok(reject(SpeedTransitionReason::AlreadyMaxSpeed));
        }
        if prev.last_trigger_turn == Some(self.current_turn) {
            return Ok(reject(SpeedTransitionReason::AlreadyTriggeredThisTurn));
        }

        let new_value = prev.value.saturating_add(1).min(MAX_SPEED);
        let next = PlayerSpeedRecord {
            value: new_value,
            last_trigger_turn: Some(self.current_turn),
            started_turn: prev.started_turn,
        };
        self.undo_journal.push(W8RtImpl01UndoEntry::SpeedUpdated {
            seat: controller_seat,
            previous: prev_opt,
        });
        self.speed.players.insert(controller_seat, next);
        Ok(SpeedTransitionReceipt {
            seat: controller_seat,
            previous: prev.value,
            current: new_value,
            reason: SpeedTransitionReason::OpponentLifeLossTrigger,
            max_speed_reached: new_value == MAX_SPEED,
        })
    }

    // --- Ascend / City's Blessing (CR 702.131) ---

    pub fn evaluate_ascend(
        &mut self,
        seat: SeatId,
        source: AscendCheckSource,
        board: &[PermanentAuditEntry],
    ) -> W8RtImpl01Result<AscendEvaluationReceipt> {
        self.require_live(seat)?;
        let count = count_qualifying_permanents(seat, board);
        let prev_opt = self.ascend.players.get(&seat).copied();
        let already = prev_opt.is_some_and(|r| r.citys_blessing);
        if already || count < ASCEND_PERMANENT_THRESHOLD {
            return Ok(AscendEvaluationReceipt {
                seat,
                qualifying_permanents: count,
                gained_blessing: false,
                has_blessing_after: already,
            });
        }
        self.undo_journal.push(W8RtImpl01UndoEntry::AscendUpdated {
            seat,
            previous: prev_opt,
        });
        self.ascend.players.insert(
            seat,
            PlayerAscendRecord {
                citys_blessing: true,
                granted_turn: Some(self.current_turn),
                granted_by: Some(source),
            },
        );
        Ok(AscendEvaluationReceipt {
            seat,
            qualifying_permanents: count,
            gained_blessing: true,
            has_blessing_after: true,
        })
    }

    // --- Venture into the Dungeon & The Initiative (CR 309 / CR 725) ---

    fn apply_venture_inner(
        &mut self,
        seat: SeatId,
        entry_dungeon_if_none: DungeonId,
        chosen_next_room: Option<RoomId>,
        batch: &mut Vec<W8RtImpl01UndoEntry>,
        events: &mut Vec<DungeonEvent>,
    ) -> W8RtImpl01Result<()> {
        let prev_opt = self.dungeon_initiative.players.get(&seat).cloned();
        let mut record = prev_opt.clone().unwrap_or_default();

        match record.active {
            None => {
                if chosen_next_room.is_some() {
                    return Err(W8RtImpl01Error::UnexpectedRoomChoice {
                        dungeon: entry_dungeon_if_none,
                        room: chosen_next_room.unwrap_or(dungeon_graph(entry_dungeon_if_none).entry_room),
                    });
                }
                let graph = dungeon_graph(entry_dungeon_if_none);
                let node = graph.find_room(graph.entry_room).ok_or_else(|| {
                    W8RtImpl01Error::DungeonGraphInvalid {
                        dungeon: entry_dungeon_if_none,
                        detail: "entry room missing".to_string(),
                    }
                })?;
                let is_bottom = node.exits.is_empty();
                record.active = Some(ActiveDungeonProgress {
                    dungeon: entry_dungeon_if_none,
                    current_room: node.id,
                    pending_bottom_room: is_bottom,
                });
                events.push(DungeonEvent::RoomEntered {
                    seat,
                    dungeon: entry_dungeon_if_none,
                    room: node.id,
                    effect_key: node.effect_key.to_string(),
                    is_bottom_room: is_bottom,
                });
            }
            Some(active) => {
                let graph = dungeon_graph(active.dungeon);
                let current_node = graph.find_room(active.current_room).ok_or_else(|| {
                    W8RtImpl01Error::DungeonInvariantViolation {
                        detail: format!(
                            "seat {} active room {:?} missing in {:?}",
                            seat.0, active.current_room, active.dungeon
                        ),
                    }
                })?;
                if current_node.exits.is_empty() {
                    // CR 309.6 / 309.7: venturing again while on the bottommost room
                    // completes and removes the current dungeon, then enters the new one.
                    if chosen_next_room.is_some() {
                        return Err(W8RtImpl01Error::UnexpectedRoomChoice {
                            dungeon: entry_dungeon_if_none,
                            room: chosen_next_room.unwrap_or(dungeon_graph(entry_dungeon_if_none).entry_room),
                        });
                    }
                    record.completed.push(active.dungeon);
                    let total_completed = record.completed.len();
                    events.push(DungeonEvent::DungeonCompleted {
                        seat,
                        dungeon: active.dungeon,
                        total_completed,
                    });
                    let next_graph = dungeon_graph(entry_dungeon_if_none);
                    let next_node = next_graph.find_room(next_graph.entry_room).ok_or_else(|| {
                        W8RtImpl01Error::DungeonGraphInvalid {
                            dungeon: entry_dungeon_if_none,
                            detail: "entry room missing".to_string(),
                        }
                    })?;
                    let is_bottom = next_node.exits.is_empty();
                    record.active = Some(ActiveDungeonProgress {
                        dungeon: entry_dungeon_if_none,
                        current_room: next_node.id,
                        pending_bottom_room: is_bottom,
                    });
                    events.push(DungeonEvent::RoomEntered {
                        seat,
                        dungeon: entry_dungeon_if_none,
                        room: next_node.id,
                        effect_key: next_node.effect_key.to_string(),
                        is_bottom_room: is_bottom,
                    });
                } else {
                    let target_room = if current_node.exits.len() == 1 {
                        let only = current_node.exits[0];
                        match chosen_next_room {
                            None => only,
                            Some(choice) if choice == only => only,
                            Some(choice) => {
                                return Err(W8RtImpl01Error::InvalidRoomTransition {
                                    dungeon: active.dungeon,
                                    from: active.current_room,
                                    to: choice,
                                });
                            }
                        }
                    } else {
                        let Some(choice) = chosen_next_room else {
                            return Err(W8RtImpl01Error::MissingRoomChoice {
                                dungeon: active.dungeon,
                                from: active.current_room,
                            });
                        };
                        if !current_node.exits.contains(&choice) {
                            return Err(W8RtImpl01Error::InvalidRoomTransition {
                                dungeon: active.dungeon,
                                from: active.current_room,
                                to: choice,
                            });
                        }
                        choice
                    };
                    let next_node = graph.find_room(target_room).ok_or_else(|| {
                        W8RtImpl01Error::DungeonGraphInvalid {
                            dungeon: active.dungeon,
                            detail: format!("target room {:?} missing", target_room),
                        }
                    })?;
                    let is_bottom = next_node.exits.is_empty();
                    record.active = Some(ActiveDungeonProgress {
                        dungeon: active.dungeon,
                        current_room: next_node.id,
                        pending_bottom_room: is_bottom,
                    });
                    events.push(DungeonEvent::RoomEntered {
                        seat,
                        dungeon: active.dungeon,
                        room: next_node.id,
                        effect_key: next_node.effect_key.to_string(),
                        is_bottom_room: is_bottom,
                    });
                }
            }
        }

        batch.push(W8RtImpl01UndoEntry::DungeonPlayerUpdated {
            seat,
            previous: prev_opt,
        });
        self.dungeon_initiative.players.insert(seat, record);
        Ok(())
    }

    /// Normal "venture into the dungeon" (CR 701.46). Cannot start `Undercity`.
    pub fn venture_into_the_dungeon(
        &mut self,
        seat: SeatId,
        dungeon_choice_if_none: DungeonId,
        chosen_next_room: Option<RoomId>,
    ) -> W8RtImpl01Result<Vec<DungeonEvent>> {
        self.require_live(seat)?;
        let needs_new = self
            .dungeon_initiative
            .players
            .get(&seat)
            .and_then(|r| r.active)
            .is_none_or(|a| dungeon_graph(a.dungeon).is_terminal(a.current_room));
        if needs_new && !dungeon_choice_if_none.allowed_for_normal_venture() {
            return Err(W8RtImpl01Error::DungeonNotAllowedForNormalVenture(
                dungeon_choice_if_none,
            ));
        }
        let mut batch = Vec::new();
        let mut events = Vec::new();
        self.apply_venture_inner(
            seat,
            dungeon_choice_if_none,
            chosen_next_room,
            &mut batch,
            &mut events,
        )?;
        self.undo_journal.push(W8RtImpl01UndoEntry::Batch { entries: batch });
        Ok(events)
    }

    /// CR 309.6: removes the current dungeon from the game after its bottommost
    /// room ability resolves, firing `DungeonCompleted`.
    pub fn resolve_bottom_room_completion(
        &mut self,
        seat: SeatId,
    ) -> W8RtImpl01Result<DungeonEvent> {
        self.require_live(seat)?;
        let prev_opt = self.dungeon_initiative.players.get(&seat).cloned();
        let Some(mut record) = prev_opt.clone() else {
            return Err(W8RtImpl01Error::NoActiveDungeon(seat));
        };
        let Some(active) = record.active else {
            return Err(W8RtImpl01Error::NoActiveDungeon(seat));
        };
        if !active.pending_bottom_room || !dungeon_graph(active.dungeon).is_terminal(active.current_room) {
            return Err(W8RtImpl01Error::BottomRoomNotPending(seat));
        }
        record.active = None;
        record.completed.push(active.dungeon);
        let total_completed = record.completed.len();
        self.undo_journal.push(W8RtImpl01UndoEntry::DungeonPlayerUpdated {
            seat,
            previous: prev_opt,
        });
        self.dungeon_initiative.players.insert(seat, record);
        Ok(DungeonEvent::DungeonCompleted {
            seat,
            dungeon: active.dungeon,
            total_completed,
        })
    }

    /// CR 725.2 / CR 725.4: assigns the initiative to `seat` and ventures into
    /// `Undercity` (or advances the seat's current dungeon if already in one).
    pub fn take_initiative(
        &mut self,
        seat: SeatId,
        chosen_next_room: Option<RoomId>,
    ) -> W8RtImpl01Result<Vec<DungeonEvent>> {
        self.require_live(seat)?;
        let mut batch = Vec::new();
        let mut events = Vec::new();
        let previous = self.dungeon_initiative.initiative_holder;
        let stolen = previous.is_some_and(|p| p != seat);
        batch.push(W8RtImpl01UndoEntry::InitiativeUpdated { previous });
        self.dungeon_initiative.initiative_holder = Some(seat);
        events.push(DungeonEvent::InitiativeChanged {
            previous,
            current: seat,
            stolen,
        });
        self.apply_venture_inner(seat, DungeonId::Undercity, chosen_next_room, &mut batch, &mut events)?;
        self.undo_journal.push(W8RtImpl01UndoEntry::Batch { entries: batch });
        Ok(events)
    }

    /// CR 725.2: upkeep trigger for the initiative holder to venture into Undercity.
    pub fn begin_upkeep_initiative(
        &mut self,
        active_seat: SeatId,
        chosen_next_room: Option<RoomId>,
    ) -> W8RtImpl01Result<Vec<DungeonEvent>> {
        self.require_live(active_seat)?;
        if self.dungeon_initiative.initiative_holder != Some(active_seat) {
            return Ok(Vec::new());
        }
        let mut batch = Vec::new();
        let mut events = vec![DungeonEvent::UpkeepInitiativeTriggered { seat: active_seat }];
        self.apply_venture_inner(
            active_seat,
            DungeonId::Undercity,
            chosen_next_room,
            &mut batch,
            &mut events,
        )?;
        self.undo_journal.push(W8RtImpl01UndoEntry::Batch { entries: batch });
        Ok(events)
    }

    /// Monarch-style combat damage steal (CR 725.2). Only combat damage steals.
    pub fn record_damage_for_initiative(
        &mut self,
        attacker_controller: SeatId,
        damaged_seat: SeatId,
        amount: u32,
        is_combat_damage: bool,
        chosen_next_room: Option<RoomId>,
    ) -> W8RtImpl01Result<Vec<DungeonEvent>> {
        self.require_live(attacker_controller)?;
        self.require_live(damaged_seat)?;
        if amount == 0 {
            return Ok(Vec::new());
        }
        if self.dungeon_initiative.initiative_holder != Some(damaged_seat) {
            return Ok(vec![DungeonEvent::CombatDamageIgnoredNotInitiativeHolder {
                damaged_seat,
            }]);
        }
        if !is_combat_damage {
            return Ok(vec![DungeonEvent::NonCombatDamageDidNotStealInitiative {
                damaged_seat,
            }]);
        }
        self.take_initiative(attacker_controller, chosen_next_room)
    }

    // --- Rollback ---

    fn apply_undo_entry(&mut self, entry: W8RtImpl01UndoEntry) {
        match entry {
            W8RtImpl01UndoEntry::TurnChanged {
                previous_turn,
                previous_active_seat,
            } => {
                self.current_turn = previous_turn;
                self.active_seat = previous_active_seat;
            }
            W8RtImpl01UndoEntry::SpeedUpdated { seat, previous } => match previous {
                Some(rec) => {
                    self.speed.players.insert(seat, rec);
                }
                None => {
                    self.speed.players.remove(&seat);
                }
            },
            W8RtImpl01UndoEntry::AscendUpdated { seat, previous } => match previous {
                Some(rec) => {
                    self.ascend.players.insert(seat, rec);
                }
                None => {
                    self.ascend.players.remove(&seat);
                }
            },
            W8RtImpl01UndoEntry::InitiativeUpdated { previous } => {
                self.dungeon_initiative.initiative_holder = previous;
            }
            W8RtImpl01UndoEntry::DungeonPlayerUpdated { seat, previous } => match previous {
                Some(rec) => {
                    self.dungeon_initiative.players.insert(seat, rec);
                }
                None => {
                    self.dungeon_initiative.players.remove(&seat);
                }
            },
            W8RtImpl01UndoEntry::Batch { entries } => {
                for sub in entries.into_iter().rev() {
                    self.apply_undo_entry(sub);
                }
            }
        }
    }

    pub fn rollback_last(&mut self) -> W8RtImpl01Result<Option<W8RtImpl01UndoEntry>> {
        let Some(entry) = self.undo_journal.pop() else {
            return Ok(None);
        };
        self.apply_undo_entry(entry.clone());
        validate_state(self)?;
        Ok(Some(entry))
    }

    pub fn rollback_to(&mut self, checkpoint: usize) -> W8RtImpl01Result<usize> {
        let len = self.undo_journal.len();
        if checkpoint > len {
            return Err(W8RtImpl01Error::RollbackCheckpointOutOfBounds { checkpoint, len });
        }
        let mut reverted = 0;
        while self.undo_journal.len() > checkpoint {
            let entry = self.undo_journal.pop();
            if let Some(item) = entry {
                self.apply_undo_entry(item);
                reverted += 1;
            }
        }
        validate_state(self)?;
        Ok(reverted)
    }
}

// ---------------------------------------------------------------------------
// Top-level Validation, Strict JSON Parsing & Round-Trip Verification
// ---------------------------------------------------------------------------

pub fn validate_state(state: &W8RtImpl01State) -> W8RtImpl01Result<()> {
    if state.schema_version < MIN_W8_RT_IMPL_SCHEMA_VERSION {
        return Err(W8RtImpl01Error::SchemaVersionTooLow {
            found: state.schema_version,
            min: MIN_W8_RT_IMPL_SCHEMA_VERSION,
        });
    }
    if state.live_seats.is_empty() {
        return Err(W8RtImpl01Error::EmptyLiveSeats);
    }
    if !state.live_seats.contains(&state.active_seat) {
        return Err(W8RtImpl01Error::ActiveSeatNotLive(state.active_seat));
    }
    validate_speed_state(&state.speed, &state.live_seats, state.current_turn)?;
    validate_ascend_state(&state.ascend, &state.live_seats, state.current_turn)?;
    validate_dungeon_initiative_state(&state.dungeon_initiative, &state.live_seats)?;
    Ok(())
}

pub fn parse_w8_rt_impl_01_state_json(raw: &str) -> W8RtImpl01Result<W8RtImpl01State> {
    let value: Value = serde_json::from_str(raw)
        .map_err(|err| W8RtImpl01Error::InvalidJsonShape(err.to_string()))?;
    let Some(map) = value.as_object() else {
        return Err(W8RtImpl01Error::InvalidJsonShape(
            "expected JSON object at root".to_string(),
        ));
    };
    if !has_exact_keys(map, TOP_LEVEL_STATE_KEYS)
        && !has_exact_keys(map, TOP_LEVEL_STATE_KEYS_WITH_JOURNAL)
    {
        return Err(W8RtImpl01Error::InvalidJsonShape(
            "root keys do not match W8RtImpl01State schema".to_string(),
        ));
    }
    let state: W8RtImpl01State = serde_json::from_value(value)
        .map_err(|err| W8RtImpl01Error::InvalidJsonShape(err.to_string()))?;
    validate_state(&state)?;
    Ok(state)
}

pub fn verify_snapshot_serde_roundtrip(state: &W8RtImpl01State) -> W8RtImpl01Result<W8RtImpl01State> {
    validate_state(state)?;
    let encoded = serde_json::to_string(state)
        .map_err(|err| W8RtImpl01Error::SerdeRoundTrip(err.to_string()))?;
    let decoded = parse_w8_rt_impl_01_state_json(&encoded)?;
    if &decoded != state {
        return Err(W8RtImpl01Error::SerdeRoundTrip(
            "decoded state differs from original snapshot".to_string(),
        ));
    }
    Ok(decoded)
}

pub fn verify_rollback_invariant<F>(
    state: &mut W8RtImpl01State,
    mutate: F,
) -> W8RtImpl01Result<()>
where
    F: FnOnce(&mut W8RtImpl01State) -> W8RtImpl01Result<()>,
{
    let before = state.clone();
    let checkpoint = state.checkpoint();
    mutate(state)?;
    let _ = verify_snapshot_serde_roundtrip(state)?;
    let _ = state.rollback_to(checkpoint)?;
    if *state != before {
        return Err(W8RtImpl01Error::RollbackMismatch(
            "state after rollback did not match pre-mutation snapshot".to_string(),
        ));
    }
    let _ = verify_snapshot_serde_roundtrip(state)?;
    Ok(())
}

// ---------------------------------------------------------------------------
// 10 Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn make_two_player_state() -> W8RtImpl01State {
        W8RtImpl01State::new([SeatId(0), SeatId(1)], SeatId(0)).expect("valid state")
    }

    fn make_permanent(id: u64, controller: SeatId, zone: Zone, phased_out: bool) -> PermanentAuditEntry {
        PermanentAuditEntry {
            object: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            controller,
            zone,
            phased_out,
        }
    }

    #[test]
    fn test_01_speed_start_your_engines_monotonic_and_idempotent() {
        let mut st = make_two_player_state();
        assert_eq!(st.speed.speed_of(SeatId(0)), 0);
        assert!(!st.speed.has_started(SeatId(0)));

        let r1 = st.start_your_engines(SeatId(0)).expect("start");
        assert_eq!(r1.previous, 0);
        assert_eq!(r1.current, 1);
        assert_eq!(r1.reason, SpeedTransitionReason::StartYourEngines);
        assert!(!r1.max_speed_reached);

        let r2 = st.start_your_engines(SeatId(0)).expect("idempotent");
        assert_eq!(r2.previous, 1);
        assert_eq!(r2.current, 1);
        assert_eq!(r2.reason, SpeedTransitionReason::AlreadyStarted);

        let inc = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 2, LifeLossSource::CombatDamage)
            .expect("trigger");
        assert_eq!(inc.current, 2);

        // Starting engines again must never reset speed from 2 back to 1.
        let r3 = st.start_your_engines(SeatId(0)).expect("monotonic");
        assert_eq!(r3.previous, 2);
        assert_eq!(r3.current, 2);
        assert_eq!(r3.reason, SpeedTransitionReason::AlreadyStarted);
        validate_state(&st).expect("valid");
    }

    #[test]
    fn test_02_speed_combat_loss_of_life_once_per_turn_and_max_speed() {
        let mut st = make_two_player_state();

        // Speed 0 cannot trigger from opponent life loss.
        let no_speed = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 3, LifeLossSource::CombatDamage)
            .expect("no speed");
        assert_eq!(no_speed.current, 0);
        assert_eq!(no_speed.reason, SpeedTransitionReason::NoSpeedYet);

        st.start_your_engines(SeatId(0)).expect("start");

        // Self life loss and zero amount do not trigger.
        let self_loss = st
            .record_life_loss_for_speed(SeatId(0), SeatId(0), 2, LifeLossSource::CombatDamage)
            .expect("self loss");
        assert_eq!(self_loss.reason, SpeedTransitionReason::SelfLifeLossIgnored);
        let zero_loss = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 0, LifeLossSource::CombatDamage)
            .expect("zero loss");
        assert_eq!(zero_loss.reason, SpeedTransitionReason::ZeroAmountIgnored);

        // First combat loss on turn 1 increases 1 -> 2.
        let t1a = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 1, LifeLossSource::CombatDamage)
            .expect("t1a");
        assert_eq!(t1a.current, 2);
        assert_eq!(t1a.reason, SpeedTransitionReason::OpponentLifeLossTrigger);

        // Second loss on same turn is capped by once-per-turn rule.
        let t1b = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 4, LifeLossSource::DirectLifeLoss)
            .expect("t1b");
        assert_eq!(t1b.current, 2);
        assert_eq!(t1b.reason, SpeedTransitionReason::AlreadyTriggeredThisTurn);

        // Opponent's turn does not trigger seat 0's speed.
        st.begin_turn(2, SeatId(1)).expect("turn 2");
        let wrong_turn = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 2, LifeLossSource::NonCombatDamage)
            .expect("wrong turn");
        assert_eq!(wrong_turn.reason, SpeedTransitionReason::NotActiveTurn);

        // Advance to turn 3 (2 -> 3) and turn 5 (3 -> 4 max speed).
        st.begin_turn(3, SeatId(0)).expect("turn 3");
        let t3 = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 1, LifeLossSource::CombatDamage)
            .expect("t3");
        assert_eq!(t3.current, 3);
        assert!(!t3.max_speed_reached);

        st.begin_turn(5, SeatId(0)).expect("turn 5");
        let t5 = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 1, LifeLossSource::CombatDamage)
            .expect("t5");
        assert_eq!(t5.current, 4);
        assert!(t5.max_speed_reached);
        assert!(st.speed.has_max_speed(SeatId(0)));

        // Cannot exceed max speed 4.
        st.begin_turn(7, SeatId(0)).expect("turn 7");
        let capped = st
            .record_life_loss_for_speed(SeatId(0), SeatId(1), 5, LifeLossSource::CombatDamage)
            .expect("capped");
        assert_eq!(capped.current, 4);
        assert_eq!(capped.reason, SpeedTransitionReason::AlreadyMaxSpeed);
    }

    #[test]
    fn test_03_speed_rollback_and_serde_roundtrip() {
        let mut st = make_two_player_state();
        verify_rollback_invariant(&mut st, |s| {
            s.start_your_engines(SeatId(0))?;
            let _ = s.record_life_loss_for_speed(
                SeatId(0),
                SeatId(1),
                2,
                LifeLossSource::CombatDamage,
            )?;
            s.begin_turn(2, SeatId(1))?;
            s.begin_turn(3, SeatId(0))?;
            let _ = s.record_life_loss_for_speed(
                SeatId(0),
                SeatId(1),
                1,
                LifeLossSource::CombatDamage,
            )?;
            assert_eq!(s.speed.speed_of(SeatId(0)), 3);
            Ok(())
        })
        .expect("rollback invariant");
        assert_eq!(st.speed.speed_of(SeatId(0)), 0);
        assert_eq!(st.current_turn, 1);
    }

    #[test]
    fn test_04_ascend_threshold_and_phased_out_exclusion() {
        let mut st = make_two_player_state();
        let mut board: Vec<PermanentAuditEntry> = (1..=9)
            .map(|id| make_permanent(id, SeatId(0), Zone::Battlefield, false))
            .collect();
        // Add non-qualifying objects: phased out, graveyard, and opponent permanent.
        board.push(make_permanent(10, SeatId(0), Zone::Battlefield, true));
        board.push(make_permanent(11, SeatId(0), Zone::Graveyard, false));
        board.push(make_permanent(12, SeatId(1), Zone::Battlefield, false));

        let r_nine = st
            .evaluate_ascend(SeatId(0), AscendCheckSource::StaticAbility, &board)
            .expect("9 perms");
        assert_eq!(r_nine.qualifying_permanents, 9);
        assert!(!r_nine.gained_blessing);
        assert!(!st.ascend.has_citys_blessing(SeatId(0)));

        board.push(make_permanent(13, SeatId(0), Zone::Battlefield, false));
        let r_ten = st
            .evaluate_ascend(SeatId(0), AscendCheckSource::SpellOrAbilityResolution, &board)
            .expect("10 perms");
        assert_eq!(r_ten.qualifying_permanents, 10);
        assert!(r_ten.gained_blessing);
        assert!(st.ascend.has_citys_blessing(SeatId(0)));
        assert!(!st.ascend.has_citys_blessing(SeatId(1)));

        // Re-evaluating at 10+ is idempotent.
        let r_again = st
            .evaluate_ascend(SeatId(0), AscendCheckSource::StaticAbility, &board)
            .expect("idempotent");
        assert!(!r_again.gained_blessing);
        assert!(r_again.has_blessing_after);
    }

    #[test]
    fn test_05_ascend_permanent_designation_survives_below_ten() {
        let mut st = make_two_player_state();
        let ten_perms: Vec<PermanentAuditEntry> = (1..=10)
            .map(|id| make_permanent(id, SeatId(0), Zone::Battlefield, false))
            .collect();
        st.evaluate_ascend(SeatId(0), AscendCheckSource::StaticAbility, &ten_perms)
            .expect("ascend");
        assert!(st.ascend.has_citys_blessing(SeatId(0)));

        // Drop to 2 permanents — city's blessing must persist.
        let two_perms = &ten_perms[..2];
        let after_wrath = st
            .evaluate_ascend(SeatId(0), AscendCheckSource::StaticAbility, two_perms)
            .expect("after wrath");
        assert_eq!(after_wrath.qualifying_permanents, 2);
        assert!(!after_wrath.gained_blessing);
        assert!(after_wrath.has_blessing_after);
        assert!(st.ascend.has_citys_blessing(SeatId(0)));

        // Engine rollback CAN undo the speculative grant.
        st.rollback_last().expect("undo ascend");
        assert!(!st.ascend.has_citys_blessing(SeatId(0)));
        let _ = verify_snapshot_serde_roundtrip(&st).expect("roundtrip");
    }

    #[test]
    fn test_06_dungeon_graphs_are_valid_dags_and_undercity_gated() {
        for &dungeon_id in DungeonId::ALL {
            let graph = dungeon_graph(dungeon_id);
            validate_dungeon_graph(&graph).expect("valid DAG");
        }
        assert_eq!(dungeon_graph(DungeonId::Undercity).rooms.len(), 9);
        assert_eq!(dungeon_graph(DungeonId::LostMineOfPhandelver).rooms.len(), 7);
        assert_eq!(dungeon_graph(DungeonId::DungeonOfTheMadMage).rooms.len(), 9);
        assert_eq!(dungeon_graph(DungeonId::TombOfAnnihilation).rooms.len(), 5);

        let mut st = make_two_player_state();
        let err = st
            .venture_into_the_dungeon(SeatId(0), DungeonId::Undercity, None)
            .expect_err("cannot normal-venture Undercity");
        assert_eq!(
            err,
            W8RtImpl01Error::DungeonNotAllowedForNormalVenture(DungeonId::Undercity)
        );
    }

    #[test]
    fn test_07_venture_dungeon_progression_and_completion_triggers() {
        let mut st = make_two_player_state();
        let e1 = st
            .venture_into_the_dungeon(SeatId(0), DungeonId::LostMineOfPhandelver, None)
            .expect("enter");
        assert!(matches!(
            e1.as_slice(),
            [DungeonEvent::RoomEntered {
                room: RoomId::CaveEntrance,
                is_bottom_room: false,
                ..
            }]
        ));

        // Branching room requires a valid choice.
        assert_eq!(
            st.venture_into_the_dungeon(SeatId(0), DungeonId::LostMineOfPhandelver, None),
            Err(W8RtImpl01Error::MissingRoomChoice {
                dungeon: DungeonId::LostMineOfPhandelver,
                from: RoomId::CaveEntrance,
            })
        );
        assert_eq!(
            st.venture_into_the_dungeon(
                SeatId(0),
                DungeonId::LostMineOfPhandelver,
                Some(RoomId::DarkPool)
            ),
            Err(W8RtImpl01Error::InvalidRoomTransition {
                dungeon: DungeonId::LostMineOfPhandelver,
                from: RoomId::CaveEntrance,
                to: RoomId::DarkPool,
            })
        );

        st.venture_into_the_dungeon(
            SeatId(0),
            DungeonId::LostMineOfPhandelver,
            Some(RoomId::MineTunnels),
        )
        .expect("mine tunnels");
        st.venture_into_the_dungeon(
            SeatId(0),
            DungeonId::LostMineOfPhandelver,
            Some(RoomId::DarkPool),
        )
        .expect("dark pool");
        let bottom = st
            .venture_into_the_dungeon(SeatId(0), DungeonId::LostMineOfPhandelver, None)
            .expect("temple");
        assert!(matches!(
            bottom.as_slice(),
            [DungeonEvent::RoomEntered {
                room: RoomId::TempleOfDumathoin,
                is_bottom_room: true,
                ..
            }]
        ));
        assert!(st.dungeon_initiative.active_dungeon(SeatId(0)).is_some_and(|a| a.pending_bottom_room));

        let completed = st
            .resolve_bottom_room_completion(SeatId(0))
            .expect("complete dungeon");
        assert_eq!(
            completed,
            DungeonEvent::DungeonCompleted {
                seat: SeatId(0),
                dungeon: DungeonId::LostMineOfPhandelver,
                total_completed: 1,
            }
        );
        assert!(st.dungeon_initiative.active_dungeon(SeatId(0)).is_none());
        assert_eq!(st.dungeon_initiative.completed_count(SeatId(0)), 1);

        // CR 309.6/309.7: venturing again while still on bottom room auto-completes first.
        st.venture_into_the_dungeon(SeatId(0), DungeonId::TombOfAnnihilation, None)
            .expect("trapped entry");
        st.venture_into_the_dungeon(
            SeatId(0),
            DungeonId::TombOfAnnihilation,
            Some(RoomId::Oubliette),
        )
        .expect("oubliette");
        st.venture_into_the_dungeon(SeatId(0), DungeonId::TombOfAnnihilation, None)
            .expect("cradle");
        let rollover = st
            .venture_into_the_dungeon(SeatId(0), DungeonId::DungeonOfTheMadMage, None)
            .expect("rollover");
        assert_eq!(rollover.len(), 2);
        assert!(matches!(
            rollover[0],
            DungeonEvent::DungeonCompleted {
                dungeon: DungeonId::TombOfAnnihilation,
                total_completed: 2,
                ..
            }
        ));
        assert!(matches!(
            rollover[1],
            DungeonEvent::RoomEntered {
                dungeon: DungeonId::DungeonOfTheMadMage,
                room: RoomId::YawningPortal,
                ..
            }
        ));
    }

    #[test]
    fn test_08_initiative_take_upkeep_and_combat_damage_steal() {
        let mut st = make_two_player_state();
        let take0 = st.take_initiative(SeatId(0), None).expect("seat 0 takes");
        assert_eq!(st.dungeon_initiative.initiative_holder(), Some(SeatId(0)));
        assert!(matches!(
            take0.as_slice(),
            [
                DungeonEvent::InitiativeChanged {
                    previous: None,
                    current: SeatId(0),
                    stolen: false,
                },
                DungeonEvent::RoomEntered {
                    dungeon: DungeonId::Undercity,
                    room: RoomId::SecretEntrance,
                    ..
                }
            ]
        ));

        // Upkeep ventures into Forge.
        let upkeep = st
            .begin_upkeep_initiative(SeatId(0), Some(RoomId::Forge))
            .expect("upkeep");
        assert_eq!(upkeep.len(), 2);
        assert!(matches!(upkeep[0], DungeonEvent::UpkeepInitiativeTriggered { seat: SeatId(0) }));
        assert_eq!(
            st.dungeon_initiative.active_dungeon(SeatId(0)).map(|a| a.current_room),
            Some(RoomId::Forge)
        );

        // Non-combat damage does NOT steal initiative.
        let non_combat = st
            .record_damage_for_initiative(SeatId(1), SeatId(0), 3, false, None)
            .expect("non-combat");
        assert_eq!(
            non_combat,
            vec![DungeonEvent::NonCombatDamageDidNotStealInitiative {
                damaged_seat: SeatId(0),
            }]
        );
        assert_eq!(st.dungeon_initiative.initiative_holder(), Some(SeatId(0)));

        // Seat 1 enters Lost Mine first, then steals initiative via combat damage:
        // CR 725.4 requires advancing inside Lost Mine instead of restarting Undercity!
        st.venture_into_the_dungeon(SeatId(1), DungeonId::LostMineOfPhandelver, None)
            .expect("seat 1 enters lmop");
        let steal = st
            .record_damage_for_initiative(
                SeatId(1),
                SeatId(0),
                2,
                true,
                Some(RoomId::GoblinLair),
            )
            .expect("combat steal");
        assert_eq!(st.dungeon_initiative.initiative_holder(), Some(SeatId(1)));
        assert!(matches!(
            steal[0],
            DungeonEvent::InitiativeChanged {
                previous: Some(SeatId(0)),
                current: SeatId(1),
                stolen: true,
            }
        ));
        assert_eq!(
            st.dungeon_initiative
                .active_dungeon(SeatId(1))
                .map(|a| (a.dungeon, a.current_room)),
            Some((DungeonId::LostMineOfPhandelver, RoomId::GoblinLair))
        );
        // Seat 0 remains in Undercity::Forge after losing the initiative.
        assert_eq!(
            st.dungeon_initiative
                .active_dungeon(SeatId(0))
                .map(|a| (a.dungeon, a.current_room)),
            Some((DungeonId::Undercity, RoomId::Forge))
        );
    }

    #[test]
    fn test_09_strict_validators_and_json_envelope_rejection() {
        let mut st = make_two_player_state();
        st.schema_version = 5;
        assert!(matches!(
            validate_state(&st),
            Err(W8RtImpl01Error::SchemaVersionTooLow { found: 5, min: 6 })
        ));

        let raw_bad_key = r#"{"schema_version":6,"live_seats":[0,1],"current_turn":1,"active_seat":0,"speed":{},"ascend":{},"dungeon_initiative":{},"extra":true}"#;
        assert!(matches!(
            parse_w8_rt_impl_01_state_json(raw_bad_key),
            Err(W8RtImpl01Error::InvalidJsonShape(_))
        ));

        let mut bad_speed = make_two_player_state();
        bad_speed.speed.players.insert(
            SeatId(0),
            PlayerSpeedRecord {
                value: 5,
                last_trigger_turn: None,
                started_turn: Some(1),
            },
        );
        assert!(matches!(
            validate_state(&bad_speed),
            Err(W8RtImpl01Error::SpeedOutOfRange {
                seat: SeatId(0),
                value: 5
            })
        ));

        let mut bad_trigger_on_zero = make_two_player_state();
        bad_trigger_on_zero.speed.players.insert(
            SeatId(0),
            PlayerSpeedRecord {
                value: 0,
                last_trigger_turn: Some(1),
                started_turn: None,
            },
        );
        assert!(matches!(
            validate_state(&bad_trigger_on_zero),
            Err(W8RtImpl01Error::SpeedInvariantViolation { .. })
        ));

        let mut bad_holder = make_two_player_state();
        bad_holder.dungeon_initiative.initiative_holder = Some(SeatId(9));
        assert!(matches!(
            validate_state(&bad_holder),
            Err(W8RtImpl01Error::UnknownSeat(SeatId(9)))
        ));

        let mut bad_pending = make_two_player_state();
        bad_pending.dungeon_initiative.players.insert(
            SeatId(0),
            PlayerDungeonRecord {
                active: Some(ActiveDungeonProgress {
                    dungeon: DungeonId::Undercity,
                    current_room: RoomId::SecretEntrance,
                    pending_bottom_room: true,
                }),
                completed: Vec::new(),
            },
        );
        assert!(matches!(
            validate_state(&bad_pending),
            Err(W8RtImpl01Error::DungeonInvariantViolation { .. })
        ));
    }

    #[test]
    fn test_10_cross_mechanic_full_snapshot_rollback_and_serde_roundtrip() {
        let mut st = make_two_player_state();
        let initial = st.clone();
        let perms: Vec<PermanentAuditEntry> = (1..=10)
            .map(|id| make_permanent(id, SeatId(0), Zone::Battlefield, false))
            .collect();

        st.start_your_engines(SeatId(0)).expect("start");
        st.evaluate_ascend(SeatId(0), AscendCheckSource::StaticAbility, &perms)
            .expect("ascend");
        st.take_initiative(SeatId(0), None).expect("init");
        st.record_life_loss_for_speed(SeatId(0), SeatId(1), 2, LifeLossSource::CombatDamage)
            .expect("speed 2");
        st.begin_turn(2, SeatId(1)).expect("turn 2");
        st.record_damage_for_initiative(SeatId(1), SeatId(0), 1, true, None)
            .expect("steal");

        let mid = verify_snapshot_serde_roundtrip(&st).expect("mid roundtrip");
        assert_eq!(mid.speed.speed_of(SeatId(0)), 2);
        assert!(mid.ascend.has_citys_blessing(SeatId(0)));
        assert_eq!(mid.dungeon_initiative.initiative_holder(), Some(SeatId(1)));
        assert_eq!(
            mid.dungeon_initiative
                .active_dungeon(SeatId(1))
                .map(|a| (a.dungeon, a.current_room)),
            Some((DungeonId::Undercity, RoomId::SecretEntrance))
        );

        // Roll back every single step to the exact initial state.
        let reverted = st.rollback_to(0).expect("rollback to 0");
        assert_eq!(reverted, 6);
        assert_eq!(st, initial);
        let _ = verify_snapshot_serde_roundtrip(&st).expect("final roundtrip");
    }
}
