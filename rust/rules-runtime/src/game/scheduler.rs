//! Authoritative request validation and game transition scheduling.
//!
//! Game stages a single transaction around each call to submit. This module
//! advances that staged state to the next external decision or game result.

pub(crate) mod cascade;
pub(crate) mod child_cast;
mod choices;
mod continuation;
mod departed_turns;
mod entry;
mod execution;
mod mana_retention;
pub(crate) mod miracle;
pub(crate) mod locked_allocation;
mod opening;
mod opening_hand_redraw;
mod phase_insertion;
pub(crate) mod placement;
mod retarget_groups;
pub(crate) use retarget_groups::latest as latest_retarget_groups;
pub(crate) mod copied_choices;
mod policies;
pub(crate) mod replies;
pub use replies::is_library_remainder_order;
mod rule_modes;
mod stabilization;
mod stack_exile;
pub(crate) use stack_exile::{counter_opponents_stack_abilities, exile_stack_spells};
pub(crate) mod suspend;
mod siege;
mod runestone;
pub(crate) mod dungeon_disclosure;
mod top_library_cast;
mod turn;
mod turn_agenda;
pub(crate) mod types;
mod yield_lifetime;
pub use yield_lifetime::PriorityOpportunityFacts;
pub(crate) use yield_lifetime::LIMIT_SLOTS as YIELD_LIMIT_SLOTS;
pub(crate) use execution::read_ahead_allows_chapter_trigger;
pub(crate) use policies::{ActiveYieldView, active_yield_for_seat, priority_auto_pass_empty};

pub use departed_turns::{DepartedTurnBoundary, TurnDeparture, has_departed_turn_visit_after};
pub use opening::{
    MulliganStatus, OpeningDecisionKind, OpeningDecisionScope, OpeningHandAction,
    OpeningHandActionKind, OpeningHandReply, mulligan_penalty, mulligan_round, mulligan_status,
    opening_decision_scope,
};
pub use phase_insertion::{ExtraCombatScheduleKind, PhaseBoundary};
pub use rule_modes::{IdenticalTriggerOrder, MulliganBottomTiming, SchedulerRuleModes};
pub(crate) use phase_insertion::{
    in_inserted_beginning, is_first_combat_phase_of_turn, schedule_extra_combat,
    should_untap_turn_attackers_at_beginning_combat,
};
pub use policies::{
    PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus,
    PriorityWindowOutcome,
};
pub(crate) use policies::{
    edit_priority, fork_timeline, manual_active_main, priority_status, priority_window_clock,
};
pub use stabilization::{post_resolution_priority_seat, priority_concession_resume_from};
pub use turn::{
    active_player, apnap_order, apply_optional_untap_plan, classify_skip_resume,
    current_turn_entry, extra_turns, last_normal_turn_player, phase_index, resolve_step_skip,
    scheduled_turn_skips, step_occurrence, turn, turn_reversal_count, turn_start_skip_required,
    upkeep_completed, validate_optional_untap_sources,
};
pub(crate) use turn::{delayed_cleanup_for_token, schedule_extra_turn, schedule_turn_skip};
pub use turn_agenda::{
    BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, OptionalUntapPlan,
    OptionalUntapSource, ScheduledEndCleanupQueue, SkippableBoundary, TurnEntry, TurnEntryId,
    TurnGrantSource, TurnSkipResumeKind,
};
pub use types::{
    LibraryPileReply,
    DecisionRole, Direction, ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState,
    StackConclusion, StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState,
};

