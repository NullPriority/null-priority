use super::choices::{
    decode_damage_replacement, mulligan_penalty, objects_for, priority_context,
    selected_commander_move, selected_trigger_order,
};
use super::turn::{directed_from, successor_step};
use super::types::{AfterChecks, OpeningRound, PendingDecision, PendingKind};
use super::{
    ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject, Step, active_player,
    apnap_order, draw, event_error, increment, invalid_state, issue, live, record, stack,
    state_error, turn,
};
use crate::game::actions;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::combat::{self, CombatPrompt};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{self, DamageProgress, Trigger, TriggerProgress, ZoneProposal};
use crate::game::layers;
use crate::game::state::{GameResult, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, Error, ErrorCode, Offer, Selection};

pub(super) enum Work {
    Issue(SeatId, PendingKind),
    OpenRound,
    ContinueOpening,
    BeginTurn { fixture: bool },
    Enter(Step),
    Resolve,
    DamageAssignments,
    Check(AfterChecks),
    Done,
}

pub(super) fn drive(catalog: &Catalog, state: &mut State, mut work: Work) -> Result<(), Error> {
    // The guard rejects invalid internal repetition. It never manufactures an outcome.
    for _ in 0..4096 {
        work = match work {
            Work::Issue(actor, kind) => return issue(state, actor, kind),
            Work::OpenRound => open_round(state)?,
            Work::ContinueOpening => continue_opening(state)?,
            Work::BeginTurn { fixture } => begin_turn(state, fixture)?,
            Work::Enter(step) => enter_step(catalog, state, step)?,
            Work::Resolve => resolve_one(catalog, state)?,
            Work::DamageAssignments => damage_assignments(catalog, state)?,
            Work::Check(resume) => settle(catalog, state, resume)?,
            Work::Done => return Ok(()),
        };
    }
    Err(invalid_state(
        "Automatic gameplay transitions did not settle",
    ))
}

pub(super) fn run_response(
    catalog: &Catalog,
    state: &mut State,
    pending: PendingDecision,
    offer: &Offer,
    selection: &Selection,
) -> Result<Work, Error> {
    let actor = pending.actor;
    match pending.kind {
        PendingKind::Opening => opening_response(state, actor, &offer.action, selection),
        PendingKind::Priority => priority_response(catalog, state, actor, offer, selection),
        PendingKind::CleanupDiscard { .. } => {
            let proposals = objects_for(selection, "discard")?
                .into_iter()
                .map(|card| ZoneProposal::for_object(state, card, Zone::Graveyard, None))
                .collect::<Result<Vec<_>, _>>()
                .map_err(event_error)?;
            events::move_zones(state, catalog, proposals).map_err(event_error)?;
            finish_cleanup(state)
        }
        PendingKind::Combat { prompt, remaining } => {
            combat::submit(catalog, state, actor, prompt, selection)?;
            match prompt {
                CombatPrompt::Attackers => Ok(check_priority(active_player(state))),
                CombatPrompt::Blockers => next_blocker(catalog, state, &remaining),
                CombatPrompt::Damage => Ok(Work::DamageAssignments),
            }
        }
        PendingKind::CombatReplacement(continuation) => {
            let selected = decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage(state, *continuation, selected).map_err(event_error)?;
            finish_combat_damage(state, progress)
        }
        PendingKind::Effect(continuation) => {
            let entry = stack(state)
                .last()
                .cloned()
                .ok_or_else(|| invalid_state("Effect parent is missing"))?;
            let progress =
                effects::resume_instruction(state, catalog, &entry, *continuation, selection)?;
            finish_instruction(catalog, state, &entry, progress)
        }
        PendingKind::CommanderZone { request, resume } => {
            combat::complete_commander_zone(
                state,
                catalog,
                request,
                selected_commander_move(selection)?,
            )?;
            Ok(Work::Check(resume))
        }
        PendingKind::TriggerOrder { request, resume } => {
            let ordered = selected_trigger_order(&request, selection)?;
            let triggers =
                events::order_triggers(state, &request, &ordered).map_err(event_error)?;
            place_triggers(state, triggers)?;
            Ok(Work::Check(resume))
        }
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
    };
    record(state, SchedulerEvent::MulliganRound { round: number })?;
    Ok(Work::ContinueOpening)
}

