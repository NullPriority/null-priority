//! Match the exact entrant's current or last known permanent types.
#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::*;
use crate::host::EffectsPrivateHost;

pub fn eligible(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let (entrant, arrival_controller) = host.bindings_bound_entry_controller(state, entry)?;
    if arrival_controller != entry.object.controller || seat != entry.object.controller {
        return Err(invalid_state(
            "shared entry return lost its controller receipt",
        ));
    }
    let reference = if let Some(facts) = host.current_characteristics(state, catalog, entrant)? {
        facts.types
    } else {
        let Some(receipt) = host.departure(state, entrant) else {
            return Ok(vec![]);
        };
        let facts = receipt
            .facts
            .effective
            .as_ref()
            .ok_or_else(|| invalid_state("shared entry return lost its departure characteristics"))?;
        facts.types.clone()
    };
    let mut eligible = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| !card.phased_out && card.reference() != entrant)
    {
        let object = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, object)? else {
            continue;
        };
        if facts.controller == seat
            && reference.iter().any(|kind| {
                matches!(
                    kind,
                    CardType::Artifact
                        | CardType::Battle
                        | CardType::Creature
                        | CardType::Enchantment
                        | CardType::Land
                        | CardType::Planeswalker
                ) && facts.has_type(*kind)
            })
        {
            eligible.push(object);
        }
    }
    Ok(eligible)
}
