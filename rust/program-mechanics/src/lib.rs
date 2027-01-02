//! Shared gameplay vocabulary, mechanic shape predicates, and pure card-local
//! assembly over `np-program-ir` descriptors.
//!
//! This crate owns reusable mechanic helpers that do not depend on pack
//! verification, full catalog admission, or live game execution.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod artifacts;
pub mod vocabulary;

pub use np_program_ir::{combat_spec, event_spec, layer_spec, permission_spec};
