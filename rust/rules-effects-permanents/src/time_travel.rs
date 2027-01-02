//! CR 701.55 time travel. Choices are untargeted and use public occurrences.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::time_travel::{TimeTravelChoice};

use std::collections::BTreeSet;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::{Catalog, CounterKind};
use crate::host::{CounterDirection, EffectsPermanentsHost, ResolvedCounterLeg};
use crate::scheduler::StackEntry;
use crate::state::{SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

const ADD: &str = "time_travel_add";
const REMOVE: &str = "time_travel_remove";


pub trait TimeTravelChoiceExt: Sized {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<(), Error>;
    fn slots(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error>;
    fn resolve(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error>;
}

impl TimeTravelChoiceExt for TimeTravelChoice {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        if !state.player(actor)?.in_game { return Err(invalid_state("time travel requires the resolving controller")); }
        let subjects = host.time_counter_cohort(state, Some(actor));
        Ok((!subjects.is_empty()).then_some(Self { actor, subjects }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if Self::prepare(host, state, entry)?.as_ref() != Some(self) { return Err(invalid_state("time travel subject set changed")); }
        Ok(())
    }
    fn slots(&self, host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, entry)?;
        let max = u16::try_from(self.subjects.len()).map_err(|_| invalid_state("too many time travel subjects"))?;
        let choices = |id: &str| ChoiceSlot {
            id: id.into(), min: 0, max,
            options: self.subjects.iter().map(|&object| ChoiceValue::CostObject { object }).collect(),
        };
        Ok(vec![choices(ADD), choices(REMOVE)])
    }
    fn resolve(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error> {
        self.validate(host, state, entry)?;
        if actor != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "time travel belongs to its controller")); }
        let invalid = || Error::new(ErrorCode::InvalidSelection, "time travel must choose each eligible occurrence at most once");
        let mut slots = BTreeSet::new();
        let mut seen = BTreeSet::new();
        let mut legs = Vec::new();
        for choice in &selection.choices {
            if !slots.insert(choice.slot.as_str()) { return Err(invalid()); }
            let direction = match choice.slot.as_str() { ADD => CounterDirection::Place, REMOVE => CounterDirection::Remove, _ => return Err(invalid()) };
            for value in &choice.values {
                let ChoiceValue::CostObject { object } = value else { return Err(invalid()); };
                if self.subjects.binary_search(object).is_err() || !seen.insert(*object) { return Err(invalid()); }
                legs.push(ResolvedCounterLeg { object: *object, counter: CounterKind::Time, direction, amount: 1, cause: super::cause(entry) });
            }
        }
        legs.sort_unstable_by_key(|leg| leg.object);
        commit(host, state, catalog, entry, legs)
    }
}

pub fn adjust_all(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, add: bool, amount: u16) -> Result<EffectProgress, Error> {
    let direction = if add { CounterDirection::Place } else { CounterDirection::Remove };
    let legs = host.time_counter_cohort(state, None).into_iter()
        .map(|object| ResolvedCounterLeg { object, counter: CounterKind::Time, direction, amount: u32::from(amount), cause: super::cause(entry) })
        .collect();
    commit(host, state, catalog, entry, legs)
}

fn commit(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, legs: Vec<ResolvedCounterLeg>) -> Result<EffectProgress, Error> {
    let prepared = host.prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
    let receipts = host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?;
    Ok(completed(!receipts.is_empty()))
}
