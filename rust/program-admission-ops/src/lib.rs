//! Pure ability-body and result-operand admission checks over `np-program-ir`
//! and `np-program-mechanics` descriptors.
//!
//! This crate owns reusable admission predicates, source preparation checks,
//! reanimated-form checks, and result-operand validation without depending on
//! `np-card-program`, pack verification, or live game execution.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod cycle_breakers;
pub mod predicates;
pub mod preparation;
pub mod reanimated_forms;
pub mod result_operands;

pub use cycle_breakers::{
    is_fixed_discard_x_activation, life_gain_draw_payment, scheduled_sacrifice_alternative,
};
pub use np_program_mechanics::artifacts::MechanicsCatalog;
pub use predicates::is_attached_creature_damage_binding;
pub use result_operands::{exact_player_draw_loss_and_counter, validate_result_operands};

use np_game_types::error::{Error, ErrorCode};
use np_program_ir::artifacts::{AbilityDefinition, CardDefinition, CardType, Operation};

/// Read-only view over a card catalog required by admission-op validators.
///
/// Implemented by `np_card_program::artifacts::ProgramRegistry`.
pub trait AdmissionCatalog: MechanicsCatalog {
    fn card(&self, id: &str) -> Option<&CardDefinition>;
    fn ability(&self, id: &str) -> Option<&AbilityDefinition>;
    fn validate_operation(&self, operation: &Operation) -> Result<(), Error>;
    fn is_exact_treasure(&self, card: &CardDefinition) -> bool;
    fn is_exact_ability_token(&self, card: &CardDefinition) -> bool;
    fn is_exact_ability_token_for_pack(&self, card: &CardDefinition, version: u16) -> bool;

    fn initiative_program(&self, take: bool) -> Option<(&CardDefinition, &AbilityDefinition)> {
        let dungeon = np_program_mechanics::vocabulary::dungeon::DungeonId::Undercity;
        let card = self.card(dungeon.oracle_id())?;
        let index = dungeon.room_count() + usize::from(!take);
        let ability = card.abilities.get(index)?;
        (card.card_types == [CardType::Dungeon]
            && *ability == np_program_mechanics::artifacts::dungeon::initiative_ability(take))
            .then_some((card, ability))
    }
}

pub fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

#[cfg(test)]
pub(crate) mod test_support {
    use super::*;
    use np_program_ir::artifacts::{AbilityKind, CardFaceRef, Operation, TargetRequirement};
    use std::collections::BTreeMap;

    pub(crate) struct TestCatalog {
        schema_version: u16,
        cards: Vec<CardDefinition>,
        card_index: BTreeMap<String, usize>,
        ability_index: BTreeMap<String, (usize, bool)>,
    }

    impl TestCatalog {
        pub(crate) fn new(schema_version: u16, cards: Vec<CardDefinition>) -> Self {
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
            Self {
                schema_version,
                cards,
                card_index,
                ability_index,
            }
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

        fn validate_operation(&self, _operation: &Operation) -> Result<(), Error> {
            Ok(())
        }

        fn is_exact_treasure(&self, _card: &CardDefinition) -> bool {
            false
        }

        fn is_exact_ability_token(&self, _card: &CardDefinition) -> bool {
            false
        }

        fn is_exact_ability_token_for_pack(&self, _card: &CardDefinition, _version: u16) -> bool {
            false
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
    }

    pub(crate) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<TestCatalog, Error> {
        Ok(TestCatalog::new(5, cards))
    }

    pub(crate) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<TestCatalog, Error> {
        Ok(TestCatalog::new(6, cards))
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
}
