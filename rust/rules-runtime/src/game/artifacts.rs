//! Immutable, source-pinned gameplay input emitted by the offline CardProgram exporter.

pub mod action_targets;
pub mod awaken;
pub mod static_payment;
pub mod activation;
pub mod temporary_activation;
pub mod activation_requirements;
pub mod allocated_damage;
pub mod attachment;
pub mod cast_permissions;
pub mod cast_watch;
pub mod continuous;
pub mod cost;
pub mod damage_filter;
pub mod damage_rules;
pub mod deck_construction;
mod derivative_address;
mod dungeon;
#[cfg(test)]
pub(crate) use self::derivative_address::derivative_id;
pub(crate) use self::derivative_address::derivative_id_for_mode;
pub(crate) mod effect_operands;
pub mod emblem;
pub mod entry;
pub mod instruction;
pub mod token_die;
pub mod instruction_path;
pub mod land_type_override;
mod legacy;
pub(crate) mod library;
pub mod mana_combination;
pub mod mana_rider;
pub mod object_predicate;
pub(crate) mod private_selection;
mod program;
pub mod prevention_scope;
pub mod projection;
pub mod protection;
pub mod quantity;
pub mod recipient;
mod registration;
pub mod selected_cost;
pub(crate) mod source_slots;
pub mod sticker_sheet;
pub mod target_prohibition;
pub(crate) mod target_plan;
pub use target_plan::{
    optional_destroy_player_mill_body, optional_destroy_player_mill_groups,
    optional_exile_power_life_body, optional_exile_power_life_groups,
};
pub mod token;
pub mod trigger;
pub mod turn_step_skip_rule;
pub mod untap_rule;
pub(crate) mod validation;

use super::wire::{Error, ErrorCode};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, fmt};

pub use action_targets::{
    ActivationAbilityScope, ActivationCostModifier, ActivationOpponentComparison,
    ActivationSubjectRelation, ActivationTargetCondition, ActivationTargetRelation,
    CastCostModifier, SharedPermanentTypeLink, SharedPermanentTypeScope, StackAbilityKind,
    TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup, TargetRequirement,
};
pub use activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaBundle, ManaColorDomain, ManaOutput, ManaSpendRestriction,
};
pub use activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationRequirements,
    ManaAdjustmentDirection,
};
pub use attachment::AuraEnchant;
pub use cast_permissions::{
    BattlefieldGrantOrigin, BattlefieldGrantTurnLimitedScope, CastMethod, CastPermission,
    ExileCastTiming, FaceDownMethod, FlashCondition, SourceCastOrigin, TopOfLibraryFilter,
};
pub use continuous::{
    ContinuousModifier, ControlChange, GrantedAbility, HexproofQuality, LevelerBand, LevelerBands,
    QualifiedContinuousModifier, RecipientBinding, RecipientQuantityKind,
    RecipientQuantityModifier, StationSymbol, StationSymbols,
};
pub use cost::{
    CostSpec, ModeId, SpliceCostSpec, SpliceQuality, SpliceTapCostSpec, SpliceZoneChangeOp,
    SpliceZoneChangeSpec,
};
pub use damage_filter::{
    DamageDealtContext, DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
};
pub use damage_rules::{DamageRule, PreventionProhibition, PreventionProhibitionScope};
pub use deck_construction::{
    ConstructionGrant, DECK_CONSTRUCTION_RULE_SCHEMA_VERSION, DeckConstructionRule,
    DeckConstructionRuleKind,
};
pub use emblem::{CreateEmblemSpec, EMBLEM_DEFINITION_SCHEMA_VERSION, EmblemDefinition};
pub use entry::{
    CounterReplacementCondition, DevourMultiplier, DevourQuality, DrawReplacementRule,
    EntryCounterEffectScope, EntryCounterRelation, EntryCounterTargetKind, EntryRule,
    LandCountMetric,
};
pub use instruction::{
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, AttackDestinationScope,
    AttackingTokenSource, ChosenCreatureTypeResult, ColoredHandFollowup, ConniveCardRef,
    ConnivePlayerRef, CounterKind,
    CreatureTypeAmount, CreatureTypeChoiceEffect, CreatureTypeTargetSet, DestroyAllFollowup,
    EventObjectRef, ExchangePermanentRef, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider,
    ExtraCombatUntapScope, ManaRetention, MultiTargetCounterAmount, NextSpellCostAmount,
    NextSpellCostDuration, NextSpellCostGrant, Operation, SourceCostCharacteristic,
    ReanimateDelayedDeparture,
    ReanimateDeparture, ReanimateEndStep, ReanimateFollowup, ReanimateHasteDuration,
    ReanimateReturnController, ReanimateSubtypeBonusTokens, ReanimateTransformOverride,
    RecipientRef, RemoveFromCombatSubject, SupportSourceContext, UntapLandsControllerScope,
};
pub use instruction_path::InstructionPath;
pub use library::{
    RevealedSearchPartition,
    BasicLandDestination, CombatImpulse, ImpulseDuration, LibraryInstruction, LibrarySelectionMax,
    ClashReward, MillFollowup, ParleyReward, RevealedTopLife,
    MillPlayer, RemainderOrder, RevealUntilSelectedDestination, RevealUntilSelection,
    VariableSelectedDestination, VariableSelectionPolicy,
};
pub use mana_rider::ImmediateManaRider;
pub use object_predicate::{
    CombatStateFilter, ControllerRelation, ControllerSeatBinding, CounterMinimumFilter,
    DamageHistoryFilter, KindredTypeFilter, MAX_ANY_OF_BRANCHES, ObjectPredicate,
    ObjectStatePredicate, PowerBound, SeatRelation, TargetPredicateFilter, ToughnessBound,
};
pub use prevention_scope::{
    DamagePreventionScope, PreventionScopeContext, ResolvedScopeRefs, ScopeControllerRelation,
    ScopeObjectRef, ScopeTargetKind,
};
pub use private_selection::{
    AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, CommittedSacrificeSpec,
    HandAttackerFilter, HandSelection, KeepChoiceActor, KeepPermanentTypes, LandPlacement,
    LandSearch, LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination,
    LibrarySelection, LibrarySearchRule, SacrificeDomain, SacrificeFollowup,
};
pub use program::{
    AbilityDefinition, AbilityKind, AttachedActivationScope, AttachedGoadSubtype,
    BattlefieldActivationBanScope, CharacteristicDefinition, CounterProhibitionRule, CounterProhibitionRelation,
    CounterProhibitionTargetKind, ExertAsAttacksSpec,
    HandSizeScope, LegendRuleExemption, PlayerActivationBanScope, PlayerTargetProtection,
    ModeDefinition, TokenCreationReplacementRule, TokenReplacementController,
    TokenReplacementEffect, TokenReplacementFilter, TokenReplacementQuantity,
    TokenReplacementSpec, ToughnessAssignmentRule, ToughnessAssignmentScope,
    TriggerMultiplierFaction, TriggerMultiplierPredicate, TriggerMultiplierPredicateV2,
    TriggerMultiplierRuleV2, TriggerProhibitionKind, TriggerProhibitionRule,
};
pub use target_prohibition::{
    TargetProhibitionAffected, TargetProhibitionControllerRelation, TargetProhibitionRestriction,
    TargetProhibitionRule, TargetProhibitionSourceKind,
};
pub use quantity::{
    AmountArithmetic, ColorSet, DefinedStat, EffectiveStat, MAX_AMOUNT_EXPR_DEPTH,
    NumericComparison, PowerAggregateReduction, QueryQuantity, RoundingMode, TurnMetric, ZoneScope,
};
pub use registration::{
    CardPrinting, CommanderPairingKind, CommanderPermission, OriginalCardIdentity, PrintingMarks,
    RegisteredDeck, RegisteredDeckEntry, RegistrationRole, RegistrationScope, RulesSetupProfile,
};
pub use token::TokenDefinition;
mod token_modes;
pub use token_modes::{TokenCopyMode, TokenNameMode, TokenRuleModes};
pub use trigger::TriggerEvent;
pub use turn_step_skip_rule::{
    TURN_STEP_SKIP_RULE_SCHEMA_VERSION, TurnStepSkipRule, TurnStepSkipScope,
    TurnStepSkipTarget,
};
pub use untap_rule::{
    UNTAP_STEP_RULE_SCHEMA_VERSION, UntapPublicCondition, UntapStepEffect, UntapStepRule,
    UntapStepRuleKind, UntapSubject, UntapTurnRelation,
};
pub mod variant_setup;

// Internal `token` tables (`PREDEFINED_TOKENS`/`predefined_ability_token_by_subtype`)
// remain `pub(crate)` in `artifacts::token`; `PredefinedTokenKind`, `PredefinedTokenSpec`,
// `predefined_token_by_profile`, and `blood_discard_cost` are `pub` for `np-lowering`.

pub const PACK_SCHEMA_VERSION: u16 = 6;
pub type CardId = String;
pub type AbilityId = String;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CapabilityProfile {
    Traditional,
    CommanderDuel,
    #[default]
    CommanderReview,
}

