//! Thin shim forwarding to np_rules_events_zones::events::token_observers.

use super::{
    EventError, EventId,
};
use crate::game::artifacts::Catalog;
use crate::game::state::State;

pub(super) use np_rules_events_zones::events::token_observers::matches_receipt;

pub(super) fn discover(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError>  {
    np_rules_events_zones::events::token_observers::discover(&super::host_zones::RuntimeEventsZonesHost, state, catalog, event)
}
