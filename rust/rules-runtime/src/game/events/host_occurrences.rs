//! Re-export of the [`np_rules_host_events::EventsAdapter`] binding for
//! `np-rules-events-occurrences`.

use super::host_core::RuntimeEventsCallbacks;
use np_rules_host_events::EventsAdapter;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEventOccurrencesHost: EventsAdapter<RuntimeEventsCallbacks> =
    EventsAdapter::new(RuntimeEventsCallbacks);
