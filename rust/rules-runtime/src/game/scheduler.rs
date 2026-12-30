//! Authoritative request validation and game transition scheduling.
//!
//! Game stages a single transaction around each call to submit. This module
//! advances that staged state to the next external decision or game result.

mod choices;
mod execution;
mod turn;
mod types;

pub use turn::{active_player, apnap_order, turn};
pub use types::{
    Direction, ProgramRef, SchedulerEvent, SchedulerState, StackEntry, StackKind, StackObject,
    Step, TurnState,
};

pub(crate) use choices::{
    damage_replacement_slot, decode_damage_replacement, decode_zone_replacement,
    zone_replacement_slot,
};
use choices::{decision_for, validate_selection};
use execution::{Work, drive, run_response};
use std::collections::BTreeSet;
use std::fmt::Display;
use turn::directed_from;
use types::{PendingDecision, PendingKind};

use super::artifacts::{AbilityKind, Catalog};
use super::effects;
use super::events::{self, EventKind};
use super::state::{SeatId, State, StateError, Zone};
use super::wire::{Command, Decision, DecisionId, Error, ErrorCode, Transition};

pub(crate) fn initialize(catalog: &Catalog, state: &mut State) -> Result<(), Error> {
    if state.scheduler.initialized {
        return validate_restored(catalog, state);
    }
    initialize_anchor(state);
    let hand_size = state.config().opening_hand_size;
    for seat in apnap_order(state) {
        draw(state, seat, hand_size)?;
    }
    drive(catalog, state, Work::OpenRound)
}

/// A separately selected, checked test fixture starts after its preloaded opening.
pub(crate) fn initialize_fixture(catalog: &Catalog, state: &mut State) -> Result<(), Error> {
    if state.scheduler.initialized {
        return validate_restored(catalog, state);
    }
    initialize_anchor(state);
    drive(catalog, state, Work::BeginTurn { fixture: true })
}

fn initialize_anchor(state: &mut State) {
    state.scheduler.turn.active = state.starting_player();
    state.scheduler.initialized = true;
}

pub fn decision(catalog: &Catalog, state: &State) -> Result<Option<Decision>, Error> {
    state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| {
            validate_pending_header(state, pending)?;
            decision_for(catalog, state, pending)
        })
        .transpose()
}

pub fn decision_owner(state: &State) -> Option<SeatId> {
    state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| pending.actor)
}

pub fn priority_pass_count(state: &State) -> usize {
    state.scheduler.passes.len()
}

pub fn stack(state: &State) -> &[StackEntry] {
    &state.scheduler.stack
}

pub(crate) fn validate_command_header(state: &State, command: &Command) -> Result<(), Error> {
    if state.result().is_some() {
        return Err(Error::new(ErrorCode::TerminalGame, "Game has ended"));
    }
    if command.expected_revision != state.revision() {
        return Err(Error::new(
            ErrorCode::StaleRevision,
            "Command revision changed",
        ));
    }
    let pending = state
        .scheduler
        .pending
        .as_ref()
        .ok_or_else(|| Error::new(ErrorCode::StaleDecision, "No decision is pending"))?;
    validate_pending_header(state, pending)?;
    if command.decision_id != pending.id {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "Decision is no longer pending",
        ));
    }
    if command.pilot != pending.actor {
        return Err(Error::new(
            ErrorCode::ForeignPilot,
            "Decision belongs to another pilot",
        ));
    }
    Ok(())
}

pub(crate) fn submit(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
) -> Result<Transition, Error> {
    validate_command_header(state, command)?;
    let pending = state
        .scheduler
        .pending
        .as_ref()
        .ok_or_else(|| invalid_state("Decision vanished after authorization"))?;
    let decision = decision_for(catalog, state, pending)?;
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.id == command.offer_id)
        .ok_or_else(|| Error::new(ErrorCode::UnknownOffer, "Offer is no longer available"))?;
    validate_selection(offer, &command.selection)?;

    let event_cursor = events::tail(state);
    let revision = state.advance_revision().map_err(invalid_state)?;
    let pending = state
        .scheduler
        .pending
        .take()
        .ok_or_else(|| invalid_state("Decision vanished after authorization"))?;
    let work = run_response(catalog, state, pending, offer, &command.selection)?;
    drive(catalog, state, work)?;
    Ok(Transition {
        revision,
        events: events::events_after(state, event_cursor).to_vec(),
    })
}

