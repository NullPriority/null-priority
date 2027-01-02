//! Extracted pure data types from `rules-runtime/src/game/scheduler/mana_retention.rs`.

use std::collections::BTreeMap;
use serde::{Deserialize, Serialize};
use super::{SchedulerEvent};
use super::types::AfterChecks;
use crate::{
    artifacts::{AbilityId, AbilityKind, Catalog, ManaColor},
    events::{self, EventKind},
    layers,
    state::{ManaClearBoundary, ObjectRef, SeatId, State},
    wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection}};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Resume {
    Advance,
    Cleanup}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundaryChoice {
    pub resume: Resume,
    pub chosen: Vec<(SeatId, ManaColor)>}
