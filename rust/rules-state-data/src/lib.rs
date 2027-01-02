//! Pure authoritative game-state data structures shared across `np-rules-*` crates.
//!
//! Contains only pure data structs/enums, trivial `Default`/serde helpers, and
//! `CardStore` `Serialize`/`Deserialize` — zero rules execution logic.
//! Module hierarchy mirrors `rules-runtime/src/game/` so colliding names stay
//! cleanly namespaced.

#![allow(missing_docs, clippy::all, unused_imports)]

#[cfg(feature = "native-game")]
pub mod actions;
#[cfg(feature = "native-game")]
pub mod artifacts;
#[cfg(feature = "native-game")]
pub mod attachments;
#[cfg(feature = "native-game")]
pub mod combat;
#[cfg(feature = "native-game")]
pub mod effects;
#[cfg(feature = "native-game")]
pub mod events;
#[cfg(feature = "native-game")]
pub mod layers;
#[cfg(feature = "native-game")]
pub mod rules_profile;
#[cfg(feature = "native-game")]
pub mod sba;
#[cfg(feature = "native-game")]
pub mod scheduler;
#[cfg(feature = "native-game")]
pub mod state;
#[cfg(feature = "native-game")]
pub use np_game_catalog::wire;
