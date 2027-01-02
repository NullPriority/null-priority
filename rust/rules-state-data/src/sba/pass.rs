//! Extracted pure data types from `rules-runtime/src/game/sba/pass.rs`.

use super::{
    CommanderZoneDecision, Error, SbaChoice, SbaEvent, SbaSelection};
use crate::artifacts::recipient::RegenerationPolicy;
use crate::artifacts::{AbilityKind, CardType, Catalog, Keyword, TriggerEvent};
use crate::combat::rule_modes::CommanderDamageIdentity;
use crate::events::{
    self, DestructionCause, DestructionProposal, ZoneProposal};
use crate::layers::{CharacteristicFacts};
use crate::state::{AttachmentTarget, Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PassBasis {
    pub apnap: Vec<SeatId>,
    pub defeated: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protected_draws: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub start_speed: Vec<SeatId>,
    pub graveyard: BTreeSet<ObjectRef>,
    pub destruction: BTreeSet<ObjectRef>,
    pub detach: Vec<(ObjectRef, AttachmentTarget)>,
    pub opposed_counters: Vec<(ObjectRef, u32)>,
    pub deathtouch: BTreeSet<ObjectRef>,
    pub cease: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub finished_dungeons: Vec<(SeatId, crate::effects::dungeon::DungeonVisit, ObjectRef)>,
    pub choices: Vec<SbaChoice>}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SbaDestructionContinuation {
    pub basis: PassBasis,
    pub accepted: Vec<SbaSelection>,
    pub held: events::DestructionContinuation}
