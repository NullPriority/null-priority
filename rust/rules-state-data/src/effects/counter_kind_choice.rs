//! Extracted pure data types from `rules-runtime/src/game/effects/counter_kind_choice.rs`.

use crate::artifacts::{Catalog, CounterKind};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Rule {
    #[default]
    Each,
    One,
    OptionalTime}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterKindChoice {
    pub actor: SeatId,
    pub target: ObjectRef,
    pub kinds: Vec<CounterKind>,
    #[serde(default, skip_serializing_if = "Rule::is_each")]
    pub rule: Rule}

impl Rule {
    pub fn is_each(&self) -> bool { *self == Self::Each }
}
