//! Extracted pure data types from `rules-runtime/src/game/combat/attack_events.rs`.

use super::{
    AttackAssignment, AttackRecipient, BlockAssignment, CombatEvent};
use crate::artifacts::quantity::EffectiveStat;
use crate::artifacts::Catalog;
use crate::events::{self, EventId, EventKind, QuantityDemand};
use crate::layers::{CharacteristicFacts};
use crate::state::{CommanderDesignationId, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

/// The original designated owner is independent of the attacker controller.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredCommander {
    pub designation: CommanderDesignationId,
    pub owner: SeatId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAttack {
    /// Sources with an active self-or-host trigger at the declaration boundary.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub attached_attack_sources: Vec<(ObjectRef, SeatId)>,
    /// Retain counter presence only when a player-attack observer needs it.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub had_counter: bool,
    pub facts: CharacteristicFacts,
    pub recipient: AttackRecipient,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<DeclaredCommander>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub token: Option<bool>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub equipment: Vec<crate::attachments::AttachedCombatObserver>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub saddled: bool}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackDeclaration {
    pub active: SeatId,
    pub members: Vec<DeclaredAttack>}

/// One announced attacker/blocker pair, sealed before the step's priority.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredBlockPair {
    pub attacker: ObjectRef,
    pub blocker: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attacker_facts: Option<CharacteristicFacts>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub blocker_facts: Option<CharacteristicFacts>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub equipment: Vec<crate::attachments::AttachedCombatObserver>}
