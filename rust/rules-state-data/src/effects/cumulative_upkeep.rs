//! Extracted pure data types from `rules-runtime/src/game/effects/cumulative_upkeep.rs`.

pub mod units;

use std::collections::BTreeMap;
use super::{
    PendingInstruction, optional};
use crate::actions::{self, ResolutionManaRequest};
use crate::artifacts::{Catalog, CounterKind, ManaColor, ManaCost, Operation, RecipientRef};
use crate::artifacts::instruction::OptionalPaymentCost;
use crate::artifacts::instruction_path::InstructionPath;
use crate::wire::ChoiceSlot;
use super::optional_payment::{OptionalPaymentRequest};
use crate::events::{
    self, EventError, EventKind, TriggerContext, ZoneOptions, ZoneProposal};
use crate::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::state::{ObjectRef, State, Zone};
use crate::wire::{Error, Selection};

#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectRequest {
    pub request: OptionalPaymentRequest,
    pub source: ObjectRef,
    pub age: u32}

#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeRequest {
    pub stack: crate::state::StackId,
    pub actor: crate::state::SeatId,
    pub source: ObjectRef,
    pub age: u32,
    pub price: u32}

#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRequest {
    pub stack: crate::state::StackId,
    pub actor: crate::state::SeatId,
    pub source: ObjectRef,
    pub age: u32,
    pub color: crate::artifacts::ManaColor}
