//! Publish the completed keyword action separately from its token output.

use super::compat::{emit_optional_cause, require_live_seat};
use super::{EventError, EventId, EventKind, EventsCoreHost, Timing, TriggerContext, event_at, journal};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::scheduler::SchedulerEvent;
use np_rules_state_data::state::{SeatId, State, Zone};

pub fn is_first(state: &State, event: EventId, seat: SeatId) -> bool {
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

pub fn publish(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    require_live_seat(state, seat, "investigating seat must be live")?;
    let event = emit_optional_cause(state, cause, EventKind::Investigated { seat })?;
    if is_first(state, event, seat) {
        let mut matcher = |_state: &State, _catalog: &Catalog, subscription: &super::Subscription, observer: super::subscriptions::Observer| {
            Ok((subscription.timing == Timing::FirstInvestigation
                && observer.controller == seat)
                .then_some(TriggerContext::None))
        };
        host.publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], &mut matcher)?;
    }
    Ok(())
}
