//! Minimal upward callback trait supplying only runtime dependencies above
//! `np-rules-host-scheduler` (`actions`, `effects`, `sba`, `RuntimeLayerHost`
//! queries, and the 4 `StateHost`-dependent state mutations) plus host trait
//! references for `np-rules-combat` and `np-rules-events-*`.

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{TargetGroup, TargetGroupId};
use np_rules_state_data::artifacts::cost::PrintedSymbolPayment;
use np_card_program::artifacts::instruction::TurnSkipScope;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CastMethod, InstructionPath, ManaCost, ObjectPredicate,
    Operation, TargetRequirement,
};
use np_rules_state_data::state::FaceState;
use np_rules_combat::host::CombatHost;
use np_rules_layers::host::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_departures::host::EventsDeparturesHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_scheduler_core::host::{
    ActionOutcome, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt,
    BoundModePart, BoundedHandCastInfo, DeclaredTriggerTargets, EarthbendReturnOutcome,
    EffectProgress, LinkedReturnOutcome, MatchContext, PaymentQuote, PendingLandPlay,
    PreparedWard, PriorityContext, SbaCommit, SbaPlan, SbaProgress, TombPrompt,
    WardResolutionOutcome, ZoneDraft,
};
use np_rules_scheduler_flows::host::{
    ChildProposal, PaymentQuote as FlowPaymentQuote, StaticPermissionSource, TargetContext,
};
use np_rules_state_data::actions::land_entry::LandAnnouncement;
use np_rules_state_data::actions::{ResolutionManaRequest, WardPaymentRequest};
use np_rules_state_data::artifacts::action_targets::DeclaredTargetGroup;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::EffectContinuation;
use np_rules_state_data::events::{
    Event, EventId, EventKind, ZoneArrival, ZoneOptions,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::events::destruction_regeneration::{DestructionChoice, DestructionSelection};
use np_rules_state_data::sba::{
    CommanderZoneDecision, SbaChoice, SbaContinuation, SbaDestructionContinuation, SbaSelection,
};
use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildMana, ChildQuote};
use np_rules_state_data::scheduler::types::StackEntry;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, SkippableBoundary};
use np_rules_state_data::state::{
    Card, ExileLink, ObjectRef, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, Selection, Target, Viewer};

/// Upward callbacks required by [`crate::SchedulerAdapter`] from `np-rules-native`.
pub trait SchedulerHostCallbacks {
    type StateHost: StateHost;

    // --- Direct dep host accessors ---
    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &dyn LayerHost;
    fn combat_host(&self) -> &dyn CombatHost;
    fn events_core_host(&self) -> &dyn EventsCoreHost;
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost;
    fn events_zones_host(&self) -> &dyn EventsZonesHost;
    fn events_departures_host(&self) -> &dyn EventsDeparturesHost;
    fn events_domains_host(&self) -> &dyn EventsDomainsHost;

