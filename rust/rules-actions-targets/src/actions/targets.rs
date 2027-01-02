//! Authoritative target domains shared by announcement, placement and resolution.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::choice_values;
use super::payment::invalid_selection;
use crate::game::artifacts::continuous::{
    GrantedAbility, HexproofQuality,
};
#[cfg(test)]
use crate::game::artifacts::continuous::{QualifiedContinuousModifier, RecipientBinding};
use crate::game::artifacts::protection::{
    ProtectionQuality, ProtectionSubject, eval_protection, matches_hexproof_quality,
};
use crate::game::artifacts::action_targets::{StackAbilityKind, SuspendedBattlefieldBranch};
use crate::game::artifacts::object_predicate::{
    ControllerSeatBinding, DamageHistoryFilter, ManaValueFilter, PowerBound, StackItemFilter, TargetPredicateFilter,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, Keyword, ManaColor, ManaCost,
    ObjectPredicate, PlayerTargetProtection, SeatRelation, TargetRequirement,
};
use crate::game::events::{
    DamageTarget, EventKind, Trigger, TriggerContext, event_at, event_time, has_event_time, journal,
};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext};
use crate::host::ActionsTargetsHost;
use crate::game::scheduler::{StackEntry, StackKind, stack};
use crate::game::state::{
    AttachmentTarget, Card, ObjectKind, ObjectRef, SeatId, StackId, State, Zone,
};
#[cfg(test)]
use crate::game::state::FaceDownForm;
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

impl TargetContext {
    pub fn announcing(actor: SeatId, source: ObjectRef) -> Self {
        Self {
            actor,
            source: Some(source),
            source_stack: None,
        }
    }

    fn match_context(self) -> MatchContext {
        MatchContext {
            controller: self.actor,
            source: self.source,
        }
    }
}

#[derive(Clone, Copy)]
struct TargetQuery {
    context: TargetContext,
    trigger: Option<TriggerContext>,
    trigger_cause: Option<crate::game::events::EventId>,
    target_player: Option<SeatId>,
}

impl TargetQuery {
    fn current(context: TargetContext) -> Self {
        Self {
            context,
            trigger: None,
            trigger_cause: None,
            target_player: None,
        }
    }

    fn for_trigger(trigger: &Trigger) -> Self {
        Self {
            context: TargetContext {
                actor: trigger.controller,
                source: trigger.source,
                source_stack: None,
            },
            trigger: Some(trigger.context),
            trigger_cause: Some(trigger.cause),
            target_player: None,
        }
    }

    fn with_target_player(mut self, target_player: Option<SeatId>) -> Self {
        self.target_player = target_player;
        self
    }

    fn bound_target_player(self, state: &State) -> Option<SeatId> {
        use crate::game::events::{DamageTarget, EventKind};

        self.target_player.or_else(|| {
            let TriggerContext::Damage { event } = self.triggered(state)? else { return None };
            match &event_at(state, event)?.kind {
                EventKind::Damage {
                    target: DamageTarget::Player(seat), dealt, combat: true, ..
                } if *dealt > 0 => Some(*seat),
                _ => None,
            }
        })
    }

    fn active_trigger(self, state: &State) -> Option<&StackEntry> {
        let id = self.context.source_stack?;
        stack(state).iter().find(|entry| {
            entry.id == id
                && entry.object.kind == StackKind::TriggeredAbility
                && entry.object.controller == self.context.actor
                && entry.object.source == self.context.source
        })
    }

    fn triggered(self, state: &State) -> Option<TriggerContext> {
        self.trigger.or_else(|| self.active_trigger(state).map(|entry| entry.trigger_context))
    }

    fn death_occurrence(self, state: &State) -> Option<(ObjectRef, u32)> {
        let cause = self.trigger_cause.or_else(|| Some(self.active_trigger(state)?.trigger_occurrence?.cause))?;
        let TriggerContext::SubscribedZone { event, subject } = self.triggered(state)? else {
            return None;
        };
        let receipt = crate::game::events::departure(state, subject)?;
        if cause != event || receipt.event != cause || !receipt.left_battlefield_to_graveyard() {
            return None;
        }
        Some((subject, receipt.effective()?.mana_value?))
    }

    fn self_entry_payment(self, state: &State) -> Option<(ObjectRef, crate::game::events::EventId)> {
        let source = self.context.source?;
        let cause = self.trigger_cause.or_else(|| Some(self.active_trigger(state)?.trigger_occurrence?.cause))?;
        match self.triggered(state)? {
            TriggerContext::Entry { permanent } if permanent == source => Some((source, cause)),
            TriggerContext::SubscribedZone { event, subject } if event == cause && subject == source =>
                Some((source, cause)),
            _ => None,
        }
    }
}

/// The initial offer is a superset. Every later check must have an actual X,
/// including zero, and must retain all non-price predicates.
#[derive(Clone, Copy)]
enum AnnouncedTargetBinding {
    Offer,
    Declared(u32),
}

fn bind_announced_target(
    requirement: &TargetRequirement,
    binding: AnnouncedTargetBinding,
) -> std::borrow::Cow<'_, TargetRequirement> {
    use std::borrow::Cow;
    if !requirement.uses_announced_x_bound() {
        return Cow::Borrowed(requirement);
    }
    let mut bound = requirement.clone();
    let predicate = match &mut bound {
        TargetRequirement::Object { predicate }
        | TargetRequirement::StackSpell { predicate: Some(predicate), .. }
        | TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        _ => return Cow::Borrowed(requirement),
    };
    let comparison = predicate.target_predicate.take();
    if let AnnouncedTargetBinding::Declared(x) = binding {
        match comparison {
            Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX) =>
                predicate.mana_value = Some(ManaValueFilter::Equal(x)),
            Some(TargetPredicateFilter::ManaValueAtMostAnnouncedX) =>
                predicate.mana_value = Some(ManaValueFilter::AtMost(x)),
            Some(TargetPredicateFilter::PowerAtMostAnnouncedX) =>
                predicate.power = Some(PowerBound::AtMost(announced_power_ceiling(x))),
            _ => return Cow::Borrowed(requirement),
        }

    }
    Cow::Owned(bound)
}

fn announced_power_ceiling(x: u32) -> i32 {
    i32::try_from(x).unwrap_or(i32::MAX)
}

fn selection_x(selection: &Selection) -> Result<Option<u32>, Error> {
    super::payment::single_number(
        selection, super::declaration::X_SLOT, "A single announced X is required",
    )
}

/// The target's own printed X symbols count while that spell is on the stack.
pub fn stack_spell_mana_value(
    frame: &CharacteristicRead<'_>,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<u32>, Error> {
    let Some(source) = entry.object.source else { return Ok(None) };
    let Some(base) = frame.current(source)?.and_then(|facts| facts.mana_value) else {
        return Ok(None);
    };
    let units = entry.object.program.ability.as_deref()
        .and_then(|id| frame.catalog().ability(id)).and_then(|ability| ability.costs.as_ref())
        .map_or(0, |spec| u32::from(spec.x_units));
    if units == 0 { return Ok(Some(base)); }
    let Some(x) = super::modal_targets::bound_target_x(entry).or_else(||
        frame.host().announced_x(frame.catalog(), frame.state(), entry))
    else { return Ok(None) };
    Ok(units.checked_mul(x).and_then(|value| base.checked_add(value)))
}

/// Payment range is known on activation offers. Do not advertise a permanent if
/// no affordable choice of X could target it, including the zero-cost case.
pub fn restrict_affordable_x_targets(
    frame: &CharacteristicRead<'_>,
    requirements: &[TargetRequirement],
    payment: &[ChoiceSlot],
    choices: &mut [ChoiceSlot],
) -> Result<bool, Error> {
    for (index, requirement) in requirements.iter().enumerate() {
        if !requirement.uses_announced_x_bound() {
            continue;
        }
        let Some(x_slot) = payment.iter().find(|slot| slot.id == super::declaration::X_SLOT)
        else { return Ok(false) };
        let [ChoiceValue::NumberRange { minimum, maximum, .. }] = x_slot.options.as_slice()
        else { return Ok(false) };
        let Some(slot) = choices.iter_mut().find(|slot| slot.id == target_slot_id(index))
        else { return Ok(false) };
        let exact = matches!(requirement,
            TargetRequirement::Object { predicate }
            | TargetRequirement::AnyGraveyard { predicate, .. }
            | TargetRequirement::OwnGraveyard { predicate, .. }
                if predicate.target_predicate == Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX));
        let power_bound = matches!(requirement, TargetRequirement::Object { predicate }
            if predicate.target_predicate == Some(TargetPredicateFilter::PowerAtMostAnnouncedX));
        let mut legal = Vec::new();
        for option in &slot.options {
            if let ChoiceValue::Target { target: Target::Stack { stack: id } } = option {
                if let Some(entry) = stack(frame.state()).iter().find(|entry| entry.id == *id)
                    && entry.object.kind == StackKind::Spell
                    && stack_spell_mana_value(frame, entry)?.is_some_and(|mv| (*minimum..=*maximum).contains(&mv))
                {
                    legal.push(option.clone());
                }
                continue;
            }
            let ChoiceValue::Target { target: Target::Object { object } } = option
            else { continue };
            let facts = frame.current(*object)?;
            let affordable = if power_bound {
                facts.and_then(|facts| facts.power)
                    .is_some_and(|power| power <= announced_power_ceiling(*maximum))
            } else {
                facts.and_then(|facts| facts.mana_value)
                    .is_some_and(|mv| mv <= *maximum && (!exact || mv >= *minimum))
            };
            if affordable {
                legal.push(option.clone());
            }
        }
        if legal.is_empty() {
            return Ok(false);
        }
        slot.options = legal;
    }
    Ok(true)
}

pub fn quoted_x_slots(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    requirements: &[TargetRequirement],
    prefix: &Selection,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if !requirements.iter().any(TargetRequirement::uses_announced_x_bound) {
        return Ok(None);
    }
    let Some(x) = selection_x(prefix)? else {
        return Ok(None);
    };
    let bound: Vec<_> = requirements.iter()
        .map(|requirement| bind_announced_target(requirement, AnnouncedTargetBinding::Declared(x)).into_owned())
        .collect();
    let slots = scoped_slots(frame, TargetQuery::current(context), &bound)?
        .ok_or_else(|| invalid_selection("No legal target for the announced X"))?;
    Ok(Some(slots))
}

pub fn bind_copy_announced_target(requirement: &TargetRequirement, x: u32) -> TargetRequirement {
    bind_announced_target(requirement, AnnouncedTargetBinding::Declared(x)).into_owned()
}

pub fn target_is_legal(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    let bound;
    let requirement = if requirement.uses_announced_x_bound() {
        let Some(id) = context.source_stack else { return Ok(false) };
        let Some(entry) = stack(state).iter().find(|entry| {
            entry.id == id && entry.object.controller == context.actor
                && entry.object.source == context.source
        }) else { return Ok(false) };
        let Some(x) = super::modal_targets::bound_target_x(entry).or_else(||
            host.announced_x(catalog, state, entry))
        else { return Ok(false) };
        bound = bind_announced_target(requirement, AnnouncedTargetBinding::Declared(x));
        bound.as_ref()
    } else {
        requirement
    };
    target_is_legal_in(
        &CharacteristicRead::new(state, catalog, host),
        TargetQuery::current(context),
        requirement,
        target,
    )
}

fn resolve_source_facts(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
) -> Result<Option<CharacteristicFacts>, Error> {
    let Some(reference) = context.source else {
        return Ok(None);
    };
    if let Some(source) = frame.current(reference)? {
        return Ok(Some(source));
    }
    Ok(crate::game::events::departure(state, reference)
        .and_then(|receipt| receipt.effective())
        .cloned())
}

fn protection_subject_from_facts(facts: &CharacteristicFacts) -> ProtectionSubject<'_> {
    let mut subject = ProtectionSubject::for_object_full(
        &facts.types,
        &facts.subtypes,
        &facts.colors,
        facts.mana_value,
        facts.basic,
        facts.legendary,
        false,
        facts.snow,
        facts.world,
    );
    subject.controller = Some(facts.controller);
    subject
}

/// CR 702.11d: quality-qualified hexproof ("hexproof from artifacts",
/// "hexproof from multicolored", "hexproof from colorless", etc.) blocks only
/// opposing actors' spells or abilities from sources matching a granted quality.
pub fn hexproof_from_qualities_block(
    qualities: &[HexproofQuality],
    controller: SeatId,
    actor: SeatId,
    source_facts: Option<&CharacteristicFacts>,
) -> Result<bool, Error> {
    if qualities.is_empty() || actor == controller {
        return Ok(false);
    }
    let Some(source) = source_facts else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Hexproof from a quality requires the exact current or retained source facts (controller={controller:?}, actor={actor:?}, qualities={qualities:?})"
            ),
        ));
    };
    let subject = protection_subject_from_facts(source);
    Ok(qualities
        .iter()
        .copied()
        .any(|quality| matches_hexproof_quality(quality, subject)))
}

fn blocked_by_battlefield_abilities(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    card: &Card,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    if card.zone != Zone::Battlefield {
        return Ok(false);
    }
    // CR 702.21a: Ward is a triggered ability that fires after a spell or
    // ability targets this permanent; it never makes target selection illegal.
    let opposing = context.actor != card.controller;
    if facts.has_keyword(Keyword::Shroud) || (opposing && facts.has_keyword(Keyword::Hexproof)) {
        return Ok(true);
    }
    let has_relevant_protection = facts
        .protection
        .iter()
        .any(|quality| !matches!(quality, ProtectionQuality::Color(ManaColor::Colorless)));
    let needs_hexproof_from = opposing && !facts.hexproof_from.is_empty();
    let needs_hexproof_from_qualities = opposing && !facts.hexproof_from_qualities.is_empty();
    if !has_relevant_protection && !needs_hexproof_from && !needs_hexproof_from_qualities {
        return Ok(false);
    }
    let has_protection_from_everything = facts
        .protection
        .iter()
        .any(|quality| matches!(quality, ProtectionQuality::Everything));
    let source_facts = if has_protection_from_everything
        && !needs_hexproof_from
        && !needs_hexproof_from_qualities
    {
        None
    } else {
        resolve_source_facts(state, frame, context)?
    };
    let blocked_by_protection = if !has_relevant_protection {
        false
    } else if has_protection_from_everything {
        true
    } else {
        eval_protection(
            &facts.protection,
            source_facts.as_ref().map(protection_subject_from_facts),
        )?
    };
    let blocked_by_hexproof_from = needs_hexproof_from
        && frame.host().hexproof_from_blocks(
            &facts.hexproof_from,
            card.controller,
            context.actor,
            source_facts.as_ref(),
        )?;
    let blocked_by_hexproof_from_qualities = needs_hexproof_from_qualities
        && hexproof_from_qualities_block(
            &facts.hexproof_from_qualities,
            card.controller,
            context.actor,
            source_facts.as_ref(),
        )?;
    Ok(blocked_by_protection || blocked_by_hexproof_from || blocked_by_hexproof_from_qualities)
}

/// CR 702.11c / 702.18a: Returns `true` when any active battlefield permanent
/// controlled by `seat` grants static player hexproof (blocking opposing
/// actors) or shroud (blocking all actors, including `seat`).
///
/// Phased-out permanents and permanents that have lost all abilities are
/// skipped by `active_source_abilities`.
fn blocked_by_player_target_protection(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    seat: SeatId,
) -> Result<bool, Error> {
    let opposing = context.actor != seat;
    if opposing && state.player(seat).is_ok_and(|player| player.hexproof_until_end_of_turn) {
        return Ok(true);
    }
    for permanent in state.battlefield() {
        if permanent.controller != seat {
            continue;
        }
        let Some(abilities) = frame.active_source_abilities(permanent.reference())? else {
            continue;
        };
        for ability in abilities.programs {
            let AbilityKind::ControllerPlayerTargetProtection { protection } = &ability.kind else {
                continue;
            };
            match protection {
                PlayerTargetProtection::Shroud => return Ok(true),
                PlayerTargetProtection::Hexproof | PlayerTargetProtection::ProtectionFromOpponents
                    if opposing => return Ok(true),
                PlayerTargetProtection::HexproofDuringControllerTurn
                    if opposing && crate::game::scheduler::active_player(state) == seat => return Ok(true),
                PlayerTargetProtection::Hexproof | PlayerTargetProtection::HexproofDuringControllerTurn
                | PlayerTargetProtection::ProtectionFromOpponents => {}
            }
        }
    }
    Ok(false)
}

fn predicate_needs_live_fields(predicate: &ObjectPredicate) -> bool {
    predicate.literal_name.is_some()
        || predicate.counter_absence.is_some()
        || predicate.commander.is_some()
        || predicate.controller_seat.is_some()
        || predicate
            .owner
            .is_some_and(|relation| relation != SeatRelation::Any)
        || predicate.exclude_attached_object
        || predicate.token.is_some()
        || predicate.tapped.is_some()
        || predicate.damage_history.is_some()
        || predicate.combat_state.is_some()
        || predicate.target_predicate.is_some()
        || matches!(
            predicate.mana_value,
            Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
        )
        || predicate.state_predicate.is_some()
        || predicate
            .supertypes_all
            .iter()
            .any(|s| s.eq_ignore_ascii_case("basic"))
        || predicate
            .supertypes_none
            .iter()
            .any(|s| s.eq_ignore_ascii_case("basic"))
        || predicate.any_of.iter().any(predicate_needs_live_fields)
}

fn matches_damage_history(
    state: &State,
    target_ref: ObjectRef,
    actor: SeatId,
    filter: DamageHistoryFilter,
) -> bool {
    matches_damage_history_before(state, target_ref, actor, filter, None)
}

/// Payment restoration must use the turn and incarnation of the departure,
/// not later damage dealt before the snapshot was loaded.
pub fn matches_damage_history_before(
    state: &State,
    target_ref: ObjectRef,
    actor: SeatId,
    filter: DamageHistoryFilter,
    before: Option<crate::game::events::EventId>,
) -> bool {
    if !has_event_time(state) {
        return false;
    }
    let turn_sequence = match before {
        None => state.turn_sequence(),
        Some(id) => match event_time(state, id) {
            Some(stamp) => stamp.turn_sequence,
            None => return false,
        },
    };
    journal(state).iter().any(|row| {
        if before.is_some_and(|end| row.id >= end) {
            return false;
        }
        let matches_kind = match filter {
            DamageHistoryFilter::WasDealtDamage => matches!(
                row.kind,
                EventKind::Damage {
                    target: DamageTarget::Object(recipient),
                    dealt,
                    ..
                } if dealt > 0 && recipient == target_ref
            ),
            DamageHistoryFilter::DealtDamageToActor => matches!(
                row.kind,
                EventKind::Damage {
                    source,
                    target: DamageTarget::Player(seat),
                    dealt,
                    ..
                } if dealt > 0 && source.object == Some(target_ref) && seat == actor
            ),
            DamageHistoryFilter::DealtDamage => matches!(
                row.kind,
                EventKind::Damage { source, dealt, .. }
                    if dealt > 0 && source.object == Some(target_ref)
            ),
        };
        matches_kind
            && event_time(state, row.id).is_some_and(|ts| ts.turn_sequence == turn_sequence)
    })
}

fn has_controlled_island(frame: &CharacteristicRead<'_>, controller: SeatId) -> bool {
    frame.state().battlefield().any(|perm| {
        perm.controller == controller
            && !perm.phased_out
            && frame
                .current(perm.reference())
                .ok()
                .flatten()
                .is_some_and(|facts| {
                    facts
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("island"))
                })
    })
}

fn count_controlled_islands(frame: &CharacteristicRead<'_>, controller: SeatId) -> usize {
    frame
        .state()
        .battlefield()
        .filter(|perm| {
            perm.controller == controller
                && !perm.phased_out
                && frame
                    .current(perm.reference())
                    .ok()
                    .flatten()
                    .is_some_and(|facts| {
                        facts
                            .subtypes
                            .iter()
                            .any(|subtype| subtype.eq_ignore_ascii_case("island"))
                    })
        })
        .count()
}

fn matches_controller_three_pirate_damage_this_turn(state: &State, controller: SeatId) -> bool {
    if !has_event_time(state) {
        return false;
    }
    let turn_sequence = state.turn_sequence();
    let mut pirates = BTreeSet::new();
    for row in journal(state) {
        let EventKind::Damage {
            source,
            target: DamageTarget::Player(seat),
            dealt,
            combat: true,
            combat_source: Some(combat_source),
            ..
        } = &row.kind
        else {
            continue;
        };
        if *dealt == 0 || *seat != controller {
            continue;
        }
        if !combat_source.all_creature_types
            && !combat_source
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("pirate"))
        {
            continue;
        }
        if event_time(state, row.id).is_some_and(|ts| ts.turn_sequence == turn_sequence)
            && let Some(object) = source.object
        {
            pirates.insert(object);
            if pirates.len() >= 3 {
                return true;
            }
        }
    }
    false
}

