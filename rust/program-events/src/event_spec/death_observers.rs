//! Immutable death-observer predicates and exact structural validation.

use crate::{CardType, CounterKind};
use serde::{Deserialize, Serialize};

/// Subject relationship for a `creature.dies` observer trigger.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DiesSubjectFilter {
    /// Any dying creature matching the remaining filter predicates.
    #[default]
    Any,
    /// K1a / K1b: the dying creature had `observer.source` attached immediately
    /// before departure (`receipt.attachments()` contains `observer.source`).
    AttachedToSource,
    /// K3a: either `observer.source` itself died, or another creature matching
    /// `controller`, `owner`, `subtypes_any`, `non_token_only`, `toughness`, and
    /// `required_counter` died.
    SelfOrMatching,
    /// K3b: the exact `(ObjectId, incarnation)` of `observer.source` died.
    SelfIncarnation,
}

/// Self or another flying creature the observer controls, using death-time characteristics.
pub fn self_or_controlled_flying() -> DiesObserverFilter {
    DiesObserverFilter {
        subject: DiesSubjectFilter::SelfOrMatching,
        require_creature: true,
        controller: DiesControllerRelation::SourceController,
        keywords_any: vec!["flying".into()],
        ..Default::default()
    }
}

/// Relationship between the dying creature's owner and the observer.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DiesOwnerRelation {
    #[default]
    Any,
    /// K5a: `receipt.before.owner == observer.owner` (e.g. `Grim Harvest`).
    SourceOwner,
    /// `receipt.before.owner != observer.owner`.
    NotSourceOwner,
    /// K5b: `receipt.before.owner == observer.controller` (e.g. `Field of Souls`).
    SourceController,
    /// K5d: `receipt.before.owner != observer.controller` (e.g. `Grim Feast`).
    NotSourceController,
}

/// Relationship between the dying creature's controller and the observer.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DiesControllerRelation {
    #[default]
    Any,
    SourceController,
    NotSourceController,
}

/// Toughness comparison evaluated against the departure's sealed LKI facts.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", content = "value", rename_all = "snake_case")]
pub enum ToughnessBound {
    /// K5c: `toughness >= value` (e.g. `Kheru Bloodsucker`).
    AtLeast(i32),
    AtMost(i32),
}

impl ToughnessBound {
    /// Returns whether `toughness` satisfies this bound. Missing toughness fails closed.
    pub fn matches(self, toughness: Option<i32>) -> bool {
        let Some(value) = toughness else {
            return false;
        };
        match self {
            Self::AtLeast(min) => value >= min,
            Self::AtMost(max) => value <= max,
        }
    }
}

/// Normalized pure filter for `#20 creature.dies` sub-shapes K1, K3, K4, and K5.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct DiesObserverFilter {
    pub subject: DiesSubjectFilter,
    pub require_creature: bool,
    pub controller: DiesControllerRelation,
    pub owner: DiesOwnerRelation,
    pub non_token_only: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    pub subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_keywords_any: Vec<String>,
    pub toughness: Option<ToughnessBound>,
    pub required_counter: Option<CounterKind>,
    /// K2: the dying creature incarnation was dealt damage by `observer.source` this turn
    /// (e.g. `Sengir Vampire`). Checked via [`Self::matches_damage_history`] against
    /// the turn-scoped `(source, recipient)` damage-pair ledger once wired.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub source_dealt_damage_this_turn: bool,
    /// Excludes `observer.source` itself (e.g. `Wilhelt, the Rotcleaver`:
    /// "Whenever another Zombie you control dies").
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub exclude_self: bool,
    /// Minimum effective mana value of the dying creature (e.g. `Caldaia Guardian`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value_min: Option<u32>,
    /// Disjunctive maximum `(power, toughness)` bound (e.g. `Arnyn, Deathbloom Botanist`:
    /// "power or toughness 1 or less").
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power_or_toughness_at_most: Option<(i32, i32)>,
    /// Minimum number of distinct counter kinds present on the creature before death
    /// (e.g. `Village Pillagers`: "with a counter on it").
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub min_counter_kinds: Option<u32>,
    /// CR 700.9: requires the dying creature to have been modified on the battlefield
    /// immediately before departure (e.g. `Guardian of the Forgotten`, `Ondu Knotmaster`).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub require_modified: bool,
    /// Requires the dying creature to have the creature type chosen for `observer.source`
    /// (e.g. `Species Specialist`).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub matches_source_chosen_creature_type: bool,
}

