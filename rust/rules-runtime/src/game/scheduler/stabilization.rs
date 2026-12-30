use super::execution::Work;
use super::turn::directed_from;
use super::types::{AfterChecks, PendingKind};
use super::turn;
use super::{
    SchedulerEvent, StackKind, active_player, apnap_order, invalid_state, live, record, stack,
};
use crate::game::artifacts::Catalog;
use crate::game::combat;
use crate::game::events::{self, EventKind};
use crate::game::sba::{self, SbaCommit, SbaProgress};
use crate::game::state::{GameResult, SeatId, State, Zone};
use crate::game::wire::Error;

pub(super) fn check_priority(anchor: SeatId) -> Work {
    Work::Check(AfterChecks::Priority { anchor })
}

pub(super) fn check_resolution_priority(state: &State, terminal: events::EventId) -> Work {
    let anchor = active_player(state);
    if state.rules_profile().scheduler_modes().tracks_post_resolution_priority() {
        Work::Check(AfterChecks::ResolutionPriority { anchor, terminal })
    } else {
        check_priority(anchor)
    }
}

pub fn priority_concession_resume_from(state: &State) -> Option<SeatId> {
    let pending = state.scheduler.pending.as_ref()?;
    match pending.kind.after_checks()? {
        AfterChecks::ConcessionPriority { departed, .. } => Some(*departed),
        _ => None,
    }
}

pub fn post_resolution_priority_seat(state: &State) -> Option<SeatId> {
    let pending = state.scheduler.pending.as_ref()?;
    match pending.kind.after_checks()? {
        AfterChecks::ResolutionPriority { anchor, .. } => Some(*anchor),
        _ => None,
    }
}

pub(super) fn validate_priority_fence(state: &State, resume: &AfterChecks) -> Result<(), Error> {
    let modes = state.rules_profile().scheduler_modes();
    let (event, valid) = match *resume {
        AfterChecks::ConcessionPriority { departed, departure } => {
            state.player(departed)?;
            (departure, modes.stabilizes_priority_concessions() && !live(state, departed)
                && matches!(events::event_at(state, departure).map(|event| &event.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }))
                        if departed == *seat))
        }
        AfterChecks::ResolutionPriority { anchor, terminal } => {
            let committed = match events::event_at(state, terminal).map(|event| &event.kind) {
                    Some(EventKind::Scheduler(
                        SchedulerEvent::StackResolved { .. }
                        | SchedulerEvent::StackFizzled { .. }
                        | SchedulerEvent::StackTriggerConditionFailed { .. }
                    )) => true,
                    Some(EventKind::Combat(combat::CombatEvent::DamageCommitted { turn: sequence, .. })) => {
                        *sequence == turn(state).number
                            && combat::damage_stage_facts(state).is_some_and(|facts| facts.receipt == Some(terminal))
                    }
                    _ => false,
            };
            (terminal, modes.tracks_post_resolution_priority()
                && active_player(state) == anchor && committed)
        }
        _ => return Ok(()),
    };
    if !valid || !events::event_time(state, event).is_some_and(|time| {
        time.turn_sequence == turn(state).number
            && time.step_occurrence == state.scheduler.step_occurrence
    }) {
        return Err(invalid_state("Saved priority fence differs from its exact committed boundary"));
    }
    Ok(())
}

pub(super) fn settle(
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
) -> Result<Work, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.settle");
    combat::reconcile_after_departure(catalog, state)?;
    state.reconcile_soulbond(catalog)?;
    let progress = sba::prepare(catalog, state, &apnap_order(state))?;
    continue_sba(catalog, state, resume, progress)
}

pub(super) fn continue_sba(
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
    progress: SbaProgress,
) -> Result<Work, Error> {
    match progress {
        SbaProgress::Stable => Ok(Work::PlaceWaiting {
            resume,
            recheck: false,
        }),
        SbaProgress::Awaiting(continuation) => {
            let actor = sba::choice(&continuation).actor();
            Ok(Work::Issue(
                actor,
                PendingKind::StateBased {
                    continuation,
                    resume,
                },
            ))
        }
        SbaProgress::AwaitingDestruction(continuation) => Ok(Work::Issue(
            sba::destruction_choice(&continuation).actor,
            PendingKind::StateBasedDestruction {
                continuation,
                resume,
            },
        )),
        SbaProgress::Ready(plan) => {
            let committed = sba::commit(catalog, state, plan)?;
            after_commit(catalog, state, resume, committed)
        }
    }
}

