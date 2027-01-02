//! Extracted pure data types from `rules-runtime/src/game/effects/designations.rs`.

use std::collections::BTreeMap;
use crate::artifacts::{CardId, CardType, Catalog};
use crate::events::EventId;
use crate::scheduler::StackEntry;
use crate::state::{ObjectKind, ObjectRef, SeatId, State, StateError, Zone};
use crate::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};

/// CR 730: Global day/night game designation.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DayNightDesignation {
    Day,
    Night}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DesignationState {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub monarch: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub day_night: Option<DayNightDesignation>}
