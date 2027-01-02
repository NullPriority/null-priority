//! Combat declaration restrictions, block rules, enlist, and max-speed lowering.
//!
//! Pure lowering crate extracted from `np-lowering`. Depends only on closed
//! compiler/grammar crates (`np-lowering-input`, `np-lower-queries`,
//! `np-lower-targets`, `np-card-program`, `np-game-types`).

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod combat_block_rules;
pub mod combat_restrictions;
pub mod enlist;
pub mod max_speed;
