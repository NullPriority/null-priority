//! Thin shim forwarding to np_rules_events_departures::events::library_results.

use super::{EventError, EventId, ZoneArrival, ZoneProposal};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State};

pub use np_rules_state_data::events::library_results::LibraryActionKind;
pub use np_rules_events_departures::events::library_results::{EntryRequirement, LibraryActionKindExt, CommittedLibraryAction};

pub(crate) fn explorer_facts(
    state: &State, catalog: &Catalog, subject: ObjectRef,
) -> Result<(SeatId, bool, bool), EventError>  {
    np_rules_events_departures::events::library_results::explorer_facts(&super::host_zones::RuntimeEventsZonesHost, state, catalog, subject)
}
pub fn publish_library_result(
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError>  {
    np_rules_events_departures::events::library_results::publish_library_result(&super::host_zones::RuntimeEventsZonesHost, state, catalog, result)
}
pub fn move_zone_search_result(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: EntryRequirement,
) -> Result<ZoneArrival, EventError>  {
    np_rules_events_departures::events::library_results::move_zone_search_result(&super::host_zones::RuntimeEventsZonesHost, state, catalog, proposal, entry)
}
