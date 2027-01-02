//! Lowering owners for cast permissions, alternate/payment casting keywords,
//! static cast rules, graveyard/impulse/next-spell cast grants, cipher, and
//! face-down permissions.
//!
//! Extracted from `np-lowering`. Depends only on closed compiler/grammar
//! crates (`np-lowering-input`, `np-lower-queries`, `np-lower-targets`,
//! `np-lower-costs`, `np-lower-layouts`, `np-card-program`, `np-game-types`).
//! Unextracted `np-lowering` hooks (`conditional_flash::lower_timing`,
//! `search_search_library_ext::parse_spell_destination`, and
//! `control_stack_turns::outcome::require_admitted_source_frame`) are supplied
//! by the caller via focused callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub(crate) mod sha256;

pub mod cast_permissions;
pub mod face_down;