impl CapabilityProfile {
    pub const fn name(self) -> &'static str {
        match self {
            Self::Traditional => "traditional",
            Self::CommanderDuel => "commander_duel",
            Self::CommanderReview => "commander_review",
        }
    }

    pub fn from_name(name: &str) -> Result<Self, ArtifactError> {
        match name {
            "traditional" => Ok(Self::Traditional),
            "commander_duel" => Ok(Self::CommanderDuel),
            "commander_review" => Ok(Self::CommanderReview),
            _ => Err(ArtifactError::new(format!(
                "Unknown capability profile {name:?}"
            ))),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CardType {
    Land,
    Creature,
    Artifact,
    Enchantment,
    Instant,
    Sorcery,
    Planeswalker,
    Battle,
    Kindred,
    Dungeon,
}

impl CardType {
    pub const fn requires_v6(self) -> bool {
        matches!(self, Self::Planeswalker | Self::Battle | Self::Kindred | Self::Dungeon)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaColor {
    White,
    Blue,
    Black,
    Red,
    Green,
    Colorless,
}

impl ManaColor {
    pub const ALL: [Self; 6] = [
        Self::White,
        Self::Blue,
        Self::Black,
        Self::Red,
        Self::Green,
        Self::Colorless,
    ];

    pub const fn index(self) -> usize {
        self as usize
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Keyword {
    Flying,
    Reach,
    Vigilance,
    Haste,
    Defender,
    FirstStrike,
    DoubleStrike,
    Trample,
    Deathtouch,
    Lifelink,
    Menace,
    Hexproof,
    Shroud,
    Indestructible,
    Phasing,
    Banding,
    Annihilator,
    BattleCry,
    Cascade,
    Changeling,
    Convoke,
    Decayed,
    Delve,
    Dethrone,
    Devoid,
    Exalted,
    Extort,
    Fear,
    Flanking,
    Flash,
    Forestwalk,
    Horsemanship,
    Infect,
    Intimidate,
    Islandwalk,
    ArtifactLandwalk,
    LegendaryLandwalk,
    NonbasicLandwalk,
    SnowLandwalk,
    SnowForestwalk,
    SnowSwampwalk,
    Desertwalk,
    Melee,
    Modular,
    Mountainwalk,
    Myriad,
    Persist,
    Plainswalk,
    Protection,
    Prowess,
    Rebound,
    Riot,
    Shadow,
    Skulk,
    SplitSecond,
    Storm,
    Sunburst,
    Swampwalk,
    Toxic,
    Training,
    Undying,
    Ward,
    Wither,
}

impl Keyword {
    /// A printed combat keyword can remain on a permanent while it is
    /// not a creature. Combat still checks type and attack eligibility.
    pub fn allows_dormant_combat(self, types: &[CardType], abilities: &[AbilityDefinition]) -> bool {
        match self {
            Self::Vigilance => types == [CardType::Land],
            Self::Flying if types == [CardType::Artifact] => abilities.iter().any(|ability| {
                matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.result == ActivationResult::Stack)
                    && matches!(ability.instructions.as_slice(), [
                        Operation::ModifySourceCharacteristics {
                            card_types:Some(types), base_power:Some(_), base_toughness:Some(_),
                            remove_all_abilities:false, ..
                        }
                    ] if types.contains(&CardType::Creature) && types.contains(&CardType::Artifact))
            }),
            _ => false,
        }
    }

    pub const fn requires_v6(self) -> bool {
        // Pre-v6 evergreen/legacy keywords; Phasing, Banding, and all S01 keywords require schema-v6.
        !matches!(
            self,
            Self::Flying
                | Self::Reach
                | Self::Vigilance
                | Self::Haste
                | Self::Defender
                | Self::FirstStrike
                | Self::DoubleStrike
                | Self::Trample
                | Self::Deathtouch
                | Self::Lifelink
                | Self::Menace
                | Self::Hexproof
                | Self::Shroud
                | Self::Indestructible
        )
    }

    pub const fn is_qualified_landwalk(self) -> bool {
        matches!(self, Self::ArtifactLandwalk | Self::LegendaryLandwalk | Self::NonbasicLandwalk | Self::SnowLandwalk
            | Self::SnowForestwalk | Self::SnowSwampwalk | Self::Desertwalk)
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Flying => "Flying",
            Self::Reach => "Reach",
            Self::Vigilance => "Vigilance",
            Self::Haste => "Haste",
            Self::Defender => "Defender",
            Self::FirstStrike => "First strike",
            Self::DoubleStrike => "Double strike",
            Self::Trample => "Trample",
            Self::Deathtouch => "Deathtouch",
            Self::Lifelink => "Lifelink",
            Self::Menace => "Menace",
            Self::Hexproof => "Hexproof",
            Self::Shroud => "Shroud",
            Self::Indestructible => "Indestructible",
            Self::Phasing => "Phasing",
            Self::Banding => "Banding",
            Self::Annihilator => "Annihilator",
            Self::BattleCry => "Battle cry",
            Self::Cascade => "Cascade",
            Self::Changeling => "Changeling",
            Self::Convoke => "Convoke",
            Self::Decayed => "Decayed",
            Self::Delve => "Delve",
            Self::Dethrone => "Dethrone",
            Self::Devoid => "Devoid",
            Self::Exalted => "Exalted",
            Self::Extort => "Extort",
            Self::Fear => "Fear",
            Self::Flanking => "Flanking",
            Self::Flash => "Flash",
            Self::Forestwalk => "Forestwalk",
            Self::Horsemanship => "Horsemanship",
            Self::Infect => "Infect",
            Self::Intimidate => "Intimidate",
            Self::Islandwalk => "Islandwalk",
            Self::ArtifactLandwalk => "Artifact landwalk",
            Self::LegendaryLandwalk => "Legendary landwalk",
            Self::NonbasicLandwalk => "Nonbasic landwalk",
            Self::SnowLandwalk => "Snow landwalk",
            Self::SnowForestwalk => "Snow forestwalk",
            Self::SnowSwampwalk => "Snow swampwalk",
            Self::Desertwalk => "Desertwalk",
            Self::Melee => "Melee",
            Self::Modular => "Modular",
            Self::Mountainwalk => "Mountainwalk",
            Self::Myriad => "Myriad",
            Self::Persist => "Persist",
            Self::Plainswalk => "Plainswalk",
            Self::Protection => "Protection",
            Self::Prowess => "Prowess",
            Self::Rebound => "Rebound",
            Self::Riot => "Riot",
            Self::Shadow => "Shadow",
            Self::Skulk => "Skulk",
            Self::SplitSecond => "Split second",
            Self::Storm => "Storm",
            Self::Sunburst => "Sunburst",
            Self::Swampwalk => "Swampwalk",
            Self::Toxic => "Toxic",
            Self::Training => "Training",
            Self::Undying => "Undying",
            Self::Ward => "Ward",
            Self::Wither => "Wither",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaCost {
    pub generic: u16,
    pub colored: [u16; 6],
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CardLayout {
    #[default]
    Single,
    Transform,
    ModalDfc,
    Adventure,
    Split,
    Prepare,
    Flip,
}

impl CardLayout {
    pub const fn is_default(&self) -> bool {
        matches!(self, Self::Single)
    }

    /// CR 712.8e / CR 709.4: back face derives mana value from front face.
    pub const fn uses_front_mana_value_on_back(self) -> bool {
        matches!(self, Self::Transform | Self::Flip)
    }

    /// FaceState::Back represents the chosen spell face without a transform timestamp.
    pub const fn allows_back_face_on_stack(self) -> bool {
        matches!(self, Self::ModalDfc | Self::Adventure | Self::Split | Self::Prepare)
    }

    /// CR 712.11: FaceState::Back may exist on Zone::Battlefield without transformed_timestamp.
    pub const fn allows_non_transformed_back_on_battlefield(self) -> bool {
        matches!(self, Self::ModalDfc)
    }

    /// CR 715.4: secondary face characteristics apply only on Zone::Stack.
    pub const fn secondary_characteristics_stack_only(self) -> bool {
        matches!(self, Self::Adventure)
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardFaceDefinition {
    pub face_id: String,
    pub name: String,
    pub card_types: Vec<CardType>,
    pub legendary: bool,
    pub basic: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub world: bool,
    pub subtypes: Vec<String>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub loyalty: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub defense: Option<u32>,
    pub keywords: Vec<Keyword>,
    pub colors: Vec<ManaColor>,
    pub mana_cost: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aura_enchant: Option<AuraEnchant>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub saga_final_chapter: Option<u32>,
    pub abilities: Vec<AbilityDefinition>,
}

/// Zero-allocation read view over either the mirrored primary face on `CardDefinition`
/// or `CardDefinition::secondary_face`.
#[derive(Clone, Copy, Debug)]
pub struct CardFaceRef<'a> {
    pub name: &'a str,
    pub card_types: &'a [CardType],
    pub legendary: bool,
    pub basic: bool,
    pub snow: bool,
    pub world: bool,
    pub subtypes: &'a [String],
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: &'a [Keyword],
    pub colors: &'a [ManaColor],
    pub mana_cost: Option<ManaCost>,
    pub aura_enchant: Option<&'a AuraEnchant>,
    pub saga_final_chapter: Option<u32>,
    pub abilities: &'a [AbilityDefinition],
}

impl<'a> CardFaceRef<'a> {
    pub fn has_type(self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }

    pub fn spell_ability(self) -> Option<&'a AbilityDefinition> {
        self.abilities
            .iter()
            .find(|ability| ability.kind == AbilityKind::Spell)
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardDefinition {
    pub id: CardId,
    pub name: String,
    #[serde(default, skip_serializing_if = "CardLayout::is_default")]
    pub layout: CardLayout,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub secondary_face: Option<CardFaceDefinition>,
    pub card_types: Vec<CardType>,
    pub legendary: bool,
    pub basic: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub world: bool,
    pub token: bool,
    pub subtypes: Vec<String>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub colors: Vec<ManaColor>,
    pub color_identity: Vec<ManaColor>,
    pub mana_cost: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aura_enchant: Option<AuraEnchant>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub saga_final_chapter: Option<u32>,
    pub abilities: Vec<AbilityDefinition>,
    pub source: CardProvenance,
}

#[derive(Clone, Copy)]
pub(crate) struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub(crate) const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub(crate) fn iter(self) -> std::iter::Chain<std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>>
    {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>>;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

impl CardDefinition {
    /// All authored programs, for registration or a previously sealed stack ID.
    /// Never use this iterator to offer an action on a live object.
    pub(crate) fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition> {
        self.abilities.iter().chain(self.secondary_face.iter().flat_map(|face| face.abilities.iter()))
    }

    pub(crate) fn live_secondary_face(&self, card: &crate::game::state::Card) -> Option<&CardFaceDefinition> {
        use crate::game::state::{FaceState, Zone};
        if card.face_state() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(self.layout, CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc),
            Zone::Stack => self.layout.allows_back_face_on_stack()
                || super::effects::siege_defeat::back_spell(self).is_some(),
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    pub(crate) fn live_aura_enchant(&self, card: &crate::game::state::Card) -> Option<&AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card).map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }

    pub(crate) fn modal_back_resolves_to_battlefield(&self, stack_card: &crate::game::state::Card) -> bool {
        stack_card.zone == crate::game::state::Zone::Stack
            && self.layout.allows_non_transformed_back_on_battlefield()
            && self.live_secondary_face(stack_card).is_some_and(|face| {
                !face.card_types.iter().any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery))
            })
    }

    pub(crate) fn live_face_abilities(&self, card: &crate::game::state::Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card).map_or(&self.abilities, |face| &face.abilities)
    }

    pub(crate) fn live_programs<'a>(&'a self, card: &super::state::Card) -> LiveAbilityPrograms<'a> {
        use super::state::{RoomDoor, Zone};
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self.secondary_face.as_ref().map_or(&[][..], |face| face.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else {
                    return LiveAbilityPrograms::single(&[]);
                };
                let left = if doors.is_unlocked(RoomDoor::Left) { self.abilities.as_slice() } else { &[] };
                let right = if doors.is_unlocked(RoomDoor::Right) { secondary } else { &[] };
                return LiveAbilityPrograms([left, right]);
            }
            if card.zone != Zone::Stack {
                return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
            }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }

    /// The named face of a real transforming pair, distinct from its catalog title.
    pub(crate) fn transform_face_programs(
        &self,
        face: super::state::FaceState,
    ) -> Option<(&str, &[AbilityDefinition])> {
        use super::state::FaceState;

        if self.layout != CardLayout::Transform {
            return None;
        }
        let back = self.secondary_face.as_ref()?;
        let front = match self.name.split_once(" // ") {
            Some((front, suffix))
                if !front.is_empty() && suffix == back.name && !suffix.contains(" // ") => front,
            Some(_) => return None,
            None => self.name.as_str(),
        };
        match face {
            FaceState::Front => Some((front, &self.abilities)),
            FaceState::Back => Some((&back.name, &back.abilities)),
        }
    }

    /// A Room is the shared-type form of a split card. Printed order is authoritative.
    pub fn printed_room_faces(&self) -> Option<[&str; 2]> {
        if self.layout != CardLayout::Split || self.card_types != [CardType::Enchantment]
            || self.subtypes.as_slice() != ["room"]
        {
            return None;
        }
        let (left, right) = self.name.split_once(" // ")?;
        let secondary = self.secondary_face.as_ref()?;
        (!left.is_empty() && !right.is_empty() && left != right && !right.contains(" // ")
            && secondary.name == right && secondary.face_id == right
            && secondary.card_types == [CardType::Enchantment]
            && secondary.subtypes.as_slice() == ["room"])
            .then_some([left, right])
    }

    pub fn room_door_cost(&self, door: super::state::RoomDoor) -> Option<ManaCost> {
        self.printed_room_faces()?;
        match door {
            super::state::RoomDoor::Left => self.mana_cost,
            super::state::RoomDoor::Right => self.secondary_face.as_ref()?.mana_cost,
        }
    }

    pub fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }

    pub fn spell_ability(&self) -> Option<&AbilityDefinition> {
        self.abilities
            .iter()
            .find(|ability| ability.kind == AbilityKind::Spell)
    }

    /// The separate instant or sorcery inset of a physical Prepared card.
    pub(crate) fn prepared_inset(&self) -> Option<&CardFaceDefinition> {
        if self.layout != CardLayout::Prepare || self.token || !self.has_type(CardType::Creature) {
            return None;
        }
        let inset = self.secondary_face.as_ref()?;
        let spell = match inset.abilities.as_slice() {
            [spell] => spell,
            [spell, _] if self.prepared_next_cast_pair().is_some() => spell,
            _ => return None,
        };
        (matches!(inset.card_types.as_slice(), [CardType::Instant] | [CardType::Sorcery])
            && !inset.face_id.is_empty() && inset.mana_cost.is_some()
            && spell.kind == AbilityKind::Spell && !spell.instructions.is_empty())
            .then_some(inset)
    }

    /// The exact source-local next-spell copy companion on a Prepared inset.
    pub(crate) fn prepared_next_cast_pair(&self) -> Option<(&AbilityDefinition, &AbilityDefinition)> {
        use self::instruction::{DelayedScheduleTiming, NextCastSpellScope, StackCopySource, StackCopyTargetMode};
        let face = self.secondary_face.as_ref()?;
        let [spell, child] = face.abilities.as_slice() else { return None };
        if self.layout != CardLayout::Prepare || self.token || !self.has_type(CardType::Creature)
            || !matches!(face.card_types.as_slice(), [CardType::Instant] | [CardType::Sorcery])
            || face.mana_cost.is_none()
            || spell.id != format!("{}:spell:{}", self.id, face.face_id)
            || child.id != format!("{}:delayed:0", spell.id)
            || spell.kind != AbilityKind::Spell || spell.has_mode_shape() || spell.costs.is_some()
            || !spell.targets.is_empty() || !spell.target_groups.is_empty()
            || !matches!(child.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
            || child.has_mode_shape() || child.costs.is_some()
            || !child.targets.is_empty() || !child.target_groups.is_empty()
            || !matches!(spell.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
                },
                ability_id, bind_source: false, object_binding: None,
            }] if ability_id == &child.id)
            || !matches!(child.instructions.as_slice(), [Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }])
        {
            return None;
        }
        Some((spell, child))
    }

    /// Inset profile currently supported by the paid priority route.
    pub(crate) fn paid_prepared_inset(&self) -> Option<&CardFaceDefinition> {
        let face = self.prepared_inset()?;
        let spell = &face.abilities[0];
        let ordinary_targets = spell.target_groups.is_empty() || (spell.targets.is_empty()
            && matches!(spell.target_groups.as_slice(), [group] if {
                use self::action_targets::{TargetCount, TargetGroup, TargetGroupId};
                let creature = TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![crate::game::state::Zone::Battlefield],
                    types_any: vec![CardType::Creature], ..Default::default()
                }};
                (group.requirement == TargetRequirement::Creature || group.requirement == creature)
                    && *group == TargetGroup::new(TargetGroupId(0), group.requirement.clone(),
                        TargetCount::Range { minimum: 1, maximum: 2 })
            }));
        (ordinary_targets && !spell.has_mode_shape()
            && spell.costs.as_ref().is_none_or(|cost| {
                let mut unsupported = cost.clone();
                unsupported.x_units = 0;
                unsupported.extended_mana = None;
                cost.x_units <= 1 && unsupported == CostSpec::default()
                    && cost.extended_mana.as_ref().is_none_or(|mana| {
                        use self::cost::SpecialManaSymbol;
                        mana.x_count == 0 && matches!(mana.symbols.as_slice(), [SpecialManaSymbol::Hybrid { .. }])
                    })
            }))
            .then_some(face)
    }

    pub fn reconfigure_attach_ability(&self) -> Option<&AbilityDefinition> {
        validation::reconfigure_pair(self).map(|[attach, _]| attach)
    }

    pub fn continuous_modifiers(&self) -> impl Iterator<Item = &ContinuousModifier> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::Continuous { modifier } => Some(modifier),
                _ => None,
            })
    }

    pub fn cast_cost_modifiers(&self) -> impl Iterator<Item = &CastCostModifier> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::CastCost { modifier } => Some(modifier),
                _ => None,
            })
    }

    pub fn activation_cost_modifiers(&self) -> impl Iterator<Item = &ActivationCostModifier> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::ActivationCost { modifier } => Some(modifier),
                _ => None,
            })
    }

    pub fn damage_rules(&self) -> impl Iterator<Item = &DamageRule> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::DamageRule { rule } => Some(rule),
                _ => None,
            })
    }

    pub fn untap_rules(&self) -> impl Iterator<Item = &UntapStepRule> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::UntapStepRule { rule } => Some(rule),
                _ => None,
            })
    }

    pub fn turn_step_skip_rules(&self) -> impl Iterator<Item = &TurnStepSkipRule> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::TurnStepSkipRule { rule } => Some(rule),
                _ => None,
            })
    }

    pub fn deck_construction_rules(&self) -> impl Iterator<Item = &DeckConstructionRule> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::DeckConstructionRule { rule } => Some(rule),
                _ => None,
            })
    }

    pub fn deck_copy_limit_rule(&self) -> Option<(&str, Option<u32>)> {
        self.deck_construction_rules().find_map(|rule| match &rule.rule {
            DeckConstructionRuleKind::CopyLimit { card_name, maximum } => {
                Some((card_name.as_str(), *maximum))
            }
            DeckConstructionRuleKind::Designated { .. } => None,
        })
    }

    /// Count the English card name across printings and registration roles.
    /// A conflicting definition may never relax an already recorded limit.
    pub fn record_deck_copies(
        &self,
        copies: &mut std::collections::BTreeMap<String, (usize, usize)>,
        quantity: usize,
        default_limit: usize,
    ) {
        let limit = match self.deck_copy_limit_rule() {
            Some((_, Some(maximum))) => maximum as usize,
            Some((_, None)) => usize::MAX,
            None if registration::is_basic_land(self) => usize::MAX,
            None => default_limit,
        };
        let entry = copies.entry(self.name.clone()).or_insert((0, limit));
        entry.0 = entry.0.saturating_add(quantity);
        entry.1 = entry.1.min(limit);
    }

    pub fn designated_construction_grants(&self) -> impl Iterator<Item = ConstructionGrant> + '_ {
        self.deck_construction_rules().filter_map(|rule| match &rule.rule {
            DeckConstructionRuleKind::Designated { grant } => Some(*grant),
            DeckConstructionRuleKind::CopyLimit { .. } => None,
        })
    }

    pub fn static_action_permissions(
        &self,
    ) -> impl Iterator<Item = &crate::game::effects::static_permissions::StaticActionPermission>
    {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::StaticActionPermission { permission } => Some(permission),
                _ => None,
            })
    }

    pub fn cast_static_rules(
        &self,
    ) -> impl Iterator<Item = &crate::game::effects::cast_permissions::StaticCastRuleSpec> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::CastStaticRule { rule } => Some(rule),
                _ => None,
            })
    }

    pub fn entry_rules(&self) -> impl Iterator<Item = &EntryRule> {
        self.abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::Entry { rule } => Some(rule),
                _ => None,
            })
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckEntry {
    pub card: CardId,
    pub quantity: u16,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckDefinition {
    pub name: String,
    pub commander: CardId,
    pub main: Vec<DeckEntry>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardProvenance {
    pub oracle_source_hash: String,
    pub rulings_source_hash: String,
    pub card_program_fingerprint: String,
    pub commander_legal: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PackProvenance {
    pub source_revision: String,
    pub compiler_version: String,
    pub card_program_schema_version: u16,
    pub profile: String,
    pub rules_source_sha256: String,
    pub oracle_source_sha256: String,
    pub rulings_source_sha256: String,
    pub capability_registry_fingerprint: String,
    pub capability_evidence_fingerprint: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub authoring_inputs_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub producer_extension_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub profile_receipt: Option<ProfileReceipt>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProfileReceipt {
    pub profile: CapabilityProfile,
    pub card_programs_sha256: String,
}

#[derive(Debug)]
pub struct ArtifactError(String);

impl ArtifactError {
    fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

impl fmt::Display for ArtifactError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(out)
    }
}

impl std::error::Error for ArtifactError {}

#[derive(Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdmissionStage {
    CardDefinition,
    Ability,
    Deck,
}

#[derive(Debug, Serialize)]
pub struct ArtifactIssue {
    pub stage: AdmissionStage,
    pub card: Option<CardId>,
    pub ability: Option<AbilityId>,
    pub deck: Option<String>,
    pub code: ErrorCode,
    pub capability: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub instruction_path: Option<InstructionPath>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
    pub detail: String,
}

#[derive(Debug, Serialize)]
pub struct ArtifactAdmissionReport {
    pub fingerprint: String,
    pub schema_version: u16,
    pub cards_checked: usize,
    pub derivatives_checked: usize,
    pub abilities_checked: usize,
    pub decks_checked: usize,
    pub issues: Vec<ArtifactIssue>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pack {
    schema_version: u16,
    fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    decks: Vec<DeckDefinition>,
    token_definitions: Vec<TokenDefinition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    source_slots: Option<source_slots::SourceSlotReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    registered_decks: Vec<RegisteredDeck>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub emblems: Vec<EmblemDefinition>,
}

#[derive(Clone, Copy, Debug)]
enum ProgramLocation {
    Primary(usize),
    Secondary(usize),
}

#[derive(Debug)]
pub struct Catalog {
    schema_version: u16,
    profile: CapabilityProfile,
    pack_fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    pack_len: usize,
    card_index: BTreeMap<CardId, usize>,
    ability_index: BTreeMap<AbilityId, (usize, ProgramLocation)>,
    effect_index: EffectIndex,
    reanimation_companions: reanimation_departure::Companions,
    decks: Vec<DeckDefinition>,
    registered_decks: Vec<RegisteredDeck>,
    emblems: Vec<EmblemDefinition>,
    tracks_upkeep_boundaries: bool,
    pub(crate) tracks_permanent_activations: bool,
    pub(crate) tracks_expend: bool,
    pub(crate) tracks_player_speed: bool,
    form_sources: std::collections::BTreeSet<String>,
}

pub(crate) mod reanimation_departure;

type EffectIndex = BTreeMap<
    AbilityId,
    BTreeMap<Option<ModeId>, BTreeMap<InstructionPath, effect_operands::CanonicalEffect>>,
>;

// This is an exclusion test only. A qualifying source anywhere in the
// catalog still requires the full battlefield walk and per-object predicates.
// Check the final catalog including materialized derivative tokens.
fn form_sources(cards: &[CardDefinition]) -> std::collections::BTreeSet<String> {
    cards.iter().filter(|card| card.all_face_abilities().any(|ability| {
        match &ability.kind {
            AbilityKind::ControlledEnchantmentAnimation => true,
            AbilityKind::QualifiedContinuous { modifier } => !modifier.form_changes.is_empty(),
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().any(|modifier| !modifier.form_changes.is_empty())
            }
            _ => false,
        }
    })).map(|card| card.id.clone()).collect()
}

impl Catalog {
    pub fn from_json(bytes: &[u8]) -> Result<Self, ArtifactError> {
        Self::from_json_for(bytes, CapabilityProfile::CommanderReview)
    }

    pub fn from_json_for(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        let mut catalog = Self::decode_verified(bytes, expected)?;
        let mut index = EffectIndex::new();
        validation::visit_issues(
            &catalog,
            |issue| Err(ArtifactError::new(issue.detail)),
            |ability, mode, path, effect| {
                index
                    .entry(ability.into())
                    .or_default()
                    .entry(mode)
                    .or_default()
                    .insert(path, effect);
            },
        )?;
        catalog.effect_index = index;
        Ok(catalog)
    }

    /// Inspect all independently validated cards and abilities in one verified pack.
    /// Digest, source, index or derivative-closure failures stop before the walk.
    /// This API never returns a catalog that could start a match.
    pub fn diagnose_json(bytes: &[u8]) -> Result<ArtifactAdmissionReport, ArtifactError> {
        Self::diagnose_json_for(bytes, CapabilityProfile::CommanderReview)
    }

    pub fn diagnose_json_for(
        bytes: &[u8],
        expected: CapabilityProfile,
    ) -> Result<ArtifactAdmissionReport, ArtifactError> {
        let catalog = Self::decode_verified(bytes, expected)?;
        let mut issues = Vec::new();
        validation::visit_issues(
            &catalog,
            |issue| {
                issues.push(issue);
                Ok(())
            },
            |_, _, _, _| {},
        )?;
        let derivatives_checked = catalog.cards.iter().filter(|card| card.token).count();
        Ok(ArtifactAdmissionReport {
            fingerprint: catalog.pack_fingerprint,
            schema_version: catalog.schema_version,
            cards_checked: catalog.cards.len() - derivatives_checked,
            derivatives_checked,
            abilities_checked: catalog.ability_index.len(),
            decks_checked: catalog.decks.len() + catalog.registered_decks.len(),
            issues,
        })
    }

    fn decode_verified(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        // Recursive operation variants can exhaust the small Windows debug
        // caller stack during serde decoding. Keep the exact same validation
        // and recursion limits as the release and browser paths.
        #[cfg(all(windows, debug_assertions))]
        {
            std::thread::scope(|scope| {
                std::thread::Builder::new()
                    .name("native-pack-decode".into())
                    .stack_size(16 * 1024 * 1024)
                    .spawn_scoped(scope, || Self::decode_pack(bytes, expected))
                    .map_err(|e| ArtifactError::new(format!("Cannot start pack decoder: {e}")))?
                    .join()
                    .unwrap_or_else(|e| std::panic::resume_unwind(e))
            })
        }
        #[cfg(not(all(windows, debug_assertions)))]
        Self::decode_pack(bytes, expected)
    }

    fn decode_pack(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        #[derive(Deserialize)]
        struct Header {
            schema_version: u16,
        }
        let header: Header = serde_json::from_slice(bytes).map_err(|error| {
            ArtifactError::new(format!("Invalid native card pack header: {error}"))
        })?;
        let (mut pack, source_wire) = match header.schema_version {
            1 => (legacy::load_v1(bytes)?, None),
            2 | 3 | 4 | 5 | PACK_SCHEMA_VERSION => {
                let pack: Pack = serde_json::from_slice(bytes).map_err(|error| {
                    ArtifactError::new(format!("Invalid native card pack: {error}"))
                })?;
                let wire: serde_json::Value = serde_json::from_slice(bytes).map_err(|error| {
                    ArtifactError::new(format!("Invalid native card pack wire: {error}"))
                })?;
                verify_fingerprint(&wire, &pack.fingerprint)?;
                if header.schema_version < 6 {
                    validation::reject_v6_wire_fields(&wire)?;
                }
                if header.schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION
                    && wire.get("emblems").is_some()
                {
                    return Err(ArtifactError::new(format!(
                        "Emblem definitions require schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}"
                    )));
                }
                if header.schema_version < 5
                    && (wire.get("registered_decks").is_some()
                        || wire["cards"].as_array().is_some_and(|cards| {
                            cards.iter().any(|card| card.get("snow").is_some())
                        }))
                {
                    return Err(ArtifactError::new(
                        "Registered deck or Snow metadata requires schema-v5",
                    ));
                }
                (pack, (header.schema_version >= 4).then_some(wire))
            }
            version => {
                return Err(ArtifactError::new(format!(
                    "Unsupported native card pack schema {version}"
                )));
            }
        };
        validation::validate_provenance(&pack.provenance, pack.schema_version)?;
        let profile = CapabilityProfile::from_name(&pack.provenance.profile)?;
        if expected != profile {
            return Err(profile_mismatch(expected, profile));
        }
        validation::verify_profile_receipt(&pack, profile)?;
        source_slots::verify(&pack, profile, source_wire.as_ref())?;
        if pack.cards.is_empty() {
            return Err(ArtifactError::new(
                "Native card pack has no card definitions",
            ));
        }
        let token_rows = validation::materialize_tokens(
            &pack.cards,
            &pack.token_definitions,
            pack.schema_version,
        )?;
        if pack.cards.iter().any(|card| card.token) {
            return Err(ArtifactError::new(
                "Token definitions must use the derivative inventory",
            ));
        }
        pack.cards.extend(token_rows);
        let pack_len = pack.cards.len();
        dungeon::append_for_pack(&mut pack.cards, pack.schema_version)?;
        let (card_index, ability_index, tracks_upkeep_boundaries) =
            index_pack_cards(&pack.cards, pack.schema_version)?;
        validate_emblems(&pack.emblems, pack.schema_version)?;
        let reanimation_companions = if pack.schema_version == 6 {
            reanimation_departure::derive(&pack.cards, &ability_index)?
        } else {
            Default::default()
        };
        Ok(Self {
            schema_version: pack.schema_version,
            profile,
            pack_fingerprint: pack.fingerprint,
            provenance: pack.provenance,
            tracks_permanent_activations: tracks_permanent_activations(&pack.cards),
            tracks_expend: tracks_expend(&pack.cards),
            tracks_player_speed: tracks_player_speed(&pack.cards),
            form_sources: form_sources(&pack.cards),
            cards: pack.cards,
            pack_len,
            card_index,
            ability_index,
            effect_index: EffectIndex::new(),
            reanimation_companions,
            decks: pack.decks,
            registered_decks: pack.registered_decks,
            emblems: pack.emblems,
            tracks_upkeep_boundaries,
        })
    }

    pub(crate) fn normalized_effect(
        &self,
        ability: &str,
        path: &InstructionPath,
    ) -> Option<&effect_operands::CanonicalEffect> {
        self.effect_index.get(ability)?.get(&None)?.get(path)
    }

    pub(crate) fn normalized_effect_in_mode(
        &self,
        ability: &str,
        mode: ModeId,
        path: &InstructionPath,
    ) -> Option<&effect_operands::CanonicalEffect> {
        self.effect_index.get(ability)?.get(&Some(mode))?.get(path)
    }

    pub fn card(&self, id: &str) -> Option<&CardDefinition> {
        self.card_index.get(id).map(|&index| &self.cards[index])
    }

    pub fn ability(&self, id: &str) -> Option<&AbilityDefinition> {
        self.ability_index
            .get(id)
            .and_then(|&(card, location)| match location {
                ProgramLocation::Primary(index) => self.cards[card].abilities.get(index),
                ProgramLocation::Secondary(index) => self.cards[card].secondary_face.as_ref()?.abilities.get(index),
            })
            .or_else(|| self.reanimation_companions.get(id).map(|(_, ability)| ability))
    }

    pub(crate) fn reanimation_companion(&self, card: &str, id: &str) -> Option<&AbilityDefinition> {
        let (index, ability) = self.reanimation_companions.get(id)?;
        (self.cards[*index].id == card).then_some(ability)
    }

    pub(crate) fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>> {
        let &(index, location) = self.ability_index.get(id)?;
        let card = self.cards.get(index)?;
        let secondary = match location {
            ProgramLocation::Primary(_) => None,
            ProgramLocation::Secondary(_) => Some(card.secondary_face.as_ref()?),
        };
        Some(match secondary {
            None => CardFaceRef {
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
            },
            Some(face) => CardFaceRef {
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
            },
        })
    }

    pub fn card_for_ability(&self, id: &str) -> Option<&CardDefinition> {
        self.ability_index
            .get(id)
            .map(|&(card, _)| &self.cards[card])
    }

    pub fn token(&self, id: &str) -> Option<&CardDefinition> {
        self.card(id).filter(|definition| definition.token)
    }

    /// Return a pack token only at the canonical non-modal root of its parent ability.
    pub(in crate::game) fn token_at_instruction_root(
        &self,
        id: &str,
        parent_ability: &str,
        root: usize,
    ) -> Option<&CardDefinition> {
        let path = derivative_address::require_derivative_path(
            id, parent_ability, self.schema_version, None,
        ).ok()?;
        (path.root() == root).then(|| self.token(id)).flatten()
    }

    pub fn schema_version(&self) -> u16 {
        self.schema_version
    }

    pub fn profile(&self) -> CapabilityProfile {
        self.profile
    }

    pub fn require_profile(&self, expected: CapabilityProfile) -> Result<(), ArtifactError> {
        if expected != self.profile {
            return Err(profile_mismatch(expected, self.profile));
        }
        Ok(())
    }

    pub fn cards(&self) -> impl ExactSizeIterator<Item = &CardDefinition> {
        self.cards[..self.pack_len].iter()
    }

    pub fn decks(&self) -> &[DeckDefinition] {
        &self.decks
    }

    pub fn registered_deck(&self, id: &str) -> Option<&RegisteredDeck> {
        self.registered_decks.iter().find(|deck| deck.id == id)
    }

    pub fn original_card_identity(&self, id: &str) -> Option<OriginalCardIdentity<'_>> {
        self.card(id)
            .and_then(OriginalCardIdentity::from_definition)
    }

    pub fn registered_decks(&self) -> &[RegisteredDeck] {
        &self.registered_decks
    }

    pub fn emblem(&self, id: &str) -> Option<&EmblemDefinition> {
        self.emblems.iter().find(|emblem| emblem.id == id)
    }

    pub fn emblems(&self) -> &[EmblemDefinition] {
        &self.emblems
    }

    pub fn validate_registered_deck_match(
        &self,
        id: &str,
        expected_scope: RegistrationScope,
        expected_profile: CapabilityProfile,
        entries: &[RegisteredDeckEntry],
    ) -> Result<&RegisteredDeck, Error> {
        self.require_profile(expected_profile)
            .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))?;
        self.registered_deck(id)
            .filter(|deck| deck.scope == expected_scope && deck.entries == entries)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "ordered physical deck does not match its exact registration",
                )
            })
    }

    pub fn lookup_registered_deck(
        &self,
        expected_scope: RegistrationScope,
        expected_profile: CapabilityProfile,
        entries: &[RegisteredDeckEntry],
    ) -> Result<&RegisteredDeck, Error> {
        self.require_profile(expected_profile)
            .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))?;
        let mut matches = self
            .registered_decks
            .iter()
            .filter(|deck| deck.scope == expected_scope && deck.entries == entries);
        let Some(deck) = matches.next() else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ordered physical deck has no exact registration",
            ));
        };
        if matches.next().is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ordered physical deck has multiple matching registrations",
            ));
        }
        Ok(deck)
    }

    pub fn tracks_upkeep_boundaries(&self) -> bool {
        self.tracks_upkeep_boundaries
    }

    pub(crate) fn has_form_sources(&self) -> bool {
        !self.form_sources.is_empty()
    }

    /// Negative prefilter only. Activation, controller, current face and
    /// recipient matching are still evaluated on the live battlefield.
    pub(crate) fn may_supply_global_form(&self, definition: &str) -> bool {
        self.form_sources.contains(definition)
    }

    pub fn validate_deck(&self, commanders: &[CardId], library: &[CardId]) -> Result<(), Error> {
        let [commander] = commanders else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Expected one supported commander",
            ));
        };
        validation::validate_deck(
            self,
            commander,
            library.iter().map(|id| (id.as_str(), 1usize)),
        )
        .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))
    }

    pub fn fingerprint(&self) -> &str {
        &self.pack_fingerprint
    }

    pub fn provenance(&self) -> &PackProvenance {
        &self.provenance
    }
}

