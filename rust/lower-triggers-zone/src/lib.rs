//! Zone, death, graveyard, haunt, mutate, and tapped-arrival trigger lowering
//! grammar owners extracted from `np-lower-triggers-core`.
//!
//! Must not depend on `np-lower-triggers-core`, `np-rules-native`,
//! `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod death;
pub mod death_dies_combat;
pub mod death_return;
pub mod graveyard_aura;
pub mod haunt;
pub mod mutate;
pub mod permanent_graveyard_attached;
pub mod tapped_arrival;