fn opening_response(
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
            let cards = objects_for(selection, "bottom")?;
            state.bottom_hand(seat, &cards).map_err(state_error)?;
            state.player_mut(seat).map_err(invalid_state)?.kept_hand = true;
            let cards = state.objects_in(seat, Zone::Hand).len();
            record(state, SchedulerEvent::Kept { seat, cards })?;
        }
        Action::Mulligan => {
            let round = state.scheduler.opening.number;
            state.scheduler.opening.redrawing.push(seat);
            record(state, SchedulerEvent::MulliganDeclared { seat, round })?;
        }
        _ => return Err(invalid_state("Unexpected opening action")),
    }
    state.scheduler.opening.remaining.remove(0);
    Ok(Work::ContinueOpening)
}

fn continue_opening(state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = state.scheduler.opening.remaining.first() {
        return Ok(Work::Issue(*actor, PendingKind::Opening));
    }
    let size = state.config().opening_hand_size;
    for seat in std::mem::take(&mut state.scheduler.opening.redrawing) {
        state.return_hand_to_library(seat).map_err(state_error)?;
        state.shuffle_library(seat).map_err(invalid_state)?;
        let player = state.player_mut(seat).map_err(invalid_state)?;
        player.mulligans_taken = player
            .mulligans_taken
            .checked_add(1)
            .ok_or_else(|| invalid_state("Mulligan count exhausted"))?;
        draw(state, seat, size)?;
        let penalty = mulligan_penalty(state, seat)?;
        record(state, SchedulerEvent::MulliganRedrawn { seat, penalty })?;
    }
    Ok(Work::OpenRound)
}

fn priority_response(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    offer: &Offer,
    selection: &Selection,
) -> Result<Work, Error> {
    if turn(state).priority != Some(actor) || state.scheduler.passes.contains(&actor) {
        return Err(invalid_state("Pilot no longer holds priority"));
    }
    match offer.action {
        Action::Pass => pass(state, actor),
        Action::Concede => {
            retire_priority(state);
            if eliminate(catalog, state, &[actor])? {
                return Ok(Work::Done);
            }
            Ok(check_priority(actor))
        }
        _ => {
            let context = priority_context(state, actor);
            let outcome =
                actions::apply_priority_offer(state, catalog, &actor, context, offer, selection)?;
            for event in outcome.events {
                events::emit(state, event).map_err(event_error)?;
            }
            if let Some(object) = outcome.stack {
                push_stack(state, object, None)?;
            }
            retire_priority(state);
            Ok(check_priority(actor))
        }
    }
}

fn pass(state: &mut State, actor: SeatId) -> Result<Work, Error> {
    let mana = state.player(actor).map_err(invalid_state)?.mana;
    state.scheduler.passes.push(actor);
    record(state, SchedulerEvent::PriorityPassed { seat: actor, mana })?;
    if apnap_order(state).len() == state.scheduler.passes.len() {
        retire_priority(state);
        if stack(state).is_empty() {
            return advance_step(state);
        }
        return Ok(Work::Resolve);
    }
    let next = directed_from(state, actor, false)
        .into_iter()
        .next()
        .ok_or_else(|| invalid_state("No successor to pass priority"))?;
    if state.scheduler.passes.contains(&next) {
        return Err(invalid_state("Pass round contains a repeated seat"));
    }
    state.scheduler.turn.priority = Some(next);
    Ok(Work::Issue(next, PendingKind::Priority))
}