fn profile_mismatch(expected: CapabilityProfile, actual: CapabilityProfile) -> ArtifactError {
    ArtifactError::new(format!(
        "Expected capability profile {} but pack proves {}",
        expected.name(),
        actual.name()
    ))
}

pub(super) fn unique<T: Ord>(values: &[T]) -> bool {
    values
        .iter()
        .collect::<std::collections::BTreeSet<_>>()
        .len()
        == values.len()
}

fn fingerprint(value: &impl Serialize, omitted_field: &str) -> Result<String, ArtifactError> {
    let mut payload = serde_json::to_value(value).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    payload
        .as_object_mut()
        .expect("a serialized pack is an object")
        .remove(omitted_field);
    let mut canonical = Vec::new();
    validation::write_canonical(&payload, &mut canonical).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    Ok(sha256_hex(&canonical))
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PackAssemblyReceipt {
    pub fingerprint: String,
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub cards: usize,
    pub token_definitions: usize,
    pub decks: usize,
}

pub(crate) fn canonical_fingerprint(
    value: &impl Serialize,
    omitted_field: &str,
) -> Result<String, ArtifactError> {
    fingerprint(value, omitted_field)
}

/// Assemble a canonical `Pack`, stamp its derived digests, serialize it to JSON,
/// and self-verify the emitted bytes through `Catalog::from_json_for`.
pub(crate) fn assemble_verified_pack_json(
    schema_version: u16,
    profile: CapabilityProfile,
    mut provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
    decks: Vec<DeckDefinition>,
    source_slots: Option<source_slots::SourceSlotReceipt>,
) -> Result<(Vec<u8>, PackAssemblyReceipt), ArtifactError> {
    if !(2..=PACK_SCHEMA_VERSION).contains(&schema_version) {
        return Err(ArtifactError::new(format!(
            "Unsupported native card pack schema {schema_version}; expected 2..={PACK_SCHEMA_VERSION}"
        )));
    }
    if cards.is_empty() {
        return Err(ArtifactError::new(
            "Native card pack has no card definitions",
        ));
    }
    if cards.windows(2).any(|pair| pair[0].id >= pair[1].id) {
        return Err(ArtifactError::new(
            "Native card pack cards must be strictly sorted by id",
        ));
    }
    stamp_token_digests(&mut token_definitions)?;
    if !decks.is_empty() && profile != CapabilityProfile::CommanderReview {
        return Err(ArtifactError::new(format!(
            "Decks are only admitted for profile {} (got {})",
            CapabilityProfile::CommanderReview.name(),
            profile.name()
        )));
    }
    if schema_version >= 3 {
        provenance.profile_receipt = Some(ProfileReceipt {
            profile,
            card_programs_sha256: validation::profile_program_fingerprint(&cards, profile)?,
        });
    } else if provenance.profile_receipt.is_some() {
        return Err(ArtifactError::new(
            "Profile receipt requires pack schema version 3 or newer",
        ));
    }
    if schema_version >= 4 && source_slots.is_none() {
        return Err(ArtifactError::new(
            "Source-slot receipt is required for pack schema version 4 or newer",
        ));
    }
    if schema_version < 4 && source_slots.is_some() {
        return Err(ArtifactError::new(
            "Source-slot receipt requires pack schema version 4 or newer",
        ));
    }
    let card_count = cards.len();
    let token_count = token_definitions.len();
    let deck_count = decks.len();
    let mut pack = Pack {
        schema_version,
        fingerprint: String::new(),
        provenance,
        cards,
        decks,
        token_definitions,
        source_slots,
        registered_decks: Vec::new(),
        emblems: Vec::new(),
    };
    pack.fingerprint = fingerprint(&pack, "fingerprint")?;
    let mut bytes = serde_json::to_vec_pretty(&pack).map_err(|error| {
        ArtifactError::new(format!("Cannot serialize native card pack: {error}"))
    })?;
    bytes.push(b'\n');
    let verified = Catalog::from_json_for(&bytes, profile)?;
    Ok((
        bytes,
        PackAssemblyReceipt {
            fingerprint: verified.fingerprint().to_owned(),
            schema_version,
            profile,
            cards: card_count,
            token_definitions: token_count,
            decks: deck_count,
        },
    ))
}

fn verify_fingerprint(value: &impl Serialize, expected: &str) -> Result<(), ArtifactError> {
    if fingerprint(value, "fingerprint")? != expected {
        return Err(ArtifactError::new("Native card pack fingerprint mismatch"));
    }
    Ok(())
}

#[cfg(test)]
pub(crate) fn fixture_card_provenance() -> CardProvenance {
    let pin = "0".repeat(64);
    CardProvenance {
        oracle_source_hash: pin.clone(),
        rulings_source_hash: pin.clone(),
        card_program_fingerprint: pin,
        commander_legal: true,
    }
}

#[cfg(test)]
pub(crate) fn fixture_ability(
    id: impl Into<AbilityId>,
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

#[cfg(test)]
pub(crate) fn fixture_forest(id: &str) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: "Forest".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["forest".into()],
        power: None,
        toughness: None,
        keywords: vec![],
        colors: vec![],
        color_identity: vec![ManaColor::Green],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![fixture_ability(
            format!("{id}:static:front:intrinsic-mana-forest"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            vec![],
            vec![],
        )],
        source: fixture_card_provenance(),
        saga_final_chapter: None,
    }
}

#[cfg(test)]
pub(super) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_with_tokens(cards, Vec::new())
}

