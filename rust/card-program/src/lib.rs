//! Immutable, source-pinned card programs and checked compiler admission.
//!
//! This crate owns authored descriptors, normalization and admission. It does
//! not depend on a live game, its executor, policies or application adapters.
//! Runtime construction consumes verified pack authority; inspection models
//! support diagnostics without granting authority to start a game.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod artifacts;
pub mod admission;
pub use np_program_events::event_spec;
pub mod layer_spec;
pub mod combat_spec;
pub use np_program_permissions::permission_spec;
pub mod vocabulary;

// Shared test fixtures use the same canonical crate path in both owners.
#[cfg(test)]
extern crate self as np_card_program;
