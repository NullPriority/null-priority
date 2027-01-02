//! Extracted pure data types from `rules-runtime/src/game/effects/reveal_colored_hand.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{
    tokens};
use crate::{
    artifacts::{CardType, Catalog, ColoredHandFollowup, ManaColor},
    events::{self, DamageProposal, DamageTarget, EventKind, ExileFace},
    layers::{self},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandChoice {
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color: Option<ManaColor>,
    pub followup: ColoredHandFollowup,
    pub candidates: Vec<ObjectRef>}
