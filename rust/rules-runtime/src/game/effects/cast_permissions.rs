//! Closed runtime evaluation helpers for static `cast.static.rule` rules.
//!
//! Mirrors the canonical Python static cast-rule semantics in
//! `quorune/semantic_runtime/static_cast_rules.py` and covers the
//! `np_project_v6_wave5/results.jsonl` corpus shapes:
//! - `rule.cast.timing.fixed-query.v1` (`cast_timing_query`)
//! - `rule.cast.prohibition.fixed-public.v1` (`cast_prohibition`, incl. chosen card name)
//! - `rule.stack.uncounterable.fixed-query.v1` (`stack_uncounterable_query`)
//! - `rule.cast.limit.once-per-turn.v1` (`cast_limit_once_per_turn`)
//! - `rule.stack.controller-spell-split-second.v1` (`split_second_granted_active`)
//! - `rule.cast.prohibition.linked-exile-names.v1` (optional linked exile name set)
//!
//! References: CR 101.2, 117.1a, 601.2, 601.2e, 601.3, 613.1f, 702.61.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::game::artifacts::{CardType, ManaColor};
use crate::game::scheduler::Step;
use crate::game::state::{ObjectId, ObjectRef, SeatId, Zone};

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
            Self::SourceTurnOpponentsWhileAttachedToCreature => source_attached_creature
                && active_player == source_controller && actor != source_controller,
            Self::NonartifactLimit => true,
            Self::SourceAttachedCreatureAllPlayers => source_attached_creature,
            Self::ActorOtherTurn => actor != active_player,
        }
    }
}

/// Closed prohibition reason returned by [`cast_prohibition`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastProhibitionReason {
    SplitSecond,
    StaticCastProhibition,
    StaticCastLimit,
}

impl CastProhibitionReason {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::SplitSecond => "split_second",
            Self::StaticCastProhibition => "static_cast_prohibition",
            Self::StaticCastLimit => "static_cast_limit",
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

    pub fn matches_spell(&self, spell: &SpellQueryView) -> bool {
        if !self.types_all.is_subset(&spell.types) {
            return false;
        }
        if !self.types_any.is_empty() && self.types_any.is_disjoint(&spell.types) {
            return false;
        }
        if !self.excluded_types.is_disjoint(&spell.types) {
            return false;
        }
        let spell_subtypes: BTreeSet<String> = spell
            .subtypes
            .iter()
            .map(|s| normalize_card_name(s))
            .collect();
        if !self
            .subtypes_all
            .iter()
            .all(|s| spell_subtypes.contains(&normalize_card_name(s)))
        {
            return false;
        }
        if !self.subtypes_any.is_empty()
            && !self
                .subtypes_any
                .iter()
                .any(|s| spell_subtypes.contains(&normalize_card_name(s)))
        {
            return false;
        }
        if self
            .excluded_subtypes
            .iter()
            .any(|s| spell_subtypes.contains(&normalize_card_name(s)))
        {
            return false;
        }
        if !self.colors_all.is_subset(&spell.colors) {
            return false;
        }
        if !self.colors_any.is_empty() && self.colors_any.is_disjoint(&spell.colors) {
            return false;
        }
        if !self.colors_none.is_disjoint(&spell.colors) {
            return false;
        }
        if let Some(legendary) = self.legendary
            && spell.legendary != legendary
        {
            return false;
        }
        if let Some(colorless) = self.colorless
            && spell.colors.is_empty() != colorless
        {
            return false;
        }
        true
    }

    /// History-only match used by `cast_limit_once_per_turn`.
    /// Matches Python `_history_event_matches_query`: requires no subtype filters.
    pub fn matches_history(&self, event: &SpellCastHistoryEvent) -> bool {
        self.types_all.is_subset(&event.types)
            && (self.types_any.is_empty() || !self.types_any.is_disjoint(&event.types))
            && self.excluded_types.is_disjoint(&event.types)
            && self.subtypes_all.is_empty()
            && self.subtypes_any.is_empty()
            && self.excluded_subtypes.is_empty()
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
    /// Bind this static card-definition rule to its live battlefield source context.
    #[allow(clippy::too_many_arguments)]
    pub fn bind(
        &self,
        source: ObjectRef,
        source_controller: SeatId,
        source_tapped: bool,
        source_chosen_name: String,
        source_attached_player: Option<SeatId>,
        source_attached_creature: bool,
        linked_exile_names: BTreeSet<String>,
    ) -> StaticCastRule {
        StaticCastRule {
            kind: self.kind,
            player_scope: self.player_scope,
            spell_queries: self.spell_queries.clone(),
            condition: self.condition,
            origin_zones: self.origin_zones.clone(),
            maximum_per_turn: self.maximum_per_turn,
            chosen_name: self.chosen_name,
            affects_abilities: self.affects_abilities,
            required_enchant_spec: self.required_enchant_spec.clone(),
            player_restriction: self.player_restriction,
            linked_exile_names,
            source,
            source_controller,
            source_tapped,
            source_chosen_name,
            source_attached_player,
            source_attached_creature,
        }
    }

    /// Validate structural invariants against [`StaticCastRule::validate`].
    pub fn validate(&self) -> Result<(), CastRuleError> {
        self.bind(
            ObjectRef {
                id: ObjectId(0),
                incarnation: 0,
            },
            SeatId(0),
            false,
            String::new(),
            None,
            false,
            BTreeSet::new(),
        )
        .validate()
    }
}

/// One validated static battlefield cast/stack rule bound to its live source.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastRule {
    pub kind: StaticCastRuleKind,
    pub player_scope: StaticCastPlayerScope,
    pub spell_queries: Vec<SpellQuery>,
    pub condition: StaticCastCondition,
    #[serde(default)]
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
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub linked_exile_names: BTreeSet<String>,
    pub source: ObjectRef,
    pub source_controller: SeatId,
    #[serde(default)]
    pub source_tapped: bool,
    #[serde(default)]
    pub source_chosen_name: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_attached_player: Option<SeatId>,
    #[serde(default)]
    pub source_attached_creature: bool,
}

impl StaticCastRule {
    /// Closed structural validation mirroring `StaticCastRuleHandler._validate_cast_prohibition`.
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
            || self.spell_queries != [SpellQuery::nonland()]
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
                | StaticPlayerRestrictionKind::ActorOtherTurn => {
                    StaticCastPlayerScope::AllPlayers
                }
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
                || self.spell_queries != [expected_query]
                || (restriction == StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature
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
                || self.spell_queries != [SpellQuery::instant_or_sorcery_spell()]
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
                || self.spell_queries != [SpellQuery::creature_spell()]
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
                || self.spell_queries != [SpellQuery::noncreature_nonland()]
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
                || self.spell_queries != [SpellQuery::nonland()]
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
                || self.spell_queries != [SpellQuery::creature_spell()]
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
                || self.spell_queries != [SpellQuery::nonland()]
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

    pub fn scope_applies(&self, player: SeatId) -> bool {
        match self.player_scope {
            StaticCastPlayerScope::AllPlayers => true,
            StaticCastPlayerScope::SourceController => player == self.source_controller,
            StaticCastPlayerScope::EnchantedPlayer => Some(player) == self.source_attached_player,
            StaticCastPlayerScope::SourceOpponents => player != self.source_controller,
        }
    }

    pub fn matches_spell(&self, spell: &SpellQueryView) -> bool {
        if self.chosen_name {
            let target = normalize_card_name(&self.source_chosen_name);
            let announced = normalize_card_name(spell.effective_name());
            if target.is_empty() || announced != target {
                return false;
            }
        }
        if let Some(required) = self.required_enchant_spec.as_deref()
            && spell.enchant_spec.as_deref() != Some(required)
        {
            return false;
        }
        self.spell_queries
            .iter()
            .any(|query| query.matches_spell(spell))
    }
}

/// Read-only view of one spell-cast event from the current turn's history.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpellCastHistoryEvent {
    pub actor: SeatId,
    pub object: ObjectRef,
    #[serde(default)]
    pub types: BTreeSet<CardType>,
    #[serde(default)]
    pub mana_value: u32,
}

