//! Intervening population checks on the source's exact paid or ordinary cast arrival.

use crate::ext_prelude::*;
use crate::host::MatchContext;
use crate::subscriptions::{CasterScope, EntryCastPopulation};
use crate::{Catalog, EventError, EventId, ObjectRef, SeatId, State, Zone};
use np_card_program::artifacts::{CardType, ObjectPredicate};
use np_rules_state_data::layers::CharacteristicFacts;

pub fn holds(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    population: &EntryCastPopulation,
    source_entry_cast_holds: impl FnOnce(
        &State,
        SeatId,
        ObjectRef,
        EventId,
        Option<Zone>,
        CasterScope,
    ) -> bool,
    select_battlefield: impl FnOnce(
        &State,
        &Catalog,
        &ObjectPredicate,
        MatchContext,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::wire::Error>,
    current_characteristics: impl Fn(
        &State,
        &Catalog,
        ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, np_rules_state_data::wire::Error>,
) -> Result<bool, EventError> {
    let origin = match population {
        EntryCastPopulation::OtherBattlefieldCreatures { .. } => Some(Zone::Hand),
        EntryCastPopulation::ControllerGraveyardSubtypes { .. } => None,
    };
    if !source_entry_cast_holds(
        state,
        controller,
        subject,
        event,
        origin,
        CasterScope::Controller,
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
            let members = select_battlefield(state, catalog, &predicate, context)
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
                if current_characteristics(state, catalog, card.reference())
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
