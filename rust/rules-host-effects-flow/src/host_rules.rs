#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

//! Zero-sized [`EffectsRulesHost`] implementation forwarding `np-rules-effects-rules`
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
use crate::events_shim as events;

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::{
    CastPermissionGrant, DelayedFixedObjectAction, OptionalPaymentCost,
    ReanimateDelayedDeparture,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{
    CounterKind, ManaBundle, ManaRetention, ObjectPredicate, RecipientRef, TargetRequirement,
};
use np_card_program::layer_spec::Modifier;
use np_rules_effects_rules::host::{
    ActiveAbilities as RActiveAbilities, AttachmentLink as RAttachmentLink,
    ChildRequest as RChildRequest, CounterAmountUpdate as RCounterAmountUpdate,
    CounterDirection as RCounterDirection, CounterReceipt as RCounterReceipt,
    EffectsRulesHost, MatchContext as RMatchContext, ReadStage as RReadStage,
    ResolutionManaRequest as RResolutionManaRequest,
    ResolutionPaymentAnswer as RResolutionPaymentAnswer,
    ResolvedCounterLeg as RResolvedCounterLeg,
};
use np_rules_effects_rules::{
    EffectDecision as REffectDecision, EffectProgress as REffectProgress,
    InstructionOutcome as RInstructionOutcome,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::declaration_rules::DeclarationRestriction;
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTriggerId};
use np_rules_state_data::effects::dungeon::{DungeonId, DungeonRoomRef};
use np_rules_state_data::effects::optional_payment::OptionalPaymentRequest;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::{
    DamageSource, Event, EventError, EventId, EventKind, LibraryActionKind, PaidDepartureKind,
    Trigger, TriggerContext, TriggerSpec, ZoneArrival, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ExileLink, ExileLinkLifetime, FaceState, FixtureCard, ManaPool, ObjectKind, ObjectRef,
    SeatId, StackId, State, StateError, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, Selection, Target, Viewer};



use crate::{EffectsFlowAdapter, EffectsFlowCallbacks};











fn to_rt_match_layers(ctx: RMatchContext) -> crate::layers_shim::MatchContext {
    crate::layers_shim::MatchContext { controller: ctx.controller, source: ctx.source }
}

impl<C: EffectsFlowCallbacks> EffectsRulesHost for EffectsFlowAdapter<C> {
    fn commit_resolved_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        legs: Vec<RResolvedCounterLeg>,
    ) -> Result<Vec<RCounterReceipt>, Error> {
        let rt_legs: Vec<events::ResolvedCounterLeg> = legs
            .into_iter()
            .map(|l| events::ResolvedCounterLeg {
                object: l.object,
                counter: l.counter,
                direction: match l.direction {
                    RCounterDirection::Place => events::CounterDirection::Place,
                    RCounterDirection::Remove => events::CounterDirection::Remove,
                },
                amount: l.amount,
                cause: l.cause,
            })
            .collect();
        let prepared = events::prepare_resolved_counters(state, rt_legs)?;
        let receipts = events::commit_counters_with_catalog(&self.0, state, catalog, prepared)?;
        Ok(receipts
            .into_iter()
            .map(|r| RCounterReceipt {
                event: r.event,
                update: RCounterAmountUpdate {
                    object: r.update.object,
                    counter: r.update.counter,
                    direction: if r.update.after < r.update.before {
                        RCounterDirection::Remove
                    } else {
                        RCounterDirection::Place
                    },
                    before: r.update.before,
                    after: r.update.after,
                },
            })
            .collect())
    }
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::layers_shim::current_characteristics(&self.0, state, catalog, object)
    }
    fn printed_mana_value(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        let Ok(card) = state.object(object) else {
            return Ok(None);
        };
        Ok(catalog
            .card(&card.definition)
            .map(|def| np_rules_layers::printed_mana_value_for_face(def, card.face_state, card.zone)))
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: RMatchContext,
    ) -> bool {
        crate::layers_shim::matches(facts, predicate, to_rt_match_layers(context))
    }
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: RMatchContext,
    ) -> bool {
        crate::layers_shim::matches_with_state(self.0.layer_host(), state, catalog, card, facts, predicate, to_rt_match_layers(context))
    }
    fn layers_select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: RMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::layers_shim::select_battlefield(self.0.layer_host(), state, catalog, predicate, to_rt_match_layers(context))
    }
    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        definition: &np_card_program::artifacts::CardDefinition,
        ability_id: &str,
    ) -> bool {
        crate::layers_shim::component_ability_active(&self.0, state, card, definition, ability_id)
    }
    fn active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<RActiveAbilities<'a>>, Error> {
        self.0.rules_active_source_abilities(state, catalog, object)
    }
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: RMatchContext,
        _amount: Option<i32>,
    ) -> Result<bool, Error> {
        crate::layers_shim::public_condition_holds(&self.0, state, catalog, condition, to_rt_match_layers(context), None)
    }
    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: RMatchContext,
        stage: RReadStage,
    ) -> Result<Option<i32>, Error> {
        let rt_stage = match stage {
            RReadStage::Printed | RReadStage::Base => {
                return Err(Error::unsupported(
                    "layers.read_stage",
                    "ReadStage",
                    "Printed/Base ReadStage variants are not supported",
                ));
            }
            RReadStage::Complete => crate::layers_shim::ReadStage::Complete,
        };
        crate::layers_shim::read_quantity(&self.0, state, catalog, quantity, to_rt_match_layers(context), rt_stage)
    }
    fn grant_throne_hexproof(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        player: SeatId,
    ) -> Result<(), Error> {
        crate::layers_shim::grant_throne_hexproof(&self.0, state, catalog, target, player)
    }
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event> {
        events::event_at(state, event)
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
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn tail(&self, state: &State) -> EventId {
        events::tail(state)
    }
    fn publish_transformation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        before: CharacteristicFacts,
        from_face: FaceState,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::publish_transformation(&self.0, state, catalog, before, from_face, cause)
    }
    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        actor: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<(), EventError> {
        events::validate_selected_tap_payment(state, event, object, actor, ability, slot, occurrence)
    }
    fn schedule_trigger(
        &self,
        state: &mut State,
        catalog: &Catalog,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Result<DelayedTriggerId, EventError> {
        events::schedule_trigger(&self.0, state, catalog, clock, spec, cause)
    }
    fn bind_encoded_cipher(
        &self,
        state: &mut State,
        creature: ObjectRef,
        actor: SeatId,
        choice: EventId,
        arrival: &ZoneArrival,
    ) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_encoded_cipher(
            state, creature, actor, choice, arrival,
        )
    }
    fn valid_cipher_custody(
        &self,
        state: &State,
        link: ExileLink,
        choice: EventId,
    ) -> bool {
        state.valid_cipher_custody(link, choice)
    }
    fn create_cipher_copy(
        &self,
        state: &mut State,
        actor: SeatId,
        original: ObjectRef,
    ) -> Result<ObjectRef, StateError> {
        state.create_cipher_copy(actor, original)
    }
    fn transform_cohort(
        &self,
        state: &mut State,
        catalog: &Catalog,
        members: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.transform_cohort(self.0.state_host(), catalog, members)
    }
    fn install_transformed_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        state.install_transformed_entry(catalog, occurrence)
    }
    fn has_waiting_trigger_from(&self, state: &State, source: ObjectRef) -> bool {
        events::has_waiting_trigger_from(state, source)
    }
    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError> {
        events::validate_trigger_receipt(&self.0, state, catalog, trigger)
    }
    fn waiting_triggers_for_source(&self, state: &State, source: ObjectRef) -> Vec<Trigger> {
        events::waiting_triggers_for_source(state, source)
    }
    fn move_object_outside(&self, state: &mut State, object: ObjectRef) -> Result<(), StateError> {
        state.move_object(self.0.state_host(), object, Zone::Outside, None).map(|_| ())
    }
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        events::publish_library_result(&self.0, 
            state,
            catalog,
            events::CommittedLibraryAction {
                actor,
                library_owner: owner,
                kind: action,
                cause,
            },
        )
    }
    fn optional_payment_is_payable(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error> { self.0.rules_optional_payment_is_payable(state, catalog, entry, cost) }
    fn optional_payment_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error> { self.0.rules_optional_payment_slots(state, catalog, entry, request, cost) }
    fn optional_payment_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<bool, Error> { self.0.rules_optional_payment_commit(state, catalog, entry, request, cost, actor, selection) }
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        bundle: [u32; 6],
    ) -> Result<(), Error> {
        events::produce_fixed_effect_mana(&self.0, 
            state,
            catalog,
            entry,
            seat,
            ManaBundle::from(bundle),
            ManaRetention::EndOfStep,
            None,
        )
        .map(|_| ())
        .map_err(Into::into)
    }
    fn dungeon_announcement(
        &self,
        state: &State,
        stack: StackId,
    ) -> Option<(EventId, EventId, SeatId, bool)> { self.0.rules_dungeon_announcement(state, stack) }
    fn owner_draw_object(
        &self,
        state: &State,
        owner: SeatId,
        event: EventId,
    ) -> Option<(ObjectRef, String, Option<EventId>)> {
        let actual = events::owner_draw_occurrence(state, &Viewer::Seat(owner), event)?;
        let cause = match actual.reason {
            events::DrawReason::Occurrence(c) => c,
            events::DrawReason::Opening(_) => None,
        };
        Some((actual.object, actual.definition, cause))
    }
    fn pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger> { self.0.rules_pending_trigger_frames(state) }
    fn insert_dungeon_card(
        &self,
        state: &mut State,
        definition: &str,
        owner: SeatId,
    ) -> Result<ObjectRef, StateError> {
        state.insert_card(
            FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone: Zone::Command,
                commander: false,
                tapped: false,
            },
            ObjectKind::Card,
        )
    }
    fn enqueue_discovery_with_multipliers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: EventId,
        spec: TriggerSpec,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        multipliable: bool,
    ) -> Result<(), EventError> {
        events::enqueue_discovery_with_multipliers(&self.0, 
            state,
            catalog,
            cause,
            spec,
            context,
            source_damage,
            multipliable,
        )
    }
    fn publish_dungeon_completion_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        completed: EventId,
    ) -> Result<(), EventError> {
        events::publish_dungeon_completion_observers(&self.0, state, catalog, completed)
    }
    fn validate_room_cause(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        arrival: Option<EventId>,
        owner: SeatId,
    ) -> Result<(), EventError> {
        events::validate_room_cause(&self.0, state, catalog, cause, arrival, owner)
    }
    fn is_initiative_program(
        &self,
        catalog: &Catalog,
        card: &str,
        ability: Option<&str>,
    ) -> bool {
        events::is_program(catalog, card, ability)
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
        events::publish_effect_discard(&self.0, state, catalog, actor, owner, arrivals, cause)
    }
    fn commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Vec<EventId>, Error> {
        events::commit_ordinary_taps(&self.0, state, catalog, objects, tapped, cause).map_err(Into::into)
    }
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        amount: u32,
    ) -> Result<REffectProgress, Error> { self.0.rules_draws_start(state, catalog, entry, actor, amount) }
    fn draw_and_publish(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error> {
        let draft = match events::prepare_draw_one(&self.0, state, catalog, seat, None)? {
            events::DrawProgress::Prohibited => return Ok(false),
            events::DrawProgress::Empty => None,
            events::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) => {
                match events::prepare_zone_with_options(&self.0, state, catalog, draft.proposals, draft.options)? {
                    events::ZoneProgress::Complete(z_draft) => Some(z_draft),
                    events::ZoneProgress::Awaiting(_) => {
                        return Err(crate::invalid_state(
                            "draw requires a pending replacement choice",
                        ));
                    }
                }
            }
            events::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Awaiting(_)) => {
                return Err(crate::invalid_state(
                    "draw requires a pending replacement choice",
                ));
            }
        };
        Ok(matches!(
            events::commit_draw_one(&self.0, state, catalog, seat, events::DrawMode::DuringPlay, draft)?,
            events::DrawResult::Drawn { .. }
        ))
    }
    fn transform_object(
        &self,
        state: &mut State,
        catalog: &Catalog,
        permanent: ObjectRef,
    ) -> Result<FaceState, Error> {
        state.transform_object(self.0.state_host(), catalog, permanent).map_err(Into::into)
    }
    fn publish_day_night_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), Error> {
        events::publish_day_night_observers(&self.0, state, catalog, event).map_err(Into::into)
    }
    fn set_battle_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        battle: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError> {
        state.set_battle_protector(catalog, battle, protector)
    }
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_card_exile_links(
            state, source, lifetime, arrivals,
        )
    }
    fn exile_object_for_linked_effect(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        cause: Option<EventId>,
    ) -> Result<Option<Vec<ZoneArrival>>, Error> {
        let draft = match events::prepare_zone_with_options(&self.0, 
            state,
            catalog,
            vec![proposal],
            ZoneOptions {
                cause,
                ..ZoneOptions::default()
            },
        )? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => return Ok(None),
        };
        Ok(Some(events::commit_zone_change(&self.0, state, catalog, draft)?))
    }
    fn scry_candidates(
        &self,
        state: &State,
        actor: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        state.scry_candidates(actor, count).map_err(Into::into)
    }
    fn encoded_cipher_copy_source(
        &self,
        state: &State,
        link: ExileLink,
        damage: EventId,
        actor: SeatId,
    ) -> Option<ObjectRef> {
        state.encoded_cipher_copy_source(link, damage, actor)
    }
    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a SyntheticTokenForm> {
        state.synthetic_token_form(object)
    }
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<REffectProgress, Error> { self.0.rules_start_zone_change(state, catalog, entry, proposals, options) }
    fn place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<REffectProgress, Error> { self.0.rules_place_counters(state, catalog, entry, target, counter, amount) }
    fn child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
    ) -> Result<Option<Offer>, Error> { self.0.rules_child_cast_declare(state, catalog, entry, request) }
    fn child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> { self.0.rules_child_cast_cast_declared(state, catalog, entry, request, selection, grant) }
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<REffectProgress, Error> { self.0.rules_execute_v4_path(state, catalog, entry, path) }
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        objects: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, Error> {
        events::publish_selected_library_reveal(state, owner, objects, cause).map_err(Into::into)
    }
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<(), Error> {
        events::shuffle_library_for_effect(&self.0, state, owner, cause)
            .map(|_| ())
            .map(|_| ())
            .map_err(Into::into)
    }
    fn commit_zone_change_proposals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = match events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => {
                return Err(crate::invalid_state(
                    "zone change requires a pending replacement choice",
                ));
            }
        };
        events::commit_zone_change(&self.0, state, catalog, draft).map_err(Into::into)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
        demanded: Vec<ObjectRef>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = match events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => {
                return Err(crate::invalid_state(
                    "zone change requires a pending replacement choice",
                ));
            }
        };
        let demands = demanded
            .into_iter()
            .map(|object| (object, events::DepartureDemand::default()))
            .collect();
        events::commit_zone_change_with_demands(&self.0, state, catalog, draft, demands).map_err(Into::into)
    }
    fn allows_permanent_counter_placement(
        &self,
        state: &State,
        catalog: &Catalog,
        facts: &CharacteristicFacts,
        counter: CounterKind,
    ) -> Result<bool, Error> { self.0.rules_allows_permanent_counter_placement(state, catalog, facts, counter) }
    fn is_life_gain_prohibited(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error> {
        events::is_life_gain_prohibited(&self.0, state, catalog, seat).map_err(Into::into)
    }
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<(), Error> {
        events::apply_life_batch(&self.0, 
            state,
            catalog,
            events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed { seat, amount },
                source: None,
                cause,
            },
        )
        .map_err(Into::into)
    }
    fn apply_life_loss(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<(), Error> {
        events::lose_life(&self.0, state, catalog, seat, amount, None, cause)
            .map(|_| ())
            .map(|_| ())
            .map_err(Into::into)
    }
    fn layers_add_eot_modifier(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        granted: Vec<GrantedAbility>,
    ) -> Result<(), Error> {
        crate::layers_shim::add_until_end_of_turn_set(&self.0, 
            state,
            catalog,
            objects,
            Modifier {
                granted_abilities: granted,
                ..Modifier::default()
            },
        )
    }
    fn layers_active_granted_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<Vec<GrantedAbility>, Error> {
        let read = crate::layers_shim::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        crate::layers_shim::active_granted_abilities(&read, source)
    }
    fn commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &RResolutionManaRequest,
        selection: &Selection,
    ) -> Result<RResolutionPaymentAnswer, Error> { self.0.rules_commit_resolution_mana(state, catalog, request, selection) }
    fn publish_resolution_mana_paid(
        &self,
        state: &mut State,
        _catalog: &Catalog,
        stack: StackId,
        payer: SeatId,
        spent: ManaPool,
        cause: Option<EventId>,
        target_spell: Option<StackId>,
    ) -> Result<(), Error> {
        events::publish_resolution_mana_paid(state, stack, payer, spent, cause, target_spell)
            .map(|_| ())
            .map(|_| ())
            .map_err(Into::into)
    }
    fn historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        parent: &Event,
        announcement: EventId,
        selected: &[Target],
        expected: &[Target],
    ) -> bool { self.0.rules_historical_spell_targets_match(catalog, state, parent, announcement, selected, expected) }
    fn restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool { self.0.rules_restored_target_matches(catalog, state, entry, expected) }
    fn apnap_order(&self, state: &State) -> Vec<SeatId> { self.0.rules_apnap_order(state) }
    fn original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Option<EventId> { self.0.rules_original_source_transform_cause(state, entry) }
    fn paid_or_inherited_gift(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> { self.0.rules_paid_or_inherited_gift(state, catalog, entry) }
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        requirement: &TargetRequirement,
        target: &Target,
        context: RMatchContext,
    ) -> Result<bool, Error> { self.0.rules_target_is_legal(state, catalog, requirement, target, context) }
    fn uses_native_prepayment_placement(&self, state: &State) -> bool { self.0.rules_uses_native_prepayment_placement(state) }
    fn declaration_restrictions(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Vec<DeclarationRestriction> {
        let read = crate::layers_shim::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let mut out = Vec::new();
        for card in state.battlefield() {
            if let Ok(Some(facts)) = read.current(card.reference()) {
                out.extend(facts.declaration_rules);
            }
        }
        out
    }
    fn scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
    ) -> Result<bool, Error> { self.0.rules_scheduler_counter_stack(catalog, state, entry, target) }
    fn counter_payment_decline(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
        exile: bool,
        record_snapshot: bool,
    ) -> Result<bool, Error> { self.0.rules_counter_payment_decline(catalog, state, entry, target, exile, record_snapshot) }
}

