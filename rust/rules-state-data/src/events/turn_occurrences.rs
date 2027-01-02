//! Extracted pure data types from `rules-runtime/src/game/events/turn_occurrences.rs`.

use super::{EventError, EventId, EventKind};
use crate::scheduler::{SchedulerEvent, Step};
use crate::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenTurnMark {
    pub turn_sequence: u64,
    pub event: EventId}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct TurnOccurrences {
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub created_tokens: BTreeMap<SeatId, TokenTurnMark>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub last_upkeeps: BTreeMap<SeatId, EventId>}

impl TurnOccurrences {
    pub fn is_empty(&self) -> bool {
        self.created_tokens.is_empty() && self.last_upkeeps.is_empty()
    }
}
