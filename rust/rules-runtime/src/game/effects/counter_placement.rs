//! V6 runtime execution helpers for `Operation::PlaceCountersOnSet` and
//! `Operation::PlacePlayerCounters`.
//!
//! Reuses canonical counter preparation/commit (`events::prepare_resolved_counters`,
//! `events::commit_counters_with_catalog`), player counter transitions
//! (`state::player_counters`), and battlefield predicate selection
//! (`layers::predicates::select_battlefield`).

use crate::game::state::Zone;
use std::collections::BTreeSet;

use super::{EffectProgress, batch, cause, completed, effect_error, invalid_state, match_context};
use crate::game::{
    artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef},
    events::{self, CounterDirection, ResolvedCounterLeg},
    layers::predicates,
    scheduler::StackEntry,
    state::{PlayerCounterName, PlayerCounterTransition, State},
    wire::Error,
};

use crate::game::state::{ObjectRef as CounterObject, SeatId as CounterActor};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Selection};

#[derive(Clone, Debug, Eq, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CounterRemovalChoice {
    actor: CounterActor,
    subject: CounterObject,
    up_to_three: bool,
    available: Vec<(CounterKind, u32)>,
}

impl CounterRemovalChoice {
    pub(super) fn prepare(
        state: &State, entry: &StackEntry, subject: CounterObject, up_to_three: bool,
    ) -> Result<Option<Self>, Error> {
        let Ok(card) = state.object(subject) else { return Ok(None) };
        if card.zone != crate::game::state::Zone::Battlefield || card.phased_out {
            return Ok(None);
        }
        let mut available = Vec::new();
        for (name, &quantity) in &card.counters {
            if quantity == 0 { continue; }
            let kind = CounterKind::for_name(name)
                .ok_or_else(|| invalid_state("counter removal encountered an unknown counter"))?;
            available.push((kind, quantity));
        }
        if available.is_empty() { return Ok(None); }
        Ok(Some(Self { actor: entry.object.controller, subject, up_to_three, available }))
    }

    pub(super) fn actor(&self) -> CounterActor { self.actor }

    // Offer individually addressable units so repeated kinds can be selected
    // without allowing a repeated option to overdraw the same counter.
    fn units(&self) -> Vec<(ChoiceValue, CounterKind)> {
        let mut units = Vec::new();
        for &(kind, available) in &self.available {
            for unit in 1..=available.min(if self.up_to_three { 3 } else { 1 }) {
                units.push((ChoiceValue::Option {
                    id: format!("{}_{}", kind.name().replace(' ', "_"), unit),
                }, kind));
            }
        }
        units
    }

    pub(super) fn slot(&self) -> ChoiceSlot {
        let options: Vec<_> = self.units().into_iter().map(|(value, _)| value).collect();
        ChoiceSlot {
            id: "remove_counters".into(),
            min: if self.up_to_three { 0 } else { 1 },
            max: if self.up_to_three { options.len().min(3) as u16 } else { 1 },
            options,
        }
    }

    pub(super) fn resolve(
        &self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, actor: CounterActor,
    ) -> Result<EffectProgress, Error> {
        use crate::game::wire::ErrorCode;
        let invalid = || Error::new(ErrorCode::InvalidSelection, "invalid chosen counter selection");
        if actor != self.actor {
            return Err(Error::new(ErrorCode::ForeignPilot, "counter removal belongs to another player"));
        }
        if Self::prepare(state, entry, self.subject, self.up_to_three)?.as_ref() != Some(self) {
            return Err(invalid_state("stale counter selection"));
        }
        let slot = self.slot();
        let selected = match selection.choices.as_slice() {
            [] if self.up_to_three => return Ok(completed(false)),
            [input] if input.slot == slot.id => input.values.as_slice(),
            _ => return Err(invalid()),
        };
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&selected.len()) {
            return Err(invalid());
        }
        let units = self.units();
        for (index, value) in selected.iter().enumerate() {
            if selected[..index].contains(value) || !slot.options.contains(value) {
                return Err(invalid());
            }
        }
        let mut legs = Vec::new();
        for &(kind, _) in &self.available {
            let amount = units.iter().filter(|(value, k)| *k == kind && selected.contains(value)).count();
            if amount > 0 {
                legs.push(ResolvedCounterLeg {
                    object: self.subject, counter: kind, direction: CounterDirection::Remove,
                    amount: amount as u32, cause: cause(entry),
                });
            }
        }
        if legs.is_empty() { return Ok(completed(false)); }
        let prepared = events::prepare_resolved_counters_with_actor(state, legs, Some(actor))
            .map_err(|error| effect_error(entry, error))?;
        let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
            .map_err(|error| effect_error(entry, error))?;
        Ok(completed(!receipts.is_empty()))
    }
}

/// Execute `Operation::PlaceCountersOnSet { predicate, kind, count }`.
///
/// Selects all qualifying live battlefield permanents before mutating any of
/// them, preflights every leg through `events::prepare_resolved_counters`, and
/// commits atomically with `events::commit_counters_with_catalog` so placed
/// counter triggers are discovered.
///
/// Under CR 614.6 / CR 122.6, `count == 0` is a no-op returning
/// `InstructionOutcome::Skipped`.
pub(crate) fn execute_place_counters_on_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    kind: CounterKind,
    count: u32,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    let recipients = predicates::select_battlefield(state, catalog, predicate, match_context(entry))?;
    commit_counter_set(state, catalog, entry, recipients, kind, count)
}

pub(super) fn execute_target_player_counters_on_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    predicate: &ObjectPredicate,
    kind: CounterKind,
    count: u32,
) -> Result<EffectProgress, Error> {
    let recipients = super::selection_targets::select_controlled_by_target_player_recipients(
        state, catalog, entry, target, predicate,
    )?;
    commit_counter_set(state, catalog, entry, recipients, kind, count)
}

