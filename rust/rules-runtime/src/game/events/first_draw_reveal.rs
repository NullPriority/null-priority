//! Thin shim forwarding to `np_rules_events_core::first_draw_reveal`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId, Trigger};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State};

pub(super) fn publish(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    card: ObjectRef,
    draw: EventId,
) -> Result<(), EventError> {
    np_rules_events_core::first_draw_reveal::publish(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        seat,
        card,
        draw,
    )
}

pub(super) fn validates(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    basic_land: bool,
) -> bool {
    np_rules_events_core::first_draw_reveal::validates(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        trigger,
        basic_land,
    )
}
