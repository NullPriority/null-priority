//! Extracted pure data types from `rules-runtime/src/game/effects/zone_results.rs`.

use crate::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath};
use crate::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::artifacts::{
    CardType, Catalog, ObjectPredicate, Operation, RecipientRef, TargetRequirement};
use crate::events::{self, QuantityDemand, ZoneArrival, ZoneProposal};
use crate::scheduler::StackEntry;
use crate::state::{
    AttachmentTarget, ExileDesignationKind, ExileLinkLifetime, LibraryPosition, ObjectRef, SeatId,
    State, Zone};
use crate::wire::{Error, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// Resumable state for `Operation::RecycleGraveyardsIntoLibraries` when a
/// CR 903.9b `CommanderDestination` replacement choice pauses its batch.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsContinuation {
    pub ordered_seats: Vec<SeatId>,
    pub placement: crate::artifacts::instruction::RecycleLibraryPlacement,
    pub continuation: events::ZoneContinuation}