pub(super) fn execute_controller_power_above_base_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation};
    use crate::game::layers::CharacteristicRead;

    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController,
        ..Default::default()
    };
    let recipients = predicates::select_battlefield(state, catalog, &predicate, match_context(entry))?;
    let read = CharacteristicRead::new(state, catalog);
    let mut legs = Vec::new();
    for object in recipients {
        let amount = read.power_above_base(object)?;
        if amount > 0 {
            legs.push(ResolvedCounterLeg {
                object,
                counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount,
                cause: cause(entry),
            });
        }
    }
    Ok(completed(super::commit_counter_legs(state, catalog, entry, legs)?))
}

pub(super) fn execute_creature_counter_rule(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    op: &crate::game::artifacts::Operation,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation, Operation, quantity::PublicCondition};
    use crate::game::layers::{self, MatchContext};
    use crate::game::state::Zone;
    let by_toughness = matches!(op, Operation::CounterOtherCreaturesByToughness);
    if !by_toughness && !matches!(op, Operation::CounterCreaturesThatAttacked) {
        return Err(invalid_state("unknown creature counter rule"));
    }
    let predicate = ObjectPredicate {
        zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
        controller:if by_toughness { ControllerRelation::ContextController } else { ControllerRelation::Any },
        exclude_source:by_toughness, ..Default::default()
    };
    let objects = predicates::select_battlefield(state,catalog,&predicate,match_context(entry))?;
    let mut legs = Vec::new();
    // Collect every amount before placement can change another creature's toughness.
    for object in objects {
        let amount = if by_toughness {
            layers::current_characteristics(state,catalog,object)?
                .and_then(|facts| facts.toughness).unwrap_or(0).max(0) as u32
        } else {
            u32::from(layers::public_condition_holds(
                state,catalog,&PublicCondition::SourceAttackedThisTurn,
                MatchContext { controller:entry.object.controller, source:Some(object) },None,
            )?)
        };
        if amount != 0 {
            legs.push(ResolvedCounterLeg {
                object, counter:CounterKind::PlusOnePlusOne, direction:CounterDirection::Place,
                amount, cause:cause(entry),
            });
        }
    }
    Ok(completed(super::commit_counter_legs(state,catalog,entry,legs)?))
}

pub(super) fn qualified_counter_attack_predicate(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> Option<&ObjectPredicate> {
    use crate::game::artifacts::{AbilityKind, CardType};
    let AbilityKind::Triggered { event } = &ability.kind else { return None; };
    let [subscription] = event.subscriptions() else { return None; };
    let events::Timing::Attack { subject: events::AttackSubject::QualifiedBatch {
        predicate, controller_only: true,
    }} = &subscription.timing else { return None; };
    (subscription.source == events::SourceRoster::Battlefield
        && subscription.cardinality == events::Cardinality::OneOrMore
        && subscription.limit.is_none() && subscription.intervening.is_none()
        && predicate.subtypes_all.len() == 1
        && *predicate == (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            subtypes_all: predicate.subtypes_all.clone(), ..ObjectPredicate::default()
        })).then_some(predicate)
}

pub(super) fn counter_qualified_attackers(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    use crate::game::combat::CombatEvent;
    let predicate = super::resolution_ability(catalog, entry)?
        .and_then(qualified_counter_attack_predicate)
        .ok_or_else(|| invalid_state("qualified counter cohort has no admitted predicate"))?;
    let events::TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
        else { return Err(invalid_state("qualified counter cohort has no attack occurrence")); };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration) {
        return Err(invalid_state("qualified counter cohort moved to another declaration"));
    }
    let Some(events::EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(saved), .. }))
        = events::event_at(state, declaration).map(|row| &row.kind)
        else { return Err(invalid_state("qualified counter cohort lost its saved declaration")); };
    let actor = entry.object.controller;
    let eligible = |row: &&crate::game::combat::DeclaredAttack| {
        row.facts.controller == actor && crate::game::layers::matches(
            &row.facts, predicate, crate::game::layers::MatchContext { controller: actor, source: entry.object.source },
        )
    };
    let mut matched = saved.members.iter().enumerate().filter(|(_,row)| eligible(row));
    let Some((index, first)) = matched.next() else {
        return Err(invalid_state("qualified counter cohort contains no matching attackers"));
    };
    if index != member as usize || first.facts.reference != attacker || first.recipient != recipient {
        return Err(invalid_state("qualified counter cohort changed its original representative"));
    }
    let recipients = std::iter::once(first).chain(matched.map(|(_,row)| row))
        .map(|row| row.facts.reference)
        .filter(|&object| state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out))
        .collect();
    commit_counter_set(state,catalog,entry,recipients,CounterKind::PlusOnePlusOne,1)
}

fn commit_counter_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: Vec<crate::game::state::ObjectRef>,
    kind: CounterKind,
    count: u32,
) -> Result<EffectProgress, Error> {
    Ok(completed(!commit_counter_set_receipts(state, catalog, entry, recipients, kind, count)?.is_empty()))
}

fn commit_counter_set_receipts(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    recipients: Vec<crate::game::state::ObjectRef>, kind: CounterKind, count: u32,
) -> Result<Vec<events::CounterReceipt>, Error> {
    if recipients.is_empty() || count == 0 {
        return Ok(Vec::new());
    }
    let op_cause = cause(entry);
    let legs = recipients
        .into_iter()
        .map(|object| ResolvedCounterLeg {
            object,
            counter: kind,
            direction: CounterDirection::Place,
            amount: count,
            cause: op_cause,
        })
        .collect();
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))
}

