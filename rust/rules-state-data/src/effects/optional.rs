//! Extracted pure data types from `rules-runtime/src/game/effects/optional.rs`.

use crate::actions::{self, ResolutionManaRequest};
use crate::artifacts::instruction::Operation;
use crate::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::artifacts::recipient::OptionalControlled;
use crate::artifacts::{Catalog, ManaCost, RecipientRef};
use crate::events;
use crate::scheduler::StackEntry;
use crate::state::{ManaPool, SeatId, StackId, State};
use crate::wire::{ChoiceSlot, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

/// Held prompt state for `Operation::OfferOptionalManaPayment`.
/// Anchors the exact `InstructionPath` and resolution mana request across suspend/resume.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalManaRequest {
    pub request: ResolutionManaRequest,
    pub path: InstructionPath}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalRequest {
    pub stack: StackId,
    pub parent: usize,
    pub actor: SeatId}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalBranch {
    pub request: OptionalRequest,
    pub next_child: usize}
