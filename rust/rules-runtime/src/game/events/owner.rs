//! Thin shim forwarding to `np_rules_events_core::owner`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId};
use crate::game::state::{ObjectRef, SeatId, State};

pub fn change_permanent_control(
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_core::owner::change_permanent_control(
        &RuntimeEventsCoreHost,
        state,
        permanent,
        controller,
    )
}

pub fn change_permanent_control_caused(
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_core::owner::change_permanent_control_caused(
        &RuntimeEventsCoreHost,
        state,
        permanent,
        controller,
        cause,
    )
}
