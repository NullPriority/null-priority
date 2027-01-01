//! Static cast-rule descriptors and shared ordered structural validation.

use crate::{CardType, ManaColor};
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const STATIC_CAST_RULE_EVENT: &str = "cast.static.rule";
pub const STATIC_CAST_TIMING_HANDLER_ID: &str = "rule.cast.timing.fixed-query.v1";
pub const STATIC_CAST_PROHIBITION_HANDLER_ID: &str = "rule.cast.prohibition.fixed-public.v1";
pub const STATIC_CAST_LIMIT_HANDLER_ID: &str = "rule.cast.limit.once-per-turn.v1";
pub const STATIC_UNCOUNTERABLE_HANDLER_ID: &str = "rule.stack.uncounterable.fixed-query.v1";
pub const SPLIT_SECOND_HANDLER_ID: &str = "rule.stack.split-second.v1";
pub const SPLIT_SECOND_GRANT_HANDLER_ID: &str = "rule.stack.controller-spell-split-second.v1";
pub const LINKED_EXILE_NAMES_PROHIBITION_HANDLER_ID: &str =
    "rule.cast.prohibition.linked-exile-names.v1";

pub const FIRST_CREATURE_GENERIC_REDUCTION: u32 = 2;

/// Closed static cast-rule family.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticCastRuleKind {
    TimingPermission,
    CastProhibition,
    CastLimit,
    Uncounterable,
    SplitSecond,
}

impl StaticCastRuleKind {
    pub const fn handler_id(self) -> &'static str {
        match self {
            Self::TimingPermission => STATIC_CAST_TIMING_HANDLER_ID,
            Self::CastProhibition => STATIC_CAST_PROHIBITION_HANDLER_ID,
            Self::CastLimit => STATIC_CAST_LIMIT_HANDLER_ID,
            Self::Uncounterable => STATIC_UNCOUNTERABLE_HANDLER_ID,
            Self::SplitSecond => SPLIT_SECOND_GRANT_HANDLER_ID,
        }
    }
}

/// Closed player-scope selector for static cast rules.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticCastPlayerScope {
    SourceController,
    SourceOpponents,
    AllPlayers,
    EnchantedPlayer,
}

/// Closed public condition for static cast rules.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticCastCondition {
    Always,
    Combat,
    SourceControllerTurn,
    SourceTapped,
    OpponentCastSpellThisTurn,
    FirstCreatureThisTurn,
    PlayerAttackedWithCreatureThisTurn,
    OpponentEndStep,
    OutsideSorceryTiming,
    CasterLandManaValueLimit,
    NoncreatureManaValueAtLeastFour,
    NoncreatureManaCostHasX,
    EvenManaValue,
    OwnCastManaValueAtLeastFive,
    ControlledCreaturePowerAtLeastFive,
}

impl StaticCastCondition {
    pub const fn is_mana_value_condition(self) -> bool {
        matches!(
            self,
            Self::CasterLandManaValueLimit
                | Self::NoncreatureManaValueAtLeastFour
                | Self::NoncreatureManaCostHasX
        )
    }
}

/// Closed origin-zone filter allowed on `cast_prohibition` rules.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticCastOriginZone {
    Graveyard,
    Library,
}

impl StaticCastOriginZone {
    pub const fn matches_zone(self, zone: Zone) -> bool {
        match self {
            Self::Graveyard => matches!(zone, Zone::Graveyard),
            Self::Library => matches!(zone, Zone::Library),
        }
    }
}

/// Closed `player_restriction` sub-family carried on `static-player-restriction-v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticPlayerRestrictionKind {
    OpponentNonhand,
    SourceTurnOpponents,
    SourceTurnOpponentsWhileAttachedToCreature,
    NonartifactLimit,
    SourceAttachedCreatureAllPlayers,
    ActorOtherTurn,
}

impl StaticPlayerRestrictionKind {
    pub fn applies(
        self,
        actor: SeatId,
        active_player: SeatId,
        source_controller: SeatId,
        source_attached_creature: bool,
    ) -> bool {
        match self {
            Self::OpponentNonhand => actor != source_controller,
            Self::SourceTurnOpponents => {
                active_player == source_controller && actor != source_controller
            }
            Self::SourceTurnOpponentsWhileAttachedToCreature => {
                source_attached_creature
                    && active_player == source_controller
                    && actor != source_controller
            }
            Self::NonartifactLimit => true,
            Self::SourceAttachedCreatureAllPlayers => source_attached_creature,
            Self::ActorOtherTurn => actor != active_player,
        }
    }
}

