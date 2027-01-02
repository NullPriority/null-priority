//! Extracted pure data types from `rules-runtime/src/game/events/event_time_index.rs`.

use super::{Event, EventError, EventId, EventKind};
use crate::scheduler::{SchedulerEvent, Step};
use crate::state::{SeatId, State};
use serde::{Deserialize, Serialize};
pub use np_card_program::event_spec::EventTimePhase;

/// Phase is derived from the authoritative native step on read, so a
/// snapshot cannot carry mutually inconsistent phase and step values.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimeKey {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub step: Step,
    pub step_occurrence: u64}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventTimeVersion {
    V1}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimeSegment {
    pub first: EventId,
    pub time: TimeKey}

/// One row per changed tuple, rather than one repeated timestamp per event.
/// An absent optional index preserves the previous snapshot and event wire.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventTimeIndex {
    pub version: EventTimeVersion,
    pub segments: Vec<TimeSegment>}
