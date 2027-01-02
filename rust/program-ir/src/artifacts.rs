//! Immutable, source-pinned card program IR types and pure helpers.

pub use np_program_combat::damage_rules;
pub use np_program_combat::prevention_scope;
pub use np_program_combat::protection;
pub use np_program_combat::target_prohibition;
pub use np_program_costs::activation;
pub use np_program_costs::activation_requirements;
pub use np_program_costs::cost;
pub use np_program_costs::mana_combination;
pub use np_program_costs::mana_rider;
pub use np_program_costs::selected_cost;
pub use np_program_costs::static_payment;
pub use np_program_events::trigger;
pub use np_program_events::turn_step_skip_rule;
pub use np_program_events::untap_rule;
pub use np_program_permissions::cast_permissions;
pub use np_program_queries::damage_filter;
pub use np_program_queries::land_type_override;
pub use np_program_queries::land_types;
pub use np_program_queries::object_predicate;
pub use np_program_queries::quantity;
pub use np_program_queries::unique;
pub use np_program_targets::action_targets;
pub use np_program_targets::allocated_damage;
pub use np_program_targets::attachment;
pub use np_program_targets::private_selection;
pub use np_program_targets::validation::invalid_artifact;

pub mod cast_watch;
pub mod continuous;
pub mod deck_construction;
pub mod emblem;
pub mod entry;
pub mod instruction;
pub mod instruction_path;
pub mod library;
pub mod program;
pub mod recipient;
pub mod token;
pub mod token_die;
pub mod token_modes;

use np_game_types::error::{Error, ErrorCode};
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};
use std::fmt;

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
    ConnivePlayerRef, CounterKind, CreatureTypeAmount, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, DestroyAllFollowup, EventObjectRef, ExchangePermanentRef,
    ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
    ManaRetention, MultiTargetCounterAmount, NextSpellCostAmount, NextSpellCostDuration,
    NextSpellCostGrant, Operation, ReanimateDelayedDeparture, ReanimateDeparture,
    ReanimateEndStep, ReanimateFollowup, ReanimateHasteDuration, ReanimateReturnController,
    ReanimateSubtypeBonusTokens, ReanimateTransformOverride, RecipientRef,
    RemoveFromCombatSubject, SourceCostCharacteristic, SupportSourceContext,
    UntapLandsControllerScope,
};
pub use instruction_path::InstructionPath;
pub use library::{
    BasicLandDestination, ClashReward, CombatImpulse, ImpulseDuration, LibraryInstruction,
    LibrarySelectionMax, MillFollowup, MillPlayer, ParleyReward, RemainderOrder,
    RevealUntilSelectedDestination, RevealUntilSelection, RevealedSearchPartition,
    RevealedTopLife, VariableSelectedDestination, VariableSelectionPolicy,
};
pub use mana_rider::ImmediateManaRider;
pub use np_game_types::card::{CardLayout, CardType, ManaColor, ManaCost};
pub use np_game_types::identity::{AbilityId, CardId};
pub use np_program_queries::Keyword;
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
    LibrarySearchRule, LibrarySelection, SacrificeDomain, SacrificeFollowup,
};
pub use program::{
    AbilityDefinition, AbilityKind, AttachedActivationScope, AttachedGoadSubtype,
    BattlefieldActivationBanScope, CharacteristicDefinition, CounterProhibitionRelation,
    CounterProhibitionRule, CounterProhibitionTargetKind, ExertAsAttacksSpec, HandSizeScope,
    LegendRuleExemption, ModeDefinition, PlayerActivationBanScope, PlayerTargetProtection,
    TokenCreationReplacementRule, TokenReplacementController, TokenReplacementEffect,
    TokenReplacementFilter, TokenReplacementQuantity, TokenReplacementSpec,
    ToughnessAssignmentRule, ToughnessAssignmentScope, TriggerMultiplierFaction,
    TriggerMultiplierPredicate, TriggerMultiplierPredicateV2, TriggerMultiplierRuleV2,
    TriggerProhibitionKind, TriggerProhibitionRule,
};
pub use quantity::{
    AmountArithmetic, ColorSet, DefinedStat, EffectiveStat, MAX_AMOUNT_EXPR_DEPTH,
    NumericComparison, PowerAggregateReduction, QueryQuantity, RoundingMode, TurnMetric, ZoneScope,
};
pub use target_prohibition::{
    TargetProhibitionAffected, TargetProhibitionControllerRelation, TargetProhibitionRestriction,
    TargetProhibitionRule, TargetProhibitionSourceKind,
};
pub use token::TokenDefinition;
pub use token_modes::{TokenCopyMode, TokenNameMode, TokenRuleModes};
pub use trigger::TriggerEvent;
pub use turn_step_skip_rule::{
    TURN_STEP_SKIP_RULE_SCHEMA_VERSION, TurnStepSkipRule, TurnStepSkipScope, TurnStepSkipTarget,
};
pub use untap_rule::{
    UNTAP_STEP_RULE_SCHEMA_VERSION, UntapPublicCondition, UntapStepEffect, UntapStepRule,
    UntapStepRuleKind, UntapSubject, UntapTurnRelation,
};

