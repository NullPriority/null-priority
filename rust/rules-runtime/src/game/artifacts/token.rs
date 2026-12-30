//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::activation::{
    ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput,
};
use super::instruction_path::{InstructionPath, MAX_CHILD_DEPTH};
use super::library::LibraryInstruction;
use super::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardId, CardType,
    ControllerRelation, Keyword, ManaColor, Operation, TargetRequirement, unique,
};
use crate::game::state::Zone;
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

/// Admission status for a declarative predefined token entry.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum PredefinedTokenKind {
    /// Mana-producing artifact token (`Treasure`, `Gold`).
    AnyColorMana,
    /// Stack-resolving non-mana ability token (`Food`, `Clue`, `Map`, `Shard`).
    StackAbility,
    /// Fixed creature / artifact-creature archetype (`Germ`, `Walker`).
    FixedCreature,
    /// Recognized predefined token blocked on a missing runtime/artifact primitive.
    Blocked { reason: &'static str },
}

/// Single declarative source of truth for predefined tokens shared between
/// `artifacts::token` validation and `lowering::tokens`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct PredefinedTokenSpec {
    pub profile: &'static str,
    pub subtype: &'static str,
    pub type_line: &'static str,
    pub display_text: &'static str,
    pub card_types: &'static [CardType],
    pub capability: &'static str,
    pub ability_suffix: &'static str,
    pub timing: ActivationTiming,
    pub generic: u16,
    pub tap_source: bool,
    pub min_version: u16,
    pub kind: PredefinedTokenKind,
    pub error: &'static str,
}

