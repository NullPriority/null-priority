//! Extracted pure data types from `rules-runtime/src/game/effects/private_selection/hand_inspection.rs`.

use crate::artifacts::instruction::{HandInspectionAction, HandVisibility};

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::object_predicate::{
    ObjectPredicate, ObjectStateFacts, PredicateMatchContext, PredicateSubject};
use crate::artifacts::{CardType, Catalog, ManaCost};
use crate::combat::{self, CombatEvent};
use crate::events::{
    self, EventId, EventKind, ExileFace, TriggerContext, ZoneArrival,
    ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection};
use crate::layers;
use crate::scheduler::StackEntry;
use crate::state::{
    ExileLinkLifetime, ObjectKind, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
pub use np_card_program::permission_spec::HandCardFilter;

/// Stage of a held [`HandInspectionRequest`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionStage {
    /// `RevealSelectedThree` Stage 1: `target_owner` selects
    /// `min = max = min(3, hand.len())` unique cards from own hand to reveal.
    TargetSelectsReveal,
    /// Single-stage or `RevealSelectedThree` Stage 2: `controller` selects one
    /// matching card from the revealed hand or revealed subset.
    ChooseFromRevealed}

/// Serializable record of one card exposed by a hand reveal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RevealedHandCard {
    pub object: ObjectRef,
    pub definition: String,
    pub owner: SeatId}

/// Hidden-info-safe snapshot of a revealed hand.
///
/// Card identities are only accessible through [`RevealedHand::cards_for_viewer`],
/// which enforces `ErrorCode::ForeignPilot` for any unauthorized seat when
/// `public` is `false`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RevealedHand {
    pub target_owner: SeatId,
    pub authorized_viewer: SeatId,
    pub public: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub subset_only: bool,
    pub source: Option<ObjectRef>,
    pub cards: Vec<RevealedHandCard>}

/// Unified held decision request for single-stage and `RevealSelectedThree`
/// hand inspection (§3F), using [`ObjectPredicate`] instead of
/// [`HandCardFilter`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionRequest {
    pub stack: StackId,
    pub path: InstructionPath,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub actor: SeatId,
    pub target_owner: SeatId,
    pub visibility: HandVisibility,
    pub action: HandInspectionAction,
    pub stage: HandInspectionStage,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub predicate: Option<ObjectPredicate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub optional_owner_play_tax: Option<u16>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub subset_only: bool,
    pub revealed: RevealedHand,
    pub eligible: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub verse_limit: Option<u16>}

/// Held zone-change continuation for a hand `Discard`, `DiscardAll`, or
/// untethered `Exile` awaiting a replacement choice (§3F).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub controller: SeatId,
    pub target_owner: SeatId,
    pub action: HandInspectionAction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub optional_owner_play_tax: Option<u16>,
    pub objects: Vec<ObjectRef>,
    pub continuation: ZoneContinuation}
