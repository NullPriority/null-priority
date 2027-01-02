//! Extracted pure data types from `rules-runtime/src/game/effects/draws.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::{Catalog, Operation};
use crate::artifacts::instruction_path::InstructionPath;
use crate::events::{
    self, EventId, EventKind, ZoneContinuation};
use crate::scheduler::{self, StackEntry};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawAttempt {
    pub previous: ObjectRef,
    pub arrival: ObjectRef,
    pub movement: EventId,
    pub drawn: Option<EventId>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawHold {
    pub seat: SeatId,
    pub total: u32,
    pub committed: Vec<DrawAttempt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub movement: Option<ZoneContinuation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub miracle: Option<scheduler::miracle::Reveal>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub remaining: Vec<(SeatId, u32)>}
