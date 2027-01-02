//! Extracted pure data types from `rules-runtime/src/game/effects/discard_hands.rs`.

pub mod optional;

use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{Catalog, Operation, RecipientRef};
use crate::events::{
    self, EventKind, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection};
use crate::scheduler::{self, StackEntry};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardHandsMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub order: Vec<SeatId>,
    pub owners: Vec<SeatId>,
    pub objects: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub draw_offset: Option<i32>,
    pub continuation: ZoneContinuation}
