//! Host adapter wiring `np-rules-scheduler-flows` through [`SchedulerHostCallbacks`].

use std::collections::BTreeMap;

use np_rules_events_core as ev_core;
use np_rules_events_departures::events as ev_dep;
use np_rules_events_domains as ev_dom;
use np_rules_events_occurrences as ev_occ;
use np_rules_events_zones::events as ev_zone;
use np_rules_scheduler_core::scheduler::{choices as sc_choices, execution as sc_exec};
use np_rules_scheduler_flows::host::{
    ActiveAbilities, ChildProposal, DepartureDemand, OpeningDrawReason, PaymentQuote,
    ReplyCompleteness, SchedulerFlowsHost, StaticPermissionSource, TargetContext, Work,
    ZoneDraft, ZoneProgress,
};
use np_rules_state::{
    StateExt as _,
    StateLibraryExt as _, StateLinksExt as _, StateManaExt as _, StateObjectFormsExt as _,
    StateObjectsExt as _, StatePlayPermissionsExt as _, StateRngExt as _, StatePureExt as _, StateLibraryPureExt as _, StateLinksPureExt as _, StateManaPureExt as _, StateObjectFormsPureExt as _, StateObjectsPureExt as _, StatePlayPermissionsPureExt as _ };
use np_rules_state_data::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_rules_state_data::artifacts::cost::{CostSlotId, PaidCostReceipt, PrintedSymbolPayment};
use np_rules_state_data::artifacts::instruction::TurnSkipScope;
use np_rules_state_data::artifacts::{
    AbilityDefinition, CardDefinition, CastMethod, Catalog, InstructionPath, ManaColor, ManaCost,
    Operation, TargetRequirement,
};
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition};
use np_rules_state_data::effects::dungeon::DungeonRoomRef;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{
    DamageSource, Event, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildMana, ChildQuote};
use np_rules_state_data::scheduler::rule_modes::MulliganBottomTiming;
use np_rules_state_data::scheduler::{
    NativeDecisionReceipt, SchedulerEvent, SkippableBoundary, StackEntry, Step,
};
use np_rules_state_data::state::{
    Card, ExileDesignation, ExileLink, FaceState, ManaClearBoundary, ObjectId, ObjectLki,
    ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State, StateError,
    SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Offer, Selection, Target, Viewer};

use crate::{SchedulerAdapter, SchedulerHostCallbacks};

fn work_from_rt(work: np_rules_scheduler_core::scheduler::execution::Work) -> Work {
    match work {
        np_rules_scheduler_core::scheduler::execution::Work::Issue(seat, kind) => Work::Issue(seat, kind),
        np_rules_scheduler_core::scheduler::execution::Work::Priority(seat) => Work::Priority(seat),
        np_rules_scheduler_core::scheduler::execution::Work::OpenRound => Work::OpenRound,
        np_rules_scheduler_core::scheduler::execution::Work::ContinueOpening => Work::ContinueOpening,
        np_rules_scheduler_core::scheduler::execution::Work::BeginTurn { fixture } => Work::BeginTurn { fixture },
        np_rules_scheduler_core::scheduler::execution::Work::Enter(step) => Work::Enter(step),
        np_rules_scheduler_core::scheduler::execution::Work::Resolve => Work::Resolve,
        np_rules_scheduler_core::scheduler::execution::Work::DamageAssignments => Work::DamageAssignments,
        np_rules_scheduler_core::scheduler::execution::Work::Check(after) => Work::Check(after),
        np_rules_scheduler_core::scheduler::execution::Work::PlaceWaiting { resume, recheck } => Work::PlaceWaiting { resume, recheck },
        np_rules_scheduler_core::scheduler::execution::Work::PlaceBatch { triggers, resume } => Work::PlaceBatch { triggers, resume },
        np_rules_scheduler_core::scheduler::execution::Work::Done => Work::Done,
    }
}

fn zone_progress_from_rt(progress: ev_zone::zone::ZoneProgress) -> ZoneProgress {
    match progress {
        ev_zone::zone::ZoneProgress::Complete(draft) => ZoneProgress::Complete(ZoneDraft(Box::new(draft))),
        ev_zone::zone::ZoneProgress::Awaiting(cont) => ZoneProgress::Awaiting(cont),
    }
}

fn downcast_zone_draft(draft: ZoneDraft) -> Result<ev_zone::zone::ZoneDraft, Error> {
    draft
        .0
        .downcast::<ev_zone::zone::ZoneDraft>()
        .map(|boxed| *boxed)
        .map_err(|_| np_rules_scheduler_core::scheduler::invalid_state("Invalid opaque ZoneDraft"))
}

