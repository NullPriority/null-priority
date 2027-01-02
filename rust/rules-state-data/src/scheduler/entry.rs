//! Extracted pure data types from `rules-runtime/src/game/scheduler/entry.rs`.

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackKind};
use crate::actions::{LandAnnouncement};
use crate::artifacts::{
    AbilityKind, CardDefinition, CardType, CastPermission, Catalog, Keyword, ManaColor,
    TopOfLibraryFilter};
use crate::events::{
    self, EventId, EventKind, ZoneChoice, ZoneChoiceKind, ZoneContinuation, ZoneProposal,
    ZoneSelection};
use crate::state::{ObjectRef, SeatId, SiegeMode, StackId, State, Zone};
use crate::wire::{
    Action, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum EntryResume {
    Land {
        announcement: LandAnnouncement,
        original_decision: DecisionId,
        accepted_revision: u64,
        land_plays_before: u32,
        intent: EventId},
    Spell {
        stack: StackId,
        source: ObjectRef,
        instruction: usize},
    TurnDraw {
        actor: SeatId,
        turn_sequence: u64,
        step_occurrence: u64,
        beginning: EventId,
        #[serde(default, skip_serializing_if = "super::miracle::zero_u32")]
        remaining: u32}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EntryFrame {
    pub resume: EntryResume,
    pub zone: ZoneContinuation}
