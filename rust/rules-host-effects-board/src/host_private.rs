//! Zero-sized [`EffectsPrivateHost`] implementation forwarding `np-rules-effects-private`
//! callbacks faithfully to `crate::game::*` and sibling `crate::*`.

#[allow(unused_imports)]
use crate::ext::*;

use std::collections::BTreeMap;

use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{AmountExpr, EffectiveStat, TurnMetric};
use np_card_program::artifacts::{
    AbilityDefinition, CardId, CardType, ManaColor, ManaCost, ObjectPredicate, Operation,
    RecipientRef,
};
use np_card_program::layer_spec::{Duration, Modifier};
use np_rules_effects_private::host::{
    CommittedLibraryAction as PCommittedLibraryAction, CounterDirection as PCounterDirection,
    CounterReceipt as PCounterReceipt, DamageDraftHandle as PDamageDraftHandle,
    DamageProgress as PDamageProgress, DepartureDemand as PDepartureDemand,
    EffectDecision as PEffectDecision, EffectProgress as PEffectProgress, EffectsPrivateHost,
    EventTimeStamp as PEventTimeStamp, FaceUpExileProof as PFaceUpExileProof,
    GoadBatchResult as PGoadBatchResult, InstructionOutcome as PInstructionOutcome,
    LibrarySearchDecision as PLibrarySearchDecision, LifeBatch as PLifeBatch,
    LifeGainPlan as PLifeGainPlan, MatchContext as PMatchContext,
    PreparedCountersHandle as PPreparedCountersHandle,
    PreparedLibraryParcelHandle as PPreparedLibraryParcelHandle,
    ResolutionPaymentAnswer as PResolutionPaymentAnswer,
    ResolvedCounterLeg as PResolvedCounterLeg,
    StaticPermissionSource as PStaticPermissionSource, ZoneDraftHandle as PZoneDraftHandle,
    ZoneProgress as PZoneProgress,
};
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::EffectContinuation;
use np_rules_state_data::events::damage::{DamageProposal, DamageSource};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId, EventKind, LibraryRevealReceipt};
use np_rules_layers::{CharacteristicFacts, CopyValues};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    ExileLinkLifetime, ManaPool, ObjectRef, PermittedPlayPrice, PlayPermissionDuration,
    PlayPermissionId, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::callbacks::EffectsBoardCallbacks;
use crate::EffectsBoardAdapter;
use crate::bridge::{combat, events};
use crate::types::{EffectDecision, EffectProgress, InstructionOutcome, invalid_state};



