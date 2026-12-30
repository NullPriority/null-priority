//! Actual permanent control transitions through the State owner.

use super::{EventError, EventId, EventKind, emit};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

/// Preserve the physical owner and incarnation. The state transition owns
/// removal from combat, membership and control-acquisition timestamp.
pub fn change_permanent_control(
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
) -> Result<Option<EventId>, EventError> {
    let card = state.object(permanent)?;
    if card.zone != Zone::Battlefield || card.phased_out {
        return Err(EventError::Invalid(
            "control requires a current battlefield incarnation",
        ));
    }
    let previous = card.controller;
    let owner = card.owner;
    if previous == controller {
        return Ok(None);
    }
    state.change_control(permanent, controller)?;
    Ok(Some(emit(
        state,
        EventKind::ControlChanged {
            permanent,
            owner,
            previous,
            controller,
        },
    )?))
}
