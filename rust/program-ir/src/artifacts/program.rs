//! Common ordered ability carrier. Each mechanic module owns its own typed payload.

use super::AbilityId;
use super::CommanderPermission;
use super::action_targets::{ActivationCostModifier, CastCostModifier, TargetGroup, TargetRequirement};
use super::activation::ActivationSpec;
use np_program_permissions::cast_permissions::CastPermission;
use super::continuous::{
    ContinuousModifier, EquipGrant, QualifiedContinuousModifier, RecipientBinding,
};
use super::cost::{CostSpec, ModeId};
use super::damage_rules::DamageRule;
use super::entry::EntryRule;
use super::instruction::Operation;
use super::mana_rider::ImmediateManaRider;
use super::{CardType, Keyword, ManaColor};
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::quantity::DefinedStat;
use super::trigger::TriggerEvent;
use np_program_combat::BandQuality;
use np_program_combat::restrictions::{AttackTaxScope, BlockerRestriction};
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Which activated abilities a battlefield source-type rule prohibits.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BattlefieldActivationBanScope {
    All,
    Nonmana,
    Loyalty,
}

/// Class of actions prohibited independently of the activated source.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerActivationBanScope {
    Cycling,
    DuringOtherPlayersTurn,
}

/// Player scope for a static hand-size adjustment (`rule.cleanup.fixed-hand-size-adjustment.v1`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandSizeScope {
    Controller,
    Opponents,
}

impl HandSizeScope {
    pub const fn matches_seat(self, controller: SeatId, seat: SeatId) -> bool {
        match self {
            Self::Controller => controller.0 == seat.0,
            Self::Opponents => controller.0 != seat.0,
        }
    }
}

/// Predicate describing which triggered abilities a static trigger multiplier
/// (`ability.static.trigger-multiplier.v1`) causes to trigger additional times (CR 603.2d).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerMultiplierPredicate {
    /// *Roaming Throne*: triggered abilities of another creature you control of the chosen type.
    AnotherCreatureOfChosenType,
    /// *Panharmonicon*: triggered abilities of permanents you control caused by an artifact or creature entering.
    ArtifactOrCreatureEnters,
}

impl TriggerMultiplierPredicate {
    /// All static trigger multipliers require artifact schema v6.
    pub const fn requires_v6(self) -> bool {
        true
    }

    /// Canonical snake_case wire name matching serde serialization.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::AnotherCreatureOfChosenType => "another_creature_of_chosen_type",
            Self::ArtifactOrCreatureEnters => "artifact_or_creature_enters",
        }
    }
}

#[allow(dead_code)]
fn invalid_static_rule(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

#[allow(dead_code)]
fn validate_lowercase_token(value: &str, label: &str) -> Result<(), Error> {
    if value.is_empty()
        || value != value.trim()
        || value.chars().any(|ch| ch.is_ascii_uppercase())
    {
        return Err(invalid_static_rule(format!(
            "{label} must be a non-empty trimmed lowercase string, got {value:?}"
        )));
    }
    Ok(())
}

#[allow(dead_code)]
fn is_normalized_counter_name(value: &str) -> bool {
    let normalized = value
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    !normalized.is_empty() && normalized == value
}

/// Optional faction gate on `TriggerMultiplierRuleV2` (*Windcrag Siege*).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub enum TriggerMultiplierFaction {
    #[serde(rename = "Mardu")]
    Mardu,
}

/// All 22 distinct `rule` values emitted for `ability.static.trigger-participation.v2` (CR 603.2d).
///
/// Kept separate from [`TriggerMultiplierPredicate`] so existing exhaustive matches on the v1 enum
/// remain intact.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerMultiplierPredicateV2 {
    AnotherSourceSubtype,
    BorrowedPermanentSource,
    CastOrCopyInstantSorcery,
    ColorlessSpellOrAnotherPermanent,
    ControlledCombatDamagePlayer,
    ControlledCreatureAttacks,
    ControlledEnteringLandOrSubtype,
    ControlledPermanentSource,
    CreatureAttacks,
    CreatureDies,
    EnteringSubtype,
    EquippedCreatureSource,
    EquippedSourceOrAttachedEquipment,
    LandEnters,
    LegendaryCreatureSource,
    LegendaryOrArtifactEntersLeaves,
    NinjaCreatureSource,
    PermanentEnters,
    PlayerDrawsCard,
    PowerAtMostTwoCreatureSource,
    ShamanOrAnotherWizard,
    SourceSubtype,
}

#[allow(dead_code)]
impl TriggerMultiplierPredicateV2 {
    pub const fn requires_v6(self) -> bool {
        true
    }

    pub const fn requires_subtype(self) -> bool {
        matches!(
            self,
            Self::AnotherSourceSubtype
                | Self::ControlledEnteringLandOrSubtype
                | Self::EnteringSubtype
                | Self::SourceSubtype
        )
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::AnotherSourceSubtype => "another_source_subtype",
            Self::BorrowedPermanentSource => "borrowed_permanent_source",
            Self::CastOrCopyInstantSorcery => "cast_or_copy_instant_sorcery",
            Self::ColorlessSpellOrAnotherPermanent => "colorless_spell_or_another_permanent",
            Self::ControlledCombatDamagePlayer => "controlled_combat_damage_player",
            Self::ControlledCreatureAttacks => "controlled_creature_attacks",
            Self::ControlledEnteringLandOrSubtype => "controlled_entering_land_or_subtype",
            Self::ControlledPermanentSource => "controlled_permanent_source",
            Self::CreatureAttacks => "creature_attacks",
            Self::CreatureDies => "creature_dies",
            Self::EnteringSubtype => "entering_subtype",
            Self::EquippedCreatureSource => "equipped_creature_source",
            Self::EquippedSourceOrAttachedEquipment => "equipped_source_or_attached_equipment",
            Self::LandEnters => "land_enters",
            Self::LegendaryCreatureSource => "legendary_creature_source",
            Self::LegendaryOrArtifactEntersLeaves => "legendary_or_artifact_enters_leaves",
            Self::NinjaCreatureSource => "ninja_creature_source",
            Self::PermanentEnters => "permanent_enters",
            Self::PlayerDrawsCard => "player_draws_card",
            Self::PowerAtMostTwoCreatureSource => "power_at_most_two_creature_source",
            Self::ShamanOrAnotherWizard => "shaman_or_another_wizard",
            Self::SourceSubtype => "source_subtype",
        }
    }

    pub fn parse(raw: &str) -> Result<Self, Error> {
        match raw {
            "another_source_subtype" => Ok(Self::AnotherSourceSubtype),
            "borrowed_permanent_source" => Ok(Self::BorrowedPermanentSource),
            "cast_or_copy_instant_sorcery" => Ok(Self::CastOrCopyInstantSorcery),
            "colorless_spell_or_another_permanent" => Ok(Self::ColorlessSpellOrAnotherPermanent),
            "controlled_combat_damage_player" => Ok(Self::ControlledCombatDamagePlayer),
            "controlled_creature_attacks" => Ok(Self::ControlledCreatureAttacks),
            "controlled_entering_land_or_subtype" => Ok(Self::ControlledEnteringLandOrSubtype),
            "controlled_permanent_source" => Ok(Self::ControlledPermanentSource),
            "creature_attacks" => Ok(Self::CreatureAttacks),
            "creature_dies" => Ok(Self::CreatureDies),
            "entering_subtype" => Ok(Self::EnteringSubtype),
            "equipped_creature_source" => Ok(Self::EquippedCreatureSource),
            "equipped_source_or_attached_equipment" => Ok(Self::EquippedSourceOrAttachedEquipment),
            "land_enters" => Ok(Self::LandEnters),
            "legendary_creature_source" => Ok(Self::LegendaryCreatureSource),
            "legendary_or_artifact_enters_leaves" => Ok(Self::LegendaryOrArtifactEntersLeaves),
            "ninja_creature_source" => Ok(Self::NinjaCreatureSource),
            "permanent_enters" => Ok(Self::PermanentEnters),
            "player_draws_card" => Ok(Self::PlayerDrawsCard),
            "power_at_most_two_creature_source" => Ok(Self::PowerAtMostTwoCreatureSource),
            "shaman_or_another_wizard" => Ok(Self::ShamanOrAnotherWizard),
            "source_subtype" => Ok(Self::SourceSubtype),
            other => Err(invalid_static_rule(format!(
                "unsupported trigger-participation.v2 rule {other:?}"
            ))),
        }
    }
}

