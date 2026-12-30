use super::choices::{
    decode_damage_replacement, mulligan_penalty, objects_for, priority_context,
    selected_commander_move, selected_sba, selected_trigger_order,
};
use super::placement;
use super::policies;
use super::stabilization::{
    after_commit, check_priority, continue_sba, eliminate, retire_priority, settle,
};
use super::turn::{directed_from, successor_step};
use super::types::{AfterChecks, OpeningRound, PendingDecision, PendingKind};
use super::{
    SchedulerEvent, StackEntry, StackKind, Step, active_player, apnap_order, draw, increment,
    invalid_state, issue, live, record, stack, turn,
};
use crate::game::actions;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::combat::{self, CombatPrompt};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{self, DamageProgress, Trigger, ZoneProposal};
use crate::game::layers;
use crate::game::sba;
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, Error, ErrorCode, Offer, Selection};
use crate::priority::{RoundAdvance, announce_priority_pass, plan_consecutive_pass};

pub(super) enum Work {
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

pub(super) fn drive(catalog: &Catalog, state: &mut State, mut work: Work) -> Result<(), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.drive");
    // The guard rejects invalid internal repetition. It never manufactures an outcome.
    for _ in 0..4096 {
        work = match work {
            Work::Issue(actor, kind) => return issue(state, actor, kind),
            Work::Priority(actor) => policies::open_priority(catalog, state, actor)?,
            Work::OpenRound => open_round(state)?,
            Work::ContinueOpening => continue_opening(catalog, state)?,
            Work::BeginTurn { fixture } => begin_turn(state, fixture)?,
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
    offered: &[Offer],
    selection: &Selection,
) -> Result<Work, Error> {
    let actor = pending.actor;
    match pending.kind {
        PendingKind::Opening => opening_response(state, actor, &offer.action, selection),
        PendingKind::Priority => {
            if offer.action == Action::Pass {
                policies::apply_pass_controls(
                    state,
                    catalog,
                    actor,
                    pending.priority_grant,
                    offer,
                    offered,
                    selection,
                )?;
            }
            priority_response(catalog, state, actor, offer, selection)
        }
        PendingKind::CleanupDiscard { .. } => {
            let proposals = objects_for(selection, "discard")?
                .into_iter()
                .map(|card| ZoneProposal::for_object(state, card, Zone::Graveyard, None))
                .collect::<Result<Vec<_>, _>>()?;
            events::move_zones(state, catalog, proposals)?;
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
                events::resume_damage_with_catalog(state, catalog, *continuation, selected)?;
            finish_combat_damage(catalog, state, progress)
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
            state.bottom_hand(seat, &cards)?;
            state.player_mut(seat)?.kept_hand = true;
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

fn continue_opening(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    if let Some(actor) = state.scheduler.opening.remaining.first() {
        return Ok(Work::Issue(*actor, PendingKind::Opening));
    }
    let size = state.config().opening_hand_size;
    for seat in std::mem::take(&mut state.scheduler.opening.redrawing) {
        state.return_hand_to_library(seat)?;
        state.shuffle_library(seat)?;
        let player = state.player_mut(seat)?;
        player.mulligans_taken = player
            .mulligans_taken
            .checked_add(1)
            .ok_or_else(|| invalid_state("Mulligan count exhausted"))?;
        draw(catalog, state, seat, size, events::DrawMode::Opening)?;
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
        Action::Pass => pass(state, actor, false),
        Action::Concede => concede_at_priority(catalog, state, actor),
        _ => {
            let context = priority_context(state, actor);
            let outcome =
                actions::apply_priority_offer(state, catalog, &actor, context, offer, selection)?;
            placement::publish_action(
                catalog,
                state,
                outcome.stack,
                outcome.events,
                outcome.paid_cost,
            )?;
            retire_priority(state);
            Ok(Work::Check(AfterChecks::RetainedPriority { anchor: actor }))
        }
    }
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
    if eliminate(catalog, state, &[actor])? {
        return Ok(Work::Done);
    }
    Ok(check_priority(actor))
}

pub(super) fn pass(state: &mut State, actor: SeatId, automatic: bool) -> Result<Work, Error> {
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
        record(state, SchedulerEvent::PriorityPassed { seat: actor, mana })?;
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
            advance_step(state)
        }
    }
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
    state.begin_player_turn(active)?;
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
        state.clear_mana(seat)?;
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
    policies::note_step(state)?;
    events::publish_step(state, catalog, number, active, step)?;
    match step {
        Step::Opening => Err(invalid_state("Opening cannot execute as a turn step")),
        Step::Untap => {
            if live(state, active) {
                let battlefield = zone_refs(state, active, Zone::Battlefield)?;
                if catalog.schema_version() >= 4 {
                    let mut untapping = Vec::new();
                    for object in battlefield {
                        let card = state.object(object)?;
                        if card.tapped && !card.phased_out {
                            untapping.push(object);
                        }
                    }
                    events::commit_ordinary_taps(
                        state,
                        catalog,
                        &untapping,
                        false,
                        events::CommittedTapCause::UntapStep,
                    )?;
                } else {
                    for object in battlefield {
                        let card = state.object(object)?;
                        if card.tapped && !card.phased_out {
                            state.set_tapped(object, false)?;
                        }
                    }
                }
            }
            advance_step(state)
        }
        Step::Draw => {
            if live(state, active) {
                draw(catalog, state, active, 1, events::DrawMode::DuringPlay)?;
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
                let maximum = state.player(active)?.max_hand_size;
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
        Step::Upkeep | Step::End => Ok(check_priority(active)),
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
            events::commit_damage_with_catalog(state, catalog, draft)?;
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
        state.clear_mana(seat)?;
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
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.resolve_instruction");
    let mut entry = stack(state)
        .last()
        .cloned()
        .ok_or_else(|| invalid_state("Nothing remains to resolve"))?;
    if !entry.targets_checked {
        if entry.object.kind == StackKind::TriggeredAbility
            && !events::intervening_condition_holds(state, catalog, &entry)?
        {
            state.scheduler.stack.pop();
            record(
                state,
                SchedulerEvent::StackTriggerConditionFailed { stack: entry.id },
            )?;
            return Ok(check_priority(active_player(state)));
        }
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
        .filter(|live| &**live == entry)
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

fn finish_resolution(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    resolved: bool,
) -> Result<Work, Error> {
    if stack(state).last() != Some(entry) {
        return Err(invalid_state("Only the top item can finish resolving"));
    }
    if entry.object.kind == StackKind::Spell {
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
        if permanent && let Some(enchant) = &artifact.aura_enchant {
            enter_aura_spell(catalog, state, entry, enchant)?;
        } else {
            move_spell_card(catalog, state, entry, destination, controller)?;
        }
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

pub(crate) fn counter_stack(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<bool, Error> {
    if !resolving.targets_checked || stack(state).last() != Some(resolving) {
        return Err(invalid_state(
            "Counter instruction is outside its resolving stack item",
        ));
    }
    if target == resolving.id
        || !resolving
            .object
            .targets
            .contains(&crate::game::wire::Target::Stack { stack: target })
    {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter target is outside the announced binding",
        ));
    }
    let Some((index, countered)) = stack(state)
        .iter()
        .enumerate()
        .find(|(_, item)| item.id == target)
        .map(|(index, item)| (index, item.clone()))
    else {
        return Ok(false);
    };
    if countered.object.kind != StackKind::Spell {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter target is not a spell",
        ));
    }
    move_spell_card(catalog, state, &countered, Zone::Graveyard, None)?;
    state.scheduler.stack.remove(index);
    record(
        state,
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
) -> Result<(), Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Spell has no source card"))?;
    let proposal = ZoneProposal::for_object(state, source, destination, controller)?;
    if proposal.origin != Zone::Stack {
        return Err(invalid_state("Spell source is no longer on the stack"));
    }
    events::move_zone(state, catalog, proposal)?;
    Ok(())
}

fn enter_aura_spell(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    enchant: &crate::game::artifacts::AuraEnchant,
) -> Result<(), Error> {
    use crate::game::attachments::{
        AuraEntry, AuraEntryFailure, AuraEntryProgress, prepare_aura_entry,
    };
    use crate::game::wire::Target;

    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Aura has no stack incarnation"))?;
    let [Target::Object { object: recipient }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("Aura does not bind one chosen recipient"));
    };
    let controller = entry.object.controller;
    match prepare_aura_entry(
        state,
        catalog,
        enchant,
        source,
        controller,
        AuraEntry::SpellTarget(*recipient),
    )? {
        AuraEntryProgress::Attach(prepared) => {
            let proposal =
                ZoneProposal::for_object(state, source, Zone::Battlefield, Some(controller))?;
            events::move_zone_attached(state, catalog, proposal, enchant, prepared)?;
            Ok(())
        }
        AuraEntryProgress::NoEntry(AuraEntryFailure::StackToOwnersGraveyard) => {
            move_spell_card(catalog, state, entry, Zone::Graveyard, None)
        }
        _ => Err(invalid_state(
            "A targeted Aura spell cannot open a second entry choice",
        )),
    }
}
