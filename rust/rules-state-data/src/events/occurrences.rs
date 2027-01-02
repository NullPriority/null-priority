//! Extracted pure data types from `rules-runtime/src/game/events/occurrences.rs`.

use super::subscriptions::{
    AttackSubject, BlockSubject, ObservationWindow, PlayerAttackedAttacker,
    PlayerAttackedDefender, SelfCombatDamageRecipient,
    Timing, UsageLimit, normalize_shipped_entry};
use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture};
use crate::artifacts::trigger::{AttachmentChangeKind, LifeDirection};
use crate::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, TriggerEvent,
    TriggerMultiplierPredicate};
use crate::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
    DeclaredBlockPair};
use crate::layers::{
    CharacteristicFacts};
use crate::scheduler::{SchedulerEvent, Step};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerContext {
    DayNightChanged { event: EventId },
    Cascade { event: EventId, ordinal: u16, ceiling: u32 },
    Cipher { damage: EventId, link: crate::state::ExileLink },
    #[default]
    None,
    Ward {
        against: crate::state::StackId,
        actor: SeatId},
    Cast {
        spell: ObjectRef,
        caster: SeatId},
    Entry {
        permanent: ObjectRef},
    Attack {
        declaration: EventId,
        member: u32,
        attacker: ObjectRef,
        recipient: AttackRecipient},
    Damage {
        event: EventId},
    BlockPair {
        event: EventId,
        pair: u32},
    Initiative { beneficiary: SeatId },
    CombatHits {
        event: EventId,
        recipient: SeatId},
    Life {
        event: EventId},
    SubscribedZone {
        subject: ObjectRef,
        event: EventId},
    ActualStep {
        event: EventId,
        turn: u64,
        source_owner: SeatId},
    Draw {
        event: EventId},
    Discard {
        event: EventId},
    CounterPlaced {
        event: EventId,
        subject: ObjectRef},
    CounterRemoved {
        event: EventId,
        subject: ObjectRef},
    AttachmentChanged {
        event: EventId,
        attachment: ObjectRef},
    Mutated {
        event: EventId,
        permanent: ObjectRef},
    TurnedFaceUp {
        event: EventId,
        permanent: ObjectRef},
    ClassLevelChanged {
        event: EventId,
        permanent: ObjectRef},
    Tap {
        event: EventId},
    PermanentActivation {
        event: EventId},
    Library {
        event: EventId},
    Delayed {
        event: EventId}}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerReceiptId {
    pub id: TriggerId,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery: Option<EventId>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedPermanent {
    pub object: ObjectRef,
    pub controller: SeatId}

impl TriggerContext {
    pub fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}
