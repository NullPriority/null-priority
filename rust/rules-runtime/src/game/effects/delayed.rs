use crate::game::events::{self, EventError, EventId, EventKind, TriggerSpec};
use crate::game::scheduler::{self, SchedulerEvent, Step};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerId(pub u64);

/// A waiting ability has a stable reference independent of each fired occurrence.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerRef(DelayedTriggerId);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "boundary", rename_all = "snake_case", deny_unknown_fields)]
pub enum DelayClock {
    EndStep { turn: u64 },
    Upkeep { turn: u64, active: SeatId },
}

impl DelayClock {
    fn from_step(turn: u64, active: SeatId, step: Step) -> Option<Self> {
        match step {
            Step::Upkeep => Some(Self::Upkeep { turn, active }),
            Step::End => Some(Self::EndStep { turn }),
            _ => None,
        }
    }

    fn first_turn(self) -> u64 {
        match self {
            Self::EndStep { turn } | Self::Upkeep { turn, .. } => turn,
        }
    }

    fn is_due(self, boundary: Self) -> bool {
        match (self, boundary) {
            (Self::EndStep { turn }, Self::EndStep { turn: actual }) => actual >= turn,
            (
                Self::Upkeep { turn, active },
                Self::Upkeep {
                    turn: actual,
                    active: actual_active,
                },
            ) => active == actual_active && actual >= turn,
            _ => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayRepetition {
    #[default]
    Once,
    EachBoundary,
}

/// Closed registration data for a catalog-bound delayed ability.
pub struct DelayedRegistration {
    pub repetition: DelayRepetition,
    /// Inclusive: the current turn may fire before its cleanup boundary.
    pub expires_turn: Option<u64>,
    pub referred: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
enum DelayStatus {
    Waiting,
    Fired { boundary: EventId },
    Expired { boundary: EventId },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Registration {
    created_turn: u64,
    created_after: EventId,
    expiration: Option<u64>,
    repetition: DelayRepetition,
    referred: Vec<ObjectRef>,
    status: DelayStatus,
    last_fired: Option<EventId>,
}

impl Registration {
    fn is_valid_boundary(&self, id: EventId, last_event: EventId) -> bool {
        id > self.created_after && id <= last_event
    }

    fn anchors_boundary(&self, boundary: EventId) -> bool {
        if boundary <= self.created_after {
            return false;
        }
        match self.repetition {
            DelayRepetition::Once => {
                self.status == DelayStatus::Fired { boundary }
                    && self.last_fired == Some(boundary)
            }
            DelayRepetition::EachBoundary => {
                self.last_fired.is_some_and(|latest| boundary <= latest)
                    && match self.status {
                        DelayStatus::Waiting => true,
                        DelayStatus::Expired { boundary: exp } => boundary < exp,
                        DelayStatus::Fired { .. } => false,
                    }
            }
        }
    }

    fn is_expired(&self, actual: ActualBoundary) -> bool {
        self.expiration.is_some_and(|expires| {
            actual.turn > expires || actual.cleanup && actual.turn == expires
        })
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DelayedTrigger {
    pub(crate) id: DelayedTriggerId,
    pub(crate) clock: DelayClock,
    pub(crate) spec: TriggerSpec,
    pub(crate) cause: EventId,
    // Older native archives represent a one-shot row by its queue membership.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    registration: Option<Registration>,
}

impl DelayedTrigger {
    pub(crate) fn legacy(
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Self {
        Self {
            id,
            clock,
            spec,
            cause,
            registration: None,
        }
    }

    pub(crate) fn registered(
        state: &State,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        registration: DelayedRegistration,
    ) -> Result<Self, EventError> {
        let created_after =
            events::journal(state)
                .last()
                .map(|event| event.id)
                .ok_or(EventError::Invalid(
                    "delay lacks its committed creation event",
                ))?;
        let created_turn = state.turn_sequence();
        if let Some(source) = spec.source {
            let card = state.object(source)?;
            if card.definition != spec.card {
                return Err(EventError::Invalid(
                    "delayed source differs from its registered program",
                ));
            }
        }
        for object in &registration.referred {
            let referred = state.object(*object)?;
            // This registration form publishes its referred identities when
            // the trigger fires. Hidden references need a separate grant.
            if referred.face_down
                || referred.phased_out
                || !matches!(
                    referred.zone,
                    Zone::Battlefield | Zone::Graveyard | Zone::Command | Zone::Stack
                )
            {
                return Err(EventError::Unsupported(
                    "this delayed trigger only registers public referred objects",
                ));
            }
        }
        if let DelayClock::Upkeep { active, .. } = clock {
            state.player(active)?;
        }
        let row = Self {
            id,
            clock,
            spec,
            cause,
            registration: Some(Registration {
                created_turn,
                created_after,
                expiration: registration.expires_turn,
                repetition: registration.repetition,
                referred: registration.referred,
                status: DelayStatus::Waiting,
                last_fired: None,
            }),
        };
        row.validate_receipt(created_after)?;
        Ok(row)
    }

    pub(crate) fn reference(&self) -> DelayedTriggerRef {
        DelayedTriggerRef(self.id)
    }

    pub(crate) fn is_registered(&self) -> bool {
        self.registration.is_some()
    }

    pub(crate) fn referred(&self) -> &[ObjectRef] {
        self.registration
            .as_ref()
            .map_or(&[], |registration| registration.referred.as_slice())
    }

    pub(crate) fn validate_receipt(&self, last_event: EventId) -> Result<(), EventError> {
        if self.id.0 == 0
            || self.spec.card.is_empty()
            || self.spec.ability.is_empty()
            || self.cause.0 == 0
            || self.cause > last_event
        {
            return Err(EventError::Invalid("invalid delayed trigger receipt"));
        }
        let Some(registration) = &self.registration else {
            return Ok(());
        };
        if registration.created_turn == 0
            || self.clock.first_turn() < registration.created_turn
            || registration.created_after < self.cause
            || registration.created_after > last_event
            || registration
                .expiration
                .is_some_and(|turn| turn < self.clock.first_turn())
            || registration.referred.iter().collect::<BTreeSet<_>>().len()
                != registration.referred.len()
            || registration
                .last_fired
                .is_some_and(|id| !registration.is_valid_boundary(id, last_event))
        {
            return Err(EventError::Invalid("invalid delayed trigger registration"));
        }
        match registration.status {
            DelayStatus::Waiting => {
                if registration.repetition == DelayRepetition::Once
                    && registration.last_fired.is_some()
                {
                    return Err(EventError::Invalid(
                        "consumed one-shot delay remains active",
                    ));
                }
            }
            DelayStatus::Fired { boundary } => {
                if registration.repetition != DelayRepetition::Once
                    || registration.last_fired != Some(boundary)
                    || !registration.is_valid_boundary(boundary, last_event)
                {
                    return Err(EventError::Invalid("invalid one-shot delay conclusion"));
                }
            }
            DelayStatus::Expired { boundary } => {
                if !registration.is_valid_boundary(boundary, last_event)
                    || registration
                        .last_fired
                        .is_some_and(|prior| prior >= boundary)
                {
                    return Err(EventError::Invalid("invalid delay expiration boundary"));
                }
            }
        }
        Ok(())
    }

    pub(crate) fn proves_firing(
        &self,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool {
        let Some(registration) = &self.registration else {
            return false;
        };
        if !registration.anchors_boundary(boundary) || !self.clock.is_due(clock) {
            return false;
        }
        let Some(time) = events::event_time(state, boundary) else {
            return false;
        };
        if time.turn_sequence != clock.first_turn()
            || registration
                .expiration
                .is_some_and(|expiration| expiration < time.turn_sequence)
        {
            return false;
        }
        let Some(event) = events::event_at(state, boundary) else {
            return false;
        };
        let EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) = &event.kind else {
            return false;
        };
        // V6 time index must match the exact step occurrence and active seat.
        if time.step != *step || time.active_player != Some(*active) {
            return false;
        }
        DelayClock::from_step(time.turn_sequence, *active, *step) == Some(clock)
    }
}

/// A legacy call can drive its legacy rows. Current registered rows require
/// the actual occurrence reached by the scheduler.
#[derive(Clone, Copy)]
pub(crate) struct DelayBoundary {
    clock: Option<DelayClock>,
    actual: Option<ActualBoundary>,
}

#[derive(Clone, Copy)]
struct ActualBoundary {
    event: EventId,
    turn: u64,
    cleanup: bool,
}

impl DelayBoundary {
    pub(crate) fn legacy(clock: DelayClock) -> Self {
        Self {
            clock: Some(clock),
            actual: None,
        }
    }

    pub(crate) fn actual(state: &State, event: EventId) -> Result<Self, EventError> {
        let row = events::event_at(state, event)
            .ok_or(EventError::Invalid("delay boundary has not been committed"))?;
        let EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) = &row.kind else {
            return Err(EventError::Invalid("delay boundary requires a step event"));
        };
        let turn = scheduler::turn(state);
        let current = match events::event_time(state, event) {
            Some(time) => {
                time.turn_sequence == turn.number
                    && time.step_occurrence == state.scheduler().step_occurrence
                    && time.step == *step
                    && time.active_player == Some(*active)
            }
            None => events::journal(state)
                .iter()
                .rev()
                .find(|row| {
                    matches!(
                        &row.kind,
                        EventKind::Scheduler(SchedulerEvent::StepBegan { .. })
                    )
                })
                .is_some_and(|current| current.id == event),
        };
        if !current || *active != turn.active || *step != turn.step {
            return Err(EventError::Invalid(
                "delay event is not the current boundary",
            ));
        }
        let clock = DelayClock::from_step(turn.number, *active, *step);
        Ok(Self {
            clock,
            actual: Some(ActualBoundary {
                event,
                turn: turn.number,
                cleanup: *step == Step::Cleanup,
            }),
        })
    }

    pub(crate) fn event(self) -> Option<EventId> {
        self.actual.map(|actual| actual.event)
    }

    pub(crate) fn clock(self) -> Option<DelayClock> {
        self.clock
    }
}

pub(crate) struct DelayCut {
    pub rows: Vec<DelayedTrigger>,
    pub fired: Vec<DelayedTrigger>,
}

/// Plan a whole registration cut before the Event owner reserves IDs or
/// publishes any layer of derived occurrences.
pub(crate) fn prepare_cut(
    state: &State,
    rows: &[DelayedTrigger],
    boundary: DelayBoundary,
) -> Result<DelayCut, EventError> {
    let mut cut = DelayCut {
        rows: Vec::with_capacity(rows.len()),
        fired: Vec::new(),
    };
    for delay in rows {
        let mut updated = delay.clone();
        let due = boundary
            .clock
            .is_some_and(|clock| delay.clock.is_due(clock));
        let controller_active = state.player(delay.spec.controller)?.in_game;
        let Some(registration) = &mut updated.registration else {
            if due {
                if controller_active {
                    cut.fired.push(updated);
                }
            } else {
                cut.rows.push(updated);
            }
            continue;
        };
        if let Some(actual) = boundary.actual
            && registration.status == DelayStatus::Waiting
            && actual.event > registration.created_after
            && registration
                .last_fired
                .is_none_or(|previous| previous < actual.event)
        {
            if !controller_active || registration.is_expired(actual) {
                registration.status = DelayStatus::Expired {
                    boundary: actual.event,
                };
            } else if due {
                registration.last_fired = Some(actual.event);
                if registration.repetition == DelayRepetition::Once {
                    registration.status = DelayStatus::Fired {
                        boundary: actual.event,
                    };
                }
                cut.fired.push(updated.clone());
            }
        }
        cut.rows.push(updated);
    }
    Ok(cut)
}
