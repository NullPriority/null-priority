//! Extracted pure data types from `rules-runtime/src/game/actions/resolution_payment.rs`.

use crate::artifacts::action_targets::TargetGroupId;
use crate::artifacts::cost::CostSlotId;
use crate::artifacts::continuous::WardSacrificeScope;
use crate::artifacts::{CardType, Catalog, ManaColor, ManaCost, Operation, RecipientRef};
use crate::events::{
    DepartureCause, EventId, PaidDepartureKind, ZoneProposal};
use crate::scheduler::{StackEntry};
use crate::state::{ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Scheduler retains this only when the native interpreter reaches an authored
/// payment instruction. Restore verifies the exact current program cursor and
/// rederives the price from that instruction.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionManaRequest {
    pub resolving: StackId,
    pub payer: SeatId,
    pub price: ManaCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_spell: Option<StackId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub hybrid_wb: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub hybrid_colors: Option<[ManaColor; 2]>,
    #[serde(default, skip_serializing_if = "no_life_cost")]
    pub life_cost: u32}

/// Closed CR 702.21a Ward payment cost payload covering mana (including snow),
/// life payment, card discard, and permanent sacrifice.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum WardPaymentCost {
    Mana {
        mana: ManaCost,
        #[serde(default)]
        snow: u16},
    PayLife {
        amount: u32},
    Discard {
        count: u16},
    DiscardRandom,
    CollectEvidence { minimum: u16 },
    DiscardOrGeneric { generic: u16 },
    SacrificePermanent,
    Sacrifice { scope: WardSacrificeScope }}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WardPaymentRequest {
    pub resolving: StackId,
    pub target_spell: StackId,
    pub payer: SeatId,
    pub ward_source: ObjectRef,
    pub cost: WardPaymentCost}

pub fn no_life_cost(cost: &u32) -> bool {
    *cost == 0
}
