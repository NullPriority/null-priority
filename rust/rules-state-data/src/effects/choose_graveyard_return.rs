//! Extracted pure data types from `rules-runtime/src/game/effects/choose_graveyard_return.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{
    PendingInstruction};
use crate::artifacts::instruction::{
    ChooseGraveyardReturnSpec, GraveyardReturnActor, GraveyardReturnDestination};
use crate::artifacts::{CardType, Catalog};
use crate::events::{
    self, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::layers;
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

/// First step for `GraveyardReturnActor::ChosenOpponent`: the resolving
/// ability's controller chooses an opponent still in the game.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOpponentRequest {
    pub controller: SeatId,
    pub opponents: Vec<SeatId>,
    pub spec: ChooseGraveyardReturnSpec}

/// Held choice state for selecting card(s) from `owner`'s graveyard.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseGraveyardReturnRequest {
    pub owner: SeatId,
    pub battlefield_controller: SeatId,
    pub candidates: Vec<ObjectRef>,
    pub spec: ChooseGraveyardReturnSpec}