/// Typed static rule for `ability.static.trigger-participation.v2` (CR 603.2d).
///
/// Mirrors `lowering::w8_static_rules::TriggerParticipationV2Spec` without altering
/// [`TriggerMultiplierPredicate`] or [`AbilityKind`].
#[allow(dead_code)]
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerMultiplierRuleV2 {
    pub rule: TriggerMultiplierPredicateV2,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_faction: Option<TriggerMultiplierFaction>,
}

#[allow(dead_code)]
impl TriggerMultiplierRuleV2 {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub const fn additional_count(&self) -> u32 {
        1
    }

    pub fn validate(&self) -> Result<(), Error> {
        match (self.rule.requires_subtype(), self.subtype.as_deref()) {
            (true, Some(subtype)) => {
                validate_lowercase_token(subtype, "trigger_multiplier_v2.subtype")?
            }
            (true, None) => {
                return Err(invalid_static_rule(format!(
                    "trigger-participation.v2 rule {:?} requires a non-empty subtype",
                    self.rule
                )));
            }
            (false, Some(_)) => {
                return Err(invalid_static_rule(format!(
                    "trigger-participation.v2 rule {:?} forbids a subtype qualifier",
                    self.rule
                )));
            }
            (false, None) => {}
        }
        if self.required_faction.is_some()
            && self.rule != TriggerMultiplierPredicateV2::CreatureAttacks
        {
            return Err(invalid_static_rule(
                "trigger-participation.v2 required_faction is only valid with rule == \"creature_attacks\"",
            ));
        }
        Ok(())
    }
}

/// Relation scope for [`CounterProhibitionRule`] (`ability.static.counter-prohibition.v1`).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterProhibitionRelation {
    Any,
    #[serde(rename = "self")]
    SelfPermanent,
    You,
    Opponent,
    Attached,
    OpponentRemoval,
}

#[allow(dead_code)]
impl CounterProhibitionRelation {
    pub fn parse(raw: &str) -> Result<Self, Error> {
        match raw {
            "any" => Ok(Self::Any),
            "self" => Ok(Self::SelfPermanent),
            "you" => Ok(Self::You),
            "opponent" => Ok(Self::Opponent),
            "attached" => Ok(Self::Attached),
            "opponent_removal" => Ok(Self::OpponentRemoval),
            other => Err(invalid_static_rule(format!(
                "unsupported counter-prohibition relation {other:?}"
            ))),
        }
    }
}

/// Target kind for [`CounterProhibitionRule`] (`ability.static.counter-prohibition.v1`).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterProhibitionTargetKind {
    Player,
    Permanent,
}

#[allow(dead_code)]
impl CounterProhibitionTargetKind {
    pub fn parse(raw: &str) -> Result<Self, Error> {
        match raw {
            "player" => Ok(Self::Player),
            "permanent" => Ok(Self::Permanent),
            other => Err(invalid_static_rule(format!(
                "unsupported counter-prohibition target_kind {other:?}"
            ))),
        }
    }
}

/// Typed static rule for `ability.static.counter-prohibition.v1`
/// (*Solemnity*, *Melira, Sylvok Outcast*, *Blightbeetle*, *Tatterkite*, *Blossombind*,
/// *Fear of Sleep Paralysis*).
#[allow(dead_code)]
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterProhibitionRule {
    pub relation: CounterProhibitionRelation,
    pub target_kind: CounterProhibitionTargetKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_name: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
}

#[allow(dead_code)]
impl CounterProhibitionRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let Some(name) = self.counter_name.as_deref() {
            if !is_normalized_counter_name(name) {
                return Err(invalid_static_rule(format!(
                    "counter-prohibition counter_name must be normalized lowercase, got {name:?}"
                )));
            }
        }
        if self
            .types_any
            .iter()
            .enumerate()
            .any(|(idx, card_type)| self.types_any[..idx].contains(card_type))
        {
            return Err(invalid_static_rule(
                "counter-prohibition types_any must contain unique card types",
            ));
        }
        if self
            .types_any
            .iter()
            .any(|t| matches!(t, CardType::Instant | CardType::Sorcery))
        {
            return Err(invalid_static_rule(
                "counter-prohibition types_any cannot include non-permanent card types",
            ));
        }
        match self.target_kind {
            CounterProhibitionTargetKind::Player => {
                if !self.types_any.is_empty() {
                    return Err(invalid_static_rule(
                        "counter-prohibition targeting players cannot restrict permanent types_any",
                    ));
                }
                if !matches!(
                    self.relation,
                    CounterProhibitionRelation::Any | CounterProhibitionRelation::You
                ) {
                    return Err(invalid_static_rule(format!(
                        "counter-prohibition targeting players forbids relation {:?}",
                        self.relation
                    )));
                }
            }
            CounterProhibitionTargetKind::Permanent => {
                if self.relation == CounterProhibitionRelation::SelfPermanent
                    && !self.types_any.is_empty()
                {
                    return Err(invalid_static_rule(
                        "counter-prohibition with relation == \"self\" forbids types_any",
                    ));
                }
                if self.relation == CounterProhibitionRelation::OpponentRemoval
                    && self.counter_name.is_none()
                {
                    return Err(invalid_static_rule(
                        "counter-prohibition with relation == \"opponent_removal\" requires counter_name",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Rule variants emitted for `ability.static.trigger-prohibition.v2` (CR 603.2).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerProhibitionKind {
    PreventArtifactCreatureEnters,
    PreventCreatureEnters,
    PreventCreatureEntersDies,
    PreventOpponentPermanentEnters,
}

#[allow(dead_code)]
impl TriggerProhibitionKind {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::PreventArtifactCreatureEnters => "prevent_artifact_creature_enters",
            Self::PreventCreatureEnters => "prevent_creature_enters",
            Self::PreventCreatureEntersDies => "prevent_creature_enters_dies",
            Self::PreventOpponentPermanentEnters => "prevent_opponent_permanent_enters",
        }
    }

    pub fn parse(raw: &str) -> Result<Self, Error> {
        match raw {
            "prevent_artifact_creature_enters" => Ok(Self::PreventArtifactCreatureEnters),
            "prevent_creature_enters" => Ok(Self::PreventCreatureEnters),
            "prevent_creature_enters_dies" => Ok(Self::PreventCreatureEntersDies),
            "prevent_opponent_permanent_enters" => Ok(Self::PreventOpponentPermanentEnters),
            other => Err(invalid_static_rule(format!(
                "unsupported trigger-prohibition.v2 rule {other:?}"
            ))),
        }
    }
}

/// Typed static rule for `ability.static.trigger-prohibition.v2`
/// (*Elesh Norn, Mother of Machines*, *Hushbringer*, *Torpor Orb*, *Hushwing Gryff*,
/// *Tocatli Honor Guard*, *Doorkeeper Thrull*, *Karn, Argent Defender*).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerProhibitionRule {
    pub rule: TriggerProhibitionKind,
}

#[allow(dead_code)]
impl TriggerProhibitionRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        Ok(())
    }
}

/// Seat scope for [`LegendRuleExemption`] (`ability.static.legend-rule-exemption.v1`, CR 704.5j).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LegendRuleExemptionScope {
    Controller,
    Global,
}

#[allow(dead_code)]
impl LegendRuleExemptionScope {
    pub fn parse(raw: &str) -> Result<Self, Error> {
        match raw {
            "controller" => Ok(Self::Controller),
            "global" => Ok(Self::Global),
            other => Err(invalid_static_rule(format!(
                "unsupported legend-rule-exemption scope {other:?}"
            ))),
        }
    }
}

/// Controller filter scope for a static token-creation replacement rule (CR 614).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenReplacementController {
    SourceController,
    Any,
}

/// Filter selecting which proposed tokens in a creation event match a replacement rule.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenReplacementFilter {
    pub controller: TokenReplacementController,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub effect_generated: bool,
}

impl TokenReplacementFilter {
    pub fn validate(&self) -> Result<(), Error> {
        for (idx, card_type) in self.types_all.iter().enumerate() {
            if self.types_all[..idx].contains(card_type) {
                return Err(invalid_static_rule(
                    "token replacement filter repeats a card type",
                ));
            }
        }
        for (idx, subtype) in self.subtypes_all.iter().enumerate() {
            validate_lowercase_token(subtype, "token replacement filter subtype")?;
            if self.subtypes_all[..idx].contains(subtype) {
                return Err(invalid_static_rule(
                    "token replacement filter repeats a subtype",
                ));
            }
        }
        Ok(())
    }
}

