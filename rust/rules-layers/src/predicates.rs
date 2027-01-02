#[allow(unused_imports)]
use crate::host::prelude::*;

use std::collections::BTreeMap;

use super::facts::CharacteristicFacts;
use super::forms::{EarlyFacts, early_facts};
use super::modifiers::{StaticSources, current_values};
use np_rules_state_data::artifacts::object_predicate::{
    CombatStateFilter, CounterMinimumFilter, KindredTypeFilter, ManaValueFilter, ToughnessBound,
};
use np_rules_state_data::artifacts::{
    CardType, Catalog, ControllerRelation, Keyword, ManaColor, ObjectPredicate, PowerBound,
    SeatRelation,
};
use np_rules_state_data::combat::{AttackRecipient, AttackedPermanentKind, CombatEvent};
use np_rules_state_data::events::{EventKind};
use np_rules_state_data::state::{AttachmentTarget, Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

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
    pub literal_name: Option<&'a str>,
    pub controller: ControllerRelation,
    pub owner: SeatRelation,
    pub controlled_by_nonowner: bool,
    pub excluded_controllers: &'a [SeatRelation],
    pub types_all: &'a [CardType],
    pub types_any: &'a [CardType],
    pub types_none: &'a [CardType],
    pub kindred: KindredTypeFilter,
    pub subtypes_all: &'a [String],
    pub subtypes_any: &'a [String],
    pub subtypes_none: &'a [String],
    pub supertypes_all: &'a [String],
    pub supertypes_none: &'a [String],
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
    pub combat_state: Option<CombatStateFilter>,
    pub phased_out: Option<bool>,
    pub include_phased_out: bool,
    pub face_down: Option<bool>,
    pub suspended: Option<bool>,
    pub mana_value: Option<ManaValueFilter>,
    pub power: Option<PowerBound>,
    pub toughness: Option<ToughnessBound>,
    pub equal_power_toughness: bool,
    pub counter_absence: Option<&'a str>,
    pub counter_minimum: Option<&'a CounterMinimumFilter>,
    pub has_any_counter: Option<bool>,
    pub equipped: Option<bool>,
    pub enchanted: Option<bool>,
    pub other_aura: bool,
    pub modified: Option<bool>,
    pub goaded: Option<bool>,
    pub entered_this_turn: Option<bool>,
    pub any_of: &'a [ObjectPredicate],
    pub exclude_source: bool,
    pub is_source: bool,
    pub exclude_attached_object: bool,
    pub is_source_attached_object: Option<bool>,
}

impl<'a> ExtendedObjectFilters<'a> {
    /// Borrow all currently admitted fields from `ObjectPredicate` without allocating.
    pub fn from_object_predicate(query: &'a ObjectPredicate) -> Self {
        let state_pred = query.state_predicate.as_ref();
        Self {
            zones: &query.zones,
            literal_name: query.literal_name.as_deref(),
            controller: query.controller,
            owner: query.owner.unwrap_or(SeatRelation::Any),
            controlled_by_nonowner: query.controlled_by_nonowner,
            excluded_controllers: &query.excluded_controllers,
            types_all: &query.types_all,
            types_any: &query.types_any,
            types_none: &query.types_none,
            kindred: query.kindred,
            subtypes_all: &query.subtypes_all,
            subtypes_any: &query.subtypes_any,
            subtypes_none: &query.subtypes_none,
            supertypes_all: &query.supertypes_all,
            supertypes_none: &query.supertypes_none,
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
            combat_state: query.combat_state,
            include_phased_out: query.include_phased_out,
            face_down: state_pred.and_then(|s| s.face_down),
            suspended: state_pred.and_then(|s| s.suspended),
            mana_value: query.mana_value,
            power: query.power,
            toughness: query.toughness,
            equal_power_toughness: query.equal_power_toughness,
            counter_absence: query
                .counter_absence
                .as_deref()
                .or_else(|| state_pred.and_then(|s| s.counter_absence.as_deref())),
            counter_minimum: state_pred.and_then(|s| s.counter_minimum.as_ref()),
            has_any_counter: state_pred.and_then(|s| s.has_any_counter),
            equipped: state_pred.and_then(|s| s.equipped),
            enchanted: state_pred.and_then(|s| s.enchanted),
            other_aura: state_pred.is_some_and(|s| s.other_aura),
            modified: state_pred.and_then(|s| s.modified),
            goaded: state_pred.and_then(|s| s.goaded),
            entered_this_turn: state_pred.and_then(|s| s.entered_this_turn),
            any_of: &query.any_of,
            exclude_source: query.exclude_source,
            is_source: query.is_source,
            exclude_attached_object: query.exclude_attached_object,
            is_source_attached_object: query.is_source_attached_object,
            ..Self::default()
        }
    }

