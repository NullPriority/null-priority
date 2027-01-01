//! CR 309 / CR 701.46 (also numbered 701.49 in newer CR editions) / CR 725
//! ("the initiative", also referenced as CR 722/726 across printings):
//! Traditional dungeon graphs, per-player dungeon journey progression, the
//! game-wide initiative designation, completion tracking, and suspendable
//! room/dungeon selection prompts.
//!
//! Room identities (`lost_mine`, `mad_mage`, `tomb`, `undercity`), room names,
//! edge topology, choice IDs (`"{dungeon}:{index}"`), and program keys
//! (`"dungeon-room:{dungeon}:{index}"`) match `quorune/dungeon_catalog.py` and
//! `quorune/dungeon_progress.py` verbatim.
//!
//! Room triggers enter the ordinary APNAP queue. A bottommost visit remains
//! active until its original triggers leave the queue and stack or the owner
//! ventures again.

pub(crate) mod rooms;
pub(super) mod untap;

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::invalid_state;
use crate::game::state::{SeatId, State, StateError};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

/// Wire choice slot ID for dungeon/room selection prompts.
pub(crate) const DUNGEON_CHOICE_SLOT: &str = "venture_room";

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

/// Active dungeon room visit and its 1-based completion incarnation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonVisit {
    pub room: DungeonRoomRef,
    pub incarnation: u32,
}

impl DungeonVisit {
    pub fn validate(&self) -> Result<(), Error> {
        self.room.validate()?;
        if self.incarnation == 0 {
            return Err(invalid_state(
                "dungeon visit incarnation must be a positive integer",
            ));
        }
        Ok(())
    }
}

/// One player's active dungeon and completion history.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonJourney {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active: Option<DungeonVisit>,
    #[serde(default)]
    pub completed: u32,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub completed_by_dungeon: BTreeMap<DungeonId, u32>,
}

impl DungeonJourney {
    pub fn is_empty(&self) -> bool {
        self.active.is_none() && self.completed == 0 && self.completed_by_dungeon.is_empty()
    }

    pub fn completed_count(&self) -> u32 {
        self.completed
    }

    pub fn completed_dungeon_count(&self, dungeon: DungeonId) -> u32 {
        self.completed_by_dungeon.get(&dungeon).copied().unwrap_or(0)
    }

    pub fn has_completed_any(&self) -> bool {
        self.completed > 0
    }

    /// Validate CR 309 / `DungeonJourney` invariants:
    /// - active visit room is valid and `incarnation == completed + 1`
    /// - every named completion count is strictly positive
    /// - sum of named completion counts does not exceed `completed`
    pub fn validate(&self) -> Result<(), Error> {
        if let Some(active) = &self.active {
            active.validate()?;
            let expected = self
                .completed
                .checked_add(1)
                .ok_or_else(|| invalid_state("dungeon completion count overflow"))?;
            if active.incarnation != expected {
                return Err(invalid_state(
                    "active dungeon incarnation must equal completed + 1",
                ));
            }
        }
        let mut named_total: u32 = 0;
        for &count in self.completed_by_dungeon.values() {
            if count == 0 {
                return Err(invalid_state(
                    "completed_by_dungeon entries must be strictly positive",
                ));
            }
            named_total = named_total
                .checked_add(count)
                .ok_or_else(|| invalid_state("completed_by_dungeon sum overflow"))?;
        }
        if named_total > self.completed {
            return Err(invalid_state(
                "named dungeon completions exceed aggregate completed count",
            ));
        }
        Ok(())
    }

    /// Record completion of `dungeon` and clear `active`.
    fn record_completion(
        &mut self,
        player: SeatId,
        dungeon: DungeonId,
        incarnation: u32,
    ) -> Result<DungeonCompletionEvent, Error> {
        let total_completed = self
            .completed
            .checked_add(1)
            .ok_or_else(|| invalid_state("dungeon completion count overflow"))?;
        let dungeon_count = self
            .completed_by_dungeon
            .get(&dungeon)
            .copied()
            .unwrap_or(0)
            .checked_add(1)
            .ok_or_else(|| invalid_state("per-dungeon completion count overflow"))?;
        self.completed = total_completed;
        self.completed_by_dungeon.insert(dungeon, dungeon_count);
        self.active = None;
        Ok(DungeonCompletionEvent {
            player,
            dungeon,
            incarnation,
            total_completed,
        })
    }
}

