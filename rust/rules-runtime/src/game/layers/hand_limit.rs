//! Derive the active player's cleanup hand limit from live rule sources.

use super::facts::{CharacteristicRead, active_source_abilities};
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
    let read = CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| card.controller == seat) {
        if active_source_abilities(&read, card.reference())?.is_some_and(|active| {
            active
                .programs
                .iter()
                .any(|ability| matches!(ability.kind, AbilityKind::UnlimitedHandSize))
        }) {
            return Ok(HandLimit::Unlimited);
        }
    }
    Ok(HandLimit::Limited(baseline))
}
