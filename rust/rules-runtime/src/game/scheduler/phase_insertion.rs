//! The bounded postcombat beginning insertion. It returns to the existing
//! step driver and never creates a new turn or a new priority engine.

use super::{SchedulerEvent, StackEntry, Step, TurnGrantSource, turn};
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::events::{self, EventId, EventKind};
use crate::game::state::{SeatId, State};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseBoundary {
    pub actor: SeatId,
    pub turn: u64,
    pub occurrence: u64,
    pub step_event: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BeginningGrant {
    pub source: TurnGrantSource,
    pub scheduled: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BeginningInsertions {
    after_main: PhaseBoundary,
    pending: Vec<BeginningGrant>,
    active: Option<BeginningGrant>,
    last_boundary: u64,
}

impl BeginningInsertions {
    pub(crate) fn after_postcombat_main(boundary: PhaseBoundary) -> Self {
        Self {
            after_main: boundary,
            pending: Vec::new(),
            active: None,
            last_boundary: 0,
        }
    }

    /// The caller independently proves this resolving operation and the
    /// actual emitted scheduling event before adding its grant.
    pub(crate) fn queue(
        &mut self,
        at: PhaseBoundary,
        step: Step,
        grant: BeginningGrant,
    ) -> Result<(), Error> {
        if step != Step::PostcombatMain
            || at != self.after_main
            || self.last_boundary != 0
            || grant.scheduled.0 == 0
            || self
                .pending
                .last()
                .is_some_and(|prior| prior.scheduled >= grant.scheduled)
        {
            return Err(invalid(
                "Beginning grant is outside its authored main phase",
            ));
        }
        self.pending.push(grant);
        Ok(())
    }

    /// Consume only after the complete current priority round and mandatory
    /// work, in the ordinary scheduler's `advance_step` path.
    pub(crate) fn after_step(
        &mut self,
        at: PhaseBoundary,
        step: Step,
    ) -> Result<Option<Step>, Error> {
        if at.actor != self.after_main.actor || at.turn != self.after_main.turn {
            return Err(invalid("Beginning insertion moved to another turn"));
        }
        if step == Step::PostcombatMain && at == self.after_main && self.last_boundary == 0 {
            if self.pending.is_empty() {
                return Ok(None);
            }
        } else if step == Step::Draw && self.active.is_some() && at.occurrence > self.last_boundary
        {
            // Finishing a real inserted draw closes only that insertion.
        } else {
            return Ok(None);
        }
        self.last_boundary = at.occurrence;
        self.active = self.pending.pop();
        Ok(Some(if self.active.is_some() {
            Step::Untap
        } else {
            Step::End
        }))
    }

    pub(crate) fn in_inserted_beginning(&self) -> bool {
        self.active.is_some()
    }
}

pub(crate) fn schedule_additional_beginning(
    _catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    super::turn::resolving_turn_source(state, entry, path)?;
    Err(Error::unsupported(
        "turn.phase.additional_beginning",
        "scheduler",
        "An inserted beginning requires an admitted beneficiary at the actual postcombat main occurrence",
    ))
}

pub(crate) fn in_inserted_beginning(state: &State) -> bool {
    state
        .scheduler
        .beginning_phases
        .as_ref()
        .is_some_and(BeginningInsertions::in_inserted_beginning)
}

pub(super) fn advance_inserted_beginning(
    state: &mut State,
    from: Step,
) -> Result<Option<Step>, Error> {
    if state.scheduler.beginning_phases.is_none()
        || !matches!(from, Step::PostcombatMain | Step::Draw)
    {
        return Ok(None);
    }
    let boundary = current_boundary(state)?;
    let agenda = state
        .scheduler
        .beginning_phases
        .as_mut()
        .ok_or_else(|| invalid("Beginning agenda disappeared"))?;
    let Some(next) = agenda.after_step(boundary, from)? else {
        return Ok(None);
    };
    let active_grant = agenda.active.as_ref().map(|grant| grant.scheduled);
    events::emit_caused(
        state,
        boundary.step_event,
        EventKind::Scheduler(SchedulerEvent::BeginningPhaseAdvanced {
            boundary,
            from,
            next,
            active_grant,
        }),
    )?;
    if active_grant.is_none() {
        state.scheduler.beginning_phases = None;
    }
    Ok(Some(next))
}

fn current_boundary(state: &State) -> Result<PhaseBoundary, Error> {
    let current = turn(state);
    let step = events::journal(state)
        .iter()
        .rev()
        .find(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan { .. })
            )
        })
        .filter(|row| {
            matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active, step })
            if (active, step) == (current.active, current.step))
        })
        .ok_or_else(|| invalid("Beginning insertion needs the actual step occurrence"))?;
    Ok(PhaseBoundary {
        actor: current.active,
        turn: current.number,
        occurrence: state.scheduler.step_occurrence,
        step_event: step.id,
    })
}

