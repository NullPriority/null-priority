#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

//! Zero-sized [`EffectsLibraryHost`] implementation forwarding `np-rules-effects-library`
//! callbacks faithfully to `crate::game::*` and sibling `crate::game::effects::*`.

#[allow(unused_imports)]
use np_rules_state::{
    StateCountersExt, StateCountersExt2, StateEntryDesignationExt, StateExileLinksExt,
    StateGoadExt, StateLegacyExt, StateLibraryExt, StateManaExt,
    StateObjectFormsExt, StateObjectsExt, StatePlayPermissionsExt, StatePlayerCountersExt,
    StatePreparationExt, StateRngExt,
    StateTransactionExt, StateUpkeepClockExt, StateExileLinksPureExt, StateGoadPureExt, StateLibraryPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt };
use np_rules_layers::{
    CharacteristicFactsExt, CopyValuesExt, PermanentStatusesExt, PhaseReturnExt,
    PhasingLifecycleExt, PhasingRecordExt, SoulbondPairExt, SourceContinuityHistoryExt,
    TimedModifierExt,
};
use np_rules_combat::{
};
use np_rules_events_core::{
    EventStateExt, EventTimeIndexExt, TimeKeyExt, TriggerUsageExt,
    DrawHistoryExt,
};
use np_rules_events_departures::{
    DepartureHistoryExt, DepartureReceiptExt, DepartureRowExt, DestructionCauseExt,
    DestructionContinuationExt, LibraryRevealReceiptExt, PrivateZoneLinkExt,
    RegenerationStateExt, ZoneDepartureDeparturesExt,
};
use np_rules_events_zones::{
    EventKindExt, ZoneBasisExt, ZoneChoiceKindExt, ZoneContinuationExt,
    ZoneDepartureZoneExt, ZoneDetailsZoneExt, ZoneOptionsExt,
    ZoneProposalExt,
};
use np_rules_events_domains::{
};
use np_rules_layers as layers;

use std::collections::BTreeMap;
use std::sync::Arc;

use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::LibraryInstruction;
use np_card_program::artifacts::private_selection::LandSelector;
use np_card_program::artifacts::quantity::{AmountExpr, PublicCondition, TurnMetric};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, CounterKind, ManaCost, ObjectPredicate,
    Operation, RecipientRef, TargetRequirement,
};
use np_card_program::layer_spec::Modifier;
use np_rules_effects_library::host::{
    AdmittedInstruction as LAdmittedInstruction, CommittedLibraryAction as LCommittedLibraryAction,
    CounterDirection as LCounterDirection, CounterDraft as LCounterDraft,
    DamageDraft as LDamageDraft, DamageProgress as LDamageProgress,
    DepartureDemand as LDepartureDemand, DrawMode as LDrawMode, DrawProgress as LDrawProgress,
    DrawReplacementOutcome as LDrawReplacementOutcome, DrawReplacementSpec as LDrawReplacementSpec,
    DrawResult as LDrawResult, DrawWithReplacementResult as LDrawWithReplacementResult,
    EffectDecision as LEffectDecision, EffectProgress as LEffectProgress, EffectsLibraryHost,
    EntryRequirement as LEntryRequirement, ExilePlayProof as LExilePlayProof,
    InstructionOutcome as LInstructionOutcome, LifeBatch as LLifeBatch,
    LifeGainPlan as LLifeGainPlan, MatchContext as LMatchContext, PaymentQuote as LPaymentQuote,
    PrefixPlan as LPrefixPlan, PreparedCanonicalEffect as LPreparedCanonicalEffect,
    ResolvedCounterLeg as LResolvedCounterLeg, ScryPartition as LScryPartition,
    ZoneDraft as LZoneDraft, ZoneProgress as LZoneProgress,
};
use np_rules_effects_library::library::LibraryProgress as LLibraryProgress;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::discover::{DiscoverMove, DiscoverRequest};
use np_rules_state_data::effects::library::LibraryRequest;
use np_rules_state_data::events::damage::{DamageProposal, DamageSource};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::subscriptions::ZoneDetails;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, FaceState, LibraryPosition, ObjectId, ObjectRef, PermittedPlayPrice,
    PlayPermissionDuration, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{Action, ChoiceSlot, Error, Offer, Selection, Target};

use crate::events_shim as events;
use np_rules_effects_library::discover::{DiscoverMoveExt, DiscoverRequestExt};
use np_rules_effects_library::library::LibraryRequestExt;
use np_rules_effects_rules::compat::NativeDecisionReceiptAccessExt;
use np_rules_events_core::ZoneDetailsSubscriptionsExt;
use np_rules_state::{StateLinksExt, StateLinksPureExt};


use crate::{EffectsFlowAdapter, EffectsFlowCallbacks};





