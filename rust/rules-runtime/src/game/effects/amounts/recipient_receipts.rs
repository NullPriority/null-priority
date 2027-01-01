//! Resolution amounts over announced targets and authenticated zone receipts.

use super::{
    BTreeSet, CardType, Catalog, Error, QuantityDemand, StackEntry, State, Target, Zone, events,
    invalid_state, layers,
};

pub(super) fn announced_opponents_creature_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<i32, Error> {
    use crate::game::artifacts::TargetRequirement;
    if super::super::single_declared_target_group_len(entry)? != Some(entry.object.targets.len()) {
        return Err(invalid_state(
            "opponent creature count lacks its declared group",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut count = 0i32;
    for target in &entry.object.targets {
        let Target::Player { seat } = *target else {
            return Err(invalid_state(
                "opponent creature count contains a non-player target",
            ));
        };
        if !seen.insert(seat) {
            return Err(invalid_state(
                "opponent creature count repeats a target player",
            ));
        }
        if crate::game::actions::target_is_legal(
            state,
            catalog,
            super::super::bindings::target_context(entry),
            &TargetRequirement::OpponentPlayer,
            target,
        )? {
            let creatures =
                layers::count_controlled_type(state, catalog, seat, CardType::Creature)?;
            count = count
                .checked_add(creatures)
                .ok_or_else(|| invalid_state("opponent creature count overflow"))?;
        }
    }
    Ok(count)
}

pub(super) fn graveyard_target_value(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<i32, Error> {
    let Some(Target::Object { object }) = entry.object.targets.first() else {
        return Err(invalid_state(
            "graveyard target value lacks its announced card",
        ));
    };
    // If a replacement prevented the move, the announced card still has its
    // current graveyard characteristics. Otherwise read the old incarnation.
    if state
        .object(*object)
        .is_ok_and(|card| card.zone == Zone::Graveyard)
    {
        let value = layers::predicates::mana_value_of(state, catalog, *object)?
            .ok_or_else(|| invalid_state("graveyard target has no mana value"))?;
        return i32::try_from(value).map_err(|_| invalid_state("graveyard mana value overflow"));
    }
    let receipt = super::super::bindings::prior_zone_target_in(state, entry, 0, Zone::Graveyard)?;
    let cause = super::super::cause(entry)
        .ok_or_else(|| invalid_state("graveyard value has no resolving cause"))?;
    if !events::event_at(state, receipt.event).is_some_and(|event| event.cause == Some(cause)) {
        return Err(invalid_state(
            "graveyard value belongs to another resolution",
        ));
    }
    receipt
        .quantity(&QuantityDemand::GraveyardTargetManaValue)
        .and_then(|sealed| sealed.value)
        .ok_or_else(|| invalid_state("graveyard target has no authorized retained mana value"))
}
