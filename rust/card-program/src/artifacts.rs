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
pub mod effect_operands;
pub mod emblem;
pub mod entry;
pub mod instruction;
pub mod token_die;
pub mod instruction_path;
pub mod land_type_override;
mod legacy;
pub mod library;
pub mod mana_combination;
pub mod mana_rider;
pub mod object_predicate;
pub mod private_selection;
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
pub mod target_plan;
pub use target_plan::{
    optional_destroy_player_mill_body, optional_destroy_player_mill_groups,
    optional_exile_power_life_body, optional_exile_power_life_groups,
};
pub mod token;
pub mod trigger;
pub mod turn_step_skip_rule;
pub mod untap_rule;
pub(crate) mod validation;

use np_game_types::error::{Error, ErrorCode};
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
pub use np_game_types::identity::{AbilityId, CardId};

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

pub use np_game_types::card::{CardLayout, CardType, ManaColor, ManaCost};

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

impl CardDefinition {
    /// All authored programs, for registration or a previously sealed stack ID.
    /// Never use this iterator to offer an action on a live object.
    pub fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition> {
        self.abilities.iter().chain(self.secondary_face.iter().flat_map(|face| face.abilities.iter()))
    }






    /// The named face of a real transforming pair, distinct from its catalog title.
    pub fn transform_face_programs(
        &self,
        face: np_game_types::object::FaceState,
    ) -> Option<(&str, &[AbilityDefinition])> {
        use np_game_types::object::FaceState;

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

    pub fn room_door_cost(&self, door: np_game_types::object::RoomDoor) -> Option<ManaCost> {
        self.printed_room_faces()?;
        match door {
            np_game_types::object::RoomDoor::Left => self.mana_cost,
            np_game_types::object::RoomDoor::Right => self.secondary_face.as_ref()?.mana_cost,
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
    pub fn prepared_inset(&self) -> Option<&CardFaceDefinition> {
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
    pub fn prepared_next_cast_pair(&self) -> Option<(&AbilityDefinition, &AbilityDefinition)> {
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
    pub fn paid_prepared_inset(&self) -> Option<&CardFaceDefinition> {
        let face = self.prepared_inset()?;
        let spell = &face.abilities[0];
        let ordinary_targets = spell.target_groups.is_empty() || (spell.targets.is_empty()
            && matches!(spell.target_groups.as_slice(), [group] if {
                use self::action_targets::{TargetCount, TargetGroup, TargetGroupId};
                let creature = TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield],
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
    ) -> impl Iterator<Item = &crate::permission_spec::static_permissions::StaticActionPermission>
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
    ) -> impl Iterator<Item = &crate::permission_spec::cast_permissions::StaticCastRuleSpec> {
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
    pub fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

impl fmt::Display for ArtifactError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(out)
    }
}

impl std::error::Error for ArtifactError {}

impl From<ArtifactError> for Error {
    fn from(error: ArtifactError) -> Self {
        Self::new(ErrorCode::InvalidArtifact, error.to_string())
    }
}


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

#[derive(Clone, Debug)]
pub struct ProgramRegistry {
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
    tracks_permanent_activations: bool,
    tracks_expend: bool,
    tracks_player_speed: bool,
    form_sources: std::collections::BTreeSet<String>,
}

pub(crate) type Catalog = ProgramRegistry;

mod inspection;
pub use inspection::{InspectionCatalog, VerifiedPack};

pub mod reanimation_departure;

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

    pub fn normalized_effect(
        &self,
        ability: &str,
        path: &InstructionPath,
    ) -> Option<&effect_operands::CanonicalEffect> {
        self.effect_index.get(ability)?.get(&None)?.get(path)
    }

    pub fn normalized_effect_in_mode(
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

    pub fn reanimation_companion(&self, card: &str, id: &str) -> Option<&AbilityDefinition> {
        let (index, ability) = self.reanimation_companions.get(id)?;
        (self.cards[*index].id == card).then_some(ability)
    }

    pub fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>> {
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
    pub fn token_at_instruction_root(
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

    pub fn tracks_permanent_activations(&self) -> bool { self.tracks_permanent_activations }
    pub fn tracks_expend(&self) -> bool { self.tracks_expend }
    pub fn tracks_player_speed(&self) -> bool { self.tracks_player_speed }

    pub fn tracks_upkeep_boundaries(&self) -> bool {
        self.tracks_upkeep_boundaries
    }

    pub fn has_form_sources(&self) -> bool {
        !self.form_sources.is_empty()
    }

    /// Negative prefilter only. Activation, controller, current face and
    /// recipient matching are still evaluated on the live battlefield.
    pub fn may_supply_global_form(&self, definition: &str) -> bool {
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
mod fixture_definitions {
    include!(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/support/definitions.rs"));
}
#[cfg(test)]
pub(crate) use fixture_definitions::{fixture_ability, fixture_card_provenance, fixture_forest, test_instant_card};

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
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    legacy_inspection_registry(cards, token_definitions)
}

fn legacy_inspection_registry(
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
                crate::event_spec::Timing::Expend { .. })))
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
                crate::event_spec::Timing::PermanentAbilityActivated { .. })))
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
