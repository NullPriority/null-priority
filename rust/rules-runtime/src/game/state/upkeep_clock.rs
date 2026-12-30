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

impl UpkeepStamp {
    pub const fn is_ordered_before(self, later: Self) -> bool {
        self.turn_sequence > 0
            && self.turn_sequence <= later.turn_sequence
            && self.step_occurrence < later.step_occurrence
            && self.control_clock <= later.control_clock
    }

    pub fn validate(self) -> Result<(), StateError> {
        if self.turn_sequence == 0 {
            return Err(StateError::InvalidSnapshot(
                "upkeep stamp requires a positive turn sequence",
            ));
        }
        Ok(())
    }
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

    pub fn validate(self) -> Result<(), StateError> {
        self.current.validate()?;
        if let Some(previous) = self.previous {
            previous.validate()?;
            if self.imported_previous_control_clock.is_some()
                || !previous.is_ordered_before(self.current)
            {
                return Err(StateError::InvalidSnapshot(
                    "upkeep boundary has stale, future or unordered clocks",
                ));
            }
        } else if self
            .imported_previous_control_clock
            .is_some_and(|clock| clock > self.current.control_clock)
        {
            return Err(StateError::InvalidSnapshot(
                "upkeep boundary has stale, future or unordered clocks",
            ));
        }
        Ok(())
    }
}

impl Player {
    pub fn last_upkeep_timestamp(&self) -> Option<u64> {
        self.upkeep_boundary
            .map(|boundary| boundary.current.control_clock)
            .or(self.imported_last_upkeep)
    }

    pub fn upkeep_boundary(&self) -> Option<UpkeepBoundary> {
        self.upkeep_boundary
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
        if !self.records_acquisition_timestamps() {
            return Err(StateError::Unsupported(
                "upkeep clock is absent under the historical rules profile",
            ));
        }
        let turn = scheduler::turn(self);
        if turn_sequence == 0
            || turn.active != seat
            || turn.number != turn_sequence
            || turn.step != Step::Upkeep
            || self.scheduler.step_occurrence != step_occurrence
        {
            return Err(StateError::InvalidMutation(
                "upkeep stamp is outside the actual entered step",
            ));
        }
        self.require_live_seat(seat, "upkeep stamp is outside the actual entered step")?;
        let current = UpkeepStamp {
            turn_sequence,
            step_occurrence,
            control_clock: self.timestamp,
        };
        let isolated_import = self.isolated_import_aliases;
        let player = self.player_mut(seat)?;
        let previous = player.upkeep_boundary.map(|boundary| boundary.current);
        let imported_previous_control_clock = player.imported_last_upkeep;
        if previous.is_some_and(|stamp| !stamp.is_ordered_before(current))
            || imported_previous_control_clock.is_some_and(|clock| {
                !isolated_import || previous.is_some() || clock > current.control_clock
            })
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

    pub fn previous_upkeep_control_clock(&self, seat: SeatId) -> Option<u64> {
        self.player_upkeep_boundary(seat)
            .and_then(UpkeepBoundary::previous_control_clock)
    }

    pub fn has_begun_upkeep_this_turn(&self, seat: SeatId) -> bool {
        self.player_upkeep_boundary(seat)
            .is_some_and(|boundary| boundary.current.turn_sequence == self.turn_sequence())
    }

    pub fn upkeep_stamp_for_turn(&self, seat: SeatId, turn_sequence: u64) -> Option<UpkeepStamp> {
        let boundary = self.player_upkeep_boundary(seat)?;
        if boundary.current.turn_sequence == turn_sequence {
            Some(boundary.current)
        } else {
            boundary
                .previous
                .filter(|stamp| stamp.turn_sequence == turn_sequence)
        }
    }

    pub(super) fn validate_upkeep_boundaries(&self) -> Result<(), StateError> {
        let current_clock = self.timestamp;
        let occurrence = self.scheduler.step_occurrence;
        let turn_sequence = self.turn_sequence();
        let records_acquisition = self.records_acquisition_timestamps();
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
                if !records_acquisition {
                    return Err(StateError::InvalidSnapshot(
                        "upkeep boundary is unsupported under the historical rules profile",
                    ));
                }
                let current = boundary.current;
                if current.turn_sequence > turn_sequence
                    || current.control_clock > current_clock
                    || current.step_occurrence > occurrence
                    || boundary.validate().is_err()
                    || boundary
                        .imported_previous_control_clock
                        .is_some_and(|_| !self.isolated_import_aliases)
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::RulesProfile;

    #[test]
    fn upkeep_clock_advances_monotonically_and_round_trips_serde() {
        let mut state = super::super::tests::match_state(1001, 2);
        assert_eq!(
            state.rules_profile(),
            &RulesProfile::default()
        );
        let alice = SeatId(0);
        state.scheduler.turn.active = alice;
        state.scheduler.turn.number = 0;
        state.scheduler.turn.step = Step::Upkeep;
        state.scheduler.step_occurrence = 1;
        assert!(state.begin_player_upkeep(alice, 0, 1).is_err());

        state.scheduler.turn.number = 1;
        state.scheduler.step_occurrence = 2;
        state.timestamp = 5;

        let first = state.begin_player_upkeep(alice, 1, 2).unwrap();
        assert_eq!(first.previous, None);
        assert_eq!(first.current.control_clock, 5);
        assert_eq!(state.player(alice).unwrap().last_upkeep_timestamp(), Some(5));
        assert_eq!(state.player(alice).unwrap().upkeep_boundary(), Some(first));
        assert!(state.has_begun_upkeep_this_turn(alice));
        assert_eq!(state.upkeep_stamp_for_turn(alice, 1), Some(first.current));
        assert_eq!(state.previous_upkeep_control_clock(alice), None);
        assert!(state.begin_player_upkeep(alice, 1, 2).is_err());
        first.validate().unwrap();

        let json = serde_json::to_string(&first).unwrap();
        let round: UpkeepBoundary = serde_json::from_str(&json).unwrap();
        assert_eq!(round, first);

        // Extra upkeep on the same turn with strictly greater step_occurrence is valid.
        state.scheduler.step_occurrence = 4;
        state.timestamp = 7;
        let extra = state.begin_player_upkeep(alice, 1, 4).unwrap();
        assert!(first.current.is_ordered_before(extra.current));
        assert_eq!(extra.previous, Some(first.current));
        assert_eq!(state.previous_upkeep_control_clock(alice), Some(5));
        extra.validate().unwrap();

        state.scheduler.turn.number = 3;
        state.scheduler.step_occurrence = 10;
        state.timestamp = 12;
        let second = state.begin_player_upkeep(alice, 3, 10).unwrap();
        assert_eq!(second.previous, Some(extra.current));
        assert_eq!(second.previous_control_clock(), Some(7));
        assert_eq!(state.previous_player_upkeep(alice), Some(extra.current));
        assert_eq!(state.upkeep_stamp_for_turn(alice, 1), Some(extra.current));
        assert_eq!(state.upkeep_stamp_for_turn(alice, 3), Some(second.current));
        state.validate_upkeep_boundaries().unwrap();
    }
}
