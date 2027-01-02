//! Extracted pure data types from `rules-runtime/src/game/events/event_context.rs`.

use super::{Event, EventError, EventId, EventKind};
use crate::combat::CombatEvent;
use crate::sba::SbaEvent;
use crate::scheduler::SchedulerEvent;
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use super::DamageTarget;
use serde::{Deserialize, Serialize};

/// Emission-time roles carried only when zone facts omit the participant.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChangeParticipants {
    pub owner: SeatId,
    pub controller: SeatId}
