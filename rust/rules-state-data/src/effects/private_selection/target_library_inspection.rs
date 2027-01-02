//! Extracted pure data types from `rules-runtime/src/game/effects/private_selection/target_library_inspection.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use crate::artifacts::Catalog;
use crate::artifacts::instruction::{Operation, TargetLibraryInspectionMode};
use crate::artifacts::instruction_path::InstructionPath;
use crate::events::{
    self, ZoneChoice, ZoneOptions, ZoneProposal, ZoneSelection};
use crate::scheduler::StackEntry;
use crate::state::{ObjectId, ObjectRef, PrivateDomain, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetLibraryInspectionRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    pub source: Option<ObjectRef>,
    pub actor: SeatId,
    pub owner: SeatId,
    pub count: u16,
    pub mode: TargetLibraryInspectionMode,
    pub opponent_only: bool,
    pub domain: PrivateDomain}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetLibraryInspectionMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub owner: SeatId,
    pub objects: Vec<ObjectRef>,
    pub continuation: events::ZoneContinuation}
