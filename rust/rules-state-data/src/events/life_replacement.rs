//! Extracted pure data types from `rules-runtime/src/game/events/life_replacement.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::EventError;
use crate::artifacts::{AbilityKind, Catalog};
use crate::layers;
use crate::state::{ObjectRef, SeatId, State};
pub use np_card_program::event_spec::{LifeReplacementPlayerScope, LifeReplacementRule};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnGainProhibition {
    pub turn: u64,
    pub players: BTreeSet<SeatId>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub locked_totals: BTreeSet<SeatId>,
}
