//! V6 runtime execution helpers for `Operation::PlaceCountersOnSet` and
//! `Operation::PlacePlayerCounters`.
//!
//! Reuses canonical counter preparation/commit (`events::prepare_resolved_counters`,
//! `events::commit_counters_with_catalog`), player counter transitions
//! (`state::player_counters`), and battlefield predicate selection
//! (`layers::predicates::select_battlefield`).

pub use np_rules_state_data::effects::counter_placement::CounterRemovalChoice;
use std::collections::BTreeSet;
use super::{EffectProgress, cause, completed, effect_error, invalid_state, object_operand};
use crate::artifacts::action_targets::{TargetDivision, TargetGroup};
use crate::artifacts::instruction::{CounterSetFollowup, CreatureClauseAction};
use crate::artifacts::object_predicate::ObjectStatePredicate;
use crate::artifacts::quantity::PublicCondition;
use crate::artifacts::{CardType, Catalog, ControllerRelation, CounterKind, Keyword, ObjectPredicate, Operation, RecipientRef};
use crate::combat::{CombatEvent, declaration_rules::DeclarationRestriction};
use crate::events::{CommittedTapCause, EventKind, TriggerContext};
use crate::host::{CounterDirection, CounterReceipt, Duration, EffectsPermanentsHost, LifeBatch, MatchContext, Modifier, ResolvedCounterLeg};
use crate::scheduler::{StackEntry, StackKind};
use crate::state::{ObjectRef, PlayerCounterName, PlayerCounterTransition, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

fn commit_legs(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, legs: Vec<ResolvedCounterLeg>) -> Result<bool, Error> {
    if legs.is_empty() { return Ok(false); }
    let prepared = host.prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
    Ok(!host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?.is_empty())
}

fn match_ctx(entry: &StackEntry) -> MatchContext { MatchContext { controller: entry.object.controller, source: entry.object.source } }

pub trait CounterRemovalChoiceExt: Sized {
    fn prepare(state: &State, entry: &StackEntry, subject: ObjectRef, up_to_three: bool) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn units(&self) -> Vec<(ChoiceValue, CounterKind)>;
    fn slot(&self) -> ChoiceSlot;
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error>;
}

impl CounterRemovalChoiceExt for CounterRemovalChoice {
    fn prepare(state: &State, entry: &StackEntry, subject: ObjectRef, up_to_three: bool) -> Result<Option<Self>, Error> {
        let Ok(card) = state.object(subject) else { return Ok(None) };
        if card.zone != Zone::Battlefield || card.phased_out { return Ok(None); }
        let mut available = Vec::new();
        for (name, &quantity) in &card.counters {
            if quantity == 0 { continue; }
            available.push((CounterKind::for_name(name).ok_or_else(|| invalid_state("counter removal encountered an unknown counter"))?, quantity));
        }
        if available.is_empty() { return Ok(None); }
        Ok(Some(Self { actor: entry.object.controller, subject, up_to_three, available }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn units(&self) -> Vec<(ChoiceValue, CounterKind)> {
        let mut units = Vec::new();
        for &(kind, available) in &self.available {
            for unit in 1..=available.min(if self.up_to_three { 3 } else { 1 }) {
                units.push((ChoiceValue::Option { id: format!("{}_{}", kind.name().replace(' ', "_"), unit) }, kind));
            }
        }
        units
    }
    fn slot(&self) -> ChoiceSlot {
        let options: Vec<_> = self.units().into_iter().map(|(v, _)| v).collect();
        ChoiceSlot { id: "remove_counters".into(), min: if self.up_to_three { 0 } else { 1 }, max: if self.up_to_three { options.len().min(3) as u16 } else { 1 }, options }
    }
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error> {
        let invalid = || Error::new(ErrorCode::InvalidSelection, "invalid chosen counter selection");
        if actor != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "counter removal belongs to another player")); }
        if Self::prepare(state, entry, self.subject, self.up_to_three)?.as_ref() != Some(self) { return Err(invalid_state("stale counter selection")); }
        let slot = self.slot();
        let selected = match selection.choices.as_slice() {
            [] if self.up_to_three => return Ok(completed(false)),
            [input] if input.slot == slot.id => input.values.as_slice(),
            _ => return Err(invalid()),
        };
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&selected.len()) { return Err(invalid()); }
        let units = self.units();
        for (i, v) in selected.iter().enumerate() { if selected[..i].contains(v) || !slot.options.contains(v) { return Err(invalid()); } }
        let mut legs = Vec::new();
        for &(kind, _) in &self.available {
            let amount = units.iter().filter(|(v, k)| *k == kind && selected.contains(v)).count();
            if amount > 0 { legs.push(ResolvedCounterLeg { object: self.subject, counter: kind, direction: CounterDirection::Remove, amount: amount as u32, cause: cause(entry) }); }
        }
        Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
    }
}

