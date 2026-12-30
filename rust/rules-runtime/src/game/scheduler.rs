//! Authoritative request validation and game transition scheduling.
//!
//! Game stages a single transaction around each call to submit. This module
//! advances that staged state to the next external decision or game result.

mod choices;
mod continuation;
mod execution;
mod placement;
mod policies;
pub(crate) mod replies;
mod stabilization;
mod turn;
mod types;

pub use policies::{
    PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus,
    PriorityWindowOutcome,
};
pub(crate) use policies::{
    edit_priority, fork_timeline, manual_active_main, priority_status, priority_window_clock,
};
pub use turn::{active_player, apnap_order, turn};
pub use types::{
    Direction, ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState,
    StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState,
};

pub(crate) use super::events::TriggerReceiptId;
use choices::decision_for;
pub(crate) use choices::{
    damage_replacement_slot, decode_damage_replacement, decode_optional_effect,
    decode_zone_replacement, optional_effect_slot, priority_context, zone_replacement_slot,
};
pub(crate) use continuation::validate_restored;
pub(crate) use execution::counter_stack;
use execution::{Work, drive, run_response};
pub(crate) use placement::{equivalent_trigger_order, public_stack_card, trigger_order_previews};
use replies::{ReplyCompleteness, validate_reply};
use std::fmt::Display;
pub(crate) use types::{PendingDecision, PendingKind};

use super::actions;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{SeatId, State};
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
        draw(catalog, state, seat, hand_size, events::DrawMode::Opening)?;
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

pub(crate) fn optional_effect_body<'a>(
    catalog: &'a Catalog,
    state: &State,
    seat: SeatId,
) -> Option<(OfferId, &'a [super::artifacts::Operation])> {
    let pending = state
        .scheduler
        .pending
        .as_ref()
        .filter(|pending| pending.actor == seat)?;
    let PendingKind::Effect(held) = &pending.kind else {
        return None;
    };
    if held.actor() != seat || !live(state, seat) {
        return None;
    }
    held.optional_effect_body(catalog, stack(state).last()?)
        .map(|body| (EFFECT_CHOICE_OFFER, body))
}
const EFFECT_CHOICE_OFFER: OfferId = OfferId(0);

/// One actor-scoped inspection of the exact library request already held.
pub(crate) fn library_prompt<'a>(
    catalog: &Catalog,
    state: &'a State,
    viewer: SeatId,
) -> Result<Option<(OfferId, super::effects::AuthorizedLibraryPrompt<'a>)>, Error> {
    let Some(pending) = state
        .scheduler
        .pending
        .as_ref()
        .filter(|pending| pending.actor == viewer && live(state, viewer))
    else {
        return Ok(None);
    };
    let PendingKind::Effect(continuation) = &pending.kind else {
        return Ok(None);
    };
    if continuation.actor() != viewer {
        return Err(invalid_state("Pending effect changed its responding actor"));
    }
    validate_pending_header(state, pending)?;
    let entry = stack(state)
        .last()
        .ok_or_else(|| invalid_state("Held library request has no active stack entry"))?;
    Ok(continuation
        .authorized_library_prompt(state, catalog, entry, viewer)?
        .map(|prompt| (EFFECT_CHOICE_OFFER, prompt)))
}

pub fn decision_kind(state: &State) -> Option<super::wire::DecisionKind> {
    state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| pending.kind.decision_kind())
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

/// Waiting batch rows that have been transferred into a held stack-placement
/// decision and are still dependent on current/departure occurrence facts.
pub fn pending_trigger_frames(state: &State) -> impl Iterator<Item = &events::Trigger> {
    let (first, remaining) = match state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| &pending.kind)
    {
        Some(PendingKind::TriggerTarget {
            trigger, remaining, ..
        }) => (Some(trigger.as_ref()), remaining.as_slice()),
        Some(PendingKind::TriggerOrder { request, .. }) => (None, request.triggers.as_slice()),
        _ => (None, &[][..]),
    };
    first.into_iter().chain(remaining)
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

    if !matches!(pending.kind, PendingKind::Priority) {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Payment quote requires a live priority offer",
        ));
    }
    let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
    validate_reply(&offer, &request.prefix, ReplyCompleteness::Prefix)?;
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
    submit_at_pending_decision(catalog, state, command, None)
}

/// Reuses the decision made by Game inside this same exclusive pilot call.
/// The caller must hold the original issuance across read-only advice and
/// policy selection and pass it directly into the existing transaction.
pub(super) fn submit_issued(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: &Decision,
) -> Result<Transition, Error> {
    submit_at_pending_decision(catalog, state, command, Some(issued))
}

fn submit_at_pending_decision(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: Option<&Decision>,
) -> Result<Transition, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.submit");
    let pending = authorize_header(
        state,
        command.pilot,
        command.expected_revision,
        command.decision_id,
    )?;
    let fresh;
    let issued = if let Some(issued) = issued {
        #[cfg(feature = "native-profile")]
        let _profile = crate::game::profile::scope("scheduler.validate_issued");
        if issued.id != pending.id
            || issued.actor != pending.actor
            || issued.revision != state.revision()
            || issued.kind != pending.kind.decision_kind()
        {
            return Err(invalid_state(
                "Trusted issuance differs from the pending decision",
            ));
        }
        issued
    } else {
        fresh = decision_for(catalog, state, pending)?;
        &fresh
    };
    let offer = issued
        .offers
        .iter()
        .find(|offer| offer.id == command.offer_id)
        .ok_or_else(|| Error::new(ErrorCode::UnknownOffer, "Offer is no longer available"))?;
    validate_reply(offer, &command.selection, ReplyCompleteness::Complete)?;
    let event_cursor = events::tail(state);
    let revision = state.advance_revision()?;
    let pending = state
        .scheduler
        .pending
        .take()
        .ok_or_else(|| invalid_state("Decision vanished after authorization"))?;
    let work = run_response(
        catalog,
        state,
        pending,
        offer,
        &issued.offers,
        &command.selection,
    )?;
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
        priority_grant: None,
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
    events::emit(state, EventKind::Scheduler(kind))?;
    Ok(())
}

fn draw(
    catalog: &Catalog,
    state: &mut State,
    seat: SeatId,
    count: usize,
    mode: events::DrawMode,
) -> Result<(), Error> {
    for _ in state.draw(seat, count)? {
        events::publish_committed_draw(state, catalog, seat, mode)?;
    }
    Ok(())
}
fn invalid_state(error: impl Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}
