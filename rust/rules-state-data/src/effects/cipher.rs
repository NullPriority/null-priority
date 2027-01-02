//! Extracted pure data types from `rules-runtime/src/game/effects/cipher.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::{CardType, Catalog, InstructionPath, Operation};
use crate::events::{
    self, DepartureReceipt, EventId, EventKind, ZoneArrival, ZoneContinuation,
    ZoneOptions, ZoneProposal};
use crate::scheduler::{self, NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use crate::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, TriggerEvent};
use crate::events::{DamageTarget, EventError, Trigger, TriggerContext};
use crate::scheduler::child_cast::{self, ChildAuthority};
use crate::state::{ExileLink, ExileLinkLifetime, ObjectKind, StackId};
use crate::wire::{Action, Offer, OfferId};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EncodeRequest {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub candidates: Vec<ObjectRef>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EncodeMove {
    pub continuation: ZoneContinuation,
    pub host: ObjectRef,
    pub grant: NativeDecisionReceipt}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopyRequest {
    pub actor: SeatId,
    pub damage: EventId,
    pub link: ExileLink}
