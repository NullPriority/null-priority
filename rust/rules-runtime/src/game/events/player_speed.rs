//! Thin shim forwarding to np_rules_events_domains::player_speed.

use crate::game::wire::Error;
use super::{
    EventError, EventId,
};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};

pub use np_rules_events_domains::player_speed::is_inherent_program;
pub use np_rules_events_domains::player_speed::is_inherent_trigger;
pub use np_rules_events_domains::player_speed::validate_trigger;
pub use np_rules_events_domains::player_speed::start;
pub use np_rules_events_domains::player_speed::resolve_increase;
pub use np_rules_events_domains::player_speed::validate_designations;

pub fn discover_increase(state: &mut State, catalog: &Catalog, loser: SeatId, loss: EventId) -> Result<(), EventError> {
    np_rules_events_domains::player_speed::discover_increase(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, loser, loss)
}
pub fn validate_stack(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    np_rules_events_domains::player_speed::validate_stack(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry)
}