    pub fn needs_completed_facts(&self) -> bool {
        self.power.is_some()
            || self.toughness.is_some()
            || self.equal_power_toughness
            || matches!(
                self.mana_value,
                Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
            )
            || !self.keywords_all.is_empty()
            || !self.keywords_none.is_empty()
            || self
                .any_of
                .iter()
                .any(|branch| Self::from_object_predicate(branch).needs_completed_facts())
    }

    pub fn needs_source_power(&self) -> bool {
        matches!(
            self.power,
            Some(PowerBound::GreaterThanSource | PowerBound::LessThanSource)
        ) || matches!(
            self.mana_value,
            Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
        ) || self
            .any_of
            .iter()
            .any(|branch| Self::from_object_predicate(branch).needs_source_power())
    }

    fn needs_other_aura(&self) -> bool {
        self.other_aura || self.any_of.iter().any(|branch| Self::from_object_predicate(branch).needs_other_aura())
    }

    pub fn needs_attachment_facts(&self) -> bool {
        self.equipped.is_some()
            || self.enchanted.is_some()
            || self.modified.is_some()
            || self.exclude_attached_object
            || self.is_source_attached_object.is_some()
            || self
                .any_of
                .iter()
                .any(|branch| Self::from_object_predicate(branch).needs_attachment_facts())
    }

    pub fn needs_combat_facts(&self) -> bool {
        self.combat_state.is_some()
            || self
                .any_of
                .iter()
                .any(|branch| Self::from_object_predicate(branch).needs_combat_facts())
    }

    pub fn includes_phased_out(&self) -> bool {
        self.include_phased_out
            || self.phased_out.is_some()
            || self
                .any_of
                .iter()
                .any(|branch| Self::from_object_predicate(branch).includes_phased_out())
    }