pub(super) fn validate_restored_beginning(catalog: &Catalog, state: &State) -> Result<(), Error> {
    if catalog.schema_version() < 6 && state.scheduler.beginning_phases.is_none() {
        return Ok(());
    }
    let mut replay = None;
    let mut sources = std::collections::BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::BeginningPhaseScheduled {
                after_main,
                source,
            }) => {
                validate_phase_boundary(state, row.cause, *after_main, Step::PostcombatMain)?;
                if !super::turn_agenda::source_is_well_formed(source)
                    || !sources.insert((source.stack, source.instruction.clone()))
                {
                    return Err(invalid(
                        "Beginning phase duplicated or lost its authored grant",
                    ));
                }
                replay
                    .get_or_insert_with(|| BeginningInsertions::after_postcombat_main(*after_main))
                    .queue(
                        *after_main,
                        Step::PostcombatMain,
                        BeginningGrant {
                            source: source.clone(),
                            scheduled: row.id,
                        },
                    )?;
            }
            EventKind::Scheduler(SchedulerEvent::BeginningPhaseAdvanced {
                boundary,
                from,
                next,
                active_grant,
            }) => {
                validate_phase_boundary(state, row.cause, *boundary, *from)?;
                let agenda = replay
                    .as_mut()
                    .ok_or_else(|| invalid("Beginning phase advanced without an issued grant"))?;
                if agenda.after_step(*boundary, *from)? != Some(*next)
                    || agenda.active.as_ref().map(|grant| grant.scheduled) != *active_grant
                {
                    return Err(invalid("Beginning phase changed its next boundary"));
                }
                if active_grant.is_none() {
                    replay = None;
                }
            }
            _ => {}
        }
    }
    if catalog.schema_version() < 6
        || replay != state.scheduler.beginning_phases
        || replay.as_ref().is_some_and(|agenda| {
            agenda.after_main.actor != turn(state).active
                || agenda.after_main.turn != turn(state).number
        })
    {
        return Err(invalid(
            "Saved beginning agenda differs from the committed work",
        ));
    }
    Ok(())
}

fn validate_phase_boundary(
    state: &State,
    cause: Option<EventId>,
    boundary: PhaseBoundary,
    from: Step,
) -> Result<(), Error> {
    if cause != Some(boundary.step_event)
        || boundary.occurrence == 0
        || boundary.turn == 0
        || boundary.occurrence > state.scheduler.step_occurrence
        || boundary.turn > turn(state).number
        || !events::event_time(state, boundary.step_event).is_some_and(|time| {
            (time.turn_sequence, time.active_player, time.step)
                == (boundary.turn, Some(boundary.actor), from)
        })
        || !matches!(events::event_at(state, boundary.step_event).map(|event| &event.kind),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }))
                if (*active, *step) == (boundary.actor, from))
    {
        return Err(invalid(
            "Saved phase insertion lost its actual step occurrence",
        ));
    }
    Ok(())
}

fn invalid(message: &str) -> Error {
    Error::new(ErrorCode::InvalidState, message)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::InstructionPath;
    use crate::game::state::StackId;

    #[test]
    fn two_insertions_keep_real_ordinals_and_the_same_elapsed_turn() {
        let main = PhaseBoundary {
            actor: SeatId(1),
            turn: 4,
            occurrence: 36,
            step_event: EventId(10),
        };
        let mut agenda = BeginningInsertions::after_postcombat_main(main);
        for id in [11, 12] {
            let source = TurnGrantSource {
                stack: StackId(id),
                object: None,
                instruction: InstructionPath::flat(0).unwrap(),
            };
            agenda
                .queue(
                    main,
                    Step::PostcombatMain,
                    BeginningGrant {
                        source,
                        scheduled: EventId(id),
                    },
                )
                .unwrap();
        }
        assert_eq!(
            Some(Step::Untap),
            agenda.after_step(main, Step::PostcombatMain).unwrap()
        );
        assert!(agenda.in_inserted_beginning());
        assert_eq!(EventId(12), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(None, agenda.after_step(main, Step::PostcombatMain).unwrap());
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 38,
                        ..main
                    },
                    Step::Upkeep
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::Untap),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(EventId(11), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::End),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 42,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert!(!agenda.in_inserted_beginning());
        assert!(
            agenda
                .after_step(
                    PhaseBoundary {
                        turn: 5,
                        occurrence: 43,
                        ..main
                    },
                    Step::Untap
                )
                .is_err()
        );
    }
}
