//! Thin shim forwarding to `np_rules_events_core::entry`.

use super::host_core::RuntimeEventsCoreHost;
use super::{EventError, EventId};
use crate::game::artifacts::{Catalog, CounterKind};
use crate::game::state::{ObjectRef, SeatId, State};

pub(super) use np_rules_events_core::entry::record_entry_counters;

#[allow(dead_code)]
pub(super) fn record_entry_counters_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    event: EventId,
    counter: CounterKind,
    amount: u32,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_core::entry::record_entry_counters_with_catalog(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        arrived,
        event,
        counter,
        amount,
    )
}

#[allow(dead_code)]
pub(super) fn apply_intrinsic_entry_counters(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    entry_event: EventId,
    counters: &[(CounterKind, u32)],
) -> Result<Vec<EventId>, EventError> {
    np_rules_events_core::entry::apply_intrinsic_entry_counters(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        arrived,
        entry_event,
        counters,
    )
}

#[allow(dead_code)]
pub(super) fn assign_battle_entry_protector(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    entry_event: EventId,
    protector: SeatId,
) -> Result<(), EventError> {
    np_rules_events_core::entry::assign_battle_entry_protector(
        &RuntimeEventsCoreHost,
        state,
        catalog,
        arrived,
        entry_event,
        protector,
    )
}
