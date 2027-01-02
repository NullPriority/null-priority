//! Test-only catalog harness for `np-program-validation` unit tests.

use crate::operation::{
    operation_requires_v4, operation_requires_v5, operation_requires_v6, validate_operation,
};
use crate::registration::{RegisteredDeck, RegistrationCatalog};
use crate::token::{is_exact_ability_token, is_exact_ability_token_for_pack, is_exact_treasure, validate_token_for_pack};
use crate::validation::{ValidationCatalog, visit_issues};
use np_game_types::error::Error;
use np_program_admission::{AdmissionCatalog, AdmissionHost, MechanicsCatalog};
use np_program_ir::artifacts::{
    AbilityDefinition, AbilityKind, ArtifactError, CapabilityProfile, CardDefinition, CardFaceRef,
    DeckDefinition, Operation, TargetRequirement, TokenDefinition,
};
use np_program_mechanics::artifacts::reanimation_departure;
use std::collections::BTreeMap;

pub(crate) struct TestCatalog {
    schema_version: u16,
    profile: CapabilityProfile,
    cards: Vec<CardDefinition>,
    decks: Vec<DeckDefinition>,
    registered_decks: Vec<RegisteredDeck>,
    card_index: BTreeMap<String, usize>,
    ability_index: BTreeMap<String, (usize, bool)>,
    reanimation_companions: reanimation_departure::Companions,
}

impl TestCatalog {
    pub(crate) fn new(schema_version: u16, cards: Vec<CardDefinition>) -> Result<Self, ArtifactError> {
        let mut card_index = BTreeMap::new();
        let mut ability_index = BTreeMap::new();
        for (ci, card) in cards.iter().enumerate() {
            card_index.insert(card.id.clone(), ci);
            for ability in &card.abilities {
                ability_index.insert(ability.id.clone(), (ci, false));
            }
            if let Some(secondary) = &card.secondary_face {
                for ability in &secondary.abilities {
                    ability_index.insert(ability.id.clone(), (ci, true));
                }
            }
        }
        let reanimation_companions = reanimation_departure::derive(&cards, &ability_index)?;
        let catalog = Self {
            schema_version,
            profile: CapabilityProfile::CommanderReview,
            cards,
            decks: Vec::new(),
            registered_decks: Vec::new(),
            card_index,
            ability_index,
            reanimation_companions,
        };
        visit_issues(
            &catalog,
            |issue| Err(ArtifactError::new(issue.detail)),
            |_, _, _, _| {},
        )?;
        Ok(catalog)
    }
}

impl MechanicsCatalog for TestCatalog {
    fn schema_version(&self) -> u16 {
        self.schema_version
    }

    fn card_for_ability(&self, id: &str) -> Option<&CardDefinition> {
        let &(ci, _) = self.ability_index.get(id)?;
        self.cards.get(ci)
    }

    fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>> {
        let &(ci, secondary) = self.ability_index.get(id)?;
        let card = self.cards.get(ci)?;
        Some(if secondary {
            let face = card.secondary_face.as_ref()?;
            CardFaceRef {
                name: &face.name,
                card_types: &face.card_types,
                legendary: face.legendary,
                basic: face.basic,
                snow: face.snow,
                world: face.world,
                subtypes: &face.subtypes,
                power: face.power,
                toughness: face.toughness,
                keywords: &face.keywords,
                colors: &face.colors,
                mana_cost: face.mana_cost,
                aura_enchant: face.aura_enchant.as_ref(),
                saga_final_chapter: face.saga_final_chapter,
                abilities: &face.abilities,
            }
        } else {
            CardFaceRef {
                name: &card.name,
                card_types: &card.card_types,
                legendary: card.legendary,
                basic: card.basic,
                snow: card.snow,
                world: card.world,
                subtypes: &card.subtypes,
                power: card.power,
                toughness: card.toughness,
                keywords: &card.keywords,
                colors: &card.colors,
                mana_cost: card.mana_cost,
                aura_enchant: card.aura_enchant.as_ref(),
                saga_final_chapter: card.saga_final_chapter,
                abilities: &card.abilities,
            }
        })
    }

