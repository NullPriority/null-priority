//! Extracted pure data types from `rules-runtime/src/game/effects/private_selection.rs`.

pub mod hand_inspection;
pub mod target_library_inspection;

use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::library::{
    LibraryInstruction, LibrarySelectionMax, RemainderOrder, VariableSelectedDestination,
    VariableSelectionPolicy};
use crate::artifacts::private_selection::{
    AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement,
    LandSearch,
    LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination, LibrarySearchRule,
    LibrarySelection};
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::{
    CardDefinition, CardType, Catalog, ManaColor, ObjectPredicate, Operation, RecipientRef};
use crate::scheduler::{StackEntry};
use crate::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum PrivateOperand {
    Library(LibrarySelection),
    Hand(HandSelection),
    SearchPartition(super::search_partition::Presentation),
    SearchDepartedName,
    VariableSelection {
        look_count: AmountExpr,
        minimum: u16,
        maximum: LibrarySelectionMax,
        predicate_groups: Vec<Vec<ObjectPredicate>>,
        selection_policy: VariableSelectionPolicy,
        selected_destination: VariableSelectedDestination,
        entry_tapped: bool,
        public_reveal: bool,
        selected_reveal: bool,
        remainder_destination: LibraryRestDestination,
        remainder_order: RemainderOrder}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrivateChoice {
    pub stack: StackId,
    pub path: InstructionPath,
    pub operand: PrivateOperand,
    pub domain: PrivateDomain,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resolved_max_count: Option<u16>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrivateMove {
    pub request: PrivateChoice,
    pub selected: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub bottom_order: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approval: Option<crate::scheduler::NativeDecisionReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub search_placement: Option<crate::events::EventId>,
    pub continuation: crate::events::ZoneContinuation}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapSeatChoice {
    pub seat: SeatId,
    pub selected: Vec<ObjectRef>}

/// Simultaneous / APNAP per-player selection state (CR 101.4).
///
/// Choices are gathered strictly in live APNAP order. When choices are hidden,
/// no seat's selection is mutated, published, or exposed to another viewer
/// until every participating seat has submitted; all resulting zone moves then
/// commit simultaneously in a single event batch.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapChoice {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana: Option<crate::actions::ResolutionManaRequest>,
    pub stack: StackId,
    pub path: InstructionPath,
    pub selection: ApnapSelection,
    pub order: Vec<SeatId>,
    pub cursor: usize,
    pub active: SeatId,
    pub chosen: Vec<ApnapSeatChoice>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapMove {
    pub request: ApnapChoice,
    pub continuation: crate::events::ZoneContinuation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sacrifice_receipt: Option<crate::events::EventId>}
