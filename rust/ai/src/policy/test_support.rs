//! Existing policy scenarios use the public checked-pack path across the crate boundary.
//! Definitions are shared with the engine/program tests; no inspection catalog
//! is promoted to playable authority and no production constructor is exposed.

use _np_rules_native::game::Catalog;
use np_card_program::artifacts::{
    self, ArtifactError, CapabilityProfile, CardDefinition, projection,
};

#[allow(dead_code)]
mod definitions {
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../card-program/tests/support/definitions.rs"
    ));
}
pub(super) use definitions::fixture_ability;

pub(super) fn fixture_land_definition(id: &str, name: &str) -> CardDefinition {
    let mut card = definitions::fixture_forest(id);
    card.name = name.into();
    card.subtypes = vec!["Mountain".into()];
    card.color_identity = vec![artifacts::ManaColor::Red];
    card.abilities = vec![fixture_ability(
        format!("{id}:fixture:mana"),
        artifacts::AbilityKind::Activated {
            activation: artifacts::ActivationSpec::from_v1(artifacts::ManaColor::Red),
        },
        vec![],
        vec![],
    )];
    card
}

pub(super) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    checked_catalog(cards, 3)
}

pub(super) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    checked_catalog(cards, 6)
}

fn checked_catalog(cards: Vec<CardDefinition>, version: u16) -> Result<Catalog, ArtifactError> {
    let error = |error: projection::ProjectionIssue| ArtifactError::new(error.to_string());
    let profile = CapabilityProfile::CommanderReview;
    let slots = if version >= 4 {
        let rows = cards
            .iter()
            .map(|card| {
                let slots = card
                    .abilities
                    .iter()
                    .enumerate()
                    .map(|(index, ability)| {
                        Ok(projection::ProjectionSourceSlot {
                            key: ability.id.clone(),
                            face_id: "front".into(),
                            source_line: Some(index as u32 + 1),
                            representation: projection::ProjectionSlotRepresentation::Ability {
                                keywords: if index == 0 {
                                    card.keywords.clone()
                                } else {
                                    vec![]
                                },
                                equip: false,
                                scry: false,
                                cycling: projection::is_cycling_ability(ability),
                                wire_sha256: projection::canonical_json_sha256(ability, "")?,
                            },
                        })
                    })
                    .collect::<Result<Vec<_>, projection::ProjectionIssue>>()?;
                projection::build_card_source_slots(
                    card,
                    card.source.card_program_fingerprint.clone(),
                    false,
                    slots,
                    version,
                )
            })
            .collect::<Result<Vec<_>, projection::ProjectionIssue>>()
            .map_err(error)?;
        Some(projection::build_source_slot_receipt(profile, rows).map_err(error)?)
    } else {
        None
    };
    let pin = "0".repeat(64);
    let provenance = artifacts::PackProvenance {
        source_revision: "0".repeat(40),
        compiler_version: "oracle-ir-v54".into(),
        card_program_schema_version: 2,
        profile: profile.name().into(),
        rules_source_sha256: pin.clone(),
        oracle_source_sha256: pin.clone(),
        rulings_source_sha256: pin.clone(),
        capability_registry_fingerprint: pin.clone(),
        capability_evidence_fingerprint: pin.clone(),
        authoring_inputs_sha256: Some(pin.clone()),
        producer_extension_sha256: Some(pin),
        profile_receipt: None,
    };
    let (bytes, _) = projection::assemble_verified_pack_json(
        version,
        profile,
        provenance,
        cards,
        vec![],
        vec![],
        slots,
    )
    .map_err(error)?;
    Catalog::from_json(&bytes)
}
