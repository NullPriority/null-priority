//! Minimal upward callback trait implemented by `np-rules-native`.
//!
//! Direct crate dependencies (`np-rules-combat`, `np-rules-events-{core,occurrences,zones,domains}`,
//! `np-rules-effects-{core,zones,permanents,private}`, `np-rules-state`, `np-game-state`,
//! `np-card-program`, and host-free `np-rules-layers`) are called directly inside
//! `np-rules-host-effects-board` without bouncing through this trait.

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup};
use np_card_program::artifacts::instruction::{
    CreatureSubtypeSet, EventObjectRef, Operation, ReanimateDelayedDeparture, TokenCleanup,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{
    EffectiveStat, PlayerMaximumMetric, PublicCondition, QuantityModifier, QueryQuantity,
};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardId, CardType, Keyword, ManaColor, ObjectPredicate, TargetRequirement,
};
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier};
use np_rules_combat::host::CombatHost;
use np_rules_layers::host::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_effects_private::host::{
    LibrarySearchDecision as PrivLibrarySearchDecision,
    StaticPermissionSource as PrivStaticPermissionSource,
};
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_departures::events::destruction_regeneration::DestructionProgress;
use np_rules_events_departures::host::EventsDeparturesHost;
use np_rules_events_domains::damage::DamageProgress;
use np_rules_events_domains::counters::ResolvedCounterLeg;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::events::zone::ZoneProgress;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_layers::CopyValues;
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::damage::{ReplacementChoice, ReplacementSelection};
use np_rules_state_data::events::departures::PaidDepartureKind;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId, TriggerSpec};
use np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind;
use np_rules_state_data::scheduler::{ExtraCombatScheduleKind, StackEntry};
use np_rules_state_data::state::{Card, ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::types::{
    AdmittedInstruction, BoundAbilityBody, EffectProgress, ExtendedReduction, MatchContext,
    PaymentQuote, ReadStage, ResolutionPaymentAnswer, TargetContext,
};

/// Upward runtime hooks required by [`EffectsBoardAdapter`](crate::EffectsBoardAdapter).
pub trait EffectsBoardCallbacks: Sized {
    /// Host implementation for `np-rules-state`.
    type StateHost: StateHost;
    /// Host implementation for `np-rules-layers`.
    type LayerHost: LayerHost;
    /// Host implementation for `np-rules-combat` (including attachments).
    type CombatHost: CombatHost;
    /// Host implementation for `np-rules-events-core`.
    type EventsCoreHost: EventsCoreHost;
    /// Host implementation for `np-rules-events-domains`.
    type EventsDomainsHost: EventsDomainsHost;
    /// Host implementation for `np-rules-events-occurrences`.
    type EventsOccurrencesHost: EventOccurrencesHost;
    /// Host implementation for `np-rules-events-zones`.
    type EventsZonesHost: EventsZonesHost;
    /// Host implementation for `np-rules-events-departures`.
    type EventsDeparturesHost: EventsDeparturesHost;

    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &Self::LayerHost;
    fn combat_host(&self) -> &Self::CombatHost;
    fn events_core_host(&self) -> &Self::EventsCoreHost;
    fn events_domains_host(&self) -> &Self::EventsDomainsHost;
    fn events_occurrences_host(&self) -> &Self::EventsOccurrencesHost;
    fn events_zones_host(&self) -> &Self::EventsZonesHost;
    fn events_departures_host(&self) -> &Self::EventsDeparturesHost;

    // -----------------------------------------------------------------------
    // Actions
    // -----------------------------------------------------------------------
    fn actions_bind_copy_announced_target(
        &self,
        requirement: &TargetRequirement,
        x: u32,
    ) -> TargetRequirement;
    fn actions_bound_ability_body<'a>(
        &self,
        ability: &'a AbilityDefinition,
        paid: Option<&PaidCostReceipt>,
    ) -> Result<BoundAbilityBody<'a>, Error>;
    fn actions_bound_group<'a>(
        &self,
        declared: &[DeclaredTargetGroup],
        targets: &'a [Target],
        wanted: np_card_program::artifacts::action_targets::TargetGroupId,
    ) -> Result<&'a [Target], Error>;
    fn actions_bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn actions_commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<ResolutionPaymentAnswer, Error>;
    fn actions_legal_target_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<Vec<Target>, Error>;
    #[allow(clippy::too_many_arguments)]
    fn actions_rebind_copy_groups(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        authored: &[TargetGroup],
        declared: &mut [DeclaredTargetGroup],
        original: &[Target],
        copied: &[Target],
    ) -> Result<(), Error>;
    fn actions_resolution_mana_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn actions_resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool;
    fn actions_sealed_counter_prohibition(&self, entry: &StackEntry) -> bool;
    fn actions_spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)>;
    fn actions_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn actions_validate_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<usize, Error>;
    fn actions_validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        x: Option<u32>,
    ) -> Result<usize, Error>;

    // -----------------------------------------------------------------------
    // Scheduler
    // -----------------------------------------------------------------------
    fn scheduler_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32>;
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId>;
    #[allow(clippy::too_many_arguments)]
    fn scheduler_change_single_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        original: StackId,
        previous: Target,
        replacement: Target,
        any_stack_item: bool,
    ) -> Result<(), Error>;
    fn scheduler_change_stack_targets(
        &self,
        state: &mut State,
        catalog: &Catalog,
        resolver: &StackEntry,
        original: StackId,
        replacements: Vec<Target>,
    ) -> Result<bool, Error>;
    fn scheduler_copy_stack_item_during_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        parent: &StackEntry,
        original: StackId,
        targets: Option<Vec<Target>>,
    ) -> Result<Option<StackId>, Error>;
    fn scheduler_counter_context_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error>;
    fn scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error>;
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot;
    fn scheduler_decode_damage_replacement(
        &self,
        choice: &ReplacementChoice,
        selection: &Selection,
    ) -> Result<ReplacementSelection, Error>;
    fn scheduler_decode_selection_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn scheduler_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        reply: &Selection,
    ) -> Result<ZoneSelection, Error>;
    fn scheduler_expected_source_cost(
        &self,
        ability: &AbilityDefinition,
    ) -> Result<Option<(Zone, PaidDepartureKind)>, Error>;
    fn scheduler_is_first_combat_phase_of_turn(
        &self,
        state: &State,
        turn_num: u64,
        active: SeatId,
    ) -> bool;
    fn scheduler_latest_retarget_groups<'a>(
        &self,
        state: &'a State,
        stack_id: StackId,
    ) -> Option<&'a [DeclaredTargetGroup]>;
    fn scheduler_original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error>;
    fn scheduler_original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error>;
    fn scheduler_schedule_extra_combat(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        kind: ExtraCombatScheduleKind,
    ) -> Result<(), Error>;
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;

    // -----------------------------------------------------------------------
    // Runtime `effects::*` and sibling crates outside board deps
    // -----------------------------------------------------------------------
    fn eff_pending_instruction_actor(
        &self,
        pending: &np_rules_state_data::effects::PendingInstruction,
    ) -> SeatId;
    fn eff_pending_instruction_owned_path(
        &self,
        pending: &np_rules_state_data::effects::PendingInstruction,
    ) -> Option<InstructionPath>;
    fn eff_continuation_actor(
        &self,
        continuation: &np_rules_state_data::effects::EffectContinuation,
    ) -> SeatId;
    fn scheduler_seal_tomb_reply(
        &self,
        receipt: np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn scheduler_seal_effect_objects(
        &self,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<np_rules_state_data::scheduler::NativeDecisionReceipt, Error>;
    fn scheduler_committed_effect_objects_event(
        &self,
        grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<EventId, Error>;
    fn scheduler_validate_effect_objects(
        &self,
        grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn scheduler_seal_optional_effect(
        &self,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<np_rules_state_data::scheduler::NativeDecisionReceipt, Error>;
    fn scheduler_validate_optional_effect(
        &self,
        grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error>;
    fn eff_commit_counter_legs(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        legs: Vec<ResolvedCounterLeg>,
    ) -> Result<bool, Error>;
    #[allow(clippy::too_many_arguments)]
    fn eff_create_token_for(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &CardId,
        count: u32,
        recipient: Option<&RecipientRef>,
        tapped: bool,
        attacking: bool,
        cleanup: Option<TokenCleanup>,
    ) -> Result<EffectProgress, Error>;
    fn eff_current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<AdmittedInstruction<'a>>, Error>;
    fn eff_enqueue_reflexive_after(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        committed_cause: Option<EventId>,
    ) -> Result<bool, Error>;
    fn eff_execute_child_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<EffectProgress, Error>;
    fn eff_execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn eff_finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: DamageProgress,
    ) -> Result<EffectProgress, Error>;
    fn eff_finish_sweep_destruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        progress: DestructionProgress,
    ) -> Result<EffectProgress, Error>;
    fn eff_finish_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error>;
    fn eff_finish_zone_change_with_attachment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
        progress: ZoneProgress,
        attachment: Option<np_rules_combat::attachments::PreparedAuraAttachment>,
    ) -> Result<EffectProgress, Error>;
    fn eff_has_terminal_source_move(&self, tail: &[Operation]) -> bool;
    fn eff_instruction_target_bindings<'a>(
        &self,
        catalog: &'a Catalog,
        ability: Option<&'a AbilityDefinition>,
        entry: &'a StackEntry,
    ) -> Result<Vec<&'a TargetRequirement>, Error>;
    fn eff_movement_proposals(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
    ) -> Result<Vec<ZoneProposal>, Error>;
    fn eff_next_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a Operation>, Error>;
    fn eff_ordinary_zone_options(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        proposals: &[ZoneProposal],
    ) -> Result<ZoneOptions, Error>;
    fn eff_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error>;
    fn eff_publish_draws_to(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<(), Error>;
    fn eff_reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn eff_resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error>;
    fn eff_resolve_live_event_object(
        &self,
        state: &State,
        entry: &StackEntry,
        reference: EventObjectRef,
        purpose: &str,
    ) -> Result<Option<ObjectRef>, Error>;
    fn eff_single_declared_target_group_len(
        &self,
        entry: &StackEntry,
    ) -> Result<Option<usize>, Error>;
    fn eff_source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn eff_start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
        path: &InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn eff_target_bindings<'a>(
        &self,
        catalog: &'a Catalog,
        ability: Option<&'a AbilityDefinition>,
        entry: &'a StackEntry,
    ) -> Result<Vec<&'a TargetRequirement>, Error>;
    fn eff_grouped_player_hit(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error>;
    fn eff_player_hit(
        &self,
        state: &State,
        entry: &StackEntry,
        self_combat: bool,
    ) -> Result<(ObjectRef, SeatId), Error>;
    fn eff_static_uncounterable(
        &self,
        state: &State,
        catalog: &Catalog,
        target_entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn scheduler_schedule_copy_token_cleanup(
        &self,
        state: &mut State,
        token: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: DelayedCleanupKind,
        source: Option<np_rules_state_data::scheduler::TurnGrantSource>,
    ) -> Result<u64, Error>;
    fn eff_validate_resolution_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn eff_bestow_resolution_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<TargetRequirement>, Error>;

    // Non-board sibling effect crates (`library`, `rules`, `dispatch`)
    fn sib_conditional_counter_begin_dynamic(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
        generic_amount: u32,
    ) -> Result<EffectProgress, Error>;
    fn sib_conditional_counter_result_due(
        &self,
        state: &State,
        entry: &StackEntry,
        price: u32,
        paid_only: bool,
    ) -> bool;
    #[allow(clippy::too_many_arguments)]
    fn sib_delayed_schedule_cleanup_for_kind(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        objects: &[ObjectRef],
        kind: DelayedCleanupKind,
        cause: EventId,
        spec: Option<TriggerSpec>,
    ) -> Result<np_rules_effects_core::host::ScheduledCleanup, EventError>;
    #[allow(clippy::too_many_arguments)]
    fn sib_delayed_schedule_token_cleanup(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        created: &[ObjectRef],
        cleanup: TokenCleanup,
        cause: EventId,
        spec: Option<TriggerSpec>,
    ) -> Result<(), Error>;
    #[allow(clippy::too_many_arguments)]
    fn sib_delayed_schedule_register_reanimation_departure(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        arrival: &ZoneArrival,
        departure: &ReanimateDelayedDeparture,
    ) -> Result<(), Error>;
    fn sib_discard_hands_optional_finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        progress: DamageProgress,
    ) -> Result<EffectProgress, Error>;
    #[allow(clippy::too_many_arguments)]
    fn sib_discover_shuffle_then_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        object: ObjectRef,
        owner: SeatId,
        limit: u32,
    ) -> Result<EffectProgress, Error>;
    fn sib_draws_apnap_plan(
        &self,
        state: &State,
        seats: &[SeatId],
        amount: u32,
    ) -> Result<Vec<(SeatId, u32)>, Error>;
    fn sib_draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<EffectProgress, Error>;
    fn sib_draws_start_many(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: Vec<(SeatId, u32)>,
    ) -> Result<EffectProgress, Error>;
    fn sib_library_finish_creature_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        looked: usize,
        bottom: usize,
        into_hand: bool,
    ) -> Result<EffectProgress, Error>;
    fn sib_library_finish_search(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        owner: SeatId,
        moved: usize,
    ) -> Result<(), Error>;
    #[allow(clippy::too_many_arguments)]
    fn sib_library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        move_cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn sib_library_offer_keep_or_bottom(
        &self,
        state: &mut State,
        entry: &StackEntry,
        path: InstructionPath,
        object: ObjectRef,
    ) -> Result<EffectProgress, Error>;
    fn sib_lone_blocker_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        bound_target: Option<Target>,
        except: Option<ObjectRef>,
    ) -> Result<EffectProgress, Error>;
    fn sib_lone_blocker_slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        bound_target: Option<Target>,
    ) -> Result<Option<(SeatId, ChoiceSlot)>, Error>;
    fn sib_named_hand_cast_after_another(
        &self,
        state: &State,
        entry: &StackEntry,
        name: &str,
    ) -> Result<bool, Error>;
    fn sib_evaluate_library_search_permission(
        &self,
        state: &State,
        searcher: SeatId,
        effect_controller: SeatId,
        sources: &[PrivStaticPermissionSource],
    ) -> PrivLibrarySearchDecision;
}
