//! Admitted card catalogs, typed boundary wire contracts, and shared rules vocabulary.
//!
//! This crate has no dependency on mutable game state, event execution, lowering,
//! AI, or Python bindings.

#[cfg(feature = "native-game")]
pub mod artifacts;
#[cfg(feature = "native-game")]
pub mod canonical_hash;
#[cfg(feature = "native-game")]
pub mod rules_profile;
#[cfg(feature = "native-game")]
pub mod wire;

#[cfg(feature = "native-game")]
pub use artifacts::Catalog;
#[cfg(feature = "native-game")]
pub use canonical_hash::canonical_value_sha256;
