//! Authoritative request validation and game transition scheduling.
//!
//! Game stages a single transaction around each call to submit. This module
//! advances that staged state to the next external decision or game result.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::host::SchedulerCoreHost;
pub use np_rules_state_data::scheduler::{NativeDecisionReceipt};

pub use np_rules_state_data::scheduler::{
    child_cast, copied_choices, departed_turns, entry, mana_retention, miracle, opening,
    phase_insertion, runestone, siege, top_library_cast, turn_agenda,
};
pub mod choices;
pub mod continuation;
pub mod dungeon_disclosure;
pub mod execution;
pub mod locked_allocation;
pub mod placement;
pub mod policies;
pub mod replies;
pub use replies::is_library_remainder_order;
pub mod retarget_groups;
pub use retarget_groups::latest as latest_retarget_groups;
pub mod rule_modes;
pub mod stabilization;
pub mod types;
pub mod yield_lifetime;
pub use yield_lifetime::PriorityOpportunityFacts;
pub use yield_lifetime::LIMIT_SLOTS as YIELD_LIMIT_SLOTS;
pub use execution::read_ahead_allows_chapter_trigger;
pub use policies::{ActiveYieldView, active_yield_for_seat, priority_auto_pass_empty};

pub use departed_turns::TurnDeparture;
pub use phase_insertion::{ExtraCombatScheduleKind, PhaseBoundary};
pub use rule_modes::{IdenticalTriggerOrder, MulliganBottomTiming, SchedulerRuleModes};
pub use policies::{
    PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus,
    PriorityWindowOutcome,
};
pub use policies::{
    edit_priority, fork_timeline, manual_active_main, priority_status, priority_window_clock,
};
pub use stabilization::{post_resolution_priority_seat, priority_concession_resume_from};
pub use turn_agenda::{
    BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, ScheduledEndCleanupQueue,
    SkippableBoundary, TurnEntry, TurnEntryId, TurnGrantSource,
};
pub use types::{
    LibraryPileReply,
    DecisionRole, Direction, ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState,
    StackConclusion, StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState,
};

#[inline]
pub fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

#[inline]
pub fn active_player(state: &State) -> SeatId {
    state.scheduler.turn.active
}

pub fn apnap_order(state: &State) -> Vec<SeatId> {
    let total = state.players.len();
    let active = usize::from(state.scheduler.turn.active.0);
    (0..total)
        .map(|offset| SeatId(((active + offset) % total) as u16))
        .filter(|&seat| live(state, seat))
        .collect()
}

pub use super::events::TriggerReceiptId;
use choices::decision_for;
pub use choices::{
    damage_replacement_slot, damage_source_choice_slot, decode_damage_replacement,
    decode_damage_source_choice, decode_destruction_replacement, decode_optional_effect,
    destruction_replacement_slot, optional_effect_slot, priority_context,
};
pub use continuation::{expected_source_cost, validate_restored};
pub use entry::EntryFrame;
pub use np_rules_state_data::events::ZoneSelection;
pub use execution::{counter_context_stack, counter_stack, move_spell_by_effect, return_spell_to_hand};
pub use execution::{DRIVE_GUARD_LIMIT, DriveOutcome, Work, drive_budgeted};
use execution::{drive, run_response};
pub use placement::{
    change_single_target, change_stack_targets,
    ProvisionalCast, begin_cast_placement, copy_stack_item_during_resolution, equivalent_trigger_order,
    original_source_transform_cause, public_stack_card, trigger_order_previews,
};
pub use placement::stack_note;
use replies::{ReplyCompleteness, validate_reply};
use std::fmt::Display;
pub use types::{PendingDecision, PendingKind};

use super::actions;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{SeatId, State};
use super::wire::{
    Command, Decision, DecisionId, Error, ErrorCode, Offer, OfferId, PaymentQuoteRequest,
    Transition,
};

pub fn initialize(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), Error> {
    if state.scheduler.initialized {
        return validate_restored(host, catalog, state);
    }
    initialize_anchor(state);
    let hand_size = state.config().opening_hand_size;
    for seat in apnap_order(state) {
        draw_opening(
            host,
            catalog,
            state,
            seat,
            hand_size,
            crate::host::OpeningDrawReason::OpeningHand,
        )?;
    }
    drive(host, catalog, state, Work::OpenRound)
}

/// A separately selected, checked test fixture starts after its preloaded opening.
pub fn initialize_fixture(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), Error> {
    if state.scheduler.initialized {
        return validate_restored(host, catalog, state);
    }
    initialize_anchor(state);
    drive(host, catalog, state, Work::BeginTurn { fixture: true })
}

