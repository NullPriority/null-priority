//! Extracted pure data types from `rules-runtime/src/game/scheduler/copied_choices.rs`.

use super::{ProgramRef, SchedulerEvent, StackEntry, StackKind};
use crate::artifacts::action_targets::{DamageShare, DeclaredTargetGroup};
use crate::artifacts::cost::ModeId;
use crate::artifacts::Catalog;
use crate::events::{self, Event, EventId, EventKind, ZoneArrival};
use crate::state::{ObjectKind, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GiftPromise { Declined, Promised(SeatId) }

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Choices {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gift: Option<GiftPromise>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub modes: Vec<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub groups: Vec<DeclaredTargetGroup>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub shares: Vec<DamageShare>}
