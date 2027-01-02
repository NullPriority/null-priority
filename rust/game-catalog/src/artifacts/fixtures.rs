//! Private execution-test factories. No production path accepts an inspection model.

use super::*;
use np_card_program::vocabulary::dungeon::{DungeonId, ORDINARY_DUNGEONS};

pub(crate) fn derivative_id(
    ability: &str,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    np_card_program::artifacts::projection::derivative_id(ability, path)
        .map_err(|error| ArtifactError::new(error.to_string()))
}

pub(crate) fn derivative_id_for_mode(
    ability: &str,
    mode_index: usize,
    path: &InstructionPath,
) -> Result<String, ArtifactError> {
    np_card_program::artifacts::projection::modal_derivative_id(ability, mode_index, path)
        .map_err(|error| ArtifactError::new(error.to_string()))
}

fn inspected(model: InspectionCatalog) -> Catalog {
    Catalog::from_inspection_registry(model.into_registry())
}

pub(crate) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_with_tokens(cards, Vec::new())
}

pub(crate) fn fixture_catalog_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    InspectionCatalog::from_legacy_definitions(cards, token_definitions).map(inspected)
}

pub(crate) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_v6_with_tokens(cards, Vec::new())
}

pub(crate) fn fixture_catalog_v6_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    InspectionCatalog::from_definitions(
        cards,
        token_definitions,
        PACK_SCHEMA_VERSION,
        CapabilityProfile::CommanderReview,
    )
    .map(inspected)
}
