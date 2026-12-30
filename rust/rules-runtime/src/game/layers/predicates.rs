use super::facts::CharacteristicFacts;
use super::forms::{EarlyFacts, early_facts};
use super::modifiers::{StaticSources, current_values};
use crate::game::artifacts::{
    CardType, Catalog, ControllerRelation, Keyword, ManaColor, ObjectPredicate, PowerBound,
};
use crate::game::state::{Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Common projection for complete snapshots and an earlier typed layer boundary.
pub(super) struct PredicateFacts<'a> {
    reference: ObjectRef,
    zone: Zone,
    controller: SeatId,
    types: &'a [CardType],
    subtypes: &'a [String],
    legendary: bool,
    token: Option<bool>,
    colors: &'a [ManaColor],
    power: Option<i32>,
    keywords: &'a [Keyword],
}

impl<'a> PredicateFacts<'a> {
    pub(super) fn before_modifiers(card: &Card, early: &'a EarlyFacts<'_>) -> Self {
        Self {
            reference: card.reference(),
            zone: card.zone,
            controller: card.controller,
            types: &early.types,
            subtypes: &early.subtypes,
            legendary: early.printed.is_some_and(|printed| printed.legendary),
            token: Some(card.kind == ObjectKind::Token),
            colors: &early.colors,
            power: None,
            keywords: &[],
        }
    }

    fn from_characteristics(facts: &'a CharacteristicFacts) -> Self {
        Self {
            reference: facts.reference,
            zone: facts.zone,
            controller: facts.controller,
            types: &facts.types,
            subtypes: &facts.subtypes,
            legendary: facts.legendary,
            token: None,
            colors: &facts.colors,
            power: facts.power,
            keywords: &facts.keywords,
        }
    }

    pub(super) fn has_color(&self, color: ManaColor) -> bool {
        self.colors.contains(&color)
    }

    fn matches_stable(&self, query: &ObjectPredicate, context: MatchContext) -> bool {
        matches_source_axes(
            Some(self.reference),
            self.controller,
            self.colors,
            query,
            context,
        ) && (query.zones.is_empty() || query.zones.contains(&self.zone))
            && query
                .types_all
                .iter()
                .all(|required| self.types.contains(required))
            && (query.types_any.is_empty()
                || query
                    .types_any
                    .iter()
                    .any(|option| self.types.contains(option)))
            && query
                .types_none
                .iter()
                .all(|excluded| !self.types.contains(excluded))
            && (query.subtypes_any.is_empty()
                || query.subtypes_any.iter().any(|option| {
                    self.subtypes
                        .iter()
                        .any(|actual| actual.eq_ignore_ascii_case(option))
                }))
            && query
                .legendary
                .is_none_or(|required| required == self.legendary)
            && query
                .token
                .is_none_or(|required| Some(required) == self.token)
    }

    pub(super) fn matches(&self, query: &ObjectPredicate, context: MatchContext) -> bool {
        self.matches_stable(query, context) && matches_completed(self.power, self.keywords, query)
    }
}

fn matches_completed(power: Option<i32>, keywords: &[Keyword], query: &ObjectPredicate) -> bool {
    query.power.is_none_or(|bound| {
        let (at_least, threshold) = match bound {
            PowerBound::AtLeast(value) => (true, value),
            PowerBound::AtMost(value) => (false, value),
        };
        // The existing numeric query kernel uses field zero for power.
        crate::object_query::matches_numeric(
            power.map(i64::from),
            None,
            (0, at_least, i64::from(threshold)),
        )
    }) && query
        .keywords_all
        .iter()
        .all(|required| keywords.contains(required))
}

fn matches_source_axes(
    reference: Option<ObjectRef>,
    controller: SeatId,
    colors: &[ManaColor],
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    let controller_matches = match query.controller {
        ControllerRelation::Any => true,
        ControllerRelation::ContextController => controller == context.controller,
        ControllerRelation::Opponent => controller != context.controller,
    };
    let exclusion_matches = !query.exclude_source
        || matches!((reference, context.source), (Some(subject), Some(source)) if subject != source);
    controller_matches
        && exclusion_matches
        && query
            .colors_all
            .iter()
            .all(|required| colors.contains(required))
}

/// Match sealed damage-source facts, whose older incarnation may be gone.
/// A predicate needing any unsealed field cannot apply on this boundary.
pub fn matches_source_facts(
    reference: Option<ObjectRef>,
    controller: SeatId,
    colors: &[ManaColor],
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    query.zones.is_empty()
        && query.types_all.is_empty()
        && query.types_any.is_empty()
        && query.types_none.is_empty()
        && query.subtypes_any.is_empty()
        && query.legendary.is_none()
        && query.token.is_none()
        && !query.needs_completed_facts()
        && matches_source_axes(reference, controller, colors, query, context)
}

pub fn matches(
    facts: &CharacteristicFacts,
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    PredicateFacts::from_characteristics(facts).matches(query, context)
}

/// Match one completed object against several alternative authored forms.
/// Role, timing and targeting protections stay with the consuming action.
pub(crate) fn matches_any(
    facts: &CharacteristicFacts,
    alternatives: &[ObjectPredicate],
    context: MatchContext,
) -> bool {
    let subject = PredicateFacts::from_characteristics(facts);
    alternatives
        .iter()
        .any(|query| subject.matches(query, context))
}

/// Determine live qualifying incarnations before a resolution mutates any of them.
pub fn select_battlefield(
    state: &State,
    catalog: &Catalog,
    query: &ObjectPredicate,
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("layers.select_battlefield");
    let sources = query
        .needs_completed_facts()
        .then(|| StaticSources::collect(state, catalog))
        .transpose()?;
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let early = early_facts(state, catalog, card)?;
        let facts = PredicateFacts::before_modifiers(card, &early);
        if !facts.matches_stable(query, context) {
            continue;
        }
        if let Some(sources) = &sources {
            let completed = current_values(state, card, &early, sources)?;
            if !matches_completed(completed.power, &completed.keywords, query) {
                continue;
            }
        }
        result.push(card.reference());
    }
    Ok(result)
}
