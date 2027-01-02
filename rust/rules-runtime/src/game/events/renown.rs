//! Thin shim forwarding to `np_rules_events_core::renown`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId, Subscription, Trigger};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, State};

pub(crate) fn publish(
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    np_rules_events_core::renown::publish(&RuntimeEventsCoreHost, state, catalog, object, cause)
}

pub(super) use np_rules_events_core::renown::matches_receipt;