#[cfg(test)]
pub(super) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_v6_with_tokens(cards, Vec::new())
}

#[cfg(test)]
pub(super) fn fixture_catalog_with_tokens(
    cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    stamp_token_digests(&mut token_definitions)?;
    let provenance =
        synthetic_provenance(&cards, CapabilityProfile::CommanderReview, "oracle-ir-v0-test-fixture")?;
    let mut pack = Pack {
        schema_version: 3,
        fingerprint: String::new(),
        provenance,
        cards,
        decks: Vec::new(),
        token_definitions,
        source_slots: None,
        registered_decks: Vec::new(),
        emblems: Vec::new(),
    };
    pack.fingerprint = fingerprint(&pack, "fingerprint")?;
    let bytes = serde_json::to_vec(&pack)
        .map_err(|error| ArtifactError::new(format!("Cannot serialize native fixture: {error}")))?;
    Catalog::from_json(&bytes)
}

impl Catalog {
    /// Validate a single lowered card and its derivative token definitions
    /// directly through `validation::visit_issues` without fabricating a V4+
    /// `SourceSlotReceipt`. Used by the Rust V6 projector (`lowering::project`).
    pub(crate) fn from_lowered_card(
        card: CardDefinition,
        token_definitions: Vec<TokenDefinition>,
        schema_version: u16,
        profile: CapabilityProfile,
    ) -> Result<Self, ArtifactError> {
        build_synthetic_catalog(vec![card], token_definitions, schema_version, profile)
    }
}

