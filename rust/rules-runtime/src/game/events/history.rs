//! One borrowed event lookup, including a verified imported history suffix.

use super::{Event, EventError, EventId, EventKind, journal, tail};
use crate::game::state::State;

/// Fetch an exact retained event without copying an occurrence or assuming
/// the imported journal begins at event one.
pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    event_at_rows(journal(state), id)
}

/// Fetch the payload of an exact retained event without copying it.
pub(super) fn event_kind_at(state: &State, id: EventId) -> Option<&EventKind> {
    event_at(state, id).map(|event| &event.kind)
}

/// Fetch the causal parent of an exact retained event without copying it.
#[allow(dead_code)]
pub(super) fn event_cause_at(state: &State, id: EventId) -> Option<EventId> {
    event_at(state, id)?.cause
}

/// Walk causal links strictly backward from `event` to check whether `ancestor`
/// is reachable. Stops on missing links or non-decreasing parent IDs (cycles).
#[allow(dead_code)]
pub(super) fn has_causal_ancestor(state: &State, mut event: EventId, ancestor: EventId) -> bool {
    loop {
        if event == ancestor {
            return event_at(state, event).is_some();
        }
        let Some(parent) = event_cause_at(state, event) else {
            return false;
        };
        if parent.0 >= event.0 {
            return false;
        }
        event = parent;
    }
}

/// Verify that `count` consecutive event IDs can be appended past the tail.
pub(super) fn reserve_event_ids(
    state: &State,
    count: usize,
    exhausted: &'static str,
) -> Result<(), EventError> {
    let span = u64::try_from(count).map_err(|_| EventError::Invalid(exhausted))?;
    tail(state)
        .0
        .checked_add(span)
        .ok_or(EventError::Invalid(exhausted))?;
    Ok(())
}

/// Compute the next event ID without advancing the journal.
pub(super) fn next_event_id(state: &State, exhausted: &'static str) -> Result<EventId, EventError> {
    tail(state)
        .0
        .checked_add(1)
        .map(EventId)
        .ok_or(EventError::Invalid(exhausted))
}

/// Return the contiguous retained suffix starting at `first` when present.
#[allow(dead_code)]
pub(crate) fn event_range_from(rows: &[Event], first: EventId) -> &[Event] {
    let Some(origin) = rows.first().map(|row| row.id) else {
        return &[];
    };
    if origin.0 == 0 {
        return &[];
    }
    let Some(offset) = first.0.checked_sub(origin.0).and_then(|d| usize::try_from(d).ok()) else {
        return &[];
    };
    let Some(slice) = rows.get(offset..) else {
        return &[];
    };
    if slice.first().is_some_and(|row| row.id == first) {
        slice
    } else {
        &[]
    }
}

pub(crate) fn event_at_rows(rows: &[Event], id: EventId) -> Option<&Event> {
    let first = rows.first()?.id;
    if first.0 == 0 {
        return None;
    }
    let offset = usize::try_from(id.0.checked_sub(first.0)?).ok()?;
    let event = rows.get(offset)?;
    (event.id == id).then_some(event)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::SeatId;

    #[test]
    fn imported_suffix_checks_actual_identity_and_nonzero_origin() {
        let make = |id| Event {
            id: EventId(id),
            cause: None,
            kind: EventKind::CardDrawn {
                seat: SeatId(0),
                facts: None,
            },
        };
        let rows = [make(19), make(20), make(22)];
        assert!(event_at_rows(&rows, EventId(18)).is_none());
        assert_eq!(event_at_rows(&rows, EventId(20)), Some(&rows[1]));
        assert!(event_at_rows(&rows, EventId(21)).is_none());
        assert!(event_at_rows(&rows, EventId(22)).is_none());
        assert!(event_at_rows(&[make(0)], EventId(0)).is_none());
        assert_eq!(event_range_from(&rows, EventId(20)), &rows[1..]);
        assert!(event_range_from(&rows, EventId(18)).is_empty());
        assert!(event_range_from(&rows, EventId(22)).is_empty());
    }
}
