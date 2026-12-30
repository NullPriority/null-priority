//! Actual permanent control transitions through the State owner.

use super::history::reserve_event_ids;
use super::library_disclosure::{emit_optional_cause, require_live_seat, require_optional_cause};
use super::{EventError, EventId, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

/// Preserve the physical owner and incarnation. The state transition owns
/// removal from combat, membership and control-acquisition timestamp.
pub fn change_permanent_control(
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
) -> Result<Option<EventId>, EventError> {
    change_permanent_control_caused(state, permanent, controller, None)
}

/// Transfer control of a live battlefield permanent with an optional causal
/// event receipt. Validates the recipient is live and reserves an event ID
/// before mutating state so failures stay atomic.
pub fn change_permanent_control_caused(
    state: &mut State,
    permanent: ObjectRef,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_live_seat(state, controller, "control recipient is not in the game")?;
    require_optional_cause(state, cause, "control change cause is unavailable")?;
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
    reserve_event_ids(state, 1, "event ID exhausted")?;
    state.change_control(permanent, controller)?;
    Ok(Some(emit_optional_cause(
        state,
        cause,
        EventKind::ControlChanged {
            permanent,
            owner,
            previous,
            controller,
        },
    )?))
}