    fn token(&self, id: &str) -> Option<&CardDefinition> {
        self.card(id).filter(|definition| definition.token)
    }

    fn token_at_instruction_root(
        &self,
        id: &str,
        parent_ability: &str,
        root: usize,
    ) -> Option<&CardDefinition> {
        let path = np_program_mechanics::artifacts::derivative_address::require_derivative_path(
            id,
            parent_ability,
            self.schema_version,
            None,
        )
        .ok()?;
        (path.root() == root).then(|| self.token(id)).flatten()
    }
}

impl AdmissionCatalog for TestCatalog {
    fn card(&self, id: &str) -> Option<&CardDefinition> {
        let &ci = self.card_index.get(id)?;
        self.cards.get(ci)
    }

    fn ability(&self, id: &str) -> Option<&AbilityDefinition> {
        if let Some((_, companion)) = self.reanimation_companions.get(id) {
            return Some(companion);
        }
        let &(ci, secondary) = self.ability_index.get(id)?;
        let card = self.cards.get(ci)?;
        if secondary {
            card.secondary_face
                .as_ref()?
                .abilities
                .iter()
                .find(|a| a.id == id)
        } else {
            card.abilities.iter().find(|a| a.id == id)
        }
    }

    fn validate_operation(&self, operation: &Operation) -> Result<(), Error> {
        validate_operation(operation)
    }

    fn is_exact_treasure(&self, card: &CardDefinition) -> bool {
        is_exact_treasure(card)
    }

    fn is_exact_ability_token(&self, card: &CardDefinition) -> bool {
        is_exact_ability_token(card)
    }

    fn is_exact_ability_token_for_pack(&self, card: &CardDefinition, version: u16) -> bool {
        is_exact_ability_token_for_pack(card, version)
    }
}

impl AdmissionHost for TestCatalog {
    fn operation_requires_v4(&self, operation: &Operation) -> bool {
        operation_requires_v4(operation)
    }

    fn operation_requires_v5(&self, operation: &Operation) -> bool {
        operation_requires_v5(operation)
    }

    fn operation_requires_v6(&self, operation: &Operation) -> bool {
        operation_requires_v6(operation)
    }

    fn validate_token_for_pack(&self, token: &TokenDefinition, version: u16) -> bool {
        validate_token_for_pack(token, version)
    }
}

impl RegistrationCatalog for TestCatalog {
    fn profile(&self) -> CapabilityProfile {
        self.profile
    }
}

impl ValidationCatalog for TestCatalog {
    fn cards(&self) -> &[CardDefinition] {
        &self.cards
    }

    fn decks(&self) -> &[DeckDefinition] {
        &self.decks
    }

    fn registered_decks(&self) -> &[RegisteredDeck] {
        &self.registered_decks
    }

    fn reanimation_companions(&self) -> &reanimation_departure::Companions {
        &self.reanimation_companions
    }
}

pub(crate) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<TestCatalog, ArtifactError> {
    TestCatalog::new(5, cards)
}

pub(crate) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<TestCatalog, ArtifactError> {
    TestCatalog::new(6, cards)
}

pub(crate) fn fixture_catalog_v6_with_tokens(
    mut cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<TestCatalog, ArtifactError> {
    let rows = crate::validation::materialize_tokens(&cards, &token_definitions, 6)?;
    cards.extend(rows);
    TestCatalog::new(6, cards)
}

pub(crate) const VALIDATION_CARD_ID: &str = "10000000-0000-4000-8000-000000000001";

pub(crate) fn validation_zero_mana() -> np_program_ir::artifacts::ManaCost {
    np_program_ir::artifacts::ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

pub(crate) fn validation_base_card(
    card_types: Vec<np_program_ir::artifacts::CardType>,
) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: VALIDATION_CARD_ID.into(),
        name: "Validation Fixture".into(),
        card_types,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: Vec::new(),
        mana_cost: Some(validation_zero_mana()),
        aura_enchant: None,
        abilities: Vec::new(),
        source: np_program_ir::artifacts::CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        },
        saga_final_chapter: None,
    }
}

pub(crate) fn fixture_ability(
    id: impl Into<String>,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> AbilityDefinition {
    AbilityDefinition {
        id: id.into(),
        kind,
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}
