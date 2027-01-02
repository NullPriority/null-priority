//! Extracted pure data types from `rules-runtime/src/game/effects/copy_retarget.rs`.

use crate::actions::{self};
use crate::artifacts::{Catalog, TargetRequirement};
use crate::artifacts::instruction::{Operation, StackCopySource, StackCopyTargetMode};
use crate::scheduler::{self, StackEntry, StackKind};
use crate::state::{SeatId, StackId, State};
use crate::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Held prompt state for `Operation::CopyStackItem` with `StackCopyTargetMode::Retarget`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopyRetargetRequest {
    pub stack: StackId,
    pub actor: SeatId,
    pub original: StackId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub change_from: Option<Target>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub any_stack_item: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub rewrite_original: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_directed: Option<bool>}