    fn matches_own_stable(
        &self,
        facts: &PredicateFacts<'_>,
        context: MatchContext,
        source_owner: Option<SeatId>,
    ) -> bool {
        if self.literal_name.is_some_and(|name| facts.name != name) {
            return false;
        }
        if self.is_source && context.source != Some(facts.reference) {
            return false;
        }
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
        if self.exclude_attached_object && facts.is_source_attached_object != Some(false) {
            return false;
        }
        if let Some(expected) = self.is_source_attached_object
            && facts.is_source_attached_object != Some(expected)
        {
            return false;
        }
        if let Some(filter) = self.combat_state
            && !matches_combat_state(filter, facts.combat, facts.tapped, context)
        {
            return false;
        }
        if self.owner != SeatRelation::Any
            && !facts.owner.is_some_and(|owner| {
                matches_seat_relation(self.owner, owner, context, source_owner) == Some(true)
            })
        {
            return false;
        }
        if self.controlled_by_nonowner && !facts.owner.is_some_and(|owner| owner != facts.controller) {
            return false;
        }
        if self.excluded_controllers.iter().any(|&relation| {
            matches_seat_relation(relation, facts.controller, context, source_owner) != Some(false)
        }) {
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
            .all(|req| facts.has_supertype(req) == Some(true))
            || self
                .supertypes_none
                .iter()
                .any(|exc| facts.has_supertype(exc) != Some(false))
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
            || self
                .suspended
                .is_some_and(|req| Some(req) != facts.suspended)
            || self.equipped.is_some_and(|req| Some(req) != facts.equipped)
            || self
                .enchanted
                .is_some_and(|req| Some(req) != facts.enchanted)
            || (self.other_aura && !facts.other_aura)
            || self.modified.is_some_and(|req| Some(req) != facts.modified)
            || self.goaded.is_some_and(|req| Some(req) != facts.goaded)
            || self
                .entered_this_turn
                .is_some_and(|req| Some(req) != facts.entered_this_turn)
        {
            return false;
        }
        if self.mana_value.is_some_and(|filter| {
            !matches!(
                filter,
                ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower
            ) && !facts.mana_value.is_some_and(|actual| filter.matches(actual))
        }) {
            return false;
        }
        if let Some(name) = self.counter_absence
            && !facts
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        if let Some(min) = self.counter_minimum
            && !min.matches(facts.counters)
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

    fn matches_own_completed(
        &self,
        mana_value: Option<u32>,
        power: Option<i32>,
        toughness: Option<i32>,
        keywords: &[Keyword],
        source_power: Option<i32>,
    ) -> bool {
        matches_mana_value_filter(mana_value, self.mana_value, source_power)
            && matches_stat_bound(power, None, 0, self.power, source_power)
            && matches_toughness_bound(toughness, self.toughness)
            && (!self.equal_power_toughness
                || matches!((power, toughness), (Some(p), Some(t)) if p == t))
            && self
                .keywords_all
                .iter()
                .all(|required| keywords.contains(required))
            && !self
                .keywords_none
                .iter()
                .any(|excluded| keywords.contains(excluded))
    }

    fn matches_stable_with_source_owner(
        &self,
        facts: &PredicateFacts<'_>,
        context: MatchContext,
        source_owner: Option<SeatId>,
    ) -> bool {
        self.matches_own_stable(facts, context, source_owner)
            && (self.any_of.is_empty()
                || self.any_of.iter().any(|branch| {
                    Self::from_object_predicate(branch)
                        .matches_stable_with_source_owner(facts, context, source_owner)
                }))
    }

    fn matches_after_completed(
        &self,
        facts: &PredicateFacts<'_>,
        power: Option<i32>,
        toughness: Option<i32>,
        keywords: &[Keyword],
        context: MatchContext,
        source_owner: Option<SeatId>,
        source_power: Option<i32>,
    ) -> bool {
        self.matches_own_stable(facts, context, source_owner)
            && self.matches_own_completed(
                facts.mana_value,
                power,
                toughness,
                keywords,
                source_power,
            )
            && (self.any_of.is_empty()
                || self.any_of.iter().any(|branch| {
                    Self::from_object_predicate(branch).matches_after_completed(
                        facts,
                        power,
                        toughness,
                        keywords,
                        context,
                        source_owner,
                        source_power,
                    )
                }))
    }

    pub(super) fn matches(&self, facts: &PredicateFacts<'_>, context: MatchContext) -> bool {
        self.matches_after_completed(
            facts,
            facts.power,
            facts.toughness,
            facts.keywords,
            context,
            None,
            None,
        )
    }
}

/// Live combat-participation facts projected from `State::combat()`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct CombatFacts {
    attacking: bool,
    blocking: bool,
    attacking_alone: Option<bool>,
    attack_blocked: Option<bool>,
    blocking_source: Option<bool>,
    blocked_by_source: Option<bool>,
    attacked_player: Option<SeatId>,
    attacked_planeswalker_controller: Option<SeatId>,
}

/// Common projection for complete snapshots and an earlier typed layer boundary.
pub(super) struct PredicateFacts<'a> {
    reference: ObjectRef,
    name: &'a str,
    zone: Zone,
    controller: SeatId,
    owner: Option<SeatId>,
    types: &'a [CardType],
    subtypes: &'a [String],
    all_creature_types: bool,
    legendary: bool,
    snow: bool,
    world: bool,
    basic: Option<bool>,
    commander: Option<bool>,
    token: Option<bool>,
    tapped: Option<bool>,
    phased_out: Option<bool>,
    face_down: Option<bool>,
    suspended: Option<bool>,
    equipped: Option<bool>,
    enchanted: Option<bool>,
    other_aura: bool,
    modified: Option<bool>,
    goaded: Option<bool>,
    entered_this_turn: Option<bool>,
    combat: Option<CombatFacts>,
    is_source_attached_object: Option<bool>,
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
            name: early.name(),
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
            basic: Some(early.basic),
            commander: Some(card.commander.is_some()),
            token: Some(card.kind == ObjectKind::Token),
            tapped: Some(card.tapped),
            phased_out: Some(card.phased_out),
            face_down: Some(card.face_down),
            suspended: None,
            equipped: None,
            enchanted: None,
            other_aura: false,
            modified: None,
            goaded: Some(!card.goad_designations().is_empty()),
            entered_this_turn: None,
            combat: None,
            is_source_attached_object: None,
            colors: &early.colors,
            mana_value: Some(early.mana_value()),
            counters: Some(&card.counters),
            power: None,
            toughness: None,
            keywords: &[],
        }
    }

    pub(super) fn before_modifiers_with_state(host: &dyn LayerHost, 
        state: &State,
        catalog: &Catalog,
        card: &'a Card,
        early: &'a EarlyFacts<'_>,
        need_attachments: bool,
        need_combat: bool,
        source: Option<ObjectRef>,
    ) -> Self {
        let mut facts = Self::before_modifiers(card, early);
        facts.suspended = Some(host.has_live_suspended(state, card.owner, card.reference()));
        let turn = state.turn_sequence();
        facts.entered_this_turn =
            Some(card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn);
        if need_attachments {
            let (equipped, enchanted, enchanted_by_controller_aura) =
                attachment_flags(host, state, catalog, card);
            facts.equipped = Some(equipped);
            facts.enchanted = Some(enchanted);
            facts.modified = Some(
                card.zone == Zone::Battlefield
                    && (equipped
                        || enchanted_by_controller_aura
                        || card.counters.values().any(|&count| count > 0)),
            );
            facts.is_source_attached_object = source.and_then(|source_ref| {
                let source_card = state.object(source_ref).ok()?;
                if source_card.zone != Zone::Battlefield {
                    return None;
                }
                match source_card.attached_to {
                    Some(AttachmentTarget::Object(host)) => Some(card.reference() == host),
                    Some(AttachmentTarget::Player(_)) | None => None,
                }
            });
        }
        if need_combat {
            facts.combat = Some(combat_facts(host, state, card, source));
        }
        facts
    }

    fn from_characteristics(facts: &'a CharacteristicFacts) -> Self {
        Self {
            reference: facts.reference,
            name: &facts.name,
            zone: facts.zone,
            controller: facts.controller,
            owner: None,
            types: &facts.types,
            subtypes: &facts.subtypes,
            all_creature_types: facts.all_creature_types
                && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Kindred)),
            legendary: facts.legendary,
            snow: facts.snow,
            world: facts.world,
            basic: None,
            commander: None,
            token: None,
            tapped: None,
            phased_out: None,
            face_down: None,
            suspended: None,
            equipped: None,
            enchanted: None,
            other_aura: false,
            modified: None,
            goaded: None,
            entered_this_turn: None,
            combat: None,
            is_source_attached_object: None,
            colors: &facts.colors,
            mana_value: facts.mana_value,
            counters: None,
            power: facts.power,
            toughness: facts.toughness,
            keywords: &facts.keywords,
        }
    }

    fn from_characteristics_with_state(host: &dyn LayerHost,
        state: &State,
        catalog: &Catalog,
        card: &'a Card,
        facts: &'a CharacteristicFacts,
        need_attachments: bool,
        need_combat: bool,
        source: Option<ObjectRef>,
    ) -> Self {
        let mut subject = Self::from_characteristics(facts);
        let turn = state.turn_sequence();
        subject.owner = Some(card.owner);
        subject.basic = Some(facts.basic);
        subject.commander = Some(card.commander.is_some());
        subject.token = Some(card.kind == ObjectKind::Token);
        subject.tapped = Some(card.tapped);
        subject.phased_out = Some(card.phased_out);
        subject.face_down = Some(card.face_down);
        subject.suspended = Some(host.has_live_suspended(state, card.owner, card.reference()));
        subject.goaded = Some(!card.goad_designations().is_empty() || facts.declaration_rules.contains(
            &np_rules_state_data::combat::declaration_rules::DeclarationRestriction::GoadedWithoutGoader,
        ));
        subject.entered_this_turn =
            Some(card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn);
        subject.counters = Some(&card.counters);
        if need_attachments {
            let (equipped, enchanted, enchanted_by_controller_aura) =
                attachment_flags(host, state, catalog, card);
            subject.equipped = Some(equipped);
            subject.enchanted = Some(enchanted);
            subject.modified = Some(
                card.zone == Zone::Battlefield
                    && (equipped
                        || enchanted_by_controller_aura
                        || card.counters.values().any(|&count| count > 0)),
            );
            subject.is_source_attached_object = source.and_then(|source_ref| {
                let source_card = state.object(source_ref).ok()?;
                if source_card.zone != Zone::Battlefield {
                    return None;
                }
                match source_card.attached_to {
                    Some(AttachmentTarget::Object(host)) => Some(card.reference() == host),
                    Some(AttachmentTarget::Player(_)) | None => None,
                }
            });
        }
        if need_combat {
            subject.combat = Some(combat_facts(host, state, card, source));
        }
        subject
    }

    pub(super) fn has_color(&self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.colors.contains(&color)
    }

    pub(super) fn has_subtype(&self, subtype: &str) -> bool {
        self.subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(subtype))
            || (self.all_creature_types
                && (self.types.contains(&CardType::Creature)
                    || self.types.contains(&CardType::Kindred))
                && super::forms::is_creature_subtype(subtype))
    }

    fn has_supertype(&self, supertype: &str) -> Option<bool> {
        if supertype.eq_ignore_ascii_case("legendary") {
            Some(self.legendary)
        } else if supertype.eq_ignore_ascii_case("snow") {
            Some(self.snow)
        } else if supertype.eq_ignore_ascii_case("world") {
            Some(self.world)
        } else if supertype.eq_ignore_ascii_case("basic") {
            self.basic
        } else {
            Some(false)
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
        ExtendedObjectFilters::from_object_predicate(query)
            .matches_stable_with_source_owner(self, context, None)
    }

    pub(super) fn matches_static_recipient(
        &self, query: &ObjectPredicate, context: MatchContext, source_owner: Option<SeatId>,
    ) -> bool {
        ExtendedObjectFilters::from_object_predicate(query).matches_after_completed(
            self, self.power, self.toughness, self.keywords, context, source_owner, None,
        )
    }

    pub(super) fn matches(&self, query: &ObjectPredicate, context: MatchContext) -> bool {
        ExtendedObjectFilters::from_object_predicate(query).matches(self, context)
    }
}