/// Typed descriptor for tokens introduced or substituted by a token replacement rule.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenReplacementSpec {
    pub name: String,
    pub card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ability_profile: Option<String>,
}

impl TokenReplacementSpec {
    pub fn validate(&self) -> Result<(), Error> {
        if self.name.is_empty() || self.name != self.name.trim() {
            return Err(invalid_static_rule(
                "token replacement name must be non-empty and trimmed",
            ));
        }
        if self.card_types.is_empty() {
            return Err(invalid_static_rule(
                "token replacement spec must declare at least one card type",
            ));
        }
        for (idx, card_type) in self.card_types.iter().enumerate() {
            if self.card_types[..idx].contains(card_type) {
                return Err(invalid_static_rule(
                    "token replacement spec repeats a card type",
                ));
            }
        }
        for (idx, subtype) in self.subtypes.iter().enumerate() {
            validate_lowercase_token(subtype, "token replacement subtype")?;
            if self.subtypes[..idx].contains(subtype) {
                return Err(invalid_static_rule(
                    "token replacement spec repeats a subtype",
                ));
            }
        }
        for (idx, color) in self.colors.iter().enumerate() {
            if *color == ManaColor::Colorless {
                return Err(invalid_static_rule(
                    "token replacement spec cannot include colorless in colors",
                ));
            }
            if self.colors[..idx].contains(color) {
                return Err(invalid_static_rule(
                    "token replacement spec repeats a color",
                ));
            }
        }
        for (idx, keyword) in self.keywords.iter().enumerate() {
            if self.keywords[..idx].contains(keyword) {
                return Err(invalid_static_rule(
                    "token replacement spec repeats a keyword",
                ));
            }
        }
        if let Some(profile) = &self.ability_profile {
            let spec = super::token::predefined_token_by_profile(profile).ok_or_else(|| {
                invalid_static_rule(format!(
                    "token replacement references unknown predefined profile {profile:?}"
                ))
            })?;
            if self.card_types.as_slice() != spec.card_types {
                return Err(invalid_static_rule(
                    "predefined token replacement card types do not match profile",
                ));
            }
            if self.subtypes.as_slice() != [spec.subtype] {
                return Err(invalid_static_rule(
                    "predefined token replacement subtype does not match profile",
                ));
            }
            if !self.colors.is_empty()
                || !self.keywords.is_empty()
                || self.power.is_some()
                || self.toughness.is_some()
            {
                return Err(invalid_static_rule(
                    "predefined ability token replacement cannot specify colors, keywords, or stats",
                ));
            }
        } else if !self.card_types.contains(&CardType::Creature)
            || self.power.is_none()
            || self.toughness.is_none()
        {
            return Err(invalid_static_rule(
                "non-predefined token replacement must be a creature with power and toughness",
            ));
        }
        Ok(())
    }
}

/// Quantity for additional tokens added by a token-creation replacement rule.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case", deny_unknown_fields)]
pub enum TokenReplacementQuantity {
    Fixed(u32),
    MatchPendingCreation,
}

/// Typed effect performed by a static token-creation replacement rule (CR 614).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TokenReplacementEffect {
    MultiplyQuantity {
        multiplier: u32,
    },
    AddTokens {
        quantity: TokenReplacementQuantity,
        token: TokenReplacementSpec,
    },
    ReplaceDefinition {
        definition: TokenReplacementSpec,
    },
    ChooseCreatureDefinition,
    ReplacePredefinedArtifactSet,
}

/// Typed static rule for `token.create` replacement abilities (CR 614).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCreationReplacementRule {
    pub filter: TokenReplacementFilter,
    pub effect: TokenReplacementEffect,
}

impl TokenCreationReplacementRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.filter.validate()?;
        match &self.effect {
            TokenReplacementEffect::MultiplyQuantity { multiplier } => {
                if *multiplier < 2 {
                    return Err(invalid_static_rule(
                        "token replacement multiplier must be at least 2",
                    ));
                }
            }
            TokenReplacementEffect::AddTokens { quantity, token } => {
                if let TokenReplacementQuantity::Fixed(n) = quantity
                    && *n == 0
                {
                    return Err(invalid_static_rule(
                        "additional token replacement quantity must be positive",
                    ));
                }
                token.validate()?;
            }
            TokenReplacementEffect::ReplaceDefinition { definition } => {
                definition.validate()?;
                if !definition.card_types.contains(&CardType::Creature) {
                    return Err(invalid_static_rule(
                        "token definition replacement must specify a creature token",
                    ));
                }
            }
            TokenReplacementEffect::ChooseCreatureDefinition
            | TokenReplacementEffect::ReplacePredefinedArtifactSet => {}
        }
        Ok(())
    }
}

/// Scope of `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ToughnessAssignmentScope {
    Controller,
    Attached,
    All,
    #[serde(rename = "self")]
    SelfPermanent,
}

/// Typed static rule for `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ToughnessAssignmentRule {
    pub scope: ToughnessAssignmentScope,
    pub during_controller_turn: bool,
    pub toughness_greater_than_power: bool,
    pub predicate: ObjectPredicate,
}

impl ToughnessAssignmentRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        if self.predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_static_rule(
                "toughness-assignment predicate must have exact zones == [\"battlefield\"]",
            ));
        }
        if self.predicate.controller != ControllerRelation::Any {
            return Err(invalid_static_rule(
                "toughness-assignment predicate must leave controller unconstrained (scope carries seat relation)",
            ));
        }
        if self.predicate.exclude_source || self.predicate.is_source {
            return Err(invalid_static_rule(
                "toughness-assignment predicate cannot restrict to or exclude source",
            ));
        }
        Ok(())
    }
}

/// Scope of `ability.static.attached-activation-rule.v1` (CR 602.2 / 605).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedActivationScope {
    All,
    Nonmana,
    NonmanaNonloyalty,
    Loyalty,
}

/// Source attachment subtype for `ability.static.attached-goad.v1` (CR 701.38).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedGoadSubtype {
    Aura,
    Equipment,
}

/// CR 701.39: Optional attack-exert cost specification attached to a creature's
/// static ability (`ability.static.exert-as-attacks.v1`).
///
/// `requires_unexerted_this_turn` is `true` for fragment schema version 2
/// (*Combat Celebrant*: "If this creature hasn't been exerted this turn, you
/// may exert it as it attacks.").
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExertAsAttacksSpec {
    pub result_semantic_key: String,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub requires_unexerted_this_turn: bool,
}

impl ExertAsAttacksSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.result_semantic_key.is_empty()
            || self.result_semantic_key != self.result_semantic_key.trim()
        {
            return Err("exert-as-attacks requires a non-empty trimmed result_semantic_key");
        }
        Ok(())
    }
}

/// Static targeting protection granted to a permanent's controller
/// (`ability.static.controller-player-target-protection.v1`, CR 702.11c / 702.18a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerTargetProtection {
    Hexproof,
    HexproofDuringControllerTurn,
    ProtectionFromOpponents,
    Shroud,
}

/// Typed static rule for `ability.static.legend-rule-exemption.v1`
/// (*Mirror Box*, *Sakashima of a Thousand Faces*, *The Master, Multiplied*, *Mirror Gallery*).
#[allow(dead_code)]
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegendRuleExemption {
    pub scope: LegendRuleExemptionScope,
    pub predicate: ObjectPredicate,
}

#[allow(dead_code)]
impl LegendRuleExemption {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        if self.predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_static_rule(
                "legend-rule-exemption predicate must have exact zones == [\"battlefield\"]",
            ));
        }
        if self.predicate.controller != ControllerRelation::Any {
            return Err(invalid_static_rule(
                "legend-rule-exemption predicate must leave controller unconstrained (scope carries seat relation)",
            ));
        }
        if self.predicate.exclude_source || self.predicate.is_source {
            return Err(invalid_static_rule(
                "legend-rule-exemption predicate cannot restrict to or exclude source",
            ));
        }
        Ok(())
    }
}