pub(crate) const PREDEFINED_TOKENS: &[PredefinedTokenSpec] = &[
    PredefinedTokenSpec {
        profile: "tap_sac_any_color_mana_v1",
        subtype: "treasure",
        type_line: "Token Artifact \u{2014} Treasure",
        display_text: "{T}, Sacrifice this token: Add one mana of any color.",
        card_types: &[CardType::Artifact],
        capability: "mana.activated.fixed_output",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 5,
        kind: PredefinedTokenKind::AnyColorMana,
        error: "Treasure result lacks its exact typed token mana activation",
    },
    PredefinedTokenSpec {
        profile: "sac_any_color_mana_v1",
        subtype: "gold",
        type_line: "Token Artifact \u{2014} Gold",
        display_text: "Sacrifice this token: Add one mana of any color.",
        card_types: &[CardType::Artifact],
        capability: "mana.activated.fixed_output",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: false,
        min_version: 5,
        kind: PredefinedTokenKind::AnyColorMana,
        error: "Gold result lacks its exact typed token mana activation",
    },
    PredefinedTokenSpec {
        profile: "two_tap_sac_gain_three_life_v1",
        subtype: "food",
        type_line: "Token Artifact \u{2014} Food",
        display_text: "{2}, {T}, Sacrifice this token: You gain 3 life.",
        card_types: &[CardType::Artifact],
        capability: "life.change.effect",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: true,
        min_version: 5,
        kind: PredefinedTokenKind::StackAbility,
        error: "Food result lacks its exact typed token life activation",
    },
    PredefinedTokenSpec {
        profile: "two_sac_draw_card_v1",
        subtype: "clue",
        type_line: "Token Artifact \u{2014} Clue",
        display_text: "{2}, Sacrifice this token: Draw a card.",
        card_types: &[CardType::Artifact],
        capability: "zone.draw.library_to_hand",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: false,
        min_version: 5,
        kind: PredefinedTokenKind::StackAbility,
        error: "Clue result lacks its exact typed token draw activation",
    },
    PredefinedTokenSpec {
        profile: "one_tap_sac_explore_controlled_creature_v1",
        subtype: "map",
        type_line: "Token Artifact \u{2014} Map",
        display_text: "{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a sorcery.",
        card_types: &[CardType::Artifact],
        capability: "keyword_action.explore.single",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Sorcery,
        generic: 1,
        tap_source: true,
        min_version: 5,
        kind: PredefinedTokenKind::StackAbility,
        error: "Map result lacks its exact typed token explore activation",
    },
    PredefinedTokenSpec {
        profile: "two_sac_scry_one_draw_one_v1",
        subtype: "shard",
        type_line: "Token Enchantment \u{2014} Shard",
        display_text: "{2}, Sacrifice this token: Scry 1, then draw a card.",
        card_types: &[CardType::Enchantment],
        capability: "zone.draw.library_to_hand",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: false,
        min_version: 6,
        kind: PredefinedTokenKind::StackAbility,
        error: "Shard result lacks its exact typed token scry-and-draw activation",
    },
    PredefinedTokenSpec {
        profile: "fixed_artifact_creature_germ_v1",
        subtype: "germ",
        type_line: "Token Artifact Creature \u{2014} Phyrexian Germ",
        display_text: "",
        card_types: &[CardType::Artifact, CardType::Creature],
        capability: "token.creation.fixed_definition",
        ability_suffix: "",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: false,
        min_version: 5,
        kind: PredefinedTokenKind::FixedCreature,
        error: "Germ token requires a 0/0 black Phyrexian Germ artifact creature definition",
    },
    PredefinedTokenSpec {
        profile: "fixed_creature_walker_v1",
        subtype: "walker",
        type_line: "Token Creature \u{2014} Walker",
        display_text: "",
        card_types: &[CardType::Creature],
        capability: "token.creation.fixed_definition",
        ability_suffix: "",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: false,
        min_version: 2,
        kind: PredefinedTokenKind::FixedCreature,
        error: "Walker token requires a 2/2 colorless Walker creature definition",
    },
    PredefinedTokenSpec {
        profile: "one_tap_sac_discard_draw_card_v1",
        subtype: "blood",
        type_line: "Token Artifact \u{2014} Blood",
        display_text: "{1}, {T}, Discard a card, Sacrifice this token: Draw a card.",
        card_types: &[CardType::Artifact],
        capability: "zone.draw.library_to_hand",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 1,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::Blocked {
            reason: "Blood token requires ActivationCost discard-card cost support",
        },
        error: "Blood token lacks discard-card activation cost support",
    },
    PredefinedTokenSpec {
        profile: "tap_sac_exile_top_play_this_turn_v1",
        subtype: "junk",
        type_line: "Token Artifact \u{2014} Junk",
        display_text: "{T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn. Activate only as a sorcery.",
        card_types: &[CardType::Artifact],
        capability: "zone.impulse_access.single_turn",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Sorcery,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::Blocked {
            reason: "Junk token requires LibraryInstruction::ExileTopAndPermit { count: 1, this_turn }",
        },
        error: "Junk token lacks single-card this-turn impulse exile support",
    },
    PredefinedTokenSpec {
        profile: "tap_add_colorless_nonartifact_restriction_v1",
        subtype: "powerstone",
        type_line: "Token Artifact \u{2014} Powerstone",
        display_text: "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
        card_types: &[CardType::Artifact],
        capability: "mana.activated.fixed_output",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::Blocked {
            reason: "Powerstone token requires ManaSpendRestriction::NonartifactSpellProhibited",
        },
        error: "Powerstone token lacks nonartifact-spell mana spend restriction support",
    },
    PredefinedTokenSpec {
        profile: "two_transform_incubator_v1",
        subtype: "incubator",
        type_line: "Token Artifact \u{2014} Incubator",
        display_text: "{2}: Transform this token.",
        card_types: &[CardType::Artifact],
        capability: "token.creation.transformable_dfc",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: false,
        min_version: 6,
        kind: PredefinedTokenKind::Blocked {
            reason: "Incubator token requires double-faced TokenDefinition and Operation::Transform",
        },
        error: "Incubator token lacks double-faced transform support",
    },
    PredefinedTokenSpec {
        profile: "two_tap_sac_draw_card_v1",
        subtype: "clue",
        type_line: "Token Artifact \u{2014} Clue",
        display_text: "{2}, {T}, Sacrifice this token: Draw a card.",
        card_types: &[CardType::Artifact],
        capability: "zone.draw.library_to_hand",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::Blocked {
            reason: "Tapped Clue-variant activation diverges from CR 111.10f Clue definition",
        },
        error: "Clue variant requires an explicit non-CR tapped Clue activation profile",
    },
];

pub(crate) fn predefined_token_by_profile(profile: &str) -> Option<&'static PredefinedTokenSpec> {
    PREDEFINED_TOKENS
        .iter()
        .find(|spec| spec.profile == profile)
}

