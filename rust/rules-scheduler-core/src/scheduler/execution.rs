#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::choices::{
    action_allowed_under_split_second, cleanup_discard_count, decode_damage_replacement,
    decode_destruction_replacement, objects_for, priority_context, selected_commander_move,
    selected_sba, selected_trigger_order, stack_has_split_second,
};
use crate::host::SchedulerCoreHost;
use super::entry::{EntryFrame, EntryResume};
use super::opening::{BottomCohort, BottomReply};
const BOTTOM: &str = "bottom";
use super::placement;
use super::MulliganBottomTiming;
use super::policies;
use super::stabilization::{
    after_commit, check_priority, check_resolution_priority, continue_sba, eliminate,
    retire_priority, settle,
};
use crate::host::TurnBoundary;
use super::turn_agenda::{DelayedCleanupKind, SkippableBoundary};
use super::types::{AfterChecks, OpeningRound, PendingDecision, PendingKind};
use super::{
    NativeDecisionReceipt, SchedulerEvent, StackConclusion, StackEntry, StackKind, Step,
    active_player, apnap_order, draw, draw_opening, increment, invalid_state, issue, live, record,
    stack, turn,
};
use crate::game::artifacts::{
    Catalog, CounterKind, TurnStepSkipTarget, UntapPublicCondition, UntapStepRule,
    UntapStepRuleKind, UntapSubject,
};
use crate::game::combat::CombatPrompt;
use crate::host::{EffectProgress, InstructionOutcome};
use crate::host::{DamageDraft, DamageProgress, ZoneDraft, ZoneProgress};
use crate::game::events::{self, EventKind, Trigger, ZoneArrival, ZoneProposal};
use crate::game::state::{
    AttachmentTarget, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{Action, Error, ErrorCode, Offer, Selection};
use crate::priority::{RoundAdvance, announce_priority_pass, plan_consecutive_pass};
use serde::{Deserialize, Serialize};

pub const DRIVE_GUARD_LIMIT: u32 = 4096;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub enum Work {
    Issue(SeatId, PendingKind),
    Priority(SeatId),
    OpenRound,
    ContinueOpening,
    BeginTurn {
        fixture: bool,
    },
    Enter(Step),
    Resolve,
    DamageAssignments,
    Check(AfterChecks),
    PlaceWaiting {
        resume: AfterChecks,
        recheck: bool,
    },
    PlaceBatch {
        triggers: Vec<Trigger>,
        resume: AfterChecks,
    },
    Done,
}

pub enum DriveOutcome {
    Settled,
    Suspended(Work),
}

pub fn drive(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, work: Work) -> Result<(), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.drive");
    // The guard rejects invalid internal repetition. It never manufactures an outcome.
    let mut guard_used = 0u32;
    match drive_budgeted(host, catalog, state, work, DRIVE_GUARD_LIMIT, &mut guard_used)? {
        (DriveOutcome::Settled, _) => Ok(()),
        (DriveOutcome::Suspended(_), _) => Err(invalid_state(
            "Automatic gameplay transitions did not settle",
        )),
    }
}

pub fn drive_budgeted(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    mut work: Work,
    budget: u32,
    guard_used: &mut u32,
) -> Result<(DriveOutcome, u32), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.drive_budgeted");
    let mut used = 0u32;
    loop {
        if used >= budget {
            return Ok((DriveOutcome::Suspended(work), used));
        }
        if *guard_used >= DRIVE_GUARD_LIMIT {
            return Err(invalid_state(
                "Automatic gameplay transitions did not settle",
            ));
        }
        *guard_used += 1;
        used += 1;
        work = match work {
            Work::Issue(actor, kind) => {
                issue(state, actor, kind)?;
                return Ok((DriveOutcome::Settled, used));
            }
            Work::Priority(actor) => policies::open_priority(host, catalog, state, actor)?,
            Work::OpenRound => open_round(host, state)?,
            Work::ContinueOpening => continue_opening(host, catalog, state)?,
            Work::BeginTurn { fixture } => begin_turn(host, catalog, state, fixture)?,
            Work::Enter(step) => enter_step(host, catalog, state, step)?,
            Work::Resolve => resolve_one(host, catalog, state)?,
            Work::DamageAssignments => damage_assignments(host, catalog, state)?,
            Work::Check(resume) => settle(host, catalog, state, resume)?,
            Work::PlaceWaiting { resume, recheck } => {
                placement::place_waiting(host, catalog, state, resume, recheck)?
            }
            Work::PlaceBatch { triggers, resume } => {
                placement::place_batch(host, catalog, state, triggers, resume)?
            }
            Work::Done => return Ok((DriveOutcome::Settled, used)),
        };
    }
}

pub fn run_response(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    pending: PendingDecision,
    offer: &Offer,
    offered: &[Offer],
    selection: &Selection,
    grant: NativeDecisionReceipt,
) -> Result<Work, Error> {
    let actor = pending.actor;
    match pending.kind {
        PendingKind::Opening => opening_response(host, catalog, state, actor, &offer.action, selection),
        PendingKind::OpeningBottom => opening_bottom_response(host, state, actor, selection),
        PendingKind::Priority => {
            let yield_acceptance = if offer.action == Action::Pass {
                policies::apply_pass_controls(host, 
                    state,
                    catalog,
                    actor,
                    pending.priority_grant,
                    offer,
                    offered,
                    selection,
                )?
            } else {
                None
            };
            priority_response(host, catalog, state, grant, offer, selection, yield_acceptance)
        }
        PendingKind::CleanupDiscard { count } => {
            let cards = objects_for(selection, "discard")?;
            if cards.len() != count {
                return Err(invalid_state(
                    "Cleanup discard reply differs from the required card count",
                ));
            }
            let proposals = cards
                .into_iter()
                .map(|card| {
                    let proposal = zone_proposal_for_object(state, card, Zone::Graveyard, None)?;
                    Ok::<_, Error>(ZoneProposal { discard_actor: Some(actor), ..proposal })
                })
                .collect::<Result<Vec<_>, _>>()?;
            let arrivals = host.events_move_zones(state, catalog, proposals)?;
            if !arrivals.is_empty() {
                host.events_publish_effect_discard(state, catalog, actor, actor, &arrivals, None)?;
            }
            finish_cleanup(host, catalog, state)
        }
        PendingKind::Combat { prompt, remaining } => {
            host.combat_submit(catalog, state, actor, prompt, selection)?;
            match prompt {
                CombatPrompt::Attackers => Ok(check_priority(active_player(state))),
                CombatPrompt::Blockers => next_blocker(host, catalog, state, &remaining),
                CombatPrompt::Damage => Ok(Work::DamageAssignments),
            }
        }
        PendingKind::ManaRetention(request) => {
            host.flow_mana_retention_respond(catalog, state, actor, request, selection)
        }
        PendingKind::CombatReplacement(continuation) => {
            let selected = decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                host.events_resume_damage(state, catalog, *continuation, selected)?;
            finish_combat_damage(host, catalog, state, progress)
        }
        PendingKind::Effect(continuation) => {
            let entry = stack(state)
                .last()
                .cloned()
                .ok_or_else(|| invalid_state("Effect parent is missing"))?;
            let accepted = grant.clone();
            let progress = host.effects_resume_instruction(
                state,
                catalog,
                &entry,
                *continuation,
                selection,
                grant,
            )?;
            if stack(state).last() != Some(&entry)
                && host.flow_child_cast_is_parent(state, &entry)
            {
                if !matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied))
                    || !host.flow_child_cast_accepted(state, &entry, &accepted)
                {
                    return Err(invalid_state("Child cast lost its terminating parent decision"));
                }
                // Parent bookkeeping is complete. Retire the parent in place,
                // leaving the child and waiting triggers in normal stack order.
                return finish_resolution(host, catalog, state, &entry, true);
            }
            finish_instruction(host, catalog, state, &entry, progress)
        }
        PendingKind::TopLibraryCast(window) => {
            host.flow_top_library_respond(state, catalog, *window, offer, selection, &grant)
        }
        PendingKind::Runestone(window) => {
            host.flow_runestone_respond(state, catalog, *window, offer, selection, &grant)
        }
        PendingKind::MiracleReveal(frame) => {
            host.flow_miracle_reveal_validate(&frame, state, catalog, actor)?;
            host.flow_miracle_reveal_respond(&frame.request, state, catalog, actor, selection)?;
            draw_step_remaining(host, catalog, state, actor, frame.beginning, frame.remaining)
        }
        PendingKind::MiracleCast { parent } => {
            host.flow_miracle_cast_respond(state, catalog, parent, offer, selection, &grant)
        }
        PendingKind::CascadeCast { parent, scan } => {
            host.flow_cascade_respond(state, catalog, parent, scan, offer, selection, &grant)
        }
        PendingKind::SiegeDefeat(decision) => {
            host.flow_siege_respond(state, catalog, *decision, offer, selection, &grant)
        }
        PendingKind::SuspendCast { parent } => {
            host.flow_suspend_respond(state, catalog, parent, offer, selection, &grant)
        }
        PendingKind::Entry(frame) => resume_entry(host, catalog, state, actor, *frame, selection),
        PendingKind::WardPayment(request) => {
            let entry = stack(state)
                .last()
                .cloned()
                .ok_or_else(|| invalid_state("Ward payment has no resolving trigger"))?;
            if !entry.targets_checked || request.payer != actor || request.resolving != entry.id {
                return Err(invalid_state("Ward payment changed its resolving trigger or payer"));
            }
            let outcome = host.actions_submit_ward_payment(state, catalog, &request, selection)?;
            let paid = matches!(outcome, crate::host::WardResolutionOutcome::Paid(_));
            let cause = events::journal(state).iter().rev().find(|row| {
                matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                    if stack == entry.id)
            }).map(|row| row.id).ok_or_else(|| invalid_state("Ward answer lost its stack placement"))?;
            host.events_emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::WardAnswered {
                ward: entry.id, against: request.target_spell, payer: actor, paid,
            }))?;
            if let crate::host::WardResolutionOutcome::CounterSpell { target_spell } = outcome {
                commit_countered_stack_action(host, catalog, state, &entry, target_spell)?;
            }
            retire_resolved_stack(host, catalog, state, &entry, None, true)
        }
        PendingKind::CommanderZone { request, resume } => {
            let order = apnap_order(state);
            let committed = host.sba_complete_commander_zone(
                catalog,
                state,
                &order,
                request,
                selected_commander_move(selection)?,
            )?;
            after_commit(host, catalog, state, resume, committed)
        }
        PendingKind::StateBased {
            continuation,
            resume,
        } => {
            let selection = selected_sba(&host.sba_choice(catalog, state, &continuation)?, selection)?;
            let order = apnap_order(state);
            let progress = host.sba_resume(catalog, state, &order, *continuation, selection)?;
            continue_sba(host, catalog, state, resume, progress)
        }
        PendingKind::StateBasedDestruction {
            continuation,
            resume,
        } => {
            let selected =
                decode_destruction_replacement(&host.sba_destruction_choice(catalog, state, &continuation)?, selection)?;
            let progress = host.sba_resume_destruction(
                catalog,
                state,
                &apnap_order(state),
                *continuation,
                selected,
            )?;
            continue_sba(host, catalog, state, resume, progress)
        }
        PendingKind::TriggerOrder { request, resume } => {
            let ordered = selected_trigger_order(&request, selection)?;
            placement::order_batch(host, catalog, state, &request, &ordered, resume)
        }
        PendingKind::TriggerTarget {
            trigger,
            remaining,
            resume,
        } => placement::resume_target(host, catalog, state, *trigger, remaining, resume, selection),
    }
}