/// Validation failure for malformed static cast-rule descriptors.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CastRuleError {
    message: &'static str,
}

impl CastRuleError {
    const fn new(message: &'static str) -> Self {
        Self { message }
    }

    pub const fn message(&self) -> &'static str {
        self.message
    }
}

impl std::fmt::Display for CastRuleError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.message)
    }
}

impl std::error::Error for CastRuleError {}

/// Closed query predicate matching a prospective spell or stack object.
#[derive(Clone, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpellQuery {
    #[serde(default)]
    pub types_all: BTreeSet<CardType>,
    #[serde(default)]
    pub types_any: BTreeSet<CardType>,
    #[serde(default)]
    pub excluded_types: BTreeSet<CardType>,
    #[serde(default)]
    pub subtypes_all: BTreeSet<String>,
    #[serde(default)]
    pub subtypes_any: BTreeSet<String>,
    #[serde(default)]
    pub excluded_subtypes: BTreeSet<String>,
    #[serde(default)]
    pub colors_all: BTreeSet<ManaColor>,
    #[serde(default)]
    pub colors_any: BTreeSet<ManaColor>,
    #[serde(default)]
    pub colors_none: BTreeSet<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub legendary: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colorless: Option<bool>,
}

impl SpellQuery {
    /// Query matching any nonland spell (`excluded_types = {Land}`).
    pub fn nonland() -> Self {
        let mut excluded_types = BTreeSet::new();
        excluded_types.insert(CardType::Land);
        Self {
            excluded_types,
            ..Self::default()
        }
    }

    /// Query matching noncreature, nonland spells.
    pub fn noncreature_nonland() -> Self {
        let mut excluded_types = BTreeSet::new();
        excluded_types.insert(CardType::Creature);
        excluded_types.insert(CardType::Land);
        Self {
            excluded_types,
            ..Self::default()
        }
    }

    /// Query matching nonartifact, nonland spells.
    pub fn nonartifact_nonland() -> Self {
        let mut excluded_types = BTreeSet::new();
        excluded_types.insert(CardType::Artifact);
        excluded_types.insert(CardType::Land);
        Self {
            excluded_types,
            ..Self::default()
        }
    }

    /// Query matching creature spells (`types_all = {Creature}`, `excluded_types = {Land}`).
    pub fn creature_spell() -> Self {
        let mut types_all = BTreeSet::new();
        types_all.insert(CardType::Creature);
        let mut excluded_types = BTreeSet::new();
        excluded_types.insert(CardType::Land);
        Self {
            types_all,
            excluded_types,
            ..Self::default()
        }
    }

    /// Query matching instant or sorcery spells (battlefield split-second grant shape).
    pub fn instant_or_sorcery_spell() -> Self {
        let mut types_any = BTreeSet::new();
        types_any.insert(CardType::Instant);
        types_any.insert(CardType::Sorcery);
        let mut excluded_types = BTreeSet::new();
        excluded_types.insert(CardType::Land);
        Self {
            types_any,
            excluded_types,
            ..Self::default()
        }
    }
}

/// Pure card-definition descriptor for a static cast/stack rule (no live instance fields).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastRuleSpec {
    pub kind: StaticCastRuleKind,
    pub player_scope: StaticCastPlayerScope,
    pub spell_queries: Vec<SpellQuery>,
    pub condition: StaticCastCondition,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub origin_zones: BTreeSet<StaticCastOriginZone>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum_per_turn: Option<u8>,
    #[serde(default)]
    pub chosen_name: bool,
    #[serde(default)]
    pub affects_abilities: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_enchant_spec: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub player_restriction: Option<StaticPlayerRestrictionKind>,
}

impl StaticCastRuleSpec {
    /// Validate the authored shape without creating a live source occurrence.
    pub fn validate(&self) -> Result<(), CastRuleError> {
        StaticCastRuleValidation {
            kind: self.kind,
            player_scope: self.player_scope,
            spell_queries: &self.spell_queries,
            condition: self.condition,
            origin_zones: &self.origin_zones,
            maximum_per_turn: self.maximum_per_turn,
            chosen_name: self.chosen_name,
            affects_abilities: self.affects_abilities,
            required_enchant_spec: self.required_enchant_spec.as_deref(),
            player_restriction: self.player_restriction,
            linked_exile_names: &BTreeSet::new(),
        }
        .validate()
    }
}