impl DiesObserverFilter {
    /// K2: returns true when `source_dealt_damage_this_turn` is false, or when the
    /// turn-scoped damage-pair ledger records `(source, dead)` with exact incarnations.
    ///
    /// Designed for `occurrences.rs` to wire in alongside `matches_dies_observer` once
    /// `state.rs` tracks the cleanup-cleared `(source, recipient)` damage ledger.
    pub fn matches_damage_history(
        &self,
        pairs: &[(
            np_game_types::identity::ObjectRef,
            np_game_types::identity::ObjectRef,
        )],
        source: np_game_types::identity::ObjectRef,
        dead: np_game_types::identity::ObjectRef,
    ) -> bool {
        if !self.source_dealt_damage_this_turn {
            return true;
        }
        pairs.contains(&(source, dead))
    }

    /// Validates a `DiesObserverFilter` before promotion into `artifacts/trigger.rs`.
    ///
    /// Rejects unfiltered defaults, invalid `subtypes_any` entries (empty, whitespace,
    /// or non-lowercase), invalid `keywords_any` / `excluded_keywords_any` entries
    /// (empty, leading/trailing whitespace, or non-lowercase), and `required_counter`
    /// values without a canonical key in [`counter_kind_key`].
    pub fn validate(&self) -> Result<(), &'static str> {
        let has_narrowing = self.subject != DiesSubjectFilter::Any
            || self.controller != DiesControllerRelation::Any
            || self.owner != DiesOwnerRelation::Any
            || self.non_token_only
            || !self.types_any.is_empty()
            || !self.subtypes_any.is_empty()
            || !self.keywords_any.is_empty()
            || !self.excluded_keywords_any.is_empty()
            || self.toughness.is_some()
            || self.required_counter.is_some()
            || self.source_dealt_damage_this_turn
            || self.exclude_self
            || self.mana_value_min.is_some()
            || self.power_or_toughness_at_most.is_some()
            || self.min_counter_kinds.is_some()
            || self.require_modified
            || self.matches_source_chosen_creature_type;
        if !has_narrowing {
            return Err("DiesObserverFilter requires at least one narrowing predicate");
        }
        for subtype in &self.subtypes_any {
            if subtype.is_empty()
                || subtype.chars().any(char::is_whitespace)
                || subtype.chars().any(char::is_uppercase)
                || subtype.to_lowercase() != *subtype
            {
                return Err(
                    "DiesObserverFilter subtypes_any entries must be non-empty lowercase tokens without whitespace",
                );
            }
        }
        for keyword in self.keywords_any.iter().chain(&self.excluded_keywords_any) {
            if keyword.is_empty()
                || keyword.trim() != keyword
                || keyword.chars().any(char::is_uppercase)
                || keyword.to_lowercase() != *keyword
            {
                return Err(
                    "DiesObserverFilter keyword entries must be trimmed non-empty lowercase tokens",
                );
            }
        }
        if let Some(kind) = self.required_counter {
            if counter_kind_key(kind).is_none() {
                return Err("DiesObserverFilter required_counter has no canonical counter key");
            }
        }
        if self.min_counter_kinds == Some(0) {
            return Err("DiesObserverFilter min_counter_kinds must be at least 1");
        }
        Ok(())
    }
}

impl Default for DiesObserverFilter {
    fn default() -> Self {
        Self {
            subject: DiesSubjectFilter::Any,
            require_creature: true,
            controller: DiesControllerRelation::Any,
            owner: DiesOwnerRelation::Any,
            non_token_only: false,
            types_any: Vec::new(),
            subtypes_any: Vec::new(),
            keywords_any: Vec::new(),
            excluded_keywords_any: Vec::new(),
            toughness: None,
            required_counter: None,
            source_dealt_damage_this_turn: false,
            exclude_self: false,
            mana_value_min: None,
            power_or_toughness_at_most: None,
            min_counter_kinds: None,
            require_modified: false,
            matches_source_chosen_creature_type: false,
        }
    }
}

/// Maps supported `CounterKind` variants to the canonical counter key used in
/// `Card.counters` (see `state/links.rs` and `state/counters.rs`).
pub fn counter_kind_key(kind: CounterKind) -> Option<&'static str> {
    match kind {
        CounterKind::PlusOnePlusOne => Some("+1/+1"),
        CounterKind::MinusOneMinusOne => Some("-1/-1"),
        CounterKind::Loyalty => Some("loyalty"),
        CounterKind::Lore => Some("lore"),
        CounterKind::Charge => Some("charge"),
        CounterKind::Oil => Some("oil"),
        CounterKind::Time => Some("time"),
        CounterKind::Finality => Some("finality"),
        CounterKind::Shield => Some("shield"),
        CounterKind::Stun => Some("stun"),
        CounterKind::Age => Some("age"),
        CounterKind::Spore => Some("spore"),
        CounterKind::Level => Some("level"),
        CounterKind::Defense => Some("defense"),
        CounterKind::Bounty => Some("bounty"),
        CounterKind::Slime => Some("slime"),
        _ => None,
    }
}