pub(crate) fn validate_restored(catalog: &Catalog, state: &State) -> Result<(), Error> {
    super::combat::validate_checkpoint(catalog, state)?;
    let scheduler = &state.scheduler;
    let turn = turn(state);
    state.player(turn.active).map_err(invalid_state)?;
    if !scheduler.initialized || (turn.number == 0) != (turn.step == Step::Opening) {
        return Err(invalid_state("Invalid saved turn boundary"));
    }
    let mut ids = BTreeSet::new();
    for entry in stack(state) {
        if entry.id.0 == 0 || entry.id.0 > scheduler.next_stack || !ids.insert(entry.id) {
            return Err(invalid_state("Invalid saved stack identity"));
        }
        validate_stack_entry(catalog, state, entry)?;
    }
    if state.result().is_some() {
        if turn.priority.is_some() || scheduler.pending.is_some() || !scheduler.passes.is_empty() {
            return Err(invalid_state("Terminal game retains a pilot request"));
        }
        return Ok(());
    }
    let pending = scheduler
        .pending
        .as_ref()
        .ok_or_else(|| invalid_state("Live game has no decision"))?;
    validate_pending_header(state, pending)?;
    if stack(state).iter().any(|entry| entry.targets_checked)
        && (!matches!(pending.kind, PendingKind::Effect(_))
            || stack(state)
                .iter()
                .rev()
                .skip(1)
                .any(|entry| entry.targets_checked))
    {
        return Err(invalid_state(
            "Saved resolving instruction has no matching decision",
        ));
    }
    if matches!(pending.kind, PendingKind::Priority) {
        validate_priority(state, pending.actor)?;
    } else if turn.priority.is_some() || !scheduler.passes.is_empty() {
        return Err(invalid_state("Nonpriority request has an open pass round"));
    }
    match &pending.kind {
        PendingKind::Opening => {
            if turn.step != Step::Opening
                || scheduler.opening.number == 0
                || scheduler.opening.remaining.first() != Some(&pending.actor)
                || !stack(state).is_empty()
            {
                return Err(invalid_state("Opening decision does not match its round"));
            }
            let opening = &scheduler.opening;
            let mut seen = BTreeSet::new();
            for actor in opening.remaining.iter().chain(&opening.redrawing) {
                let player = state.player(*actor).map_err(invalid_state)?;
                if !player.in_game || player.kept_hand || !seen.insert(actor) {
                    return Err(invalid_state("Invalid opening round roster"));
                }
            }
        }
        PendingKind::Effect(continuation) => {
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Effect has no resolving stack item"))?;
            if !entry.targets_checked || continuation.actor() != pending.actor {
                return Err(invalid_state("Effect request changed"));
            }
            effects::validate_continuation(state, catalog, entry, continuation)?;
        }
        PendingKind::CommanderZone { request, resume } => {
            validate_check_resume(state, resume)?;
            let card = state.object(request.object).map_err(invalid_state)?;
            if request.owner != pending.actor
                || card.owner != request.owner
                || card.commander.is_none()
                || !card.commander_zone_pending
                || !matches!(card.zone, Zone::Exile | Zone::Graveyard)
            {
                return Err(invalid_state("Commander decision changed"));
            }
        }
        PendingKind::CombatReplacement(continuation) => {
            if turn.step != Step::CombatDamage || continuation.choice().actor != pending.actor {
                return Err(invalid_state("Combat replacement decision changed"));
            }
            events::validate_damage_continuation(state, continuation).map_err(event_error)?;
        }
        PendingKind::TriggerOrder { request, resume } => {
            if request.actor != pending.actor {
                return Err(invalid_state("Trigger order decision changed"));
            }
            validate_check_resume(state, resume)?;
            events::validate_trigger_order(state, request).map_err(event_error)?;
        }
        PendingKind::CleanupDiscard { count } => {
            let player = state.player(pending.actor).map_err(invalid_state)?;
            let expected = state
                .objects_in(pending.actor, Zone::Hand)
                .len()
                .saturating_sub(player.max_hand_size);
            if turn.step != Step::Cleanup
                || turn.active != pending.actor
                || *count == 0
                || *count != expected
            {
                return Err(invalid_state("Cleanup discard request changed"));
            }
        }
        PendingKind::Combat { prompt, remaining } => {
            if !execution::combat_prompt_matches(state, pending.actor, *prompt, remaining) {
                return Err(invalid_state("Combat request changed"));
            }
        }
        PendingKind::Priority => {}
    }
    decision_for(catalog, state, pending)?;
    Ok(())
}

fn validate_check_resume(state: &State, resume: &types::AfterChecks) -> Result<(), Error> {
    match resume {
        types::AfterChecks::Priority { anchor } if turn(state).step != Step::Opening => {
            state.player(*anchor).map_err(invalid_state)?;
            Ok(())
        }
        types::AfterChecks::Cleanup {
            force_priority: true,
        } if turn(state).step == Step::Cleanup => Ok(()),
        _ => Err(invalid_state(
            "Suspended mandatory work changed its turn boundary",
        )),
    }
}

