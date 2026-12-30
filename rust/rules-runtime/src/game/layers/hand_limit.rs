//! Derive the active player's cleanup hand limit from live rule sources.

use super::definition;
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum HandLimit {
    Limited(usize),
    Unlimited,
}

pub(crate) fn hand_limit(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<HandLimit, Error> {
    let baseline = state.player(seat)?.max_hand_size;
    for card in state
        .battlefield()
        .filter(|card| card.controller == seat && !card.face_down && !card.phased_out)
    {
        if definition(catalog, card)?
            .abilities
            .iter()
            .any(|ability| matches!(ability.kind, AbilityKind::UnlimitedHandSize))
        {
            return Ok(HandLimit::Unlimited);
        }
    }
    Ok(HandLimit::Limited(baseline))
}