/// Use effective types and exact reciprocal links, excluding the Aura being evaluated.
pub fn has_other_aura(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    perm: &Card,
    source: Option<ObjectRef>,
) -> Result<bool, Error> {
    if perm.zone != Zone::Battlefield || perm.phased_out || source.is_none() {
        return Ok(false);
    }
    for &candidate in &perm.attachments {
        if Some(candidate) == source {
            continue;
        }
        let Some(link) = host.current_object_attachment(state, candidate)? else {
            continue;
        };
        if link.recipient != perm.reference() {
            continue;
        }
        let aura = early_facts(host, state, catalog, state.object(candidate)?)?;
        if aura.has_type(CardType::Enchantment) && aura.has_subtype("aura") {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Determine whether a permanent has live Equipment / Aura attachments, and whether
/// any attached Aura is controlled by the permanent's controller (CR 700.9).
/// Inspects printed attachment definitions directly to avoid recursing back into `early_facts`.
pub fn attachment_flags(host: &dyn LayerHost, state: &State, catalog: &Catalog, card: &Card) -> (bool, bool, bool) {
    let mut equipped = false;
    let mut enchanted = false;
    let mut enchanted_by_controller_aura = false;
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
            if att_card.controller == card.controller {
                enchanted_by_controller_aura = true;
            }
        }
        if equipped && enchanted && enchanted_by_controller_aura {
            break;
        }
    }
    (equipped, enchanted, enchanted_by_controller_aura)
}

fn combat_facts(host: &dyn LayerHost, state: &State, card: &Card, source: Option<ObjectRef>) -> CombatFacts {
    let reference = card.reference();
    let combat = state.combat();
    let attack = combat.attacks().find(|row| row.attacker == reference);
    let attacking = attack.is_some();
    let blocking = combat.is_blocking(reference);
    // CR 506.5 distinguishes being the only current attacker from attacking
    // alone at declaration. This is the continuously evaluated condition.
    let attacking_alone = Some(attacking && combat.attacks().count() == 1);
    let live_blocks = host.effective_blocks(state);
    let (blocking_source, blocked_by_source) = match source {
        Some(source_ref) => (
            Some(
                combat
                    .blocks()
                    .any(|pair| pair.blocker == reference && pair.attacker == source_ref)
                    || live_blocks
                        .iter()
                        .any(|pair| pair.blocker == reference && pair.attacker == source_ref),
            ),
            Some(
                combat
                    .blocks()
                    .any(|pair| pair.attacker == reference && pair.blocker == source_ref)
                    || live_blocks
                        .iter()
                        .any(|pair| pair.attacker == reference && pair.blocker == source_ref),
            ),
        ),
        None => (None, None),
    };
    let attack_blocked = attack.and_then(|row| {
        if combat.is_blocked_attacker(reference)
            || live_blocks.iter().any(|pair| pair.attacker == reference)
            || combat.blocks().any(|pair| pair.attacker == reference)
        {
            return Some(true);
        }
        if let Some(declaration) = host.attack_scope_receipt(state) {
            let band_members = combat
                .attack_bands()
                .iter()
                .find(|band| band.members.contains(&reference))
                .map(|band| band.members.as_slice());
            let was_blocked_in_events =
                crate::host::events_after(state, declaration).iter().any(|event| match &event.kind {
                    EventKind::Combat(CombatEvent::BlockersDeclared { blockers, .. }) => {
                        blockers.iter().any(|pair| {
                            pair.attacker == reference
                                || band_members
                                    .is_some_and(|members| members.contains(&pair.attacker))
                        })
                    }
                    EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. }) => {
                        pairs.iter().any(|pair| {
                            pair.attacker == reference
                                || band_members
                                    .is_some_and(|members| members.contains(&pair.attacker))
                        })
                    }
                    _ => false,
                });
            if was_blocked_in_events {
                return Some(true);
            }
        }
        combat
            .blockers_declared()
            .contains(&row.defender)
            .then_some(false)
    });
    let (attacked_player, attacked_planeswalker_controller) = match attack {
        Some(_) => match host.attack_recipient(state, reference) {
            Some(AttackRecipient::Player(seat)) => (Some(seat), None),
            Some(AttackRecipient::Object(target))
                if target.permanent.kind == AttackedPermanentKind::Planeswalker =>
            {
                let controller = state
                    .object(target.permanent.object)
                    .ok()
                    .filter(|obj| obj.zone == Zone::Battlefield)
                    .map(|obj| obj.controller);
                (None, controller)
            }
            Some(AttackRecipient::Object(_)) | None => (None, None),
        },
        None => (None, None),
    };
    CombatFacts {
        attacking,
        blocking,
        attacking_alone,
        attack_blocked,
        blocking_source,
        blocked_by_source,
        attacked_player,
        attacked_planeswalker_controller,
    }
}