pub const PACK_SCHEMA_VERSION: u16 = 6;

/// Returns true if all keywords in the slice are distinct.
pub fn keywords_unique(keywords: &[Keyword]) -> bool {
    keywords
        .iter()
        .enumerate()
        .all(|(index, keyword)| !keywords[..index].contains(keyword))
}

/// True when `card` is a basic land (basic supertype and sole card type Land).
pub fn is_basic_land(card: &CardDefinition) -> bool {
    card.basic && card.has_type(CardType::Land) && card.card_types.len() == 1
}

/// Parse a flat derivative token id (`token:<ability>:<index>`).
pub fn parse_flat_derivative_index(id: &str, ability: &str) -> Option<usize> {
    let prefix = format!("token:{ability}:");
    let raw = id.strip_prefix(&prefix)?;
    let value: usize = raw.parse().ok()?;
    (value.to_string() == raw).then_some(value)
}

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

/// A printed combat keyword can remain on a permanent while it is
/// not a creature. Combat still checks type and attack eligibility.
pub fn allows_dormant_combat(keyword: Keyword, types: &[CardType], abilities: &[AbilityDefinition]) -> bool {
    match keyword {
        Keyword::Vigilance => types == [CardType::Land],
        Keyword::Flying if types == [CardType::Artifact] => abilities.iter().any(|ability| {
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
        use instruction::{DelayedScheduleTiming, NextCastSpellScope, StackCopySource, StackCopyTargetMode};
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
                use action_targets::{TargetCount, TargetGroup, TargetGroupId};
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
                        use cost::SpecialManaSymbol;
                        mana.x_count == 0 && matches!(mana.symbols.as_slice(), [SpecialManaSymbol::Hybrid { .. }])
                    })
            }))
            .then_some(face)
    }

    pub fn reconfigure_attach_ability(&self) -> Option<&AbilityDefinition> {
        reconfigure_pair(self).map(|[attach, _]| attach)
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
            None if is_basic_land(self) => usize::MAX,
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
    ) -> impl Iterator<Item = &np_program_permissions::permission_spec::static_permissions::StaticActionPermission>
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
    ) -> impl Iterator<Item = &np_program_permissions::permission_spec::cast_permissions::StaticCastRuleSpec> {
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CommanderPairingKind {
    Partner,
    #[serde(rename = "partner with")]
    PartnerWith,
    #[serde(rename = "choose a background")]
    ChooseABackground,
    #[serde(rename = "doctor's companion")]
    DoctorsCompanion,
    #[serde(rename = "partner—character select")]
    CharacterSelect,
    #[serde(rename = "partner—father & son")]
    FatherAndSon,
    #[serde(rename = "partner—friends forever")]
    FriendsForever,
    #[serde(rename = "partner—survivors")]
    Survivors,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CommanderPermission {
    MayBeCommander,
    Pairing {
        pairing: CommanderPairingKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        partner_name: Option<String>,
    },
}

/// Discard one card for two draws, with a separate optional Wicked Role host.
pub fn optional_wicked_role_leading_effect(groups: &[TargetGroup]) -> Option<Operation> {
    use action_targets::{TargetCount, TargetGroupId};
    use instruction::OptionalPaymentCost;
    use object_predicate::SeatRelation;

    let [host] = groups else { return None };
    let count = host.count;
    if (count != TargetCount::UpTo(1) && count != TargetCount::up_to(1))
        || *host
            != TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature],
                        ..Default::default()
                    },
                },
                count,
            )
    {
        return None;
    }
    Some(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::Discard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                owner: Some(SeatRelation::ContextController),
                known_to_actor: Some(true),
                ..Default::default()
            },
            amount: 1,
        },
        mandatory: false,
        then_body: vec![Operation::Draw { amount: 2 }],
        else_body: vec![],
    })
}

