//! Extracted pure data types from `rules-runtime/src/game/effects/library.rs`.

use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::library::{BasicLandDestination, LibraryInstruction, MillFollowup, MillPlayer};
use crate::artifacts::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibrarySelection};
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::{
    CardType, Catalog, CounterKind, ObjectPredicate, Operation, RecipientRef, TargetRequirement};
use crate::events::{
    self, LibraryActionKind,
    ZoneArrival, ZoneProposal};
use crate::scheduler::{StackEntry};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryRequest {
    pub stack: StackId,
    pub actor: SeatId,
    pub path: InstructionPath,
    pub instruction: LibraryInstruction,
    pub inspected: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subject: Option<ObjectRef>}
