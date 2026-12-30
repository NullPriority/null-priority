//! Compact event-time projection captured at the canonical journal emission.

use super::{Event, EventError, EventId, EventKind};
use crate::game::scheduler::{SchedulerEvent, Step, turn};
use crate::game::state::{SeatId, State};
use serde::{Deserialize, Serialize};

/// A native phase derived only from the authoritative entered Step. This is
/// not the phase of a later observation page or the step's printed label.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventTimePhase {
    Setup,
    Beginning,
    PrecombatMain,
    Combat,
    PostcombatMain,
    Ending,
}

impl EventTimePhase {
    fn for_step(step: Step) -> Self {
        match step {
            Step::Opening => Self::Setup,
            Step::Untap | Step::Upkeep | Step::Draw => Self::Beginning,
            Step::PrecombatMain => Self::PrecombatMain,
            Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat => Self::Combat,
            Step::PostcombatMain => Self::PostcombatMain,
            Step::End | Step::Cleanup => Self::Ending,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventTimeStamp {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub phase: EventTimePhase,
    pub step: Step,
    pub step_occurrence: u64,
}

impl EventTimeStamp {
    fn new(
        revision: u64,
        turn_sequence: u64,
        active_player: Option<SeatId>,
        step: Step,
        step_occurrence: u64,
    ) -> Self {
        Self {
            revision,
            turn_sequence,
            active_player,
            phase: EventTimePhase::for_step(step),
            step,
            step_occurrence,
        }
    }

    pub(super) fn capture(state: &State) -> Self {
        let turn = turn(state);
        Self::new(
            state.revision(),
            turn.number,
            (turn.number != 0).then_some(turn.active),
            turn.step,
            state.scheduler.step_occurrence,
        )
    }

    fn is_valid(self, player_count: usize) -> bool {
        self.phase == EventTimePhase::for_step(self.step)
            && match self.active_player {
                None => self.turn_sequence == 0 && self.phase == EventTimePhase::Setup,
                Some(seat) => self.turn_sequence != 0 && usize::from(seat.0) < player_count,
            }
    }

    fn key(self) -> TimeKey {
        TimeKey {
            revision: self.revision,
            turn_sequence: self.turn_sequence,
            active_player: self.active_player,
            step: self.step,
            step_occurrence: self.step_occurrence,
        }
    }
}

/// Phase is derived from the authoritative native step on read, so a
/// snapshot cannot carry mutually inconsistent phase and step values.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct TimeKey {
    revision: u64,
    turn_sequence: u64,
    active_player: Option<SeatId>,
    step: Step,
    step_occurrence: u64,
}

impl TimeKey {
    fn stamp(self) -> EventTimeStamp {
        EventTimeStamp::new(
            self.revision,
            self.turn_sequence,
            self.active_player,
            self.step,
            self.step_occurrence,
        )
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum EventTimeVersion {
    V1,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct TimeSegment {
    first: EventId,
    time: TimeKey,
}

fn clock_non_decreasing(previous: TimeSegment, next: TimeSegment) -> bool {
    previous.first < next.first
        && previous.time.revision <= next.time.revision
        && previous.time.turn_sequence <= next.time.turn_sequence
        && previous.time.step_occurrence <= next.time.step_occurrence
}

/// One row per changed tuple, rather than one repeated timestamp per event.
/// An absent optional index preserves the previous snapshot and event wire.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EventTimeIndex {
    version: EventTimeVersion,
    segments: Vec<TimeSegment>,
}

impl EventTimeIndex {
    pub(super) fn start() -> Self {
        Self {
            version: EventTimeVersion::V1,
            segments: Vec::new(),
        }
    }

    pub(super) fn append(
        &mut self,
        event: EventId,
        time: EventTimeStamp,
    ) -> Result<(), EventError> {
        if time.phase != EventTimePhase::for_step(time.step) {
            return Err(EventError::Invalid(
                "event time stage is not the authoritative step",
            ));
        }
        let time = time.key();
        let next = TimeSegment { first: event, time };
        if event.0 == 0
            || self
                .segments
                .last()
                .is_some_and(|&prior| !clock_non_decreasing(prior, next))
        {
            return Err(EventError::Invalid(
                "event time regressed before journal append",
            ));
        }
        if self.segments.last().is_none_or(|prior| prior.time != time) {
            self.segments.push(next);
        }
        Ok(())
    }

    fn segment_count_through(&self, event: EventId) -> usize {
        self.segments
            .partition_point(|segment| segment.first <= event)
    }

    /// The caller verifies the actual source row with `events::event_at`.
    /// There is no extrapolation to absent old, future or redacted rows.
    pub(super) fn time(&self, event: EventId) -> Option<EventTimeStamp> {
        self.segment_count_through(event)
            .checked_sub(1)
            .map(|index| self.segments[index].time.stamp())
    }

    /// `tail` is the last retained event after the same journal rollback.
    pub(super) fn truncate_after(&mut self, tail: Option<EventId>) {
        let retained = tail.map_or(0, |tail| self.segment_count_through(tail));
        self.segments.truncate(retained);
    }

    pub(super) fn validate_journal(
        &self,
        rows: &[Event],
        final_step_occurrence: u64,
    ) -> Result<(), EventError> {
        if rows.first().map(|row| row.id) != self.segments.first().map(|segment| segment.first) {
            return Err(EventError::Invalid("event time does not cover the first actual row"));
        }

        let mut segments = self.segments.iter().peekable();
        let mut previous_id: Option<EventId> = None;
        let mut turn = 0_u64;
        let mut active = None;
        let mut step = Step::Opening;
        let mut occurrence = 0_u64;
        let mut stamp: Option<TimeKey> = None;
        for row in rows {
            if previous_id.is_some_and(|prior| prior >= row.id) {
                return Err(EventError::Invalid(
                    "event journal IDs must be strictly increasing",
                ));
            }
            previous_id = Some(row.id);
            if segments.peek().is_some_and(|segment| segment.first == row.id) {
                let next = segments.next().map(|segment| segment.time);
                if let (Some(prev), Some(curr)) = (stamp, next)
                    && prev.revision > curr.revision
                {
                    return Err(EventError::Invalid(
                        "event time revision regressed within journal",
                    ));
                }
                stamp = next;
            }
            match row.kind {
                EventKind::Scheduler(SchedulerEvent::TurnBegan { active: owner, number }) => {
                    if turn.checked_add(1) != Some(number) {
                        return Err(EventError::Invalid("turn receipt is missing its predecessor"));
                    }
                    turn = number;
                    active = Some(owner);
                }
                EventKind::Scheduler(SchedulerEvent::StepBegan { active: owner, step: entered }) => {
                    if active != Some(owner) || entered == Step::Opening {
                        return Err(EventError::Invalid("step receipt has the wrong active turn"));
                    }
                    step = entered;
                    occurrence = occurrence.checked_add(1)
                        .ok_or(EventError::Invalid("step receipt exceeds its occurrence range"))?;
                }
                _ => {}
            }
            if !stamp.is_some_and(|time| {
                (time.turn_sequence, time.active_player, time.step, time.step_occurrence)
                    == (turn, active, step, occurrence)
            }) {
                return Err(EventError::Invalid("event time differs from its actual turn or step"));
            }
        }
        if segments.next().is_some() || occurrence != final_step_occurrence {
            return Err(EventError::Invalid("event time does not reach the current step clock"));
        }
        Ok(())
    }

    /// Return the number of compressed time segments currently retained.
    #[allow(dead_code)]
    pub(super) fn segment_count(&self) -> usize {
        self.segments.len()
    }

    pub(super) fn validate(
        &self,
        real_rows: Option<(EventId, EventId)>,
        revision: u64,
        turn_sequence: u64,
        player_count: usize,
    ) -> Result<(), EventError> {
        for (index, segment) in self.segments.iter().enumerate() {
            if !real_rows
                .is_some_and(|(first, last)| first <= segment.first && segment.first <= last)
                || !segment.time.stamp().is_valid(player_count)
                || segment.time.revision > revision
                || segment.time.turn_sequence > turn_sequence
                || index.checked_sub(1).is_some_and(|offset| {
                    let previous = self.segments[offset];
                    previous.time == segment.time || !clock_non_decreasing(previous, *segment)
                })
            {
                return Err(EventError::Invalid(
                    "event time segment is missing its actual row or clock",
                ));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(revision: u64, turn_sequence: u64, step: Step) -> EventTimeStamp {
        EventTimeStamp {
            step_occurrence: revision,
            revision,
            turn_sequence,
            step,
            active_player: (turn_sequence != 0).then_some(SeatId(1)),
            phase: EventTimePhase::for_step(step),
        }
    }

    #[test]
    fn one_command_can_cross_a_real_step_while_event_time_and_rollback_stay_exact() {
        let mut index = EventTimeIndex::start();
        let opening = at(0, 0, Step::Opening);
        let upkeep = at(1, 1, Step::Upkeep);
        let draw = at(1, 1, Step::Draw);
        index.append(EventId(20), opening).unwrap();
        index.append(EventId(21), opening).unwrap();
        index.append(EventId(22), upkeep).unwrap();
        index.append(EventId(23), draw).unwrap();
        assert_eq!(index.segments.len(), 3);
        assert_eq!(index.time(EventId(19)), None);
        assert_eq!(index.time(EventId(21)), Some(opening));
        assert_eq!(index.time(EventId(22)), Some(upkeep));
        assert_eq!(index.time(EventId(23)), Some(draw));
        index
            .validate(Some((EventId(20), EventId(23))), 1, 1, 2)
            .unwrap();
        assert!(
            index
                .validate(Some((EventId(20), EventId(22))), 1, 1, 2)
                .is_err()
        );

        index.truncate_after(Some(EventId(21)));
        assert_eq!(index.segments.len(), 1);
        let other_branch = at(1, 1, Step::Untap);
        index.append(EventId(22), other_branch).unwrap();
        assert_eq!(index.time(EventId(22)), Some(other_branch));
        assert_eq!(index.time(EventId(21)), Some(opening));
    }

    #[test]
    fn step_occurrence_regression_and_full_truncation_are_enforced() {
        let mut index = EventTimeIndex::start();
        let later = EventTimeStamp {
            revision: 2,
            turn_sequence: 1,
            active_player: Some(SeatId(0)),
            phase: EventTimePhase::Beginning,
            step: Step::Draw,
            step_occurrence: 3,
        };
        let regressed = EventTimeStamp {
            revision: 2,
            turn_sequence: 1,
            active_player: Some(SeatId(0)),
            phase: EventTimePhase::Beginning,
            step: Step::Upkeep,
            step_occurrence: 2,
        };
        index.append(EventId(10), later).unwrap();
        assert!(index.append(EventId(11), regressed).is_err());
        assert_eq!(index.time(EventId(10)), Some(later));
        assert_eq!(index.time(EventId(11)), Some(later));
        index.truncate_after(None);
        assert!(index.segments.is_empty());
        assert_eq!(index.time(EventId(10)), None);
    }

    #[test]
    fn journal_validation_detects_missing_turn_and_step_clock_mismatch() {
        let mut index = EventTimeIndex::start();
        let turn_stamp = EventTimeStamp {
            revision: 1,
            turn_sequence: 1,
            active_player: Some(SeatId(0)),
            phase: EventTimePhase::Setup,
            step: Step::Opening,
            step_occurrence: 0,
        };
        let step_stamp = EventTimeStamp {
            revision: 1,
            turn_sequence: 1,
            active_player: Some(SeatId(0)),
            phase: EventTimePhase::Beginning,
            step: Step::Upkeep,
            step_occurrence: 1,
        };
        index.append(EventId(1), turn_stamp).unwrap();
        index.append(EventId(2), step_stamp).unwrap();
        let rows = [
            Event {
                id: EventId(1),
                cause: None,
                kind: EventKind::Scheduler(SchedulerEvent::TurnBegan {
                    active: SeatId(0),
                    number: 1,
                }),
            },
            Event {
                id: EventId(2),
                cause: Some(EventId(1)),
                kind: EventKind::Scheduler(SchedulerEvent::StepBegan {
                    active: SeatId(0),
                    step: Step::Upkeep,
                }),
            },
        ];
        index.validate_journal(&rows, 1).unwrap();
        assert!(index.validate_journal(&rows, 2).is_err());
        let bad_rows = [rows[1].clone()];
        assert!(index.validate_journal(&bad_rows, 1).is_err());
        let dup_rows = [rows[0].clone(), rows[0].clone()];
        assert!(index.validate_journal(&dup_rows, 0).is_err());
    }
}