use np_rules_effects_permissions::host::{
    ActiveAbilities as PActiveAbilities, AttachmentLink as PAttachmentLink,
    ChildRequest as PChildRequest, EffectsPermissionsHost, MatchContext as PMatchContext,
};
use np_rules_effects_permissions::{
    EffectDecision as PEffectDecision, EffectProgress as PEffectProgress,
    InstructionOutcome as PInstructionOutcome,
};

fn to_rt_match_layers_p(ctx: PMatchContext) -> crate::layers_shim::MatchContext {
    crate::layers_shim::MatchContext { controller: ctx.controller, source: ctx.source }
}

fn p_to_r_child_request(req: PChildRequest) -> RChildRequest {
    RChildRequest {
        source: req.source,
        origin: req.origin,
        limit: req.limit,
        authority: req.authority,
    }
}

fn r_to_p_effect_progress(p: REffectProgress) -> PEffectProgress {
    let map_o = |o: RInstructionOutcome| match o {
        RInstructionOutcome::ControllerLoses => PInstructionOutcome::ControllerLoses,
        RInstructionOutcome::Applied => PInstructionOutcome::Applied,
        RInstructionOutcome::Skipped => PInstructionOutcome::Skipped,
        RInstructionOutcome::Exhausted => PInstructionOutcome::Exhausted,
    };
    match p {
        REffectProgress::Complete(o) => PEffectProgress::Complete(map_o(o)),
        REffectProgress::CompleteWithReceipt { outcome, receipt } => {
            PEffectProgress::CompleteWithReceipt { outcome: map_o(outcome), receipt }
        }
        REffectProgress::Pending(d) => PEffectProgress::Pending(PEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

impl<C: EffectsFlowCallbacks> EffectsPermissionsHost for EffectsFlowAdapter<C> {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::layers_shim::current_characteristics(&self.0, state, catalog, object)
    }
    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        definition: &np_card_program::artifacts::CardDefinition,
        ability_id: &str,
    ) -> bool {
        crate::layers_shim::component_ability_active(&self.0, state, card, definition, ability_id)
    }
    fn active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<PActiveAbilities<'a>>, Error> {
        Ok(self.0.rules_active_source_abilities(state, catalog, object)?.map(|a| PActiveAbilities {
            registry_owner: a.registry_owner,
            programs: a.programs,
        }))
    }
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: PMatchContext,
        _amount: Option<i32>,
    ) -> Result<bool, Error> {
        crate::layers_shim::public_condition_holds(&self.0, state, catalog, condition, to_rt_match_layers_p(context), None)
    }
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<PAttachmentLink>, Error> {
        Ok(events::attachments_current_object_attachment(state, source)?.map(|link| PAttachmentLink {
            source: link.source,
            recipient: link.recipient,
            timestamp: link.timestamp,
            effect: link.effect,
        }))
    }
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event> {
        events::event_at(state, event)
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
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn is_current_turn_discard_arrival(
        &self,
        state: &State,
        actor: SeatId,
        object: ObjectRef,
    ) -> bool {
        events::is_current_turn_discard_arrival(state, actor, object)
    }
    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        actor: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<(), EventError> {
        events::validate_selected_tap_payment(state, event, object, actor, ability, slot, occurrence)
    }
    fn execute_grant_cast_permission(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &CastPermissionGrant,
    ) -> Result<PEffectProgress, Error> {
        self.0.rules_execute_grant_cast_permission(state, catalog, entry, grant).map(r_to_p_effect_progress)
    }
    fn schedule_registered_trigger(
        &self,
        state: &mut State,
        catalog: &Catalog,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        repetition: DelayRepetition,
        expires_turn: Option<u64>,
        referred: Vec<ObjectRef>,
    ) -> Result<DelayedTriggerId, EventError> {
        events::schedule_registered_trigger(&self.0, 
            state,
            catalog,
            clock,
            spec,
            cause,
            events::DelayedRegistration {
                repetition,
                expires_turn,
                referred,
            },
        )
    }
    fn commit_effect_phase_out(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        objects: &[ObjectRef],
        phase_return: PhaseReturn,
    ) -> Result<bool, Error> {
        Ok(events::commit_effect_phase_out(&self.0, state, catalog, entry, objects, phase_return)?.is_some())
    }
    fn destroy_permanent_for_delay(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        regeneration: bool,
    ) -> Result<bool, Error> {
        let proposal = events::DestructionProposal {
            subject: object,
            cause: events::DestructionCause::Effect {
                event: crate::cause(entry),
            },
            regeneration: if regeneration {
                np_card_program::artifacts::recipient::RegenerationPolicy::Allowed
            } else {
                np_card_program::artifacts::recipient::RegenerationPolicy::Prohibited
            },
        };
        let draft = match events::prepare_destruction_progress(&self.0, 
            state,
            catalog,
            vec![proposal],
            Vec::new(),
        )
        .map_err(|error| crate::effect_error(entry, error))?
        {
            events::DestructionProgress::Complete(draft) => draft,
            events::DestructionProgress::Awaiting(_) => {
                return Err(Error::new(
                    np_rules_state_data::wire::ErrorCode::UnsupportedCapability,
                    "delayed referred-object destroy replacement selection requires continuation support",
                ));
            }
        };
        let outcome = events::commit_destructions(&self.0, state, catalog, draft)
            .map_err(|error| crate::effect_error(entry, error))?;
        Ok(outcome
            .arrivals
            .iter()
            .any(|arrival| arrival.previous == object))
    }
    fn register_departure(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        arrival: &ZoneArrival,
        departure: ReanimateDelayedDeparture,
    ) -> Result<(), EventError> {
        events::register_departure(&self.0, state, catalog, entry, path, arrival, departure)
    }
    fn bound_departure(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        action: DelayedFixedObjectAction,
    ) -> Result<ObjectRef, EventError> {
        events::bound_departure(&self.0, state, catalog, entry, action)
    }
    fn has_spell_cast_lock_this_turn(&self, state: &State, actor: SeatId) -> bool {
        state.has_spell_cast_lock_this_turn(actor)
    }
    fn grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        face_down: bool,
    ) -> Result<(), Error> {
        state
            .grant_resolution_graveyard_cast(
                actor,
                object,
                without_mana_cost,
                any_mana_type,
                exile_on_stack_departure,
                lock_further_spells_this_turn,
                allow_land_play,
                face_down,
            )
            .map(|_| ())
            .map_err(Into::into)
    }
    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a SyntheticTokenForm> {
        state.synthetic_token_form(object)
    }
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<PEffectProgress, Error> {
        self.0.rules_start_zone_change(state, catalog, entry, proposals, options).map(r_to_p_effect_progress)
    }
    fn child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: PChildRequest,
    ) -> Result<Option<Offer>, Error> {
        self.0.rules_child_cast_declare(state, catalog, entry, p_to_r_child_request(request))
    }
    fn child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: PChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> {
        self.0.rules_child_cast_cast_declared(state, catalog, entry, p_to_r_child_request(request), selection, grant)
    }
    fn validate_paid_selected_departure(
        &self,
        state: &State,
        object: ObjectRef,
        event: EventId,
        actor: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<(), EventError> {
        events::paid_selected_departure(state, object, event, actor, ability, slot, occurrence, kind)
            .map(|_| ())
    }
    fn commit_zone_change_proposals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = match events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => {
                return Err(crate::invalid_state(
                    "zone change requires a pending replacement choice",
                ));
            }
        };
        events::commit_zone_change(&self.0, state, catalog, draft).map_err(Into::into)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
        demanded: Vec<ObjectRef>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = match events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => {
                return Err(crate::invalid_state(
                    "zone change requires a pending replacement choice",
                ));
            }
        };
        let demands = demanded
            .into_iter()
            .map(|object| (object, events::DepartureDemand::default()))
            .collect();
        events::commit_zone_change_with_demands(&self.0, state, catalog, draft, demands).map_err(Into::into)
    }
}