/// Each clause consumes the actual result of the preceding counter operation.
pub(super) fn add_double_plus_counters_and_gain_life(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
) -> Result<EffectProgress, Error> {
    let Some(object) = super::bindings::legal_target_object(state, catalog, entry, usize::from(target))?
    else {
        return Ok(completed(false));
    };
    let kind = CounterKind::PlusOnePlusOne;
    let added = commit_counter_set_receipts(state, catalog, entry, vec![object], kind, 1)?;
    let count = state.counter_kind_count(object, kind).map_err(invalid_state)?;
    let doubled = commit_counter_set_receipts(state, catalog, entry, vec![object], kind, count)?;
    let amount = state.counter_kind_count(object, kind).map_err(invalid_state)?;
    if amount == 0 {
        return Ok(completed(!added.is_empty() || !doubled.is_empty()));
    }
    let source = super::bindings::source_facts(state, catalog, entry)?;
    events::apply_life_batch(state, catalog, events::LifeBatch {
        losses: Vec::new(),
        gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount },
        source,
        cause: cause(entry),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

/// Recheck the exact committed counter placement when the bonus draw suspended.
pub(super) fn entered_creature_draw_committed(state: &State, entry: &StackEntry) -> bool {
    let Some(parent) = cause(entry) else { return false };
    events::events_after(state, parent).iter().filter_map(|row| match &row.kind {
        events::EventKind::CounterPlaced { counter, amount, actor: Some(actor), was_creature: Some(true), .. }
            if row.cause == Some(parent) && counter == "+1/+1" && *actor == entry.object.controller =>
            Some(u64::from(*amount)),
        _ => None,
    }).sum::<u64>() >= 2
}

pub(super) fn controlled_creature_counter_total(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation};
    let predicate = ObjectPredicate {
        zones: vec![crate::game::state::Zone::Battlefield], types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController, ..Default::default()
    };
    let mut total = 0u32;
    for object in predicates::select_battlefield(state, catalog, &predicate, match_context(entry))? {
        for count in state.object(object)?.counters.values() {
            total = total.checked_add(*count).ok_or_else(|| invalid_state("controlled creature counter total overflow"))?;
        }
    }
    Ok(total)
}

pub(super) fn execute_captured_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    followup: crate::game::artifacts::instruction::CounterSetFollowup,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation, Keyword, instruction::CounterSetFollowup};
    use crate::game::artifacts::object_predicate::ObjectStatePredicate;
    use crate::game::layers;
    let entered = followup == CounterSetFollowup::EnteredCreaturesDrawAtTwo;
    let predicate = ObjectPredicate {
        zones: vec![crate::game::state::Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController,
        state_predicate: entered.then(|| ObjectStatePredicate { entered_this_turn: Some(true), ..Default::default() }),
        ..ObjectPredicate::default()
    };
    let recipients = predicates::select_battlefield(state, catalog, &predicate, match_context(entry))?;
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    // CR 611.2c: follow the same objects, including those whose counter
    // quantity was replaced with zero. Never re-query after placing counters.
    let count = if followup == CounterSetFollowup::Trample { 3 } else { 1 };
    let receipts = commit_counter_set_receipts(state, catalog, entry, recipients.clone(),
        CounterKind::PlusOnePlusOne, count)?;
    let placed = completed(!receipts.is_empty());
    let keyword = match followup {
        CounterSetFollowup::EnteredCreaturesDrawAtTwo => {
            let actual: u64 = receipts.iter().map(|r| u64::from(r.update.after.saturating_sub(r.update.before))).sum();
            if actual >= 2 {
                return super::draws::start(state, catalog, entry, entry.object.controller, 1);
            }
            return Ok(placed);
        }
        CounterSetFollowup::FlyingUntilNextTurn => {
            let applied = layers::add_modifier_through_next_turn(state, catalog, &recipients,
                entry.object.controller, layers::Modifier { keywords: vec![Keyword::Flying], ..Default::default() })?;
            return Ok(if applied { completed(true) } else { placed });
        }
        CounterSetFollowup::Untap => {
            let untaps = events::commit_ordinary_taps(state, catalog, &recipients, false,
                events::CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?;
            return Ok(if untaps.is_empty() { placed } else { completed(true) });
        }
        CounterSetFollowup::Vigilance => Keyword::Vigilance,
        CounterSetFollowup::Trample => Keyword::Trample,
    };
    layers::add_until_end_of_turn_set(state, catalog, &recipients, layers::Modifier {
        power: 0, toughness: 0, keywords: vec![keyword],
        remove_keywords: vec![], protection: vec![], granted_abilities: vec![],
    })?;
    Ok(completed(true))
}

pub(super) fn execute_counter_group(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    include_source: bool, kind: CounterKind, count: u32,
) -> Result<EffectProgress, Error> {
    use super::{actions, bindings, object_operand, resolution_ability, instruction_target_bindings};
    let ability = resolution_ability(catalog, entry)?;
    let requirements = instruction_target_bindings(catalog, ability, entry)?;
    let declared = bindings::declared_target_groups(entry)?;
    let expected = if include_source { 1 } else { 2 };
    if declared.len() != expected || declared.iter().any(|g| g.count > 1) {
        return Err(invalid_state("counter placement lost its target group binding"));
    }
    let mut recipients = Vec::new();
    if include_source && let Some(source) = bindings::live_battlefield_source(state, entry) {
        recipients.push(source);
    }
    let slots = declared.iter().map(|g| usize::from(g.count)).sum::<usize>();
    for (req, target) in requirements.into_iter().zip(&entry.object.targets).take(slots) {
        if actions::target_is_legal(state, catalog, bindings::target_context(entry), req, target)? {
            recipients.push(object_operand(Some(*target))?);
        }
    }
    // Distinct target groups may legally choose the same object (CR 115.3).
    // Each occurrence contributes its amount, including source plus target.
    if recipients.len() == 2 && recipients[0] == recipients[1] {
        recipients.pop();
        return commit_counter_set(state, catalog, entry, recipients, kind,
            count.checked_mul(2).ok_or_else(|| invalid_state("counter amount overflow"))?);
    }
    commit_counter_set(state, catalog, entry, recipients, kind, count)
}

pub(super) fn distribute_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    kind: CounterKind,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::action_targets::TargetDivision;
    use crate::game::scheduler::StackKind;
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("counter allocation lacks an authored ability"))?;
    let [group] = ability.target_groups.as_slice() else {
        return Err(invalid_state("counter allocation requires one target group"));
    };
    if group.division_spec != Some(TargetDivision::fixed_counters(3)) || !entry.targets_checked {
        return Err(invalid_state("counter allocation lost its declaration"));
    }
    let declared = super::bindings::declared_target_groups(entry)?;
    let targets = crate::game::actions::bound_group(declared, &entry.object.targets, group.id)?;
    if declared.len() != 1 || !(1..=3).contains(&targets.len()) {
        return Err(invalid_state("invalid counter allocation target count"));
    }
    batch::allocated::validate_distinct_targets_in(group, declared, targets)?;
    let shares = match (&entry.object.kind, &entry.paid_cost) {
        (StackKind::TriggeredAbility, None) => &entry.triggered_damage_shares,
        (StackKind::ActivatedAbility, Some(paid))
            if entry.triggered_damage_shares.is_empty()
                && paid.payer == entry.object.controller
                && paid.ability == ability.id
                && Some(paid.announced_source) == entry.object.source => &paid.declaration.damage_shares,
        _ => return Err(invalid_state("counter shares do not belong to this stack entry")),
    };
    let amounts = batch::allocated::validate_split_shares(group.id, declared[0].count, 3, shares)?;
    let context = super::bindings::target_context(entry);
    let mut legs = Vec::new();
    // Preserve original indices even when an early target is no longer legal.
    for (target, amount) in targets.iter().zip(amounts) {
        if !crate::game::actions::target_is_legal(state, catalog, context, &group.requirement, target)? {
            continue;
        }
        legs.push(ResolvedCounterLeg {
            object: super::object_operand(Some(*target))?,
            counter: kind,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        });
    }
    if legs.is_empty() {
        return Ok(completed(false));
    }
    let prepared = events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
        .map_err(|error| effect_error(entry, error))?;
    let committed = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!committed.is_empty()))
}

