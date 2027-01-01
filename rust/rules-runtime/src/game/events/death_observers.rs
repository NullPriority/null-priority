//! Standalone pure evaluation helpers for W9 `#20` `creature.dies` observer triggers.
//!
//! Per `F:/NullPriority-development/artifacts/native-1230/gemini-runtime/work/specs/w8-mishra-copy-and-remaining-triggers.md`
//! (`#20 creature.dies`, 144 dist / 103 solo), this module reuses
//! `crate::game::events::departures::DepartureReceipt` (specifically
//! `receipt.attachments()`, `receipt.had_attachment(...)`, `receipt.effective()`,
//! `receipt.left_battlefield_to_graveyard()`, and `receipt.before`) without adding any
//! new runtime state journal.
//!
//! Covered sub-shapes:
//! - **K1a** (`50` / `35` solo): `attachments contains_any ["$source.ref"]`
//!   (e.g. `Demonic Vigor`).
//! - **K1b** (`3` / `2` solo): K1a + `subtypes contains_any [...]`
//!   (e.g. `Slayer's Plate`).
//! - **K3a** (`12` / `11` solo): `ANY(card == $source.ref, ALL(card != $source.ref,
//!   controller == $source.controller, subtypes contains_any [...]))`
//!   (optional `token == false`, e.g. `Midnight Entourage`, `Vengeful Dead`).
//! - **K3b** (`6` / `5` solo): `ALL(card == $source.ref,
//!   card_object_identity == $source.logical_object_id)`
//!   (e.g. `Greenwarden of Murasa`).
//! - **K4** (`13` / `7` solo): `types: [creature]` + `counter_names contains_any
//!   ["+1/+1" | "-1/-1"]` (optional `controller == $source.controller`, `token == false`,
//!   e.g. `Skyclave Shadowcat`, `Blowfly Infestation`, `Rayblade Trooper`).
//! - **K5a** (`7` / `7` solo): `owner == $source.owner` (optional `token == false`,
//!   e.g. `Grim Harvest`).
//! - **K5b** (`3` / `1` solo): `owner == $source.controller`, `token == false`
//!   (e.g. `Field of Souls`).
//! - **K5c** (`3` / `3` solo): `controller == $source.controller`, `toughness >= 4`,
//!   `types: [creature]` (e.g. `Kheru Bloodsucker`).
//! - **K5d** (`2` / `0` solo): `owner != $source.controller` (e.g. `Grim Feast`).
//!
//! Partially prepped here (helper + filter field ready; requires a turn-scoped damage ledger cleared in cleanup):
//! - **K2** (`16` / `10` solo): `source_dealt_damage_to_dead_incarnation_this_turn`
//!   via `DiesObserverFilter::source_dealt_damage_this_turn` and
//!   `DiesObserverFilter::matches_damage_history`.
//!
//! ## Wiring Notes (not yet connected — standalone blitz module)
//!
//! ### 1. `src/game/events/occurrences.rs`
//! - In `match_zone_batch` dispatch around line `2445` (calling
//!   `events::subscriptions::match_zone_batch` at `subscriptions.rs:1280`):
//!   - For `Timing::Zone { transition: ZoneTiming::Dies, .. }` with an extended
//!     subject/filter, look up the exact `DepartureReceipt` via
//!     `super::departures::departure(state, member.before?.reference)`.
//!   - Ensure the departure capture path sets `DepartureDemand { effective: true,
//!     attachments: true, .. }` whenever a live battlefield observer subscribes to
//!     `AttachedToSource` (note `departures.rs:516` already populates
//!     `AttachmentFacts { attached_to, attachment_timestamp, attachments }`).
//!   - For **K4**, pass the pre-departure `card.counters` snapshot (captured before
//!     `objects.rs:929` clears `card.counters` on zone change) as `counters_before` to
//!     [`matches_dies_observer`].
//!   - For **K1/K3/K5**, no extra state beyond the existing `DepartureReceipt` is
//!     required: `receipt.attachments()`, `receipt.effective()`, and `receipt.before`
//!     already hold attachment refs, subtypes, toughness, owner, controller, and
//!     `physical` (for `token == false`).
//!
//! ### 2. `src/game/lowering/triggers.rs`
//! - Near `lower_state_qualified_dies` (line `1801`) and the `creature.dies` arm at
//!   line `3412`:
//!   - **K1a/K1b**: match conjunct `{"field": "attachments", "op": "contains_any",
//!     "value": ["$source.ref"]}` (with optional `types: ["creature"]` and
//!     `subtypes contains_any [...]`) and emit `DiesSubjectFilter::AttachedToSource`.
//!   - **K3a**: match `ANY(card == $source.ref, ALL(card != $source.ref,
//!     controller == $source.controller, subtypes contains_any [...]))` (plus optional
//!     `token == false`) and emit `DiesSubjectFilter::SelfOrMatching`.
//!   - **K3b**: match `ALL(card == $source.ref, card_object_identity ==
//!     $source.logical_object_id)` alongside the existing `json_exact_eq(condition,
//!     &source_obj)` arm at line `3412`, emitting `DiesSubjectFilter::SelfIncarnation`.
//!   - **K4**: match `types: ["creature"]` + `counter_names contains_any ["+1/+1" |
//!     "-1/-1"]` (optional `controller == $source.controller`, `token == false`) and
//!     map to `required_counter: Some(CounterKind::PlusOnePlusOne | MinusOneMinusOne)`.
//!   - **K5a/K5b/K5c/K5d**: map `owner == $source.owner`, `owner == $source.controller`,
//!     `owner != $source.controller`, `token == false`, and `toughness >= N` onto
//!     `DiesObserverFilter { owner, non_token_only, toughness, controller, .. }`.