pub fn execute_place_counters_on_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, count: u32) -> Result<EffectProgress, Error> {
    if count == 0 { return Ok(completed(false)); }
    let recipients = host.select_battlefield(state, catalog, predicate, match_ctx(entry))?;
    commit_counter_set(host, state, catalog, entry, recipients, kind, count)
}

pub fn execute_target_player_counters_on_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, predicate: &ObjectPredicate, kind: CounterKind, count: u32) -> Result<EffectProgress, Error> {
    let recipients = host.select_controlled_by_target_player_recipients(state, catalog, entry, target, predicate)?;
    commit_counter_set(host, state, catalog, entry, recipients, kind, count)
}

pub fn execute_controller_power_above_base_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let pred = ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController, ..Default::default() };
    let mut legs = Vec::new();
    for object in host.select_battlefield(state, catalog, &pred, match_ctx(entry))? {
        let amount = host.power_above_base(state, catalog, object)?;
        if amount > 0 { legs.push(ResolvedCounterLeg { object, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount, cause: cause(entry) }); }
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub fn execute_creature_counter_rule(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation) -> Result<EffectProgress, Error> {
    let by_toughness = matches!(op, Operation::CounterOtherCreaturesByToughness);
    if !by_toughness && !matches!(op, Operation::CounterCreaturesThatAttacked) { return Err(invalid_state("unknown creature counter rule")); }
    let pred = ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], controller: if by_toughness { ControllerRelation::ContextController } else { ControllerRelation::Any }, exclude_source: by_toughness, ..Default::default() };
    let mut legs = Vec::new();
    for object in host.select_battlefield(state, catalog, &pred, match_ctx(entry))? {
        let amount = if by_toughness {
            host.current_characteristics(state, catalog, object)?.and_then(|f| f.toughness).unwrap_or(0).max(0) as u32
        } else {
            u32::from(host.public_condition_holds(state, catalog, &PublicCondition::SourceAttackedThisTurn, MatchContext { controller: entry.object.controller, source: Some(object) }, None)?)
        };
        if amount != 0 { legs.push(ResolvedCounterLeg { object, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount, cause: cause(entry) }); }
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub use np_card_program::vocabulary::counter_placement::qualified_counter_attack_predicate;

pub fn counter_qualified_attackers(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let predicate = host.resolution_ability(catalog, entry)?.and_then(qualified_counter_attack_predicate).ok_or_else(|| invalid_state("qualified counter cohort has no admitted predicate"))?;
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context else { return Err(invalid_state("qualified counter cohort has no attack occurrence")); };
    if !entry.trigger_occurrence.is_some_and(|r| r.cause == declaration) { return Err(invalid_state("qualified counter cohort moved to another declaration")); }
    let Some(EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(saved), .. })) = host.event_at(state, declaration).map(|r| &r.kind)
    else { return Err(invalid_state("qualified counter cohort lost its saved declaration")); };
    let actor = entry.object.controller;
    let ctx = MatchContext { controller: actor, source: entry.object.source };
    let mut matched = saved.members.iter().enumerate().filter(|(_, r)| r.facts.controller == actor && host.matches(&r.facts, predicate, ctx));
    let Some((index, first)) = matched.next() else { return Err(invalid_state("qualified counter cohort contains no matching attackers")); };
    if index != member as usize || first.facts.reference != attacker || first.recipient != recipient { return Err(invalid_state("qualified counter cohort changed its original representative")); }
    let recipients = std::iter::once(first).chain(matched.map(|(_, r)| r)).map(|r| r.facts.reference)
        .filter(|&o| state.object(o).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)).collect();
    commit_counter_set(host, state, catalog, entry, recipients, CounterKind::PlusOnePlusOne, 1)
}

