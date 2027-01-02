//! Extracted pure data types from `rules-runtime/src/game/layers/continuity.rs`.

use serde::{Deserialize, Serialize};
use super::modifiers::Duration;
use crate::state::{Card, ObjectRef, SeatId, State, StateError};
use crate::wire::{Error, ErrorCode};
pub use np_card_program::layer_spec::SourceContinuitySnapshot;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceContinuityHistory {
    pub control_epoch: u64,
    pub untap_epoch: u64,
    pub phase_epoch: u64,
    pub last_control_timestamp: u64,
    pub last_tap_timestamp: u64,
    pub last_phase_in_timestamp: u64}
