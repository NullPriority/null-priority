//! Extracted pure data types from `rules-runtime/src/game/effects/counter_placement.rs`.

use crate::state::Zone;
use std::collections::BTreeSet;
use crate::{
    artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef},
    events::{self},
    scheduler::StackEntry,
    state::{PlayerCounterName, PlayerCounterTransition, State},
    wire::Error};
use crate::state::{ObjectRef as CounterObject, SeatId as CounterActor};
use crate::wire::{ChoiceSlot, ChoiceValue, Selection};

#[derive(Clone, Debug, Eq, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterRemovalChoice {
    pub actor: CounterActor,
    pub subject: CounterObject,
    pub up_to_three: bool,
    pub available: Vec<(CounterKind, u32)>}