/// Build a schema-v6 catalog for unit tests without fabricating a full V4+
/// `SourceSlotReceipt`. Still runs token materialization, index checks, and
/// `validation::visit_issues` under `PACK_SCHEMA_VERSION`.
#[cfg(test)]
pub(super) fn fixture_catalog_v6_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    build_synthetic_catalog(
        cards,
        token_definitions,
        PACK_SCHEMA_VERSION,
        CapabilityProfile::CommanderReview,
    )
}

fn stamp_token_digests(token_definitions: &mut [TokenDefinition]) -> Result<(), ArtifactError> {
    for definition in token_definitions {
        if definition.definition_sha256.is_empty() {
            definition.definition_sha256 = fingerprint(definition, "definition_sha256")?;
        }
    }
    Ok(())
}

fn synthetic_provenance(
    cards: &[CardDefinition],
    profile: CapabilityProfile,
    compiler_version: &str,
) -> Result<PackProvenance, ArtifactError> {
    Ok(PackProvenance {
        source_revision: "0".repeat(40),
        compiler_version: compiler_version.into(),
        card_program_schema_version: 2,
        profile: profile.name().into(),
        rules_source_sha256: "0".repeat(64),
        oracle_source_sha256: "0".repeat(64),
        rulings_source_sha256: "0".repeat(64),
        capability_registry_fingerprint: "0".repeat(64),
        capability_evidence_fingerprint: "0".repeat(64),
        authoring_inputs_sha256: Some("0".repeat(64)),
        producer_extension_sha256: Some("0".repeat(64)),
        profile_receipt: Some(ProfileReceipt {
            profile,
            card_programs_sha256: validation::profile_program_fingerprint(cards, profile)?,
        }),
    })
}

