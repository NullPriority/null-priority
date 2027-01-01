//! Resolve only the confirmed private hand entry and its committed arrival.

use super::{
    CardType, Catalog, Error, LibraryCardFilter, SeatId, StackEntry, State, Zone, effect_error,
    invalid_state,
};
use crate::game::events;

pub(super) fn land_count_bounded_permanent_filter(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<LibraryCardFilter, Error> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut maximum = 0u32;
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if read
            .current(card.reference())?
            .is_some_and(|facts| facts.controller == controller && facts.has_type(CardType::Land))
        {
            maximum = maximum
                .checked_add(1)
                .ok_or_else(|| invalid_state("land count overflow"))?;
        }
    }
    Ok(LibraryCardFilter {
        types_any: vec![
            CardType::Artifact,
            CardType::Battle,
            CardType::Creature,
            CardType::Enchantment,
            CardType::Land,
            CardType::Planeswalker,
        ],
        mana_value: Some(
            crate::game::artifacts::object_predicate::ManaValueFilter::AtMost(maximum),
        ),
        ..Default::default()
    })
}

pub(super) fn apply_put_land_life(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    subtype: &str,
    amount: u32,
    arrivals: &[events::ZoneArrival],
) -> Result<(), Error> {
    if let [arrival] = arrivals
        && arrival.departure.origin == Zone::Hand
        && arrival.destination == Zone::Battlefield
        && crate::game::layers::current_characteristics(state, catalog, arrival.object)?
            .is_some_and(|facts| {
                facts
                    .subtypes
                    .iter()
                    .any(|item| item.eq_ignore_ascii_case(subtype))
            })
    {
        let source = crate::game::effects::bindings::source_facts(state, catalog, entry)?;
        events::apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed {
                    seat: actor,
                    amount,
                },
                source,
                cause: Some(arrival.event),
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}
