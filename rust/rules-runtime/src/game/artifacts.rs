//! Runtime catalog admission and live bindings for immutable card programs.
//!
//! Definitions and validation are owned by `np-card-program`. A playable catalog
//! can only be constructed from a fully admitted pack. Diagnostic registries
//! never grant authority to start a game.

pub(crate) use self::allocated_damage::AllocatedDamageExt;
pub(crate) use self::cost::CostDeclarationExt;
pub(crate) use self::cost::PaidCostReceiptExt;
pub(crate) use self::cost::KickerEntryCounterSpecExt;
pub(crate) use self::instruction::NextCastSpellScopeExt;
pub(crate) use self::target_prohibition::TargetProhibitionRestrictionExt;

pub use np_card_program::artifacts::*;
pub use np_game_catalog::artifacts::{
    Catalog, activation_requirements, cast_permissions, entry, validation,
};
pub mod allocated_damage;
pub mod cost;
pub mod instruction;
pub mod static_payment;
pub mod target_prohibition;

mod live;
pub(crate) use live::{CardDefinitionExt, LiveAbilityPrograms};

#[cfg(test)]
mod fixture_definitions {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    include!(concat!(env!("CARGO_MANIFEST_DIR"), "/../card-program/tests/support/definitions.rs"));
}
#[cfg(test)]
pub(crate) use fixture_definitions::{fixture_ability, fixture_card_provenance, fixture_forest, test_instant_card};

#[cfg(test)]
mod fixtures;
#[cfg(test)]
pub(crate) use fixtures::{derivative_id, derivative_id_for_mode, fixture_catalog, fixture_catalog_v6, fixture_catalog_with_tokens, fixture_catalog_v6_with_tokens};
#[cfg(test)]
mod tests;
