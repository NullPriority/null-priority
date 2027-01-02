//! Extracted pure data types from `rules-runtime/src/game/effects/creature_type.rs`.

use crate::artifacts::{Catalog, CreatureTypeChoiceEffect, Operation};
use crate::artifacts::instruction_path::InstructionPath;
use crate::scheduler::{StackEntry};
use crate::state::{SeatId, StackId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub answered: Vec<(SeatId, String)>}

pub enum Step {
    Next(Request),
    Apply(Vec<(SeatId, String)>)}