fn commit_counter_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipients: Vec<ObjectRef>, kind: CounterKind, count: u32) -> Result<EffectProgress, Error> {
    Ok(completed(!commit_counter_set_receipts(host, state, catalog, entry, recipients, kind, count)?.is_empty()))
}

fn commit_counter_set_receipts(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipients: Vec<ObjectRef>, kind: CounterKind, count: u32) -> Result<Vec<CounterReceipt>, Error> {
    if recipients.is_empty() || count == 0 { return Ok(Vec::new()); }
    let op_cause = cause(entry);
    let legs = recipients.into_iter().map(|object| ResolvedCounterLeg { object, counter: kind, direction: CounterDirection::Place, amount: count, cause: op_cause }).collect();
    let prepared = host.prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
    host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))
}

pub fn add_double_plus_counters_and_gain_life(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8) -> Result<EffectProgress, Error> {
    let Some(object) = host.legal_target_object(state, catalog, entry, usize::from(target))? else { return Ok(completed(false)); };
    let kind = CounterKind::PlusOnePlusOne;
    let added = commit_counter_set_receipts(host, state, catalog, entry, vec![object], kind, 1)?;
    let count = host.counter_kind_count(state, object, kind).map_err(invalid_state)?;
    let doubled = commit_counter_set_receipts(host, state, catalog, entry, vec![object], kind, count)?;
    let amount = host.counter_kind_count(state, object, kind).map_err(invalid_state)?;
    if amount == 0 { return Ok(completed(!added.is_empty() || !doubled.is_empty())); }
    let source = host.source_facts(state, catalog, entry)?;
    host.apply_life_gain(state, catalog, entry.object.controller, amount, source).map_err(|e| effect_error(entry, e))?;
    Ok(completed(true))
}

pub fn entered_creature_draw_committed(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> bool {
    let Some(parent) = cause(entry) else { return false };
    host.events_after(state, parent).iter().filter_map(|row| match &row.kind {
        EventKind::CounterPlaced { counter, amount, actor: Some(actor), was_creature: Some(true), .. }
            if row.cause == Some(parent) && counter == "+1/+1" && *actor == entry.object.controller => Some(u64::from(*amount)),
        _ => None,
    }).sum::<u64>() >= 2
}

pub fn controlled_creature_counter_total(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    let pred = ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController, ..Default::default() };
    let mut total = 0u32;
    for object in host.select_battlefield(state, catalog, &pred, match_ctx(entry))? {
        for count in state.object(object)?.counters.values() { total = total.checked_add(*count).ok_or_else(|| invalid_state("controlled creature counter total overflow"))?; }
    }
    Ok(total)
}