pub(crate) use super::events::TriggerReceiptId;
use choices::decision_for;
pub(crate) use choices::{
    damage_replacement_slot, damage_source_choice_slot, decode_damage_replacement,
    decode_damage_source_choice, decode_destruction_replacement, decode_optional_effect,
    destruction_replacement_slot, optional_effect_slot, priority_context,
};
pub(crate) use continuation::{expected_source_cost, validate_restored};
pub(crate) use entry::{decode_zone_choice, zone_choice_slot};
pub(crate) use execution::{counter_context_stack, counter_stack, move_spell_by_effect, return_spell_to_hand};
pub(super) use execution::{DRIVE_GUARD_LIMIT, DriveOutcome, Work, drive_budgeted};
use execution::{drive, run_response};
pub(crate) use placement::{
    change_single_target, change_stack_targets,
    ProvisionalCast, begin_cast_placement, copy_stack_item_during_resolution, equivalent_trigger_order,
    original_source_transform_cause, public_stack_card, trigger_order_previews,
};
pub use placement::stack_note;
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
        draw_opening(
            catalog,
            state,
            seat,
            hand_size,
            events::OpeningDrawReason::OpeningHand,
        )?;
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
    let (held, entry) = checked_effect_prompt(state, seat).ok().flatten()?;
    held.optional_effect_body(catalog, entry)
        .map(|body| (EFFECT_CHOICE_OFFER, body))
}
const EFFECT_CHOICE_OFFER: OfferId = OfferId(0);

/// The authenticated reply consumed by the current Game transaction.
#[derive(Clone, Debug, serde::Deserialize, Eq, PartialEq, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct NativeDecisionReceipt {
    actor: SeatId,
    revision: u64,
    decision: DecisionId,
    approved_optional: bool,
    event: Option<events::EventId>,
    #[serde(skip)]
    private_objects: Vec<super::state::ObjectRef>,
    #[serde(skip)]
    submitted_child_reply: Option<super::wire::Selection>,
    #[serde(skip)]
    submitted_child_action: Option<super::wire::Action>,
}

impl NativeDecisionReceipt {
    pub(in crate::game) fn matches_child_action(&self, action: &super::wire::Action) -> bool {
        self.submitted_child_action.as_ref() == Some(action)
    }

    pub(super) fn seals_child_reply(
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

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }
    pub(crate) fn revision(&self) -> u64 {
        self.revision
    }
    pub(crate) fn decision(&self) -> DecisionId {
        self.decision
    }

    pub(crate) fn seal_optional_effect(
        mut self,
        state: &mut State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
    ) -> Result<Self, Error> {
        if !self.approved_optional || !self.can_seal(state, entry, path) {
            return Err(invalid_state("Optional effect lost its accepted reply"));
        }
        self.event = Some(events::emit(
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

    pub(crate) fn seal_repeated_effect_choice(
        &self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath,
        slot: super::wire::ChoiceSlot, selection: &super::wire::Selection,
    ) -> Result<(), Error> {
        if self.approved_optional || !self.can_seal(state, entry, path)
            || !self.seals_child_reply(state, entry.object.controller, &[slot], selection)
        {
            return Err(invalid_state("Repeated effect lost its accepted reply"));
        }
        events::emit(state, EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
            actor: self.actor, decision: self.decision, revision: self.revision,
            stack: entry.id, path: path.clone(),
        }))?;
        Ok(())
    }

    pub(crate) fn validate_optional_effect(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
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
        path: &super::artifacts::InstructionPath,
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
        path: &super::artifacts::InstructionPath,
    ) -> Option<&'a EventKind> {
        if self.revision > state.revision()
            || self.decision.0 >= state.scheduler.next_decision
            || path.root() != entry.instruction
        {
            return None;
        }
        events::event_at(state, self.event?).map(|row| &row.kind)
    }

