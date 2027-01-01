//! Reconstruct counter values at the event that caused a trigger.

use super::{Event, EventId, EventKind, ObjectRef, State};

pub(super) fn rewind_counter_count<'a>(
    baseline_after: u32,
    before_departure_id: Option<EventId>,
    later_events: impl DoubleEndedIterator<Item = &'a Event>,
    subject: ObjectRef,
    counter: &str,
) -> Option<u32> {
    let mut after = baseline_after;
    for later in later_events.rev() {
        if before_departure_id.is_some_and(|dep_event| later.id >= dep_event) {
            continue;
        }
        match &later.kind {
            EventKind::CounterPlaced {
                subject: later_subject,
                counter: later_counter,
                amount: later_amount,
                ..
            } if *later_subject == subject && later_counter.as_str() == counter => {
                after = after.checked_sub(*later_amount)?;
            }
            EventKind::CounterRemoved {
                subject: later_subject,
                counter: later_counter,
                amount: later_amount,
                ..
            } if *later_subject == subject && later_counter.as_str() == counter => {
                after = after.checked_add(*later_amount)?;
            }
            _ => {}
        }
    }
    Some(after)
}

pub(super) fn counter_count_at_occurrence(
    state: &State,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
) -> Option<u32> {
    let (baseline_after, before_departure_id) = match state.object(subject) {
        Ok(card) => (card.counters.get(counter).copied().unwrap_or(0), None),
        Err(_) => {
            let receipt = super::super::departures::departure(state, subject)?;
            let counters_before = receipt.counters_before()?;
            (
                counters_before.get(counter).copied().unwrap_or(0),
                Some(receipt.event),
            )
        }
    };
    if before_departure_id.is_some_and(|departure| departure <= event) {
        return None;
    }
    rewind_counter_count(
        baseline_after,
        before_departure_id,
        super::super::events_after(state, event).iter(),
        subject,
        counter,
    )
}
