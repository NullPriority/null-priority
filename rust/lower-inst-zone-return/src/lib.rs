//! Zone return, bounce, tuck, graveyard return, reanimation, linked-exile return,
//! shuffle-into-library, and zone-move dispatch lowering extracted from `np-lowering`.
//!
//! Depends only on closed compiler/grammar crates and does not depend on
//! `np-rules-native`, `null-priority-game-api`, or `pyo3`. Calls into sibling
//! `np-lower-inst-zone-removal` and unextracted `np-lowering` modules are supplied
//! via focused callback structs ([`ZoneRemovalHooks`] and [`ZoneReturnHooks`]).

#![forbid(unsafe_code)]

pub mod hooks;
pub(crate) mod target_helpers;
pub mod zone_moves;

pub use hooks::{InstFn, ZoneRemovalHooks, ZoneReturnHooks};
