//! CR 701.55 time travel. Choices are untargeted and use public occurrences.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::artifacts::{Catalog, CounterKind};
use crate::game::events::{self, CounterDirection, ResolvedCounterLeg};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

const ADD: &str = "time_travel_add";
const REMOVE: &str = "time_travel_remove";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TimeTravelChoice {
    actor: SeatId,
    subjects: Vec<ObjectRef>,
}

impl TimeTravelChoice {
    pub(super) fn prepare(state: &State, entry: &StackEntry) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        if !state.player(actor)?.in_game {
            return Err(invalid_state(
                "time travel requires the resolving controller",
            ));
        }
        let subjects = state.time_counter_cohort(Some(actor));
        Ok((!subjects.is_empty()).then_some(Self { actor, subjects }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if Self::prepare(state, entry)?.as_ref() != Some(self) {
            return Err(invalid_state("time travel subject set changed"));
        }
        Ok(())
    }

    pub(super) fn slots(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, entry)?;
        let max = u16::try_from(self.subjects.len())
            .map_err(|_| invalid_state("too many time travel subjects"))?;
        let choices = |id: &str| ChoiceSlot {
            id: id.into(),
            min: 0,
            max,
            options: self
                .subjects
                .iter()
                .map(|&object| ChoiceValue::CostObject { object })
                .collect(),
        };
        Ok(vec![choices(ADD), choices(REMOVE)])
    }

    pub(super) fn resolve(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "time travel belongs to its controller",
            ));
        }
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "time travel must choose each eligible occurrence at most once",
            )
        };
        let mut slots = BTreeSet::new();
        let mut seen = BTreeSet::new();
        let mut legs = Vec::new();
        for choice in &selection.choices {
            if !slots.insert(choice.slot.as_str()) {
                return Err(invalid());
            }
            let direction = match choice.slot.as_str() {
                ADD => CounterDirection::Place,
                REMOVE => CounterDirection::Remove,
                _ => return Err(invalid()),
            };
            for value in &choice.values {
                let ChoiceValue::CostObject { object } = value else {
                    return Err(invalid());
                };
                if self.subjects.binary_search(object).is_err() || !seen.insert(*object) {
                    return Err(invalid());
                }
                legs.push(ResolvedCounterLeg {
                    object: *object,
                    counter: CounterKind::Time,
                    direction,
                    amount: 1,
                    cause: super::cause(entry),
                });
            }
        }
        legs.sort_unstable_by_key(|leg| leg.object);
        commit(state, catalog, entry, legs)
    }
}

pub(super) fn adjust_all(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    add: bool,
    amount: u16,
) -> Result<EffectProgress, Error> {
    let direction = if add {
        CounterDirection::Place
    } else {
        CounterDirection::Remove
    };
    // A removal from an object with no time counters has no result. The
    // mutation cohort is therefore the same for adding and removing.
    let legs = state
        .time_counter_cohort(None)
        .into_iter()
        .map(|object| ResolvedCounterLeg {
            object,
            counter: CounterKind::Time,
            direction,
            amount: u32::from(amount),
            cause: super::cause(entry),
        })
        .collect();
    commit(state, catalog, entry, legs)
}

fn commit(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<EffectProgress, Error> {
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}