/// Game-wide initiative designation and per-seat dungeon journeys.
///
/// Stored as `#[serde(default, skip_serializing_if = "Option::is_none")]` on
/// `State` so legacy snapshots without dungeon/initiative activity deserialize
/// cleanly and serialize identically without this key.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonState {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initiative: Option<SeatId>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub journeys: BTreeMap<SeatId, DungeonJourney>,
}

impl DungeonState {
    pub fn is_empty(&self) -> bool {
        self.initiative.is_none() && self.journeys.values().all(DungeonJourney::is_empty)
    }

    pub fn initiative(&self) -> Option<SeatId> {
        self.initiative
    }

    pub fn journey(&self, seat: SeatId) -> Option<&DungeonJourney> {
        self.journeys.get(&seat)
    }

    pub fn journey_mut(&mut self, seat: SeatId) -> &mut DungeonJourney {
        self.journeys.entry(seat).or_default()
    }

    /// Prune empty journey entries to keep serialized state minimal.
    pub fn prune_empty(&mut self) {
        self.journeys.retain(|_, journey| !journey.is_empty());
    }

    /// Validate `initiative` holder and every tracked journey against `state`.
    pub fn validate(&self, state: &State) -> Result<(), StateError> {
        if let Some(seat) = self.initiative {
            let player = state.player(seat)?;
            if !player.in_game {
                return Err(StateError::InvalidSnapshot(
                    "initiative names a departed seat",
                ));
            }
        }
        for (&seat, journey) in &self.journeys {
            state.player(seat)?;
            journey
                .validate()
                .map_err(|_| StateError::InvalidSnapshot("invalid dungeon journey state"))?;
        }
        Ok(())
    }
}

/// Emitted when a player completes a dungeon's bottommost room (CR 309.6).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DungeonCompletionEvent {
    pub player: SeatId,
    pub dungeon: DungeonId,
    pub incarnation: u32,
    pub total_completed: u32,
}

/// Completed outcome of a single venture or initiative action.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct VentureOutcome {
    pub player: SeatId,
    pub entered: DungeonVisit,
    pub room_program_key: String,
    pub completed: Option<DungeonCompletionEvent>,
    /// `(previous_holder, new_holder)` when this action executed `take_initiative`.
    pub initiative_changed: Option<(Option<SeatId>, SeatId)>,
}

/// Intermediate result returned by [`begin_venture`] / [`take_initiative`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum VentureProgress {
    Complete(VentureOutcome),
    Pending(VentureRoomRequest),
}

/// Compute the legal next room destinations for `journey` under `mode`.
///
/// - If `journey.active` is `Some(visit)` on a non-bottommost room, returns the
///   exact outgoing exits of that room regardless of `mode` (CR 701.46d:
///   "venture into Undercity" advances the current dungeon if already in one).
/// - If `journey.active` is `None` (or defensively already on a bottommost room),
///   returns room index `0` of every dungeon matching `mode`.
pub fn next_destinations(journey: &DungeonJourney, mode: VentureMode) -> Vec<DungeonRoomRef> {
    if let Some(active) = &journey.active
        && !active.room.is_bottommost()
    {
        return active
            .room
            .exits()
            .iter()
            .map(|&index| DungeonRoomRef::new(active.room.dungeon, index))
            .collect();
    }
    match mode {
        VentureMode::Ordinary => ORDINARY_DUNGEONS
            .iter()
            .map(|&dungeon| DungeonRoomRef::new(dungeon, 0))
            .collect(),
        VentureMode::Undercity => vec![DungeonRoomRef::new(DungeonId::Undercity, 0)],
    }
}

