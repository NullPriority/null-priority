//! Extracted pure data types from `rules-runtime/src/game/effects/own_commander.rs`.

use super::{
    PendingInstruction, draws};
use crate::artifacts::Catalog;
use crate::artifacts::instruction_path::InstructionPath;
use crate::events::{self, ZoneProposal};
use crate::layers;
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

/// Held state while waiting for a player with multiple owned commanders in the
/// command zone to choose which one to put into their hand.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnOwnCommanderRequest {
    pub actor: SeatId,
    pub path: InstructionPath,
    pub candidates: Vec<ObjectRef>}

/// Held state while waiting for a player with multiple owned commanders on the
/// battlefield or in the command zone to choose one for Stinging Study.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OwnedCommanderManaValueRequest {
    pub actor: SeatId,
    pub path: InstructionPath,
    pub candidates: Vec<ObjectRef>}