/// Kind of stack item evaluated by [`stack_uncounterable_query`] / [`split_second_granted_active`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackItemKind {
    Spell,
    SpellCopy,
    Ability,
}

fn default_origin_zone() -> Zone {
    Zone::Hand
}

/// Read-only characteristics view of a prospective spell being cast or queried.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpellQueryView {
    #[serde(default)]
    pub printed_name: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_face_name: Option<String>,
    #[serde(default)]
    pub face_down: bool,
    #[serde(default)]
    pub types: BTreeSet<CardType>,
    #[serde(default)]
    pub subtypes: BTreeSet<String>,
    #[serde(default)]
    pub colors: BTreeSet<ManaColor>,
    #[serde(default)]
    pub legendary: bool,
    #[serde(default = "default_origin_zone")]
    pub origin_zone: Zone,
    #[serde(default)]
    pub base_mana_value: u32,
    #[serde(default)]
    pub mana_value_per_x: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enchant_spec: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub effective_power: Option<i32>,
    #[serde(default)]
    pub alternate_rules_names: BTreeSet<String>,
}

impl Default for SpellQueryView {
    fn default() -> Self {
        Self {
            printed_name: String::new(),
            announced_face_name: None,
            face_down: false,
            types: BTreeSet::new(),
            subtypes: BTreeSet::new(),
            colors: BTreeSet::new(),
            legendary: false,
            origin_zone: Zone::Hand,
            base_mana_value: 0,
            mana_value_per_x: 0,
            enchant_spec: None,
            effective_power: None,
            alternate_rules_names: BTreeSet::new(),
        }
    }
}

impl SpellQueryView {
    /// Face-down spells explicitly have no name; never fall back to `printed_name`.
    pub fn effective_name(&self) -> &str {
        if self.face_down {
            return "";
        }
        self.announced_face_name
            .as_deref()
            .unwrap_or(self.printed_name.as_str())
    }

    /// All normalized names checked by linked-exile card-name prohibitions.
    pub fn normalized_rules_names(&self) -> BTreeSet<String> {
        let mut names = BTreeSet::new();
        let primary = normalize_card_name(self.effective_name());
        if !primary.is_empty() {
            names.insert(primary);
        }
        if !self.face_down {
            for alt in &self.alternate_rules_names {
                let norm = normalize_card_name(alt);
                if !norm.is_empty() {
                    names.insert(norm);
                }
            }
        }
        names
    }

    /// Effective mana value for a chosen X value (face-down has no printed X).
    pub fn mana_value_for_x(&self, x_value: u32) -> u32 {
        if self.face_down {
            return 0;
        }
        self.base_mana_value
            .saturating_add(self.mana_value_per_x.saturating_mul(x_value))
    }
}

/// Read-only view of one stack item for uncounterability / split-second queries.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackItemView {
    pub kind: StackItemKind,
    pub controller: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub object: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spell: Option<SpellQueryView>,
}

/// Pure, read-only world snapshot for static `cast.static.rule` evaluation.
///
/// Constructed by the scheduler / actions layer from live `State` + `Catalog`
/// + `layers::current_characteristics` so this helper stays side-effect-free.
#[derive(Clone, Debug, Default)]
pub struct CastRuleWorld {
    pub rules: Vec<StaticCastRule>,
    pub active_seats: BTreeSet<SeatId>,
    pub active_player: SeatId,
    pub step: Step,
    pub intrinsic_split_second_active: bool,
    pub spell_cast_history: Vec<SpellCastHistoryEvent>,
    pub attacked_players_this_turn: BTreeSet<SeatId>,
    pub sorcery_timing_seats: BTreeSet<SeatId>,
    pub land_counts: BTreeMap<SeatId, u32>,
}

impl CastRuleWorld {
    pub fn has_sorcery_timing(&self, player: SeatId) -> bool {
        self.sorcery_timing_seats.contains(&player)
    }

    pub fn condition_applies(
        &self,
        rule: &StaticCastRule,
        player: Option<SeatId>,
    ) -> bool {
        match rule.condition {
            StaticCastCondition::OutsideSorceryTiming => {
                player.is_some_and(|seat| !self.has_sorcery_timing(seat))
            }
            StaticCastCondition::CasterLandManaValueLimit
            | StaticCastCondition::NoncreatureManaValueAtLeastFour
            | StaticCastCondition::NoncreatureManaCostHasX
            | StaticCastCondition::EvenManaValue
            | StaticCastCondition::OwnCastManaValueAtLeastFive
            | StaticCastCondition::ControlledCreaturePowerAtLeastFive => false,
            StaticCastCondition::Always => true,
            StaticCastCondition::FirstCreatureThisTurn => !self
                .spell_cast_history
                .iter()
                .any(|ev| ev.actor == rule.source_controller && ev.types.contains(&CardType::Creature)),
            StaticCastCondition::Combat => self.step.is_combat(),
            StaticCastCondition::SourceControllerTurn => {
                self.active_player == rule.source_controller
            }
            StaticCastCondition::SourceTapped => rule.source_tapped,
            StaticCastCondition::PlayerAttackedWithCreatureThisTurn => {
                player.is_some_and(|seat| self.attacked_players_this_turn.contains(&seat))
            }
            StaticCastCondition::OpponentEndStep => {
                self.step == Step::End && self.active_player != rule.source_controller
            }
            StaticCastCondition::OpponentCastSpellThisTurn => self
                .spell_cast_history
                .iter()
                .any(|ev| self.active_seats.contains(&ev.actor) && ev.actor != rule.source_controller),
        }
    }

    pub fn sorted_rules(&self) -> Vec<&StaticCastRule> {
        let mut refs: Vec<&StaticCastRule> = self.rules.iter().collect();
        refs.sort_by_key(|rule| (rule.kind, rule.source));
        refs
    }
}

