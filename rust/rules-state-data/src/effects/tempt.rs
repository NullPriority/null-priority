//! Extracted pure data types from `rules-runtime/src/game/effects/tempt.rs`.

use crate::artifacts::{CardType, Catalog};
use crate::layers;
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

/// Per-player Ring temptation emblem state (CR 701.52).
///
/// Intended to be stored as `#[serde(default, skip_serializing_if = "Option::is_none")] pub ring_state: Option<RingState>`
/// on `state::Player` (or in `DesignationState` keyed by `SeatId`).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RingState {
    pub temptation_count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bearer: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bearer_control_since: Option<u64>}

/// Serialized pending choice for choosing a Ring-bearer during resolution of
/// `Operation::TemptWithTheRing`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RingBearerRequest {
    pub controller: SeatId,
    pub temptation_count: u32,
    pub candidates: Vec<(ObjectRef, u64)>}
