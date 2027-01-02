//! Pure static rule specs extracted from `np-program-ir::artifacts::program`.

use np_game_types::card::CardType;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use np_program_queries::object_predicate::{ControllerRelation, ObjectPredicate};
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
#[doc(hidden)]
pub fn invalid_static_rule(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

#[allow(dead_code)]
#[doc(hidden)]
pub fn validate_lowercase_token(value: &str, label: &str) -> Result<(), Error> {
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

/// Quantity for additional tokens added by a token-creation replacement rule.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case", deny_unknown_fields)]
pub enum TokenReplacementQuantity {
    Fixed(u32),
    MatchPendingCreation,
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
