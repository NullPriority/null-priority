//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::activation::{ActivationAccess, ActivationResult, ActivationTiming};
use super::instruction_path::InstructionPath;
use super::{
    AbilityDefinition, AbilityId, AbilityKind, CardId, CardType,
    Keyword, ManaColor, Operation,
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
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub legendary: bool,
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
///
/// Exposed as `pub` for `np-lowering` token lowering against the single
/// predefined token specification table without exposing `PREDEFINED_TOKENS`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PredefinedTokenKind {
    /// Mana-producing artifact token (`Treasure`, `Gold`).
    AnyColorMana,
    /// Two-color non-sacrificial mana-producing artifact token (`Heartwood`).
    ChoiceMana,
    /// Two-color sacrificial mana with an immediate life result.
    SacrificeChoiceManaLife,
    /// A fixed quantity chosen entirely from one color.
    FixedSingleColorMana,
    /// Restricted mana-producing artifact token (`Powerstone`).
    RestrictedMana,
    /// Stack-resolving non-mana ability token (`Food`, `Clue`, `Map`, `Shard`, `Blood`, `Lander`, `Junk`, `Mutagen`).
    StackAbility,
    /// Fixed creature / artifact-creature archetype (`Germ`, `Walker`).
    FixedCreature,
    /// Recognized predefined token blocked on a missing runtime/artifact primitive.
    Blocked { reason: &'static str },
}

/// Single declarative source of truth for predefined tokens shared between
/// `artifacts::token` validation and `np-lowering`'s token lowering.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PredefinedTokenSpec {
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

pub const PREDEFINED_TOKENS: &[PredefinedTokenSpec] = &[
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
        capability: "token.ability.fixed_blood",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 1,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::StackAbility,
        error: "Blood result lacks its exact typed token discard-and-draw activation",
    },
    PredefinedTokenSpec {
        profile: "one_tap_sac_target_counter_v1",
        subtype: "mutagen",
        type_line: "Token Artifact \u{2014} Mutagen",
        display_text: "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.",
        card_types: &[CardType::Artifact],
        capability: "token.ability.fixed_mutagen",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Sorcery,
        generic: 1,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::StackAbility,
        error: "Mutagen result lacks its exact typed token +1/+1 counter activation",
    },
    PredefinedTokenSpec {
        profile: "two_tap_sac_basic_land_search_v1",
        subtype: "lander",
        type_line: "Token Artifact \u{2014} Lander",
        display_text: "{2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.",
        card_types: &[CardType::Artifact],
        capability: "token.ability.fixed_lander",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Priority,
        generic: 2,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::StackAbility,
        error: "Lander result lacks its exact typed token basic-land search activation",
    },
    PredefinedTokenSpec {
        profile: "tap_sac_exile_top_play_this_turn_v1",
        subtype: "junk",
        type_line: "Token Artifact \u{2014} Junk",
        display_text: "{T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn. Activate only as a sorcery.",
        card_types: &[CardType::Artifact],
        capability: "zone.impulse_access.fixed",
        ability_suffix: "activated:0",
        timing: ActivationTiming::Sorcery,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::StackAbility,
        error: "Junk result lacks its exact typed token single-turn impulse activation",
    },
    PredefinedTokenSpec {
        profile: "tap_red_or_green_mana_v1",
        subtype: "heartwood",
        type_line: "Token Artifact \u{2014} Heartwood",
        display_text: "{T}: Add {R} or {G}.",
        card_types: &[CardType::Artifact],
        capability: "token.creation.red_green_mana_artifact",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::ChoiceMana,
        error: "Heartwood result lacks its exact typed red-or-green token mana activation",
    },
    PredefinedTokenSpec {
        profile: "tap_sac_red_or_green_gain_two_life_v1",
        subtype: "",
        type_line: "Token Artifact",
        display_text: "{T}, Sacrifice this token: Add {R} or {G}. You gain 2 life.",
        card_types: &[CardType::Artifact],
        capability: "mana.activated.fixed_life_gain",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::SacrificeChoiceManaLife,
        error: "Banana result lacks its exact subtype-less sacrifice and mana-with-life-gain activation",
    },
    PredefinedTokenSpec {
        profile: "tap_sac_three_of_one_color_v1",
        subtype: "",
        type_line: "Token Artifact",
        display_text: "{T}, Sacrifice this token: Add three mana of any one color.",
        card_types: &[CardType::Artifact],
        capability: "token.creation.named_fixed_three_mana",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::FixedSingleColorMana,
        error: "Lotus token lacks subtype-less header and three-of-one-color mana output support",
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
        kind: PredefinedTokenKind::RestrictedMana,
        error: "Powerstone result lacks its exact typed restricted token mana activation",
    },
    PredefinedTokenSpec {
        profile: "tap_add_colorless_nonartifact_restriction_indestructible_v1",
        subtype: "vibranium",
        type_line: "Token Artifact \u{2014} Vibranium",
        display_text: "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
        card_types: &[CardType::Artifact],
        capability: "mana.activated.restricted_fixed_output",
        ability_suffix: "mana:0",
        timing: ActivationTiming::Priority,
        generic: 0,
        tap_source: true,
        min_version: 6,
        kind: PredefinedTokenKind::RestrictedMana,
        error: "indestructible restricted-mana result lacks its exact typed token definition",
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

/// Look up a predefined token specification by its `activated_ability_profile`.
///
/// Exposed as `pub` for `np-lowering` so lowering stays pinned to the exact
/// runtime token definitions without duplicating the table.
pub fn predefined_token_by_profile(profile: &str) -> Option<&'static PredefinedTokenSpec> {
    PREDEFINED_TOKENS
        .iter()
        .find(|spec| spec.profile == profile)
}

pub fn predefined_ability_token_by_subtype(
    subtype: &str,
) -> Option<&'static PredefinedTokenSpec> {
    PREDEFINED_TOKENS.iter().find(|spec| {
        spec.subtype == subtype
            && matches!(
                spec.kind,
                PredefinedTokenKind::AnyColorMana
                    | PredefinedTokenKind::ChoiceMana
                    | PredefinedTokenKind::SacrificeChoiceManaLife
                    | PredefinedTokenKind::RestrictedMana
                    | PredefinedTokenKind::StackAbility
            )
    })
}

