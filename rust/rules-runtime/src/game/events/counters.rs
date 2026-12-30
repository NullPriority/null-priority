//! Validate and commit exact counter changes after replacement preparation.

use super::{EventError, EventId, EventKind, emit, emit_caused, event_at, tail};
use crate::game::artifacts::CounterKind;
use crate::game::state::{ObjectRef, State, Zone};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
    PayRemoval,
}

/// These inputs are the checked result amounts from effect preparation /
/// replacement ordering. Player payloads never contain them.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub before: u32,
    pub after: u32,
}

#[derive(Clone, Copy)]
struct CounterResult {
    update: CounterAmountUpdate,
    cause: Option<EventId>,
}

pub struct PreparedCounters {
    updates: Vec<CounterAmountUpdate>,
    results: Vec<CounterResult>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt {
    pub event: EventId,
    pub update: CounterAmountUpdate,
}

pub fn counter_name(kind: CounterKind) -> &'static str {
    match kind {
        CounterKind::PlusOnePlusOne => "+1/+1",
    }
}

fn current_count(state: &State, object: ObjectRef, kind: CounterKind) -> Result<u32, EventError> {
    let card = state.object(object)?;
    if card.zone != Zone::Battlefield || card.phased_out {
        return Err(EventError::Invalid(
            "counter placement or removal needs a live exact permanent",
        ));
    }
    Ok(card
        .counters
        .get(counter_name(kind))
        .copied()
        .unwrap_or_default())
}

/// Keep the actual before/after of each statement, while staging one final
/// update per exact permanent/counter lane for State's atomic mutation.
pub fn prepare_resolved_counters(
    state: &State,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<PreparedCounters, EventError> {
    let mut updates: Vec<CounterAmountUpdate> = Vec::new();
    let mut results = Vec::new();
    for leg in legs {
        if leg
            .cause
            .is_some_and(|event| event_at(state, event).is_none())
        {
            return Err(EventError::Invalid("counter result has no committed cause"));
        }
        let initial = current_count(state, leg.object, leg.counter)?;
        let known = updates
            .iter_mut()
            .find(|row| row.object == leg.object && row.counter == leg.counter);
        let before = known.as_ref().map_or(initial, |row| row.after);
        let after = match leg.direction {
            CounterDirection::Place => before.checked_add(leg.amount).ok_or(
                EventError::Invalid("counter placement exceeds supported count"),
            )?,
            CounterDirection::Remove => before.saturating_sub(leg.amount),
            CounterDirection::PayRemoval => before
                .checked_sub(leg.amount)
                .ok_or(EventError::Invalid("counter cost can no longer be paid"))?,
        };
        if before == after {
            continue;
        }
        let update = CounterAmountUpdate {
            object: leg.object,
            counter: leg.counter,
            before,
            after,
        };
        if let Some(known) = known {
            known.after = after;
        } else {
            updates.push(update);
        }
        results.push(CounterResult {
            update,
            cause: leg.cause,
        });
    }
    Ok(PreparedCounters { updates, results })
}

pub fn commit_counters(
    state: &mut State,
    prepared: PreparedCounters,
) -> Result<Vec<CounterReceipt>, EventError> {
    let count = u64::try_from(prepared.results.len())
        .map_err(|_| EventError::Invalid("too many counter occurrences"))?;
    tail(state)
        .0
        .checked_add(count)
        .ok_or(EventError::Invalid("counter event span overflow"))?;
    for update in &prepared.updates {
        if current_count(state, update.object, update.counter)? != update.before {
            return Err(EventError::Invalid("prepared counter subjects changed"));
        }
    }
    state.commit_counter_amounts(&prepared.updates)?;
    let mut receipts = Vec::with_capacity(prepared.results.len());
    for result in prepared.results {
        let update = result.update;
        let counter = counter_name(update.counter).into();
        let kind = if update.after > update.before {
            EventKind::CounterPlaced {
                subject: update.object,
                counter,
                amount: update.after - update.before,
            }
        } else {
            EventKind::CounterRemoved {
                subject: update.object,
                counter,
                amount: update.before - update.after,
            }
        };
        let event = match result.cause {
            Some(cause) => emit_caused(state, cause, kind)?,
            None => emit(state, kind)?,
        };
        receipts.push(CounterReceipt { event, update });
    }
    Ok(receipts)
}
