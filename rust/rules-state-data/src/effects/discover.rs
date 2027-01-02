//! Extracted pure data types from `rules-runtime/src/game/effects/discover.rs`.

use super::{
    PendingInstruction};
use crate::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::{CardDefinition, CardLayout, CardType, Catalog, Operation};
use crate::events::{
    self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::layers;
use crate::scheduler::{self, SchedulerEvent, StackEntry, child_cast};
use crate::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverRequest {
    pub actor: SeatId,
    pub path: InstructionPath,
    pub max_mana_value: u32,
    pub scan: EventId,
    pub hit: ObjectRef,
    pub missed: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quote: Option<child_cast::ChildQuote>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub declaration: Option<Offer>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub other_declarations: Vec<Offer>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ordinary_declaration: bool}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Move {
    Shuffle {
        object: ObjectRef,
        owner: SeatId,
        limit: u32},
    Hand {
        scan: EventId},
    Bottom {
        scan: EventId}}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverMove {
    pub path: InstructionPath,
    pub step: Move,
    pub zone: ZoneContinuation}
