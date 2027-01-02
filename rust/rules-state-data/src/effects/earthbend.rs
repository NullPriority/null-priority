//! Extracted pure data types from `rules-runtime/src/game/effects/earthbend.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use crate::artifacts::Catalog;
use crate::artifacts::quantity::AmountExpr;
use crate::events::{
    self, EventId, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::layers;
use crate::scheduler::StackEntry;
use crate::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};

/// Incarnation-scoped return mark registered by Earthbend (CR 701.66a).
///
/// While `return_zone` is `None`, `object` is the live earthbent land on the
/// battlefield. When that incarnation dies (`Zone::Graveyard`) or is exiled
/// (`Zone::Exile`), `record_zone_arrivals` advances `object` to the new arrived
/// incarnation and sets `return_zone = Some(destination)`. `reconcile_earthbend_returns`
/// then returns that card tapped under `owner`'s control and drains the mark.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EarthbendReturnMark {
    pub object: ObjectRef,
    pub owner: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub return_zone: Option<Zone>}
