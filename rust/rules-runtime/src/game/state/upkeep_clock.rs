//! Elapsed upkeep boundaries in the same object-control clock domain.

use serde::{Deserialize, Serialize};

use super::{SeatId, State, StateError};
use crate::game::scheduler::{self, Step};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepStamp {
    pub turn_sequence: u64,
    pub step_occurrence: u64,
    pub control_clock: u64,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepBoundary {
    pub current: UpkeepStamp,
    pub previous: Option<UpkeepStamp>,
}

impl State {
    /// Drive from the actual entered upkeep and before its occurrence fires.
    /// The checked boundary reads the existing monotonic object clock.
    pub(crate) fn begin_player_upkeep(
        &mut self,
        seat: SeatId,
        turn_sequence: u64,
        step_occurrence: u64,
    ) -> Result<UpkeepBoundary, StateError> {
        let turn = scheduler::turn(self);
        if turn.active != seat
            || turn.number != turn_sequence
            || turn.step != Step::Upkeep
            || self.scheduler.step_occurrence != step_occurrence
            || !self.player(seat)?.in_game
        {
            return Err(StateError::InvalidMutation(
                "upkeep stamp is outside the actual entered step",
            ));
        }
        let current = UpkeepStamp {
            turn_sequence,
            step_occurrence,
            control_clock: self.timestamp,
        };
        let player = self.player_mut(seat)?;
        let previous = player.upkeep_boundary.map(|boundary| boundary.current);
        if previous.is_some_and(|stamp| {
            stamp.turn_sequence > turn_sequence
                || stamp.step_occurrence >= step_occurrence
                || stamp.control_clock > current.control_clock
        }) {
            return Err(StateError::InvalidMutation(
                "upkeep step was already recorded",
            ));
        }
        let boundary = UpkeepBoundary { current, previous };
        player.upkeep_boundary = Some(boundary);
        Ok(boundary)
    }

    pub(crate) fn previous_player_upkeep(&self, seat: SeatId) -> Option<UpkeepStamp> {
        self.player_upkeep_boundary(seat)?.previous
    }

    pub(crate) fn player_upkeep_boundary(&self, seat: SeatId) -> Option<UpkeepBoundary> {
        self.player(seat).ok()?.upkeep_boundary
    }

    pub(super) fn validate_upkeep_boundaries(&self) -> Result<(), StateError> {
        let current_clock = self.timestamp;
        let occurrence = self.scheduler.step_occurrence;
        let turn_sequence = self.turn_sequence();
        for player in self.players() {
            if let Some(boundary) = player.upkeep_boundary {
                let current = boundary.current;
                if current.turn_sequence == 0
                    || current.turn_sequence > turn_sequence
                    || current.control_clock > current_clock
                    || current.step_occurrence > occurrence
                    || boundary.previous.is_some_and(|previous| {
                        previous.turn_sequence == 0
                            || previous.turn_sequence > current.turn_sequence
                            || previous.step_occurrence >= current.step_occurrence
                            || previous.control_clock > current.control_clock
                    })
                {
                    return Err(StateError::InvalidSnapshot(
                        "upkeep boundary has stale, future or unordered clocks",
                    ));
                }
            }
        }
        Ok(())
    }
}
