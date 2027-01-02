//! Extracted pure data types from `rules-runtime/src/game/scheduler/miracle.rs`.

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, Step, child_cast::{self, ChildAuthority, ChildMana}};
use crate::artifacts::{AbilityDefinition, AbilityKind, CardLayout, CastPermission, Catalog};
use crate::events::{
    self, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection, Viewer};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Reveal {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub draw: EventId}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnReveal {
    pub request: Reveal,
    pub beginning: EventId,
    pub remaining: u32}

pub fn zero_u32(amount: &u32) -> bool {
    *amount == 0
}
