//! Leaf, cycle-free card program IR spec descriptors shared by `np-program-ir`.
//!
//! This crate owns pure serializable operand specs, static rule descriptors,
//! entry/draw-replacement specs, token mode/die descriptors, cast-watch riders,
//! and artifact metadata/error types that do not reference `Operation`,
//! `AbilityDefinition`, `RecipientRef`, `LibraryInstruction`, or `layer_spec`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod artifacts_meta;
pub mod cast_watch;
pub mod entry;
pub mod instruction_specs;
pub mod program_rules;
pub mod token_die;
pub mod token_modes;