fn to_rt_match(ctx: PMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

fn to_rt_demands(
    demands: BTreeMap<ObjectRef, PDepartureDemand>,
) -> BTreeMap<ObjectRef, events::DepartureDemand> {
    demands
        .into_iter()
        .map(|(obj, d)| {
            (
                obj,
                events::DepartureDemand {
                    effective: d.effective,
                    offering_cost: d.offering_cost,
                    damage: d.damage,
                    attachments: d.attachments,
                    attack_declaration: d.attack_declaration,
                    quantities: d.quantities,
                    counters: d.counters,
                    modified: d.modified,
                    attacking: d.attacking,
                },
            )
        })
        .collect()
}

fn to_rt_counter_legs(legs: Vec<PResolvedCounterLeg>) -> Vec<events::ResolvedCounterLeg> {
    legs.into_iter()
        .map(|l| events::ResolvedCounterLeg {
            object: l.object,
            counter: l.counter,
            direction: match l.direction {
                PCounterDirection::Place => events::CounterDirection::Place,
                PCounterDirection::Remove => events::CounterDirection::Remove,
                PCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
            },
            amount: l.amount,
            cause: l.cause,
        })
        .collect()
}

fn to_p_zone_progress(p: events::ZoneProgress) -> PZoneProgress {
    match p {
        events::ZoneProgress::Complete(draft) => PZoneProgress::Complete(PZoneDraftHandle::new(draft)),
        events::ZoneProgress::Awaiting(c) => PZoneProgress::Awaiting(c),
    }
}

fn take_zone_draft(handle: PZoneDraftHandle) -> Result<events::ZoneDraft, EventError> {
    handle
        .downcast_ref::<events::ZoneDraft>()
        .cloned()
        .ok_or(EventError::Invalid("invalid ZoneDraftHandle"))
}

fn take_damage_progress(p: PDamageProgress) -> Result<events::DamageProgress, Error> {
    match p {
        PDamageProgress::Complete(handle) => Ok(events::DamageProgress::Complete(
            handle
                .downcast_ref::<events::DamageDraft>()
                .cloned()
                .ok_or_else(|| invalid_state("invalid DamageDraftHandle"))?,
        )),
        PDamageProgress::Awaiting(c) => Ok(events::DamageProgress::Awaiting(c)),
    }
}

fn take_prepared_counters(
    handle: PPreparedCountersHandle,
) -> Result<events::PreparedCounters, EventError> {
    handle
        .0
        .downcast::<events::PreparedCounters>()
        .map_err(|_| EventError::Invalid("invalid PreparedCountersHandle"))
        .and_then(|arc| {
            std::sync::Arc::try_unwrap(arc)
                .map_err(|_| EventError::Invalid("PreparedCountersHandle is shared"))
        })
}

fn take_library_parcel(
    handle: PPreparedLibraryParcelHandle,
) -> Result<np_game_state::private_domains::PreparedLibraryParcel, StateError> {
    handle
        .0
        .downcast::<np_game_state::private_domains::PreparedLibraryParcel>()
        .map_err(|_| StateError::InvalidMutation("invalid PreparedLibraryParcelHandle"))
        .and_then(|arc| {
            std::sync::Arc::try_unwrap(arc)
                .map_err(|_| StateError::InvalidMutation("PreparedLibraryParcelHandle is shared"))
        })
}

pub fn to_p_effect_progress(p: EffectProgress) -> PEffectProgress {
    match p {
        EffectProgress::Complete(o) => PEffectProgress::Complete(to_p_outcome(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            PEffectProgress::CompleteWithReceipt {
                outcome: to_p_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => PEffectProgress::Pending(PEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub fn to_rt_effect_progress<C: EffectsBoardCallbacks>(p: PEffectProgress, cb: &C) -> EffectProgress {
    match p {
        PEffectProgress::Complete(o) => EffectProgress::Complete(to_rt_outcome(o)),
        PEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: to_rt_outcome(outcome),
                receipt,
            }
        }
        PEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: cb.eff_continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

fn to_p_outcome(o: InstructionOutcome) -> PInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(s) => PInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => PInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => PInstructionOutcome::Applied,
        InstructionOutcome::Skipped => PInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => PInstructionOutcome::Exhausted,
    }
}

fn to_rt_outcome(o: PInstructionOutcome) -> InstructionOutcome {
    match o {
        PInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        PInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        PInstructionOutcome::Applied => InstructionOutcome::Applied,
        PInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        PInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    }
}

impl<C: EffectsBoardCallbacks> EffectsPrivateHost for EffectsBoardAdapter<C> {
    fn inspect_private_domain(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, StateError> {
        state.inspect_private_domain(actor, owner, scope)
    }
    fn inspect_cross_seat_library_top(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        requested: usize,
    ) -> Result<PrivateDomain, StateError> {
        state.inspect_cross_seat_library_top(actor, owner, requested)
    }
    fn validate_private_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.validate_private_selection(domain, selected)
    }
    fn validate_cross_seat_library_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.validate_cross_seat_library_selection(domain, selected)
    }
    fn record_library_knowledge(
        &self,
        state: &mut State,
        viewer: SeatId,
        owner: SeatId,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.record_library_knowledge(viewer, owner, inspected)
    }
    fn scry_candidates(
        &self,
        state: &State,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        state.scry_candidates(owner, count)
    }
    fn begin_scry_knowledge(
        &self,
        state: &mut State,
        owner: SeatId,
        requested: usize,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.begin_scry_knowledge(owner, requested, inspected)
    }
    fn finish_scry(
        &self,
        state: &mut State,
        owner: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.finish_scry(owner, requested, original_top, keep_top, put_bottom)
    }
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_card_exile_links(state, source, lifetime, arrivals)
    }
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, upper)
    }
    fn first_random_draw_for_stream(
        &self,
        state: &State,
        stream: &str,
        upper: u64,
    ) -> Result<(u64, u64), StateError> {
        state.first_random_draw_for_stream(stream, upper)
    }
    fn rng_position(&self, state: &State, stream: Option<&str>) -> u64 {
        state.rng_position(stream)
    }
    fn hand_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        state.hand_objects(owner)
    }
    fn library_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        state.library_objects(owner)
    }
    fn shuffle_library(&self, state: &mut State, owner: SeatId) -> Result<(), StateError> {
        state.shuffle_library(owner)
    }
    fn prepare_library_parcel(
        &self,
        state: &State,
        domain: &PrivateDomain,
        removals: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<PPreparedLibraryParcelHandle, StateError> {
        state
            .prepare_library_parcel(domain, removals, keep_top, put_bottom)
            .map(PPreparedLibraryParcelHandle::new)
    }
    fn finish_library_parcel(
        &self,
        state: &mut State,
        parcel: PPreparedLibraryParcelHandle,
        actual_arrivals: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.finish_library_parcel(take_library_parcel(parcel)?, actual_arrivals)
    }
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &PFaceUpExileProof,
    ) -> Result<Vec<PlayPermissionId>, StateError> {
        let inner = proof
            .proof
            .as_ref()
            .and_then(|p| p.downcast_ref::<events::FaceUpExileProof>())
            .ok_or(StateError::InvalidMutation("invalid FaceUpExileProof handle"))?;
        let state_proof = np_rules_state::host::FaceUpExileProof::new(
            inner.event(),
            inner.actor(),
            inner.price(),
            inner.issued_own_turn(),
            inner.duration(),
            inner.issued_turn(),
            inner.arrivals().to_vec(),
        );
        state.bank_play_permissions(self.0.state_host(), &state_proof)
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::bridge::Ly(&self.0).current_characteristics(state, catalog, object)
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: PMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, to_rt_match(context))
    }
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: PMatchContext,
    ) -> bool {
        let Ok(card) = state.object(object) else {
            return false;
        };
        crate::bridge::Ly(&self.0).matches_with_state(state, catalog, card, facts, predicate, to_rt_match(context))
    }
    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_source_stat(state, catalog, source, characteristic)
    }
    fn read_target_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_target_stat(state, catalog, target, characteristic)
    }
    fn count_controlled_type(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        card_type: CardType,
    ) -> Result<i32, Error> {
        crate::bridge::Ly(&self.0).count_controlled_type(state, catalog, controller, card_type)
    }
    fn count_devotion(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        colors: &[ManaColor],
    ) -> Result<Option<i64>, Error> {
        crate::bridge::Ly(&self.0).count_devotion(state, catalog, controller, colors)
    }
    fn share_creature_type(
        &self,
        left: &CharacteristicFacts,
        right: &CharacteristicFacts,
    ) -> bool {
        np_rules_layers::share_creature_type(left, right)
    }
    fn share_land_type(&self, left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
        np_rules_layers::share_land_type(left, right)
    }
    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?
            .map(|a| a.programs.into_iter().cloned().collect())
            .unwrap_or_default())
    }
    fn add_copy_values_for_duration(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[ObjectRef],
        values: CopyValues,
        duration: Duration,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_copy_values_for_duration(state, catalog, recipients, values, duration)
    }
    fn copy_values_from_object(
        &self,
        state: &State,
        catalog: &Catalog,
        model_ref: ObjectRef,
    ) -> Result<Option<CopyValues>, Error> {
        crate::bridge::Ly(&self.0).copy_values_from_object(state, catalog, model_ref)
    }
    fn chosen_type_matches(
        &self,
        state: &State,
        source: ObjectRef,
        facts: &CharacteristicFacts,
    ) -> bool {
        state
            .chosen_creature_type(source)
            .is_some_and(|chosen| facts.subtypes.iter().any(|st| st.eq_ignore_ascii_case(chosen)))
    }
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        crate::bridge::Ly(&self.0).mana_value_of(state, catalog, object)
    }

    fn attacking_entry_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error> {
        crate::bridge::Cb(&self.0).attacking_entry_candidates(state, catalog, controller).map_err(Into::into)
    }
    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        combat::beginning_combat_receipt(state)
    }
    fn attack_recipient_for_declaration(
        &self,
        state: &State,
        declaration: EventId,
        attacker: ObjectRef,
    ) -> Result<Option<AttackRecipient>, Error> {
        combat::attack_recipient_for_declaration(state, declaration, attacker).map_err(Into::into)
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
        _actor: SeatId,
    ) -> Result<ZoneSelection, Error> {
        self.0.scheduler_decode_zone_choice(choice, selection)
    }
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        self.0.scheduler_zone_choice_slot(choice)
    }
    fn effect_continuation_actor(&self, continuation: &EffectContinuation) -> SeatId {
        self.0.eff_continuation_actor(continuation)
    }
    fn receipt_seal_effect_objects(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error> {
        self.0.scheduler_seal_effect_objects(receipt, state, entry, path, selected)
    }
    fn receipt_committed_effect_objects_event(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<EventId, Error> {
        self.0.scheduler_committed_effect_objects_event(receipt, state, entry, path, selected)
    }
    fn receipt_validate_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        self.0.scheduler_validate_effect_objects(receipt, state, entry, path, selected)
    }
    fn receipt_seal_optional_effect(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<NativeDecisionReceipt, Error> {
        self.0.scheduler_seal_optional_effect(receipt, state, entry, path)
    }
    fn receipt_validate_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        self.0.scheduler_validate_optional_effect(receipt, state, entry, path)
    }

    fn resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.0.actions_resolution_mana_slots(state, catalog, request)
    }
    fn commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<PResolutionPaymentAnswer, Error> {
        Ok(match self.0.actions_commit_resolution_mana(state, catalog, request, selection)? {
            crate::types::ResolutionPaymentAnswer::Declined => PResolutionPaymentAnswer::Declined,
            crate::types::ResolutionPaymentAnswer::Paid(pool) => PResolutionPaymentAnswer::Paid(pool),
        })
    }

    fn event_time(&self, state: &State, event: EventId) -> Option<PEventTimeStamp> {
        events::event_time(state, event).map(|t| PEventTimeStamp {
            revision: t.revision,
            turn_sequence: t.turn_sequence,
            active_player: t.active_player,
            phase: t.phase,
            step: t.step,
            step_occurrence: t.step_occurrence,
        })
    }
    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        events::emit(state, kind)
    }
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        events::emit_caused(state, cause, kind)
    }
    fn departure<'a>(&self, state: &'a State, object: ObjectRef) -> Option<&'a DepartureReceipt> {
        events::departure(state, object)
    }
    fn paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: np_rules_state_data::events::PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError> {
        events::paid_departure(state, reference, event, payer, ability, slot, kind)
    }
    fn opponent_has_more_lands(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<bool, Error> {
        Ok(crate::bridge::Ev(&self.0).subscriptions_opponent_has_more_lands(state, catalog, controller)?)
    }
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<PZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, proposals, options).map(to_p_zone_progress)
    }
    fn resume_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: ZoneContinuation,
        selection: ZoneSelection,
    ) -> Result<PZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).resume_zone_change(state, catalog, continuation, selection).map(to_p_zone_progress)
    }
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).validate_zone_continuation(state, catalog, continuation)
    }
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraftHandle,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_zone_change(state, catalog, take_zone_draft(draft)?)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraftHandle,
        demands: BTreeMap<ObjectRef, PDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_zone_change_with_demands(
            state,
            catalog,
            take_zone_draft(draft)?,
            to_rt_demands(demands),
        )
    }
    fn commit_effect_sacrifices(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraftHandle,
        demands: BTreeMap<ObjectRef, PDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_effect_sacrifices(
            state,
            catalog,
            take_zone_draft(draft)?,
            to_rt_demands(demands),
        )
    }
    fn mark_zone_draft_effect_sacrifice(
        &self,
        draft: PZoneDraftHandle,
    ) -> Result<PZoneDraftHandle, EventError> {
        take_zone_draft(draft)?
            .as_effect_sacrifice()
            .map(PZoneDraftHandle::new)
    }
    fn mark_zone_draft_opponent_sacrifices(
        &self,
        draft: PZoneDraftHandle,
        state: &State,
        proposal_owners: &[SeatId],
    ) -> Result<PZoneDraftHandle, EventError> {
        let mut inner = take_zone_draft(draft)?;
        inner.mark_opponent_sacrifices(state, proposal_owners)?;
        Ok(PZoneDraftHandle::new(inner))
    }
    fn commit_ordinary_tap(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).commit_ordinary_tap(state, catalog, object, tapped, cause)
    }
    fn prepare_player_counter_choices(
        &self,
        state: &State,
        choices: &[(SeatId, ObjectRef)],
        cause: Option<EventId>,
    ) -> Result<PPreparedCountersHandle, EventError> {
        events::prepare_player_counter_choices(state, choices, cause)
            .map(PPreparedCountersHandle::new)
    }
    fn prepare_resolved_counters_with_actor(
        &self,
        state: &State,
        legs: Vec<PResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<PPreparedCountersHandle, EventError> {
        events::prepare_resolved_counters_with_actor(state, to_rt_counter_legs(legs), actor)
            .map(PPreparedCountersHandle::new)
    }
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        prepared: PPreparedCountersHandle,
    ) -> Result<Vec<PCounterReceipt>, EventError> {
        Ok(
            crate::bridge::Ev(&self.0).commit_counters_with_catalog(state, catalog, take_prepared_counters(prepared)?)?
                .into_iter()
                .map(|r| PCounterReceipt {
                    object: r.update.object,
                    counter: r.update.counter,
                    direction: if r.update.after < r.update.before {
                        PCounterDirection::Remove
                    } else {
                        PCounterDirection::Place
                    },
                    before: r.update.before,
                    after: r.update.after,
                    event: r.event,
                })
                .collect(),
        )
    }
    fn prepare_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<PDamageProgress, EventError> {
        Ok(match crate::bridge::Ev(&self.0).prepare_damage_with_catalog(state, catalog, proposals)? {
            events::DamageProgress::Complete(draft) => {
                PDamageProgress::Complete(PDamageDraftHandle::new(draft))
            }
            events::DamageProgress::Awaiting(c) => PDamageProgress::Awaiting(c),
        })
    }
    fn finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: PDamageProgress,
    ) -> Result<PEffectProgress, Error> {
        self.0.eff_finish_damage(state, catalog, entry, take_damage_progress(progress)?)
            .map(to_p_effect_progress)
    }
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: PLifeBatch,
    ) -> Result<Vec<EventId>, EventError> {
        let gain = match batch.gain {
            PLifeGainPlan::None => events::LifeGainPlan::None,
            PLifeGainPlan::Fixed { seat, amount } => events::LifeGainPlan::Fixed { seat, amount },
            PLifeGainPlan::FixedMany { seats, amount } => {
                events::LifeGainPlan::FixedMany { seats, amount }
            }
            PLifeGainPlan::ActualLossSum { seat } => events::LifeGainPlan::ActualLossSum { seat },
        };
        let tail = events::tail(state);
        crate::bridge::Ev(&self.0).apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: batch.losses,
                gain,
                source: batch.source,
                cause: batch.cause,
            },
        )?;
        Ok(events::events_after(state, tail)
            .iter()
            .filter(|e| matches!(e.kind, EventKind::LifeChanged { .. }))
            .map(|e| e.id)
            .collect())
    }
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).apply_life_gain(state, catalog, seat, amount, source)
    }
    fn lose_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        losses: &[(SeatId, u32)],
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).lose_life_batch(state, catalog, losses, source, cause)
    }
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<PFaceUpExileProof, EventError> {
        let proof = events::publish_face_up_exile_with_duration(
            state, actor, arrivals, cause, price, duration,
        )?;
        Ok(PFaceUpExileProof {
            event: Some(proof.event()),
            arrivals: arrivals.to_vec(),
            proof: Some(std::sync::Arc::new(proof)),
        })
    }
    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        events::publish_hand_disclosure(state, cause, kind)
    }
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        result: PCommittedLibraryAction,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).publish_library_result(
            state,
            catalog,
            events::CommittedLibraryAction {
                actor: result.actor,
                library_owner: result.library_owner,
                kind: result.kind,
                cause: result.cause,
            },
        )
    }
    fn publish_resolution_mana_paid_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        resolving: StackId,
        payer: SeatId,
        spent: ManaPool,
        cause: Option<EventId>,
        target_spell: Option<StackId>,
    ) -> Result<EventId, EventError> {
        events::publish_resolution_mana_paid_with_catalog(
            state, catalog, resolving, payer, spent, cause, target_spell,
        )
    }
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        selected: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        events::publish_selected_library_reveal(state, owner, selected, cause)
    }
    fn reveal_public_library_top_caused(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError> {
        crate::bridge::Ev(&self.0).reveal_public_library_top_caused(state, owner, cause)
    }
    fn shuffle_library_below_selection(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
        top: &[ObjectRef],
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).shuffle_library_below_selection(state, owner, cause, top)
    }
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).shuffle_library_for_effect(state, owner, cause)
    }

    fn operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        np_rules_effects_core::path::operation_at(self, catalog, entry, path)
    }
    fn reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        self.0.eff_reflexive_operation_at(entry, path)
    }
    fn source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        self.0.eff_source_sacrifice_search_payload(state, catalog, entry)
    }
    fn paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error> {
        self.0.eff_paid_verse_limit(state, entry)
    }
    fn evaluate_library_search_permission(
        &self,
        state: &State,
        searcher: SeatId,
        effect_controller: SeatId,
        sources: &[PStaticPermissionSource],
    ) -> PLibrarySearchDecision {
        let rt_sources: Vec<np_rules_effects_private::host::StaticPermissionSource> = sources
            .iter()
            .map(|s| np_rules_effects_private::host::StaticPermissionSource {
                source: s.source,
                controller: s.controller,
                permission: s.permission,
            })
            .collect();
        match self.0.sib_evaluate_library_search_permission(
            state,
            searcher,
            effect_controller,
            &rt_sources,
        ) {
            np_rules_effects_private::host::LibrarySearchDecision::Allowed => PLibrarySearchDecision::Allowed,
            np_rules_effects_private::host::LibrarySearchDecision::Prohibited => {
                PLibrarySearchDecision::Prohibited
            }
            np_rules_effects_private::host::LibrarySearchDecision::TopOnly { count } => {
                PLibrarySearchDecision::TopOnly { count }
            }
        }
    }
    fn amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool {
        np_rules_effects_core::amounts::contains_fraction_of_subject(expr)
    }
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude(self, state, catalog, entry, expr)
    }
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude_with_source_counter_lki(self, state, catalog, entry, expr)
    }
    fn amounts_magnitude_with_subject(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude_with_subject(self, state, catalog, entry, expr, subject_value)
    }
    fn amounts_paid_sacrifice_receipt<'a>(
        &self,
        state: &'a State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: CostSlotId,
    ) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
        np_rules_effects_core::amounts::paid_sacrifice_receipt(self, state, catalog, entry, slot)
    }
    fn amounts_read_turn_history(
        &self,
        state: &State,
        controller: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i32>, Error> {
        np_rules_effects_core::amounts::read_turn_history(self, state, controller, metric)
    }
    fn amounts_signed_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<i32, Error> {
        np_rules_effects_core::amounts::signed_value(self, state, catalog, entry, expr)
    }
    fn batch_bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error> {
        np_rules_effects_core::batch::bound_player(self, state, catalog, entry, recipient)
    }
    fn batch_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
        message: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::batch::Binding::new(self, state, catalog, entry).bind_players(recipient, message)
    }
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        np_rules_effects_core::batch::damage_source_or(self, state, catalog, entry, || {
            invalid_state("missing damage source")
        })
        .map(Some)
    }
    fn bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> {
        np_rules_effects_core::bindings::bound_entry_controller(state, entry)
    }
    fn bindings_bound_object_controller(
        &self,
        state: &State,
        entry: &StackEntry,
        object: ObjectRef,
    ) -> Result<Option<SeatId>, Error> {
        np_rules_effects_core::bindings::bound_object_controller(self, state, entry, object)
    }
    fn bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::bindings::bound_player_set(self, state, entry, recipient)
    }
    fn bindings_bound_target_group<'a>(
        &self,
        entry: &'a StackEntry,
        group: u16,
    ) -> Result<&'a [Target], Error> {
        np_rules_effects_core::bindings::bound_target_group(entry, group)
    }
    fn bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> {
        np_rules_effects_core::bindings::current_bound_target(state, entry, slot)
    }
    fn bindings_defending_player_for_trigger(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        np_rules_effects_core::bindings::defending_player_for_trigger(self, state, entry)
    }
    fn bindings_legal_target_object(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_core::bindings::legal_target_object(self, state, catalog, entry, slot)
    }
    fn bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef> {
        np_rules_effects_core::bindings::live_battlefield_source(state, entry)
    }
    fn bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error> {
        np_rules_effects_core::bindings::paid_announced_x(self, state, catalog, entry)
    }
    fn bindings_paid_spell_receipt<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a PaidCostReceipt, Error> {
        np_rules_effects_core::bindings::paid_spell_receipt(entry)
    }
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        np_rules_effects_core::bindings::source_facts(self, state, catalog, entry)
    }
    fn bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error> {
        np_rules_effects_core::bindings::validate_targeted_damage_source(entry)
    }
    fn conditional_counter_begin_dynamic(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
        generic_amount: u32,
    ) -> Result<PEffectProgress, Error> {
        self.0.sib_conditional_counter_begin_dynamic(state, entry, slot, generic_amount)
            .map(to_p_effect_progress)
    }
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<PEffectProgress, Error> {
        self.0.sib_draws_start(state, catalog, entry, seat, amount).map(to_p_effect_progress)
    }
    fn goad_execute_many(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        permanents: &[ObjectRef],
        rest_of_game: bool,
    ) -> Result<PGoadBatchResult, Error> {
        let r = np_rules_effects_permanents::goad::execute_goad_many(self, state, catalog, entry, permanents, rest_of_game)?;
        Ok(PGoadBatchResult {
            goaded: r.goaded,
            skipped: r.skipped,
        })
    }
    fn library_finish_creature_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        looked: usize,
        bottom: usize,
        into_hand: bool,
    ) -> Result<PEffectProgress, Error> {
        self.0.sib_library_finish_creature_window(state, catalog, entry, looked, bottom, into_hand)
            .map(to_p_effect_progress)
    }
    fn library_finish_search(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        owner: SeatId,
        moved: usize,
    ) -> Result<(), Error> {
        self.0.sib_library_finish_search(state, catalog, entry, actor, owner, moved)
    }
    fn library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        move_cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        self.0.sib_library_move_cards_with_cause(state, catalog, entry, cards, destination, move_cause)
    }
    fn modifiers_modify_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        modifier: &Modifier,
        condition: Option<&ObjectPredicate>,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::modifiers::modify_target(self, state, catalog, entry, target, modifier, condition)
    }
    fn optional_prepare_optional_mana(
        &self,
        entry: &StackEntry,
        payer: SeatId,
        price: &ManaCost,
        target_spell: Option<StackId>,
    ) -> Result<ResolutionManaRequest, Error> {
        np_rules_effects_core::optional::prepare_optional_mana(entry, payer, price, target_spell)
    }
    fn tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        definition: &CardId,
        actor: SeatId,
        count: u32,
        attack_this_combat: bool,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_effects_permanents::tokens::create(self, state, catalog, entry, definition, actor, count, attack_this_combat)
    }
    fn tokens_create_predefined_ability_tokens(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        definition: &CardId,
        recipient: Option<&RecipientRef>,
        count: u32,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_effects_permanents::tokens::create_predefined_ability_tokens(self, state, catalog, entry, definition, recipient, count)
    }
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
        path: &InstructionPath,
    ) -> Result<PEffectProgress, Error> {
        self.0.eff_start_zone_change(state, catalog, entry, operation, target, path)
            .map(to_p_effect_progress)
    }
}
