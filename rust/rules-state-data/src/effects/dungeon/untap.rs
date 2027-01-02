//! Extracted pure data types from `rules-runtime/src/game/effects/dungeon/untap.rs`.

use crate::artifacts::{
    AbilityKind, CardType, Catalog, TriggerEvent, trigger::PlayerRelation};
use crate::effects::{
    PendingInstruction};
use crate::events::{self};
use crate::scheduler::{StackEntry, Step};
use crate::state::{ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub actor: SeatId,
    pub candidates: Vec<ObjectRef>}