fn open_round(host: &dyn SchedulerCoreHost,
    state: &mut State) -> Result<Work, Error> {
    let eligible = apnap_order(state)
        .into_iter()
        .filter(|seat| state.player(*seat).is_ok_and(|player| !player.kept_hand))
        .collect::<Vec<_>>();
    if eligible.is_empty() {
        return Ok(Work::BeginTurn { fixture: false });
    }
    let number = state
        .scheduler
        .opening
        .number
        .checked_add(1)
        .ok_or_else(|| invalid_state("Mulligan rounds exhausted"))?;
    state.scheduler.opening = OpeningRound {
        number,
        remaining: eligible,
        redrawing: Vec::new(),
        bottom: None,
    };
    record(host, state, SchedulerEvent::MulliganRound { round: number })?;
    Ok(Work::ContinueOpening)
}

fn opening_response(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    seat: SeatId,
    action: &Action,
    selection: &Selection,
) -> Result<Work, Error> {
    if state.scheduler.opening.remaining.first() != Some(&seat) {
        return Err(invalid_state("Mulligan declarations are out of turn"));
    }
    match action {
        Action::Keep => {
            match host.flow_opening_bottom_timing(state) {
                MulliganBottomTiming::AtKeep if host.flow_opening_mulligan_penalty(state, seat)? > 0 => {
                    return open_bottom_cohort(host, state, vec![seat]);
                }
                MulliganBottomTiming::NativeCombinedKeep if host.flow_opening_mulligan_penalty(state, seat)? > 0 => {
                    let cards = objects_for(selection, BOTTOM)?;
                    host.flow_opening_validate_objects(state, seat, &cards)?;
                    host.state_bottom_hand(state, seat, &cards)?;
                }
                _ => {}
            }
            finish_keep(host, state, seat)?;
        }
        Action::Mulligan => {
            let round = state.scheduler.opening.number;
            state.scheduler.opening.redrawing.push(seat);
            record(host, state, SchedulerEvent::MulliganDeclared { seat, round })?;
        }
        Action::Choose => {
            host.flow_opening_redraw_commit(state, catalog, seat, selection)?;
            return Ok(Work::ContinueOpening);
        }
        _ => return Err(invalid_state("Unexpected opening action")),
    }
    state.scheduler.opening.remaining.remove(0);
    Ok(Work::ContinueOpening)
}

fn finish_keep(host: &dyn SchedulerCoreHost, state: &mut State, seat: SeatId) -> Result<(), Error> {
    state.player_mut(seat)?.kept_hand = true;
    let cards = state.objects_in(seat, Zone::Hand).len();
    record(host, state, SchedulerEvent::Kept { seat, cards })
}

fn open_bottom_cohort(host: &dyn SchedulerCoreHost, state: &mut State, actors: Vec<SeatId>) -> Result<Work, Error> {
    if state.scheduler.opening.bottom.is_some() {
        return Err(invalid_state("An opening bottom cohort is already live"));
    }
    let cohort = BottomCohort { actors, responses: Vec::new() };
    let actor = host.flow_opening_bottom_next_actor(&cohort).ok_or_else(|| invalid_state("Empty mulligan bottom cohort"))?;
    host.flow_opening_bottom_validate(&cohort, state, actor)?;
    state.scheduler.opening.bottom = Some(cohort);
    Ok(Work::Issue(actor, PendingKind::OpeningBottom))
}

fn opening_bottom_response(
    host: &dyn SchedulerCoreHost,
    state: &mut State,
    actor: SeatId,
    selection: &Selection,
) -> Result<Work, Error> {
    let mut cohort = state.scheduler.opening.bottom.take()
        .ok_or_else(|| invalid_state("Opening bottom reply has no active cohort"))?;
    host.flow_opening_bottom_validate(&cohort, state, actor)?;
    let objects = objects_for(selection, BOTTOM)?;
    host.flow_opening_validate_objects(state, actor, &objects)?;
    cohort.responses.push(BottomReply { actor, objects });
    if let Some(actor) = host.flow_opening_bottom_next_actor(&cohort) {
        state.scheduler.opening.bottom = Some(cohort);
        return Ok(Work::Issue(actor, PendingKind::OpeningBottom));
    }
    for reply in cohort.responses {
        host.state_bottom_hand(state, reply.actor, &reply.objects)?;
    }
    if host.flow_opening_bottom_timing(state) == MulliganBottomTiming::AtKeep {
        finish_keep(host, state, actor)?;
        state.scheduler.opening.remaining.remove(0);
        Ok(Work::ContinueOpening)
    } else {
        Ok(Work::OpenRound)
    }
}

fn continue_opening(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = state.scheduler.opening.remaining.first() {
        return Ok(Work::Issue(*actor, PendingKind::Opening));
    }
    let size = state.config().opening_hand_size;
    let mut bottomers = Vec::new();
    for seat in std::mem::take(&mut state.scheduler.opening.redrawing) {
        host.state_return_hand_to_library(state, seat)?;
        host.state_shuffle_library(state, seat)?;
        let player = state.player_mut(seat)?;
        player.mulligans_taken = player
            .mulligans_taken
            .checked_add(1)
            .ok_or_else(|| invalid_state("Mulligan count exhausted"))?;
        draw_opening(host, catalog, state, seat, size, crate::host::OpeningDrawReason::Mulligan)?;
        let penalty = host.flow_opening_mulligan_penalty(state, seat)?;
        record(host, state, SchedulerEvent::MulliganRedrawn { seat, penalty })?;
        if penalty > 0 && host.flow_opening_bottom_timing(state) == MulliganBottomTiming::AfterRedraw {
            bottomers.push(seat);
        }
    }
    if bottomers.is_empty() {
        Ok(Work::OpenRound)
    } else {
        open_bottom_cohort(host, state, bottomers)
    }
}

fn priority_response(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    grant: NativeDecisionReceipt,
    offer: &Offer,
    selection: &Selection,
    yield_acceptance: Option<policies::YieldAcceptance>,
) -> Result<Work, Error> {
    let actor = grant.actor();
    if turn(state).priority != Some(actor) || state.scheduler.passes.contains(&actor) {
        return Err(invalid_state("Pilot no longer holds priority"));
    }
    match offer.action {
        Action::Pass => pass(host, catalog, state, actor, false, yield_acceptance),
        Action::Concede => concede_at_priority(host, catalog, state, actor),
        _ => {
            if (stack_has_split_second(catalog, state)
                || granted_split_second_active(host, catalog, state))
                && !action_allowed_under_split_second(catalog, &offer.action)
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Split second prevents casting spells or activating non-mana abilities",
                ));
            }
            let context = priority_context(state, actor);
            let outcome =
                host.actions_apply_priority_offer(state, catalog, &actor, context, offer, selection)?;
            policies::retire_native_yield(state, actor);
            if let Some(pending) = outcome.pending_land {
                if !matches!(offer.action, Action::PlayLand { source } if source == pending.source)
                    || outcome.stack.is_some()
                    || !outcome.events.is_empty()
                    || outcome.paid_cost.is_some()
                    || outcome.note.is_some()
                    || outcome.provisional_cast.is_some()
                    || !outcome.wards.is_empty()
                {
                    return Err(invalid_state("Held land entry already committed an action"));
                }
                let frame = host.flow_entry_from_land(state, pending, grant)?;
                retire_priority(state);
                return hold_entry(frame);
            }
            placement::publish_action(host, 
                catalog,
                state,
                outcome.stack,
                outcome.events,
                outcome.paid_cost,
                outcome.note,
                outcome.provisional_cast,
                outcome.wards,
            )?;
            retire_priority(state);
            Ok(Work::Check(AfterChecks::RetainedPriority { anchor: actor }))
        }
    }
}

pub fn granted_split_second_active(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
) -> bool {
    host.effects_split_second_granted_active(state, catalog)
}

pub fn concede_at_priority(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
) -> Result<Work, Error> {
    if turn(state).priority != Some(actor) || state.scheduler.pending.is_some() {
        return Err(invalid_state(
            "Concession is outside the actor's priority window",
        ));
    }
    retire_priority(state);
    let before = events::tail(state);
    if eliminate(host, catalog, state, &[actor])? {
        return Ok(Work::Done);
    }
    if state.rules_profile().scheduler_modes().stabilizes_priority_concessions() {
        let departure = events::events_after(state, before).iter().find_map(|event| {
            matches!(event.kind, events::EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat })
                if seat == actor).then_some(event.id)
        }).ok_or_else(|| invalid_state("Priority concession has no committed elimination"))?;
        return Ok(Work::Check(AfterChecks::ConcessionPriority { departed: actor, departure }));
    }
    Ok(check_priority(actor))
}