pub(super) fn place_scaled_counters(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let mut legs = Vec::new();
    let mut subjects = std::collections::BTreeSet::new();
    for (role, amount) in [1, 2, 3].into_iter().enumerate() {
        let [crate::game::wire::Target::Object { object }] = super::bindings::bound_target_group(entry, role as u16)?
        else { return Err(super::invalid_state("scaled counters lost a creature role")); };
        if !subjects.insert(*object) {
            return Err(super::invalid_state("scaled counters repeat a creature role"));
        }
        if let Some(subject) = super::bindings::legal_target_object(state, catalog, entry, role)? {
            legs.push(ResolvedCounterLeg {
                object: subject, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place,
                amount, cause: cause(entry),
            });
        }
    }
    Ok(completed(super::commit_counter_legs(state, catalog, entry, legs)?))
}

pub(crate) fn execute_double_counters_on_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    kind: CounterKind,
) -> Result<EffectProgress, Error> {
    let recipients = predicates::select_battlefield(state, catalog, predicate, match_context(entry))?;
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    let op_cause = cause(entry);
    let mut legs = Vec::new();
    for object in recipients {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != crate::game::state::Zone::Battlefield || card.phased_out {
            continue;
        }
        let current = card.counters.get(kind.name()).copied().unwrap_or(0);
        if current > 0 {
            legs.push(ResolvedCounterLeg {
                object,
                counter: kind,
                direction: CounterDirection::Place,
                amount: current,
                cause: op_cause,
            });
        }
    }
    if legs.is_empty() {
        return Ok(completed(false));
    }
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

pub(super) fn place_kinds_on_announced_groups(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2],
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state("grouped counters lack target preflight"));
    }
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("grouped counters lack their authored ability"))?;
    let [first, second] = ability.target_groups.as_slice() else {
        return Err(invalid_state("grouped counters lost their two authored clauses"));
    };
    let mut legs = Vec::new();
    let mut offset = 0usize;
    for (group, &counter) in [first, second].into_iter().zip(kinds) {
        let members = super::bindings::bound_target_group(entry, group.id.0)?;
        for local in 0..members.len() {
            if let Some(object) = super::bindings::legal_target_object(state, catalog, entry, offset + local)? {
                legs.push(events::ResolvedCounterLeg {
                    object,
                    counter,
                    direction: events::CounterDirection::Place,
                    amount: 1,
                    cause: super::cause(entry),
                });
            }
        }
        offset += members.len();
    }
    Ok(completed(super::commit_counter_legs(state, catalog, entry, legs)?))
}

