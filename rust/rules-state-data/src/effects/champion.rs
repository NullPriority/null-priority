//! Extracted pure data types from `rules-runtime/src/game/effects/champion.rs`.

use serde::{Deserialize, Serialize};
use super::{PendingInstruction};
use crate::artifacts::{Catalog, ObjectPredicate};
use crate::events::{
    self, EventKind, TriggerContext, ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::scheduler::{self, StackEntry};
use crate::state::{ChampionPairKey, ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChampionRequest {
    pub controller: SeatId,
    pub source: ObjectRef,
    pub candidates: Vec<ObjectRef>}