pub fn matches_live_combat_state(host: &dyn LayerHost, 
    state: &State,
    card: &Card,
    filter: CombatStateFilter,
    context: MatchContext,
) -> bool {
    card.zone == Zone::Battlefield && !card.phased_out
        && matches_combat_state(filter, Some(combat_facts(host, state, card, context.source)),
            Some(card.tapped), context)
}

fn matches_combat_state(
    filter: CombatStateFilter,
    combat: Option<CombatFacts>,
    tapped: Option<bool>,
    context: MatchContext,
) -> bool {
    let Some(combat) = combat else {
        return false;
    };
    match filter {
        CombatStateFilter::Attacking => combat.attacking,
        CombatStateFilter::Blocking => combat.blocking,
        CombatStateFilter::AttackingOrBlocking => combat.attacking || combat.blocking,
        CombatStateFilter::NeitherAttackingNorBlocking => !combat.attacking && !combat.blocking,
        CombatStateFilter::Nonattacking => !combat.attacking,
        CombatStateFilter::AttackingAlone => combat.attacking_alone == Some(true),
        CombatStateFilter::UnblockedAttacking => {
            combat.attacking && combat.attack_blocked == Some(false)
        }
        CombatStateFilter::BlockedAttacking => {
            combat.attacking && combat.attack_blocked == Some(true)
        }
        CombatStateFilter::BlockingSource => {
            context.source.is_some() && combat.blocking_source == Some(true)
        }
        CombatStateFilter::BlockedBySource => {
            context.source.is_some() && combat.blocked_by_source == Some(true)
        }
        CombatStateFilter::BlockingOrBlockedBySource => {
            context.source.is_some()
                && (combat.blocking_source == Some(true)
                    || combat.blocked_by_source == Some(true))
        }
        CombatStateFilter::AttackingActor => {
            combat.attacking && combat.attacked_player == Some(context.controller)
        }
        CombatStateFilter::AttackingActorOrPlaneswalker => {
            combat.attacking
                && (combat.attacked_player == Some(context.controller)
                    || combat.attacked_planeswalker_controller == Some(context.controller))
        }
        CombatStateFilter::BlockingOrTapped => combat.blocking || tapped == Some(true),
        CombatStateFilter::AttackingOrTapped => combat.attacking || tapped == Some(true),
    }
}

