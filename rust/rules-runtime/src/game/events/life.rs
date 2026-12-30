use super::occurrences::discover_life;
use super::{DamageSource, EventError, EventId, EventKind, emit, emit_caused};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::state::{SeatId, State};

/// Apply a fixed life gain once and publish the actual positive result.
pub fn apply_life_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let delta =
        i32::try_from(amount).map_err(|_| EventError::Invalid("life gain amount overflow"))?;
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("life gain recipient has departed"));
    }
    state.add_life(seat, delta)?;
    publish_gain(state, catalog, seat, amount, source, None)
}

pub(super) fn publish_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let kind = EventKind::LifeGained {
        seat,
        amount,
        source,
    };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
    discover_life(state, catalog, event, seat, LifeDirection::Gain)?;
    Ok(())
}

pub(super) fn publish_loss(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: DamageSource,
    cause: EventId,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let event = emit_caused(
        state,
        cause,
        EventKind::LifeLost {
            seat,
            amount,
            source,
        },
    )?;
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(())
}
