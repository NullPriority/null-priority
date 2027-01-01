//! Source-pinned definitions for nonphysical objects created by card instructions.

use super::activation::{
    ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput,
    ManaSpendRestriction,
};
use super::cost::{CostSpec, ObjectCost};
use super::instruction_path::{InstructionPath, MAX_CHILD_DEPTH};
use super::library::{BasicLandDestination, ImpulseDuration, LibraryInstruction};
use super::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardId, CardType,
    ControllerRelation, CounterKind, Keyword, ManaColor, Operation, TargetRequirement, unique,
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

pub(crate) fn predefined_ability_token_by_subtype(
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
        if self.subtypes == ["aura"] || self.subtypes.is_empty() {
            return version >= 6 && has_address && !self.parent_card.is_empty()
                && !self.parent_ability.is_empty() && !self.name.trim().is_empty()
                && self.keywords.is_empty() && !self.legendary && self.power.is_none() && self.toughness.is_none()
                && ((self.subtypes == ["aura"] && self.card_types == [CardType::Enchantment]
                    && self.colors == [ManaColor::White] && exact_armor(&self.id,&self.abilities))
                    || (self.subtypes.is_empty() && self.card_types == [CardType::Artifact]
                        && self.colors.is_empty()
                        && (exact_artifact_departure(&self.id, &self.abilities)
                            || exact_predefined_ability_token(
                                &self.id, &self.card_types, &self.subtypes, &self.abilities, Some(version)))));
        }
        if self.subtypes == ["aura", "role"] {
            return has_address && !self.parent_card.is_empty() && !self.parent_ability.is_empty()
                && exact_role(&self.id, &self.name, &self.card_types, &self.colors, &self.keywords,
                    self.legendary, self.power, self.toughness, &self.abilities, version);
        }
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
            && (exact_equipment_token(version, &self.id, self.legendary, &self.card_types, &self.subtypes,
                &self.colors, &self.keywords, self.power, self.toughness, &self.abilities)
                || (self.card_types == [CardType::Creature]
                || version >= 5 && self.card_types == [CardType::Artifact, CardType::Creature]
                || version >= 6 && is_valid_compound_creature_token_types(&self.card_types))
                && (!self.legendary || version >= 6)
                && self.valid_creature_stats(version)
                && valid_creature_token_abilities(&self.id, &self.abilities, version)
                || version >= 5
                    && !self.legendary
                    && is_predefined_ability_header(
                        &self.card_types,
                        &self.subtypes,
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

pub(super) fn armor_enchant(id: &str) -> super::AuraEnchant {
    super::AuraEnchant {
        ability: format!("{id}:static:front:n1"), player: None,
        predicate: Some(super::ObjectPredicate {
            zones: vec![Zone::Battlefield], exclude_source:true, ..Default::default()
        }),
    }
}

fn exact_armor(id:&str, abilities:&[AbilityDefinition]) -> bool {
    matches!(abilities,[ab] if ab.id == format!("{id}:armor")
        && ab.kind == AbilityKind::UmbraArmor && ab.has_no_extras() && ab.target_groups.is_empty()
        && !ab.has_mode_shape())
}

fn exact_artifact_departure(id:&str, abilities:&[AbilityDefinition]) -> bool {
    use crate::game::events::{SourceRoster,Timing,ZoneTiming,SubjectRelation,Cardinality};
    let [ab] = abilities else { return false };
    let AbilityKind::Triggered { event:super::TriggerEvent::Subscription(sub) } = &ab.kind
        else { return false };
    ab.id == format!("{id}:departure") && ab.costs.is_none() && !ab.has_mode_shape()
        && ab.target_groups.is_empty() && ab.targets==[TargetRequirement::AnyTarget]
        && ab.instructions==[Operation::Damage { amount:2,target:0 }]
        && sub.source==SourceRoster::Battlefield && sub.cardinality==Cardinality::EachMember
        && sub.limit.is_none() && sub.intervening.is_none()
        && matches!(&sub.timing, Timing::Zone {
            transition:ZoneTiming::Leave, subject:SubjectRelation::Source,
            predicate, token:None, mana_value_at_most:None, equipped:None,
        } if predicate == &super::ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() })
}

/// An Equipment token is a fixed attached modifier and a token-local Equip
/// action. Never admit an arbitrary artifact by virtue of its subtype.
#[allow(clippy::too_many_arguments)]
fn exact_equipment_token(
    version: u16,
    id: &str,
    legendary: bool,
    types: &[CardType],
    subtypes: &[String],
    colors: &[ManaColor],
    keywords: &[Keyword],
    power: Option<i32>,
    toughness: Option<i32>,
    abilities: &[AbilityDefinition],
) -> bool {
    let (attached, equip, attack) = match abilities {
        [attached, equip] if colors.is_empty() => (attached, equip, None),
        [attached, equip, attack] if legendary && colors == [ManaColor::White]
            && exact_equipment_attack_child(id, attack) => (attached, equip, Some(attack)),
        _ => return false,
    };
    let AbilityKind::Continuous { modifier } = &attached.kind else { return false };
    let AbilityKind::Activated { activation } = &equip.kind else { return false };
    let super::continuous::RecipientBinding::AttachedObject { predicate } = &modifier.recipients
    else { return false };
    version >= 6
        && types == [CardType::Artifact]
        && subtypes == ["equipment"]
        && keywords.is_empty()
        && power.is_none()
        && toughness.is_none()
        && attached.id == format!("{id}:static:0")
        && attached.has_no_extras()
        && abilities.iter().all(|a| a.target_groups.is_empty()
            && a.mode_count.is_none() && a.min_modes.is_none() && a.max_modes.is_none()
            && !a.allow_repeat_modes)
        && modifier.validate().is_ok()
        && *predicate == (super::ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        })
        && modifier.modifier.granted_abilities.is_empty()
        && modifier.modifier.remove_keywords.is_empty()
        && modifier.modifier.protection.is_empty()
        && equip.id == format!("{id}:activated:1")
        && equip.costs.is_none()
        && equip.modes.is_empty()
        && super::validation::ordinary_equip(equip)
        && !activation.cost.requires_v6()
        && activation.cost.mana.colored == [0; 6]
        && matches!(activation.cost.mana.generic, 1 | 2)
        && (attack.is_none() || (modifier.modifier.power == 2 && modifier.modifier.toughness == 0
            && modifier.modifier.keywords.is_empty() && activation.cost.mana.generic == 2))
}

pub(super) fn exact_equipment_attack_child(id: &str, attack: &AbilityDefinition) -> bool {
    use super::{ObjectPredicate, Operation, TargetRequirement, TriggerEvent, object_predicate::ControllerSeatBinding};
    use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    attack.id == format!("{id}:attack:2")
        && matches!(attack.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None, intervening: None,
            timing: Timing::Attack { subject: AttackSubject::SealedAttachedCreature },
        }) })
        && attack.targets == [TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller_seat: Some(ControllerSeatBinding::DefendingPlayer), ..Default::default()
        }}]
        && attack.instructions == [Operation::TapTarget { target: 0 }]
        && attack.target_groups.is_empty() && !attack.has_mode_shape() && attack.costs.is_none()
}

