use crate::game::artifacts::CardDefinitionExt as _;
use crate::game::effects::cast_permissions::StaticCastRuleSpecRuntime;
use super::choices::{
    action_allowed_under_split_second, cleanup_discard_count, decode_damage_replacement,
    decode_destruction_replacement, objects_for, priority_context, selected_commander_move,
    selected_sba, selected_trigger_order, stack_has_split_second,
};
use super::entry::{EntryFrame, EntryResume, decode_zone_choice};
use super::opening::{
    BOTTOM, BottomCohort, BottomReply, bottom_timing, mulligan_penalty, validate_objects,
};
use super::placement;
use super::MulliganBottomTiming;
use super::policies;
use super::stabilization::{
    after_commit, check_priority, check_resolution_priority, continue_sba, eliminate,
    retire_priority, settle,
};
use super::turn::{
    directed_from, drive_boundary, initialize_v6_agenda, record_turn_entry, successor_step,
};
use super::turn_agenda::{DelayedCleanupKind, SkippableBoundary, TurnBoundary};
use super::types::{AfterChecks, OpeningRound, PendingDecision, PendingKind};
use super::{
    NativeDecisionReceipt, SchedulerEvent, StackConclusion, StackEntry, StackKind, Step,
    active_player, apnap_order, draw, draw_opening, increment, invalid_state, issue, live, record,
    stack, turn,
};
use crate::game::actions;
use crate::game::artifacts::{
    Catalog, CounterKind, TurnStepSkipTarget, UntapPublicCondition, UntapStepRule,
    UntapStepRuleKind, UntapSubject,
};
use crate::game::combat::{self, CombatPrompt};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{self, DamageProgress, EventKind, Trigger, ZoneArrival, ZoneProgress, ZoneProposal};
use crate::game::layers;
use crate::game::sba;
use crate::game::state::{
    AttachmentTarget, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{Action, Error, ErrorCode, Offer, Selection};
use crate::priority::{RoundAdvance, announce_priority_pass, plan_consecutive_pass};
use serde::{Deserialize, Serialize};

pub(in crate::game) const DRIVE_GUARD_LIMIT: u32 = 4096;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(in crate::game) enum Work {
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

pub(in crate::game) enum DriveOutcome {
    Settled,
    Suspended(Work),
}

pub(super) fn drive(catalog: &Catalog, state: &mut State, work: Work) -> Result<(), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.drive");
    // The guard rejects invalid internal repetition. It never manufactures an outcome.
    let mut guard_used = 0u32;
    match drive_budgeted(catalog, state, work, DRIVE_GUARD_LIMIT, &mut guard_used)? {
        (DriveOutcome::Settled, _) => Ok(()),
        (DriveOutcome::Suspended(_), _) => Err(invalid_state(
            "Automatic gameplay transitions did not settle",
        )),
    }
}

pub(in crate::game) fn drive_budgeted(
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
            Work::Priority(actor) => policies::open_priority(catalog, state, actor)?,
            Work::OpenRound => open_round(state)?,
            Work::ContinueOpening => continue_opening(catalog, state)?,
            Work::BeginTurn { fixture } => begin_turn(catalog, state, fixture)?,
            Work::Enter(step) => enter_step(catalog, state, step)?,
            Work::Resolve => resolve_one(catalog, state)?,
            Work::DamageAssignments => damage_assignments(catalog, state)?,
            Work::Check(resume) => settle(catalog, state, resume)?,
            Work::PlaceWaiting { resume, recheck } => {
                placement::place_waiting(catalog, state, resume, recheck)?
            }
            Work::PlaceBatch { triggers, resume } => {
                placement::place_batch(catalog, state, triggers, resume)?
            }
            Work::Done => return Ok((DriveOutcome::Settled, used)),
        };
    }
}

pub(super) fn run_response(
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
        PendingKind::Opening => opening_response(catalog, state, actor, &offer.action, selection),
        PendingKind::OpeningBottom => opening_bottom_response(state, actor, selection),
        PendingKind::Priority => {
            let yield_acceptance = if offer.action == Action::Pass {
                policies::apply_pass_controls(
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
            priority_response(catalog, state, grant, offer, selection, yield_acceptance)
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
                    let proposal = ZoneProposal::for_object(state, card, Zone::Graveyard, None)?;
                    proposal.with_discard_actor(actor)
                })
                .collect::<Result<Vec<_>, _>>()?;
            let arrivals = events::move_zones(state, catalog, proposals)?;
            if !arrivals.is_empty() {
                events::publish_effect_discard(state, catalog, actor, actor, &arrivals, None)?;
            }
            finish_cleanup(catalog, state)
        }
        PendingKind::Combat { prompt, remaining } => {
            combat::submit(catalog, state, actor, prompt, selection)?;
            match prompt {
                CombatPrompt::Attackers => Ok(check_priority(active_player(state))),
                CombatPrompt::Blockers => next_blocker(catalog, state, &remaining),
                CombatPrompt::Damage => Ok(Work::DamageAssignments),
            }
        }
        PendingKind::ManaRetention(request) => {
            super::mana_retention::respond(catalog, state, actor, request, selection)
        }
        PendingKind::CombatReplacement(continuation) => {
            let selected = decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, *continuation, selected)?;
            finish_combat_damage(catalog, state, progress)
        }
        PendingKind::Effect(continuation) => {
            let entry = stack(state)
                .last()
                .cloned()
                .ok_or_else(|| invalid_state("Effect parent is missing"))?;
            let accepted = grant.clone();
            let progress = effects::resume_instruction(
                state,
                catalog,
                &entry,
                *continuation,
                selection,
                grant,
            )?;
            if stack(state).last() != Some(&entry)
                && super::child_cast::is_parent(state, &entry)
            {
                if !matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied))
                    || !super::child_cast::accepted(state, &entry, &accepted)
                {
                    return Err(invalid_state("Child cast lost its terminating parent decision"));
                }
                // Parent bookkeeping is complete. Retire the parent in place,
                // leaving the child and waiting triggers in normal stack order.
                return finish_resolution(catalog, state, &entry, true);
            }
            finish_instruction(catalog, state, &entry, progress)
        }
        PendingKind::TopLibraryCast(window) => {
            super::top_library_cast::respond(state, catalog, *window, offer, selection, &grant)
        }
        PendingKind::Runestone(window) => {
            super::runestone::respond(state, catalog, *window, offer, selection, &grant)
        }
        PendingKind::MiracleReveal(frame) => {
            frame.validate(state, catalog, actor)?;
            frame.request.respond(state, catalog, actor, selection)?;
            draw_step_remaining(catalog, state, actor, frame.beginning, frame.remaining)
        }
        PendingKind::MiracleCast { parent } => {
            super::miracle::respond(state, catalog, parent, offer, selection, &grant)
        }
        PendingKind::CascadeCast { parent, scan } => {
            super::cascade::respond(state, catalog, parent, scan, offer, selection, &grant)
        }
        PendingKind::SiegeDefeat(decision) => {
            super::siege::respond(state, catalog, *decision, offer, selection, &grant)
        }
        PendingKind::SuspendCast { parent } => {
            super::suspend::respond(state, catalog, parent, offer, selection, &grant)
        }
        PendingKind::Entry(frame) => resume_entry(catalog, state, actor, *frame, selection),
        PendingKind::WardPayment(request) => {
            let entry = stack(state)
                .last()
                .cloned()
                .ok_or_else(|| invalid_state("Ward payment has no resolving trigger"))?;
            if !entry.targets_checked || request.payer != actor || request.resolving != entry.id {
                return Err(invalid_state("Ward payment changed its resolving trigger or payer"));
            }
            let outcome = actions::submit_ward_payment(state, catalog, &request, selection)?;
            let paid = matches!(outcome, actions::WardResolutionOutcome::Paid(_));
            let cause = events::journal(state).iter().rev().find(|row| {
                matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                    if stack == entry.id)
            }).map(|row| row.id).ok_or_else(|| invalid_state("Ward answer lost its stack placement"))?;
            events::emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::WardAnswered {
                ward: entry.id, against: request.target_spell, payer: actor, paid,
            }))?;
            if let actions::WardResolutionOutcome::CounterSpell { target_spell } = outcome {
                commit_countered_stack_action(catalog, state, &entry, target_spell)?;
            }
            retire_resolved_stack(catalog, state, &entry, None, true)
        }
        PendingKind::CommanderZone { request, resume } => {
            let order = apnap_order(state);
            let committed = sba::complete_commander_zone(
                catalog,
                state,
                &order,
                request,
                selected_commander_move(selection)?,
            )?;
            after_commit(catalog, state, resume, committed)
        }
        PendingKind::StateBased {
            continuation,
            resume,
        } => {
            let selection = selected_sba(sba::choice(&continuation), selection)?;
            let order = apnap_order(state);
            let progress = sba::resume(catalog, state, &order, *continuation, selection)?;
            continue_sba(catalog, state, resume, progress)
        }
        PendingKind::StateBasedDestruction {
            continuation,
            resume,
        } => {
            let selected =
                decode_destruction_replacement(sba::destruction_choice(&continuation), selection)?;
            let progress = sba::resume_destruction(
                catalog,
                state,
                &apnap_order(state),
                *continuation,
                selected,
            )?;
            continue_sba(catalog, state, resume, progress)
        }
        PendingKind::TriggerOrder { request, resume } => {
            let ordered = selected_trigger_order(&request, selection)?;
            placement::order_batch(state, &request, &ordered, resume)
        }
        PendingKind::TriggerTarget {
            trigger,
            remaining,
            resume,
        } => placement::resume_target(catalog, state, *trigger, remaining, resume, selection),
    }
}

fn open_round(state: &mut State) -> Result<Work, Error> {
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
    record(state, SchedulerEvent::MulliganRound { round: number })?;
    Ok(Work::ContinueOpening)
}

fn opening_response(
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
            match bottom_timing(state) {
                MulliganBottomTiming::AtKeep if mulligan_penalty(state, seat)? > 0 => {
                    return open_bottom_cohort(state, vec![seat]);
                }
                MulliganBottomTiming::NativeCombinedKeep if mulligan_penalty(state, seat)? > 0 => {
                    let cards = objects_for(selection, BOTTOM)?;
                    validate_objects(state, seat, &cards)?;
                    state.bottom_hand(seat, &cards)?;
                }
                _ => {}
            }
            finish_keep(state, seat)?;
        }
        Action::Mulligan => {
            let round = state.scheduler.opening.number;
            state.scheduler.opening.redrawing.push(seat);
            record(state, SchedulerEvent::MulliganDeclared { seat, round })?;
        }
        Action::Choose => {
            super::opening_hand_redraw::commit(state, catalog, seat, selection)?;
            return Ok(Work::ContinueOpening);
        }
        _ => return Err(invalid_state("Unexpected opening action")),
    }
    state.scheduler.opening.remaining.remove(0);
    Ok(Work::ContinueOpening)
}

fn finish_keep(state: &mut State, seat: SeatId) -> Result<(), Error> {
    state.player_mut(seat)?.kept_hand = true;
    let cards = state.objects_in(seat, Zone::Hand).len();
    record(state, SchedulerEvent::Kept { seat, cards })
}

fn open_bottom_cohort(state: &mut State, actors: Vec<SeatId>) -> Result<Work, Error> {
    if state.scheduler.opening.bottom.is_some() {
        return Err(invalid_state("An opening bottom cohort is already live"));
    }
    let cohort = BottomCohort { actors, responses: Vec::new() };
    let actor = cohort.next_actor().ok_or_else(|| invalid_state("Empty mulligan bottom cohort"))?;
    cohort.validate(state, actor)?;
    state.scheduler.opening.bottom = Some(cohort);
    Ok(Work::Issue(actor, PendingKind::OpeningBottom))
}

fn opening_bottom_response(
    state: &mut State,
    actor: SeatId,
    selection: &Selection,
) -> Result<Work, Error> {
    let mut cohort = state.scheduler.opening.bottom.take()
        .ok_or_else(|| invalid_state("Opening bottom reply has no active cohort"))?;
    cohort.validate(state, actor)?;
    let objects = objects_for(selection, BOTTOM)?;
    validate_objects(state, actor, &objects)?;
    cohort.responses.push(BottomReply { actor, objects });
    if let Some(actor) = cohort.next_actor() {
        state.scheduler.opening.bottom = Some(cohort);
        return Ok(Work::Issue(actor, PendingKind::OpeningBottom));
    }
    for reply in cohort.responses {
        state.bottom_hand(reply.actor, &reply.objects)?;
    }
    if bottom_timing(state) == MulliganBottomTiming::AtKeep {
        finish_keep(state, actor)?;
        state.scheduler.opening.remaining.remove(0);
        Ok(Work::ContinueOpening)
    } else {
        Ok(Work::OpenRound)
    }
}

fn continue_opening(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = state.scheduler.opening.remaining.first() {
        return Ok(Work::Issue(*actor, PendingKind::Opening));
    }
    let size = state.config().opening_hand_size;
    let mut bottomers = Vec::new();
    for seat in std::mem::take(&mut state.scheduler.opening.redrawing) {
        state.return_hand_to_library(seat)?;
        state.shuffle_library(seat)?;
        let player = state.player_mut(seat)?;
        player.mulligans_taken = player
            .mulligans_taken
            .checked_add(1)
            .ok_or_else(|| invalid_state("Mulligan count exhausted"))?;
        draw_opening(catalog, state, seat, size, events::OpeningDrawReason::Mulligan)?;
        let penalty = mulligan_penalty(state, seat)?;
        record(state, SchedulerEvent::MulliganRedrawn { seat, penalty })?;
        if penalty > 0 && bottom_timing(state) == MulliganBottomTiming::AfterRedraw {
            bottomers.push(seat);
        }
    }
    if bottomers.is_empty() {
        Ok(Work::OpenRound)
    } else {
        open_bottom_cohort(state, bottomers)
    }
}

