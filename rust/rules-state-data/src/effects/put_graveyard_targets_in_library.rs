//! Extracted pure data types from `rules-runtime/src/game/effects/put_graveyard_targets_in_library.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::{
    PendingInstruction, zone_results};
use crate::artifacts::Catalog;
use crate::artifacts::instruction::GraveyardTargetScope;
use crate::artifacts::instruction_path::InstructionPath;
use crate::events::{self, LibraryPlacement, ZoneOptions, ZoneProposal};
use crate::scheduler::StackEntry;
use crate::state::{LibraryPosition, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PutGraveyardTargetsInLibraryChoice {
    pub actor: SeatId,
    pub position: LibraryPosition,
    pub scope: GraveyardTargetScope,
    pub candidates: Vec<ObjectRef>}