pub(super) fn after_commit(
    catalog: &Catalog,
    state: &mut State,
    mut resume: AfterChecks,
    committed: SbaCommit,
) -> Result<Work, Error> {
    // A commander owner may decline. Merely waiting for the answer or
    // retiring its eligibility marker isn't a performed state-based action.
    if committed.performed || !committed.defeated.is_empty() {
        require_cleanup_priority(&mut resume);
    }
    if !committed.defeated.is_empty() && eliminate(catalog, state, &committed.defeated)? {
        return Ok(Work::Done);
    }
    if committed.state_changed || committed.performed || !committed.defeated.is_empty() {
        Ok(Work::Check(resume))
    } else {
        Ok(Work::PlaceWaiting {
            resume,
            recheck: false,
        })
    }
}

pub(super) fn require_cleanup_priority(resume: &mut AfterChecks) {
    if let AfterChecks::Cleanup { force_priority } = resume {
        *force_priority = true;
    }
}

pub(super) fn finish_checks(state: &mut State, resume: AfterChecks) -> Result<Work, Error> {
    let retained = matches!(resume, AfterChecks::RetainedPriority { .. });
    let anchor = match resume {
        AfterChecks::Priority { anchor }
        | AfterChecks::RetainedPriority { anchor }
        | AfterChecks::ResolutionPriority { anchor, .. } => anchor,
        AfterChecks::ConcessionPriority { departed, .. } => departed,
        AfterChecks::Cleanup {
            force_priority: false,
        } if stack(state).is_empty() => {
            return Ok(Work::BeginTurn { fixture: false });
        }
        AfterChecks::Cleanup { .. } => active_player(state),
    };
    let holder = directed_from(state, anchor, true)
        .into_iter()
        .next()
        .ok_or_else(|| invalid_state("No live pilot can receive priority"))?;
    if !retained {
        super::policies::note_new_round(state)?;
    }
    state.scheduler.turn.priority = Some(holder);
    Ok(Work::Priority(holder))
}

pub(super) fn retire_priority(state: &mut State) {
    state.scheduler.turn.priority = None;
    state.scheduler.passes.clear();
}

pub(super) fn eliminate(
    catalog: &Catalog,
    state: &mut State,
    seats: &[SeatId],
) -> Result<bool, Error> {
    let departures = events::capture_elimination_departures(state, catalog, seats)?;
    let actual = state.eliminate_many(seats)?;
    combat::reconcile_after_departure(catalog, state)?;
    let mut prior_stack = std::mem::take(&mut state.scheduler.stack);
    // Rule abilities can retain a departed source while their controller lives.
    // A spell on the stack also needs its physical object to remain.
    prior_stack.retain(|entry| {
        live(state, entry.object.controller)
            && (entry.object.kind != StackKind::Spell
                || entry.object.source.is_some_and(|source| {
                    state
                        .object(source)
                        .is_ok_and(|card| card.zone == Zone::Stack)
                }))
    });
    state.scheduler.stack = prior_stack;
    retire_priority(state);
    let mut eliminated = Vec::with_capacity(seats.len());
    for seat in seats {
        super::policies::retire_native_yield(state, *seat);
        let event = events::emit(
            state,
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: *seat }),
        )?;
        eliminated.push((*seat, event));
        if catalog.schema_version() >= 6 {
            super::departed_turns::retire_on_elimination(state, *seat, event)?;
        }
    }
    events::publish_elimination_departures(state, departures, &actual, &eliminated)?;
    let result = match apnap_order(state).as_slice() {
        [] => GameResult::Draw,
        [winner] => GameResult::Winner(*winner),
        _ => return Ok(false),
    };
    state.set_result(result);
    for seat in apnap_order(state) {
        super::policies::retire_native_yield(state, seat);
    }
    record(state, SchedulerEvent::GameEnded { result })?;
    Ok(true)
}