fn to_rt_demands(
    demands: BTreeMap<ObjectRef, LDepartureDemand>,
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

fn to_l_zone_progress(p: events::ZoneProgress) -> LZoneProgress {
    match p {
        events::ZoneProgress::Complete(draft) => LZoneProgress::Complete(LZoneDraft(Arc::new(draft))),
        events::ZoneProgress::Awaiting(c) => LZoneProgress::Awaiting(c),
    }
}

fn take_zone_draft(draft: LZoneDraft) -> Result<events::ZoneDraft, EventError> {
    draft
        .0
        .downcast_ref::<events::ZoneDraft>()
        .cloned()
        .ok_or(EventError::Invalid("invalid ZoneDraft handle"))
}

fn take_damage_draft(draft: LDamageDraft) -> Result<events::DamageDraft, EventError> {
    draft
        .0
        .downcast_ref::<events::DamageDraft>()
        .cloned()
        .ok_or(EventError::Invalid("invalid DamageDraft handle"))
}

fn take_counter_draft(draft: LCounterDraft) -> Result<events::PreparedCounters, EventError> {
    draft
        .0
        .downcast::<events::PreparedCounters>()
        .map_err(|_| EventError::Invalid("invalid CounterDraft handle"))
        .and_then(|arc| {
            Arc::try_unwrap(arc).map_err(|_| EventError::Invalid("CounterDraft handle is shared"))
        })
}

fn to_rt_draw_mode(mode: LDrawMode) -> events::DrawMode {
    match mode {
        LDrawMode::OpeningHand | LDrawMode::TurnDraw => events::DrawMode::Opening,
        LDrawMode::DuringPlay => events::DrawMode::DuringPlay,
    }
}

fn to_l_draw_result(r: events::DrawResult) -> LDrawResult {
    match r {
        events::DrawResult::Prohibited => LDrawResult::Prohibited,
        events::DrawResult::ExiledForTurn => LDrawResult::ExiledForTurn,
        events::DrawResult::Empty => LDrawResult::Empty,
        events::DrawResult::Drawn { card, event, arrival } => {
            LDrawResult::Drawn { card, event, arrival }
        }
        events::DrawResult::Replaced { arrival } => LDrawResult::Replaced { arrival },
    }
}

fn to_l_draw_outcome(o: events::DrawReplacementOutcome) -> LDrawReplacementOutcome {
    match o {
        events::DrawReplacementOutcome::Dredged { milled, returned } => {
            LDrawReplacementOutcome::Dredged { milled, returned }
        }
        events::DrawReplacementOutcome::WonEmptyLibrary { winner, event } => {
            LDrawReplacementOutcome::WonEmptyLibrary { winner, event }
        }
        events::DrawReplacementOutcome::WinProhibited => LDrawReplacementOutcome::WinProhibited,
    }
}

fn to_rt_draw_spec(s: LDrawReplacementSpec) -> events::DrawReplacementSpec {
    match s {
        LDrawReplacementSpec::Dredge { mill_count } => {
            events::DrawReplacementSpec::Dredge {
                mill_count: mill_count.into(),
            }
        }
        LDrawReplacementSpec::WinEmptyLibrary => events::DrawReplacementSpec::WinEmptyLibrary,
        LDrawReplacementSpec::ExileTopTwoForTurnPlay => {
            events::DrawReplacementSpec::ExileTopTwoForTurnPlay
        }
        LDrawReplacementSpec::MultiplyDraws { factor } => {
            events::DrawReplacementSpec::MultiplyDraws {
                factor,
                after_first_in_own_draw_step: false,
            }
        }
    }
}













fn to_rt_match_layers(ctx: LMatchContext) -> crate::layers_shim::MatchContext {
    crate::layers_shim::MatchContext { controller: ctx.controller, source: ctx.source }
}

impl<C: EffectsFlowCallbacks> EffectsLibraryHost for EffectsFlowAdapter<C> {
    fn apnap_order(&self, state: &State) -> Vec<SeatId> { self.0.lib_apnap_order(state) }
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry] { self.0.lib_stack(state) }
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> { self.0.lib_zone_choice_slot(choice) }
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error> { self.0.lib_decode_zone_choice(choice, selection) }
    fn miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal> { self.0.lib_miracle_request(state, catalog, seat, draw_event) }
    fn miracle_slot(
        &self,
        reveal: &MiracleReveal,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<ChoiceSlot, Error> {
        self.0.lib_miracle_slot(reveal, state, catalog, seat)
    }
    fn miracle_respond(
        &self,
        reveal: &MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.0.lib_miracle_respond(reveal, state, catalog, actor, selection)
    }
    fn journal<'a>(&self, state: &'a State) -> &'a [Event] {
        events::journal(state)
    }
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        events::event_at(state, id)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn event_tail(&self, state: &State) -> EventId {
        events::tail(state)
    }
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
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
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        events::departure(state, subject)
    }
    fn hand_change_owner(&self, state: &State, event: EventId) -> Option<SeatId> {
        events::hand_change_owner(state, event)
    }
    fn is_library_departure_for(&self, state: &State, event: &Event, seat: SeatId) -> bool {
        np_rules_events_departures::events::departures::is_library_departure_for(state, event, seat)
    }
    fn drawn_card_matches(
        &self,
        state: &State,
        seat: SeatId,
        arrival: ObjectRef,
        draw_event: EventId,
    ) -> bool {
        events::drawn_card_matches(state, seat, arrival, draw_event)
    }
    fn prepare_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<LZoneProgress, EventError> {
        events::prepare_zone_change(&self.0, state, catalog, proposals).map(to_l_zone_progress)
    }
    fn prepare_zone_with_options(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<LZoneProgress, EventError> {
        events::prepare_zone_with_options(&self.0, state, catalog, proposals, options).map(to_l_zone_progress)
    }
    fn resume_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        continuation: ZoneContinuation,
        selection: ZoneSelection,
    ) -> Result<LZoneProgress, EventError> {
        events::resume_zone_change(&self.0, state, catalog, continuation, selection).map(to_l_zone_progress)
    }
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        events::validate_zone_continuation(&self.0, state, catalog, continuation)
    }
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: LZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        events::commit_zone_change(&self.0, state, catalog, take_zone_draft(draft)?)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: LZoneDraft,
        demands: BTreeMap<ObjectRef, LDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        events::commit_zone_change_with_demands(&self.0, 
            state,
            catalog,
            take_zone_draft(draft)?,
            to_rt_demands(demands),
        )
    }
    fn move_zone_search_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        requirement: LEntryRequirement,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_req = match requirement {
            LEntryRequirement::Normal => events::EntryRequirement::Normal,
            LEntryRequirement::Tapped => events::EntryRequirement::Tapped,
        };
        events::move_zone_search_result(&self.0, state, catalog, proposal, rt_req).map(|a| vec![a])
    }
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::shuffle_library_for_effect(&self.0, state, owner, cause).map(|_| ())
    }
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        action: LCommittedLibraryAction,
    ) -> Result<EventId, EventError> {
        events::publish_library_result(&self.0, 
            state,
            catalog,
            events::CommittedLibraryAction {
                actor: action.actor,
                library_owner: action.library_owner,
                kind: action.kind,
                cause: action.cause,
            },
        )
    }
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        cards: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        events::publish_selected_library_reveal(state, owner, cards, cause)
    }
    fn reveal_public_library_top_caused(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError> {
        events::reveal_public_library_top_caused(&self.0, state, owner, cause)
    }
    fn validate_held_public_library_reveal_caused(
        &self,
        state: &State,
        receipt: &LibraryRevealReceipt,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::validate_held_public_library_reveal_caused(state, receipt, cause)
    }
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::publish_effect_discard(&self.0, state, catalog, actor, owner, arrivals, cause).map(|_| ())
    }
    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        events::publish_hand_disclosure(state, cause, kind)
    }
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<LExilePlayProof, EventError> {
        let proof = events::publish_face_up_exile_with_duration(
            state, actor, arrivals, cause, price, duration,
        )?;
        Ok(LExilePlayProof(Arc::new(proof), arrivals.to_vec()))
    }
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &LExilePlayProof,
    ) -> Result<(), EventError> { self.0.lib_bank_play_permissions(state, proof) }
    fn prepare_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<LDrawProgress, EventError> {
        Ok(match events::prepare_draw_one(&self.0, state, catalog, seat, cause)? {
            events::DrawProgress::Prohibited => LDrawProgress::Prohibited,
            events::DrawProgress::Empty => LDrawProgress::Empty,
            events::DrawProgress::Zone(z) => LDrawProgress::Zone(match z {
                np_rules_events_domains::events::ZoneProgress::Complete(draft) => {
                    match events::prepare_zone_with_options(&self.0, 
                        state,
                        catalog,
                        draft.proposals,
                        draft.options,
                    )? {
                        events::ZoneProgress::Complete(mut real_draft) => {
                            if let Some((source, controller)) = draft.source_sacrifice {
                                real_draft.mark_source_sacrifice(source, controller)?;
                            }
                            LZoneProgress::Complete(LZoneDraft(Arc::new(real_draft)))
                        }
                        events::ZoneProgress::Awaiting(c) => LZoneProgress::Awaiting(c),
                    }
                }
                np_rules_events_domains::events::ZoneProgress::Awaiting(c) => {
                    LZoneProgress::Awaiting(c)
                }
            }),
        })
    }
    fn commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: LDrawMode,
        draft: Option<LZoneDraft>,
    ) -> Result<LDrawResult, EventError> {
        events::commit_draw_one(&self.0, 
            state,
            catalog,
            seat,
            to_rt_draw_mode(mode),
            draft.map(take_zone_draft).transpose()?,
        )
        .map(to_l_draw_result)
    }
    fn commit_draw_one_with_replacements(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: LDrawMode,
        draft: Option<LZoneDraft>,
        cause: Option<EventId>,
        dredge_source: Option<ObjectRef>,
    ) -> Result<LDrawWithReplacementResult, EventError> {
        Ok(
            match events::commit_draw_one_with_replacements(&self.0, 
                state,
                catalog,
                seat,
                to_rt_draw_mode(mode),
                draft.map(take_zone_draft).transpose()?,
                cause,
                dredge_source,
            )? {
                events::DrawWithReplacementResult::Draw(d) => {
                    LDrawWithReplacementResult::Draw(to_l_draw_result(d))
                }
                events::DrawWithReplacementResult::Replaced(o) => {
                    LDrawWithReplacementResult::Replaced(to_l_draw_outcome(o))
                }
            },
        )
    }
    fn commit_draw_with_miracle_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        draft: Option<LZoneDraft>,
        cause: Option<EventId>,
    ) -> Result<LDrawWithReplacementResult, EventError> {
        Ok(
            match events::commit_draw_with_miracle_window(&self.0, 
                state,
                catalog,
                seat,
                draft.map(take_zone_draft).transpose()?,
                cause,
            )? {
                events::DrawWithReplacementResult::Draw(d) => {
                    LDrawWithReplacementResult::Draw(to_l_draw_result(d))
                }
                events::DrawWithReplacementResult::Replaced(o) => {
                    LDrawWithReplacementResult::Replaced(to_l_draw_outcome(o))
                }
            },
        )
    }
    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        events::validate_draw_continuation(&self.0, state, catalog, seat, cause, continuation)
    }
    fn effective_draw_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<u32, EventError> {
        events::effective_draw_amount(&self.0, state, catalog, seat, amount)
    }
    fn effective_draw_amount_before_attempts(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        drawn: usize,
    ) -> Result<u32, EventError> {
        events::effective_draw_amount_before_attempts(&self.0, state, catalog, seat, amount, drawn)
    }
    fn multiply_draw_amount(
        &self,
        state: &State,
        seat: SeatId,
        amount: u32,
        replacements: &[LDrawReplacementSpec],
    ) -> Result<u32, EventError> {
        let rt: Vec<events::DrawReplacementSpec> =
            replacements.iter().copied().map(to_rt_draw_spec).collect();
        events::multiply_draw_amount(state, seat, amount, &rt)
    }
    fn can_apply_dredge(
        &self,
        state: &State,
        seat: SeatId,
        source: ObjectRef,
        mill_count: u16,
    ) -> bool {
        events::can_apply_dredge(state, seat, source, mill_count.into())
    }
    fn commit_dredge_draw(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        source: ObjectRef,
        mill_count: u16,
        cause: Option<EventId>,
    ) -> Result<LDrawReplacementOutcome, EventError> {
        events::commit_dredge_draw(&self.0, state, catalog, seat, source, mill_count.into(), cause)
            .map(to_l_draw_outcome)
    }
    fn commit_win_empty_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<LDrawReplacementOutcome, EventError> {
        events::commit_win_empty_library(&self.0, state, catalog, seat, cause).map(to_l_draw_outcome)
    }
    fn available_dredge_options(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Vec<ObjectRef> {
        events::available_dredge_options(&self.0, state, catalog, seat)
            .into_iter()
            .map(|(obj, _)| obj)
            .collect()
    }
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::apply_life_batch(&self.0, 
            state,
            catalog,
            events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed { seat, amount },
                source,
                cause,
            },
        )
    }
    fn apply_simultaneous_life_gains(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[SeatId],
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::apply_simultaneous_life_gains(&self.0, state, catalog, recipients, amount, source, cause)
    }
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: LLifeBatch,
    ) -> Result<(), EventError> {
        let gain = match batch.gain {
            LLifeGainPlan::None => events::LifeGainPlan::None,
            LLifeGainPlan::Fixed { seat, amount } => events::LifeGainPlan::Fixed { seat, amount },
            LLifeGainPlan::FixedMany { seats, amount } => {
                events::LifeGainPlan::FixedMany { seats, amount }
            }
            LLifeGainPlan::ActualLossSum { seat } => events::LifeGainPlan::ActualLossSum { seat },
        };
        events::apply_life_batch(&self.0, 
            state,
            catalog,
            events::LifeBatch {
                losses: batch.losses,
                gain,
                source: batch.source,
                cause: batch.cause,
            },
        )
    }
    fn lose_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::lose_life(&self.0, state, catalog, seat, amount, source, cause).map(|_| ())
    }
    fn lose_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        losses: &[(SeatId, u32)],
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError> {
        events::lose_life_batch(&self.0, state, catalog, losses, source, cause)
    }
    fn prepare_damage_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<LDamageProgress, EventError> {
        Ok(match events::prepare_damage_with_catalog(&self.0, state, catalog, proposals)? {
            events::DamageProgress::Complete(d) => LDamageProgress::Complete(LDamageDraft(Arc::new(d))),
            events::DamageProgress::Awaiting(c) => LDamageProgress::Awaiting(c),
        })
    }
    fn commit_damage_with_catalog_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: LDamageDraft,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::commit_damage_with_catalog_cause(&self.0, state, catalog, take_damage_draft(draft)?, cause)
    }
    fn commit_public_tap_state_snapshot(
        &self,
        state: &mut State,
        catalog: &Catalog,
        creatures: &[ObjectRef],
        tapped: bool,
    ) -> Result<(), EventError> {
        events::commit_public_tap_state_snapshot(&self.0, state, catalog, creatures, tapped).map(|_| ())
    }
    fn place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<(), Error> { self.0.lib_place_counters(state, catalog, entry, object, counter, amount) }
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: LCounterDraft,
    ) -> Result<(), EventError> {
        events::commit_counters_with_catalog(&self.0, state, catalog, take_counter_draft(draft)?).map(|_| ())
    }
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::layers_shim::current_characteristics(&self.0, state, catalog, object)
    }
    fn printed_mana_value_for_face(&self, definition: &CardDefinition) -> Option<u32> {
        Some(np_rules_layers::printed_mana_value(definition))
    }
    fn count_controlled_distinct_basic_land_types(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Option<usize>, Error> {
        Ok(crate::layers_shim::count_controlled_distinct_basic_land_types(&self.0, state, catalog, controller)?
            .and_then(|v| usize::try_from(v).ok()))
    }
    fn count_controlled_type(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        card_type: CardType,
    ) -> Result<usize, Error> {
        let count = crate::layers_shim::count_controlled_type(&self.0, state, catalog, controller, card_type)?;
        Ok(usize::try_from(count).unwrap_or(0))
    }
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: LMatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        crate::layers_shim::public_condition_holds(&self.0, 
            state,
            catalog,
            condition,
            to_rt_match_layers(context),
            recipient,
        )
    }
    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: LMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::layers_shim::select_battlefield(self.0.layer_host(), state, catalog, predicate, to_rt_match_layers(context))
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: LMatchContext,
    ) -> bool {
        crate::layers_shim::matches(facts, predicate, to_rt_match_layers(context))
    }
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: LMatchContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> { self.0.lib_target_is_legal(state, catalog, context, requirement, target) }
    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId> {
        crate::cause(entry)
    }
    fn current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<LAdmittedInstruction<'a>>, Error> { self.0.lib_current_instruction(catalog, entry) }
    fn operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> { self.0.lib_operation_at(catalog, entry, path) }
    fn enter_branch(
        &self,
        operation: &Operation,
        current: &InstructionPath,
        branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error> { self.0.lib_enter_branch(operation, current, branch) }
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<LEffectProgress, Error> { self.0.lib_execute_v4_path(state, catalog, entry, path) }
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> { self.0.lib_resolution_ability(catalog, entry) }
    fn bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef> { self.0.lib_bindings_live_battlefield_source(state, entry) }
    fn bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> { self.0.lib_bindings_current_bound_target(state, entry, slot) }
    fn bindings_declared_player_target(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<SeatId, Error> { self.0.lib_bindings_declared_player_target(catalog, entry, slot, requirement) }
    fn bindings_legal_player_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<Option<SeatId>, Error> { self.0.lib_bindings_legal_player_target(state, catalog, entry, slot, requirement) }
    fn bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error> { self.0.lib_bindings_paid_announced_x(state, catalog, entry) }
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> { self.0.lib_bindings_source_facts(state, catalog, entry) }
    fn bindings_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &RecipientRef,
        msg: &'static str,
    ) -> Result<Vec<SeatId>, Error> { self.0.lib_bindings_bind_players(state, catalog, entry, players, msg) }
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        msg: &'static str,
    ) -> Result<DamageSource, Error> { self.0.lib_batch_damage_source_or(state, catalog, entry, msg) }
    fn amounts_current_turn_events<'a>(&self, state: &'a State) -> Result<Vec<&'a Event>, Error> { self.0.lib_amounts_current_turn_events(state) }
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> { self.0.lib_amounts_magnitude(state, catalog, entry, expr) }
    fn amounts_magnitude_with_subject_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error> { self.0.lib_amounts_magnitude_with_subject_value(state, catalog, entry, expr, subject_value) }
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> { self.0.lib_amounts_magnitude_with_source_counter_lki(state, catalog, entry, expr) }
    fn amounts_read_turn_history(
        &self,
        state: &State,
        seat: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i64>, Error> { self.0.lib_amounts_read_turn_history(state, seat, metric) }
    fn normalized_prepare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<LPreparedCanonicalEffect>, Error> { self.0.lib_normalized_prepare(state, catalog, entry, path) }
    fn tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
    ) -> Result<bool, Error> { self.0.lib_tokens_create(state, catalog, entry, token, controller, count, tapped) }
    fn tokens_create_with_flags(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
        attacking: bool,
        exile_at_eoc: Option<bool>,
        sac_at_eoc: bool,
    ) -> Result<bool, Error> { self.0.lib_tokens_create_with_flags(state, catalog, entry, token, controller, count, tapped, attacking, exile_at_eoc, sac_at_eoc) }
    fn tokens_create_one_definition_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        assigned: &[(SeatId, u32)],
    ) -> Result<bool, Error> { self.0.lib_tokens_create_one_definition_batch(state, catalog, entry, token, assigned) }
    fn modifiers_modify_all_matching_permanents_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
        modifier: &Modifier,
    ) -> Result<(), Error> { self.0.lib_modifiers_modify_all_matching_permanents_until_end_of_turn(state, catalog, entry, predicate, modifier) }
    fn zone_results_departure_demands(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, LDepartureDemand>, Error> { self.0.lib_zone_results_departure_demands(catalog, entry, path) }
    fn counter_placement_entered_creature_draw_committed(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> bool { self.0.lib_counter_placement_entered_creature_draw_committed(state, entry) }
    fn linked_exile_committed_subtype_draw(
        &self,
        state: &State,
        entry: &StackEntry,
        subtypes: &[String],
    ) -> Result<bool, Error> { self.0.lib_linked_exile_committed_subtype_draw(state, entry, subtypes) }
    fn linked_exile_copied_subtype_return(&self, catalog: &Catalog, entry: &StackEntry) -> bool { self.0.lib_linked_exile_copied_subtype_return(catalog, entry) }
    fn creature_modifiers_toxic_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> { self.0.lib_creature_modifiers_toxic_target(state, catalog, entry) }
    fn source_death_counter_amount(
        &self,
        state: &State,
        entry: &StackEntry,
        counter: CounterKind,
    ) -> Result<u32, Error> { self.0.lib_source_death_counter_amount(state, entry, counter) }
    fn entrant_power_subject(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> { self.0.lib_entrant_power_subject(state, entry) }
    fn entry_stats(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(i32, i32), Error> { self.0.lib_entry_stats(state, catalog, object) }
    fn private_selection_hand_redraw_player(
        &self,
        state: &State,
        entry: &StackEntry,
        event_player: bool,
    ) -> Result<Option<SeatId>, Error> { self.0.lib_private_selection_hand_redraw_player(state, entry, event_player) }
    fn token_die_draw_count(&self, state: &State, entry: &StackEntry) -> Result<u32, Error> { self.0.lib_token_die_draw_count(state, entry) }
    fn choose_option_hand_surplus_receipt(
        &self,
        state: &State,
        entry: &StackEntry,
        drawn: usize,
        required_opponent: Option<SeatId>,
    ) -> Result<u32, Error> { self.0.lib_choose_option_hand_surplus_receipt(state, entry, drawn, required_opponent) }
    fn venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool { self.0.lib_venture_wizard_is_room(catalog, entry) }
    fn venture_wizard_frame(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> { self.0.lib_venture_wizard_frame(state, catalog, entry) }
    fn venture_wizard_finish_draws(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<LEffectProgress, Error> { self.0.lib_venture_wizard_finish_draws(state, catalog, entry) }
    fn is_creature_subtype(&self, name: &str) -> bool {
        np_card_program::vocabulary::CREATURE_SUBTYPES
            .binary_search(&name)
            .is_ok()
    }
    fn is_known_creature_type_list(&self, name: &str) -> bool {
        np_card_program::vocabulary::CREATURE_SUBTYPES
            .binary_search(&name)
            .is_ok()
    }
    fn event_time_turn_sequence(&self, state: &State, event: EventId) -> Option<u64> {
        events::event_time(state, event).map(|t| t.turn_sequence)
    }
    fn printed_mana_value_for_face_in_zone(
        &self,
        definition: &CardDefinition,
        face: FaceState,
        zone: Zone,
    ) -> u32 {
        np_rules_layers::printed_mana_value_for_face(definition, face, zone)
    }
    fn child_cast_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<ChildQuote>, Error> { self.0.lib_child_cast_quote(state, catalog, entry, hit, origin, max_mana_value) }
    fn discover_execute_for_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        actor: SeatId,
        max_mana_value: u32,
    ) -> Result<LEffectProgress, Error> { self.0.lib_discover_execute_for_player(state, catalog, entry, path, actor, max_mana_value) }
    fn discover_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: DiscoverRequest,
        selection: &Selection,
    ) -> Result<LEffectProgress, Error> { self.0.lib_discover_resume(state, catalog, entry, request, selection) }
    fn discover_move_validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &DiscoverMove,
    ) -> Result<(), Error> {
        request.validate(self, state, catalog, entry)
    }
    fn discover_move_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: DiscoverMove,
        selection: ZoneSelection,
    ) -> Result<LEffectProgress, Error> {
        let _ = (state, catalog, entry, request, selection);
        Err(crate::invalid_state(
            "discover_move_resume expects wire Selection; use DiscoverMoveExt::resume",
        ))
    }
    fn discover_request_validate_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &DiscoverRequest,
    ) -> Result<(), Error> {
        request.validate_receipt(self, state, catalog, entry)
    }
    fn discover_declared_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &DiscoverRequest,
    ) -> Result<Vec<Offer>, Error> {
        request.declared_offers(self, state, catalog, entry)
    }
    fn discover_quote_declared(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &DiscoverRequest,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<LPaymentQuote, Error> {
        request.quote_declared(self, state, catalog, entry, offer, prefix)
    }
    fn discover_resume_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: DiscoverRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<LEffectProgress, Error> {
        request.resume_declared(self, state, catalog, entry, selection, grant)
    }
    fn library_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<LEffectProgress, Error> { self.0.lib_library_begin(state, catalog, entry, path, instruction) }
    fn library_request_validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &LibraryRequest,
    ) -> Result<(), Error> {
        request.validate(self, state, catalog, entry)
    }
    fn library_request_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &LibraryRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        request.slots(self, state, catalog, entry)
    }
    fn library_request_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: LibraryRequest,
        selection: &Selection,
        _actor: SeatId,
    ) -> Result<LEffectProgress, Error> {
        request.resume(self, state, catalog, entry, selection)?;
        Ok(LEffectProgress::Complete(LInstructionOutcome::Applied))
    }
    fn library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        _position: Option<LibraryPosition>,
        cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error> { self.0.lib_library_move_cards_with_cause(state, catalog, entry, cards, destination, _position, cause) }
    fn library_mill_enchanted_player_by_graveyard_arrivals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        _arrivals: &[ZoneArrival],
    ) -> Result<bool, Error> { self.0.lib_library_mill_enchanted_player_by_graveyard_arrivals(state, catalog, entry, _arrivals) }
    fn library_reveal_each_top_lose_mana_value_to_hand(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> { self.0.lib_library_reveal_each_top_lose_mana_value_to_hand(state, catalog, entry) }
    fn library_mill(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        player: &np_card_program::artifacts::library::MillPlayer,
        count: u16,
    ) -> Result<LEffectProgress, Error> { self.0.lib_library_mill(state, catalog, entry, path, player, count) }
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, upper)
    }
    fn retained_object_owner(&self, state: &State, id: ObjectId) -> Option<SeatId> {
        state.retained_object_owner(id)
    }
    fn retained_object_definition<'a>(&self, state: &'a State, id: ObjectId) -> Option<&'a str> {
        state.retained_object_definition(id)
    }
    fn library_objects(&self, state: &State, seat: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        state.library_objects(seat)
    }
    fn shuffle_library_for_effect_event(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        events::shuffle_library_for_effect(&self.0, state, owner, cause)
    }
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        crate::layers_shim::mana_value_of(&self.0, state, catalog, object)
    }
    fn decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error> { self.0.lib_decode_binary_choice(selection, slot, yes_option, no_option) }
    fn child_cast_declare_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
    ) -> Result<Vec<Offer>, Error> { self.0.lib_child_cast_declare_candidates(state, catalog, entry, actor, hit, origin, max_mana_value, ordinary) }
    fn child_cast_quote_declared_action(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &Action,
        prefix: &Selection,
    ) -> Result<LPaymentQuote, Error> { self.0.lib_child_cast_quote_declared_action(state, catalog, entry, hit, origin, max_mana_value, ordinary, action, prefix) }
    fn child_cast_commit_declared_action(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &Action,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> { self.0.lib_child_cast_commit_declared_action(state, catalog, entry, hit, origin, max_mana_value, ordinary, action, selection, grant) }
    fn child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error> { self.0.lib_child_cast_commit(state, catalog, entry, hit, origin, max_mana_value, selection) }
    fn grant_matches_child_action(&self, grant: &NativeDecisionReceipt, action: &Action) -> bool {
        grant.matches_child_action(action)
    }
    fn prepare_zone_would_await(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<bool, EventError> {
        Ok(matches!(
            events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)?,
            events::ZoneProgress::Awaiting(_)
        ))
    }
    fn source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> { self.0.lib_source_sacrifice_search_payload(state, catalog, entry) }
    fn reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> { self.0.lib_reflexive_operation_at(entry, path) }
    fn enqueue_reflexive_operation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<(), Error> { self.0.lib_enqueue_reflexive_operation(state, catalog, entry, operation) }
    fn bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> { self.0.lib_bindings_bound_entry_controller(state, entry) }
    fn bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        players: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> { self.0.lib_bindings_bound_player_set(state, entry, players) }
    fn bindings_bound_target_group(
        &self,
        entry: &StackEntry,
        group: u16,
    ) -> Result<Vec<Target>, Error> { self.0.lib_bindings_bound_target_group(entry, group) }
    fn bindings_target_context(&self, entry: &StackEntry) -> LMatchContext { self.0.lib_bindings_target_context(entry) }
    fn amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool { self.0.lib_amounts_contains_fraction_of_subject(expr) }
    fn private_selection_matches_land_selector(
        &self,
        definition: &CardDefinition,
        selector: Option<&LandSelector>,
    ) -> bool { self.0.lib_private_selection_matches_land_selector(definition, selector) }
    fn reveal_until_begin_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<LLibraryProgress, Error> { self.0.lib_reveal_until_begin_library(state, catalog, entry, path, instruction) }
    fn reveal_until_prefix_plan_damaged(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        damaged_player: bool,
    ) -> Result<LPrefixPlan, Error> { self.0.lib_reveal_until_prefix_plan_damaged(state, catalog, entry, damaged_player) }
    fn reveal_until_resolve_prefix_damaged(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        damaged_player: bool,
        top: bool,
    ) -> Result<LEffectProgress, Error> { self.0.lib_reveal_until_resolve_prefix_damaged(state, catalog, entry, path, damaged_player, top) }
    fn reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        cards: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error> { self.0.lib_reveal_until_decode_remainder_order(slot, selection, cards) }
    fn state_begin_scry_knowledge(
        &self,
        state: &mut State,
        actor: SeatId,
        count: usize,
        cards: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.begin_scry_knowledge(actor, count, cards)
    }
    fn state_validate_library_selection(
        &self,
        state: &State,
        owner: SeatId,
        observed: &[ObjectRef],
        chosen: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.validate_library_selection(owner, observed, chosen)
    }
    fn receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error> { self.0.lib_receipt_seal_effect_objects(receipt, state, entry, path, objects) }
    fn replies_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> { self.0.lib_replies_decode_search_cards(selection, candidates, min, max) }
    fn state_record_library_knowledge(
        &self,
        state: &mut State,
        viewer: SeatId,
        owner: SeatId,
        cards: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.record_library_knowledge(viewer, owner, cards)
    }
    fn state_library_known_to(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.library_known_to(actor, object)
    }
    fn state_grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        b1: bool,
        b2: bool,
        b3: bool,
        b4: bool,
        b5: bool,
        b6: bool,
    ) -> Result<(), StateError> {
        state
            .grant_resolution_graveyard_cast(actor, object, b1, b2, b3, b4, b5, b6)
            .map(|_| ())
    }
    fn state_set_face_down(
        &self,
        state: &mut State,
        object: ObjectRef,
        face_down: bool,
    ) -> Result<(), StateError> {
        state.object_mut(object)?.face_down = face_down;
        Ok(())
    }
    fn state_attacked_opponents(&self, state: &State, actor: SeatId) -> Vec<SeatId> {
        events::combat_declared_attacked_players(state)
            .into_iter()
            .flatten()
            .filter(|&s| s != actor)
            .collect()
    }
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: LMatchContext,
    ) -> bool {
        crate::layers_shim::matches_with_state(self.0.layer_host(), state, catalog, card, facts, predicate, to_rt_match_layers(context))
    }
    fn explorer_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(SeatId, bool, bool), Error> {
        events::explorer_facts(&self.0, state, catalog, object).map_err(Into::into)
    }
    fn replies_decode_scry_partition(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
    ) -> Result<LScryPartition, Error> { self.0.lib_replies_decode_scry_partition(selection, candidates) }
    fn zone_details_committed_owner(&self, details: &ZoneDetails) -> Option<SeatId> {
        details.committed_owner()
    }
    fn prepare_resolved_counters_legs(
        &self,
        state: &State,
        _catalog: &Catalog,
        legs: &[LResolvedCounterLeg],
        actor: SeatId,
    ) -> Result<LCounterDraft, EventError> {
        let rt_legs: Vec<events::ResolvedCounterLeg> = legs
            .iter()
            .map(|l| events::ResolvedCounterLeg {
                object: l.object,
                counter: l.counter,
                direction: match l.direction {
                    LCounterDirection::Place => events::CounterDirection::Place,
                    LCounterDirection::Remove => events::CounterDirection::Remove,
                    LCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
                },
                amount: l.amount,
                cause: l.cause,
            })
            .collect();
        events::prepare_resolved_counters_with_actor(state, rt_legs, Some(actor))
            .map(|p| LCounterDraft(Arc::new(p)))
    }
}
