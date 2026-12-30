//! Validate and commit exact counter changes after replacement preparation.

use super::{EventError, EventId, EventKind, emit, emit_caused, event_at, tail};
use crate::game::artifacts::{AbilityId, CounterKind, cost::CostSlotId};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPaymentCause {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub subject: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
}

impl PaidCounterRemoval {
    fn cause(&self) -> CounterPaymentCause {
        CounterPaymentCause {
            payer: self.payer,
            ability: self.ability.clone(),
            slot: self.slot,
        }
    }
}

struct CounterResult {
    update: CounterAmountUpdate,
    cause: Option<EventId>,
    payment: Option<CounterPaymentCause>,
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
    kind.name()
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
            payment: None,
        });
    }
    Ok(PreparedCounters { updates, results })
}

/// This admission binds the actual paid object and reason; the existing
/// mutation atom and CounterRemoved receipt still commit the result.
pub fn prepare_counter_payment(
    state: &State,
    paid: &PaidCounterRemoval,
) -> Result<PreparedCounters, EventError> {
    let source = state.object(paid.subject)?;
    if paid.amount == 0
        || paid.ability.is_empty()
        || !state.player(paid.payer)?.in_game
        || source.zone != Zone::Battlefield
        || source.face_down
        || source.phased_out
        || source.controller != paid.payer
    {
        return Err(EventError::Invalid(
            "counter payment lacks its authorized exact source",
        ));
    }
    let mut prepared = prepare_resolved_counters(
        state,
        vec![ResolvedCounterLeg {
            object: paid.subject,
            counter: paid.counter,
            direction: CounterDirection::PayRemoval,
            amount: paid.amount,
            cause: None,
        }],
    )?;
    let [result] = prepared.results.as_mut_slice() else {
        return Err(EventError::Invalid(
            "paid counter removal has no actual result",
        ));
    };
    result.payment = Some(paid.cause());
    Ok(prepared)
}

pub fn validate_paid_counter_removal(
    state: &State,
    removal: EventId,
    paid: &PaidCounterRemoval,
) -> Result<(), EventError> {
    if !matches!(event_at(state, removal).map(|row| &row.kind),
        Some(EventKind::CounterRemoved { subject, counter, amount, payment: Some(cause) })
            if (*subject, counter.as_str(), *amount, cause)
                == (paid.subject, counter_name(paid.counter), paid.amount, &paid.cause()))
    {
        return Err(EventError::Invalid(
            "paid counter removal does not match the actual committed cost",
        ));
    }
    Ok(())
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
    let ordered = prepared.results.iter().map(|row| row.update).collect::<Vec<_>>();
    state.commit_ordered_counter_amounts(&ordered)?;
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
                payment: result.payment,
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

/// Build ordered single-counter removal transitions (e.g. shield counters
/// removed across a simultaneous replacement batch) against live permanents.
pub(super) fn ordered_removal_updates(
    state: &State,
    counter: CounterKind,
    subjects: impl IntoIterator<Item = ObjectRef>,
) -> Result<Vec<CounterAmountUpdate>, EventError> {
    let mut balances = std::collections::BTreeMap::new();
    let mut updates = Vec::new();
    for object in subjects {
        let initial = current_count(state, object, counter)?;
        let remaining = balances.entry(object).or_insert(initial);
        let before = *remaining;
        let after = before
            .checked_sub(1)
            .ok_or(EventError::Invalid("counter no longer exists for removal"))?;
        updates.push(CounterAmountUpdate {
            object,
            counter,
            before,
            after,
        });
        *remaining = after;
    }
    Ok(updates)
}