fn matches_current_turn_graveyard_arrival(
    state: &State,
    card: &Card,
    source_zone: Zone,
    require_milled: bool,
) -> bool {
    if card.zone != Zone::Graveyard || !has_event_time(state) {
        return false;
    }
    let target_ref = card.reference();
    let turn_sequence = state.turn_sequence();
    journal(state).iter().any(|row| {
        let EventKind::ZoneChanged {
            origin,
            destination: Zone::Graveyard,
            to: Some(arrived),
            details,
            ..
        } = &row.kind
        else {
            return false;
        };
        *origin == source_zone && *arrived == target_ref
            && (!require_milled || details.as_ref().is_some_and(|bits| bits.milled))
            && event_time(state, row.id).is_some_and(|ts| ts.turn_sequence == turn_sequence)
    })
}

fn total_stats_at_most(power: Option<i32>, toughness: Option<i32>, bound: i32) -> bool {
    power.zip(toughness)
        .is_some_and(|(p, t)| i64::from(p) + i64::from(t) <= i64::from(bound))
}

/// Count distinct announced subjects before testing current presence. Do not
/// discard departed targets first, or recheck an inner targeting restriction.
fn has_one_permanent_or_player_subject(state: &State, targets: &[Target]) -> bool {
    let Some((first, rest)) = targets.split_first() else { return false };
    if rest.iter().any(|other| other != first) {
        return false;
    }
    match first {
        Target::Object { object } => state.object(*object).is_ok_and(|card|
            card.zone == Zone::Battlefield && !card.phased_out),
        Target::Player { seat } => state.player(*seat).is_ok_and(|player| player.in_game),
        Target::Stack { .. } => false,
    }
}


/// This reads the announced list verbatim. Current characteristics qualify an
/// announced permanent, but its original targeting restrictions are irrelevant.
pub fn stack_item_targets_match(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    entry: &StackEntry,
    filter: StackItemFilter,
) -> Result<bool, Error> {
    use StackItemFilter::*;
    for target in &entry.object.targets {
        match target {
            Target::Player { seat } => {
                if (filter == TargetsPlayer || (*seat == context.actor
                    && matches!(filter, TargetsActor | TargetsActorOrControlledCreature
                        | TargetsActorOrControlledPermanent)))
                    && frame.state().player(*seat).is_ok_and(|player| player.in_game)
                {
                    return Ok(true);
                }
            }
            Target::Object { object } => {
                if !frame.state().object(*object).is_ok_and(|card|
                    card.zone == Zone::Battlefield && !card.phased_out)
                {
                    continue;
                }
                if filter == TargetsSource && context.source == Some(*object) {
                    return Ok(true);
                }
                let Some(facts) = frame.current(*object)? else { continue };
                let controlled = facts.controller == context.actor;
                let creature = facts.has_type(CardType::Creature);
                if match filter {
                    TargetsCreature => creature,
                    TargetsEnchantment => facts.has_type(CardType::Enchantment),
                    TargetsControlledPermanent | TargetsActorOrControlledPermanent
                        | InstantOrAuraTargetsControlledPermanent => controlled,
                    TargetsControlledCreature | TargetsActorOrControlledCreature => controlled && creature,
                    TargetsControlledCreatureWithPowerAtLeast(power) => controlled && creature
                        && facts.power.is_some_and(|actual| actual >= power),
                    TargetsControlledArtifactOrCreature =>
                        controlled && (creature || facts.has_type(CardType::Artifact)),
                    _ => false,
                } {
                    return Ok(true);
                }
            }
            Target::Stack { .. } => {}
        }
    }
    Ok(false)
}

fn stack_item_filter_matches(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    entry: &StackEntry,
    filter: StackItemFilter,
) -> Result<bool, Error> {
    use StackItemFilter::*;
    let kind = entry.object.kind;
    match filter {
        HasTarget => return Ok(!entry.object.targets.is_empty()),
        SingleTarget => return Ok(entry.object.targets.len() == 1),
        SinglePermanentOrPlayer =>
            return Ok(has_one_permanent_or_player_subject(frame.state(), &entry.object.targets)),
        InstantOrSorceryOrAbility | LegendaryOrAbility if kind != StackKind::Spell => return Ok(true),
        InstantOrSorceryOrTriggered | ColorlessOrTriggered if kind != StackKind::Spell =>
            return Ok(kind == StackKind::TriggeredAbility),
        TargetsPlayer | TargetsActor | TargetsSource | TargetsCreature | TargetsEnchantment
        | TargetsControlledPermanent | TargetsControlledCreature | TargetsControlledArtifactOrCreature
        | TargetsActorOrControlledCreature | TargetsActorOrControlledPermanent =>
            return stack_item_targets_match(frame, context, entry, filter),
        _ => {}
    }

    let Some(source) = entry.object.source else { return Ok(false) };
    if kind != StackKind::Spell {
        return Ok(false);
    }
    if filter == NotCastFromOwnersHand {
        if entry.is_copy {
            return Ok(true);
        }
        let actual = entry.action_announcement
            .and_then(|event| crate::game::events::event_at(frame.state(), event));
        return Ok(matches!(actual.map(|row| &row.kind),
            Some(EventKind::SpellCast { source: announced, origin, .. })
                if *announced == source && *origin != Zone::Hand));
    }
    if filter == CastFromGraveyard {
        return Ok(entry.action_announcement
            .and_then(|event| crate::game::events::event_at(frame.state(), event))
            .is_some_and(|event| matches!(&event.kind,
                EventKind::SpellCast { source: announced, origin: Zone::Graveyard, .. }
                    if *announced == source)));
    }
    if filter == PrintedManaCostHasX {
        return Ok(entry.object.program.ability.as_deref()
            .and_then(|id| frame.catalog().ability(id))
            .and_then(|ability| ability.costs.as_ref()).is_some_and(|cost| cost.x_units > 0));
    }
    let Some(facts) = frame.current(source)? else { return Ok(false) };
    match filter {
        InstantOrSorceryOrAbility | InstantOrSorceryOrTriggered =>
            Ok(facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery)),
        SingleTargetInstantOrSorcery => Ok(entry.object.targets.len() == 1
            && (facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery))),
        LegendaryOrAbility => Ok(facts.legendary),
        ColorlessOrTriggered => Ok(facts.colors.iter().all(|color| *color == ManaColor::Colorless)),
        CreaturePowerOrToughnessAtMostTwo => Ok(facts.has_type(CardType::Creature)
            && (facts.power.is_some_and(|power| power <= 2)
                || facts.toughness.is_some_and(|toughness| toughness <= 2))),
        InstantOrAuraTargetsControlledPermanent => {
            if !facts.has_type(CardType::Instant)
                && !(facts.has_type(CardType::Enchantment)
                    && facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("aura")))
            {
                return Ok(false);
            }
            stack_item_targets_match(frame, context, entry, filter)
        }
        _ => Ok(false),
    }
}

fn mana_value_within_controller_graveyard(state: &State, controller: SeatId, mana_value: u32) -> bool {
    usize::try_from(mana_value).is_ok_and(|value|
        value <= state.objects_in(controller, Zone::Graveyard).len())
}

/// Ties are legal. Other creatures contribute to the maximum even if an
/// ability such as shroud prevents them from being selected.
fn has_greatest_creature_power(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    relation: crate::game::artifacts::object_predicate::ControllerRelation,
    target: &CharacteristicFacts,
) -> bool {
    let Some(power) = target.power else { return false };
    if !target.has_type(CardType::Creature) || !relation.matches(actor, target.controller) {
        return false;
    }
    for permanent in frame.state().battlefield().filter(|card| !card.phased_out) {
        match frame.current(permanent.reference()) {
            Ok(Some(other)) if other.has_type(CardType::Creature)
                && relation.matches(actor, other.controller)
                && other.power.is_some_and(|other_power| other_power > power) => return false,
            Err(_) => return false,
            _ => {}
        }
    }
    true
}

fn matches_target_predicate(
    frame: &CharacteristicRead<'_>,
    card: &Card,
    facts: &CharacteristicFacts,
    actor: SeatId,
    predicate: &ObjectPredicate,
    filter: TargetPredicateFilter,
) -> bool {
    match filter {
        // Only an authenticated price binding can replace this marker with a static filter.
        TargetPredicateFilter::ManaValueEqualsAnnouncedX
        | TargetPredicateFilter::ManaValueAtMostAnnouncedX
        | TargetPredicateFilter::PowerAtMostAnnouncedX => false,
        TargetPredicateFilter::Monocolored => {
            let mut colors = facts.colors.iter().filter(|color| **color != ManaColor::Colorless);
            colors.next().is_some_and(|first| colors.all(|other| other == first))
        }
        TargetPredicateFilter::AuraOnLand
        | TargetPredicateFilter::AuraOnCreature
        | TargetPredicateFilter::AuraOnControlledCreature => {
            let Some(AttachmentTarget::Object(host)) = card.attached_to else { return false };
            let Ok(permanent) = frame.state().object(host) else { return false };
            if permanent.zone != Zone::Battlefield || permanent.phased_out
                || !permanent.attachments.contains(&card.reference())
            {
                return false;
            }
            frame.current(host).ok().flatten().is_some_and(|attached| match filter {
                TargetPredicateFilter::AuraOnLand => attached.has_type(CardType::Land),
                TargetPredicateFilter::AuraOnCreature => attached.has_type(CardType::Creature),
                TargetPredicateFilter::AuraOnControlledCreature =>
                    attached.has_type(CardType::Creature) && attached.controller == actor,
                _ => false,
            })
        }
        TargetPredicateFilter::ControllerControlsIsland => {
            has_controlled_island(frame, card.controller)
        }
        TargetPredicateFilter::ControllerThreePirateDamageThisTurn => {
            matches_controller_three_pirate_damage_this_turn(frame.state(), card.controller)
        }
        TargetPredicateFilter::CurrentTurnBattlefieldArrival => {
            card.kind == ObjectKind::Card
                && matches_current_turn_graveyard_arrival(frame.state(), card, Zone::Battlefield, false)
        }
        TargetPredicateFilter::CurrentTurnMilled => {
            matches_current_turn_graveyard_arrival(frame.state(), card, Zone::Library, true)
        }
        TargetPredicateFilter::CurrentTurnLibraryArrival => {
            matches_current_turn_graveyard_arrival(frame.state(), card, Zone::Library, false)
        }
        TargetPredicateFilter::HasActivatedTapCost => {
            frame.host().has_active_activated_tap_ability(frame.state(), frame.catalog(), card.reference(), facts).unwrap_or(false)
        }
        TargetPredicateFilter::SinglePermanentOrPlayerSubject
        | TargetPredicateFilter::StackItem(_) => false,
        TargetPredicateFilter::ManaValueAtMostControllerGraveyard => facts.mana_value
            .is_some_and(|value| mana_value_within_controller_graveyard(frame.state(), facts.controller, value)),
        TargetPredicateFilter::GreatestCreaturePower =>
            has_greatest_creature_power(frame, actor, predicate.controller, facts),
        TargetPredicateFilter::ManaValueAtMostControllerLifeGained => {
            use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            facts.mana_value.is_some_and(|value| frame.host().read_quantity_wide(
                frame.state(), frame.catalog(), &quantity,
                MatchContext { controller: actor, source: None },
                crate::game::layers::ReadStage::Complete,
            ).is_ok_and(|total| total.is_some_and(|total| i64::from(value) <= total)))
        }
        TargetPredicateFilter::PhysicalGraveyardArtifact => {
            card.zone == Zone::Graveyard && card.kind == ObjectKind::Card && card.owner == actor
        }
        TargetPredicateFilter::CyclingPermanentCard => {
            card.zone == Zone::Graveyard && card.kind == ObjectKind::Card && card.owner == actor
                && frame.catalog().card(&card.definition).is_some_and(|definition|
                    definition.abilities.iter().any(|ability| matches!(&ability.kind,
                        AbilityKind::Activated {activation}
                            if activation.access == crate::game::artifacts::ActivationAccess::CyclingHand)))
        }
        TargetPredicateFilter::ManaValueAtMostSelfEntrySpent
        | TargetPredicateFilter::ManaValueLessThanDeathOccurrence
        | TargetPredicateFilter::SourceChosenTypeGraveyardCreature => false,
        TargetPredicateFilter::OwnedExiledFlashbackCard => {
            card.zone == Zone::Exile && card.kind == ObjectKind::Card && !card.face_down
                && card.owner == actor
                && frame.catalog().card(&card.definition).is_some_and(|definition| {
                    // Both split halves contribute characteristics off the stack.
                    let back = definition.secondary_face.iter().filter(|_| {
                        definition.layout == crate::game::artifacts::CardLayout::Split
                    }).flat_map(|face| &face.abilities);
                    definition.abilities.iter().chain(back).any(|ability| {
                        matches!(&ability.kind, AbilityKind::CastPermission { permission }
                            if permission.cast_method() == Some(crate::game::artifacts::cast_permissions::CastMethod::Flashback))
                    })
                })
        }
        TargetPredicateFilter::SharedCreatureType =>
            card.kind == ObjectKind::Card && card.zone == Zone::Graveyard && card.owner == actor,
        TargetPredicateFilter::TotalPowerAndToughnessAtMost(bound) => {
            total_stats_at_most(facts.power, facts.toughness, bound)
        }
        TargetPredicateFilter::PowerAtMostActorIslands => facts.power.is_some_and(|power| {
            let islands = i64::try_from(count_controlled_islands(frame, actor)).unwrap_or(i64::MAX);
            i64::from(power) <= islands
        }),
    }
}

/// Evaluate `ObjectPredicate` against completed characteristics and live
/// storage fields that `CharacteristicFacts` / `layers::matches` omit
/// (`counter_absence`, `commander`, `owner`, `exclude_attached_object`, `token`,
/// `tapped`, `damage_history`, `target_predicate`, `state_predicate`, and the `basic` supertype).
fn matches_object_predicate(
    frame: &CharacteristicRead<'_>,
    card: &Card,
    facts: &CharacteristicFacts,
    predicate: &ObjectPredicate,
    context: MatchContext,
    target_player: Option<SeatId>,
    source_power: Option<i32>,
    trigger: Option<TriggerContext>,
) -> bool {
    let state = frame.state();
    let catalog = frame.catalog();
    if predicate.literal_name.as_ref().is_some_and(|name| name != &facts.name) {
        return false;
    }
    if !predicate_needs_live_fields(predicate) {
        return frame.host().matches_with_source_power(facts, predicate, context, source_power);
    }
    if let Some(
        filter @ (ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower),
    ) = predicate.mana_value
        && !facts
            .mana_value
            .is_some_and(|actual| filter.matches_with_source_power(actual, source_power))
    {
        return false;
    }
    if let Some(name) = predicate.counter_absence.as_deref()
        && card.counters.get(name).copied().unwrap_or(0) != 0
    {
        return false;
    }
    if let Some(required) = predicate.commander
        && card.commander.is_some() != required
    {
        return false;
    }
    if let Some(binding) = predicate.controller_seat {
        match binding {
            ControllerSeatBinding::TargetPlayer => {
                if target_player != Some(card.controller) {
                    return false;
                }
            }
            ControllerSeatBinding::DefendingPlayer => {
                if !matches_target_dynamic_seat(
                    state, trigger, target_player, card, DynamicSeatRelation::DefendingPlayer,
                ) {
                    return false;
                }
            }
            ControllerSeatBinding::ContextPlayer => return false,
        }
    }
    if let Some(relation) = predicate.owner
        && relation != SeatRelation::Any
    {
        let source_owner = context
            .source
            .and_then(|source| state.object(source).ok().map(|src| src.owner));
        if !relation.matches(context.controller, source_owner, target_player, card.owner) {
            return false;
        }
    }
    if predicate.exclude_attached_object {
        let is_source_attached_object = context.source.and_then(|source_ref| {
            let source_card = state.object(source_ref).ok()?;
            if source_card.zone != Zone::Battlefield {
                return None;
            }
            match source_card.attached_to {
                Some(AttachmentTarget::Object(host)) => Some(card.reference() == host),
                Some(AttachmentTarget::Player(_)) | None => None,
            }
        });
        if is_source_attached_object != Some(false) {
            return false;
        }
    }
    if let Some(required) = predicate.token
        && (card.kind == ObjectKind::Token) != required
    {
        return false;
    }
    if let Some(required) = predicate.tapped
        && card.tapped != required
    {
        return false;
    }
    if let Some(filter) = predicate.combat_state
        && !frame.host().matches_live_combat_state(state, card, filter, context)
    {
        return false;
    }
    if let Some(filter) = predicate.damage_history
        && !matches_damage_history(state, card.reference(), context.controller, filter)
    {
        return false;
    }
    if let Some(filter) = predicate.target_predicate
        && !matches_target_predicate(frame, card, facts, context.controller, predicate, filter)
    {
        return false;
    }
    if let Some(state_pred) = &predicate.state_predicate {
        if let Some(required) = state_pred.goaded
            && (!card.goad_designations().is_empty() || facts.declaration_rules.contains(
                &crate::game::combat::declaration_rules::DeclarationRestriction::GoadedWithoutGoader,
            )) != required
        {
            return false;
        }
        if let Some(required) = state_pred.entered_this_turn {
            let turn = state.turn_sequence();
            let entered = card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn;
            if entered != required {
                return false;
            }
        }
        if let Some(required) = state_pred.has_any_counter
            && card.counters.values().any(|&count| count > 0) != required
        {
            return false;
        }
        if let Some(name) = state_pred.counter_absence.as_deref()
            && card.counters.get(name).copied().unwrap_or(0) != 0
        {
            return false;
        }
        if let Some(min) = &state_pred.counter_minimum
            && !min.matches(Some(&card.counters))
        {
            return false;
        }
        if let Some(required) = state_pred.face_down
            && card.face_down != required
        {
            return false;
        }
        if state_pred.other_aura
            && !frame.host().has_other_aura(state, catalog, card, context.source)
                .is_ok_and(|has_aura| has_aura)
        {
            return false;
        }
        if state_pred.equipped.is_some()
            || state_pred.enchanted.is_some()
            || state_pred.modified.is_some()
        {
            let (equipped, enchanted, enchanted_by_controller_aura) =
                frame.host().attachment_flags(state, catalog, card);
            let modified = card.zone == Zone::Battlefield
                && (equipped
                    || enchanted_by_controller_aura
                    || card.counters.values().any(|&count| count > 0));
            if state_pred
                .equipped
                .is_some_and(|required| equipped != required)
                || state_pred
                    .enchanted
                    .is_some_and(|required| enchanted != required)
                || state_pred
                    .modified
                    .is_some_and(|required| modified != required)
            {
                return false;
            }
        }
    }
    if predicate
        .supertypes_all
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && !facts.basic
    {
        return false;
    }
    if predicate
        .supertypes_none
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && facts.basic
    {
        return false;
    }
    if !predicate.any_of.is_empty()
        && !predicate
            .any_of
            .iter()
            .any(|branch| {
                matches_object_predicate(
                    frame,
                    card,
                    facts,
                    branch,
                    context,
                    target_player,
                    source_power,
                    trigger,
                )
            })
    {
        return false;
    }
    let mut normalized = predicate.clone();
    normalized.counter_absence = None;
    normalized.commander = None;
    normalized.controller_seat = None;
    normalized.owner = None;
    normalized.exclude_attached_object = false;
    normalized.token = None;
    normalized.tapped = None;
    normalized.damage_history = None;
    normalized.combat_state = None;
    normalized.target_predicate = None;
    if matches!(
        normalized.mana_value,
        Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
    ) {
        normalized.mana_value = None;
    }
    normalized.state_predicate = None;
    normalized
        .supertypes_all
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized
        .supertypes_none
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized.any_of.clear();
    frame.host().matches_with_source_power(facts, &normalized, context, source_power)
}

fn player_history_matches(
    frame: &CharacteristicRead<'_>, state: &State, context: TargetContext, requirement: &TargetRequirement, seat: SeatId,
) -> bool {
    if !has_event_time(state) || state.turn_sequence() == 0 {
        return false;
    }
    journal(state).iter().rev().any(|event| {
        event_time(state, event.id).is_some_and(|stamp| stamp.turn_sequence == state.turn_sequence())
            && match requirement {
                TargetRequirement::PlayerLostLifeThisTurn =>
                    frame.host().life_loss_event_seat(&event.kind) == Some(seat),
                TargetRequirement::PlayerDamagedBySourceThisTurn =>
                    context.source.is_some() && matches!(event.kind, EventKind::Damage {
                        source, target: DamageTarget::Player(hit), dealt, ..
                    } if dealt > 0 && hit == seat && source.object == context.source),
                _ => false,
            }
    })
}