fn is_valid_compound_creature_token_types(card_types: &[CardType]) -> bool {
    if !card_types.contains(&CardType::Creature) || !unique(card_types) {
        return false;
    }
    let only_allowed = card_types.iter().all(|card_type| {
        matches!(
            card_type,
            CardType::Artifact | CardType::Creature | CardType::Enchantment | CardType::Land
        )
    });
    if !only_allowed {
        return false;
    }
    let has_artifact = card_types.contains(&CardType::Artifact);
    let has_enchantment = card_types.contains(&CardType::Enchantment);
    let has_land = card_types.contains(&CardType::Land);
    matches!(
        (has_artifact, has_enchantment, has_land),
        (true, false, false) | (false, true, false) | (true, true, false) | (false, false, true)
    )
}

/// Shared by source-slot verification and live mana production. This
/// activation pays only by sacrificing the creature, never by tapping it.
pub(crate) fn is_sacrifice_for_colorless(
    id: &str,
    types: &[CardType],
    child: &AbilityDefinition,
) -> bool {
    let mut expected = super::ActivationSpec::from_v1(super::ManaColor::Colorless);
    expected.cost.tap_source = false;
    expected.cost.sacrifice_source = true;
    types == [CardType::Creature]
        && child.id == format!("{id}:mana:0")
        && child.kind == (super::AbilityKind::Activated { activation: expected })
        && child.has_no_extras()
        && child.target_groups.is_empty()
        && !child.has_mode_shape()
}

fn valid_creature_token_abilities(
    id: &str,
    abilities: &[AbilityDefinition],
    version: u16,
) -> bool {
    if abilities.is_empty() {
        return true;
    }
    if version < 6 {
        return false;
    }
    let mut seen = std::collections::BTreeSet::new();
    abilities.iter().all(|ability| {
        seen.insert(ability.id.as_str())
            && ability.has_valid_id_prefix(id)
            && !ability.id.ends_with(':')
            && !matches!(ability.kind, AbilityKind::Spell)
    })
}

/// Roles share one implicit enchant-creature declaration; the derivative
/// does not need a fake spell or an additional serialized enchant operand.
pub(super) fn role_enchant(id: &str) -> super::AuraEnchant {
    super::AuraEnchant {
        ability: format!("{id}:static:front:n1"),
        predicate: Some(super::attachment::creature_predicate(ControllerRelation::Any, true)),
        player: None,
    }
}

#[allow(clippy::too_many_arguments)]
fn exact_role(
    id: &str, name: &str, card_types: &[CardType], colors: &[ManaColor],
    keywords: &[Keyword], legendary: bool, power: Option<i32>, toughness: Option<i32>,
    abilities: &[AbilityDefinition], version: u16,
) -> bool {
    use super::continuous::{AttachedFormChange, GrantedAbility, RecipientBinding};
    let ability = match (name, abilities) {
        ("Wicked", [modifier, trigger]) if exact_wicked_trigger(id, trigger) => modifier,
        ("Monster" | "Royal" | "Cursed" | "Virtuous", [modifier]) => modifier,
        _ => return false,
    };
    if version < 6 || card_types != [CardType::Enchantment]
        || !colors.is_empty() || !keywords.is_empty() || legendary
        || power.is_some() || toughness.is_some()
        || ability.id != format!("{id}:role:modifier")
        || !ability.has_no_extras() || !ability.target_groups.is_empty()
        || ability.mode_count.is_some() || ability.min_modes.is_some()
        || ability.max_modes.is_some() || ability.allow_repeat_modes
    {
        return false;
    }
    let base = match (&ability.kind, name) {
        (AbilityKind::Continuous { modifier }, "Wicked")
            if modifier.validate().is_ok() && modifier.modifier.keywords.is_empty() => modifier,
        (AbilityKind::Continuous { modifier }, "Monster")
            if modifier.validate().is_ok() && modifier.modifier.keywords == [Keyword::Trample] => modifier,
        (AbilityKind::QualifiedContinuous { modifier }, "Cursed")
            if modifier.validate(version).is_ok()
                && modifier.form_changes == [AttachedFormChange::SetBasePowerToughness { base_power: 1, base_toughness: 1 }]
                && modifier.base.modifier.keywords.is_empty() => {
            let mut remainder = modifier.clone();
            remainder.form_changes.clear();
            if remainder.has_qualifier() || remainder.exclude_recipient_from_quantity {
                return false;
            }
            &modifier.base
        }
        (AbilityKind::QualifiedContinuous { modifier }, "Virtuous")
            if modifier.validate(version).is_ok()
                && modifier.quantity == Some(virtuous_role_quantity())
                && modifier.base.modifier.keywords.is_empty() => {
            let mut remainder = modifier.clone();
            remainder.quantity = None;
            if remainder.has_qualifier() || remainder.exclude_recipient_from_quantity {
                return false;
            }
            &modifier.base
        }
        (AbilityKind::QualifiedContinuous { modifier }, "Royal")
            if modifier.validate(version).is_ok()
                && modifier.granted_abilities == [GrantedAbility::WardGeneric { mana_cost: 1 }]
                && modifier.base.modifier.keywords.is_empty() => {
            let mut remainder = modifier.clone();
            remainder.granted_abilities.clear();
            if remainder.has_qualifier() || remainder.exclude_recipient_from_quantity {
                return false;
            }
            &modifier.base
        }
        _ => return false,
    };
    let delta = if matches!(name, "Cursed" | "Virtuous") { 0 } else { 1 };
    base.modifier.power == delta && base.modifier.toughness == delta
        && base.modifier.granted_abilities.is_empty()
        && base.modifier.remove_keywords.is_empty()
        && base.modifier.protection.is_empty()
        && matches!(&base.recipients, RecipientBinding::AttachedObject { predicate }
            if *predicate == super::attachment::creature_predicate(ControllerRelation::Any, false))
}

