use crate::{validate_ability_operations, AdmissionCatalog, AdmissionHost, MechanicsCatalog};
use np_game_types::error::{Error, ErrorCode};
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CapabilityProfile, CardDefinition, CardFaceRef, CardLayout,
    CardProvenance, Operation, TargetRequirement, TokenDefinition,
};
use std::collections::BTreeMap;

#[derive(Debug)]
pub(crate) struct TestCatalog {
    schema_version: u16,
    cards: Vec<CardDefinition>,
    card_index: BTreeMap<String, usize>,
    ability_index: BTreeMap<String, (usize, bool)>,
}

impl TestCatalog {
    pub(crate) fn from_lowered_card(
        card: CardDefinition,
        token_definitions: Vec<TokenDefinition>,
        schema_version: u16,
        _profile: CapabilityProfile,
    ) -> Result<Self, Error> {
        Self::new(schema_version, vec![card], token_definitions)
    }

    pub(crate) fn new(
        schema_version: u16,
        mut cards: Vec<CardDefinition>,
        tokens: Vec<TokenDefinition>,
    ) -> Result<Self, Error> {
        let token_cards = tokens.into_iter().map(|token| {
            let provenance = CardProvenance {
                oracle_source_hash: token.definition_sha256.clone(),
                rulings_source_hash: String::new(),
                card_program_fingerprint: token.definition_sha256.clone(),
                commander_legal: false,
            };
            CardDefinition {
                id: token.id,
                name: token.name,
                card_types: token.card_types,
                legendary: token.legendary,
                basic: false,
                snow: false,
                world: false,
                token: true,
                subtypes: token.subtypes,
                power: token.power,
                toughness: token.toughness,
                keywords: token.keywords,
                colors: token.colors,
                color_identity: Vec::new(),
                mana_cost: None,
                aura_enchant: None,
                saga_final_chapter: None,
                layout: CardLayout::Single,
                secondary_face: None,
                abilities: token.abilities,
                source: provenance,
            }
        });
        cards.extend(token_cards);

        let mut card_index = BTreeMap::new();
        let mut ability_index = BTreeMap::new();
        for (ci, card) in cards.iter().enumerate() {
            if card_index.insert(card.id.clone(), ci).is_some() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    format!("duplicate card id {}", card.id),
                ));
            }
            for ability in &card.abilities {
                ability_index.insert(ability.id.clone(), (ci, false));
            }
            if let Some(secondary) = &card.secondary_face {
                for ability in &secondary.abilities {
                    ability_index.insert(ability.id.clone(), (ci, true));
                }
            }
        }
        let catalog = Self {
            schema_version,
            cards,
            card_index,
            ability_index,
        };
        for card in &catalog.cards {
            for ability in &card.abilities {
                validate_ability_operations(&catalog, ability)?;
            }
            if let Some(secondary) = &card.secondary_face {
                for ability in &secondary.abilities {
                    validate_ability_operations(&catalog, ability)?;
                }
            }
        }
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

    fn validate_operation(&self, _operation: &Operation) -> Result<(), Error> {
        Ok(())
    }

    fn is_exact_treasure(&self, card: &CardDefinition) -> bool {
        card.token
            && !card.legendary
            && card.subtypes == ["treasure"]
            && np_program_ir::artifacts::token::predefined_ability_token_by_subtype("treasure")
                .is_some()
    }

    fn is_exact_ability_token(&self, card: &CardDefinition) -> bool {
        self.is_exact_ability_token_for_pack(card, self.schema_version)
    }

    fn is_exact_ability_token_for_pack(&self, card: &CardDefinition, _version: u16) -> bool {
        card.token
            && !card.legendary
            && card
                .subtypes
                .first()
                .and_then(|s| {
                    np_program_ir::artifacts::token::predefined_ability_token_by_subtype(s)
                })
                .is_some()
    }
}

impl AdmissionHost for TestCatalog {
    fn operation_requires_v4(&self, _operation: &Operation) -> bool {
        false
    }

    fn operation_requires_v5(&self, _operation: &Operation) -> bool {
        false
    }

    fn operation_requires_v6(&self, _operation: &Operation) -> bool {
        false
    }

    fn validate_token_for_pack(&self, _token: &TokenDefinition, _version: u16) -> bool {
        true
    }
}

pub(crate) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<TestCatalog, Error> {
    fixture_catalog_v6_with_tokens(cards, Vec::new())
}

pub(crate) fn fixture_catalog_v6_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<TestCatalog, Error> {
    TestCatalog::new(6, cards, token_definitions)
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
