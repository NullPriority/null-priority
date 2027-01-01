//! Retirement and duration work for a player who has left the game.

use super::{SchedulerEvent, TurnEntryId, invalid_state, live, turn};
use crate::game::events::{self, EventId, EventKind};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

/// Proof of a missing turn boundary for an actually departed player. This
/// does not represent a begun turn or grant priority.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DepartedTurnBoundary {
    owner: SeatId,
    turn_sequence: u64,
    event: EventId,
    extra: Option<TurnEntryId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TurnDeparture {
    RetainedForExpiry,
    Retired {
        extra: Vec<TurnEntryId>,
        skip: Option<u64>,
    },
}

impl DepartedTurnBoundary {
    pub fn owner(self) -> SeatId {
        self.owner
    }

    pub fn turn_sequence(self) -> u64 {
        self.turn_sequence
    }

    pub fn event(self) -> EventId {
        self.event
    }

    pub fn extra(self) -> Option<TurnEntryId> {
        self.extra
    }

    /// An expiry consumer must act at the recorded visit, while its owner is
    /// absent and before the physical successor begins its turn.
    pub fn validate(self, state: &State) -> Result<(), Error> {
        state.player(self.owner)?;
        let event = events::event_at(state, self.event)
            .ok_or_else(|| invalid_state("Departed turn visit is absent"))?;
        let EventKind::Scheduler(SchedulerEvent::DepartedTurnVisited {
            owner,
            turn: sequence,
            extra,
            next_normal,
            skipped: None,
        }) = &event.kind else {
            return Err(invalid_state("Departed turn visit was not eligible for expiry"));
        };
        if live(state, self.owner)
            || turn(state).number != self.turn_sequence
            || (*owner, *sequence, *extra) != (self.owner, self.turn_sequence, self.extra)
        {
            return Err(invalid_state("Departed turn visit changed its owner or actual boundary"));
        }
        match (self.extra, *next_normal, event.cause) {
            (Some(id @ TurnEntryId::Extra(_)), None, Some(cause))
                if matches!(
                    events::event_at(state, cause).map(|event| &event.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnDeparted { entry }))
                        if entry.id == id && entry.player == self.owner
                ) => Ok(()),
            (None, Some(next), None) if live(state, next) => Ok(()),
            _ => Err(invalid_state("Departed turn expiry changed its rotation or captured extra turn")),
        }
    }
}

pub(super) fn retire_on_elimination(
    state: &mut State,
    owner: SeatId,
    elimination: EventId,
) -> Result<(), Error> {
    let Some(agenda) = &mut state.scheduler.turn_agenda else {
        return Ok(());
    };
    if agenda.has_owner_grants(owner) {
        return Err(unavailable());
    }
    let disposition = TurnDeparture::Retired { extra: Vec::new(), skip: None };
    events::emit_caused(
        state,
        elimination,
        EventKind::Scheduler(SchedulerEvent::TurnDepartureReconciled { owner, disposition }),
    )?;
    Ok(())
}

pub(super) fn visit(
    state: &mut State,
    owner: SeatId,
    extra: Option<(TurnEntryId, EventId)>,
    next_normal: Option<SeatId>,
) -> Result<(), Error> {
    if live(state, owner) || extra.is_some() == next_normal.is_some() {
        return Err(invalid_state(
            "Duration work requires an exact departed turn boundary",
        ));
    }
    if extra.is_some() || !crate::game::layers::has_dungeon_turn_change(state, owner)
        || state.scheduler.turn_agenda.as_ref().is_none_or(|agenda| agenda.has_owner_grants(owner))
    {
        return Err(unavailable());
    }
    let turn_sequence = turn(state).number;
    let event = events::emit(
        state,
        EventKind::Scheduler(SchedulerEvent::DepartedTurnVisited {
            owner, turn: turn_sequence, extra: None, next_normal, skipped: None,
        }),
    )?;
    DepartedTurnBoundary { owner, turn_sequence, event, extra: None }.validate(state)?;
    crate::game::layers::expire_dungeon_turn_changes(state, owner);
    Ok(())
}

fn unavailable() -> Error {
    Error::unsupported(
        "turn.departed.expiry",
        "scheduler",
        "The missing turn requires its authoritative owner-specific expiry checks",
    )
}

pub fn has_departed_turn_visit_after(state: &State, owner: SeatId, after: EventId) -> bool {
    events::events_after(state, after).iter().any(|event| {
        matches!(
            event.kind,
            EventKind::Scheduler(SchedulerEvent::DepartedTurnVisited {
                owner: seat,
                skipped: None,
                ..
            }) if seat == owner
        )
    })
}

/// Read the scheduler's actual physical traversal. Only missing seats crossed
/// before the selected ordinary boundary can have next-turn work due here.
pub(super) fn missing_before_normal(
    directed: impl IntoIterator<Item = SeatId>,
    normal: SeatId,
    is_live: impl Fn(SeatId) -> bool,
) -> Result<Vec<SeatId>, Error> {
    let mut missing = Vec::new();
    for seat in directed {
        if is_live(seat) {
            return if seat == normal {
                Ok(missing)
            } else {
                Err(invalid_state(
                    "Normal rotation skipped a living participant",
                ))
            };
        }
        missing.push(seat);
    }
    Err(invalid_state("Normal rotation has no live boundary"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_boundaries_follow_direction_and_stop_at_the_next_live_seat() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let active = |seat| seat != b;
        assert_eq!(
            [b],
            missing_before_normal([b, c, d, a], c, active)
                .unwrap()
                .as_slice()
        );
        assert!(
            missing_before_normal([d, c, b, a], d, active)
                .unwrap()
                .is_empty()
        );
        assert!(missing_before_normal([d, c, b, a], c, active).is_err());
        assert_eq!(
            [b],
            missing_before_normal([b, a, d, c], a, active)
                .unwrap()
                .as_slice()
        );
    }
}
