//! CR 701: an active opponent limit consults actual room entries, even those
//! that occurred before the restriction began. No proposed choice consumes it.

use super::invalid_state;
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, CharacteristicRead};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

pub(crate) fn can_venture(state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|p| p.in_game) {
        return Err(invalid_state("venture needs a live player"));
    }
    let read = CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.controller == actor
            || card.phased_out
            || card.face_down
            || !state.player(card.controller).is_ok_and(|p| p.in_game)
        {
            continue;
        }
        let Some(active) = layers::active_source_abilities(&read, card.reference())? else {
            continue;
        };
        if !active.programs.iter().any(|ability| {
            matches!(ability.kind, AbilityKind::OpponentVentureLimit)
                && layers::component_ability_active(state, card, active.registry_owner, &ability.id)
        }) {
            continue;
        }
        if !events::has_event_time(state) {
            return Err(invalid_state(
                "venture limit requires a timed event journal",
            ));
        }
        for row in events::journal(state).iter().rev() {
            let time = events::event_time(state, row.id)
                .ok_or_else(|| invalid_state("venture limit lost a turn timestamp"))?;
            if time.turn_sequence != state.turn_sequence() {
                break;
            }
            if matches!(&row.kind, EventKind::DungeonEntered { owner, .. } if *owner == actor) {
                return Ok(false);
            }
        }
        return Ok(true);
    }
    Ok(true)
}
