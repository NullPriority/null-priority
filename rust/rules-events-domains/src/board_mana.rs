//! Amounts backed by the producing player's public board facts.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::activation::BoardManaAmount;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;
use crate::host::EventsDomainsHost;

pub fn public_board_amount(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    rule: &BoardManaAmount,
) -> Result<u32, Error> {
    Ok(match rule {
        BoardManaAmount::LargestCreatureTypeGroup => {
            host.controller_largest_creature_type_group(state, catalog, actor)?
        }
        BoardManaAmount::CompletedDungeon => {
            if state
                .dungeon_journey(actor)
                .is_some_and(|journey| journey.has_completed_any())
            {
                6
            } else {
                2
            }
        }
        BoardManaAmount::HoldsInitiative => {
            if state.initiative() == Some(actor) {
                2
            } else {
                1
            }
        }
        BoardManaAmount::ControlsNamedCreatures(names) => {
            if controls_named_creatures(state, catalog, host, actor, names)? {
                3
            } else {
                1
            }
        }
    })
}

fn controls_named_creatures(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    names: &[String; 2],
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    let mut present = [false; 2];
    for object in state.battlefield().filter(|card| !card.phased_out) {
        if let Some(facts) = frame.current(object.reference())?
            && facts.controller == actor
            && facts.has_type(CardType::Creature)
        {
            for (found, name) in present.iter_mut().zip(names) {
                *found |= facts.name.eq_ignore_ascii_case(name);
            }
            if present == [true; 2] {
                return Ok(true);
            }
        }
    }
    Ok(false)
}