pub(super) fn apply_creature_clause(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    domain: &crate::game::artifacts::action_targets::TargetGroup,
    action: crate::game::artifacts::instruction::CreatureClauseAction,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::instruction::CreatureClauseAction;
    use crate::game::artifacts::Keyword;
    use crate::game::layers::{Duration, Modifier};
    if !entry.targets_checked {
        return Err(invalid_state("creature clause lacks target preflight"));
    }
    let declared = super::bindings::declared_target_groups(entry)?;
    let targets = super::bindings::bound_target_group(entry, domain.id.0)?;
    let offset = declared.iter().take_while(|group| group.group != domain.id)
        .map(|group| usize::from(group.count)).sum::<usize>();
    let mut members = Vec::new();
    for (index, target) in targets.iter().enumerate() {
        if crate::game::actions::target_is_legal(
            state, catalog, super::bindings::target_context(entry), &domain.requirement, target,
        )? {
            let slot = u8::try_from(offset + index).map_err(|_| invalid_state("clause slot overflow"))?;
            members.push((slot, super::object_operand(Some(*target))?));
        }
    }
    if members.is_empty() {
        return Ok(completed(false));
    }
    if let CreatureClauseAction::PlacePlusOneCounters { amount } = action {
        return commit_counter_set(state, catalog, entry, members.into_iter().map(|(_, object)| object).collect(),
            CounterKind::PlusOnePlusOne, amount);
    }
    match action {
        CreatureClauseAction::ModifyFixedStats { power, toughness } => {
            let mut changed = false;
            let modifier = Modifier { power, toughness, ..Default::default() };
            for (_, object) in members {
                changed |= super::modifiers::modify_target(state, catalog, entry, object, &modifier, None)?;
            }
            return Ok(completed(changed));
        }
        CreatureClauseAction::CantBlockUntilEndOfTurn | CreatureClauseAction::CantBeBlockedUntilEndOfTurn => {
            use crate::game::combat::declaration_rules::DeclarationRestriction;
            let restriction = if action == CreatureClauseAction::CantBlockUntilEndOfTurn {
                DeclarationRestriction::CantBlock
            } else {
                DeclarationRestriction::CantBeBlocked
            };
            for (_, object) in members {
                crate::game::layers::add_declaration_restriction_until_end_of_turn(
                    state, catalog, object, restriction.clone(),
                )?;
            }
            return Ok(completed(true));
        }
        _ => {}
    }
    let [(slot, object)] = members.as_slice() else {
        return Err(invalid_state("creature clause needs exactly one live recipient"));
    };
    let changed = match action {
        CreatureClauseAction::GainControlUntilEndOfTurn => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = super::gain_control::apply_gain_control(
                state, &mut journal, entry, *slot, Duration::UntilEndOfTurn, false, None,
            );
            state.control_effects = journal;
            result?
        }
        CreatureClauseAction::Untap => events::commit_ordinary_tap(
            state, catalog, *object, false, events::CommittedTapCause::Effect,
        ).map_err(|error| effect_error(entry, error))?.is_some(),
        CreatureClauseAction::HasteUntilEndOfTurn => super::modifiers::modify_target(
            state, catalog, entry, *object, &Modifier {
                granted_abilities: vec![], power: 0, toughness: 0,
                keywords: vec![Keyword::Haste], remove_keywords: vec![], protection: vec![],
            }, None,
        )?,
        CreatureClauseAction::PlacePlusOneCounters { .. } | CreatureClauseAction::ModifyFixedStats { .. }
        | CreatureClauseAction::CantBlockUntilEndOfTurn | CreatureClauseAction::CantBeBlockedUntilEndOfTurn => unreachable!(),
    };
    Ok(completed(changed))
}

/// Remove every public counter kind from the resolving player's opponents in one transaction.
pub(super) fn clear_opponent_player_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let seats = batch::Binding::new(state, catalog, entry)
        .bind_players(&RecipientRef::Opponents, "counter sweep requires opponents")?;
    let mut transitions = Vec::new();
    for seat in seats {
        for (counter, before) in state.all_player_counters(seat)
            .map_err(|error| effect_error(entry, error))?
        {
            transitions.push(PlayerCounterTransition { seat, counter, before, after: 0 });
        }
    }
    state.commit_player_counter_transitions(&transitions)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!transitions.is_empty())
}

