//! Re-export of the [`np_rules_host_events::EventsAdapter`] binding for
//! `np-rules-events-zones`.

use super::host_core::RuntimeEventsCallbacks;
use np_rules_host_events::EventsAdapter;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEventsZonesHost: EventsAdapter<RuntimeEventsCallbacks> =
    EventsAdapter::new(RuntimeEventsCallbacks);
