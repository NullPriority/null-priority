//! Thin shim forwarding to `np_rules_events_core::investigations`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::state::{SeatId, State};

pub(super) use np_rules_events_core::investigations::is_first;

pub(crate) fn publish(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    np_rules_events_core::investigations::publish(&RuntimeEventsCoreHost, state, catalog, seat, cause)
}