pub(crate) fn virtuous_role_quantity() -> super::quantity::QuantityModifier {
    use super::quantity::{QuantityModifier, QueryDomain, QueryQuantity, QueryReduction};
    QuantityModifier {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: super::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Enchantment],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        },
        power_per: 1,
        toughness_per: 1,
    }
}

fn exact_wicked_trigger(id: &str, trigger: &AbilityDefinition) -> bool {
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use super::{ObjectPredicate, TriggerEvent};
    use super::recipient::{CompanionGain, LifeBatch, RecipientRef};
    use super::quantity::AmountExpr;
    let expected_event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::PutIntoGraveyard,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None,
        },
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
    });
    trigger.id == format!("{id}:role:departure")
        && trigger.kind == (AbilityKind::Triggered { event: expected_event })
        && trigger.instructions == [Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1), losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        }]
        && trigger.targets.is_empty() && trigger.target_groups.is_empty()
        && trigger.costs.is_none() && trigger.modes.is_empty()
        && trigger.mode_count.is_none() && trigger.min_modes.is_none()
        && trigger.max_modes.is_none() && !trigger.allow_repeat_modes
}

fn is_predefined_ability_header(
    card_types: &[CardType],
    subtypes: &[String],
    colors: &[ManaColor],
    keywords: &[Keyword],
    power: Option<i32>,
    toughness: Option<i32>,
) -> bool {
    let expected_colors: &[ManaColor] = match subtypes {
        [subtype] if subtype == "heartwood" => &[ManaColor::Red, ManaColor::Green],
        _ => &[],
    };
    (card_types == [CardType::Artifact] || card_types == [CardType::Enchantment])
        && colors == expected_colors
        && unique(keywords)
        && (subtypes != ["vibranium"] || keywords == [Keyword::Indestructible])
        && power.is_none()
        && toughness.is_none()
}

/// Return the canonical discard cost specification for predefined Blood tokens.
///
/// Exposed as `pub` for `np-lowering` to match `artifacts::token` validation exactly.
pub fn blood_discard_cost() -> CostSpec {
    CostSpec {
        objects: vec![ObjectCost::Discard],
        x_units: 0,
        kicker: None,
        addons: Vec::new(),
        payment_modifiers: Vec::new(),
        extended_mana: None,
        ..Default::default()
    }
}

pub fn exact_three_of_one_color() -> ActivationResult {
    ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
        amount: 3, domain: super::activation::ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
    })
}

fn exact_predefined_ability_token(
    id: &str,
    card_types: &[CardType],
    subtypes: &[String],
    abilities: &[AbilityDefinition],
    min_version_check: Option<u16>,
) -> bool {
    let subtype = match subtypes {
        [subtype] if !subtype.is_empty() => subtype.as_str(),
        [] => "",
        _ => return false,
    };
    let Some(spec) = (if subtype.is_empty() && matches!(abilities, [ability]
        if matches!(&ability.kind, AbilityKind::Activated { activation }
            if matches!(activation.result, ActivationResult::Mana(ManaOutput::MultipleOfOneColor { .. }))))
    {
        PREDEFINED_TOKENS.iter().find(|spec| spec.kind == PredefinedTokenKind::FixedSingleColorMana)
    } else {
        predefined_ability_token_by_subtype(subtype)
    }) else {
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
    let is_restricted_mana = spec.kind == PredefinedTokenKind::RestrictedMana;
    let is_choice_mana = spec.kind == PredefinedTokenKind::ChoiceMana;
    let sacrifice_mana_life = spec.kind == PredefinedTokenKind::SacrificeChoiceManaLife;
    let expected_requirements = super::activation_requirements::ActivationRequirements {
        mana_life_gain: sacrifice_mana_life.then_some(super::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice),
        ..Default::default()
    };
    let expected_sacrifice = !is_restricted_mana && !is_choice_mana;
    let expected_spend_restriction = is_restricted_mana
        .then_some(ManaSpendRestriction::NonartifactSpellProhibited);
    let expected_costs = (spec.subtype == "blood").then(blood_discard_cost);
    if ability.id != format!("{id}:{}", spec.ability_suffix)
        || ability.costs != expected_costs
        || !ability.modes.is_empty()
        || activation.access != ActivationAccess::BattlefieldController
        || activation.timing != spec.timing
        || activation.cost.tap_source != spec.tap_source
        || activation.cost.sacrifice_source != expected_sacrifice
        || activation.cost.mana.generic != spec.generic
        || activation.cost.mana.colored != [0; 6]
        || activation.spend_restriction != expected_spend_restriction
        || activation.requirements != expected_requirements
    {
        return false;
    }

    if spec.kind == PredefinedTokenKind::FixedSingleColorMana {
        return ability.targets.is_empty() && ability.target_groups.is_empty()
            && !ability.has_mode_shape() && ability.instructions.is_empty()
            && activation.result == exact_three_of_one_color()
            && !activation.cost.requires_v6() && activation.validate_for_version(None, 6).is_ok();
    }
    if sacrifice_mana_life {
        return ability.targets.is_empty() && ability.target_groups.is_empty()
            && !ability.has_mode_shape() && ability.instructions.is_empty()
            && activation.result == ActivationResult::Mana(ManaOutput::OneFrom(
                super::activation::ManaColorDomain::FixedColors(vec![ManaColor::Red, ManaColor::Green])
            )) && activation.validate_for_version(None, 6).is_ok();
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
        "heartwood" => {
            ability.targets.is_empty()
                && ability.instructions.is_empty()
                && is_red_or_green_mana(&activation.result)
        }
        "powerstone" => {
            ability.targets.is_empty()
                && ability.instructions.is_empty()
                && is_colorless_mana(&activation.result)
        }
        "vibranium" => {
            ability.targets.is_empty()
                && ability.target_groups.is_empty()
                && ability.instructions.is_empty()
                && activation.result == ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
        }
        "food" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions == [Operation::GainLife { amount: 3 }]
        }
        "clue" | "blood" => {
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
        "mutagen" => {
            ability.targets == [TargetRequirement::Creature]
                && activation.result == ActivationResult::Stack
                && ability.instructions
                    == [Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }]
        }
        "lander" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions
                    == [Operation::Library {
                        instruction: LibraryInstruction::SearchBasicLand {
                            destination: BasicLandDestination::BattlefieldTapped,
                        },
                    }]
        }
        "junk" => {
            ability.targets.is_empty()
                && activation.result == ActivationResult::Stack
                && ability.instructions
                    == [Operation::Library {
                        instruction: LibraryInstruction::ExileTopAndPermit {
                            count: 1,
                            graveyard_free: false,
                            duration: ImpulseDuration::ThisTurn,
                        },
                    }]
        }
        _ => false,
    }
}

