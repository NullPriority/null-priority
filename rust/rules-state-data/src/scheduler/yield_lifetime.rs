//! Extracted pure data types from `rules-runtime/src/game/scheduler/yield_lifetime.rs`.

use super::types::SchedulerEvent;
use super::{policies::PriorityWindowOutcome};
use crate::combat::CombatEvent;
use crate::events::{self, DamageTarget, Event, EventId, EventKind};
use crate::state::{SeatId, State, Zone};
use crate::wire::{
    ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, OfferId, Selection};
use np_game_state::priority::yield_policy::{
    ChangeEpochs, Phase, Step, WindowTime, YieldConsent, YieldInvalidation, YieldMode,
    YieldStopStep, YieldWindow};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// The committed record owns the opportunity. Its actor's catalog identifiers
/// are private diagnostics and never used to authorize a subsequent decision.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityOpportunityFacts {
    pub time: WindowTime,
    pub active_player: SeatId,
    pub meaningful_offers: Vec<OfferId>,
    pub action_signature: [u8; 32],
    pub stack_signature: [u8; 32]}
