//! Extracted pure data types from `rules-runtime/src/game/scheduler/phase_insertion.rs`.

use super::{SchedulerEvent, StackEntry, Step, TurnGrantSource};
use crate::artifacts::{Catalog, InstructionPath};
use crate::events::{self, EventId, EventKind};
use crate::state::{SeatId, State};
use crate::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseBoundary {
    pub actor: SeatId,
    pub turn: u64,
    pub occurrence: u64,
    pub step_event: EventId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BeginningGrant {
    pub source: TurnGrantSource,
    pub scheduled: EventId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BeginningInsertions {
    pub after_main: PhaseBoundary,
    pub pending: Vec<BeginningGrant>,
    pub active: Option<BeginningGrant>,
    pub last_boundary: u64}

/// Closed phase-insertion request recorded in `SchedulerEvent::ExtraCombatScheduled`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtraCombatScheduleKind {
    /// Insert one additional combat phase after the current step's phase.
    OneCombat,
    /// Insert one additional combat phase followed by an additional main phase
    /// after the current main phase.
    CombatAndMain,
    /// Insert two additional combat phases after the current main phase and
    /// untap all creatures that attacked this turn at the beginning of each
    /// combat phase for the remainder of the turn (Full Throttle).
    TwoCombatsUntapTurnAttackersEachCombat,
    /// After the first postcombat main phase this turn, insert one additional
    /// combat phase followed by one additional main phase, untapping all
    /// creatures that attacked this turn at the beginning of that combat
    /// (World at War).
    CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InsertedPhaseKind {
    Combat,
    PostcombatMain}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InsertedPhase {
    pub kind: InsertedPhaseKind,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub untap_turn_attackers: bool,
    pub scheduled: EventId}

/// Journal-backed agenda for inserted combat (and paired main) phases within
/// the current turn (CR 500.8, 505.1, 506.1).
///
/// `pending` is stored in LIFO order so `pop()` returns the next phase to run
/// (most recently scheduled phases run first per CR 500.8).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraCombatAgenda {
    pub turn: u64,
    pub actor: SeatId,
    pub anchor_step: Step,
    pub pending: Vec<InsertedPhase>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active: Option<InsertedPhase>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub return_to_regular_combat: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub untap_turn_attackers_each_combat: bool,
    #[serde(default, skip_serializing_if = "is_zero_u32")]
    pub pending_after_first_postcombat_main: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub after_first_postcombat_event: Option<EventId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub earlier_postcombat_events: Vec<EventId>}

pub const fn is_zero_u32(value: &u32) -> bool {
    *value == 0
}
