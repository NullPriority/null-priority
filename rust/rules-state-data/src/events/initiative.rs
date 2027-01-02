//! Extracted pure data types from `rules-runtime/src/game/events/initiative.rs`.

use super::{
    DamageTarget, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec};
use crate::artifacts::{
    AbilityKind, Catalog, InstructionPath, Operation, TriggerEvent, instruction_path};
use crate::combat::CombatEvent;
use crate::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::state::{SeatId, StackId, State};
use crate::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum InitiativeOrigin {
    Resolution {
        stack: StackId,
        path: InstructionPath},
    Departure {
        active: SeatId}}
