//! Extracted pure data types from `rules-runtime/src/game/effects/search_partition.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::library::{LibraryInstruction, RevealedSearchPartition};
use crate::artifacts::{Catalog, Operation, RecipientRef};
use crate::events::{
    self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry};
use crate::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use super::private_selection::{self, PrivateOperand};
use super::{
    PendingInstruction, library};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Presentation {
    Search,
    SearchExactPair,
    ChooseForHand,
    ChooseForGraveyard,
    OrderGraveyard}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Revealed {
    pub domain: PrivateDomain,
    pub selected: Vec<ObjectRef>,
    pub approval: NativeDecisionReceipt,
    pub event: EventId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Partitioned {
    pub revealed: Revealed,
    pub chosen: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approval: Option<NativeDecisionReceipt>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Phase {
    Offer,
    Search {
        domain: PrivateDomain},
    ChooseOpponent {
        revealed: Revealed},
    Partition {
        revealed: Revealed},
    Order {
        cards: Partitioned},
    Move {
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        approval: Option<NativeDecisionReceipt>,
        movement: ZoneContinuation}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub stack: StackId,
    pub path: InstructionPath,
    pub owner: SeatId,
    pub opponent: SeatId,
    pub partition: RevealedSearchPartition,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub search_approval: Option<NativeDecisionReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub opponent_event: Option<EventId>,
    pub phase: Phase}
