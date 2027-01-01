//! Intervening population checks on the source's exact paid or ordinary cast arrival.

use crate::game::artifacts::{CardType, Catalog, ObjectPredicate};
use crate::game::events::{CasterScope, EntryCastPopulation, EventError, EventId};
use crate::game::layers::{self, MatchContext};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

pub(super) fn holds(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    population: &EntryCastPopulation,
) -> Result<bool, EventError> {
    let origin = match population {
        EntryCastPopulation::OtherBattlefieldCreatures { .. } => Some(Zone::Hand),
        EntryCastPopulation::ControllerGraveyardSubtypes { .. } => None,
    };
    if !super::source_entry_cast_holds(
        state,
        controller,
        subject,
        event,
        origin,
        CasterScope::Controller,
        None,
        false,
    ) {
        return Ok(false);
    }
    match population {
        EntryCastPopulation::OtherBattlefieldCreatures { minimum } => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..Default::default()
            };
            let context = MatchContext {
                controller,
                source: Some(subject),
            };
            let members = layers::select_battlefield(state, catalog, &predicate, context)
                .map_err(EventError::Dependency)?;
            Ok(members.len() >= *minimum as usize)
        }
        EntryCastPopulation::ControllerGraveyardSubtypes { minimum, subtypes } => {
            let mut count = 0;
            for &object in state.objects_in(controller, Zone::Graveyard) {
                let card = state
                    .card(object)
                    .ok_or(EventError::Invalid("stale graveyard population member"))?;
                if card.owner != controller || card.kind.is_token() {
                    continue;
                }
                if layers::current_characteristics(state, catalog, card.reference())
                    .map_err(EventError::Dependency)?
                    .is_some_and(|facts| {
                        facts
                            .subtypes
                            .iter()
                            .any(|subtype| subtypes.contains(subtype))
                    })
                {
                    count += 1;
                    if count >= *minimum {
                        return Ok(true);
                    }
                }
            }
            Ok(false)
        }
    }
}