fn validate_emblems(
    emblems: &[EmblemDefinition],
    schema_version: u16,
) -> Result<(), ArtifactError> {
    if emblems.is_empty() {
        return Ok(());
    }
    if schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION {
        return Err(ArtifactError::new(format!(
            "Emblem definitions require schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}"
        )));
    }
    let mut seen_ids = std::collections::BTreeSet::new();
    for emblem in emblems {
        if emblem.requires_v6() && schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION {
            return Err(ArtifactError::new(format!(
                "Emblem definition {} requires schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}",
                emblem.id
            )));
        }
        emblem
            .validate()
            .map_err(|error| ArtifactError::new(error.to_string()))?;
        if !seen_ids.insert(emblem.id.as_str()) {
            return Err(ArtifactError::new(format!(
                "Duplicate emblem definition {}",
                emblem.id
            )));
        }
    }
    Ok(())
}

fn tracks_expend(cards: &[CardDefinition]) -> bool {
    cards.iter().flat_map(|card| {
        card.abilities.iter().chain(card.secondary_face.iter().flat_map(|face| &face.abilities))
    }).any(|ability| {
        matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                crate::game::events::Timing::Expend { .. })))
    })
}

fn tracks_player_speed(cards: &[CardDefinition]) -> bool {
    cards.iter().any(|card| {
        card.abilities.iter().chain(card.secondary_face.iter().flat_map(|face| &face.abilities))
            .any(|ability| matches!(ability.kind, AbilityKind::StartYourEngines))
    })
}

fn tracks_permanent_activations(cards: &[CardDefinition]) -> bool {
    cards.iter().flat_map(|card| &card.abilities).any(|ability| {
        matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                crate::game::events::Timing::PermanentAbilityActivated { .. })))
    })
}

fn index_pack_cards(
    cards: &[CardDefinition],
    schema_version: u16,
) -> Result<
    (
        BTreeMap<CardId, usize>,
        BTreeMap<AbilityId, (usize, ProgramLocation)>,
        bool,
    ),
    ArtifactError,
> {
    let mut card_index = BTreeMap::new();
    let mut ability_index = BTreeMap::new();
    for (card_index_value, card) in cards.iter().enumerate() {
        if card_index
            .insert(card.id.clone(), card_index_value)
            .is_some()
        {
            return Err(ArtifactError::new(format!(
                "Duplicate card definition {}",
                card.id
            )));
        }
        let primary = card.abilities.iter().enumerate().map(|(i, a)| (ProgramLocation::Primary(i), a));
        let secondary = card.secondary_face.iter().flat_map(|face| face.abilities.iter().enumerate())
            .map(|(i, a)| (ProgramLocation::Secondary(i), a));
        for (ability_index_value, ability) in primary.chain(secondary) {
            if ability_index
                .insert(ability.id.clone(), (card_index_value, ability_index_value))
                .is_some()
            {
                return Err(ArtifactError::new(format!(
                    "Duplicate ability definition {}",
                    ability.id
                )));
            }
        }
    }
    let tracks_upkeep_boundaries = schema_version >= 5
        && cards.iter().any(|card| {
            card.all_face_abilities().any(|ability| {
                ability
                    .instructions
                    .iter()
                    .any(|instruction| matches!(instruction, Operation::Echo { .. }))
            })
        });
    Ok((card_index, ability_index, tracks_upkeep_boundaries))
}

