//! Extracted pure data types from `rules-runtime/src/game/effects/basic_land_type.rs`.

use crate::artifacts::entry::BasicLandType;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{Catalog, Operation};
use crate::scheduler::StackEntry;
use crate::state::{SeatId, StackId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId}
