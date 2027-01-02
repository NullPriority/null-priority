//! Extracted pure data types from `rules-runtime/src/game/attachments.rs`.

use super::artifacts::attachment::{AuraEnchant, creature_predicate};
use super::artifacts::{
    AbilityId, AbilityKind, CardType, Catalog, ControllerRelation, ObjectPredicate,
    TargetRequirement};
use super::layers::{
    CharacteristicFacts};
use super::state::{AttachmentEffect, AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use super::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraEntryChoice {
    pub source: ObjectRef,
    pub origin: Zone,
    pub controller: SeatId,
    pub candidates: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub player_candidates: Vec<SeatId>}

/// Factual binding between a current Equipment source and its actual wearer.
///
/// Observers copy this at discovery. A later link, controller change or
/// departure is unrelated to the already committed combat occurrence.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedCombatObserver {
    pub equipment: ObjectRef,
    pub controller: SeatId,
    pub wearer: ObjectRef,
    pub timestamp: u64}