fn is_any_color_mana(result: &ActivationResult) -> bool {
    matches!(result, ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
        if colors == &[ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green])
}

fn is_red_or_green_mana(result: &ActivationResult) -> bool {
    matches!(result, ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
        if colors == &[ManaColor::Red, ManaColor::Green])
}

fn is_colorless_mana(result: &ActivationResult) -> bool {
    matches!(
        result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
    ) || matches!(
        result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
            if colors == &[ManaColor::Colorless]
    )
}

pub(crate) fn is_exact_treasure(card: &CardDefinition) -> bool {
    matches!(card.subtypes.as_slice(), [subtype] if subtype == "treasure")
        && is_exact_ability_token(card)
}

#[allow(dead_code)]
pub(crate) fn is_exact_ability_token(card: &CardDefinition) -> bool {
    !card.legendary
        && is_predefined_ability_header(
            &card.card_types,
            &card.subtypes,
            &card.colors,
            &card.keywords,
            card.power,
            card.toughness,
        )
        && exact_predefined_ability_token(
            &card.id,
            &card.card_types,
            &card.subtypes,
            &card.abilities,
            None,
        )
}

pub(crate) fn is_exact_ability_token_for_pack(card: &CardDefinition, version: u16) -> bool {
    !card.legendary
        && is_predefined_ability_header(
            &card.card_types,
            &card.subtypes,
            &card.colors,
            &card.keywords,
            card.power,
            card.toughness,
        )
        && exact_predefined_ability_token(
            &card.id,
            &card.card_types,
            &card.subtypes,
            &card.abilities,
            Some(version),
        )
}