pub fn execute_captured_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, followup: CounterSetFollowup) -> Result<EffectProgress, Error> {
    let entered = followup == CounterSetFollowup::EnteredCreaturesDrawAtTwo;
    let pred = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController,
        state_predicate: entered.then(|| ObjectStatePredicate { entered_this_turn: Some(true), ..Default::default() }), ..Default::default()
    };
    let recipients = host.select_battlefield(state, catalog, &pred, match_ctx(entry))?;
    if recipients.is_empty() { return Ok(completed(false)); }
    let count = if followup == CounterSetFollowup::Trample { 3 } else { 1 };
    let receipts = commit_counter_set_receipts(host, state, catalog, entry, recipients.clone(), CounterKind::PlusOnePlusOne, count)?;
    let placed = completed(!receipts.is_empty());
    let keyword = match followup {
        CounterSetFollowup::EnteredCreaturesDrawAtTwo => {
            let actual: u64 = receipts.iter().map(|r| u64::from(r.update.after.saturating_sub(r.update.before))).sum();
            return if actual >= 2 { host.start_draws(state, catalog, entry, entry.object.controller, 1) } else { Ok(placed) };
        }
        CounterSetFollowup::FlyingUntilNextTurn => {
            let applied = host.add_modifier_through_next_turn_set(state, catalog, &recipients, entry.object.controller, Modifier { keywords: vec![Keyword::Flying], ..Default::default() })?;
            return Ok(if applied { completed(true) } else { placed });
        }
        CounterSetFollowup::Untap => {
            let untaps = host.commit_ordinary_taps(state, catalog, &recipients, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?;
            return Ok(if untaps.is_empty() { placed } else { completed(true) });
        }
        CounterSetFollowup::Vigilance => Keyword::Vigilance,
        CounterSetFollowup::Trample => Keyword::Trample,
    };
    host.add_until_end_of_turn_set(state, catalog, &recipients, Modifier { keywords: vec![keyword], ..Default::default() })?;
    Ok(completed(true))
}

pub fn execute_counter_group(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, include_source: bool, kind: CounterKind, count: u32) -> Result<EffectProgress, Error> {
    let ability = host.resolution_ability(catalog, entry)?;
    let requirements = host.instruction_target_bindings(catalog, ability, entry)?;
    let declared = host.declared_target_groups(entry)?;
    if declared.len() != (if include_source { 1 } else { 2 }) || declared.iter().any(|g| g.count > 1) { return Err(invalid_state("counter placement lost its target group binding")); }
    let mut recipients = Vec::new();
    if include_source && let Some(source) = host.live_battlefield_source(state, entry) { recipients.push(source); }
    let slots = declared.iter().map(|g| usize::from(g.count)).sum::<usize>();
    for (req, target) in requirements.into_iter().zip(&entry.object.targets).take(slots) {
        if host.target_is_legal(state, catalog, host.target_context(entry), req, target)? { recipients.push(object_operand(Some(*target))?); }
    }
    if recipients.len() == 2 && recipients[0] == recipients[1] {
        recipients.pop();
        return commit_counter_set(host, state, catalog, entry, recipients, kind, count.checked_mul(2).ok_or_else(|| invalid_state("counter amount overflow"))?);
    }
    commit_counter_set(host, state, catalog, entry, recipients, kind, count)
}

