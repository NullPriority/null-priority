//! Extracted pure data types from `rules-runtime/src/game/effects/proliferate.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use crate::{
    artifacts::{Catalog, CounterKind},
    events::{self},
    scheduler::StackEntry,
    state::{ObjectRef, PlayerCounterTransition, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateChoice {
    pub actor: SeatId,
    pub permanents: Vec<ObjectRef>,
    pub players: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub phase_selection: bool}
