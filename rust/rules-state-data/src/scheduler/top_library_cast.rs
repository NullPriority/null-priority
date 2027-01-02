//! Extracted pure data types from `rules-runtime/src/game/scheduler/top_library_cast.rs`.

pub mod exile;

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind,
    child_cast::{self, ChildAuthority}};
use crate::actions::{self};
use crate::artifacts::{Catalog, Operation, instruction::TopLibraryCast};
use crate::events::{self, EventId, EventKind, ExileFace};
use crate::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Window {
    pub parent: StackId,
    pub announcement: EventId,
    pub exposure: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exiling: Option<exile::Exiling>}