fn prepare_synthetic_catalog(
    mut cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
    schema_version: u16,
    profile: CapabilityProfile,
) -> Result<Catalog, ArtifactError> {
    stamp_token_digests(&mut token_definitions)?;
    let provenance = synthetic_provenance(&cards, profile, "oracle-ir-v0-synthetic")?;
    let token_rows = validation::materialize_tokens(&cards, &token_definitions, schema_version)?;
    if cards.iter().any(|card| card.token) {
        return Err(ArtifactError::new(
            "Token definitions must use the derivative inventory",
        ));
    }
    cards.extend(token_rows);
    let pack_len = cards.len();
    dungeon::append_for_pack(&mut cards, schema_version)?;
    let (card_index, ability_index, tracks_upkeep_boundaries) =
        index_pack_cards(&cards, schema_version)?;
    let reanimation_companions = if schema_version == 6 {
        reanimation_departure::derive(&cards, &ability_index)?
    } else {
        Default::default()
    };
    Ok(Catalog {
        schema_version,
        profile,
        pack_fingerprint: "0".repeat(64),
        provenance,
        tracks_permanent_activations: tracks_permanent_activations(&cards),
            tracks_expend: tracks_expend(&cards),
        tracks_player_speed: tracks_player_speed(&cards),
        form_sources: form_sources(&cards),
        cards,
        pack_len,
        card_index,
        ability_index,
        effect_index: EffectIndex::new(),
        reanimation_companions,
        decks: Vec::new(),
        registered_decks: Vec::new(),
        emblems: Vec::new(),
        tracks_upkeep_boundaries,
    })
}

fn build_synthetic_catalog(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
    schema_version: u16,
    profile: CapabilityProfile,
) -> Result<Catalog, ArtifactError> {
    let mut catalog = prepare_synthetic_catalog(cards, token_definitions, schema_version, profile)?;
    let mut index = EffectIndex::new();
    validation::visit_issues(
        &catalog,
        |issue| Err(ArtifactError::new(issue.detail)),
        |ability, mode, path, effect| {
            index
                .entry(ability.into())
                .or_default()
                .entry(mode)
                .or_default()
                .insert(path, effect);
        },
    )?;
    catalog.effect_index = index;
    Ok(catalog)
}

