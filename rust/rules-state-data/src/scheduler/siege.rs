//! Extracted pure data types from `rules-runtime/src/game/scheduler/siege.rs`.

use super::child_cast::{self, ChildAuthority};
use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, entry};
use crate::actions;
use crate::artifacts::Catalog;
use crate::events::{
    self, EventId, EventKind, TriggerContext, ZoneContinuation, ZoneOptions,
    ZoneProposal};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Decision {
    Exile {
        parent: StackId,
        zone: ZoneContinuation},
    Cast {
        parent: StackId,
        source: ObjectRef,
        arrival: EventId}}