fn is_ordinary_equip_target_for_version(targets: &[TargetRequirement], version: u16) -> bool {
    let [TargetRequirement::Object { predicate }] = targets else {
        return false;
    };
    let ordinary = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    if *predicate == ordinary {
        return true;
    }
    version >= 6
        && *predicate
            == ObjectPredicate {
                legendary: Some(true),
                ..ordinary
            }
}


pub fn reconfigure_pair(card: &CardDefinition) -> Option<[&AbilityDefinition; 2]> {
    use activation_requirements::AttachmentActivation;

    if !card.has_type(CardType::Artifact)
        || !card.has_type(CardType::Creature)
        || !card.subtypes.iter().any(|name| name == "equipment")
    {
        return None;
    }
    let mut pair = [None, None];
    for ability in &card.abilities {
        let AbilityKind::Activated { activation } = &ability.kind else {
            continue;
        };
        let slot = match activation.requirements.attachment {
            Some(AttachmentActivation::ReconfigureAttach) => 0,
            Some(AttachmentActivation::ReconfigureUnattach) => 1,
            _ => continue,
        };
        if activation.timing != ActivationTiming::Sorcery
            || activation.access != ActivationAccess::BattlefieldController
            || activation.result != ActivationResult::Stack
            || activation.cost.tap_source
            || activation.cost.sacrifice_source
            || ability.costs.is_some()
            || !ability.modes.is_empty()
            || !ability.target_groups.is_empty()
            || ability.instructions.len() != 1
            || pair[slot].replace(ability).is_some()
        {
            return None;
        }
    }
    let [attach, unattach] = pair;
    Some([attach?, unattach?])
}


/// CR 701.3. An instruction targeting an opponent's creature is not the Equip keyword.
pub fn opponent_attachment_target(target: &TargetRequirement) -> bool {
    matches!(target, TargetRequirement::Object { predicate } if *predicate == ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_any: vec![CardType::Creature],
        ..ObjectPredicate::default()
    })
}

pub fn opponent_attachment_activation(ability: &AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == ActivationAccess::BattlefieldController
            && activation.timing == ActivationTiming::Sorcery
            && activation.result == ActivationResult::Stack
            && !activation.cost.reserves_source()
            && !activation.cost.has_non_mana_payment()
            && activation.cost.costs_mana()
            && activation.requirements.is_empty()
            && activation.spend_restriction.is_none())
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.target_groups.is_empty()
        && matches!(ability.targets.as_slice(), [target] if opponent_attachment_target(target))
        && matches!(ability.instructions.as_slice(), [Operation::AttachSource { target: 0 }])
}

pub fn ordinary_equip_for_version(ability: &AbilityDefinition, version: u16) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.timing == ActivationTiming::Sorcery
            && activation.access == ActivationAccess::BattlefieldController
            && activation.result == ActivationResult::Stack
            && !activation.cost.tap_source
            && !activation.cost.sacrifice_source
            && activation.requirements.is_empty()
            && activation.spend_restriction.is_none())
        && is_ordinary_equip_target_for_version(&ability.targets, version)
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
}

pub fn ordinary_equip(ability: &AbilityDefinition) -> bool {
    ordinary_equip_for_version(ability, 0)
}

