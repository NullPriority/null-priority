//! Extracted pure data types from `rules-runtime/src/game/effects/choose_untap_lands.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use crate::{
    artifacts::{CardType, Catalog, UntapLandsControllerScope},
    events,
    layers,
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseUntapLandsChoice {
    pub actor: SeatId,
    pub maximum: u32,
    pub controller_scope: UntapLandsControllerScope,
    pub candidates: Vec<ObjectRef>}
