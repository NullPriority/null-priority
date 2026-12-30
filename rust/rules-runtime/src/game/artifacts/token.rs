//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::activation::{
    ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput,
};
use super::instruction_path::{InstructionPath, MAX_CHILD_DEPTH};
use super::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardId, CardType, Keyword,
    ManaColor, unique,
};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenDefinition {
    pub id: CardId,
    pub parent_card: CardId,
    pub parent_ability: AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub instruction_path: Option<InstructionPath>,
    pub definition_sha256: String,
    pub name: String,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub colors: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub abilities: Vec<AbilityDefinition>,
}

impl TokenDefinition {
    pub fn validate_shape(&self) -> bool {
        self.validate_for_pack(4)
    }

    pub fn validate_for_pack(&self, version: u16) -> bool {
        let prefix = format!("token:{}:", self.parent_ability);
        let exact_index = self.id.strip_prefix(&prefix).and_then(|raw| {
            let index = raw.parse::<usize>().ok()?;
            (index.to_string() == raw).then_some(index)
        });
        let has_address = self
            .instruction_path
            .as_ref()
            .map_or(exact_index.is_some(), |path| {
                path.children().len() <= MAX_CHILD_DEPTH
            });
        has_address
            && !self.parent_card.is_empty()
            && !self.parent_ability.is_empty()
            && !self.name.trim().is_empty()
            && !self.subtypes.is_empty()
            && self.subtypes.iter().all(|name| !name.trim().is_empty())
            && unique(&self.subtypes)
            && !self.colors.contains(&ManaColor::Colorless)
            && unique(&self.colors)
            && unique(&self.keywords)
            && ((self.card_types == [CardType::Creature]
                || version == 5 && self.card_types == [CardType::Artifact, CardType::Creature])
                && self.power.is_some()
                && self.toughness.is_some()
                && self.abilities.is_empty()
                || version == 5
                    && self.card_types == [CardType::Artifact]
                    && self.subtypes == [String::from("treasure")]
                    && self.colors.is_empty()
                    && self.keywords.is_empty()
                    && self.power.is_none()
                    && self.toughness.is_none()
                    && exact_treasure_ability(&self.id, &self.abilities))
    }
}

fn exact_treasure_ability(id: &str, abilities: &[AbilityDefinition]) -> bool {
    let [ability] = abilities else {
        return false;
    };
    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    ability.id == format!("{id}:mana:0")
        && ability.targets.is_empty()
        && ability.instructions.is_empty()
        && ability.costs.is_none()
        && ability.modes.is_empty()
        && activation.access == ActivationAccess::BattlefieldController
        && activation.timing == ActivationTiming::Priority
        && activation.cost.tap_source
        && activation.cost.sacrifice_source
        && activation.cost.mana.generic == 0
        && activation.cost.mana.colored == [0; 6]
        && activation.spend_restriction.is_none()
        && activation.requirements == Default::default()
        && matches!(&activation.result, ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
            if colors == &[ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green])
}

pub(crate) fn is_exact_treasure(card: &CardDefinition) -> bool {
    card.card_types == [CardType::Artifact]
        && card.subtypes == [String::from("treasure")]
        && card.colors.is_empty()
        && card.keywords.is_empty()
        && card.power.is_none()
        && card.toughness.is_none()
        && exact_treasure_ability(&card.id, &card.abilities)
}
