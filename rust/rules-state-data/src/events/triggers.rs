//! Extracted pure data types from `rules-runtime/src/game/events/triggers.rs`.

use super::{DamageSource, EventError, EventId, EventKind, TriggerContext};
use crate::artifacts::{AbilityId, AbilityKind, CardId, Catalog, Operation};
use crate::effects::delayed::{DelayedTrigger};
use crate::state::{ObjectRef, SeatId, State};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, VecDeque};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct TriggerId(pub u64);

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerSpec {
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub card: CardId,
    pub ability: AbilityId}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trigger {
    pub id: TriggerId,
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub card: CardId,
    pub ability: AbilityId,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "TriggerContext::is_none")]
    pub context: TriggerContext,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery: Option<EventId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub reflexive_body: Vec<Operation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reflexive_paid_x: Option<u32>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub granted: bool}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerOrder {
    pub actor: SeatId,
    pub triggers: Vec<Trigger>}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerBatch {
    pub started: bool,
    pub triggers: Vec<Trigger>}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerState {
    pub last_trigger: u64,
    pub last_delay: u64,
    pub pending: VecDeque<TriggerBatch>,
    pub delayed: Vec<DelayedTrigger>}
