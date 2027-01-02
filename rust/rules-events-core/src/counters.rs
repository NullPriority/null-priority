//! Reconstruct counter values at the event that caused a trigger.

use crate::ext_prelude::*;
use crate::{Event, EventId, EventKind, ObjectRef, State};

pub fn rewind_counter_count<'a>(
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

pub fn counter_count_at_occurrence(
    state: &State,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
) -> Option<u32> {
    let (baseline_after, before_departure_id) = match state.object(subject) {
        Ok(card) => (card.counters.get(counter).copied().unwrap_or(0), None),
        Err(_) => {
            let receipt = state.events.departures.get(subject)?;
            let counters_before = receipt.facts.counters_before.as_ref()?;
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
        crate::events_after(state, event).iter(),
        subject,
        counter,
    )
}

pub fn rewind_counter_removed_range<'a>(
    baseline_after: u32,
    before_departure_id: Option<EventId>,
    later_events: impl DoubleEndedIterator<Item = &'a Event>,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
) -> Option<(u32, u32)> {
    let after = rewind_counter_count(
        baseline_after,
        before_departure_id,
        later_events,
        subject,
        counter,
    )?;
    Some((after.checked_add(amount)?, after))
}

pub fn counter_removed_range(
    state: &State,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
) -> Option<(u32, u32)> {
    let after = counter_count_at_occurrence(state, event, subject, counter)?;
    Some((after.checked_add(amount)?, after))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_rules_state_data::state::ObjectId;

    #[test]
    fn rewind_counter_count_and_removed_range_reconstruct_exact_history() {
        let subject = ObjectRef { id: ObjectId(1), incarnation: 3 };
        let other = ObjectRef { id: ObjectId(2), incarnation: 1 };
        let events = vec![
            Event {
                id: EventId(10),
                cause: None,
                kind: EventKind::CounterPlaced {
                    subject, counter: "+1/+1".into(), amount: 2, actor: None, was_creature: None,
                    recipient_controller: None,
                },
            },
            Event {
                id: EventId(11),
                cause: None,
                kind: EventKind::CounterPlaced {
                    subject: other, counter: "+1/+1".into(), amount: 5, actor: None, was_creature: None,
                    recipient_controller: None,
                },
            },
            Event {
                id: EventId(12),
                cause: None,
                kind: EventKind::CounterRemoved {
                    subject, counter: "+1/+1".into(), amount: 1, payment: None, actor: None,
                },
            },
        ];
        assert_eq!(rewind_counter_count(4, None, events.iter(), subject, "+1/+1"), Some(3));
        assert_eq!(rewind_counter_removed_range(4, None, events.iter(), subject, "+1/+1", 2), Some((5, 3)));
        assert_eq!(rewind_counter_count(4, Some(EventId(12)), events.iter(), subject, "+1/+1"), Some(2));
    }
}