fn initialize_anchor(state: &mut State) {
    state.scheduler.turn.active = state.starting_player();
    state.scheduler.initialized = true;
}

pub fn decision(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
) -> Result<Option<Decision>, Error> {
    host.profile_scope("scheduler.decision");
    state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| {
            validate_pending_header(state, pending)?;
            decision_for(host, catalog, state, pending)
        })
        .transpose()
}

pub fn optional_effect_body<'a>(
    host: &dyn SchedulerCoreHost,
    catalog: &'a Catalog,
    state: &State,
    seat: SeatId,
) -> Option<(OfferId, &'a [np_card_program::artifacts::Operation])> {
    let (held, entry) = checked_effect_prompt(host, state, seat).ok().flatten()?;
    host.effects_optional_effect_body(catalog, held, entry)
        .map(|body| (EFFECT_CHOICE_OFFER, body))
}
const EFFECT_CHOICE_OFFER: OfferId = OfferId(0);


pub trait NativeDecisionReceiptExt: Sized {
    fn matches_child_action(&self, action: &super::wire::Action) -> bool;
    fn seals_child_reply(
        &self,
        state: &State,
        actor: SeatId,
        slots: &[super::wire::ChoiceSlot],
        selection: &super::wire::Selection,
    ) -> bool;
    fn actor(&self) -> SeatId;
    fn revision(&self) -> u64;
    fn decision(&self) -> DecisionId;
    fn seal_optional_effect(
        self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Result<Self, Error>;
    fn seal_repeated_effect_choice(
        &self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        slot: super::wire::ChoiceSlot,
        selection: &super::wire::Selection,
    ) -> Result<(), Error>;
    fn validate_optional_effect(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Result<(), Error>;
    fn can_seal(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> bool;
    fn committed_reply<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Option<&'a EventKind>;
    fn seal_tomb_reply(
        self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error>;
    fn seal_effect_objects(
        self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<Self, Error>;
    fn committed_effect_objects_event(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<events::EventId, Error>;
    fn validate_effect_objects(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error>;
    fn validate_effect_objects_reply(
        &self,
        reply: Option<&EventKind>,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error>;
}

impl NativeDecisionReceiptExt for NativeDecisionReceipt {
    fn matches_child_action(&self, action: &super::wire::Action) -> bool {
        self.submitted_child_action.as_ref() == Some(action)
    }
    fn seals_child_reply(
        &self,
        state: &State,
        actor: SeatId,
        slots: &[super::wire::ChoiceSlot],
        selection: &super::wire::Selection,
    ) -> bool {
        if self.actor != actor || self.revision != state.revision()
            || self.decision.0 != state.scheduler.next_decision || self.decision.0 == 0
        {
            return false;
        }
        let Some(submitted) = &self.submitted_child_reply else { return false };
        let projected = submitted.choices.iter()
            .filter(|choice| slots.iter().any(|slot| slot.id == choice.slot))
            .collect::<Vec<_>>();
        projected.len() == selection.choices.len()
            && projected.into_iter().zip(&selection.choices).all(|(a,b)| a == b)
    }
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn revision(&self) -> u64 {
        self.revision
    }
    fn decision(&self) -> DecisionId {
        self.decision
    }
    fn seal_optional_effect(
        mut self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Result<Self, Error> {
        if !self.approved_optional || !self.can_seal(state, entry, path) {
            return Err(invalid_state("Optional effect lost its accepted reply"));
        }
        self.event = Some(host.events_emit(
            state,
            EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
                actor: self.actor,
                decision: self.decision,
                revision: self.revision,
                stack: entry.id,
                path: path.clone(),
            }),
        )?);
        Ok(self)
    }
    fn seal_repeated_effect_choice(
        &self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        slot: super::wire::ChoiceSlot,
        selection: &super::wire::Selection,
    ) -> Result<(), Error> {
        if self.approved_optional || !self.can_seal(state, entry, path)
            || !self.seals_child_reply(state, entry.object.controller, &[slot], selection)
        {
            return Err(invalid_state("Repeated effect lost its accepted reply"));
        }
        host.events_emit(state, EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
            actor: self.actor, decision: self.decision, revision: self.revision,
            stack: entry.id, path: path.clone(),
        }))?;
        Ok(())
    }
    fn validate_optional_effect(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Result<(), Error> {
        let receipt = self.committed_reply(state, entry, path);
        if !self.approved_optional
            || !matches!(receipt,
                Some(EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted { actor, decision, revision, stack, path: accepted }))
                    if (*actor, *decision, *revision, *stack, accepted) == (self.actor, self.decision, self.revision, entry.id, path))
        {
            return Err(invalid_state(
                "Optional continuation differs from its accepted reply",
            ));
        }
        Ok(())
    }
    fn can_seal(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> bool {
        self.event.is_none()
            && self.revision == state.revision()
            && self.decision.0 == state.scheduler.next_decision
            && entry.targets_checked
            && stack(state).last() == Some(entry)
            && path.root() == entry.instruction
    }
    fn committed_reply<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
    ) -> Option<&'a EventKind> {
        if self.revision > state.revision()
            || self.decision.0 >= state.scheduler.next_decision
            || path.root() != entry.instruction
        {
            return None;
        }
        events::event_at(state, self.event?).map(|row| &row.kind)
    }
    fn seal_tomb_reply(
        self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error> {
        if self.approved_optional || selected.len() > 1
            || self.private_objects.as_slice() != selected
            || !self.can_seal(state, entry, path)
        {
            return Err(invalid_state("Tomb choice lost its accepted object reply"));
        }
        host.events_emit(state, EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
            actor: self.actor,
            decision: self.decision,
            revision: self.revision,
            stack: entry.id,
            path: path.clone(),
            objects: self.private_objects,
        }))?;
        Ok(())
    }
    fn seal_effect_objects(
        mut self,
        host: &dyn SchedulerCoreHost,
        state: &mut State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<Self, Error> {
        if self.approved_optional
            || selected.is_empty()
            || self.private_objects.as_slice() != selected
            || !self.can_seal(state, entry, path)
        {
            return Err(invalid_state(
                "Private movement lost its accepted object reply",
            ));
        }
        self.event = Some(host.events_emit(
            state,
            EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
                actor: self.actor,
                decision: self.decision,
                revision: self.revision,
                stack: entry.id,
                path: path.clone(),
                objects: std::mem::take(&mut self.private_objects),
            }),
        )?);
        Ok(self)
    }
    fn committed_effect_objects_event(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<events::EventId, Error> {
        let event = self.event.ok_or_else(|| invalid_state("accepted effect has no decision event"))?;
        let live = self.decision.0 != 0
            && self.decision.0 == state.scheduler.next_decision
            && self.revision == state.revision()
            && state.scheduler.pending.is_none()
            && entry.targets_checked
            && stack(state).last() == Some(entry)
            && path.root() == entry.instruction
            && self.matches_child_action(&super::wire::Action::Choose)
            && events::event_time(state, event).is_some_and(|time| time.revision == self.revision);
        if live {
            self.validate_effect_objects_reply(
                events::event_at(state, event).map(|row| &row.kind), entry, path, selected,
            )?;
        } else {
            self.validate_effect_objects(state, entry, path, selected)?;
        }
        Ok(event)
    }
    fn validate_effect_objects(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error> {
        self.validate_effect_objects_reply(self.committed_reply(state, entry, path), entry, path, selected)
    }
    fn validate_effect_objects_reply(
        &self,
        reply: Option<&EventKind>,
        entry: &StackEntry,
        path: &np_card_program::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error> {
        if self.approved_optional
            || selected.is_empty()
            || !matches!(reply,
                Some(EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted { actor, decision, revision, stack, path: accepted, objects }))
                    if (*actor, *decision, *revision, *stack, accepted, objects.as_slice())
                        == (self.actor, self.decision, self.revision, entry.id, path, selected))
        {
            return Err(invalid_state(
                "Private continuation differs from its accepted object reply",
            ));
        }
        Ok(())
    }
}

fn accepted_private_objects(
    pending: &PendingDecision,
    offer: &Offer,
    selection: &super::wire::Selection,
) -> Vec<super::state::ObjectRef> {
    if !matches!(pending.kind, PendingKind::Effect(_)) {
        return Vec::new();
    }
    if let Some(remainder) = offer.choices.iter().find(|slot| replies::is_library_remainder_order(&slot.id)) {
        return [replies::SELECTION_CARDS, remainder.id.as_str()]
            .into_iter()
            .filter_map(|slot| selection.choices.iter().find(|input| input.slot == slot))
            .flat_map(|input| &input.values)
            .map(|value| match value {
                super::wire::ChoiceValue::Target {
                    target: super::wire::Target::Object { object },
                } => Some(*object),
                _ => None,
            })
            .collect::<Option<Vec<_>>>()
            .unwrap_or_default();
    }
    for slot_id in [
        replies::SELECTION_CARDS,
        "reveal_until_graveyard",
        replies::ALTERNATIVE_DISCARD_QUALIFYING,
        "encode_cipher",
    ] {
        if !offer.choices.iter().any(|slot| slot.id == slot_id) {
            continue;
        }
        if let Some(objects) = selection
            .choices
            .iter()
            .find(|input| input.slot == slot_id && !input.values.is_empty())
            .and_then(|input| {
                input
                    .values
                    .iter()
                    .map(|value| match value {
                        super::wire::ChoiceValue::Target {
                            target: super::wire::Target::Object { object },
                        } => Some(*object),
                        _ => None,
                    })
                    .collect::<Option<Vec<_>>>()
            })
        {
            return objects;
        }
    }
    Vec::new()
}

pub fn entry_prompt<'a>(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &'a State,
    viewer: SeatId,
) -> Result<Option<(OfferId, &'a events::ZoneChoice)>, Error> {
    let Some(pending) = state
        .scheduler
        .pending
        .as_ref()
        .filter(|pending| pending.actor == viewer && live(state, viewer))
    else {
        return Ok(None);
    };
    validate_pending_header(state, pending)?;
    match &pending.kind {
        PendingKind::Entry(frame) => host.flow_entry_authorized_prompt(frame, catalog, state, viewer),
        PendingKind::Effect(effect) => {
            let Some(choice) = host.effects_held_zone_choice(effect).filter(|choice| {
                !matches!(choice.kind, events::ZoneChoiceKind::CommanderDestination)
            }) else {
                return Ok(None);
            };
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Held zone effect has no stack item"))?;
            if host.effects_continuation_actor(effect) != viewer || choice.actor != viewer {
                return Err(invalid_state("Held entry effect changed its actor"));
            }
            host.effects_validate_continuation(state, catalog, entry, effect)?;
            Ok(Some((EFFECT_CHOICE_OFFER, choice)))
        }
        _ => Ok(None),
    }
}

/// One actor-scoped inspection of the exact library request already held.
pub fn library_prompt(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<(OfferId, crate::host::AuthorizedLibraryPrompt)>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(host, state, viewer)? else {
        return Ok(None);
    };
    Ok(host
        .effects_authorized_library_prompt(state, catalog, entry, continuation, viewer)?
        .map(|prompt| (EFFECT_CHOICE_OFFER, prompt)))
}

pub fn tomb_prompt(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<crate::host::TombPrompt>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(host, state, viewer)? else {
        return Ok(None);
    };
    let Some(prompt) = host.effects_tomb_prompt(continuation) else { return Ok(None); };
    host.effects_validate_continuation(state, catalog, entry, continuation)?;
    Ok(Some(prompt))
}

pub fn private_selection_prompt(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<(OfferId, crate::host::AuthorizedPrivatePrompt)>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(host, state, viewer)? else {
        return Ok(None);
    };
    Ok(host
        .effects_authorized_private_prompt(state, catalog, entry, continuation, viewer)?
        .map(|prompt| (EFFECT_CHOICE_OFFER, prompt)))
}

fn checked_effect_prompt<'a>(
    host: &dyn SchedulerCoreHost,
    state: &'a State,
    viewer: SeatId,
) -> Result<Option<(&'a super::effects::EffectContinuation, &'a StackEntry)>, Error> {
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
    if host.effects_continuation_actor(continuation) != viewer {
        return Err(invalid_state("Pending effect changed its responding actor"));
    }
    validate_pending_header(state, pending)?;
    let entry = stack(state)
        .last()
        .ok_or_else(|| invalid_state("Held effect request has no active stack entry"))?;
    Ok(Some((continuation, entry)))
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

pub fn decision_role(state: &State, viewer: SeatId) -> Result<Option<DecisionRole>, Error> {
    let Some(pending) = state.scheduler.pending.as_ref().filter(|pending| pending.actor == viewer && live(state, viewer)) else {
        return Ok(None);
    };
    validate_pending_header(state, pending)?;
    Ok(Some(pending.kind.decision_role()))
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
pub fn miracle_reveal_source(state: &State, viewer: SeatId) -> Option<crate::game::state::ObjectRef> {
    let pending = state.scheduler.pending.as_ref().filter(|pending| pending.actor == viewer)?;
    match &pending.kind {
        PendingKind::MiracleReveal(frame) => Some(frame.request.source),
        _ => None,
    }
}

pub fn stack(state: &State) -> &[StackEntry] {
    &state.scheduler.stack
}

pub fn validate_command_header(state: &State, command: &Command) -> Result<(), Error> {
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
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    pending: &PendingDecision,
    id: OfferId,
) -> Result<Offer, Error> {
    decision_for(host, catalog, state, pending)?
        .offers
        .into_iter()
        .find(|offer| offer.id == id)
        .ok_or_else(|| Error::new(ErrorCode::UnknownOffer, "Offer is no longer available"))
}

pub fn quote_payment(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    request: &PaymentQuoteRequest,
) -> Result<crate::host::PaymentQuote, Error> {
    let pending = authorize_header(state, actor, request.expected_revision, request.decision_id)?;
    if catalog.schema_version() >= 6
        && let PendingKind::TriggerTarget { trigger, .. } = &pending.kind
    {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !trigger.reflexive_body.is_empty() {
            let (_, r_targets, r_groups) =
                host.effects_reflexive_trigger_parts(&trigger.reflexive_body);
            return host.actions_quote_reflexive_trigger_targets(
                state,
                catalog,
                trigger,
                r_targets,
                r_groups,
                &request.prefix,
            );
        }
        let ability = placement::trigger_ability(host, catalog, trigger)?;
        return host.actions_quote_trigger_targets(state, catalog, trigger, ability, &request.prefix);
    }
    if let PendingKind::TopLibraryCast(window) = &pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        return host.flow_top_library_quote_payment(state, catalog, window, &offer, &request.prefix);
    }
    if let PendingKind::Runestone(window) = &pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        return host.flow_runestone_quote_payment(state, catalog, window, &offer, &request.prefix);
    }
    if let PendingKind::MiracleCast { parent } = pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return host.flow_miracle_quote(state, catalog, parent, actor, &request.prefix);
    }
    if let PendingKind::CascadeCast { parent, scan } = pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return host.flow_cascade_payment_quote(state, catalog, parent, scan, actor, &request.prefix);
    }
    if let PendingKind::SiegeDefeat(decision) = &pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return host.flow_siege_payment_quote(state, catalog, decision, actor, &request.prefix);
    }
    if let PendingKind::SuspendCast { parent } = pending.kind {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return host.flow_suspend_payment_quote(state, catalog, parent, actor, &request.prefix);
    }
    if let PendingKind::Effect(effect) = &pending.kind
        && let Some(bounded) = host.effects_bounded_hand_cast_request(effect)
    {
        let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
        let super::wire::Action::Cast { source, .. } = offer.action else {
            return Err(payment_quote_unavailable());
        };
        let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        let child_req = crate::host::ChildRequest {
            source,
            origin: bounded.origin,
            limit: bounded.limit,
            authority: bounded.authority,
        };
        return host.flow_child_cast_quote_declared(
            state, catalog, entry, child_req, &request.prefix,
        );
    }
    let resolution = match &pending.kind {
        PendingKind::Priority => None,
        PendingKind::Effect(effect) => {
            let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
            if host.effects_pending_child_cast_offers(state, catalog, entry, effect)?
                .iter().any(|offer| offer.id == request.offer_id)
            {
                let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
                validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
                return host.effects_quote_pending_child_cast(state, catalog, entry, effect, &offer, &request.prefix);
            }
            let payment = host
                .effects_resolution_mana_request(effect)
                .filter(|payment| payment.payer == actor)
                .ok_or_else(payment_quote_unavailable)?;
            let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
            host.effects_validate_continuation(state, catalog, entry, effect)?;
            Some(payment)
        }
        _ => return Err(payment_quote_unavailable()),
    };
    let offer = authorize_offer(host, catalog, state, pending, request.offer_id)?;
    validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
    if let Some(payment) = resolution {
        return host.actions_resolution_mana_quote(state, catalog, &payment, &request.prefix);
    }
    host.actions_quote_payment(
        state,
        catalog,
        &actor,
        priority_context(state, actor),
        &offer,
        &request.prefix,
    )
}