pub fn distribute_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: CounterKind) -> Result<EffectProgress, Error> {
    let ability = host.resolution_ability(catalog, entry)?.ok_or_else(|| invalid_state("counter allocation lacks an authored ability"))?;
    let [group] = ability.target_groups.as_slice() else { return Err(invalid_state("counter allocation requires one target group")); };
    if group.division_spec != Some(TargetDivision::fixed_counters(3)) || !entry.targets_checked { return Err(invalid_state("counter allocation lost its declaration")); }
    let declared = host.declared_target_groups(entry)?;
    let targets = host.bound_group(declared, &entry.object.targets, group.id.0)?;
    if declared.len() != 1 || !(1..=3).contains(&targets.len()) { return Err(invalid_state("invalid counter allocation target count")); }
    host.validate_distinct_targets_in(group, declared, targets)?;
    let shares = match (&entry.object.kind, &entry.paid_cost) {
        (StackKind::TriggeredAbility, None) => &entry.triggered_damage_shares,
        (StackKind::ActivatedAbility, Some(paid)) if entry.triggered_damage_shares.is_empty() && paid.payer == entry.object.controller && paid.ability == ability.id && Some(paid.announced_source) == entry.object.source => &paid.declaration.damage_shares,
        _ => return Err(invalid_state("counter shares do not belong to this stack entry")),
    };
    let amounts = host.validate_split_shares(group.id, declared[0].count, 3, shares)?;
    let context = host.target_context(entry);
    let mut legs = Vec::new();
    for (target, amount) in targets.iter().zip(amounts) {
        if !host.target_is_legal(state, catalog, context, &group.requirement, target)? { continue; }
        legs.push(ResolvedCounterLeg { object: object_operand(Some(*target))?, counter: kind, direction: CounterDirection::Place, amount, cause: cause(entry) });
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub fn place_scaled_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let mut legs = Vec::new();
    let mut subjects = BTreeSet::new();
    for (role, amount) in [1, 2, 3].into_iter().enumerate() {
        let [Target::Object { object }] = host.bound_target_group(entry, role as u16)? else { return Err(invalid_state("scaled counters lost a creature role")); };
        if !subjects.insert(*object) { return Err(invalid_state("scaled counters repeat a creature role")); }
        if let Some(subject) = host.legal_target_object(state, catalog, entry, role)? {
            legs.push(ResolvedCounterLeg { object: subject, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount, cause: cause(entry) });
        }
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub fn execute_double_counters_on_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind) -> Result<EffectProgress, Error> {
    let recipients = host.select_battlefield(state, catalog, predicate, match_ctx(entry))?;
    if recipients.is_empty() { return Ok(completed(false)); }
    let op_cause = cause(entry);
    let mut legs = Vec::new();
    for object in recipients {
        let Ok(card) = state.object(object) else { continue; };
        if card.zone != Zone::Battlefield || card.phased_out { continue; }
        let current = card.counters.get(kind.name()).copied().unwrap_or(0);
        if current > 0 { legs.push(ResolvedCounterLeg { object, counter: kind, direction: CounterDirection::Place, amount: current, cause: op_cause }); }
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub fn place_kinds_on_announced_groups(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2]) -> Result<EffectProgress, Error> {
    if !entry.targets_checked { return Err(invalid_state("grouped counters lack target preflight")); }
    let ability = host.resolution_ability(catalog, entry)?.ok_or_else(|| invalid_state("grouped counters lack their authored ability"))?;
    let [first, second] = ability.target_groups.as_slice() else { return Err(invalid_state("grouped counters lost their two authored clauses")); };
    let mut legs = Vec::new();
    let mut offset = 0usize;
    for (group, &counter) in [first, second].into_iter().zip(kinds) {
        let members = host.bound_target_group(entry, group.id.0)?;
        for local in 0..members.len() {
            if let Some(object) = host.legal_target_object(state, catalog, entry, offset + local)? {
                legs.push(ResolvedCounterLeg { object, counter, direction: CounterDirection::Place, amount: 1, cause: cause(entry) });
            }
        }
        offset += members.len();
    }
    Ok(completed(commit_legs(host, state, catalog, entry, legs)?))
}

pub fn apply_creature_clause(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, domain: &TargetGroup, action: CreatureClauseAction) -> Result<EffectProgress, Error> {
    if !entry.targets_checked { return Err(invalid_state("creature clause lacks target preflight")); }
    let declared = host.declared_target_groups(entry)?;
    let targets = host.bound_target_group(entry, domain.id.0)?;
    let offset = declared.iter().take_while(|g| g.group != domain.id).map(|g| usize::from(g.count)).sum::<usize>();
    let mut members = Vec::new();
    for (index, target) in targets.iter().enumerate() {
        if host.target_is_legal(state, catalog, host.target_context(entry), &domain.requirement, target)? {
            members.push((u8::try_from(offset + index).map_err(|_| invalid_state("clause slot overflow"))?, object_operand(Some(*target))?));
        }
    }
    if members.is_empty() { return Ok(completed(false)); }
    match action {
        CreatureClauseAction::PlacePlusOneCounters { amount } => return commit_counter_set(host, state, catalog, entry, members.into_iter().map(|(_, o)| o).collect(), CounterKind::PlusOnePlusOne, amount),
        CreatureClauseAction::ModifyFixedStats { power, toughness } => {
            let mut changed = false;
            let modifier = Modifier { power, toughness, ..Default::default() };
            for (_, object) in members { changed |= host.add_until_end_of_turn(state, catalog, object, modifier.clone())?; }
            return Ok(completed(changed));
        }
        CreatureClauseAction::CantBlockUntilEndOfTurn | CreatureClauseAction::CantBeBlockedUntilEndOfTurn => {
            let restriction = if action == CreatureClauseAction::CantBlockUntilEndOfTurn { DeclarationRestriction::CantBlock } else { DeclarationRestriction::CantBeBlocked };
            for (_, object) in members { host.add_declaration_restriction_until_end_of_turn(state, catalog, object, restriction.clone())?; }
            return Ok(completed(true));
        }
        _ => {}
    }
    let [(slot, object)] = members.as_slice() else { return Err(invalid_state("creature clause needs exactly one live recipient")); };
    let changed = match action {
        CreatureClauseAction::GainControlUntilEndOfTurn => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = super::gain_control::apply_gain_control(host, state, &mut journal, entry, *slot, Duration::UntilEndOfTurn, false, None);
            state.control_effects = journal;
            result?
        }
        CreatureClauseAction::Untap => host.commit_ordinary_tap(state, catalog, *object, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_some(),
        CreatureClauseAction::HasteUntilEndOfTurn => host.add_until_end_of_turn(state, catalog, *object, Modifier { keywords: vec![Keyword::Haste], ..Default::default() })?,
        _ => unreachable!(),
    };
    Ok(completed(changed))
}

pub fn clear_opponent_player_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let seats = host.bind_players(state, catalog, entry, &RecipientRef::Opponents, "counter sweep requires opponents")?;
    let mut transitions = Vec::new();
    for seat in seats {
        for (counter, before) in host.all_player_counters(state, seat).map_err(|e| effect_error(entry, e))? {
            transitions.push(PlayerCounterTransition { seat, counter, before, after: 0 });
        }
    }
    host.commit_player_counter_transitions(state, &transitions).map_err(|e| effect_error(entry, e))?;
    Ok(!transitions.is_empty())
}

pub fn execute_place_player_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, counter: &PlayerCounterName, amount: u32) -> Result<EffectProgress, Error> {
    if amount == 0 { return Ok(completed(false)); }
    if !PlayerCounterName::is_valid_canonical_name(counter.as_str()) { return Err(invalid_state("player counter name is not canonical")); }
    let seats = host.bind_players(state, catalog, entry, recipient, "player counter recipient must be a player")?;
    let mut seen = BTreeSet::new();
    let mut transitions = Vec::new();
    for seat in seats {
        if !seen.insert(seat) || !state.player(seat).is_ok_and(|p| p.in_game) { continue; }
        let before = host.player_counter(state, seat, counter).map_err(|e| effect_error(entry, e))?;
        let after = before.checked_add(amount).ok_or_else(|| invalid_state("player counter overflow"))?;
        transitions.push(PlayerCounterTransition { seat, counter: counter.clone(), before, after });
    }
    if transitions.is_empty() { return Ok(completed(false)); }
    host.commit_player_counter_transitions(state, &transitions).map_err(|e| effect_error(entry, e))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_division_checks_locked_shares_before_skipping_a_missing_creature() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn chosen_counter_removal_roundtrips_and_rejects_foreign_duplicate_or_stale_replies() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn prior_attackers_use_declared_incarnations_not_current_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn toughness_counters_snapshot_other_creatures_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn counter_set_selects_only_target_players_creatures() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_support_never_shifts_the_control_clause() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn grouped_counter_placement_preserves_repeated_and_omitted_target_roles() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn captured_counter_set_uses_original_controller_cohort_and_exact_rider() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn places_counters_on_multiple_matching_permanents() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn arrival_counter_amount_reads_only_its_sealed_cohort() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn doubling_uses_each_permanents_count_and_attributes_placement_to_caster() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exclude_source_skips_source_permanent() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn places_poison_energy_experience_and_rad_player_counters() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zero_count_is_noop_for_sets_and_players() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn rejects_non_player_target_for_player_counters() {}

}
