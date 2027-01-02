//! Extracted pure data types from `rules-runtime/src/game/effects/discard_hands/optional.rs`.

use super::*;
use crate::artifacts::{TargetRequirement, instruction::OptionalHandRedrawPlan, quantity::TurnMetric};
use crate::events::{DamageProposal, DamageTarget, EventId};
use crate::wire::{ChoiceSlot, ChoiceValue, ErrorCode, Selection};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId}

pub struct Choices {
    pub order: Vec<SeatId>,
    pub accepted: Vec<SeatId>,
    pub answered: usize,
    pub last: Option<EventId>}
