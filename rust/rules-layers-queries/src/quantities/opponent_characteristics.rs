//! Live opponent values used by characteristic-defining abilities.
#[allow(unused_imports)]
use crate::host::prelude::*;

use np_rules_state_data::artifacts::{Catalog, quantity::OpponentCharacteristicMetric};
use crate::{LayersQueriesHost, MatchContext};
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};

pub(super) fn read(queries: &dyn LayersQueriesHost, host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    context: MatchContext,
    metric: OpponentCharacteristicMetric,
) -> Result<Option<i64>, Error> {
    let controller = context.controller;
    if !state.player(controller)?.in_game {
        return Ok(None);
    }
    let opponents = state
        .players()
        .iter()
        .filter(|player| player.in_game && player.id != controller);
    let value = match metric {
        OpponentCharacteristicMetric::LargestHand => {
            let largest = opponents
                .map(|player| state.objects_in(player.id, Zone::Hand).len())
                .max()
                .unwrap_or(0);
            i64::try_from(largest)
                .map_err(|_| Error::new(ErrorCode::InvalidState, "hand size overflow"))?
        }
        OpponentCharacteristicMetric::HalfHighestLifeRoundedUp => opponents
            .map(|player| half_rounded_up(i64::from(player.life)))
            .max()
            .unwrap_or(0),
        OpponentCharacteristicMetric::PermanentsOfSourceChosenColor => {
            let Some(color) = context.source.and_then(|source| state.chosen_color(source)) else {
                return Ok(Some(0));
            };
            let mut count = 0;
            for card in state.battlefield().filter(|card| {
                !card.phased_out
                    && card.controller != controller
                    && state
                        .player(card.controller)
                        .is_ok_and(|player| player.in_game)
            }) {
                // Colors are settled before base P/T is defined. A complete
                // characteristic read here could recurse through this CDA.
                if queries.early_facts(host, state, catalog, card)?.colors.contains(&color) {
                    count += 1;
                }
            }
            count
        }
    };
    Ok(Some(value))
}

fn half_rounded_up(value: i64) -> i64 {
    value.div_euclid(2) + value.rem_euclid(2)
}

#[cfg(test)]
mod tests {
    use super::half_rounded_up;
    #[test]
    fn highest_opponent_life_halving_rounds_up_even_below_zero() {
        for (life, half) in [
            (-5, -2),
            (-4, -2),
            (-1, 0),
            (0, 0),
            (1, 1),
            (41, 21),
            (42, 21),
        ] {
            assert_eq!(half_rounded_up(life), half);
        }
    }
}