fn retire_priority(state: &mut State) {
    state.scheduler.turn.priority = None;
    state.scheduler.passes.clear();
}

fn begin_turn(state: &mut State, fixture: bool) -> Result<Work, Error> {
    let prior = turn(state);
    let active = if prior.number == 0 {
        state.starting_player()
    } else {
        directed_from(state, prior.active, false)
            .into_iter()
            .next()
            .ok_or_else(|| invalid_state("No player can begin the next turn"))?
    };
    let number = increment(prior.number, "Turn sequence exhausted")?;
    state.scheduler.turn.active = active;
    state.scheduler.turn.number = number;
    state.begin_player_turn(active).map_err(invalid_state)?;
    record(state, SchedulerEvent::TurnBegan { active, number })?;
    Ok(Work::Enter(if fixture {
        Step::PrecombatMain
    } else {
        Step::Untap
    }))
}

fn advance_step(state: &mut State) -> Result<Work, Error> {
    let step = turn(state).step;
    if step == Step::EndCombat {
        combat::end_combat(state)?;
    }
    let next = match step {
        Step::DeclareAttackers if !combat::has_attackers(state) => Step::EndCombat,
        Step::CombatDamage if combat::has_second_damage_step(state) => Step::CombatDamage,
        Step::Cleanup => Step::Cleanup,
        step => successor_step(step).ok_or_else(|| invalid_state("No successor for turn step"))?,
    };
    for seat in apnap_order(state) {
        state.clear_mana(seat).map_err(invalid_state)?;
    }
    Ok(Work::Enter(next))
}

fn enter_step(catalog: &Catalog, state: &mut State, step: Step) -> Result<Work, Error> {
    let active = active_player(state);
    let number = turn(state).number;
    let include_first_draw = state
        .config()
        .effective_first_player_draws(state.players().len());
    if step == Step::Draw && number == 1 && !include_first_draw {
        return Ok(Work::Enter(Step::PrecombatMain));
    }
    state.scheduler.turn.step = step;
    record(state, SchedulerEvent::StepBegan { active, step })?;
    match step {
        Step::Opening => Err(invalid_state("Opening cannot execute as a turn step")),
        Step::Untap => {
            if live(state, active) {
                for object in zone_refs(state, active, Zone::Battlefield)? {
                    let card = state.object(object).map_err(invalid_state)?;
                    if card.tapped && !card.phased_out {
                        state.set_tapped(object, false).map_err(invalid_state)?;
                    }
                }
            }
            advance_step(state)
        }
        Step::Draw => {
            if live(state, active) {
                draw(state, active, 1)?;
            }
            Ok(check_priority(active))
        }
        Step::BeginningCombat => {
            combat::begin_combat(state);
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
        Step::DeclareAttackers => advance_step(state),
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
                let maximum = state.player(active).map_err(invalid_state)?.max_hand_size;
                let count = state
                    .objects_in(active, Zone::Hand)
                    .len()
                    .saturating_sub(maximum);
                if count > 0 {
                    return Ok(Work::Issue(active, PendingKind::CleanupDiscard { count }));
                }
            }
            finish_cleanup(state)
        }
        Step::Upkeep => {
            events::advance_delays(
                state,
                events::DelayClock::Upkeep {
                    turn: number,
                    active,
                },
            )
            .map_err(event_error)?;
            Ok(check_priority(active))
        }
        Step::End => {
            events::advance_delays(state, events::DelayClock::EndStep { turn: number })
                .map_err(event_error)?;
            Ok(check_priority(active))
        }
        Step::PrecombatMain | Step::EndCombat | Step::PostcombatMain => Ok(check_priority(active)),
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
    let progress = events::prepare_damage(state, proposals).map_err(event_error)?;
    finish_combat_damage(state, progress)
}

