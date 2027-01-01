use std::collections::BTreeMap;

use super::facts::CharacteristicFacts;
use super::forms::{EarlyFacts, early_facts};
use super::modifiers::{StaticSources, current_values};
use crate::game::artifacts::object_predicate::{
    CombatStateFilter, CounterMinimumFilter, KindredTypeFilter, ManaValueFilter, ToughnessBound,
};
use crate::game::artifacts::{
    CardType, Catalog, ControllerRelation, Keyword, ManaColor, ObjectPredicate, PowerBound,
    SeatRelation,
};
use crate::game::combat::{self, AttackRecipient, AttackedPermanentKind, CombatEvent};
use crate::game::events::{self, EventKind};
use crate::game::state::{AttachmentTarget, Card, ObjectKind, ObjectRef, SeatId, State, Zone};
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

    pub(super) fn before_modifiers_with_state(
        state: &State,
        catalog: &Catalog,
        card: &'a Card,
        early: &'a EarlyFacts<'_>,
        need_attachments: bool,
        need_combat: bool,
        source: Option<ObjectRef>,
    ) -> Self {
        let mut facts = Self::before_modifiers(card, early);
        facts.suspended = Some(state.has_live_suspended(card.owner, card.reference()));
        let turn = state.turn_sequence();
        facts.entered_this_turn =
            Some(card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn);
        if need_attachments {
            let (equipped, enchanted, enchanted_by_controller_aura) =
                attachment_flags(state, catalog, card);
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
            facts.combat = Some(combat_facts(state, card, source));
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

    fn from_characteristics_with_state(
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
        subject.suspended = Some(state.has_live_suspended(card.owner, card.reference()));
        subject.goaded = Some(!card.goad_designations().is_empty() || facts.declaration_rules.contains(
            &crate::game::combat::declaration_rules::DeclarationRestriction::GoadedWithoutGoader,
        ));
        subject.entered_this_turn =
            Some(card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn);
        subject.counters = Some(&card.counters);
        if need_attachments {
            let (equipped, enchanted, enchanted_by_controller_aura) =
                attachment_flags(state, catalog, card);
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
            subject.combat = Some(combat_facts(state, card, source));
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
pub(crate) fn has_other_aura(
    state: &State,
    catalog: &Catalog,
    host: &Card,
    source: Option<ObjectRef>,
) -> Result<bool, Error> {
    if host.zone != Zone::Battlefield || host.phased_out || source.is_none() {
        return Ok(false);
    }
    for &candidate in &host.attachments {
        if Some(candidate) == source {
            continue;
        }
        let Some(link) = crate::game::attachments::current_object_attachment(state, candidate)? else {
            continue;
        };
        if link.recipient != host.reference() {
            continue;
        }
        let aura = early_facts(state, catalog, state.object(candidate)?)?;
        if aura.has_type(CardType::Enchantment) && aura.has_subtype("aura") {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Determine whether a permanent has live Equipment / Aura attachments, and whether
/// any attached Aura is controlled by the permanent's controller (CR 700.9).
/// Inspects printed attachment definitions directly to avoid recursing back into `early_facts`.
pub(crate) fn attachment_flags(state: &State, catalog: &Catalog, card: &Card) -> (bool, bool, bool) {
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

fn combat_facts(state: &State, card: &Card, source: Option<ObjectRef>) -> CombatFacts {
    let reference = card.reference();
    let combat = state.combat();
    let attack = combat.attacks().find(|row| row.attacker == reference);
    let attacking = attack.is_some();
    let blocking = combat.is_blocking(reference);
    // CR 506.5 distinguishes being the only current attacker from attacking
    // alone at declaration. This is the continuously evaluated condition.
    let attacking_alone = Some(attacking && combat.attacks().count() == 1);
    let live_blocks = combat.effective_blocks();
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
        if let Some(declaration) = combat::attack_scope_receipt(state) {
            let band_members = combat
                .attack_bands()
                .iter()
                .find(|band| band.members.contains(&reference))
                .map(|band| band.members.as_slice());
            let was_blocked_in_events =
                events::events_after(state, declaration).iter().any(|event| match &event.kind {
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
        Some(_) => match combat::attack_recipient(state, reference) {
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

pub(in crate::game) fn matches_live_combat_state(
    state: &State,
    card: &Card,
    filter: CombatStateFilter,
    context: MatchContext,
) -> bool {
    card.zone == Zone::Battlefield && !card.phased_out
        && matches_combat_state(filter, Some(combat_facts(state, card, context.source)),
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
        crate::object_query::matches_numeric(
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

pub fn matches_with_state(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    facts: &CharacteristicFacts,
    query: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    let filter = ExtendedObjectFilters::from_object_predicate(query);
    let mut subject = PredicateFacts::from_characteristics_with_state(
        state,
        catalog,
        card,
        facts,
        filter.needs_attachment_facts(),
        filter.needs_combat_facts(),
        context.source,
    );
    if filter.needs_other_aura() {
        subject.other_aura = has_other_aura(state, catalog, card, context.source).unwrap_or(false);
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
        .then(|| StaticSources::collect(state, catalog))
        .transpose()?;
    let source_power = match (need_source_power, context.source, &sources) {
        (true, Some(source), Some(sources)) => state
            .card(source.id)
            .filter(|card| card.reference() == source)
            .map(|card| {
                let early = early_facts(state, catalog, card)?;
                Ok::<Option<i32>, Error>(current_values(state, card, &early, sources)?.power)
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
        let early = early_facts(state, catalog, card)?;
        let mut facts = PredicateFacts::before_modifiers_with_state(
            state,
            catalog,
            card,
            &early,
            need_attachments,
            need_combat,
            context.source,
        );
        if need_other_aura {
            facts.other_aura = has_other_aura(state, catalog, card, context.source)?;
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
        let completed = current_values(state, card, &early, sources)?;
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
        AbilityKind, CardDefinition, CardProvenance, ManaCost, activation::ActivationSpec,
        fixture_ability, fixture_catalog, fixture_catalog_v6,
    };
    use crate::game::layers::current_characteristics;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const PERMANENT: &str = "20000000-0000-0000-0000-000000000001";
    const SEAT: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);

    fn permanent_definition() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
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
            saga_final_chapter: None,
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
            name: "Predicate fixture",
            other_aura: false,
            modified: None,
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
            basic: Some(false),
            commander: Some(true),
            token: Some(false),
            tapped: Some(true),
            phased_out: Some(false),
            face_down: Some(false),
            suspended: None,
            equipped: Some(true),
            enchanted: Some(false),
            goaded: Some(true),
            entered_this_turn: Some(true),
            combat: None,
            is_source_attached_object: None,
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
        let excluded_controllers = [SeatRelation::ContextController];
        let types_all = [CardType::Creature];
        let types_none = [CardType::Land];
        let subtypes_all = ["Golem".to_owned()];
        let subtypes_none = ["Elf".to_owned()];
        let supertypes_all = ["Legendary".to_owned(), "Snow".to_owned()];
        let supertypes_none = ["World".to_owned()];
        let colors_any = [ManaColor::Red, ManaColor::Blue];
        let colors_none = [ManaColor::Black];
        let keywords_all = [Keyword::Flying];
        let keywords_none = [Keyword::Hexproof];

        let filter = ExtendedObjectFilters {
            zones: &[Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: SeatRelation::ContextController,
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
            toughness: Some(ToughnessBound::AtMost(5)),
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
        let named = ExtendedObjectFilters { literal_name: Some("Predicate fixture"), ..filter.clone() };
        let other = ExtendedObjectFilters { literal_name: Some("Other fixture"), ..filter.clone() };
        assert!(named.matches(&facts, context));
        assert!(!other.matches(&facts, context));
        let unsealed_name = ObjectPredicate { literal_name: named.literal_name.map(str::to_owned), ..Default::default() };
        assert!(!matches_source_facts(Some(facts.reference), facts.controller, facts.colors, &unsealed_name, context));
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

    fn custom_permanent_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        legendary: bool,
        snow: bool,
        world: bool,
        basic: bool,
        power: Option<i32>,
        toughness: Option<i32>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            world,
            legendary,
            snow,
            basic,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power,
            toughness,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            saga_final_chapter: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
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

    fn build_fixture_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "extended-predicate-fields".into(),
                seed: 2,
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
                cards,
            },
        )
        .unwrap()
    }

    #[test]
    fn from_object_predicate_evaluates_owner_and_excluded_controllers() {
        let catalog = fixture_catalog(vec![permanent_definition()]).unwrap();
        let state = build_fixture_state(
            &catalog,
            vec![
                FixtureCard {
                    definition: PERMANENT.into(),
                    owner: SEAT,
                    controller: SEAT,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: PERMANENT.into(),
                    owner: SEAT,
                    controller: OPPONENT,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: PERMANENT.into(),
                    owner: OPPONENT,
                    controller: SEAT,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: PERMANENT.into(),
                    owner: OPPONENT,
                    controller: OPPONENT,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let seat_cards = state.objects_in(SEAT, Zone::Battlefield);
        let opp_cards = state.objects_in(OPPONENT, Zone::Battlefield);
        let own_seat_ctrl_seat = state.card(seat_cards[0]).unwrap().reference();
        let own_opp_ctrl_seat = state.card(seat_cards[1]).unwrap().reference();
        let own_seat_ctrl_opp = state.card(opp_cards[0]).unwrap().reference();
        let own_opp_ctrl_opp = state.card(opp_cards[1]).unwrap().reference();

        let ctx_no_source = MatchContext {
            controller: SEAT,
            source: None,
        };
        let ctx_opp_owned_source = MatchContext {
            controller: SEAT,
            source: Some(own_opp_ctrl_seat),
        };

        // owner: ContextController (matches stolen SEAT-owned permanent; rejects OPPONENT-owned)
        let owner_ctx = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::ContextController),
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &owner_ctx, ctx_no_source).unwrap(),
            vec![own_seat_ctrl_seat, own_seat_ctrl_opp]
        );

        // owner: Opponent
        let owner_opp = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::Opponent),
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &owner_opp, ctx_no_source).unwrap(),
            vec![own_opp_ctrl_seat, own_opp_ctrl_opp]
        );

        // owner: SourceOwner (resolves from state/context.source; fails closed when source is None)
        let owner_src = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::SourceOwner),
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &owner_src, ctx_opp_owned_source).unwrap(),
            vec![own_opp_ctrl_seat, own_opp_ctrl_opp]
        );
        assert!(
            select_battlefield(&state, &catalog, &owner_src, ctx_no_source)
                .unwrap()
                .is_empty()
        );

        // owner: TargetPlayer fails closed (MatchContext has no target_player)
        let owner_target = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::TargetPlayer),
            ..ObjectPredicate::default()
        };
        assert!(
            select_battlefield(&state, &catalog, &owner_target, ctx_opp_owned_source)
                .unwrap()
                .is_empty()
        );

        // excluded_controllers: ContextController
        let excl_ctx = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            excluded_controllers: vec![SeatRelation::ContextController],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &excl_ctx, ctx_no_source).unwrap(),
            vec![own_seat_ctrl_opp, own_opp_ctrl_opp]
        );

        // excluded_controllers: Opponent
        let excl_opp = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            excluded_controllers: vec![SeatRelation::Opponent],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &excl_opp, ctx_no_source).unwrap(),
            vec![own_seat_ctrl_seat, own_opp_ctrl_seat]
        );

        // excluded_controllers: SourceOwner (resolves from state; fails closed when source is None)
        let excl_src = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            excluded_controllers: vec![SeatRelation::SourceOwner],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &excl_src, ctx_opp_owned_source).unwrap(),
            vec![own_seat_ctrl_seat, own_opp_ctrl_seat]
        );
        assert!(
            select_battlefield(&state, &catalog, &excl_src, ctx_no_source)
                .unwrap()
                .is_empty()
        );

        // excluded_controllers: TargetPlayer fails closed instead of silently dropping
        let excl_target = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            excluded_controllers: vec![SeatRelation::TargetPlayer],
            ..ObjectPredicate::default()
        };
        assert!(
            select_battlefield(&state, &catalog, &excl_target, ctx_opp_owned_source)
                .unwrap()
                .is_empty()
        );

        // CharacteristicFacts lacks owner, so owner filter fails closed; excluded_controllers still evaluates controller
        let facts = current_characteristics(&state, &catalog, own_seat_ctrl_seat)
            .unwrap()
            .unwrap();
        assert!(!matches(&facts, &owner_ctx, ctx_no_source));
        assert!(!matches(&facts, &excl_ctx, ctx_no_source));
        assert!(matches(&facts, &excl_opp, ctx_no_source));

        // matches_source_facts fails closed for newly wired fields
        assert!(!matches_source_facts(
            Some(own_seat_ctrl_seat),
            SEAT,
            &[ManaColor::Green],
            &owner_ctx,
            ctx_no_source,
        ));
        assert!(!matches_source_facts(
            Some(own_seat_ctrl_seat),
            SEAT,
            &[ManaColor::Green],
            &excl_opp,
            ctx_no_source,
        ));
    }

    #[test]
    fn from_object_predicate_evaluates_subtypes_and_supertypes_all_and_none() {
        const GOBLIN_WARRIOR: &str = "20000000-0000-0000-0000-000000000010";
        const ELF_WARRIOR: &str = "20000000-0000-0000-0000-000000000011";
        const LEG_SNOW: &str = "20000000-0000-0000-0000-000000000012";
        const WORLD_ENCH: &str = "20000000-0000-0000-0000-000000000013";
        const BASIC_LAND: &str = "20000000-0000-0000-0000-000000000014";

        let mut basic_land_def = custom_permanent_def(
            BASIC_LAND,
            "Basic Land",
            vec![CardType::Land],
            vec!["forest"],
            false,
            false,
            false,
            true,
            None,
            None,
        );
        basic_land_def.mana_cost = None;
        basic_land_def.colors.clear();
        basic_land_def.color_identity = vec![ManaColor::Green];
        basic_land_def.abilities = vec![fixture_ability(
            format!("{BASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Green),
            },
            Vec::new(),
            Vec::new(),
        )];

        let catalog = fixture_catalog_v6(vec![
            custom_permanent_def(
                GOBLIN_WARRIOR,
                "Goblin Warrior",
                vec![CardType::Creature],
                vec!["goblin", "warrior"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                ELF_WARRIOR,
                "Elf Warrior",
                vec![CardType::Creature],
                vec!["elf", "warrior"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                LEG_SNOW,
                "Legendary Snow Creature",
                vec![CardType::Creature],
                vec!["human"],
                true,
                true,
                false,
                false,
                Some(3),
                Some(3),
            ),
            custom_permanent_def(
                WORLD_ENCH,
                "World Enchantment",
                vec![CardType::Enchantment],
                Vec::new(),
                false,
                false,
                true,
                false,
                None,
                None,
            ),
            basic_land_def,
        ])
        .unwrap();

        let make = |def: &str| FixtureCard {
            definition: def.into(),
            owner: SEAT,
            controller: SEAT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = build_fixture_state(
            &catalog,
            vec![
                make(GOBLIN_WARRIOR),
                make(ELF_WARRIOR),
                make(LEG_SNOW),
                make(WORLD_ENCH),
                make(BASIC_LAND),
            ],
        );
        let ids = state.objects_in(SEAT, Zone::Battlefield);
        let goblin_warrior = state.card(ids[0]).unwrap().reference();
        let elf_warrior = state.card(ids[1]).unwrap().reference();
        let leg_snow = state.card(ids[2]).unwrap().reference();
        let world_ench = state.card(ids[3]).unwrap().reference();
        let basic_land = state.card(ids[4]).unwrap().reference();
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };

        // subtypes_all
        let sub_all = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["goblin".into(), "warrior".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sub_all, ctx).unwrap(),
            vec![goblin_warrior]
        );
        let gw_facts = current_characteristics(&state, &catalog, goblin_warrior)
            .unwrap()
            .unwrap();
        let ew_facts = current_characteristics(&state, &catalog, elf_warrior)
            .unwrap()
            .unwrap();
        assert!(matches(&gw_facts, &sub_all, ctx));
        assert!(!matches(&ew_facts, &sub_all, ctx));

        // subtypes_none
        let sub_none = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            subtypes_none: vec!["elf".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sub_none, ctx).unwrap(),
            vec![goblin_warrior, leg_snow]
        );
        assert!(matches(&gw_facts, &sub_none, ctx));
        assert!(!matches(&ew_facts, &sub_none, ctx));

        // supertypes_all: legendary + snow
        let sup_all = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            supertypes_all: vec!["legendary".into(), "snow".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sup_all, ctx).unwrap(),
            vec![leg_snow]
        );
        let ls_facts = current_characteristics(&state, &catalog, leg_snow)
            .unwrap()
            .unwrap();
        assert!(matches(&ls_facts, &sup_all, ctx));
        assert!(!matches(&gw_facts, &sup_all, ctx));

        // supertypes_all: basic (matches on live state; fails closed on CharacteristicFacts)
        let sup_all_basic = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            supertypes_all: vec!["basic".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sup_all_basic, ctx).unwrap(),
            vec![basic_land]
        );
        let bl_facts = current_characteristics(&state, &catalog, basic_land)
            .unwrap()
            .unwrap();
        assert!(!matches(&bl_facts, &sup_all_basic, ctx));

        // supertypes_none: world
        let sup_none_world = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            supertypes_none: vec!["world".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sup_none_world, ctx).unwrap(),
            vec![goblin_warrior, elf_warrior, leg_snow, basic_land]
        );
        let we_facts = current_characteristics(&state, &catalog, world_ench)
            .unwrap()
            .unwrap();
        assert!(matches(&gw_facts, &sup_none_world, ctx));
        assert!(!matches(&we_facts, &sup_none_world, ctx));

        // supertypes_none: basic (excludes basic land on live state; fails closed on CharacteristicFacts)
        let sup_none_basic = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            supertypes_none: vec!["basic".into()],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &sup_none_basic, ctx).unwrap(),
            vec![goblin_warrior, elf_warrior, leg_snow, world_ench]
        );
        assert!(!matches(&bl_facts, &sup_none_basic, ctx));

        // matches_source_facts fails closed for subtype and supertype filters
        for q in [&sub_all, &sub_none, &sup_all, &sup_none_world] {
            assert!(!matches_source_facts(
                Some(goblin_warrior),
                SEAT,
                &[ManaColor::Red],
                q,
                ctx,
            ));
        }
    }

    #[test]
    fn from_object_predicate_evaluates_any_of_as_exact_logical_or() {
        const BIG_CREATURE: &str = "20000000-0000-0000-0000-000000000020";
        const SMALL_CREATURE: &str = "20000000-0000-0000-0000-000000000021";
        const ARTIFACT: &str = "20000000-0000-0000-0000-000000000022";
        const ENCHANTMENT: &str = "20000000-0000-0000-0000-000000000023";

        let catalog = fixture_catalog(vec![
            custom_permanent_def(
                BIG_CREATURE,
                "Big Creature",
                vec![CardType::Creature],
                vec!["beast"],
                false,
                false,
                false,
                false,
                Some(4),
                Some(4),
            ),
            custom_permanent_def(
                SMALL_CREATURE,
                "Small Creature",
                vec![CardType::Creature],
                vec!["goblin"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                ARTIFACT,
                "Artifact",
                vec![CardType::Artifact],
                Vec::new(),
                false,
                false,
                false,
                false,
                None,
                None,
            ),
            custom_permanent_def(
                ENCHANTMENT,
                "Enchantment",
                vec![CardType::Enchantment],
                Vec::new(),
                false,
                false,
                false,
                false,
                None,
                None,
            ),
        ])
        .unwrap();

        let make = |def: &str, controller: SeatId, tapped: bool| FixtureCard {
            definition: def.into(),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let state = build_fixture_state(
            &catalog,
            vec![
                make(BIG_CREATURE, SEAT, false),
                make(SMALL_CREATURE, SEAT, false),
                make(ARTIFACT, SEAT, true),
                make(ARTIFACT, SEAT, false),
                make(ARTIFACT, OPPONENT, true),
                make(ENCHANTMENT, SEAT, false),
            ],
        );
        let seat_ids = state.objects_in(SEAT, Zone::Battlefield);
        let opp_ids = state.objects_in(OPPONENT, Zone::Battlefield);
        let big = state.card(seat_ids[0]).unwrap().reference();
        let small = state.card(seat_ids[1]).unwrap().reference();
        let tapped_art = state.card(seat_ids[2]).unwrap().reference();
        let untapped_art = state.card(seat_ids[3]).unwrap().reference();
        let opp_tapped_art = state.card(opp_ids[0]).unwrap().reference();
        let ench = state.card(seat_ids[4]).unwrap().reference();
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };

        // Pure stable OR with parent controller constraint
        let stable_any_of = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["goblin".into()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &stable_any_of, ctx).unwrap(),
            vec![small, tapped_art, untapped_art]
        );
        let small_facts = current_characteristics(&state, &catalog, small)
            .unwrap()
            .unwrap();
        let big_facts = current_characteristics(&state, &catalog, big)
            .unwrap()
            .unwrap();
        let opp_art_facts = current_characteristics(&state, &catalog, opp_tapped_art)
            .unwrap()
            .unwrap();
        assert!(matches(&small_facts, &stable_any_of, ctx));
        assert!(!matches(&big_facts, &stable_any_of, ctx));
        assert!(!matches(&opp_art_facts, &stable_any_of, ctx));

        // Mixed completed + stable OR: small (untapped 2/2 creature) MUST NOT pass via
        // branch 0's stable check combined with branch 1's empty completed check.
        let mixed_any_of = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    tapped: Some(true),
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        };
        let filter = ExtendedObjectFilters::from_object_predicate(&mixed_any_of);
        assert!(filter.needs_completed_facts());
        assert_eq!(
            select_battlefield(&state, &catalog, &mixed_any_of, ctx).unwrap(),
            vec![big, tapped_art]
        );
        // Verify non-matching candidates were excluded (big & tapped_art only)
        let selected = select_battlefield(&state, &catalog, &mixed_any_of, ctx).unwrap();
        assert!(!selected.contains(&small));
        assert!(!selected.contains(&untapped_art));
        assert!(!selected.contains(&opp_tapped_art));
        assert!(!selected.contains(&ench));

        // matches_source_facts fails closed for any_of
        assert!(!matches_source_facts(
            Some(small),
            SEAT,
            &[ManaColor::Red],
            &stable_any_of,
            ctx,
        ));
    }

    #[test]
    fn from_characteristics_preserves_layer4_all_creature_types_after_layer6_ability_loss() {
        let reference = ObjectRef {
            id: crate::game::state::ObjectId(42),
            incarnation: 1,
        };
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };
        let elf_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["elf".into()],
            ..ObjectPredicate::default()
        };
        let goblin_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["goblin".into()],
            ..ObjectPredicate::default()
        };
        let forest_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["forest".into()],
            ..ObjectPredicate::default()
        };

        // Layer 6 ability loss removed Keyword::Changeling, but Layer 4 still has all_creature_types.
        let lost_changeling = CharacteristicFacts {
            reference,
            zone: Zone::Battlefield,
            controller: SEAT,
            name: "Lost Changeling".into(),
            types: vec![CardType::Creature],
            subtypes: vec!["shapeshifter".into()],
            all_creature_types: true,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors: vec![ManaColor::Blue],
            mana_value: Some(2),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        assert!(matches(&lost_changeling, &elf_query, ctx));
        assert!(matches(&lost_changeling, &goblin_query, ctx));
        assert!(!matches(&lost_changeling, &forest_query, ctx));

        // Layer 6 Keyword::Changeling alone does not grant Layer 4 creature types.
        let keyword_only = CharacteristicFacts {
            all_creature_types: false,
            keywords: vec![Keyword::Changeling],
            ..lost_changeling.clone()
        };
        assert!(!matches(&keyword_only, &elf_query, ctx));

        // Non-creature, non-kindred objects do not gain creature subtypes even if flag is set.
        let non_creature = CharacteristicFacts {
            types: vec![CardType::Artifact],
            ..lost_changeling
        };
        assert!(!matches(&non_creature, &elf_query, ctx));
    }

    #[test]
    fn combat_state_evaluates_all_variants_and_fails_closed() {
        let reference = ObjectRef {
            id: crate::game::state::ObjectId(11),
            incarnation: 1,
        };
        let source = ObjectRef {
            id: crate::game::state::ObjectId(12),
            incarnation: 1,
        };
        let types = [CardType::Creature];
        let make_facts = |tapped: bool, combat: Option<CombatFacts>| PredicateFacts {
            name: "Predicate fixture",
            other_aura: false,
            modified: None,
            reference,
            zone: Zone::Battlefield,
            controller: OPPONENT,
            owner: Some(OPPONENT),
            types: &types,
            subtypes: &[],
            all_creature_types: false,
            legendary: false,
            snow: false,
            world: false,
            basic: Some(false),
            commander: Some(false),
            token: Some(false),
            tapped: Some(tapped),
            phased_out: Some(false),
            face_down: Some(false),
            suspended: None,
            equipped: None,
            enchanted: None,
            goaded: Some(false),
            entered_this_turn: Some(false),
            combat,
            is_source_attached_object: None,
            colors: &[],
            mana_value: Some(2),
            counters: None,
            power: Some(2),
            toughness: Some(2),
            keywords: &[],
        };
        let base_facts = make_facts(false, None);
        let ctx = MatchContext {
            controller: SEAT,
            source: Some(source),
        };
        let matches_filter = |facts: &PredicateFacts<'_>, state: CombatStateFilter, c: MatchContext| {
            ExtendedObjectFilters {
                zones: &[Zone::Battlefield],
                combat_state: Some(state),
                ..ExtendedObjectFilters::default()
            }
            .matches(facts, c)
        };

        // Fail closed for every variant when live combat facts are None.
        let all_variants = [
            CombatStateFilter::Attacking,
            CombatStateFilter::Blocking,
            CombatStateFilter::AttackingOrBlocking,
            CombatStateFilter::Nonattacking,
            CombatStateFilter::AttackingAlone,
            CombatStateFilter::UnblockedAttacking,
            CombatStateFilter::BlockedAttacking,
            CombatStateFilter::BlockingSource,
            CombatStateFilter::BlockedBySource,
            CombatStateFilter::BlockingOrBlockedBySource,
            CombatStateFilter::AttackingActor,
            CombatStateFilter::AttackingActorOrPlaneswalker,
            CombatStateFilter::BlockingOrTapped,
            CombatStateFilter::AttackingOrTapped,
        ];
        for variant in all_variants {
            assert!(
                !matches_filter(&base_facts, variant, ctx),
                "{variant:?} must fail closed when combat facts are None"
            );
            let query = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                combat_state: Some(variant),
                ..ObjectPredicate::default()
            };
            assert!(ExtendedObjectFilters::from_object_predicate(&query).needs_combat_facts());
            assert!(!matches_source_facts(Some(reference), OPPONENT, &[], &query, ctx));
        }

        // Unblocked solo attacker attacking a planeswalker controlled by SEAT.
        let attacker = make_facts(
            false,
            Some(CombatFacts {
                attacking: true,
                blocking: false,
                attacking_alone: Some(true),
                attack_blocked: Some(false),
                blocking_source: Some(false),
                blocked_by_source: Some(false),
                attacked_player: None,
                attacked_planeswalker_controller: Some(SEAT),
            }),
        );
        assert!(matches_filter(&attacker, CombatStateFilter::Attacking, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::Blocking, ctx));
        assert!(matches_filter(&attacker, CombatStateFilter::AttackingOrBlocking, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::NeitherAttackingNorBlocking, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::Nonattacking, ctx));
        assert!(matches_filter(&attacker, CombatStateFilter::AttackingAlone, ctx));
        assert!(matches_filter(&attacker, CombatStateFilter::UnblockedAttacking, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::BlockedAttacking, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::AttackingActor, ctx));
        assert!(matches_filter(&attacker, CombatStateFilter::AttackingActorOrPlaneswalker, ctx));
        assert!(!matches_filter(&attacker, CombatStateFilter::BlockingOrTapped, ctx));
        assert!(matches_filter(&attacker, CombatStateFilter::AttackingOrTapped, ctx));

        // Blocker blocking source (and nonattacking).
        let blocker = make_facts(
            false,
            Some(CombatFacts {
                attacking: false,
                blocking: true,
                attacking_alone: Some(false),
                attack_blocked: None,
                blocking_source: Some(true),
                blocked_by_source: Some(false),
                attacked_player: None,
                attacked_planeswalker_controller: None,
            }),
        );
        assert!(matches_filter(&blocker, CombatStateFilter::Blocking, ctx));
        assert!(matches_filter(&blocker, CombatStateFilter::Nonattacking, ctx));
        assert!(!matches_filter(&blocker, CombatStateFilter::NeitherAttackingNorBlocking, ctx));
        assert!(matches_filter(&blocker, CombatStateFilter::BlockingSource, ctx));
        assert!(!matches_filter(&blocker, CombatStateFilter::BlockedBySource, ctx));
        assert!(matches_filter(&blocker, CombatStateFilter::BlockingOrBlockedBySource, ctx));
        assert!(matches_filter(&blocker, CombatStateFilter::BlockingOrTapped, ctx));
        let no_source = MatchContext {
            controller: SEAT,
            source: None,
        };
        assert!(!matches_filter(&blocker, CombatStateFilter::BlockingSource, no_source));
        assert!(!matches_filter(
            &blocker,
            CombatStateFilter::BlockingOrBlockedBySource,
            no_source
        ));

        // Blocked attacker attacking SEAT directly and blocked by source.
        let blocked = make_facts(
            false,
            Some(CombatFacts {
                attacking: true,
                blocking: false,
                attacking_alone: Some(false),
                attack_blocked: Some(true),
                blocking_source: Some(false),
                blocked_by_source: Some(true),
                attacked_player: Some(SEAT),
                attacked_planeswalker_controller: None,
            }),
        );
        assert!(matches_filter(&blocked, CombatStateFilter::BlockedAttacking, ctx));
        assert!(!matches_filter(&blocked, CombatStateFilter::UnblockedAttacking, ctx));
        assert!(matches_filter(&blocked, CombatStateFilter::BlockedBySource, ctx));
        assert!(matches_filter(&blocked, CombatStateFilter::BlockingOrBlockedBySource, ctx));
        assert!(matches_filter(&blocked, CombatStateFilter::AttackingActor, ctx));
        assert!(matches_filter(&blocked, CombatStateFilter::AttackingActorOrPlaneswalker, ctx));

        // Tapped non-combatant matches *OrTapped when combat facts are present.
        let tapped_idle = make_facts(true, Some(CombatFacts::default()));
        assert!(matches_filter(&tapped_idle, CombatStateFilter::BlockingOrTapped, ctx));
        assert!(matches_filter(&tapped_idle, CombatStateFilter::AttackingOrTapped, ctx));
        assert!(matches_filter(&tapped_idle, CombatStateFilter::NeitherAttackingNorBlocking, ctx));
    }

    #[test]
    fn counter_minimum_and_exclude_attached_object_match_and_fail_closed() {
        use crate::game::artifacts::object_predicate::ObjectStatePredicate;

        let catalog = fixture_catalog_v6(vec![permanent_definition()]).unwrap();
        let make = || FixtureCard {
            definition: PERMANENT.into(),
            owner: SEAT,
            controller: SEAT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = build_fixture_state(&catalog, vec![make(), make(), make()]);
        let ids = state.objects_in(SEAT, Zone::Battlefield);
        let host = state.card(ids[0]).unwrap().reference();
        let other = state.card(ids[1]).unwrap().reference();
        let source = state.card(ids[2]).unwrap().reference();
        state.add_counters(host, "charge", 1).unwrap();
        state.add_counters(other, "charge", 2).unwrap();
        state.object_mut(source).unwrap().attached_to = Some(AttachmentTarget::Object(host));

        let min_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "charge".into(),
                    minimum: 2,
                }),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let ctx = MatchContext {
            controller: SEAT,
            source: Some(source),
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &min_query, ctx).unwrap(),
            vec![other]
        );
        assert!(!matches_source_facts(Some(other), SEAT, &[], &min_query, ctx));
        let other_chars = current_characteristics(&state, &catalog, other)
            .unwrap()
            .unwrap();
        assert!(!matches(&other_chars, &min_query, ctx));

        let exclude_host_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            exclude_attached_object: true,
            ..ObjectPredicate::default()
        };
        assert!(
            ExtendedObjectFilters::from_object_predicate(&exclude_host_query)
                .needs_attachment_facts()
        );
        assert_eq!(
            select_battlefield(&state, &catalog, &exclude_host_query, ctx).unwrap(),
            vec![other]
        );
        let no_source_ctx = MatchContext {
            controller: SEAT,
            source: None,
        };
        assert!(
            select_battlefield(&state, &catalog, &exclude_host_query, no_source_ctx)
                .unwrap()
                .is_empty()
        );
        assert!(!matches_source_facts(
            Some(other),
            SEAT,
            &[],
            &exclude_host_query,
            ctx,
        ));
        assert!(!matches(&other_chars, &exclude_host_query, ctx));
    }

    #[test]
    fn state_predicate_face_down_is_forwarded_and_rejects_face_up_objects() {
        use crate::game::artifacts::object_predicate::ObjectStatePredicate;

        let catalog = fixture_catalog_v6(vec![permanent_definition()]).unwrap();
        let make = || FixtureCard {
            definition: PERMANENT.into(),
            owner: SEAT,
            controller: SEAT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = build_fixture_state(&catalog, vec![make(), make()]);
        let ids = state.objects_in(SEAT, Zone::Battlefield);
        let face_up = state.card(ids[0]).unwrap().reference();
        let face_down = state.card(ids[1]).unwrap().reference();
        state.object_mut(face_down).unwrap().face_down = true;

        let query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                face_down: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };

        let filter = ExtendedObjectFilters::from_object_predicate(&query);
        assert_eq!(filter.face_down, Some(true));

        let selected = select_battlefield(&state, &catalog, &query, ctx).unwrap();
        assert_eq!(selected, vec![face_down]);
        assert!(!selected.contains(&face_up));

        assert!(!matches_source_facts(Some(face_down), SEAT, &[], &query, ctx));
        let face_up_chars = current_characteristics(&state, &catalog, face_up)
            .unwrap()
            .unwrap();
        assert!(!matches(&face_up_chars, &query, ctx));
    }

    #[test]
    fn state_predicate_modified_follows_cr_700_9() {
        use crate::game::artifacts::object_predicate::ObjectStatePredicate;

        const CREATURE: &str = "20000000-0000-0000-0000-000000000040";
        const EQUIPMENT: &str = "20000000-0000-0000-0000-000000000041";
        const AURA: &str = "20000000-0000-0000-0000-000000000042";

        let enchant = crate::game::artifacts::AuraEnchant {
            ability: format!("{AURA}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura_def = custom_permanent_def(
            AURA,
            "Test Aura",
            vec![CardType::Enchantment],
            vec!["aura"],
            false,
            false,
            false,
            false,
            None,
            None,
        );
        aura_def.abilities = vec![fixture_ability(
            format!("{AURA}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura_def.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            custom_permanent_def(
                CREATURE,
                "Test Creature",
                vec![CardType::Creature],
                vec!["human"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                EQUIPMENT,
                "Test Equipment",
                vec![CardType::Artifact],
                vec!["equipment"],
                false,
                false,
                false,
                false,
                None,
                None,
            ),
            aura_def,
        ])
        .unwrap();

        let make = |def: &str, controller: SeatId| FixtureCard {
            definition: def.into(),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = build_fixture_state(
            &catalog,
            vec![
                make(CREATURE, SEAT),
                make(CREATURE, SEAT),
                make(CREATURE, SEAT),
                make(CREATURE, SEAT),
                make(CREATURE, SEAT),
                make(EQUIPMENT, OPPONENT),
                make(AURA, SEAT),
                make(AURA, OPPONENT),
            ],
        );
        let seat_ids = state.objects_in(SEAT, Zone::Battlefield);
        let opp_ids = state.objects_in(OPPONENT, Zone::Battlefield);
        let plain = state.card(seat_ids[0]).unwrap().reference();
        let with_counter = state.card(seat_ids[1]).unwrap().reference();
        let equipped = state.card(seat_ids[2]).unwrap().reference();
        let own_aura_host = state.card(seat_ids[3]).unwrap().reference();
        let opp_aura_host = state.card(seat_ids[4]).unwrap().reference();
        let own_aura = state.card(seat_ids[5]).unwrap().reference();
        let opp_equipment = state.card(opp_ids[0]).unwrap().reference();
        let opp_aura = state.card(opp_ids[1]).unwrap().reference();

        state.add_counters(with_counter, "+1/+1", 1).unwrap();
        state.object_mut(opp_equipment).unwrap().attached_to =
            Some(AttachmentTarget::Object(equipped));
        state.object_mut(equipped).unwrap().attachments.insert(opp_equipment);
        state.object_mut(own_aura).unwrap().attached_to =
            Some(AttachmentTarget::Object(own_aura_host));
        state.object_mut(own_aura_host).unwrap().attachments.insert(own_aura);
        state.object_mut(opp_aura).unwrap().attached_to =
            Some(AttachmentTarget::Object(opp_aura_host));
        state.object_mut(opp_aura_host).unwrap().attachments.insert(opp_aura);

        let modified_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate {
                modified: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let unmodified_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate {
                modified: Some(false),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };

        use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition};
        let guard = PublicCondition::ObjectMatches {
            subject: ConditionSubject::Recipient,
            predicate: modified_query.clone(),
        };
        for (recipient, expected) in [
            (plain, false),
            (with_counter, true),
            (equipped, true),
            (own_aura_host, true),
            (opp_aura_host, false),
        ] {
            assert_eq!(
                crate::game::layers::public_condition_holds(
                    &state, &catalog, &guard, ctx, Some(recipient),
                ).unwrap(),
                expected
            );
        }

        let filter = ExtendedObjectFilters::from_object_predicate(&modified_query);
        assert_eq!(filter.modified, Some(true));
        assert!(filter.needs_attachment_facts());

        let modified_selected = select_battlefield(&state, &catalog, &modified_query, ctx).unwrap();
        assert_eq!(modified_selected, vec![with_counter, equipped, own_aura_host]);
        let unmodified_selected =
            select_battlefield(&state, &catalog, &unmodified_query, ctx).unwrap();
        assert_eq!(unmodified_selected, vec![plain, opp_aura_host]);

        // The wearer is controlled by SEAT, the Equipment by OPPONENT.
        let has_gear = |controller, name: &str| {
            crate::game::layers::public_condition_holds(
                &state,
                &catalog,
                &crate::game::artifacts::quantity::PublicCondition::NamedEquipmentOnControlledCreature {
                    name: name.into(),
                },
                MatchContext { controller, source: Some(own_aura) },
                Some(plain),
            ).unwrap()
        };
        assert!(has_gear(SEAT, "Test Equipment"));
        assert!(!has_gear(OPPONENT, "Test Equipment"));
        assert!(!has_gear(SEAT, "Test Aura"));
        assert!(!has_gear(SEAT, "Other Equipment"));

        assert!(!matches_source_facts(
            Some(with_counter),
            SEAT,
            &[],
            &modified_query,
            ctx,
        ));
        let counter_chars = current_characteristics(&state, &catalog, with_counter)
            .unwrap()
            .unwrap();
        assert!(!matches(&counter_chars, &modified_query, ctx));
    }

    #[test]
    fn is_source_matches_only_context_source_and_supports_ally_any_of() {
        const SELF_NON_ALLY: &str = "20000000-0000-0000-0000-000000000030";
        const OTHER_ALLY: &str = "20000000-0000-0000-0000-000000000031";
        const OTHER_NON_ALLY: &str = "20000000-0000-0000-0000-000000000032";

        let catalog = fixture_catalog_v6(vec![
            custom_permanent_def(
                SELF_NON_ALLY,
                "Self Non-Ally",
                vec![CardType::Creature],
                vec!["wizard"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                OTHER_ALLY,
                "Other Ally",
                vec![CardType::Creature],
                vec!["ally"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
            custom_permanent_def(
                OTHER_NON_ALLY,
                "Other Non-Ally",
                vec![CardType::Creature],
                vec!["goblin"],
                false,
                false,
                false,
                false,
                Some(2),
                Some(2),
            ),
        ])
        .unwrap();

        let make = |def: &str| FixtureCard {
            definition: def.into(),
            owner: SEAT,
            controller: SEAT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = build_fixture_state(
            &catalog,
            vec![make(SELF_NON_ALLY), make(OTHER_ALLY), make(OTHER_NON_ALLY)],
        );
        let ids = state.objects_in(SEAT, Zone::Battlefield);
        let self_ref = state.card(ids[0]).unwrap().reference();
        let ally_ref = state.card(ids[1]).unwrap().reference();
        let non_ally_ref = state.card(ids[2]).unwrap().reference();

        let ctx_with_source = MatchContext {
            controller: SEAT,
            source: Some(self_ref),
        };
        let ctx_no_source = MatchContext {
            controller: SEAT,
            source: None,
        };

        let self_only = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source: true,
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &self_only, ctx_with_source).unwrap(),
            vec![self_ref]
        );
        assert!(
            select_battlefield(&state, &catalog, &self_only, ctx_no_source)
                .unwrap()
                .is_empty()
        );

        let self_chars = current_characteristics(&state, &catalog, self_ref)
            .unwrap()
            .unwrap();
        let ally_chars = current_characteristics(&state, &catalog, ally_ref)
            .unwrap()
            .unwrap();
        let non_ally_chars = current_characteristics(&state, &catalog, non_ally_ref)
            .unwrap()
            .unwrap();
        assert!(matches(&self_chars, &self_only, ctx_with_source));
        assert!(!matches(&non_ally_chars, &self_only, ctx_with_source));
        assert!(!matches(&self_chars, &self_only, ctx_no_source));
        assert!(!matches_source_facts(
            Some(self_ref),
            SEAT,
            &[],
            &self_only,
            ctx_with_source,
        ));

        let ally_any_of = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: vec![
                self_only,
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["ally".into()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        };
        assert_eq!(
            select_battlefield(&state, &catalog, &ally_any_of, ctx_with_source).unwrap(),
            vec![self_ref, ally_ref]
        );
        assert_eq!(
            select_battlefield(&state, &catalog, &ally_any_of, ctx_no_source).unwrap(),
            vec![ally_ref]
        );
        assert!(matches(&self_chars, &ally_any_of, ctx_with_source));
        assert!(matches(&ally_chars, &ally_any_of, ctx_with_source));
        assert!(!matches(&non_ally_chars, &ally_any_of, ctx_with_source));
        assert!(!matches(&self_chars, &ally_any_of, ctx_no_source));
    }

    #[test]
    fn wave5a_power_source_bounds_toughness_equal_pt_and_suspended() {
        // Source-relative PowerBound fails closed without source power.
        assert!(!matches_stat_bound(
            Some(5),
            None,
            0,
            Some(PowerBound::GreaterThanSource),
            None,
        ));
        assert!(!matches_stat_bound(
            Some(1),
            None,
            0,
            Some(PowerBound::LessThanSource),
            None,
        ));
        assert!(matches_stat_bound(
            Some(5),
            None,
            0,
            Some(PowerBound::GreaterThanSource),
            Some(4),
        ));
        assert!(!matches_stat_bound(
            Some(4),
            None,
            0,
            Some(PowerBound::GreaterThanSource),
            Some(4),
        ));
        assert!(matches_stat_bound(
            Some(3),
            None,
            0,
            Some(PowerBound::LessThanSource),
            Some(4),
        ));
        assert!(!matches_stat_bound(
            Some(4),
            None,
            0,
            Some(PowerBound::LessThanSource),
            Some(4),
        ));

        // Source-relative ManaValueFilter fails closed without source power.
        assert!(!matches_mana_value_filter(
            Some(2),
            Some(ManaValueFilter::AtMostSourcePower),
            None,
        ));
        assert!(!matches_mana_value_filter(
            Some(0),
            Some(ManaValueFilter::LessThanSourcePower),
            None,
        ));
        assert!(matches_mana_value_filter(
            Some(2),
            Some(ManaValueFilter::AtMostSourcePower),
            Some(3),
        ));
        assert!(matches_mana_value_filter(
            Some(3),
            Some(ManaValueFilter::AtMostSourcePower),
            Some(3),
        ));
        assert!(!matches_mana_value_filter(
            Some(4),
            Some(ManaValueFilter::AtMostSourcePower),
            Some(3),
        ));
        assert!(!matches_mana_value_filter(
            Some(0),
            Some(ManaValueFilter::AtMostSourcePower),
            Some(-1),
        ));
        assert!(matches_mana_value_filter(
            Some(2),
            Some(ManaValueFilter::LessThanSourcePower),
            Some(3),
        ));
        assert!(!matches_mana_value_filter(
            Some(3),
            Some(ManaValueFilter::LessThanSourcePower),
            Some(3),
        ));
        let mv_le_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            mana_value: Some(ManaValueFilter::AtMostSourcePower),
            ..ObjectPredicate::default()
        };
        let mv_le_filter = ExtendedObjectFilters::from_object_predicate(&mv_le_pred);
        assert!(mv_le_filter.needs_completed_facts());
        assert!(mv_le_filter.needs_source_power());
        let gy_mv3 = CharacteristicFacts {
            reference: ObjectRef {
                id: crate::game::state::ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Graveyard,
            controller: SeatId(0),
            name: String::new(),
            types: Vec::new(),
            subtypes: Vec::new(),
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(3),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        let gy_ctx = MatchContext {
            controller: SeatId(0),
            source: None,
        };
        assert!(!matches_with_source_power(&gy_mv3, &mv_le_pred, gy_ctx, None));
        assert!(!matches_with_source_power(&gy_mv3, &mv_le_pred, gy_ctx, Some(2)));
        assert!(matches_with_source_power(&gy_mv3, &mv_le_pred, gy_ctx, Some(3)));
        assert!(matches_with_source_power(&gy_mv3, &mv_le_pred, gy_ctx, Some(4)));

        // ToughnessBound helper.
        assert!(matches_toughness_bound(
            Some(4),
            Some(ToughnessBound::AtLeast(4))
        ));
        assert!(!matches_toughness_bound(
            Some(3),
            Some(ToughnessBound::AtLeast(4))
        ));
        assert!(matches_toughness_bound(
            Some(3),
            Some(ToughnessBound::AtMost(3))
        ));
        assert!(!matches_toughness_bound(
            Some(4),
            Some(ToughnessBound::AtMost(3))
        ));
        assert!(!matches_toughness_bound(
            None,
            Some(ToughnessBound::AtMost(3))
        ));

        // equal_power_toughness & suspended in ExtendedObjectFilters.
        let reference = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let base_facts = PredicateFacts {
            name: "Predicate fixture",
            other_aura: false,
            reference,
            zone: Zone::Battlefield,
            controller: SEAT,
            owner: Some(SEAT),
            types: &[CardType::Creature],
            subtypes: &[],
            all_creature_types: false,
            legendary: false,
            snow: false,
            world: false,
            basic: Some(false),
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            face_down: Some(false),
            suspended: Some(true),
            equipped: None,
            enchanted: None,
            modified: None,
            goaded: None,
            entered_this_turn: None,
            combat: None,
            is_source_attached_object: None,
            colors: &[],
            mana_value: Some(2),
            counters: None,
            power: Some(3),
            toughness: Some(3),
            keywords: &[],
        };
        let ctx = MatchContext {
            controller: SEAT,
            source: None,
        };
        let eq_query = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            equal_power_toughness: true,
            ..ObjectPredicate::default()
        };
        assert!(ExtendedObjectFilters::from_object_predicate(&eq_query).matches(&base_facts, ctx));

        let susp_filter = ExtendedObjectFilters {
            suspended: Some(true),
            ..ExtendedObjectFilters::default()
        };
        assert!(susp_filter.matches(&base_facts, ctx));
        let not_susp_filter = ExtendedObjectFilters {
            suspended: Some(false),
            ..ExtendedObjectFilters::default()
        };
        assert!(!not_susp_filter.matches(&base_facts, ctx));
    }
}
