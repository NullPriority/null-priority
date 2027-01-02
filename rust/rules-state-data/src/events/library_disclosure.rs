//! Extracted pure data types from `rules-runtime/src/game/events/library_disclosure.rs`.

use super::{EventError, EventId, EventKind, ZoneArrival};
use crate::artifacts::CardId;
use crate::state::{ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryRevealReceipt {
    pub event: EventId,
    pub owner: SeatId,
    pub object: ObjectRef,
    pub card: CardId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFace {
    pub object: ObjectRef,
    pub definition: CardId}