use crate::game::artifacts::{CardType, CounterKind, Keyword};
use crate::game::events::departures::DepartureReceipt;
use crate::game::events::subscriptions::Observer;
use crate::game::layers::{CharacteristicFacts, keyword_from_label};
use crate::game::state::Zone;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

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

impl DiesOwnerRelation {
    /// Returns whether `subject_owner` satisfies this owner relation.
    pub fn matches(self, observer: Observer, subject_owner: crate::game::state::SeatId) -> bool {
        match self {
            Self::Any => true,
            Self::SourceOwner => subject_owner == observer.owner,
            Self::NotSourceOwner => subject_owner != observer.owner,
            Self::SourceController => subject_owner == observer.controller,
            Self::NotSourceController => subject_owner != observer.controller,
        }
    }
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

impl DiesControllerRelation {
    /// Returns whether `subject_controller` satisfies this controller relation.
    pub fn matches(
        self,
        observer: Observer,
        subject_controller: crate::game::state::SeatId,
    ) -> bool {
        match self {
            Self::Any => true,
            Self::SourceController => subject_controller == observer.controller,
            Self::NotSourceController => subject_controller != observer.controller,
        }
    }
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
        pairs: &[(crate::game::state::ObjectRef, crate::game::state::ObjectRef)],
        source: crate::game::state::ObjectRef,
        dead: crate::game::state::ObjectRef,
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

/// Returns true when the pre-departure counter snapshot contains at least one
/// counter matching `required`.
pub fn has_required_counter(
    counters_before: Option<&BTreeMap<String, u32>>,
    required: CounterKind,
) -> bool {
    let Some(key) = counter_kind_key(required) else {
        return false;
    };
    counters_before
        .and_then(|map| map.get(key))
        .copied()
        .is_some_and(|count| count > 0)
}

fn matches_subtypes_any(facts: &CharacteristicFacts, required: &[String]) -> bool {
    if required.is_empty() {
        return true;
    }
    if facts.all_creature_types {
        return true;
    }
    required.iter().any(|wanted| {
        facts
            .subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(wanted))
    })
}

fn resolve_keyword(raw: &str) -> Option<Keyword> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return None;
    }
    keyword_from_label(trimmed).or_else(|| {
        trimmed
            .contains('_')
            .then(|| keyword_from_label(&trimmed.replace('_', " ")))
            .flatten()
    })
}

/// Returns true when `facts.keywords` (printed + granted effective keywords) contains
/// at least one resolvable entry in `required`. Unknown keywords fail closed.
fn matches_keywords_any(facts: &CharacteristicFacts, required: &[String]) -> bool {
    if required.is_empty() {
        return true;
    }
    required
        .iter()
        .any(|wanted| resolve_keyword(wanted).is_some_and(|keyword| facts.has_keyword(keyword)))
}

/// Returns true when every entry in `excluded` resolves to a known keyword and none
/// of them appear in `facts.keywords`. Unknown keywords fail closed.
fn matches_excluded_keywords_any(facts: &CharacteristicFacts, excluded: &[String]) -> bool {
    excluded
        .iter()
        .all(|wanted| resolve_keyword(wanted).is_some_and(|keyword| !facts.has_keyword(keyword)))
}

fn is_creature_death(receipt: &DepartureReceipt, require_creature: bool) -> bool {
    if !receipt.left_battlefield_to_graveyard() {
        return false;
    }
    if !require_creature {
        return true;
    }
    receipt
        .effective()
        .is_some_and(|facts| facts.has_type(CardType::Creature))
}

/// Direct K1a/K1b check: returns true when `receipt` records a creature dying
/// while `observer.source` was attached to it (and matching optional `subtypes_any`).
///
/// Reuses `DepartureReceipt::attachments()` / `DepartureReceipt::had_attachment`.
pub fn matches_attached_creature_dies(
    receipt: &DepartureReceipt,
    observer: Observer,
    subtypes_any: &[String],
) -> bool {
    if !is_creature_death(receipt, true) {
        return false;
    }
    if receipt.attachments().is_none() || !receipt.had_attachment(observer.source) {
        return false;
    }
    if subtypes_any.is_empty() {
        return true;
    }
    receipt
        .effective()
        .is_some_and(|facts| matches_subtypes_any(facts, subtypes_any))
}

/// Direct K3b check: returns true when the exact `(ObjectId, incarnation)` of
/// `observer.source` died (moved from battlefield to graveyard as a creature).
pub fn matches_self_incarnation_dies(receipt: &DepartureReceipt, observer: Observer) -> bool {
    observer.zone == Zone::Battlefield
        && is_creature_death(receipt, true)
        && receipt.before.object == observer.source
}

/// Unified pure evaluator for `#20 creature.dies` sub-shapes K1, K3, K4, and K5.
///
/// `counters_before` is optional and only consulted when `filter.required_counter`
/// is `Some(...)` (K4). If a counter is required and no snapshot is supplied, this
/// function fails closed and returns `false`.
pub fn matches_dies_observer(
    receipt: &DepartureReceipt,
    observer: Observer,
    filter: &DiesObserverFilter,
    counters_before: Option<&BTreeMap<String, u32>>,
) -> bool {
    matches_dies_observer_with_chosen_type(receipt, observer, filter, counters_before, None)
}

