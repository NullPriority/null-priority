//! Continuation admission, restoration, and live-action continuity modules for
//! the 212 additional field IDs under `private/gemini-native-1230` (`next/`).
//!
//! Shared coordinator module owned by the integration writer. All 13 team
//! submodules (`read.rs`, `apply.rs`, `tests.rs`) reuse `admission/mod.rs`
//! codecs and existing `rules-runtime` / `VerifiedCheckpoint` / `CheckpointDraft`
//! types — no second runtime, independent version registry, shadow `State`,
//! Python callback, card-name dispatch, or silent fallback.

pub(crate) use null_priority_record_combat::{
    attack, battlefield, combat_damage, conditions, players, yield_policy,
};
pub(crate) use null_priority_record_flow::{
    decisions, history, opening, priority, stack, triggers, turns,
};