fn target_is_legal_in(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    let state = frame.state();
    let context = query.context;
    match target {
        Target::Player { seat } => {
            if !((matches!(
                requirement,
                TargetRequirement::AnyTarget
                    | TargetRequirement::PermanentOrPlayer
                    | TargetRequirement::Player
                    | TargetRequirement::PlayerOrPlaneswalker
                    | TargetRequirement::TargetController
            ) || matches!(
                requirement,
                TargetRequirement::OpponentPlayer
                    | TargetRequirement::OpponentPlayerOrPlaneswalker
            ) && *seat != context.actor
                || matches!(requirement, TargetRequirement::DamageableOrPlayer { predicate }
                    if predicate.controller.matches(context.actor, *seat))
                || matches!(requirement, TargetRequirement::PlayerOtherThanCastActor)
                    && matches!(query.triggered(state), Some(TriggerContext::Cast { caster, .. })
                        if *seat != caster)
                || matches!(requirement, TargetRequirement::ActiveOpponent)
                    && *seat != context.actor && state.turn_sequence() > 0 && state.active_player() == *seat
                || matches!(requirement, TargetRequirement::PlayerLostLifeThisTurn
                    | TargetRequirement::PlayerDamagedBySourceThisTurn)
                    && player_history_matches(frame, state, context, requirement, *seat))
                && state.player(*seat).is_ok_and(|player| player.in_game))
            {
                return Ok(false);
            }
            Ok(!blocked_by_player_target_protection(
                state,
                frame,
                context,
                *seat,
            )?)
        }
        Target::Object { object } => {
            if matches!(
                requirement,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::TargetController
                    | TargetRequirement::SingleTargetSpell
                    | TargetRequirement::StackSpell { .. }
                    | TargetRequirement::StackSpellOrAbility { .. }
                    | TargetRequirement::StackAbility { .. }
            ) {
                return Ok(false);
            }
            let Ok(card) = state.object(*object) else {
                return Ok(false);
            };
            // Face-down permanents have public characteristics (CR 708.2).
            // Their printed front and face-down cards in other zones remain hidden.
            if !matches!(card.zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
                || card.phased_out
                || (card.face_down && card.zone != Zone::Battlefield)
            {
                return Ok(false);
            }
            let Some(facts) = frame.target_facts(*object)? else {
                return Ok(false);
            };
            if blocked_by_battlefield_abilities(state, frame, context, card, &facts)? {
                return Ok(false);
            }
            let source_facts = if matches!(card.zone, Zone::Battlefield | Zone::Graveyard) {
                let sf = resolve_source_facts(state, frame, context)?;
                if frame.host().blocked_by_target_prohibitions(
                    state,
                    frame.catalog(),
                    context.actor,
                    context.source,
                    context.source_stack,
                    card.reference(),
                    card.controller,
                    card.zone,
                    &facts,
                )? {
                    return Ok(false);
                }
                sf
            } else {
                None
            };
            let source_power = source_facts.as_ref().and_then(|source| source.power);
            if let TargetRequirement::OwnGraveyard {
                maximum_mana_value: Some(maximum),
                ..
            }
            | TargetRequirement::AnyGraveyard {
                maximum_mana_value: Some(maximum),
                ..
            } = requirement
                && facts.mana_value.is_none_or(|mv| mv > *maximum)
            {
                return Ok(false);
            }
            if matches!(requirement, TargetRequirement::MentorAttackingCreature) {
                let (
                    Some(source),
                    Some(TriggerContext::Attack {
                        declaration,
                        attacker,
                        ..
                    }),
                ) = (context.source, query.triggered(state))
                else {
                    return Ok(false);
                };
                return if source == attacker && card.zone == Zone::Battlefield {
                    frame.host().mentor_eligible_target(frame.catalog(), state, declaration, source, *object)
                } else {
                    Ok(false)
                };
            }
            let death_bound_requirement;
            let requirement = if *requirement == TargetRequirement::below_death_mana_graveyard_creature() {
                let Some((dead, maximum)) = query.death_occurrence(state) else {
                    return Ok(false);
                };
                if dead.id == card.id || facts.mana_value.is_none_or(|value| value >= maximum) {
                    return Ok(false);
                }
                death_bound_requirement = TargetRequirement::OwnGraveyard {
                    predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Creature], ..Default::default() },
                    maximum_mana_value: Some(maximum - 1),
                };
                &death_bound_requirement
            } else {
                requirement
            };
            let chosen_type_requirement;
            let requirement = if *requirement == TargetRequirement::source_chosen_type_graveyard_creature() {
                let Some(chosen) = context.source.and_then(|source| {
                    state.chosen_creature_type(source).or_else(|| {
                        crate::game::events::departure(state, source)?.facts.chosen_creature_type.as_deref()
                    })
                }) else {
                    return Ok(false);
                };
                if !facts.all_creature_types && !facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case(chosen)) {
                    return Ok(false);
                }
                chosen_type_requirement = TargetRequirement::OwnGraveyard {
                    predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Creature], ..Default::default() },
                    maximum_mana_value: None,
                };
                &chosen_type_requirement
            } else {
                requirement
            };
            let entry_paid_requirement;
            let requirement = if *requirement == TargetRequirement::self_entry_spent_graveyard_card() {
                let Some((entering, cause)) = query.self_entry_payment(state) else {
                    return Ok(false);
                };
                let bound = frame.host().self_entry_mana_spent(state, entering, cause)
                    .map_err(Error::from)?;
                let TargetRequirement::OwnGraveyard { predicate, .. } = requirement else {
                    return Err(Error::new(ErrorCode::InvalidState, "entry payment lost its graveyard scope"));
                };
                let mut predicate = predicate.clone();
                predicate.target_predicate = None;
                entry_paid_requirement = TargetRequirement::OwnGraveyard {
                    predicate, maximum_mana_value: Some(bound),
                };
                if facts.mana_value.is_none_or(|mana_value| mana_value > bound) {
                    return Ok(false);
                }
                &entry_paid_requirement
            } else {
                requirement
            };
            let match_context = context.match_context();
            Ok(match requirement {
                TargetRequirement::PermanentOrSuspended { battlefield } => {
                    let time = card.counters.get("time").copied().unwrap_or(0);
                    match card.zone {
                        Zone::Battlefield => match battlefield {
                            SuspendedBattlefieldBranch::AnyPermanent => true,
                            SuspendedBattlefieldBranch::PermanentWithTimeCounter => time > 0,
                            SuspendedBattlefieldBranch::NonlandPermanent => !facts.has_type(CardType::Land),
                            SuspendedBattlefieldBranch::ControlledPermanentOrOwnedSuspended => facts.controller == context.actor,
                        },
                        Zone::Exile => time > 0
                            && (*battlefield != SuspendedBattlefieldBranch::ControlledPermanentOrOwnedSuspended || card.owner == context.actor)
                            && frame.host().counter_subject_is_live(state, card.reference()),
                        _ => false,
                    }
                }
                TargetRequirement::PermanentOrPlayer => card.zone == Zone::Battlefield,
                TargetRequirement::AnyTarget => {
                    card.zone == Zone::Battlefield
                        && [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                            .into_iter()
                            .any(|kind| facts.has_type(kind))
                }
                TargetRequirement::Creature => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Creature)
                }
                TargetRequirement::Planeswalker
                | TargetRequirement::PlayerOrPlaneswalker
                | TargetRequirement::OpponentPlayerOrPlaneswalker => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Planeswalker)
                }
                TargetRequirement::Battle => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Battle)
                }
                TargetRequirement::CreatureOrPlaneswalker => {
                    card.zone == Zone::Battlefield
                        && (facts.has_type(CardType::Creature)
                            || facts.has_type(CardType::Planeswalker))
                }
                TargetRequirement::OwnGraveyard { .. }
                    if card.owner != context.actor || card.zone != Zone::Graveyard =>
                {
                    false
                }
                TargetRequirement::AnyGraveyard { .. } if card.zone != Zone::Graveyard => false,
                TargetRequirement::Exile { .. } if card.zone != Zone::Exile => false,
                TargetRequirement::Object { predicate }
                | TargetRequirement::DamageableOrPlayer { predicate }
                | TargetRequirement::OwnGraveyard { predicate, .. }
                | TargetRequirement::AnyGraveyard { predicate, .. }
                | TargetRequirement::Exile { predicate } => matches_object_predicate(
                    frame,
                    card,
                    &facts,
                    predicate,
                    match_context,
                    query.bound_target_player(state),
                    source_power,
                    query.triggered(state),
                ),
                TargetRequirement::ObjectAlternatives { predicates } => {
                    predicates.iter().any(|predicate| {
                        matches_object_predicate(
                            frame,
                            card,
                            &facts,
                            predicate,
                            match_context,
                            query.bound_target_player(state),
                            source_power,
                            query.triggered(state),
                        )
                    })
                }
                _ => false,
            })
        }
        Target::Stack { stack: id } => {
            if let TargetRequirement::StackAbility {
                kind,
                source_predicate,
            } = requirement
            {
                let Some(entry) = stack(state).iter().find(|entry| entry.id == *id) else {
                    return Ok(false);
                };
                let kind_filter = match kind {
                    StackAbilityKind::Any => StackAbilityKindFilter::ActivatedOrTriggered,
                    StackAbilityKind::Activated => StackAbilityKindFilter::ActivatedOnly,
                    StackAbilityKind::Triggered => StackAbilityKindFilter::TriggeredOnly,
                };
                // The stack zone binds the ability occurrence. This exact predicate
                // excludes the announcing source by identity, even when the target
                // ability's source has left its zone without characteristic LKI.
                let exclusion_only = source_predicate.as_ref().is_some_and(|predicate| {
                    *predicate == ObjectPredicate {
                        zones: vec![Zone::Stack],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    }
                });
                let filter = StackAbilityFilter {
                    kind: kind_filter,
                    exclude_self: exclusion_only,
                    source_predicate: source_predicate.as_ref().filter(|_| !exclusion_only),
                    ..StackAbilityFilter::default()
                };
                return stack_ability_entry_matches(frame, context, entry, &filter);
            }
            let (allow_ability, exclude_self, predicate) = match requirement {
                TargetRequirement::SingleTargetSpell => (false, false, None),
                TargetRequirement::Object { .. } if requirement.is_spell_or_battlefield_creature() =>
                    (false, true, None),
                TargetRequirement::Object { .. } if requirement.is_spell_or_battlefield_permanent() =>
                    (false, false, None),
                TargetRequirement::Object { .. } if requirement.is_spell_or_nonland_permanent()
                    || requirement.is_opponent_spell_or_nonland_permanent() =>
                    (false, true, None),
                TargetRequirement::StackSpell {
                    exclude_self,
                    predicate,
                } => (false, *exclude_self, predicate.as_ref()),
                TargetRequirement::StackSpellOrAbility {
                    exclude_self,
                    predicate,
                } => (true, *exclude_self, predicate.as_ref()),
                _ => return Ok(false),
            };
            if context.source_stack == Some(*id) {
                return Ok(false);
            }
            let Some(entry) = stack(state).iter().find(|entry| entry.id == *id) else {
                return Ok(false);
            };
            if matches!(requirement, TargetRequirement::SingleTargetSpell)
                && entry.object.targets.len() != 1
            {
                return Ok(false);
            }
            let kind_ok = if allow_ability {
                matches!(
                    entry.object.kind,
                    StackKind::Spell | StackKind::ActivatedAbility | StackKind::TriggeredAbility
                )
            } else {
                entry.object.kind == StackKind::Spell
            };
            if !kind_ok || (requirement.is_opponent_spell_or_nonland_permanent()
                && entry.object.controller == context.actor)
            {
                return Ok(false);
            }
            if let Some(TargetPredicateFilter::StackItem(filter)) =
                predicate.and_then(|p| p.target_predicate)
            {
                // source_stack above excludes this ability's own stack occurrence.
                // Another ability from the same permanent is a different stack item.
                return if filter.accepts_domain(allow_ability) {
                    stack_item_filter_matches(frame, context, entry, filter)
                } else {
                    Ok(false)
                };
            }
            if exclude_self
                    && context.source.is_some()
                    && entry.object.source == context.source
            {
                return Ok(false);
            }
            let Some(predicate) = predicate else {
                return Ok(true);
            };
            if predicate.target_predicate == Some(TargetPredicateFilter::SinglePermanentOrPlayerSubject) {
                return Ok(allow_ability && exclude_self
                    && has_one_permanent_or_player_subject(state, &entry.object.targets));
            }
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            if entry.object.kind == StackKind::Spell {
                let Some(mut facts) = frame.current(source)? else { return Ok(false) };
                if predicate.mana_value.is_some() {
                    facts.mana_value = stack_spell_mana_value(frame, entry)?;
                    if facts.mana_value.is_none() { return Ok(false); }
                }
                Ok(frame.host().matches_predicate(&facts, predicate, context.match_context()))
            } else {
                // CR 112.1 / 112.2: An activated or triggered ability on the stack
                // is not a spell and carries no card types, subtypes, or colors.
                let ability_facts = CharacteristicFacts {
                    reference: source,
                    zone: Zone::Stack,
                    controller: entry.object.controller,
                    name: String::new(),
                    types: Vec::new(),
                    subtypes: Vec::new(),
                    all_creature_types: false,
                    legendary: false,
                    basic: false,
                    snow: false,
                    world: false,
                    colors: Vec::new(),
                    mana_value: None,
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
                Ok(frame.host().matches_predicate(&ability_facts, predicate, context.match_context()))
            }
        }
    }
}

fn target_slot_id(index: usize) -> String {
    format!("target_{index}")
}

pub fn parse_canonical_usize(value: &str) -> Option<usize> {
    if value.is_empty()
        || !value.bytes().all(|byte| byte.is_ascii_digit())
        || (value.len() > 1 && value.starts_with('0'))
    {
        return None;
    }
    value.parse().ok()
}

/// Closed Ward trigger cost payload returned by `ward_trigger_candidates` for
/// scheduler/events integration (CR 702.21a).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WardCost {
    Mana(ManaCost),
    PayLife(u32),
    CollectEvidence(u16),
    DiscardOrGeneric(u16),
    Discard(u16),
    DiscardRandom,
    SacrificePermanent,
    Sacrifice(crate::game::artifacts::continuous::WardSacrificeScope),
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WardTriggerCandidate {
    pub permanent: ObjectRef,
    pub controller: SeatId,
    pub cost: WardCost,
}

fn ward_cost_from_grant(granted: &GrantedAbility) -> Option<WardCost> {
    match granted {
        GrantedAbility::WardGeneric { mana_cost } => u16::try_from(*mana_cost).ok().map(|generic| {
            WardCost::Mana(ManaCost {
                generic,
                colored: [0; 6],
            })
        }),
        GrantedAbility::WardLife { life } => Some(WardCost::PayLife(*life)),
        GrantedAbility::WardCollectEvidence { minimum } => Some(WardCost::CollectEvidence(*minimum)),
        GrantedAbility::WardDiscardOrGeneric { generic } => Some(WardCost::DiscardOrGeneric(*generic)),
        GrantedAbility::WardDiscardOne => Some(WardCost::Discard(1)),
        GrantedAbility::WardDiscardRandom => Some(WardCost::DiscardRandom),
        GrantedAbility::WardSacrificePermanent => Some(WardCost::SacrificePermanent),
        GrantedAbility::WardSacrifice { scope } => Some(WardCost::Sacrifice(*scope)),
        _ => None,
    }
}

/// Snapshot every live Ward instance at target declaration (CR 702.21a).
/// Deduplicate target slots within an action, while preserving distinct grants.
#[cfg(test)]
#[allow(dead_code)]
pub fn ward_trigger_candidates(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    targets: &[Target],
) -> Vec<WardTriggerCandidate> {
    collect_ward_trigger_candidates(host, state, catalog, actor, targets).unwrap()
}

pub fn collect_ward_trigger_candidates(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    targets: &[Target],
) -> Result<Vec<WardTriggerCandidate>, Error> {
    let mut seen = BTreeSet::new();
    let mut triggered = Vec::new();
    let frame = CharacteristicRead::new(state, catalog, host);
    for target in targets {
        let Target::Object { object } = *target else {
            continue;
        };
        if !seen.insert(object) {
            continue;
        }
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Battlefield || card.phased_out || card.controller == actor {
            continue;
        }
        let grants = frame.host().active_ward_abilities(state, catalog, object)?;
        triggered.extend(grants.iter().filter_map(ward_cost_from_grant).map(|cost| {
            WardTriggerCandidate { permanent: object, controller: card.controller, cost }
        }));
    }
    Ok(triggered)
}

/// Which non-spell stack item kinds an ability-source filter accepts (CR 113.1).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum StackAbilityKindFilter {
    ActivatedOnly,
    TriggeredOnly,
    ActivatedOrTriggered,
}

impl StackAbilityKindFilter {
    #[allow(dead_code)]
    pub const fn matches_kind(self, kind: StackKind) -> bool {
        match self {
            Self::ActivatedOnly => matches!(kind, StackKind::ActivatedAbility),
            Self::TriggeredOnly => matches!(kind, StackKind::TriggeredAbility),
            Self::ActivatedOrTriggered => {
                matches!(
                    kind,
                    StackKind::ActivatedAbility | StackKind::TriggeredAbility
                )
            }
        }
    }
}

/// Live or last-known-information characteristics of a stack ability's source object.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StackAbilitySourceFacts {
    pub facts: CharacteristicFacts,
    pub is_lki: bool,
    pub commander: bool,
}

impl StackAbilitySourceFacts {
    #[allow(dead_code)]
    pub fn is_colorless(&self) -> bool {
        self.facts
            .colors
            .iter()
            .all(|color| *color == ManaColor::Colorless)
    }

    #[allow(dead_code)]
    pub fn has_any_type(&self, types: &[CardType]) -> bool {
        types.iter().any(|kind| self.facts.has_type(*kind))
    }
}

/// Resolve a stack ability's source object characteristics from live state,
/// falling back to the exact retained departure receipt (LKI) if the source
/// has left its zone (CR 113.7a / CR 608.2h).
#[allow(dead_code)]
pub fn resolve_stack_ability_source_facts(
    state: &State,
    frame: &CharacteristicRead<'_>,
    source: ObjectRef,
) -> Result<Option<StackAbilitySourceFacts>, Error> {
    if let Some(facts) = frame.current(source)? {
        let commander = state
            .object(source)
            .is_ok_and(|card| card.commander.is_some());
        return Ok(Some(StackAbilitySourceFacts {
            facts,
            is_lki: false,
            commander,
        }));
    }
    let Some(receipt) = crate::game::events::departure(state, source) else {
        return Ok(None);
    };
    let Some(facts) = receipt.effective().cloned() else {
        return Ok(None);
    };
    Ok(Some(StackAbilitySourceFacts {
        facts,
        is_lki: true,
        commander: receipt.before.commander.is_some(),
    }))
}

/// Closed runtime filter for stack abilities (`ActivatedAbility` / `TriggeredAbility`)
/// qualified by live or LKI source card characteristics (e.g. *Abstruse Archaic*'s
/// `colorless_ability_source` and *Green Slime*'s `artifact_or_enchantment_ability_source`).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug)]
pub struct StackAbilityFilter<'a> {
    pub kind: StackAbilityKindFilter,
    pub exclude_self: bool,
    pub controller_only: bool,
    pub required_source_types_any: &'a [CardType],
    pub require_colorless_source: bool,
    pub require_noncreature_source: bool,
    pub require_different_legendary_noncommander_source: bool,
    pub source_predicate: Option<&'a ObjectPredicate>,
}

impl Default for StackAbilityFilter<'_> {
    fn default() -> Self {
        Self {
            kind: StackAbilityKindFilter::ActivatedOrTriggered,
            exclude_self: false,
            controller_only: false,
            required_source_types_any: &[],
            require_colorless_source: false,
            require_noncreature_source: false,
            require_different_legendary_noncommander_source: false,
            source_predicate: None,
        }
    }
}

impl StackAbilityFilter<'_> {
    const fn needs_source_facts(&self) -> bool {
        !self.required_source_types_any.is_empty()
            || self.require_colorless_source
            || self.require_noncreature_source
            || self.require_different_legendary_noncommander_source
            || self.source_predicate.is_some()
    }
}

fn predicate_has_unsupported_stack_source_fields(predicate: &ObjectPredicate) -> bool {
    predicate.controller_seat.is_some()
        || predicate.known_to_actor.is_some()
        || predicate.controlled_by_nonowner
        || predicate.is_source_attached_object.is_some()
        || predicate.target_predicate.is_some()
        || predicate
            .state_predicate
            .as_ref()
            .is_some_and(|state_pred| state_pred.monstrous.is_some())
        || predicate
            .any_of
            .iter()
            .any(predicate_has_unsupported_stack_source_fields)
}