pub fn pass(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    automatic: bool,
    yield_acceptance: Option<policies::YieldAcceptance>,
) -> Result<Work, Error> {
    let followup = plan_consecutive_pass(
        turn(state).priority,
        actor,
        &state.scheduler.passes,
        &apnap_order(state),
        !stack(state).is_empty(),
    )
    .map_err(|error| invalid_state(format!("Invalid priority pass: {error:?}")))?;
    let mana = state.player(actor)?.mana;
    host.state_clear_mana_reversibility(state, actor)?;
    if announce_priority_pass(automatic, mana != [0; 6]) {
        let passed = host.events_emit(state, events::EventKind::Scheduler(
            SchedulerEvent::PriorityPassed { seat: actor, mana }
        ))?;
        if let Some(acceptance) = yield_acceptance {
            policies::record_yield_acceptance(host, state, actor, passed, acceptance)?;
        }
    }
    match followup {
        RoundAdvance::GivePriority(next) => {
            state.scheduler.passes.push(actor);
            state.scheduler.turn.priority = Some(next);
            Ok(Work::Priority(next))
        }
        RoundAdvance::ResolveStack => {
            retire_priority(state);
            Ok(Work::Resolve)
        }
        RoundAdvance::AdvanceStep => {
            retire_priority(state);
            advance_step(host, catalog, state)
        }
    }
}
pub fn begin_turn(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, fixture: bool) -> Result<Work, Error> {
    if state.scheduler.beginning_phases.is_some() {
        return Err(invalid_state(
            "A queued beginning phase must finish before the next turn",
        ));
    }
    if catalog.schema_version() >= 6
        && let Some(next_extra) = state
            .scheduler
            .turn_agenda
            .as_ref()
            .and_then(|_| host.flow_turn_peek_next_extra(state))
        && live(state, next_extra.player)
        && let Some(source) = static_turn_step_skip_source(host, catalog,
            state,
            next_extra.player,
            TurnStepSkipTarget::ExtraTurn,
        )
    {
        let popped = if state.scheduler.turn_agenda.is_some() {
            host.flow_turn_pop_extra_skipped_by_static(state)
        } else {
            None
        };
        debug_assert_eq!(popped.as_ref(), Some(&next_extra));
        host.flow_turn_record_entry(
            state,
            SchedulerEvent::ExtraTurnSkippedByStatic {
                entry: next_extra,
                source,
            },
        )?;
        return Ok(Work::BeginTurn { fixture: false });
    }
    let boundary = host.flow_turn_drive_boundary(state)?;
    let entry = match boundary {
        Some(TurnBoundary::Begun(entry)) => Some(entry),
        Some(TurnBoundary::Skipped { entry, grant }) => {
            host.flow_turn_record_entry(state, SchedulerEvent::TurnSkipped { entry, grant })?;
            return Ok(Work::BeginTurn { fixture: false });
        }
        Some(TurnBoundary::Departed(entry)) => {
            let (owner, id) = (entry.player, entry.id);
            let retired = host.flow_turn_record_entry(state, SchedulerEvent::ExtraTurnDeparted { entry })?;
            if catalog.schema_version() >= 6 {
                host.flow_departed_turns_visit(state, owner, Some((id, retired)), None)?;
            }
            return Ok(Work::BeginTurn { fixture: false });
        }
        None => None,
    };
    let (prior_number, prior_active) = (turn(state).number, turn(state).active);
    let active = if let Some(entry) = &entry {
        entry.player
    } else if prior_number == 0 {
        state.starting_player()
    } else {
        host.flow_turn_directed_from(state, prior_active, false)
            .into_iter()
            .next()
            .ok_or_else(|| invalid_state("No player can begin the next turn"))?
    };
    let number = increment(prior_number, "Turn sequence exhausted")?;
    state.scheduler.turn.active = active;
    state.scheduler.turn.number = number;
    host.state_begin_player_turn(state, active)?;
    host.flow_turn_apply_additional_land_plays(catalog, state, active)?;
    host.layers_expire_on_turn_advance(state)?;
    record(host, state, SchedulerEvent::TurnBegan { active, number })?;
    if catalog.schema_version() == 6 && prior_number != 0 {
        let beginning = events::journal(state).last().ok_or_else(|| invalid_state("missing turn boundary"))?.id;
        host.effects_day_night_advance(state, catalog, beginning, prior_number, prior_active)?;
    }
    if let Some(entry) = entry {
        host.flow_turn_note_began(state, active, number);
        host.flow_turn_record_entry(state, SchedulerEvent::TurnEntryBegan { entry, number })?;
    } else if catalog.schema_version() >= 6 {
        host.flow_turn_initialize_v6_agenda(state)?;
    }
    Ok(Work::Enter(if fixture {
        Step::PrecombatMain
    } else {
        Step::Untap
    }))
}

fn advance_step(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    let step = turn(state).step;
    if step == Step::Upkeep {
        if let Some((active, own_turn)) = live_active_own_turn(state)? {
            host.state_expire_play_permissions_after_upkeep(state, active, own_turn);
        }
    }
    if step == Step::EndCombat {
        host.combat_end(state)?;
        host.layers_expire_end_of_combat(state)?;
    }
    host.flow_mana_retention_begin(catalog, state, super::mana_retention::Resume::Advance)
}

pub fn advance_after_mana(host: &dyn SchedulerCoreHost, catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    let step = turn(state).step;
    let next = match match host.flow_phase_advance_inserted_extra_combat(state, step)? {
        Some(next) => Some(next),
        None => host.flow_phase_advance_inserted_beginning(state, catalog, step)?,
    } {
        Some(next) => next,
        None => match step {
            Step::DeclareAttackers if !host.combat_has_attackers(state) => Step::EndCombat,
            Step::CombatDamage if host.combat_has_second_damage_step(state) => Step::CombatDamage,
            Step::Cleanup => Step::Cleanup,
            step => {
                host.flow_turn_successor_step(step).ok_or_else(|| invalid_state("No successor for turn step"))?
            }
        },
    };
    Ok(Work::Enter(next))
}

pub fn enter_step(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, step: Step) -> Result<Work, Error> {
    let active = active_player(state);
    let number = turn(state).number;
    let include_first_draw = state
        .config()
        .first_player_draws_on_turn_one.unwrap_or(state.players.len() > 2);
    if step == Step::Draw
        && number == 1
        && !include_first_draw
        && !host.flow_phase_in_inserted_beginning(state)
    {
        return Ok(Work::Enter(Step::PrecombatMain));
    }
    if catalog.schema_version() >= 6 {
        let skip_target = match step {
            Step::Untap => Some(TurnStepSkipTarget::Untap),
            Step::Upkeep => Some(TurnStepSkipTarget::Upkeep),
            Step::Draw => Some(TurnStepSkipTarget::Draw),
            _ => None,
        };
        if let Some(target) = skip_target
            && live(state, active)
            && static_turn_step_skip_source(host, catalog, state, active, target).is_some()
        {
            let next = match host.flow_phase_advance_inserted_beginning(state, catalog, step)? {
                Some(next) => next,
                None => host.flow_turn_successor_step(step)
                    .ok_or_else(|| invalid_state("No successor for skipped turn step"))?,
            };
            return Ok(Work::Enter(next));
        }
        let boundary = match step {
            Step::Untap => Some(SkippableBoundary::UntapStep),
            Step::Upkeep => Some(SkippableBoundary::UpkeepStep),
            Step::Draw => Some(SkippableBoundary::DrawStep),
            Step::BeginningCombat => Some(SkippableBoundary::CombatPhase),
            _ => None,
        };
        if let Some(boundary) = boundary
            && live(state, active)
            && let Some(consumed) =
                host.flow_turn_consume_scheduled_boundary_skip(state, active, boundary, number)?
        {
            record(host, 
                state,
                SchedulerEvent::BoundarySkipConsumed {
                    player: active,
                    grant: consumed,
                    boundary,
                    turn_number: number,
                },
            )?;
            let next = if boundary == SkippableBoundary::CombatPhase {
                host.flow_phase_after_skipped_combat(state, active, number)?
            } else {
                match host.flow_phase_advance_inserted_beginning(state, catalog, step)? {
                    Some(next) => next,
                    None => boundary
                        .skip_target_step()
                        .or_else(|| host.flow_turn_successor_step(step))
                        .ok_or_else(|| invalid_state("No successor for skipped turn step"))?,
                }
            };
            return Ok(Work::Enter(next));
        }
    }
    state.scheduler.turn.step = step;
    policies::note_step(state)?;
    if step == Step::Upkeep {
        host.layers_expire_on_upkeep(state)?;
        if let Some((active, own_turn)) = live_active_own_turn(state)? {
            host.state_expire_play_permissions_at_upkeep(state, active, own_turn);
            if catalog.schema_version() >= 5
                && state
                    .rules_profile()
                    .state_modes()
                    .control_history
                    .records_acquisition_timestamps()
            {
                let occurrence = state.scheduler.step_occurrence;
                host.state_begin_player_upkeep(state, active, number, occurrence)?;
            }
        }
    }
    host.effects_reconcile_static_ascend(catalog, state)?;
    if catalog.schema_version() >= 6 && step == Step::Untap && live(state,active) {
        host.layers_expire_on_recipient_controller_untap(state, active)?;
    }
    let step_event = host.events_publish_step(state, catalog, number, active, step)?;
    match step {
        Step::Opening => Err(invalid_state("Opening cannot execute as a turn step")),
        Step::Untap => {
            if live(state, active) {
                if state.config().auto_untap {
                    untap_battlefield(host, catalog, state, active)?;
                } else {
                    state.player_mut(active)?.lands_prohibited_next_untap = false;
                }
            }
            advance_step(host, catalog, state)
        }
        Step::Draw => {
            if live(state, active) && state.config().auto_draw {
                if catalog.schema_version() >= 5 {
                    return draw_step(host, catalog, state, active, step_event);
                }
                draw(host, catalog, state, active, 1, crate::host::DrawMode::DuringPlay)?;
            }
            Ok(check_priority(active))
        }
        Step::BeginningCombat => {
            if host.flow_phase_should_untap_turn_attackers(state) {
                host.effects_untap_turn_attackers(catalog, state)?;
            }
            if catalog.schema_version() >= 5 {
                host.combat_begin_with_receipt_and_taxes(catalog, state, step_event)?;
            } else {
                host.combat_begin_with_receipt_and_taxes(catalog, state, step_event)?;
            }
            Ok(check_priority(active))
        }
        Step::DeclareAttackers if live(state, active) => {
            if host.combat_attacker_offers(catalog, state, active)?.is_empty() {
                host.combat_declare_attackers(catalog, state, active, &[])?;
                return Ok(check_priority(active));
            }
            Ok(Work::Issue(
                active,
                PendingKind::Combat {
                    prompt: CombatPrompt::Attackers,
                    remaining: Vec::new(),
                },
            ))
        }
        Step::DeclareAttackers => advance_step(host, catalog, state),
        Step::DeclareBlockers => {
            let defenders = host.combat_defenders(state);
            next_blocker(host, catalog, state, &defenders)
        }
        Step::CombatDamage => {
            host.combat_begin_damage_step(catalog, state)?;
            Ok(Work::DamageAssignments)
        }
        Step::Cleanup => {
            if live(state, active) {
                let count = cleanup_discard_count(host, catalog, state, active)?;
                if count > 0 {
                    return Ok(Work::Issue(active, PendingKind::CleanupDiscard { count }));
                }
            }
            finish_cleanup(host, catalog, state)
        }
        Step::EndCombat | Step::End => {
            drain_due_end_cleanups(host, catalog, state, step, number, step_event)?;
            Ok(check_priority(active))
        }
        Step::PrecombatMain => {
            if catalog.schema_version() >= 6 && live(state, active) {
                advance_active_player_sagas(host, catalog, state, active, step_event)?;
            }
            Ok(check_priority(active))
        }
        Step::Upkeep | Step::PostcombatMain => Ok(check_priority(active)),
    }
}