/// Source-only characteristic definitions evaluated before ordinary layer 4 and 5 changes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CharacteristicDefinition {
    AllColors,
    Colorless,
    AdditionalPartyTypes,
    AllNonbasicLandTypes,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AbilityKind {
    Spell,
    OverloadedSpell {
        mana: super::ManaCost,
    },
    CleavedSpell {
        mana: super::ManaCost,
    },
    AwakenedSpell {
        mana: super::ManaCost,
        normal_ability: AbilityId,
        count: u32,
    },
    CastPermission {
        permission: CastPermission,
    },
    ConditionalTriggerGrant { ability: AbilityId, condition: super::quantity::PublicCondition },
    ControlledEnchantmentAnimation,
    LastLinkedCreature,
    OwnedCreatureFlash,
    CascadeGrant { rule: np_program_permissions::cast_permissions::CascadeGrant },
    /// A spell's own Flash keyword varies with public state in the represented zone.
    ConditionalFlashKeyword { scope: Zone, condition: Box<super::quantity::PublicCondition> },
    LinkedOpponentHandSize { amount: u16 },
    UnlimitedHandSize,
    UnlimitedHandSizeAllPlayers,
    FixedHandSize { maximum: u16 },
    HandSizeAdjustment {
        delta: i64,
        player_scope: HandSizeScope,
    },
    TriggerMultiplier {
        additional_count: u32,
        exclude_self: bool,
        predicate: TriggerMultiplierPredicate,
    },
    TriggerMultiplierV2 {
        rule: TriggerMultiplierRuleV2,
    },
    TriggerProhibition {
        rule: TriggerProhibitionRule,
    },
    Activated {
        activation: ActivationSpec,
    },
    Triggered {
        event: TriggerEvent,
    },
    Continuous {
        modifier: ContinuousModifier,
    },
    CastCost {
        modifier: CastCostModifier,
    },
    UntappedSpellManaFloor { minimum: u16 },
    StaticCastPaymentGrant {
        grant: super::static_payment::StaticCastPaymentGrant,
    },
    ActivationCost {
        modifier: ActivationCostModifier,
    },
    DamageRule {
        rule: DamageRule,
    },
    Entry {
        rule: EntryRule,
    },
    CharacteristicDefinition {
        definition: CharacteristicDefinition,
    },
    StatDefinition {
        definition: DefinedStat,
    },
    QualifiedContinuous {
        modifier: QualifiedContinuousModifier,
    },
    QualifiedContinuousGroup {
        modifiers: Vec<QualifiedContinuousModifier>,
    },
    EquipGrant {
        grant: EquipGrant,
    },
    GrantedEquip {
        activation: ActivationSpec,
    },
    CommanderPermission {
        permission: CommanderPermission,
    },
    BandsWithOther {
        recipients: RecipientBinding,
        quality: BandQuality,
    },
    UmbraArmor,
    /// CR 702.131a: "Ascend" static keyword ability (grants city's blessing at 10+ permanents).
    Ascend,
    /// CR 702.179: "Start your engines!" static keyword ability.
    StartYourEngines,
    /// CR 613.1d: Add the creature type chosen as this permanent entered.
    AddChosenCreatureTypeToSource,
    /// CR 702.145: Daybound static keyword ability on a double-faced card face.
    Daybound,
    /// CR 702.145: Nightbound static keyword ability on a double-faced card face.
    Nightbound,
    ImmediateManaRider {
        rider: ImmediateManaRider,
    },
    BlockerRestriction {
        restriction: BlockerRestriction,
    },
    AttackTax {
        scope: AttackTaxScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        generic_per_attacker: Option<u32>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        enchantment_count: bool,
    },
    UntapStepRule {
        rule: super::UntapStepRule,
    },
    ProhibitOpponentActivationsDuringControllerTurn,
    RetainAllPlayersMana,
    ConvertControllerManaLoss { color: ManaColor },
    RetainControllerMana {
        color: super::ManaColor,
    },
    TurnStepSkipRule {
        rule: super::TurnStepSkipRule,
    },
    /// CR 100.2a / 113.6n / 903.5b / 903.5e: Static deck-construction rule functioning outside the game.
    DeckConstructionRule {
        rule: super::DeckConstructionRule,
    },
    StaticActionPermission {
        permission: np_program_permissions::permission_spec::static_permissions::StaticActionPermission,
    },
    CastStaticRule {
        rule: np_program_permissions::permission_spec::cast_permissions::StaticCastRuleSpec,
    },
    /// CR 704.5j: Static rule exempting matching permanents from the legend rule.
    LegendRuleExemption {
        rule: LegendRuleExemption,
    },
    /// Static rule prohibiting counters from being placed on matching objects or players.
    CounterProhibition {
        rule: CounterProhibitionRule,
    },
    /// CR 510.1a: Static rule causing matching creatures to assign combat damage equal to toughness.
    ToughnessAssignment {
        rule: ToughnessAssignmentRule,
    },
    /// CR 510.1c: Static rule allowing this creature to assign its combat damage
    /// as though it weren't blocked without changing its blocked status.
    AssignCombatDamageAsUnblocked,
    /// CR 602.2 and 605. Artifacts on the battlefield cannot activate abilities.
    ProhibitArtifactActivations,
    /// CR 602.2 and 605. Prohibits activation by matching battlefield sources.
    BattlefieldActivationBan {
        types_any: Vec<CardType>,
        scope: BattlefieldActivationBanScope,
        opponents_only: bool,
    },
    PlayerActivationBan {
        scope: PlayerActivationBanScope,
    },
    AllowControlledCreatureBoastTwice,
    /// CR 104.2 and 104.3. Each restriction also protects the opposite outcome
    /// for opponents. Neither affects concessions or the last survivor.
    ControllerCannotLose,
    ControllerCannotWin,
    /// CR 602.2 / 605: Static rule prohibiting activation of abilities on the attached permanent.
    AttachedActivationRule {
        scope: AttachedActivationScope,
    },
    /// CR 701.38: Static rule continuously goading the creature this Aura/Equipment is attached to.
    AttachedGoad {
        source_subtype: AttachedGoadSubtype,
    },
    /// CR 701.39: Optional cost allowing this creature to be exerted as it attacks,
    /// linked to its companion `Timing::SelfExerted` triggered ability.
    ExertAsAttacks {
        spec: ExertAsAttacksSpec,
    },
    /// Optional attack cost paired with a reflexive trigger on the same face.
    EnlistAsAttacks { linked_program: AbilityId },
    /// CR 601.2c / 702.11 / 702.18: Static rule prohibiting targeting matching objects.
    TargetProhibition {
        rule: super::TargetProhibitionRule,
    },
    /// Each opponent may venture into the dungeon at most once per turn.
    OpponentVentureLimit,
    /// CR 702.11c / 702.18a: Static rule granting hexproof or shroud to this permanent's controller.
    ControllerPlayerTargetProtection {
        protection: PlayerTargetProtection,
    },
    /// CR 702.47: Static splice cost ability functioning from its owner's hand.
    Splice {
        spec: super::cost::SpliceCostSpec,
    },
    /// CR 614: Static replacement rule modifying token creation events.
    TokenCreationReplacement {
        rule: TokenCreationReplacementRule,
    },
    /// CR 614: Static replacement rule modifying life-gain or life-loss events.
    LifeReplacement {
        rule: np_program_events::event_spec::LifeReplacementRule,
    },
    /// Static Wave 6C `action.permission` rule (graveyard Forest play, haste activation, loyalty cap/timing, conditional library-top land play).
    ActionPermissionRule {
        rule: np_program_permissions::permission_spec::action_permission_rules::ActionPermissionRule,
    },
    /// CR 103.6b: Static opening-hand reveal permission (`permission.action.opening-hand-reveal.v1`).
    OpeningHandReveal {
        timing: np_program_permissions::permission_spec::opening_hand_reveal::OpeningRevealTiming,
    },
    /// CR 113.6b / CR 109.5: Continuous modifier active only while its source card is in a graveyard.
    GraveyardContinuous {
        modifier: QualifiedContinuousModifier,
    },
    /// CR 716.2: Static scope gating child abilities of a Class enchantment to
    /// when this permanent's class level is at least `minimum_level` (2 or 3).
    ClassLevelScope {
        minimum_level: u8,
        child_ability_ids: Vec<AbilityId>,
    },
    /// CR 702.178 and 702.179e: a child is available only at exactly speed four.
    MaxSpeedScope {
        child_ability_id: AbilityId,
    },
}