/// If `journey.active` is defensively resting on a bottommost room, complete it
/// before starting the next dungeon incarnation.
pub(crate) fn complete_active_if_bottommost(
    journey: &mut DungeonJourney,
    player: SeatId,
) -> Result<Option<DungeonCompletionEvent>, Error> {
    let Some(active) = journey.active else {
        return Ok(None);
    };
    if !active.room.is_bottommost() {
        return Ok(None);
    }
    journey
        .record_completion(player, active.room.dungeon, active.incarnation)
        .map(Some)
}

/// Validate and commit entering `room` for `player` on `journey`.
///
/// Rejects forged room references, wrong dungeons, backwards/non-adjacent edges,
/// or starting a dungeon at a non-zero index. Only a prior terminal
/// visit can complete as part of a subsequent venture (CR 309.6).
pub(crate) fn commit_room_entry(
    journey: &mut DungeonJourney,
    player: SeatId,
    room: DungeonRoomRef,
    initiative_changed: Option<(Option<SeatId>, SeatId)>,
) -> Result<VentureOutcome, Error> {
    room.validate()?;
    journey.validate()?;
    // Stage retirement so a forged destination cannot alter the old journey.
    let mut staged = journey.clone();
    let prior_completion = complete_active_if_bottommost(&mut staged, player)?;
    let entered = match staged.active {
        None => {
            if room.index != 0 {
                return Err(invalid_state(format!(
                    "entering a new dungeon requires topmost room 0, got {}:{}",
                    room.dungeon.as_str(),
                    room.index
                )));
            }
            let incarnation = staged
                .completed
                .checked_add(1)
                .ok_or_else(|| invalid_state("dungeon incarnation overflow"))?;
            DungeonVisit { room, incarnation }
        }
        Some(active) => {
            if active.room.dungeon != room.dungeon || !active.room.exits().contains(&room.index) {
                return Err(invalid_state(format!(
                    "room {}:{} is not a valid exit from {}:{}",
                    room.dungeon.as_str(),
                    room.index,
                    active.room.dungeon.as_str(),
                    active.room.index
                )));
            }
            DungeonVisit {
                room,
                incarnation: active.incarnation,
            }
        }
    };

    staged.active = Some(entered);
    *journey = staged;

    Ok(VentureOutcome {
        player,
        entered,
        room_program_key: room.program_key(),
        completed: prior_completion,
        initiative_changed,
    })
}

/// Serialized pending choice for selecting a dungeon or branching next room.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VentureRoomRequest {
    controller: SeatId,
    mode: VentureMode,
    before: DungeonJourney,
    destinations: Vec<DungeonRoomRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    initiative_changed: Option<(Option<SeatId>, SeatId)>,
}

impl VentureRoomRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.controller
    }

    pub(crate) fn destinations(&self) -> &[DungeonRoomRef] {
        &self.destinations
    }

    pub(crate) fn mode(&self) -> VentureMode {
        self.mode
    }

    pub(crate) fn initiative_changed(&self) -> Option<(Option<SeatId>, SeatId)> {
        self.initiative_changed
    }

    /// Re-verify that the offered destinations still match the player's live
    /// dungeon journey and that `controller` is still in the game.
    pub(crate) fn validate(
        &self,
        state: &State,
        dungeon_state: &DungeonState,
        expected_controller: SeatId,
    ) -> Result<(), Error> {
        if self.controller != expected_controller {
            return Err(invalid_state(
                "venture room choice belongs to a different controller",
            ));
        }
        if !state.player(self.controller)?.in_game {
            return Err(invalid_state(
                "venture room choice controller is out of the game",
            ));
        }
        if self.destinations.len() < 2 {
            return Err(invalid_state(
                "venture room choice requires a branch",
            ));
        }
        let journey = dungeon_state
            .journey(self.controller)
            .cloned()
            .unwrap_or_default();
        journey.validate()?;
        let live = next_destinations(&journey, self.mode);
        if self.before != journey || live != self.destinations {
            return Err(invalid_state(
                "venture room offer differs from the current dungeon position",
            ));
        }
        Ok(())
    }

    /// Build the public closed-domain wire `ChoiceSlot` for this room choice.
    pub(crate) fn slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: DUNGEON_CHOICE_SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .destinations
                .iter()
                .map(|room| ChoiceValue::Option {
                    id: room.choice_id(),
                })
                .collect(),
        }
    }

    /// Validate `actor` and `selection` against the offered destinations before
    /// any state mutation, then advance the player's dungeon journey.
    pub(crate) fn resume(
        self,
        dungeon_state: &mut DungeonState,
        state: &State,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<VentureOutcome, Error> {
        if actor != self.controller {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "venture room reply belongs to another player",
            ));
        }
        self.validate(state, dungeon_state, actor)?;
        let room = decode_room_selection(selection, &self.destinations)?;
        let journey = dungeon_state.journey_mut(self.controller);
        let outcome = commit_room_entry(journey, self.controller, room, self.initiative_changed)?;
        dungeon_state.prune_empty();
        Ok(outcome)
    }
}

