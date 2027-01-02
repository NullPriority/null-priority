//! Extracted pure data types from `rules-runtime/src/game/scheduler/departed_turns.rs`.

use super::{SchedulerEvent, TurnEntryId};
use crate::events::{self, EventId, EventKind};
use crate::state::{SeatId, State};
use crate::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TurnDeparture {
    RetainedForExpiry,
    Retired {
        extra: Vec<TurnEntryId>,
        skip: Option<u64>}}
