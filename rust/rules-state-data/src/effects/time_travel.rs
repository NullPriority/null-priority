//! Extracted pure data types from `rules-runtime/src/game/effects/time_travel.rs`.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use crate::artifacts::{Catalog, CounterKind};
use crate::events::{self};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimeTravelChoice {
    pub actor: SeatId,
    pub subjects: Vec<ObjectRef>}