fn payment_quote_unavailable() -> Error {
    Error::new(
        ErrorCode::IllegalAction,
        "Payment quote requires a live priority offer",
    )
}
pub fn submit(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
) -> Result<Transition<events::Event>, Error> {
    submit_at_pending_decision(host, catalog, state, command, None)
}

/// Reuses the decision made by Game inside this same exclusive pilot call.
pub fn submit_issued(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: &Decision,
) -> Result<Transition<events::Event>, Error> {
    submit_at_pending_decision(host, catalog, state, command, Some(issued))
}

pub struct StagedResponse {
    pub work: Work,
    pub revision: u64,
    pub event_cursor: events::EventId,
}

pub fn stage_response(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
) -> Result<StagedResponse, Error> {
    stage_response_at_pending_decision(host, catalog, state, command, None)
}

fn submit_at_pending_decision(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: Option<&Decision>,
) -> Result<Transition<events::Event>, Error> {
    let staged = stage_response_at_pending_decision(host, catalog, state, command, issued)?;
    drive(host, catalog, state, staged.work)?;
    Ok(Transition {
        revision: staged.revision,
        events: events::events_after(state, staged.event_cursor).to_vec(),
    })
}

fn stage_response_at_pending_decision(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: Option<&Decision>,
) -> Result<StagedResponse, Error> {
    host.profile_scope("scheduler.submit");
    let pending = authorize_header(
        state,
        command.pilot,
        command.expected_revision,
        command.decision_id,
    )?;
    let fresh;
    let issued = if let Some(issued) = issued {
        host.profile_scope("scheduler.validate_issued");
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
        fresh = decision_for(host, catalog, state, pending)?;
        &fresh
    };
    let offer = issued
        .offers
        .iter()
        .find(|offer| offer.id == command.offer_id)
        .ok_or_else(|| Error::new(ErrorCode::UnknownOffer, "Offer is no longer available"))?;
    validate_reply(catalog, offer, &command.selection, ReplyCompleteness::Complete)?;
    let event_cursor = events::tail(state);
    let revision = host.state_advance_revision(state)?;
    let pending = state
        .scheduler
        .pending
        .take()
        .ok_or_else(|| invalid_state("Decision vanished after authorization"))?;
    let grant = NativeDecisionReceipt {
        actor: pending.actor,
        decision: pending.id,
        revision,
        approved_optional: matches!(pending.kind, PendingKind::Effect(_))
            && offer
                .choices
                .iter()
                .any(|slot| slot.id == choices::OPTIONAL_EFFECT_SLOT)
            && matches!(
                choices::decode_optional_effect(&command.selection),
                Ok(crate::host::OptionalAnswer::Apply)
            ),
        event: None,
        private_objects: accepted_private_objects(&pending, offer, &command.selection),
        submitted_child_reply: Some(command.selection.clone()),
        submitted_child_action: Some(offer.action.clone()),
    };
    let work = run_response(
        host,
        catalog,
        state,
        pending,
        offer,
        &issued.offers,
        &command.selection,
        grant,
    )?;
    Ok(StagedResponse {
        work,
        revision,
        event_cursor,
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

fn record(host: &dyn SchedulerCoreHost, state: &mut State, kind: SchedulerEvent) -> Result<(), Error> {
    host.events_emit(state, EventKind::Scheduler(kind))?;
    Ok(())
}

pub fn draw_opening(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    seat: SeatId,
    count: usize,
    reason: crate::host::OpeningDrawReason,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return draw(host, catalog, state, seat, count, crate::host::DrawMode::Opening);
    }
    for _ in 0..count {
        if host.events_commit_opening_draw(state, catalog, seat, reason)? == crate::host::DrawResult::Empty {
            break;
        }
    }
    Ok(())
}

fn draw(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &mut State,
    seat: SeatId,
    count: usize,
    mode: crate::host::DrawMode,
) -> Result<(), Error> {
    for _ in host.state_draw(state, seat, count)? {
        host.events_publish_committed_draw(state, catalog, seat, mode)?;
    }
    Ok(())
}
pub fn invalid_state(error: impl Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

#[cfg(test)]
mod tomb_resolution_tests {
    // Full tomb resolution tests require `np-rules-native`'s `effects::resolve_next_instruction`
    // and `effects::resume_instruction` runtime. Kept here as ignored placeholders to preserve
    // exact test inventory during crate extraction.

    #[test]
    #[ignore = "requires full np-rules-native effects runtime"]
    fn tomb_veils_hides_hand_and_waits_for_all_players_before_moving_cards() {}

    #[test]
    #[ignore = "requires full np-rules-native effects runtime"]
    fn tomb_sandfall_defers_sacrifices_and_exposes_only_public_picks() {}

    #[test]
    #[ignore = "requires full np-rules-native effects runtime"]
    fn tomb_oubliette_discards_before_distinct_creature_and_artifact_choices() {}
}