pub(crate) fn predefined_ability_token_by_subtype(
    subtype: &str,
) -> Option<&'static PredefinedTokenSpec> {
    PREDEFINED_TOKENS.iter().find(|spec| {
        spec.subtype == subtype
            && matches!(
                spec.kind,
                PredefinedTokenKind::AnyColorMana | PredefinedTokenKind::StackAbility
            )
    })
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
                    && is_uncolored_predefined_header(
                        &self.card_types,
                        &self.colors,
                        &self.keywords,
                        self.power,
                        self.toughness,
                    )
                    && exact_predefined_ability_token(
                        &self.id,
                        &self.card_types,
                        &self.subtypes,
                        &self.abilities,
                        Some(version),
                    ))
    }
}

fn is_uncolored_predefined_header(
    card_types: &[CardType],
    colors: &[ManaColor],
    keywords: &[Keyword],
    power: Option<i32>,
    toughness: Option<i32>,
) -> bool {
    (card_types == [CardType::Artifact] || card_types == [CardType::Enchantment])
        && colors.is_empty()
        && keywords.is_empty()
        && power.is_none()
        && toughness.is_none()
}

fn exact_predefined_ability_token(
    id: &str,
    card_types: &[CardType],
    subtypes: &[String],
    abilities: &[AbilityDefinition],
    min_version_check: Option<u16>,
) -> bool {
    let [subtype] = subtypes else {
        return false;
    };
    let Some(spec) = predefined_ability_token_by_subtype(subtype) else {
        return false;
    };
    if let Some(version) = min_version_check {
        if version < spec.min_version {
            return false;
        }
    }
    if card_types != spec.card_types {
        return false;
    }
    let [ability] = abilities else {
        return false;
    };
    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    if ability.id != format!("{id}:{}", spec.ability_suffix)
        || ability.costs.is_some()
        || !ability.modes.is_empty()
        || activation.access != ActivationAccess::BattlefieldController
        || activation.timing != spec.timing
        || activation.cost.tap_source != spec.tap_source
        || !activation.cost.sacrifice_source
        || activation.cost.mana.generic != spec.generic
        || activation.cost.mana.colored != [0; 6]
        || activation.spend_restriction.is_some()
        || activation.requirements != Default::default()
    {
        return false;
    }

    match spec.subtype {
        "map" => {
            ability.targets.len() == 1
                && matches!(
                    &ability.targets[0],
                    TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Battlefield]
                            && predicate.controller == ControllerRelation::ContextController
                            && predicate.types_any == [CardType::Creature]
                )
                && activation.result == ActivationResult::Stack
                && ability.instructions
                    == [Operation::Library {
                        instruction: LibraryInstruction::Explore { target: Some(0) },
                    }]
        }
        "treasure" | "gold" => {
            ability.targets.is_empty()
                && ability.instructions.is_empty()
                && is_any_color_mana(&activation.result)
        }
        "food" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions == [Operation::GainLife { amount: 3 }]
        }
        "clue" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions == [Operation::Draw { amount: 1 }]
        }
        "shard" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions
                    == [
                        Operation::Library {
                            instruction: LibraryInstruction::Scry { count: 1 },
                        },
                        Operation::Draw { amount: 1 },
                    ]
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
    is_uncolored_predefined_header(
        &card.card_types,
        &card.colors,
        &card.keywords,
        card.power,
        card.toughness,
    ) && exact_predefined_ability_token(
        &card.id,
        &card.card_types,
        &card.subtypes,
        &card.abilities,
        None,
    )
}

