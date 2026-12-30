//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::activation::{
    ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput,
};
use super::instruction_path::{InstructionPath, MAX_CHILD_DEPTH};
use super::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardId, CardType, Keyword,
    ManaColor, Operation, unique,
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
        let has_address = self.instruction_path.as_ref().map_or_else(
            || {
                super::derivative_address::parse_flat_derivative_index(
                    &self.id,
                    &self.parent_ability,
                )
                .is_some()
            },
            |path| path.children().len() <= MAX_CHILD_DEPTH,
        );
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
                || version >= 5 && self.card_types == [CardType::Artifact, CardType::Creature])
                && self.power.is_some()
                && self.toughness.is_some()
                && self.abilities.is_empty()
                || version >= 5
                    && is_uncolored_artifact_header(
                        &self.card_types,
                        &self.colors,
                        &self.keywords,
                        self.power,
                        self.toughness,
                    )
                    && exact_predefined_ability_token(&self.id, &self.subtypes, &self.abilities))
    }
}

fn is_uncolored_artifact_header(
    card_types: &[CardType],
    colors: &[ManaColor],
    keywords: &[Keyword],
    power: Option<i32>,
    toughness: Option<i32>,
) -> bool {
    card_types == [CardType::Artifact]
        && colors.is_empty()
        && keywords.is_empty()
        && power.is_none()
        && toughness.is_none()
}

fn exact_predefined_ability_token(
    id: &str,
    subtypes: &[String],
    abilities: &[AbilityDefinition],
) -> bool {
    let [subtype] = subtypes else {
        return false;
    };
    let [ability] = abilities else {
        return false;
    };
    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    if ability.costs.is_some()
        || !ability.modes.is_empty()
        || activation.access != ActivationAccess::BattlefieldController
        || !activation.cost.sacrifice_source
        || activation.cost.mana.colored != [0; 6]
        || activation.spend_restriction.is_some()
        || activation.requirements != Default::default()
    {
        return false;
    }
    if subtype == "map" {
        return ability.id == format!("{id}:activated:0")
            && ability.targets.len() == 1
            && matches!(
                &ability.targets[0],
                super::TargetRequirement::Object { predicate }
                    if predicate.zones == [crate::game::state::Zone::Battlefield]
                        && predicate.controller == super::ControllerRelation::ContextController
                        && predicate.types_any == [CardType::Creature]
            )
            && activation.timing == ActivationTiming::Sorcery
            && activation.cost.tap_source
            && activation.cost.mana.generic == 1
            && activation.result == ActivationResult::Stack
            && ability.instructions
                == [Operation::Library {
                    instruction: super::library::LibraryInstruction::Explore { target: Some(0) },
                }];
    }
    if !ability.targets.is_empty() || activation.timing != ActivationTiming::Priority {
        return false;
    }
    match subtype.as_str() {
        "treasure" => {
            ability.id == format!("{id}:mana:0")
                && ability.instructions.is_empty()
                && activation.cost.tap_source
                && activation.cost.mana.generic == 0
                && is_any_color_mana(&activation.result)
        }
        "gold" => {
            ability.id == format!("{id}:mana:0")
                && ability.instructions.is_empty()
                && !activation.cost.tap_source
                && activation.cost.mana.generic == 0
                && is_any_color_mana(&activation.result)
        }
        "food" => {
            ability.id == format!("{id}:activated:0")
                && activation.cost.tap_source
                && activation.cost.mana.generic == 2
                && activation.result == ActivationResult::Stack
                && ability.instructions == [Operation::GainLife { amount: 3 }]
        }
        "clue" => {
            ability.id == format!("{id}:activated:0")
                && !activation.cost.tap_source
                && activation.cost.mana.generic == 2
                && activation.result == ActivationResult::Stack
                && ability.instructions == [Operation::Draw { amount: 1 }]
        }
        _ => false,
    }
}

fn is_any_color_mana(result: &ActivationResult) -> bool {
    matches!(result, ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
        if colors == &[ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green])
}

pub(crate) fn is_exact_treasure(card: &CardDefinition) -> bool {
    matches!(card.subtypes.as_slice(), [subtype] if subtype == "treasure")
        && is_exact_ability_token(card)
}

#[allow(dead_code)]
pub(crate) fn is_exact_ability_token(card: &CardDefinition) -> bool {
    is_uncolored_artifact_header(
        &card.card_types,
        &card.colors,
        &card.keywords,
        card.power,
        card.toughness,
    ) && exact_predefined_ability_token(&card.id, &card.subtypes, &card.abilities)
}
