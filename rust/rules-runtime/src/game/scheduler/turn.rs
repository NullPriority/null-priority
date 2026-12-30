use super::{Direction, Step, TurnState};
use crate::game::state::{SeatId, State};

pub fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub fn active_player(state: &State) -> SeatId {
    turn(state).active
}

/// Ordered live seats, starting at the active turn anchor if it still lives.
/// Retaining a departed anchor preserves the physical turn's position.
pub fn apnap_order(state: &State) -> Vec<SeatId> {
    directed_from(state, active_player(state), true)
}

pub(super) fn directed_from(state: &State, anchor: SeatId, include_anchor: bool) -> Vec<SeatId> {
    let players = state.players();
    let Some(start) = players.iter().position(|player| player.id == anchor) else {
        return Vec::new();
    };
    let offset = usize::from(!include_anchor);
    (offset..players.len() + offset)
        .map(|offset| match turn(state).direction {
            Direction::Forward => (start + offset) % players.len(),
            Direction::Reverse => (start + players.len() - offset % players.len()) % players.len(),
        })
        .filter_map(|index| players[index].in_game.then_some(players[index].id))
        .collect()
}

pub(super) fn successor_step(step: Step) -> Option<Step> {
    Some(match step {
        Step::Opening => Step::Untap,
        Step::Untap => Step::Upkeep,
        Step::Upkeep => Step::Draw,
        Step::Draw => Step::PrecombatMain,
        Step::PrecombatMain => Step::BeginningCombat,
        Step::BeginningCombat => Step::DeclareAttackers,
        Step::DeclareAttackers => Step::DeclareBlockers,
        Step::DeclareBlockers => Step::CombatDamage,
        Step::CombatDamage => Step::EndCombat,
        Step::EndCombat => Step::PostcombatMain,
        Step::PostcombatMain => Step::End,
        Step::End => Step::Cleanup,
        Step::Cleanup => return None,
    })
}