fn p_to_r_effect_progress(p: PEffectProgress) -> REffectProgress {
    let map_o = |o: PInstructionOutcome| match o {
        PInstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
        PInstructionOutcome::Applied => RInstructionOutcome::Applied,
        PInstructionOutcome::Skipped => RInstructionOutcome::Skipped,
        PInstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
    };
    match p {
        PEffectProgress::Complete(o) => REffectProgress::Complete(map_o(o)),
        PEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            REffectProgress::CompleteWithReceipt { outcome: map_o(outcome), receipt }
        }
        PEffectProgress::Pending(d) => REffectProgress::Pending(REffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

struct FlowCastPermissionGrantHost<'a, C, FDef, FFlash> {
    callbacks: &'a C,
    declared_attack_defending_player: FDef,
    publish_graveyard_flashback: FFlash,
}

impl<C, FDef, FFlash> np_rules_effects_permissions::cast_permissions_grant::CastPermissionGrantHost
    for FlowCastPermissionGrantHost<'_, C, FDef, FFlash>
where
    C: EffectsFlowCallbacks,
    FDef: Fn(&State, &StackEntry) -> Result<Option<SeatId>, Error>,
    FFlash: Fn(&mut State, &Catalog, &StackEntry, Option<ObjectRef>) -> Result<bool, Error>,
{
    fn current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> {
        self.callbacks.disp_bindings_current_bound_target(state, entry, slot)
    }
    fn declared_attack_defending_player(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        (self.declared_attack_defending_player)(state, entry)
    }
    fn bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &np_card_program::artifacts::RecipientRef,
    ) -> Result<Option<SeatId>, Error> {
        self.callbacks.disp_batch_bound_player(state, catalog, entry, recipient)
    }
    fn engage_creature_cast_lock_this_turn(&self, state: &mut State, actor: SeatId) {
        state.engage_creature_cast_lock_this_turn(actor);
    }
    fn engage_spell_cast_lock_this_turn(&self, state: &mut State, actor: SeatId) {
        state.engage_spell_cast_lock_this_turn(actor);
    }
    fn engage_noncreature_cast_lock_this_turn(&self, state: &mut State, actor: SeatId) {
        state.engage_noncreature_cast_lock_this_turn(actor);
    }
    fn grant_temporary_cast_timing(
        &self,
        state: &mut State,
        actor: SeatId,
        scope: np_card_program::artifacts::instruction::TemporaryCastTimingScope,
        chosen_subtype: Option<String>,
        until_controller_next_turn: bool,
    ) -> Result<(), Error> {
        state
            .grant_temporary_cast_timing(actor, scope, chosen_subtype, until_controller_next_turn)
            .map_err(Into::into)
    }
    fn grant_graveyard_play_with_exile(
        &self,
        state: &mut State,
        actor: SeatId,
    ) -> Result<(), Error> {
        state.grant_graveyard_play_with_exile(actor).map_err(Into::into)
    }
    fn grant_graveyard_cast_with_exile(
        &self,
        state: &mut State,
        actor: SeatId,
    ) -> Result<(), Error> {
        state.grant_graveyard_cast_with_exile(actor).map_err(Into::into)
    }
    fn grant_current_legendary_graveyard_cards(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error> {
        state
            .grant_current_legendary_graveyard_cards(catalog, actor)
            .map_err(Into::into)
    }
    fn grant_one_owned_graveyard_creature_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error> {
        state
            .grant_one_owned_graveyard_creature_cast(actor, source)
            .map_err(Into::into)
    }
    fn publish_graveyard_flashback(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        chosen: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        (self.publish_graveyard_flashback)(state, catalog, entry, chosen)
    }
    fn grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        without_mana_cost: bool,
        any_mana_type: bool,
        exile_on_stack_departure: bool,
        lock_further_spells_this_turn: bool,
        allow_land_play: bool,
        obey_timing_rules: bool,
    ) -> Result<(), Error> {
        state
            .grant_resolution_graveyard_cast(
                actor,
                object,
                without_mana_cost,
                any_mana_type,
                exile_on_stack_departure,
                lock_further_spells_this_turn,
                allow_land_play,
                obey_timing_rules,
            )
            .map(|_| ())
            .map_err(Into::into)
    }
    fn grant_library_top_life_play_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error> {
        state
            .grant_library_top_life_play_turn(actor, source)
            .map_err(Into::into)
    }
    fn grant_linked_exile_creature_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error> {
        state
            .grant_linked_exile_creature_cast(actor, source)
            .map_err(Into::into)
    }
}

/// Execute `Operation::GrantCastPermission` via `np-rules-effects-permissions`,
/// fulfilling all `np_rules_state` mutations directly inside `np-rules-host-effects-flow`.
pub fn execute_grant_cast_permission<C, FDef, FFlash>(
    callbacks: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    grant: &CastPermissionGrant,
    declared_attack_defending_player: FDef,
    publish_graveyard_flashback: FFlash,
) -> Result<REffectProgress, Error>
where
    C: EffectsFlowCallbacks,
    FDef: Fn(&State, &StackEntry) -> Result<Option<SeatId>, Error>,
    FFlash: Fn(&mut State, &Catalog, &StackEntry, Option<ObjectRef>) -> Result<bool, Error>,
{
    let host = FlowCastPermissionGrantHost {
        callbacks,
        declared_attack_defending_player,
        publish_graveyard_flashback,
    };
    np_rules_effects_permissions::cast_permissions_grant::execute_grant_cast_permission(
        &host, state, catalog, entry, grant,
    )
    .map(p_to_r_effect_progress)
}
