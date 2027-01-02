//! Extracted pure data types from `rules-runtime/src/game/scheduler/top_library_cast/exile.rs`.

use super::{
    Catalog, Error, EventId, EventKind, ExileFace, NativeDecisionReceipt, ObjectRef,
    Offer, OfferId, SchedulerEvent, SeatId, Selection, StackEntry, State,
    TopLibraryCast, Window, Zone, events};
use crate::artifacts::CardType;
use crate::events::{ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{entry};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Exiling {
    pub owners: Vec<SeatId>,
    pub zone: ZoneContinuation}