/// Strictly decode one `ChoiceValue::Option { id }` from `DUNGEON_CHOICE_SLOT`.
pub(crate) fn decode_room_selection(
    selection: &Selection,
    offered: &[DungeonRoomRef],
) -> Result<DungeonRoomRef, Error> {
    let invalid = |msg: &str| Error::new(ErrorCode::InvalidSelection, msg);
    let values = match selection.choices.as_slice() {
        [choice] if choice.slot == DUNGEON_CHOICE_SLOT => choice.values.as_slice(),
        _ => {
            return Err(invalid(
                "Expected exactly the offered venture_room choice slot",
            ));
        }
    };
    let [ChoiceValue::Option { id }] = values else {
        return Err(invalid("Expected exactly one dungeon room option"));
    };
    let room = DungeonRoomRef::parse_choice_id(id)
        .ok_or_else(|| invalid("Invalid dungeon room option identifier"))?;
    if !offered.contains(&room) {
        return Err(invalid("Selected dungeon room was not offered"));
    }
    Ok(room)
}

/// Begin venturing into a dungeon for `controller` (CR 701.46).
///
/// - When there is exactly 1 legal destination (single-exit room or entering
///   Undercity from outside a dungeon), advances immediately without prompting.
/// - When there are 2+ legal destinations (choosing an ordinary dungeon or a
///   branching room), returns `VentureProgress::Pending(VentureRoomRequest)`.
pub(crate) fn begin_venture(
    dungeon_state: &mut DungeonState,
    state: &State,
    controller: SeatId,
    mode: VentureMode,
) -> Result<VentureProgress, Error> {
    begin_venture_with_initiative(dungeon_state, state, controller, mode, None)
}

fn begin_venture_with_initiative(
    dungeon_state: &mut DungeonState,
    state: &State,
    controller: SeatId,
    mode: VentureMode,
    initiative_changed: Option<(Option<SeatId>, SeatId)>,
) -> Result<VentureProgress, Error> {
    if !state.player(controller)?.in_game {
        return Err(invalid_state(
            "cannot venture into a dungeon for a departed player",
        ));
    }
    let destinations = {
        let journey = dungeon_state.journey(controller).cloned().unwrap_or_default();
        journey.validate()?;
        next_destinations(&journey, mode)
    };
    match destinations.as_slice() {
        [] => Err(invalid_state(
            "dungeon venture produced no legal room destinations",
        )),
        &[only] => {
            let journey = dungeon_state.journey_mut(controller);
            let outcome = commit_room_entry(journey, controller, only, initiative_changed)?;
            dungeon_state.prune_empty();
            Ok(VentureProgress::Complete(outcome))
        }
        _ => Ok(VentureProgress::Pending(VentureRoomRequest {
            controller,
            mode,
            before: dungeon_state.journey(controller).cloned().unwrap_or_default(),
            destinations,
            initiative_changed,
        })),
    }
}

