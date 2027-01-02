//! Extracted pure data types from `rules-runtime/src/game/effects/search_departed_name.rs`.

use serde::{Deserialize, Serialize};
use super::private_selection::{self, PrivateOperand};
use super::{
    PendingInstruction};
use crate::artifacts::{Catalog, InstructionPath, Operation};
use crate::events::{self, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub movement: Option<Movement>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Movement {
    pub selected: Vec<ObjectRef>,
    pub approval: NativeDecisionReceipt,
    pub continuation: ZoneContinuation}
