//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::{AbilityDefinition, AbilityId, CardId, CardType, Keyword, ManaColor};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenDefinition {
    pub id: CardId,
    pub parent_card: CardId,
    pub parent_ability: AbilityId,
    pub definition_sha256: String,
    pub name: String,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub colors: Vec<ManaColor>,
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
    pub abilities: Vec<AbilityDefinition>,
}

impl TokenDefinition {
    pub fn validate_shape(&self) -> bool {
        let prefix = format!("token:{}:", self.parent_ability);
        let exact_index = self.id.strip_prefix(&prefix).and_then(|raw| {
            let index = raw.parse::<usize>().ok()?;
            (index.to_string() == raw).then_some(index)
        });
        exact_index.is_some()
            && !self.parent_card.is_empty()
            && !self.parent_ability.is_empty()
            && !self.name.trim().is_empty()
            && self.card_types == [CardType::Creature]
            && !self.subtypes.is_empty()
            && self.subtypes.iter().all(|name| !name.trim().is_empty())
            && unique(&self.subtypes)
            && !self.colors.contains(&ManaColor::Colorless)
            && unique(&self.colors)
            && unique(&self.keywords)
            // Executable child abilities are admitted with a separately witnessed
            // producer. Printed fixed keyword traits are present above.
            && self.abilities.is_empty()
    }
}

fn unique<T: Ord>(values: &[T]) -> bool {
    values.iter().collect::<BTreeSet<_>>().len() == values.len()
}
