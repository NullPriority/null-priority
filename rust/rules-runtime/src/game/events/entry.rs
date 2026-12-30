//! Publish the applied quantity of an actual entering counter result.

use super::{EventError, EventId, EventKind, counter_name, emit_caused};
use crate::game::artifacts::CounterKind;
use crate::game::state::{ObjectRef, State};

pub(super) fn record_entry_counters(
    state: &mut State,
    arrived: ObjectRef,
    event: EventId,
    counter: CounterKind,
    amount: u32,
) -> Result<(), EventError> {
    emit_caused(
        state,
        event,
        EventKind::CounterPlaced {
            subject: arrived,
            counter: counter_name(counter).into(),
            amount,
        },
    )?;
    Ok(())
}