/// Execute `Operation::PlacePlayerCounters { recipient, counter, amount }`.
///
/// Binds player seats through `batch::Binding::bind_players` (rejecting any
/// non-player target), deduplicates seats, skips players who have left the
/// game, validates checked addition against overflow, and commits all
/// transitions atomically through `State::commit_player_counter_transitions`.
///
/// Under CR 614.6 / CR 122.6, `amount == 0` is a no-op returning
/// `InstructionOutcome::Skipped`.
pub(crate) fn execute_place_player_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
    counter: &PlayerCounterName,
    amount: u32,
) -> Result<EffectProgress, Error> {
    if amount == 0 {
        return Ok(completed(false));
    }
    if !PlayerCounterName::is_valid_canonical_name(counter.as_str()) {
        return Err(invalid_state("player counter name is not canonical"));
    }
    let seats = batch::Binding::new(state, catalog, entry)
        .bind_players(recipient, "player counter recipient must be a player")?;
    let mut seen = BTreeSet::new();
    let mut transitions = Vec::new();
    for seat in seats {
        if !seen.insert(seat) || !state.player(seat).is_ok_and(|player| player.in_game) {
            continue;
        }
        let before = state
            .player_counter(seat, counter)
            .map_err(|error| effect_error(entry, error))?;
        let after = before
            .checked_add(amount)
            .ok_or_else(|| invalid_state("player counter overflow"))?;
        transitions.push(PlayerCounterTransition {
            seat,
            counter: counter.clone(),
            before,
            after,
        });
    }
    if transitions.is_empty() {
        return Ok(completed(false));
    }
    state
        .commit_player_counter_transitions(&transitions)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType,
        ControllerRelation, ManaColor, ManaCost, Operation, TargetRequirement,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, Zone,
    };
    use crate::game::wire::{ErrorCode, Target};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "90000000-0000-0000-0000-000000000001";
    const CREATURE: &str = "90000000-0000-0000-0000-000000000002";

    fn fixture_def(
        id: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature { "Creature" } else { "Spell" }.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup(
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> (Catalog, State, ObjectRef, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(SPELL, CardType::Sorcery, targets, instructions),
                fixture_def(CREATURE, CardType::Creature, vec![], vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w9-counters-sets".into(),
                seed: 29,
                first_player: CASTER,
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
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let _stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let caster_bf = state.objects_in(CASTER, Zone::Battlefield);
        let caster_a = state.card(caster_bf[0]).unwrap().reference();
        let caster_b = state.card(caster_bf[1]).unwrap().reference();
        let opp_creature = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        (catalog, state, caster_a, caster_b, opp_creature)
    }

    fn make_entry(source: Option<ObjectRef>, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn counter_count(state: &State, object: ObjectRef, kind: CounterKind) -> u32 {
        state
            .object(object)
            .unwrap()
            .counters
            .get(events::counter_name(kind))
            .copied()
            .unwrap_or(0)
    }

    fn creature_predicate(controller: ControllerRelation, exclude_source: bool) -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Creature],
            exclude_source,
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn counter_division_checks_locked_shares_before_skipping_a_missing_creature() {
        use crate::game::artifacts::TriggerEvent;
        use crate::game::artifacts::action_targets::{
            DamageShare, DeclaredTargetGroup, TargetCount, TargetDivision, TargetGroup, TargetGroupId,
        };
        let (_, mut state, a, b, _) = setup(vec![], vec![Operation::GainLife { amount: 1 }]);
        let kind = CounterKind::PlusOnePlusOne;
        let mut creature = fixture_def(CREATURE, CardType::Creature, vec![], vec![]);
        let mut trigger = creature.abilities[0].clone();
        trigger.id = format!("{CREATURE}:division");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let mut group = TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Object {
                predicate: creature_predicate(ControllerRelation::ContextController, false),
            }, TargetCount::Range { minimum: 1, maximum: 3 },
        );
        group.division_spec = Some(TargetDivision::fixed_counters(3));
        trigger.target_groups = vec![group];
        trigger.instructions = vec![Operation::DistributeCounters { kind }];
        creature.abilities.push(trigger);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            fixture_def(SPELL, CardType::Sorcery, vec![], vec![Operation::GainLife { amount: 1 }]),
            creature,
        ], vec![]).unwrap();
        let mut entry = make_entry(Some(b), vec![
            Target::Object { object: a }, Target::Object { object: b },
        ]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program = ProgramRef { card: CREATURE.into(), ability: Some(format!("{CREATURE}:division")) };
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 2, controllers: vec![],
        }];
        entry.triggered_damage_shares = vec![
            DamageShare { group: TargetGroupId(0), occurrence: 0, amount: 1 },
            DamageShare { group: TargetGroupId(0), occurrence: 1, amount: 1 },
        ];
        assert!(distribute_counters(&mut state, &catalog, &entry, kind).is_err());
        assert_eq!(counter_count(&state, b, kind), 0);
        entry.triggered_damage_shares[0].amount = 2;
        state.move_object(a, Zone::Graveyard, None).unwrap();
        let restored: StackEntry = serde_json::from_value(serde_json::to_value(&entry).unwrap()).unwrap();
        distribute_counters(&mut state, &catalog, &restored, kind).unwrap();
        assert_eq!(counter_count(&state, b, kind), 1);
    }

    #[test]
    fn chosen_counter_removal_roundtrips_and_rejects_foreign_duplicate_or_stale_replies() {
        let (catalog, mut state, source, _, subject) = setup(
            vec![TargetRequirement::Creature],
            vec![Operation::RemoveChosenCounters { target: 0, up_to_three: true }],
        );
        let entry = make_entry(Some(source), vec![Target::Object { object: subject }]);
        assert!(CounterRemovalChoice::prepare(&state, &entry, subject, false).unwrap().is_none());
        state.add_counters(subject, "fate", 2).unwrap();
        state.add_counters(subject, "+1/+1", 3).unwrap();
        let one = CounterRemovalChoice::prepare(&state, &entry, subject, false).unwrap().unwrap();
        assert!(one.resolve(&mut state, &catalog, &entry, &Selection::default(), CASTER).is_err());
        let choice = CounterRemovalChoice::prepare(&state, &entry, subject, true).unwrap().unwrap();
        let restored: CounterRemovalChoice = serde_json::from_slice(&serde_json::to_vec(&choice).unwrap()).unwrap();
        let reply = |ids: &[&str]| Selection { choices: vec![crate::game::wire::ChoiceInput {
            slot: "remove_counters".into(), values: ids.iter().map(|id|
                ChoiceValue::Option { id: (*id).to_owned() }).collect(),
        }] };
        let good = reply(&["fate_1", "fate_2", "+1/+1_1"]);
        assert!(restored.resolve(&mut state, &catalog, &entry, &good, OPPONENT).is_err());
        for bad in [reply(&["fate_1", "fate_1"]), reply(&["fate_3"]),
            reply(&["fate_1","fate_2","+1/+1_1","+1/+1_2"])] {
            assert!(restored.resolve(&mut state, &catalog, &entry, &bad, CASTER).is_err());
        }
        assert_eq!(state.counter_count(subject, "fate").unwrap(), 2);
        restored.resolve(&mut state, &catalog, &entry, &good, CASTER).unwrap();
        assert_eq!(state.counter_count(subject, "fate").unwrap(), 0);
        assert_eq!(state.counter_count(subject, "+1/+1").unwrap(), 2);
        assert!(restored.resolve(&mut state, &catalog, &entry, &good, CASTER).is_err());
    }

    #[test]
    fn prior_attackers_use_declared_incarnations_not_current_controller() {
        use crate::game::combat::{AttackAssignment,CombatEvent};
        use crate::game::events::EventKind;
        use crate::game::scheduler::SchedulerEvent;
        let (catalog,mut state,source,other,opponent) = setup(vec![],vec![Operation::Draw {amount:1}]);
        let entry = make_entry(Some(source),vec![]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        events::emit(&mut state,EventKind::Scheduler(SchedulerEvent::TurnBegan { active:CASTER, number:1 })).unwrap();
        events::emit(&mut state,EventKind::Combat(CombatEvent::AttackersDeclared {
            player:CASTER, attackers:vec![AttackAssignment { attacker:other,defender:OPPONENT,permanent:None }],
            declaration:None,
        })).unwrap();
        state.change_control(other,OPPONENT).unwrap();
        execute_creature_counter_rule(&mut state,&catalog,&entry,&Operation::CounterCreaturesThatAttacked).unwrap();
        assert_eq!(counter_count(&state,source,CounterKind::PlusOnePlusOne),0);
        assert_eq!(counter_count(&state,other,CounterKind::PlusOnePlusOne),1);
        assert_eq!(counter_count(&state,opponent,CounterKind::PlusOnePlusOne),0);
    }

    #[test]
    fn toughness_counters_snapshot_other_creatures_only() {
        let (catalog,mut state,source,other,opponent) = setup(vec![],vec![Operation::Draw { amount:1 }]);
        state.add_counters(other,"+1/+1",1).unwrap();
        let entry = make_entry(Some(source),vec![]);
        execute_creature_counter_rule(&mut state,&catalog,&entry,&Operation::CounterOtherCreaturesByToughness).unwrap();
        assert_eq!(counter_count(&state,source,CounterKind::PlusOnePlusOne),0);
        assert_eq!(counter_count(&state,other,CounterKind::PlusOnePlusOne),4);
        assert_eq!(counter_count(&state,opponent,CounterKind::PlusOnePlusOne),0);
    }

    #[test]
    fn counter_set_selects_only_target_players_creatures() {
        let predicate = creature_predicate(ControllerRelation::Any, false);
        let kind = CounterKind::PlusOnePlusOne;
        let (catalog, mut state, a, b, opposing) = setup(
            vec![TargetRequirement::Player],
            vec![Operation::PlaceCountersOnTargetPlayerSet {
                target: 0, predicate: predicate.clone(), kind, count: 1,
            }],
        );
        let entry = make_entry(None, vec![Target::Player { seat: OPPONENT }]);
        execute_target_player_counters_on_set(
            &mut state, &catalog, &entry, 0, &predicate, kind, 1,
        ).unwrap();
        assert_eq!(counter_count(&state, a, kind), 0);
        assert_eq!(counter_count(&state, b, kind), 0);
        assert_eq!(counter_count(&state, opposing, kind), 1);
    }

    #[test]
    fn optional_support_never_shifts_the_control_clause() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::instruction::CreatureClauseAction;
        for count in 0..=2u16 {
            let (catalog, mut state, a, b, opponent) = setup(vec![], vec![Operation::GainLife { amount: 1 }]);
            let mut targets = vec![Target::Object { object: a }, Target::Object { object: b }];
            targets.truncate(usize::from(count));
            targets.push(Target::Object { object: opponent });
            let mut entry = make_entry(None, targets);
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count, controllers: vec![] },
                DeclaredTargetGroup { group: TargetGroupId(1), count: 1, controllers: vec![] },
            ];
            let optional = TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
                TargetCount::Range { minimum: 0, maximum: 2 });
            let control = TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::Fixed(1));
            apply_creature_clause(&mut state, &catalog, &entry, &optional,
                CreatureClauseAction::PlacePlusOneCounters { amount: 1 }).unwrap();
            assert_eq!(counter_count(&state, opponent, CounterKind::PlusOnePlusOne), 0);
            assert_eq!(counter_count(&state, a, CounterKind::PlusOnePlusOne), u32::from(count > 0));
            assert_eq!(counter_count(&state, b, CounterKind::PlusOnePlusOne), u32::from(count > 1));
            apply_creature_clause(&mut state, &catalog, &entry, &control,
                CreatureClauseAction::GainControlUntilEndOfTurn).unwrap();
            assert_eq!(state.object(opponent).unwrap().controller, CASTER);
        }
    }

    #[test]
    fn grouped_counter_placement_preserves_repeated_and_omitted_target_roles() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let kind = CounterKind::PlusOnePlusOne;
        let operation = Operation::PlaceCounterGroup { include_source: false, kind, count: 1 };
        let mut spell = fixture_def(SPELL, CardType::Sorcery, vec![], vec![operation]);
        spell.abilities[0].target_groups = vec![
            TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::Fixed(1)),
            TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::UpTo(1)),
        ];
        let catalog = fixture_catalog_v6_with_tokens(vec![spell,
            fixture_def(CREATURE, CardType::Creature, vec![], vec![])], vec![]).unwrap();
        for second in [false,true] {
            let (_, mut state, chosen, _, _) = setup(vec![], vec![Operation::Draw { amount: 1 }]);
            let target = Target::Object { object: chosen };
            let mut entry = make_entry(None, if second { vec![target,target] } else { vec![target] });
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count: 1, controllers: vec![] },
                DeclaredTargetGroup { group: TargetGroupId(1), count: u16::from(second), controllers: vec![] },
            ];
            execute_counter_group(&mut state, &catalog, &entry, false, kind, 1).unwrap();
            assert_eq!(counter_count(&state, chosen, kind), if second { 2 } else { 1 });
        }
    }

    #[test]
    fn captured_counter_set_uses_original_controller_cohort_and_exact_rider() {
        use crate::game::artifacts::{Keyword, instruction::CounterSetFollowup::*};
        for (followup, amount, keyword) in [
            (Vigilance, 1, Some(Keyword::Vigilance)),
            (Trample, 3, Some(Keyword::Trample)),
            (Untap, 1, None),
        ] {
            let (catalog, mut state, first, second, opponent) = setup(
                vec![], vec![Operation::PlaceCountersThenFollowup { followup }],
            );
            state.set_tapped(first, true).unwrap();
            state.set_tapped(opponent, true).unwrap();
            execute_captured_set(&mut state, &catalog, &make_entry(None, vec![]), followup).unwrap();
            for creature in [first, second] {
                assert_eq!(counter_count(&state, creature, CounterKind::PlusOnePlusOne), amount);
                if let Some(keyword) = keyword {
                    assert!(crate::game::layers::current_characteristics(&state, &catalog, creature)
                        .unwrap().unwrap().has_keyword(keyword));
                }
            }
            assert_eq!(state.object(first).unwrap().tapped, keyword.is_some());
            assert!(state.object(opponent).unwrap().tapped);
            assert_eq!(counter_count(&state, opponent, CounterKind::PlusOnePlusOne), 0);
        }
    }

    #[test]
    fn places_counters_on_multiple_matching_permanents() {
        let pred = creature_predicate(ControllerRelation::ContextController, false);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: pred.clone(),
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
        );
        let entry = make_entry(None, vec![]);
        let progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            2,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 2);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 2);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );
    }

    #[test]
    fn arrival_counter_amount_reads_only_its_sealed_cohort() {
        use crate::game::events::{BoundMember,EventKind,TriggerContext,TriggerId,TriggerReceiptId};
        let (_,mut state,a,b,_) = setup(vec![],vec![Operation::Draw {amount:1}]);
        let arrival = |state:&mut State,object| events::emit(state,EventKind::ZoneChanged {
            from:None,origin:Zone::Outside,to:Some(object),destination:Zone::Battlefield,
            entry:None,details:None,
        }).unwrap();
        let first = arrival(&mut state,a);
        let second = arrival(&mut state,b);
        let cohort = events::emit_caused(&mut state, first, EventKind::ZoneCohort {
            members:vec![BoundMember {subject:a,event:first},BoundMember {subject:b,event:second}],
        }).unwrap();
        let mut entry = make_entry(Some(a),vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_context = TriggerContext::SubscribedZone {subject:a,event:cohort};
        entry.trigger_occurrence = Some(TriggerReceiptId {id:TriggerId(1), cause:cohort,discovery:None});
        assert_eq!(events::bound_zone_cohort_count(&state,&entry).unwrap(),2);
        entry.trigger_context = TriggerContext::SubscribedZone {subject:a,event:first};
        assert!(events::bound_zone_cohort_count(&state,&entry).is_err());
        entry.trigger_occurrence = Some(TriggerReceiptId {id:TriggerId(1),cause:first,discovery:None});
        assert_eq!(events::bound_zone_cohort_count(&state,&entry).unwrap(),1);
    }

    #[test]
    fn doubling_uses_each_permanents_count_and_attributes_placement_to_caster() {
        let opponents = creature_predicate(ControllerRelation::Opponent, false);
        let all = creature_predicate(ControllerRelation::Any, false);
        let kind = CounterKind::PlusOnePlusOne;
        let (catalog, mut state, caster_a, caster_b, opponent) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: opponents.clone(),
                kind,
                count: 2,
            }],
        );
        let entry = make_entry(None, vec![]);
        execute_place_counters_on_set(&mut state, &catalog, &entry, &opponents, kind, 2).unwrap();
        execute_double_counters_on_set(&mut state, &catalog, &entry, &all, kind).unwrap();

        assert_eq!(counter_count(&state, opponent, kind), 4);
        assert_eq!(counter_count(&state, caster_a, kind), 0);
        assert_eq!(counter_count(&state, caster_b, kind), 0);
        let placements: Vec<_> = events::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                events::EventKind::CounterPlaced {
                    subject,
                    amount,
                    actor,
                    ..
                } => Some((*subject, *amount, *actor)),
                _ => None,
            })
            .collect();
        assert_eq!(placements, vec![(opponent, 2, Some(CASTER)); 2]);
    }

    #[test]
    fn exclude_source_skips_source_permanent() {
        let pred = creature_predicate(ControllerRelation::ContextController, true);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: pred.clone(),
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        let entry = make_entry(Some(caster_a), vec![]);
        let progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 1);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );
    }

    #[test]
    fn places_poison_energy_experience_and_rad_player_counters() {
        let (catalog, mut state, _caster_a, _caster_b, _opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 2,
            }],
        );
        let targeted_entry = make_entry(None, vec![Target::Player { seat: OPPONENT }]);
        let controller_entry = make_entry(None, vec![]);

        let p = execute_place_player_counters(
            &mut state,
            &catalog,
            &targeted_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            2,
        )
        .unwrap();
        assert!(matches!(
            p,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player_poison(OPPONENT).unwrap(), 2);
        assert_eq!(state.player_poison(CASTER).unwrap(), 0);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &controller_entry,
            &RecipientRef::Controller,
            &PlayerCounterName::energy(),
            3,
        )
        .unwrap();
        assert_eq!(state.player_energy(CASTER).unwrap(), 3);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &controller_entry,
            &RecipientRef::Controller,
            &PlayerCounterName::experience(),
            1,
        )
        .unwrap();
        assert_eq!(state.player_experience(CASTER).unwrap(), 1);

        execute_place_player_counters(
            &mut state,
            &catalog,
            &targeted_entry,
            &RecipientRef::Opponents,
            &PlayerCounterName::rad(),
            4,
        )
        .unwrap();
        assert_eq!(state.player_rad(OPPONENT).unwrap(), 4);
        assert_eq!(state.player_rad(CASTER).unwrap(), 0);
    }

    #[test]
    fn zero_count_is_noop_for_sets_and_players() {
        let pred = creature_predicate(ControllerRelation::Any, false);
        let (catalog, mut state, caster_a, caster_b, opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![
                Operation::PlaceCountersOnSet {
                    predicate: pred.clone(),
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                Operation::PlacePlayerCounters {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    counter: PlayerCounterName::poison(),
                    amount: 1,
                },
            ],
        );
        let entry = make_entry(None, vec![Target::Player { seat: OPPONENT }]);

        let set_progress = execute_place_counters_on_set(
            &mut state,
            &catalog,
            &entry,
            &pred,
            CounterKind::PlusOnePlusOne,
            0,
        )
        .unwrap();
        assert!(matches!(
            set_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(counter_count(&state, caster_a, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(counter_count(&state, caster_b, CounterKind::PlusOnePlusOne), 0);
        assert_eq!(
            counter_count(&state, opp_creature, CounterKind::PlusOnePlusOne),
            0
        );

        let player_progress = execute_place_player_counters(
            &mut state,
            &catalog,
            &entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            0,
        )
        .unwrap();
        assert!(matches!(
            player_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.player_poison(OPPONENT).unwrap(), 0);
    }

    #[test]
    fn rejects_non_player_target_for_player_counters() {
        let (catalog, mut state, caster_a, _caster_b, _opp_creature) = setup(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 1,
            }],
        );
        let object_target_entry = make_entry(None, vec![Target::Object { object: caster_a }]);
        let err = execute_place_player_counters(
            &mut state,
            &catalog,
            &object_target_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::poison(),
            1,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);

        let mut live_stack_entry = make_entry(None, vec![]);
        live_stack_entry.id = StackId(99);
        state.scheduler.stack.push(live_stack_entry);
        let stack_target_entry = make_entry(
            None,
            vec![Target::Stack {
                stack: StackId(99),
            }],
        );
        let err = execute_place_player_counters(
            &mut state,
            &catalog,
            &stack_target_entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            &PlayerCounterName::energy(),
            1,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }
}