/// CR 702.155a: on the turn a Saga with Read Ahead entered the battlefield,
/// a chapter ability can trigger only if the Saga has **exactly** the number of
/// lore counters specified in that chapter symbol. On any subsequent turn,
/// normal CR 714.2b progression applies (crossing from `< chapter` to `>= chapter`).
#[allow(dead_code)]
pub fn read_ahead_allows_chapter_trigger(
    has_read_ahead: bool,
    entered_turn: Option<u64>,
    current_turn: u64,
    prev_lore: u32,
    new_lore: u32,
    chapter: u8,
) -> bool {
    if chapter == 0 {
        return false;
    }
    let ch = u32::from(chapter);
    let crossed = prev_lore < ch && new_lore >= ch;
    if !crossed {
        return false;
    }
    if has_read_ahead && entered_turn == Some(current_turn) {
        new_lore == ch
    } else {
        true
    }
}

/// CR 714.3b: as the active player's precombat main phase begins, put one
/// lore counter simultaneously on each face-up, phased-in Saga they control
/// before any resulting chapter abilities trigger.
fn advance_active_player_sagas(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    active: SeatId,
    step_event: events::EventId,
) -> Result<(), Error> {
    let mut battlefield = zone_refs(state, active, Zone::Battlefield)?;
    battlefield.sort();
    
    let mut legs = Vec::new();
    for object in battlefield {
        let card = state.object(object)?;
        if card.zone != Zone::Battlefield
            || card.controller != active
            || card.phased_out
            || card.face_down
        {
            continue;
        }
        let Some(facts) = host.layers_current_characteristics(state, catalog, object)? else {
            continue;
        };
        if !facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
        {
            continue;
        }
        legs.push(crate::host::ResolvedCounterLeg {
            object,
            counter: CounterKind::Lore,
            direction: crate::host::CounterDirection::Place,
            amount: 1,
            cause: Some(step_event),
        });
    }
    if legs.is_empty() {
        return Ok(());
    }
    let prepared = host.events_prepare_resolved_counters(state, legs, Some(active))?;
    host.events_commit_counters(state, catalog, prepared)?;
    Ok(())
}

fn drain_due_end_cleanups(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    step: Step,
    number: u64,
    step_event: events::EventId,
) -> Result<(), Error> {
    if !matches!(step, Step::EndCombat | Step::End) || state.scheduler.end_cleanups.is_empty() {
        return Ok(());
    }
    let live_seats = apnap_order(state);
    let due = host.flow_turn_drain_due_cleanups(state, step, number, &live_seats);
    if due.is_empty() {
        return Ok(());
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut proposals = Vec::new();
    let mut warp_objects = Vec::new();
    for entry in due {
        let Ok(card) = state.object(entry.object) else {
            continue;
        };
        if card.zone != Zone::Battlefield || card.phased_out {
            continue;
        }
        let (destination, is_sacrifice, is_warp) = match entry.kind {
            DelayedCleanupKind::DashReturnToHand => (Zone::Hand, false, false),
            DelayedCleanupKind::BlitzSacrifice => (Zone::Graveyard, true, false),
            DelayedCleanupKind::WarpExile => (Zone::Exile, false, true),
            DelayedCleanupKind::TokenSacrificeAtEndStep
            | DelayedCleanupKind::TokenSacrificeAtEndOfCombat => (Zone::Graveyard, true, false),
            DelayedCleanupKind::TokenExileAtEndStep
            | DelayedCleanupKind::TokenExileAtEndOfCombat => (Zone::Exile, false, false),
        };
        if is_sacrifice && card.controller != entry.controller {
            continue;
        }
        if !seen.insert(entry.object) {
            continue;
        }
        let proposal = zone_proposal_for_object(state, entry.object, destination, None)?;
        if is_warp {
            warp_objects.push(entry.object);
        }
        proposals.push(proposal);
    }
    if proposals.is_empty() {
        return Ok(());
    }
    let options = events::ZoneOptions {
        cause: Some(step_event),
        ..events::ZoneOptions::default()
    };
    let ZoneProgress::Complete(draft) =
        host.events_prepare_zone_with_options(state, catalog, proposals, options)?
    else {
        return Err(invalid_state(
            "Scheduled cleanup encountered an unresolved zone replacement choice",
        ));
    };
    let arrivals = host.events_commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )?;
    for arrival in arrivals {
        if warp_objects.contains(&arrival.previous) && arrival.destination == Zone::Exile {
            let mark = state.object(arrival.object).ok().and_then(|card| {
                (card.kind == crate::game::state::ObjectKind::Card
                    && !card.face_down
                    && host.state_exile_designation(state, arrival.object).is_none()
                    && state.player(card.owner).is_ok_and(|player| player.in_game))
                .then_some(card.owner)
            });
            if let Some(owner) = mark {
                host.state_mark_exile_designation(state, 
                    owner,
                    arrival.object,
                    crate::game::state::ExileDesignationKind::Warp,
                )?;
            }
        }
    }
    Ok(())
}

fn draw_step(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    beginning: events::EventId,
) -> Result<Work, Error> {
    let draw_count = host.events_effective_draw_amount(state, catalog, actor, 1)?;
    draw_step_remaining(host, catalog, state, actor, beginning, draw_count)
}

fn draw_step_remaining(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, actor: SeatId, beginning: events::EventId, mut remaining: u32,
) -> Result<Work, Error> {
    while remaining > 0 {
        remaining -= 1;
        let plan = match host.events_prepare_draw_one(state, catalog, actor, Some(beginning))? {
            crate::host::DrawProgress::Prohibited => break,
            crate::host::DrawProgress::Empty => None,
            crate::host::DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            crate::host::DrawProgress::Zone(ZoneProgress::Awaiting(zone)) => {
                return hold_entry(EntryFrame {
                    resume: EntryResume::TurnDraw {
                        actor,
                        turn_sequence: turn(state).number,
                        step_occurrence: state.scheduler.step_occurrence,
                        beginning,
                        remaining,
                    },
                    zone,
                });
            }
        };
        if let Some(work) = commit_turn_draw(host, catalog, state, actor, beginning, remaining, plan)? {
            return Ok(work);
        }
    }
    Ok(check_priority(actor))
}

fn commit_turn_draw(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, actor: SeatId, beginning: events::EventId,
    remaining: u32, draft: Option<ZoneDraft>,
) -> Result<Option<Work>, Error> {
    match host.events_commit_draw_with_miracle_window(state, catalog, actor, draft, Some(beginning))? {
        crate::host::DrawWithReplacementResult::Draw(crate::host::DrawResult::Drawn { event, .. }) => {
            Ok(host.flow_miracle_request(state, catalog, actor, event).map(|request| Work::Issue(
                actor, PendingKind::MiracleReveal(np_rules_state_data::scheduler::miracle::TurnReveal { request, beginning, remaining }),
            )))
        }
        crate::host::DrawWithReplacementResult::Replaced(
            crate::host::DrawReplacementOutcome::WonEmptyLibrary { .. },
        ) => Ok(Some(Work::Done)),
        _ => Ok(None),
    }
}

fn next_blocker(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    mut remaining: &[SeatId],
) -> Result<Work, Error> {
    while let Some((&actor, rest)) = remaining.split_first() {
        if !host.combat_blocker_offers(catalog, state, actor)?.is_empty() {
            return Ok(Work::Issue(
                actor,
                PendingKind::Combat {
                    prompt: CombatPrompt::Blockers,
                    remaining: rest.to_vec(),
                },
            ));
        }
        host.combat_declare_blockers(catalog, state, actor, &[])?;
        remaining = rest;
    }
    host.combat_publish_blocking_outcome(catalog, state)?;
    Ok(check_priority(active_player(state)))
}

pub fn combat_prompt_matches(
    host: &dyn SchedulerCoreHost,
    state: &State,
    actor: SeatId,
    prompt: CombatPrompt,
    remaining: &[SeatId],
) -> bool {
    match prompt {
        CombatPrompt::Attackers => {
            turn(state).step == Step::DeclareAttackers
                && actor == active_player(state)
                && remaining.is_empty()
        }
        CombatPrompt::Blockers => {
            let defenders = host.combat_defenders(state);
            turn(state).step == Step::DeclareBlockers
                && defenders
                    .iter()
                    .position(|seat| *seat == actor)
                    .is_some_and(|index| defenders[index + 1..] == *remaining)
        }
        CombatPrompt::Damage => {
            turn(state).step == Step::CombatDamage
                && host.combat_pending_damage_actor(state) == Some(actor)
                && remaining.is_empty()
        }
    }
}

fn damage_assignments(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = host.combat_pending_damage_actor(state) {
        if let Some(automatic) = host.combat_automatic_damage(catalog, state, actor)? {
            host.combat_assign_damage(catalog, state, actor, &automatic)?;
            return Ok(Work::DamageAssignments);
        }
        return Ok(Work::Issue(
            actor,
            PendingKind::Combat {
                prompt: CombatPrompt::Damage,
                remaining: Vec::new(),
            },
        ));
    }
    let proposals = host.combat_damage_proposals(catalog, state)?;
    if proposals.is_empty() {
        host.combat_finish_damage_step_with_receipt(state, Vec::new())?;
        return Ok(check_priority(active_player(state)));
    }
    let progress = host.events_prepare_damage(state, catalog, proposals)?;
    finish_combat_damage(host, catalog, state, progress)
}

