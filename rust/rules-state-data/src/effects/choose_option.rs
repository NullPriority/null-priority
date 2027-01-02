//! Extracted pure data types from `rules-runtime/src/game/effects/choose_option.rs`.

use crate::wire::Target;
use crate::artifacts::instruction::Operation;
use crate::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::artifacts::Catalog;
use crate::scheduler::StackEntry;
use crate::state::{SeatId, StackId, State};
use crate::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection};
use serde::{Deserialize, Serialize};

/// Held prompt state for `Operation::ChooseOption`.
///
/// Option branches stay immutable inside `catalog` at `path`; this continuation
/// carries only the authenticated stack anchor, instruction path, and actor.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub offered: Option<ChoiceSlot>}