impl<C: SchedulerHostCallbacks> SchedulerFlowsHost for SchedulerAdapter<C> {
    fn mulligan_bottom_timing(&self, state: &State) -> MulliganBottomTiming {
        state.rules_profile().scheduler_modes().mulligan_bottom_timing
    }

    fn clock_step(&self, state: &State) -> Step {
        state.scheduler.turn.step
    }

    fn validate_reply(
        &self,
        catalog: &Catalog,
        offer: &Offer,
        selection: &Selection,
        completeness: ReplyCompleteness,
    ) -> Result<(), Error> {
        self.0.scheduler_validate_reply(catalog, offer, selection, completeness)
    }

    fn latest_retarget_groups<'a>(
        &self,
        state: &'a State,
        stack: StackId,
    ) -> Option<&'a [DeclaredTargetGroup]> {
        self.0.scheduler_latest_retarget_groups(state, stack)
    }

    fn exact_option_id(&self, selection: &Selection, slot: &str) -> Result<String, Error> {
        sc_choices::exact_option_id(selection, slot).map(str::to_owned)
    }

    fn exact_single_value<'a>(
        &self,
        selection: &'a Selection,
        slot: &str,
    ) -> Result<&'a ChoiceValue, Error> {
        sc_choices::exact_single_value(selection, slot)
    }

    fn stack_has_split_second(&self, catalog: &Catalog, state: &State) -> bool {
        sc_choices::stack_has_split_second(catalog, state)
    }

    fn granted_split_second_active(
        &self,
        catalog: &Catalog,
        state: &State,
        _entry: &StackEntry,
    ) -> bool {
        sc_exec::granted_split_second_active(self, catalog, state)
    }

    fn zone_replacement_slot(&self) -> &'static str {
        "replacement"
    }

    fn decode_zone_replacement(&self, _offer: &Offer, selection: &Selection) -> Result<usize, Error> {
        match sc_choices::decode_zone_replacement(selection)? {
            ZoneSelection::Normal => Ok(0),
            ZoneSelection::Command => Ok(1),
            other => Err(np_rules_scheduler_core::scheduler::invalid_state(format!(
                "Unexpected zone replacement selection: {other:?}"
            ))),
        }
    }

    fn validate_public_announcement(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.0.scheduler_validate_public_announcement(catalog, state, entry)
    }

    fn validate_trigger_declaration(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.0.scheduler_validate_trigger_declaration(catalog, state, entry)
    }

    fn owner_draw_is_first_in_hand(
        &self,
        state: &State,
        actor: SeatId,
        draw: EventId,
    ) -> Option<(ObjectRef, String)> {
        let drawn = ev_dom::draw_progress::owner_draw_occurrence(state, &Viewer::Seat(actor), draw)?;
        let first = matches!(drawn.facts, Some(f) if f.ordinal == 1);
        first.then_some((drawn.object, drawn.definition))
    }

    fn enqueue_trigger_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError> {
        ev_occ::occurrences::enqueue_discoveries(state, cause, pending)
    }

    fn draw_reason_is_occurrence_cause(
        &self,
        state: &State,
        viewer: &Viewer,
        draw: EventId,
        beginning: EventId,
    ) -> bool {
        ev_dom::draw_progress::owner_draw_occurrence(state, viewer, draw)
            .is_some_and(|drawn| drawn.reason == ev_dom::draw_progress::DrawReason::Occurrence(Some(beginning)))
    }

    fn restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        target: &Target,
    ) -> Result<bool, Error> {
        Ok(self.0.scheduler_restored_targets_match(
            catalog,
            state,
            entry,
            std::slice::from_ref(target),
        ))
    }

    fn restored_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        targets: &[Target],
    ) -> bool {
        self.0.scheduler_restored_targets_match(catalog, state, entry, targets)
    }

    fn rebind_copy_groups_for_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        ability: &AbilityDefinition,
        original: &StackEntry,
        choices_groups: &mut [DeclaredTargetGroup],
        replacements: &[Target],
    ) -> Result<(), Error> {
        self.0.actions_rebind_copy_groups_for_entry(
            state,
            catalog,
            controller,
            ability,
            original,
            choices_groups,
            replacements,
        )
    }

    fn advance_after_mana(&self, catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
        sc_exec::advance_after_mana(self, catalog, state).map(work_from_rt)
    }

    fn finish_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<Work, Error> {
        sc_exec::finish_resolution(self, catalog, state, entry, true).map(work_from_rt)
    }

    fn finish_resolution_flag(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        resolved: bool,
    ) -> Result<Work, Error> {
        sc_exec::finish_resolution(self, catalog, state, entry, resolved).map(work_from_rt)
    }

    fn commit_countered_stack_action(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error> {
        sc_exec::commit_countered_stack_action(self, catalog, state, entry, target)
    }

    fn record_stack_terminal(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        arrival: Option<&ZoneArrival>,
        event: SchedulerEvent,
    ) -> Result<(), Error> {
        sc_exec::record_stack_terminal(self, catalog, state, entry, arrival, event)
            .map(|_| ())
    }

    fn draw_opening(
        &self,
        catalog: &Catalog,
        state: &mut State,
        seat: SeatId,
        count: usize,
        reason: OpeningDrawReason,
    ) -> Result<(), Error> {
        let rt_reason = match reason {
            OpeningDrawReason::OpeningHand => np_rules_scheduler_core::host::OpeningDrawReason::OpeningHand,
            OpeningDrawReason::Mulligan => np_rules_scheduler_core::host::OpeningDrawReason::Mulligan,
            OpeningDrawReason::HandExileRedraw(ev) => np_rules_scheduler_core::host::OpeningDrawReason::HandExileRedraw(ev),
        };
        np_rules_scheduler_core::scheduler::draw_opening(self, catalog, state, seat, count, rt_reason)
    }

    fn objects_for(&self, selection: &Selection, slot: &str) -> Result<Vec<ObjectRef>, Error> {
        sc_choices::objects_for(selection, slot)
    }

    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        np_rules_scheduler_flows::entry::zone_choice_slot(choice)
    }

    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(state, catalog, context, requirement, target)
    }

    fn validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        announced_x: Option<u32>,
    ) -> Result<(), Error> {
        self.0.actions_validate_stack_declaration_with_x(catalog, entry, ability, announced_x)
    }

    fn quote_payment_for_window(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
        offer: &Offer,
        selection: &Selection,
        child: Option<ChildMana>,
    ) -> Result<PaymentQuote, Error> {
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        self.0.actions_quote_payment_for_window(catalog, state, actor, core_ctx, offer, selection, child)
    }

    fn child_cast_supports_declarations(
        &self,
        _catalog: &Catalog,
        ability: &AbilityDefinition,
    ) -> bool {
        self.0.actions_child_cast_supports_declarations(ability)
    }

    fn uses_native_mana_receipts(&self, state: &State) -> bool {
        self.0.actions_uses_native_mana_receipts(state)
    }

    fn uses_native_prepayment_placement(&self, state: &State) -> bool {
        self.0.actions_uses_native_prepayment_placement(state)
    }

    fn bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        self.0.actions_bound_group(groups, targets, group)
    }

    fn rebind_copy_groups(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
        _declarations: &mut [DeclaredTargetGroup],
        _before: &[Target],
        _after: &[Target],
    ) -> Result<(), Error> {
        Err(np_rules_scheduler_core::scheduler::invalid_state(
            "rebind_copy_groups requires authored TargetGroup slice; use rebind_copy_groups_for_entry",
        ))
    }

    fn spell_gift_fish_token(&self, ability: &AbilityDefinition) -> Option<String> {
        self.0.effects_spell_gift_fish_token(ability)
    }

    fn spell_gift_fish_token_by_id(&self, catalog: &Catalog, ability: &str) -> Option<String> {
        catalog
            .ability(ability)
            .and_then(|ab| self.0.effects_spell_gift_fish_token(ab))
    }

    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId> {
        self.0.effects_cause(entry)
    }

    fn cascade_instances(
        &self,
        _catalog: &Catalog,
        _state: &State,
        _entry: &StackEntry,
    ) -> Result<usize, Error> {
        Ok(0)
    }

    fn siege_back_spell<'a>(&self, card: &'a CardDefinition) -> Option<&'a AbilityDefinition> {
        np_card_program::vocabulary::siege::back_spell(card)
    }

    fn siege_defeat_program<'a>(&self, card: &'a CardDefinition) -> Option<&'a AbilityDefinition> {
        np_card_program::vocabulary::siege::defeat_program(card)
    }

    fn extra_turn_beneficiary(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<SeatId>, Error> {
        self.0.effects_extra_turn_beneficiary(state, catalog, entry, path)
    }

    fn authored_turn_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        self.0.effects_authored_turn_operation(catalog, entry, path)
    }

    fn turn_skip_request(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<(Vec<SeatId>, SkippableBoundary, u32, TurnSkipScope)>, Error> {
        self.0.effects_turn_skip_request(state, catalog, entry, path)
    }

    fn is_opening_hand_battlefield_eligible(
        &self,
        state: &State,
        actor: SeatId,
        card: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool {
        self.0.effects_is_opening_hand_battlefield_eligible(state, actor, card, sources)
    }

    fn visible_opening_hand_candidates_for_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Vec<ObjectRef> {
        self.0.effects_visible_opening_hand_candidates_for_viewer(state, viewer, seat, sources)
    }

    fn additional_land_plays_for_player(
        &self,
        state: &State,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Result<u32, Error> {
        self.0.effects_additional_land_plays_for_player(state, seat, sources)
    }

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?.map(|a| ActiveAbilities {
            registry_owner: a.registry_owner.id.clone(),
            programs: a.programs.iter().cloned().collect(),
        }))
    }

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error> {
        np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog).ability_available(source, ability)
    }

    fn component_ability_active(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        registry_owner: &str,
        ability: &str,
    ) -> Result<bool, Error> {
        let Some(card) = state.object(source).ok() else { return Ok(false); };
        let Some(owner) = catalog.card(registry_owner) else { return Ok(false); };
        Ok(np_rules_layers::component_ability_active(self.0.layer_host(), state, card, owner, ability))
    }

    fn has_dungeon_turn_change(&self, state: &State, owner: SeatId) -> bool {
        np_rules_layers::has_dungeon_turn_change(state, owner)
    }

    fn expire_dungeon_turn_changes(&self, state: &mut State, owner: SeatId) {
        np_rules_layers::expire_dungeon_turn_changes(state, owner);
    }

    fn printed_mana_value(&self, card: &CardDefinition) -> u32 {
        np_rules_layers::printed_mana_value(card)
    }

    fn printed_mana_value_for_face(&self, card: &CardDefinition, face: FaceState) -> u32 {
        np_rules_layers::printed_mana_value_for_face(card, face, Zone::Library)
    }

    fn install_suspend_creature_haste(
        &self,
        state: &mut State,
        catalog: &Catalog,
        receipt: EventId,
    ) -> Result<(), Error> {
        np_rules_layers::install_suspend_creature_haste(self.0.layer_host(), state, catalog, receipt)
    }

    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        ev_core::emit(state, kind)
    }

    fn emit_caused_event(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        ev_core::emit_caused(state, cause, kind)
    }

    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        ev_core::event_at(state, id)
    }

    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        ev_core::events_after(state, cursor)
    }

    fn is_first_postcombat_main_of_turn(
        &self,
        state: &State,
        step_event: EventId,
        turn: u64,
        actor: SeatId,
    ) -> bool {
        ev_core::subscriptions::is_first_postcombat_main_of_turn(state, step_event, turn, actor)
    }

    fn prepare_zone_with_options(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, Error> {
        ev_zone::zone::prepare_zone_with_options(self.0.events_zones_host(), state, catalog, proposals, options)
            .map(zone_progress_from_rt)
            .map_err(Error::from)
    }

    fn prepare_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, Error> {
        ev_zone::zone::prepare_zone_change(self.0.events_zones_host(), state, catalog, proposals)
            .map(zone_progress_from_rt)
            .map_err(Error::from)
    }

    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = downcast_zone_draft(draft)?;
        ev_zone::zone::commit_zone_change(self.0.events_zones_host(), state, catalog, draft).map_err(Error::from)
    }

    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = downcast_zone_draft(draft)?;
        let rt_demands = demands
            .into_iter()
            .map(|(k, d)| {
                (
                    k,
                    np_rules_events_zones::data_ext::DepartureDemand {
                        effective: d.effective,
                        offering_cost: d.offering_cost,
                        damage: d.damage,
                        attachments: d.attachments,
                        attack_declaration: d.attack_declaration,
                        quantities: Vec::new(),
                        counters: false,
                        modified: false,
                        attacking: false,
                    },
                )
            })
            .collect();
        ev_zone::zone::commit_zone_change_with_demands(self.0.events_zones_host(), state, catalog, draft, rt_demands)
            .map_err(Error::from)
    }

    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        zone: &ZoneContinuation,
    ) -> Result<(), Error> {
        ev_zone::zone::validate_zone_continuation(self.0.events_zones_host(), state, catalog, zone).map_err(Error::from)
    }

    fn resume_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        zone: ZoneContinuation,
        choice: ZoneSelection,
    ) -> Result<ZoneProgress, Error> {
        ev_zone::zone::resume_zone_change(self.0.events_zones_host(), state, catalog, zone, choice)
            .map(zone_progress_from_rt)
            .map_err(Error::from)
    }

    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError> {
        ev_occ::occurrences::validate_trigger_receipt(self.0.events_occurrences_host(), state, catalog, trigger)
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
    ) -> Result<(), Error> {
        ev_core::triggers::schedule_registered_trigger(
            self.0.events_core_host(),
            state,
            catalog,
            clock,
            spec,
            cause,
            ev_core::host::DelayedRegistration {
                repetition,
                expires_turn,
                referred: Vec::new(),
            },
        )
        .map(|_| ())
        .map_err(Error::from)
    }

    fn cascade_grant_source_at(
        &self,
        state: &State,
        cast: EventId,
        source: ObjectRef,
    ) -> Option<(Zone, SeatId)> {
        ev_core::cascade_grant_source_at(state, cast, source)
    }

    fn mana_was_produced_by_treasure(
        &self,
        state: &State,
        production: EventId,
        source: ObjectRef,
    ) -> Option<bool> {
        ev_dom::mana_production::mana_was_produced_by_treasure(state, production, source)
    }

    fn treasure_funded(&self, state: &State, event: EventId) -> bool {
        ev_dom::mana_production::final_mana_sources(state, event).is_some_and(|sources| {
            sources.iter().any(|portion| {
                portion.amounts.iter().any(|&amount| amount != 0)
                    && portion.production_event.is_some_and(|production| {
                        production < event
                            && ev_dom::mana_production::mana_was_produced_by_treasure(
                                state,
                                production,
                                portion.source,
                            ) == Some(true)
                    })
            })
        })
    }

    fn object_lki(&self, state: &State, object: ObjectRef) -> Result<ObjectLki, StateError> {
        state.object_lki(object)
    }

    fn retained_object_definition<'a>(&self, state: &'a State, id: ObjectId) -> Option<&'a str> {
        state.retained_object_definition(id)
    }

    fn retained_object_owner(&self, state: &State, id: ObjectId) -> Option<SeatId> {
        state.retained_object_owner(id)
    }

    fn recognized_incarnation(&self, state: &State, object: ObjectRef) -> bool {
        state.recognized_incarnation(object)
    }

    fn library_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        state.library_objects(owner)
    }

    fn clear_stack_exile_on_departure(&self, state: &mut State, id: ObjectId) {
        state.clear_stack_exile_on_departure(id);
    }

    fn mana_would_empty(
        &self,
        state: &State,
        seat: SeatId,
        boundary: ManaClearBoundary,
        keep: [bool; 6],
    ) -> Result<bool, StateError> {
        state.mana_would_empty(seat, boundary, keep)
    }

    fn clear_mana_at_boundary(
        &self,
        state: &mut State,
        boundary: ManaClearBoundary,
        keep: &dyn Fn(SeatId) -> [bool; 6],
    ) -> Result<(), StateError> {
        state.clear_mana_at_boundary(boundary, keep)
    }

    fn convert_mana_loss(
        &self,
        state: &mut State,
        seat: SeatId,
        boundary: ManaClearBoundary,
        keep: [bool; 6],
        color: ManaColor,
    ) -> Result<Vec<np_game_state::mana::ManaConversionLot>, StateError> {
        state.convert_mana_loss(seat, boundary, keep, color)
    }

    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_suspended(actor, object)
    }

    fn has_live_warped(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_warped(actor, object)
    }

    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a SyntheticTokenForm> {
        state.synthetic_token_form(object)
    }

    fn exile_designation(&self, state: &State, object: ObjectRef) -> Option<ExileDesignation> {
        state.exile_designation(object)
    }

    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef> {
        state.top_of_library(seat)
    }

    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, upper)
    }

    fn finish_scry(
        &self,
        state: &mut State,
        seat: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), Error> {
        state
            .finish_scry(seat, requested, original_top, keep_top, put_bottom)
            .map_err(Error::from)
    }

    fn scry_candidates(
        &self,
        state: &State,
        seat: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        state.scry_candidates(seat, count).map_err(Error::from)
    }

    fn suspend_hand_opportunity(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<bool, Error> {
        let context = sc_choices::priority_context(state, actor);
        self.0.actions_suspend_hand_opportunity(state, catalog, actor, context, card, definition)
    }

    fn validate_suspend_action(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        card_id: &str,
        action_event: EventId,
        trigger_cause: EventId,
    ) -> bool {
        self.0.actions_validate_suspend_action(
            state,
            catalog,
            source,
            controller,
            card_id,
            action_event,
            trigger_cause,
        )
    }

    fn place_time_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        amount: u32,
        remove: bool,
        cause: EventId,
        actor: SeatId,
    ) -> Result<(), Error> {
        let direction = if remove {
            ev_dom::counters::CounterDirection::Remove
        } else {
            ev_dom::counters::CounterDirection::Place
        };
        let prepared = ev_dom::counters::prepare_resolved_counters_with_actor(
            state,
            vec![ev_dom::counters::ResolvedCounterLeg {
                object,
                counter: np_rules_state_data::artifacts::CounterKind::Time,
                direction,
                amount,
                cause: Some(cause),
            }],
            Some(actor),
        )?;
        ev_dom::counters::commit_counters_with_catalog(state, catalog, self.0.events_domains_host(), prepared)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn child_cast_supports_miracle_declarations(
        &self,
        _catalog: &Catalog,
        ability: &AbilityDefinition,
    ) -> bool {
        self.0.actions_child_cast_supports_miracle_declarations(ability)
    }

    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), Error> {
        ev_occ::occurrences::enqueue_discoveries(state, cause, pending).map_err(Error::from)
    }

    fn miracle_waiting_for(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
        ev_core::miracle_waiting_for(self.0.events_core_host(), state, catalog, source)
    }

    fn historical_first_draw(
        &self,
        state: &State,
        seat: SeatId,
        source: ObjectRef,
        definition: &str,
        draw: EventId,
    ) -> bool {
        ev_dom::draw_progress::historical_first_draw(state, seat, source, definition, draw)
    }

    fn owner_draw_occurrence_is_beginning(
        &self,
        state: &State,
        viewer: &Viewer,
        draw: EventId,
        beginning: EventId,
    ) -> bool {
        self.draw_reason_is_occurrence_cause(state, viewer, draw, beginning)
    }

    fn effective_draw_amount_before_attempts(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        base: u32,
        attempt: u32,
    ) -> Result<u32, Error> {
        ev_dom::draw_progress::effective_draw_amount_before_attempts(state, catalog, self.0.events_domains_host(), actor, base, attempt as usize)
            .map_err(Error::from)
    }

    fn spell_grants_cascade_instances(
        &self,
        state: &State,
        cast: EventId,
        seat: SeatId,
        origin: Zone,
        facts: &CharacteristicFacts,
    ) -> usize {
        self.0.effects_spell_grants_cascade_instances(state, cast, seat, origin, facts)
    }

    fn reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        expected: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error> {
        self.0.effects_reveal_until_decode_remainder_order(slot, selection, expected)
    }

    fn dungeon_disclosure_announcement(
        &self,
        state: &State,
        _catalog: &Catalog,
        stack: StackId,
        room: DungeonRoomRef,
    ) -> Option<(EventId, SeatId, ObjectRef, EventId)> {
        let ann = np_rules_scheduler_core::scheduler::dungeon_disclosure::announcement(state, stack, room)?;
        Some((ann.id, ann.controller, ann.source, ann.entered))
    }

    fn dungeon_disclosure_copy_predecessor<'a>(
        &self,
        state: &'a State,
        _catalog: &Catalog,
        stack: StackId,
        controller: SeatId,
        before: Option<EventId>,
    ) -> Option<&'a Event> {
        np_rules_scheduler_core::scheduler::dungeon_disclosure::copy_predecessor(state, stack, controller, before)
    }

    fn dungeon_disclosure_disclosed_copy(
        &self,
        state: &State,
        _catalog: &Catalog,
        entry: &StackEntry,
        room: DungeonRoomRef,
        source: ObjectRef,
    ) -> bool {
        np_rules_scheduler_core::scheduler::dungeon_disclosure::disclosed_copy(state, entry, room, source)
    }

    fn child_cast_action_commit(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _source: ObjectRef,
        _offer: &Offer,
        _selection: &Selection,
        _authority: &ChildAuthority,
    ) -> Result<EventId, Error> {
        Err(np_rules_scheduler_core::scheduler::invalid_state(
            "child_cast_action_commit is unused; use child_cast_commit",
        ))
    }

    fn child_cast_action_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        _origin: Zone,
        limit: u32,
        _authority: &ChildAuthority,
    ) -> Result<Option<Offer>, Error> {
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        self.0.actions_child_cast_action_propose(state, catalog, actor, source, core_ctx, limit)
    }

    fn face_state(&self, state: &State, object: ObjectRef) -> Result<FaceState, StateError> {
        Ok(state.object(object)?.face_state)
    }

    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<(), Error> {
        ev_dom::tap::validate_selected_tap_payment(
            state, event, object, payer, ability, slot, occurrence,
        )
        .map_err(Error::from)
    }

    fn spell_default_destination(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Zone, Error> {
        self.0.actions_spell_default_destination(catalog, entry)
    }

    fn library_known_to(&self, state: &State, actor: SeatId, card: ObjectRef) -> bool {
        state.library_known_to(actor, card)
    }

    fn begin_scry_knowledge(
        &self,
        state: &mut State,
        actor: SeatId,
        requested: usize,
        candidates: &[ObjectRef],
    ) -> Result<(), Error> {
        state
            .begin_scry_knowledge(actor, requested, candidates)
            .map_err(Error::from)
    }

    fn forget_random_bottom(&self, state: &mut State, _actor: SeatId, bottom: &[ObjectRef]) {
        state.forget_random_bottom(bottom);
    }

    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        cause: EventId,
        actor: SeatId,
        cards: &[ObjectRef],
    ) -> Result<EventId, Error> {
        ev_dep::library_disclosure::publish_selected_library_reveal(state, actor, cards, Some(cause))
            .map_err(Error::from)?
            .ok_or_else(|| np_rules_scheduler_core::scheduler::invalid_state("selected library reveal emitted no event"))
    }

    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<EventId, Error> {
        ev_dep::library_disclosure::publish_face_up_exile_with_duration(state, actor, arrivals, cause, price, duration)
            .map(|proof| proof.event())
            .map_err(Error::from)
    }

    fn resolution_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(FaceState, &'a AbilityDefinition, Option<ManaCost>)> {
        self.0.actions_resolution_spell_faces(card)
    }

    fn resolution_paid_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(FaceState, &'a AbilityDefinition, ManaCost, CastMethod)> {
        self.0.actions_resolution_paid_spell_faces(card)
    }

    fn clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), StateError> {
        state.clear_mana_reversibility(seat)
    }

    fn spend_land_play(&self, state: &mut State, actor: SeatId) -> Result<(), StateError> {
        state.spend_land_play(actor)
    }

    fn seals_child_reply(
        &self,
        state: &State,
        receipt: &NativeDecisionReceipt,
        actor: SeatId,
        slots: &[ChoiceSlot],
        selection: &Selection,
    ) -> bool {
        self.0.scheduler_seals_child_reply(state, receipt, actor, slots, selection)
    }

    fn runestone_symbols(
        &self,
        spell: &AbilityDefinition,
        method: CastMethod,
    ) -> Result<Vec<Option<PrintedSymbolPayment>>, Error> {
        self.0.actions_runestone_symbols(spell, method)
    }

    fn matches_runestone_symbol(
        &self,
        offer: &Offer,
        symbol: Option<PrintedSymbolPayment>,
    ) -> bool {
        self.0.actions_matches_runestone_symbol(offer, symbol)
    }

    fn validate_child_cast_selected(
        &self,
        _state: &State,
        catalog: &Catalog,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.0.scheduler_validate_reply(catalog, offer, selection, ReplyCompleteness::Complete)
    }

    fn effective_draw_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        base: u32,
    ) -> Result<u32, Error> {
        ev_dom::draw_progress::effective_draw_amount(state, catalog, self.0.events_domains_host(), actor, base).map_err(Error::from)
    }

    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        beginning: Option<EventId>,
        zone: &ZoneContinuation,
    ) -> Result<(), Error> {
        ev_dom::draw_progress::validate_draw_continuation(state, catalog, self.0.events_domains_host(), actor, beginning, zone)
            .map_err(Error::from)
    }

    fn prepare_play_permission(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        permission_id: u64,
    ) -> Result<(), Error> {
        state
            .prepare_play_permission(
                actor,
                source,
                np_rules_state_data::state::PlayPermissionId(permission_id),
            )
            .map(|_| ())
            .map_err(Error::from)
    }

    fn spell_aura_enchant_is_valid_attach(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<bool>, Error> {
        self.0.scheduler_prepare_aura_spell_placement_valid(catalog, state, entry)
    }

    fn sneak_entry_options(
        &self,
        state: &State,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<Option<ZoneOptions>, Error> {
        if self.0.actions_sneak_is_cast(entry) {
            self.0.actions_sneak_resolution_options(state, entry, source).map(Some)
        } else {
            Ok(None)
        }
    }

    fn may_play_own_discarded_land(
        &self,
        state: &State,
        printed: &CardDefinition,
        actor: SeatId,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_may_play_own_discarded_land(state, printed, actor, source)
    }

    fn can_play_land_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool {
        self.0.effects_can_play_land_from_own_graveyard(state, catalog, actor, candidate, sources)
    }

    fn can_play_forest_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
    ) -> Result<bool, Error> {
        self.0.effects_can_play_forest_from_own_graveyard(
            state, catalog, actor, candidate,
        )
    }

    fn has_battlefield_top_library_land_action_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> bool {
        self.0.effects_has_battlefield_top_library_land_action_permission(state, catalog, actor)
    }

    fn cipher_copy_creation_event(
        &self,
        state: &State,
        announcement: EventId,
        parent: StackId,
        actor: SeatId,
        original: ObjectRef,
        transient: ObjectRef,
    ) -> Option<EventId> {
        self.0.effects_cipher_copy_creation_event(state, announcement, parent, actor, original, transient)
    }

    fn cipher_valid_child(
        &self,
        state: &State,
        catalog: &Catalog,
        announcement: EventId,
        parent: StackId,
        controller: SeatId,
        link: ExileLink,
        damage: EventId,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_cipher_valid_child(
            state, catalog, announcement, parent, controller, link, damage, source,
        )
    }

    fn discover_authorized_exile_hit(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        path: &InstructionPath,
        source: ObjectRef,
        limit: u32,
    ) -> Option<SeatId> {
        self.0.effects_discover_authorized_exile_hit(state, parent, announcement, path, source, limit)
    }

    fn discover_validates_declared_settlement(
        &self,
        state: &State,
        parent: StackId,
        source: ObjectRef,
        limit: u32,
        committed: EventId,
    ) -> bool {
        self.0.effects_discover_validates_declared_settlement(state, parent, source, limit, committed)
    }

    fn venture_wizard_was_free_cast_source(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_venture_wizard_was_free_cast_source(state, parent, announcement, source)
    }

    fn venture_wizard_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_venture_wizard_disclosed_copy(state, catalog, entry, source)
    }

    fn venture_wizard_validate_free_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<(), Error> {
        self.0.effects_venture_wizard_validate_free_cast(state, catalog, entry, source)
    }

    fn bounded_hand_cast_permits_child(
        &self,
        state: &State,
        catalog: &Catalog,
        op: &Operation,
        actor: SeatId,
        announcement: EventId,
        source: ObjectRef,
        origin: Zone,
        limit: u32,
        authority: ChildAuthority,
    ) -> bool {
        self.0.effects_bounded_hand_cast_permits_child(
            state,
            catalog,
            op,
            actor,
            announcement,
            source,
            origin,
            limit,
            authority,
        )
    }

    fn child_cast_declared_offer(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
        mana: &ChildMana,
    ) -> Result<Option<Offer>, Error> {
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        self.0.actions_child_cast_declared_offer(state, catalog, actor, source, core_ctx, limit, *mana)
    }

    fn child_cast_selected(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
        mana: &ChildMana,
        selection: &Selection,
    ) -> Result<Option<ChildProposal>, Error> {
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        self.0.actions_child_cast_selected(state, catalog, actor, source, core_ctx, limit, *mana, selection)
    }

    fn child_cast_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
    ) -> Result<Option<ChildProposal>, Error> {
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        self.0.actions_child_cast_propose(state, catalog, actor, source, core_ctx, limit)
    }

    fn child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        proposal: &ChildProposal,
        quote: &ChildQuote,
    ) -> Result<Option<PaidCostReceipt>, Error> {
        use np_rules_scheduler_flows::child_cast::{ChildManaExt as _, ChildSelectionsExt as _};
        let context = sc_choices::priority_context(state, actor);
        let core_ctx = np_rules_scheduler_core::host::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        let outcome = self.0.actions_child_cast_commit_and_get_action(
            state, catalog, actor, core_ctx, proposal, quote,
        )?;
        if outcome.pending_land.is_some()
            || outcome.stack.is_some()
            || outcome.note.is_some()
            || outcome.paid_cost.as_ref().is_none_or(|paid| {
                paid.mana_spent != quote.spent
                    || paid.announced_source != quote.source
                    || paid.declaration.announced_x != quote.announced_x
                    || paid.declaration.cast_method != quote.mana.method()
                    || !quote.selections.matches(&paid.declaration)
                    || quote
                        .default_destination
                        .is_some_and(|zone| paid.default_destination != Some(zone))
            })
        {
            return Err(np_rules_scheduler_core::scheduler::invalid_state(
                "Child payment changed during commitment",
            ));
        }
        let expected_child = outcome
            .provisional_cast
            .as_ref()
            .ok_or_else(|| np_rules_scheduler_core::scheduler::invalid_state("Child lacks placement"))?
            .id();
        let paid_cost = outcome.paid_cost.clone();
        np_rules_scheduler_core::scheduler::placement::publish_action(
            self,
            catalog,
            state,
            outcome.stack,
            outcome.events,
            outcome.paid_cost,
            outcome.note,
            outcome.provisional_cast,
            outcome.wards,
        )?;
        if np_rules_scheduler_core::scheduler::stack(state).last().map(|entry| entry.id) != Some(expected_child) {
            return Err(np_rules_scheduler_core::scheduler::invalid_state(
                "Unexpected additional placement during child cast",
            ));
        }
        Ok(paid_cost)
    }

    fn validate_selected_tap_payment_event(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<(), Error> {
        ev_dom::tap::validate_selected_tap_payment(
            state, event, object, payer, ability, slot, occurrence,
        )
        .map_err(Error::from)
    }
}