fn finish_combat_damage(state: &mut State, progress: DamageProgress) -> Result<Work, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            events::commit_damage(state, draft).map_err(event_error)?;
            combat::finish_damage_step(state)?;
            Ok(check_priority(active_player(state)))
        }
        DamageProgress::Awaiting(continuation) => Ok(Work::Issue(
            continuation.choice().actor,
            PendingKind::CombatReplacement(Box::new(continuation)),
        )),
    }
}

fn finish_cleanup(state: &mut State) -> Result<Work, Error> {
    state.clear_damage();
    layers::expire_end_of_turn(state);
    let number = turn(state).number;
    events::expire_damage_modifiers(state, number);
    for seat in apnap_order(state) {
        state.clear_mana(seat).map_err(invalid_state)?;
    }
    Ok(Work::Check(AfterChecks::Cleanup {
        force_priority: false,
    }))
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
    let mut entry = stack(state)
        .last()
        .cloned()
        .ok_or_else(|| invalid_state("Nothing remains to resolve"))?;
    if !entry.targets_checked {
        if !effects::validate_resolution_targets(state, catalog, &entry)? {
            return finish_resolution(catalog, state, &entry, false);
        }
        state
            .scheduler
            .stack
            .last_mut()
            .ok_or_else(|| invalid_state("Resolving item disappeared"))?
            .targets_checked = true;
        entry.targets_checked = true;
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
    let live = state
        .scheduler
        .stack
        .last_mut()
        .filter(|live| live.id == entry.id && live.instruction == entry.instruction)
        .ok_or_else(|| invalid_state("Effect parent changed while resolving"))?;
    match progress {
        EffectProgress::Complete(InstructionOutcome::Exhausted) => {
            finish_resolution(catalog, state, entry, true)
        }
        EffectProgress::Complete(InstructionOutcome::Applied | InstructionOutcome::Skipped) => {
            live.instruction = live
                .instruction
                .checked_add(1)
                .ok_or_else(|| invalid_state("Instruction cursor exhausted"))?;
            Ok(Work::Resolve)
        }
        EffectProgress::Pending(decision) => Ok(Work::Issue(
            decision.continuation.actor(),
            PendingKind::Effect(Box::new(decision.continuation)),
        )),
    }
}

fn finish_resolution(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    resolved: bool,
) -> Result<Work, Error> {
    if stack(state).last().map(|item| item.id) != Some(entry.id) {
        return Err(invalid_state("Only the top item can finish resolving"));
    }
    if entry.object.kind == StackKind::Spell {
        let source = entry
            .object
            .source
            .ok_or_else(|| invalid_state("Spell has no source card"))?;
        let artifact = catalog.card(&entry.object.program.card).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Resolving card definition is missing",
            )
        })?;
        let permanent = resolved
            && !artifact.has_type(CardType::Instant)
            && !artifact.has_type(CardType::Sorcery);
        let destination = if permanent {
            Zone::Battlefield
        } else {
            Zone::Graveyard
        };
        let controller = permanent.then_some(entry.object.controller);
        let proposal = ZoneProposal::for_object(state, source, destination, controller)
            .map_err(event_error)?;
        events::move_zone(state, catalog, proposal).map_err(event_error)?;
    }
    state.scheduler.stack.pop();
    record(
        state,
        if resolved {
            SchedulerEvent::StackResolved { stack: entry.id }
        } else {
            SchedulerEvent::StackFizzled { stack: entry.id }
        },
    )?;
    Ok(check_priority(active_player(state)))
}

fn check_priority(anchor: SeatId) -> Work {
    Work::Check(AfterChecks::Priority { anchor })
}

