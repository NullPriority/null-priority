//! Pure read helpers over `np_rules_state_data::events::EventState`.
//! No rules execution logic or mutation lives here.

use std::collections::BTreeMap;

use np_rules_state_data::events::departures::{DepartureReceipt, DepartureRow};
use np_rules_state_data::events::event_time_index::TimeKey;
use np_rules_state_data::events::{Event, EventError, EventId, EventKind};
use np_rules_state_data::state::{ObjectRef, State};

pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub fn tail(state: &State) -> EventId {
    state
        .events
        .journal
        .last()
        .map_or(state.events.prefix_through, |event| event.id)
}

pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    let events = journal(state);
    let idx = events.binary_search_by_key(&id, |event| event.id).ok()?;
    events.get(idx)
}

pub fn has_event_time(state: &State) -> bool {
    state.events.event_time.is_some()
}

pub fn event_time(state: &State, event: EventId) -> Option<TimeKey> {
    event_at(state, event)?;
    let index = state.events.event_time.as_ref()?;
    let pos = index.segments.partition_point(|seg| seg.first <= event);
    pos.checked_sub(1).and_then(|i| index.segments.get(i)).map(|seg| seg.time)
}

pub fn departure<'a>(state: &'a State, reference: ObjectRef) -> Option<&'a DepartureReceipt> {
    let idx = state
        .events
        .departures
        .0
        .binary_search_by_key(&reference, |row| match row {
            DepartureRow::Committed(receipt) => receipt.before.object,
            DepartureRow::Legacy(legacy) => legacy.subject,
        })
        .ok()?;
    match state.events.departures.0.get(idx)? {
        DepartureRow::Committed(receipt) => Some(receipt),
        DepartureRow::Legacy(_) => None,
    }
}

pub fn departure_counters_before(
    state: &State,
    reference: ObjectRef,
) -> Option<&BTreeMap<String, u32>> {
    departure(state, reference).and_then(|row| row.facts.counters_before.as_ref())
}

fn record_event_time(state: &mut State, id: EventId) -> Result<(), EventError> {
    let t = &state.scheduler.turn;
    let key = np_rules_state_data::events::event_time_index::TimeKey {
        revision: state.revision(),
        turn_sequence: state.turn_sequence(),
        active_player: (t.number != 0).then_some(t.active),
        step: t.step,
        step_occurrence: state.scheduler.step_occurrence,
    };
    if let Some(index) = state.events.event_time.as_mut() {
        if let Some(last) = index.segments.last() {
            if id <= last.first {
                return Err(EventError::Invalid("event time segment is not ascending"));
            }
            if last.time == key {
                return Ok(());
            }
        }
        index.segments.push(np_rules_state_data::events::event_time_index::TimeSegment {
            first: id,
            time: key,
        });
    }
    Ok(())
}

pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
    let prev = tail(state);
    let id = EventId(
        prev.0
            .checked_add(1)
            .ok_or(EventError::Invalid("event ID exhausted"))?,
    );
    record_event_time(state, id)?;
    state.events.journal.push(Event {
        id,
        cause: None,
        kind,
    });
    Ok(id)
}

pub fn emit_caused(
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    let prev = tail(state);
    if cause.0 == 0 || cause > prev {
        return Err(EventError::Invalid("event cause is absent"));
    }
    let id = EventId(
        prev.0
            .checked_add(1)
            .ok_or(EventError::Invalid("event ID exhausted"))?,
    );
    record_event_time(state, id)?;
    state.events.journal.push(Event {
        id,
        cause: Some(cause),
        kind,
    });
    Ok(id)
}