fn finish_combat_damage(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    progress: DamageProgress,
) -> Result<Work, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            let terminal = if catalog.schema_version() >= 5 {
                let receipts = host.events_commit_combat_damage(state, catalog, draft)?;
                host.combat_finish_damage_step_with_receipt(state, receipts)?
            } else {
                let receipt = host.events_commit_damage(state, catalog, draft)?;
                host.combat_finish_damage_step_with_receipt(state, receipt.into_iter().collect())?;
                None
            };
            if let Some(terminal) = terminal {
                host.events_publish_combat_damage_observers(state, catalog, terminal)?;
                return Ok(check_resolution_priority(state, terminal));
            }
            Ok(check_priority(active_player(state)))
        }
        DamageProgress::Awaiting(continuation) => Ok(Work::Issue(
            continuation.choice().actor,
            PendingKind::CombatReplacement(Box::new(continuation)),
        )),
    }
}

fn live_active_own_turn(state: &State) -> Result<Option<(SeatId, u64)>, Error> {
    let active = active_player(state);
    if !live(state, active) {
        return Ok(None);
    }
    Ok(Some((active, state.player(active)?.turns_begun)))
}

#[allow(dead_code)]
fn clear_all_mana(host: &dyn SchedulerCoreHost,
    state: &mut State) -> Result<(), Error> {
    for seat in apnap_order(state) {
        host.state_clear_mana(state, seat)?;
    }
    Ok(())
}

pub fn partition_untap_targets(
    host: &dyn SchedulerCoreHost,
    state: &State,
    battlefield: Vec<ObjectRef>,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>), Error> {
    let mut untapping = Vec::new();
    let mut stun_removals = Vec::new();
    for object in battlefield {
        let card = state.object(object)?;
        if card.tapped && !card.phased_out {
            // CR 122.1d: if a tapped permanent with a stun counter would untap,
            // instead remove one stun counter from it.
            if host.state_has_stun_counter(state, object) {
                stun_removals.push(object);
            } else {
                untapping.push(object);
            }
        }
    }
    Ok((untapping, stun_removals))
}

fn untap_subject_refs(
    host: &dyn SchedulerCoreHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    context: crate::host::MatchContext,
    subject: &UntapSubject,
) -> Result<Vec<ObjectRef>, Error> {
    match subject {
        UntapSubject::Source => Ok(vec![source]),
        UntapSubject::AttachedObject { filter } => {
            let Some(AttachmentTarget::Object(target)) = state.object(source)?.attached_to else {
                return Ok(Vec::new());
            };
            let matches_filter = match filter {
                None => true,
                Some(predicate) => host.layers_current_characteristics(state, catalog, target)?.is_some() && host.layers_matches(state, catalog, predicate, target, context)?,
            };
            Ok(if matches_filter {
                vec![target]
            } else {
                Vec::new()
            })
        }
        UntapSubject::Query { predicate } => {
            host.layers_select_battlefield(state, catalog, predicate, context)
        }
    }
}

fn untap_condition_holds(
    host: &dyn SchedulerCoreHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    context: crate::host::MatchContext,
    condition: &UntapPublicCondition,
    active: SeatId,
) -> Result<bool, Error> {
    match condition {
        UntapPublicCondition::SubjectControllerNotMonarch => Ok(state.designations.monarch != Some(active)),
        UntapPublicCondition::MatchingObjectCountAtLeast {
            predicate,
            min_count,
            exclude_self,
        } => {
            let count = host.layers_select_battlefield(state, catalog, predicate, context)?
                .into_iter()
                .filter(|object| !*exclude_self || *object != source)
                .count();
            Ok(count >= *min_count as usize)
        }
        UntapPublicCondition::MatchingObjectCountAtMost {
            predicate,
            max_count,
            exclude_self,
        } => {
            let count = host.layers_select_battlefield(state, catalog, predicate, context)?
                .into_iter()
                .filter(|object| !*exclude_self || *object != source)
                .count();
            Ok(count <= *max_count as usize)
        }
        UntapPublicCondition::SourceMatches { predicate } => Ok(host.layers_current_characteristics(state, catalog, source)?.is_some() && host.layers_matches(state, catalog, predicate, source, context)?),
    }
}

