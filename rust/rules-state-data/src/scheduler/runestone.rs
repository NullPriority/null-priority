//! Extracted pure data types from `rules-runtime/src/game/scheduler/runestone.rs`.

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind,
    child_cast::{self, ChildAuthority, ChildMana},
    entry};
use crate::actions::{self};
use crate::artifacts::{CardLayout, CardType, Catalog, Operation};
use crate::effects::dungeon::{DungeonId, DungeonRoomRef};
use crate::events::{
    self, EventId, EventKind, ExileFace, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::state::{
    FaceState, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State, Zone};
use crate::wire::{Action, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Window {
    pub parent: StackId,
    pub announcement: EventId,
    pub phase: Phase}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub enum Phase {
    Exile(ZoneContinuation),
    Play {
        exposure: EventId},
    Land {
        exposure: EventId,
        source: ObjectRef,
        #[serde(default, skip_serializing_if = "FaceState::is_default")]
        face: FaceState,
        zone: ZoneContinuation}}