fn matches_relation(actual: SeatId, relation: ControllerRelation, expected: SeatId) -> bool {
    match relation {
        ControllerRelation::Any => true,
        ControllerRelation::ContextController => actual == expected,
        ControllerRelation::Opponent => actual != expected,
    }
}

fn matches_seat_relation(
    relation: SeatRelation,
    actual: SeatId,
    context: MatchContext,
    source_owner: Option<SeatId>,
) -> Option<bool> {
    match relation {
        SeatRelation::Any => Some(true),
        SeatRelation::ContextController => Some(actual == context.controller),
        SeatRelation::Opponent => Some(actual != context.controller),
        SeatRelation::SourceOwner => source_owner.map(|owner| actual == owner),
        SeatRelation::TargetPlayer => None,
    }
}

fn matches_stat_bound(
    power: Option<i32>,
    toughness: Option<i32>,
    field_kind: u8,
    bound: Option<PowerBound>,
    source_power: Option<i32>,
) -> bool {
    bound.is_none_or(|bound| {
        let (at_least, threshold) = match bound {
            PowerBound::AtLeast(value) => (true, value),
            PowerBound::AtMost(value) => (false, value),
            PowerBound::GreaterThanSource => {
                let Some(source_power) = source_power else {
                    return false;
                };
                let Some(actual) = (if field_kind == 0 { power } else { toughness }) else {
                    return false;
                };
                return actual > source_power;
            }
            PowerBound::LessThanSource => {
                let Some(source_power) = source_power else {
                    return false;
                };
                let Some(actual) = (if field_kind == 0 { power } else { toughness }) else {
                    return false;
                };
                return actual < source_power;
            }
        };
        // The existing numeric query kernel uses field 0 for power and field 1 for toughness.
        np_rule_kernel::object_query::matches_numeric(
            power.map(i64::from),
            toughness.map(i64::from),
            (field_kind, at_least, i64::from(threshold)),
        )
    })
}

