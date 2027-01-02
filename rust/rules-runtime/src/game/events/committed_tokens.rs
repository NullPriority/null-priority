//! Thin shim forwarding to `np_rules_events_core::committed_tokens`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::state::State;

pub(super) use np_rules_events_core::committed_tokens::observes;

pub(crate) fn publish(state: &mut State, catalog: &Catalog, cause: EventId) -> Result<(), EventError> {
    np_rules_events_core::committed_tokens::publish(&RuntimeEventsCoreHost, state, catalog, cause)
}
