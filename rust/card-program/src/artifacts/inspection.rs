//! Separate pack admission from compiler and diagnostic inspection.

use super::{
    ArtifactError, CapabilityProfile, CardDefinition, ProgramRegistry, TokenDefinition,
    build_synthetic_catalog, legacy_inspection_registry,
};
use crate::vocabulary::dungeon::DungeonId;

/// Proof that the full pack decode, provenance, source-slot, derivative and
/// capability admission checks have succeeded. Only checked bytes create it.
///
/// Reading a diagnostic registry does not provide this proof:
/// ```compile_fail
/// use np_card_program::artifacts::{ProgramRegistry, VerifiedPack};
/// fn promote(registry: ProgramRegistry) -> VerifiedPack {
///     VerifiedPack { registry }
/// }
/// ```
#[derive(Debug)]
pub struct VerifiedPack {
    registry: ProgramRegistry,
}

impl VerifiedPack {
    pub fn from_json(bytes: &[u8]) -> Result<Self, ArtifactError> {
        Self::from_json_for(bytes, CapabilityProfile::CommanderReview)
    }

    pub fn from_json_for(bytes: &[u8], profile: CapabilityProfile) -> Result<Self, ArtifactError> {
        ProgramRegistry::from_json_for(bytes, profile).map(|registry| Self { registry })
    }

    pub fn registry(&self) -> &ProgramRegistry { &self.registry }

    pub fn into_registry(self) -> ProgramRegistry { self.registry }
}

/// A validated model for inspecting authored definitions without pack receipts.
/// It cannot be converted to `VerifiedPack` or to a playable runtime catalog.
/// Execution tests may use it through private, test-only runtime fixtures.
#[derive(Debug)]
pub struct InspectionCatalog {
    registry: ProgramRegistry,
}

impl InspectionCatalog {
    /// Validate definitions, materialize derivatives, and build immutable indexes.
    /// A synthetic fingerprint is diagnostic metadata, not pack admission proof.
    pub fn from_definitions(
        cards: Vec<CardDefinition>,
        tokens: Vec<TokenDefinition>,
        schema_version: u16,
        profile: CapabilityProfile,
    ) -> Result<Self, ArtifactError> {
        build_synthetic_catalog(cards, tokens, schema_version, profile)
            .map(|registry| Self { registry })
    }

    /// Inspect legacy schema-v3 definitions using their original encoded pack
    /// fingerprint and fixture provenance. This does not produce an admission seal.
    pub fn from_legacy_definitions(
        cards: Vec<CardDefinition>,
        tokens: Vec<TokenDefinition>,
    ) -> Result<Self, ArtifactError> {
        legacy_inspection_registry(cards, tokens).map(|registry| Self { registry })
    }

    pub fn from_registry(registry: ProgramRegistry) -> Self { Self { registry } }

    pub fn registry(&self) -> &ProgramRegistry { &self.registry }

    pub fn into_registry(self) -> ProgramRegistry { self.registry }

    /// Inspect supplemental room programs independently of a playable deck.
    /// The existing Runestone Caverns admission hold is retained and receives
    /// no normalized instruction. All other admission failures still reject.
    pub fn install_dungeon_programs(&mut self, dungeons: &[DungeonId]) -> Result<(), ArtifactError> {
        self.registry.install_test_dungeons(dungeons)
    }
}