fn sha256_hex(bytes: &[u8]) -> String {
    use fmt::Write as _;
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing to a String succeeds");
    }
    hex
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_instant_card(id: &str, name: &str, ability_id: &str, token_id: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.to_owned(),
            name: name.to_owned(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                ability_id,
                AbilityKind::Spell,
                Vec::new(),
                vec![Operation::CreateToken {
                    token: token_id.to_owned(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_source_slot_receipt(card: &CardDefinition) -> source_slots::SourceSlotReceipt {
        let ability = &card.abilities[0];
        let ability_wire = serde_json::to_value(ability).expect("serialize ability");
        let wire_sha256 = canonical_fingerprint(&ability_wire, "").expect("ability wire hash");
        let mut receipt = serde_json::json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": [{
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": card.source.card_program_fingerprint,
                "implicit_permanent_spell": false,
                "slots": [{
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": wire_sha256
                    }
                }]
            }],
            "receipt_sha256": ""
        });
        let receipt_sha256 =
            canonical_fingerprint(&receipt, "receipt_sha256").expect("receipt hash");
        receipt["receipt_sha256"] = serde_json::Value::String(receipt_sha256);
        serde_json::from_value(receipt).expect("deserialize source slot receipt")
    }

    #[test]
    fn prepared_entry_keeps_its_incarnation_through_control_and_snapshot_changes() {
        use crate::game::events::{self, ZoneProposal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};

        let id = "00000000-0000-0000-0000-000000000095";
        let alice = SeatId(0);
        let bob = SeatId(1);
        let mut card = test_instant_card(id, "Fixture Student", &format!("{id}:spell:front"), "");
        card.layout = CardLayout::Prepare;
        card.card_types = vec![CardType::Creature];
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities[0].instructions.clear();
        card.abilities.push(fixture_ability(
            &format!("{id}:entry:prepared"),
            AbilityKind::Entry { rule: EntryRule::EntersPrepared },
            vec![], vec![],
        ));
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Inset".into(), name: "Fixture spell".into(),
            card_types: vec![CardType::Sorcery], legendary: false, basic: false,
            snow: false, world: false, subtypes: vec![], power: None, toughness: None,
            loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::White],
            mana_cost: Some(ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] }),
            aura_enchant: None, saga_final_chapter: None,
            abilities: vec![fixture_ability(
                &format!("{id}:spell:Inset"), AbilityKind::Spell, vec![],
                vec![Operation::GainLife { amount: 2 }],
            )],
        });
        assert!(validation::validate_card(&card, 6).is_ok());
        let mut unsupported = card.clone();
        unsupported.secondary_face.as_mut().unwrap().abilities[0].costs = Some(CostSpec {
            extended_mana: Some(cost::ExtendedManaCost {
                symbols: vec![cost::SpecialManaSymbol::Phyrexian { color: ManaColor::White, life_cost: 2 }],
                ..Default::default()
            }),
            ..Default::default()
        });
        assert!(validation::validate_card(&unsupported, 6).unwrap_err().to_string()
            .contains("executable paid inset copy cast"));
        let mut targeted = card.clone();
        targeted.color_identity.push(ManaColor::Blue);
        let target_face = targeted.secondary_face.as_mut().unwrap();
        target_face.colors.push(ManaColor::Blue);
        target_face.mana_cost = Some(ManaCost { generic: 1, colored: [0; 6] });
        let targeted_spell = &mut target_face.abilities[0];
        targeted_spell.targets = vec![TargetRequirement::Creature];
        targeted_spell.instructions = vec![Operation::AddCounters {
            target: 0, kind: CounterKind::PlusOnePlusOne, count: 1,
        }];
        targeted_spell.costs = Some(CostSpec {
            extended_mana: Some(cost::ExtendedManaCost {
                symbols: vec![cost::SpecialManaSymbol::Hybrid { left: ManaColor::White, right: ManaColor::Blue }],
                ..Default::default()
            }),
            ..Default::default()
        });
        assert_ne!(EntryRule::EntersPrepared.stacking_axis(), EntryRule::Tapped.stacking_axis());
        let mut malformed = card.clone();
        malformed.secondary_face.as_mut().unwrap().mana_cost = None;
        assert!(EntryRule::EntersPrepared.validate_for_definition(&malformed).is_err());

        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "prepared-entry".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Hand,
                tapped: false, commander: false,
            }],
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let hand = state.card(state.objects_in(alice, Zone::Hand)[0]).unwrap().reference();
        assert!(state.commit_prepared(&catalog, hand).is_err());
        let entry = ZoneProposal::for_object(&state, hand, Zone::Battlefield, Some(alice)).unwrap();
        let permanent = events::move_zone(&mut state, &catalog, entry).unwrap().object;
        assert_eq!(state.prepared_inset(&catalog, alice, permanent).unwrap().face_id, "Inset");
        assert!(state.prepared_inset(&catalog, bob, permanent).is_none());
        assert!(!state.commit_prepared(&catalog, permanent).unwrap());
        state.change_control(permanent, bob).unwrap();
        let mut restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        assert!(restored.prepared_inset(&catalog, alice, permanent).is_none());
        assert!(restored.prepared_inset(&catalog, bob, permanent).is_some());
        let new_hand = restored.move_object(permanent, Zone::Hand, None).unwrap();
        assert!(!restored.object(new_hand).unwrap().is_prepared());
        assert!(restored.prepared_inset(&catalog, bob, permanent).is_none());
        assert!(restored.commit_prepared(&catalog, permanent).is_err());
        use crate::game::Game;
        use crate::game::scheduler::stack;
        use crate::game::state::Snapshot;
        use crate::game::wire::{Action, Command, Selection, Viewer};
        use std::sync::Arc;

        let catalog = Arc::new(catalog);
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "paid-prepared".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let carrier = game.trusted_state().battlefield().next().unwrap().reference();
        game.state.commit_prepared(&catalog, carrier).unwrap();
        let command = |game: &Game, actor, accepts: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            decision.offers.iter().find(|offer| accepts(&offer.action)).map(|offer| Command {
                pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices: vec![] },
            })
        };
        let inset = format!("{id}:spell:Inset");
        let want = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        assert!(command(&game, alice, &want).is_none());
        assert!(game.trusted_state().object(carrier).unwrap().is_prepared());
        game.state.add_mana(alice, [1, 0, 0, 0, 0, 1]).unwrap();
        let cast = command(&game, alice, &want).expect("printed-cost inset offer");
        let before = game.snapshot();
        let mut repeated = Game::restore(Arc::clone(&catalog), before).unwrap();
        game.submit(&cast).unwrap();
        repeated.submit(&cast).unwrap();
        assert_eq!(serde_json::to_value(game.snapshot()).unwrap(),
            serde_json::to_value(repeated.snapshot()).unwrap());
        let entry = stack(game.trusted_state()).last().unwrap();
        let copy = entry.object.source.unwrap();
        assert_ne!(copy.id, carrier.id);
        assert!(!entry.is_copy);
        assert_eq!(entry.paid_cost.as_ref().unwrap().announced_source, carrier);
        assert_eq!(game.trusted_state().object(carrier).unwrap().zone, Zone::Battlefield);
        assert!(!game.trusted_state().object(carrier).unwrap().is_prepared());
        assert_eq!(game.trusted_state().player(alice).unwrap().mana, [0; 6]);

        let saved = game.snapshot();
        let mut forged = serde_json::to_value(&saved).unwrap();
        let saved_entry = &mut forged["state"]["scheduler"]["stack"][0];
        saved_entry["paid_cost"]["announced_source"] = serde_json::to_value(copy).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), serde_json::from_value::<Snapshot>(forged).unwrap()).is_err());
        let mut reopened = Game::restore(Arc::clone(&catalog), saved).unwrap();
        for actor in [alice, bob] {
            let pass = command(&reopened, actor, &|action| *action == Action::Pass).unwrap();
            reopened.submit(&pass).unwrap();
        }
        assert_eq!(reopened.trusted_state().player(alice).unwrap().life, 42);
        assert!(reopened.trusted_state().object(copy).is_err());
        assert!(reopened.trusted_state().objects_in(alice, Zone::Graveyard).is_empty());

        use crate::game::wire::{ChoiceInput, ChoiceValue, Target};
        let mut grouped = targeted.clone();
        let targeted_catalog = Arc::new(fixture_catalog_v6(vec![targeted]).unwrap());
        let mut targeted_game = Game::from_checked_fixture(Arc::clone(&targeted_catalog), Fixture {
            game_id: "paid-prepared-targeted-hybrid".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let source = targeted_game.trusted_state().battlefield().next().unwrap().reference();
        targeted_game.state.commit_prepared(&targeted_catalog, source).unwrap();
        targeted_game.state.add_mana(alice, [0, 1, 0, 0, 0, 1]).unwrap();
        let cast_inset = |action: &Action| matches!(action, Action::Cast { source: from, ability }
            if *from == source && ability == &inset);
        let issued = targeted_game.observe(Viewer::Seat(alice)).unwrap().decision.unwrap();
        let casts: Vec<_> = issued.offers.iter().filter(|offer| cast_inset(&offer.action)).collect();
        let [offer] = casts.as_slice() else { panic!("expected only the payable hybrid route") };
        let blue = offer.choices.iter().find(|slot| slot.id == "prepared_hybrid").unwrap();
        assert_eq!(blue.options, [ChoiceValue::Option { id: "blue".into() }]);
        let own = ChoiceValue::Target { target: Target::Object { object: source } };
        assert!(offer.choices.iter().any(|slot| slot.id == "target_0" && slot.options.contains(&own)));
        let mut targeted_cast = command(&targeted_game, alice, &cast_inset).unwrap();
        targeted_cast.selection.choices = vec![
            ChoiceInput { slot: blue.id.clone(), values: blue.options.clone() },
            ChoiceInput { slot: "target_0".into(), values: vec![own] },
        ];
        let mut wrong = targeted_cast.clone();
        wrong.selection.choices[0].values = vec![ChoiceValue::Option { id: "white".into() }];
        let before = targeted_game.snapshot();
        assert!(targeted_game.submit(&wrong).is_err());
        assert_eq!(serde_json::to_value(&before).unwrap(), serde_json::to_value(targeted_game.snapshot()).unwrap());
        targeted_game.submit(&targeted_cast).unwrap();
        let mut restored_target = Game::restore(targeted_catalog, targeted_game.snapshot()).unwrap();
        for actor in [alice, bob] {
            let pass = command(&restored_target, actor, &|action| *action == Action::Pass).unwrap();
            restored_target.submit(&pass).unwrap();
        }
        let carrier = restored_target.trusted_state().object(source).unwrap();
        assert_eq!(carrier.zone, Zone::Battlefield);
        assert_eq!(carrier.counters.get("+1/+1"), Some(&1));
        assert!(!carrier.is_prepared());

        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        let grouped_inset = grouped.secondary_face.as_mut().unwrap();
        let grouped_spell = &mut grouped_inset.abilities[0];
        grouped_spell.targets.clear();
        grouped_spell.costs = None;
        grouped_spell.target_groups = vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
            TargetCount::Range { minimum: 1, maximum: 2 })];
        grouped_spell.instructions = vec![Operation::ModifyTargets {
            targets: vec![0, 1], up_to: Some(2), condition: None,
            modifier: crate::game::layers::Modifier {
                power: 2, toughness: 2, keywords: vec![], remove_keywords: vec![],
                protection: vec![], granted_abilities: vec![],
            },
        }];
        assert!(grouped.paid_prepared_inset().is_some());
        let mut optional = grouped.clone();
        optional.secondary_face.as_mut().unwrap().abilities[0].target_groups[0].count = TargetCount::UpTo(2);
        assert!(optional.paid_prepared_inset().is_none());

        let grouped_catalog = Arc::new(fixture_catalog_v6(vec![grouped]).unwrap());
        let mut grouped_game = Game::from_checked_fixture(Arc::clone(&grouped_catalog), Fixture {
            game_id: "paid-prepared-group".into(), seed: 1, first_player: alice,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: alice, controller: alice, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }],
        }).unwrap();
        let carrier = grouped_game.trusted_state().battlefield().next().unwrap().reference();
        grouped_game.state.commit_prepared(&grouped_catalog, carrier).unwrap();
        grouped_game.state.add_mana(alice, [0, 0, 0, 0, 0, 1]).unwrap();
        let cast = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        let mut selected = command(&grouped_game, alice, &cast).unwrap();
        let before = grouped_game.snapshot();
        assert!(grouped_game.submit(&selected).is_err());
        assert_eq!(serde_json::to_value(before).unwrap(), serde_json::to_value(grouped_game.snapshot()).unwrap());
        selected.selection.choices = vec![ChoiceInput { slot: "target_group_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Object { object: carrier } }] }];
        grouped_game.submit(&selected).unwrap();
        let mut replay = Game::restore(Arc::clone(&grouped_catalog), grouped_game.snapshot()).unwrap();
        for actor in [alice, bob] {
            let pass = command(&replay, actor, &|action| *action == Action::Pass).unwrap();
            replay.submit(&pass).unwrap();
        }
        assert!(!replay.trusted_state().object(carrier).unwrap().is_prepared());
        let facts = crate::game::layers::current_characteristics(replay.trusted_state(), &grouped_catalog, carrier)
            .unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));

    }

    #[test]
    fn assemble_verified_pack_json_round_trips_v6_with_source_slots_and_token() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let token_id = "token:00000000-0000-0000-0000-000000000001:spell:0:0";
        let card = test_instant_card(card_id, "Test Token Maker", ability_id, token_id);
        let token = TokenDefinition {
            id: token_id.to_owned(),
            parent_card: card_id.to_owned(),
            parent_ability: ability_id.to_owned(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Soldier".to_owned(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["Soldier".to_owned()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let source_slots = test_source_slot_receipt(&card);
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");

        let (bytes, receipt) = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![card],
            vec![token],
            Vec::new(),
            Some(source_slots),
        )
        .expect("pack assembly should succeed");

        assert_eq!(receipt.schema_version, PACK_SCHEMA_VERSION);
        assert_eq!(receipt.profile, CapabilityProfile::CommanderReview);
        assert_eq!(receipt.cards, 1);
        assert_eq!(receipt.token_definitions, 1);
        assert_eq!(receipt.decks, 0);
        assert_eq!(receipt.fingerprint.len(), 64);

        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
            .expect("reloading emitted pack should succeed");
        assert_eq!(catalog.fingerprint(), receipt.fingerprint);
        assert!(catalog.card(card_id).is_some());
        assert!(catalog.token(token_id).is_some());
    }

    #[test]
    fn assemble_verified_pack_json_rejects_decks_on_non_review_profile() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let card = test_instant_card(
            card_id,
            "Test Instant",
            ability_id,
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderDuel,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");
        let deck = DeckDefinition {
            name: "Duel Deck".to_owned(),
            commander: card_id.to_owned(),
            main: Vec::new(),
        };

        let error = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderDuel,
            provenance,
            vec![card],
            Vec::new(),
            vec![deck],
            None,
        )
        .expect_err("decks must be rejected on non-review profile");
        assert!(error.to_string().contains("commander_review"));
    }

    #[test]
    fn assemble_verified_pack_json_rejects_unsorted_or_empty_cards() {
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");
        let empty_err = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance.clone(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("empty cards must be rejected");
        assert!(empty_err.to_string().contains("no card definitions"));

        let first = test_instant_card(
            "00000000-0000-0000-0000-000000000002",
            "Second",
            "00000000-0000-0000-0000-000000000002:spell:0",
            "token:00000000-0000-0000-0000-000000000002:spell:0:0",
        );
        let second = test_instant_card(
            "00000000-0000-0000-0000-000000000001",
            "First",
            "00000000-0000-0000-0000-000000000001:spell:0",
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let unsorted_err = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![first, second],
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("unsorted cards must be rejected");
        assert!(unsorted_err.to_string().contains("sorted by id"));
    }

    #[test]
    fn assemble_verified_pack_json_rejects_missing_source_slots_for_v4_plus() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let card = test_instant_card(
            card_id,
            "Test Instant",
            ability_id,
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");

        let error = assemble_verified_pack_json(
            4,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![card],
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("v4+ packs must require source_slots");
        assert!(error.to_string().contains("Source-slot receipt is required"));
    }

    fn test_emblem_definition(id: &str) -> EmblemDefinition {
        EmblemDefinition {
            id: id.to_owned(),
            parent_card: "00000000-0000-0000-0000-000000000001".to_owned(),
            parent_ability: "00000000-0000-0000-0000-000000000001:loyalty:0".to_owned(),
            instruction_path: None,
            definition_sha256: "0".repeat(64),
            name: "Test Emblem".to_owned(),
            ability_ids: vec![format!("{id}:static:0")],
            static_only: true,
            abilities: Vec::new(),
        }
    }

    #[test]
    fn validate_emblems_enforces_v6_uniqueness_and_entry_validity() {
        assert!(validate_emblems(&[], 3).is_ok());

        let first = test_emblem_definition("emblem:test:0");
        let second = test_emblem_definition("emblem:test:1");
        assert!(validate_emblems(&[first.clone(), second], EMBLEM_DEFINITION_SCHEMA_VERSION).is_ok());

        let version_err =
            validate_emblems(&[first.clone()], EMBLEM_DEFINITION_SCHEMA_VERSION - 1)
                .expect_err("emblems must require schema-v6");
        assert!(version_err.to_string().contains("schema-v6"));

        let dup_err = validate_emblems(
            &[first.clone(), first.clone()],
            EMBLEM_DEFINITION_SCHEMA_VERSION,
        )
        .expect_err("duplicate emblem IDs must be rejected");
        assert!(dup_err.to_string().contains("Duplicate emblem definition"));

        let mut invalid = first;
        invalid.ability_ids.clear();
        assert!(validate_emblems(&[invalid], EMBLEM_DEFINITION_SCHEMA_VERSION).is_err());
    }
}