/// Borrowed descriptor fields used to validate authored and source-bound rules.
/// The optional linked names are immutable matching operands, not live state.
pub struct StaticCastRuleValidation<'a> {
    pub kind: StaticCastRuleKind,
    pub player_scope: StaticCastPlayerScope,
    pub spell_queries: &'a [SpellQuery],
    pub condition: StaticCastCondition,
    pub origin_zones: &'a BTreeSet<StaticCastOriginZone>,
    pub maximum_per_turn: Option<u8>,
    pub chosen_name: bool,
    pub affects_abilities: bool,
    pub required_enchant_spec: Option<&'a str>,
    pub player_restriction: Option<StaticPlayerRestrictionKind>,
    pub linked_exile_names: &'a BTreeSet<String>,
}

impl StaticCastRuleValidation<'_> {
    pub fn validate(&self) -> Result<(), CastRuleError> {
        if self.spell_queries.is_empty()
            || self
                .spell_queries
                .iter()
                .any(|query| !query.excluded_types.contains(&CardType::Land))
        {
            return Err(CastRuleError::new(
                "static cast-rule spell queries must be non-empty and exclude lands",
            ));
        }
        let unique: BTreeSet<&SpellQuery> = self.spell_queries.iter().collect();
        if unique.len() != self.spell_queries.len() {
            return Err(CastRuleError::new(
                "static cast-rule spell queries must be unique",
            ));
        }
        if let Some(maximum) = self.maximum_per_turn
            && maximum != 1
        {
            return Err(CastRuleError::new(
                "static cast limits support only one per turn",
            ));
        }
        if self.kind == StaticCastRuleKind::CastLimit && self.maximum_per_turn != Some(1) {
            return Err(CastRuleError::new(
                "static cast-limit rules require maximum_per_turn = Some(1)",
            ));
        }
        if self.kind != StaticCastRuleKind::CastLimit && self.maximum_per_turn.is_some() {
            return Err(CastRuleError::new(
                "only static cast-limit rules may set maximum_per_turn",
            ));
        }
        if !self.origin_zones.is_empty() && self.kind != StaticCastRuleKind::CastProhibition {
            return Err(CastRuleError::new(
                "only cast prohibitions may constrain origin zones",
            ));
        }
        if self.chosen_name && self.kind != StaticCastRuleKind::CastProhibition {
            return Err(CastRuleError::new(
                "only cast prohibitions may require a chosen card name",
            ));
        }
        if !self.linked_exile_names.is_empty() && self.kind != StaticCastRuleKind::CastProhibition {
            return Err(CastRuleError::new(
                "only cast prohibitions may match linked exile names",
            ));
        }
        if self
            .linked_exile_names
            .iter()
            .any(|name| name.trim().is_empty())
        {
            return Err(CastRuleError::new(
                "linked exile names must not be empty or whitespace",
            ));
        }
        if self.affects_abilities && self.kind != StaticCastRuleKind::Uncounterable {
            return Err(CastRuleError::new(
                "only uncounterable rules may affect abilities",
            ));
        }
        if self.required_enchant_spec.is_some() && self.kind != StaticCastRuleKind::TimingPermission
        {
            return Err(CastRuleError::new(
                "only static timing permissions may require an enchant spec",
            ));
        }

        if matches!(
            self.condition,
            StaticCastCondition::PlayerAttackedWithCreatureThisTurn
                | StaticCastCondition::OutsideSorceryTiming
        ) && (self.kind != StaticCastRuleKind::CastProhibition
            || self.player_scope != StaticCastPlayerScope::SourceOpponents
            || self.spell_queries != &[SpellQuery::nonland()]
            || !self.origin_zones.is_empty()
            || self.chosen_name
            || !self.linked_exile_names.is_empty())
        {
            return Err(CastRuleError::new(
                "attack-history and sorcery-timing rules require an all-spell opponent prohibition",
            ));
        }

        if let Some(restriction) = self.player_restriction {
            let expected_kind = if restriction == StaticPlayerRestrictionKind::NonartifactLimit {
                StaticCastRuleKind::CastLimit
            } else {
                StaticCastRuleKind::CastProhibition
            };
            let expected_scope = match restriction {
                StaticPlayerRestrictionKind::OpponentNonhand
                | StaticPlayerRestrictionKind::SourceTurnOpponents
                | StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature => {
                    StaticCastPlayerScope::SourceOpponents
                }
                StaticPlayerRestrictionKind::NonartifactLimit
                | StaticPlayerRestrictionKind::SourceAttachedCreatureAllPlayers
                | StaticPlayerRestrictionKind::ActorOtherTurn => StaticCastPlayerScope::AllPlayers,
            };
            let expected_query = if restriction == StaticPlayerRestrictionKind::NonartifactLimit {
                SpellQuery::nonartifact_nonland()
            } else {
                SpellQuery::nonland()
            };
            if self.kind != expected_kind
                || self.condition != StaticCastCondition::Always
                || !self.origin_zones.is_empty()
                || self.chosen_name
                || !self.linked_exile_names.is_empty()
                || self.player_scope != expected_scope
                || self.spell_queries != &[expected_query]
                || (restriction
                    == StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature
                    && self.affects_abilities)
            {
                return Err(CastRuleError::new(
                    "static player restriction cannot widen its fixed cast family",
                ));
            }
        }

        if self.kind == StaticCastRuleKind::SplitSecond
            && (self.player_scope != StaticCastPlayerScope::SourceController
                || self.condition != StaticCastCondition::Always
                || self.spell_queries != &[SpellQuery::instant_or_sorcery_spell()]
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some())
        {
            return Err(CastRuleError::new(
                "battlefield split-second grant requires controller instant/sorcery spells",
            ));
        }

        if self.condition == StaticCastCondition::FirstCreatureThisTurn
            && (self.kind != StaticCastRuleKind::TimingPermission
                || self.player_scope != StaticCastPlayerScope::SourceController
                || self.spell_queries != &[SpellQuery::creature_spell()]
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some())
        {
            return Err(CastRuleError::new(
                "first-creature flash/reduction requires controller creature timing permission",
            ));
        }

        if self.condition.is_mana_value_condition() {
            let expected_scope = if self.condition == StaticCastCondition::CasterLandManaValueLimit
            {
                StaticCastPlayerScope::SourceOpponents
            } else {
                StaticCastPlayerScope::AllPlayers
            };
            if self.kind != StaticCastRuleKind::CastProhibition
                || self.player_scope != expected_scope
                || self.spell_queries != &[SpellQuery::noncreature_nonland()]
                || !self.origin_zones.is_empty()
                || self.chosen_name
                || !self.linked_exile_names.is_empty()
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some()
            {
                return Err(CastRuleError::new(
                    "mana-value cast conditions require exact noncreature prohibitions",
                ));
            }
        }

        if self.condition == StaticCastCondition::OwnCastManaValueAtLeastFive
            && (self.kind != StaticCastRuleKind::Uncounterable
                || self.player_scope != StaticCastPlayerScope::SourceController
                || self.spell_queries != &[SpellQuery::nonland()]
                || !self.origin_zones.is_empty()
                || self.chosen_name
                || self.affects_abilities
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some())
        {
            return Err(CastRuleError::new(
                "high-value counter protection requires controller all-spell uncounterable rule",
            ));
        }

        if self.condition == StaticCastCondition::ControlledCreaturePowerAtLeastFive
            && (self.kind != StaticCastRuleKind::Uncounterable
                || self.player_scope != StaticCastPlayerScope::SourceController
                || self.spell_queries != &[SpellQuery::creature_spell()]
                || !self.origin_zones.is_empty()
                || self.chosen_name
                || self.affects_abilities
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some())
        {
            return Err(CastRuleError::new(
                "high-power creature counter protection requires controller creature spells",
            ));
        }

        if self.condition == StaticCastCondition::EvenManaValue
            && (self.kind != StaticCastRuleKind::CastProhibition
                || self.player_scope != StaticCastPlayerScope::SourceOpponents
                || self.spell_queries != &[SpellQuery::nonland()]
                || !self.origin_zones.is_empty()
                || self.chosen_name
                || !self.linked_exile_names.is_empty()
                || self.affects_abilities
                || self.required_enchant_spec.is_some()
                || self.player_restriction.is_some())
        {
            return Err(CastRuleError::new(
                "even mana-value prohibition requires exact opponent all-spell scope",
            ));
        }

        Ok(())
    }
}