fn validate_priority(state: &State, actor: SeatId) -> Result<(), Error> {
    let turn = turn(state);
    let passed = &state.scheduler.passes;
    if turn.priority != Some(actor)
        || !live(state, actor)
        || matches!(turn.step, Step::Opening | Step::Untap)
        || passed.contains(&actor)
        || passed.iter().collect::<BTreeSet<_>>().len() != passed.len()
        || passed.iter().any(|seat| !live(state, *seat))
    {
        return Err(invalid_state("Invalid pass round"));
    }
    for (seat, next) in passed.iter().zip(passed.iter().skip(1).chain([&actor])) {
        if directed_from(state, *seat, false).first() != Some(next) {
            return Err(invalid_state("Pass round skips a live seat"));
        }
    }
    Ok(())
}

fn validate_stack_entry(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    let object = &entry.object;
    let card = catalog
        .card(&object.program.card)
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Invalid stack card definition"))?;
    if !live(state, object.controller) {
        return Err(invalid_state("Stack controller is no longer a live seat"));
    }
    if object.kind == StackKind::Spell {
        let source = object
            .source
            .ok_or_else(|| invalid_state("Spell has no physical card"))?;
        let source = state.object(source).map_err(invalid_state)?;
        if source.zone != Zone::Stack
            || source.controller != object.controller
            || source.definition != object.program.card
        {
            return Err(invalid_state(
                "Spell source is no longer its stack incarnation",
            ));
        }
    }
    let instruction_count = match &object.program.ability {
        Some(id) => {
            let ability = card
                .abilities
                .iter()
                .find(|ability| ability.id == *id)
                .ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "Ability is outside its stack card",
                    )
                })?;
            let matches = match object.kind {
                StackKind::Spell => matches!(ability.kind, AbilityKind::Spell),
                StackKind::TriggeredAbility => {
                    matches!(ability.kind, AbilityKind::Triggered { .. })
                }
                StackKind::ActivatedAbility => false,
            };
            if !matches || ability.targets.len() != object.targets.len() {
                return Err(invalid_state("Stack operation does not match its artifact"));
            }
            ability.instructions.len()
        }
        None => return Err(invalid_state("Stack object has no executable ability")),
    };
    if entry.instruction > instruction_count || (!entry.targets_checked && entry.instruction != 0) {
        return Err(invalid_state("Stack instruction cursor is invalid"));
    }
    Ok(())
}

fn validate_pending_header(state: &State, pending: &PendingDecision) -> Result<(), Error> {
    if pending.id.0 == 0
        || pending.id.0 != state.scheduler.next_decision
        || !live(state, pending.actor)
    {
        return Err(invalid_state("Invalid saved decision identity"));
    }
    // M1.0 issued one decision at revision zero, then one after each
    // accepted nonterminal transition. Its saved decision ID binds the
    // revision even though that format did not store a separate stamp.
    let issued_revision = pending
        .issued_revision
        .or_else(|| pending.id.0.checked_sub(1));
    if issued_revision != Some(state.revision()) {
        return Err(invalid_state(
            "Pending decision belongs to another revision",
        ));
    }
    Ok(())
}

fn issue(state: &mut State, actor: SeatId, kind: PendingKind) -> Result<(), Error> {
    if state.scheduler.pending.is_some() || state.result().is_some() || !live(state, actor) {
        return Err(invalid_state("Cannot issue this decision to the pilot"));
    }
    let counter = increment(state.scheduler.next_decision, "Decision ID exhausted")?;
    state.scheduler.next_decision = counter;
    state.scheduler.pending = Some(PendingDecision {
        id: DecisionId(counter),
        issued_revision: Some(state.revision()),
        actor,
        kind,
    });
    Ok(())
}

fn live(state: &State, seat: SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

fn increment(counter: u64, label: &str) -> Result<u64, Error> {
    counter.checked_add(1).ok_or_else(|| invalid_state(label))
}

fn record(state: &mut State, kind: SchedulerEvent) -> Result<(), Error> {
    events::emit(state, EventKind::Scheduler(kind)).map_err(event_error)?;
    Ok(())
}

fn draw(state: &mut State, seat: SeatId, count: usize) -> Result<(), Error> {
    for _ in state.draw(seat, count).map_err(state_error)? {
        events::emit(state, EventKind::CardDrawn { seat }).map_err(event_error)?;
    }
    Ok(())
}

fn state_error(error: StateError) -> Error {
    match error {
        StateError::Unsupported(capability) => {
            Error::unsupported(capability, "state", error.to_string())
        }
        _ => invalid_state(error),
    }
}

fn invalid_state(error: impl Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

fn event_error(error: events::EventError) -> Error {
    match error {
        events::EventError::Unsupported(capability) => {
            Error::unsupported(capability, "events", error.to_string())
        }
        _ => invalid_state(error),
    }
}
