//! Extracted pure data types from `rules-runtime/src/game/effects/discard_draw_up_to.rs`.

use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::{PendingInstruction};
use crate::{
    artifacts::Catalog,
    events::{self, ZoneOptions, ZoneProposal},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target}};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardDrawUpToChoice {
    pub actor: SeatId,
    /// `None` means `hand_size` (schema v3 variable subset).
    /// `Some(n)` with `n >= 1` means fixed bound (schema v2).
    pub maximum: Option<u32>,
    /// Extra cards drawn after discarding (`0` or `1`).
    pub draw_offset: u8,
    /// Canonical sorted snapshot of the actor's hand at resolution.
    pub candidates: Vec<ObjectRef>}
