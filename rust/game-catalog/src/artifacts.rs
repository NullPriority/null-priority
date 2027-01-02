//! Runtime catalog admission for immutable card programs.
//!
//! Definitions and validation are owned by `np-card-program`. A playable catalog
//! can only be constructed from a fully admitted pack. Diagnostic registries
//! never grant authority to start a game.

pub use np_card_program::artifacts::*;
#[cfg(any(test, feature = "test-support"))]
use np_card_program::vocabulary::dungeon::{DungeonId, ORDINARY_DUNGEONS};
pub mod activation_requirements;
pub mod cast_permissions;
pub mod entry;
pub mod instruction;
pub mod target_prohibition;

// Compatibility paths for narrowly exposed read-only shape checks.
pub mod validation {
    pub use np_card_program::artifacts::projection::{
        opponent_attachment_activation, opponent_attachment_target, validate_saga_final_chapter,
    };
}

/// Fully admitted input for a live game. Its registry is immutable.
///
/// Diagnostic models cannot be promoted to playable catalogs:
/// ```compile_fail
/// use np_card_program::artifacts::InspectionCatalog;
/// use np_game_catalog::artifacts::Catalog;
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

    pub fn diagnose_json_for(
        bytes: &[u8],
        profile: CapabilityProfile,
    ) -> Result<ArtifactAdmissionReport, ArtifactError> {
        ProgramRegistry::diagnose_json_for(bytes, profile)
    }

    #[cfg(any(test, feature = "test-support"))]
    pub fn from_inspection_registry(registry: ProgramRegistry) -> Self {
        Self { registry }
    }

    #[cfg(any(test, feature = "test-support"))]
    pub fn from_lowered_card(
        card: CardDefinition,
        token_definitions: Vec<TokenDefinition>,
        schema_version: u16,
        profile: CapabilityProfile,
    ) -> Result<Self, ArtifactError> {
        InspectionCatalog::from_definitions(vec![card], token_definitions, schema_version, profile)
            .map(|inspected| Self::from_inspection_registry(inspected.into_registry()))
    }

    #[cfg(any(test, feature = "test-support"))]
    pub fn install_dungeon_test_programs(&mut self) -> Result<(), ArtifactError> {
        self.install_test_dungeons(ORDINARY_DUNGEONS)
    }

    #[cfg(any(test, feature = "test-support"))]
    pub fn install_undercity_test_programs(&mut self) -> Result<(), ArtifactError> {
        self.install_test_dungeons(&[DungeonId::Undercity])
    }

    #[cfg(any(test, feature = "test-support"))]
    fn install_test_dungeons(&mut self, dungeons: &[DungeonId]) -> Result<(), ArtifactError> {
        let mut inspection = InspectionCatalog::from_registry(self.registry.clone());
        let result = inspection.install_dungeon_programs(dungeons);
        self.registry = inspection.into_registry();
        result
    }

    #[cfg(test)]
    pub(crate) fn registry_ref(&self) -> &ProgramRegistry {
        &self.registry
    }

    #[cfg(test)]
    pub(crate) fn set_registry(&mut self, registry: ProgramRegistry) {
        self.registry = registry;
    }
}

impl std::ops::Deref for Catalog {
    type Target = ProgramRegistry;
    fn deref(&self) -> &Self::Target {
        &self.registry
    }
}

#[cfg(test)]
mod fixture_definitions {
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../card-program/tests/support/definitions.rs"
    ));
}
#[cfg(test)]
pub(crate) use fixture_definitions::{
    fixture_ability, fixture_card_provenance, fixture_forest, test_instant_card,
};

#[cfg(test)]
mod fixtures;
#[cfg(test)]
pub(crate) use fixtures::{
    derivative_id, derivative_id_for_mode, fixture_catalog, fixture_catalog_v6,
    fixture_catalog_v6_with_tokens, fixture_catalog_with_tokens,
};