fn static_turn_step_skip_source(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    subject: SeatId,
    target: TurnStepSkipTarget,
) -> Option<ObjectRef> {
    let subject_hand_empty = state
        .player(subject)
        .is_ok_and(|_| state.objects_in(subject, Zone::Hand).is_empty());
    for card in state.battlefield() {
        if card.phased_out
            || card.face_down
            || host.state_synthetic_token_exists(state, card.reference()).then_some(()).is_some()
        {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        let subject_is_opponent = subject != card.controller;
        for rule in definition.turn_step_skip_rules() {
            if rule.step == target
                && rule.applies_to(
                    subject,
                    card.controller,
                    subject_is_opponent,
                    subject_hand_empty,
                )
            {
                return Some(card.reference());
            }
        }
    }
    None
}

fn apply_untap_step_rules(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    active: SeatId,
    eligible: &mut Vec<ObjectRef>,
) -> Result<(), Error> {
    let mut rules: Vec<(ObjectRef, SeatId, bool, UntapStepRule)> = Vec::new();
    
    for card in state.battlefield() {
        // Phased-out permanents don't exist (CR 702.26b); face-down permanents
        // have no printed static untap-step rules (CR 708.2a); synthetic tokens
        // have no anchor abilities.
        if card.phased_out
            || card.face_down
            || host.state_synthetic_token_exists(state, card.reference()).then_some(()).is_some()
        {
            continue;
        }
        let source = card.reference();
        let Some(active) = host.layers_active_source_abilities(state, catalog, source)? else {
            continue;
        };
        for ability in active.abilities {
            if let crate::game::artifacts::AbilityKind::UntapStepRule { rule } = &ability.kind {
                rules.push((source, card.controller, card.tapped, rule.clone()));
            }
        }
    }
    if rules.is_empty() {
        return Ok(());
    }

    let mut prohibited = std::collections::BTreeSet::new();
    let mut additional = std::collections::BTreeSet::new();
    for (source, controller, tapped, descriptor) in rules {
        if descriptor.source_must_be_untapped() && tapped {
            continue;
        }
        let context = crate::host::MatchContext {
            controller,
            source: Some(source),
        };
        match &descriptor.rule {
            UntapStepRuleKind::ProhibitSource { .. } => {
                prohibited.insert(source);
            }
            // Absolute attachment restrictions are checked after additional
            // untaps have joined the cohort, before stun replacement.
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => {}
            UntapStepRuleKind::ProhibitAttached { filter, .. } => {
                let subject = UntapSubject::AttachedObject {
                    filter: filter.clone(),
                };
                for target in untap_subject_refs(host, state,
                    catalog,
                    source,
                    context,
                    &subject,
                )? {
                    prohibited.insert(target);
                }
            }
            UntapStepRuleKind::ProhibitQuery { predicate, .. } => {
                for target in
                    host.layers_select_battlefield(state, catalog, predicate, context)?
                {
                    prohibited.insert(target);
                }
            }
            UntapStepRuleKind::Conditional {
                subject, condition, ..
            } => {
                if untap_condition_holds(host, state,
                    catalog,
                    source,
                    context,
                    condition,
                    active,
                )? {
                    for target in untap_subject_refs(host, state,
                        catalog,
                        source,
                        context,
                        subject,
                    )? {
                        if matches!(condition, UntapPublicCondition::SubjectControllerNotMonarch)
                            && !state.object(target).is_ok_and(|card| card.controller == active)
                        {
                            continue;
                        }
                        prohibited.insert(target);
                    }
                }
            }
            UntapStepRuleKind::AdditionalOtherPlayer { subject, .. } => {
                if controller == active || !live(state, controller) {
                    continue;
                }
                for target in untap_subject_refs(host, state,
                    catalog,
                    source,
                    context,
                    subject,
                )? {
                    let Ok(card) = state.object(target) else {
                        continue;
                    };
                    if card.zone == Zone::Battlefield
                        && !card.phased_out
                        && card.controller != active
                        && live(state, card.controller)
                    {
                        additional.insert(target);
                    }
                }
            }
            // Interactive untap-step choices require PendingKind variants not yet wired.
            UntapStepRuleKind::OptionalSource { .. }
            | UntapStepRuleKind::FixedSelectionLimit { .. }
            | UntapStepRuleKind::ChooseType { .. } => {}
        }
    }

    if !prohibited.is_empty() {
        eligible.retain(|object| !prohibited.contains(object));
    }
    for object in additional {
        if !eligible.contains(&object) {
            eligible.push(object);
        }
    }
    Ok(())
}

pub fn untap_battlefield(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, active: SeatId) -> Result<(), Error> {
    let battlefield = zone_refs(state, active, Zone::Battlefield)?;
    let mut eligible = Vec::with_capacity(battlefield.len());
    for object in battlefield {
        if state.object(object)?.phased_out {
            continue;
        }
        // CR 701.19 / 611.2a: consume a pending "doesn't untap during its
        // controller's next untap step" skip before stun-counter replacement
        // (CR 122.1d), even if the permanent is already untapped.
        if host.state_consume_next_untap_skip(state, object)? {
            continue;
        }
        // CR 611.2a: a permanent locked "for as long as [source] remains
        // tapped" does not untap while its source remains on the battlefield,
        // phased in, and continuously tapped.
        if host.state_retain_and_check_untap_source_locks(state, object)? {
            continue;
        }
        eligible.push(object);
    }
    if catalog.schema_version() >= 6 {
        apply_untap_step_rules(host, catalog, state, active, &mut eligible)?;
        let mut permitted = Vec::with_capacity(eligible.len());
        for object in eligible {
            if !host.events_attached_untap_prohibited(state, catalog, object)? {
                permitted.push(object);
            }
        }
        eligible = permitted;
    }
    // Even a permanent now controlled by another player can be included
    // by an additional untap rule. Expire restrictions on the actual step.
    let prohibited = host.state_expire_actor_untap(state, active);
    eligible.retain(|object| !prohibited.contains(object));
    if std::mem::take(&mut state.player_mut(active)?.lands_prohibited_next_untap) {
        
        let mut permitted = Vec::with_capacity(eligible.len());
        for object in eligible {
            let own_land = host.layers_current_characteristics(state, catalog, object)?.is_some_and(|facts| {
                facts.controller == active && facts.has_type(crate::game::artifacts::CardType::Land)
            });
            if !own_land {
                permitted.push(object);
            }
        }
        eligible = permitted;
    }
    let (untapping, stun_removals) = partition_untap_targets(host, state, eligible)?;
    let stun_legs = stun_removals
        .into_iter()
        .map(|object| crate::host::ResolvedCounterLeg {
            object,
            counter: CounterKind::Stun,
            direction: crate::host::CounterDirection::Remove,
            amount: 1,
            cause: None,
        })
        .collect::<Vec<_>>();
    if !stun_legs.is_empty() {
        let prepared = host.events_prepare_resolved_counters(state, stun_legs, None)?;
        host.events_commit_counters(state, catalog, prepared)?;
    }
    if catalog.schema_version() >= 4 {
        host.events_commit_ordinary_taps(
            state,
            catalog,
            &untapping,
            false,
            events::CommittedTapCause::UntapStep,
        )?;
    } else {
        for object in untapping {
            host.state_set_tapped(state, object, false)?;
        }
    }
    Ok(())
}

fn finish_cleanup(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    host.state_cleanup_end_of_turn(state)?;
    
    
    host.layers_expire_end_of_turn(state)?;
    // CR 514.2: expire UntilEndOfTurn Layer 2 control effects and revert affected permanents.
    if !state.control_effects.is_empty() {
        host.effects_expire_end_of_turn_control(state)?;
    }
    if let Some((active, own_turn)) = live_active_own_turn(state)? {
        host.state_expire_play_permissions_at_cleanup(state, active, own_turn);
    }
    let number = turn(state).number;
    host.events_expire_damage_modifiers(state, number)?;
    host.events_expire_life_gain_prohibitions(state)?;
    host.events_expire_regeneration_shields(state)?;
    let turn_seq = state.turn_sequence();
    host.events_expire_death_exile_marks(state, turn_seq)?;
    
    host.flow_phase_clear_extra_combats_at_cleanup(state)?;
    
    host.actions_graveyard_flashback_expire(state)?;
    // A cleanup can repeat within this turn. Only begin_player_turn
    // expires the history of modes chosen this turn.
    host.flow_mana_retention_begin(catalog, state, super::mana_retention::Resume::Cleanup)
}

pub fn zone_refs(state: &State, seat: SeatId, zone: Zone) -> Result<Vec<ObjectRef>, Error> {
    state
        .objects_in(seat, zone)
        .iter()
        .map(|id| {
            state
                .card(*id)
                .map(|card| card.reference())
                .ok_or_else(|| invalid_state("Zone refers to a missing object"))
        })
        .collect()
}

pub fn resolve_one(host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.resolve_instruction");
    let mut entry = stack(state)
        .last()
        .cloned()
        .ok_or_else(|| invalid_state("Nothing remains to resolve"))?;
    if host.flow_miracle_is_entry(catalog, &entry) {
        return host.flow_miracle_resolve(state, catalog, &entry);
    }
    if host.flow_cascade_is_program(&entry.object.program) {
        return host.flow_cascade_resolve(catalog, state, &entry);
    }
    if host.flow_siege_is_entry(catalog, &entry) {
        return host.flow_siege_resolve(state, catalog, &entry);
    }
    if host.flow_suspend_is_entry(catalog, &entry) {
        return host.flow_suspend_resolve(catalog, state, &entry);
    }
    if host.events_player_speed_is_inherent_program(&entry.object.program) {
        host.events_player_speed_validate_stack(state, catalog, &entry)?;
        host.events_player_speed_resolve_increase(state, catalog, &entry)?;
        return finish_resolution(host, catalog, state, &entry, true);
    }
    if !entry.targets_checked {
        if entry.object.kind == StackKind::TriggeredAbility
            && let Some(cost) = entry.ward_payment
        {
            let events::TriggerContext::Ward { against: target_spell, .. } = entry.trigger_context
            else {
                return Err(invalid_state("Ward trigger lost its bound action"));
            };
            let ward_source = entry
                .object
                .source
                .ok_or_else(|| invalid_state("Ward trigger has no source permanent"))?;
            let Some(target_entry) = stack(state)
                .iter()
                .take(stack(state).len().saturating_sub(1))
                .find(|item| item.id == target_spell)
            else {
                return finish_resolution(host, catalog, state, &entry, true);
            };
            let payer = target_entry.object.controller;
            let request = np_rules_state_data::actions::WardPaymentRequest {
                resolving: entry.id,
                target_spell,
                payer,
                ward_source,
                cost,
            };
            state
                .scheduler
                .stack
                .last_mut()
                .ok_or_else(|| invalid_state("Resolving item disappeared"))?
                .targets_checked = true;
            return Ok(Work::Issue(
                payer,
                PendingKind::WardPayment(Box::new(request)),
            ));
        }
        if entry.object.kind == StackKind::TriggeredAbility
            && !host.events_intervening_condition_holds(state, catalog, &entry)?
        {
            state.scheduler.stack.pop();
            let terminal = record_stack_terminal(host, catalog,
                state,
                &entry,
                None,
                SchedulerEvent::StackTriggerConditionFailed { stack: entry.id },
            )?;
            return Ok(check_resolution_priority(state, terminal));
        }
        let bestow = entry.object.kind == StackKind::Spell
            && entry.object.source.is_some_and(|source|
                state.object(source).is_ok_and(|card| card.is_bestowed()));
        let targets_legal = host.effects_validate_resolution_targets(state, catalog, &entry)?;
        if !targets_legal && !bestow {
            return finish_resolution(host, catalog, state, &entry, false);
        }
        state
            .scheduler
            .stack
            .last_mut()
            .ok_or_else(|| invalid_state("Resolving item disappeared"))?
            .targets_checked = true;
        entry.targets_checked = true;
        host.effects_spell_names_begin_resolution(state, catalog, &entry)?;
        if bestow {
            let source = entry.object.source.ok_or_else(|| invalid_state("Bestow lost its source"))?;
            if !targets_legal {
                host.state_end_bestow_on_stack(state, source)?;
            }
            return finish_resolution(host, catalog, state, &entry, true);
        }
        if matches!(
            entry.object.kind,
            StackKind::ActivatedAbility | StackKind::TriggeredAbility
        ) && let (Some(source), Some(ability_id)) = (
            entry.object.source,
            entry.object.program.ability.as_deref(),
        ) {
            host.state_record_ability_resolution(state, source, ability_id);
        }
    }
    if let Some(plan) = host.flow_top_library_plan(catalog, &entry) {
        return host.flow_top_library_begin(state, catalog, &entry, plan);
    }
    if host.flow_runestone_is_room(catalog, &entry) {
        return host.flow_runestone_begin(state, catalog, &entry);
    }
    let progress = host.effects_resolve_next_instruction(state, catalog, &entry)?;
    finish_instruction(host, catalog, state, &entry, progress)
}

fn finish_instruction(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    progress: EffectProgress,
) -> Result<Work, Error> {
    let terminal = state.result().is_some();
    let live = state
        .scheduler
        .stack
        .last_mut()
        .filter(|live| {
            if &**live == entry {
                return true;
            }
            // `CounterStackTarget` / `CounterStackFollowup` persist the countered
            // spell snapshot directly onto the live resolving stack entry.
            if entry.counter_target_snapshot.is_none() && live.counter_target_snapshot.is_some() {
                let mut expected = entry.clone();
                expected.counter_target_snapshot = live.counter_target_snapshot.clone();
                return &**live == &expected;
            }
            false
        })
        .ok_or_else(|| invalid_state("Effect parent changed while resolving"))?;
    // The outcome ends the game immediately, before any further instruction,
    // stack movement or priority grant.
    if terminal {
        for seat in apnap_order(state) {
            policies::retire_native_yield(state, seat);
        }
        return Ok(Work::Done);
    }
    match progress {
        EffectProgress::Complete(InstructionOutcome::TargetLoses(seat)) => {
            use crate::game::artifacts::Operation;
            use crate::game::wire::Target;
            if entry.object.kind != StackKind::ActivatedAbility || !live.targets_checked
                || live.instruction != 0 || live.previous_effect_result.is_some()
                || entry.object.targets != [Target::Player { seat }]
                || !entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                    .is_some_and(|ability| ability.instructions == [Operation::LoseTargetPlayer])
            {
                return Err(invalid_state("target player loss requires the resolving activation and its target"));
            }
            let next = finish_resolution(host, catalog, state, entry, true)?;
            if super::stabilization::eliminate_caused(host, catalog, state, &[seat], effect_cause(entry))? {
                Ok(Work::Done)
            } else {
                Ok(next)
            }
        }
        EffectProgress::Complete(InstructionOutcome::ControllerLoses) => {
            let controller = entry.object.controller;
            let instructions = entry.object.program.ability.as_deref()
                .and_then(|id| catalog.ability(id)).map(|ability| ability.instructions.as_slice());
            let upkeep = instructions.is_some_and(|body|
                matches!(body, [payment] if payment.is_upkeep_loss_payment()));
            let granted_turn = instructions.is_some_and(|body| matches!(body,
                [crate::game::artifacts::Operation::LoseControllerAtGrantedEndStep]))
                && entry.object.targets.is_empty()
                && host.events_granted_turn_loss_firing(state, entry);
            if entry.object.kind != StackKind::TriggeredAbility || !entry.targets_checked
                || entry.instruction != 0 || entry.previous_effect_result.is_some()
                || !(upkeep || granted_turn)
            {
                return Err(invalid_state("controller loss requires its exact resolving trigger"));
            }
            let next = finish_resolution(host, catalog, state, entry, true)?;
            let cause = if granted_turn { effect_cause(entry) } else { None };
            if super::stabilization::eliminate_caused(host, catalog, state, &[controller], cause)? {
                Ok(Work::Done)
            } else {
                Ok(next)
            }
        }
        EffectProgress::Complete(InstructionOutcome::Exhausted) => {
            if live.previous_effect_result.is_some() {
                return Err(invalid_state(
                    "Resolution left a committed child result unused",
                ));
            }
            finish_resolution(host, catalog, state, entry, true)
        }
        EffectProgress::Complete(InstructionOutcome::Applied | InstructionOutcome::Skipped) => {
            advance_instruction(live, None)
        }
        EffectProgress::CompleteWithReceipt {
            outcome: InstructionOutcome::Applied,
            receipt,
        } => advance_instruction(live, Some(receipt)),
        EffectProgress::CompleteWithReceipt { .. } => Err(invalid_state(
            "Uncommitted instruction returned a result receipt",
        )),
        EffectProgress::Pending(decision) => {
            if decision.actor != host.effects_continuation_actor(&decision.continuation) {
                return Err(invalid_state(
                    "Suspended effect disagrees with its choice actor",
                ));
            }
            Ok(Work::Issue(
                decision.actor,
                PendingKind::Effect(Box::new(decision.continuation)),
            ))
        }
    }
}

fn advance_instruction(
    live: &mut StackEntry,
    result: Option<np_rules_state_data::effects::EffectResultReceipt>,
) -> Result<Work, Error> {
    live.instruction = live
        .instruction
        .checked_add(1)
        .ok_or_else(|| invalid_state("Instruction cursor exhausted"))?;
    live.previous_effect_result = result;
    Ok(Work::Resolve)
}

pub fn finish_resolution(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    resolved: bool,
) -> Result<Work, Error> {
    if stack(state).last() != Some(entry)
        && !(resolved && (host.flow_child_cast_is_parent(state, entry)
            || host.flow_child_cast_is_closed_cohort_parent(state, entry)))
    {
        return Err(invalid_state("No matching resolving parent"));
    }
    if resolved && let Some(arrival) = host.effects_terminal_source_arrival(state, catalog, entry)? {
        // The last instruction already moved this exact stack incarnation.
        // Retire against its committed arrival instead of proposing a second move.
        return retire_resolved_stack(host, catalog, state, entry, Some(&arrival), true);
    }
    let arrival = if entry.object.kind == StackKind::Spell {
        let artifact = catalog.card(&entry.object.program.card).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Resolving card definition is missing",
            )
        })?;
        let destination = if resolved {
            host.actions_spell_default_destination(state, catalog, entry)?
        } else {
            Zone::Graveyard
        };
        let rebound_exile = resolved
            && destination == Zone::Graveyard
            && catalog.schema_version() >= 6
            && super::placement::pending_stack_placement_hooks(host, catalog, state, entry)
                .rebound_on_resolution;
        let destination = if rebound_exile {
            Zone::Exile
        } else {
            destination
        };
        let permanent = destination == Zone::Battlefield;
        let controller = permanent.then_some(entry.object.controller);
        let active_enchant = entry.object.source
            .and_then(|source| state.object(source).ok())
            .and_then(|source| host.attachments_live_aura_enchant(catalog, artifact, source));
        let bestowed = entry.object.source
            .and_then(|source| state.object(source).ok())
            .and_then(|source| host.attachments_bestowed_enchant(catalog, source));
        let enchant = active_enchant.or(bestowed);
        let arrival = if permanent && host.actions_is_disguised_spell(state, entry) {
            let proposal = spell_proposal(state, entry, destination, controller)?;
            host.events_resolve_disguised_spell(state, catalog, entry, proposal)?
        } else if permanent && let Some(enchant) = enchant {
            return enter_aura_spell(host, catalog, state, entry, &enchant);
        } else if permanent {
            let proposal = spell_proposal(state, entry, destination, controller)?;
            let options = host.actions_sneak_resolution_options(state, entry, proposal.object)?;
            match host.events_prepare_zone_with_options(state, catalog, vec![proposal], options)? {
                ZoneProgress::Complete(draft) => {
                    commit_spell_arrival(host, state, catalog, entry, draft)?
                }
                ZoneProgress::Awaiting(zone) => {
                    return hold_entry(EntryFrame {
                        resume: EntryResume::Spell {
                            stack: entry.id,
                            source: proposal.object,
                            instruction: entry.instruction,
                        },
                        zone,
                    });
                }
            }
        } else if rebound_exile {
            let proposal = spell_proposal(state, entry, destination, controller)?;
            let source = proposal.object;
            let cause = if catalog.schema_version() >= 5 {
                entry.action_announcement
            } else {
                None
            };
            let ZoneProgress::Complete(draft) = host.events_prepare_zone_with_options(
                state,
                catalog,
                vec![proposal],
                events::ZoneOptions {
                    cause,
                    ..events::ZoneOptions::default()
                },
            )?
            else {
                return Err(invalid_state(
                    "Rebound exile encountered an unresolved zone replacement choice",
                ));
            };
            let demands =
                std::collections::BTreeMap::from([(source, false)]);
            let arrival = host.events_commit_zone_change_with_demands(state, catalog, draft, demands)?
                .pop()
                .ok_or_else(|| invalid_state("Rebound exile has no committed arrival"))?;
            if arrival.destination == Zone::Exile {
                let mark = state.object(arrival.object).ok().and_then(|card| {
                    (card.kind == crate::game::state::ObjectKind::Card
                        && !card.face_down
                        && host.state_exile_designation(state, arrival.object).is_none()
                        && state.player(card.owner).is_ok_and(|player| player.in_game))
                    .then_some(card.owner)
                });
                if let Some(owner) = mark {
                    host.state_mark_exile_designation(state, 
                        owner,
                        arrival.object,
                        crate::game::state::ExileDesignationKind::Rebound,
                    )?;
                    let proof = host.events_publish_face_up_exile_with_duration(
                        state,
                        owner,
                        std::slice::from_ref(&arrival),
                        entry.action_announcement,
                        crate::game::state::PermittedPlayPrice::PrintedOrWithoutBaseManaCost,
                        crate::game::state::PlayPermissionDuration::ReboundNextUpkeep,
                    )?;
                    if !&proof.arrivals.is_empty() {
                        host.state_bank_play_permissions(state, &proof)?;
                    }
                }
            }
            arrival
        } else {
            move_spell_card(host, catalog, state, entry, destination, controller)?
        };
        Some(arrival)
    } else {
        None
    };
    retire_resolved_stack(host, catalog, state, entry, arrival.as_ref(), resolved)
}

