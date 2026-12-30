use std::collections::BTreeMap;

use super::facts::CharacteristicFacts;
use super::forms::{EarlyFacts, early_facts};
use super::modifiers::{StaticSources, current_values};
use crate::game::artifacts::object_predicate::{KindredTypeFilter, ManaValueFilter};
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

/// Complete closed filter specification over typed object facts.
/// Zero-allocation mirror ready for `ObjectPredicate` extensions once S08/S10 land.
#[derive(Clone, Debug, Default)]
pub struct ExtendedObjectFilters<'a> {
    pub zones: &'a [Zone],
    pub controller: ControllerRelation,
    pub owner: ControllerRelation,
    pub excluded_controllers: &'a [SeatId],
    pub types_all: &'a [CardType],
    pub types_any: &'a [CardType],
    pub types_none: &'a [CardType],
    pub kindred: KindredTypeFilter,
    pub subtypes_all: &'a [&'a str],
    pub subtypes_any: &'a [String],
    pub subtypes_none: &'a [&'a str],
    pub supertypes_all: &'a [&'a str],
    pub supertypes_none: &'a [&'a str],
    pub colors_all: &'a [ManaColor],
    pub colors_any: &'a [ManaColor],
    pub colors_none: &'a [ManaColor],
    pub colorless: Option<bool>,
    pub min_color_count: Option<usize>,
    pub keywords_all: &'a [Keyword],
    pub keywords_none: &'a [Keyword],
    pub legendary: Option<bool>,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub tapped: Option<bool>,
    pub phased_out: Option<bool>,
    pub include_phased_out: bool,
    pub face_down: Option<bool>,
    pub mana_value: Option<ManaValueFilter>,
    pub power: Option<PowerBound>,
    pub toughness: Option<PowerBound>,
    pub counter_absence: Option<&'a str>,
    pub has_any_counter: Option<bool>,
    pub equipped: Option<bool>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub entered_this_turn: Option<bool>,
    pub exclude_source: bool,
}

impl<'a> ExtendedObjectFilters<'a> {
    /// Borrow all currently admitted fields from `ObjectPredicate` without allocating.
    pub fn from_object_predicate(query: &'a ObjectPredicate) -> Self {
        let state_pred = query.state_predicate.as_ref();
        Self {
            zones: &query.zones,
            controller: query.controller,
            types_all: &query.types_all,
            types_any: &query.types_any,
            types_none: &query.types_none,
            kindred: query.kindred,
            subtypes_any: &query.subtypes_any,
            colors_all: &query.colors_all,
            colors_any: &query.colors_any,
            colors_none: &query.colors_none,
            colorless: query.colorless,
            min_color_count: query.minimum_color_count.map(usize::from),
            keywords_all: &query.keywords_all,
            keywords_none: &query.keywords_none,
            legendary: query.legendary,
            commander: query.commander,
            token: query.token,
            tapped: query.tapped,
            include_phased_out: query.include_phased_out,
            mana_value: query.mana_value,
            power: query.power,
            counter_absence: query
                .counter_absence
                .as_deref()
                .or_else(|| state_pred.and_then(|s| s.counter_absence.as_deref())),
            has_any_counter: state_pred.and_then(|s| s.has_any_counter),
            equipped: state_pred.and_then(|s| s.equipped),
            enchanted: state_pred.and_then(|s| s.enchanted),
            goaded: state_pred.and_then(|s| s.goaded),
            entered_this_turn: state_pred.and_then(|s| s.entered_this_turn),
            exclude_source: query.exclude_source,
            ..Self::default()
        }
    }

    pub fn needs_completed_facts(&self) -> bool {
        self.power.is_some()
            || self.toughness.is_some()
            || !self.keywords_all.is_empty()
            || !self.keywords_none.is_empty()
    }

    pub fn needs_attachment_facts(&self) -> bool {
        self.equipped.is_some() || self.enchanted.is_some()
    }

    pub fn includes_phased_out(&self) -> bool {
        self.include_phased_out || self.phased_out.is_some()
    }

