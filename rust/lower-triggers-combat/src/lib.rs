//! Combat trigger lowering grammar owners extracted from `np-lowering`.
//!
//! Covers attack, block, unblocked, damage, renown, player-attacked, and
//! conditional combat growth trigger lowering.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod combat;
pub mod conditional_combat_growth;
