//! Elapsed upkeep boundaries in the same object-control clock domain.

use serde::{Deserialize, Serialize};

use super::{Player, SeatId, State, StateError};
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    imported_previous_control_clock: Option<u64>,
}

impl UpkeepBoundary {
    pub fn previous_control_clock(self) -> Option<u64> {
        self.previous
            .map(|stamp| stamp.control_clock)
            .or(self.imported_previous_control_clock)
    }
}

impl Player {
    pub fn last_upkeep_timestamp(&self) -> Option<u64> {
        self.upkeep_boundary
            .map(|boundary| boundary.current.control_clock)
            .or(self.imported_last_upkeep)
    }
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
        if !self
            .rules_profile()
            .state_modes()
            .control_history
            .records_acquisition_timestamps()
        {
            return Err(StateError::Unsupported(
                "upkeep clock is absent under the historical rules profile",
            ));
        }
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
        let imported_previous_control_clock = player.imported_last_upkeep;
        if previous.is_some_and(|stamp| {
            stamp.turn_sequence > turn_sequence
                || stamp.step_occurrence >= step_occurrence
                || stamp.control_clock > current.control_clock
        }) || imported_previous_control_clock
            .is_some_and(|clock| previous.is_some() || clock > current.control_clock)
        {
            return Err(StateError::InvalidMutation(
                "upkeep step was already recorded",
            ));
        }
        let boundary = UpkeepBoundary {
            current,
            previous,
            imported_previous_control_clock,
        };
        player.upkeep_boundary = Some(boundary);
        player.imported_last_upkeep = None;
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
            if player.imported_last_upkeep.is_some_and(|clock| {
                !self.isolated_import_aliases
                    || player.upkeep_boundary.is_some()
                    || clock > current_clock
                    || (clock > 0 && player.turns_begun == 0)
            }) {
                return Err(StateError::InvalidSnapshot("invalid imported upkeep clock"));
            }
            if let Some(boundary) = player.upkeep_boundary {
                let current = boundary.current;
                if current.turn_sequence == 0
                    || current.turn_sequence > turn_sequence
                    || current.control_clock > current_clock
                    || current.step_occurrence > occurrence
                    || boundary
                        .imported_previous_control_clock
                        .is_some_and(|clock| {
                            !self.isolated_import_aliases
                                || boundary.previous.is_some()
                                || clock > current.control_clock
                        })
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
