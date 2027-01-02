//! Extracted pure data types from `rules-runtime/src/game/effects/choose_mana.rs`.

use serde::{Deserialize, Serialize};
use crate::artifacts::{Catalog, ManaBundle};
use crate::events;
use crate::scheduler::StackEntry;
use crate::state::{SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseManaRequest {
    pub actor: SeatId,
    pub amount: u32,
    pub combination: bool,
    pub colors: [bool; 5],
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub optional: bool}