/// Unified pure evaluator for `#20 creature.dies` including pre-departure CR 700.9
/// `modified` state and `observer.source`'s chosen creature type annotation.
pub fn matches_dies_observer_with_chosen_type(
    receipt: &DepartureReceipt,
    observer: Observer,
    filter: &DiesObserverFilter,
    counters_before: Option<&BTreeMap<String, u32>>,
    chosen_creature_type: Option<&str>,
) -> bool {
    if !is_creature_death(receipt, filter.require_creature) {
        return false;
    }

    let is_self = receipt.before.object == observer.source;
    if filter.exclude_self && is_self {
        return false;
    }
    match filter.subject {
        DiesSubjectFilter::Any => {}
        DiesSubjectFilter::AttachedToSource => {
            if receipt.attachments().is_none() || !receipt.had_attachment(observer.source) {
                return false;
            }
        }
        DiesSubjectFilter::SelfIncarnation => {
            if !is_self {
                return false;
            }
        }
        DiesSubjectFilter::SelfOrMatching => {
            if is_self {
                return true;
            }
        }
    }

    if filter.non_token_only && !receipt.before.is_physical_card() {
        return false;
    }
    if !filter.owner.matches(observer, receipt.before.owner) {
        return false;
    }
    let subject_controller = receipt
        .effective()
        .map_or(receipt.before.controller, |facts| facts.controller);
    if !filter.controller.matches(observer, subject_controller) {
        return false;
    }
    if !filter.types_any.is_empty()
        && !receipt
            .effective()
            .is_some_and(|facts| filter.types_any.iter().any(|ty| facts.has_type(*ty)))
    {
        return false;
    }
    if !filter.subtypes_any.is_empty()
        && !receipt
            .effective()
            .is_some_and(|facts| matches_subtypes_any(facts, &filter.subtypes_any))
    {
        return false;
    }
    if !filter.keywords_any.is_empty()
        && !receipt
            .effective()
            .is_some_and(|facts| matches_keywords_any(facts, &filter.keywords_any))
    {
        return false;
    }
    if !filter.excluded_keywords_any.is_empty()
        && !receipt
            .effective()
            .is_some_and(|facts| matches_excluded_keywords_any(facts, &filter.excluded_keywords_any))
    {
        return false;
    }
    if let Some(bound) = filter.toughness {
        if !bound.matches(receipt.effective().and_then(|facts| facts.toughness)) {
            return false;
        }
    }
    if let Some(min_mv) = filter.mana_value_min {
        if !receipt
            .effective()
            .and_then(|facts| facts.mana_value)
            .is_some_and(|mv| mv >= min_mv)
        {
            return false;
        }
    }
    if let Some((max_p, max_t)) = filter.power_or_toughness_at_most {
        if !receipt.effective().is_some_and(|facts| {
            facts.power.is_some_and(|p| p <= max_p) || facts.toughness.is_some_and(|t| t <= max_t)
        }) {
            return false;
        }
    }
    if let Some(required) = filter.required_counter {
        if !has_required_counter(counters_before, required) {
            return false;
        }
    }
    if let Some(min_kinds) = filter.min_counter_kinds {
        let count = counters_before
            .map_or(0, |map| map.values().filter(|&&c| c > 0).count());
        if count < min_kinds as usize {
            return false;
        }
    }
    if filter.require_modified && receipt.modified_before() != Some(true) {
        return false;
    }
    if filter.matches_source_chosen_creature_type {
        let Some(chosen) = chosen_creature_type else {
            return false;
        };
        let Some(facts) = receipt.effective() else {
            return false;
        };
        if !facts.all_creature_types
            && !facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
        {
            return false;
        }
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{ObjectId, ObjectRef, SeatId};
    use serde_json::json;

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn observer(source: ObjectRef, owner: u16, controller: u16) -> Observer {
        Observer {
            source,
            owner: SeatId(owner),
            controller: SeatId(controller),
            zone: Zone::Battlefield,
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn make_receipt(
        subject: ObjectRef,
        origin: &str,
        destination: &str,
        owner: u16,
        controller: u16,
        physical: Option<u64>,
        types: &[&str],
        subtypes: &[&str],
        toughness: Option<i32>,
        attachments: Option<Vec<ObjectRef>>,
    ) -> DepartureReceipt {
        let arrival = ObjectRef {
            id: subject.id,
            incarnation: subject.incarnation + 1,
        };
        let attachment_facts = attachments.map(|refs| {
            json!({
                "attached_to": null,
                "attachments": refs,
            })
        });
        let value = json!({
            "before": {
                "object": subject,
                "origin": origin,
                "definition": "test-card",
                "owner": owner,
                "controller": controller,
                "physical": physical,
                "commander": null
            },
            "event": 42,
            "destination": destination,
            "arrival": arrival,
            "cause": { "kind": "move" },
            "facts": {
                "effective": {
                    "reference": subject,
                    "zone": origin,
                    "controller": controller,
                    "name": "Test Creature",
                    "types": types,
                    "subtypes": subtypes,
                    "legendary": false,
                    "colors": [],
                    "power": 2,
                    "toughness": toughness,
                    "keywords": []
                },
                "attachments": attachment_facts
            }
        });
        serde_json::from_value(value).expect("valid DepartureReceipt fixture")
    }

    #[test]
    fn k1a_attached_creature_dies_matches_only_attached_source() {
        let aura = obj(10, 1);
        let other_aura = obj(11, 1);
        let host = obj(20, 1);
        let obs = observer(aura, 1, 1);

        let attached = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            Some(vec![aura]),
        );
        let other_attached = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            Some(vec![other_aura]),
        );
        let uncaptured = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            None,
        );

        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };

        assert!(matches_attached_creature_dies(&attached, obs, &[]));
        assert!(matches_dies_observer(&attached, obs, &filter, None));
        assert!(!matches_attached_creature_dies(&other_attached, obs, &[]));
        assert!(!matches_dies_observer(&other_attached, obs, &filter, None));
        assert!(!matches_attached_creature_dies(&uncaptured, obs, &[]));
        assert!(!matches_dies_observer(&uncaptured, obs, &filter, None));
    }

    #[test]
    fn k1b_attached_creature_dies_respects_subtypes_any() {
        let equip = obj(10, 1);
        let host = obj(20, 1);
        let obs = observer(equip, 1, 1);

        let human = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["Human", "Soldier"],
            Some(2),
            Some(vec![equip]),
        );
        let zombie = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(101),
            &["creature"],
            &["Zombie"],
            Some(2),
            Some(vec![equip]),
        );

        let subtypes = vec!["human".to_string()];
        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            subtypes_any: subtypes.clone(),
            ..DiesObserverFilter::default()
        };

        assert!(matches_attached_creature_dies(&human, obs, &subtypes));
        assert!(matches_dies_observer(&human, obs, &filter, None));
        assert!(!matches_attached_creature_dies(&zombie, obs, &subtypes));
        assert!(!matches_dies_observer(&zombie, obs, &filter, None));
    }

    #[test]
    fn k3a_self_or_matching_matches_self_and_controlled_subtype() {
        let self_ref = obj(10, 1);
        let ally = obj(11, 1);
        let enemy = obj(12, 1);
        let wrong_subtype = obj(13, 1);
        let obs = observer(self_ref, 1, 1);

        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfOrMatching,
            controller: DiesControllerRelation::SourceController,
            subtypes_any: vec!["aetherborn".to_string()],
            non_token_only: true,
            ..DiesObserverFilter::default()
        };

        // Self matches even if token or lacking the subtype predicate.
        let self_dies = make_receipt(
            self_ref,
            "battlefield",
            "graveyard",
            1,
            1,
            None,
            &["creature"],
            &[],
            Some(3),
            None,
        );
        let ally_dies = make_receipt(
            ally,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(101),
            &["creature"],
            &["Aetherborn"],
            Some(2),
            None,
        );
        let enemy_dies = make_receipt(
            enemy,
            "battlefield",
            "graveyard",
            2,
            2,
            Some(102),
            &["creature"],
            &["Aetherborn"],
            Some(2),
            None,
        );
        let wrong_dies = make_receipt(
            wrong_subtype,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(103),
            &["creature"],
            &["Goblin"],
            Some(2),
            None,
        );

        assert!(matches_dies_observer(&self_dies, obs, &filter, None));
        assert!(matches_dies_observer(&ally_dies, obs, &filter, None));
        assert!(!matches_dies_observer(&enemy_dies, obs, &filter, None));
        assert!(!matches_dies_observer(&wrong_dies, obs, &filter, None));
    }

    #[test]
    fn k3b_self_incarnation_rejects_different_incarnation() {
        let obs = observer(obj(10, 2), 1, 1);
        let exact = make_receipt(
            obj(10, 2),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["elemental"],
            Some(5),
            None,
        );
        let stale = make_receipt(
            obj(10, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["elemental"],
            Some(5),
            None,
        );

        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfIncarnation,
            ..DiesObserverFilter::default()
        };

        assert!(matches_self_incarnation_dies(&exact, obs));
        assert!(matches_dies_observer(&exact, obs, &filter, None));
        assert!(!matches_self_incarnation_dies(&stale, obs));
        assert!(!matches_dies_observer(&stale, obs, &filter, None));
    }

    #[test]
    fn k4_counter_predicate_matches_plus_one_and_minus_one_snapshots() {
        let obs = observer(obj(10, 1), 1, 1);
        let creature = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["cat"],
            Some(2),
            None,
        );

        let mut plus = BTreeMap::new();
        plus.insert("+1/+1".to_string(), 1);
        let mut minus = BTreeMap::new();
        minus.insert("-1/-1".to_string(), 2);
        let mut zero = BTreeMap::new();
        zero.insert("+1/+1".to_string(), 0);

        let plus_filter = DiesObserverFilter {
            controller: DiesControllerRelation::SourceController,
            required_counter: Some(CounterKind::PlusOnePlusOne),
            ..DiesObserverFilter::default()
        };
        let minus_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::MinusOneMinusOne),
            ..DiesObserverFilter::default()
        };

        assert!(matches_dies_observer(&creature, obs, &plus_filter, Some(&plus)));
        assert!(!matches_dies_observer(&creature, obs, &plus_filter, Some(&minus)));
        assert!(!matches_dies_observer(&creature, obs, &plus_filter, Some(&zero)));
        assert!(!matches_dies_observer(&creature, obs, &plus_filter, None));
        assert!(matches_dies_observer(&creature, obs, &minus_filter, Some(&minus)));
    }

    #[test]
    fn k5a_k5b_k5c_k5d_owner_nontoken_and_toughness_filters() {
        let obs = observer(obj(10, 1), 1, 2); // owner=1, controller=2

        let own_card = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            2,
            Some(100),
            &["creature"],
            &[],
            Some(4),
            None,
        );
        let ctrl_card = make_receipt(
            obj(21, 1),
            "battlefield",
            "graveyard",
            2,
            2,
            Some(101),
            &["creature"],
            &[],
            Some(3),
            None,
        );
        let ctrl_token = make_receipt(
            obj(22, 1),
            "battlefield",
            "graveyard",
            2,
            2,
            None,
            &["creature"],
            &[],
            Some(4),
            None,
        );

        // K5a: owner == $source.owner
        let k5a = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            non_token_only: true,
            ..DiesObserverFilter::default()
        };
        assert!(matches_dies_observer(&own_card, obs, &k5a, None));
        assert!(!matches_dies_observer(&ctrl_card, obs, &k5a, None));

        // K5b: owner == $source.controller && token == false
        let k5b = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceController,
            non_token_only: true,
            ..DiesObserverFilter::default()
        };
        assert!(matches_dies_observer(&ctrl_card, obs, &k5b, None));
        assert!(!matches_dies_observer(&ctrl_token, obs, &k5b, None));
        assert!(!matches_dies_observer(&own_card, obs, &k5b, None));

        // K5c: controller == $source.controller && toughness >= 4
        let k5c = DiesObserverFilter {
            controller: DiesControllerRelation::SourceController,
            toughness: Some(ToughnessBound::AtLeast(4)),
            ..DiesObserverFilter::default()
        };
        assert!(matches_dies_observer(&own_card, obs, &k5c, None));
        assert!(matches_dies_observer(&ctrl_token, obs, &k5c, None));
        assert!(!matches_dies_observer(&ctrl_card, obs, &k5c, None));

        // K5d: owner != $source.controller
        let k5d = DiesObserverFilter {
            owner: DiesOwnerRelation::NotSourceController,
            ..DiesObserverFilter::default()
        };
        assert!(matches_dies_observer(&own_card, obs, &k5d, None));
        assert!(!matches_dies_observer(&ctrl_card, obs, &k5d, None));
    }

    #[test]
    fn non_battlefield_to_graveyard_or_non_creature_rejected() {
        let aura = obj(10, 1);
        let obs = observer(aura, 1, 1);

        let exiled = make_receipt(
            obj(20, 1),
            "battlefield",
            "exile",
            1,
            1,
            Some(100),
            &["creature"],
            &[],
            Some(2),
            Some(vec![aura]),
        );
        let artifact = make_receipt(
            obj(21, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(101),
            &["artifact"],
            &[],
            None,
            Some(vec![aura]),
        );

        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };

        assert!(!matches_dies_observer(&exiled, obs, &filter, None));
        assert!(!matches_dies_observer(&artifact, obs, &filter, None));
    }

    #[test]
    fn validate_accepts_wave6_shapes_and_rejects_invalid_filters() {
        // Default with no narrowing predicate must be rejected.
        assert!(DiesObserverFilter::default().validate().is_err());

        // Representative Wave 6 shapes (K1a/K1b/K3a/K3b/K4/K5a-d) validate cleanly.
        let valid_filters = [
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                subtypes_any: vec!["human".to_string()],
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["aetherborn".to_string()],
                non_token_only: true,
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfIncarnation,
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceOwner,
                non_token_only: true,
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceController,
                non_token_only: true,
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                toughness: Some(ToughnessBound::AtLeast(4)),
                ..DiesObserverFilter::default()
            },
            DiesObserverFilter {
                owner: DiesOwnerRelation::NotSourceController,
                ..DiesObserverFilter::default()
            },
            // permanent.graveyard non-creature shape with require_creature: false
            DiesObserverFilter {
                require_creature: false,
                owner: DiesOwnerRelation::SourceController,
                non_token_only: true,
                ..DiesObserverFilter::default()
            },
        ];
        for filter in &valid_filters {
            assert_eq!(filter.validate(), Ok(()), "expected valid: {filter:?}");
        }

        // Reject empty, whitespace, and non-lowercase subtypes_any entries.
        for bad in ["", " ", "human soldier", "Human", "aetherBorn"] {
            let filter = DiesObserverFilter {
                subtypes_any: vec![bad.to_string()],
                ..DiesObserverFilter::default()
            };
            assert!(filter.validate().is_err(), "expected invalid subtype: {bad:?}");
        }

        // Reject unmapped required_counter without a canonical key.
        let unmapped = DiesObserverFilter {
            required_counter: Some(CounterKind::Page),
            ..DiesObserverFilter::default()
        };
        assert!(unmapped.validate().is_err());

        // Serde round-trip and deny_unknown_fields check.
        let round_trip: DiesObserverFilter =
            serde_json::from_value(serde_json::to_value(&valid_filters[2]).expect("serialize"))
                .expect("deserialize");
        assert_eq!(round_trip, valid_filters[2]);
        assert!(
            serde_json::from_value::<DiesObserverFilter>(json!({
                "subject": "attached_to_source",
                "unknown_field": true
            }))
            .is_err()
        );
    }

    #[test]
    fn attached_to_source_handles_multiple_attachments_and_fail_closed_controller() {
        let aura = obj(10, 1);
        let equip = obj(11, 1);
        let host = obj(20, 1);
        let obs = observer(aura, 1, 2); // owner=1, controller=2

        let multi = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            2,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            Some(vec![equip, aura]),
        );
        let wrong_ctrl = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            Some(vec![equip, aura]),
        );
        let empty_attachments = make_receipt(
            host,
            "battlefield",
            "graveyard",
            1,
            2,
            Some(100),
            &["creature"],
            &["human"],
            Some(2),
            Some(vec![]),
        );

        let filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            controller: DiesControllerRelation::SourceController,
            ..DiesObserverFilter::default()
        };

        assert!(matches_dies_observer(&multi, obs, &filter, None));
        assert!(!matches_dies_observer(&wrong_ctrl, obs, &filter, None));
        assert!(!matches_dies_observer(&empty_attachments, obs, &filter, None));
    }

    #[test]
    fn source_owner_matches_owner_independently_of_controller_and_rejects_tokens() {
        let obs = observer(obj(10, 1), 1, 2); // owner=1, controller=2

        let stolen_own_card = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            3,
            Some(200),
            &["creature"],
            &[],
            Some(2),
            None,
        );
        let own_token = make_receipt(
            obj(21, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            None,
            &["creature"],
            &[],
            Some(2),
            None,
        );
        let other_owner_same_ctrl = make_receipt(
            obj(22, 1),
            "battlefield",
            "graveyard",
            2,
            2,
            Some(201),
            &["creature"],
            &[],
            Some(2),
            None,
        );

        let filter = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            non_token_only: true,
            ..DiesObserverFilter::default()
        };

        assert!(matches_dies_observer(&stolen_own_card, obs, &filter, None));
        assert!(!matches_dies_observer(&own_token, obs, &filter, None));
        assert!(!matches_dies_observer(
            &other_owner_same_ctrl,
            obs,
            &filter,
            None
        ));
    }

    #[test]
    fn required_counter_fails_closed_for_unmapped_or_absent_keys() {
        let obs = observer(obj(10, 1), 1, 1);
        let creature = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &[],
            Some(2),
            None,
        );

        let mut counters = BTreeMap::new();
        counters.insert("shield".to_string(), 1);
        counters.insert("bounty".to_string(), 1);
        counters.insert("slime".to_string(), 1);
        counters.insert("page".to_string(), 3);

        let shield_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::Shield),
            ..DiesObserverFilter::default()
        };
        let bounty_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::Bounty),
            ..DiesObserverFilter::default()
        };
        let slime_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::Slime),
            ..DiesObserverFilter::default()
        };
        let finality_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::Finality),
            ..DiesObserverFilter::default()
        };
        let unmapped_filter = DiesObserverFilter {
            required_counter: Some(CounterKind::Page),
            ..DiesObserverFilter::default()
        };

        assert!(has_required_counter(Some(&counters), CounterKind::Shield));
        assert!(has_required_counter(Some(&counters), CounterKind::Bounty));
        assert!(has_required_counter(Some(&counters), CounterKind::Slime));
        assert!(matches_dies_observer(
            &creature,
            obs,
            &shield_filter,
            Some(&counters)
        ));
        assert!(matches_dies_observer(
            &creature,
            obs,
            &bounty_filter,
            Some(&counters)
        ));
        assert!(matches_dies_observer(
            &creature,
            obs,
            &slime_filter,
            Some(&counters)
        ));
        assert!(!matches_dies_observer(
            &creature,
            obs,
            &finality_filter,
            Some(&counters)
        ));
        assert!(!has_required_counter(Some(&counters), CounterKind::Page));
        assert!(!matches_dies_observer(
            &creature,
            obs,
            &unmapped_filter,
            Some(&counters)
        ));
        assert!(!matches_dies_observer(&creature, obs, &shield_filter, None));
    }

    #[test]
    fn toughness_and_self_or_matching_fail_closed_edge_cases() {
        let self_ref = obj(10, 1);
        let obs = observer(self_ref, 1, 1);

        let missing_toughness = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(100),
            &["creature"],
            &[],
            None,
            None,
        );
        let at_least_filter = DiesObserverFilter {
            toughness: Some(ToughnessBound::AtLeast(0)),
            ..DiesObserverFilter::default()
        };
        let at_most_filter = DiesObserverFilter {
            toughness: Some(ToughnessBound::AtMost(5)),
            ..DiesObserverFilter::default()
        };
        assert!(!matches_dies_observer(
            &missing_toughness,
            obs,
            &at_least_filter,
            None
        ));
        assert!(!matches_dies_observer(
            &missing_toughness,
            obs,
            &at_most_filter,
            None
        ));

        let matching_token = make_receipt(
            obj(21, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            None,
            &["creature"],
            &["aetherborn"],
            Some(2),
            None,
        );
        let k3a_nontoken = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfOrMatching,
            controller: DiesControllerRelation::SourceController,
            subtypes_any: vec!["aetherborn".to_string()],
            non_token_only: true,
            ..DiesObserverFilter::default()
        };
        assert!(!matches_dies_observer(
            &matching_token,
            obs,
            &k3a_nontoken,
            None
        ));
    }

    #[test]
    fn not_source_owner_and_keyword_filters_fail_closed() {
        let obs = observer(obj(10, 1), 1, 1);

        let receipt_with_keywords = |subject: ObjectRef, owner: u16, keywords: &[&str]| {
            let arrival = ObjectRef {
                id: subject.id,
                incarnation: subject.incarnation + 1,
            };
            serde_json::from_value::<DepartureReceipt>(json!({
                "before": {
                    "object": subject,
                    "origin": "battlefield",
                    "definition": "test-card",
                    "owner": owner,
                    "controller": 1,
                    "physical": 100,
                    "commander": null
                },
                "event": 42,
                "destination": "graveyard",
                "arrival": arrival,
                "cause": { "kind": "move" },
                "facts": {
                    "effective": {
                        "reference": subject,
                        "zone": "battlefield",
                        "controller": 1,
                        "name": "Test Zombie",
                        "types": ["creature"],
                        "subtypes": ["zombie"],
                        "legendary": false,
                        "colors": [],
                        "power": 2,
                        "toughness": 2,
                        "keywords": keywords
                    },
                    "attachments": null
                }
            }))
            .expect("valid DepartureReceipt fixture")
        };

        let decayed_zombie = receipt_with_keywords(obj(20, 1), 1, &["decayed"]);
        let plain_zombie = receipt_with_keywords(obj(21, 1), 2, &["first_strike"]);

        // NotSourceOwner
        let not_owner = DiesObserverFilter {
            owner: DiesOwnerRelation::NotSourceOwner,
            ..DiesObserverFilter::default()
        };
        assert_eq!(not_owner.validate(), Ok(()));
        assert!(!matches_dies_observer(&decayed_zombie, obs, &not_owner, None));
        assert!(matches_dies_observer(&plain_zombie, obs, &not_owner, None));

        // keywords_any (exact + snake_case + unknown fails closed)
        let decayed_only = DiesObserverFilter {
            keywords_any: vec!["decayed".to_string()],
            ..DiesObserverFilter::default()
        };
        let first_strike_only = DiesObserverFilter {
            keywords_any: vec!["first_strike".to_string()],
            ..DiesObserverFilter::default()
        };
        let unknown_any = DiesObserverFilter {
            keywords_any: vec!["not_a_real_keyword".to_string()],
            ..DiesObserverFilter::default()
        };
        assert_eq!(decayed_only.validate(), Ok(()));
        assert!(matches_dies_observer(&decayed_zombie, obs, &decayed_only, None));
        assert!(!matches_dies_observer(&plain_zombie, obs, &decayed_only, None));
        assert!(matches_dies_observer(
            &plain_zombie,
            obs,
            &first_strike_only,
            None
        ));
        assert!(!matches_dies_observer(
            &decayed_zombie,
            obs,
            &unknown_any,
            None
        ));

        // excluded_keywords_any (e.g. Wilhelt, the Rotcleaver non-decayed Zombie)
        let wilhelt = DiesObserverFilter {
            controller: DiesControllerRelation::SourceController,
            subtypes_any: vec!["zombie".to_string()],
            excluded_keywords_any: vec!["decayed".to_string()],
            ..DiesObserverFilter::default()
        };
        let unknown_excluded = DiesObserverFilter {
            excluded_keywords_any: vec!["not_a_real_keyword".to_string()],
            ..DiesObserverFilter::default()
        };
        assert_eq!(wilhelt.validate(), Ok(()));
        assert!(!matches_dies_observer(&decayed_zombie, obs, &wilhelt, None));
        assert!(matches_dies_observer(&plain_zombie, obs, &wilhelt, None));
        assert!(!matches_dies_observer(
            &plain_zombie,
            obs,
            &unknown_excluded,
            None
        ));

        // Validation rejects uppercase/empty/padded keyword entries; serde omits empty vecs.
        for bad in ["", " decayed", "Decayed", "first Strike"] {
            let f = DiesObserverFilter {
                keywords_any: vec![bad.to_string()],
                ..DiesObserverFilter::default()
            };
            assert!(f.validate().is_err(), "expected invalid keyword: {bad:?}");
        }
        let encoded = serde_json::to_value(&not_owner).expect("serialize");
        assert!(encoded.get("keywords_any").is_none());
        assert!(encoded.get("excluded_keywords_any").is_none());
        let round_trip: DiesObserverFilter =
            serde_json::from_value(serde_json::to_value(&wilhelt).expect("serialize"))
                .expect("deserialize");
        assert_eq!(round_trip, wilhelt);
    }

    #[test]
    fn k2_source_dealt_damage_this_turn_helper_and_serde() {
        let source = obj(10, 2);
        let dead = obj(20, 3);
        let other = obj(30, 1);

        let default_filter = DiesObserverFilter::default();
        assert!(!default_filter.source_dealt_damage_this_turn);
        assert!(default_filter.matches_damage_history(&[], source, dead));

        let k2 = DiesObserverFilter {
            source_dealt_damage_this_turn: true,
            ..DiesObserverFilter::default()
        };
        assert_eq!(k2.validate(), Ok(()));

        let pairs = [(source, dead)];
        assert!(k2.matches_damage_history(&pairs, source, dead));
        assert!(!k2.matches_damage_history(&[], source, dead));
        assert!(!k2.matches_damage_history(&pairs, other, dead));
        assert!(!k2.matches_damage_history(&pairs, source, other));
        // Exact incarnation matching for both source and dead object.
        assert!(!k2.matches_damage_history(&pairs, obj(10, 1), dead));
        assert!(!k2.matches_damage_history(&pairs, source, obj(20, 2)));
        // Direction matters: (dead, source) must not match (source, dead).
        assert!(!k2.matches_damage_history(&pairs, dead, source));

        let default_encoded = serde_json::to_value(&default_filter).expect("serialize");
        assert!(default_encoded.get("source_dealt_damage_this_turn").is_none());
        let round_trip: DiesObserverFilter =
            serde_json::from_value(serde_json::to_value(&k2).expect("serialize"))
                .expect("deserialize");
        assert_eq!(round_trip, k2);
    }

    #[test]
    fn attached_permanent_graveyard_matches_types_any_without_require_creature() {
        let source = obj(1, 1);
        let dead_land = obj(2, 1);
        let dead_artifact = obj(3, 1);
        let obs = observer(source, 0, 0);

        let land_receipt = make_receipt(
            dead_land,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(10),
            &["land"],
            &[],
            None,
            Some(vec![source]),
        );
        let artifact_receipt = make_receipt(
            dead_artifact,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(11),
            &["artifact"],
            &[],
            None,
            Some(vec![source]),
        );

        let land_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            require_creature: false,
            types_any: vec![CardType::Land],
            ..DiesObserverFilter::default()
        };
        assert_eq!(land_filter.validate(), Ok(()));
        assert!(matches_dies_observer(&land_receipt, obs, &land_filter, None));
        assert!(!matches_dies_observer(&artifact_receipt, obs, &land_filter, None));

        let encoded = serde_json::to_value(&DiesObserverFilter::default()).expect("serialize");
        assert!(encoded.get("types_any").is_none());
    }

    #[test]
    fn wave7_extended_dies_filter_predicates() {
        let source = obj(1, 1);
        let other = obj(2, 1);
        let obs = observer(source, 0, 0);

        // exclude_self
        let self_receipt = make_receipt(
            source,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(10),
            &["creature"],
            &["zombie"],
            Some(2),
            None,
        );
        let other_receipt = make_receipt(
            other,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(11),
            &["creature"],
            &["zombie"],
            Some(2),
            None,
        );
        let excl_filter = DiesObserverFilter {
            exclude_self: true,
            controller: DiesControllerRelation::SourceController,
            subtypes_any: vec!["zombie".to_string()],
            ..DiesObserverFilter::default()
        };
        assert_eq!(excl_filter.validate(), Ok(()));
        assert!(!matches_dies_observer(&self_receipt, obs, &excl_filter, None));
        assert!(matches_dies_observer(&other_receipt, obs, &excl_filter, None));

        // mana_value_min (Caldaia Guardian: SelfOrMatching + mv >= 4)
        let mv_receipt = |mv: Option<u32>, subject: ObjectRef| -> DepartureReceipt {
            let arrival = ObjectRef {
                id: subject.id,
                incarnation: subject.incarnation + 1,
            };
            serde_json::from_value(json!({
                "before": {
                    "object": subject,
                    "origin": "battlefield",
                    "definition": "test-card",
                    "owner": 0,
                    "controller": 0,
                    "physical": 12,
                    "commander": null
                },
                "event": 42,
                "destination": "graveyard",
                "arrival": arrival,
                "cause": { "kind": "move" },
                "facts": {
                    "effective": {
                        "reference": subject,
                        "zone": "battlefield",
                        "controller": 0,
                        "name": "Test Creature",
                        "types": ["creature"],
                        "subtypes": [],
                        "legendary": false,
                        "colors": [],
                        "mana_value": mv,
                        "power": 3,
                        "toughness": 3,
                        "keywords": []
                    },
                    "attachments": null
                }
            }))
            .expect("valid receipt")
        };
        let caldaia_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfOrMatching,
            controller: DiesControllerRelation::SourceController,
            mana_value_min: Some(4),
            ..DiesObserverFilter::default()
        };
        assert_eq!(caldaia_filter.validate(), Ok(()));
        assert!(matches_dies_observer(&mv_receipt(Some(4), other), obs, &caldaia_filter, None));
        assert!(!matches_dies_observer(&mv_receipt(Some(3), other), obs, &caldaia_filter, None));
        assert!(!matches_dies_observer(&mv_receipt(None, other), obs, &caldaia_filter, None));
        // Self triggers even if mv < 4
        assert!(matches_dies_observer(&mv_receipt(Some(3), source), obs, &caldaia_filter, None));

        // power_or_toughness_at_most (Arnyn: power <= 1 OR toughness <= 1)
        let small_t = make_receipt(
            other,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(13),
            &["creature"],
            &[],
            Some(1),
            None,
        );
        let big = make_receipt(
            other,
            "battlefield",
            "graveyard",
            0,
            0,
            Some(14),
            &["creature"],
            &[],
            Some(2),
            None,
        );
        let arnyn_filter = DiesObserverFilter {
            controller: DiesControllerRelation::SourceController,
            power_or_toughness_at_most: Some((1, 1)),
            ..DiesObserverFilter::default()
        };
        assert_eq!(arnyn_filter.validate(), Ok(()));
        assert!(matches_dies_observer(&small_t, obs, &arnyn_filter, None));
        assert!(!matches_dies_observer(&big, obs, &arnyn_filter, None));

        // min_counter_kinds (Village Pillagers: count_gte 1)
        let opp_dead = make_receipt(
            other,
            "battlefield",
            "graveyard",
            1,
            1,
            Some(15),
            &["creature"],
            &[],
            Some(2),
            None,
        );
        let mut counters = BTreeMap::new();
        counters.insert("-1/-1".to_string(), 1);
        let empty_counters: BTreeMap<String, u32> = BTreeMap::new();
        let pillagers_filter = DiesObserverFilter {
            controller: DiesControllerRelation::NotSourceController,
            min_counter_kinds: Some(1),
            ..DiesObserverFilter::default()
        };
        assert_eq!(pillagers_filter.validate(), Ok(()));
        assert!(matches_dies_observer(&opp_dead, obs, &pillagers_filter, Some(&counters)));
        assert!(!matches_dies_observer(&opp_dead, obs, &pillagers_filter, Some(&empty_counters)));
        assert!(!matches_dies_observer(&opp_dead, obs, &pillagers_filter, None));

        // min_counter_kinds == Some(0) rejected by validate()
        let bad_filter = DiesObserverFilter {
            min_counter_kinds: Some(0),
            ..DiesObserverFilter::default()
        };
        assert!(bad_filter.validate().is_err());

        // Default serialization omits all new fields.
        let encoded = serde_json::to_value(&DiesObserverFilter::default()).expect("serialize");
        assert!(encoded.get("exclude_self").is_none());
        assert!(encoded.get("mana_value_min").is_none());
        assert!(encoded.get("power_or_toughness_at_most").is_none());
        assert!(encoded.get("min_counter_kinds").is_none());
        assert!(encoded.get("require_modified").is_none());
        assert!(encoded.get("matches_source_chosen_creature_type").is_none());
    }

    #[test]
    fn w9_modified_and_chosen_creature_type_filters() {
        let obs = observer(obj(10, 1), 1, 1);
        let mut modified_receipt = make_receipt(
            obj(20, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(20),
            &["creature"],
            &["elf", "warrior"],
            Some(2),
            None,
        );
        modified_receipt.facts.modified_before = Some(true);
        let unmodified_receipt = make_receipt(
            obj(21, 1),
            "battlefield",
            "graveyard",
            1,
            1,
            Some(21),
            &["creature"],
            &["goblin"],
            Some(1),
            None,
        );

        let mod_filter = DiesObserverFilter {
            controller: DiesControllerRelation::SourceController,
            exclude_self: true,
            require_modified: true,
            ..DiesObserverFilter::default()
        };
        assert_eq!(mod_filter.validate(), Ok(()));
        assert!(matches_dies_observer_with_chosen_type(&modified_receipt, obs, &mod_filter, None, None));
        assert!(!matches_dies_observer_with_chosen_type(&unmodified_receipt, obs, &mod_filter, None, None));

        let chosen_filter = DiesObserverFilter {
            matches_source_chosen_creature_type: true,
            ..DiesObserverFilter::default()
        };
        assert_eq!(chosen_filter.validate(), Ok(()));
        assert!(matches_dies_observer_with_chosen_type(
            &modified_receipt,
            obs,
            &chosen_filter,
            None,
            Some("Elf"),
        ));
        assert!(!matches_dies_observer_with_chosen_type(
            &modified_receipt,
            obs,
            &chosen_filter,
            None,
            Some("Goblin"),
        ));
        assert!(!matches_dies_observer_with_chosen_type(
            &modified_receipt,
            obs,
            &chosen_filter,
            None,
            None,
        ));
    }
}