    fn matches_stable(&self, facts: &PredicateFacts<'_>, context: MatchContext) -> bool {
        if !matches_source_axes_core(
            Some(facts.reference),
            facts.controller,
            facts.colors,
            self.controller,
            self.exclude_source,
            self.colors_all,
            context,
        ) {
            return false;
        }
        if self.owner != ControllerRelation::Any
            && !facts
                .owner
                .is_some_and(|owner| matches_relation(owner, self.owner, context.controller))
        {
            return false;
        }
        if !self.excluded_controllers.is_empty()
            && self.excluded_controllers.contains(&facts.controller)
        {
            return false;
        }
        if !self.zones.is_empty() && !self.zones.contains(&facts.zone) {
            return false;
        }
        let has_kindred = facts.types.contains(&CardType::Kindred);
        if !self.types_all.iter().all(|req| facts.types.contains(req))
            || (self.kindred.required && !has_kindred)
            || (self.kindred.excluded && has_kindred)
            || ((!self.types_any.is_empty() || self.kindred.allowed_in_any)
                && !self.types_any.iter().any(|opt| facts.types.contains(opt))
                && !(self.kindred.allowed_in_any && has_kindred))
            || self.types_none.iter().any(|exc| facts.types.contains(exc))
        {
            return false;
        }
        if !self.subtypes_all.iter().all(|req| facts.has_subtype(req))
            || (!self.subtypes_any.is_empty()
                && !self.subtypes_any.iter().any(|opt| facts.has_subtype(opt)))
            || self.subtypes_none.iter().any(|exc| facts.has_subtype(exc))
        {
            return false;
        }
        if !self
            .supertypes_all
            .iter()
            .all(|req| facts.has_supertype(req))
            || self
                .supertypes_none
                .iter()
                .any(|exc| facts.has_supertype(exc))
        {
            return false;
        }
        if (!self.colors_any.is_empty()
            && !self.colors_any.iter().any(|opt| facts.has_color(*opt)))
            || self.colors_none.iter().any(|exc| facts.has_color(*exc))
        {
            return false;
        }
        if self
            .colorless
            .is_some_and(|required| required != (facts.distinct_color_count() == 0))
            || self
                .min_color_count
                .is_some_and(|min| facts.distinct_color_count() < min)
        {
            return false;
        }
        if self.legendary.is_some_and(|req| req != facts.legendary)
            || self
                .commander
                .is_some_and(|req| Some(req) != facts.commander)
            || self.token.is_some_and(|req| Some(req) != facts.token)
            || self.tapped.is_some_and(|req| Some(req) != facts.tapped)
            || self
                .phased_out
                .is_some_and(|req| Some(req) != facts.phased_out)
            || self
                .face_down
                .is_some_and(|req| Some(req) != facts.face_down)
            || self.equipped.is_some_and(|req| Some(req) != facts.equipped)
            || self
                .enchanted
                .is_some_and(|req| Some(req) != facts.enchanted)
            || self.goaded.is_some_and(|req| Some(req) != facts.goaded)
            || self
                .entered_this_turn
                .is_some_and(|req| Some(req) != facts.entered_this_turn)
        {
            return false;
        }
        if self
            .mana_value
            .is_some_and(|filter| !facts.mana_value.is_some_and(|actual| filter.matches(actual)))
        {
            return false;
        }
        if let Some(name) = self.counter_absence
            && !facts
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        if let Some(required) = self.has_any_counter
            && !facts.counters.is_some_and(|counters| {
                let present = counters.values().any(|&count| count > 0);
                present == required
            })
        {
            return false;
        }
        true
    }

    fn matches_completed(
        &self,
        power: Option<i32>,
        toughness: Option<i32>,
        keywords: &[Keyword],
    ) -> bool {
        matches_stat_bound(power, None, 0, self.power)
            && matches_stat_bound(None, toughness, 1, self.toughness)
            && self
                .keywords_all
                .iter()
                .all(|required| keywords.contains(required))
            && !self
                .keywords_none
                .iter()
                .any(|excluded| keywords.contains(excluded))
    }

    pub(super) fn matches(&self, facts: &PredicateFacts<'_>, context: MatchContext) -> bool {
        self.matches_stable(facts, context)
            && self.matches_completed(facts.power, facts.toughness, facts.keywords)
    }
}

/// Common projection for complete snapshots and an earlier typed layer boundary.
pub(super) struct PredicateFacts<'a> {
    reference: ObjectRef,
    zone: Zone,
    controller: SeatId,
    owner: Option<SeatId>,
    types: &'a [CardType],
    subtypes: &'a [String],
    all_creature_types: bool,
    legendary: bool,
    snow: bool,
    world: bool,
    basic: bool,
    commander: Option<bool>,
    token: Option<bool>,
    tapped: Option<bool>,
    phased_out: Option<bool>,
    face_down: Option<bool>,
    equipped: Option<bool>,
    enchanted: Option<bool>,
    goaded: Option<bool>,
    entered_this_turn: Option<bool>,
    colors: &'a [ManaColor],
    mana_value: Option<u32>,
    counters: Option<&'a BTreeMap<String, u32>>,
    power: Option<i32>,
    toughness: Option<i32>,
    keywords: &'a [Keyword],
}