    fn events_state_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        sub: &np_card_program::event_spec::Subscription,
        ctx: MatchContext,
    ) -> Result<bool, Error>;

    // --- SBA (lives in `np-rules-native`) ---
    fn sba_prepare(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
    ) -> Result<SbaProgress, Error>;
    fn sba_commit(
        &self,
        catalog: &Catalog,
        state: &mut State,
        plan: SbaPlan,
    ) -> Result<SbaCommit, Error>;
    fn sba_choice(&self, cont: &SbaContinuation) -> SbaChoice;
    fn sba_destruction_choice(&self, cont: &SbaDestructionContinuation) -> DestructionChoice;
    fn sba_resume(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        cont: SbaContinuation,
        selection: SbaSelection,
    ) -> Result<SbaProgress, Error>;
    fn sba_resume_destruction(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        cont: SbaDestructionContinuation,
        selection: DestructionSelection,
    ) -> Result<SbaProgress, Error>;
    fn sba_complete_commander_zone(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        decision: CommanderZoneDecision,
        move_to_command: bool,
    ) -> Result<SbaCommit, Error>;
    fn sba_validate_continuation(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
        cont: &SbaContinuation,
    ) -> Result<(), Error>;
    fn sba_validate_destruction_continuation(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
        cont: &SbaDestructionContinuation,
    ) -> Result<(), Error>;

    // --- Actions ---
    fn actions_priority_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
    ) -> Result<Vec<Offer>, Error>;
    fn actions_apply_priority_offer(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<ActionOutcome, Error>;
    fn actions_quote_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn actions_quote_payment_for_window(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
        context: PriorityContext,
        offer: &Offer,
        selection: &Selection,
        child: Option<ChildMana>,
    ) -> Result<FlowPaymentQuote, Error>;
    fn actions_resolution_mana_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn actions_quote_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        ability: &AbilityDefinition,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn actions_quote_reflexive_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn actions_bound_mode_parts_for_entry(
        &self,
        ability: &AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundModePart>, Error>;
    fn actions_validate_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<(), Error>;
    fn actions_validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        x: Option<u32>,
    ) -> Result<(), Error>;
    fn actions_validate_reflexive_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<(), Error>;
    fn actions_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        ability: &AbilityDefinition,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn actions_reflexive_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn actions_announced_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        ability: &AbilityDefinition,
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error>;
    fn actions_announced_reflexive_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &np_rules_state_data::events::Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error>;
    fn actions_spell_default_destination(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Zone, Error>;
    fn actions_open_ward_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
    ) -> Result<Option<Offer>, Error>;
    fn actions_submit_ward_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
        selection: &Selection,
    ) -> Result<WardResolutionOutcome, Error>;
    fn actions_prepare_ward_triggers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        targets: &[Target],
    ) -> Result<Vec<PreparedWard>, Error>;
    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool;
    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool;
    fn actions_sealed_counter_prohibition(&self, entry: &StackEntry) -> bool;
    fn actions_can_ignore_ordinary_mana(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        offer: &Offer,
    ) -> Result<bool, Error>;
    fn actions_is_disguised_spell(&self, entry: &StackEntry) -> bool;
    fn actions_disguise_spell_ability(&self, id: &str) -> Option<AbilityDefinition>;
    fn actions_disguise_reveal_eliminated(
        &self,
        state: &mut State,
        seats: Option<&[SeatId]>,
    ) -> Result<(), Error>;
    fn actions_graveyard_flashback_expire(&self, state: &mut State) -> Result<(), Error>;
    fn actions_graveyard_flashback_disclosed_modes(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Vec<np_rules_state_data::state::ModeId>;
    fn actions_prepared_cast_has_binding(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        paid: &PaidCostReceipt,
    ) -> bool;
    fn actions_has_route_bound_life_price(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> bool;
    fn actions_validate_paid_activation_price(
        &self,
        state: &State,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<(), Error>;
    fn actions_harmonize_priced_spell(
        &self,
        definition: &CardDefinition,
        ability: &AbilityDefinition,
        tapped_creature: bool,
    ) -> Result<Box<AbilityDefinition>, Error>;
    fn actions_buyback_priced_ability(
        &self,
        schema_version: u16,
        definition: &CardDefinition,
        face: FaceState,
        ability: AbilityDefinition,
    ) -> Result<AbilityDefinition, Error>;
    fn actions_paid_cost_validate_for(
        &self,
        paid: &PaidCostReceipt,
        costs: Option<&np_card_program::artifacts::cost::CostSpec>,
    ) -> Result<(), Error>;
    fn actions_cast_permissions_priced_spell(
        &self,
        definition: &CardDefinition,
        ability: &AbilityDefinition,
        method: CastMethod,
    ) -> Result<Box<AbilityDefinition>, Error>;
    fn actions_supported_sacrifice_or_mana<'a>(
        &self,
        costs: &'a np_card_program::artifacts::cost::CostSpec,
    ) -> Option<(&'a np_card_program::artifacts::cost::ObjectCost, np_card_program::artifacts::ManaCost)>;
    fn actions_printed_symbol_validate_receipt(
        &self,
        state: &State,
        action: &Event,
        paid: &PaidCostReceipt,
        costs: Option<&np_card_program::artifacts::cost::CostSpec>,
    ) -> Result<(), Error>;
    fn actions_validate_cast_method_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        printed_ability: &AbilityDefinition,
        origin: Zone,
    ) -> Result<(), Error>;
    fn actions_matches_damage_history_before(
        &self,
        state: &State,
        target_ref: ObjectRef,
        actor: SeatId,
        filter: np_card_program::artifacts::DamageHistoryFilter,
        before: Option<EventId>,
    ) -> bool;
    fn actions_validate_paid_ninjutsu_return(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        paid: &PaidCostReceipt,
        action_id: EventId,
    ) -> Result<(), Error>;
    fn actions_validate_paid_splice(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        paid: &PaidCostReceipt,
        action_id: EventId,
    ) -> Result<(), Error>;
    fn actions_bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error>;
    fn actions_commit_land_play(
        &self,
        state: &mut State,
        catalog: &Catalog,
        context: PriorityContext,
        announcement: LandAnnouncement,
        draft: ZoneDraft,
    ) -> Result<EventKind, Error>;
    fn actions_sneak_is_cast(&self, entry: &StackEntry) -> bool;
    fn actions_sneak_resolution_options(
        &self,
        state: &State,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<ZoneOptions, Error>;
    fn actions_rebind_copy_groups_for_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        ability: &AbilityDefinition,
        original: &StackEntry,
        choices_groups: &mut [DeclaredTargetGroup],
        replacements: &[Target],
    ) -> Result<(), Error>;
    fn actions_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn actions_child_cast_supports_declarations(&self, ability: &AbilityDefinition) -> bool;
    fn actions_child_cast_supports_miracle_declarations(&self, ability: &AbilityDefinition) -> bool;
    fn actions_suspend_hand_opportunity(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<bool, Error>;
    fn actions_validate_suspend_action(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        card_id: &str,
        action_event: EventId,
        trigger_cause: EventId,
    ) -> bool;
    fn actions_child_cast_action_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
    ) -> Result<Option<Offer>, Error>;
    fn actions_resolution_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(FaceState, &'a AbilityDefinition, Option<ManaCost>)>;
    fn actions_resolution_paid_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(FaceState, &'a AbilityDefinition, ManaCost, CastMethod)>;
    fn actions_runestone_symbols(
        &self,
        spell: &AbilityDefinition,
        method: CastMethod,
    ) -> Result<Vec<Option<PrintedSymbolPayment>>, Error>;
    fn actions_matches_runestone_symbol(
        &self,
        offer: &Offer,
        symbol: Option<PrintedSymbolPayment>,
    ) -> bool;
    fn actions_child_cast_declared_offer(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
        mana: ChildMana,
    ) -> Result<Option<Offer>, Error>;
    fn actions_child_cast_selected(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
        mana: ChildMana,
        selection: &Selection,
    ) -> Result<Option<ChildProposal>, Error>;
    fn actions_child_cast_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
    ) -> Result<Option<ChildProposal>, Error>;
    fn actions_child_cast_commit_and_get_action(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        proposal: &ChildProposal,
        quote: &ChildQuote,
    ) -> Result<ActionOutcome, Error>;
    fn actions_pending_land_to_flow(
        &self,
        pending: PendingLandPlay,
    ) -> Result<np_rules_scheduler_flows::host::PendingLandPlay, Error>;

    // --- Effects ---
    fn effects_validate_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<(), Error>;
    fn effects_continuation_actor(&self, cont: &EffectContinuation) -> SeatId;
    fn effects_resolve_next_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error>;
    fn effects_resume_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: EffectContinuation,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn effects_optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        cont: &EffectContinuation,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]>;
    fn effects_authorized_library_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt>, Error>;
    fn effects_authorized_private_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn effects_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt>;
    fn effects_held_zone_choice<'a>(
        &self,
        cont: &'a EffectContinuation,
    ) -> Option<&'a np_rules_state_data::events::ZoneChoice>;
    fn effects_bounded_hand_cast_request(
        &self,
        cont: &EffectContinuation,
    ) -> Option<BoundedHandCastInfo>;
    fn effects_bounded_hand_cast_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<Option<Vec<Offer>>, Error>;
    fn effects_choice_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn effects_resolution_mana_request(
        &self,
        cont: &EffectContinuation,
    ) -> Option<ResolutionManaRequest>;
    fn effects_pending_child_cast_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<Vec<Offer>, Error>;
    fn effects_quote_pending_child_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn effects_reconcile_linked_exile_departures(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<LinkedReturnOutcome, Error>;
    fn effects_reconcile_earthbend_returns(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<EarthbendReturnOutcome, Error>;
    fn effects_reconcile_static_ascend(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error>;
    fn effects_day_night_advance(
        &self,
        state: &mut State,
        catalog: &Catalog,
        beginning: EventId,
        prior_number: u64,
        prior_active: SeatId,
    ) -> Result<(), Error>;
    fn effects_expire_end_of_turn_control(&self, state: &mut State) -> Result<bool, Error>;
    fn effects_untap_turn_attackers(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error>;
    fn effects_spell_names_begin_resolution(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn effects_spell_names_finish_resolution(
        &self,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn effects_capture_departing_artifacts(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seats: &[SeatId],
    ) -> Result<BTreeMap<SeatId, u32>, Error>;
    fn effects_split_second_granted_active(&self, state: &State, catalog: &Catalog) -> bool;
    fn effects_authorize_stack_counter_target(
        &self,
        state: &State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error>;
    fn effects_authorize_context_stack_counter_target(
        &self,
        state: &State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error>;
    fn effects_validate_resolution_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn effects_validate_previous_result(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn effects_legal_single_change(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: Target,
    ) -> Result<bool, Error>;
    fn effects_legal_stack_single_change(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: Target,
    ) -> Result<bool, Error>;
    fn effects_reflexive_trigger_parts<'a>(
        &self,
        body: &'a [Operation],
    ) -> (Option<&'a [Operation]>, &'a [TargetRequirement], &'a [TargetGroup]);
    fn effects_validate_replacements(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        replacements: &[Target],
    ) -> Result<Vec<DeclaredTargetGroup>, Error>;
    fn effects_temporary_activation_validate_activation(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        id: &str,
    ) -> Result<(), Error>;
    fn effects_temporary_activation_validate_journal(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error>;
    fn effects_temporary_activation_publish_copy(
        &self,
        catalog: &Catalog,
        state: &mut State,
        original: StackId,
        copy: StackId,
    ) -> Result<(), Error>;
    fn effects_temporary_activation_definition(
        &self,
        catalog: &Catalog,
        id: &str,
    ) -> Option<AbilityDefinition>;
    fn effects_granted_definition(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Option<AbilityDefinition>;
    fn effects_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error>;
    fn effects_terminal_source_arrival(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<ZoneArrival>, Error>;
    fn effects_uses_trigger_context(&self, ability: &AbilityDefinition) -> bool;
    fn effects_bounded_hand_cast_disclosed_equipped_parent(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
        cause: Option<EventId>,
    ) -> bool;
    fn effects_cipher_disclosed_origin(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool;
    fn effects_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn effects_venture_wizard_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool;
    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool;
    fn effects_spell_gift_fish_token(&self, ability: &AbilityDefinition) -> Option<String>;
    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId>;
    fn effects_extra_turn_beneficiary(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<SeatId>, Error>;
    fn effects_authored_turn_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn effects_turn_skip_request(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<(Vec<SeatId>, SkippableBoundary, u32, TurnSkipScope)>, Error>;
    fn effects_is_opening_hand_battlefield_eligible(
        &self,
        state: &State,
        actor: SeatId,
        card: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool;
    fn effects_visible_opening_hand_candidates_for_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Vec<ObjectRef>;
    fn effects_additional_land_plays_for_player(
        &self,
        state: &State,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Result<u32, Error>;
    fn effects_spell_grants_cascade_instances(
        &self,
        state: &State,
        cast: EventId,
        seat: SeatId,
        origin: Zone,
        facts: &CharacteristicFacts,
    ) -> usize;
    fn effects_reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        expected: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error>;
    fn effects_may_play_own_discarded_land(
        &self,
        state: &State,
        printed: &CardDefinition,
        actor: SeatId,
        source: ObjectRef,
    ) -> bool;
    fn effects_can_play_land_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool;
    fn effects_can_play_forest_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
    ) -> Result<bool, Error>;
    fn effects_has_battlefield_top_library_land_action_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> bool;
    fn effects_cipher_copy_creation_event(
        &self,
        state: &State,
        announcement: EventId,
        parent: StackId,
        actor: SeatId,
        original: ObjectRef,
        transient: ObjectRef,
    ) -> Option<EventId>;
    fn effects_cipher_valid_child(
        &self,
        state: &State,
        catalog: &Catalog,
        announcement: EventId,
        parent: StackId,
        controller: SeatId,
        link: ExileLink,
        damage: EventId,
        source: ObjectRef,
    ) -> bool;
    fn effects_discover_authorized_exile_hit(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        path: &InstructionPath,
        source: ObjectRef,
        limit: u32,
    ) -> Option<SeatId>;
    fn effects_discover_validates_declared_settlement(
        &self,
        state: &State,
        parent: StackId,
        source: ObjectRef,
        limit: u32,
        committed: EventId,
    ) -> bool;
    fn effects_venture_wizard_was_free_cast_source(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        source: ObjectRef,
    ) -> bool;
    fn effects_venture_wizard_validate_free_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<(), Error>;
    fn effects_bounded_hand_cast_permits_child(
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
    ) -> bool;

    // --- Scheduler runtime-only helpers ---
    fn scheduler_seals_child_reply(
        &self,
        state: &State,
        receipt: &NativeDecisionReceipt,
        actor: SeatId,
        slots: &[ChoiceSlot],
        selection: &Selection,
    ) -> bool;
    fn scheduler_latest_retarget_groups<'a>(
        &self,
        state: &'a State,
        stack: StackId,
    ) -> Option<&'a [DeclaredTargetGroup]>;
    fn scheduler_validate_reply(
        &self,
        catalog: &Catalog,
        offer: &Offer,
        selection: &Selection,
        completeness: np_rules_scheduler_flows::host::ReplyCompleteness,
    ) -> Result<(), Error>;
    fn scheduler_validate_public_announcement(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn scheduler_validate_trigger_declaration(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn scheduler_restored_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        targets: &[Target],
    ) -> bool;
    fn scheduler_prepare_aura_spell_placement_valid(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<bool>, Error>;
}
