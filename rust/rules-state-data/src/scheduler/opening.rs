//! Extracted pure data types from `rules-runtime/src/game/scheduler/opening.rs`.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use super::{MulliganBottomTiming, SchedulerEvent, Step};
use crate::artifacts::{
    AbilityKind, ActivationResult, CardType, Catalog, LibraryInstruction, ManaOutput, Operation,
    private_selection::LibrarySelection};
use crate::events::{self, EventKind};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Viewer};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BottomReply {
    pub actor: SeatId,
    pub objects: Vec<ObjectRef>}

/// Simultaneous redrawers keep their exact choices until everyone answers.
/// A keeper's own bottom request suspends the current declaration.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BottomCohort {
    pub actors: Vec<SeatId>,
    pub responses: Vec<BottomReply>}
