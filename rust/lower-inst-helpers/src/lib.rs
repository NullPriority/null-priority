//! Shared validation, target/group, amount, source-context, ordered hand recipe,
//! and public-count draw helpers for instruction lowering.
//!
//! Extracted from `np-lowering`. Must not depend on `np-rules-native`,
//! `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]

pub mod hand_sequences;
pub mod helpers;
pub mod public_count_draw;

pub use helpers::{COLOR_KEYS, InstHelperHooks};