    /// APNAP decline is also a committed choice. Keep the selected identities
    /// scoped to their pilot using the existing private decision event.
    pub(crate) fn seal_tomb_reply(
        self,
        state: &mut State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error> {
        if self.approved_optional || selected.len() > 1
            || self.private_objects.as_slice() != selected
            || !self.can_seal(state, entry, path)
        {
            return Err(invalid_state("Tomb choice lost its accepted object reply"));
        }
        events::emit(state, EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
            actor: self.actor,
            decision: self.decision,
            revision: self.revision,
            stack: entry.id,
            path: path.clone(),
            objects: self.private_objects,
        }))?;
        Ok(())
    }

    pub(crate) fn seal_effect_objects(
        mut self,
        state: &mut State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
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
        self.event = Some(events::emit(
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

    pub(crate) fn committed_effect_objects_event(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<events::EventId, Error> {
        let event = self.event.ok_or_else(|| invalid_state("accepted effect has no decision event"))?;
        // A freshly sealed object decision can bind a movement in the same
        // command. Restored continuations still require a prior decision.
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

    pub(crate) fn validate_effect_objects(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
        selected: &[super::state::ObjectRef],
    ) -> Result<(), Error> {
        self.validate_effect_objects_reply(self.committed_reply(state, entry, path), entry, path, selected)
    }

    fn validate_effect_objects_reply(
        &self,
        reply: Option<&EventKind>,
        entry: &StackEntry,
        path: &super::artifacts::InstructionPath,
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

pub(crate) fn entry_prompt<'a>(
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
        PendingKind::Entry(frame) => frame.authorized_prompt(catalog, state, viewer),
        PendingKind::Effect(effect) => {
            let Some(choice) = effect.held_zone_choice().filter(|choice| {
                !matches!(choice.kind, events::ZoneChoiceKind::CommanderDestination)
            }) else {
                return Ok(None);
            };
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Held zone effect has no stack item"))?;
            if effect.actor() != viewer || choice.actor != viewer {
                return Err(invalid_state("Held entry effect changed its actor"));
            }
            super::effects::validate_continuation(state, catalog, entry, effect)?;
            Ok(Some((EFFECT_CHOICE_OFFER, choice)))
        }
        _ => Ok(None),
    }
}

/// One actor-scoped inspection of the exact library request already held.
pub(crate) fn library_prompt<'a>(
    catalog: &Catalog,
    state: &'a State,
    viewer: SeatId,
) -> Result<Option<(OfferId, super::effects::AuthorizedLibraryPrompt<'a>)>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(state, viewer)? else {
        return Ok(None);
    };
    Ok(continuation
        .authorized_library_prompt(state, catalog, entry, viewer)?
        .map(|prompt| (EFFECT_CHOICE_OFFER, prompt)))
}

pub(crate) fn tomb_prompt(
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<super::effects::tomb::TombPrompt>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(state, viewer)? else {
        return Ok(None);
    };
    let Some(prompt) = continuation.tomb_prompt() else { return Ok(None); };
    super::effects::validate_continuation(state, catalog, entry, continuation)?;
    Ok(Some(prompt))
}

pub(crate) fn private_selection_prompt(
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<(OfferId, super::effects::AuthorizedPrivatePrompt)>, Error> {
    let Some((continuation, entry)) = checked_effect_prompt(state, viewer)? else {
        return Ok(None);
    };
    Ok(continuation
        .authorized_private_prompt(state, catalog, entry, viewer)?
        .map(|prompt| (EFFECT_CHOICE_OFFER, prompt)))
}

fn checked_effect_prompt(
    state: &State,
    viewer: SeatId,
) -> Result<Option<(&super::effects::EffectContinuation, &StackEntry)>, Error> {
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
pub(crate) fn miracle_reveal_source(state: &State, viewer: SeatId) -> Option<crate::game::state::ObjectRef> {
    let pending = state.scheduler.pending.as_ref().filter(|pending| pending.actor == viewer)?;
    match &pending.kind {
        PendingKind::MiracleReveal(frame) => Some(frame.request.source()),
        PendingKind::Effect(effect) => effect.miracle_reveal_source(),
        _ => None,
    }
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
    if catalog.schema_version() >= 6
        && let PendingKind::TriggerTarget { trigger, .. } = &pending.kind
    {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !trigger.reflexive_body.is_empty() {
            let (_, r_targets, r_groups) =
                crate::game::effects::reflexive_trigger_parts(&trigger.reflexive_body);
            return actions::quote_reflexive_trigger_targets(
                state,
                catalog,
                trigger,
                r_targets,
                r_groups,
                &request.prefix,
            );
        }
        let ability = placement::trigger_ability(catalog, trigger)?;
        return actions::quote_trigger_targets(state, catalog, trigger, ability, &request.prefix);
    }
    if let PendingKind::TopLibraryCast(window) = &pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        return top_library_cast::quote_payment(state, catalog, window, &offer, &request.prefix);
    }
    if let PendingKind::Runestone(window) = &pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        return runestone::quote_payment(state, catalog, window, &offer, &request.prefix);
    }
    if let PendingKind::MiracleCast { parent } = pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return miracle::quote(state, catalog, parent, actor, &request.prefix);
    }
    if let PendingKind::CascadeCast { parent, scan } = pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return cascade::payment_quote(state, catalog, parent, scan, actor, &request.prefix);
    }
    if let PendingKind::SiegeDefeat(decision) = &pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return siege::payment_quote(state, catalog, decision, actor, &request.prefix);
    }
    if let PendingKind::SuspendCast { parent } = pending.kind {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        if !matches!(offer.action, crate::game::wire::Action::Cast { .. }) {
            return Err(payment_quote_unavailable());
        }
        return suspend::payment_quote(state, catalog, parent, actor, &request.prefix);
    }
    if let PendingKind::Effect(effect) = &pending.kind
        && let Some(bounded) = effect.bounded_hand_cast_request()
    {
        let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
        let super::wire::Action::Cast { source, .. } = offer.action else {
            return Err(payment_quote_unavailable());
        };
        let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
        validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
        return child_cast::quote_declared(
            state, catalog, entry, bounded.child_request(source)?, &request.prefix,
        );
    }
    let resolution = match &pending.kind {
        PendingKind::Priority => None,
        PendingKind::Effect(effect) => {
            let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
            if effect.pending_child_cast_offers(state, catalog, entry)?
                .iter().any(|offer| offer.id == request.offer_id)
            {
                let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
                validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
                return effect.quote_pending_child_cast(state, catalog, entry, &offer, &request.prefix);
            }
            let payment = effect
                .resolution_mana_request()
                .filter(|payment| payment.payer == actor)
                .ok_or_else(payment_quote_unavailable)?;
            let entry = stack(state).last().ok_or_else(payment_quote_unavailable)?;
            super::effects::validate_continuation(state, catalog, entry, effect)?;
            Some(payment)
        }
        _ => return Err(payment_quote_unavailable()),
    };
    let offer = authorize_offer(catalog, state, pending, request.offer_id)?;
    validate_reply(catalog, &offer, &request.prefix, ReplyCompleteness::Prefix)?;
    if let Some(payment) = resolution {
        return actions::resolution_mana_quote(state, catalog, payment, &request.prefix);
    }
    actions::quote_payment(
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

pub(super) struct StagedResponse {
    pub(super) work: Work,
    pub(super) revision: u64,
    pub(super) event_cursor: events::EventId,
}

pub(super) fn stage_response(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
) -> Result<StagedResponse, Error> {
    stage_response_at_pending_decision(catalog, state, command, None)
}

fn submit_at_pending_decision(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: Option<&Decision>,
) -> Result<Transition, Error> {
    let staged = stage_response_at_pending_decision(catalog, state, command, issued)?;
    drive(catalog, state, staged.work)?;
    Ok(Transition {
        revision: staged.revision,
        events: events::events_after(state, staged.event_cursor).to_vec(),
    })
}

fn stage_response_at_pending_decision(
    catalog: &Catalog,
    state: &mut State,
    command: &Command,
    issued: Option<&Decision>,
) -> Result<StagedResponse, Error> {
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
    validate_reply(catalog, offer, &command.selection, ReplyCompleteness::Complete)?;
    let event_cursor = events::tail(state);
    let revision = state.advance_revision()?;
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
                Ok(super::effects::OptionalAnswer::Apply)
            ),
        event: None,
        private_objects: accepted_private_objects(&pending, offer, &command.selection),
        submitted_child_reply: Some(command.selection.clone()),
        submitted_child_action: Some(offer.action.clone()),
    };
    let work = run_response(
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

fn record(state: &mut State, kind: SchedulerEvent) -> Result<(), Error> {
    events::emit(state, EventKind::Scheduler(kind))?;
    Ok(())
}

fn draw_opening(
    catalog: &Catalog,
    state: &mut State,
    seat: SeatId,
    count: usize,
    reason: events::OpeningDrawReason,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return draw(catalog, state, seat, count, events::DrawMode::Opening);
    }
    for _ in 0..count {
        if events::commit_opening_draw(state, catalog, seat, reason)? == events::DrawResult::Empty {
            break;
        }
    }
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

#[cfg(test)]
mod tomb_resolution_tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardType, ManaCost, fixture_ability,
        fixture_card_provenance, fixture_catalog_v6,
    };
    use crate::game::effects::{self, EffectDecision, EffectProgress};
    use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, ObjectRef, StackId, Zone,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection, Target};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const BEAR: &str = "e00d0000-0000-0000-0000-000000000001";
    const MACHINE: &str = "e00d0000-0000-0000-0000-000000000002";

    fn fixture(index: u8) -> (State, Catalog, StackEntry) {
        let card = |id: &str, types| CardDefinition {
            id: id.into(), name: id.into(), card_types: types, subtypes: vec![],
            power: Some(2), toughness: Some(2), keywords: vec![], colors: vec![],
            color_identity: vec![], layout: Default::default(), secondary_face: None,
            legendary: false, basic: false, snow: false, world: false, token: false,
            mana_cost: Some(ManaCost { generic: 2, colored: [0; 6] }),
            aura_enchant: None, saga_final_chapter: None, source: fixture_card_provenance(),
            abilities: vec![fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![])],
        };
        let mut catalog = fixture_catalog_v6(vec![
            card(BEAR, vec![CardType::Creature]),
            card(MACHINE, vec![CardType::Artifact, CardType::Creature]),
        ]).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let piece = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "Tomb resolution".into(), seed: 19, config: GameConfig::default(), first_player: A,
            players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![piece(BEAR, A, Zone::Hand), piece(BEAR, B, Zone::Hand),
                piece(BEAR, A, Zone::Battlefield), piece(MACHINE, B, Zone::Battlefield)],
        }).unwrap();
        let (card, ability) = catalog.dungeon_room(DungeonRoomRef::new(DungeonId::Tomb, index)).unwrap();
        // A copy retains the original object reference even after the dungeon leaves.
        let entry = StackEntry {
            id: StackId(1), instruction: 0, targets_checked: true,
            trigger_context: events::TriggerContext::None, trigger_source_damage: None,
            trigger_occurrence: None, public_announcement: None, paid_cost: None, action_announcement: None,
            note: None, previous_effect_result: None, triggered_modes: vec![], counter_target_snapshot: None,
            ward_payment: None, triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, is_copy: true, reflexive_body: vec![], reflexive_paid_x: None,
            object: StackObject {
                controller: A, kind: StackKind::TriggeredAbility,
                source: Some(ObjectRef { id: ObjectId(111), incarnation: 1 }),
                program: ProgramRef { card: card.id.clone(), ability: Some(ability.id.clone()) },
                targets: vec![],
            },
        };
        state.scheduler.next_stack = 1;
        state.scheduler.stack.push(entry.clone());
        (state, catalog, entry)
    }

    fn pending(progress: EffectProgress) -> EffectDecision {
        let EffectProgress::Pending(decision) = progress else { panic!("expected decision") };
        decision
    }

    fn reply(state: &mut State, catalog: &Catalog, entry: &StackEntry,
             decision: &EffectDecision, actor: SeatId, pick: Option<ObjectRef>) -> Result<EffectProgress, Error> {
        let selected: Vec<ObjectRef> = pick.into_iter().collect();
        let selection = Selection { choices: vec![ChoiceInput {
            slot: replies::SELECTION_CARDS.into(),
            values: selected.iter().map(|&object| ChoiceValue::Target { target: Target::Object { object } }).collect(),
        }] };
        let grant = NativeDecisionReceipt {
            actor, revision: state.revision(), decision: DecisionId(state.scheduler.next_decision),
            event: None, approved_optional: false, private_objects: selected,
            submitted_child_reply: None, submitted_child_action: None,
        };
        effects::resume_instruction(state, catalog, entry, decision.continuation.clone(), &selection, grant)
    }

    #[test]
    fn tomb_veils_hides_hand_and_waits_for_all_players_before_moving_cards() {
        let (mut state, catalog, entry) = fixture(1);
        let hand = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        assert_eq!(first.actor, A);
        let before = state.clone();
        assert!(reply(&mut state, &catalog, &entry, &first, B, Some(hand)).is_err());
        assert_eq!(state, before);
        let mut second = pending(reply(&mut state, &catalog, &entry, &first, A, Some(hand)).unwrap());
        assert_eq!(second.actor, B);
        assert_eq!(state.object(hand).unwrap().zone, Zone::Hand);
        assert_eq!(second.continuation.tomb_prompt().unwrap().prior, vec![(A, true, None)]);
        second.continuation = serde_json::from_slice(&serde_json::to_vec(&second.continuation).unwrap()).unwrap();
        effects::validate_continuation(&state, &catalog, &entry, &second.continuation).unwrap();
        assert!(matches!(reply(&mut state, &catalog, &entry, &second, B, None).unwrap(), EffectProgress::Complete(_)));
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 1);
        assert_eq!(state.player(A).unwrap().life, 40);
        assert_eq!(state.player(B).unwrap().life, 38);
    }

    #[test]
    fn tomb_sandfall_defers_sacrifices_and_exposes_only_public_picks() {
        let (mut state, catalog, entry) = fixture(2);
        let permanent = state.battlefield().find(|card| card.controller == A).unwrap().reference();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        let second = pending(reply(&mut state, &catalog, &entry, &first, A, Some(permanent)).unwrap());
        assert_eq!(second.continuation.tomb_prompt().unwrap().prior, vec![(A, true, Some(permanent))]);
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert!(reply(&mut state, &catalog, &entry, &second, B, Some(permanent)).is_err());
        reply(&mut state, &catalog, &entry, &second, B, None).unwrap();
        let receipt = events::departure(&state, permanent).unwrap();
        assert_eq!(receipt.before.controller, A);
        assert_eq!(receipt.destination, Zone::Graveyard);
        assert!(matches!(receipt.cause, events::DepartureCause::Move));
        assert!(matches!(
            &events::event_at(&state, receipt.event).unwrap().kind,
            events::EventKind::ZoneChanged { from: Some(object), details: Some(details), .. }
                if *object == permanent && details.sacrificed
        ));
        assert_eq!(state.player(B).unwrap().life, 38);
    }

    #[test]
    fn tomb_oubliette_discards_before_distinct_creature_and_artifact_choices() {
        let (mut state, catalog, entry) = fixture(3);
        let hand = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let creature = state.battlefield().find(|card| card.controller == A).unwrap().reference();
        let artifact = state.battlefield().find(|card| card.controller == B).unwrap().reference();
        state.change_control(artifact, A).unwrap();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        assert!(reply(&mut state, &catalog, &entry, &first, A, None).is_err());
        let roles = pending(reply(&mut state, &catalog, &entry, &first, A, Some(hand)).unwrap());
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 1);
        assert!(reply(&mut state, &catalog, &entry, &roles, A, Some(artifact)).is_err());
        let next = pending(reply(&mut state, &catalog, &entry, &roles, A, Some(creature)).unwrap());
        assert_eq!(state.object(creature).unwrap().zone, Zone::Battlefield);
        assert!(matches!(reply(&mut state, &catalog, &entry, &next, A, Some(artifact)).unwrap(), EffectProgress::Complete(_)));
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(B, Zone::Graveyard).len(), 1);
    }
}