impl AbilityKind {
    /// Canonical snake_case wire tag matching `#[serde(rename_all = "snake_case")]`.
    pub const fn kind_name(&self) -> &'static str {
        match self {
            Self::Spell => "spell",
            Self::OverloadedSpell { .. } => "overloaded_spell",
            Self::CleavedSpell { .. } => "cleaved_spell",
            Self::AwakenedSpell { .. } => "awakened_spell",
            Self::CastPermission { .. } => "cast_permission",
            Self::ConditionalTriggerGrant { .. } => "conditional_trigger_grant",
            Self::ControlledEnchantmentAnimation => "controlled_enchantment_animation",
            Self::LastLinkedCreature => "last_linked_creature",
            Self::OwnedCreatureFlash => "owned_creature_flash",
            Self::CascadeGrant { .. } => "cascade_grant",
            Self::ConditionalFlashKeyword { .. } => "conditional_flash_keyword",
            Self::LinkedOpponentHandSize { .. } => "linked_opponent_hand_size",
            Self::UnlimitedHandSize => "unlimited_hand_size",
            Self::UnlimitedHandSizeAllPlayers => "unlimited_hand_size_all_players",
            Self::FixedHandSize { .. } => "fixed_hand_size",
            Self::HandSizeAdjustment { .. } => "hand_size_adjustment",
            Self::TriggerMultiplier { .. } => "trigger_multiplier",
            Self::TriggerMultiplierV2 { .. } => "trigger_multiplier_v2",
            Self::TriggerProhibition { .. } => "trigger_prohibition",
            Self::Activated { .. } => "activated",
            Self::Triggered { .. } => "triggered",
            Self::Continuous { .. } => "continuous",
            Self::CastCost { .. } => "cast_cost",
            Self::UntappedSpellManaFloor { .. } => "untapped_spell_mana_floor",
            Self::StaticCastPaymentGrant { .. } => "static_cast_payment_grant",
            Self::ActivationCost { .. } => "activation_cost",
            Self::DamageRule { .. } => "damage_rule",
            Self::Entry { .. } => "entry",
            Self::CharacteristicDefinition { .. } => "characteristic_definition",
            Self::StatDefinition { .. } => "stat_definition",
            Self::QualifiedContinuous { .. } => "qualified_continuous",
            Self::QualifiedContinuousGroup { .. } => "qualified_continuous_group",
            Self::EquipGrant { .. } => "equip_grant",
            Self::GrantedEquip { .. } => "granted_equip",
            Self::CommanderPermission { .. } => "commander_permission",
            Self::BandsWithOther { .. } => "bands_with_other",
            Self::UmbraArmor => "umbra_armor",
            Self::Ascend => "ascend",
            Self::StartYourEngines => "start_your_engines",
            Self::AddChosenCreatureTypeToSource => "add_chosen_creature_type_to_source",
            Self::Daybound => "daybound",
            Self::Nightbound => "nightbound",
            Self::ImmediateManaRider { .. } => "immediate_mana_rider",
            Self::BlockerRestriction { .. } => "blocker_restriction",
            Self::AttackTax { .. } => "attack_tax",
            Self::UntapStepRule { .. } => "untap_step_rule",
            Self::ProhibitOpponentActivationsDuringControllerTurn => "prohibit_opponent_activations_during_controller_turn",
            Self::ConvertControllerManaLoss { .. } => "convert_controller_mana_loss",
            Self::RetainAllPlayersMana => "retain_all_players_mana",
            Self::RetainControllerMana { .. } => "retain_controller_mana",
            Self::TurnStepSkipRule { .. } => "turn_step_skip_rule",
            Self::DeckConstructionRule { .. } => "deck_construction_rule",
            Self::StaticActionPermission { .. } => "static_action_permission",
            Self::CastStaticRule { .. } => "cast_static_rule",
            Self::LegendRuleExemption { .. } => "legend_rule_exemption",
            Self::CounterProhibition { .. } => "counter_prohibition",
            Self::ToughnessAssignment { .. } => "toughness_assignment",
            Self::AssignCombatDamageAsUnblocked => "assign_combat_damage_as_unblocked",
            Self::ProhibitArtifactActivations => "prohibit_artifact_activations",
            Self::BattlefieldActivationBan { .. } => "battlefield_activation_ban",
            Self::PlayerActivationBan { .. } => "player_activation_ban",
            Self::AllowControlledCreatureBoastTwice => "allow_controlled_creature_boast_twice",
            Self::ControllerCannotLose => "controller_cannot_lose",
            Self::ControllerCannotWin => "controller_cannot_win",
            Self::AttachedActivationRule { .. } => "attached_activation_rule",
            Self::AttachedGoad { .. } => "attached_goad",
            Self::ExertAsAttacks { .. } => "exert_as_attacks",
            Self::EnlistAsAttacks { .. } => "enlist_as_attacks",
            Self::TargetProhibition { .. } => "target_prohibition",
            Self::OpponentVentureLimit => "opponent_venture_limit",
            Self::ControllerPlayerTargetProtection { .. } => "controller_player_target_protection",
            Self::Splice { .. } => "splice",
            Self::TokenCreationReplacement { .. } => "token_creation_replacement",
            Self::LifeReplacement { .. } => "life_replacement",
            Self::ActionPermissionRule { .. } => "action_permission_rule",
            Self::OpeningHandReveal { .. } => "opening_hand_reveal",
            Self::GraveyardContinuous { .. } => "graveyard_continuous",
            Self::ClassLevelScope { .. } => "class_level_scope",
            Self::MaxSpeedScope { .. } => "max_speed_scope",
        }
    }

    pub const fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::QualifiedContinuousGroup { .. }
                | Self::EquipGrant { .. }
                | Self::GrantedEquip { .. }
                | Self::CommanderPermission { .. }
                | Self::BandsWithOther { .. }
                | Self::UmbraArmor
                | Self::Ascend
                | Self::StartYourEngines
                | Self::AddChosenCreatureTypeToSource
                | Self::Daybound
                | Self::Nightbound
                | Self::AttackTax { .. }
                | Self::UntapStepRule { .. }
                | Self::ProhibitOpponentActivationsDuringControllerTurn
                | Self::ConvertControllerManaLoss { .. }
                | Self::RetainAllPlayersMana
                | Self::RetainControllerMana { .. }
                | Self::CharacteristicDefinition { .. }
                | Self::TurnStepSkipRule { .. }
                | Self::DeckConstructionRule { .. }
                | Self::StaticActionPermission { .. }
                | Self::CastStaticRule { .. }
                | Self::UnlimitedHandSizeAllPlayers
                | Self::FixedHandSize { .. }
                | Self::ConditionalTriggerGrant { .. }
                | Self::ControlledEnchantmentAnimation
                | Self::LastLinkedCreature
                | Self::OwnedCreatureFlash
                | Self::CascadeGrant { .. }
                | Self::ConditionalFlashKeyword { .. }
                | Self::LinkedOpponentHandSize { .. }
                | Self::HandSizeAdjustment { .. }
                | Self::TriggerMultiplier { .. }
                | Self::TriggerMultiplierV2 { .. }
                | Self::TriggerProhibition { .. }
                | Self::LegendRuleExemption { .. }
                | Self::CounterProhibition { .. }
                | Self::ToughnessAssignment { .. }
                | Self::AssignCombatDamageAsUnblocked
                | Self::ProhibitArtifactActivations
                | Self::BattlefieldActivationBan { .. }
                | Self::PlayerActivationBan { .. }
                | Self::AllowControlledCreatureBoastTwice
                | Self::ControllerCannotLose
                | Self::ControllerCannotWin
                | Self::AttachedActivationRule { .. }
                | Self::AttachedGoad { .. }
                | Self::ExertAsAttacks { .. }
                | Self::EnlistAsAttacks { .. }
                | Self::TargetProhibition { .. }
                | Self::OpponentVentureLimit
                | Self::ControllerPlayerTargetProtection { .. }
                | Self::Splice { .. }
                | Self::TokenCreationReplacement { .. }
                | Self::LifeReplacement { .. }
                | Self::ActionPermissionRule { .. }
                | Self::OpeningHandReveal { .. }
                | Self::ActivationCost { .. }
                | Self::GraveyardContinuous { .. }
                | Self::ClassLevelScope { .. }
                | Self::MaxSpeedScope { .. }
        )
    }

    pub const fn is_spell(&self) -> bool {
        matches!(
            self,
            Self::Spell | Self::OverloadedSpell { .. } | Self::CleavedSpell { .. } | Self::AwakenedSpell { .. }
        )
    }

    pub const fn is_continuous(&self) -> bool {
        matches!(
            self,
            Self::Continuous { .. }
                | Self::QualifiedContinuous { .. }
                | Self::QualifiedContinuousGroup { .. }
                | Self::GraveyardContinuous { .. }
                | Self::ConditionalFlashKeyword { .. }
        )
    }

    pub const fn is_combat_ability(&self) -> bool {
        matches!(
            self,
            Self::BandsWithOther { .. }
                | Self::BlockerRestriction { .. }
                | Self::AttackTax { .. }
                | Self::AssignCombatDamageAsUnblocked
            | Self::ExertAsAttacks { .. }
            | Self::EnlistAsAttacks { .. }
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModeDefinition {
    pub id: ModeId,
    pub targets: Vec<TargetRequirement>,
    pub instructions: Vec<Operation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<TargetGroup>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub distinct_this_turn: bool,
}

impl ModeDefinition {
    pub fn has_valid_id(&self, index: usize) -> bool {
        usize::from(self.id.0) == index
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityDefinition {
    pub id: AbilityId,
    pub kind: AbilityKind,
    pub targets: Vec<TargetRequirement>,
    pub instructions: Vec<Operation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub costs: Option<CostSpec>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub modes: Vec<ModeDefinition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode_count: Option<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub min_modes: Option<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_modes: Option<u16>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub allow_repeat_modes: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<TargetGroup>,
}

impl AbilityDefinition {
    pub fn has_optional_wicked_role_host(&self) -> bool {
        matches!(self.kind, AbilityKind::Spell)
            && self.targets.is_empty() && !self.has_mode_shape()
            && matches!(self.instructions.as_slice(),
                [first, Operation::CreateAttachedRoleToken { target: 0, .. }]
                if crate::artifacts::optional_wicked_role_leading_effect(
                    &self.target_groups,
                ).as_ref() == Some(first))
    }

    /// Exact non-mana stack item tax from a paid hand activation.
    pub fn hand_counter_price(&self) -> Option<super::ManaCost> {
        let AbilityKind::Activated { activation } = &self.kind else { return None };
        let [Operation::CounterUnlessPaid { target: 0, price }] = self.instructions.as_slice()
            else { return None };
        (activation.access == super::ActivationAccess::HandOwner
            && activation.result == super::ActivationResult::Stack
            && activation.timing == super::ActivationTiming::Priority
            && activation.cost.discard_source
            && self.target_groups.is_empty() && !self.has_mode_shape()
            && matches!(self.targets.as_slice(),
                [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None }])
            && price.generic > 0 && price.colored == [0; 6]).then_some(*price)
    }

    /// The owner-death trigger and payment branches shared by both forms of recover.
    pub fn is_recover_trigger(&self) -> bool {
        use super::RecipientRef;
        use super::instruction::OptionalPaymentCost;
        use np_program_events::event_spec::SourceRoster;
        use np_program_events::event_spec::death_observers::{DiesObserverFilter, DiesOwnerRelation};

        let AbilityKind::Triggered {
            event:
                TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Graveyard,
                    filter,
                    intervening: None,
                },
        } = &self.kind
        else {
            return false;
        };
        let owner_death = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            ..Default::default()
        };
        if *filter != owner_death
            || !self.targets.is_empty()
            || !self.target_groups.is_empty()
            || self.has_mode_shape()
            || self.costs.is_some()
        {
            return false;
        }
        let (paid, declined) = match self.instructions.as_slice() {
            [Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                then_body,
                else_body,
                ..
            }]
            | [Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayHalfCurrentLifeRoundedUp,
                mandatory: false,
                then_body,
                else_body,
            }] => (then_body, else_body),
            _ => return false,
        };
        matches!(
            (paid.as_slice(), declined.as_slice()),
            (
                [Operation::MoveSourceToOwnerZone {
                    destination: Zone::Hand,
                    position: None
                }],
                [Operation::MoveSourceToOwnerZone {
                    destination: Zone::Exile,
                    position: None
                }]
            )
        )
    }

    /// Direct terminal Discover can finish its parent above an authenticated child.
    pub fn is_terminal_discover(&self, index: usize) -> bool {
        let resolver = match &self.kind {
            AbilityKind::Spell | AbilityKind::Triggered { .. } => true,
            AbilityKind::Activated { activation } =>
                activation.result == super::activation::ActivationResult::Stack,
            _ => false,
        };
        if !resolver || self.has_mode_shape() || index.checked_add(1) != Some(self.instructions.len()) {
            return false;
        }
        match self.instructions.get(index) {
            Some(Operation::Discover { .. }) => true,
            Some(Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target }) =>
                *target == 0 && self.targets.len() == 1 && self.target_groups.is_empty(),
            _ => false,
        }
    }

    /// The sole chosen child of a controller's optional self-death
    /// toughness Discover can settle its parent exactly like direct Discover.
    pub fn terminal_optional_death_discover(&self, index: usize) -> Option<&Operation> {
        use super::quantity::{AmountExpr, EffectiveStat, ObjectRead};
        use np_program_events::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

        if index != 0 || self.has_mode_shape() || !self.targets.is_empty()
            || !self.target_groups.is_empty() || self.costs.is_some()
            || !matches!(&self.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: Timing::Zone { transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                        token: None, mana_value_at_most: None, equipped: None, .. },
                }),
            })
        {
            return None;
        }
        let [Operation::OptionalControlled { optional }] = self.instructions.as_slice() else {
            return None;
        };
        match optional.body.as_slice() {
            [discover @ Operation::Discover {
                amount: AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Toughness, read: ObjectRead::CurrentOrDeparture,
                },
                tapped_treasure_difference: None,
            }] if optional.actor == super::RecipientRef::Controller => Some(discover),
            _ => None,
        }
    }

    /// One chosen mode can issue a mandatory stack reaction. Every sibling
    /// mode is confined to battlefield targets, so the original stack target
    /// also identifies the reaction after its resolver leaves the stack.
    pub fn single_mode_stack_change(&self) -> Option<&ModeDefinition> {
        if !matches!(self.kind, AbilityKind::Spell) || !self.targets.is_empty()
            || !self.target_groups.is_empty() || !self.instructions.is_empty()
            || !matches!(self.mode_count, None | Some(1))
            || self.min_modes.is_some() || self.max_modes.is_some() || self.allow_repeat_modes
        {
            return None;
        }
        let mut retarget = None;
        for mode in &self.modes {
            if mode.instructions == [Operation::ChangeSingleStackTarget] {
                if retarget.is_some() || mode.distinct_this_turn || !mode.target_groups.is_empty()
                    || !matches!(mode.targets.as_slice(), [target] if target.is_single_stack_item())
                {
                    return None;
                }
                retarget = Some(mode);
            } else if !mode.targets.iter().all(TargetRequirement::is_battlefield_object)
                || !mode.target_groups.iter().all(|group| group.requirement.is_battlefield_object())
            {
                return None;
            }
        }
        retarget
    }

    pub fn has_mode_shape(&self) -> bool {
        !self.modes.is_empty()
            || self.mode_count.is_some()
            || self.min_modes.is_some()
            || self.max_modes.is_some()
            || self.allow_repeat_modes
    }

    /// True when every authored mode on this triggered ability enforces
    /// per-incarnation, turn-scoped distinct selection (CR 400.7, 700.2g).
    pub fn distinct_trigger_modes_this_turn(&self) -> bool {
        !self.modes.is_empty() && self.modes.iter().all(|mode| mode.distinct_this_turn)
    }

    /// Effective inclusive `(min, max)` mode count implied by `min_modes`/`max_modes`,
    /// `mode_count`, and `modes`. Exact `mode_count` takes precedence when `min_modes`/
    /// `max_modes` are absent; when both `min_modes` and `max_modes` are set, they
    /// supply the inclusive range (validation rejects conflicts with `mode_count`).
    pub fn effective_mode_bounds(&self) -> Option<(u16, u16)> {
        if let (Some(min), Some(max)) = (self.min_modes, self.max_modes) {
            return Some((min, max));
        }
        if let Some(count) = self.mode_count {
            return Some((count, count));
        }
        (!self.modes.is_empty()).then_some((1, 1))
    }

    pub fn has_static_shell(&self) -> bool {
        self.targets.is_empty() && self.instructions.is_empty()
    }

    pub fn has_empty_body(&self) -> bool {
        self.instructions.is_empty() && self.modes.is_empty()
    }

    pub fn has_no_extras(&self) -> bool {
        self.has_static_shell() && self.costs.is_none() && self.modes.is_empty()
    }

    pub fn has_valid_id_prefix(&self, card_id: &str) -> bool {
        self.id.strip_prefix(card_id).is_some_and(|suffix| {
            suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
        })
    }

    pub fn all_target_groups(&self) -> impl Iterator<Item = &TargetGroup> {
        self.target_groups
            .iter()
            .chain(self.modes.iter().flat_map(|mode| mode.target_groups.iter()))
    }

    pub fn all_targets(&self) -> impl Iterator<Item = &TargetRequirement> {
        self.targets
            .iter()
            .chain(self.modes.iter().flat_map(|mode| mode.targets.iter()))
            .chain(self.all_target_groups().map(|group| &group.requirement))
    }

    pub fn is_combat_populate_cleanup(&self) -> bool {
        use np_program_events::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use np_game_types::turn::Step;
        use super::trigger::PlayerRelation;

        self.targets.is_empty() && self.target_groups.is_empty()
            && !self.has_mode_shape() && self.costs.is_none()
            && self.instructions == [Operation::PopulateWithHasteAndCleanup]
            && matches!(&self.kind, AbilityKind::Triggered {
                event: super::TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: Timing::Step {
                        step: Step::BeginningCombat,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                }),
            })
    }

    pub fn created_group_sacrifice_companion(&self) -> Option<String> {
        if self.is_combat_populate_cleanup() {
            return Some(format!("{}:delayed:0", self.id));
        }
        use super::instruction::{AttackDestinationScope, AttackingTokenSource, TokenCleanup};
        use super::quantity::AmountExpr;

        (matches!(self.kind, AbilityKind::Triggered { event: super::TriggerEvent::SelfAttacked })
            && self.targets.is_empty() && self.target_groups.is_empty()
            && !self.has_mode_shape() && self.costs.is_none()
            && matches!(self.instructions.as_slice(), [Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { .. }, amount: AmountExpr::Fixed(1..),
                tapped: true, cleanup: Some(TokenCleanup::SacrificeCreatedGroupAtEndStep),
                destination_scope: AttackDestinationScope::ChooseAnyDefender,
                declared_defender_token: false, other_attacker_token_result: false,
            }])).then(|| format!("{}:delayed:0", self.id))
    }

    pub fn is_created_group_sacrifice(&self) -> bool {
        matches!(self.kind, AbilityKind::Triggered { event: super::TriggerEvent::DelayedBoundary })
            && self.targets.is_empty() && self.target_groups.is_empty()
            && !self.has_mode_shape() && self.costs.is_none()
            && matches!(self.instructions.as_slice(), [Operation::ApplyDelayedReferredObject {
                action: super::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
            }])
    }

    pub fn all_instruction_bodies(&self) -> impl Iterator<Item = &[Operation]> {
        std::iter::once(self.instructions.as_slice())
            .chain(self.modes.iter().map(|mode| mode.instructions.as_slice()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn battlefield_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn counter_prohibition_rule_validates_v6_and_roundtrips() {
        let solemnity = CounterProhibitionRule {
            relation: CounterProhibitionRelation::Any,
            target_kind: CounterProhibitionTargetKind::Permanent,
            counter_name: None,
            types_any: vec![
                CardType::Artifact,
                CardType::Creature,
                CardType::Enchantment,
                CardType::Land,
            ],
        };
        assert!(solemnity.requires_v6());
        solemnity.validate().expect("Solemnity permanent rule");
        let rt: CounterProhibitionRule =
            serde_json::from_str(&serde_json::to_string(&solemnity).expect("ser")).expect("de");
        assert_eq!(rt, solemnity);

        let melira = CounterProhibitionRule {
            relation: CounterProhibitionRelation::You,
            target_kind: CounterProhibitionTargetKind::Player,
            counter_name: Some("poison".to_string()),
            types_any: Vec::new(),
        };
        melira.validate().expect("Melira player rule");

        let blightbeetle = CounterProhibitionRule {
            relation: CounterProhibitionRelation::Opponent,
            target_kind: CounterProhibitionTargetKind::Permanent,
            counter_name: Some("+1/+1".to_string()),
            types_any: vec![CardType::Creature],
        };
        blightbeetle.validate().expect("Blightbeetle rule");

        let tatterkite = CounterProhibitionRule {
            relation: CounterProhibitionRelation::SelfPermanent,
            target_kind: CounterProhibitionTargetKind::Permanent,
            counter_name: None,
            types_any: Vec::new(),
        };
        let tatter_json = serde_json::to_string(&tatterkite).expect("ser");
        assert!(tatter_json.contains("\"relation\":\"self\""));
        let tatter_rt: CounterProhibitionRule = serde_json::from_str(&tatter_json).expect("de");
        assert_eq!(tatter_rt, tatterkite);

        let fear = CounterProhibitionRule {
            relation: CounterProhibitionRelation::OpponentRemoval,
            target_kind: CounterProhibitionTargetKind::Permanent,
            counter_name: Some("stun".to_string()),
            types_any: Vec::new(),
        };
        fear.validate().expect("Fear of Sleep Paralysis rule");

        // Invalid cases
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::Any,
                target_kind: CounterProhibitionTargetKind::Permanent,
                counter_name: Some("Poison".to_string()),
                types_any: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::Any,
                target_kind: CounterProhibitionTargetKind::Permanent,
                counter_name: None,
                types_any: vec![CardType::Creature, CardType::Creature],
            }
            .validate()
            .is_err()
        );
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::Any,
                target_kind: CounterProhibitionTargetKind::Permanent,
                counter_name: None,
                types_any: vec![CardType::Instant],
            }
            .validate()
            .is_err()
        );
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::Opponent,
                target_kind: CounterProhibitionTargetKind::Player,
                counter_name: None,
                types_any: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::SelfPermanent,
                target_kind: CounterProhibitionTargetKind::Permanent,
                counter_name: None,
                types_any: vec![CardType::Creature],
            }
            .validate()
            .is_err()
        );
        assert!(
            CounterProhibitionRule {
                relation: CounterProhibitionRelation::OpponentRemoval,
                target_kind: CounterProhibitionTargetKind::Permanent,
                counter_name: None,
                types_any: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<CounterProhibitionRule>(
                r#"{"relation":"any","target_kind":"permanent","bogus":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn trigger_prohibition_rule_validates_v6_and_roundtrips() {
        for raw in [
            "prevent_artifact_creature_enters",
            "prevent_creature_enters",
            "prevent_creature_enters_dies",
            "prevent_opponent_permanent_enters",
        ] {
            let kind = TriggerProhibitionKind::parse(raw).expect("parse kind");
            assert_eq!(kind.as_str(), raw);
            let rule = TriggerProhibitionRule { rule: kind };
            assert!(rule.requires_v6());
            rule.validate().expect("valid trigger prohibition");
            let json = serde_json::to_string(&rule).expect("ser");
            let rt: TriggerProhibitionRule = serde_json::from_str(&json).expect("de");
            assert_eq!(rt, rule);
        }
        assert!(TriggerProhibitionKind::parse("prevent_land_enters").is_err());
        assert!(
            serde_json::from_str::<TriggerProhibitionRule>(
                r#"{"rule":"prevent_creature_enters","extra":1}"#
            )
            .is_err()
        );
    }

    #[test]
    fn legend_rule_exemption_validates_v6_and_roundtrips() {
        let mirror_gallery = LegendRuleExemption {
            scope: LegendRuleExemptionScope::Global,
            predicate: battlefield_predicate(),
        };
        assert!(mirror_gallery.requires_v6());
        mirror_gallery.validate().expect("Mirror Gallery");
        let rt: LegendRuleExemption =
            serde_json::from_str(&serde_json::to_string(&mirror_gallery).expect("ser"))
                .expect("de");
        assert_eq!(rt, mirror_gallery);

        let master = LegendRuleExemption {
            scope: LegendRuleExemptionScope::Controller,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                token: Some(true),
                ..battlefield_predicate()
            },
        };
        master.validate().expect("The Master, Multiplied");

        // Invalid cases: wrong zone, constrained controller, exclude_source, is_source
        assert!(
            LegendRuleExemption {
                scope: LegendRuleExemptionScope::Controller,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..battlefield_predicate()
                },
            }
            .validate()
            .is_err()
        );
        assert!(
            LegendRuleExemption {
                scope: LegendRuleExemptionScope::Controller,
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    ..battlefield_predicate()
                },
            }
            .validate()
            .is_err()
        );
        assert!(
            LegendRuleExemption {
                scope: LegendRuleExemptionScope::Controller,
                predicate: ObjectPredicate {
                    exclude_source: true,
                    ..battlefield_predicate()
                },
            }
            .validate()
            .is_err()
        );
        assert!(
            LegendRuleExemption {
                scope: LegendRuleExemptionScope::Controller,
                predicate: ObjectPredicate {
                    is_source: true,
                    ..battlefield_predicate()
                },
            }
            .validate()
            .is_err()
        );
        assert!(LegendRuleExemptionScope::parse("opponents").is_err());
    }

    #[test]
    fn trigger_multiplier_helpers_and_v2_validate_v6_and_roundtrip() {
        assert!(TriggerMultiplierPredicate::AnotherCreatureOfChosenType.requires_v6());
        assert_eq!(
            TriggerMultiplierPredicate::ArtifactOrCreatureEnters.as_str(),
            "artifact_or_creature_enters"
        );

        let katara = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::SourceSubtype,
            subtype: Some("ally".to_string()),
            required_faction: None,
        };
        assert!(katara.requires_v6());
        assert_eq!(katara.additional_count(), 1);
        katara.validate().expect("Katara");
        let rt: TriggerMultiplierRuleV2 =
            serde_json::from_str(&serde_json::to_string(&katara).expect("ser")).expect("de");
        assert_eq!(rt, katara);

        let windcrag = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::CreatureAttacks,
            subtype: None,
            required_faction: Some(TriggerMultiplierFaction::Mardu),
        };
        windcrag.validate().expect("Windcrag Siege");
        let wg_json = serde_json::to_string(&windcrag).expect("ser");
        assert!(wg_json.contains("\"required_faction\":\"Mardu\""));
        let wg_rt: TriggerMultiplierRuleV2 = serde_json::from_str(&wg_json).expect("de");
        assert_eq!(wg_rt, windcrag);

        // Missing subtype, extra subtype, invalid faction rule, unknown rule
        assert!(
            TriggerMultiplierRuleV2 {
                rule: TriggerMultiplierPredicateV2::SourceSubtype,
                subtype: None,
                required_faction: None,
            }
            .validate()
            .is_err()
        );
        assert!(
            TriggerMultiplierRuleV2 {
                rule: TriggerMultiplierPredicateV2::LandEnters,
                subtype: Some("forest".to_string()),
                required_faction: None,
            }
            .validate()
            .is_err()
        );
        assert!(
            TriggerMultiplierRuleV2 {
                rule: TriggerMultiplierPredicateV2::LandEnters,
                subtype: None,
                required_faction: Some(TriggerMultiplierFaction::Mardu),
            }
            .validate()
            .is_err()
        );
        assert!(TriggerMultiplierPredicateV2::parse("bogus_rule").is_err());
        assert!(
            serde_json::from_str::<TriggerMultiplierRuleV2>(
                r#"{"rule":"land_enters","bogus":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn start_your_engines_daybound_nightbound_require_v6_and_roundtrip() {
        for (variant, expected_name, expected_json) in [
            (
                AbilityKind::Ascend,
                "ascend",
                r#"{"kind":"ascend"}"#,
            ),
            (
                AbilityKind::StartYourEngines,
                "start_your_engines",
                r#"{"kind":"start_your_engines"}"#,
            ),
            (
                AbilityKind::Daybound,
                "daybound",
                r#"{"kind":"daybound"}"#,
            ),
            (
                AbilityKind::Nightbound,
                "nightbound",
                r#"{"kind":"nightbound"}"#,
            ),
        ] {
            assert!(variant.requires_v6());
            assert_eq!(variant.kind_name(), expected_name);
            assert!(!variant.is_spell());
            assert!(!variant.is_continuous());
            assert!(!variant.is_combat_ability());
            let encoded = serde_json::to_string(&variant).expect("serialize variant");
            assert_eq!(encoded, expected_json);
            let decoded: AbilityKind =
                serde_json::from_str(&encoded).expect("deserialize variant");
            assert_eq!(decoded, variant);
        }
    }

    #[test]
    fn legend_rule_exemption_and_counter_prohibition_require_v6_validate_and_roundtrip() {
        let legend_rule = LegendRuleExemption {
            scope: LegendRuleExemptionScope::Global,
            predicate: battlefield_predicate(),
        };
        let legend_kind = AbilityKind::LegendRuleExemption {
            rule: legend_rule.clone(),
        };
        let counter_rule = CounterProhibitionRule {
            relation: CounterProhibitionRelation::Any,
            target_kind: CounterProhibitionTargetKind::Permanent,
            counter_name: None,
            types_any: Vec::new(),
        };
        let counter_kind = AbilityKind::CounterProhibition {
            rule: counter_rule.clone(),
        };

        for (variant, expected_name) in [
            (&legend_kind, "legend_rule_exemption"),
            (&counter_kind, "counter_prohibition"),
        ] {
            // Schema v6 gated: rejected under schema v5.
            assert!(variant.requires_v6());
            assert_eq!(variant.kind_name(), expected_name);
            assert!(!variant.is_spell());
            assert!(!variant.is_continuous());
            assert!(!variant.is_combat_ability());

            let encoded = serde_json::to_string(variant).expect("serialize variant");
            assert!(encoded.contains(&format!(r#""kind":"{expected_name}""#)));
            let decoded: AbilityKind =
                serde_json::from_str(&encoded).expect("deserialize variant");
            assert_eq!(&decoded, variant);
        }

        // Schema v6 validation accepts valid payloads and rejects invalid ones.
        assert!(legend_rule.requires_v6());
        legend_rule.validate().expect("valid legend_rule_exemption");
        let mut invalid_legend = legend_rule.clone();
        invalid_legend.predicate.zones = vec![Zone::Hand];
        assert!(invalid_legend.validate().is_err());

        assert!(counter_rule.requires_v6());
        counter_rule.validate().expect("valid counter_prohibition");
        let mut invalid_counter = counter_rule.clone();
        invalid_counter.counter_name = Some("Poison".to_string());
        assert!(invalid_counter.validate().is_err());

        assert!(
            serde_json::from_str::<AbilityKind>(
                r#"{"kind":"legend_rule_exemption","rule":{"scope":"global","predicate":{"zones":["battlefield"]}},"extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<AbilityKind>(
                r#"{"kind":"counter_prohibition","rule":{"relation":"any","target_kind":"permanent"},"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn ability_definition_mode_bounds_serde_and_effective_bounds() {
        let mode = |id: u16| ModeDefinition {
            id: ModeId(id),
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            target_groups: Vec::new(),
            distinct_this_turn: false,
        };
        let base = |mode_count, min_modes, max_modes, allow_repeat_modes, count| AbilityDefinition {
            id: "test:modal".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: (0..count).map(mode).collect(),
            mode_count,
            min_modes,
            max_modes,
            allow_repeat_modes,
            target_groups: Vec::new(),
        };

        // Black Market Connections (1..=3 of 3) omits unset defaults on wire.
        let bmc = base(None, Some(1), Some(3), false, 3);
        assert!(bmc.has_mode_shape());
        assert_eq!(bmc.effective_mode_bounds(), Some((1, 3)));
        let bmc_json = serde_json::to_string(&bmc).expect("serialize bmc");
        assert!(bmc_json.contains(r#""min_modes":1"#));
        assert!(bmc_json.contains(r#""max_modes":3"#));
        assert!(!bmc_json.contains("allow_repeat_modes"));
        assert!(!bmc_json.contains("mode_count"));
        assert_eq!(serde_json::from_str::<AbilityDefinition>(&bmc_json).unwrap(), bmc);

        // Flash Thompson (1..=2 of 2).
        let flash = base(None, Some(1), Some(2), false, 2);
        assert_eq!(flash.effective_mode_bounds(), Some((1, 2)));

        // Repeatable modes (3 of 2).
        let rep = base(Some(3), None, None, true, 2);
        assert_eq!(rep.effective_mode_bounds(), Some((3, 3)));
        let rep_json = serde_json::to_string(&rep).expect("serialize repeat");
        assert!(rep_json.contains(r#""allow_repeat_modes":true"#));
        assert_eq!(serde_json::from_str::<AbilityDefinition>(&rep_json).unwrap(), rep);

        // Legacy exact mode_count and implicit single-mode compatibility.
        let exact = base(Some(2), None, None, false, 4);
        assert_eq!(exact.effective_mode_bounds(), Some((2, 2)));
        let single = base(None, None, None, false, 3);
        assert_eq!(single.effective_mode_bounds(), Some((1, 1)));
        let empty = base(None, None, None, false, 0);
        assert!(!empty.has_mode_shape());
        assert_eq!(empty.effective_mode_bounds(), None);
        let orphan_repeat = base(None, None, None, true, 0);
        assert!(orphan_repeat.has_mode_shape());
    }
}
