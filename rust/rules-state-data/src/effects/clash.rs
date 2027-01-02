//! Extracted pure data types from `rules-runtime/src/game/effects/clash.rs`.

use serde::{Deserialize, Serialize};
use crate::artifacts::{Catalog, CounterKind, LibraryInstruction, Operation};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::library::ClashReward;
use crate::events::{self, EventId, EventKind, LibraryActionKind, LibraryRevealReceipt};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry};
use crate::state::{SeatId, StackId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use super::{PendingInstruction};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Phase {
    Opponent,
    Placement {
        selected: EventId,
        revealed: Vec<LibraryRevealReceipt>,
        replies: Vec<EventId>}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub controller: SeatId,
    pub phase: Phase}