/// Build the canonical CR 701.50a / 111.10i Incubator transform activated ability
/// (`"{2}: Transform this token."`) for an Incubator token with `token_id`.
pub fn incubator_transform_ability(token_id: &str) -> AbilityDefinition {
    AbilityDefinition {
        id: format!("{token_id}:activated:0"),
        kind: AbilityKind::Activated {
            activation: super::activation::ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: super::activation::ActivationCost {
                    mana: super::ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        },
        targets: Vec::new(),
        instructions: vec![Operation::Transform { target: None }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

/// Build the canonical CR 701.50a / 111.10i Incubator front-face `TokenDefinition`
/// (colorless Artifact — Incubator with `"{2}: Transform this token."`).
pub fn incubator_front_token_definition(
    id: CardId,
    parent_card: CardId,
    parent_ability: AbilityId,
    instruction_path: Option<InstructionPath>,
    definition_sha256: String,
) -> TokenDefinition {
    let transform = incubator_transform_ability(&id);
    TokenDefinition {
        id,
        parent_card,
        parent_ability,
        instruction_path,
        definition_sha256,
        name: "Incubator Token".to_string(),
        card_types: vec![CardType::Artifact],
        legendary: false,
        subtypes: vec!["incubator".to_string()],
        colors: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        abilities: vec![transform],
    }
}

/// Build the canonical CR 701.50a / 111.10i Phyrexian back-face `TokenDefinition`
/// (0/0 colorless Artifact Creature — Phyrexian with no abilities).
pub fn incubator_back_token_definition(
    id: CardId,
    parent_card: CardId,
    parent_ability: AbilityId,
    instruction_path: Option<InstructionPath>,
    definition_sha256: String,
) -> TokenDefinition {
    TokenDefinition {
        id,
        parent_card,
        parent_ability,
        instruction_path,
        definition_sha256,
        name: "Phyrexian Token".to_string(),
        card_types: vec![CardType::Artifact, CardType::Creature],
        legendary: false,
        subtypes: vec!["phyrexian".to_string()],
        colors: Vec::new(),
        power: Some(0),
        toughness: Some(0),
        keywords: Vec::new(),
        abilities: Vec::new(),
    }
}

impl TokenDefinition {
    fn valid_creature_stats(&self, version: u16) -> bool {
        use super::quantity::EffectiveStat;
        let mut power = self.power.is_some();
        let mut toughness = self.toughness.is_some();
        for ability in &self.abilities {
            if let AbilityKind::StatDefinition { definition } = &ability.kind {
                if version < 6 || definition.validate().is_err() {
                    return false;
                }
                let present = match definition.characteristic {
                    EffectiveStat::Power => &mut power,
                    EffectiveStat::Toughness => &mut toughness,
                };
                if *present {
                    return false;
                }
                *present = true;
            }
        }
        power && toughness
    }

}