/// CR 725.2 / CR 726.2: `player` takes the initiative and ventures into Undercity.
///
/// Even if `player` already holds the initiative, taking it still ventures into
/// Undercity (entering `Secret Entrance` if outside a dungeon, or advancing the
/// current dungeon if already inside one).
pub(crate) fn take_initiative(
    dungeon_state: &mut DungeonState,
    state: &State,
    player: SeatId,
) -> Result<VentureProgress, Error> {
    if !state.player(player)?.in_game {
        return Err(invalid_state(
            "cannot take the initiative for a departed player",
        ));
    }
    let previous = dungeon_state.initiative;
    dungeon_state.initiative = Some(player);
    begin_venture_with_initiative(
        dungeon_state,
        state,
        player,
        VentureMode::Undercity,
        Some((previous, player)),
    )
}

/// CR 725.4 / CR 726.2: Transfer the initiative when `departed_seat` leaves the
/// game. Prefers `active_before` if still in game; otherwise picks the next
/// in-game seat in ascending turn order after `departed_seat`. Clears the
/// designation to `None` if no players remain in the game.
pub(crate) fn transfer_departing_initiative(
    dungeon_state: &mut DungeonState,
    state: &State,
    departed_seat: SeatId,
    active_before: Option<SeatId>,
) -> Result<Option<(SeatId, VentureProgress)>, Error> {
    if dungeon_state.initiative != Some(departed_seat) {
        return Ok(None);
    }
    let players = state.players();
    let in_game_seats: Vec<SeatId> = players
        .iter()
        .filter(|p| p.in_game && p.id != departed_seat)
        .map(|p| p.id)
        .collect();
    if in_game_seats.is_empty() {
        dungeon_state.initiative = None;
        return Ok(None);
    }
    let successor = active_before
        .filter(|seat| in_game_seats.contains(seat))
        .unwrap_or_else(|| {
            in_game_seats
                .iter()
                .copied()
                .find(|&seat| seat.0 > departed_seat.0)
                .unwrap_or(in_game_seats[0])
        });
    let progress = take_initiative(dungeon_state, state, successor)?;
    Ok(Some((successor, progress)))
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog,
        ManaColor, ManaCost, Operation, fixture_catalog_v6,
    };
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
    use std::collections::BTreeSet;

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const CHARLIE: SeatId = SeatId(2);
    const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";

    fn dummy_catalog() -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL_ID.into(),
            name: "Dungeon Test Spell".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }])
        .unwrap()
    }

    pub(crate) fn setup_state(player_count: usize) -> (Catalog, State) {
        let mut catalog = dummy_catalog();
        catalog.install_dungeon_test_programs().unwrap();
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{}", i + 1),
                life: 40,
            })
            .collect();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-dungeon-initiative".into(),
                seed: 7,
                first_player: ALICE,
                config: GameConfig::default(),
                players,
                cards: vec![FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: ALICE,
                    controller: ALICE,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        (catalog, state)
    }

    pub(crate) fn pick(room: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: DUNGEON_CHOICE_SLOT.into(),
                values: vec![ChoiceValue::Option { id: room.into() }],
            }],
        }
    }

    #[test]
    fn all_four_dungeon_graphs_are_valid_topological_dags() {
        let expected = [
            (DungeonId::LostMine, 7, VentureMode::Ordinary, "Cave Entrance", "Temple of Dumathoin"),
            (DungeonId::MadMage, 9, VentureMode::Ordinary, "Yawning Portal", "Mad Wizard's Lair"),
            (DungeonId::Tomb, 5, VentureMode::Ordinary, "Trapped Entry", "Cradle of the Death God"),
            (DungeonId::Undercity, 9, VentureMode::Undercity, "Secret Entrance", "Throne of the Dead Three"),
        ];
        for (dungeon, count, mode, first_label, last_label) in expected {
            assert_eq!(dungeon.room_count(), count);
            assert_eq!(dungeon.entry_mode(), mode);
            let rooms = dungeon.rooms();
            assert_eq!(rooms[0].label, first_label);
            assert_eq!(rooms[count - 1].label, last_label);
            assert!(rooms[count - 1].exits.is_empty());

            let mut reachable = BTreeSet::new();
            reachable.insert(0usize);
            for (idx, room) in rooms.iter().enumerate() {
                assert!(!room.label.is_empty());
                assert!(reachable.contains(&idx), "unreachable room {idx} in {}", dungeon.as_str());
                if idx + 1 < count {
                    assert!(!room.exits.is_empty(), "non-final room {idx} missing exits");
                }
                let mut seen = BTreeSet::new();
                for &exit in room.exits {
                    assert!(usize::from(exit) > idx && usize::from(exit) < count);
                    assert!(seen.insert(exit), "duplicate exit {exit}");
                    reachable.insert(usize::from(exit));
                }
                // Round-trip choice ID
                let r = DungeonRoomRef::new(dungeon, idx as u8);
                assert_eq!(DungeonRoomRef::parse_choice_id(&r.choice_id()), Some(r));
            }
        }
        // Reject malformed choice IDs
        assert!(DungeonRoomRef::parse_choice_id("lost_mine:00").is_none());
        assert!(DungeonRoomRef::parse_choice_id("lost_mine:+0").is_none());
        assert!(DungeonRoomRef::parse_choice_id("lost_mine:7").is_none());
        assert!(DungeonRoomRef::parse_choice_id("unknown:0").is_none());
    }

    #[test]
    fn ordinary_venture_prompts_advances_and_completes() {
        let (catalog, state) = setup_state(2);
        let mut ds = DungeonState::default();

        // 1. Entry prompts all 3 ordinary dungeons.
        let req = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected pending choice, got {other:?}"),
        };
        assert_eq!(
            req.destinations(),
            &[
                DungeonRoomRef::new(DungeonId::LostMine, 0),
                DungeonRoomRef::new(DungeonId::MadMage, 0),
                DungeonRoomRef::new(DungeonId::Tomb, 0),
            ]
        );
        let out = req.resume(&mut ds, &state, &pick("lost_mine:0"), ALICE).unwrap();
        assert_eq!(out.entered.room, DungeonRoomRef::new(DungeonId::LostMine, 0));
        assert_eq!(out.entered.incarnation, 1);
        assert_eq!(out.room_program_key, "dungeon-room:lost_mine:0");
        assert!(out.completed.is_none());

        // 2. Cave Entrance branches to Goblin Lair (1) or Mine Tunnels (2).
        let req = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected pending choice, got {other:?}"),
        };
        let out = req.resume(&mut ds, &state, &pick("lost_mine:1"), ALICE).unwrap();
        assert_eq!(out.entered.room.label(), "Goblin Lair");

        // 3. Goblin Lair branches to Storeroom (3) or Dark Pool (4).
        let req = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected pending choice, got {other:?}"),
        };
        let out = req.resume(&mut ds, &state, &pick("lost_mine:3"), ALICE).unwrap();
        assert_eq!(out.entered.room.label(), "Storeroom");

        // A single exit enters the final room but does not complete it.
        let out = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Complete(out) => out,
            other => panic!("expected automatic entry, got {other:?}"),
        };
        assert_eq!(out.entered.room, DungeonRoomRef::new(DungeonId::LostMine, 6));
        assert!(out.completed.is_none());
        assert_eq!(ds.journey(ALICE).unwrap().active, Some(out.entered));
        assert_eq!(ds.journey(ALICE).unwrap().completed_count(), 0);
        let before = ds.clone();
        assert!(commit_room_entry(ds.journey_mut(ALICE), ALICE,
            DungeonRoomRef::new(DungeonId::Tomb, 1), None).is_err());
        assert_eq!(ds, before);

        let check_completed = |journeys: &DungeonState, alice_completed| {
            let mut replay = state.clone();
            replay.set_dungeon_state(
                serde_json::from_slice(&serde_json::to_vec(journeys).unwrap()).unwrap(),
            );
            let gate = crate::game::artifacts::quantity::PublicCondition::ControllerCompletedDungeon;
            for (seat, expected) in [(ALICE, alice_completed), (BOB, false)] {
                assert_eq!(
                    crate::game::layers::public_condition_holds(
                        &replay,
                        &catalog,
                        &gate,
                        crate::game::layers::MatchContext { controller: seat, source: None },
                        None,
                    ).unwrap(),
                    expected,
                );
            }
        };
        check_completed(&ds, false);

        // 5. Next venture starts incarnation 2.
        let req = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected pending choice, got {other:?}"),
        };
        let out = req.resume(&mut ds, &state, &pick("tomb:0"), ALICE).unwrap();
        assert_eq!(out.entered.incarnation, 2);
        assert_eq!(out.completed, Some(DungeonCompletionEvent {
            player: ALICE, dungeon: DungeonId::LostMine, incarnation: 1, total_completed: 1,
        }));
        assert_eq!(ds.journey(ALICE).unwrap().completed_dungeon_count(DungeonId::LostMine), 1);
        assert_eq!(out.entered.room, DungeonRoomRef::new(DungeonId::Tomb, 0));
        check_completed(&ds, true);
    }

    #[test]
    fn take_initiative_enters_undercity_transfers_and_advances_current_dungeon() {
        let (_catalog, mut state) = setup_state(3);
        let mut ds = DungeonState::default();

        // 1. Alice takes initiative outside a dungeon -> auto-enters Undercity:0.
        let out = match take_initiative(&mut ds, &state, ALICE).unwrap() {
            VentureProgress::Complete(out) => out,
            other => panic!("expected forced Undercity entry, got {other:?}"),
        };
        assert_eq!(ds.initiative(), Some(ALICE));
        assert_eq!(out.initiative_changed, Some((None, ALICE)));
        assert_eq!(out.entered.room, DungeonRoomRef::new(DungeonId::Undercity, 0));
        assert_eq!(out.entered.incarnation, 1);

        // 2. Re-taking initiative while holding it still ventures into Undercity (branching!).
        let req = match take_initiative(&mut ds, &state, ALICE).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected Undercity branch prompt, got {other:?}"),
        };
        assert_eq!(req.initiative_changed(), Some((Some(ALICE), ALICE)));
        let out = req.resume(&mut ds, &state, &pick("undercity:1"), ALICE).unwrap();
        assert_eq!(out.entered.room.label(), "Forge");
        assert_eq!(out.initiative_changed, Some((Some(ALICE), ALICE)));

        // 3. Bob is already in Lost Mine:0; taking initiative transfers designation
        //    to Bob AND advances Bob in Lost Mine rather than switching to Undercity.
        commit_room_entry(
            ds.journey_mut(BOB),
            BOB,
            DungeonRoomRef::new(DungeonId::LostMine, 0),
            None,
        )
        .unwrap();
        let req = match take_initiative(&mut ds, &state, BOB).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected Lost Mine branch prompt, got {other:?}"),
        };
        assert_eq!(ds.initiative(), Some(BOB));
        assert_eq!(req.initiative_changed(), Some((Some(ALICE), BOB)));
        assert_eq!(
            req.destinations(),
            &[
                DungeonRoomRef::new(DungeonId::LostMine, 1),
                DungeonRoomRef::new(DungeonId::LostMine, 2),
            ]
        );
        let out = req.resume(&mut ds, &state, &pick("lost_mine:2"), BOB).unwrap();
        assert_eq!(out.entered.room.label(), "Mine Tunnels");
        assert_eq!(out.initiative_changed, Some((Some(ALICE), BOB)));

        // 4. Departing initiative holder transfers to next active seat.
        state.player_mut(BOB).unwrap().in_game = false;
        let (successor, _progress) =
            transfer_departing_initiative(&mut ds, &state, BOB, None)
                .unwrap()
                .expect("successor must exist");
        assert_eq!(successor, CHARLIE);
        assert_eq!(ds.initiative(), Some(CHARLIE));
        assert_eq!(
            ds.journey(CHARLIE).unwrap().active.unwrap().room,
            DungeonRoomRef::new(DungeonId::Undercity, 0)
        );
    }

    #[test]
    fn rejects_foreign_pilot_forged_rooms_and_invalid_transitions() {
        let (_catalog, mut state) = setup_state(2);
        let mut ds = DungeonState::default();
        let req = match begin_venture(&mut ds, &state, ALICE, VentureMode::Ordinary).unwrap() {
            VentureProgress::Pending(req) => req,
            other => panic!("expected pending choice, got {other:?}"),
        };

        // Foreign pilot rejected.
        let err = req
            .clone()
            .resume(&mut ds, &state, &pick("lost_mine:0"), BOB)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);

        // Wrong slot name / forged room / Undercity on ordinary venture rejected.
        let wrong_slot = Selection {
            choices: vec![ChoiceInput {
                slot: "wrong".into(),
                values: vec![ChoiceValue::Option {
                    id: "lost_mine:0".into(),
                }],
            }],
        };
        assert!(req.clone().resume(&mut ds, &state, &wrong_slot, ALICE).is_err());
        assert!(req.clone().resume(&mut ds, &state, &pick("undercity:0"), ALICE).is_err());
        assert!(req.clone().resume(&mut ds, &state, &pick("lost_mine:1"), ALICE).is_err());

        // Direct commit rejections: non-zero entry, wrong dungeon, backward edge.
        assert!(commit_room_entry(ds.journey_mut(ALICE), ALICE, DungeonRoomRef::new(DungeonId::LostMine, 1), None).is_err());
        commit_room_entry(ds.journey_mut(ALICE), ALICE, DungeonRoomRef::new(DungeonId::LostMine, 0), None).unwrap();
        assert!(commit_room_entry(ds.journey_mut(ALICE), ALICE, DungeonRoomRef::new(DungeonId::Tomb, 1), None).is_err());
        assert!(commit_room_entry(ds.journey_mut(ALICE), ALICE, DungeonRoomRef::new(DungeonId::LostMine, 0), None).is_err());

        // Departed seat cannot take initiative or venture.
        state.player_mut(BOB).unwrap().in_game = false;
        assert!(take_initiative(&mut ds, &state, BOB).is_err());
        assert!(begin_venture(&mut ds, &state, BOB, VentureMode::Ordinary).is_err());
    }

    #[test]
    fn dungeon_state_snapshot_round_trip_and_validation() {
        let (_catalog, state) = setup_state(2);
        let empty = DungeonState::default();
        assert!(empty.is_empty());
        assert_eq!(serde_json::to_string(&empty).unwrap(), "{}");
        assert!(empty.validate(&state).is_ok());

        // Legacy JSON missing all fields deserializes cleanly.
        let legacy: DungeonState = serde_json::from_str("{}").unwrap();
        assert_eq!(legacy, empty);

        // Populated state round-trips faithfully.
        let mut active = DungeonState::default();
        active.initiative = Some(ALICE);
        commit_room_entry(
            active.journey_mut(ALICE),
            ALICE,
            DungeonRoomRef::new(DungeonId::Tomb, 0),
            None,
        )
        .unwrap();
        active.journey_mut(BOB).completed = 1;
        active
            .journey_mut(BOB)
            .completed_by_dungeon
            .insert(DungeonId::LostMine, 1);

        let encoded = serde_json::to_string(&active).unwrap();
        let decoded: DungeonState = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, active);
        assert!(decoded.validate(&state).is_ok());

        // Reject invalid journey invariants.
        let mut bad_inc = DungeonJourney::default();
        bad_inc.completed = 1;
        bad_inc.active = Some(DungeonVisit {
            room: DungeonRoomRef::new(DungeonId::LostMine, 0),
            incarnation: 4,
        });
        assert!(bad_inc.validate().is_err());

        let mut bad_sum = DungeonJourney::default();
        bad_sum.completed = 1;
        bad_sum
            .completed_by_dungeon
            .insert(DungeonId::LostMine, 2);
        assert!(bad_sum.validate().is_err());

        let mut bad_zero = DungeonJourney::default();
        bad_zero.completed = 1;
        bad_zero.completed_by_dungeon.insert(DungeonId::Tomb, 0);
        assert!(bad_zero.validate().is_err());

        // Reject unknown fields.
        assert!(serde_json::from_str::<DungeonState>(r#"{"extra":1}"#).is_err());
    }
}