/// Validates a derivative token `CardDefinition` using the same version-gated
/// closed-template rules as [`TokenDefinition::validate_for_pack`].
///
/// NOTE: `power`/`toughness` presence (including CDA `StatDefinition` tokens)
/// is checked by the caller in `artifacts::validation`.
#[allow(dead_code)]
pub(crate) fn is_valid_token_card_for_pack(card: &CardDefinition, version: u16) -> bool {
    if !card.token || card.basic || card.source.commander_legal || !card.color_identity.is_empty() {
        return false;
    }
    if version >= 6 && !card.legendary && card.keywords.is_empty()
        && card.power.is_none() && card.toughness.is_none()
    {
        if card.subtypes == ["aura"] {
            return card.card_types == [CardType::Enchantment] && card.colors == [ManaColor::White]
                && card.aura_enchant == Some(armor_enchant(&card.id)) && exact_armor(&card.id,&card.abilities);
        }
        if card.card_types == [CardType::Artifact] && card.subtypes.is_empty() {
            return card.colors.is_empty() && (exact_artifact_departure(&card.id, &card.abilities)
                || is_exact_ability_token_for_pack(card, version));
        }
    }
    if card.subtypes == ["aura", "role"] {
        return card.aura_enchant == Some(role_enchant(&card.id))
            && exact_role(&card.id, &card.name, &card.card_types, &card.colors, &card.keywords,
                card.legendary, card.power, card.toughness, &card.abilities, version);
    }
    let valid_creature_types = card.card_types == [CardType::Creature]
        || version >= 5 && card.card_types == [CardType::Artifact, CardType::Creature]
        || version >= 6 && is_valid_compound_creature_token_types(&card.card_types);
    if valid_creature_types
        && (!card.legendary || version >= 6)
        && valid_creature_token_abilities(&card.id, &card.abilities, version)
    {
        return true;
    }
    exact_equipment_token(version, &card.id, card.legendary, &card.card_types, &card.subtypes,
        &card.colors, &card.keywords, card.power, card.toughness, &card.abilities)
        || version >= 5 && is_exact_ability_token_for_pack(card, version)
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
            legendary: false,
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
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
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
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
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
            layout: Default::default(),
            secondary_face: None,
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
                saga_final_chapter: None,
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
            "two_transform_incubator_v1",
            "two_tap_sac_draw_card_v1",
        ] {
            let spec = predefined_token_by_profile(profile).unwrap();
            assert!(matches!(spec.kind, PredefinedTokenKind::Blocked { reason } if !reason.is_empty()));
        }
    }

    #[test]
    fn wave_7ab_predefined_tokens_validate_v6_and_reject_adjacent() {
        let token_id = "token:card:resolve:0:0";

        // Blood: {1}, {T}, Discard a card, Sacrifice this token: Draw a card.
        let blood_spec = predefined_token_by_profile("one_tap_sac_discard_draw_card_v1").unwrap();
        assert_eq!(blood_spec.kind, PredefinedTokenKind::StackAbility);
        assert_eq!(predefined_ability_token_by_subtype("blood"), Some(blood_spec));
        let mut blood_ability = ability_from_spec(
            token_id,
            blood_spec,
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
            ActivationResult::Stack,
        );
        blood_ability.costs = Some(blood_discard_cost());
        let blood_def = make_token(
            blood_spec.card_types.to_vec(),
            vec![blood_spec.subtype],
            Vec::new(),
            None,
            None,
            vec![blood_ability],
        );
        assert!(!blood_def.validate_for_pack(5));
        assert!(blood_def.validate_for_pack(6));
        let mut blood_no_discard = blood_def.clone();
        blood_no_discard.abilities[0].costs = None;
        assert!(!blood_no_discard.validate_for_pack(6));

        // Mutagen: {1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.
        let mutagen_spec = predefined_token_by_profile("one_tap_sac_target_counter_v1").unwrap();
        assert_eq!(mutagen_spec.kind, PredefinedTokenKind::StackAbility);
        assert_eq!(predefined_ability_token_by_subtype("mutagen"), Some(mutagen_spec));
        let mutagen_def = make_token(
            mutagen_spec.card_types.to_vec(),
            vec![mutagen_spec.subtype],
            Vec::new(),
            None,
            None,
            vec![ability_from_spec(
                token_id,
                mutagen_spec,
                vec![TargetRequirement::Creature],
                vec![Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                }],
                ActivationResult::Stack,
            )],
        );
        assert!(!mutagen_def.validate_for_pack(5));
        assert!(mutagen_def.validate_for_pack(6));
        let mut mutagen_priority = mutagen_def.clone();
        if let AbilityKind::Activated { activation } = &mut mutagen_priority.abilities[0].kind {
            activation.timing = ActivationTiming::Priority;
        }
        assert!(!mutagen_priority.validate_for_pack(6));
        let mut mutagen_wrong_counter = mutagen_def.clone();
        mutagen_wrong_counter.abilities[0].instructions = vec![Operation::AddCounters {
            target: 0,
            kind: CounterKind::MinusOneMinusOne,
            count: 1,
        }];
        assert!(!mutagen_wrong_counter.validate_for_pack(6));

        // Lander: {2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.
        let lander_spec = predefined_token_by_profile("two_tap_sac_basic_land_search_v1").unwrap();
        assert_eq!(lander_spec.kind, PredefinedTokenKind::StackAbility);
        assert_eq!(predefined_ability_token_by_subtype("lander"), Some(lander_spec));
        let lander_def = make_token(
            lander_spec.card_types.to_vec(),
            vec![lander_spec.subtype],
            Vec::new(),
            None,
            None,
            vec![ability_from_spec(
                token_id,
                lander_spec,
                Vec::new(),
                vec![Operation::Library {
                    instruction: LibraryInstruction::SearchBasicLand {
                        destination: BasicLandDestination::BattlefieldTapped,
                    },
                }],
                ActivationResult::Stack,
            )],
        );
        assert!(!lander_def.validate_for_pack(5));
        assert!(lander_def.validate_for_pack(6));
        let mut lander_to_hand = lander_def.clone();
        lander_to_hand.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        }];
        assert!(!lander_to_hand.validate_for_pack(6));

        // Junk: {T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn. Activate only as a sorcery.
        let junk_spec = predefined_token_by_profile("tap_sac_exile_top_play_this_turn_v1").unwrap();
        assert_eq!(junk_spec.kind, PredefinedTokenKind::StackAbility);
        assert_eq!(predefined_ability_token_by_subtype("junk"), Some(junk_spec));
        let junk_def = make_token(
            junk_spec.card_types.to_vec(),
            vec![junk_spec.subtype],
            Vec::new(),
            None,
            None,
            vec![ability_from_spec(
                token_id,
                junk_spec,
                Vec::new(),
                vec![Operation::Library {
                    instruction: LibraryInstruction::ExileTopAndPermit {
                        count: 1,
                        graveyard_free: false,
                        duration: ImpulseDuration::ThisTurn,
                    },
                }],
                ActivationResult::Stack,
            )],
        );
        assert!(!junk_def.validate_for_pack(5));
        assert!(junk_def.validate_for_pack(6));
        let mut junk_next_turn = junk_def.clone();
        junk_next_turn.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 1,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        }];
        assert!(!junk_next_turn.validate_for_pack(6));
        let mut junk_priority = junk_def.clone();
        if let AbilityKind::Activated { activation } = &mut junk_priority.abilities[0].kind {
            activation.timing = ActivationTiming::Priority;
        }
        assert!(!junk_priority.validate_for_pack(6));

        // Heartwood: red and green Token Artifact — Heartwood, {T}: Add {R} or {G}.
        let heartwood_spec = predefined_token_by_profile("tap_red_or_green_mana_v1").unwrap();
        assert_eq!(heartwood_spec.kind, PredefinedTokenKind::ChoiceMana);
        assert_eq!(
            predefined_ability_token_by_subtype("heartwood"),
            Some(heartwood_spec)
        );
        let mut heartwood_ability = ability_from_spec(
            token_id,
            heartwood_spec,
            Vec::new(),
            Vec::new(),
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::Red,
                ManaColor::Green,
            ]))),
        );
        if let AbilityKind::Activated { activation } = &mut heartwood_ability.kind {
            activation.cost.sacrifice_source = false;
        }
        let heartwood_def = make_token(
            heartwood_spec.card_types.to_vec(),
            vec![heartwood_spec.subtype],
            vec![ManaColor::Red, ManaColor::Green],
            None,
            None,
            vec![heartwood_ability],
        );
        assert!(!heartwood_def.validate_for_pack(5));
        assert!(heartwood_def.validate_for_pack(6));
        let mut heartwood_colorless = heartwood_def.clone();
        heartwood_colorless.colors = Vec::new();
        assert!(!heartwood_colorless.validate_for_pack(6));
        let mut heartwood_sac = heartwood_def.clone();
        if let AbilityKind::Activated { activation } = &mut heartwood_sac.abilities[0].kind {
            activation.cost.sacrifice_source = true;
        }
        assert!(!heartwood_sac.validate_for_pack(6));
        let mut heartwood_wrong_domain = heartwood_def.clone();
        if let AbilityKind::Activated { activation } = &mut heartwood_wrong_domain.abilities[0].kind {
            activation.result = ActivationResult::Mana(ManaOutput::OneFrom(
                ManaColorDomain::FixedColors(vec![ManaColor::Red, ManaColor::Blue]),
            ));
        }
        assert!(!heartwood_wrong_domain.validate_for_pack(6));
    }

    fn scion_sacrifice_mana_ability(ability_id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: ability_id.to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: super::super::activation::ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::OneFrom(
                        ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
                    )),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn creature_and_artifact_creature_tokens_allow_abilities_in_v6() {
        let token_id = "token:card:resolve:0:0";
        let scion_ability = scion_sacrifice_mana_ability(&format!("{token_id}:mana:0"));
        assert!(!is_sacrifice_for_colorless(token_id, &[CardType::Creature], &scion_ability));
        let mut fixed = scion_ability.clone();
        let AbilityKind::Activated { activation } = &mut fixed.kind else { unreachable!() };
        activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]));
        assert!(is_sacrifice_for_colorless(token_id, &[CardType::Creature], &fixed));
        assert!(!is_sacrifice_for_colorless("unrelated", &[CardType::Creature], &fixed));
        assert!(!is_sacrifice_for_colorless(token_id, &[CardType::Artifact], &fixed));
        let mut tapped = fixed;
        let AbilityKind::Activated { activation } = &mut tapped.kind else { unreachable!() };
        activation.cost.tap_source = true;
        assert!(!is_sacrifice_for_colorless(token_id, &[CardType::Creature], &tapped));

        let creature = make_token(
            vec![CardType::Creature],
            vec!["eldrazi", "scion"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![scion_ability.clone()],
        );
        assert!(!creature.validate_shape());
        assert!(!creature.validate_for_pack(5));
        assert!(creature.validate_for_pack(6));

        let artifact_creature = make_token(
            vec![CardType::Artifact, CardType::Creature],
            vec!["construct"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![scion_ability.clone()],
        );
        assert!(!artifact_creature.validate_for_pack(5));
        assert!(artifact_creature.validate_for_pack(6));

        // Wrong ability id prefix rejected.
        let bad_prefix = make_token(
            vec![CardType::Creature],
            vec!["eldrazi", "scion"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![scion_sacrifice_mana_ability("other:mana:0")],
        );
        assert!(!bad_prefix.validate_for_pack(6));

        // Trailing colon in ability id rejected.
        let trailing_colon = make_token(
            vec![CardType::Creature],
            vec!["eldrazi", "scion"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![scion_sacrifice_mana_ability(&format!("{token_id}:mana:"))],
        );
        assert!(!trailing_colon.validate_for_pack(6));

        // Duplicate ability ids rejected.
        let duplicate_id = make_token(
            vec![CardType::Creature],
            vec!["eldrazi", "scion"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![scion_ability.clone(), scion_ability],
        );
        assert!(!duplicate_id.validate_for_pack(6));

        // Spell ability on a creature token rejected.
        let spell_on_token = make_token(
            vec![CardType::Creature],
            vec!["eldrazi", "scion"],
            Vec::new(),
            Some(1),
            Some(1),
            vec![AbilityDefinition {
                id: format!("{token_id}:spell:0"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
        );
        assert!(!spell_on_token.validate_for_pack(6));
    }

    #[test]
    fn powerstone_token_validates_with_nonartifact_restriction_in_v6() {
        let token_id = "token:card:resolve:0:0";
        let spec = predefined_token_by_profile("tap_add_colorless_nonartifact_restriction_v1")
            .expect("powerstone spec present");
        assert_eq!(spec.kind, PredefinedTokenKind::RestrictedMana);
        assert_eq!(predefined_ability_token_by_subtype("powerstone"), Some(spec));

        let powerstone_ability = AbilityDefinition {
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                    spend_restriction: Some(ManaSpendRestriction::NonartifactSpellProhibited),
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let powerstone_def = make_token(
            spec.card_types.to_vec(),
            vec![spec.subtype],
            Vec::new(),
            None,
            None,
            vec![powerstone_ability.clone()],
        );
        assert!(!powerstone_def.validate_for_pack(5));
        assert!(powerstone_def.validate_for_pack(6));

        let powerstone_card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: powerstone_def.id.clone(),
            name: powerstone_def.name.clone(),
            card_types: powerstone_def.card_types.clone(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: true,
            subtypes: powerstone_def.subtypes.clone(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: powerstone_def.abilities.clone(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: false,
            },
                saga_final_chapter: None,
        };
        assert!(!is_exact_ability_token_for_pack(&powerstone_card, 5));
        assert!(is_exact_ability_token_for_pack(&powerstone_card, 6));

        let mut legendary_card = powerstone_card.clone();
        legendary_card.legendary = true;
        assert!(!is_exact_ability_token_for_pack(&legendary_card, 6));

        // Legendary predefined Powerstone rejected.
        let mut legendary_powerstone = powerstone_def.clone();
        legendary_powerstone.legendary = true;
        assert!(!legendary_powerstone.validate_for_pack(6));

        // Missing spend restriction rejected.
        let mut unrestricted = powerstone_def.clone();
        if let AbilityKind::Activated { activation } = &mut unrestricted.abilities[0].kind {
            activation.spend_restriction = None;
        }
        assert!(!unrestricted.validate_for_pack(6));

        // Sacrifice cost rejected (Powerstones do not sacrifice themselves).
        let mut sacrificial = powerstone_def.clone();
        if let AbilityKind::Activated { activation } = &mut sacrificial.abilities[0].kind {
            activation.cost.sacrifice_source = true;
        }
        assert!(!sacrificial.validate_for_pack(6));

        // Non-colorless mana output rejected (both FixedBundle and OneFrom).
        let mut colored_bundle = powerstone_def.clone();
        if let AbilityKind::Activated { activation } = &mut colored_bundle.abilities[0].kind {
            activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0]));
        }
        assert!(!colored_bundle.validate_for_pack(6));

        let mut colored = powerstone_def.clone();
        if let AbilityKind::Activated { activation } = &mut colored.abilities[0].kind {
            activation.result = ActivationResult::Mana(ManaOutput::OneFrom(
                ManaColorDomain::FixedColors(vec![ManaColor::Blue]),
            ));
        }
        assert!(!colored.validate_for_pack(6));

        // Legacy OneFrom([Colorless]) remains accepted by is_colorless_mana for compatibility.
        let mut legacy_colorless = powerstone_def.clone();
        if let AbilityKind::Activated { activation } = &mut legacy_colorless.abilities[0].kind {
            activation.result = ActivationResult::Mana(ManaOutput::OneFrom(
                ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
            ));
        }
        assert!(legacy_colorless.validate_for_pack(6));
    }

    #[test]
    fn legendary_field_serde_default_and_skip_and_version_gate() {
        let non_legendary = make_token(
            vec![CardType::Creature],
            vec!["elf"],
            vec![ManaColor::Green],
            Some(1),
            Some(1),
            Vec::new(),
        );
        let serialized = serde_json::to_value(&non_legendary).expect("serialize non-legendary");
        assert!(
            serialized.get("legendary").is_none(),
            "legendary=false must be skipped during serialization"
        );
        let round_trip: TokenDefinition =
            serde_json::from_value(serialized).expect("deserialize missing legendary");
        assert!(!round_trip.legendary);

        let mut legendary = non_legendary;
        legendary.legendary = true;
        let serialized_leg = serde_json::to_value(&legendary).expect("serialize legendary");
        assert_eq!(serialized_leg.get("legendary"), Some(&serde_json::json!(true)));
        let round_trip_leg: TokenDefinition =
            serde_json::from_value(serialized_leg).expect("deserialize legendary");
        assert!(round_trip_leg.legendary);

        assert!(!legendary.validate_for_pack(5));
        assert!(legendary.validate_for_pack(6));
    }

    #[test]
    fn compound_creature_token_types_validate_in_v6_and_reject_invalid() {
        for types in [
            vec![CardType::Enchantment, CardType::Creature],
            vec![CardType::Creature, CardType::Enchantment],
            vec![CardType::Artifact, CardType::Creature, CardType::Enchantment],
            vec![CardType::Land, CardType::Creature],
        ] {
            let token = make_token(
                types,
                vec!["glimmer"],
                vec![ManaColor::Green],
                Some(1),
                Some(1),
                Vec::new(),
            );
            assert!(!token.validate_for_pack(5));
            assert!(token.validate_for_pack(6));
        }

        for invalid in [
            vec![CardType::Instant, CardType::Creature],
            vec![CardType::Sorcery, CardType::Creature],
            vec![CardType::Creature, CardType::Creature],
            vec![CardType::Land, CardType::Enchantment, CardType::Creature],
            vec![CardType::Land],
        ] {
            let token = make_token(
                invalid,
                vec!["invalid"],
                vec![ManaColor::Green],
                Some(1),
                Some(1),
                Vec::new(),
            );
            assert!(!token.validate_for_pack(6));
        }
    }

    #[test]
    fn token_card_validation_matches_v6_closed_templates() {
        let base_card = |card_types: Vec<CardType>,
                         legendary: bool,
                         power: Option<i32>,
                         toughness: Option<i32>,
                         abilities: Vec<AbilityDefinition>| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: "token:card:resolve:0:0".to_string(),
                name: "Test Token".to_string(),
                card_types,
                legendary,
                basic: false,
                snow: false,
                world: false,
                token: true,
                subtypes: vec!["zombie".to_string()],
                power,
                toughness,
                keywords: Vec::new(),
                colors: vec![ManaColor::Black],
                color_identity: Vec::new(),
                mana_cost: None,
                aura_enchant: None,
                abilities,
                source: crate::game::artifacts::CardProvenance {
                    oracle_source_hash: "0".repeat(64),
                    rulings_source_hash: "0".repeat(64),
                    card_program_fingerprint: "0".repeat(64),
                    commander_legal: false,
                },
                saga_final_chapter: None,
            }
        };

        // Legendary creature token allowed only in v6+.
        let legendary_creature = base_card(vec![CardType::Creature], true, Some(2), Some(2), Vec::new());
        assert!(!is_valid_token_card_for_pack(&legendary_creature, 5));
        assert!(is_valid_token_card_for_pack(&legendary_creature, 6));

        // Compound creature token types allowed only in v6+.
        for types in [
            vec![CardType::Enchantment, CardType::Creature],
            vec![CardType::Artifact, CardType::Creature, CardType::Enchantment],
            vec![CardType::Land, CardType::Creature],
        ] {
            let compound = base_card(types, false, Some(1), Some(1), Vec::new());
            assert!(!is_valid_token_card_for_pack(&compound, 5));
            assert!(is_valid_token_card_for_pack(&compound, 6));
        }

        // Creature token with non-Spell ability allowed only in v6+.
        let ability = scion_sacrifice_mana_ability("token:card:resolve:0:0:mana:0");
        let ability_creature = base_card(vec![CardType::Creature], false, Some(1), Some(1), vec![ability]);
        assert!(!is_valid_token_card_for_pack(&ability_creature, 5));
        assert!(is_valid_token_card_for_pack(&ability_creature, 6));

        // Closed header flags still rejected in v6+.
        let mut not_token = base_card(vec![CardType::Creature], false, Some(1), Some(1), Vec::new());
        not_token.token = false;
        assert!(!is_valid_token_card_for_pack(&not_token, 6));

        let mut basic_token = base_card(vec![CardType::Creature], false, Some(1), Some(1), Vec::new());
        basic_token.basic = true;
        assert!(!is_valid_token_card_for_pack(&basic_token, 6));

        let mut commander_legal = base_card(vec![CardType::Creature], false, Some(1), Some(1), Vec::new());
        commander_legal.source.commander_legal = true;
        assert!(!is_valid_token_card_for_pack(&commander_legal, 6));

        let mut with_ci = base_card(vec![CardType::Creature], false, Some(1), Some(1), Vec::new());
        with_ci.color_identity = vec![ManaColor::Black];
        assert!(!is_valid_token_card_for_pack(&with_ci, 6));
    }

    #[test]
    fn incubator_front_and_back_builders_match_cr_701_50_and_serde_defaults() {
        let front = incubator_front_token_definition(
            "token:card:resolve:0:0".to_string(),
            "card".to_string(),
            "card:resolve:0".to_string(),
            None,
            String::new(),
        );
        assert_eq!(front.name, "Incubator Token");
        assert_eq!(front.card_types, vec![CardType::Artifact]);
        assert_eq!(front.subtypes, vec!["incubator"]);
        assert!(front.colors.is_empty());
        assert!(front.power.is_none());
        assert!(front.toughness.is_none());
        assert!(!front.legendary);
        assert_eq!(front.abilities.len(), 1);
        assert_eq!(front.abilities[0].id, "token:card:resolve:0:0:activated:0");
        assert_eq!(
            front.abilities[0].instructions,
            vec![Operation::Transform { target: None }]
        );
        if let AbilityKind::Activated { activation } = &front.abilities[0].kind {
            assert_eq!(activation.timing, ActivationTiming::Priority);
            assert_eq!(activation.cost.mana.generic, 2);
            assert_eq!(activation.cost.mana.colored, [0; 6]);
            assert!(!activation.cost.tap_source);
            assert!(!activation.cost.sacrifice_source);
            assert_eq!(activation.result, ActivationResult::Stack);
        } else {
            panic!("expected activated transform ability");
        }
        // Serde defaults preserved (legendary, power, toughness, instruction_path omitted).
        let front_json = serde_json::to_value(&front).expect("serialize incubator front");
        assert!(front_json.get("legendary").is_none());
        assert!(front_json.get("power").is_none());
        assert!(front_json.get("toughness").is_none());
        assert!(front_json.get("instruction_path").is_none());
        let front_round: TokenDefinition =
            serde_json::from_value(front_json).expect("deserialize incubator front");
        assert_eq!(front_round, front);

        // Front-face Incubator remains rejected by validate_for_pack while
        // `two_transform_incubator_v1` is still gated as Blocked.
        assert!(!front.validate_for_pack(6));

        // Back-face Phyrexian (0/0 Artifact Creature — Phyrexian) validates cleanly in v5+.
        let back = incubator_back_token_definition(
            "token:card:resolve:0:0".to_string(),
            "card".to_string(),
            "card:resolve:0".to_string(),
            None,
            String::new(),
        );
        assert_eq!(back.name, "Phyrexian Token");
        assert_eq!(back.card_types, vec![CardType::Artifact, CardType::Creature]);
        assert_eq!(back.subtypes, vec!["phyrexian"]);
        assert!(back.colors.is_empty());
        assert_eq!(back.power, Some(0));
        assert_eq!(back.toughness, Some(0));
        assert!(back.abilities.is_empty());
        assert!(!back.validate_for_pack(4));
        assert!(back.validate_for_pack(5));
        assert!(back.validate_for_pack(6));
    }
}

#[cfg(test)]
mod sacrifice_life_tests {
    use super::*;

    #[test]
    fn subtype_less_sacrifice_mana_requires_the_exact_mana_mode_and_life_rider() {
        use crate::game::artifacts::{ActivationCost,ActivationSpec,ManaCost};
        use crate::game::artifacts::activation::{ManaColorDomain,ManaOutput};
        use crate::game::artifacts::activation_requirements::{ActivationRequirements,ManaLifeGain};
        let id="fixture:subtype-less-token";
        let mut ability=crate::game::artifacts::fixture_ability(
            format!("{id}:mana:0"),
            AbilityKind::Activated { activation:ActivationSpec {
                access:ActivationAccess::BattlefieldController,
                timing:ActivationTiming::Priority,
                cost:ActivationCost { mana:ManaCost {generic:0,colored:[0;6]},
                    tap_source:true,sacrifice_source:true,untap_source:false,exile_source:false,discard_source:false,
                    life_payment:0,energy_payment:0,loyalty_delta:None,crew_power:None,selected_cost:None,station:None },
                result:ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![ManaColor::Red,ManaColor::Green]))),
                spend_restriction:None,
                requirements:ActivationRequirements {mana_life_gain:Some(ManaLifeGain::TwoAfterSourceSacrifice),
                    ..ActivationRequirements::default()},
            }},
            vec![],vec![],
        );
        assert!(exact_predefined_ability_token(id,&[CardType::Artifact],&[],std::slice::from_ref(&ability),Some(6)));
        assert!(!exact_predefined_ability_token(id,&[CardType::Artifact],&[],std::slice::from_ref(&ability),Some(5)));
        let AbilityKind::Activated {activation}=&mut ability.kind else {unreachable!()};
        activation.cost.sacrifice_source=false;
        assert!(!exact_predefined_ability_token(id,&[CardType::Artifact],&[],&[ability],Some(6)));
    }
}
