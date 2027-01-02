//! Extracted pure data types from `rules-runtime/src/game/effects/tomb.rs`.

use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    PendingInstruction};
use crate::artifacts::instruction::TombChoiceRoom;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardType, Catalog, Operation};
use crate::events::{
    self, EventId, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry, StackKind};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Stage {
    Payment,
    Discard,
    Sacrifices { discard: Option<EventId> }}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TombRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    pub room: TombChoiceRoom,
    pub stage: Stage,
    pub order: Vec<SeatId>,
    pub picks: Vec<Option<ObjectRef>>,
    pub actor: SeatId,
    pub movement: Option<ZoneContinuation>}

pub struct Offer {
    pub cards: Vec<ObjectRef>,
    pub required: bool}
