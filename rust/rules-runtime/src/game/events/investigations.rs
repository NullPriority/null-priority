//! Publish the completed keyword action separately from its token output.

use super::{EventError, EventId, EventKind, Timing, TriggerContext, event_at, journal};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{SeatId, State, Zone};

pub(super) fn is_first(state: &State, event: EventId, seat: SeatId) -> bool {
    if !matches!(event_at(state, event).map(|row| &row.kind),
        Some(EventKind::Investigated { seat: actor }) if *actor == seat)
    {
        return false;
    }
    for row in journal(state).iter().rev().filter(|row| row.id < event) {
        match row.kind {
            EventKind::Investigated { seat: actor } if actor == seat => return false,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { .. }) => return true,
            _ => {}
        }
    }
    false
}

pub(crate) fn publish(
    state: &mut State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>,
) -> Result<(), EventError> {
    super::library_disclosure::require_live_seat(state, seat, "investigating seat must be live")?;
    let event = super::library_disclosure::emit_optional_cause(
        state, cause, EventKind::Investigated { seat },
    )?;
    if is_first(state, event, seat) {
        super::occurrences::publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield],
            |subscription, observer| Ok((subscription.timing == Timing::FirstInvestigation
                && observer.controller == seat).then_some(TriggerContext::None)))?;
    }
    Ok(())
}
