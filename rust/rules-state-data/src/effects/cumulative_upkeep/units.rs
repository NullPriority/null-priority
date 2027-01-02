//! Extracted pure data types from `rules-runtime/src/game/effects/cumulative_upkeep/units.rs`.

use super::*;
use crate::artifacts::{CardType, instruction::UpkeepUnitCost};
use crate::state::{SeatId, StackId};
use crate::wire::{ChoiceValue, ErrorCode, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub actor: SeatId,
    pub source: ObjectRef,
    pub age: u32,
    pub cost: UpkeepUnitCost,
}
