//! Extracted pure data types from `rules-runtime/src/game/effects/soulbond.rs`.

use crate::artifacts::Catalog;
use crate::events::{self, EventId};
use crate::layers::{self};
use crate::scheduler::StackEntry;
use crate::state::{ControlHistoryMode, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SoulbondRequest {
    pub controller: SeatId,
    pub cause: EventId,
    pub source: ObjectRef,
    pub candidates: Vec<ObjectRef>}
