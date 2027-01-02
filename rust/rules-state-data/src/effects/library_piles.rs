//! Extracted pure data types from `rules-runtime/src/game/effects/library_piles.rs`.

use serde::{Deserialize, Serialize};
use super::{
    PendingInstruction};
use crate::{
    artifacts::{Catalog, InstructionPath, Operation},
    events::{self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProposal},
    scheduler::{self, LibraryPileReply, SchedulerEvent, StackEntry},
    state::{ObjectRef, SeatId, StackId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PileRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    pub reveal: EventId,
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub movement: Option<ZoneContinuation>}

pub enum Round {
    Opponent,
    Divide {
        opponent: SeatId},
    Take {
        opponent: SeatId,
        first: Vec<ObjectRef>},
    Move {
        first: Vec<ObjectRef>,
        take_first: bool}}

pub struct Window {
    pub owner: SeatId,
    pub opponent_divides: bool,
    pub opponents: Vec<SeatId>,
    pub revealed: Vec<ObjectRef>,
    pub round: Round}