fn retire_resolved_stack(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    arrival: Option<&ZoneArrival>,
    resolved: bool,
) -> Result<Work, Error> {
    let index = if stack(state).last() == Some(entry) {
        stack(state).len() - 1
    } else if resolved && host.flow_child_cast_is_closed_cohort_parent(state, entry) {
        stack(state).iter().position(|parent| parent == entry)
            .ok_or_else(|| invalid_state("Resolving cohort parent disappeared during retirement"))?
    } else if resolved && host.flow_child_cast_is_parent(state, entry) {
        stack(state).len() - 2
    } else {
        return Err(invalid_state("No matching parent to retire"));
    };
    if resolved {
        host.effects_spell_names_finish_resolution(state, entry)?;
    }
    let id = entry.id;
    state.scheduler.stack.remove(index);
    let terminal = record_stack_terminal(host, catalog,
        state,
        entry,
        arrival,
        if resolved {
            SchedulerEvent::StackResolved { stack: id }
        } else {
            SchedulerEvent::StackFizzled { stack: id }
        },
    )?;
    Ok(check_resolution_priority(state, terminal))
}

pub fn record_stack_terminal(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    arrival: Option<&ZoneArrival>,
    terminal: SchedulerEvent,
) -> Result<events::EventId, Error> {
    let terminal = host.events_emit(state, events::EventKind::Scheduler(terminal))?;
    if catalog.schema_version() >= 5 {
        placement::validate_terminal_public_announcement(host, catalog, state, entry, arrival)?;
        if arrival.is_some_and(|arrival| entry.object.source != Some(arrival.previous)) {
            return Err(invalid_state(
                "Stack retirement does not match its physical arrival",
            ));
        }
        let conclusion = StackConclusion {
            stack: entry.id,
            controller: entry.object.controller,
            kind: entry.object.kind,
            announcement: entry.public_announcement,
            source: entry.object.source,
            arrival: arrival.map(|arrival| arrival.event),
            effect_cause: effect_cause(entry),
        };
        host.events_emit_caused(
            state,
            terminal,
            events::EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }),
        )?;
    }
    Ok(terminal)
}

fn commit_spell_arrival(
    host: &dyn SchedulerCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    draft: ZoneDraft,
) -> Result<ZoneArrival, Error> {
    let arrival = if catalog.schema_version() >= 5 {
        host.events_commit_stack_spell_zone(state, catalog, entry, draft, None)?
    } else {
        host.events_commit_zone_change(state, catalog, draft)?
            .into_iter()
            .next()
            .ok_or_else(|| invalid_state("Spell placement lost its arrival"))?
    };
    Ok(arrival)
}

fn hold_entry(frame: EntryFrame) -> Result<Work, Error> {
    Ok(Work::Issue(
        frame.zone.choice.actor,
        PendingKind::Entry(Box::new(frame)),
    ))
}

fn resume_entry(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    frame: EntryFrame,
    selection: &Selection,
) -> Result<Work, Error> {
    host.flow_entry_validate(&frame, catalog, state, actor)?;
    let answer = host.flow_entry_decode_zone_choice(&frame.zone.choice, selection)?;
    let EntryFrame { zone, resume } = frame;
    match host.events_resume_zone_change(state, catalog, zone, answer)? {
        ZoneProgress::Awaiting(zone) => hold_entry(EntryFrame { zone, resume }),
        ZoneProgress::Complete(draft) => match resume {
            EntryResume::Land { announcement, .. } => {
                let anchor = announcement.actor;
                let context = priority_context(state, anchor);
                let event = host.actions_commit_land_play(state, catalog, context, &announcement, draft)?;
                placement::publish_action(host, catalog, state, None, vec![event], None, None, None, Vec::new())?;
                Ok(Work::Check(AfterChecks::RetainedPriority { anchor }))
            }
            EntryResume::Spell { stack, .. } => {
                let entry = super::stack(state)
                    .last()
                    .filter(|entry| entry.id == stack)
                    .cloned()
                    .ok_or_else(|| invalid_state("Held spell no longer resolves"))?;
                let arrival = if let Some(enchant) = spell_aura_enchant(host, catalog, state, &entry) {
                    commit_aura_spell_arrival(host, catalog, state, &entry, &enchant, draft)?
                } else {
                    commit_spell_arrival(host, state, catalog, &entry, draft)?
                };
                retire_resolved_stack(host, catalog, state, &entry, Some(&arrival), true)
            }
            EntryResume::TurnDraw { actor, beginning, remaining, .. } => {
                if let Some(work) = commit_turn_draw(host, catalog, state, actor, beginning, remaining, Some(draft))? {
                    return Ok(work);
                }
                draw_step_remaining(host, catalog, state, actor, beginning, remaining)
            }
        },
    }
}

/// Return the announced spell without countering it. The ordinary stack
/// zone owner still applies departures such as flashback exile.
pub fn return_spell_to_hand(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,
) -> Result<bool, Error> {
    move_spell_by_effect(host, catalog, state, resolving, target,
        crate::game::artifacts::instruction::MixedOwnerDestination::Hand)
}

