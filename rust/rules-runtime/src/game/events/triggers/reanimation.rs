//! Thin shim forwarding to `np_rules_events_core::triggers::reanimation`.

use crate::game::artifacts::instruction::{DelayedFixedObjectAction, ReanimateDelayedDeparture};
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::events::host_core::RuntimeEventsCoreHost;
use crate::game::events::{EventError, EventId, ZoneArrival};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State};
use np_rules_state_data::effects::delayed::DelayedTrigger;

pub(crate) use np_rules_events_core::triggers::reanimation::has_leave_to_exile;
pub(super) use np_rules_events_core::triggers::reanimation::{is_receipt, validate_registration};

pub(crate) fn register_departure(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    arrival: &ZoneArrival,
    delay: ReanimateDelayedDeparture,
) -> Result<(), EventError> {
    np_rules_events_core::triggers::reanimation::register_departure(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        entry,
        path,
        arrival,
        delay,
    )
}

pub(super) fn validate_history(
    state: &State,
    catalog: &Catalog,
    delays: &[DelayedTrigger],
) -> Result<(), EventError> {
    np_rules_events_core::triggers::reanimation::validate_history(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        delays,
    )
}

pub(crate) fn bound_departure(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    expected: DelayedFixedObjectAction,
) -> Result<ObjectRef, EventError> {
    np_rules_events_core::triggers::reanimation::bound_departure(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        entry,
        expected,
    )
}
