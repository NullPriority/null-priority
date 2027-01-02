//! Extracted pure data types from `rules-runtime/src/game/actions/colored_life.rs`.

use crate::artifacts::{AbilityId, AbilityKind, Catalog, CastCostModifier, ManaColor};
use crate::events::{self, EventError, EventId, EventKind};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Selection};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Authority {
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub color: ManaColor}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Payment {
    pub authority: Authority,
    pub debit: EventId}