impl<'a> PredicateFacts<'a> {
    pub(super) fn before_modifiers(card: &'a Card, early: &'a EarlyFacts<'_>) -> Self {
        Self {
            reference: card.reference(),
            zone: card.zone,
            controller: card.controller,
            owner: Some(card.owner),
            types: &early.types,
            subtypes: &early.subtypes,
            all_creature_types: early.all_creature_types
                && (early.has_type(CardType::Creature) || early.has_type(CardType::Kindred)),
            legendary: early.legendary,
            snow: early.snow,
            world: early.world,
            basic: early.basic,
            commander: Some(card.commander.is_some()),
            token: Some(card.kind == ObjectKind::Token),
            tapped: Some(card.tapped),
            phased_out: Some(card.phased_out),
            face_down: Some(card.face_down),
            equipped: None,
            enchanted: None,
            goaded: Some(!card.goad_designations().is_empty()),
            entered_this_turn: None,
            colors: &early.colors,
            mana_value: Some(early.mana_value()),
            counters: Some(&card.counters),
            power: None,
            toughness: None,
            keywords: &[],
        }
    }

    pub(super) fn before_modifiers_with_state(
        state: &State,
        catalog: &Catalog,
        card: &'a Card,
        early: &'a EarlyFacts<'_>,
        need_attachments: bool,
    ) -> Self {
        let mut facts = Self::before_modifiers(card, early);
        let turn = state.turn_sequence();
        facts.entered_this_turn =
            Some(card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn);
        if need_attachments {
            let (equipped, enchanted) = attachment_flags(state, catalog, card);
            facts.equipped = Some(equipped);
            facts.enchanted = Some(enchanted);
        }
        facts
    }

    fn from_characteristics(facts: &'a CharacteristicFacts) -> Self {
        Self {
            reference: facts.reference,
            zone: facts.zone,
            controller: facts.controller,
            owner: None,
            types: &facts.types,
            subtypes: &facts.subtypes,
            all_creature_types: facts.has_keyword(Keyword::Changeling)
                && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Kindred)),
            legendary: facts.legendary,
            snow: facts.snow,
            world: facts.world,
            basic: false,
            commander: None,
            token: None,
            tapped: None,
            phased_out: None,
            face_down: None,
            equipped: None,
            enchanted: None,
            goaded: None,
            entered_this_turn: None,
            colors: &facts.colors,
            mana_value: facts.mana_value,
            counters: None,
            power: facts.power,
            toughness: facts.toughness,
            keywords: &facts.keywords,
        }
    }

    pub(super) fn has_color(&self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.colors.contains(&color)
    }

    fn has_subtype(&self, subtype: &str) -> bool {
        self.subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(subtype))
            || (self.all_creature_types
                && (self.types.contains(&CardType::Creature)
                    || self.types.contains(&CardType::Kindred))
                && !super::forms::is_non_creature_subtype(subtype))
    }

    fn has_supertype(&self, supertype: &str) -> bool {
        if supertype.eq_ignore_ascii_case("legendary") {
            self.legendary
        } else if supertype.eq_ignore_ascii_case("snow") {
            self.snow
        } else if supertype.eq_ignore_ascii_case("world") {
            self.world
        } else if supertype.eq_ignore_ascii_case("basic") {
            self.basic
        } else {
            false
        }
    }

    fn distinct_color_count(&self) -> usize {
        let mut seen = [false; 5];
        let mut count = 0usize;
        for &color in self.colors {
            if color == ManaColor::Colorless {
                continue;
            }
            let slot = &mut seen[color.index()];
            if !*slot {
                *slot = true;
                count += 1;
            }
        }
        count
    }

    fn matches_stable(&self, query: &ObjectPredicate, context: MatchContext) -> bool {
        ExtendedObjectFilters::from_object_predicate(query).matches_stable(self, context)
    }

    pub(super) fn matches(&self, query: &ObjectPredicate, context: MatchContext) -> bool {
        ExtendedObjectFilters::from_object_predicate(query).matches(self, context)
    }
}

