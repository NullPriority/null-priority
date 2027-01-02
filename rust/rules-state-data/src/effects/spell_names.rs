//! Extracted pure data types from `rules-runtime/src/game/effects/spell_names.rs`.

use crate::artifacts::Catalog;
use crate::events::{self, EventId, EventKind};
use crate::layers;
use crate::scheduler::{self, StackEntry, StackKind};
use crate::state::{ObjectId, ObjectRef, SeatId, StackId, State, Zone};
use crate::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::num::NonZeroU32;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolvingSpellNames {
    pub controller: SeatId,
    pub source: ObjectRef,
    pub names: BTreeSet<String>,
    pub first_named_resolution: bool}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastNameHistory {
    pub counts: BTreeMap<SeatId, BTreeMap<String, NonZeroU32>>,
    pub last_cast: Option<EventId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CardNameDesignation {
    pub object: ObjectRef,
    pub name: String,
    pub controller: SeatId}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellNameLedger {
    // The first real resolving stack occurrence establishing each known name.
    pub known: BTreeMap<SeatId, BTreeMap<String, StackId>>,
    pub pending: BTreeMap<StackId, ResolvingSpellNames>,
    // Omitted for original resolution-only mode.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub casts: Option<CastNameHistory>,
    // Per-incarnation chosen card name designations (e.g. "as ~ enters, choose a card name").
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub designations: BTreeMap<ObjectId, CardNameDesignation>}
