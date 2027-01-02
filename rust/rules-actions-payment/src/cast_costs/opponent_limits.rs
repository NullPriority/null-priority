//! Opponent thresholds keep each opponent's public count independent.
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;
use crate::host::ActionsPaymentHost;
use std::collections::BTreeMap;

pub fn land_threshold(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    minimum: Option<u16>,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    let mut counts = BTreeMap::<SeatId, u16>::new();
    for object in state
        .battlefield()
        .filter(|card| !card.phased_out && card.controller != actor)
    {
        let Some(facts) = frame.current(object.reference())? else {
            continue;
        };
        if facts.has_type(CardType::Land) && (minimum.is_some() || facts.basic) {
            let total = counts.entry(facts.controller).or_default();
            *total = total.saturating_add(1);
        }
    }
    Ok(state
        .live_seats()
        .filter(|&seat| seat != actor)
        .any(|seat| {
            let count = counts.get(&seat).copied().unwrap_or(0);
            minimum.map_or(count == 0, |minimum| count >= minimum)
        }))
}