/// Determine whether a permanent has live Equipment / Aura attachments.
/// Inspects printed attachment definitions directly to avoid recursing back into `early_facts`.
fn attachment_flags(state: &State, catalog: &Catalog, card: &Card) -> (bool, bool) {
    let mut equipped = false;
    let mut enchanted = false;
    for &att_ref in &card.attachments {
        let Ok(att_card) = state.object(att_ref) else {
            continue;
        };
        if att_card.zone != Zone::Battlefield || att_card.phased_out || att_card.face_down {
            continue;
        }
        let Some(def) = catalog.card(&att_card.definition) else {
            continue;
        };
        if def.has_type(CardType::Artifact)
            && def
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
        {
            equipped = true;
        }
        if def.has_type(CardType::Enchantment)
            && def
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("aura"))
        {
            enchanted = true;
        }
        if equipped && enchanted {
            break;
        }
    }
    (equipped, enchanted)
}

fn matches_relation(actual: SeatId, relation: ControllerRelation, expected: SeatId) -> bool {
    match relation {
        ControllerRelation::Any => true,
        ControllerRelation::ContextController => actual == expected,
        ControllerRelation::Opponent => actual != expected,
    }
}

fn matches_stat_bound(
    power: Option<i32>,
    toughness: Option<i32>,
    field_kind: u8,
    bound: Option<PowerBound>,
) -> bool {
    bound.is_none_or(|bound| {
        let (at_least, threshold) = match bound {
            PowerBound::AtLeast(value) => (true, value),
            PowerBound::AtMost(value) => (false, value),
        };
        // The existing numeric query kernel uses field 0 for power and field 1 for toughness.
        crate::object_query::matches_numeric(
            power.map(i64::from),
            toughness.map(i64::from),
            (field_kind, at_least, i64::from(threshold)),
        )
    })
}

fn matches_source_axes_core(
    reference: Option<ObjectRef>,
    controller: SeatId,
    colors: &[ManaColor],
    controller_relation: ControllerRelation,
    exclude_source: bool,
    colors_all: &[ManaColor],
    context: MatchContext,
) -> bool {
    let controller_matches = matches_relation(controller, controller_relation, context.controller);
    let exclusion_matches = !exclude_source
        || matches!((reference, context.source), (Some(subject), Some(source)) if subject != source);
    controller_matches
        && exclusion_matches
        && colors_all
            .iter()
            .all(|required| *required != ManaColor::Colorless && colors.contains(required))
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
        && query.kindred.is_empty()
        && query.subtypes_any.is_empty()
        && query.legendary.is_none()
        && query.token.is_none()
        && query.mana_value.is_none()
        && query.counter_absence.is_none()
        && !query.needs_completed_facts()
        && matches_source_axes_core(
            reference,
            controller,
            colors,
            query.controller,
            query.exclude_source,
            &query.colors_all,
            context,
        )
}

