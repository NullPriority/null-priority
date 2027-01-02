//! CR 701.27 (formerly; CR 701.34 in current CR): Proliferate.
//!
//! The controller chooses any subset (including the empty set) of live
//! permanents and in-game players that currently have at least one counter.
//! For each chosen permanent or player, add one more counter of each kind
//! already on it.

pub use np_rules_state_data::effects::proliferate::ProliferateChoice;
use std::collections::BTreeSet;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction, TurnMetric};
use crate::artifacts::{Catalog, CounterKind, InstructionPath};
use crate::events::EventId;
use crate::host::{CounterDirection, EffectsPermanentsHost, MatchContext, ReadStage, ResolvedCounterLeg};
use crate::scheduler::{SchedulerEvent, StackEntry};
use crate::state::{ObjectRef, PlayerCounterTransition, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

fn increment_each_counter_kind(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, cause: Option<EventId>, chosen_permanents: Vec<ObjectRef>, chosen_players: Vec<SeatId>) -> Result<bool, Error> {
    let mut permanent_legs = Vec::new();
    for object in chosen_permanents {
        let card = state.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out { return Err(invalid_state("chosen proliferate permanent is no longer present on the battlefield")); }
        for (name, &count) in &card.counters {
            if count == 0 { continue; }
            let Some(counter) = CounterKind::for_name(name) else { return Err(invalid_state("chosen proliferate permanent has an unsupported counter kind")); };
            permanent_legs.push(ResolvedCounterLeg { object, counter, direction: CounterDirection::Place, amount: 1, cause });
        }
    }
    let player_transitions = player_counter_transitions(host, state, chosen_players, false)?;
    let prepared_permanents = if permanent_legs.is_empty() { None } else {
        Some(host.prepare_resolved_counters_with_actor(state, permanent_legs, Some(actor)).map_err(|e| effect_error(entry, e))?)
    };
    let mut changed = false;
    if let Some(prepared) = prepared_permanents {
        changed |= !host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?.is_empty();
    }
    if !player_transitions.is_empty() { host.commit_player_counter_transitions(state, &player_transitions)?; changed = true; }
    Ok(changed)
}

fn player_counter_transitions(host: &dyn EffectsPermanentsHost, state: &State, seats: Vec<SeatId>, double: bool) -> Result<Vec<PlayerCounterTransition>, Error> {
    let mut transitions = Vec::new();
    for seat in seats {
        for (counter, before) in host.all_player_counters(state, seat)? {
            if before == 0 { continue; }
            let after = before.checked_add(if double { before } else { 1 }).ok_or_else(|| invalid_state("player counter quantity overflow"))?;
            transitions.push(PlayerCounterTransition { seat, counter, before, after });
        }
    }
    Ok(transitions)
}

pub fn double_controller_counters(host: &dyn EffectsPermanentsHost, state: &mut State, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let transitions = player_counter_transitions(host, state, vec![entry.object.controller], true)?;
    if transitions.is_empty() { return Ok(completed(false)); }
    host.commit_player_counter_transitions(state, &transitions)?;
    Ok(completed(true))
}

pub fn increment_target_counter_kinds(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: Target) -> Result<EffectProgress, Error> {
    let (permanents, players) = match target {
        Target::Object { object } => (vec![object], Vec::new()),
        Target::Player { seat } => (Vec::new(), vec![seat]),
        _ => return Err(invalid_state("counter-kind increment targets a permanent or player")),
    };
    Ok(completed(increment_each_counter_kind(host, state, catalog, entry, entry.object.controller, super::cause(entry), permanents, players)?))
}

pub fn remaining_for_creature_arrivals(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(InstructionPath, usize), Error> {
    let path = InstructionPath::flat(entry.instruction).ok_or_else(|| invalid_state("Repeated proliferate lost its instruction path"))?;
    let quantity = QueryQuantity { domain: QueryDomain::TurnHistory(TurnMetric::ControlledNontokenCreaturesEntered), predicate: Default::default(), reduction: QueryReduction::Count };
    let actor = entry.object.controller;
    let total = host.read_quantity_wide(state, catalog, &quantity, MatchContext { controller: actor, source: entry.object.source }, ReadStage::StablePublic)?
        .ok_or_else(|| invalid_state("Missing arrival count for proliferate"))?;
    let cause = super::cause(entry).ok_or_else(|| invalid_state("Repeated proliferate lacks an announcement"))?;
    let mut accepted = BTreeSet::new();
    for row in host.events_after(state, cause) {
        if let crate::events::EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted { actor: owner, decision, stack, path: ap, .. }) = &row.kind
            && *stack == entry.id && *ap == path && (*owner != actor || !accepted.insert(*decision))
        { return Err(invalid_state("Repeated proliferate has inconsistent choice history")); }
    }
    let remaining = usize::try_from(total).ok().and_then(|t| t.checked_sub(accepted.len())).ok_or_else(|| invalid_state("Repeated proliferate exceeded its arrival count"))?;
    Ok((path, remaining))
}

pub const PROLIFERATE_SLOT: &str = "proliferate_subjects";

pub trait ProliferateChoiceExt: Sized {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Option<Self>, Error>;
    fn slot_id(&self) -> &'static str;
    fn phase_candidates(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error>;
    fn validate_stage(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, phase: bool) -> Result<(), Error>;
    fn actor(&self) -> SeatId;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error>;
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error>;
    fn resolve_stage(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId, phase: bool) -> Result<EffectProgress, Error>;
    fn decode_selection(&self, selection: &Selection, actor: SeatId) -> Result<(Vec<ObjectRef>, Vec<SeatId>), Error>;
}

impl ProliferateChoiceExt for ProliferateChoice {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        if !state.player(actor).is_ok_and(|p| p.in_game) { return Err(invalid_state("proliferate controller is no longer in the game")); }
        let (permanents, players) = eligible_subjects(host, state)?;
        if permanents.is_empty() && players.is_empty() { return Ok(None); }
        Ok(Some(Self { actor, permanents, players, phase_selection: false }))
    }
    fn slot_id(&self) -> &'static str { if self.phase_selection { "phase_out_proliferated" } else { PROLIFERATE_SLOT } }
    fn phase_candidates(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error> {
        let cause = super::cause(entry).or(entry.public_announcement).ok_or_else(|| invalid_state("phase-out lacks a spell announcement"))?;
        let mut result = BTreeSet::new();
        for row in host.events_after(state, cause) {
            if row.cause == Some(cause) && let crate::events::EventKind::CounterPlaced { subject, amount, actor: Some(actor), .. } = row.kind
                && amount > 0 && actor == entry.object.controller
                && state.object(subject).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out && c.controller == actor)
            { result.insert(subject); }
        }
        Ok(result.into_iter().collect())
    }
    fn validate_stage(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, phase: bool) -> Result<(), Error> {
        if self.phase_selection && !phase { return Err(invalid_state("ordinary proliferate cannot phase out")); }
        if phase && self.phase_selection != !Self::phase_candidates(host, state, entry)?.is_empty() {
            return Err(invalid_state("phase-out choice does not match committed placements"));
        }
        Ok(())
    }
    fn actor(&self) -> SeatId { self.actor }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if entry.object.controller != self.actor || !state.player(self.actor).is_ok_and(|p| p.in_game) {
            return Err(invalid_state("proliferate lost its original controller"));
        }
        let (permanents, players) = if self.phase_selection { (Self::phase_candidates(host, state, entry)?, Vec::new()) } else { eligible_subjects(host, state)? };
        if permanents != self.permanents || players != self.players { return Err(invalid_state("proliferate offer differs from current eligible subjects")); }
        Ok(())
    }
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, entry)?;
        let total = self.permanents.len().checked_add(self.players.len()).ok_or_else(|| invalid_state("proliferate choice exceeds its reply bound"))?;
        let maximum = u16::try_from(total).map_err(|_| invalid_state("proliferate choice exceeds its reply bound"))?;
        let options = self.permanents.iter().copied().map(|object| ChoiceValue::Target { target: Target::Object { object } })
            .chain(self.players.iter().copied().map(|seat| ChoiceValue::Target { target: Target::Player { seat } })).collect();
        Ok(ChoiceSlot { id: self.slot_id().to_owned(), min: 0, max: maximum, options })
    }
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error> {
        self.resolve_stage(host, state, catalog, entry, selection, actor, false)
    }
    fn resolve_stage(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId, phase: bool) -> Result<EffectProgress, Error> {
        self.validate(host, state, entry)?;
        self.validate_stage(host, state, entry, phase)?;
        let (chosen_permanents, chosen_players) = self.decode_selection(selection, actor)?;
        if self.phase_selection {
            if !chosen_permanents.is_empty() {
                host.commit_effect_phase_out(state, catalog, entry, &chosen_permanents, crate::layers::PhaseReturn::Untap).map_err(|e| effect_error(entry, e))?;
            }
            return Ok(completed(true));
        }
        if chosen_permanents.is_empty() && chosen_players.is_empty() { return Ok(completed(false)); }
        let cause = super::cause(entry).or(if phase { entry.public_announcement } else { None });
        let changed = increment_each_counter_kind(host, state, catalog, entry, actor, cause, chosen_permanents, chosen_players)?;
        if phase {
            let permanents = Self::phase_candidates(host, state, entry)?;
            if !permanents.is_empty() {
                return Ok(super::pending_effect(entry, super::PendingInstruction::Proliferate { request: Self { actor, permanents, players: vec![], phase_selection: true } }));
            }
        }
        Ok(completed(changed))
    }
    fn decode_selection(&self, selection: &Selection, actor: SeatId) -> Result<(Vec<ObjectRef>, Vec<SeatId>), Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor { return Err(invalid("only the controlling player may choose proliferate subjects")); }
        let values = match selection.choices.as_slice() {
            [] => return Ok((Vec::new(), Vec::new())),
            [choice] if choice.slot == self.slot_id() => choice.values.as_slice(),
            _ => return Err(invalid("expected a single proliferate_subjects choice slot")),
        };
        let mut chosen_permanents = BTreeSet::new();
        let mut chosen_players = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target { target: Target::Object { object } } => {
                    if self.permanents.binary_search(object).is_err() { return Err(invalid("proliferate permanent must currently have at least one counter")); }
                    if !chosen_permanents.insert(*object) { return Err(invalid("duplicate permanent selected for proliferate")); }
                }
                ChoiceValue::Target { target: Target::Player { seat } } => {
                    if self.players.binary_search(seat).is_err() { return Err(invalid("proliferate player must currently have at least one counter")); }
                    if !chosen_players.insert(*seat) { return Err(invalid("duplicate player selected for proliferate")); }
                }
                _ => return Err(invalid("proliferate selection accepts only permanent or player targets")),
            }
        }
        Ok((chosen_permanents.into_iter().collect(), chosen_players.into_iter().collect()))
    }
}

