//! Extracted pure data types from `rules-runtime/src/game/effects/dungeon.rs`.

pub mod untap;

use std::collections::BTreeMap;
use serde::{Deserialize, Serialize};
use crate::state::{SeatId, State, StateError};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
pub use np_card_program::vocabulary::dungeon::{
    DungeonId, DungeonRoomDef, DungeonRoomRef, VentureMode, ALL_DUNGEONS, ORDINARY_DUNGEONS};

/// Active dungeon room visit and its 1-based completion incarnation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonVisit {
    pub room: DungeonRoomRef,
    pub incarnation: u32}

/// One player's active dungeon and completion history.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DungeonJourney {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active: Option<DungeonVisit>,
    #[serde(default)]
    pub completed: u32,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub completed_by_dungeon: BTreeMap<DungeonId, u32>}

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
    pub journeys: BTreeMap<SeatId, DungeonJourney>}

/// Serialized pending choice for selecting a dungeon or branching next room.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VentureRoomRequest {
    pub controller: SeatId,
    pub mode: VentureMode,
    pub before: DungeonJourney,
    pub destinations: Vec<DungeonRoomRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initiative_changed: Option<(Option<SeatId>, SeatId)>}