fn settle(catalog: &Catalog, state: &mut State, mut resume: AfterChecks) -> Result<Work, Error> {
    let pass = combat::stabilize(catalog, state)?;
    if pass.changed || !pass.defeated.is_empty() || pass.decision.is_some() {
        require_cleanup_priority(&mut resume);
    }
    if !pass.defeated.is_empty() && eliminate(catalog, state, &pass.defeated)? {
        return Ok(Work::Done);
    }
    if let Some(request) = pass.decision {
        if !live(state, request.owner) {
            return Ok(Work::Check(resume));
        }
        return Ok(Work::Issue(
            request.owner,
            PendingKind::CommanderZone { request, resume },
        ));
    }
    if pass.changed || !pass.defeated.is_empty() {
        return Ok(Work::Check(resume));
    }
    let apnap = apnap_order(state);
    match events::next_triggers(state, &apnap).map_err(event_error)? {
        TriggerProgress::Ready(triggers) if triggers.is_empty() => finish_checks(state, resume),
        TriggerProgress::Ready(triggers) => {
            place_triggers(state, triggers)?;
            require_cleanup_priority(&mut resume);
            Ok(Work::Check(resume))
        }
        TriggerProgress::Awaiting(request) => {
            require_cleanup_priority(&mut resume);
            Ok(Work::Issue(
                request.actor,
                PendingKind::TriggerOrder { request, resume },
            ))
        }
    }
}

fn require_cleanup_priority(resume: &mut AfterChecks) {
    if let AfterChecks::Cleanup { force_priority } = resume {
        *force_priority = true;
    }
}

fn finish_checks(state: &mut State, resume: AfterChecks) -> Result<Work, Error> {
    let anchor = match resume {
        AfterChecks::Priority { anchor } => anchor,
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
    state.scheduler.turn.priority = Some(holder);
    Ok(Work::Issue(holder, PendingKind::Priority))
}

fn place_triggers(state: &mut State, triggers: Vec<Trigger>) -> Result<(), Error> {
    for trigger in triggers {
        push_stack(
            state,
            StackObject {
                controller: trigger.controller,
                kind: StackKind::TriggeredAbility,
                source: trigger.source,
                program: ProgramRef {
                    card: trigger.card,
                    ability: Some(trigger.ability),
                },
                targets: Vec::new(),
            },
            Some(trigger.cause),
        )?;
    }
    Ok(())
}

fn push_stack(
    state: &mut State,
    object: StackObject,
    cause: Option<events::EventId>,
) -> Result<(), Error> {
    let controller = object.controller;
    let next = increment(state.scheduler.next_stack, "Stack IDs exhausted")?;
    state.scheduler.next_stack = next;
    let id = StackId(next);
    state.scheduler.stack.push(StackEntry {
        id,
        object,
        instruction: 0,
        targets_checked: false,
    });
    let event = SchedulerEvent::StackAdded {
        stack: id,
        controller,
    };
    if let Some(cause) = cause {
        events::emit_caused(state, cause, events::EventKind::Scheduler(event))
            .map_err(event_error)?;
        return Ok(());
    }
    record(state, event)
}

fn eliminate(catalog: &Catalog, state: &mut State, seats: &[SeatId]) -> Result<bool, Error> {
    state.eliminate_many(seats).map_err(invalid_state)?;
    combat::reconcile_after_departure(catalog, state)?;
    // An ability may retain a departed source. Its live controller decides
    // whether the ability stays; a physical spell also needs a real card.
    let mut stack = std::mem::take(&mut state.scheduler.stack);
    stack.retain(|entry| {
        live(state, entry.object.controller)
            && (entry.object.kind != StackKind::Spell
                || entry.object.source.is_some_and(|source| {
                    state
                        .object(source)
                        .is_ok_and(|card| card.zone == Zone::Stack)
                }))
    });
    state.scheduler.stack = stack;
    retire_priority(state);
    for seat in seats {
        record(state, SchedulerEvent::PlayerEliminated { seat: *seat })?;
    }
    let result = match apnap_order(state).as_slice() {
        [] => GameResult::Draw,
        [winner] => GameResult::Winner(*winner),
        _ => return Ok(false),
    };
    state.set_result(result);
    record(state, SchedulerEvent::GameEnded { result })?;
    Ok(true)
}
