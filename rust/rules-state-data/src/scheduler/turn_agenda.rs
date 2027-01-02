//! Extracted pure data types from `rules-runtime/src/game/scheduler/turn_agenda.rs`.

use super::{Direction};
use crate::artifacts::{InstructionPath, instruction_path::MAX_CHILD_DEPTH};
use crate::events::EventId;
use crate::state::{ObjectRef, SeatId, StackId};
use crate::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub use np_game_types::turn::SkippableBoundary;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "id",
    deny_unknown_fields
)]
pub enum TurnEntryId {
    Normal(u64),
    Extra(u64)}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnGrantSource {
    pub stack: StackId,
    pub object: Option<ObjectRef>,
    pub instruction: InstructionPath}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnEntry {
    pub id: TurnEntryId,
    pub player: SeatId,
    pub created_sequence: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<TurnGrantSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub grant_event: Option<EventId>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnSkip {
    pub id: u64,
    pub remaining: u32}

/// Turn-scoped combat phase skip grant (Moment of Silence, False Peace,
/// Empty City Ruse) kept separate from `BoundarySkipEntry` so standalone
/// `BoundarySkipQueue` records stay unchanged.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScopedCombatSkip {
    pub id: u64,
    pub player: SeatId,
    pub scope: crate::artifacts::instruction::TurnSkipScope,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<TurnGrantSource>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnAgenda {
    pub initialization: EventId,
    pub current: TurnEntry,
    pub last_normal: SeatId,
    pub last_normal_event: EventId,
    pub next_normal: u64,
    pub next_extra: u64,
    pub next_skip: u64,
    pub reversals: u64,
    // Most recently granted extra turn lives at the end and is consumed first.
    pub extra: Vec<TurnEntry>,
    pub skips: BTreeMap<SeatId, TurnSkip>,
    #[serde(default, skip_serializing_if = "BoundarySkipQueue::is_pristine")]
    pub boundary_skips: BoundarySkipQueue,
    #[serde(default, skip_serializing_if = "super::types::is_zero_u64")]
    pub next_scoped_skip: u64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub scoped_combat_skips: Vec<ScopedCombatSkip>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundarySkipEntry {
    pub id: u64,
    pub player: SeatId,
    pub boundary: SkippableBoundary,
    pub remaining: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<TurnGrantSource>}

/// Standalone queue of scheduled step/phase/turn skips that preserves distinct
/// grants so competing skip effects require explicit ordering.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundarySkipQueue {
    #[serde(default, skip_serializing_if = "super::types::is_zero_u64")]
    pub next_id: u64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entries: Vec<BoundarySkipEntry>}

/// Delayed end-step or end-of-combat cleanup actions owned by the turn agenda
/// for Dash, Blitz, Warp, and created tokens with cleanup clauses.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayedCleanupKind {
    DashReturnToHand,
    BlitzSacrifice,
    WarpExile,
    TokenSacrificeAtEndStep,
    TokenExileAtEndStep,
    TokenExileAtEndOfCombat,
    TokenSacrificeAtEndOfCombat}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduledEndCleanupEntry {
    pub id: u64,
    pub object: ObjectRef,
    pub controller: SeatId,
    pub due_turn: u64,
    pub kind: DelayedCleanupKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<TurnGrantSource>}

/// Deterministic queue of pending Dash/Blitz/Warp/token-cleanup actions.
/// Entries drain in strict grant order and retire cleanly on player elimination.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduledEndCleanupQueue {
    #[serde(default, skip_serializing_if = "super::types::is_zero_u64")]
    pub next_id: u64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entries: Vec<ScheduledEndCleanupEntry>}

impl BoundarySkipQueue {
    pub fn is_pristine(&self) -> bool {
        self.next_id == 0 && self.entries.is_empty()
    }
}

impl ScheduledEndCleanupQueue {
    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }
}
