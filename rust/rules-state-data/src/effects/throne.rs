//! Extracted pure data types from `rules-runtime/src/game/effects/throne.rs`.

use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    PendingInstruction};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{CardType, Catalog, Operation};
use crate::events::{
    self, EventId, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{self, SchedulerEvent, StackEntry, StackKind};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ThroneRequest {
    pub stack: StackId,
    pub controller: SeatId,
    pub path: InstructionPath,
    pub reveal: EventId,
    pub stage: Stage}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Stage {
    Choose,
    Enter {
        selected: ObjectRef,
        continuation: ZoneContinuation}}
