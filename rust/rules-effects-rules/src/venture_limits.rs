//! CR 701: an active opponent limit consults actual room entries, even those
//! that occurred before the restriction began. No proposed choice consumes it.

use crate::event_reads;
use crate::host::EffectsRulesHost;
use crate::invalid_state;
use np_card_program::artifacts::AbilityKind;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::EventKind;
use np_rules_state_data::state::{SeatId, State};
use np_rules_state_data::wire::Error;

pub fn can_venture(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|p| p.in_game) {
        return Err(invalid_state("venture needs a live player"));
    }
    for card in state.battlefield() {
        if card.controller == actor
            || card.phased_out
            || card.face_down
            || !state.player(card.controller).is_ok_and(|p| p.in_game)
        {
            continue;
        }
        let Some(active) = host.active_source_abilities(state, catalog, card.reference())? else {
            continue;
        };
        if !active.programs.iter().any(|ability| {
            matches!(ability.kind, AbilityKind::OpponentVentureLimit)
                && host.component_ability_active(state, card, active.registry_owner, &ability.id)
        }) {
            continue;
        }
        if !event_reads::has_event_time(state) {
            return Err(invalid_state(
                "venture limit requires a timed event journal",
            ));
        }
        for row in event_reads::journal(state).iter().rev() {
            let time = event_reads::event_time(state, row.id)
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