/// Actual mana value of a live object (face-down/land/token = 0; X = 0 per CR 202.3e).
pub fn mana_value_of(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<u32>, Error> {
    let Some(card) = super::facts::available_card(state, target)? else {
        return Ok(None);
    };
    let early = early_facts(state, catalog, card)?;
    Ok(Some(early.mana_value()))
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

/// Single shared battlefield selection loop for both single and alternative filter slices.
pub fn select_battlefield_extended(
    state: &State,
    catalog: &Catalog,
    alternatives: &[ExtendedObjectFilters<'_>],
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    if alternatives.is_empty() {
        return Ok(Vec::new());
    }
    let need_completed = alternatives
        .iter()
        .any(ExtendedObjectFilters::needs_completed_facts);
    let need_attachments = alternatives
        .iter()
        .any(ExtendedObjectFilters::needs_attachment_facts);
    let include_phased = alternatives
        .iter()
        .any(ExtendedObjectFilters::includes_phased_out);
    let sources = need_completed
        .then(|| StaticSources::collect(state, catalog))
        .transpose()?;
    let mut result = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| include_phased || !card.phased_out)
    {
        let early = early_facts(state, catalog, card)?;
        let facts = PredicateFacts::before_modifiers_with_state(
            state,
            catalog,
            card,
            &early,
            need_attachments,
        );
        if alternatives
            .iter()
            .any(|query| !query.needs_completed_facts() && query.matches_stable(&facts, context))
        {
            result.push(card.reference());
            continue;
        }
        let Some(sources) = &sources else {
            continue;
        };
        if !alternatives
            .iter()
            .any(|query| query.needs_completed_facts() && query.matches_stable(&facts, context))
        {
            continue;
        }
        let completed = current_values(state, card, &early, sources)?;
        if alternatives.iter().any(|query| {
            query.needs_completed_facts()
                && query.matches_stable(&facts, context)
                && query.matches_completed(
                    completed.power,
                    completed.toughness,
                    &completed.keywords,
                )
        }) {
            result.push(card.reference());
        }
    }
    Ok(result)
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
    let filter = ExtendedObjectFilters::from_object_predicate(query);
    select_battlefield_extended(state, catalog, &[filter], context)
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
    let filters: Vec<_> = alternatives
        .iter()
        .map(ExtendedObjectFilters::from_object_predicate)
        .collect();
    select_battlefield_extended(state, catalog, &filters, context)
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
    const OPPONENT: SeatId = SeatId(1);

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

    #[test]
    fn extended_filters_evaluate_all_closed_axes_and_edge_cases() {
        let mut counters = BTreeMap::new();
        counters.insert("charge".to_owned(), 0);
        counters.insert("oil".to_owned(), 2);
        let reference = ObjectRef {
            id: crate::game::state::ObjectId(7),
            incarnation: 1,
        };
        let source = ObjectRef {
            id: crate::game::state::ObjectId(8),
            incarnation: 1,
        };
        let types = [CardType::Artifact, CardType::Creature];
        let subtypes = ["golem".to_owned(), "construct".to_owned()];
        let colors = [ManaColor::Blue, ManaColor::Green, ManaColor::Colorless];
        let keywords = [Keyword::Flying, Keyword::Vigilance];
        let facts = PredicateFacts {
            reference,
            zone: Zone::Battlefield,
            controller: OPPONENT,
            owner: Some(SEAT),
            types: &types,
            subtypes: &subtypes,
            all_creature_types: false,
            legendary: true,
            snow: true,
            world: false,
            basic: false,
            commander: Some(true),
            token: Some(false),
            tapped: Some(true),
            phased_out: Some(false),
            face_down: Some(false),
            equipped: Some(true),
            enchanted: Some(false),
            goaded: Some(true),
            entered_this_turn: Some(true),
            colors: &colors,
            mana_value: Some(4),
            counters: Some(&counters),
            power: Some(3),
            toughness: Some(5),
            keywords: &keywords,
        };
        let context = MatchContext {
            controller: SEAT,
            source: Some(source),
        };
        let excluded_controllers = [SEAT];
        let types_all = [CardType::Creature];
        let types_none = [CardType::Land];
        let subtypes_all = ["Golem"];
        let subtypes_none = ["Elf"];
        let supertypes_all = ["Legendary", "Snow"];
        let supertypes_none = ["World"];
        let colors_any = [ManaColor::Red, ManaColor::Blue];
        let colors_none = [ManaColor::Black];
        let keywords_all = [Keyword::Flying];
        let keywords_none = [Keyword::Hexproof];

        let filter = ExtendedObjectFilters {
            zones: &[Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: ControllerRelation::ContextController,
            excluded_controllers: &excluded_controllers,
            types_all: &types_all,
            types_none: &types_none,
            subtypes_all: &subtypes_all,
            subtypes_none: &subtypes_none,
            supertypes_all: &supertypes_all,
            supertypes_none: &supertypes_none,
            colors_any: &colors_any,
            colors_none: &colors_none,
            colorless: Some(false),
            min_color_count: Some(2),
            keywords_all: &keywords_all,
            keywords_none: &keywords_none,
            legendary: Some(true),
            commander: Some(true),
            token: Some(false),
            tapped: Some(true),
            phased_out: Some(false),
            face_down: Some(false),
            mana_value: Some(ManaValueFilter::Equal(4)),
            power: Some(PowerBound::AtLeast(3)),
            toughness: Some(PowerBound::AtMost(5)),
            counter_absence: Some("charge"),
            has_any_counter: Some(true),
            equipped: Some(true),
            enchanted: Some(false),
            goaded: Some(true),
            entered_this_turn: Some(true),
            exclude_source: true,
            ..ExtendedObjectFilters::default()
        };
        assert!(filter.matches(&facts, context));
        assert_eq!(facts.distinct_color_count(), 2);

        let excluded_self = ExtendedObjectFilters {
            exclude_source: true,
            ..ExtendedObjectFilters::default()
        };
        assert!(!excluded_self.matches(
            &facts,
            MatchContext {
                controller: SEAT,
                source: Some(reference),
            },
        ));
        let reject_min_colors = ExtendedObjectFilters {
            min_color_count: Some(3),
            ..ExtendedObjectFilters::default()
        };
        assert!(!reject_min_colors.matches(&facts, context));
    }
}
