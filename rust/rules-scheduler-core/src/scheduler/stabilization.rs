#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::host::{
    EarthbendReturnOutcome, LinkedReturnOutcome, MatchContext, SbaCommit, SbaProgress,
    SchedulerCoreHost,
};
use super::execution::Work;
use super::types::{AfterChecks, PendingKind};
use super::turn;
use super::{
    SchedulerEvent, StackKind, active_player, apnap_order, invalid_state, live, record, stack,
};
use crate::game::artifacts::{AbilityKind, Catalog};
use np_card_program::event_spec::InterveningCondition;
use crate::game::events::{self, EventKind, TriggerSpec};
use crate::game::state::{GameResult, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub fn check_priority(anchor: SeatId) -> Work {
    Work::Check(AfterChecks::Priority { anchor })
}

pub fn check_resolution_priority(state: &State, terminal: events::EventId) -> Work {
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

pub fn validate_priority_fence(
    host: &dyn SchedulerCoreHost,
    state: &State,
    resume: &AfterChecks,
) -> Result<(), Error> {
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
                    Some(EventKind::Combat(crate::game::combat::CombatEvent::DamageCommitted { turn: sequence, .. })) => {
                        *sequence == turn(state).number
                            && host.combat_damage_stage_facts(state).is_some_and(|facts| facts.receipt == Some(terminal))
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

pub fn settle(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
) -> Result<Work, Error> {
    host.profile_scope("scheduler.settle");
    host.combat_reconcile_after_departure(catalog, state)?;
    host.state_reconcile_soulbond(state, catalog)?;
    match host.effects_reconcile_linked_exile_departures(catalog, state, None)? {
        LinkedReturnOutcome::None | LinkedReturnOutcome::Returned(_) => {}
        LinkedReturnOutcome::Awaiting { .. } => {
            return Err(invalid_state(
                "linked exile departure return requires an awaiting choice before PendingKind::LinkedExileReturn exists",
            ));
        }
    }
    match host.effects_reconcile_earthbend_returns(catalog, state, None)? {
        EarthbendReturnOutcome::None | EarthbendReturnOutcome::Returned(_) => {}
        EarthbendReturnOutcome::Awaiting { .. } => {
            return Err(invalid_state(
                "earthbend return requires an awaiting choice before PendingKind::EarthbendReturn exists",
            ));
        }
    }
    host.effects_reconcile_static_ascend(catalog, state)?;
    let progress = host.sba_prepare(catalog, state, &apnap_order(state))?;
    continue_sba(host, catalog, state, resume, progress)
}

pub fn continue_sba(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    resume: AfterChecks,
    progress: SbaProgress,
) -> Result<Work, Error> {
    match progress {
        SbaProgress::Stable => {
            check_state_triggers(host, catalog, state)?;
            Ok(Work::PlaceWaiting {
                resume,
                recheck: false,
            })
        }
        SbaProgress::Awaiting(continuation) => {
            let actor = host.sba_choice(catalog, state, &continuation)?.actor();
            Ok(Work::Issue(
                actor,
                PendingKind::StateBased {
                    continuation,
                    resume,
                },
            ))
        }
        SbaProgress::AwaitingDestruction(continuation) => Ok(Work::Issue(
            host.sba_destruction_choice(catalog, state, &continuation)?.actor,
            PendingKind::StateBasedDestruction {
                continuation,
                resume,
            },
        )),
        SbaProgress::Ready(plan) => {
            let committed = host.sba_commit(catalog, state, plan)?;
            after_commit(host, catalog, state, resume, committed)
        }
    }
}

pub fn after_commit(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    mut resume: AfterChecks,
    committed: SbaCommit,
) -> Result<Work, Error> {
    if committed.performed || !committed.defeated.is_empty() {
        require_cleanup_priority(&mut resume);
    }
    if !committed.defeated.is_empty() && eliminate(host, catalog, state, &committed.defeated)? {
        return Ok(Work::Done);
    }
    if committed.state_changed || committed.performed || !committed.defeated.is_empty() {
        Ok(Work::Check(resume))
    } else {
        check_state_triggers(host, catalog, state)?;
        Ok(Work::PlaceWaiting {
            resume,
            recheck: false,
        })
    }
}

/// Returns whether a state-triggered instance for `(source, ability_id)` is
/// currently waiting to be placed or already on the stack (CR 603.8).
fn state_trigger_pending(
    host: &dyn SchedulerCoreHost,
    state: &State,
    source: ObjectRef,
    ability_id: &str,
) -> bool {
    state.scheduler.stack.iter().any(|entry| {
        entry.object.source == Some(source)
            && entry.object.program.ability.as_deref() == Some(ability_id)
    }) || host.events_waiting_triggers_for_source(state, source)
        .iter()
        .any(|trigger| trigger.ability == ability_id)
}

pub fn check_state_triggers(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(cause) = events::last_event_id(state) else {
        return Ok(false);
    };
    let mut to_enqueue: Vec<TriggerSpec> = Vec::new();
    for seat in apnap_order(state) {
        for obj_id in state.objects_in(seat, Zone::Battlefield) {
            let Some(card) = state.card(*obj_id) else {
                continue;
            };
            if card.phased_out {
                continue;
            }
            let source = card.reference();
            let controller = card.controller;
            let Some(def) = catalog.card(&card.definition) else {
                continue;
            };
            let ctx = MatchContext {
                controller,
                source: Some(source),
            };
            for ability in &def.abilities {
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                if state_trigger_pending(host, state, source, &ability.id) {
                    continue;
                }
                let mut matched = false;
                for sub in event.subscriptions() {
                    if !host.events_state_condition_holds(state, catalog, sub, ctx)? {
                        continue;
                    }
                    let spec = TriggerSpec {
                        source: Some(source),
                        controller,
                        card: def.id.clone(),
                        ability: ability.id.clone(),
                    };
                    if let Some(inter) = &sub.intervening {
                        match inter {
                            InterveningCondition::Public { condition: inter_cond } => {
                                if !host.layers_public_condition_holds(state, catalog, inter_cond, ctx, None)? {
                                    continue;
                                }
                            }
                            _ => continue,
                        }
                    }
                    matched = true;
                    break;
                }
                if matched {
                    to_enqueue.push(TriggerSpec {
                        source: Some(source),
                        controller,
                        card: def.id.clone(),
                        ability: ability.id.clone(),
                    });
                }
            }
        }
    }
    let mut queued = false;
    for spec in to_enqueue {
        queued |= host.events_enqueue_state_trigger(state, spec, cause)?;
    }
    Ok(queued)
}

pub fn require_cleanup_priority(resume: &mut AfterChecks) {
    if let AfterChecks::Cleanup { force_priority } = resume {
        *force_priority = true;
    }
}

pub fn finish_checks(
    host: &dyn SchedulerCoreHost,
    state: &mut State,
    resume: AfterChecks,
) -> Result<Work, Error> {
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
    let holder = host.flow_turn_directed_from(state, anchor, true)
        .into_iter()
        .next()
        .ok_or_else(|| invalid_state("No live pilot can receive priority"))?;
    if !retained {
        super::policies::note_new_round(state)?;
    }
    state.scheduler.turn.priority = Some(holder);
    Ok(Work::Priority(holder))
}

pub fn retire_priority(state: &mut State) {
    state.scheduler.turn.priority = None;
    state.scheduler.passes.clear();
}

pub fn retain_live_stack(
    state: &State,
    mut prior_stack: Vec<super::StackEntry>,
) -> Vec<super::StackEntry> {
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
    prior_stack
}

pub fn eliminate(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    seats: &[SeatId],
) -> Result<bool, Error> {
    eliminate_caused(host, catalog, state, seats, None)
}

pub fn eliminate_caused(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    seats: &[SeatId],
    cause: Option<events::EventId>,
) -> Result<bool, Error> {
    let artifact_counts = host.effects_capture_departing_artifacts(state, catalog, seats)?;
    host.events_reveal_foretold_cards(state, Some(seats))?;
    host.actions_disguise_reveal_eliminated(state, Some(seats))?;
    let active_before = super::active_player(state);
    let departure_plan = host.events_capture_elimination_departures(state, catalog, seats)?;
    let actual = host.state_eliminate_many(state, seats)?;
    let next_monarch = apnap_order(state).first().copied();
    host.state_monarch_on_elimination(state, seats, next_monarch)?;
    host.combat_reconcile_after_departure(catalog, state)?;
    let prior_stack = std::mem::take(&mut state.scheduler.stack);
    state.scheduler.stack = retain_live_stack(state, prior_stack);
    retire_priority(state);
    let mut eliminated = Vec::with_capacity(seats.len());
    for seat in seats {
        super::policies::retire_native_yield(state, *seat);
        let _ = host.flow_turn_retire_scheduled_cleanups_on_elimination(
            &mut state.scheduler.end_cleanups,
            *seat,
        );
        let kind = EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: *seat });
        let event = match cause {
            Some(parent) => host.events_emit_caused(state, parent, kind)?,
            None => host.events_emit(state, kind)?,
        };
        eliminated.push((*seat, event));
        if let Some(count) = artifact_counts.get(seat) {
            host.events_emit_caused(
                state,
                event,
                EventKind::DepartedPlayerArtifactCount {
                    seat: *seat,
                    count: *count,
                },
            )?;
        }
        if catalog.schema_version() >= 6 {
            host.flow_departed_turns_retire(state, *seat, event)?;
        }
    }
    host.events_publish_elimination_departures(state, catalog, departure_plan, &actual, &eliminated)?;
    if let Some(holder) = host.state_initiative(state)
        && let Some((_, event)) = eliminated.iter().find(|(seat, _)| *seat == holder)
    {
        let next = host.flow_turn_directed_from(state, active_before, true).first().copied();
        host.events_initiative_departed(state, catalog, *event, active_before, next)?;
    }
    let result = match apnap_order(state).as_slice() {
        [] => GameResult::Draw,
        [winner] => GameResult::Winner(*winner),
        _ => return Ok(false),
    };
    host.state_set_result(state, result);
    host.events_reveal_foretold_cards(state, None)?;
    host.actions_disguise_reveal_eliminated(state, None)?;
    for seat in apnap_order(state) {
        super::policies::retire_native_yield(state, seat);
    }
    record(host, state, SchedulerEvent::GameEnded { result })?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime (State::from_fixture)"]
    fn mid_stack_elimination_retains_living_items_and_drops_departed_spells() {}
}
