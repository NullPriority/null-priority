#![forbid(unsafe_code)]
//! Principal-scoped observation, advice, event-page, motion-cue, and browser
//! protocol projection crate extracted from `np-rules-native`.

#![allow(missing_docs, clippy::all, unused_imports)]

#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub mod browser;
#[cfg(feature = "native-game")]
pub mod colors;
#[cfg(feature = "native-game")]
pub mod commander;
#[cfg(feature = "native-game")]
pub mod decision;
#[cfg(feature = "native-game")]
pub mod events;
#[cfg(feature = "native-game")]
pub mod forms;
#[cfg(feature = "native-game")]
pub mod initiative;
#[cfg(feature = "native-game")]
mod library;
#[cfg(feature = "native-game")]
pub mod motion;
#[cfg(feature = "native-game")]
pub mod opening;
#[cfg(feature = "native-game")]
pub mod view;

#[cfg(feature = "native-game")]
pub use host::*;
#[cfg(feature = "native-game")]
pub use view::*;
#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::artifacts::{
    AbilityKind, CardType, Catalog, Keyword, Operation,
};
#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::state::{ObjectRef, SeatId, State};
#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::wire::{Action, Error, OfferId, Viewer};
