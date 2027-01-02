//! Extracted pure data types from `rules-runtime/src/game/effects/committed_sacrifice.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use crate::artifacts::instruction::ManaRetention;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::private_selection::{
    CommittedSacrificeSpec, SacrificeDomain, SacrificeFollowup};
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::{CardType, Catalog, Operation, RecipientRef};
use crate::events::{
    self, DamageContinuation, DamageProposal, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::layers::{self, CharacteristicFacts};
use crate::scheduler::{self, NativeDecisionReceipt, StackEntry};
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeSeatChoice {
    pub seat: SeatId,
    pub selected: Vec<ObjectRef>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeChoice {
    pub stack: StackId,
    pub path: InstructionPath,
    pub spec: CommittedSacrificeSpec,
    pub order: Vec<SeatId>,
    pub cursor: usize,
    pub active: SeatId,
    pub chosen: Vec<SacrificeSeatChoice>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeMove {
    pub request: SacrificeChoice,
    pub continuation: ZoneContinuation}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FollowupChoiceKind {
    SearchLandsTapped,
    SearchCreatureByManaValue,
    ReturnCreatures { exact_count: bool },
    ReturnOtherPermanent { to_hand: bool },
    PutHandCards { maximum: u16 }}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FollowupChoice {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub kind: FollowupChoiceKind,
    pub sacrificed_count: u32,
    pub excluded_graveyard: Vec<ObjectRef>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FollowupMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub shuffle_after: bool,
    pub proposals: Vec<ZoneProposal>,
    pub options: ZoneOptions,
    pub continuation: ZoneContinuation}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FollowupDrawMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub actor: SeatId,
    pub total: u32,
    pub drawn_so_far: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power_source: Option<ObjectRef>,
    pub then_put_hand_max: Option<u16>,
    pub continuation: ZoneContinuation}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FollowupDamageMove {
    pub stack: StackId,
    pub path: InstructionPath,
    pub continuation: DamageContinuation}

/// All suspendable phases of `Operation::CommittedSacrifice`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "phase", rename_all = "snake_case", deny_unknown_fields)]
pub enum CommittedSacrificePending {
    AwaitingSacrifice(SacrificeChoice),
    AwaitingSacrificeMove(SacrificeMove),
    AwaitingFollowup(FollowupChoice),
    AwaitingFollowupMove(FollowupMove),
    AwaitingDrawMove(FollowupDrawMove),
    AwaitingDamageMove(FollowupDamageMove)}