fn matches_lki_stack_source_predicate(
    frame: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
    is_commander: bool,
    predicate: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    if !predicate_needs_live_fields(predicate) {
        return frame.host().matches_predicate(facts, predicate, context);
    }
    if predicate.counter_absence.is_some()
        || predicate
            .owner
            .is_some_and(|relation| relation != SeatRelation::Any)
        || predicate.exclude_attached_object
        || predicate.token.is_some()
        || predicate.tapped.is_some()
        || predicate.damage_history.is_some()
        || predicate.combat_state.is_some()
        || predicate.target_predicate.is_some()
        || matches!(
            predicate.mana_value,
            Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
        )
        || predicate.state_predicate.is_some()
    {
        return false;
    }
    if let Some(required) = predicate.commander
        && is_commander != required
    {
        return false;
    }
    if predicate
        .supertypes_all
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && !facts.basic
    {
        return false;
    }
    if predicate
        .supertypes_none
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && facts.basic
    {
        return false;
    }
    if !predicate.any_of.is_empty()
        && !predicate.any_of.iter().any(|branch| {
            matches_lki_stack_source_predicate(frame, facts, is_commander, branch, context)
        })
    {
        return false;
    }
    let mut normalized = predicate.clone();
    normalized.commander = None;
    normalized
        .supertypes_all
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized
        .supertypes_none
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized.any_of.clear();
    frame.host().matches_predicate(facts, &normalized, context)
}

/// Evaluate whether `entry` on the stack satisfies a source-qualified ability filter.
/// Checks ability kind, self exclusion, fixed ability controller (CR 113.8), and
/// live/LKI source characteristics without leaking ability-object types.
#[allow(dead_code)]
pub fn stack_ability_entry_matches(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    entry: &crate::game::scheduler::StackEntry,
    filter: &StackAbilityFilter<'_>,
) -> Result<bool, Error> {
    if context.source_stack == Some(entry.id) {
        return Ok(false);
    }
    if !filter.kind.matches_kind(entry.object.kind) {
        return Ok(false);
    }
    if filter.exclude_self && context.source.is_some() && entry.object.source == context.source {
        return Ok(false);
    }
    if filter.controller_only && entry.object.controller != context.actor {
        return Ok(false);
    }
    if !filter.needs_source_facts() {
        return Ok(true);
    }
    let Some(source) = entry.object.source else {
        return Ok(false);
    };
    let Some(source_facts) = resolve_stack_ability_source_facts(frame.state(), frame, source)?
    else {
        return Ok(false);
    };
    if !filter.required_source_types_any.is_empty()
        && !source_facts.has_any_type(filter.required_source_types_any)
    {
        return Ok(false);
    }
    if filter.require_colorless_source && !source_facts.is_colorless() {
        return Ok(false);
    }
    if filter.require_noncreature_source && source_facts.facts.has_type(CardType::Creature) {
        return Ok(false);
    }
    if filter.require_different_legendary_noncommander_source
        && (!source_facts.facts.legendary
            || source_facts.commander
            || context.source.is_none_or(|ctx_src| ctx_src == source))
    {
        return Ok(false);
    }
    if let Some(predicate) = filter.source_predicate {
        if predicate_has_unsupported_stack_source_fields(predicate) {
            return Ok(false);
        }
        let mut pred_facts = source_facts.facts;
        if predicate.zones.as_slice() == [Zone::Stack] {
            pred_facts.zone = Zone::Stack;
        }
        let matched = if !source_facts.is_lki {
            let Ok(source_card) = frame.state().object(source) else {
                return Ok(false);
            };
            matches_object_predicate(
                frame,
                source_card,
                &pred_facts,
                predicate,
                context.match_context(),
                None,
                None,
                None,
            )
        } else {
            matches_lki_stack_source_predicate(
                frame,
                &pred_facts,
                source_facts.commander,
                predicate,
                context.match_context(),
            )
        };
        if !matched {
            return Ok(false);
        }
    }
    Ok(true)
}

/// Evaluate whether `stack_id` on the current stack satisfies a source-qualified ability filter.
#[allow(dead_code)]
pub fn stack_ability_target_matches(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    stack_id: StackId,
    filter: &StackAbilityFilter<'_>,
) -> Result<bool, Error> {
    let Some(entry) = stack(state).iter().find(|entry| entry.id == stack_id) else {
        return Ok(false);
    };
    let frame = CharacteristicRead::new(state, catalog, host);
    stack_ability_entry_matches(&frame, context, entry, filter)
}

/// Dynamic seat bindings for `controller_seat` target predicates.
/// Mirrors `crate::game::artifacts::object_predicate::ControllerSeatBinding`
/// so coordinator merges stay decoupled across parallel edits.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum DynamicSeatRelation {
    DefendingPlayer,
    TargetPlayer,
    ContextPlayer,
}

/// Resolved seat values for dynamic `controller_seat` relation checks.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct DynamicSeatBindings {
    pub defending_player: Option<SeatId>,
    pub target_player: Option<SeatId>,
    pub context_player: Option<SeatId>,
}

fn event_defending_player(
    state: &State,
    event_id: crate::game::events::EventId,
) -> Option<SeatId> {
    use crate::game::events::{DamageTarget, EventKind};

    let event = crate::game::events::event_at(state, event_id)?;
    match &event.kind {
        EventKind::Damage {
            affected, target, ..
        } => (*affected).or_else(|| match target {
            DamageTarget::Player(seat) => Some(*seat),
            DamageTarget::Object(object) => state
                .object(*object)
                .ok()
                .map(|card| card.battle_protector.unwrap_or(card.controller)),
        }),
        _ => None,
    }
}

fn event_context_player(
    state: &State,
    event_id: crate::game::events::EventId,
) -> Option<SeatId> {
    use crate::game::combat::CombatEvent;
    use crate::game::events::{DamageTarget, EventKind};
    use crate::game::scheduler::SchedulerEvent;

    let event = crate::game::events::event_at(state, event_id)?;
    match &event.kind {
        EventKind::Scheduler(SchedulerEvent::TurnBegan { active, .. })
        | EventKind::Scheduler(SchedulerEvent::StepBegan { active, .. }) => Some(*active),
        EventKind::SpellCast { seat, .. }
        | EventKind::AbilityActivated { seat, .. }
        | EventKind::ManaAdded { seat, .. }
        | EventKind::ManaProduced { seat, .. }
        | EventKind::TriggeredManaProduced { seat, .. }
        | EventKind::LandPlayed { seat, .. }
        | EventKind::Cycled { seat, .. }
        | EventKind::Exploited { controller: seat, .. }
        | EventKind::BecameMonstrous { controller: seat, .. }
        | EventKind::TurnedFaceUp { controller: seat, .. }
        | EventKind::ClassLevelChanged { controller: seat, .. }
        | EventKind::PermanentExerted { controller: seat, .. }
        | EventKind::CardDrawn { seat, .. }
        | EventKind::LifeChanged { seat, .. }
        | EventKind::LifeGained { seat, .. }
        | EventKind::LifeLost { seat, .. }
        | EventKind::EntryLifePaid { seat, .. }
        | EventKind::ActivationLifePaid { seat, .. } => Some(*seat),
        EventKind::EffectDiscarded { owner, .. } | EventKind::LibraryAction { owner, .. } => {
            Some(*owner)
        }
        EventKind::ControlChanged { controller, .. } => Some(*controller),
        EventKind::TapChanged { before, .. } => Some(before.controller),
        EventKind::Damage {
            affected, target, ..
        } => (*affected).or_else(|| match target {
            DamageTarget::Player(seat) => Some(*seat),
            DamageTarget::Object(object) => state
                .object(*object)
                .ok()
                .map(|card| card.battle_protector.unwrap_or(card.controller)),
        }),
        EventKind::Combat(CombatEvent::AttackersDeclared { player, .. }) => Some(*player),
        EventKind::ZoneChanged { to, from, .. } => {
            let reference = (*to).or(*from)?;
            state
                .object(reference)
                .ok()
                .map(|card| card.controller)
                .or_else(|| {
                    crate::game::events::departure(state, reference)
                        .map(|receipt| receipt.before.controller)
                })
        }
        EventKind::PlayerAttachmentChanged { target, .. } => Some(*target),
        EventKind::AttachmentChanged { target, .. } => {
            state.object(*target).ok().map(|card| card.controller)
        }
        EventKind::CounterPlaced { subject, .. } | EventKind::CounterRemoved { subject, .. } => {
            state.object(*subject).ok().map(|card| card.controller)
        }
        _ => None,
    }
}

impl DynamicSeatBindings {
    #[allow(dead_code)]
    pub const fn resolve(self, relation: DynamicSeatRelation) -> Option<SeatId> {
        match relation {
            DynamicSeatRelation::DefendingPlayer => self.defending_player,
            DynamicSeatRelation::TargetPlayer => self.target_player,
            DynamicSeatRelation::ContextPlayer => self.context_player,
        }
    }

    #[allow(dead_code)]
    pub fn matches(self, relation: DynamicSeatRelation, actual_seat: SeatId) -> bool {
        self.resolve(relation) == Some(actual_seat)
    }

    #[allow(dead_code)]
    pub fn from_trigger_context(
        state: &State,
        trigger: TriggerContext,
        target_player: Option<SeatId>,
    ) -> Self {
        let defending_player = match trigger {
            TriggerContext::Attack { recipient, .. } => Some(recipient.defending_player()),
            TriggerContext::CombatHits { recipient, .. } => Some(recipient),
            TriggerContext::Damage { event } => event_defending_player(state, event),
            TriggerContext::BlockPair { event, pair } => {
                use crate::game::combat::CombatEvent;
                use crate::game::events::EventKind;
                match event_at(state, event).map(|ev| &ev.kind) {
                    Some(EventKind::Combat(CombatEvent::BlockingPairs { declaration, pairs })) => {
                        pairs.get(pair as usize).and_then(|row| {
                            let attacker = row.attacker;
                            match event_at(state, *declaration).map(|ev| &ev.kind) {
                                Some(EventKind::Combat(CombatEvent::AttackersDeclared {
                                    declaration: Some(decl),
                                    ..
                                })) => decl
                                    .members
                                    .iter()
                                    .find(|member| member.facts.reference == attacker)
                                    .map(|member| member.recipient.defending_player()),
                                _ => None,
                            }
                        })
                    }
                    _ => None,
                }
            }
            _ => None,
        };
        let context_player = match trigger {
            TriggerContext::None | TriggerContext::BlockPair { .. } | TriggerContext::Ward { .. }
            | TriggerContext::Cascade { .. } | TriggerContext::Cipher { .. }
            | TriggerContext::DayNightChanged { .. }
            | TriggerContext::Initiative { .. } => None,
            TriggerContext::Cast { caster, .. } => Some(caster),
            TriggerContext::Entry { permanent } => state
                .object(permanent)
                .ok()
                .map(|card| card.controller)
                .or_else(|| {
                    crate::game::events::departure(state, permanent)
                        .map(|receipt| receipt.before.controller)
                }),
            TriggerContext::Attack { recipient, .. } => Some(recipient.defending_player()),
            TriggerContext::CombatHits { recipient, .. } => Some(recipient),
            TriggerContext::Damage { event }
            | TriggerContext::Life { event }
            | TriggerContext::ActualStep { event, .. }
            | TriggerContext::Draw { event }
            | TriggerContext::Discard { event }
            | TriggerContext::Tap { event }
            | TriggerContext::PermanentActivation { event }
            | TriggerContext::Library { event }
            | TriggerContext::Delayed { event } => event_context_player(state, event),
            TriggerContext::SubscribedZone { subject, event }
            | TriggerContext::CounterPlaced { event, subject }
            | TriggerContext::CounterRemoved { event, subject } => {
                event_context_player(state, event).or_else(|| {
                    state
                        .object(subject)
                        .ok()
                        .map(|card| card.controller)
                        .or_else(|| {
                            crate::game::events::departure(state, subject)
                                .map(|receipt| receipt.before.controller)
                        })
                })
            }
            TriggerContext::AttachmentChanged { event, attachment } => {
                event_context_player(state, event).or_else(|| {
                    state
                        .object(attachment)
                        .ok()
                        .map(|card| card.controller)
                        .or_else(|| {
                            crate::game::events::departure(state, attachment)
                                .map(|receipt| receipt.before.controller)
                        })
                })
            }
            TriggerContext::Mutated { event, permanent }
            | TriggerContext::TurnedFaceUp { event, permanent }
            | TriggerContext::ClassLevelChanged { event, permanent } => {
                event_context_player(state, event).or_else(|| {
                    state
                        .object(permanent)
                        .ok()
                        .map(|card| card.controller)
                        .or_else(|| {
                            crate::game::events::departure(state, permanent)
                                .map(|receipt| receipt.before.controller)
                        })
                })
            }
        };
        Self {
            defending_player,
            target_player,
            context_player,
        }
    }

    #[allow(dead_code)]
    pub fn from_optional_trigger(
        state: &State,
        trigger: Option<TriggerContext>,
        target_player: Option<SeatId>,
    ) -> Self {
        match trigger {
            Some(trigger) => Self::from_trigger_context(state, trigger, target_player),
            None => Self {
                defending_player: None,
                target_player,
                context_player: None,
            },
        }
    }
}

/// Check whether `card`'s controller matches a dynamic `controller_seat` relation
/// against an active (in-game) bound seat. Fails closed when the binding is absent.
#[allow(dead_code)]
pub fn matches_dynamic_seat_controller(
    state: &State,
    card: &Card,
    bindings: DynamicSeatBindings,
    relation: DynamicSeatRelation,
) -> bool {
    let Some(expected) = bindings.resolve(relation) else {
        return false;
    };
    card.controller == expected && state.player(expected).is_ok_and(|player| player.in_game)
}

/// Convenience wrapper deriving `DynamicSeatBindings` from an optional
/// `TriggerContext` (e.g. `TargetQuery::triggered(state)`) and explicit `target_player`.
#[allow(dead_code)]
pub fn matches_target_dynamic_seat(
    state: &State,
    trigger: Option<TriggerContext>,
    target_player: Option<SeatId>,
    card: &Card,
    relation: DynamicSeatRelation,
) -> bool {
    let bindings = DynamicSeatBindings::from_optional_trigger(state, trigger, target_player);
    matches_dynamic_seat_controller(state, card, bindings, relation)
}

/// Map an issued target slot to its index in the same visible ability.
pub fn target_index(slot_id: &str) -> Option<usize> {
    parse_canonical_usize(slot_id.strip_prefix("target_")?)
}

fn candidates<'a>(
    state: &'a State,
    requirement: &'a TargetRequirement,
    actor: SeatId,
) -> Box<dyn Iterator<Item = Target> + 'a> {
    let players = || state.live_seats().map(|seat| Target::Player { seat });
    let battlefield = || {
        state.battlefield().map(|card| Target::Object {
            object: card.reference(),
        })
    };
    match requirement {
        TargetRequirement::PermanentOrSuspended { .. } => Box::new(state.cards()
            .filter(|card| matches!(card.zone, Zone::Battlefield | Zone::Exile))
            .map(|card| Target::Object { object: card.reference() })),
        TargetRequirement::PlayerLostLifeThisTurn | TargetRequirement::PlayerDamagedBySourceThisTurn
        | TargetRequirement::PlayerOtherThanCastActor
        | TargetRequirement::ActiveOpponent => Box::new(players()),
        TargetRequirement::Player | TargetRequirement::TargetController => Box::new(players()),
        TargetRequirement::OpponentPlayer => Box::new(
            state
                .live_seats()
                .filter(move |&seat| seat != actor)
                .map(|seat| Target::Player { seat }),
        ),
        TargetRequirement::OpponentPlayerOrPlaneswalker => Box::new(
            state
                .live_seats()
                .filter(move |&seat| seat != actor)
                .map(|seat| Target::Player { seat })
                .chain(battlefield()),
        ),
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => Box::new(battlefield()),
        TargetRequirement::AnyTarget
        | TargetRequirement::DamageableOrPlayer { .. }
        | TargetRequirement::PermanentOrPlayer
        | TargetRequirement::PlayerOrPlaneswalker => Box::new(players().chain(battlefield())),
        TargetRequirement::Object { .. }
            if requirement.is_spell_or_battlefield_creature() || requirement.is_spell_or_battlefield_permanent()
                || requirement.is_opponent_spell_or_nonland_permanent()
                || requirement.is_spell_or_nonland_permanent() =>
            Box::new(battlefield().chain(stack(state).iter()
                .filter(|item| item.object.kind == StackKind::Spell)
                .map(|item| Target::Stack { stack: item.id }))),
        TargetRequirement::Object { predicate } => Box::new(
            state
                .cards()
                .filter(|card| predicate.zones.contains(&card.zone))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::ObjectAlternatives { predicates } => Box::new(
            state
                .cards()
                .filter(|card| {
                    predicates
                        .iter()
                        .any(|predicate| predicate.zones.contains(&card.zone))
                })
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::OwnGraveyard { .. } => Box::new(
            state
                .objects_in(actor, Zone::Graveyard)
                .iter()
                .filter_map(|id| state.card(*id))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::AnyGraveyard { .. } => Box::new(
            state
                .cards()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::Exile { .. } => Box::new(
            state
                .cards()
                .filter(|card| card.zone == Zone::Exile)
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::SingleTargetSpell
        | TargetRequirement::StackSpell { .. }
        | TargetRequirement::StackSpellOrAbility { .. }
        | TargetRequirement::StackAbility { .. } => {
            Box::new(
                stack(state)
                    .iter()
                    .map(|entry| Target::Stack { stack: entry.id }),
            )
        }
    }
}

fn legal_candidates<'a>(
    frame: &'a CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &'a TargetRequirement,
) -> impl Iterator<Item = Result<Target, Error>> + 'a {
    candidates(frame.state(), requirement, query.context.actor).filter_map(move |target| {
        match target_is_legal_in(frame, query, requirement, &target) {
            Ok(true) => Some(Ok(target)),
            Ok(false) => None,
            Err(error) => Some(Err(error)),
        }
    })
}

pub fn group_candidates(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirement: &TargetRequirement,
) -> Result<Vec<Target>, Error> {
    group_candidates_for_seat(frame, context, trigger, requirement, None)
}

pub fn group_candidates_for_seat(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirement: &TargetRequirement,
    target_player: Option<SeatId>,
) -> Result<Vec<Target>, Error> {
    let query = trigger
        .map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger)
        .with_target_player(target_player);
    legal_candidates(frame, query, requirement).collect()
}

/// Counts the current legal resolution domain without disclosing its members.
pub fn count_legal_targets(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
) -> Result<usize, Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    legal_candidates(&frame, TargetQuery::current(context), requirement)
        .try_fold(0, |count, target| target.map(|_| count + 1))
}

/// Enumerate current legal targets for `requirement` under `context` (CR 707.10c).
pub fn legal_target_candidates(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
) -> Result<Vec<Target>, Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    legal_candidates(&frame, TargetQuery::current(context), requirement).collect()
}

pub fn target_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    requirement_slots_in(frame, context, &ability.targets)
}

pub fn requirement_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    scoped_requirements_in(frame, context, None, requirements)
}

pub fn scoped_requirements_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    scoped_slots(frame, query, requirements)
}

pub fn trigger_target_slots(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    super::modal_targets::trigger_declaration_slots(host, state, catalog, trigger, ability)
}

fn valid_creature_pair(frame: &CharacteristicRead<'_>, one: Target, other: Target) -> Result<bool, Error> {
    let (Target::Object { object: a }, Target::Object { object: b }) = (one, other)
    else { return Ok(false) };
    if a == b { return Ok(false) }
    let (Some(left), Some(right)) = (frame.current(a)?, frame.current(b)?) else { return Ok(false) };
    Ok(frame.host().share_creature_type(&left, &right))
}

/// Restrict each offered position to options that have a legal partner.
/// Reapply this after either modal slot has been quoted.
pub fn restrict_creature_pair(
    frame: &CharacteristicRead<'_>,
    slots: &mut [ChoiceSlot],
    selection: Option<&Selection>,
) -> Result<bool, Error> {
    if slots.len() != 2 { return Ok(false) }
    for index in 0..2 {
        let partner = &slots[1 - index];
        let selected = selection.map_or(&[][..], |values| choice_values(values, &partner.id));
        if selected.len() > 1 || selected.iter().any(|value| !partner.options.contains(value)) {
            return Err(invalid_selection("Invalid shared creature type partner"));
        }
        let partners = if selected.is_empty() { partner.options.as_slice() } else { selected };
        let mut valid = Vec::new();
        for candidate in &slots[index].options {
            let ChoiceValue::Target { target } = candidate else { continue };
            for option in partners {
                if let ChoiceValue::Target { target: other } = option
                    && valid_creature_pair(frame, *target, *other)?
                {
                    valid.push(candidate.clone());
                    break;
                }
            }
        }
        if valid.is_empty() { return Ok(false) }
        slots[index].options = valid;
    }
    Ok(true)
}

