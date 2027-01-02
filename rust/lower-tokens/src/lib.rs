//! Token creation, copy specs, token ability fragments, roles, myriad, populate,
//! incubate, encore, and earthbend lowering owners extracted from `np-lowering`.
//!
//! Depends only on closed compiler/grammar crates (`np-lowering-input`,
//! `np-lower-queries`, `np-lower-targets`, `np-lower-costs`,
//! `np-lower-combat-rules`, `np-lower-triggers-core`, `np-card-program`,
//! `np-game-types`). Unextracted `np-lowering` hooks are supplied by the caller
//! via small focused callback parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, CostSpec, ModeDefinition, Operation, TargetRequirement,
};

pub(crate) mod sha256;
pub mod tokens;

/// Construct an [`AbilityDefinition`] with default empty mode bounds and target groups.
pub(crate) fn make_ability(
    id: String,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
    costs: Option<CostSpec>,
    modes: Vec<ModeDefinition>,
    mode_count: Option<u16>,
) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind,
        targets,
        instructions,
        costs,
        modes,
        mode_count,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}
