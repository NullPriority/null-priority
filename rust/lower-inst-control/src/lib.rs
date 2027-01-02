//! Control, stack, turn, extra-turn, counterspell, copy, emblem, monarch,
//! outcome, and `give_control` instruction lowering extracted from `np-lowering`.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, `pyo3`, or `ring`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod control_stack_turns;
pub mod give_control;
pub mod hooks;

pub use hooks::{ControlHooks, OpHook, OptOpHook};