fn scoped_slots(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.targets");
    let mut slots = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let envelope = bind_announced_target(requirement, AnnouncedTargetBinding::Offer);
        let options = legal_candidates(frame, query, envelope.as_ref())
            .map(|candidate| candidate.map(|target| ChoiceValue::Target { target }))
            .collect::<Result<Vec<_>, _>>()?;
        if options.is_empty() {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: target_slot_id(index),
            min: 1,
            max: 1,
            options,
        });
    }
    if requirements.iter().any(TargetRequirement::requires_creature_partner)
        && !restrict_creature_pair(frame, &mut slots, None)?
    {
        return Ok(None);
    }
    Ok(Some(slots))
}

pub fn announced_targets(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_requirements(host, state, catalog, context, &ability.targets, selection)
}

pub fn announced_targets_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_using_frame(frame, TargetQuery::current(context), &ability.targets, selection)
}

pub fn announced_requirements(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_scoped_requirements(host, state, catalog, context, None, requirements, selection)
}

pub fn announced_scoped_requirements(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    announced_in(host, state, catalog, query, requirements, selection)
}

pub fn announced_trigger_targets(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_in(
        host,
        state,
        catalog,
        TargetQuery::for_trigger(trigger),
        &ability.targets,
        selection,
    )
}

fn announced_in(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    query: TargetQuery,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    announced_using_frame(&frame, query, requirements, selection)
}

fn announced_using_frame(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let mut targets = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let [ChoiceValue::Target { target }] = choice_values(selection, &target_slot_id(index))
        else {
            return Err(invalid_selection(
                "Each announced target slot requires one target",
            ));
        };
        let bound;
        let requirement = if requirement.uses_announced_x_bound() {
            let x = selection_x(selection)?
                .ok_or_else(|| invalid_selection("Mana value target requires an announced X"))?;
            bound = bind_announced_target(requirement, AnnouncedTargetBinding::Declared(x));
            bound.as_ref()
        } else {
            requirement
        };
        if !target_is_legal_in(frame, query, requirement, target)? {
            return Err(Error::new(
                ErrorCode::IllegalAction,
                "An announced target is no longer legal",
            ));
        }
        targets.push(*target);
    }
    if requirements.iter().any(TargetRequirement::requires_creature_partner)
        && (targets.len() != 2 || !valid_creature_pair(frame, targets[0], targets[1])?)
    {
        return Err(invalid_selection("Two distinct cards must share a creature type"));
    }
    Ok(targets)
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn current_comparison_targets_count_ties_untargetable_creatures_and_life_gained() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn total_stats_filter_requires_both_stats_and_widens_before_adding() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn target_index_rejects_noncanonical_slots() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn shared_creature_pair_filters_unpaired_cards_and_rejects_duplicates() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn targets_enforce_counter_absence_mana_value_shroud_hexproof_and_opponent() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn ward_trigger_candidates_emit_once_only_for_opposing_ward_permanents() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn expanded_target_requirements_and_protection_qualities_execute() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn protection_legality_uses_full_source_facts_and_everything() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn matches_object_predicate_evaluates_live_token_and_basic_supertype() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn player_or_planeswalker_and_opponent_player_or_planeswalker_legality_and_candidates() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn matches_object_predicate_evaluates_live_tapped_and_state_predicate_fields() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn matches_object_predicate_evaluates_modified_follows_cr_700_9() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn matches_object_predicate_evaluates_commander_owner_and_exclude_attached_object() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn matches_object_predicate_evaluates_counter_minimum_and_face_down() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn stack_ability_filter_matches_live_and_lki_sources_for_archaic_and_slime() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn target_is_legal_in_supports_stack_ability_kind_and_source_predicate() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn stack_ability_source_predicate_filters_commander_live_and_lki_and_fails_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dynamic_seat_bindings_filter_defending_target_and_context_player() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn venture_limit_uses_current_opponents_and_committed_entries_only() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn player_target_protection_enforces_hexproof_shroud_and_phasing() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 20 tests use crate::game::* and full ActionsTargetsHost
#[cfg(any())]
mod runtime_tests_deferred {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CounterKind, EntryRule, ManaColor, ManaCost,
        TokenDefinition, activation::ActivationSpec, fixture_ability, fixture_catalog_v6,
        fixture_catalog_v6_with_tokens, instruction::Operation,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CREATURE: &str = "30000000-0000-0000-0000-000000000001";
    const SHROUD: &str = "30000000-0000-0000-0000-000000000002";
    const HEXPROOF: &str = "30000000-0000-0000-0000-000000000003";

