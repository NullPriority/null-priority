//! Remaining combat damage for visible battlefield commanders. Do not
//! expose designation identifiers, historical private zones or a deck list.
#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

use super::{Action, Observation, State, Viewer};
use crate::host::ViewHost;

pub fn populate(host: &dyn ViewHost, state: &State, view: &mut Observation, equipment: bool) {
    let Some(decision) = &view.decision else {
        return;
    };
    let seat = decision.actor;
    let threshold = state.config().commander_damage_to_lose;
    if view.viewer != Viewer::Seat(seat) || threshold == 0 {
        return;
    }
    let attacking = decision
        .offers
        .iter()
        .any(|o| o.action == Action::DeclareAttackers)
        || (equipment
            && view.turn.active == seat
            && view.stack.is_empty()
            && view.turn.step == np_rules_state_data::scheduler::Step::PrecombatMain
            && decision
                .offers
                .iter()
                .any(|o| view.equipment_advice(o.id).is_some()));
    let blocking = decision
        .offers
        .iter()
        .any(|o| o.action == Action::DeclareBlockers);
    if !attacking && !blocking {
        return;
    }
    for card in view.players.iter().flat_map(|p| &p.battlefield) {
        if card.face_down || card.phased_out || card.definition.is_none() {
            continue;
        }
        if !(attacking && card.controller == seat
            || blocking
                && view.attacks.iter().any(|a| {
                    a.attacker == card.reference && a.defender == seat && a.permanent.is_none()
                }))
        {
            continue;
        }
        let Some(id) = state.object(card.reference).ok().and_then(|c| c.commander) else {
            continue;
        };
        for target in state
            .players
            .iter()
            .filter(|p| p.in_game && ((attacking && p.id != seat) || (blocking && p.id == seat)))
        {
            // Follow the pinned SBA identity mode. Do not collapse two physical
            // commanders with the same printed name in designation mode.
            let dealt = if host.uses_commander_designation(state) {
                target.commander_damage.get(&id).copied().unwrap_or(0)
            } else {
                let Some(def) = host.commander_definition(state, id) else {
                    continue;
                };
                target
                    .commander_damage
                    .iter()
                    .filter(|(other, _)| host.commander_definition(state, **other).as_ref() == Some(&def))
                    .fold(0u32, |sum, (_, value)| sum.saturating_add(*value))
            };
            view.commander_remaining
                .insert((card.reference, target.id), threshold.saturating_sub(dealt));
        }
    }
}
