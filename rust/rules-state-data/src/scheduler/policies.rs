//! Extracted pure data types from `rules-runtime/src/game/scheduler/policies.rs`.

use super::types::{PendingKind, SchedulerEvent, StackEntry};
use super::yield_lifetime::{self, PriorityOpportunityFacts};
use crate::artifacts::{AbilityKind, ActivationResult, Catalog};
use crate::events::{self, EventId, EventKind};
use crate::state::{SeatId, StackId, State};
use crate::wire::{
    Action, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, OfferId, Selection};
use np_game_state::priority::window::{
    self, Disposition, HoldSettings, HoldStop, ManualMain, NextTurn, OfferFact, OfferMeaning,
    PassTurn, SeatStops, WindowBoundary, WindowFacts, WindowPolicies, WindowRules, YieldInput};
use np_game_state::priority::yield_policy::{
    ChangeEpochs, ControlScope, OpenGrant, Step, TurnClock, WindowTime, YieldConsent, YieldExpiry,
    YieldMode, YieldWindow};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityHoldView {
    pub preserve_empty: bool,
    pub steps: Vec<HoldStop>,
    pub seat_steps: Vec<SeatStops<SeatId>>,
    pub resume_turn_after: Option<u64>,
    pub concede_on_return: bool}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityEdit {
    pub expected_policy_revision: u64,
    pub request_id: String,
    pub holds: PriorityHoldView}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityBoundary {
    pub state_revision: u64,
    pub turn_sequence: u64,
    pub decision_id: Option<DecisionId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityStatus {
    pub enabled: bool,
    pub seat: SeatId,
    pub policy_revision: u64,
    pub request_id: Option<String>,
    pub applies_after: PriorityBoundary,
    pub holds: Option<PriorityHoldView>,
    pub auto_pass_empty: bool,
    pub manual_active_main: bool}

pub type PriorityEditReceipt = PriorityStatus;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferKey {
    pub action: Action,
    pub choices: Vec<ChoiceSlot>}

impl From<&Offer> for OfferKey {
    fn from(offer: &Offer) -> Self {
        Self {
            action: offer.action.clone(),
            choices: offer.choices.clone(),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StackKey {
    pub id: StackId,
    pub object: super::types::StackObject}

pub type Consent = YieldConsent<SeatId, DecisionId, Vec<OfferKey>, Vec<StackKey>>;

pub type Holds = HoldSettings<SeatId, OfferKey>;

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct SeatControls {
    pub holds: Option<Holds>,
    pub accepted: Option<(PriorityEdit, PriorityEditReceipt)>,
    #[serde(skip_serializing_if = "zero_revision")]
    pub revision_floor: u64,
    pub yielded: Option<Consent>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub yield_acceptance: Option<EventId>,
    pub draws: u64,
    pub action_changes: u64}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct PriorityControls {
    pub opportunity_sequence: u64,
    pub stack_epoch: u64,
    pub public_epoch: u64,
    pub last_event: EventId,
    pub seats: BTreeMap<SeatId, SeatControls>}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PriorityWindowOutcome {
    Issued,
    AutoEmpty,
    Yield,
    Waiver,
    Concede}

pub fn zero_revision(value: &u64) -> bool {
    *value == 0
}