/// Normalize a card name for chosen-name and linked-exile comparisons:
/// trims ends, collapses internal whitespace to single spaces, and lowercases.
pub fn normalize_card_name(name: &str) -> String {
    name.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

/// Evaluates `rule.cast.timing.fixed-query.v1` (`cast_timing_query`).
/// Returns `true` when at least one active timing permission grants instant-speed casting.
pub fn cast_timing_query(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
) -> bool {
    world.sorted_rules().into_iter().any(|rule| {
        rule.kind == StaticCastRuleKind::TimingPermission
            && rule.scope_applies(caster)
            && world.condition_applies(rule, Some(caster))
            && rule.matches_spell(spell)
    })
}

/// Returns the total generic mana reduction granted by active
/// `static-first-creature-flash-and-reduction-v1` rules for `caster` casting `spell`.
pub fn first_creature_generic_cost_reduction(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
) -> u32 {
    if !spell.types.contains(&CardType::Creature) {
        return 0;
    }
    world
        .sorted_rules()
        .into_iter()
        .filter(|rule| {
            rule.kind == StaticCastRuleKind::TimingPermission
                && rule.condition == StaticCastCondition::FirstCreatureThisTurn
                && rule.scope_applies(caster)
                && world.condition_applies(rule, Some(caster))
                && rule.matches_spell(spell)
        })
        .map(|_| FIRST_CREATURE_GENERIC_REDUCTION)
        .sum()
}

/// Computes the maximum legal X value under mana-value cast prohibition rules.
/// Returns `None` when unbounded, or `Some(-1)` when the spell is forbidden for all X >= 0.
pub fn static_cast_maximum_x(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
) -> Option<i32> {
    let conditions: BTreeSet<StaticCastCondition> = world
        .rules
        .iter()
        .filter(|rule| {
            rule.kind == StaticCastRuleKind::CastProhibition
                && rule.condition.is_mana_value_condition()
                && rule.scope_applies(caster)
                && rule.matches_spell(spell)
        })
        .map(|rule| rule.condition)
        .collect();
    if conditions.is_empty() {
        return None;
    }
    let base = if spell.face_down {
        0
    } else {
        spell.base_mana_value
    };
    let per_x = if spell.face_down {
        0
    } else {
        spell.mana_value_per_x
    };
    if per_x > 0 && conditions.contains(&StaticCastCondition::NoncreatureManaCostHasX) {
        return Some(-1);
    }
    let mut maxima: Vec<u32> = Vec::new();
    if conditions.contains(&StaticCastCondition::NoncreatureManaValueAtLeastFour) {
        maxima.push(3);
    }
    if conditions.contains(&StaticCastCondition::CasterLandManaValueLimit) {
        let Some(&land_count) = world.land_counts.get(&caster) else {
            return Some(-1);
        };
        maxima.push(land_count);
    }
    let min_max = maxima.into_iter().min()?;
    if base > min_max {
        return Some(-1);
    }
    let remaining = min_max - base;
    if per_x == 0 {
        None
    } else {
        i32::try_from(remaining / per_x).ok().or(Some(i32::MAX))
    }
}

/// Returns `(even_x_allowed, odd_x_allowed)` when an `EvenManaValue` opponent prohibition applies.
pub fn opponent_cast_x_permissions(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
) -> Option<(bool, bool)> {
    let active = world.rules.iter().any(|rule| {
        rule.kind == StaticCastRuleKind::CastProhibition
            && rule.condition == StaticCastCondition::EvenManaValue
            && rule.scope_applies(caster)
            && rule.matches_spell(spell)
    });
    if !active {
        return None;
    }
    if spell.face_down {
        return Some((false, false));
    }
    let even_ok = spell.mana_value_for_x(0) % 2 != 0;
    let odd_ok = spell.mana_value_for_x(1) % 2 != 0;
    Some((even_ok, odd_ok))
}

/// Evaluates `rule.cast.limit.once-per-turn.v1` (`cast_limit_once_per_turn`).
/// Returns `true` when `caster` is blocked from casting `spell` by a once-per-turn cast limit.
pub fn cast_limit_once_per_turn(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
) -> bool {
    world.sorted_rules().into_iter().any(|rule| {
        if rule.kind != StaticCastRuleKind::CastLimit
            || !rule.scope_applies(caster)
            || !world.condition_applies(rule, Some(caster))
        {
            return false;
        }
        if let Some(restriction) = rule.player_restriction
            && !restriction.applies(
                caster,
                world.active_player,
                rule.source_controller,
                rule.source_attached_creature,
            )
        {
            return false;
        }
        if !rule.matches_spell(spell) {
            return false;
        }
        let prior_casts = world
            .spell_cast_history
            .iter()
            .filter(|ev| {
                ev.actor == caster
                    && rule
                        .spell_queries
                        .iter()
                        .any(|query| query.matches_history(ev))
            })
            .count();
        prior_casts >= 1
    })
}

/// Evaluates `rule.cast.prohibition.fixed-public.v1` (incl. chosen card name, linked exile
/// names, origin zones, player restrictions, mana-value caps, even-MV parity),
/// `rule.cast.limit.once-per-turn.v1`, and active split second.
pub fn cast_prohibition(
    world: &CastRuleWorld,
    caster: SeatId,
    spell: &SpellQueryView,
    x_value: Option<u32>,
    x_unannounced: bool,
) -> Option<CastProhibitionReason> {
    if world.intrinsic_split_second_active {
        return Some(CastProhibitionReason::SplitSecond);
    }

    if let Some((even_ok, odd_ok)) = opponent_cast_x_permissions(world, caster, spell) {
        let allowed = if x_unannounced {
            even_ok || odd_ok
        } else if x_value.unwrap_or(0) % 2 == 0 {
            even_ok
        } else {
            odd_ok
        };
        if !allowed {
            return Some(CastProhibitionReason::StaticCastProhibition);
        }
    }

    if let Some(max_x) = static_cast_maximum_x(world, caster, spell) {
        let chosen_x = i32::try_from(x_value.unwrap_or(0)).unwrap_or(i32::MAX);
        if chosen_x > max_x {
            return Some(CastProhibitionReason::StaticCastProhibition);
        }
    }

    for rule in world.sorted_rules() {
        if !matches!(
            rule.kind,
            StaticCastRuleKind::CastProhibition | StaticCastRuleKind::CastLimit
        ) || !rule.scope_applies(caster)
            || !world.condition_applies(rule, Some(caster))
        {
            continue;
        }
        if let Some(restriction) = rule.player_restriction {
            if !restriction.applies(
                caster,
                world.active_player,
                rule.source_controller,
                rule.source_attached_creature,
            ) {
                continue;
            }
            if restriction == StaticPlayerRestrictionKind::OpponentNonhand
                && spell.origin_zone == Zone::Hand
            {
                continue;
            }
        }
        if !rule.matches_spell(spell) {
            continue;
        }
        if !rule.linked_exile_names.is_empty() {
            let spell_names = spell.normalized_rules_names();
            let linked_match = rule
                .linked_exile_names
                .iter()
                .map(|name| normalize_card_name(name))
                .any(|name| spell_names.contains(&name));
            if !linked_match {
                continue;
            }
        }
        if !rule.origin_zones.is_empty()
            && !rule
                .origin_zones
                .iter()
                .any(|origin| origin.matches_zone(spell.origin_zone))
        {
            continue;
        }
        if rule.kind == StaticCastRuleKind::CastLimit {
            let prior_casts = world
                .spell_cast_history
                .iter()
                .filter(|ev| {
                    ev.actor == caster
                        && rule
                            .spell_queries
                            .iter()
                            .any(|query| query.matches_history(ev))
                })
                .count();
            if prior_casts < 1 {
                continue;
            }
            return Some(CastProhibitionReason::StaticCastLimit);
        }
        return Some(CastProhibitionReason::StaticCastProhibition);
    }

    None
}

/// Evaluates `rule.stack.uncounterable.fixed-query.v1` (`stack_uncounterable_query`).
pub fn stack_uncounterable_query(world: &CastRuleWorld, item: &StackItemView) -> bool {
    if item.kind == StackItemKind::Spell
        && let Some(object) = item.object
    {
        let protected_controllers: BTreeSet<SeatId> = world
            .rules
            .iter()
            .filter(|rule| {
                rule.kind == StaticCastRuleKind::Uncounterable
                    && rule.condition == StaticCastCondition::OwnCastManaValueAtLeastFive
            })
            .map(|rule| rule.source_controller)
            .collect();
        if !protected_controllers.is_empty()
            && world.spell_cast_history.iter().any(|ev| {
                protected_controllers.contains(&ev.actor)
                    && ev.object == object
                    && ev.mana_value >= 5
            })
        {
            return true;
        }
    }

    let matching_rules: Vec<&StaticCastRule> = world
        .sorted_rules()
        .into_iter()
        .filter(|rule| {
            rule.kind == StaticCastRuleKind::Uncounterable
                && rule.condition != StaticCastCondition::OwnCastManaValueAtLeastFive
                && rule.scope_applies(item.controller)
                && (rule.condition == StaticCastCondition::ControlledCreaturePowerAtLeastFive
                    || world.condition_applies(rule, None))
        })
        .collect();
    if matching_rules.is_empty() {
        return false;
    }

    if !matches!(item.kind, StackItemKind::Spell | StackItemKind::SpellCopy) {
        return matching_rules.iter().any(|rule| rule.affects_abilities);
    }

    let Some(spell) = item.spell.as_ref() else {
        return false;
    };
    matching_rules.iter().any(|rule| {
        rule.matches_spell(spell)
            && (rule.condition != StaticCastCondition::ControlledCreaturePowerAtLeastFive
                || spell.effective_power.is_some_and(|power| power >= 5))
    })
}

/// Evaluates `rule.stack.controller-spell-split-second.v1` against current stack items.
pub fn split_second_granted_active(
    world: &CastRuleWorld,
    stack_items: &[StackItemView],
) -> bool {
    if world.intrinsic_split_second_active {
        return true;
    }
    let grants: Vec<&StaticCastRule> = world
        .rules
        .iter()
        .filter(|rule| rule.kind == StaticCastRuleKind::SplitSecond)
        .collect();
    if grants.is_empty() {
        return false;
    }
    stack_items.iter().any(|item| {
        matches!(item.kind, StackItemKind::Spell | StackItemKind::SpellCopy)
            && item.spell.as_ref().is_some_and(|spell| {
                grants
                    .iter()
                    .any(|rule| rule.scope_applies(item.controller) && rule.matches_spell(spell))
            })
    })
}

fn execute_bound_cast_prohibition(
    state: &mut crate::game::state::State, catalog: &crate::game::artifacts::Catalog,
    entry: &crate::game::scheduler::StackEntry,
    grant: &crate::game::artifacts::instruction::CastPermissionGrant,
) -> Result<super::EffectProgress, crate::game::wire::Error> {
    use crate::game::artifacts::{RecipientRef, instruction::CastPermissionGrant};
    use crate::game::wire::Target;
    if state.turn_sequence() == 0 {
        return Err(super::invalid_state("temporary cast prohibition requires an active turn"));
    }
    let (player, creatures) = match grant {
        CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { creature_only } =>
            (match super::bindings::current_bound_target(state, entry, 0)? {
                Some(Target::Player { seat }) => Some(seat),
                None => None,
                _ => return Err(super::invalid_state("cast prohibition lost its announced player")),
            }, *creature_only),
        CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn =>
            (super::bindings::declared_attack_defending_player(state, entry)?, false),
        CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn =>
            (super::batch::bound_player(state, catalog, entry, &RecipientRef::TargetController { slot: 0 })?, false),
        _ => return Err(super::invalid_state("unsupported bound casting prohibition")),
    };
    let Some(player) = player.filter(|seat| state.player(*seat).is_ok_and(|candidate| candidate.in_game))
        else { return Ok(super::completed(false)); };
    if creatures {
        state.engage_creature_cast_lock_this_turn(player);
    } else {
        state.engage_spell_cast_lock_this_turn(player);
    }
    Ok(super::completed(true))
}

/// Execute non-zone-change `Operation::GrantCastPermission` variants.
///
/// `LinkedSubtypeDeathCast { phase: Exile }` runs through the ordinary
/// `start_zone_change` / `finish_zone_change` pipeline in `effects.rs`.
pub(crate) fn execute_grant_cast_permission(
    state: &mut crate::game::state::State,
    catalog: &crate::game::artifacts::Catalog,
    entry: &crate::game::scheduler::StackEntry,
    grant: &crate::game::artifacts::instruction::CastPermissionGrant,
) -> Result<super::EffectProgress, crate::game::wire::Error> {
    use crate::game::artifacts::instruction::{
        CastPermissionGrant, LinkedDeathCastPhase, TemporaryCastTimingScope,
    };
    use crate::game::wire::Target;

    if catalog.schema_version() < 6 {
        return Err(super::invalid_state(
            "grant_cast_permission requires artifact schema 6",
        ));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(super::completed(false));
    }
    match grant {
        CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { .. }
        | CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn
        | CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn =>
            execute_bound_cast_prohibition(state, catalog, entry, grant),
        CastPermissionGrant::ProhibitOpponentSpellsThisTurn
        | CastPermissionGrant::ProhibitOpponentNoncreatureSpellsThisTurn
        | CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn => {
            if state.turn_sequence() == 0 {
                return Err(super::invalid_state("temporary casting prohibition requires an active turn"));
            }
            let everyone = matches!(grant, CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn);
            let any_spell = matches!(grant, CastPermissionGrant::ProhibitOpponentSpellsThisTurn);
            let players: Vec<_> = state.players().iter()
                .filter(|p| p.in_game && (everyone || p.id != actor))
                .map(|p| p.id)
                .collect();
            for player in players {
                if any_spell {
                    state.engage_spell_cast_lock_this_turn(player);
                } else {
                    state.engage_noncreature_cast_lock_this_turn(player);
                }
            }
            Ok(super::completed(true))
        }
        CastPermissionGrant::TemporaryTiming {
            scope,
            until_controller_next_turn,
        } => {
            let chosen_subtype = if *scope == TemporaryCastTimingScope::NextChosenType {
                let Some(source) = entry.object.source else {
                    return Ok(super::completed(true));
                };
                let Some(chosen) = state.chosen_creature_type(source).map(str::to_owned) else {
                    return Ok(super::completed(true));
                };
                Some(chosen)
            } else {
                None
            };
            state
                .grant_temporary_cast_timing(
                    actor,
                    *scope,
                    chosen_subtype,
                    *until_controller_next_turn,
                )
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::OwnedGraveyardTurnWithExile => {
            state.grant_graveyard_play_with_exile(actor)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::OwnedGraveyardCastTurnWithExile => {
            state.grant_graveyard_cast_with_exile(actor)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards => {
            let changed = state.grant_current_legendary_graveyard_cards(catalog, actor)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(changed))
        }
        CastPermissionGrant::OneOwnedGraveyardCreature => {
            let Some(source) = entry.object.source else {
                return Ok(super::completed(false));
            };
            state
                .grant_one_owned_graveyard_creature_cast(actor, source)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::GrantOwnGraveyardFlashback { target } => {
            let chosen = if let Some(slot) = target {
                let Some(Target::Object { object }) =
                    super::bindings::current_bound_target(state, entry, usize::from(*slot))?
                else { return Ok(super::completed(false)); };
                Some(object)
            } else { None };
            crate::game::actions::graveyard_flashback::publish(state, catalog, entry, chosen)
                .map(super::completed)
        }
        CastPermissionGrant::OwnedGraveyardCard { target, types_any } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Ok(super::completed(false));
            };
            let Ok(card) = state.object(*object) else {
                return Ok(super::completed(false));
            };
            if card.zone != Zone::Graveyard || card.owner != actor || card.face_down {
                return Ok(super::completed(false));
            }
            let Some(card_def) = catalog.card(&card.definition) else {
                return Ok(super::completed(false));
            };
            if !types_any.iter().any(|&ty| card_def.has_type(ty)) {
                return Ok(super::completed(false));
            }
            state
                .grant_resolution_graveyard_cast(
                    actor, *object, false, false, false, false, false, true,
                )
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::LibraryTopLifePlayTurn => {
            let Some(source) = entry.object.source else {
                return Ok(super::completed(false));
            };
            state
                .grant_library_top_life_play_turn(actor, source)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::LinkedSubtypeDeathCast {
            phase: LinkedDeathCastPhase::Grant,
            ..
        } => {
            let Some(source) = entry.object.source else {
                return Ok(super::completed(false));
            };
            state
                .grant_linked_exile_creature_cast(actor, source)
                .map_err(|error| super::effect_error(entry, error))?;
            Ok(super::completed(true))
        }
        CastPermissionGrant::LinkedSubtypeDeathCast {
            phase: LinkedDeathCastPhase::Exile,
            ..
        } => Err(super::invalid_state(
            "linked subtype death exile must execute via start_zone_change",
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn base_rule(kind: StaticCastRuleKind) -> StaticCastRule {
        StaticCastRule {
            kind,
            player_scope: StaticCastPlayerScope::SourceController,
            spell_queries: vec![SpellQuery::nonland()],
            condition: StaticCastCondition::Always,
            origin_zones: BTreeSet::new(),
            maximum_per_turn: (kind == StaticCastRuleKind::CastLimit).then_some(1),
            chosen_name: false,
            affects_abilities: false,
            required_enchant_spec: None,
            player_restriction: None,
            linked_exile_names: BTreeSet::new(),
            source: obj(100),
            source_controller: ALICE,
            source_tapped: false,
            source_chosen_name: String::new(),
            source_attached_player: None,
            source_attached_creature: false,
        }
    }

    fn spell_with_types(name: &str, types: &[CardType]) -> SpellQueryView {
        SpellQueryView {
            printed_name: name.to_owned(),
            types: types.iter().copied().collect(),
            origin_zone: Zone::Hand,
            ..SpellQueryView::default()
        }
    }

    fn world_with(rules: Vec<StaticCastRule>) -> CastRuleWorld {
        let mut active_seats = BTreeSet::new();
        active_seats.insert(ALICE);
        active_seats.insert(BOB);
        CastRuleWorld {
            rules,
            active_seats,
            active_player: ALICE,
            step: Step::PrecombatMain,
            ..CastRuleWorld::default()
        }
    }

    #[test]
    fn validation_enforces_closed_rule_invariants() {
        let mut rule = base_rule(StaticCastRuleKind::TimingPermission);
        assert!(rule.validate().is_ok());

        rule.spell_queries = vec![SpellQuery::default()];
        assert!(rule.validate().is_err());

        let mut limit = base_rule(StaticCastRuleKind::CastLimit);
        limit.maximum_per_turn = None;
        assert!(limit.validate().is_err());
        limit.maximum_per_turn = Some(2);
        assert!(limit.validate().is_err());
        limit.maximum_per_turn = Some(1);
        assert!(limit.validate().is_ok());

        let mut chosen = base_rule(StaticCastRuleKind::TimingPermission);
        chosen.chosen_name = true;
        assert!(chosen.validate().is_err());

        let mut split = base_rule(StaticCastRuleKind::SplitSecond);
        split.spell_queries = vec![SpellQuery::instant_or_sorcery_spell()];
        assert!(split.validate().is_ok());
        split.player_scope = StaticCastPlayerScope::AllPlayers;
        assert!(split.validate().is_err());

        let mut nonart = base_rule(StaticCastRuleKind::CastLimit);
        nonart.player_scope = StaticCastPlayerScope::AllPlayers;
        nonart.spell_queries = vec![SpellQuery::nonartifact_nonland()];
        nonart.player_restriction = Some(StaticPlayerRestrictionKind::NonartifactLimit);
        assert!(nonart.validate().is_ok());
    }

    #[test]
    fn cast_timing_query_handles_conditions_and_first_creature_reduction() {
        let mut end_step_rule = base_rule(StaticCastRuleKind::TimingPermission);
        end_step_rule.condition = StaticCastCondition::OpponentEndStep;
        end_step_rule.spell_queries = vec![SpellQuery::creature_spell()];

        let mut first_creature = base_rule(StaticCastRuleKind::TimingPermission);
        first_creature.condition = StaticCastCondition::FirstCreatureThisTurn;
        first_creature.spell_queries = vec![SpellQuery::creature_spell()];

        let creature = spell_with_types("Grizzly Bears", &[CardType::Creature]);
        let sorcery = spell_with_types("Divination", &[CardType::Sorcery]);

        let mut world = world_with(vec![end_step_rule]);
        assert!(!cast_timing_query(&world, ALICE, &creature));
        world.active_player = BOB;
        world.step = Step::End;
        assert!(cast_timing_query(&world, ALICE, &creature));
        assert!(!cast_timing_query(&world, BOB, &creature));
        assert!(!cast_timing_query(&world, ALICE, &sorcery));

        let mut fc_world = world_with(vec![first_creature]);
        assert!(cast_timing_query(&fc_world, ALICE, &creature));
        assert_eq!(first_creature_generic_cost_reduction(&fc_world, ALICE, &creature), 2);
        fc_world.spell_cast_history.push(SpellCastHistoryEvent {
            actor: ALICE,
            object: obj(20),
            types: [CardType::Creature].into_iter().collect(),
            mana_value: 2,
        });
        assert!(!cast_timing_query(&fc_world, ALICE, &creature));
        assert_eq!(first_creature_generic_cost_reduction(&fc_world, ALICE, &creature), 0);
    }

    #[test]
    fn cast_timing_query_checks_required_enchant_spec() {
        let mut rule = base_rule(StaticCastRuleKind::TimingPermission);
        rule.required_enchant_spec = Some("creature".to_owned());
        let world = world_with(vec![rule]);

        let mut aura_creature = spell_with_types("Rancor", &[CardType::Enchantment]);
        aura_creature.enchant_spec = Some("creature".to_owned());
        let mut aura_land = spell_with_types("Utopia Sprawl", &[CardType::Enchantment]);
        aura_land.enchant_spec = Some("forest".to_owned());

        assert!(cast_timing_query(&world, ALICE, &aura_creature));
        assert!(!cast_timing_query(&world, ALICE, &aura_land));
    }

    #[test]
    fn cast_prohibition_matches_chosen_card_name_and_respects_face_down() {
        let mut nevermore = base_rule(StaticCastRuleKind::CastProhibition);
        nevermore.player_scope = StaticCastPlayerScope::AllPlayers;
        nevermore.chosen_name = true;
        nevermore.source_chosen_name = "  Lightning   Bolt ".to_owned();
        let world = world_with(vec![nevermore]);

        let bolt = spell_with_types("lightning bolt", &[CardType::Instant]);
        let shock = spell_with_types("Shock", &[CardType::Instant]);
        let mut face_down_bolt = bolt.clone();
        face_down_bolt.face_down = true;

        assert_eq!(
            cast_prohibition(&world, BOB, &bolt, None, false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
        assert_eq!(cast_prohibition(&world, BOB, &shock, None, false), None);
        assert_eq!(
            cast_prohibition(&world, BOB, &face_down_bolt, None, false),
            None
        );
    }

    #[test]
    fn cast_prohibition_checks_origin_zones_sorcery_timing_and_linked_exile() {
        let mut gy_lock = base_rule(StaticCastRuleKind::CastProhibition);
        gy_lock.player_scope = StaticCastPlayerScope::SourceOpponents;
        gy_lock.origin_zones.insert(StaticCastOriginZone::Graveyard);

        let mut teferi = base_rule(StaticCastRuleKind::CastProhibition);
        teferi.player_scope = StaticCastPlayerScope::SourceOpponents;
        teferi.condition = StaticCastCondition::OutsideSorceryTiming;

        let mut circu = base_rule(StaticCastRuleKind::CastProhibition);
        circu.player_scope = StaticCastPlayerScope::SourceOpponents;
        circu.linked_exile_names.insert("Counterspell".to_owned());

        let mut world = world_with(vec![gy_lock, teferi, circu]);
        world.sorcery_timing_seats.insert(BOB);

        let mut from_gy = spell_with_types("Faithless Looting", &[CardType::Sorcery]);
        from_gy.origin_zone = Zone::Graveyard;
        let from_hand = spell_with_types("Faithless Looting", &[CardType::Sorcery]);
        let linked = spell_with_types("counterspell", &[CardType::Instant]);

        assert_eq!(
            cast_prohibition(&world, BOB, &from_gy, None, false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
        assert_eq!(cast_prohibition(&world, BOB, &from_hand, None, false), None);
        assert_eq!(
            cast_prohibition(&world, BOB, &linked, None, false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
        assert_eq!(
            cast_prohibition(&world, ALICE, &linked, None, false),
            None
        );

        world.sorcery_timing_seats.clear();
        assert_eq!(
            cast_prohibition(&world, BOB, &from_hand, None, false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
    }

    #[test]
    fn cast_prohibition_checks_even_mana_value_and_maximum_x() {
        let mut even_rule = base_rule(StaticCastRuleKind::CastProhibition);
        even_rule.player_scope = StaticCastPlayerScope::SourceOpponents;
        even_rule.condition = StaticCastCondition::EvenManaValue;

        let mut land_limit = base_rule(StaticCastRuleKind::CastProhibition);
        land_limit.player_scope = StaticCastPlayerScope::SourceOpponents;
        land_limit.condition = StaticCastCondition::CasterLandManaValueLimit;
        land_limit.spell_queries = vec![SpellQuery::noncreature_nonland()];

        let mut world = world_with(vec![even_rule, land_limit]);
        world.land_counts.insert(BOB, 3);

        let mut fireball = spell_with_types("Fireball", &[CardType::Sorcery]);
        fireball.base_mana_value = 1;
        fireball.mana_value_per_x = 1;

        assert_eq!(opponent_cast_x_permissions(&world, BOB, &fireball), Some((true, false)));
        assert_eq!(static_cast_maximum_x(&world, BOB, &fireball), Some(2));
        assert_eq!(cast_prohibition(&world, BOB, &fireball, Some(0), false), None);
        assert_eq!(
            cast_prohibition(&world, BOB, &fireball, Some(1), false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
        assert_eq!(cast_prohibition(&world, BOB, &fireball, Some(2), false), None);
        assert_eq!(
            cast_prohibition(&world, BOB, &fireball, Some(4), false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
        assert_eq!(cast_prohibition(&world, BOB, &fireball, None, true), None);
    }

    #[test]
    fn cast_prohibition_checks_player_restriction_nonhand() {
        let mut rule = base_rule(StaticCastRuleKind::CastProhibition);
        rule.player_scope = StaticCastPlayerScope::SourceOpponents;
        rule.player_restriction = Some(StaticPlayerRestrictionKind::OpponentNonhand);
        let world = world_with(vec![rule]);

        let hand_spell = spell_with_types("Opt", &[CardType::Instant]);
        let mut exile_spell = hand_spell.clone();
        exile_spell.origin_zone = Zone::Exile;

        assert_eq!(cast_prohibition(&world, BOB, &hand_spell, None, false), None);
        assert_eq!(
            cast_prohibition(&world, BOB, &exile_spell, None, false),
            Some(CastProhibitionReason::StaticCastProhibition)
        );
    }

    #[test]
    fn cast_limit_once_per_turn_enforces_scope_and_nonartifact_limit() {
        let mut rule_of_law = base_rule(StaticCastRuleKind::CastLimit);
        rule_of_law.player_scope = StaticCastPlayerScope::EnchantedPlayer;
        rule_of_law.source_attached_player = Some(BOB);

        let mut nonart = base_rule(StaticCastRuleKind::CastLimit);
        nonart.player_scope = StaticCastPlayerScope::AllPlayers;
        nonart.spell_queries = vec![SpellQuery::nonartifact_nonland()];
        nonart.player_restriction = Some(StaticPlayerRestrictionKind::NonartifactLimit);

        let mut world = world_with(vec![rule_of_law, nonart]);
        let artifact = spell_with_types("Sol Ring", &[CardType::Artifact]);
        let instant = spell_with_types("Brainstorm", &[CardType::Instant]);

        assert!(!cast_limit_once_per_turn(&world, ALICE, &instant));
        world.spell_cast_history.push(SpellCastHistoryEvent {
            actor: ALICE,
            object: obj(50),
            types: [CardType::Artifact].into_iter().collect(),
            mana_value: 1,
        });
        assert!(!cast_limit_once_per_turn(&world, ALICE, &instant));

        world.spell_cast_history.push(SpellCastHistoryEvent {
            actor: ALICE,
            object: obj(51),
            types: [CardType::Instant].into_iter().collect(),
            mana_value: 1,
        });
        assert!(cast_limit_once_per_turn(&world, ALICE, &instant));
        assert!(!cast_limit_once_per_turn(&world, ALICE, &artifact));
        assert_eq!(
            cast_prohibition(&world, ALICE, &instant, None, false),
            Some(CastProhibitionReason::StaticCastLimit)
        );
    }

    #[test]
    fn stack_uncounterable_query_covers_spells_abilities_mv5_and_power5() {
        let mut all_spells_abilities = base_rule(StaticCastRuleKind::Uncounterable);
        all_spells_abilities.affects_abilities = true;

        let mut mv5 = base_rule(StaticCastRuleKind::Uncounterable);
        mv5.player_scope = StaticCastPlayerScope::SourceController;
        mv5.condition = StaticCastCondition::OwnCastManaValueAtLeastFive;

        let mut pow5 = base_rule(StaticCastRuleKind::Uncounterable);
        pow5.player_scope = StaticCastPlayerScope::SourceController;
        pow5.condition = StaticCastCondition::ControlledCreaturePowerAtLeastFive;
        pow5.spell_queries = vec![SpellQuery::creature_spell()];

        let mut world = world_with(vec![all_spells_abilities]);
        let ability_item = StackItemView {
            kind: StackItemKind::Ability,
            controller: ALICE,
            object: None,
            spell: None,
        };
        assert!(stack_uncounterable_query(&world, &ability_item));
        assert!(!stack_uncounterable_query(
            &world,
            &StackItemView {
                controller: BOB,
                ..ability_item.clone()
            }
        ));

        world.rules = vec![mv5];
        world.spell_cast_history.push(SpellCastHistoryEvent {
            actor: ALICE,
            object: obj(77),
            types: [CardType::Sorcery].into_iter().collect(),
            mana_value: 5,
        });
        let mv5_spell = StackItemView {
            kind: StackItemKind::Spell,
            controller: ALICE,
            object: Some(obj(77)),
            spell: Some(spell_with_types("Time Stretch", &[CardType::Sorcery])),
        };
        assert!(stack_uncounterable_query(&world, &mv5_spell));

        world.rules = vec![pow5];
        let mut big = spell_with_types("Colossal Dreadmaw", &[CardType::Creature]);
        big.effective_power = Some(6);
        let mut small = spell_with_types("Elvish Mystic", &[CardType::Creature]);
        small.effective_power = Some(1);
        assert!(stack_uncounterable_query(
            &world,
            &StackItemView {
                kind: StackItemKind::Spell,
                controller: ALICE,
                object: Some(obj(78)),
                spell: Some(big),
            }
        ));
        assert!(!stack_uncounterable_query(
            &world,
            &StackItemView {
                kind: StackItemKind::Spell,
                controller: ALICE,
                object: Some(obj(79)),
                spell: Some(small),
            }
        ));
    }

    #[test]
    fn split_second_granted_active_matches_controller_instant_or_sorcery() {
        let mut grant = base_rule(StaticCastRuleKind::SplitSecond);
        grant.spell_queries = vec![SpellQuery::instant_or_sorcery_spell()];
        let world = world_with(vec![grant]);

        let instant = StackItemView {
            kind: StackItemKind::Spell,
            controller: ALICE,
            object: Some(obj(90)),
            spell: Some(spell_with_types("Opt", &[CardType::Instant])),
        };
        let opp_instant = StackItemView {
            controller: BOB,
            ..instant.clone()
        };
        let creature = StackItemView {
            kind: StackItemKind::Spell,
            controller: ALICE,
            object: Some(obj(91)),
            spell: Some(spell_with_types("Bear", &[CardType::Creature])),
        };

        assert!(split_second_granted_active(&world, &[instant]));
        assert!(!split_second_granted_active(&world, &[opp_instant]));
        assert!(!split_second_granted_active(&world, &[creature]));

        let instant_copy = StackItemView {
            kind: StackItemKind::SpellCopy,
            controller: ALICE,
            object: None,
            spell: Some(spell_with_types("Opt", &[CardType::Instant])),
        };
        assert!(split_second_granted_active(&world, &[instant_copy]));

        let mut intrinsic_world = world_with(vec![]);
        intrinsic_world.intrinsic_split_second_active = true;
        assert!(split_second_granted_active(&intrinsic_world, &[]));
    }

    #[test]
    fn validation_rejects_linked_exile_on_closed_subfamilies_and_blank_names() {
        let mut timing_linked = base_rule(StaticCastRuleKind::TimingPermission);
        timing_linked.linked_exile_names.insert("Opt".to_owned());
        assert!(timing_linked.validate().is_err());

        let mut blank_linked = base_rule(StaticCastRuleKind::CastProhibition);
        blank_linked.linked_exile_names.insert("   ".to_owned());
        assert!(blank_linked.validate().is_err());

        let mut even_linked = base_rule(StaticCastRuleKind::CastProhibition);
        even_linked.player_scope = StaticCastPlayerScope::SourceOpponents;
        even_linked.condition = StaticCastCondition::EvenManaValue;
        assert!(even_linked.validate().is_ok());
        even_linked.linked_exile_names.insert("Opt".to_owned());
        assert!(even_linked.validate().is_err());

        let mut teferi_linked = base_rule(StaticCastRuleKind::CastProhibition);
        teferi_linked.player_scope = StaticCastPlayerScope::SourceOpponents;
        teferi_linked.condition = StaticCastCondition::OutsideSorceryTiming;
        assert!(teferi_linked.validate().is_ok());
        teferi_linked.linked_exile_names.insert("Opt".to_owned());
        assert!(teferi_linked.validate().is_err());

        let mut dup_queries = base_rule(StaticCastRuleKind::TimingPermission);
        dup_queries.spell_queries = vec![SpellQuery::nonland(), SpellQuery::nonland()];
        assert!(dup_queries.validate().is_err());

        let mut enchant_on_prohibition = base_rule(StaticCastRuleKind::CastProhibition);
        enchant_on_prohibition.required_enchant_spec = Some("creature".to_owned());
        assert!(enchant_on_prohibition.validate().is_err());

        let mut abilities_on_timing = base_rule(StaticCastRuleKind::TimingPermission);
        abilities_on_timing.affects_abilities = true;
        assert!(abilities_on_timing.validate().is_err());

        let mut mv5_ok = base_rule(StaticCastRuleKind::Uncounterable);
        mv5_ok.condition = StaticCastCondition::OwnCastManaValueAtLeastFive;
        assert!(mv5_ok.validate().is_ok());
        mv5_ok.affects_abilities = true;
        assert!(mv5_ok.validate().is_err());

        let mut pow5_ok = base_rule(StaticCastRuleKind::Uncounterable);
        pow5_ok.condition = StaticCastCondition::ControlledCreaturePowerAtLeastFive;
        pow5_ok.spell_queries = vec![SpellQuery::creature_spell()];
        assert!(pow5_ok.validate().is_ok());
        pow5_ok.spell_queries = vec![SpellQuery::nonland()];
        assert!(pow5_ok.validate().is_err());
    }

    #[test]
    fn mana_value_x_and_face_down_edge_cases() {
        let mut no_x_rule = base_rule(StaticCastRuleKind::CastProhibition);
        no_x_rule.player_scope = StaticCastPlayerScope::AllPlayers;
        no_x_rule.condition = StaticCastCondition::NoncreatureManaCostHasX;
        no_x_rule.spell_queries = vec![SpellQuery::noncreature_nonland()];
        assert!(no_x_rule.validate().is_ok());

        let mut mv4_rule = base_rule(StaticCastRuleKind::CastProhibition);
        mv4_rule.player_scope = StaticCastPlayerScope::AllPlayers;
        mv4_rule.condition = StaticCastCondition::NoncreatureManaValueAtLeastFour;
        mv4_rule.spell_queries = vec![SpellQuery::noncreature_nonland()];
        assert!(mv4_rule.validate().is_ok());

        let mut land_rule = base_rule(StaticCastRuleKind::CastProhibition);
        land_rule.player_scope = StaticCastPlayerScope::SourceOpponents;
        land_rule.condition = StaticCastCondition::CasterLandManaValueLimit;
        land_rule.spell_queries = vec![SpellQuery::noncreature_nonland()];
        assert!(land_rule.validate().is_ok());

        let mut x_spell = spell_with_types("Banefire", &[CardType::Sorcery]);
        x_spell.base_mana_value = 1;
        x_spell.mana_value_per_x = 1;
        let non_x_spell = spell_with_types("Opt", &[CardType::Instant]);

        let world_x = world_with(vec![no_x_rule]);
        assert_eq!(static_cast_maximum_x(&world_x, BOB, &x_spell), Some(-1));
        assert_eq!(static_cast_maximum_x(&world_x, BOB, &non_x_spell), None);

        let world_mv4 = world_with(vec![mv4_rule]);
        assert_eq!(static_cast_maximum_x(&world_mv4, BOB, &x_spell), Some(2));
        let mut mv4_spell = spell_with_types("Wrath of God", &[CardType::Sorcery]);
        mv4_spell.base_mana_value = 4;
        assert_eq!(static_cast_maximum_x(&world_mv4, BOB, &mv4_spell), Some(-1));

        let world_missing_lands = world_with(vec![land_rule]);
        assert_eq!(
            static_cast_maximum_x(&world_missing_lands, BOB, &non_x_spell),
            Some(-1)
        );

        let mut even_rule = base_rule(StaticCastRuleKind::CastProhibition);
        even_rule.player_scope = StaticCastPlayerScope::SourceOpponents;
        even_rule.condition = StaticCastCondition::EvenManaValue;
        let world_even = world_with(vec![even_rule]);
        let mut face_down = non_x_spell.clone();
        face_down.face_down = true;
        assert_eq!(
            opponent_cast_x_permissions(&world_even, BOB, &face_down),
            Some((false, false))
        );
    }

    #[test]
    fn serde_round_trip_and_deny_unknown_fields() {
        let rule = base_rule(StaticCastRuleKind::TimingPermission);
        let json = serde_json::to_string(&rule).expect("serialize StaticCastRule");
        let decoded: StaticCastRule =
            serde_json::from_str(&json).expect("deserialize StaticCastRule");
        assert_eq!(decoded, rule);

        let mut bad_val: serde_json::Value =
            serde_json::from_str(&json).expect("parse rule json");
        bad_val["unknown_extra_field"] = serde_json::Value::Bool(true);
        assert!(serde_json::from_value::<StaticCastRule>(bad_val).is_err());

        let query = SpellQuery::instant_or_sorcery_spell();
        let qjson = serde_json::to_string(&query).expect("serialize SpellQuery");
        let qdec: SpellQuery = serde_json::from_str(&qjson).expect("deserialize SpellQuery");
        assert_eq!(qdec, query);
        let mut bad_q: serde_json::Value = serde_json::from_str(&qjson).expect("parse query json");
        bad_q["bogus"] = serde_json::Value::Null;
        assert!(serde_json::from_value::<SpellQuery>(bad_q).is_err());

        // ActorOtherTurn applies iff actor != active_player.
        assert!(!StaticPlayerRestrictionKind::ActorOtherTurn.applies(ALICE, ALICE, ALICE, false));
        assert!(StaticPlayerRestrictionKind::ActorOtherTurn.applies(BOB, ALICE, ALICE, false));
        assert!(StaticPlayerRestrictionKind::ActorOtherTurn.applies(ALICE, BOB, ALICE, false));

        // SpellQuery.colorless matches spell.colors.is_empty().
        let colorless_q = SpellQuery {
            colorless: Some(true),
            ..SpellQuery::default()
        };
        let mut colored_spell = spell_with_types("Bolt", &[CardType::Instant]);
        colored_spell.colors.insert(ManaColor::Red);
        assert!(colorless_q.matches_spell(&spell_with_types("Sol Ring", &[CardType::Artifact])));
        assert!(!colorless_q.matches_spell(&colored_spell));
        let colored_q = SpellQuery {
            colorless: Some(false),
            ..SpellQuery::default()
        };
        assert!(!colored_q.matches_spell(&spell_with_types("Sol Ring", &[CardType::Artifact])));
        assert!(colored_q.matches_spell(&colored_spell));

        let item = StackItemView {
            kind: StackItemKind::Spell,
            controller: ALICE,
            object: Some(obj(1)),
            spell: Some(spell_with_types("Opt", &[CardType::Instant])),
        };
        let ijson = serde_json::to_string(&item).expect("serialize StackItemView");
        let idec: StackItemView =
            serde_json::from_str(&ijson).expect("deserialize StackItemView");
        assert_eq!(idec, item);
        let mut bad_i: serde_json::Value = serde_json::from_str(&ijson).expect("parse item json");
        bad_i["extra"] = serde_json::Value::from(1);
        assert!(serde_json::from_value::<StackItemView>(bad_i).is_err());
    }

    #[test]
    fn static_cast_rule_spec_validate_bind_and_serde() {
        let spec = StaticCastRuleSpec {
            kind: StaticCastRuleKind::CastProhibition,
            player_scope: StaticCastPlayerScope::SourceOpponents,
            spell_queries: vec![SpellQuery::nonland()],
            condition: StaticCastCondition::Always,
            origin_zones: [StaticCastOriginZone::Graveyard].into_iter().collect(),
            maximum_per_turn: None,
            chosen_name: false,
            affects_abilities: false,
            required_enchant_spec: None,
            player_restriction: None,
        };
        assert!(spec.validate().is_ok());

        let sjson = serde_json::to_string(&spec).expect("serialize StaticCastRuleSpec");
        let sdec: StaticCastRuleSpec =
            serde_json::from_str(&sjson).expect("deserialize StaticCastRuleSpec");
        assert_eq!(sdec, spec);

        let mut bad_s: serde_json::Value = serde_json::from_str(&sjson).expect("parse spec json");
        bad_s["source_controller"] = serde_json::Value::from(0);
        assert!(serde_json::from_value::<StaticCastRuleSpec>(bad_s).is_err());

        let linked: BTreeSet<String> = ["Counterspell".to_owned()].into_iter().collect();
        let bound = spec.bind(
            obj(42),
            ALICE,
            true,
            "Bolt".to_owned(),
            Some(BOB),
            false,
            linked.clone(),
        );
        assert_eq!(bound.source, obj(42));
        assert_eq!(bound.source_controller, ALICE);
        assert!(bound.source_tapped);
        assert_eq!(bound.source_chosen_name, "Bolt");
        assert_eq!(bound.source_attached_player, Some(BOB));
        assert!(!bound.source_attached_creature);
        assert_eq!(bound.linked_exile_names, linked);
        assert!(bound.validate().is_ok());

        let mut invalid = spec;
        invalid.kind = StaticCastRuleKind::CastLimit;
        invalid.origin_zones.clear();
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn multiplayer_cast_restrictions_and_liberator_edge_cases() {
        const CAROL: SeatId = SeatId(2);

        let make_mp_world = |rules: Vec<StaticCastRule>, active_player: SeatId| CastRuleWorld {
            rules,
            active_seats: [ALICE, BOB, CAROL].into_iter().collect(),
            active_player,
            step: Step::PrecombatMain,
            ..CastRuleWorld::default()
        };

        let instant = spell_with_types("Opt", &[CardType::Instant]);
        let mut exile_instant = instant.clone();
        exile_instant.origin_zone = Zone::Exile;

        // City of Solitude / Dosan: only active player can cast spells.
        let mut dosan = base_rule(StaticCastRuleKind::CastProhibition);
        dosan.player_scope = StaticCastPlayerScope::AllPlayers;
        dosan.player_restriction = Some(StaticPlayerRestrictionKind::ActorOtherTurn);
        assert!(dosan.validate().is_ok());
        let dosan_world = make_mp_world(vec![dosan], BOB);
        assert_eq!(cast_prohibition(&dosan_world, ALICE, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));
        assert_eq!(cast_prohibition(&dosan_world, BOB, &instant, None, false), None);
        assert_eq!(cast_prohibition(&dosan_world, CAROL, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));

        // SourceTurnOpponents: blocks all opponents only on source controller's turn.
        let mut abolisher = base_rule(StaticCastRuleKind::CastProhibition);
        abolisher.player_scope = StaticCastPlayerScope::SourceOpponents;
        abolisher.player_restriction = Some(StaticPlayerRestrictionKind::SourceTurnOpponents);
        assert!(abolisher.validate().is_ok());
        let mut ab_world = make_mp_world(vec![abolisher], ALICE);
        assert_eq!(cast_prohibition(&ab_world, ALICE, &instant, None, false), None);
        assert_eq!(cast_prohibition(&ab_world, BOB, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));
        assert_eq!(cast_prohibition(&ab_world, CAROL, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));
        ab_world.active_player = BOB;
        assert_eq!(cast_prohibition(&ab_world, CAROL, &instant, None, false), None);

        // Drannith Magistrate: blocks both opponents from non-hand zones only.
        let mut drannith = base_rule(StaticCastRuleKind::CastProhibition);
        drannith.player_scope = StaticCastPlayerScope::SourceOpponents;
        drannith.player_restriction = Some(StaticPlayerRestrictionKind::OpponentNonhand);
        assert!(drannith.validate().is_ok());
        let dr_world = make_mp_world(vec![drannith], BOB);
        assert_eq!(cast_prohibition(&dr_world, ALICE, &exile_instant, None, false), None);
        assert_eq!(cast_prohibition(&dr_world, BOB, &instant, None, false), None);
        assert_eq!(cast_prohibition(&dr_world, BOB, &exile_instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));
        assert_eq!(cast_prohibition(&dr_world, CAROL, &exile_instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));

        // SourceAttachedCreatureAllPlayers: only active while attached to a creature.
        let mut attached = base_rule(StaticCastRuleKind::CastProhibition);
        attached.player_scope = StaticCastPlayerScope::AllPlayers;
        attached.player_restriction = Some(StaticPlayerRestrictionKind::SourceAttachedCreatureAllPlayers);
        assert!(attached.validate().is_ok());
        attached.source_attached_creature = false;
        let att_off = make_mp_world(vec![attached.clone()], ALICE);
        assert_eq!(cast_prohibition(&att_off, ALICE, &instant, None, false), None);
        attached.source_attached_creature = true;
        let att_on = make_mp_world(vec![attached], ALICE);
        assert_eq!(cast_prohibition(&att_on, ALICE, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));
        assert_eq!(cast_prohibition(&att_on, BOB, &instant, None, false), Some(CastProhibitionReason::StaticCastProhibition));

        // Liberator / Skittering Cicada: colorless nonland or artifact nonland.
        let mut liberator = base_rule(StaticCastRuleKind::TimingPermission);
        liberator.spell_queries = vec![
            SpellQuery {
                colorless: Some(true),
                ..SpellQuery::nonland()
            },
            SpellQuery {
                types_all: [CardType::Artifact].into_iter().collect(),
                ..SpellQuery::nonland()
            },
        ];
        assert!(liberator.validate().is_ok());
        let lib_world = make_mp_world(vec![liberator], BOB);
        let mut colored_artifact = spell_with_types("Sharding Sphinx", &[CardType::Artifact, CardType::Creature]);
        colored_artifact.colors.insert(ManaColor::Blue);
        let colorless_eldrazi = spell_with_types("All Is Dust", &[CardType::Sorcery]);
        let mut colored_sorcery = spell_with_types("Divination", &[CardType::Sorcery]);
        colored_sorcery.colors.insert(ManaColor::Blue);
        assert!(cast_timing_query(&lib_world, ALICE, &colored_artifact));
        assert!(cast_timing_query(&lib_world, ALICE, &colorless_eldrazi));
        assert!(!cast_timing_query(&lib_world, ALICE, &colored_sorcery));
        assert!(!cast_timing_query(&lib_world, BOB, &colorless_eldrazi));

        // EvenManaValue ignores lands via rule.matches_spell(spell).
        let mut even_rule = base_rule(StaticCastRuleKind::CastProhibition);
        even_rule.player_scope = StaticCastPlayerScope::SourceOpponents;
        even_rule.condition = StaticCastCondition::EvenManaValue;
        let even_world = make_mp_world(vec![even_rule], BOB);
        let land = spell_with_types("Island", &[CardType::Land]);
        assert_eq!(opponent_cast_x_permissions(&even_world, BOB, &land), None);

        // Two FirstCreatureThisTurn rules stack reduction for controller creatures only.
        let mut fc1 = base_rule(StaticCastRuleKind::TimingPermission);
        fc1.condition = StaticCastCondition::FirstCreatureThisTurn;
        fc1.spell_queries = vec![SpellQuery::creature_spell()];
        let mut fc2 = fc1.clone();
        fc2.source = obj(101);
        let fc_world = make_mp_world(vec![fc1.clone(), fc2], BOB);
        let creature = spell_with_types("Grizzly Bears", &[CardType::Creature]);
        assert_eq!(first_creature_generic_cost_reduction(&fc_world, ALICE, &creature), 4);
        assert_eq!(first_creature_generic_cost_reduction(&fc_world, ALICE, &instant), 0);
        assert_eq!(first_creature_generic_cost_reduction(&fc_world, BOB, &creature), 0);

        let mut bad_fc = fc1;
        bad_fc.player_scope = StaticCastPlayerScope::AllPlayers;
        assert!(bad_fc.validate().is_err());
    }
}
