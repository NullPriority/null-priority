use std::collections::BTreeMap;

use super::facts::{CharacteristicFacts, available_card, printed_mana_value};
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
    mana_value: Option<u32>,
    counters: Option<&'a BTreeMap<String, u32>>,
    power: Option<i32>,
    keywords: &'a [Keyword],
}

impl<'a> PredicateFacts<'a> {
    pub(super) fn before_modifiers(card: &'a Card, early: &'a EarlyFacts<'_>) -> Self {
        Self {
            reference: card.reference(),
            zone: card.zone,
            controller: card.controller,
            types: &early.types,
            subtypes: &early.subtypes,
            legendary: early.printed.is_some_and(|printed| printed.legendary),
            token: Some(card.kind == ObjectKind::Token),
            colors: &early.colors,
            mana_value: Some(early.printed.map_or(0, printed_mana_value)),
            counters: Some(&card.counters),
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
            mana_value: facts.mana_value,
            counters: None,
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
            && query
                .mana_value
                .is_none_or(|filter| self.mana_value.is_some_and(|actual| filter.matches(actual)))
            && query.counter_absence.as_ref().is_none_or(|name| {
                self.counters
                    .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
            })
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
        && query.mana_value.is_none()
        && query.counter_absence.is_none()
        && !query.needs_completed_facts()
        && matches_source_axes(reference, controller, colors, query, context)
}

/// Actual mana value of a live object (face-down/land/token = 0; X = 0 per CR 202.3e).
pub fn mana_value_of(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<u32>, Error> {
    let Some(card) = available_card(state, target)? else {
        return Ok(None);
    };
    let early = early_facts(state, catalog, card)?;
    Ok(Some(early.printed.map_or(0, printed_mana_value)))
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
pub fn matches_any(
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

/// Determine live qualifying incarnations matching any alternative authored form
/// before a resolution mutates any of them. Each incarnation appears at most once.
pub fn select_battlefield_any(
    state: &State,
    catalog: &Catalog,
    alternatives: &[ObjectPredicate],
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("layers.select_battlefield_any");
    if alternatives.is_empty() {
        return Ok(Vec::new());
    }
    let sources = alternatives
        .iter()
        .any(|query| query.needs_completed_facts())
        .then(|| StaticSources::collect(state, catalog))
        .transpose()?;
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let early = early_facts(state, catalog, card)?;
        let facts = PredicateFacts::before_modifiers(card, &early);
        if alternatives
            .iter()
            .any(|query| !query.needs_completed_facts() && facts.matches_stable(query, context))
        {
            result.push(card.reference());
            continue;
        }
        let Some(sources) = &sources else {
            continue;
        };
        if !alternatives
            .iter()
            .any(|query| query.needs_completed_facts() && facts.matches_stable(query, context))
        {
            continue;
        }
        let completed = current_values(state, card, &early, sources)?;
        if alternatives.iter().any(|query| {
            query.needs_completed_facts()
                && facts.matches_stable(query, context)
                && matches_completed(completed.power, &completed.keywords, query)
        }) {
            result.push(card.reference());
        }
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, ManaCost, fixture_ability, fixture_catalog,
    };
    use crate::game::layers::current_characteristics;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const PERMANENT: &str = "20000000-0000-0000-0000-000000000001";
    const SEAT: SeatId = SeatId(0);

    fn permanent_definition() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            id: PERMANENT.into(),
            name: "Fixture Permanent".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{PERMANENT}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    #[test]
    fn counter_absence_matches_only_permanents_without_named_counter_and_fails_closed() {
        let catalog = fixture_catalog(vec![permanent_definition()]).unwrap();
        let make_card = || FixtureCard {
            definition: PERMANENT.into(),
            owner: SEAT,
            controller: SEAT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "counter-absence-predicate".into(),
                seed: 1,
                first_player: SEAT,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![make_card(), make_card(), make_card()],
            },
        )
        .unwrap();
        let ids = state.objects_in(SEAT, Zone::Battlefield);
        let clean = state.card(ids[0]).unwrap().reference();
        let other_counter = state.card(ids[1]).unwrap().reference();
        let with_fate = state.card(ids[2]).unwrap().reference();
        state.add_counters(other_counter, "charge", 1).unwrap();
        state.add_counters(with_fate, "fate", 1).unwrap();

        let query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            counter_absence: Some("fate".into()),
            ..ObjectPredicate::default()
        };
        let context = MatchContext {
            controller: SEAT,
            source: None,
        };

        let selected = select_battlefield(&state, &catalog, &query, context).unwrap();
        assert_eq!(selected, vec![clean, other_counter]);

        let selected_any =
            select_battlefield_any(&state, &catalog, std::slice::from_ref(&query), context)
                .unwrap();
        assert_eq!(selected_any, vec![clean, other_counter]);

        assert!(!matches_source_facts(
            Some(clean),
            SEAT,
            &[ManaColor::Green],
            &query,
            context,
        ));
        let facts = current_characteristics(&state, &catalog, clean)
            .unwrap()
            .unwrap();
        assert!(!matches(&facts, &query, context));
    }
}