pub(crate) fn is_exact_ability_token_for_pack(card: &CardDefinition, version: u16) -> bool {
    is_uncolored_predefined_header(
        &card.card_types,
        &card.colors,
        &card.keywords,
        card.power,
        card.toughness,
    ) && exact_predefined_ability_token(
        &card.id,
        &card.card_types,
        &card.subtypes,
        &card.abilities,
        Some(version),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ManaCost;
    use crate::game::artifacts::activation::ActivationSpec;
    use std::collections::BTreeSet;

    fn make_token(
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<ManaColor>,
        power: Option<i32>,
        toughness: Option<i32>,
        abilities: Vec<AbilityDefinition>,
    ) -> TokenDefinition {
        TokenDefinition {
            id: "token:card:resolve:0:0".to_string(),
            parent_card: "card".to_string(),
            parent_ability: "card:resolve:0".to_string(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Test Token".to_string(),
            card_types,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            colors,
            power,
            toughness,
            keywords: Vec::new(),
            abilities,
        }
    }

    fn ability_from_spec(
        token_id: &str,
        spec: &PredefinedTokenSpec,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
        result: ActivationResult,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{token_id}:{}", spec.ability_suffix),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: spec.timing,
                    cost: super::super::activation::ActivationCost {
                        mana: ManaCost {
                            generic: spec.generic,
                            colored: [0; 6],
                        },
                        tap_source: spec.tap_source,
                        sacrifice_source: true,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn predefined_token_profiles_are_unique() {
        let mut profiles = BTreeSet::new();
        for spec in PREDEFINED_TOKENS {
            assert!(profiles.insert(spec.profile), "duplicate profile {}", spec.profile);
        }
    }

    #[test]
    fn artifact_and_enchantment_ability_tokens_validate_by_pack_version() {
        let token_id = "token:card:resolve:0:0";
        let shard = predefined_token_by_profile("two_sac_scry_one_draw_one_v1").unwrap();
        let shard_def = make_token(
            shard.card_types.to_vec(),
            vec![shard.subtype],
            Vec::new(),
            None,
            None,
            vec![ability_from_spec(
                token_id,
                shard,
                Vec::new(),
                vec![
                    Operation::Library {
                        instruction: LibraryInstruction::Scry { count: 1 },
                    },
                    Operation::Draw { amount: 1 },
                ],
                ActivationResult::Stack,
            )],
        );
        assert!(!shard_def.validate_for_pack(5));
        assert!(shard_def.validate_for_pack(6));

        let shard_card = CardDefinition {
            id: shard_def.id.clone(),
            name: shard_def.name.clone(),
            card_types: shard_def.card_types.clone(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: true,
            subtypes: shard_def.subtypes.clone(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: shard_def.abilities.clone(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: false,
            },
        };
        assert!(!is_exact_ability_token_for_pack(&shard_card, 5));
        assert!(is_exact_ability_token_for_pack(&shard_card, 6));

        let wrong_type = make_token(
            vec![CardType::Artifact],
            vec![shard.subtype],
            Vec::new(),
            None,
            None,
            shard_def.abilities.clone(),
        );
        assert!(!wrong_type.validate_for_pack(6));

        let food = predefined_token_by_profile("two_tap_sac_gain_three_life_v1").unwrap();
        let food_def = make_token(
            food.card_types.to_vec(),
            vec![food.subtype],
            Vec::new(),
            None,
            None,
            vec![ability_from_spec(
                token_id,
                food,
                Vec::new(),
                vec![Operation::GainLife { amount: 3 }],
                ActivationResult::Stack,
            )],
        );
        assert!(!food_def.validate_for_pack(4));
        assert!(food_def.validate_for_pack(5));
    }

    #[test]
    fn fixed_germ_and_walker_tokens_and_blocked_profiles() {
        let germ = make_token(
            vec![CardType::Artifact, CardType::Creature],
            vec!["germ", "phyrexian"],
            vec![ManaColor::Black],
            Some(0),
            Some(0),
            Vec::new(),
        );
        assert!(!germ.validate_for_pack(4));
        assert!(germ.validate_for_pack(5));

        let walker = make_token(
            vec![CardType::Creature],
            vec!["walker"],
            Vec::new(),
            Some(2),
            Some(2),
            Vec::new(),
        );
        assert!(walker.validate_for_pack(4));

        for profile in [
            "one_tap_sac_discard_draw_card_v1",
            "tap_sac_exile_top_play_this_turn_v1",
            "tap_add_colorless_nonartifact_restriction_v1",
            "two_transform_incubator_v1",
            "two_tap_sac_draw_card_v1",
        ] {
            let spec = predefined_token_by_profile(profile).unwrap();
            assert!(matches!(spec.kind, PredefinedTokenKind::Blocked { reason } if !reason.is_empty()));
        }
    }
}
