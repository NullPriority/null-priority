//! Extracted pure data types from `rules-runtime/src/game/events/library_results.rs`.

use super::{EventError, EventId, EventKind, ZoneArrival, ZoneProposal};
use crate::artifacts::Catalog;
use crate::state::{ObjectRef, SeatId, StackId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryActionKind {
    LookedCreatureWindow { looked: u32, bottom: u32, into_hand: bool },
    Scry {
        requested: u32,
        looked: u32,
        bottom: u32},
    Search {
        searched: bool,
        moved: u32,
        shuffled: bool},
    Surveil {
        requested: u32,
        looked: u32,
        graveyard: u32},
    Mill {
        requested: u32,
        milled: u32},
    Connive { subject: ObjectRef, creature: bool },
    ClashOpponent { stack: StackId },
    ClashPlacement { stack: StackId, bottom: bool },
    Explore {
        subject: ObjectRef,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creature: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        departed: bool,
        revealed_land: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        revealed_nonland: bool,
        graveyard: bool,
        counter_placed: bool}}
