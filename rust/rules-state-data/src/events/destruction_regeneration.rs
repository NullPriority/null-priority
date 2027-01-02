//! Extracted pure data types from `rules-runtime/src/game/events/destruction_regeneration.rs`.

use super::replacement_order::{
    self, Application, EventPath, RuleOccurrence};
use super::tap::{CommittedTapCause};
use super::{
    Event, EventError, EventId, EventKind, ZoneArrival,
    ZoneOptions, ZoneProposal};
use crate::artifacts::instruction::DeathExileScope;
use crate::artifacts::recipient::RegenerationPolicy;
use crate::artifacts::{AbilityKind, CardType, Catalog, CounterKind, Keyword, Operation};
use crate::combat;
use crate::scheduler::{
    SchedulerEvent, StackDisclosureBasis, StackEntry, StackKind};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::Target;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum DestructionCause {
    Effect { event: Option<EventId> },
    LethalDamage,
    Deathtouch}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionProposal {
    pub subject: ObjectRef,
    pub cause: DestructionCause,
    pub regeneration: RegenerationPolicy}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Shield {
    pub created: EventId,
    pub subject: ObjectRef,
    pub expires_in_turn: u64}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct RegenerationState(pub Vec<Shield>);

/// Incarnation-scoped death-replacement-with-exile mark (for `Operation::DamageWithDeathExile`).
///
/// Tracks an exact `ObjectRef` incarnation whose death during `expires_in_turn`
/// is replaced with exile.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeathExileMark {
    pub subject: ObjectRef,
    pub scope: DeathExileScope,
    pub expires_in_turn: u64}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Replaced {
    pub proposal: DestructionProposal,
    pub replacement: DestructionReplacement,
    pub controller: SeatId,
    pub was_tapped: bool,
    pub marked_damage: u32,
    pub deathtouch_damage: bool}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DestructionReplacement {
    Regeneration { shield: EventId },
    UmbraArmor { aura: ObjectRef, stamp: u64 },
    ShieldCounter}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionSelection {
    pub subject: ObjectRef,
    pub replacement: DestructionReplacement}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionOption {
    pub label: String,
    pub selection: DestructionSelection}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionChoice {
    pub actor: SeatId,
    pub options: Vec<DestructionOption>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionContinuation {
    pub proposals: Vec<DestructionProposal>,
    pub companions: Vec<ZoneProposal>,
    pub selections: Vec<DestructionSelection>,
    pub choice: DestructionChoice,
    pub before: Vec<Replaced>}

impl RegenerationState {
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}
