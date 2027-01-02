//! Extracted pure data types from `rules-runtime/src/game/combat/damage.rs`.

use crate::artifacts::{
    AbilityKind, Catalog, GrantedAbility, Keyword, RecipientBinding, ToughnessAssignmentScope};
use crate::events::{self, DamageProposal, DamageSource, DamageTarget, EventId, EventKind};
use crate::layers::{
    CharacteristicFacts};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageAssignment {
    pub source: ObjectRef,
    pub target: DamageTarget,
    pub amount: u32}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageStep {
    FirstStrike,
    Ordinary,
    OrdinaryAfterFirstStrike}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageStepState {
    pub step: DamageStep,
    pub actors: Vec<SeatId>,
    pub cursor: usize,
    pub assignments: Vec<DamageAssignment>,
    pub finished: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub receipt: Option<EventId>}