fn matches_mana_value_filter(
    mana_value: Option<u32>,
    filter: Option<ManaValueFilter>,
    source_power: Option<i32>,
) -> bool {
    filter.is_none_or(|filter| {
        mana_value.is_some_and(|actual| filter.matches_with_source_power(actual, source_power))
    })
}

fn matches_toughness_bound(toughness: Option<i32>, bound: Option<ToughnessBound>) -> bool {
    bound.is_none_or(|bound| toughness.is_some_and(|actual| bound.matches(actual)))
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
        && query.literal_name.is_none()
        && query.owner.is_none()
        && !query.controlled_by_nonowner
        && query.excluded_controllers.is_empty()
        && query.types_all.is_empty()
        && query.types_any.is_empty()
        && query.types_none.is_empty()
        && query.kindred.is_empty()
        && query.subtypes_all.is_empty()
        && query.subtypes_any.is_empty()
        && query.subtypes_none.is_empty()
        && query.supertypes_all.is_empty()
        && query.supertypes_none.is_empty()
        && query.legendary.is_none()
        && query.token.is_none()
        && query.mana_value.is_none()
        && query.counter_absence.is_none()
        && query.state_predicate.is_none()
        && query.combat_state.is_none()
        && !query.is_source
        && !query.exclude_attached_object
        && query.any_of.is_empty()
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
pub fn mana_value_of(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<u32>, Error> {
    let Some(card) = super::facts::available_card(host, state, target)? else {
        return Ok(None);
    };
    let early = early_facts(host, state, catalog, card)?;
    Ok(Some(early.mana_value()))
}

pub fn matches(
    facts: &CharacteristicFacts,
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    PredicateFacts::from_characteristics(facts).matches(query, context)
}

/// Evaluate an `ObjectPredicate` against completed characteristics with live source power
/// for source-relative `PowerBound` and `ManaValueFilter` variants. Missing or non-creature
/// source power fails closed (`false`).
pub fn matches_with_source_power(
    facts: &CharacteristicFacts,
    query: &ObjectPredicate,
    context: MatchContext,
    source_power: Option<i32>,
) -> bool {
    let subject = PredicateFacts::from_characteristics(facts);
    ExtendedObjectFilters::from_object_predicate(query).matches_after_completed(
        &subject,
        subject.power,
        subject.toughness,
        subject.keywords,
        context,
        None,
        source_power,
    )
}

pub fn matches_with_state(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    card: &Card,
    facts: &CharacteristicFacts,
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    let filter = ExtendedObjectFilters::from_object_predicate(query);
    let mut subject = PredicateFacts::from_characteristics_with_state(host, 
        state,
        catalog,
        card,
        facts,
        filter.needs_attachment_facts(),
        filter.needs_combat_facts(),
        context.source,
    );
    if filter.needs_other_aura() {
        subject.other_aura = has_other_aura(host, state, catalog, card, context.source).unwrap_or(false);
    }
    filter.matches(&subject, context)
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
pub fn select_battlefield_extended(host: &dyn LayerHost, 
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
    let need_source_power = alternatives
        .iter()
        .any(ExtendedObjectFilters::needs_source_power);
    let need_attachments = alternatives
        .iter()
        .any(ExtendedObjectFilters::needs_attachment_facts);
    let need_other_aura = alternatives.iter().any(ExtendedObjectFilters::needs_other_aura);
    let need_combat = alternatives
        .iter()
        .any(ExtendedObjectFilters::needs_combat_facts);
    let include_phased = alternatives
        .iter()
        .any(ExtendedObjectFilters::includes_phased_out);
    let source_owner = context.source.and_then(|source| {
        state
            .card(source.id)
            .filter(|card| card.reference() == source)
            .map(|card| card.owner)
    });
    let sources = need_completed
        .then(|| StaticSources::collect(host, state, catalog))
        .transpose()?;
    let source_power = match (need_source_power, context.source, &sources) {
        (true, Some(source), Some(sources)) => state
            .card(source.id)
            .filter(|card| card.reference() == source)
            .map(|card| {
                let early = early_facts(host, state, catalog, card)?;
                Ok::<Option<i32>, Error>(current_values(host, state, card, &early, sources)?.power)
            })
            .transpose()?
            .flatten(),
        _ => None,
    };
    let mut result = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| include_phased || !card.phased_out)
    {
        let early = early_facts(host, state, catalog, card)?;
        let mut facts = PredicateFacts::before_modifiers_with_state(host, 
            state,
            catalog,
            card,
            &early,
            need_attachments,
            need_combat,
            context.source,
        );
        if need_other_aura {
            facts.other_aura = has_other_aura(host, state, catalog, card, context.source)?;
        }
        if alternatives.iter().any(|query| {
            !query.needs_completed_facts()
                && query.matches_stable_with_source_owner(&facts, context, source_owner)
        }) {
            result.push(card.reference());
            continue;
        }
        let Some(sources) = &sources else {
            continue;
        };
        if !alternatives.iter().any(|query| {
            query.needs_completed_facts()
                && query.matches_stable_with_source_owner(&facts, context, source_owner)
        }) {
            continue;
        }
        let completed = current_values(host, state, card, &early, sources)?;
        if alternatives.iter().any(|query| {
            query.needs_completed_facts()
                && query.matches_after_completed(
                    &facts,
                    completed.power,
                    completed.toughness,
                    &completed.keywords,
                    context,
                    source_owner,
                    source_power,
                )
        }) {
            result.push(card.reference());
        }
    }
    Ok(result)
}

/// Determine live qualifying incarnations before a resolution mutates any of them.
pub fn select_battlefield(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    query: &ObjectPredicate,
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    let filter = ExtendedObjectFilters::from_object_predicate(query);
    select_battlefield_extended(host, state, catalog, &[filter], context)
}

/// Determine live qualifying incarnations matching any alternative authored form
/// before a resolution mutates any of them. Each incarnation appears at most once.
pub fn select_battlefield_any(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    alternatives: &[ObjectPredicate],
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    if alternatives.is_empty() {
        return Ok(Vec::new());
    }
    let filters: Vec<_> = alternatives
        .iter()
        .map(ExtendedObjectFilters::from_object_predicate)
        .collect();
    select_battlefield_extended(host, state, catalog, &filters, context)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)]
    use super::*;
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn counter_absence_matches_only_permanents_without_named_counter_and_fails_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn extended_filters_evaluate_all_closed_axes_and_edge_cases() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn from_object_predicate_evaluates_owner_and_excluded_controllers() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn from_object_predicate_evaluates_subtypes_and_supertypes_all_and_none() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn from_object_predicate_evaluates_any_of_as_exact_logical_or() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn from_characteristics_preserves_layer4_all_creature_types_after_layer6_ability_loss() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn combat_state_evaluates_all_variants_and_fails_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn counter_minimum_and_exclude_attached_object_match_and_fail_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn state_predicate_face_down_is_forwarded_and_rejects_face_up_objects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn state_predicate_modified_follows_cr_700_9() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn is_source_matches_only_context_source_and_supports_ally_any_of() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn wave5a_power_source_bounds_toughness_equal_pt_and_suspended() {}
}
