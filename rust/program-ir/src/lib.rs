//! Immutable, source-pinned card program IR types and pure structural helpers.
//!
//! This crate owns the core card, ability, instruction, layer, continuous,
//! library, recipient, token, entry, deck-construction, and emblem IR types
//! shared by `np-card-program`, lowering, and runtime crates. It depends only
//! on tier-1 descriptor crates and never on validation orchestrators, live
//! game state, execution, policies, or adapters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod artifacts;
pub mod layer_spec;

pub use np_program_combat as combat_spec;
pub use np_program_events::event_spec;
pub use np_program_permissions::permission_spec;
