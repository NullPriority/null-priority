//! Runtime catalog admission and live bindings for immutable card programs.
//!
//! Definitions and validation are owned by `np-card-program`. A playable catalog
//! can only be constructed from a fully admitted pack. Diagnostic registries
//! never grant authority to start a game.

pub use np_card_program::artifacts::*;
pub mod activation_requirements;
pub mod allocated_damage;
pub mod cast_permissions;
pub mod cost;
pub mod entry;
pub mod instruction;
pub mod static_payment;
pub mod target_prohibition;

mod live;
pub(crate) use live::{CardDefinitionExt, LiveAbilityPrograms};

// Compatibility paths for narrowly exposed read-only shape checks.
pub(crate) mod validation {
    pub(crate) use np_card_program::artifacts::projection::{
        opponent_attachment_activation, opponent_attachment_target, validate_saga_final_chapter,
    };
}

/// Fully admitted input for a live game. Its registry is immutable.
///
/// Diagnostic models cannot be promoted to playable catalogs:
/// ```compile_fail
/// use np_card_program::artifacts::InspectionCatalog;
/// use _np_rules_native::game::artifacts::Catalog;
/// fn promote(inspected: InspectionCatalog) -> Catalog {
///     Catalog::from(inspected.into_registry())
/// }
/// ```
#[derive(Debug)]
pub struct Catalog {
    registry: ProgramRegistry,
}

impl Catalog {
    pub fn from_json(bytes: &[u8]) -> Result<Self, ArtifactError> {
        VerifiedPack::from_json(bytes).map(Self::from_verified_pack)
    }

    pub fn from_json_for(bytes: &[u8], profile: CapabilityProfile) -> Result<Self, ArtifactError> {
        VerifiedPack::from_json_for(bytes, profile).map(Self::from_verified_pack)
    }

    pub fn from_verified_pack(pack: VerifiedPack) -> Self {
        Self { registry: pack.into_registry() }
    }

    pub fn diagnose_json(bytes: &[u8]) -> Result<ArtifactAdmissionReport, ArtifactError> {
        ProgramRegistry::diagnose_json(bytes)
    }

    pub fn diagnose_json_for(bytes: &[u8], profile: CapabilityProfile) -> Result<ArtifactAdmissionReport, ArtifactError> {
        ProgramRegistry::diagnose_json_for(bytes, profile)
    }
}

impl std::ops::Deref for Catalog {
    type Target = ProgramRegistry;
    fn deref(&self) -> &Self::Target { &self.registry }
}

#[cfg(test)]
mod fixture_definitions {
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
