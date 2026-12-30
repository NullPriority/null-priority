//! One closed predicate over typed object facts, with no gameplay reads in the wire model.

use std::collections::BTreeMap;

use super::{CardType, Keyword, ManaColor, unique};
use crate::game::state::{ObjectId, ObjectRef, SeatId, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Maximum number of branches permitted in a bounded `ObjectPredicate::any_of` union.
pub const MAX_ANY_OF_BRANCHES: usize = 8;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ControllerRelation {
    #[default]
    Any,
    ContextController,
    Opponent,
}

impl ControllerRelation {
    pub const fn matches(self, context_controller: SeatId, actual_controller: SeatId) -> bool {
        match self {
            Self::Any => true,
            Self::ContextController => actual_controller.0 == context_controller.0,
            Self::Opponent => actual_controller.0 != context_controller.0,
        }
    }
}

/// Relative seat relation used for `owner` and `excluded_controllers`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SeatRelation {
    #[default]
    Any,
    ContextController,
    Opponent,
    SourceOwner,
    TargetPlayer,
}

impl SeatRelation {
    pub fn matches(
        self,
        context_controller: SeatId,
        source_owner: Option<SeatId>,
        target_player: Option<SeatId>,
        actual_seat: SeatId,
    ) -> bool {
        match self {
            Self::Any => true,
            Self::ContextController => actual_seat == context_controller,
            Self::Opponent => actual_seat != context_controller,
            Self::SourceOwner => source_owner == Some(actual_seat),
            Self::TargetPlayer => target_player == Some(actual_seat),
        }
    }
}

/// Closed v6 filter for the Kindred (formerly Tribal) card type (CR 308).
///
/// Kept separate until `artifacts::CardType` gains a `Kindred` variant so existing
/// exhaustive matches over `CardType` stay intact.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct KindredTypeFilter {
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub required: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub allowed_in_any: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub excluded: bool,
}

impl KindredTypeFilter {
    pub const fn is_empty(&self) -> bool {
        !self.required && !self.allowed_in_any && !self.excluded
    }

    pub fn validate(self) -> Result<(), Error> {
        if self.excluded && (self.required || self.allowed_in_any) {
            return Err(invalid_predicate(
                "contradictory kindred card type filter",
            ));
        }
        Ok(())
    }

    pub const fn matches(self, is_kindred: bool) -> bool {
        if self.excluded && is_kindred {
            return false;
        }
        if self.required && !is_kindred {
            return false;
        }
        true
    }

    pub const fn matches_types(
        self,
        is_kindred: bool,
        types_any_matched: bool,
        types_any_empty: bool,
    ) -> bool {
        if !self.matches(is_kindred) {
            return false;
        }
        types_any_empty || types_any_matched || (self.allowed_in_any && is_kindred)
    }
}

/// Battlefield state facts evaluated against `ObjectStatePredicate`.
#[derive(Clone, Copy, Debug, Default)]
pub struct ObjectStateFacts<'a> {
    pub equipped: Option<bool>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub entered_this_turn: Option<bool>,
    pub counters: Option<&'a BTreeMap<String, u32>>,
}

/// Closed battlefield permanent state filters corresponding to `ObjectStatePredicate`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ObjectStatePredicate {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub equipped: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enchanted: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub goaded: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub entered_this_turn: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub has_any_counter: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub counter_absence: Option<String>,
}

impl ObjectStatePredicate {
    pub fn is_empty(&self) -> bool {
        self.equipped.is_none()
            && self.enchanted.is_none()
            && self.goaded.is_none()
            && self.entered_this_turn.is_none()
            && self.has_any_counter.is_none()
            && self.counter_absence.is_none()
    }