fn eligible_subjects(host: &dyn EffectsPermanentsHost, state: &State) -> Result<(Vec<ObjectRef>, Vec<SeatId>), Error> {
    let mut permanents = Vec::new();
    let mut players = Vec::new();
    for seat in state.players.iter().filter(|p| p.in_game).map(|p| p.id) {
        if host.player_counter_total(state, seat)? > 0 { players.push(seat); }
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state.card(id).ok_or_else(|| invalid_state("battlefield object missing from state"))?;
            if card.zone != Zone::Battlefield || card.phased_out { continue; }
            let mut has_counter = false;
            for (name, &count) in &card.counters {
                if count == 0 { continue; }
                if CounterKind::for_name(name).is_none() { return Err(invalid_state("battlefield permanent has an unsupported counter kind for proliferate")); }
                has_counter = true;
            }
            if has_counter { permanents.push(card.reference()); }
        }
    }
    permanents.sort_unstable(); permanents.dedup();
    players.sort_unstable(); players.dedup();
    Ok((permanents, players))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn targeted_counter_kind_increment_and_controller_doubling_use_existing_kinds() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn phase_selection_binds_only_controlled_placements_from_this_spell() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn multi_counter_permanent_gets_plus_one_of_each_kind() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn player_poison_and_energy_proliferate() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zero_counter_permanent_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_choice_allowed_and_leaves_state_unchanged() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wrong_actor_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn duplicate_selection_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn permanent_counter_kinds_minus_loyalty_defense_lore_oil_proliferate() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn player_experience_rad_and_ticket_counters_proliferate() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn phased_out_permanent_excluded_and_save_reopen_round_trips() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn unsupported_counter_kind_fails_closed_in_prepare() {}

}