pub fn move_spell_by_effect(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,
    destination: crate::game::artifacts::instruction::MixedOwnerDestination,
) -> Result<bool, Error> {
    use crate::game::wire::Target;
    if catalog.schema_version() < 6 || target == resolving.id || !resolving.targets_checked
        || stack(state).last() != Some(resolving)
        || !resolving.object.targets.contains(&Target::Stack { stack: target })
    {
        return Err(invalid_state("spell return is outside its checked stack binding"));
    }
    let Some(index) = stack(state).iter().position(|item| item.id == target) else {
        return Ok(false);
    };
    let item = stack(state)[index].clone();
    if item.object.kind != StackKind::Spell {
        return Err(invalid_state("spell return cannot remove an ability"));
    }
    placement::validate_public_announcement(host, catalog, state, &item)?;
    let (zone, position) = destination.zone_and_position();
    let proposal = spell_proposal(state, &item, zone, None)?;
    let arrival = host.events_move_stack_spell_zone_positioned(state, catalog, &item, proposal, position)?;
    state.scheduler.stack.remove(index);
    record_stack_terminal(host, catalog, state, &item, Some(&arrival),
        SchedulerEvent::StackRemovedByEffect { stack: target, by: resolving.id })?;
    Ok(true)
}

pub fn counter_stack(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    host.effects_authorize_stack_counter_target(state, catalog, resolving, target)?;
    commit_countered_stack_action(host, catalog, state, resolving, target)
}

pub fn counter_context_stack(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    host.effects_authorize_context_stack_counter_target(state, catalog, resolving, target)?;
    commit_countered_stack_action(host, catalog, state, resolving, target)
}

pub fn commit_countered_stack_action(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    let Some((index, countered)) = stack(state)
        .iter()
        .enumerate()
        .find(|(_, item)| item.id == target)
        .map(|(index, item)| (index, item.clone()))
    else {
        return Ok(false);
    };
    let arrival = match countered.object.kind {
        StackKind::Spell => {
            if host.actions_sealed_counter_prohibition(state, &countered)
                || host.actions_paid_mana_counter_prohibition(state, &countered)
                || host.state_next_cast_is_uncounterable(state, &countered) {
                return Ok(false);
            }
            Some(move_spell_card(host, catalog,
                state,
                &countered,
                Zone::Graveyard,
                None,
            )?)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => None,
    };
    state.scheduler.stack.remove(index);
    record_stack_terminal(host, catalog,
        state,
        &countered,
        arrival.as_ref(),
        SchedulerEvent::StackCountered {
            stack: target,
            by: resolving.id,
        },
    )?;
    Ok(true)
}

fn move_spell_card(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    destination: Zone,
    controller: Option<SeatId>,
) -> Result<ZoneArrival, Error> {
    let proposal = spell_proposal(state, entry, destination, controller)?;
    Ok(host.events_move_stack_spell_zone(
        state, catalog, entry, proposal,
    )?)
}

fn spell_proposal(
    state: &State,
    entry: &StackEntry,
    destination: Zone,
    controller: Option<SeatId>,
) -> Result<ZoneProposal, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Spell has no source card"))?;
    let proposal = zone_proposal_for_object(state, source, destination, controller)?;
    if proposal.origin != Zone::Stack {
        return Err(invalid_state("Spell source is no longer on the stack"));
    }
    Ok(proposal)
}

pub fn spell_aura_enchant(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &State, entry: &StackEntry,
) -> Option<crate::game::artifacts::AuraEnchant> {
    let source = state.object(entry.object.source?).ok()?;
    host.attachments_live_aura_enchant(catalog, catalog.card(&entry.object.program.card)?, source)
        .or_else(|| host.attachments_bestowed_enchant(catalog, source))
}

pub fn prepare_aura_spell_placement(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
) -> Result<crate::host::AuraEntryProgress, Error> {
    use crate::host::AuraEntry;
    use crate::game::wire::Target;

    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Aura has no stack incarnation"))?;
    let recipient = match entry.object.targets.as_slice() {
        [Target::Object { object }] => AuraEntry::SpellTarget(*object),
        [Target::Player { seat }] => AuraEntry::SpellTargetPlayer(*seat),
        _ => return Err(invalid_state("Aura does not bind one chosen recipient")),
    };
    host.attachments_prepare_aura_entry(state, catalog, enchant, source, entry.object.controller, recipient)
}

fn enter_aura_spell(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
) -> Result<Work, Error> {
    use crate::host::{AuraEntryFailure, AuraEntryProgress};

    match prepare_aura_spell_placement(host, catalog, state, entry, enchant)? {
        AuraEntryProgress::Attach(_) => {
            let proposal = spell_proposal(state, entry, Zone::Battlefield, Some(entry.object.controller))?;
            match host.events_prepare_zone_with_options(state, catalog, vec![proposal], Default::default())? {
                ZoneProgress::Complete(draft) => {
                    let arrival = commit_aura_spell_arrival(host, catalog, state, entry, enchant, draft)?;
                    retire_resolved_stack(host, catalog, state, entry, Some(&arrival), true)
                }
                ZoneProgress::Awaiting(zone) => hold_entry(EntryFrame {
                    resume: EntryResume::Spell { stack: entry.id, source: proposal.object, instruction: entry.instruction },
                    zone,
                }),
            }
        }
        AuraEntryProgress::NoEntry(AuraEntryFailure::StackToOwnersGraveyard) => {
            let arrival = move_spell_card(host, catalog, state, entry, Zone::Graveyard, None)?;
            retire_resolved_stack(host, catalog, state, entry, Some(&arrival), true)
        }
        _ => Err(invalid_state("A targeted Aura spell cannot choose an additional attachment")),
    }
}

fn commit_aura_spell_arrival(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog, state: &mut State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
    draft: ZoneDraft,
) -> Result<ZoneArrival, Error> {
    use crate::host::AuraEntryProgress;
    let source = entry.object.source.ok_or_else(|| invalid_state("Aura has no stack incarnation"))?;
    if !host.events_single_battlefield_arrival_controller(&draft, source, entry.object.controller) {
        return commit_spell_arrival(host, state, catalog, entry, draft);
    }
    let AuraEntryProgress::Attach(attachment) = prepare_aura_spell_placement(host, catalog, state, entry, enchant)?
        else { return Err(invalid_state("Aura spell entry lost its exact chosen recipient")); };
    let arrival = host.events_commit_stack_spell_zone(state, catalog, entry, draft, Some((enchant, attachment)))?;
    Ok(arrival)
}


fn effect_cause(entry: &StackEntry) -> Option<events::EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

fn zone_proposal_for_object(
    state: &State,
    object: ObjectRef,
    destination: Zone,
    controller: Option<SeatId>,
) -> Result<ZoneProposal, Error> {
    let card = state.object(object)?;
    Ok(ZoneProposal {
        object,
        origin: card.zone,
        owner: card.owner,
        destination,
        controller,
        discard_actor: None,
    })
}






#[cfg(test)]
mod tests {
    use super::read_ahead_allows_chapter_trigger;

    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn stun_counter_untap_partition_follows_cr_122_1d() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn ward_resolve_one_issues_payment_and_resolves_when_bound_item_is_gone() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn siege_queues_one_defeat_and_casts_the_exact_reverse_for_the_trigger_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn runestone_reuses_the_phyrexian_choice_and_required_discard_on_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn runestone_offers_the_bound_awaken_program_at_its_alternate_price() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn copied_runestone_uses_the_copiers_library_and_restores_the_paid_child() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn runestone_declared_land_back_face_replacement_and_paid_child_resume() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn mad_wizard_declares_the_actual_drawn_spells_target_and_replays() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn copied_mad_wizard_keeps_each_copiers_draw_and_child_authority_separate() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dungeon_entry_places_ordinary_trigger_before_resolution_and_replays() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dungeon_targeted_room_uses_placement_and_skips_with_no_legal_creature() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dungeon_apnap_preserves_owner_order_and_rejects_a_duplicate_permutation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dungeon_final_room_waits_for_originals_not_copies_and_uses_distinct_visits() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn counter_stack_counters_non_spell_ability_without_zone_move() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn distinct_mode_history_survives_repeated_cleanup_until_the_next_turn() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn finish_cleanup_expires_end_of_turn_control_effect() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_step_rules_prohibit_source_and_allow_other_player_additional() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attached_untap_step_rule_follows_the_current_attachment() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attached_untap_monarch_exception_uses_the_subject_controller_after_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn next_turn_fixed_modifier_expires_on_creators_turn_after_control_transfer() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn tapped_source_modifier_ends_on_untap_and_survives_control_change_and_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn next_untap_land_prohibition_reads_live_control_and_spares_the_stun_counter() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn controlled_untap_lock_survives_untap_and_replay_but_not_control_loss() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_lock_blocks_untap_while_source_remains_tapped() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_lock_releases_permanently_when_source_untaps_even_if_retapped() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_lock_releases_when_source_leaves_battlefield_or_phases_out() {}

    #[test]
    fn read_ahead_entry_turn_suppresses_non_exact_chapters_per_cr_702_155a() {
        // Invalid chapter 0 never triggers.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 0, 1, 0));

        // Entry turn with Read Ahead: only the exact chosen chapter triggers on entry.
        for chosen in 1u32..=3 {
            for ch in 1u8..=3 {
                let triggers = read_ahead_allows_chapter_trigger(true, Some(3), 3, 0, chosen, ch);
                assert_eq!(triggers, u32::from(ch) == chosen);
            }
        }

        // Same turn, +1 lore increment (2 -> 3) triggers chapter 3.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 2, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 3, 2, 3, 3));

        // Same turn, overshoot jump (1 -> 3) suppresses chapter 2, triggers chapter 3.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 1, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 3, 1, 3, 3));

        // Subsequent turn: normal CR 714.2b progression triggers all crossed chapters.
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 4, 1, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 4, 1, 3, 3));
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 4, 2, 3, 2));

        // Non-Read-Ahead Saga uses normal CR 714.2b progression even on its entry turn.
        assert!(read_ahead_allows_chapter_trigger(false, Some(3), 3, 0, 2, 1));
        assert!(read_ahead_allows_chapter_trigger(false, Some(3), 3, 0, 2, 2));

        // Pure replay determinism.
        let a = read_ahead_allows_chapter_trigger(true, Some(5), 5, 0, 2, 1);
        let b = read_ahead_allows_chapter_trigger(true, Some(5), 5, 0, 2, 1);
        assert_eq!(a, b);
    }
}