    pub fn validate(&self, zones: &[Zone]) -> Result<(), Error> {
        if self.is_empty() {
            return Err(invalid_predicate(
                "state_predicate must specify at least one condition",
            ));
        }
        if zones != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "state_predicate requires an exact battlefield zone scope",
            ));
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !is_normalized_token(name)
        {
            return Err(invalid_predicate(
                "invalid counter_absence name in state_predicate",
            ));
        }
        Ok(())
    }

    pub fn matches(&self, facts: ObjectStateFacts<'_>) -> bool {
        if let Some(required) = self.equipped
            && facts.equipped != Some(required)
        {
            return false;
        }
        if let Some(required) = self.enchanted
            && facts.enchanted != Some(required)
        {
            return false;
        }
        if let Some(required) = self.goaded
            && facts.goaded != Some(required)
        {
            return false;
        }
        if let Some(required) = self.entered_this_turn
            && facts.entered_this_turn != Some(required)
        {
            return false;
        }
        if let Some(required) = self.has_any_counter
            && !facts
                .counters
                .is_some_and(|counters| counters.values().any(|&count| count > 0) == required)
        {
            return false;
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !facts
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        true
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerBound {
    AtLeast(i32),
    AtMost(i32),
}

impl PowerBound {
    pub const fn matches(self, power: i32) -> bool {
        match self {
            Self::AtLeast(bound) => power >= bound,
            Self::AtMost(bound) => power <= bound,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaValueFilter {
    Equal(u32),
    AtMost(u32),
    AtLeast(u32),
}

impl ManaValueFilter {
    pub fn matches(self, mana_value: u32) -> bool {
        match self {
            Self::Equal(bound) => mana_value == bound,
            Self::AtMost(bound) => mana_value <= bound,
            Self::AtLeast(bound) => mana_value >= bound,
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ObjectPredicate {
    pub zones: Vec<Zone>,
    pub controller: ControllerRelation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner: Option<SeatRelation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_controllers: Vec<SeatRelation>,
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub types_none: Vec<CardType>,
    #[serde(default, skip_serializing_if = "KindredTypeFilter::is_empty")]
    pub kindred: KindredTypeFilter,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub token: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tapped: Option<bool>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub include_phased_out: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub known_to_actor: Option<bool>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub controlled_by_nonowner: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_none: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_none: Vec<String>,
    pub colors_all: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_any: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_none: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colorless: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_color_count: Option<u8>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub keywords_all: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_none: Vec<Keyword>,
    pub legendary: Option<bool>,
    pub power: Option<PowerBound>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<ManaValueFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_absence: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub state_predicate: Option<ObjectStatePredicate>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub any_of: Vec<ObjectPredicate>,
    pub exclude_source: bool,
}

fn is_normalized_token(value: &str) -> bool {
    !value.is_empty() && value.trim() == value && value.to_lowercase() == value
}

fn validate_normalized_strings(values: &[String]) -> bool {
    unique(values) && values.iter().all(|name| is_normalized_token(name))
}

fn has_overlap<T: PartialEq>(lhs: &[T], rhs: &[T]) -> bool {
    lhs.iter().any(|item| rhs.contains(item))
}

fn invalid_predicate(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

impl ObjectPredicate {
    fn validate_inner(&self, allow_any_of: bool) -> Result<(), Error> {
        let repeated_zone = self
            .zones
            .iter()
            .enumerate()
            .any(|(index, zone)| self.zones[..index].contains(zone));
        if self.zones.is_empty() || repeated_zone {
            return Err(invalid_predicate(
                "Invalid zones in object predicate",
            ));
        }

        if self.owner == Some(SeatRelation::Any)
            || !unique(&self.excluded_controllers)
            || self.excluded_controllers.contains(&SeatRelation::Any)
            || (self.controller == ControllerRelation::ContextController
                && self
                    .excluded_controllers
                    .contains(&SeatRelation::ContextController))
            || (self.controller == ControllerRelation::Opponent
                && self.excluded_controllers.contains(&SeatRelation::Opponent))
        {
            return Err(invalid_predicate(
                "Invalid owner or excluded_controllers in object predicate",
            ));
        }

        if !unique(&self.types_all)
            || !unique(&self.types_any)
            || !unique(&self.types_none)
            || has_overlap(&self.types_none, &self.types_all)
        {
            return Err(invalid_predicate(
                "Invalid card type qualifiers in object predicate",
            ));
        }
        self.kindred.validate()?;

        if self.tapped.is_some() && self.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "tapped filter requires an exact battlefield zone scope",
            ));
        }
        if self.include_phased_out && !self.zones.contains(&Zone::Battlefield) {
            return Err(invalid_predicate(
                "include_phased_out requires the battlefield zone scope",
            ));
        }
        if self.controlled_by_nonowner && self.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "controlled_by_nonowner requires an exact battlefield zone scope",
            ));
        }

        if !validate_normalized_strings(&self.subtypes_all)
            || !validate_normalized_strings(&self.subtypes_any)
            || !validate_normalized_strings(&self.subtypes_none)
            || has_overlap(&self.subtypes_all, &self.subtypes_none)
        {
            return Err(invalid_predicate(
                "Invalid subtype qualifiers in object predicate",
            ));
        }

        if !validate_normalized_strings(&self.supertypes_all)
            || !validate_normalized_strings(&self.supertypes_none)
            || has_overlap(&self.supertypes_all, &self.supertypes_none)
            || (self.legendary == Some(false)
                && self.supertypes_all.iter().any(|s| s == "legendary"))
            || (self.legendary == Some(true)
                && self.supertypes_none.iter().any(|s| s == "legendary"))
        {
            return Err(invalid_predicate(
                "Invalid supertype qualifiers in object predicate",
            ));
        }

        if !unique(&self.colors_all)
            || !unique(&self.colors_any)
            || !unique(&self.colors_none)
            || self.colors_all.contains(&ManaColor::Colorless)
            || self.colors_any.contains(&ManaColor::Colorless)
            || self.colors_none.contains(&ManaColor::Colorless)
            || has_overlap(&self.colors_all, &self.colors_none)
        {
            return Err(invalid_predicate(
                "Invalid color qualifiers in object predicate",
            ));
        }
        if self.colorless == Some(true)
            && (!self.colors_all.is_empty()
                || !self.colors_any.is_empty()
                || self.minimum_color_count.is_some())
        {
            return Err(invalid_predicate(
                "colorless predicate conflicts with required color qualifiers",
            ));
        }
        if let Some(min_colors) = self.minimum_color_count {
            let max_possible = 5usize.saturating_sub(self.colors_none.len());
            if !(1..=5).contains(&min_colors) || usize::from(min_colors) > max_possible {
                return Err(invalid_predicate(
                    "Invalid minimum_color_count in object predicate",
                ));
            }
        }

        if !unique(&self.keywords_all)
            || !unique(&self.keywords_none)
            || has_overlap(&self.keywords_all, &self.keywords_none)
        {
            return Err(invalid_predicate(
                "Invalid keyword qualifiers in object predicate",
            ));
        }

        if self.counter_absence.as_ref().is_some_and(|name| {
            !is_normalized_token(name) || self.zones.as_slice() != [Zone::Battlefield]
        }) {
            return Err(invalid_predicate(
                "Invalid counter absence in object predicate",
            ));
        }

        if let Some(state_pred) = &self.state_predicate {
            state_pred.validate(&self.zones)?;
            if let (Some(direct), Some(nested)) = (
                self.counter_absence.as_deref(),
                state_pred.counter_absence.as_deref(),
            ) && direct != nested
            {
                return Err(invalid_predicate(
                    "conflicting counter_absence values in object predicate",
                ));
            }
        }

        if !self.any_of.is_empty() {
            if !allow_any_of || self.any_of.len() > MAX_ANY_OF_BRANCHES {
                return Err(invalid_predicate(
                    "any_of must be flat and bounded to MAX_ANY_OF_BRANCHES",
                ));
            }
            for branch in &self.any_of {
                branch.validate_inner(false)?;
                if branch.zones.iter().any(|zone| !self.zones.contains(zone)) {
                    return Err(invalid_predicate(
                        "any_of branch zones must be within parent predicate zones",
                    ));
                }
            }
        }

        Ok(())
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_inner(true)
    }

    pub fn requires_v4(&self) -> bool {
        !self.types_none.is_empty()
            || self.mana_value.is_some()
            || self.any_of.iter().any(Self::requires_v4)
    }

    pub fn requires_v5(&self) -> bool {
        self.token.is_some()
            || !self.keywords_all.is_empty()
            || self.any_of.iter().any(Self::requires_v5)
    }

    pub fn requires_v6(&self) -> bool {
        self.owner.is_some()
            || !self.excluded_controllers.is_empty()
            || self.types_all.contains(&CardType::Kindred)
            || self.types_any.contains(&CardType::Kindred)
            || self.types_none.contains(&CardType::Kindred)
            || !self.kindred.is_empty()
            || !self.subtypes_all.is_empty()
            || !self.subtypes_none.is_empty()
            || !self.supertypes_all.is_empty()
            || !self.supertypes_none.is_empty()
            || !self.colors_any.is_empty()
            || !self.colors_none.is_empty()
            || self.colorless.is_some()
            || self.minimum_color_count.is_some()
            || self.keywords_all.iter().any(|keyword| keyword.requires_v6())
            || !self.keywords_none.is_empty()
            || self.commander.is_some()
            || self.tapped.is_some()
            || self.include_phased_out
            || self.known_to_actor.is_some()
            || self.controlled_by_nonowner
            || self.counter_absence.is_some()
            || self.state_predicate.is_some()
            || !self.any_of.is_empty()
    }

    pub fn needs_completed_facts(&self) -> bool {
        self.power.is_some()
            || !self.keywords_all.is_empty()
            || !self.keywords_none.is_empty()
            || self.any_of.iter().any(Self::needs_completed_facts)
    }

    pub fn matches_stable(
        &self,
        subject: &PredicateSubject<'_>,
        context: PredicateMatchContext,
    ) -> bool {
        if !self.zones.is_empty() && !self.zones.contains(&subject.zone) {
            return false;
        }
        if self.exclude_source && context.source == Some(subject.reference) {
            return false;
        }
        if !self
            .controller
            .matches(context.controller, subject.controller)
        {
            return false;
        }
        if let Some(owner_rel) = self.owner
            && !subject.owner.is_some_and(|owner| {
                owner_rel.matches(
                    context.controller,
                    context.source_owner,
                    context.target_player,
                    owner,
                )
            })
        {
            return false;
        }
        if self.excluded_controllers.iter().any(|relation| {
            relation.matches(
                context.controller,
                context.source_owner,
                context.target_player,
                subject.controller,
            )
        }) {
            return false;
        }
        if self.controlled_by_nonowner
            && !subject
                .owner
                .is_some_and(|owner| owner != subject.controller)
        {
            return false;
        }
        if !self.include_phased_out && subject.phased_out == Some(true) {
            return false;
        }
        if !self.types_all.iter().all(|req| subject.types.contains(req))
            || self.types_none.iter().any(|exc| subject.types.contains(exc))
        {
            return false;
        }
        let types_any_matched = self.types_any.iter().any(|opt| subject.types.contains(opt));
        let is_kindred = subject.is_kindred || subject.types.contains(&CardType::Kindred);
        if !self
            .kindred
            .matches_types(is_kindred, types_any_matched, self.types_any.is_empty())
        {
            return false;
        }
        if !self
            .subtypes_all
            .iter()
            .all(|req| subject.has_subtype(req))
            || (!self.subtypes_any.is_empty()
                && !self
                    .subtypes_any
                    .iter()
                    .any(|opt| subject.has_subtype(opt)))
            || self
                .subtypes_none
                .iter()
                .any(|exc| subject.has_subtype(exc))
        {
            return false;
        }
        if !self
            .supertypes_all
            .iter()
            .all(|req| subject.has_supertype(req))
            || self
                .supertypes_none
                .iter()
                .any(|exc| subject.has_supertype(exc))
        {
            return false;
        }
        if !self.colors_all.iter().all(|req| subject.has_color(*req))
            || (!self.colors_any.is_empty()
                && !self.colors_any.iter().any(|opt| subject.has_color(*opt)))
            || self.colors_none.iter().any(|exc| subject.has_color(*exc))
        {
            return false;
        }
        let color_count = subject.distinct_color_count();
        if self
            .colorless
            .is_some_and(|required| required != (color_count == 0))
            || self
                .minimum_color_count
                .is_some_and(|min| color_count < usize::from(min))
        {
            return false;
        }
        if self.legendary.is_some_and(|req| req != subject.legendary)
            || self
                .commander
                .is_some_and(|req| subject.commander != Some(req))
            || self.token.is_some_and(|req| subject.token != Some(req))
            || self.tapped.is_some_and(|req| subject.tapped != Some(req))
            || self
                .known_to_actor
                .is_some_and(|req| subject.known_to_actor != Some(req))
        {
            return false;
        }
        if self
            .mana_value
            .is_some_and(|filter| !subject.mana_value.is_some_and(|actual| filter.matches(actual)))
        {
            return false;
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !subject
                .state
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        if let Some(state_pred) = &self.state_predicate
            && !state_pred.matches(subject.state)
        {
            return false;
        }
        if !self.any_of.is_empty()
            && !self
                .any_of
                .iter()
                .any(|branch| branch.matches_stable(subject, context))
        {
            return false;
        }
        true
    }

    pub fn matches_completed(&self, subject: &PredicateSubject<'_>) -> bool {
        if let Some(bound) = self.power
            && !subject.power.is_some_and(|actual| bound.matches(actual))
        {
            return false;
        }
        if !self
            .keywords_all
            .iter()
            .all(|required| subject.keywords.contains(required))
            || self
                .keywords_none
                .iter()
                .any(|excluded| subject.keywords.contains(excluded))
        {
            return false;
        }
        true
    }

    pub fn matches(&self, subject: &PredicateSubject<'_>, context: PredicateMatchContext) -> bool {
        if !self.any_of.is_empty()
            && !self
                .any_of
                .iter()
                .any(|branch| branch.matches(subject, context))
        {
            return false;
        }
        self.matches_stable(subject, context) && self.matches_completed(subject)
    }
}

/// Caller-supplied actor/source context for `ObjectPredicate::matches`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PredicateMatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
    pub source_owner: Option<SeatId>,
    pub target_player: Option<SeatId>,
}

/// Typed object facts evaluated directly by `ObjectPredicate::matches`.
#[derive(Clone, Copy, Debug)]
pub struct PredicateSubject<'a> {
    pub reference: ObjectRef,
    pub zone: Zone,
    pub controller: SeatId,
    pub owner: Option<SeatId>,
    pub types: &'a [CardType],
    pub is_kindred: bool,
    pub subtypes: &'a [String],
    pub supertypes: &'a [String],
    pub colors: &'a [ManaColor],
    pub keywords: &'a [Keyword],
    pub legendary: bool,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub tapped: Option<bool>,
    pub phased_out: Option<bool>,
    pub known_to_actor: Option<bool>,
    pub power: Option<i32>,
    pub mana_value: Option<u32>,
    pub state: ObjectStateFacts<'a>,
}

impl<'a> PredicateSubject<'a> {
    fn has_subtype(&self, expected: &str) -> bool {
        self.subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(expected))
    }

    fn has_supertype(&self, expected: &str) -> bool {
        if expected.eq_ignore_ascii_case("legendary") && self.legendary {
            return true;
        }
        self.supertypes
            .iter()
            .any(|supertype| supertype.eq_ignore_ascii_case(expected))
    }

    fn has_color(&self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.colors.contains(&color)
    }

    fn distinct_color_count(&self) -> usize {
        ManaColor::ALL
            .into_iter()
            .filter(|color| *color != ManaColor::Colorless && self.colors.contains(color))
            .count()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counter_absence_requires_v6_and_normalized_battlefield_name() {
        let valid = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            counter_absence: Some("fate".into()),
            ..ObjectPredicate::default()
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());
        assert!(!valid.requires_v4());
        assert!(!valid.requires_v5());
        assert!(!valid.needs_completed_facts());

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            counter_absence: Some("fate".into()),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        for bad in ["", " Fate", "Fate"] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                counter_absence: Some(bad.into()),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_err(), "{bad:?} should be rejected");
        }
    }

    #[test]
    fn legacy_v4_json_deserializes_and_omits_default_new_fields() {
        let legacy = r#"{
            "zones": ["battlefield"],
            "controller": "context_controller",
            "types_all": ["creature"],
            "types_any": [],
            "types_none": ["artifact"],
            "subtypes_any": ["elf"],
            "colors_all": ["green"],
            "legendary": true,
            "power": null,
            "mana_value": {"at_most": 3},
            "exclude_source": false
        }"#;
        let parsed: ObjectPredicate = serde_json::from_str(legacy).unwrap();
        assert!(parsed.validate().is_ok());
        assert!(parsed.requires_v4());
        assert!(!parsed.requires_v5());
        assert!(!parsed.requires_v6());
        let encoded = serde_json::to_value(&parsed).unwrap();
        let obj = encoded.as_object().unwrap();
        for omitted in [
            "owner",
            "excluded_controllers",
            "kindred",
            "commander",
            "tapped",
            "include_phased_out",
            "known_to_actor",
            "controlled_by_nonowner",
            "subtypes_all",
            "subtypes_none",
            "supertypes_all",
            "supertypes_none",
            "colors_any",
            "colors_none",
            "colorless",
            "minimum_color_count",
            "keywords_none",
            "state_predicate",
            "any_of",
        ] {
            assert!(!obj.contains_key(omitted), "{omitted} should be omitted");
        }
    }

    #[test]
    fn owner_and_excluded_controllers_validate_strictly() {
        let valid = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: Some(SeatRelation::ContextController),
            excluded_controllers: vec![SeatRelation::TargetPlayer],
            ..ObjectPredicate::default()
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());

        let any_owner = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::Any),
            ..ObjectPredicate::default()
        };
        assert!(any_owner.validate().is_err());

        let contradictory = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            excluded_controllers: vec![SeatRelation::ContextController],
            ..ObjectPredicate::default()
        };
        assert!(contradictory.validate().is_err());
    }

    #[test]
    fn kindred_colors_keywords_and_state_predicate_invariants() {
        let kindred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: false,
            },
            ..ObjectPredicate::default()
        };
        assert!(kindred.validate().is_ok());
        assert!(kindred.requires_v6());

        let bad_kindred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: true,
            },
            ..ObjectPredicate::default()
        };
        assert!(bad_kindred.validate().is_err());

        let colorless_conflict = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            colorless: Some(true),
            colors_any: vec![ManaColor::Red],
            ..ObjectPredicate::default()
        };
        assert!(colorless_conflict.validate().is_err());

        let impossible_min_colors = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            colors_none: vec![ManaColor::White, ManaColor::Blue, ManaColor::Black],
            minimum_color_count: Some(3),
            ..ObjectPredicate::default()
        };
        assert!(impossible_min_colors.validate().is_err());

        let kw_none = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_none: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        assert!(kw_none.validate().is_ok());
        assert!(kw_none.requires_v6());
        assert!(kw_none.needs_completed_facts());

        let state_ok = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                equipped: Some(true),
                goaded: Some(false),
                has_any_counter: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(state_ok.validate().is_ok());
        assert!(state_ok.requires_v6());

        let empty_state = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate::default()),
            ..ObjectPredicate::default()
        };
        assert!(empty_state.validate().is_err());
    }

    #[test]
    fn any_of_is_bounded_flat_and_propagates_requirements() {
        let branch = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        let union = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![branch.clone()],
            ..ObjectPredicate::default()
        };
        assert!(union.validate().is_ok());
        assert!(union.requires_v5());
        assert!(union.requires_v6());
        assert!(union.needs_completed_facts());

        let nested = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![union],
            ..ObjectPredicate::default()
        };
        assert!(nested.validate().is_err());

        let too_many = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![branch; MAX_ANY_OF_BRANCHES + 1],
            ..ObjectPredicate::default()
        };
        assert!(too_many.validate().is_err());

        let out_of_scope = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }],
            ..ObjectPredicate::default()
        };
        assert!(out_of_scope.validate().is_err());
    }

    #[test]
    fn predicate_matches_kindred_state_owner_and_any_of() {
        let mut counters = BTreeMap::new();
        counters.insert("+1/+1".into(), 1);
        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(1),
            owner: Some(SeatId(0)),
            types: &[CardType::Instant],
            is_kindred: true,
            subtypes: &["elf".into()],
            supertypes: &[],
            colors: &[ManaColor::Green],
            keywords: &[Keyword::Flying],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(3),
            mana_value: Some(2),
            state: ObjectStateFacts {
                equipped: Some(true),
                enchanted: Some(false),
                goaded: Some(false),
                entered_this_turn: Some(true),
                counters: Some(&counters),
            },
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: Some(SeatRelation::ContextController),
            types_any: vec![CardType::Creature],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: true,
                excluded: false,
            },
            controlled_by_nonowner: true,
            colorless: Some(false),
            minimum_color_count: Some(1),
            power: Some(PowerBound::AtLeast(3)),
            state_predicate: Some(ObjectStatePredicate {
                equipped: Some(true),
                has_any_counter: Some(true),
                counter_absence: Some("stun".into()),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(predicate.validate().is_ok());
        assert!(predicate.matches(&subject, ctx));

        let excluded_kindred = ObjectPredicate {
            kindred: KindredTypeFilter {
                excluded: true,
                ..KindredTypeFilter::default()
            },
            ..predicate
        };
        assert!(!excluded_kindred.matches(&subject, ctx));
    }
}
