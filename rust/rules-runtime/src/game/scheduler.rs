//! Authoritative request validation and game transition scheduling.
//!
//! Game stages a single transaction around each call to submit. This module
//! advances that staged state to the next external decision or game result.

mod choices;
mod continuation;
mod execution;
mod placement;
mod stabilization;
mod turn;
mod types;

pub use turn::{active_player, apnap_order, turn};
pub use types::{
    Direction, ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState,
    StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState,
};

pub(crate) use super::events::TriggerReceiptId;
pub(crate) use choices::{
    damage_replacement_slot, decode_damage_replacement, decode_zone_replacement, priority_context,
    zone_replacement_slot,
};
use choices::{decision_for, validate_prefix, validate_selection};
pub(crate) use continuation::validate_restored;
pub(crate) use execution::counter_stack;
use execution::{Work, drive, run_response};
pub(crate) use placement::{equivalent_trigger_order, public_stack_card, trigger_order_previews};
use std::fmt::Display;
pub(crate) use types::{PendingDecision, PendingKind};

use super::actions;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{SeatId, State, StateError};
use super::wire::{
    Command, Decision, DecisionId, Error, ErrorCode, Offer, OfferId, PaymentQuoteRequest,
    Transition,
};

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
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.decision");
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
    authorize_header(
        state,
        command.pilot,
        command.expected_revision,
        command.decision_id,
    )
    .map(|_| ())
}

fn authorize_header(
    state: &State,
    actor: SeatId,
    expected_revision: u64,
    decision_id: DecisionId,
) -> Result<&PendingDecision, Error> {
    if state.result().is_some() {
        return Err(Error::new(ErrorCode::TerminalGame, "Game has ended"));
    }
    if expected_revision != state.revision() {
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
    if decision_id != pending.id {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "Decision is no longer pending",
        ));
    }
    if actor != pending.actor {
        return Err(Error::new(
            ErrorCode::ForeignPilot,
            "Decision belongs to another pilot",
        ));
    }
    Ok(pending)
}

fn authorize_offer(
    catalog: &Catalog,
    state: &State,
    pending: &PendingDecision,
    id: OfferId,
) -> Result<Offer, Error> {
    decision_for(catalog, state, pending)?
        .offers
        .into_iter()
        .find(|offer| offer.id == id)
        .ok_or_else(|| Error::new(ErrorCode::UnknownOffer, "Offer is no longer available"))
}

pub(crate) fn quote_payment(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    request: &PaymentQuoteRequest,
) -> Result<actions::PaymentQuote, Error> {
    let pending = authorize_header(state, actor, request.expected_revision, request.decision_id)?;
    let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
    if !matches!(pending.kind, PendingKind::Priority) {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Payment quote requires a live priority offer",
        ));
    }
    validate_prefix(&offer, &request.prefix)?;
    actions::quote_payment(
        state,
        catalog,
        &actor,
        priority_context(state, actor),
        &offer,
        &request.prefix,
    )
}
pub(crate) fn submit(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
) -> Result<Transition, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.submit");
    let pending = authorize_header(
        state,
        command.pilot,
        command.expected_revision,
        command.decision_id,
    )?;
    let offer = authorize_offer(catalog, state, pending, command.offer_id)?;
    validate_selection(&offer, &command.selection)?;
    let event_cursor = events::tail(state);
    let revision = state.advance_revision().map_err(invalid_state)?;
    let pending = state
        .scheduler
        .pending
        .take()
        .ok_or_else(|| invalid_state("Decision vanished after authorization"))?;
    let work = run_response(catalog, state, pending, &offer, &command.selection)?;
    drive(catalog, state, work)?;
    Ok(Transition {
        revision,
        events: events::events_after(state, event_cursor).to_vec(),
    })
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