fn priority_response(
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
        Action::Pass => pass(catalog, state, actor, false, yield_acceptance),
        Action::Concede => concede_at_priority(catalog, state, actor),
        _ => {
            if (stack_has_split_second(catalog, state)
                || granted_split_second_active(catalog, state))
                && !action_allowed_under_split_second(catalog, &offer.action)
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Split second prevents casting spells or activating non-mana abilities",
                ));
            }
            let context = priority_context(state, actor);
            let outcome =
                actions::apply_priority_offer(state, catalog, &actor, context, offer, selection)?;
            policies::retire_native_yield(state, actor);
            if let Some(pending) = outcome.pending_land {
                if !matches!(offer.action, Action::PlayLand { source } if source == pending.announcement.source)
                    || outcome.stack.is_some()
                    || !outcome.events.is_empty()
                    || outcome.paid_cost.is_some()
                    || outcome.note.is_some()
                    || outcome.provisional_cast.is_some()
                    || !outcome.wards.is_empty()
                {
                    return Err(invalid_state("Held land entry already committed an action"));
                }
                let frame = EntryFrame::from_land(state, pending, grant)?;
                retire_priority(state);
                return hold_entry(frame);
            }
            placement::publish_action(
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

pub(super) fn granted_split_second_active(catalog: &Catalog, state: &State) -> bool {
    let entries = stack(state);
    if entries.is_empty() {
        return false;
    }
    let mut rules = Vec::new();
    for card in state.battlefield() {
        // Phased-out permanents don't exist (CR 702.26b); face-down permanents
        // have no printed static cast rules (CR 708.2a); synthetic tokens have no
        // anchor abilities.
        if card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for rule in definition.cast_static_rules() {
            if rule.kind == effects::cast_permissions::StaticCastRuleKind::SplitSecond {
                rules.push(rule.bind(
                    card.reference(),
                    card.controller,
                    card.tapped,
                    String::new(),
                    None,
                    false,
                    std::collections::BTreeSet::new(),
                ));
            }
        }
    }
    if rules.is_empty() {
        return false;
    }
    let stack_items: Vec<effects::cast_permissions::StackItemView> = entries
        .iter()
        .filter(|entry| entry.object.kind == StackKind::Spell)
        .map(|entry| {
            let face_down = entry
                .object
                .source
                .and_then(|source| state.object(source).ok())
                .is_some_and(|card| card.face_down);
            let spell = if face_down {
                Some(effects::cast_permissions::SpellQueryView {
                    face_down: true,
                    ..effects::cast_permissions::SpellQueryView::default()
                })
            } else {
                catalog.card(&entry.object.program.card).map(|def| {
                    effects::cast_permissions::SpellQueryView {
                        printed_name: def.name.clone(),
                        types: def.card_types.iter().copied().collect(),
                        subtypes: def.subtypes.iter().cloned().collect(),
                        colors: def.colors.iter().copied().collect(),
                        legendary: def.legendary,
                        ..effects::cast_permissions::SpellQueryView::default()
                    }
                })
            };
            effects::cast_permissions::StackItemView {
                kind: effects::cast_permissions::StackItemKind::Spell,
                controller: entry.object.controller,
                object: entry.object.source,
                spell,
            }
        })
        .collect();
    if stack_items.is_empty() {
        return false;
    }
    let world = effects::cast_permissions::CastRuleWorld {
        rules,
        ..effects::cast_permissions::CastRuleWorld::default()
    };
    effects::cast_permissions::split_second_granted_active(&world, &stack_items)
}

pub(super) fn concede_at_priority(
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
    if eliminate(catalog, state, &[actor])? {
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

pub(super) fn pass(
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
    state.clear_mana_reversibility(actor)?;
    if announce_priority_pass(automatic, mana != [0; 6]) {
        let passed = events::emit(state, events::EventKind::Scheduler(
            SchedulerEvent::PriorityPassed { seat: actor, mana }
        ))?;
        if let Some(acceptance) = yield_acceptance {
            policies::record_yield_acceptance(state, actor, passed, acceptance)?;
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
            advance_step(catalog, state)
        }
    }
}
fn begin_turn(catalog: &Catalog, state: &mut State, fixture: bool) -> Result<Work, Error> {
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
            .and_then(|agenda| agenda.peek_next_extra())
            .cloned()
        && live(state, next_extra.player)
        && let Some(source) = static_turn_step_skip_source(
            catalog,
            state,
            next_extra.player,
            TurnStepSkipTarget::ExtraTurn,
        )
    {
        let popped = state
            .scheduler
            .turn_agenda
            .as_mut()
            .and_then(|agenda| agenda.pop_extra_skipped_by_static());
        debug_assert_eq!(popped.as_ref(), Some(&next_extra));
        record_turn_entry(
            state,
            SchedulerEvent::ExtraTurnSkippedByStatic {
                entry: next_extra,
                source,
            },
        )?;
        return Ok(Work::BeginTurn { fixture: false });
    }
    let boundary = drive_boundary(state)?;
    let entry = match boundary {
        Some(TurnBoundary::Begun(entry)) => Some(entry),
        Some(TurnBoundary::Skipped { entry, grant }) => {
            record_turn_entry(state, SchedulerEvent::TurnSkipped { entry, grant })?;
            return Ok(Work::BeginTurn { fixture: false });
        }
        Some(TurnBoundary::Departed(entry)) => {
            let (owner, id) = (entry.player, entry.id);
            let retired = record_turn_entry(state, SchedulerEvent::ExtraTurnDeparted { entry })?;
            if catalog.schema_version() >= 6 {
                super::departed_turns::visit(state, owner, Some((id, retired)), None)?;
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
        directed_from(state, prior_active, false)
            .into_iter()
            .next()
            .ok_or_else(|| invalid_state("No player can begin the next turn"))?
    };
    let number = increment(prior_number, "Turn sequence exhausted")?;
    state.scheduler.turn.active = active;
    state.scheduler.turn.number = number;
    state.begin_player_turn(active)?;
    super::turn::apply_additional_land_plays_at_turn_start(catalog, state, active)?;
    layers::expire_on_turn_advance(state);
    record(state, SchedulerEvent::TurnBegan { active, number })?;
    if catalog.schema_version() == 6 && prior_number != 0 {
        let beginning = events::journal(state).last().ok_or_else(|| invalid_state("missing turn boundary"))?.id;
        crate::game::effects::day_night::advance(state, catalog, beginning, prior_number, prior_active)?;
    }
    if let Some(entry) = entry {
        super::turn::note_turn_began(state, active, number);
        record_turn_entry(state, SchedulerEvent::TurnEntryBegan { entry, number })?;
    } else if catalog.schema_version() >= 6 {
        initialize_v6_agenda(state)?;
    }
    Ok(Work::Enter(if fixture {
        Step::PrecombatMain
    } else {
        Step::Untap
    }))
}

fn advance_step(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    let step = turn(state).step;
    if step == Step::Upkeep {
        if let Some((active, own_turn)) = live_active_own_turn(state)? {
            state.expire_play_permissions_after_upkeep(active, own_turn);
        }
    }
    if step == Step::EndCombat {
        combat::end_combat(state)?;
        layers::expire_end_of_combat(state);
    }
    super::mana_retention::begin(catalog, state, super::mana_retention::Resume::Advance)
}

pub(super) fn advance_after_mana(state: &mut State) -> Result<Work, Error> {
    let step = turn(state).step;
    let next = match match super::phase_insertion::advance_inserted_extra_combat(state, step)? {
        Some(next) => Some(next),
        None => super::phase_insertion::advance_inserted_beginning(state, step)?,
    } {
        Some(next) => next,
        None => match step {
            Step::DeclareAttackers if !combat::has_attackers(state) => Step::EndCombat,
            Step::CombatDamage if combat::has_second_damage_step(state) => Step::CombatDamage,
            Step::Cleanup => Step::Cleanup,
            step => {
                successor_step(step).ok_or_else(|| invalid_state("No successor for turn step"))?
            }
        },
    };
    Ok(Work::Enter(next))
}

fn enter_step(catalog: &Catalog, state: &mut State, step: Step) -> Result<Work, Error> {
    let active = active_player(state);
    let number = turn(state).number;
    let include_first_draw = state
        .config()
        .effective_first_player_draws(state.players().len());
    if step == Step::Draw
        && number == 1
        && !include_first_draw
        && !super::in_inserted_beginning(state)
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
            && static_turn_step_skip_source(catalog, state, active, target).is_some()
        {
            let next = match super::phase_insertion::advance_inserted_beginning(state, step)? {
                Some(next) => next,
                None => successor_step(step)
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
                super::turn::consume_scheduled_boundary_skip(state, active, boundary, number)?
        {
            record(
                state,
                SchedulerEvent::BoundarySkipConsumed {
                    player: active,
                    grant: consumed,
                    boundary,
                    turn_number: number,
                },
            )?;
            let next = if boundary == SkippableBoundary::CombatPhase {
                super::phase_insertion::after_skipped_combat(
                    &mut state.scheduler.extra_combats,
                    active,
                    number,
                )?
            } else {
                match super::phase_insertion::advance_inserted_beginning(state, step)? {
                    Some(next) => next,
                    None => boundary
                        .skip_target_step()
                        .or_else(|| successor_step(step))
                        .ok_or_else(|| invalid_state("No successor for skipped turn step"))?,
                }
            };
            return Ok(Work::Enter(next));
        }
    }
    state.scheduler.turn.step = step;
    policies::note_step(state)?;
    if step == Step::Upkeep {
        layers::expire_on_upkeep(state);
        if let Some((active, own_turn)) = live_active_own_turn(state)? {
            state.expire_play_permissions_at_upkeep(active, own_turn);
            if catalog.schema_version() >= 5
                && state
                    .rules_profile()
                    .state_modes()
                    .control_history
                    .records_acquisition_timestamps()
            {
                let occurrence = state.scheduler.step_occurrence;
                state.begin_player_upkeep(active, number, occurrence)?;
            }
        }
    }
    effects::designations::reconcile_static_ascend(catalog, state)?;
    if catalog.schema_version() >= 6 && step == Step::Untap && live(state,active) {
        layers::expire_on_recipient_controller_untap(state, active);
    }
    let step_event = events::publish_step(state, catalog, number, active, step)?;
    match step {
        Step::Opening => Err(invalid_state("Opening cannot execute as a turn step")),
        Step::Untap => {
            if live(state, active) {
                if state.config().auto_untap {
                    untap_battlefield(catalog, state, active)?;
                } else {
                    state.player_mut(active)?.lands_prohibited_next_untap = false;
                }
            }
            advance_step(catalog, state)
        }
        Step::Draw => {
            if live(state, active) && state.config().auto_draw {
                if catalog.schema_version() >= 5 {
                    return draw_step(catalog, state, active, step_event);
                }
                draw(catalog, state, active, 1, events::DrawMode::DuringPlay)?;
            }
            Ok(check_priority(active))
        }
        Step::BeginningCombat => {
            if super::should_untap_turn_attackers_at_beginning_combat(state) {
                crate::game::effects::untap_turn_attackers(state, catalog)?;
            }
            if catalog.schema_version() >= 5 {
                combat::begin_combat_with_receipt_and_taxes(catalog, state, step_event)?;
            } else {
                combat::begin_combat_with_taxes(catalog, state)?;
            }
            Ok(check_priority(active))
        }
        Step::DeclareAttackers if live(state, active) => {
            if combat::attacker_offers(catalog, state, active)?.is_empty() {
                combat::declare_attackers(catalog, state, active, &[])?;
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
        Step::DeclareAttackers => advance_step(catalog, state),
        Step::DeclareBlockers => {
            let defenders = combat::defenders(state);
            next_blocker(catalog, state, &defenders)
        }
        Step::CombatDamage => {
            combat::begin_damage_step(catalog, state)?;
            Ok(Work::DamageAssignments)
        }
        Step::Cleanup => {
            if live(state, active) {
                let count = cleanup_discard_count(catalog, state, active)?;
                if count > 0 {
                    return Ok(Work::Issue(active, PendingKind::CleanupDiscard { count }));
                }
            }
            finish_cleanup(catalog, state)
        }
        Step::EndCombat | Step::End => {
            drain_due_end_cleanups(catalog, state, step, number, step_event)?;
            Ok(check_priority(active))
        }
        Step::PrecombatMain => {
            if catalog.schema_version() >= 6 && live(state, active) {
                advance_active_player_sagas(catalog, state, active, step_event)?;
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
pub(crate) fn read_ahead_allows_chapter_trigger(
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
    catalog: &Catalog,
    state: &mut State,
    active: SeatId,
    step_event: events::EventId,
) -> Result<(), Error> {
    let mut battlefield = zone_refs(state, active, Zone::Battlefield)?;
    battlefield.sort();
    let characteristics = layers::CharacteristicRead::new(state, catalog);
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
        let Some(facts) = characteristics.current(object)? else {
            continue;
        };
        if !facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
        {
            continue;
        }
        legs.push(events::ResolvedCounterLeg {
            object,
            counter: CounterKind::Lore,
            direction: events::CounterDirection::Place,
            amount: 1,
            cause: Some(step_event),
        });
    }
    if legs.is_empty() {
        return Ok(());
    }
    let prepared = events::prepare_resolved_counters_with_actor(state, legs, Some(active))?;
    events::commit_counters_with_catalog(state, catalog, prepared)?;
    Ok(())
}

fn drain_due_end_cleanups(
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
    let due = state
        .scheduler
        .end_cleanups
        .drain_due_for_step(step, number, |seat| live_seats.contains(&seat));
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
        let proposal = ZoneProposal::for_object(state, entry.object, destination, None)?;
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
        events::prepare_zone_with_options(state, catalog, proposals, options)?
    else {
        return Err(invalid_state(
            "Scheduled cleanup encountered an unresolved zone replacement choice",
        ));
    };
    let arrivals = events::commit_zone_change_with_demands(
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
                    && state.exile_designation(arrival.object).is_none()
                    && state.player(card.owner).is_ok_and(|player| player.in_game))
                .then_some(card.owner)
            });
            if let Some(owner) = mark {
                state.mark_exile_designation(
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
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    beginning: events::EventId,
) -> Result<Work, Error> {
    let draw_count = events::effective_draw_amount(state, catalog, actor, 1)?;
    draw_step_remaining(catalog, state, actor, beginning, draw_count)
}

fn draw_step_remaining(
    catalog: &Catalog, state: &mut State, actor: SeatId, beginning: events::EventId, mut remaining: u32,
) -> Result<Work, Error> {
    while remaining > 0 {
        remaining -= 1;
        let plan = match events::prepare_draw_one(state, catalog, actor, Some(beginning))? {
            events::DrawProgress::Prohibited => break,
            events::DrawProgress::Empty => None,
            events::DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            events::DrawProgress::Zone(ZoneProgress::Awaiting(zone)) => {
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
        if let Some(work) = commit_turn_draw(catalog, state, actor, beginning, remaining, plan)? {
            return Ok(work);
        }
    }
    Ok(check_priority(actor))
}

fn commit_turn_draw(
    catalog: &Catalog, state: &mut State, actor: SeatId, beginning: events::EventId,
    remaining: u32, draft: Option<events::ZoneDraft>,
) -> Result<Option<Work>, Error> {
    match events::commit_draw_with_miracle_window(state, catalog, actor, draft, Some(beginning))? {
        events::DrawWithReplacementResult::Draw(events::DrawResult::Drawn { event, .. }) => {
            Ok(super::miracle::request(state, catalog, actor, event).map(|request| Work::Issue(
                actor, PendingKind::MiracleReveal(super::miracle::TurnReveal { request, beginning, remaining }),
            )))
        }
        events::DrawWithReplacementResult::Replaced(
            events::DrawReplacementOutcome::WonEmptyLibrary { .. },
        ) => Ok(Some(Work::Done)),
        _ => Ok(None),
    }
}

fn next_blocker(
    catalog: &Catalog,
    state: &mut State,
    mut remaining: &[SeatId],
) -> Result<Work, Error> {
    while let Some((&actor, rest)) = remaining.split_first() {
        if !combat::blocker_offers(catalog, state, actor)?.is_empty() {
            return Ok(Work::Issue(
                actor,
                PendingKind::Combat {
                    prompt: CombatPrompt::Blockers,
                    remaining: rest.to_vec(),
                },
            ));
        }
        combat::declare_blockers(catalog, state, actor, &[])?;
        remaining = rest;
    }
    combat::publish_blocking_outcome(catalog, state)?;
    Ok(check_priority(active_player(state)))
}

pub(super) fn combat_prompt_matches(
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
            let defenders = combat::defenders(state);
            turn(state).step == Step::DeclareBlockers
                && defenders
                    .iter()
                    .position(|seat| *seat == actor)
                    .is_some_and(|index| defenders[index + 1..] == *remaining)
        }
        CombatPrompt::Damage => {
            turn(state).step == Step::CombatDamage
                && combat::pending_damage_actor(state) == Some(actor)
                && remaining.is_empty()
        }
    }
}

fn damage_assignments(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = combat::pending_damage_actor(state) {
        if let Some(automatic) = combat::automatic_damage(catalog, state, actor)? {
            combat::assign_damage(catalog, state, actor, &automatic)?;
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
    let proposals = combat::damage_proposals(catalog, state)?;
    if proposals.is_empty() {
        combat::finish_damage_step(state)?;
        return Ok(check_priority(active_player(state)));
    }
    let progress = events::prepare_damage_with_catalog(state, catalog, proposals)?;
    finish_combat_damage(catalog, state, progress)
}

fn finish_combat_damage(
    catalog: &Catalog,
    state: &mut State,
    progress: DamageProgress,
) -> Result<Work, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            let terminal = if catalog.schema_version() >= 5 {
                let receipts = events::commit_combat_damage(state, catalog, draft)?;
                combat::finish_damage_step_with_receipt(state, receipts)?
            } else {
                events::commit_damage_with_catalog(state, catalog, draft)?;
                combat::finish_damage_step(state)?;
                None
            };
            if let Some(terminal) = terminal {
                events::publish_combat_damage_observers(state, catalog, terminal)?;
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
fn clear_all_mana(state: &mut State) -> Result<(), Error> {
    for seat in apnap_order(state) {
        state.clear_mana(seat)?;
    }
    Ok(())
}

fn partition_untap_targets(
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
            if state.has_stun_counter(object) {
                stun_removals.push(object);
            } else {
                untapping.push(object);
            }
        }
    }
    Ok((untapping, stun_removals))
}

fn untap_subject_refs(
    state: &State,
    catalog: &Catalog,
    characteristics: &layers::CharacteristicRead<'_>,
    source: ObjectRef,
    context: layers::predicates::MatchContext,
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
                Some(predicate) => characteristics
                    .current(target)?
                    .is_some_and(|facts| layers::predicates::matches(&facts, predicate, context)),
            };
            Ok(if matches_filter {
                vec![target]
            } else {
                Vec::new()
            })
        }
        UntapSubject::Query { predicate } => {
            layers::predicates::select_battlefield(state, catalog, predicate, context)
        }
    }
}

fn untap_condition_holds(
    state: &State,
    catalog: &Catalog,
    characteristics: &layers::CharacteristicRead<'_>,
    source: ObjectRef,
    context: layers::predicates::MatchContext,
    condition: &UntapPublicCondition,
    active: SeatId,
) -> Result<bool, Error> {
    match condition {
        UntapPublicCondition::SubjectControllerNotMonarch => Ok(state.monarch() != Some(active)),
        UntapPublicCondition::MatchingObjectCountAtLeast {
            predicate,
            min_count,
            exclude_self,
        } => {
            let count = layers::predicates::select_battlefield(state, catalog, predicate, context)?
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
            let count = layers::predicates::select_battlefield(state, catalog, predicate, context)?
                .into_iter()
                .filter(|object| !*exclude_self || *object != source)
                .count();
            Ok(count <= *max_count as usize)
        }
        UntapPublicCondition::SourceMatches { predicate } => Ok(characteristics
            .current(source)?
            .is_some_and(|facts| layers::predicates::matches(&facts, predicate, context))),
    }
}

fn static_turn_step_skip_source(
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
            || state.synthetic_token_form(card.reference()).is_some()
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
    catalog: &Catalog,
    state: &State,
    active: SeatId,
    eligible: &mut Vec<ObjectRef>,
) -> Result<(), Error> {
    let mut rules: Vec<(ObjectRef, SeatId, bool, &UntapStepRule)> = Vec::new();
    let characteristics = layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        // Phased-out permanents don't exist (CR 702.26b); face-down permanents
        // have no printed static untap-step rules (CR 708.2a); synthetic tokens
        // have no anchor abilities.
        if card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let source = card.reference();
        let Some(active) = layers::active_source_abilities(&characteristics, source)? else {
            continue;
        };
        for ability in active.programs {
            if let crate::game::artifacts::AbilityKind::UntapStepRule { rule } = &ability.kind {
                rules.push((source, card.controller, card.tapped, rule));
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
        let context = layers::predicates::MatchContext {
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
                for target in untap_subject_refs(
                    state,
                    catalog,
                    &characteristics,
                    source,
                    context,
                    &subject,
                )? {
                    prohibited.insert(target);
                }
            }
            UntapStepRuleKind::ProhibitQuery { predicate, .. } => {
                for target in
                    layers::predicates::select_battlefield(state, catalog, predicate, context)?
                {
                    prohibited.insert(target);
                }
            }
            UntapStepRuleKind::Conditional {
                subject, condition, ..
            } => {
                if untap_condition_holds(
                    state,
                    catalog,
                    &characteristics,
                    source,
                    context,
                    condition,
                    active,
                )? {
                    for target in untap_subject_refs(
                        state,
                        catalog,
                        &characteristics,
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
                for target in untap_subject_refs(
                    state,
                    catalog,
                    &characteristics,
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

fn untap_battlefield(catalog: &Catalog, state: &mut State, active: SeatId) -> Result<(), Error> {
    let battlefield = zone_refs(state, active, Zone::Battlefield)?;
    let mut eligible = Vec::with_capacity(battlefield.len());
    for object in battlefield {
        if state.object(object)?.phased_out {
            continue;
        }
        // CR 701.19 / 611.2a: consume a pending "doesn't untap during its
        // controller's next untap step" skip before stun-counter replacement
        // (CR 122.1d), even if the permanent is already untapped.
        if state.consume_next_untap_skip(object)? {
            continue;
        }
        // CR 611.2a: a permanent locked "for as long as [source] remains
        // tapped" does not untap while its source remains on the battlefield,
        // phased in, and continuously tapped.
        if state.retain_and_check_untap_source_locks(object)? {
            continue;
        }
        eligible.push(object);
    }
    if catalog.schema_version() >= 6 {
        apply_untap_step_rules(catalog, state, active, &mut eligible)?;
        let mut permitted = Vec::with_capacity(eligible.len());
        for object in eligible {
            if !events::attached_untap_prohibited(state, catalog, object)? {
                permitted.push(object);
            }
        }
        eligible = permitted;
    }
    // Even a permanent now controlled by another player can be included
    // by an additional untap rule. Expire restrictions on the actual step.
    let prohibited = state.expire_actor_untap(active);
    eligible.retain(|object| !prohibited.contains(object));
    if std::mem::take(&mut state.player_mut(active)?.lands_prohibited_next_untap) {
        let read = layers::CharacteristicRead::new(state, catalog);
        let mut permitted = Vec::with_capacity(eligible.len());
        for object in eligible {
            let own_land = read.current(object)?.is_some_and(|facts| {
                facts.controller == active && facts.has_type(crate::game::artifacts::CardType::Land)
            });
            if !own_land {
                permitted.push(object);
            }
        }
        eligible = permitted;
    }
    let (untapping, stun_removals) = partition_untap_targets(state, eligible)?;
    let stun_legs = stun_removals
        .into_iter()
        .map(|object| events::ResolvedCounterLeg {
            object,
            counter: CounterKind::Stun,
            direction: events::CounterDirection::Remove,
            amount: 1,
            cause: None,
        })
        .collect::<Vec<_>>();
    if !stun_legs.is_empty() {
        let prepared = events::prepare_resolved_counters(state, stun_legs)?;
        events::commit_counters(state, prepared)?;
    }
    if catalog.schema_version() >= 4 {
        events::commit_ordinary_taps(
            state,
            catalog,
            &untapping,
            false,
            events::CommittedTapCause::UntapStep,
        )?;
    } else {
        for object in untapping {
            state.set_tapped(object, false)?;
        }
    }
    Ok(())
}

fn finish_cleanup(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    state.clear_damage();
    state.clear_saddled_at_cleanup();
    state.expire_player_hexproof();
    layers::expire_end_of_turn(state);
    // CR 514.2: expire UntilEndOfTurn Layer 2 control effects and revert affected permanents.
    if !state.control_effects.is_empty() {
        let mut journal = std::mem::take(&mut state.control_effects);
        let result = effects::expire_end_of_turn_control(state, &mut journal);
        state.control_effects = journal;
        result?;
    }
    if let Some((active, own_turn)) = live_active_own_turn(state)? {
        state.expire_play_permissions_at_cleanup(active, own_turn);
    }
    let number = turn(state).number;
    events::expire_damage_modifiers(state, number);
    events::expire_life_gain_prohibitions(state);
    events::expire_regeneration_shields(state);
    let turn_seq = state.turn_sequence();
    events::expire_death_exile_marks(&mut state.death_exile_marks, turn_seq);
    state.expire_damage_pairs();
    super::phase_insertion::clear_extra_combats_at_cleanup(state)?;
    state.expire_ability_resolutions();
    crate::game::actions::graveyard_flashback::expire(state)?;
    // A cleanup can repeat within this turn. Only begin_player_turn
    // expires the history of modes chosen this turn.
    super::mana_retention::begin(catalog, state, super::mana_retention::Resume::Cleanup)
}

fn zone_refs(state: &State, seat: SeatId, zone: Zone) -> Result<Vec<ObjectRef>, Error> {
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

fn resolve_one(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.resolve_instruction");
    let mut entry = stack(state)
        .last()
        .cloned()
        .ok_or_else(|| invalid_state("Nothing remains to resolve"))?;
    if super::miracle::is_entry(catalog, &entry) {
        return super::miracle::resolve(state, catalog, &entry);
    }
    if super::cascade::is_program(&entry.object.program) {
        return super::cascade::resolve(catalog, state, &entry);
    }
    if super::siege::is_entry(catalog, &entry) {
        return super::siege::resolve(state, catalog, &entry);
    }
    if super::suspend::is_entry(catalog, &entry) {
        return super::suspend::resolve(catalog, state, &entry);
    }
    if events::player_speed::is_inherent_program(&entry.object.program) {
        events::player_speed::validate_stack(state, catalog, &entry)?;
        events::player_speed::resolve_increase(state, &entry)?;
        return finish_resolution(catalog, state, &entry, true);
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
                return finish_resolution(catalog, state, &entry, true);
            };
            let payer = target_entry.object.controller;
            let request = actions::WardPaymentRequest {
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
            && !events::intervening_condition_holds(state, catalog, &entry)?
        {
            state.scheduler.stack.pop();
            let terminal = record_stack_terminal(
                catalog,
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
        let targets_legal = effects::validate_resolution_targets(state, catalog, &entry)?;
        if !targets_legal && !bestow {
            return finish_resolution(catalog, state, &entry, false);
        }
        state
            .scheduler
            .stack
            .last_mut()
            .ok_or_else(|| invalid_state("Resolving item disappeared"))?
            .targets_checked = true;
        entry.targets_checked = true;
        effects::spell_names::begin_resolution(state, catalog, &entry)?;
        if bestow {
            let source = entry.object.source.ok_or_else(|| invalid_state("Bestow lost its source"))?;
            if !targets_legal {
                state.end_bestow_on_stack(source)?;
            }
            return finish_resolution(catalog, state, &entry, true);
        }
        if matches!(
            entry.object.kind,
            StackKind::ActivatedAbility | StackKind::TriggeredAbility
        ) && let (Some(source), Some(ability_id)) = (
            entry.object.source,
            entry.object.program.ability.as_deref(),
        ) {
            state.record_ability_resolution(source, ability_id);
        }
    }
    if let Some(plan) = super::top_library_cast::plan(catalog, &entry) {
        return super::top_library_cast::begin(state, catalog, &entry, plan);
    }
    if super::runestone::is_room(catalog, &entry) {
        return super::runestone::begin(state, catalog, &entry);
    }
    let progress = effects::resolve_next_instruction(state, catalog, &entry)?;
    finish_instruction(catalog, state, &entry, progress)
}

fn finish_instruction(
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
            let next = finish_resolution(catalog, state, entry, true)?;
            if super::stabilization::eliminate_caused(catalog, state, &[seat], effects::cause(entry))? {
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
                && events::granted_turn_loss_firing(state, entry);
            if entry.object.kind != StackKind::TriggeredAbility || !entry.targets_checked
                || entry.instruction != 0 || entry.previous_effect_result.is_some()
                || !(upkeep || granted_turn)
            {
                return Err(invalid_state("controller loss requires its exact resolving trigger"));
            }
            let next = finish_resolution(catalog, state, entry, true)?;
            let cause = if granted_turn { effects::cause(entry) } else { None };
            if super::stabilization::eliminate_caused(catalog, state, &[controller], cause)? {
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
            finish_resolution(catalog, state, entry, true)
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
            if decision.actor != decision.continuation.actor() {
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
    result: Option<effects::EffectResultReceipt>,
) -> Result<Work, Error> {
    live.instruction = live
        .instruction
        .checked_add(1)
        .ok_or_else(|| invalid_state("Instruction cursor exhausted"))?;
    live.previous_effect_result = result;
    Ok(Work::Resolve)
}

pub(super) fn finish_resolution(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    resolved: bool,
) -> Result<Work, Error> {
    if stack(state).last() != Some(entry)
        && !(resolved && (super::child_cast::is_parent(state, entry)
            || super::child_cast::is_closed_cohort_parent(state, entry)))
    {
        return Err(invalid_state("No matching resolving parent"));
    }
    if resolved && let Some(arrival) = effects::terminal_source_arrival(state, catalog, entry)? {
        // The last instruction already moved this exact stack incarnation.
        // Retire against its committed arrival instead of proposing a second move.
        return retire_resolved_stack(catalog, state, entry, Some(&arrival), true);
    }
    let arrival = if entry.object.kind == StackKind::Spell {
        let artifact = catalog.card(&entry.object.program.card).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Resolving card definition is missing",
            )
        })?;
        let destination = if resolved {
            actions::spell_default_destination(catalog, entry)?
        } else {
            Zone::Graveyard
        };
        let rebound_exile = resolved
            && destination == Zone::Graveyard
            && catalog.schema_version() >= 6
            && super::placement::pending_stack_placement_hooks(catalog, state, entry)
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
            .and_then(|source| artifact.live_aura_enchant(source));
        let bestowed = entry.object.source
            .and_then(|source| state.object(source).ok())
            .and_then(|source| crate::game::attachments::bestowed_enchant(catalog, source));
        let enchant = active_enchant.or(bestowed.as_ref());
        let arrival = if permanent && crate::game::actions::disguise::is_disguised_spell(entry) {
            let proposal = spell_proposal(state, entry, destination, controller)?;
            events::resolve_disguised_spell(state, catalog, entry, proposal)?
        } else if permanent && let Some(enchant) = enchant {
            return enter_aura_spell(catalog, state, entry, enchant);
        } else if permanent {
            let proposal = spell_proposal(state, entry, destination, controller)?;
            let options = actions::sneak::resolution_options(state, entry, proposal.object)?;
            match events::prepare_zone_with_options(state, catalog, vec![proposal], options)? {
                ZoneProgress::Complete(draft) => {
                    commit_spell_arrival(state, catalog, entry, draft)?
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
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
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
                std::collections::BTreeMap::from([(source, events::DepartureDemand::default())]);
            let arrival = events::commit_zone_change_with_demands(state, catalog, draft, demands)?
                .pop()
                .ok_or_else(|| invalid_state("Rebound exile has no committed arrival"))?;
            if arrival.destination == Zone::Exile {
                let mark = state.object(arrival.object).ok().and_then(|card| {
                    (card.kind == crate::game::state::ObjectKind::Card
                        && !card.face_down
                        && state.exile_designation(arrival.object).is_none()
                        && state.player(card.owner).is_ok_and(|player| player.in_game))
                    .then_some(card.owner)
                });
                if let Some(owner) = mark {
                    state.mark_exile_designation(
                        owner,
                        arrival.object,
                        crate::game::state::ExileDesignationKind::Rebound,
                    )?;
                    let proof = events::publish_face_up_exile_with_duration(
                        state,
                        owner,
                        std::slice::from_ref(&arrival),
                        entry.action_announcement,
                        crate::game::state::PermittedPlayPrice::PrintedOrWithoutBaseManaCost,
                        crate::game::state::PlayPermissionDuration::ReboundNextUpkeep,
                    )?;
                    if !proof.arrivals().is_empty() {
                        state.bank_play_permissions(&proof)?;
                    }
                }
            }
            arrival
        } else {
            move_spell_card(catalog, state, entry, destination, controller)?
        };
        Some(arrival)
    } else {
        None
    };
    retire_resolved_stack(catalog, state, entry, arrival.as_ref(), resolved)
}

fn retire_resolved_stack(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    arrival: Option<&ZoneArrival>,
    resolved: bool,
) -> Result<Work, Error> {
    let index = if stack(state).last() == Some(entry) {
        stack(state).len() - 1
    } else if resolved && super::child_cast::is_closed_cohort_parent(state, entry) {
        stack(state).iter().position(|parent| parent == entry)
            .ok_or_else(|| invalid_state("Resolving cohort parent disappeared during retirement"))?
    } else if resolved && super::child_cast::is_parent(state, entry) {
        stack(state).len() - 2
    } else {
        return Err(invalid_state("No matching parent to retire"));
    };
    if resolved {
        effects::spell_names::finish_resolution(state, entry)?;
    }
    let id = entry.id;
    state.scheduler.stack.remove(index);
    let terminal = record_stack_terminal(
        catalog,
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

pub(super) fn record_stack_terminal(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    arrival: Option<&ZoneArrival>,
    terminal: SchedulerEvent,
) -> Result<events::EventId, Error> {
    let terminal = events::emit(state, events::EventKind::Scheduler(terminal))?;
    if catalog.schema_version() >= 5 {
        placement::validate_terminal_public_announcement(catalog, state, entry, arrival)?;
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
            effect_cause: effects::cause(entry),
        };
        events::emit_caused(
            state,
            terminal,
            events::EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }),
        )?;
    }
    Ok(terminal)
}

fn commit_spell_arrival(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    draft: events::ZoneDraft,
) -> Result<ZoneArrival, Error> {
    let mut arrivals = if catalog.schema_version() >= 5 {
        events::commit_stack_spell_zone(state, catalog, entry, draft)?
    } else {
        events::commit_zone_change(state, catalog, draft)?
    };
    if arrivals.len() != 1 {
        return Err(invalid_state("Spell placement changed its arrival count"));
    }
    arrivals
        .pop()
        .ok_or_else(|| invalid_state("Spell placement lost its arrival"))
}

fn hold_entry(frame: EntryFrame) -> Result<Work, Error> {
    Ok(Work::Issue(
        frame.zone.choice().actor,
        PendingKind::Entry(Box::new(frame)),
    ))
}

fn resume_entry(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    frame: EntryFrame,
    selection: &Selection,
) -> Result<Work, Error> {
    frame.validate(catalog, state, actor)?;
    let answer = decode_zone_choice(frame.zone.choice(), selection)?;
    let EntryFrame { zone, resume } = frame;
    match events::resume_zone_change(state, catalog, zone, answer)? {
        ZoneProgress::Awaiting(zone) => hold_entry(EntryFrame { zone, resume }),
        ZoneProgress::Complete(draft) => match resume {
            EntryResume::Land { announcement, .. } => {
                let anchor = announcement.actor;
                let context = priority_context(state, anchor);
                let event =
                    actions::commit_land_play(state, catalog, context, announcement, draft)?;
                placement::publish_action(catalog, state, None, vec![event], None, None, None, Vec::new())?;
                Ok(Work::Check(AfterChecks::RetainedPriority { anchor }))
            }
            EntryResume::Spell { stack, .. } => {
                let entry = super::stack(state)
                    .last()
                    .filter(|entry| entry.id == stack)
                    .cloned()
                    .ok_or_else(|| invalid_state("Held spell no longer resolves"))?;
                let arrival = if let Some(enchant) = spell_aura_enchant(catalog, state, &entry) {
                    commit_aura_spell_arrival(catalog, state, &entry, &enchant, draft)?
                } else {
                    commit_spell_arrival(state, catalog, &entry, draft)?
                };
                retire_resolved_stack(catalog, state, &entry, Some(&arrival), true)
            }
            EntryResume::TurnDraw { actor, beginning, remaining, .. } => {
                if let Some(work) = commit_turn_draw(catalog, state, actor, beginning, remaining, Some(draft))? {
                    return Ok(work);
                }
                draw_step_remaining(catalog, state, actor, beginning, remaining)
            }
        },
    }
}

/// Return the announced spell without countering it. The ordinary stack
/// zone owner still applies departures such as flashback exile.
pub(crate) fn return_spell_to_hand(
    catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,
) -> Result<bool, Error> {
    move_spell_by_effect(catalog, state, resolving, target,
        crate::game::artifacts::instruction::MixedOwnerDestination::Hand)
}

pub(crate) fn move_spell_by_effect(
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
    placement::validate_public_announcement(catalog, state, &item)?;
    let (zone, position) = destination.zone_and_position();
    let proposal = spell_proposal(state, &item, zone, None)?;
    let arrival = events::move_stack_spell_zone_positioned(state, catalog, &item, proposal, position)?;
    state.scheduler.stack.remove(index);
    record_stack_terminal(catalog, state, &item, Some(&arrival),
        SchedulerEvent::StackRemovedByEffect { stack: target, by: resolving.id })?;
    Ok(true)
}

pub(crate) fn counter_stack(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    crate::game::effects::counter_followup::authorize_stack_counter_target(state, resolving, target)?;
    commit_countered_stack_action(catalog, state, resolving, target)
}

pub(crate) fn counter_context_stack(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    crate::game::effects::counter_followup::authorize_context_stack_counter_target(state, resolving, target)?;
    commit_countered_stack_action(catalog, state, resolving, target)
}

pub(super) fn commit_countered_stack_action(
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
            if actions::sealed_counter_prohibition(&countered)
                || actions::paid_mana_counter_prohibition(state, &countered)
                || state.next_cast_is_uncounterable(&countered) {
                return Ok(false);
            }
            Some(move_spell_card(
                catalog,
                state,
                &countered,
                Zone::Graveyard,
                None,
            )?)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => None,
    };
    state.scheduler.stack.remove(index);
    record_stack_terminal(
        catalog,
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
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    destination: Zone,
    controller: Option<SeatId>,
) -> Result<ZoneArrival, Error> {
    let proposal = spell_proposal(state, entry, destination, controller)?;
    Ok(events::move_stack_spell_zone(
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
    let proposal = ZoneProposal::for_object(state, source, destination, controller)?;
    if proposal.origin != Zone::Stack {
        return Err(invalid_state("Spell source is no longer on the stack"));
    }
    Ok(proposal)
}

pub(super) fn spell_aura_enchant(
    catalog: &Catalog, state: &State, entry: &StackEntry,
) -> Option<crate::game::artifacts::AuraEnchant> {
    let source = state.object(entry.object.source?).ok()?;
    catalog.card(&entry.object.program.card)?.live_aura_enchant(source).cloned()
        .or_else(|| crate::game::attachments::bestowed_enchant(catalog, source))
}

pub(super) fn prepare_aura_spell_placement(
    catalog: &Catalog, state: &State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
) -> Result<crate::game::attachments::AuraEntryProgress, Error> {
    use crate::game::attachments::{AuraEntry, prepare_aura_entry};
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
    prepare_aura_entry(state, catalog, enchant, source, entry.object.controller, recipient)
}

fn enter_aura_spell(
    catalog: &Catalog, state: &mut State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
) -> Result<Work, Error> {
    use crate::game::attachments::{AuraEntryFailure, AuraEntryProgress};

    match prepare_aura_spell_placement(catalog, state, entry, enchant)? {
        AuraEntryProgress::Attach(_) => {
            let proposal = spell_proposal(state, entry, Zone::Battlefield, Some(entry.object.controller))?;
            match events::prepare_zone_change(state, catalog, vec![proposal])? {
                ZoneProgress::Complete(draft) => {
                    let arrival = commit_aura_spell_arrival(catalog, state, entry, enchant, draft)?;
                    retire_resolved_stack(catalog, state, entry, Some(&arrival), true)
                }
                ZoneProgress::Awaiting(zone) => hold_entry(EntryFrame {
                    resume: EntryResume::Spell { stack: entry.id, source: proposal.object, instruction: entry.instruction },
                    zone,
                }),
            }
        }
        AuraEntryProgress::NoEntry(AuraEntryFailure::StackToOwnersGraveyard) => {
            let arrival = move_spell_card(catalog, state, entry, Zone::Graveyard, None)?;
            retire_resolved_stack(catalog, state, entry, Some(&arrival), true)
        }
        _ => Err(invalid_state("A targeted Aura spell cannot choose an additional attachment")),
    }
}

fn commit_aura_spell_arrival(
    catalog: &Catalog, state: &mut State, entry: &StackEntry, enchant: &crate::game::artifacts::AuraEnchant,
    draft: events::ZoneDraft,
) -> Result<ZoneArrival, Error> {
    use crate::game::attachments::AuraEntryProgress;
    let source = entry.object.source.ok_or_else(|| invalid_state("Aura has no stack incarnation"))?;
    if draft.single_battlefield_arrival_controller(source, entry.object.controller).is_none() {
        return commit_spell_arrival(state, catalog, entry, draft);
    }
    let AuraEntryProgress::Attach(attachment) = prepare_aura_spell_placement(catalog, state, entry, enchant)?
        else { return Err(invalid_state("Aura spell entry lost its exact chosen recipient")); };
    let arrival = events::commit_stack_spell_zone_with_attachment(state, catalog, entry, draft, Some((enchant, attachment)))?
        .pop().ok_or_else(|| invalid_state("Aura spell entry did not produce its arrival"))?;
    Ok(arrival)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_with_tokens,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn creature_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn stun_counter_untap_partition_follows_cr_122_1d() {
        let id = "20000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let card = |tapped| FixtureCard {
            definition: id.into(),
            owner: a,
            controller: a,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "stun-partition".into(),
                seed: 1,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![card(true), card(true), card(false), card(false)],
            },
        )
        .unwrap();
        let refs = zone_refs(&state, a, Zone::Battlefield).unwrap();
        assert_eq!(refs.len(), 4);
        let [tapped_stun, tapped_plain, untapped_stun, untapped_plain] =
            [refs[0], refs[1], refs[2], refs[3]];
        state.add_counters(tapped_stun, "stun", 2).unwrap();
        state.add_counters(untapped_stun, "stun", 1).unwrap();
        assert!(state.object(tapped_plain).unwrap().tapped);
        assert!(!state.object(untapped_plain).unwrap().tapped);
        let (untapping, stun_removals) = partition_untap_targets(&state, refs).unwrap();
        assert_eq!(untapping, vec![tapped_plain]);
        assert_eq!(stun_removals, vec![tapped_stun]);
        assert!(zone_refs(&state, b, Zone::Battlefield).unwrap().is_empty());
    }

    fn stack_entry(
        id: StackId,
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        card_id: &str,
        ability: Option<&str>,
        targets: Vec<crate::game::wire::Target>,
        ward_payment: Option<actions::WardPaymentCost>,
    ) -> StackEntry {
        StackEntry {
            id,
            trigger_context: events::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment,
            counter_target_snapshot: None,
            is_copy: false,
            object: super::super::types::StackObject {
                controller,
                kind,
                source,
                program: super::super::types::ProgramRef {
                    card: card_id.into(),
                    ability: ability.map(Into::into),
                },
                targets,
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn ward_resolve_one_issues_payment_and_resolves_when_bound_item_is_gone() {
        let id = "20000000-0000-0000-0000-000000000002";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "ward-resolve-test".into(),
                seed: 2,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: a,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let ward_source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let cost = actions::WardPaymentCost::PayLife { amount: 2 };

        // Live target on stack -> issues PendingKind::WardPayment to target's controller.
        let target_entry = stack_entry(
            StackId(1),
            b,
            StackKind::ActivatedAbility,
            Some(ward_source),
            id,
            Some(&format!("{id}:spell")),
            Vec::new(),
            None,
        );
        let mut ward_entry = stack_entry(
            StackId(2),
            a,
            StackKind::TriggeredAbility,
            Some(ward_source),
            id,
            Some(&format!("{id}:ward")),
            Vec::new(),
            Some(cost),
        );
        ward_entry.trigger_context = events::TriggerContext::Ward { against: StackId(1), actor: b };
        state.scheduler.stack = vec![target_entry, ward_entry.clone()];
        match resolve_one(&catalog, &mut state).unwrap() {
            Work::Issue(payer, PendingKind::WardPayment(request)) => {
                assert_eq!(payer, b);
                assert_eq!(request.payer, b);
                assert_eq!(request.resolving, StackId(2));
                assert_eq!(request.target_spell, StackId(1));
                assert_eq!(request.ward_source, ward_source);
                assert_eq!(request.cost, cost);
            }
            _ => panic!("expected PendingKind::WardPayment"),
        }
        assert!(state.scheduler.stack.last().unwrap().targets_checked);

        // A removed stack item leaves the Ward trigger with no payment or counter to perform.
        state.scheduler.stack = vec![ward_entry];
        let before = events::tail(&state);
        match resolve_one(&catalog, &mut state).unwrap() {
            Work::Check(_) => {}
            _ => panic!("expected completion when the bound stack item left"),
        }
        assert!(state.scheduler.stack.is_empty());
        assert!(events::events_after(&state, before).iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::Scheduler(SchedulerEvent::StackResolved { stack })
                    if stack == StackId(2)
            )
        }));
    }

    fn venture_room(catalog: &Catalog, state: &mut State, seat: SeatId, choice: Option<&str>) {
        use crate::game::effects::dungeon::{rooms, tests::pick, VentureProgress};
        match (rooms::begin(catalog, state, seat).unwrap(), choice) {
            (VentureProgress::Pending(request), Some(id)) => {
                rooms::resume(catalog, state, request, &pick(id), seat).unwrap();
            }
            (VentureProgress::Complete(_), None) => {}
            _ => panic!("venture did not follow the pinned room exits"),
        }
    }

    fn room_stack_fixture(
        definitions: Vec<CardDefinition>, cards: Vec<FixtureCard>, route: &[Option<&str>], room: u8,
    ) -> crate::game::Game {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
        use std::sync::Arc;

        let a = SeatId(0);
        let mut catalog = fixture_catalog_v6(definitions).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let goal = catalog.dungeon_room(DungeonRoomRef::new(DungeonId::MadMage, room))
            .unwrap().1.id.clone();
        let catalog = Arc::new(catalog);
        let mut game = crate::game::Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: format!("mad-mage-room-{room}"),
            seed: 9,
            first_player: a,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards,
        }).unwrap();
        // Set up already committed ventures before opening the room's decision.
        // Place from the engine's real pending triggers, with the desired room last.
        let state = &mut game.state;
        state.scheduler.pending = None;
        state.scheduler.turn.priority = None;
        state.scheduler.passes.clear();
        for &choice in route {
            venture_room(&catalog, state, a, choice);
        }
        let order = apnap_order(state);
        let events::TriggerProgress::Awaiting(request) = events::next_triggers(state, &order).unwrap()
            else { panic!("expected a group of real room triggers") };
        let mut ids = request.triggers.iter().filter(|t| t.ability != goal).map(|t|t.id).collect::<Vec<_>>();
        ids.push(request.triggers.iter().find(|t|t.ability == goal).unwrap().id);
        let triggers = events::order_triggers(state, &request, &ids).unwrap();
        let work = placement::place_batch(&catalog, state, triggers, AfterChecks::Priority { anchor: a }).unwrap();
        assert!(matches!(work, Work::PlaceWaiting { .. }));
        assert_eq!(stack(state).last().unwrap().object.program.ability.as_ref(), Some(&goal));
        game
    }

    fn room_play_fixture(
        definitions: Vec<CardDefinition>, cards: Vec<FixtureCard>, route: &[Option<&str>], room: u8,
    ) -> crate::game::Game {
        let mut game = room_stack_fixture(definitions, cards, route, room);
        let work = resolve_one(&game.catalog, &mut game.state).unwrap();
        assert!(matches!(work, Work::Issue(_, _)));
        drive(&game.catalog, &mut game.state, work).unwrap();
        game
    }

    fn room_choice(slot: &str, id: &str) -> crate::game::wire::Selection {
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        Selection { choices: vec![ChoiceInput {
            slot: slot.into(), values: vec![ChoiceValue::Option { id: id.into() }],
        }] }
    }

    fn room_reply(
        game: &crate::game::Game, identify: impl Fn(&crate::game::wire::Action) -> bool,
        selection: crate::game::wire::Selection,
    ) -> crate::game::wire::Command {
        use crate::game::wire::{Command, Viewer};
        let actor = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| identify(&offer.action)).unwrap();
        Command { pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: offer.id, selection }
    }

    #[test]
    fn siege_queues_one_defeat_and_casts_the_exact_reverse_for_the_trigger_controller() {
        use crate::game::artifacts::{
            CardFaceDefinition, CardLayout, CounterKind, EntryRule, ObjectPredicate, Operation,
            TriggerEvent, entry::IntrinsicCounterType, fixture_catalog_v6,
        };
        use crate::game::events::{
            Cardinality, CounterDirection, ResolvedCounterLeg, SourceRoster, SubjectRelation,
            Subscription, Timing, ZoneProposal,
        };
        use crate::game::state::{FaceState, Zone};
        use crate::game::wire::{Action, OfferId, Selection, Viewer};
        use std::sync::Arc;

        const SIEGE: &str = "46000000-0000-4000-8000-000000000071";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut siege = creature_def(SIEGE);
        siege.layout = CardLayout::Transform;
        siege.name = "Siege Fixture".into();
        siege.card_types = vec![CardType::Battle];
        siege.subtypes = vec!["siege".into()];
        siege.power = None;
        siege.toughness = None;
        siege.abilities.push(fixture_ability(
            format!("{SIEGE}:entry"), AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense, amount: 2,
                    required_type: Some(IntrinsicCounterType::Battle),
                },
            }, vec![], vec![],
        ));
        siege.abilities.push(fixture_ability(
            format!("{SIEGE}:defeat"), AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        owner_only: false,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        counter: Some("defense".into()), last_only: true, exile_source: false,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            }, vec![], vec![Operation::SiegeDefeatCast],
        ));
        let spell = format!("{SIEGE}:spell:Reverse");
        siege.secondary_face = Some(CardFaceDefinition {
            face_id: "Reverse".into(), name: "Reverse".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(3), toughness: Some(3), loyalty: None, defense: None, keywords: vec![],
            colors: vec![ManaColor::Green], mana_cost: None, aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![fixture_ability(spell.clone(), AbilityKind::Spell, vec![], vec![])],
        });
        let mut invalid = siege.clone();
        invalid.secondary_face.as_mut().unwrap().abilities.clear();
        assert!(fixture_catalog_v6(vec![invalid]).is_err());
        let catalog = Arc::new(fixture_catalog_v6(vec![siege]).unwrap());
        let mut game = crate::game::Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "siege-defeat".into(), seed: 9, first_player: a, config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![FixtureCard {
                definition: SIEGE.into(), owner: b, controller: b,
                zone: Zone::Hand, tapped: false, commander: false,
            }],
        }).unwrap();
        // Stage the committed zone and counter events between priority windows.
        let opening = game.state.scheduler.pending.take().unwrap();
        assert!(matches!(opening.kind, PendingKind::Priority));
        retire_priority(&mut game.state);
        let original = game.state.cards().find(|card| card.definition == SIEGE).unwrap().reference();
        let proposal = ZoneProposal::for_object(&game.state, original, Zone::Battlefield, Some(a)).unwrap();
        let battle = events::move_zone(&mut game.state, &catalog, proposal).unwrap().object;
        assert_eq!(game.state.object(battle).unwrap().battle_protector, Some(b));
        let remove = |game: &mut crate::game::Game| {
            let prepared = events::prepare_resolved_counters(&game.state, vec![ResolvedCounterLeg {
                object: battle, counter: CounterKind::Defense, direction: CounterDirection::Remove,
                amount: 1, cause: None,
            }]).unwrap();
            events::commit_counters_with_catalog(&mut game.state, &catalog, prepared).unwrap();
        };
        remove(&mut game);
        assert!(!events::has_waiting_triggers(&game.state));
        remove(&mut game);
        assert!(events::has_waiting_triggers(&game.state));
        drive(&catalog, &mut game.state, Work::Check(AfterChecks::Priority { anchor: a })).unwrap();
        let [defeat] = stack(&game.state) else {
            panic!("expected one Siege defeat trigger");
        };
        assert_eq!(defeat.object.source, Some(battle));
        assert_eq!(defeat.object.controller, a);
        let parent = defeat.id;
        let queued = game.snapshot();
        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| matches!(action, Action::Pass), Selection::default());
            game.submit(&command).unwrap();
        };
        let mut departed = crate::game::Game::restore(Arc::clone(&catalog), queued.clone()).unwrap();
        let proposal = ZoneProposal::for_object(&departed.state, battle, Zone::Hand, None).unwrap();
        events::move_zone(&mut departed.state, &catalog, proposal).unwrap();
        pass(&mut departed);
        pass(&mut departed);
        assert!(stack(&departed.state).is_empty());
        assert!(departed.state.objects_in(b, Zone::Exile).is_empty());

        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(a));
        let exiled = game.state.cards().find(|card| card.definition == SIEGE).unwrap().reference();
        assert_eq!(game.state.object(exiled).unwrap().zone, Zone::Exile);
        assert_eq!(game.state.object(exiled).unwrap().owner, b);
        assert_eq!(game.state.face_state(exiled), Some(FaceState::Front));
        let mut ungranted = game.state.clone();
        let direct = ZoneProposal::for_object(&ungranted, exiled, Zone::Stack, Some(a)).unwrap();
        let denied = crate::game::wire::Error::from(
            events::move_zone(&mut ungranted, &catalog, direct).unwrap_err(),
        );
        assert_eq!(denied.code, crate::game::wire::ErrorCode::UnsupportedCapability);
        assert!(denied.detail.contains("exact consumed exile permission"));
        assert_eq!(ungranted.object(exiled).unwrap().zone, Zone::Exile);
        let cast = room_reply(&game, |action| matches!(action, Action::Cast { source, ability }
            if *source == exiled && ability == &spell), Selection::default());
        let before = game.snapshot();
        let mut forged = cast.clone();
        forged.pilot = b;
        assert!(game.submit(&forged).is_err());
        forged.pilot = a;
        forged.offer_id = OfferId(9);
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), before);

        let mut declined = crate::game::Game::restore(Arc::clone(&catalog), before.clone()).unwrap();
        let decline = room_reply(&declined, |action| matches!(action, Action::Choose),
            room_choice("siege_decline", "decline"));
        declined.submit(&decline).unwrap();
        assert_eq!(declined.state.object(exiled).unwrap().zone, Zone::Exile);
        let priority = declined.decision_owner().unwrap();
        assert!(declined.observe(Viewer::Seat(priority)).unwrap().decision.unwrap().offers.iter().all(
            |offer| !matches!(&offer.action, Action::Cast { source, .. } if *source == exiled)
        ));

        let mut restored = crate::game::Game::restore(Arc::clone(&catalog), before).unwrap();
        assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let child = stack(&game.state).last().unwrap();
        assert_ne!(child.id, parent);
        assert_eq!(child.object.program.ability.as_ref(), Some(&spell));
        assert_eq!(child.object.controller, a);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
        let source = child.object.source.unwrap();
        assert_eq!(game.state.object(source).unwrap().owner, b);
        assert_eq!(game.state.face_state(source), Some(FaceState::Back));
        let mut detached = game.state.clone();
        detached
            .scheduler
            .stack
            .last_mut()
            .and_then(|entry| entry.paid_cost.as_mut())
            .unwrap()
            .declaration
            .resolution_parent = None;
        let detached = detached.snapshot(catalog.fingerprint()).restore(&catalog);
        assert!(matches!(
            detached,
            Err(crate::game::state::StateError::InvalidSnapshot(
                "foreign-owned stack card has no spent exile permission"
            ))
        ));
        crate::game::Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut game);
        pass(&mut game);
        let reverse = game.state.cards().find(|card| card.definition == SIEGE).unwrap();
        assert_eq!(reverse.zone, Zone::Battlefield);
        assert_eq!(reverse.controller, a);
        assert_eq!(reverse.face_state(), FaceState::Back);
        assert!(reverse.battle_protector.is_none());
        crate::game::Game::restore(catalog, game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_reuses_the_phyrexian_choice_and_required_discard_on_restore() {
        use crate::game::artifacts::cost::{CostSpec, ExtendedManaCost, ObjectCost, PrintedSymbolPayment, SpecialManaSymbol};
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection};
        use std::sync::Arc;

        const SPELL: &str = "46000000-0000-4000-8000-00000000008a";
        const FODDER: &str = "46000000-0000-4000-8000-00000000008b";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut child = creature_def(SPELL);
        child.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        child.colors = vec![ManaColor::Green];
        child.color_identity = child.colors.clone();
        child.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Discard],
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Phyrexian { color: ManaColor::Green, life_cost: 2 }],
                x_count: 0,
            }),
            ..Default::default()
        });
        let card = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        let mut game = room_play_fixture(vec![child, creature_def(FODDER)], vec![
            card(SPELL, a, Zone::Library), card(FODDER, a, Zone::Hand), card(FODDER, b, Zone::Hand),
        ], &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5);
        let source = game.state.cards().find(|card| card.definition == SPELL).unwrap().reference();
        let payment = |owner| game.state.cards().find(|card| card.definition == FODDER && card.owner == owner).unwrap().reference();
        let (ours, theirs) = (payment(a), payment(b));
        let selection = |object| Selection { choices: vec![ChoiceInput {
            slot: "cost_0".into(), values: vec![ChoiceValue::CostObject { object }],
        }] };
        let cast = |action: &Action| matches!(action, Action::Cast { source: cast, .. } if *cast == source);
        let bad = room_reply(&game, cast, selection(theirs));
        let good = room_reply(&game, cast, selection(ours));
        let saved = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), saved);
        let mut replay = crate::game::Game::restore(Arc::clone(&game.catalog), saved).unwrap();
        assert_eq!(game.submit(&good).unwrap().events, replay.submit(&good).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.state.player(a).unwrap().life, 38);
        assert_eq!(game.state.object(theirs).unwrap().zone, Zone::Hand);
        let paid = stack(&game.state).last().unwrap().paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.printed_symbol, Some(PrintedSymbolPayment::Life));
        assert_eq!(paid.declaration.objects[0].object, ours);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_offers_the_bound_awaken_program_at_its_alternate_price() {
        use crate::game::artifacts::{ActivationSpec, CastMethod, Operation, awaken};
        use crate::game::artifacts::cast_permissions::CastPermission;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target};
        use std::sync::Arc;

        const SPELL: &str = "46000000-0000-4000-8000-00000000008c";
        const LAND: &str = "46000000-0000-4000-8000-00000000008d";
        let a = SeatId(0);
        let mut child = creature_def(SPELL);
        child.card_types = vec![CardType::Sorcery];
        child.power = None;
        child.toughness = None;
        child.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        child.abilities[0].id = format!("{SPELL}:spell:front");
        child.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
        let awakened = format!("{SPELL}:spell:front:awaken");
        let paid_program = awaken::paid_program(&child.abilities[0], awakened.clone(),
            ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] }, 2).unwrap();
        child.abilities.push(paid_program);
        child.abilities.push(fixture_ability(format!("{SPELL}:buyback"),
            AbilityKind::CastPermission { permission: CastPermission::Buyback {
                mana: ManaCost { generic: 1, colored: [0; 6] }, additional_costs: vec![],
            }}, vec![], vec![]));

        let mut land = creature_def(LAND);
        land.card_types = vec![CardType::Land];
        land.subtypes = vec!["forest".into()];
        land.name = "Forest".into();
        land.basic = true;
        land.power = None;
        land.toughness = None;
        land.mana_cost = None;
        land.colors.clear();
        land.abilities = vec![fixture_ability(format!("{LAND}:mana"), AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        }, vec![], vec![])];
        let card = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: a, controller: a, zone,
            tapped: false, commander: false,
        };
        let mut game = room_play_fixture(vec![child, land], vec![
            card(SPELL, Zone::Library), card(LAND, Zone::Battlefield), card(LAND, Zone::Battlefield),
        ], &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5);
        let land = game.state.cards().find(|card| card.definition == LAND).unwrap().reference();
        let cast = |action: &Action| matches!(action, Action::Cast { ability, .. } if *ability == awakened);
        let bad = room_reply(&game, cast, Selection::default());
        let good = room_reply(&game, cast, Selection { choices: vec![
            ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: land } }],
            },
            ChoiceInput {
                slot: "buyback".into(),
                values: vec![ChoiceValue::Option { id: "pay".into() }],
            },
        ] });
        let saved = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), saved);
        let mut replay = crate::game::Game::restore(Arc::clone(&game.catalog), saved).unwrap();
        assert_eq!(game.submit(&good).unwrap().events, replay.submit(&good).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        let entry = stack(&game.state).last().unwrap();
        assert_eq!(entry.object.program.ability.as_deref(), Some(awakened.as_str()));
        let paid = entry.paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.cast_method, CastMethod::Awaken);
        assert_eq!(paid.mana_spent, [0, 0, 0, 0, 2, 0]);
        assert_eq!(paid.default_destination, Some(Zone::Hand));
        assert!(game.state.object(land).unwrap().tapped);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn copied_runestone_uses_the_copiers_library_and_restores_the_paid_child() {
        use crate::game::state::Zone;
        use crate::game::wire::{Action, Selection, Viewer};
        use std::sync::Arc;

        const ORIGINAL: &str = "46000000-0000-4000-8000-000000000073";
        const COPIED: &str = "46000000-0000-4000-8000-000000000074";
        let first = SeatId(0);
        let copier = SeatId(1);
        let free_printed = |id| {
            let mut def = creature_def(id);
            def.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            def
        };
        let card = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone: Zone::Library, tapped: false, commander: false,
        };
        let mut game = room_stack_fixture(
            vec![free_printed(ORIGINAL), free_printed(COPIED)],
            vec![card(ORIGINAL, first), card(COPIED, copier)],
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5,
        );
        let original = stack(&game.state).last().unwrap().id;
        let copy = placement::copy_stack_item(&game.catalog, &mut game.state, original, copier, None)
            .unwrap().unwrap();
        let work = check_priority(first);
        drive(&game.catalog, &mut game.state, work).unwrap();
        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| *action == Action::Pass, Selection::default());
            game.submit(&command).unwrap();
        };
        pass(&mut game);
        pass(&mut game);
        let original_card = game.state.cards().find(|card| card.definition == ORIGINAL).unwrap();
        assert_eq!(original_card.zone, Zone::Library);
        let exiled = game.state.cards().find(|card| card.definition == COPIED).unwrap();
        assert_eq!((exiled.owner, exiled.zone), (copier, Zone::Exile));
        let source = exiled.reference();
        assert_eq!(game.decision_owner(), Some(copier));
        let decision = game.observe(Viewer::Seat(copier)).unwrap().decision.unwrap();
        assert_eq!(decision.offers.iter().filter(|offer| matches!(&offer.action, Action::Cast { .. })).count(), 1);

        let command = room_reply(&game, |action| matches!(action, Action::Cast { source: chosen, .. }
            if *chosen == source), Selection::default());
        let snap = game.snapshot();
        let mut forged = command.clone();
        forged.pilot = first;
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), snap);
        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), snap).unwrap();
        assert_eq!(game.submit(&command).unwrap().events, restored.submit(&command).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let top = stack(&game.state).last().unwrap();
        assert_eq!(top.object.controller, copier);
        assert_eq!(top.paid_cost.as_ref().unwrap().declaration.resolution_parent, Some(copy));
        assert!(stack(&game.state).iter().any(|entry| entry.id == original));
        assert!(stack(&game.state).iter().all(|entry| entry.id != copy));
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_declared_land_back_face_replacement_and_paid_child_resume() {
        use crate::game::artifacts::{ActivationSpec, CardFaceDefinition, CardLayout, EntryRule};
        use crate::game::state::{FaceState, Zone};
        use crate::game::wire::{Action, Selection};
        use std::sync::Arc;
        const MODAL: &str = "46000000-0000-4000-8000-00000000006a";
        const SPELL: &str = "46000000-0000-4000-8000-00000000006b";
        const MANA: &str = "46000000-0000-4000-8000-00000000006c";
        let mut modal = creature_def(MODAL);
        modal.layout = CardLayout::ModalDfc;
        modal.name = "Front creature".into();
        modal.secondary_face = Some(CardFaceDefinition {
            face_id: "Back land".into(), name: "Back land".into(),
            card_types: vec![CardType::Land], legendary: false, basic: false, snow: false,
            world: false, subtypes: vec![], power: None, toughness: None, loyalty: None,
            defense: None, keywords: vec![], colors: vec![], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None,
            abilities: vec![
                fixture_ability(format!("{MODAL}:mana:Back"), AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                }, vec![], vec![]),
                fixture_ability(format!("{MODAL}:entry:Back"), AbilityKind::Entry {
                    rule: EntryRule::TappedUnlessLifePaid { amount: 3 },
                }, vec![], vec![]),
            ],
        });
        let mut mana = creature_def(MANA);
        mana.name = "Forest".into();
        mana.card_types = vec![CardType::Land];
        mana.subtypes = vec!["forest".into()];
        mana.basic = true;
        mana.power = None;
        mana.toughness = None;
        mana.mana_cost = None;
        mana.colors.clear();
        mana.abilities = vec![fixture_ability(format!("{MANA}:mana"), AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        }, vec![], vec![])];
        let card = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: SeatId(0), controller: SeatId(0),
            zone, tapped: false, commander: false,
        };
        let mut child_definition = creature_def(SPELL);
        child_definition.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        });
        let mut game = room_play_fixture(
            vec![modal, child_definition, mana],
            vec![card(MODAL, Zone::Library), card(SPELL, Zone::Library), card(MANA, Zone::Battlefield)],
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5,
        );
        let parent = stack(&game.state).last().unwrap().id;
        let source = game.state.cards().find(|card| card.definition == MODAL).unwrap().reference();
        let land = |action: &Action| matches!(action, Action::PlayLand { source: actual } if *actual == source);
        let before = game.snapshot();
        assert!(game.submit(&room_reply(&game, land, room_choice("runestone_land_face", "front"))).is_err());
        assert_eq!(game.snapshot(), before);
        let back = room_reply(&game, land, room_choice("runestone_land_face", "back"));
        game.submit(&back).unwrap();

        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let replace = room_reply(&game, |action| *action == Action::Choose, room_choice("entry_life", "enter_tapped"));
        assert_eq!(game.submit(&replace).unwrap().events, restored.submit(&replace).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(stack(&game.state).last().unwrap().id, parent);
        let landed = game.state.card(source.id).unwrap();
        assert_eq!(landed.zone, Zone::Battlefield);
        assert_eq!(landed.face_state(), crate::game::state::FaceState::Back);
        assert!(landed.tapped);
        assert_eq!(game.state.player(SeatId(0)).unwrap().land_plays_remaining, 0);

        let forest = game.state.cards().find(|card| card.definition == MANA).unwrap().reference();
        assert!(!game.state.object(forest).unwrap().tapped);
        let spell = game.state.cards().find(|card| card.definition == SPELL).unwrap().reference();
        let cast = room_reply(&game, |action|
            matches!(action, Action::Cast { source, .. } if *source == spell), Selection::default());
        assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(stack(&game.state).iter().all(|item| item.id != parent));
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.kind, StackKind::Spell);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0, 0, 0, 0, 1, 0]);
        assert!(game.state.object(forest).unwrap().tapped);
        assert!(game.state.card(source.id).unwrap().tapped);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn mad_wizard_declares_the_actual_drawn_spells_target_and_replays() {
        use crate::game::artifacts::{Operation, TargetRequirement};
        use crate::game::state::Zone;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target};
        use std::sync::Arc;
        const DRAWN: &str = "46000000-0000-4000-8000-00000000006d";
        let mut spell = creature_def(DRAWN);
        spell.card_types = vec![CardType::Sorcery];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        spell.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
        let library = (0..3).map(|_| FixtureCard {
            definition: DRAWN.into(), owner: SeatId(0), controller: SeatId(0),
            zone: Zone::Library, tapped: false, commander: false,
        }).collect();
        let mut game = room_play_fixture(vec![spell], library,
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:6"), None, None], 8);
        let parent = stack(&game.state).last().unwrap().id;
        let answer = |game: &crate::game::Game, seat| room_reply(
            game, |action| matches!(action, Action::Cast { .. }), Selection { choices: vec![
                ChoiceInput { slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat } }] },
            ] });
        let before = game.snapshot();
        assert!(game.submit(&answer(&game, SeatId(0))).is_err());
        assert_eq!(game.snapshot(), before);
        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), before).unwrap();
        let reply = answer(&game, SeatId(1));
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(stack(&game.state).iter().all(|item| item.id != parent));
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.targets, [Target::Player { seat: SeatId(1) }]);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn copied_mad_wizard_keeps_each_copiers_draw_and_child_authority_separate() {
        use crate::game::artifacts::action_targets::StackAbilityKind;
        use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
        use crate::game::artifacts::{Operation, TargetRequirement};
        use crate::game::state::Zone;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target, Viewer};
        use std::sync::Arc;

        const COPY: &str = "46000000-0000-4000-8000-000000000175";
        const DRAWN: &str = "46000000-0000-4000-8000-000000000176";
        const ORIGINAL: &str = "46000000-0000-4000-8000-000000000177";
        let original_controller = SeatId(0);
        let copier = SeatId(1);
        let mut copy_spell = creature_def(COPY);
        copy_spell.card_types = vec![CardType::Instant];
        copy_spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        copy_spell.power = None;
        copy_spell.toughness = None;
        copy_spell.abilities[0].targets = vec![TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered, source_predicate: None,
        }];
        copy_spell.abilities[0].instructions = vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }];

        let mut drawn = creature_def(DRAWN);
        drawn.card_types = vec![CardType::Sorcery];
        drawn.mana_cost = Some(ManaCost { generic: 3, colored: [0; 6] });
        drawn.power = None;
        drawn.toughness = None;
        drawn.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        drawn.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
        let card = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone, tapped: false, commander: false,
        };
        let mut cards = vec![card(ORIGINAL, original_controller, Zone::Library),
            card(COPY, copier, Zone::Hand), card(COPY, copier, Zone::Hand),
            card(DRAWN, copier, Zone::Hand)];
        cards.extend((0..6).map(|_| card(DRAWN, copier, Zone::Library)));
        let mut game = room_stack_fixture(vec![copy_spell, drawn, creature_def(ORIGINAL)], cards,
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:6"), None, None], 8);
        let original_room = stack(&game.state).last().unwrap().id;
        let other_hand = game.state.cards().find(|card| card.zone == Zone::Hand && card.definition == DRAWN)
            .unwrap().reference();
        drive(&game.catalog, &mut game.state, check_priority(original_controller)).unwrap();

        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| *action == Action::Pass, Selection::default());
            game.submit(&command).unwrap();
        };
        let cast_copy = |game: &mut crate::game::Game, parent| {
            if game.decision_owner() == Some(original_controller) { pass(game); }
            assert_eq!(game.decision_owner(), Some(copier));
            let command = room_reply(game, |action| matches!(action,
                Action::Cast { source, .. } if game.state.object(*source).unwrap().definition == COPY),
                Selection { choices: vec![ChoiceInput {
                    slot: "target_0".into(), values: vec![ChoiceValue::Target {
                        target: Target::Stack { stack: parent },
                    }],
                }] });
            game.submit(&command).unwrap();
            pass(game);
            pass(game);
            let room = stack(&game.state).last().unwrap();
            assert!(room.is_copy);
            assert_eq!(room.object.controller, copier);
            room.id
        };
        let first_copy = cast_copy(&mut game, original_room);
        let second_copy = cast_copy(&mut game, first_copy);
        assert_ne!(first_copy, second_copy);

        fn break_copy_link(value: &mut serde_json::Value, stack: &serde_json::Value) -> usize {
            match value {
                serde_json::Value::Object(row)
                    if row.get("kind").and_then(serde_json::Value::as_str) == Some("trigger_copy_declared")
                        && row.get("stack") == Some(stack) =>
                {
                    row.insert("original".into(), stack.clone());
                    1
                }
                serde_json::Value::Object(row) =>
                    row.values_mut().map(|value| break_copy_link(value, stack)).sum(),
                serde_json::Value::Array(rows) =>
                    rows.iter_mut().map(|value| break_copy_link(value, stack)).sum(),
                _ => 0,
            }
        }
        let mut forged = serde_json::to_value(game.snapshot()).unwrap();
        assert_eq!(break_copy_link(&mut forged, &serde_json::to_value(second_copy).unwrap()), 1);
        assert!(crate::game::Game::restore(Arc::clone(&game.catalog),
            serde_json::from_value(forged).unwrap()).is_err());

        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(copier));
        assert_eq!(game.state.objects_in(original_controller, Zone::Library).len(), 1);
        let decision = game.observe(Viewer::Seat(copier)).unwrap().decision.unwrap();
        let casts: Vec<_> = decision.offers.iter().filter_map(|offer| match &offer.action {
            Action::Cast { source, .. } => Some(*source),
            _ => None,
        }).collect();
        assert_eq!(casts.len(), 3);
        assert!(!casts.contains(&other_hand));
        let cast = |game: &crate::game::Game, seat| room_reply(game,
            |action| matches!(action, Action::Cast { source, .. } if *source == casts[0]),
            Selection { choices: vec![ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Player { seat },
                }],
            }] });
        let before = game.snapshot();
        assert!(game.submit(&cast(&game, copier)).is_err());
        let reply = cast(&game, original_controller);
        let mut wrong_pilot = reply.clone();
        wrong_pilot.pilot = original_controller;
        assert!(game.submit(&wrong_pilot).is_err());
        assert_eq!(game.snapshot(), before);

        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), before).unwrap();
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.controller, copier);
        let paid = child.paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.resolution_parent, Some(second_copy));
        assert_eq!(paid.mana_spent, [0; 6]);
        assert!(stack(&game.state).iter().any(|entry| entry.id == first_copy));
        assert!(stack(&game.state).iter().any(|entry| entry.id == original_room));
        assert!(stack(&game.state).iter().all(|entry| entry.id != second_copy));
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn dungeon_entry_places_ordinary_trigger_before_resolution_and_replays() {
        use crate::game::effects::dungeon::{rooms, tests::{setup_state, pick}, VentureProgress};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        let b = SeatId(1);
        events::enable_event_time(&mut state).unwrap();
        let VentureProgress::Pending(request) = rooms::begin(&catalog, &mut state, a).unwrap()
            else { panic!("expected dungeon selection") };
        let before = state.snapshot(catalog.fingerprint());
        for (actor, value) in [(b, "mad_mage:0"), (a, "undercity:0"), (a, "mad_mage:2")] {
            assert!(rooms::resume(&catalog, &mut state, request.clone(), &pick(value), actor).is_err());
            assert_eq!(state.snapshot(catalog.fingerprint()), before);
        }
        rooms::resume(&catalog, &mut state, request, &pick("mad_mage:0"), a).unwrap();
        assert_eq!(state.player(a).unwrap().life, 40);
        assert!(stack(&state).is_empty());
        events::validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let queued = state.snapshot(catalog.fingerprint());
        let mut replay = queued.restore(&catalog).unwrap();
        for current in [&mut state, &mut replay] {
            let resume = AfterChecks::Priority { anchor: a };
            let Work::PlaceBatch { triggers, resume } =
                placement::place_waiting(&catalog, current, resume, false).unwrap()
            else { panic!("missing room trigger") };
            assert_eq!(triggers.len(), 1);
            let mut forged = triggers[0].clone();
            forged.controller = b;
            assert!(events::validate_trigger_receipt(current, &catalog, &forged).is_err());
            assert!(matches!(placement::place_batch(&catalog, current, triggers, resume).unwrap(),
                Work::PlaceWaiting { recheck: true, .. }));
            let entry = stack(current).last().unwrap();
            assert_eq!(entry.object.kind, StackKind::TriggeredAbility);
            assert_eq!(current.object(entry.object.source.unwrap()).unwrap().zone, Zone::Command);
            assert_eq!(current.player(a).unwrap().life, 40);
            rooms::validate_history(&catalog, current).unwrap();
            let mut altered = current.clone();
            altered.scheduler.stack.clear();
            assert!(rooms::validate_history(&catalog, &altered).is_err());
            assert!(matches!(resolve_one(&catalog, current).unwrap(), Work::Resolve));
            assert_eq!(current.player(a).unwrap().life, 41);
            assert!(matches!(resolve_one(&catalog, current).unwrap(), Work::Check(_)));
            assert!(stack(current).is_empty());
            rooms::validate_history(&catalog, current).unwrap();
        }
        assert_eq!(state.snapshot(catalog.fingerprint()), replay.snapshot(catalog.fingerprint()));
    }

    #[test]
    fn dungeon_targeted_room_uses_placement_and_skips_with_no_legal_creature() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        for choice in ["lost_mine:0", "lost_mine:1", "lost_mine:3"] {
            venture_room(&catalog, &mut state, a, Some(choice));
        }
        let apnap = apnap_order(&state);
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("expected three unresolved rooms") };
        let ids: Vec<_> = order.triggers.iter().map(|t| t.id).collect();
        assert_eq!(ids.len(), 3);
        let ordered = events::order_triggers(&mut state, &order, &ids).unwrap();
        assert!(placement::target_slots(&catalog, &state, &ordered[2]).unwrap().is_none());
        placement::place_batch(&catalog, &mut state, ordered, AfterChecks::Priority { anchor: a }).unwrap();
        assert_eq!(stack(&state).len(), 2);
        assert!(events::journal(&state).iter().any(|row| matches!(
            row.kind, events::EventKind::Scheduler(SchedulerEvent::TriggerUnavailable { trigger })
                if trigger == ids[2]
        )));
        rooms::validate_history(&catalog, &state).unwrap();
        // No creature was created by merely *placing* the Goblin Lair trigger.
        assert!(state.battlefield().next().is_none());
        assert!(matches!(resolve_one(&catalog, &mut state).unwrap(), Work::Resolve));
        assert_eq!(state.battlefield().count(), 1);
    }

    #[test]
    fn dungeon_apnap_preserves_owner_order_and_rejects_a_duplicate_permutation() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state};
        let (catalog, mut state) = setup_state(3);
        let a = SeatId(0);
        let b = SeatId(1);
        venture_room(&catalog, &mut state, b, Some("tomb:0"));
        venture_room(&catalog, &mut state, a, Some("mad_mage:0"));
        venture_room(&catalog, &mut state, a, None);
        let apnap = apnap_order(&state);
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("two original room abilities must be ordered by their controller") };
        assert_eq!(order.actor, a);
        let first = order.triggers[0].id;
        let second = order.triggers[1].id;
        assert_eq!(order.triggers[0].source, order.triggers[1].source);
        assert!(events::order_triggers(&mut state, &order, &[first, first]).is_err());
        let Work::PlaceBatch { triggers, resume } = placement::order_batch(
            &mut state, &order, &[second, first], AfterChecks::Priority { anchor: a },
        ).unwrap() else { panic!("room order not accepted") };
        placement::place_batch(&catalog, &mut state, triggers, resume.clone()).unwrap();
        let Work::PlaceBatch { triggers, resume } = placement::place_waiting(
            &catalog, &mut state, resume, true,
        ).unwrap() else { panic!("nonactive room not placed") };
        placement::place_batch(&catalog, &mut state, triggers, resume).unwrap();
        assert_eq!(stack(&state).len(), 3);
        assert_eq!(stack(&state)[0].trigger_occurrence.unwrap().id, second);
        assert_eq!(stack(&state)[1].trigger_occurrence.unwrap().id, first);
        assert_eq!(stack(&state)[2].object.controller, b);
        rooms::validate_history(&catalog, &state).unwrap();
    }

    #[test]
    fn dungeon_final_room_waits_for_originals_not_copies_and_uses_distinct_visits() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state, DungeonId};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        for choice in [Some("tomb:0"), Some("tomb:3"), None] {
            venture_room(&catalog, &mut state, a, choice);
        }
        let apnap = apnap_order(&state);
        assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("expected unresolved originals") };
        let ids: Vec<_> = order.triggers.iter().map(|t| t.id).collect();
        let originals = events::order_triggers(&mut state, &order, &ids).unwrap();
        placement::place_batch(&catalog, &mut state, originals, AfterChecks::Priority { anchor: a }).unwrap();
        let source = stack(&state)[0].object.source.unwrap();
        assert_eq!(stack(&state).len(), 3);
        let mut rollover = state.clone();
        venture_room(&catalog, &mut rollover, a, Some("tomb:0"));
        assert_eq!(rollover.dungeon_journey(a).unwrap().completed, 1);
        assert_eq!(rollover.dungeon_journey(a).unwrap().active.unwrap().incarnation, 2);
        assert!(rollover.object(source).is_err());
        assert_eq!(stack(&rollover)[0].object.source, Some(source));
        rooms::validate_history(&catalog, &rollover).unwrap();

        // Counter the final room before the other two originals. The copy
        // remaining on the stack has no independent occurrence receipt.
        let last = stack(&state).last().unwrap().id;
        placement::copy_stack_item(&catalog, &mut state, last, a, None).unwrap().unwrap();
        let mut ward = stack_entry(
            StackId(30), a, StackKind::TriggeredAbility, Some(source),
            "30000000-0000-0000-0000-000000000001", Some("counter"),
            vec![], Some(actions::WardPaymentCost::PayLife { amount: 2 }),
        );
        ward.targets_checked = true;
        for remaining in (0..3).rev() {
            assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
            let target = stack(&state)[remaining].id;
            ward.object.targets = vec![crate::game::wire::Target::Stack { stack: target }];
            state.scheduler.stack.push(ward.clone());
            assert!(counter_stack(&catalog, &mut state, &ward, target).unwrap());
            state.scheduler.stack.pop();
        }
        assert_eq!(stack(&state).len(), 1);
        assert!(stack(&state)[0].is_copy);
        let sba::SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap()
            else { panic!("bottommost dungeon did not complete after countering its original triggers") };
        assert!(sba::commit(&catalog, &mut state, plan).unwrap().performed);
        let journey = state.dungeon_journey(a).unwrap();
        assert_eq!(journey.completed_dungeon_count(DungeonId::Tomb), 1);
        assert!(journey.active.is_none());
        assert!(state.object(source).is_err());
        assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
        rooms::validate_history(&catalog, &state).unwrap();
        state.dungeon_state.as_mut().unwrap().journey_mut(a).completed += 1;
        assert!(rooms::validate_history(&catalog, &state).is_err());
    }

    #[test]
    fn counter_stack_counters_non_spell_ability_without_zone_move() {
        let id = "20000000-0000-0000-0000-000000000003";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "counter-ability-test".into(),
                seed: 3,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: a,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let ability = stack_entry(
            StackId(1),
            b,
            StackKind::ActivatedAbility,
            Some(source),
            id,
            Some(&format!("{id}:spell")),
            Vec::new(),
            None,
        );
        let mut ward = stack_entry(
            StackId(2),
            a,
            StackKind::TriggeredAbility,
            Some(source),
            id,
            Some(&format!("{id}:ward")),
            vec![crate::game::wire::Target::Stack { stack: StackId(1) }],
            Some(actions::WardPaymentCost::PayLife { amount: 2 }),
        );
        ward.targets_checked = true;
        state.scheduler.stack = vec![ability, ward.clone()];
        let before = events::tail(&state);
        assert!(counter_stack(&catalog, &mut state, &ward, StackId(1)).unwrap());
        assert_eq!(state.scheduler.stack.len(), 1);
        assert_eq!(state.scheduler.stack[0].id, StackId(2));
        let emitted = events::events_after(&state, before);
        assert!(emitted.iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::Scheduler(SchedulerEvent::StackCountered { stack, by })
                    if stack == StackId(1) && by == StackId(2)
            )
        }));
        assert!(
            !emitted
                .iter()
                .any(|event| matches!(event.kind, events::EventKind::ZoneChanged { .. }))
        );
    }

    #[test]
    fn distinct_mode_history_survives_repeated_cleanup_until_the_next_turn() {
        use crate::game::artifacts::cost::ModeId;
        let id = "20000000-0000-0000-0000-000000000004";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "cleanup-mode-ledger".into(),
                seed: 4,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: b,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.record_distinct_trigger_mode(target, "trigger", ModeId(1));
        let early = super::super::mana_retention::begin(&catalog, &mut state, super::super::mana_retention::Resume::Cleanup);
        assert!(matches!(early, Err(Error { code: ErrorCode::InvalidState, .. })));
        for _ in 0..2 {
            assert!(matches!(enter_step(&catalog, &mut state, Step::Cleanup).unwrap(),
                Work::Check(AfterChecks::Cleanup { force_priority: false })));
            assert!(state.distinct_trigger_modes_used(target, "trigger").contains(&ModeId(1)));
        }
        state.begin_player_turn(b).unwrap();
        assert!(state.distinct_trigger_modes_used(target, "trigger").is_empty());
    }

    #[test]
    fn finish_cleanup_expires_end_of_turn_control_effect() {
        let id = "20000000-0000-0000-0000-000000000004";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "cleanup-control-expire".into(),
                seed: 4,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: b,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.control_effects = vec![
            effects::ControlEffect {
                target,
                controller: a,
                timestamp: 0,
                applied_turn: 1,
                duration: layers::Duration::ZoneObject,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            },
            effects::ControlEffect {
                target,
                controller: b,
                timestamp: 1,
                applied_turn: 1,
                duration: layers::Duration::UntilEndOfTurn,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            },
        ];
        assert!(matches!(enter_step(&catalog, &mut state, Step::Cleanup).unwrap(),
            Work::Check(AfterChecks::Cleanup { force_priority: false })));
        assert_eq!(state.object(target).unwrap().controller, a);
        assert!(state.control_effects.is_empty());
    }

    #[test]
    fn untap_step_rules_prohibit_source_and_allow_other_player_additional() {
        let locked_id = "20000000-0000-0000-0000-000000000005";
        let muse_id = "20000000-0000-0000-0000-000000000006";
        let mut locked = creature_def(locked_id);
        locked.abilities.push(fixture_ability(
            format!("{locked_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::ProhibitSource {
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let mut muse = creature_def(muse_id);
        muse.abilities.push(fixture_ability(
            format!("{muse_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::AdditionalOtherPlayer {
                    subject: UntapSubject::Query {
                        predicate: crate::game::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::ControllerRelation::ContextController,
                            ..crate::game::artifacts::ObjectPredicate::default()
                        },
                    },
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![locked, muse]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-rules-test".into(),
                seed: 5,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: locked_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: muse_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let locked_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let muse_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        untap_battlefield(&catalog, &mut state, a).unwrap();
        assert!(state.object(locked_ref).unwrap().tapped);
        assert!(!state.object(muse_ref).unwrap().tapped);

        // An actor-relative restriction expires even after changing control.
        state.object_mut(muse_ref).unwrap().tapped = true;
        state.prohibit_actor_untap(muse_ref, b).unwrap();
        state.change_control(muse_ref, a).unwrap();
        untap_battlefield(&catalog, &mut state, a).unwrap();
        assert!(!state.object(muse_ref).unwrap().tapped);
        assert!(state.object(muse_ref).unwrap().skip_untap_for.contains(&b));
        state.object_mut(muse_ref).unwrap().tapped = true;
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(muse_ref).unwrap().tapped);
        assert!(state.object(muse_ref).unwrap().skip_untap_for.is_empty());
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(muse_ref).unwrap().tapped);

        assert!(state.prohibit_actor_untap(muse_ref, SeatId(99)).is_err());
        state.prohibit_actor_untap(muse_ref, a).unwrap();
        let departed = state.move_object(muse_ref, Zone::Graveyard, None).unwrap();
        assert!(state.object(departed).unwrap().skip_untap_for.is_empty());
        assert!(state.prohibit_actor_untap(departed, a).is_err());
    }

    #[test]
    fn attached_untap_step_rule_follows_the_current_attachment() {
        let source_id = "20000000-0000-0000-0000-000000000008";
        let target_id = "20000000-0000-0000-0000-000000000009";
        let mut source = creature_def(source_id);
        source.card_types = vec![CardType::Artifact];
        source.subtypes = vec!["equipment".into()];
        source.power = None;
        source.toughness = None;
        source.abilities.push(fixture_ability(
            format!("{source_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
                    filter: Some(crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    }),
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![source, creature_def(target_id)])
                .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "attached-untap-step".into(),
                seed: 10,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: source_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let source_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.attach_to_object(source_ref, target_ref).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target_ref).unwrap().tapped);
        state.detach(source_ref).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target_ref).unwrap().tapped);
    }

    #[test]
    fn attached_untap_monarch_exception_uses_the_subject_controller_after_restore() {
        use crate::game::effects::intrinsic::IntrinsicRule;

        let source_id = "20000000-0000-0000-0000-000000000540";
        let creature_id = "20000000-0000-0000-0000-000000000541";
        let mut source = creature_def(source_id);
        source.card_types = vec![CardType::Artifact];
        source.subtypes = vec!["equipment".into()];
        source.power = None;
        source.toughness = None;
        source.abilities.push(fixture_ability(
            format!("{source_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::Conditional {
                    subject: UntapSubject::AttachedObject { filter: Some(crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                    }) },
                    condition: UntapPublicCondition::SubjectControllerNotMonarch,
                    source_must_be_untapped: false,
                }),
            }, vec![], vec![],
        ));
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![source, creature_def(creature_id)]).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "monarch-exception-subject".into(), seed: 10, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [(source_id, a), (creature_id, b)].into_iter().map(|(definition, owner)| FixtureCard {
                definition: definition.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: true, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let creature = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.attach_to_object(source, creature).unwrap();
        let mut designations = std::mem::take(state.designations_mut());
        IntrinsicRule::AcquireMonarch { player: a }.execute_monarch(&mut state, &catalog, &mut designations, None).unwrap();
        *state.designations_mut() = designations;
        let mut state = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();

        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(creature).unwrap().tapped);
        let mut designations = std::mem::take(state.designations_mut());
        IntrinsicRule::AcquireMonarch { player: b }.execute_monarch(&mut state, &catalog, &mut designations, None).unwrap();
        *state.designations_mut() = designations;
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(creature).unwrap().tapped);
    }

    #[test]
    fn next_turn_fixed_modifier_expires_on_creators_turn_after_control_transfer() {
        use crate::game::artifacts::Keyword;
        use crate::game::layers::{self, Modifier};
        let id = "20000000-0000-0000-0000-000000000219";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "controller-next-turn-modifier".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let target = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let other = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let bonus = Modifier { power: 2, keywords: vec![Keyword::Lifelink], ..Default::default() };
        let read = |state: &State, object| layers::current_characteristics(state, &catalog, object).unwrap().unwrap();
        assert!(!layers::add_modifier_through_next_turn(&mut state, &catalog, &[], a, bonus.clone()).unwrap());
        assert!(layers::add_modifier_through_next_turn(&mut state, &catalog, &[target], a, bonus).unwrap());
        state.change_control(target,b).unwrap();
        layers::expire_end_of_turn(&mut state);
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&state,target).power, Some(4));
        assert!(read(&state,target).has_keyword(Keyword::Lifelink));
        assert_eq!(read(&state,other).power, Some(2));
        assert!(layers::has_dungeon_turn_change(&state,a));
        assert!(!layers::has_dungeon_turn_change(&state,b));
        layers::expire_dungeon_turn_changes(&mut state,b);
        assert_eq!(read(&state,target).power,Some(4));
        layers::expire_dungeon_turn_changes(&mut state,a);
        assert_eq!(read(&state,target).power,Some(2));
        assert!(!read(&state,target).has_keyword(Keyword::Lifelink));
    }

    #[test]
    fn tapped_source_modifier_ends_on_untap_and_survives_control_change_and_restore() {
        use crate::game::artifacts::Keyword;
        use crate::game::layers::{self, Modifier};

        let id = "20000000-0000-0000-0000-000000000119";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "tapped-source-modifier".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let bonus = Modifier { power: 2, toughness: 1, keywords: vec![Keyword::Vigilance], ..Default::default() };
        let read = |state: &State| layers::current_characteristics(state, &catalog, target).unwrap().unwrap();
        let original = read(&state).power.unwrap();
        assert!(!layers::add_while_source_tapped(&mut state, &catalog, source, target, bonus.clone()).unwrap());
        state.set_tapped(source, true).unwrap();
        assert!(layers::add_while_source_tapped(&mut state, &catalog, source, target, bonus).unwrap());
        assert_eq!(read(&state).power, Some(original + 2));
        assert!(read(&state).has_keyword(Keyword::Vigilance));

        state.change_control(source, b).unwrap();
        layers::expire_end_of_turn(&mut state);
        let before = state.snapshot(catalog.fingerprint());
        let bytes = serde_json::to_vec(&before).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&state).power, Some(original + 2));
        assert!(read(&state).has_keyword(Keyword::Vigilance));

        state.set_tapped(source, false).unwrap();
        state.set_tapped(source, true).unwrap();
        assert_eq!(read(&state).power, Some(original));
        assert!(!read(&state).has_keyword(Keyword::Vigilance));
        assert!(state.continuous_effects.is_empty());
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&restored).power, Some(original));
    }

    #[test]
    fn next_untap_land_prohibition_reads_live_control_and_spares_the_stun_counter() {
        use crate::game::artifacts::{fixture_catalog_v6, fixture_forest};
        let land_id = "20000000-0000-0000-0000-000000000619";
        let creature_id = "20000000-0000-0000-0000-000000000620";
        let catalog = fixture_catalog_v6(vec![fixture_forest(land_id), creature_def(creature_id)]).unwrap();
        let a=SeatId(0);
        let b=SeatId(1);
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"next-land-untap".into(),seed:7,first_player:b,config:GameConfig::default(),
            players:["A","B"].into_iter().map(|label|FixturePlayer{label:label.into(),life:40}).collect(),
            cards:[(land_id,b),(creature_id,a)].into_iter().map(|(definition,owner)|FixtureCard{
                definition:definition.into(),owner,controller:owner,zone:Zone::Battlefield,tapped:true,commander:false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let land=zone_refs(&state,b,Zone::Battlefield).unwrap()[0];
        let creature=zone_refs(&state,a,Zone::Battlefield).unwrap()[0];
        state.player_mut(a).unwrap().lands_prohibited_next_untap=true;
        state.change_control(land,a).unwrap();
        state.add_counters(land,"stun",1).unwrap();
        let bytes=serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state=serde_json::from_slice::<crate::game::state::Snapshot>(&bytes).unwrap().restore(&catalog).unwrap();
        let untap_next = |state: &mut State, expected| {
            assert!(matches!(begin_turn(&catalog, state, false).unwrap(), Work::Enter(Step::Untap)));
            assert_eq!(active_player(state), expected);
            assert!(matches!(enter_step(&catalog, state, Step::Untap).unwrap(), Work::Enter(Step::Upkeep)));
        };
        untap_next(&mut state, b);
        assert!(state.player(a).unwrap().lands_prohibited_next_untap);
        untap_next(&mut state, a);
        assert!(state.object(land).unwrap().tapped);
        assert_eq!(state.object(land).unwrap().counters["stun"],1);
        assert!(!state.object(creature).unwrap().tapped);
        assert!(!state.player(a).unwrap().lands_prohibited_next_untap);
        untap_next(&mut state, b);
        untap_next(&mut state, a);
        assert!(state.object(land).unwrap().tapped);
        assert!(!state.object(land).unwrap().counters.contains_key("stun"));
    }

    #[test]
    fn controlled_untap_lock_survives_untap_and_replay_but_not_control_loss() {
        let id = "20000000-0000-0000-0000-000000000019";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "control-untap".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A","B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: true, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        assert!(!state.lock_untap_while_source_controlled(target, source, b).unwrap());
        assert!(state.lock_untap_while_source_controlled(target, source, a).unwrap());
        let snapshot = state.start_source_continuity(source).unwrap().snapshot();
        assert!(state.lock_untap_while_source_tapped(target, source, snapshot).unwrap());
        state.set_tapped(source, false).unwrap();
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target).unwrap().tapped);
        assert_eq!(state.object(target).unwrap().untap_locks_while_source_tapped.len(), 1);
        assert!(!state.lock_untap_while_source_controlled(target, source, a).unwrap());
        state.change_control(source, b).unwrap();
        state.change_control(source, a).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target).unwrap().tapped);
        assert!(state.object(target).unwrap().untap_locks_while_source_tapped.is_empty());
    }

    #[test]
    fn untap_lock_blocks_untap_while_source_remains_tapped() {
        let prison_id = "20000000-0000-0000-0000-000000000010";
        let target_id = "20000000-0000-0000-0000-000000000011";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-lock-hold".into(),
                seed: 10,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: prison_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
        assert!(
            state
                .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
                .unwrap()
        );
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target_ref).unwrap().tapped);
        assert_eq!(
            state
                .object(target_ref)
                .unwrap()
                .untap_locks_while_source_tapped
                .len(),
            1
        );
    }

    #[test]
    fn untap_lock_releases_permanently_when_source_untaps_even_if_retapped() {
        let prison_id = "20000000-0000-0000-0000-000000000012";
        let target_id = "20000000-0000-0000-0000-000000000013";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-lock-release-untap".into(),
                seed: 11,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: prison_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
        state
            .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
            .unwrap();
        // Source untaps and then re-taps before B's untap step.
        state.set_tapped(prison_ref, false).unwrap();
        state.set_tapped(prison_ref, true).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target_ref).unwrap().tapped);
        assert!(
            state
                .object(target_ref)
                .unwrap()
                .untap_locks_while_source_tapped
                .is_empty()
        );
    }

    #[test]
    fn untap_lock_releases_when_source_leaves_battlefield_or_phases_out() {
        let prison_id = "20000000-0000-0000-0000-000000000014";
        let target_id = "20000000-0000-0000-0000-000000000015";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let make_state = |game_id: &str| {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: game_id.into(),
                    seed: 12,
                    first_player: a,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        FixtureCard {
                            definition: prison_id.into(),
                            owner: a,
                            controller: a,
                            zone: Zone::Battlefield,
                            tapped: true,
                            commander: false,
                        },
                        FixtureCard {
                            definition: target_id.into(),
                            owner: b,
                            controller: b,
                            zone: Zone::Battlefield,
                            tapped: true,
                            commander: false,
                        },
                    ],
                },
            )
            .unwrap();
            let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
            let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
            let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
            state
                .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
                .unwrap();
            (state, prison_ref, target_ref)
        };

        // Source leaves battlefield (new incarnation).
        let (mut state_leave, prison_leave, target_leave) = make_state("untap-lock-leave");
        state_leave
            .move_object(prison_leave, Zone::Graveyard, None)
            .unwrap();
        untap_battlefield(&catalog, &mut state_leave, b).unwrap();
        assert!(!state_leave.object(target_leave).unwrap().tapped);

        // Source phases out.
        let (mut state_phase, prison_phase, target_phase) = make_state("untap-lock-phase");
        state_phase.object_mut(prison_phase).unwrap().phased_out = true;
        untap_battlefield(&catalog, &mut state_phase, b).unwrap();
        assert!(!state_phase.object(target_phase).unwrap().tapped);
    }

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