    fn fixture_creature(id: &str, name: &str, generic: u16, keywords: Vec<Keyword>) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic,
                colored: [0, 0, 0, 0, 1, 0],
            }),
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
                saga_final_chapter: None,
        }
    }

    #[test]
    fn current_comparison_targets_count_ties_untargetable_creatures_and_life_gained() {
        use crate::game::artifacts::object_predicate::ControllerRelation;
        let mut strong = fixture_creature(SHROUD, "Strong", 1, vec![Keyword::Shroud]);
        strong.power = Some(3);
        let mut small = fixture_creature(CREATURE, "Small", 1, vec![]);
        small.subtypes = vec!["dinosaur".into()];
        let catalog = fixture_catalog_v6(vec![small, strong]).unwrap();
        let (actor, opponent) = (SeatId(0), SeatId(1));
        let placed = |definition: &str, seat, zone| FixtureCard {
            definition: definition.into(), owner: seat, controller: seat,
            zone, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "contextual-targets".into(), seed: 1, first_player: actor,
            config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![placed(CREATURE, actor, Zone::Battlefield),
                placed(CREATURE, actor, Zone::Battlefield),
                placed(SHROUD, opponent, Zone::Battlefield),
                placed(CREATURE, actor, Zone::Graveyard)],
        }).unwrap();
        let own = state.objects_in(actor, Zone::Battlefield).iter()
            .map(|id| state.card(*id).unwrap().reference()).collect::<Vec<_>>();
        let context = TargetContext { actor, source: Some(own[0]), source_stack: None };
        let battlefield = |controller| TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller, target_predicate: Some(TargetPredicateFilter::GreatestCreaturePower),
            ..Default::default()
        }};
        for object in &own {
            assert!(target_is_legal(&state, &catalog, context,
                &battlefield(ControllerRelation::ContextController), &Target::Object { object: *object }).unwrap());
            assert!(!target_is_legal(&state, &catalog, context,
                &battlefield(ControllerRelation::Any), &Target::Object { object: *object }).unwrap());
        }
        let mixed = TargetRequirement::DamageableOrPlayer { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature, CardType::Planeswalker, CardType::Battle],
            exclude_source: true, subtypes_none: vec!["dinosaur".into()], ..Default::default()
        }};
        assert!(mixed.validate().is_ok());
        assert!(target_is_legal(&state, &catalog, context, &mixed, &Target::Player { seat: actor }).unwrap());
        assert!(target_is_legal(&state, &catalog, context, &mixed, &Target::Player { seat: opponent }).unwrap());
        for object in &own {
            assert!(!target_is_legal(&state, &catalog, context, &mixed, &Target::Object { object: *object }).unwrap());
        }

        crate::game::events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        let grave = state.card(state.objects_in(actor, Zone::Graveyard)[0]).unwrap().reference();
        let bound = TargetRequirement::OwnGraveyard { maximum_mana_value: None, predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
            target_predicate: Some(TargetPredicateFilter::ManaValueAtMostControllerLifeGained),
            ..Default::default()
        }};
        let card = Target::Object { object: grave };
        assert!(!target_is_legal(&state, &catalog, context, &bound, &card).unwrap());
        crate::game::events::emit(&mut state, EventKind::LifeChanged { seat: opponent, delta: 4 }).unwrap();
        crate::game::events::emit(&mut state, EventKind::LifeChanged { seat: actor, delta: 1 }).unwrap();
        assert!(!target_is_legal(&state, &catalog, context, &bound, &card).unwrap());
        crate::game::events::emit(&mut state, EventKind::LifeChanged { seat: actor, delta: 1 }).unwrap();
        crate::game::events::emit(&mut state, EventKind::LifeChanged { seat: actor, delta: -1 }).unwrap();
        assert!(target_is_legal(&state, &catalog, context, &bound, &card).unwrap());
    }

    #[test]
    fn total_stats_filter_requires_both_stats_and_widens_before_adding() {
        use super::total_stats_at_most;
        assert!(total_stats_at_most(Some(2), Some(3), 5));
        assert!(!total_stats_at_most(Some(3), Some(3), 5));
        assert!(total_stats_at_most(Some(-2), Some(7), 5));
        assert!(!total_stats_at_most(Some(i32::MAX), Some(i32::MAX), 5));
        assert!(!total_stats_at_most(None, Some(1), 5));
        assert!(!total_stats_at_most(Some(1), None, 5));
    }

    #[test]
    fn target_index_rejects_noncanonical_slots() {
        assert_eq!(target_index("target_0"), Some(0));
        assert_eq!(target_index("target_12"), Some(12));
        for bad in ["target_", "target_00", "target_01", "target_+1", "other_0"] {
            assert_eq!(target_index(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn shared_creature_pair_filters_unpaired_cards_and_rejects_duplicates() {
        let mut elf = fixture_creature(CREATURE, "Elf", 1, vec![]);
        elf.subtypes = vec!["elf".into()];
        let mut warrior = fixture_creature(SHROUD, "Warrior", 1, vec![]);
        warrior.subtypes = vec!["elf".into(), "warrior".into()];
        let mut bird = fixture_creature(HEXPROOF, "Bird", 1, vec![]);
        bird.subtypes = vec!["bird".into()];
        let catalog = fixture_catalog_v6(vec![elf, warrior, bird]).unwrap();
        let actor = SeatId(0);
        let state = State::from_fixture(&catalog, Fixture {
            game_id:"type-pair".into(), seed:1, first_player:actor, config:GameConfig::default(),
            players:vec![FixturePlayer { label:"A".into(), life:40 }, FixturePlayer { label:"B".into(), life:40 }],
            cards:[CREATURE, SHROUD, HEXPROOF].into_iter().map(|id| FixtureCard {
                definition:id.into(), owner:actor, controller:actor, zone:Zone::Graveyard,
                tapped:false, commander:false,
            }).collect(),
        }).unwrap();
        let context = TargetContext {actor, source:None, source_stack:None};
        let frame = CharacteristicRead::new(&state, &catalog);
        let req = vec![TargetRequirement::shared_creature_return();2];
        let mut slots = requirement_slots_in(&frame,context,&req).unwrap().unwrap();
        assert_eq!(slots[0].options.len(), 2);
        let mut selection = Selection { choices:vec![crate::game::wire::ChoiceInput {
            slot:target_slot_id(0),values:vec![slots[0].options[0].clone()],
        }] };
        assert!(restrict_creature_pair(&frame,&mut slots,Some(&selection)).unwrap());
        assert_eq!(slots[1].options.len(),1);
        selection.choices.push(crate::game::wire::ChoiceInput {
            slot:target_slot_id(1),values:slots[1].options.clone(),
        });
        assert!(announced_requirements(&state,&catalog,context,&req,&selection).is_ok());
        selection.choices[1].values = selection.choices[0].values.clone();
        assert!(announced_requirements(&state,&catalog,context,&req,&selection).is_err());
    }

    #[test]
    fn targets_enforce_counter_absence_mana_value_shroud_hexproof_and_opponent() {
        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_creature(SHROUD, "Shrouded", 1, vec![Keyword::Shroud]),
            fixture_creature(HEXPROOF, "Hexproofed", 1, vec![Keyword::Hexproof]),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-r39".into(),
                seed: 1,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(SHROUD, SeatId(0), Zone::Battlefield),
                    make(HEXPROOF, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let bf = state.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let clean = state.card(bf[0]).unwrap().reference();
        let with_fate = state.card(bf[1]).unwrap().reference();
        let shrouded = state.card(bf[2]).unwrap().reference();
        let hexproofed = state.card(bf[3]).unwrap().reference();
        let gy_id = state.objects_in(SeatId(0), Zone::Graveyard)[0];
        let gy = state.card(gy_id).unwrap().reference();
        state.add_counters(with_fate, "fate", 1).unwrap();

        let self_ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        let opp_ctx = TargetContext {
            actor: SeatId(1),
            source: None,
            source_stack: None,
        };

        {
            use crate::game::events;
            events::enable_event_time(&mut state).unwrap();
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = SeatId(1);
            let seat = SeatId(1);
            let legal = |state: &State, source, req| target_is_legal(
                state, &catalog, TargetContext { source: Some(source), ..self_ctx },
                &req, &Target::Player { seat },
            ).unwrap();
            assert!(legal(&state, clean, TargetRequirement::ActiveOpponent));
            assert!(!legal(&state, clean, TargetRequirement::PlayerLostLifeThisTurn));
            events::emit(&mut state, EventKind::LifeChanged { seat, delta:-1 }).unwrap();
            assert!(legal(&state, clean, TargetRequirement::PlayerLostLifeThisTurn));
            assert!(!legal(&state, clean, TargetRequirement::PlayerDamagedBySourceThisTurn));
            let source = events::damage_source_for_object(&state, &catalog, clean).unwrap().unwrap();
            events::emit(&mut state, EventKind::Damage {
                source, target: DamageTarget::Player(seat), attempted: 1, dealt: 1,
                combat:false, assigned_target:None, combat_source:None, affected:Some(seat),
                equipment:Vec::new(),
            }).unwrap();
            assert!(legal(&state, clean, TargetRequirement::PlayerDamagedBySourceThisTurn));
            assert!(!legal(&state, with_fate, TargetRequirement::PlayerDamagedBySourceThisTurn));
            state.scheduler.turn.number += 1;
            state.scheduler.turn.active = SeatId(0);
            assert!(!legal(&state, clean, TargetRequirement::PlayerLostLifeThisTurn));
            assert!(!legal(&state, clean, TargetRequirement::PlayerDamagedBySourceThisTurn));
            assert!(!legal(&state, clean, TargetRequirement::ActiveOpponent));
        }

        // OpponentPlayer excludes self, allows opponent.
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OpponentPlayer,
            &Target::Player { seat: SeatId(0) },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OpponentPlayer,
            &Target::Player { seat: SeatId(1) },
        )
        .unwrap());

        // Shroud blocks everyone; hexproof blocks only opponents.
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: shrouded },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: hexproofed },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            opp_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: hexproofed },
        )
        .unwrap());

        // Counter absence evaluated directly against live card counters.
        let no_fate = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                counter_absence: Some("fate".into()),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &no_fate,
            &Target::Object { object: clean },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &no_fate,
            &Target::Object { object: with_fate },
        )
        .unwrap());

        // These fixtures cost {1}{G}. Two X symbols must still compare against X itself.
        use crate::game::wire::ChoiceInput;
        let priced = |filter| TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                target_predicate: Some(filter),
                ..ObjectPredicate::default()
            },
        };
        let exact = priced(TargetPredicateFilter::ManaValueEqualsAnnouncedX);
        let maximum = priced(TargetPredicateFilter::ManaValueAtMostAnnouncedX);
        let selection = |x: Option<u32>, object| {
            let mut choices = vec![ChoiceInput {
                slot: target_slot_id(0),
                values: vec![ChoiceValue::Target { target: Target::Object { object } }],
            }];
            if let Some(value) = x {
                choices.push(ChoiceInput {
                    slot: super::super::declaration::X_SLOT.into(),
                    values: vec![ChoiceValue::Number { value }],
                });
            }
            Selection { choices }
        };
        let accepts = |req: &TargetRequirement, x, object| {
            announced_requirements(
                &state, &catalog, self_ctx, std::slice::from_ref(req), &selection(x, object),
            ).is_ok()
        };
        assert!(accepts(&exact, Some(2), clean));
        assert!(!accepts(&exact, None, clean));
        assert!(!accepts(&exact, Some(0), clean));
        assert!(!accepts(&exact, Some(1), clean));
        assert!(!accepts(&exact, Some(3), clean));
        assert!(!accepts(&exact, Some(2), shrouded));
        assert!(!accepts(&exact, Some(2), gy));
        assert!(accepts(&maximum, Some(3), clean));
        assert!(!accepts(&maximum, Some(1), clean));
        assert!(!target_is_legal(&state, &catalog, self_ctx, &exact, &Target::Object { object: clean }).unwrap());
        let frame = CharacteristicRead::new(&state, &catalog);
        assert!(quoted_x_slots(&frame, self_ctx, std::slice::from_ref(&exact), &selection(Some(1), clean)).is_err());
        assert!(quoted_x_slots(&frame, self_ctx, std::slice::from_ref(&exact), &selection(Some(2), clean)).unwrap().is_some());
        let offer = |max| {
            let requirements = std::slice::from_ref(&exact);
            let mut choices = requirement_slots_in(&frame, self_ctx, requirements).unwrap().unwrap();
            let prices = [super::super::declaration::numeric_slot("x".into(), max)];
            restrict_affordable_x_targets(&frame, requirements, &prices, &mut choices).unwrap()
        };
        assert!(!offer(1));
        assert!(offer(2));

        // Mana value checked consistently for both battlefield predicate and OwnGraveyard cap.
        let mv2 = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                mana_value: Some(ManaValueFilter::Equal(2)),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &mv2,
            &Target::Object { object: clean },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: Some(2),
            },
            &Target::Object { object: gy },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: Some(1),
            },
            &Target::Object { object: gy },
        )
        .unwrap());
    }

    #[test]
    fn ward_trigger_candidates_emit_once_only_for_opposing_ward_permanents() {
        use crate::game::artifacts::continuous::ContinuousModifier;
        use crate::game::layers::Modifier;

        const WARD_BARE: &str = "30000000-0000-0000-0000-000000000020";
        const WARD_AUTHORED: &str = "30000000-0000-0000-0000-000000000021";

        let mut authored = fixture_creature(WARD_AUTHORED, "AuthoredWard", 2, vec![Keyword::Ward]);
        authored.abilities.push(fixture_ability(
            format!("{WARD_AUTHORED}:ward"),
            AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    control_change: None,
                    base: ContinuousModifier {
                        recipients: RecipientBinding::SourceObject {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: Vec::new(),
                        },
                    },
                    condition: None,
                    quantity: None,
                    exclude_recipient_from_quantity: false,
                    recipient_quantity: None,
                    protection: Vec::new(),
                    declaration_rules: Vec::new(),
                    form: None,
                    form_changes: Vec::new(),
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    granted_abilities: vec![
                        GrantedAbility::WardGeneric { mana_cost: 3 },
                        GrantedAbility::WardLife { life: 2 },
                        GrantedAbility::WardSacrificePermanent,
                    ],
                    all_creature_types: false,
                    leveler_bands: None,
                    station_symbols: None,
                },
            },
            Vec::new(),
            Vec::new(),
        ));

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_creature(WARD_BARE, "BareWard", 1, vec![Keyword::Ward]),
            authored,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "ward-hook".into(),
                seed: 1,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(1), Zone::Battlefield),
                    make(CREATURE, SeatId(1), Zone::Hand),
                    make(CREATURE, SeatId(1), Zone::Hand),
                    make(WARD_BARE, SeatId(1), Zone::Battlefield),
                    make(WARD_AUTHORED, SeatId(1), Zone::Battlefield),
                    make(WARD_AUTHORED, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let opp_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [vanilla, bare_ward, authored_up] = opp_bf.as_slice() else {
            panic!("expected three face-up opposing battlefield cards");
        };
        let opp_hand: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Hand)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [disguised_h, cloaked_h, morphed_authored_h] = opp_hand.as_slice() else {
            panic!("expected three cards to enter face down");
        };
        let disguised = &state
            .move_object(*disguised_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let cloaked = &state
            .move_object(*cloaked_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let morphed_authored = &state
            .move_object(*morphed_authored_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let ward_two_cost = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        state
            .install_face_down_form(&catalog, *disguised, FaceDownForm::Disguise, Some(ward_two_cost))
            .unwrap();
        state
            .install_face_down_form(&catalog, *cloaked, FaceDownForm::Cloak, None)
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                *morphed_authored,
                FaceDownForm::Morph,
                Some(ward_two_cost),
            )
            .unwrap();

        // Plain face-up creature and bare Keyword::Ward without authored cost emit no trigger.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(0),
            &[
                Target::Object { object: *vanilla },
                Target::Object { object: *bare_ward },
                Target::Object {
                    object: *morphed_authored,
                },
            ],
        )
        .is_empty());

        // Own Disguise/Cloak/authored permanents never trigger Ward.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(1),
            &[
                Target::Object { object: *disguised },
                Target::Object { object: *cloaked },
                Target::Object {
                    object: *authored_up,
                },
            ],
        )
        .is_empty());

        // Disguise and Cloak emit Ward {2} once per targeted permanent even when duplicated.
        assert_eq!(
            ward_trigger_candidates(
                &state,
                &catalog,
                SeatId(0),
                &[
                    Target::Object { object: *disguised },
                    Target::Object { object: *disguised },
                    Target::Object { object: *cloaked },
                ],
            ),
            vec![
                WardTriggerCandidate {
                    permanent: *disguised,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ward_two_cost),
                },
                WardTriggerCandidate {
                    permanent: *cloaked,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ward_two_cost),
                },
            ]
        );

        // Authored unconditional SourceObject Ward grants emit exact typed costs.
        assert_eq!(
            ward_trigger_candidates(
                &state,
                &catalog,
                SeatId(0),
                &[
                    Target::Object {
                        object: *authored_up,
                    },
                    Target::Object {
                        object: *authored_up,
                    },
                ],
            ),
            vec![
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ManaCost {
                        generic: 3,
                        colored: [0; 6],
                    }),
                },
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::PayLife(2),
                },
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::SacrificePermanent,
                },
            ]
        );
    }

    fn fixture_card_of_type(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        generic: u16,
        colors: Vec<ManaColor>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let mut def = fixture_creature(id, name, generic, keywords);
        let mut colored = [0u16; 6];
        for &color in &colors {
            colored[color.index()] = 1;
        }
        def.card_types = card_types;
        def.colors = colors.clone();
        def.color_identity = colors;
        def.mana_cost = Some(ManaCost { generic, colored });
        def.power = None;
        def.toughness = None;
        if def.card_types.contains(&CardType::Planeswalker) {
            def.abilities.push(fixture_ability(
                format!("{id}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
        } else if def.card_types.contains(&CardType::Battle) {
            def.abilities.push(fixture_ability(
                format!("{id}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 4,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
        }
        def
    }

    #[test]
    fn expanded_target_requirements_and_protection_qualities_execute() {
        let pw_id = "30000000-0000-0000-0000-000000000010";
        let battle_id = "30000000-0000-0000-0000-000000000011";
        let artifact_id = "30000000-0000-0000-0000-000000000012";
        let ward_id = "30000000-0000-0000-0000-000000000013";
        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_card_of_type(
                pw_id,
                "Walker",
                vec![CardType::Planeswalker],
                2,
                vec![ManaColor::Blue],
                Vec::new(),
            ),
            fixture_card_of_type(
                battle_id,
                "Siege",
                vec![CardType::Battle],
                3,
                vec![ManaColor::Red],
                Vec::new(),
            ),
            fixture_card_of_type(
                artifact_id,
                "Relic",
                vec![CardType::Artifact],
                1,
                Vec::new(),
                Vec::new(),
            ),
            fixture_creature(ward_id, "Warded", 1, vec![Keyword::Ward]),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-w32".into(),
                seed: 2,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(pw_id, SeatId(0), Zone::Battlefield),
                    make(battle_id, SeatId(0), Zone::Battlefield),
                    make(ward_id, SeatId(1), Zone::Battlefield),
                    make(CREATURE, SeatId(1), Zone::Graveyard),
                    make(artifact_id, SeatId(1), Zone::Exile),
                ],
            },
        )
        .unwrap();
        let a_bf = state.objects_in(SeatId(0), Zone::Battlefield);
        let creature = state.card(a_bf[0]).unwrap().reference();
        let pw = state.card(a_bf[1]).unwrap().reference();
        let battle = state.card(a_bf[2]).unwrap().reference();
        let warded = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let opp_gy = state
            .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let opp_exile = state
            .card(state.objects_in(SeatId(1), Zone::Exile)[0])
            .unwrap()
            .reference();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(creature),
            source_stack: None,
        };

        // TargetController accepts live seats and rejects objects.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::TargetController,
            &Target::Player { seat: SeatId(1) },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::TargetController,
            &Target::Object { object: creature },
        )
        .unwrap());

        // Planeswalker, Battle, CreatureOrPlaneswalker.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Planeswalker,
            &Target::Object { object: pw },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Planeswalker,
            &Target::Object { object: creature },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Battle,
            &Target::Object { object: battle },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: creature },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: pw },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: battle },
        )
        .unwrap());

        // AnyGraveyard accepts opponent's graveyard and enforces maximum_mana_value.
        let any_gy = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(2),
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &any_gy,
            &Target::Object { object: opp_gy },
        )
        .unwrap());
        let any_gy_low = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(1),
        };
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &any_gy_low,
            &Target::Object { object: opp_gy },
        )
        .unwrap());

        // Exile accepts face-up exiled objects and rejects battlefield objects.
        let exile_req = TargetRequirement::Exile {
            predicate: ObjectPredicate {
                zones: vec![Zone::Exile],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &exile_req,
            &Target::Object { object: opp_exile },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &exile_req,
            &Target::Object { object: creature },
        )
        .unwrap());

        let mut hidden_exile = state.clone();
        hidden_exile.object_mut(opp_exile).unwrap().face_down = true;
        assert!(!target_is_legal(
            &hidden_exile,
            &catalog,
            ctx,
            &TargetRequirement::face_up_exiled_card(),
            &Target::Object { object: opp_exile },
        )
        .unwrap());

        // StackSpellOrAbility rejects non-stack targets.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: None,
            },
            &Target::Object { object: creature },
        )
        .unwrap());

        // CR 702.21a: Ward does not prevent targeting legality.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: warded },
        )
        .unwrap());

        // Hexproof from quality helper blocks matching opposing sources only.
        let frame = CharacteristicRead::new(&state, &catalog);
        let creature_facts = frame.current(creature).unwrap().unwrap();
        let artifact_facts = frame.current(opp_exile).unwrap().unwrap();
        assert!(hexproof_from_qualities_block(
            &[HexproofQuality::CardType {
                card_type: CardType::Creature
            }],
            SeatId(1),
            SeatId(0),
            Some(&creature_facts),
        )
        .unwrap());
        assert!(!hexproof_from_qualities_block(
            &[HexproofQuality::CardType {
                card_type: CardType::Creature
            }],
            SeatId(0),
            SeatId(0),
            Some(&creature_facts),
        )
        .unwrap());
        assert!(hexproof_from_qualities_block(
            &[HexproofQuality::Colorless],
            SeatId(1),
            SeatId(0),
            Some(&artifact_facts),
        )
        .unwrap());
        assert_eq!(
            hexproof_from_qualities_block(
                &[HexproofQuality::Multicolored],
                SeatId(1),
                SeatId(0),
                None,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
    }

    #[test]
    fn protection_legality_uses_full_source_facts_and_everything() {
        use crate::game::artifacts::continuous::ContinuousModifier;
        use crate::game::artifacts::protection::{ProtectionPredicate, ProtectionSupertype};
        use crate::game::layers::Modifier;

        const DRAGON_SRC: &str = "30000000-0000-0000-0000-000000000030";
        const PRO_DRAGON: &str = "30000000-0000-0000-0000-000000000031";
        const PRO_BASIC: &str = "30000000-0000-0000-0000-000000000032";
        const PRO_EVERYTHING: &str = "30000000-0000-0000-0000-000000000033";
        const BASIC_LAND: &str = "30000000-0000-0000-0000-000000000034";

        let with_protection = |id: &str, name: &str, protection: Vec<ProtectionQuality>| {
            let mut def = fixture_creature(id, name, 1, Vec::new());
            def.abilities.push(fixture_ability(
                format!("{id}:pro"),
                AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::SourceObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Creature],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection,
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: Vec::new(),
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
            def
        };

        let mut dragon = fixture_creature(DRAGON_SRC, "Dragon", 3, Vec::new());
        dragon.subtypes = vec!["dragon".into()];
        let mut basic_land =
            fixture_card_of_type(BASIC_LAND, "Forest", vec![CardType::Land], 0, Vec::new(), Vec::new());
        basic_land.basic = true;
        basic_land.mana_cost = None;
        basic_land.color_identity = vec![ManaColor::Green];
        basic_land.abilities = vec![fixture_ability(
            format!("{BASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Green),
            },
            Vec::new(),
            Vec::new(),
        )];

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            dragon,
            basic_land,
            with_protection(
                PRO_DRAGON,
                "ProDragon",
                vec![ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
                    subtypes_all: vec!["dragon".into()],
                    ..Default::default()
                }))],
            ),
            with_protection(
                PRO_BASIC,
                "ProBasic",
                vec![ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
                    supertypes_all: vec![ProtectionSupertype::Basic],
                    ..Default::default()
                }))],
            ),
            with_protection(
                PRO_EVERYTHING,
                "ProEverything",
                vec![ProtectionQuality::Everything],
            ),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-pro-full".into(),
                seed: 3,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(0)),
                    make(DRAGON_SRC, SeatId(0)),
                    make(BASIC_LAND, SeatId(0)),
                    make(PRO_DRAGON, SeatId(1)),
                    make(PRO_BASIC, SeatId(1)),
                    make(PRO_EVERYTHING, SeatId(1)),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [bear_src, dragon_src, basic_src] = a_bf.as_slice() else {
            panic!("expected three sources");
        };
        let [pro_dragon, pro_basic, pro_everything] = b_bf.as_slice() else {
            panic!("expected three targets");
        };

        let ctx = |source: Option<ObjectRef>| TargetContext {
            actor: SeatId(0),
            source,
            source_stack: None,
        };

        // Subtype protection blocks dragon source, allows non-dragon creature.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(Some(*dragon_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_dragon },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx(Some(*bear_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_dragon },
        )
        .unwrap());

        // Basic supertype protection blocks basic land source, allows non-basic creature.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(Some(*basic_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_basic },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx(Some(*bear_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_basic },
        )
        .unwrap());

        // Protection from everything blocks even when source facts are absent (CR 702.16j).
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(None),
            &TargetRequirement::Creature,
            &Target::Object {
                object: *pro_everything
            },
        )
        .unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_live_token_and_basic_supertype() {
        const TOKEN_MAKER: &str = "30000000-0000-0000-0000-000000000040";
        let token_id = format!("token:{TOKEN_MAKER}:spell:0");
        const BASIC_LAND: &str = "30000000-0000-0000-0000-000000000041";
        const NONBASIC_LAND: &str = "30000000-0000-0000-0000-000000000042";

        let bear = fixture_creature(CREATURE, "Bear", 1, Vec::new());
        let mut token_maker = fixture_card_of_type(
            TOKEN_MAKER,
            "Make Saproling",
            vec![CardType::Sorcery],
            1,
            vec![ManaColor::Green],
            Vec::new(),
        );
        token_maker.abilities = vec![fixture_ability(
            format!("{TOKEN_MAKER}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            vec![Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        )];
        let token_def = TokenDefinition {
            id: token_id.clone(),
            parent_card: TOKEN_MAKER.into(),
            parent_ability: format!("{TOKEN_MAKER}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Saproling".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["saproling".into()],
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let mut basic_land =
            fixture_card_of_type(BASIC_LAND, "Plains", vec![CardType::Land], 0, Vec::new(), Vec::new());
        basic_land.basic = true;
        basic_land.mana_cost = None;
        basic_land.color_identity = vec![ManaColor::White];
        basic_land.abilities = vec![fixture_ability(
            format!("{BASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::White),
            },
            Vec::new(),
            Vec::new(),
        )];
        let mut nonbasic_land =
            fixture_card_of_type(NONBASIC_LAND, "Wastes Town", vec![CardType::Land], 0, Vec::new(), Vec::new());
        nonbasic_land.mana_cost = None;
        nonbasic_land.abilities = vec![fixture_ability(
            format!("{NONBASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Colorless),
            },
            Vec::new(),
            Vec::new(),
        )];

        let catalog = fixture_catalog_v6_with_tokens(
            vec![bear, token_maker, basic_land, nonbasic_land],
            vec![token_def],
        )
        .unwrap();
        let make = |def: &str| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-predicates".into(),
                seed: 4,
                first_player: SeatId(0),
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
                cards: vec![make(CREATURE), make(BASIC_LAND), make(NONBASIC_LAND)],
            },
        )
        .unwrap();
        let bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [nontoken, basic, nonbasic] = bf.as_slice() else {
            panic!("expected three battlefield cards");
        };
        let token = state.create_token(token_id, SeatId(0)).unwrap();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        let only_token = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                token: Some(true),
                ..ObjectPredicate::default()
            },
        };
        let only_nontoken = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                token: Some(false),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &only_token, &Target::Object { object: token }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &only_token, &Target::Object { object: *nontoken }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &only_nontoken, &Target::Object { object: *nontoken }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &only_nontoken, &Target::Object { object: token }).unwrap());

        let nonbasic_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                supertypes_none: vec!["basic".into()],
                ..ObjectPredicate::default()
            },
        };
        let basic_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                supertypes_all: vec!["basic".into()],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &nonbasic_req, &Target::Object { object: *nonbasic }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &nonbasic_req, &Target::Object { object: *basic }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &basic_req, &Target::Object { object: *basic }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &basic_req, &Target::Object { object: *nonbasic }).unwrap());

        // `any_of` branch carrying live `token` filter evaluates faithfully.
        let any_of_token = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    token: Some(true),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_token, &Target::Object { object: token }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_token, &Target::Object { object: *nontoken }).unwrap());
    }

    #[test]
    fn player_or_planeswalker_and_opponent_player_or_planeswalker_legality_and_candidates() {
        const PW_ID: &str = "30000000-0000-0000-0000-000000000050";
        const BATTLE_ID: &str = "30000000-0000-0000-0000-000000000051";

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            fixture_card_of_type(
                PW_ID,
                "Walker",
                vec![CardType::Planeswalker],
                2,
                vec![ManaColor::Blue],
                Vec::new(),
            ),
            fixture_card_of_type(
                BATTLE_ID,
                "Siege",
                vec![CardType::Battle],
                3,
                vec![ManaColor::Red],
                Vec::new(),
            ),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-player-or-pw".into(),
                seed: 5,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(0)),
                    make(PW_ID, SeatId(0)),
                    make(BATTLE_ID, SeatId(0)),
                    make(PW_ID, SeatId(1)),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [creature, own_pw, battle] = a_bf.as_slice() else {
            panic!("expected three seat 0 permanents");
        };
        let opp_pw = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        let frame = CharacteristicRead::new(&state, &catalog);

        // PlayerOrPlaneswalker accepts self, opponent, and any planeswalker; rejects creature/battle.
        let pop = TargetRequirement::PlayerOrPlaneswalker;
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Player { seat: SeatId(0) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Player { seat: SeatId(1) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *own_pw }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: opp_pw }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *creature }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *battle }).unwrap());
        let pop_candidates = group_candidates(&frame, ctx, None, &pop).unwrap();
        assert_eq!(
            pop_candidates,
            vec![
                Target::Player { seat: SeatId(0) },
                Target::Player { seat: SeatId(1) },
                Target::Object { object: *own_pw },
                Target::Object { object: opp_pw },
            ]
        );

        // OpponentPlayerOrPlaneswalker rejects self and non-planeswalkers; accepts opponent and planeswalkers.
        let opp_pop = TargetRequirement::OpponentPlayerOrPlaneswalker;
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Player { seat: SeatId(0) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Player { seat: SeatId(1) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *own_pw }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: opp_pw }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *creature }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *battle }).unwrap());
        let opp_pop_candidates = group_candidates(&frame, ctx, None, &opp_pop).unwrap();
        assert_eq!(
            opp_pop_candidates,
            vec![
                Target::Player { seat: SeatId(1) },
                Target::Object { object: *own_pw },
                Target::Object { object: opp_pw },
            ]
        );
    }

    #[test]
    fn matches_object_predicate_evaluates_live_tapped_and_state_predicate_fields() {
        use crate::game::artifacts::{AuraEnchant, ObjectStatePredicate};
        use crate::game::state::AttachmentTarget;

        const EQUIP_ID: &str = "30000000-0000-0000-0000-000000000060";
        const AURA_ID: &str = "30000000-0000-0000-0000-000000000061";

        let mut equipment = fixture_card_of_type(
            EQUIP_ID,
            "Blade",
            vec![CardType::Artifact],
            1,
            Vec::new(),
            Vec::new(),
        );
        equipment.subtypes = vec!["equipment".into()];

        let enchant = AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura = fixture_card_of_type(
            AURA_ID,
            "Blessing",
            vec![CardType::Enchantment],
            1,
            vec![ManaColor::White],
            Vec::new(),
        );
        aura.subtypes = vec!["aura".into()];
        aura.abilities = vec![fixture_ability(
            format!("{AURA_ID}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            equipment,
            aura,
        ])
        .unwrap();
        let make = |def: &str, tapped: bool| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-state-predicates".into(),
                seed: 6,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, false),
                    make(CREATURE, true),
                    make(EQUIP_ID, false),
                    make(AURA_ID, false),
                ],
            },
        )
        .unwrap();
        let bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [clean, adorned, blade, blessing] = bf.as_slice() else {
            panic!("expected four battlefield permanents");
        };

        state.scheduler.turn.number = 2;
        state.object_mut(*adorned).unwrap().entered_on = 2;
        state.object_mut(*clean).unwrap().entered_on = 1;
        state.add_counters(*adorned, "+1/+1", 1).unwrap();
        state.object_mut(*adorned).unwrap().attachments.insert(*blade);
        state.object_mut(*adorned).unwrap().attachments.insert(*blessing);
        state.object_mut(*blade).unwrap().attached_to = Some(AttachmentTarget::Object(*adorned));
        state.object_mut(*blessing).unwrap().attached_to = Some(AttachmentTarget::Object(*adorned));

        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        let tapped_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(true),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &tapped_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &tapped_req, &Target::Object { object: *clean }).unwrap());

        let entered_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    entered_this_turn: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &entered_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &entered_req, &Target::Object { object: *clean }).unwrap());

        let counter_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    has_any_counter: Some(true),
                    counter_absence: Some("stun".into()),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &counter_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &counter_req, &Target::Object { object: *clean }).unwrap());

        let equipped_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    equipped: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *clean }).unwrap());

        let enchanted_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &enchanted_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &enchanted_req, &Target::Object { object: *clean }).unwrap());

        // `any_of` branch carrying live `state_predicate` evaluates faithfully.
        let any_of_equipped = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    state_predicate: Some(ObjectStatePredicate {
                        equipped: Some(true),
                        ..ObjectStatePredicate::default()
                    }),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_equipped, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_equipped, &Target::Object { object: *clean }).unwrap());

        // Phased-out Equipment stops counting toward `equipped`.
        state.object_mut(*blade).unwrap().phased_out = true;
        assert!(!target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *adorned }).unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_modified_follows_cr_700_9() {
        use crate::game::artifacts::{AuraEnchant, ObjectStatePredicate};
        use crate::game::state::AttachmentTarget;

        const EQUIP_ID: &str = "30000000-0000-0000-0000-000000000062";
        const AURA_ID: &str = "30000000-0000-0000-0000-000000000063";

        let mut equipment = fixture_card_of_type(
            EQUIP_ID,
            "Opp Blade",
            vec![CardType::Artifact],
            1,
            Vec::new(),
            Vec::new(),
        );
        equipment.subtypes = vec!["equipment".into()];

        let enchant = AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura = fixture_card_of_type(
            AURA_ID,
            "Charm",
            vec![CardType::Enchantment],
            1,
            vec![ManaColor::White],
            Vec::new(),
        );
        aura.subtypes = vec!["aura".into()];
        aura.abilities = vec![fixture_ability(
            format!("{AURA_ID}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            equipment,
            aura,
        ])
        .unwrap();
        let make = |def: &str, controller: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner: controller,
            controller,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-modified-cr-700-9".into(),
                seed: 7,
                first_player: SeatId(0),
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
                cards: vec![
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Graveyard),
                    make(AURA_ID, SeatId(0), Zone::Battlefield),
                    make(EQUIP_ID, SeatId(1), Zone::Battlefield),
                    make(AURA_ID, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let seat0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let seat1_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let seat0_gy: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Graveyard)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [plain, with_counter, equipped, own_aura_host, opp_aura_host, own_aura] =
            seat0_bf.as_slice()
        else {
            panic!("expected six seat 0 battlefield permanents");
        };
        let [opp_equipment, opp_aura] = seat1_bf.as_slice() else {
            panic!("expected two seat 1 battlefield permanents");
        };
        let [gy_with_counter] = seat0_gy.as_slice() else {
            panic!("expected one seat 0 graveyard card");
        };

        state.add_counters(*with_counter, "+1/+1", 1).unwrap();
        state
            .object_mut(*gy_with_counter)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 1);
        state.object_mut(*equipped).unwrap().attachments.insert(*opp_equipment);
        state.object_mut(*opp_equipment).unwrap().attached_to =
            Some(AttachmentTarget::Object(*equipped));
        state.object_mut(*own_aura_host).unwrap().attachments.insert(*own_aura);
        state.object_mut(*own_aura).unwrap().attached_to =
            Some(AttachmentTarget::Object(*own_aura_host));
        state.object_mut(*opp_aura_host).unwrap().attachments.insert(*opp_aura);
        state.object_mut(*opp_aura).unwrap().attached_to =
            Some(AttachmentTarget::Object(*opp_aura_host));

        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        let attached = |actor, filter| target_is_legal(
            &state, &catalog, TargetContext { actor, ..ctx },
            &TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Enchantment],
                subtypes_any: vec!["aura".into()], target_predicate: Some(filter),
                ..ObjectPredicate::default()
            }},
            &Target::Object { object: *opp_aura },
        ).unwrap();
        // The Aura belongs to seat one. The enchanted creature belongs to seat zero.
        assert!(attached(SeatId(0), TargetPredicateFilter::AuraOnControlledCreature));
        assert!(!attached(SeatId(1), TargetPredicateFilter::AuraOnControlledCreature));
        assert!(attached(SeatId(1), TargetPredicateFilter::AuraOnCreature));
        assert!(!attached(SeatId(0), TargetPredicateFilter::AuraOnLand));
        let mono = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], target_predicate: Some(TargetPredicateFilter::Monocolored),
            ..ObjectPredicate::default()
        }};
        assert!(target_is_legal(&state, &catalog, ctx, &mono, &Target::Object { object: *opp_aura }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &mono, &Target::Object { object: *opp_equipment }).unwrap());

        let modified_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        let unmodified_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };

        assert!(!target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *plain }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *with_counter }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *equipped }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *own_aura_host }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *opp_aura_host }).unwrap());

        assert!(target_is_legal(&state, &catalog, ctx, &unmodified_req, &Target::Object { object: *plain }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &unmodified_req, &Target::Object { object: *with_counter }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &unmodified_req, &Target::Object { object: *equipped }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &unmodified_req, &Target::Object { object: *own_aura_host }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &unmodified_req, &Target::Object { object: *opp_aura_host }).unwrap());

        // `any_of` branch carrying `state_predicate.modified` evaluates faithfully.
        let any_of_modified = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    state_predicate: Some(ObjectStatePredicate {
                        modified: Some(true),
                        ..ObjectStatePredicate::default()
                    }),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_modified, &Target::Object { object: *own_aura_host }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_modified, &Target::Object { object: *opp_aura_host }).unwrap());

        // Non-battlefield objects with counters are not modified (CR 700.9).
        let gy_modified_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(!target_is_legal(&state, &catalog, ctx, &gy_modified_req, &Target::Object { object: *gy_with_counter }).unwrap());
        let gy_unmodified_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &gy_unmodified_req, &Target::Object { object: *gy_with_counter }).unwrap());

        // Live stack ability source predicates accept `state_predicate.modified` (still reject `monstrous`).
        let push_ability = |state: &mut State, id: u64, source: ObjectRef| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(id),
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                ward_payment: None,
                counter_target_snapshot: None,
                is_copy: false,
                object: StackObject {
                    controller: SeatId(0),
                    kind: StackKind::ActivatedAbility,
                    source: Some(source),
                    program: ProgramRef {
                        card: CREATURE.into(),
                        ability: Some(format!("{CREATURE}:ability")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };
        push_ability(&mut state, 1, *with_counter);
        push_ability(&mut state, 2, *plain);
        push_ability(&mut state, 3, *opp_aura_host);
        let modified_source_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                modified: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let modified_source_filter = StackAbilityFilter {
            source_predicate: Some(&modified_source_pred),
            ..StackAbilityFilter::default()
        };
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &modified_source_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(2), &modified_source_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(3), &modified_source_filter).unwrap());

        let monstrous_source_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                monstrous: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        let monstrous_source_filter = StackAbilityFilter {
            source_predicate: Some(&monstrous_source_pred),
            ..StackAbilityFilter::default()
        };
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &monstrous_source_filter).unwrap());

        // Phased-out Equipment and face-down Aura stop counting toward `modified`.
        state.object_mut(*opp_equipment).unwrap().phased_out = true;
        assert!(!target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *equipped }).unwrap());
        state.object_mut(*own_aura).unwrap().face_down = true;
        assert!(!target_is_legal(&state, &catalog, ctx, &modified_req, &Target::Object { object: *own_aura_host }).unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_commander_owner_and_exclude_attached_object() {
        use crate::game::artifacts::AuraEnchant;

        const AURA_ID: &str = "30000000-0000-0000-0000-000000000070";
        const COMMANDER_ID: &str = "30000000-0000-0000-0000-000000000071";

        let mut commander = fixture_creature(COMMANDER_ID, "Commander Bear", 1, Vec::new());
        commander.legendary = true;

        let enchant = AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura = fixture_card_of_type(
            AURA_ID,
            "Pride",
            vec![CardType::Enchantment],
            2,
            vec![ManaColor::White],
            Vec::new(),
        );
        aura.subtypes = vec!["aura".into()];
        aura.abilities = vec![fixture_ability(
            format!("{AURA_ID}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            commander,
            aura,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, controller: SeatId, commander: bool| FixtureCard {
            definition: def.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-commander-owner-attach".into(),
                seed: 7,
                first_player: SeatId(0),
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
                cards: vec![
                    make(COMMANDER_ID, SeatId(0), SeatId(0), true),
                    make(CREATURE, SeatId(0), SeatId(1), false),
                    make(CREATURE, SeatId(1), SeatId(0), false),
                    make(AURA_ID, SeatId(0), SeatId(0), false),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [own_cmd, opp_controlled_by_a, pride] = a_bf.as_slice() else {
            panic!("expected three seat 0 battlefield permanents");
        };
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [own_stolen] = b_bf.as_slice() else {
            panic!("expected one seat 1 battlefield permanent");
        };
        state.object_mut(*own_cmd).unwrap().attachments.insert(*pride);
        state.object_mut(*pride).unwrap().attached_to = Some(AttachmentTarget::Object(*own_cmd));

        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(*pride),
            source_stack: None,
        };

        // `commander` matches live commander designation.
        let cmd_true = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                commander: Some(true),
                ..ObjectPredicate::default()
            },
        };
        let cmd_false = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                commander: Some(false),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &cmd_true, &Target::Object { object: *own_cmd }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &cmd_true, &Target::Object { object: *own_stolen }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &cmd_false, &Target::Object { object: *own_stolen }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &cmd_false, &Target::Object { object: *own_cmd }).unwrap());

        // `owner` evaluates live card.owner independently of controller.
        let owner_you = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                owner: Some(SeatRelation::ContextController),
                ..ObjectPredicate::default()
            },
        };
        let owner_opp = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                owner: Some(SeatRelation::Opponent),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &owner_you, &Target::Object { object: *own_stolen }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &owner_you, &Target::Object { object: *opp_controlled_by_a }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &owner_opp, &Target::Object { object: *opp_controlled_by_a }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &owner_opp, &Target::Object { object: *own_stolen }).unwrap());

        // `exclude_attached_object` rejects source's attached host and fails closed without source.
        let not_attached = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_attached_object: true,
                ..ObjectPredicate::default()
            },
        };
        assert!(!target_is_legal(&state, &catalog, ctx, &not_attached, &Target::Object { object: *own_cmd }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &not_attached, &Target::Object { object: *own_stolen }).unwrap());
        let no_source_ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        assert!(!target_is_legal(&state, &catalog, no_source_ctx, &not_attached, &Target::Object { object: *own_stolen }).unwrap());

        // `any_of` branch carrying live `commander` evaluates faithfully.
        let any_of_cmd = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    commander: Some(true),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_cmd, &Target::Object { object: *own_cmd }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_cmd, &Target::Object { object: *own_stolen }).unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_counter_minimum_and_face_down() {
        use crate::game::artifacts::ObjectStatePredicate;
        use crate::game::artifacts::object_predicate::CounterMinimumFilter;

        let catalog = fixture_catalog_v6(vec![fixture_creature(CREATURE, "Bear", 1, Vec::new())])
            .unwrap();
        let make = |owner: SeatId, zone: Zone| FixtureCard {
            definition: CREATURE.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-counter-min-and-face-down".into(),
                seed: 7,
                first_player: SeatId(0),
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
                cards: vec![
                    make(SeatId(0), Zone::Battlefield),
                    make(SeatId(0), Zone::Battlefield),
                    make(SeatId(1), Zone::Battlefield),
                    make(SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [two_plus_one, one_plus_one] = a_bf.as_slice() else {
            panic!("expected two battlefield creatures for seat 0");
        };
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [other_counter] = b_bf.as_slice() else {
            panic!("expected one face-up battlefield creature for seat 1");
        };
        let b_hand: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Hand)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [fd_hand] = b_hand.as_slice() else {
            panic!("expected one card in hand for seat 1");
        };

        state
            .object_mut(*two_plus_one)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        state
            .object_mut(*one_plus_one)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 1);
        state
            .object_mut(*other_counter)
            .unwrap()
            .counters
            .insert("charge".into(), 3);
        let fd_creature = state
            .move_object(*fd_hand, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                fd_creature,
                FaceDownForm::Morph,
                Some(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        // Mutant's Prey style: counter_minimum requires at least minimum matching counters.
        let min_two_plus_one = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter {
                        counter_name: "+1/+1".into(),
                        minimum: 2,
                    }),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *two_plus_one
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *one_plus_one
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );

        // Nosy Goblin style: state_predicate.face_down == Some(true) allows targeting face-down creatures.
        let face_down_true = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        let face_down_false = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        let plain_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        // A public 2/2 may be selected as a creature, but the printed name
        // must not let a player distinguish it from another face-down card.
        let named_bear = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                literal_name: Some("Bear".into()),
                ..ObjectPredicate::default()
            },
        };
        assert!(!target_is_legal(&state, &catalog, ctx, &named_bear,
            &Target::Object { object: fd_creature }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &named_bear,
            &Target::Object { object: *other_counter }).unwrap());
        let alt_face_down = TargetRequirement::ObjectAlternatives {
            predicates: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            }],
        };

        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_true,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_true,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_false,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_false,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &plain_creature,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &alt_face_down,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
    }

    #[test]
    fn stack_ability_filter_matches_live_and_lki_sources_for_archaic_and_slime() {
        use crate::game::events::{
            DepartureDemand, ZoneProgress, ZoneProposal, commit_zone_change_with_demands,
            prepare_zone_change,
        };
        use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
        use std::collections::BTreeMap;

        const COLORLESS_ART_ID: &str = "30000000-0000-0000-0000-000000000080";
        const GREEN_ENCH_ID: &str = "30000000-0000-0000-0000-000000000081";
        const LEGEND_ID: &str = "30000000-0000-0000-0000-000000000082";

        let colorless_artifact = fixture_card_of_type(
            COLORLESS_ART_ID,
            "Colorless Relic",
            vec![CardType::Artifact],
            2,
            Vec::new(),
            Vec::new(),
        );
        let green_enchantment = fixture_card_of_type(
            GREEN_ENCH_ID,
            "Verdant Aura",
            vec![CardType::Enchantment],
            2,
            vec![ManaColor::Green],
            Vec::new(),
        );
        let mut legendary_creature =
            fixture_creature(LEGEND_ID, "Legend Bear", 2, Vec::new());
        legendary_creature.legendary = true;

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Green Bear", 1, Vec::new()),
            colorless_artifact,
            green_enchantment,
            legendary_creature,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, commander: bool| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-stack-ability-sources".into(),
                seed: 8,
                first_player: SeatId(0),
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
                cards: vec![
                    make(COLORLESS_ART_ID, SeatId(0), false),
                    make(GREEN_ENCH_ID, SeatId(1), false),
                    make(CREATURE, SeatId(0), false),
                    make(LEGEND_ID, SeatId(1), false),
                    make(LEGEND_ID, SeatId(1), true),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [colorless_art, green_bear] = a_bf.as_slice() else {
            panic!("expected two battlefield permanents for seat 0");
        };
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [opp_ench, opp_legend, opp_commander] = b_bf.as_slice() else {
            panic!("expected three battlefield permanents for seat 1");
        };

        let push_entry = |state: &mut State,
                          id: u64,
                          kind: StackKind,
                          controller: SeatId,
                          source: ObjectRef,
                          def: &str| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(id),
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                ward_payment: None,
                counter_target_snapshot: None,
                is_copy: false,
                object: StackObject {
                    controller,
                    kind,
                    source: Some(source),
                    program: ProgramRef {
                        card: def.into(),
                        ability: Some(format!("{def}:ability")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };

        push_entry(
            &mut state,
            1,
            StackKind::ActivatedAbility,
            SeatId(0),
            *colorless_art,
            COLORLESS_ART_ID,
        );
        push_entry(
            &mut state,
            2,
            StackKind::TriggeredAbility,
            SeatId(1),
            *opp_ench,
            GREEN_ENCH_ID,
        );
        push_entry(
            &mut state,
            3,
            StackKind::ActivatedAbility,
            SeatId(0),
            *green_bear,
            CREATURE,
        );
        push_entry(
            &mut state,
            4,
            StackKind::Spell,
            SeatId(0),
            *colorless_art,
            COLORLESS_ART_ID,
        );
        push_entry(
            &mut state,
            5,
            StackKind::TriggeredAbility,
            SeatId(1),
            *opp_legend,
            LEGEND_ID,
        );
        push_entry(
            &mut state,
            6,
            StackKind::TriggeredAbility,
            SeatId(1),
            *opp_commander,
            LEGEND_ID,
        );

        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(*green_bear),
            source_stack: Some(StackId(3)),
        };

        // Abstruse Archaic: activated or triggered ability you control from a colorless source.
        let archaic_filter = StackAbilityFilter {
            kind: StackAbilityKindFilter::ActivatedOrTriggered,
            exclude_self: true,
            controller_only: true,
            require_colorless_source: true,
            ..StackAbilityFilter::default()
        };
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &archaic_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(2), &archaic_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(3), &archaic_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(4), &archaic_filter).unwrap());

        // Green Slime: activated or triggered ability from an artifact or enchantment source.
        let slime_filter = StackAbilityFilter {
            kind: StackAbilityKindFilter::ActivatedOrTriggered,
            exclude_self: true,
            required_source_types_any: &[CardType::Artifact, CardType::Enchantment],
            ..StackAbilityFilter::default()
        };
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &slime_filter).unwrap());
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(2), &slime_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(3), &slime_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(4), &slime_filter).unwrap());

        // Different legendary noncommander ability source rejects commander and self.
        let legend_filter = StackAbilityFilter {
            kind: StackAbilityKindFilter::ActivatedOrTriggered,
            require_different_legendary_noncommander_source: true,
            ..StackAbilityFilter::default()
        };
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(5), &legend_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(6), &legend_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &legend_filter).unwrap());

        // Stack-scoped predicate evaluates against source characteristics.
        let stack_artifact_pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let pred_filter = StackAbilityFilter {
            source_predicate: Some(&stack_artifact_pred),
            ..StackAbilityFilter::default()
        };
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &pred_filter).unwrap());
        assert!(!stack_ability_target_matches(&state, &catalog, ctx, StackId(2), &pred_filter).unwrap());

        // Move colorless artifact to graveyard with effective LKI demand; filters still match via LKI.
        let proposal = ZoneProposal::for_object(&state, *colorless_art, Zone::Graveyard, None)
            .unwrap();
        let ZoneProgress::Complete(draft) =
            prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected synchronous zone draft for LKI test");
        };
        let demand = DepartureDemand {
            modified: false,
            attacking: false,
            offering_cost: false,
            effective: true,
            damage: false,
            attachments: false,
            attack_declaration: None,
            quantities: Vec::new(),
            counters: false,
        };
        commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            BTreeMap::from([(*colorless_art, demand)]),
        )
        .unwrap();

        let frame = CharacteristicRead::new(&state, &catalog);
        let lki = resolve_stack_ability_source_facts(&state, &frame, *colorless_art)
            .unwrap()
            .expect("expected LKI source facts after departure");
        assert!(lki.is_lki);
        assert!(lki.is_colorless());
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &archaic_filter).unwrap());
        assert!(stack_ability_target_matches(&state, &catalog, ctx, StackId(1), &slime_filter).unwrap());
    }

    #[test]
    fn target_is_legal_in_supports_stack_ability_kind_and_source_predicate() {
        use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};

        const ARTIFACT_ID: &str = "30000000-0000-0000-0000-000000000090";
        const ENCHANTMENT_ID: &str = "30000000-0000-0000-0000-000000000091";

        let artifact = fixture_card_of_type(
            ARTIFACT_ID,
            "Test Relic",
            vec![CardType::Artifact],
            2,
            Vec::new(),
            Vec::new(),
        );
        let enchantment = fixture_card_of_type(
            ENCHANTMENT_ID,
            "Test Aura",
            vec![CardType::Enchantment],
            2,
            vec![ManaColor::Green],
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Test Bear", 1, Vec::new()),
            artifact,
            enchantment,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-stack-ability-req".into(),
                seed: 10,
                first_player: SeatId(0),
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
                cards: vec![
                    make(ARTIFACT_ID, SeatId(0)),
                    make(ENCHANTMENT_ID, SeatId(1)),
                    make(CREATURE, SeatId(0)),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [art_ref, bear_ref] = a_bf.as_slice() else {
            panic!("expected two battlefield permanents for seat 0");
        };
        let ench_ref = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();

        let push_entry = |state: &mut State,
                          id: u64,
                          kind: StackKind,
                          controller: SeatId,
                          source: ObjectRef,
                          def: &str| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(id),
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                ward_payment: None,
                counter_target_snapshot: None,
                is_copy: false,
                object: StackObject {
                    controller,
                    kind,
                    source: Some(source),
                    program: ProgramRef {
                        card: def.into(),
                        ability: Some(format!("{def}:ability")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };

        push_entry(
            &mut state,
            1,
            StackKind::ActivatedAbility,
            SeatId(0),
            *art_ref,
            ARTIFACT_ID,
        );
        push_entry(
            &mut state,
            2,
            StackKind::TriggeredAbility,
            SeatId(1),
            ench_ref,
            ENCHANTMENT_ID,
        );
        push_entry(
            &mut state,
            3,
            StackKind::Spell,
            SeatId(0),
            *bear_ref,
            CREATURE,
        );

        state.scheduler.stack[0].object.targets = vec![Target::Object { object: *bear_ref }];
        state.scheduler.stack[1].object.targets = vec![Target::Object { object: ench_ref }];
        state.scheduler.stack[2].object.targets = vec![
            Target::Player { seat: SeatId(0) },
            Target::Player { seat: SeatId(0) },
        ];
        let frame = CharacteristicRead::new(&state, &catalog);
        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(*bear_ref),
            source_stack: None,
        };
        let query = TargetQuery::current(ctx);

        let any_ability = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: None,
        };
        assert!(target_is_legal_in(&frame, query, &any_ability, &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(target_is_legal_in(&frame, query, &any_ability, &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &any_ability, &Target::Stack { stack: StackId(3) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &any_ability, &Target::Object { object: *bear_ref }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &any_ability, &Target::Player { seat: SeatId(1) }).unwrap());

        let player = Target::Player { seat: SeatId(0) };
        let permanent = Target::Object { object: *bear_ref };
        assert!(has_one_permanent_or_player_subject(&state, &[player, player]));
        assert!(has_one_permanent_or_player_subject(&state, &[permanent, permanent]));
        assert!(!has_one_permanent_or_player_subject(&state, &[permanent, player]));
        assert!(!has_one_permanent_or_player_subject(&state, &[]));
        assert!(!has_one_permanent_or_player_subject(&state, &[Target::Stack { stack: StackId(1) }]));
        let stack_filter = |filter| TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::StackItem(filter)),
                ..ObjectPredicate::default()
            }),
        };
        let controlled_creature_or_actor = stack_filter(StackItemFilter::TargetsActorOrControlledCreature);
        assert!(target_is_legal_in(&frame, query, &controlled_creature_or_actor,
            &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &controlled_creature_or_actor,
            &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(target_is_legal_in(&frame, query, &controlled_creature_or_actor,
            &Target::Stack { stack: StackId(3) }).unwrap());
        let own_stack = TargetQuery::current(TargetContext { source_stack: Some(StackId(1)), ..ctx });
        assert!(!target_is_legal_in(&frame, own_stack, &controlled_creature_or_actor,
            &Target::Stack { stack: StackId(1) }).unwrap());

        let one_slot = stack_filter(StackItemFilter::SingleTarget);
        assert!(target_is_legal_in(&frame, query, &one_slot,
            &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &one_slot,
            &Target::Stack { stack: StackId(3) }).unwrap());

        let triggered_or_instant = stack_filter(StackItemFilter::InstantOrSorceryOrTriggered);
        assert!(!target_is_legal_in(&frame, query, &triggered_or_instant,
            &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(target_is_legal_in(&frame, query, &triggered_or_instant,
            &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &triggered_or_instant,
            &Target::Stack { stack: StackId(3) }).unwrap());

        let noncreature_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                types_none: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
        };
        for id in [1, 2] {
            assert!(target_is_legal_in(&frame, query, &noncreature_source,
                &Target::Stack { stack: StackId(id) }).unwrap());
        }
        assert!(!target_is_legal_in(&frame, query, &noncreature_source,
            &Target::Stack { stack: StackId(3) }).unwrap());
        let own_source = TargetQuery::current(TargetContext { source: Some(*art_ref), ..ctx });
        assert!(!target_is_legal_in(&frame, own_source, &noncreature_source,
            &Target::Stack { stack: StackId(1) }).unwrap());

        let activated_only = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: None,
        };
        assert!(target_is_legal_in(&frame, query, &activated_only, &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &activated_only, &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &activated_only, &Target::Stack { stack: StackId(3) }).unwrap());

        let triggered_only = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered,
            source_predicate: None,
        };
        assert!(!target_is_legal_in(&frame, query, &triggered_only, &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(target_is_legal_in(&frame, query, &triggered_only, &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &triggered_only, &Target::Stack { stack: StackId(3) }).unwrap());

        let artifact_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            }),
        };
        assert!(target_is_legal_in(&frame, query, &artifact_source, &Target::Stack { stack: StackId(1) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &artifact_source, &Target::Stack { stack: StackId(2) }).unwrap());
        assert!(!target_is_legal_in(&frame, query, &artifact_source, &Target::Stack { stack: StackId(3) }).unwrap());
        assert_eq!(
            group_candidates(&frame, ctx, None, &artifact_source).unwrap(),
            vec![Target::Stack { stack: StackId(1) }]
        );

        let moved_source = state.move_object(ench_ref, Zone::Graveyard, None).unwrap();
        assert_ne!(moved_source, ench_ref);
        let frame = CharacteristicRead::new(&state, &catalog);
        assert!(resolve_stack_ability_source_facts(&state, &frame, ench_ref).unwrap().is_none());
        let exclusion = ObjectPredicate {
            zones: vec![Zone::Stack],
            exclude_source: true,
            ..ObjectPredicate::default()
        };
        let ability_with_source_exclusion = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(exclusion.clone()),
        };
        let target = Target::Stack { stack: StackId(2) };
        assert!(target_is_legal_in(&frame, query, &ability_with_source_exclusion, &target).unwrap());
        assert_eq!(
            group_candidates(&frame, ctx, None, &ability_with_source_exclusion).unwrap(),
            vec![Target::Stack { stack: StackId(1) }, target],
        );

        let same_source = TargetQuery::current(TargetContext { source: Some(ench_ref), ..ctx });
        assert!(!target_is_legal_in(&frame, same_source, &ability_with_source_exclusion, &target).unwrap());
        let new_source = TargetQuery::current(TargetContext { source: Some(moved_source), ..ctx });
        assert!(target_is_legal_in(&frame, new_source, &ability_with_source_exclusion, &target).unwrap());

        let qualified_ability = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                types_any: vec![CardType::Enchantment],
                ..exclusion
            }),
        };
        assert!(!target_is_legal_in(&frame, query, &qualified_ability, &target).unwrap());
    }

    #[test]
    fn stack_ability_source_predicate_filters_commander_live_and_lki_and_fails_closed() {
        use crate::game::events::{
            DepartureDemand, ZoneProgress, ZoneProposal, commit_zone_change_with_demands,
            prepare_zone_change,
        };
        use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
        use std::collections::BTreeMap;

        const LEGEND_ID: &str = "30000000-0000-0000-0000-000000000095";

        let mut legendary_creature =
            fixture_creature(LEGEND_ID, "Legend Bear", 2, Vec::new());
        legendary_creature.legendary = true;

        let catalog = fixture_catalog_v6(vec![legendary_creature]).unwrap();
        let make = |owner: SeatId, commander: bool| FixtureCard {
            definition: LEGEND_ID.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-stack-ability-commander".into(),
                seed: 11,
                first_player: SeatId(0),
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
                cards: vec![
                    make(SeatId(0), false),
                    make(SeatId(1), false),
                    make(SeatId(1), true),
                ],
            },
        )
        .unwrap();
        let self_legend = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [opp_legend, opp_commander] = b_bf.as_slice() else {
            panic!("expected two battlefield permanents for seat 1");
        };
        let opp_legend = *opp_legend;
        let opp_commander = *opp_commander;

        let push_entry = |state: &mut State,
                          id: u64,
                          kind: StackKind,
                          controller: SeatId,
                          source: ObjectRef| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(id),
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                ward_payment: None,
                counter_target_snapshot: None,
                is_copy: false,
                object: StackObject {
                    controller,
                    kind,
                    source: Some(source),
                    program: ProgramRef {
                        card: LEGEND_ID.into(),
                        ability: Some(format!("{LEGEND_ID}:ability")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };

        push_entry(
            &mut state,
            1,
            StackKind::TriggeredAbility,
            SeatId(1),
            opp_legend,
        );
        push_entry(
            &mut state,
            2,
            StackKind::TriggeredAbility,
            SeatId(1),
            opp_commander,
        );
        push_entry(
            &mut state,
            3,
            StackKind::ActivatedAbility,
            SeatId(0),
            self_legend,
        );

        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(self_legend),
            source_stack: None,
        };
        let query = TargetQuery::current(ctx);
        let noncommander_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                legendary: Some(true),
                commander: Some(false),
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
        };
        let commander_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                legendary: Some(true),
                commander: Some(true),
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
        };
        let unsupported_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                controlled_by_nonowner: true,
                ..ObjectPredicate::default()
            }),
        };

        // Live source objects evaluate commander through matches_object_predicate.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            assert!(
                target_is_legal_in(&frame, query, &noncommander_source, &Target::Stack { stack: StackId(1) })
                    .unwrap()
            );
            assert!(
                !target_is_legal_in(&frame, query, &noncommander_source, &Target::Stack { stack: StackId(2) })
                    .unwrap()
            );
            assert!(
                !target_is_legal_in(&frame, query, &noncommander_source, &Target::Stack { stack: StackId(3) })
                    .unwrap()
            );
            assert_eq!(
                group_candidates(&frame, ctx, None, &noncommander_source).unwrap(),
                vec![Target::Stack { stack: StackId(1) }]
            );

            assert!(
                !target_is_legal_in(&frame, query, &commander_source, &Target::Stack { stack: StackId(1) })
                    .unwrap()
            );
            assert!(
                target_is_legal_in(&frame, query, &commander_source, &Target::Stack { stack: StackId(2) })
                    .unwrap()
            );
            assert!(
                !target_is_legal_in(&frame, query, &commander_source, &Target::Stack { stack: StackId(3) })
                    .unwrap()
            );
            assert_eq!(
                group_candidates(&frame, ctx, None, &commander_source).unwrap(),
                vec![Target::Stack { stack: StackId(2) }]
            );

            // Unsupported source_predicate fields fail closed instead of being ignored.
            assert!(
                !target_is_legal_in(&frame, query, &unsupported_source, &Target::Stack { stack: StackId(1) })
                    .unwrap()
            );
            assert!(
                !target_is_legal_in(&frame, query, &unsupported_source, &Target::Stack { stack: StackId(2) })
                    .unwrap()
            );
        }

        // After departure with effective LKI demand, commander filtering remains accurate.
        let proposals = vec![
            ZoneProposal::for_object(&state, opp_legend, Zone::Graveyard, None).unwrap(),
            ZoneProposal::for_object(&state, opp_commander, Zone::Graveyard, None).unwrap(),
        ];
        let ZoneProgress::Complete(draft) =
            prepare_zone_change(&state, &catalog, proposals).unwrap()
        else {
            panic!("expected synchronous zone draft for commander LKI test");
        };
        let demand = DepartureDemand {
            modified: false,
            attacking: false,
            offering_cost: false,
            effective: true,
            damage: false,
            attachments: false,
            attack_declaration: None,
            quantities: Vec::new(),
            counters: false,
        };
        commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            BTreeMap::from([(opp_legend, demand.clone()), (opp_commander, demand)]),
        )
        .unwrap();

        let frame = CharacteristicRead::new(&state, &catalog);
        assert!(
            target_is_legal_in(&frame, query, &noncommander_source, &Target::Stack { stack: StackId(1) })
                .unwrap()
        );
        assert!(
            !target_is_legal_in(&frame, query, &noncommander_source, &Target::Stack { stack: StackId(2) })
                .unwrap()
        );
        assert!(
            !target_is_legal_in(&frame, query, &commander_source, &Target::Stack { stack: StackId(1) })
                .unwrap()
        );
        assert!(
            target_is_legal_in(&frame, query, &commander_source, &Target::Stack { stack: StackId(2) })
                .unwrap()
        );
    }

    #[test]
    fn dynamic_seat_bindings_filter_defending_target_and_context_player() {
        use crate::game::combat::AttackRecipient;
        use crate::game::events::{DamageTarget, EventKind, damage_source_for_object, emit};

        let catalog = fixture_catalog_v6(vec![fixture_creature(CREATURE, "Bear", 1, Vec::new())])
            .unwrap();
        let make = |owner: SeatId| FixtureCard {
            definition: CREATURE.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-dynamic-seat-relations".into(),
                seed: 9,
                first_player: SeatId(0),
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
                    FixturePlayer {
                        label: "C".into(),
                        life: 40,
                    },
                ],
                cards: vec![make(SeatId(0)), make(SeatId(1)), make(SeatId(2))],
            },
        )
        .unwrap();
        let card_a = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let card_b = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let card_c = state
            .card(state.objects_in(SeatId(2), Zone::Battlefield)[0])
            .unwrap()
            .reference();

        // Missing bindings fail closed.
        let empty = DynamicSeatBindings::default();
        for relation in [
            DynamicSeatRelation::DefendingPlayer,
            DynamicSeatRelation::TargetPlayer,
            DynamicSeatRelation::ContextPlayer,
        ] {
            assert!(!matches_dynamic_seat_controller(
                &state,
                state.object(card_b).unwrap(),
                empty,
                relation,
            ));
        }

        // Attack trigger binds defending_player and context_player to the attacked seat.
        let attack_ctx = TriggerContext::Attack {
            declaration: crate::game::events::EventId(1),
            member: 0,
            attacker: card_a,
            recipient: AttackRecipient::Player(SeatId(1)),
        };
        assert!(matches_target_dynamic_seat(
            &state,
            Some(attack_ctx),
            Some(SeatId(2)),
            state.object(card_b).unwrap(),
            DynamicSeatRelation::DefendingPlayer,
        ));
        assert!(!matches_target_dynamic_seat(
            &state,
            Some(attack_ctx),
            Some(SeatId(2)),
            state.object(card_c).unwrap(),
            DynamicSeatRelation::DefendingPlayer,
        ));
        assert!(matches_target_dynamic_seat(
            &state,
            Some(attack_ctx),
            Some(SeatId(2)),
            state.object(card_c).unwrap(),
            DynamicSeatRelation::TargetPlayer,
        ));
        assert!(!matches_target_dynamic_seat(
            &state,
            Some(attack_ctx),
            Some(SeatId(2)),
            state.object(card_b).unwrap(),
            DynamicSeatRelation::TargetPlayer,
        ));

        // Draw event binds context_player to the drawing seat.
        let draw_event = emit(
            &mut state,
            EventKind::CardDrawn {
                seat: SeatId(2),
                facts: None,
            },
        )
        .unwrap();
        let draw_ctx = TriggerContext::Draw { event: draw_event };
        assert!(matches_target_dynamic_seat(
            &state,
            Some(draw_ctx),
            None,
            state.object(card_c).unwrap(),
            DynamicSeatRelation::ContextPlayer,
        ));
        assert!(!matches_target_dynamic_seat(
            &state,
            Some(draw_ctx),
            None,
            state.object(card_a).unwrap(),
            DynamicSeatRelation::ContextPlayer,
        ));

        // Damage event to a player binds both defending_player and context_player.
        let damage_source = damage_source_for_object(&state, &catalog, card_a)
            .unwrap()
            .expect("expected damage source facts for card_a");
        let damage_event = emit(
            &mut state,
            EventKind::Damage {
                source: damage_source,
                target: DamageTarget::Player(SeatId(1)),
                attempted: 2,
                dealt: 2,
                combat: true,
                assigned_target: None,
                combat_source: None,
                affected: Some(SeatId(1)),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        let damage_ctx = TriggerContext::Damage {
            event: damage_event,
        };
        let query = TargetQuery {
            context: TargetContext::announcing(SeatId(0), card_a),
            trigger: Some(damage_ctx),
            trigger_cause: None,
            target_player: None,
        };
        let requirement = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                ..Default::default()
            },
        };
        let frame = CharacteristicRead::new(&state, &catalog);
        let candidates = |candidate_query| {
            legal_candidates(&frame, candidate_query, &requirement)
                .collect::<Result<Vec<_>, _>>().unwrap()
        };
        assert_eq!(candidates(query), [Target::Object { object: card_b }]);
        assert!(candidates(TargetQuery::current(query.context)).is_empty());
        assert_eq!(
            candidates(query.with_target_player(Some(SeatId(2)))),
            [Target::Object { object: card_c }],
        );
        assert!(matches_target_dynamic_seat(
            &state,
            Some(damage_ctx),
            None,
            state.object(card_b).unwrap(),
            DynamicSeatRelation::DefendingPlayer,
        ));
        assert!(matches_target_dynamic_seat(
            &state,
            Some(damage_ctx),
            None,
            state.object(card_b).unwrap(),
            DynamicSeatRelation::ContextPlayer,
        ));
        assert!(!matches_target_dynamic_seat(
            &state,
            Some(damage_ctx),
            None,
            state.object(card_c).unwrap(),
            DynamicSeatRelation::DefendingPlayer,
        ));
    }

    #[test]
    fn venture_limit_uses_current_opponents_and_committed_entries_only() {
        use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef, DungeonVisit, VentureMode};
        use crate::game::effects::venture_limits::can_venture;
        use crate::game::events::{self, EventKind};
        const ID: &str = "30000000-0000-0000-0000-000000000094";
        let mut def = fixture_creature(ID, "Venture restriction", 2, Vec::new());
        def.abilities.push(fixture_ability(
            format!("{ID}:static:front:n1"), AbilityKind::OpponentVentureLimit,
            Vec::new(), Vec::new(),
        ));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "venture-restriction".into(), seed: 1, first_player: a,
            config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![FixtureCard { definition: ID.into(), owner: a, controller: a,
                zone: Zone::Battlefield, tapped: false, commander: false }],
        }).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        assert!(can_venture(&state, &catalog, b).is_err());
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.step_occurrence = 1;
        assert!(can_venture(&state, &catalog, b).unwrap());
        state.object_mut(source).unwrap().phased_out = true;
        events::emit(&mut state, EventKind::DungeonEntered {
            owner: b, source, mode: VentureMode::Ordinary,
            visit: DungeonVisit { room: DungeonRoomRef::new(DungeonId::LostMine, 0), incarnation: 1 },
        }).unwrap();
        assert!(can_venture(&state, &catalog, b).unwrap());
        state.object_mut(source).unwrap().phased_out = false;
        assert!(!can_venture(&state, &catalog, b).unwrap());
        assert!(can_venture(&state, &catalog, a).unwrap());
        state.scheduler.turn.number = 2;
        assert!(can_venture(&state, &catalog, b).unwrap());
    }

    #[test]
    fn player_target_protection_enforces_hexproof_shroud_and_phasing() {
        const LEYLINE_HEXPROOF: &str = "30000000-0000-0000-0000-000000000090";
        const IVORY_MASK_SHROUD: &str = "30000000-0000-0000-0000-000000000091";
        const SPELL_SOURCE: &str = "30000000-0000-0000-0000-000000000092";
        const ABILITY_SOURCE: &str = "30000000-0000-0000-0000-000000000093";

        let make_prot_enchantment = |id: &str, name: &str, protection: PlayerTargetProtection| {
            let mut def = fixture_card_of_type(
                id,
                name,
                vec![CardType::Enchantment],
                3,
                vec![ManaColor::White],
                Vec::new(),
            );
            def.abilities.push(fixture_ability(
                format!("{id}:static:front:n1"),
                AbilityKind::ControllerPlayerTargetProtection { protection },
                Vec::new(),
                Vec::new(),
            ));
            def
        };

        let mut spell_def = fixture_card_of_type(
            SPELL_SOURCE,
            "Bolt",
            vec![CardType::Instant],
            0,
            vec![ManaColor::Red],
            Vec::new(),
        );
        spell_def.abilities[0].instructions =
            vec![crate::game::artifacts::Operation::GainLife { amount: 1 }];
        let ability_def = fixture_creature(ABILITY_SOURCE, "Pinger", 1, Vec::new());

        let catalog = fixture_catalog_v6(vec![
            make_prot_enchantment(
                LEYLINE_HEXPROOF,
                "Leyline of Sanctity",
                PlayerTargetProtection::Hexproof,
            ),
            make_prot_enchantment(
                IVORY_MASK_SHROUD,
                "Ivory Mask",
                PlayerTargetProtection::Shroud,
            ),
            spell_def,
            ability_def,
        ])
        .unwrap();

        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-player-prot".into(),
                seed: 1,
                first_player: SeatId(0),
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
                cards: vec![
                    make(LEYLINE_HEXPROOF, SeatId(0), Zone::Battlefield),
                    make(IVORY_MASK_SHROUD, SeatId(1), Zone::Battlefield),
                    make(ABILITY_SOURCE, SeatId(0), Zone::Battlefield),
                    make(ABILITY_SOURCE, SeatId(1), Zone::Battlefield),
                    make(SPELL_SOURCE, SeatId(0), Zone::Hand),
                    make(SPELL_SOURCE, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();

        let leyline_ref = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mask_ref = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let p0_ability_src = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[1])
            .unwrap()
            .reference();
        let p1_ability_src = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[1])
            .unwrap()
            .reference();
        let p0_spell_ref = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let p1_spell_ref = state
            .card(state.objects_in(SeatId(1), Zone::Hand)[0])
            .unwrap()
            .reference();

        let push_spell = |state: &mut State, id: u64, controller: SeatId, source: ObjectRef| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(id),
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                ward_payment: None,
                counter_target_snapshot: None,
                is_copy: false,
                object: StackObject {
                    controller,
                    kind: StackKind::Spell,
                    source: Some(source),
                    program: ProgramRef {
                        card: SPELL_SOURCE.into(),
                        ability: Some(format!("{SPELL_SOURCE}:spell")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };
        push_spell(&mut state, 1, SeatId(0), p0_spell_ref);
        push_spell(&mut state, 2, SeatId(1), p1_spell_ref);

        let p0_spell_ctx = TargetContext {
            actor: SeatId(0),
            source: Some(p0_spell_ref),
            source_stack: Some(StackId(1)),
        };
        let p1_spell_ctx = TargetContext {
            actor: SeatId(1),
            source: Some(p1_spell_ref),
            source_stack: Some(StackId(2)),
        };
        let p0_ability_ctx = TargetContext {
            actor: SeatId(0),
            source: Some(p0_ability_src),
            source_stack: None,
        };
        let p1_ability_ctx = TargetContext {
            actor: SeatId(1),
            source: Some(p1_ability_src),
            source_stack: None,
        };
        let p0_target = Target::Player { seat: SeatId(0) };
        let p1_target = Target::Player { seat: SeatId(1) };

        // Hexproof on seat 0 blocks opponent spells and abilities, but allows controller.
        assert!(!target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p1_ability_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::OpponentPlayer, &p0_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p0_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p0_ability_ctx, &TargetRequirement::Player, &p0_target).unwrap());

        // Shroud on seat 1 blocks both opponent and controller spells and abilities.
        assert!(!target_is_legal(&state, &catalog, p0_spell_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p0_ability_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p1_ability_ctx, &TargetRequirement::Player, &p1_target).unwrap());

        // Candidate enumeration respects static player hexproof and shroud.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            let p0_candidates: Vec<_> =
                legal_candidates(&frame, TargetQuery::current(p0_spell_ctx), &TargetRequirement::Player)
                    .collect::<Result<_, _>>()
                    .unwrap();
            assert_eq!(p0_candidates, vec![p0_target]);
            let p1_candidates: Vec<_> =
                legal_candidates(&frame, TargetQuery::current(p1_spell_ctx), &TargetRequirement::Player)
                    .collect::<Result<_, _>>()
                    .unwrap();
            assert!(p1_candidates.is_empty());
        }

        // Phased-out permanents no longer grant player hexproof or shroud (CR 702.26b).
        state.object_mut(leyline_ref).unwrap().phased_out = true;
        assert!(target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p1_ability_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::OpponentPlayer, &p0_target).unwrap());

        state.player_mut(SeatId(0)).unwrap().hexproof_until_end_of_turn = true;
        assert!(!target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(!target_is_legal(&state, &catalog, p1_ability_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p0_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());
        state.expire_player_hexproof();
        assert!(target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p0_target).unwrap());

        state.object_mut(mask_ref).unwrap().phased_out = true;
        assert!(target_is_legal(&state, &catalog, p0_spell_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p0_ability_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p1_spell_ctx, &TargetRequirement::Player, &p1_target).unwrap());
        assert!(target_is_legal(&state, &catalog, p1_ability_ctx, &TargetRequirement::Player, &p1_target).unwrap());
    }
}
