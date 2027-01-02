//! Runtime catalog admission and live bindings for immutable card programs.
//!
//! Definitions and validation are owned by `np-card-program`. A playable catalog
//! can only be constructed from a fully admitted pack. Diagnostic registries
//! never grant authority to start a game.

pub use self::allocated_damage::AllocatedDamageExt;
pub use self::cost::{
    CostDeclarationExt, KickerEntryCounterSpecExt, PaidCostReceiptExt,
};
pub use self::instruction::NextCastSpellScopeExt;
pub use self::target_prohibition::TargetProhibitionRestrictionExt;

pub use np_card_program::artifacts::*;
pub use np_game_catalog::artifacts::{
    Catalog, activation_requirements, cast_permissions, entry, validation,
};

pub mod allocated_damage;
pub mod cost;
pub mod instruction;
pub mod live;
pub mod static_payment;
pub mod target_prohibition;

pub use live::{CardDefinitionExt, LiveAbilityPrograms};
