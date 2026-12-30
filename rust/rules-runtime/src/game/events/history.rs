//! One borrowed event lookup, including a verified imported history suffix.

use super::{Event, EventId, EventKind, journal};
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
    }
}
