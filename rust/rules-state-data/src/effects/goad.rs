//! Extracted pure data types from `rules-runtime/src/game/effects/goad.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use crate::{
    artifacts::Catalog,
    events::{self, EventId},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, StateError, Zone},
    wire::Error};

/// One active detain designation on a permanent incarnation.
/// Until `detainer`'s next turn (`turns_begun >= expires_at_turn`), the
/// permanent can't attack, can't block, and its activated abilities can't be
/// activated.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DetainDesignation {
    pub permanent: ObjectRef,
    pub detainer: SeatId,
    pub expires_at_turn: u64,
    pub created: Option<EventId>}
