//! Extracted pure data types from `rules-runtime/src/game/effects/gain_control.rs`.

use std::collections::{BTreeMap, BTreeSet};
use crate::layers::modifiers::Duration;
use serde::{Deserialize, Serialize};
use super::{invalid_artifact};
use crate::artifacts::continuous::{
    ControlChange, QualifiedContinuousModifier, RecipientBinding};
use crate::artifacts::instruction::{ControlTarget, EventCounterBinding, ExchangePermanentRef};
use crate::artifacts::{AbilityKind, CardLayout, Catalog, ObjectPredicate, RecipientRef};
use crate::combat;
use crate::events::{self, EventId};
use crate::layers::{
    self, SourceContinuitySnapshot};
use crate::scheduler::StackEntry;
use crate::state::{
    AttachmentTarget, Card, ControlHistoryMode, FaceState, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};

/// One Layer 2 control-effect entry persisted in `State::control_effects`.
///
/// - `timestamp == 0`: immutable initial-custody origin baseline (CR 800.4a).
/// - `timestamp > 0`: CR 613.7 acquisition timestamp from `State::next_timestamp()`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ControlEffect {
    pub target: ObjectRef,
    pub controller: SeatId,
    pub timestamp: u64,
    pub applied_turn: u64,
    pub duration: Duration,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_source: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_controller: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_snapshot: Option<SourceContinuitySnapshot>}
