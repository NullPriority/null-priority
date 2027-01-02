//! Compact upward callback trait for [`crate::EffectsFlowAdapter`].
//!
//! Exposes the 5 sub-host getters already `pub(crate)` in `np-rules-native`
//! (`CombatHost`, `EventsCoreHost`, `EventOccurrencesHost`, `EventsZonesHost`,
//! `EventsDomainsHost`) so all event/combat/attachment logic runs directly
//! inside `np-rules-host-effects-flow`, plus callbacks ONLY for upward calls
//! outside this crate's direct dependencies (`layers`, `scheduler`, `actions`,
//! and sibling `effects::*` handlers).

#![allow(unused_imports, clippy::all)]

use std::collections::BTreeMap;
use std::ops::Range;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::cost::{CostSlotId, ModeId};
use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::instruction::*;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::*;
use np_card_program::artifacts::private_selection::LandSelector;
use np_card_program::artifacts::quantity::*;
use np_card_program::artifacts::recipient::*;
use np_card_program::artifacts::token_die::D20TokenResult;
use np_card_program::artifacts::*;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier, SourceContinuitySnapshot};
use np_rules_combat::host::CombatHost;
use np_rules_layers::host::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_departures::host::EventsDeparturesHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::attack_obligations::BlockingRequirement;
use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
use np_rules_state_data::effects::choose_mana::ChooseManaRequest;
use np_rules_state_data::effects::counter_kind_choice::Rule;
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTriggerId};
use np_rules_state_data::effects::discover::{DiscoverMove, DiscoverRequest};
use np_rules_state_data::effects::dungeon::{DungeonId, DungeonRoomRef};
use np_rules_state_data::effects::library::LibraryRequest;
use np_rules_state_data::effects::optional_payment::OptionalPaymentRequest;
use np_rules_state_data::effects::private_selection::hand_inspection::{HandInspectionMove, HandInspectionRequest};
use np_rules_state_data::effects::private_selection::target_library_inspection::{TargetLibraryInspectionMove, TargetLibraryInspectionRequest};
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::effects::*;
use np_rules_state_data::events::damage::ReplacementChoice;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind, QuantityDemand};
use np_rules_state_data::events::destruction_regeneration::{DeathExileMark, DestructionChoice, DestructionContinuation, DestructionProposal};
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::subscriptions::ZoneDetails;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection};
use np_rules_state_data::events::{DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues, PhaseReturn};
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::types::{CounterTargetSnapshot, TurnState};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ChampionPairKey, ExileLink, ExileLinkLifetime, FaceState, FixtureCard, LibraryPosition,
    ManaPool, ObjectId, ObjectKind, ObjectRef, PermittedPlayPrice, PlayPermissionDuration,
    PlayerCounterName, SeatId, StackId, State, StateError, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{Action, ChoiceSlot, Error, Offer, Selection, Target, Viewer};

pub trait EffectsFlowCallbacks {
    type StateHost: StateHost;
    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &dyn LayerHost;
    fn combat_host(&self) -> &dyn CombatHost;
    fn events_core_host(&self) -> &dyn EventsCoreHost;
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost;
    fn events_zones_host(&self) -> &dyn EventsZonesHost;
    fn events_domains_host(&self) -> &dyn EventsDomainsHost;
    fn with_events_departures_host<R>(
        &self,
        f: impl FnOnce(&dyn EventsDeparturesHost) -> R,
    ) -> R;

    fn rules_optional_payment_is_payable(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error>;
    fn rules_optional_payment_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn rules_optional_payment_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<bool, Error>;
    fn rules_dungeon_announcement(
        &self,
        state: &State,
        stack: StackId,
    ) -> Option<(EventId, EventId, SeatId, bool)>;
    fn rules_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger>;
    fn rules_draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        amount: u32,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error>;
    fn rules_start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error>;
    fn rules_place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error>;
    fn rules_child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_effects_rules::host::ChildRequest,
    ) -> Result<Option<Offer>, Error>;
    fn rules_child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_effects_rules::host::ChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn rules_execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error>;
    fn rules_allows_permanent_counter_placement(
        &self,
        state: &State,
        catalog: &Catalog,
        facts: &CharacteristicFacts,
        counter: CounterKind,
    ) -> Result<bool, Error>;
    fn rules_commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &np_rules_effects_rules::host::ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<np_rules_effects_rules::host::ResolutionPaymentAnswer, Error>;
    fn rules_historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        parent: &Event,
        announcement: EventId,
        selected: &[Target],
        expected: &[Target],
    ) -> bool;
    fn rules_restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool;
    fn rules_apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn rules_original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Option<EventId>;
    fn rules_paid_or_inherited_gift(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error>;
    fn rules_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        requirement: &TargetRequirement,
        target: &Target,
        context: np_rules_effects_rules::host::MatchContext,
    ) -> Result<bool, Error>;
    fn rules_uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn rules_scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
    ) -> Result<bool, Error>;
    fn rules_counter_payment_decline(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
        exile: bool,
        record_snapshot: bool,
    ) -> Result<bool, Error>;
    fn lib_apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn lib_stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn lib_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn lib_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error>;
    fn lib_miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal>;
    fn lib_place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<(), Error>;
    fn lib_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: np_rules_effects_library::host::MatchContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn lib_current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<np_rules_effects_library::host::AdmittedInstruction<'a>>, Error>;
    fn lib_operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn lib_enter_branch(
        &self,
        operation: &Operation,
        current: &InstructionPath,
        branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error>;
    fn lib_execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error>;
    fn lib_bindings_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &RecipientRef,
        msg: &'static str,
    ) -> Result<Vec<SeatId>, Error>;
    fn lib_normalized_prepare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<np_rules_effects_library::host::PreparedCanonicalEffect>, Error>;
    fn lib_source_death_counter_amount(
        &self,
        state: &State,
        entry: &StackEntry,
        counter: CounterKind,
    ) -> Result<u32, Error>;
    fn lib_entrant_power_subject(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn lib_entry_stats(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(i32, i32), Error>;
    fn lib_choose_option_hand_surplus_receipt(
        &self,
        state: &State,
        entry: &StackEntry,
        drawn: usize,
        required_opponent: Option<SeatId>,
    ) -> Result<u32, Error>;
    fn lib_child_cast_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<ChildQuote>, Error>;
    fn lib_decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error>;
    fn lib_child_cast_declare_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
    ) -> Result<Vec<Offer>, Error>;
    fn lib_child_cast_quote_declared_action(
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
    ) -> Result<np_rules_effects_library::host::PaymentQuote, Error>;
    fn lib_child_cast_commit_declared_action(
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
    ) -> Result<(), Error>;
    fn lib_child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn lib_source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn lib_reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn lib_enqueue_reflexive_operation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<(), Error>;
    fn lib_reveal_until_begin_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<np_rules_effects_library::library::LibraryProgress, Error>;
    fn lib_replies_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn lib_replies_decode_scry_partition(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
    ) -> Result<np_rules_effects_library::host::ScryPartition, Error>;
    fn disp_actions_bound_ability_body<'a>(&self,  ability: &'a AbilityDefinition, paid: Option<&np_rules_state_data::actions::PaidCostReceipt>,) -> Result<np_rules_effects_dispatch::host::BoundAbilityBody<'a>, Error>;
    fn disp_actions_bound_group<'a>(&self,  groups: &[DeclaredTargetGroup], targets: &'a [Target], wanted: TargetGroupId,) -> Result<&'a [Target], Error>;
    fn disp_actions_bound_mode_parts_for_entry<'a>(&self,  ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Vec<np_rules_effects_dispatch::host::BoundAbilityBody<'a>>, Error>;
    fn disp_actions_count_legal_targets(&self,  state: &State, catalog: &Catalog, context: np_rules_effects_dispatch::host::TargetContext, requirement: &TargetRequirement,) -> Result<usize, Error>;
    fn disp_actions_disguise_reveal_current(&self,  state: &mut State, departing: Option<&[SeatId]>,) -> Result<(), Error>;
    fn disp_actions_disguise_spell_program(&self) -> &'static AbilityDefinition;
    fn disp_actions_ninjutsu_execute_ninjutsu_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_actions_resolution_mana_slots(&self,  state: &State, catalog: &Catalog, request: &ResolutionManaRequest,) -> Result<Vec<ChoiceSlot>, Error>;
    fn disp_actions_target_is_legal(&self,  state: &State, catalog: &Catalog, context: np_rules_effects_dispatch::host::TargetContext, requirement: &TargetRequirement, target: &Target,) -> Result<bool, Error>;
    fn disp_actions_validate_resolution_shared_types(&self,  state: &State, catalog: &Catalog, authored: &[TargetGroup], declared: &[DeclaredTargetGroup], targets: &[Target],) -> Result<bool, Error>;
    fn disp_admission_is_fixed_discard_x_activation(&self, ability: &AbilityDefinition, min_x: u16, color: ManaColor) -> bool;
    fn disp_admission_is_named_hand_cast_win(&self, ability: &AbilityDefinition, operation: &Operation) -> bool;
    fn disp_airbend_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, subjects: AirbendSubjects,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_airbend_publish_permissions(&self,  state: &mut State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<(), Error>;
    fn disp_amounts_committed_cast_mana_value(&self, state: &State, entry: &StackEntry) -> Result<u32, Error>;
    fn disp_amounts_magnitude(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error>;
    fn disp_amounts_signed_value(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<i32, Error>;
    fn disp_amounts_snapshot_maximum_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity,) -> Result<np_rules_effects_dispatch::host::QuantitySnapshot, Error>;
    fn disp_amounts_token_quantity(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error>;
    fn disp_attached_permanent_add_counters_after_source_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, counter: CounterKind, amount: u32,) -> Result<bool, Error>;
    fn disp_attached_permanent_add_counters_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, counter: CounterKind, amount: u32,) -> Result<Vec<np_rules_effects_dispatch::host::CounterReceipt>, Error>;
    fn disp_attached_permanent_apply_bound_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<bool, Error>;
    fn disp_attached_permanent_enchanted_creature_for_move(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ObjectRef>, Error>;
    fn disp_attached_permanent_live_or_departed_attached_creature(&self,  state: &State, catalog: &Catalog, source: ObjectRef,) -> Result<Option<ObjectRef>, Error>;
    fn disp_attached_permanent_prepare_enchanted_fight(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: Option<u8>,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error>;
    fn disp_attached_permanent_regenerate_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error>;
    fn disp_attached_permanent_resolve_attached_permanent(&self,  state: &State, catalog: &Catalog, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<Option<ObjectRef>, Error>;
    fn disp_attached_permanent_tap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error>;
    fn disp_attached_permanent_transformed_aura_return_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn disp_attached_permanent_untap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error>;
    fn disp_attack_milestone_threshold_met(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn disp_attack_modifiers_modify_attackers_with_artifact_entry_bonus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, base: &Modifier, bonus: &Modifier,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_attack_modifiers_other_creatures_attacking_opponents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_basic_land_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::basic_land_type::Request>, Error>;
    fn disp_batch_bound_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Option<SeatId>, Error>;
    fn disp_batch_canonical_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, effect: &CanonicalEffect, cause: Option<EventId>,) -> Result<Option<np_rules_effects_dispatch::host::PreparedCanonicalEffect>, Error>;
    fn disp_batch_canonical_prepare_creature_cohort(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<DamageProposal>, Error>;
    fn disp_batch_damage_source_or(&self, state: &State, catalog: &Catalog, entry: &StackEntry, missing: &str) -> Result<DamageSource, Error>;
    fn disp_batch_destruction_event_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch, cause: Option<EventId>,) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, Error>;
    fn disp_batch_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_batch_token_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Option<&RecipientRef>,) -> Result<Vec<SeatId>, Error>;
    fn disp_bindings_battlefield_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate,) -> Result<Vec<SeatId>, Error>;
    fn disp_bindings_blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn disp_bindings_bound_entry_controller(&self, state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error>;
    fn disp_bindings_bound_object_controller(&self,  state: &State, entry: &StackEntry, object: ObjectRef,) -> Result<Option<SeatId>, Error>;
    fn disp_bindings_bound_player_set(&self,  state: &State, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Vec<SeatId>, Error>;
    fn disp_bindings_bound_target_group<'a>(&self, entry: &'a StackEntry, group: u16) -> Result<&'a [Target], Error>;
    fn disp_bindings_current_bound_target(&self,  state: &State, entry: &StackEntry, slot: usize,) -> Result<Option<Target>, Error>;
    fn disp_bindings_declared_target_groups<'a>(&self, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error>;
    fn disp_bindings_event_counter_object(&self,  state: &State, entry: &StackEntry, binding: EventCounterBinding,) -> Option<ObjectRef>;
    fn disp_bindings_event_plus_one_counter_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, amount: np_card_program::artifacts::instruction::EventPlusOneCounterAmount,) -> Result<Option<(ObjectRef, u32)>, Error>;
    fn disp_bindings_legal_bound_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error>;
    fn disp_bindings_legal_target_object(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize,) -> Result<Option<ObjectRef>, Error>;
    fn disp_bindings_live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef>;
    fn disp_bindings_paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn disp_bindings_paid_tapped_activation_source(&self, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn disp_bindings_source_facts(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<DamageSource>, Error>;
    fn disp_bindings_target_context(&self, entry: &StackEntry) -> np_rules_effects_dispatch::host::TargetContext;
    fn disp_bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error>;
    fn disp_bounded_hand_cast_execute_bounded_hand_cast(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cases_resolve_solve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cast_permissions_execute_grant_cast_permission(&self,  state: &mut np_rules_state_data::state::State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, grant: &np_card_program::artifacts::instruction::CastPermissionGrant,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cast_targeted_graveyard_execute_cast_targeted_graveyard(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: &GraveyardSpellSource, owner: GraveyardSpellOwner, payment: GraveyardSpellPayment, exile_on_graveyard: GraveyardSpellExile, mana_value_max: Option<u32>, types_any: &[CardType], subtype: Option<&str>, allow_land_play: bool, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_champion_source(&self,  state: &State, entry: &StackEntry, entering: bool,) -> Result<ObjectRef, Error>;
    fn disp_champion_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, pair: ChampionPairKey, predicate: &ObjectPredicate,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_choose_graveyard_return_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, spec: &ChooseGraveyardReturnSpec,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_choose_mana_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, amount: u32, combination: bool, colors: [bool; 5],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_choose_mana_optional_islands_request(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ChooseManaRequest>, Error>;
    fn disp_choose_option_chooseoptionrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath,) -> Result<Option<np_rules_state_data::effects::choose_option::ChooseOptionRequest>, Error>;
    fn disp_choose_option_chosen_attack(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, object: np_rules_state_data::state::ObjectRef,) -> Result< ( np_rules_state_data::events::EventId, np_rules_state_data::combat::AttackRecipient, ), Error, >;
    fn disp_choose_option_chosen_creature(&self,  state: &State, entry: &StackEntry,) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), Error>;
    fn disp_choose_option_chosen_movement(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, returning: bool,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn disp_choose_option_draw_target_opponent_hand_surplus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_choose_option_transfer_domain(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_card_program::artifacts::CounterKind>,Error>;
    fn disp_choose_option_transfer_one(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: np_card_program::artifacts::CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error>;
    fn disp_choose_untap_lands_chooseuntaplandschoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope,) -> Result<Option<np_rules_state_data::effects::choose_untap_lands::ChooseUntapLandsChoice>, Error>;
    fn disp_cipher_decline_slot(&self) -> ChoiceSlot;
    fn disp_cipher_start_copy(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cipher_start_encode(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cipher_valid_encode_departure(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, departure: &DepartureReceipt,) -> bool;
    fn disp_clash_begin(&self, state: &State, entry: &StackEntry, path: InstructionPath) -> np_rules_effects_dispatch::types::EffectProgress;
    fn disp_committed_sacrifice_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::host::SacrificeStep, Error>;
    fn disp_conditional_counter_begin(&self,  state: &State, entry: &StackEntry, slot: usize, price: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_conditional_counter_begin_dynamic(&self,  state: &State, entry: &StackEntry, slot: usize, generic_amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_conditional_counter_dynamic_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr,) -> Result<u32, Error>;
    fn disp_conditional_counter_generic_price(&self, generic_amount: u32) -> Result<ManaCost, Error>;
    fn disp_conditional_counter_is_post_counter_power_tax(&self, ability: &AbilityDefinition, groups: &[TargetGroup]) -> bool;
    fn disp_conditional_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, target: u8, condition: CreatureDestructionCondition,) -> Result<Vec<DestructionProposal>, Error>;
    fn disp_conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_connive_equipped_subject(&self,  state: &State, entry: &StackEntry,) -> Result<(ObjectRef, u32), Error>;
    fn disp_connive_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef, actor: SeatId,) -> Result<(), Error>;
    fn disp_controlled_attachment_set_controlledattachmentchoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target,) -> Result<Option<np_rules_state_data::effects::controlled_attachment_set::ControlledAttachmentChoice>, Error>;
    fn disp_controlled_attachment_set_attach_announced_pair(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_controlled_attachment_set_attach_source_aura(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_copy_retarget_copyretargetrequest_mandatory(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn disp_copy_retarget_copyretargetrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn disp_copy_retarget_copyretargetrequest_prepare_original(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn disp_copy_retarget_copyretargetrequest_prepare_source_redirect(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn disp_copy_retarget_original_for_copy(&self,  state: &State, entry: &StackEntry, source: &StackCopySource,) -> Result<Option<StackId>, Error>;
    fn disp_copy_transform_token_cleanup_due_turn(&self, state: &State, cleanup: TokenCleanup) -> u64;
    fn disp_counter_followup_counter_ability_and_destroy_source(&self,  state: &mut State, catalog: &Catalog, resolving: &StackEntry, target: StackId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_followup_counter_context_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_rules_effects_dispatch::host::CounterDestination,) -> Result<np_rules_effects_dispatch::host::CounterOutcome, Error>;
    fn disp_counter_followup_counter_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_rules_effects_dispatch::host::CounterDestination,) -> Result<np_rules_effects_dispatch::host::CounterOutcome, Error>;
    fn disp_counter_followup_execute_with_options(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath, destination: np_rules_effects_dispatch::host::CounterDestination, guard: Option<np_card_program::artifacts::instruction::CounterSpellGuard>, policy: np_rules_effects_dispatch::host::CounterFollowupPolicy,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_followup_record_snapshot(&self,  state: &mut State, resolving_id: StackId, snapshot: CounterTargetSnapshot,) -> Result<(), Error>;
    fn disp_counter_followup_spell_condition_met(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, condition: np_card_program::artifacts::instruction::CounterSpellCondition,) -> Result<bool, Error>;
    fn disp_counter_followup_target_spell_has_color(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, color: np_card_program::artifacts::ManaColor,) -> Result<bool, Error>;
    fn disp_counter_kind_choice_counterkindchoice_read(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rule: Rule,) -> Result<Option<np_rules_state_data::effects::counter_kind_choice::CounterKindChoice>, Error>;
    fn disp_counter_placement_counterremovalchoice_prepare(&self,  state: &State, entry: &StackEntry, subject: ObjectRef, up_to_three: bool,) -> Result<Option<np_rules_state_data::effects::counter_placement::CounterRemovalChoice>, Error>;
    fn disp_counter_placement_add_double_plus_counters_and_gain_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_apply_creature_clause(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, domain: &np_card_program::artifacts::action_targets::TargetGroup, action: np_card_program::artifacts::instruction::CreatureClauseAction,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_clear_opponent_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_counter_placement_controlled_creature_counter_total(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn disp_counter_placement_counter_qualified_attackers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_distribute_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_captured_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, followup: np_card_program::artifacts::instruction::CounterSetFollowup,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_controller_power_above_base_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_counter_group(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, include_source: bool, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_creature_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_double_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_place_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_place_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, counter: &PlayerCounterName, amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_execute_target_player_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_place_kinds_on_announced_groups(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_counter_placement_place_scaled_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_creature_modifiers_apply_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: CreatureCohortModifierPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_creature_modifiers_apply_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: &CreatureModifierPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_creature_modifiers_protect_countered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_creature_modifiers_set_controller_base_to_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, all_creature_types: bool,) -> Result<bool, Error>;
    fn disp_creature_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::creature_type::Request>, Error>;
    fn disp_cumulative_upkeep_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost_per_counter: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cumulative_upkeep_begin_add_mana(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:np_card_program::artifacts::ManaColor,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error>;
    fn disp_cumulative_upkeep_begin_hybrid(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, colors: [ManaColor; 2],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cumulative_upkeep_begin_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, life_per_counter: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cumulative_upkeep_begin_objects(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, unit: &OptionalPaymentCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_cumulative_upkeep_can_sacrifice(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn disp_cumulative_upkeep_units_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost: UpkeepUnitCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_damage_recipient_tokens_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_death_combat_observed_death_return(&self,  state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn disp_death_combat_own_death_damage_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error>;
    fn disp_death_returns_needs_aura_entry(&self,  state: &State, catalog: &Catalog, operation: &Operation, proposals: &[ZoneProposal],) -> bool;
    fn disp_death_returns_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_death_returns_start_aura_entry(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, proposals: &[ZoneProposal],) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error>;
    fn disp_delayed_schedule_execute_delayed_referred_object_action(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction, path: &InstructionPath,) -> Result<bool, Error>;
    fn disp_delayed_schedule_execute_schedule_delayed_trigger(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming, ability_id: &AbilityId, bind_source: bool, object_binding: Option<DelayedObjectBinding>,) -> Result<bool, Error>;
    fn disp_delayed_schedule_is_reanimation_departure(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn disp_delayed_schedule_reanimation_departure_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn disp_designations_execute_transform_operation(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_designations_execute_transform_subtype_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_designations_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn disp_designations_try_grant_citys_blessing(&self,  state: &mut State, seat: SeatId, has_active_ascend: bool,) -> Result<bool, StateError>;
    fn disp_discard_draw_up_to_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum: Option<u32>, draw_offset: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discard_hands_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, random_count: Option<u32>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discard_hands_execute_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, all_players: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discard_hands_execute_then_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discard_hands_execute_wheel(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32, greatest: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discard_hands_optional_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: OptionalHandRedrawPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_discover_execute_discover(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_draws_public_count_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_draws_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_draws_start_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_dungeon_rooms_begin(&self,  catalog: &Catalog, state: &mut State, owner: SeatId,) -> Result<np_rules_effects_dispatch::host::VentureProgress, Error>;
    fn disp_dungeon_rooms_begin_with_mode(&self,  catalog: &Catalog, state: &mut State, owner: SeatId, mode: np_rules_effects_dispatch::host::VentureMode, authority: Option<np_rules_state_data::events::EventId>,) -> Result<np_rules_effects_dispatch::host::VentureProgress, Error>;
    fn disp_dungeon_untap_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_earthbend_execute_earthbend(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: &AmountExpr,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_echo_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, price: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_exile_top_choose_execute_exile_top_and_choose_for_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u16, duration: ImpulseDuration, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_exploit_exploitrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::exploit::ExploitRequest>, Error>;
    fn disp_extra_combat_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: ExtraCombatPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_apply_exchange_permanent_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef,) -> Result<bool, Error>;
    fn disp_gain_control_apply_gain_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target_slot: u8, duration: Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>,) -> Result<bool, Error>;
    fn disp_gain_control_apply_give_control(&self,  state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ControlTarget, recipient: &RecipientRef, duration: Duration,) -> Result<bool, Error>;
    fn disp_gain_control_give_source_to_unique_maximum(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric,) -> Result<bool, Error>;
    fn disp_gain_control_set_announced_creatures(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<Vec<ObjectRef>, Error>;
    fn disp_gain_control_set_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_set_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_set_execute_paid_x_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_set_execute_role_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_set_give_other_controlled_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_gain_control_set_restore_to_owners(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, required_type: Option<np_card_program::artifacts::CardType>, nontoken_only: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_goad_detain_opposing_nonlands(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum_mana_value: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_goad_execute_creature_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::GoadCreatureScope,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_goad_execute_goad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_goad_execute_goad_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanents: &[ObjectRef], rest_of_game: bool,) -> Result<np_rules_effects_dispatch::host::GoadBatchResult, Error>;
    fn disp_graveyard_aura_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: np_rules_effects_dispatch::host::ZoneDraft,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_graveyard_aura_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_keyword_share_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, suite: CombatKeywordSuite,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_kinship_execute_kinship_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, current_path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_land_animation_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, base: LandAnimationBase, color: ManaColor, subtype: &str, keywords: &[Keyword],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_land_animation_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[Keyword],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_library_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, instruction: LibraryInstruction,) -> Result<np_rules_effects_dispatch::host::LibraryProgress, Error>;
    fn disp_library_finish_creature_window(&self,  state:&mut State, catalog:&Catalog, entry:&StackEntry, looked:usize, bottom:usize, into_hand:bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error>;
    fn disp_library_look_at_each_library_top(&self,  state: &mut State, _catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_library_mill_enchanted_player_by_graveyard_arrivals(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_library_reveal_each_top_lose_mana_value_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_library_reveal_top_draw_if_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_library_piles_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_linked_exile_cohorts_battlefield_creature_sacrifice_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_linked_exile_cohorts_cast_entry_exchange_cause(&self,  entry: &StackEntry,) -> Result<np_rules_state_data::events::EventId, Error>;
    fn disp_linked_exile_cohorts_cast_entry_exchange_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_linked_exile_commit_linked_exile_setup(&self,  state: &mut State, entry: &StackEntry, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival],) -> Result<bool, Error>;
    fn disp_linked_exile_committed_subtype_draw(&self, state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error>;
    fn disp_linked_exile_finish_subtype_counter_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], subtype: &str, counter: &LinkedEntryCounter,) -> Result<(), Error>;
    fn disp_linked_exile_grant_arrival_keyword(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], keyword: np_card_program::artifacts::Keyword,) -> Result<(), Error>;
    fn disp_linked_exile_linked_exile_setup_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_linked_exile_owner_return_proposals(&self,  state: &State, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_linked_exile_place_return_entry_counters(&self,  state: &mut State, catalog: &Catalog, arrivals: &[ZoneArrival], entry_counters: &[LinkedEntryCounter], cause: Option<EventId>,) -> Result<(), Error>;
    fn disp_linked_exile_start_linked_exile_setup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_lone_blocker_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, except: Option<ObjectRef>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_mana_op_execute_entry_land_subtype(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:ManaColor,subtype:&str,) -> Result<Option<np_rules_effects_dispatch::host::ManaEffectOutcome>, Error>;
    fn disp_mana_op_execute_for_recipient(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: ManaColor, amount: &AmountExpr, retain_until: ManaRetention, spend_restriction: Option<ManaSpendRestriction>, recipient: np_rules_effects_dispatch::host::ManaRecipient,) -> Result<Option<np_rules_effects_dispatch::host::ManaEffectOutcome>, Error>;
    fn disp_manifest_execute_manifest_dread(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<ObjectRef>, cause: Option<EventId>,) -> Result<np_rules_effects_dispatch::host::ManifestDreadResult, Error>;
    fn disp_manifest_execute_manifest_top(&self,  state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, cause: Option<EventId>,) -> Result<Option<np_rules_effects_dispatch::host::ManifestResult>, Error>;
    fn disp_manifest_execute_manifest_top_attach_source_as_aura(&self,  state: &mut State, catalog: &Catalog, source: Option<ObjectRef>, controller: SeatId, cause: Option<EventId>,) -> Result<bool, Error>;
    fn disp_manifest_place_manifest_result_counters(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, result: np_rules_effects_dispatch::host::ManifestResult, count: u32,) -> Result<(), Error>;
    fn disp_manifest_target_controller(&self, state: &State, catalog:&Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<SeatId>, Error>;
    fn disp_modal_occurrence_active<'a>(&self,  catalog: &'a Catalog, ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Option<np_rules_effects_dispatch::host::Occurrence<'a>>, Error>;
    fn disp_modal_occurrence_frame(&self, catalog: &Catalog, entry: &StackEntry) -> Result<Option<StackEntry>, Error>;
    fn disp_modal_occurrence_legal(&self, catalog: &Catalog, state: &State, scoped: &StackEntry) -> Result<bool, Error>;
    fn disp_mode_body_at<'body>(&self,  bodies: &[np_rules_effects_dispatch::host::AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'body>>, Error>;
    fn disp_mode_body_at_checked_occurrence<'body>(&self,  bodies: &[np_rules_effects_dispatch::host::AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'body>>, Error>;
    fn disp_modifiers_attach_entry_to_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error>;
    fn disp_modifiers_attach_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, target: ObjectRef, purpose: np_rules_effects_dispatch::host::AttachmentPurpose<'_>,) -> Result<bool, Error>;
    fn disp_modifiers_attach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error>;
    fn disp_modifiers_attach_source_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_modifiers_attach_target_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, to_source: bool,) -> Result<bool, Error>;
    fn disp_modifiers_attach_target_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<bool, Error>;
    fn disp_modifiers_double_target_power_by_announced_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_modifiers_grant_temporary_land_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: np_card_program::artifacts::continuous::TemporaryLandMana,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_modifiers_growth_of_turned_face_up_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32,) -> Result<bool, Error>;
    fn disp_modifiers_modify_bound_attacker_dynamic(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword],) -> Result<bool, Error>;
    fn disp_modifiers_modify_bound_entry_object(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error>;
    fn disp_modifiers_modify_counted_attacker(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: np_card_program::artifacts::instruction::AttackerCount,) -> Result<bool, Error>;
    fn disp_modifiers_modify_power_cost_permanent(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error>;
    fn disp_modifiers_modify_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier,) -> Result<bool, Error>;
    fn disp_modifiers_modify_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error>;
    fn disp_modifiers_modify_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, modifier: &Modifier, condition: Option<&ObjectPredicate>,) -> Result<bool, Error>;
    fn disp_modifiers_multiply_stats(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: &np_card_program::artifacts::instruction::MultiplyStatsTarget, stat: np_card_program::artifacts::instruction::MultipliedStat, factor: u32, keywords: &[Keyword], bound_target: Option<ObjectRef>,) -> Result<bool, Error>;
    fn disp_modifiers_tap_and_unattach_enchanted_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_modifiers_unattach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_move_library_execute_move_source_to_owner_zone(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, destination: Zone, position: Option<LibraryPosition>, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_move_library_execute_move_to_owner_library(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, position: LibraryPosition, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_normalized_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error>;
    fn disp_optional_optionalmanarequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, price: &ManaCost, then_body: &[Operation], else_body: &[Operation],) -> Result<Option<np_rules_state_data::effects::optional::OptionalManaRequest>, Error>;
    fn disp_optional_optionalmanarequest_prepare_flexible(&self,  entry: &StackEntry, path: InstructionPath, cost: np_card_program::artifacts::instruction::FlexibleManaPrice,) -> Result<np_rules_state_data::effects::optional::OptionalManaRequest, Error>;
    fn disp_optional_prepare_optional_hybrid_wb_mana(&self,  entry: &StackEntry, payer: SeatId, price: &ManaCost,) -> Result<ResolutionManaRequest, Error>;
    fn disp_optional_result_available(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn disp_optional_payment_optionalpaymentrequest_is_payable(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost,) -> Result<bool, Error>;
    fn disp_optional_payment_optionalpaymentrequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, then_body: &[Operation], else_body: &[Operation], mandatory: bool,) -> Result<Option<np_rules_state_data::effects::optional_payment::OptionalPaymentRequest>, Error>;
    fn disp_optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_own_commander_execute_owned_commander_mv_draw_lose_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_own_commander_execute_return_own_commander_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_parley_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, reward: &ParleyReward,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_path_after_child_commit(&self,  catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error>;
    fn disp_path_enter_branch(&self,  operation: &Operation, path: &InstructionPath, branch: InstructionBranch,) -> Result<Option<InstructionPath>, Error>;
    fn disp_path_operation_at<'a>(&self,  catalog: &'a Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<&'a Operation, Error>;
    fn disp_path_select_branch(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error>;
    fn disp_player_hit_player_hit(&self,  state: &State, entry: &StackEntry, self_combat: bool,) -> Result<(ObjectRef, SeatId), Error>;
    fn disp_player_hit_resolve_received_combat_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, controller_gains: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_prevention_apply(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, damage_kind: DamagePreventionKind, application_group: Option<&str>, scope: Option<&DamagePreventionScope>, aftermath: Option<&ShieldAftermath>,) -> Result<bool, Error>;
    fn disp_prevention_apply_redirection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: DamageRedirectionScope, destination: DamageRedirectionDestination, maximum_damage: Option<u32>, consume_on_application: bool,) -> Result<bool, Error>;
    fn disp_prevention_apply_target_players_creature_combat(&self,  state: &mut State, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_private_selection_apnapchoice_begin_with_payments(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::host::ApnapStep, Error>;
    fn disp_private_selection_privatechoice_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_state_data::effects::private_selection::PrivateChoice, Error>;
    fn disp_private_selection_hand_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target: HandInspectionTarget, visibility: HandVisibility, chooser: HandChooser, action: HandInspectionAction, predicate: Option<&ObjectPredicate>, optional_owner_play_tax: Option<ManaCost>,) -> Result<np_rules_effects_dispatch::host::HandInspectionProgress, Error>;
    fn disp_private_selection_hand_redraw_player(&self,  state: &State, entry: &StackEntry, event_player: bool,) -> Result<Option<SeatId>, Error>;
    fn disp_private_selection_target_library_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target_slot: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool,) -> Result<np_rules_effects_dispatch::host::TargetLibraryInspectionProgress, Error>;
    fn disp_proliferate_proliferatechoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::proliferate::ProliferateChoice>, Error>;
    fn disp_proliferate_double_controller_counters(&self, state: &mut State, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_proliferate_increment_target_counter_kinds(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: Target,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_proliferate_remaining_for_creature_arrivals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<(np_card_program::artifacts::InstructionPath, usize), Error>;
    fn disp_public_object_choice_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<DestructionProposal>, Error>;
    fn disp_public_object_choice_force_sole_least(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error>;
    fn disp_public_object_choice_slot(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Option<ChoiceSlot>, Error>;
    fn disp_public_object_choice_zone_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_put_graveyard_targets_in_library_announced_player(&self, entry: &StackEntry) -> Result<SeatId, Error>;
    fn disp_put_graveyard_targets_in_library_announced_player_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_put_graveyard_targets_in_library_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, position: LibraryPosition, scope: GraveyardTargetScope, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_put_graveyard_targets_in_library_valid_announced_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<SeatId>, Error>;
    fn disp_reanimation_entry_counters(&self,  operation: &Operation, proposals: &[ZoneProposal],) -> Vec<np_rules_state_data::events::ConditionalEntryCounter>;
    fn disp_reanimation_expected_arrival(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<ObjectRef, Error>;
    fn disp_reanimation_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, operation: &Operation, expected: ObjectRef, arrivals: &[np_rules_state_data::events::ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_reanimation_is_followup_return(&self, operation: &Operation) -> bool;
    fn disp_reanimation_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_reanimation_riders_choose_returned_creature_counter(&self,  state: &State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_reanimation_riders_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider, arrivals: &[ZoneArrival],) -> Result<(), Error>;
    fn disp_reanimation_riders_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_remove_from_combat_execute_ordered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_result_draws_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, result: DrawResultSource,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_return_random_gy_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: RandomGraveyardCount, subject: RandomGraveyardSubject, subtype: Option<&str>, creature_to_battlefield: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: Option<ManaColor>, followup: ColoredHandFollowup,) -> Result<Option<np_rules_state_data::effects::reveal_colored_hand::RevealColoredHandChoice>, Error>;
    fn disp_reveal_colored_hand_execute_followup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, followup: &ColoredHandFollowup, count: usize,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_reveal_until_prefix_plan(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool,) -> Result<np_rules_effects_dispatch::host::PrefixPlan, Error>;
    fn disp_reveal_until_resolve_prefix(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, damaged_player: bool, first: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_revealed_exile_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, targeted: bool,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_scheduler_apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn disp_scheduler_copy_stack_item_during_resolution(&self,  catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>,) -> Result<Option<StackId>, Error>;
    fn disp_scheduler_counter_opponents_stack_abilities(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot;
    fn disp_scheduler_damage_source_choice_slot(&self, candidates: &[ObjectRef]) -> Result<ChoiceSlot, Error>;
    fn disp_scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot;
    fn disp_scheduler_exile_stack_spells(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<bool, Error>;
    fn disp_scheduler_move_spell_by_effect(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_card_program::artifacts::instruction::MixedOwnerDestination,) -> Result<bool, Error>;
    fn disp_scheduler_optional_effect_slot(&self) -> ChoiceSlot;
    fn disp_scheduler_placement_granted_stack_program(&self,  catalog: &Catalog, state: &State, entry: &StackEntry,) -> Option<AbilityDefinition>;
    fn disp_scheduler_return_spell_to_hand(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,) -> Result<bool, Error>;
    fn disp_scheduler_schedule_extra_turn(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error>;
    fn disp_scheduler_schedule_turn_skip(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error>;
    fn disp_scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn disp_scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState;
    fn disp_scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn disp_search_departed_name_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, at: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_search_named_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, name: String, optional: bool,) -> Result<np_rules_effects_dispatch::host::SearchNamedProgress, Error>;
    fn disp_search_named_begin_target_library(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, slot: u8, name: String, optional: bool,) -> Result<np_rules_effects_dispatch::host::SearchNamedProgress, Error>;
    fn disp_search_partition_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, partition: RevealedSearchPartition,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_seat_draw_offer_advance(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, offer: &DrawOffer) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_seat_draw_offer_slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId) -> Result<ChoiceSlot, Error>;
    fn disp_selection_targets_modify_controller_then_untap(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32, subtypes: Option<&[String]>,) -> Result<bool, Error>;
    fn disp_selection_targets_modify_target_bound_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, selector: &TargetBoundSelection, modifier: &Modifier, untap: bool,) -> Result<bool, Error>;
    fn disp_soulbond_soulbondrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::soulbond::SoulbondRequest>, Error>;
    fn disp_spell_gift_deliver(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_spell_gift_skip_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming,) -> Result<bool, Error>;
    fn disp_spell_grants_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &np_card_program::artifacts::InstructionPath, benefits: &[CastBenefit],) -> Result<(), Error>;
    fn disp_spell_names_named_hand_cast_after_another(&self,  state: &State, entry: &StackEntry, name: &str,) -> Result<bool, Error>;
    fn disp_tap_state_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tap_state_execute_freeze_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::UntapSnapshotScope,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tap_state_execute_tap_lands_and_empty_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tap_state_execute_untap_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tap_state_tap_selection_while_source_remains_tapped(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tap_state_tap_target_for_mana_value(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_target_reveal_aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot;
    fn disp_target_reveal_begin_controller_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error>;
    fn disp_target_reveal_begin_defending_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error>;
    fn disp_target_reveal_begin_top_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, prior: &EffectResultReceipt,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error>;
    fn disp_target_reveal_commit_target_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, arrivals: &[ZoneArrival],) -> Result<EffectResultReceipt, Error>;
    fn disp_target_reveal_prepare_revealed_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, revealed: np_rules_effects_dispatch::host::RevealedTop,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_target_reveal_reveal_creature_otherwise_may_bottom(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_target_reveal_reveal_land_tapped_or_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_temporary_activation_definition<'a>(&self, catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition>;
    fn disp_temporary_activation_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tempt_begin_tempt_with_ring(&self,  ring_state: &mut RingState, state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::host::TemptProgress, Error>;
    fn disp_throne_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_time_travel_timetravelchoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::time_travel::TimeTravelChoice>, Error>;
    fn disp_time_travel_adjust_all(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, add: bool, amount: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_token_die_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_token_die_start_draw(&self, state:&mut State,catalog:&Catalog,entry:&StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error>;
    fn disp_tokens_amass(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, subtype: &str, path: &np_card_program::artifacts::InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_attacking_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_copy_committed_graveyard_exiles(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], copies: np_card_program::artifacts::instruction::GraveyardExileCopies,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_copy_departed_squad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_create(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_create_attached_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, host: ObjectRef,) -> Result<bool, Error>;
    fn disp_tokens_create_by_source_counter_threshold(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, counter: np_card_program::artifacts::CounterKind, minimum: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_create_controlled_token_copies(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subjects: TokenCopyBatchSubjects,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_create_entry_x_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_create_for_controllers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, controllers: Vec<SeatId>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_create_grouped_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16,) -> Result<bool, Error>;
    fn disp_tokens_create_predefined_ability_tokens_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_create_then_attach(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId,) -> Result<(), Error>;
    fn disp_tokens_create_token_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_create_token_copy_extended(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, origin: CopySpecOrigin, copy_exception: Option<&TokenCopyException>, temporary_keywords: &[Keyword], keyword_duration: Option<TokenKeywordDuration>,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_create_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_create_with_flags_and_base_pt(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_tokens_declared_attack_actor(&self,  state: &State, entry: &StackEntry,) -> Result<Option<SeatId>, Error>;
    fn disp_tokens_declared_attack_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, attacking: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_encore_execute_encore_tokens(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_execute_choose_myriad_token_destinations(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_investigate_sequential(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, clue_token: &CardId, count: &InvestigateCount,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_player_total_count(&self,  state: &State, actor: SeatId, measure: np_card_program::artifacts::instruction::TokenPlayerMeasure,) -> Result<u32, Error>;
    fn disp_tokens_populate(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_tokens_token_base_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expression: &AmountExpr,) -> Result<i32, Error>;
    fn disp_tomb_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, room: TombChoiceRoom,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_turn_result_tap_target_player_announced_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_venture_limits_can_venture(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error>;
    fn disp_venture_wizard_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_apply_movement_life_result(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, arrivals: &[ZoneArrival],) -> Result<bool, Error>;
    fn disp_zone_results_clue_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_departure_demands(&self,  catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>,) -> Result<BTreeMap<ObjectRef, np_rules_effects_dispatch::host::DepartureDemand>, Error>;
    fn disp_zone_results_drain_after_creature_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_execute_recycle_graveyards_into_libraries(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, players: &RecipientRef, include_hand: bool, include_source: bool, nonland_only: bool, return_owned_commanders: bool, placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_exile_attacking_opponent_top(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error>;
    fn disp_zone_results_exile_controller_top_for_free_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_zone_results_exile_opponent_prefix_through_next_own_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error>;
    fn disp_zone_results_exile_opponent_top_for_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error>;
    fn disp_zone_results_exile_opponents_top_while_exiled(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_zone_results_exile_top_and_permit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: usize, graveyard_free: bool, duration: np_card_program::artifacts::library::ImpulseDuration,) -> Result<Vec<ObjectRef>, Error>;
    fn disp_zone_results_exile_top_for_combat_impulse(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, mode: np_card_program::artifacts::library::CombatImpulse,) -> Result<bool, Error>;
    fn disp_zone_results_exile_top_grant_play_and_modify_source_power(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error>;
    fn disp_zone_results_gain_returned_toughness(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, arrival: &np_rules_state_data::events::ZoneArrival,) -> Result<(), Error>;
    fn disp_zone_results_life_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], outcome: GraveyardExileLife,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_life_from_destroy_target_subtype(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_zone_results_public_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, selection: &np_card_program::artifacts::instruction::PublicZoneSelection,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_zone_results_public_moves_enters_tapped(&self,  selection: &np_card_program::artifacts::instruction::PublicZoneSelection, proposals: &[ZoneProposal],) -> Vec<ObjectRef>;
    fn disp_zone_results_retained_player_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, group: &np_card_program::artifacts::action_targets::TargetGroup, destination: Zone,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_zone_results_selected_graveyard_exiles(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u16,) -> Result<Vec<ZoneProposal>, Error>;
    fn disp_zone_results_validate_madness_cast_choice(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, exiled_object: ObjectRef, cast_instead: bool,) -> Result<Option<np_rules_state_data::events::MadnessRedirect>, Error>;
    fn disp_continuation_operation<'a>(&self, catalog: &'a Catalog, entry: &'a StackEntry, instruction_path: Option<&InstructionPath>, branch: Option<np_rules_state_data::effects::optional::OptionalBranch>) -> Result<&'a Operation, Error>;
    fn disp_validate_continuation_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, effect: &EffectContinuation) -> Result<(), Error>;
    fn disp_private_choice_expose_look(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, entry: &StackEntry) -> Result<(), Error>;
    fn disp_private_choice_needs_choice(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn disp_private_choice_commit_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_private_choice_commit_empty_remainder(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error>;
    fn disp_hand_inspection_apply_side_effects(&self, state: &mut State, entry: &StackEntry, progress: &np_rules_effects_dispatch::host::HandInspectionProgress) -> Result<(), Error>;
    fn disp_state_execute_monarch(&self, state: &mut State, catalog: &Catalog, designations: &mut np_rules_state_data::effects::designations::DesignationState, player: SeatId, entry: Option<&StackEntry>) -> Result<bool, Error>;
    fn disp_optional_request_prepare_simple(&self, entry: &StackEntry, optional: &np_card_program::artifacts::recipient::OptionalControlled, actor: SeatId) -> Result<np_rules_state_data::effects::optional::OptionalRequest, Error>;
    fn disp_tempt_begin_with_ring_state(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, ring_state: &mut RingState) -> Result<np_rules_effects_dispatch::host::TemptProgress, Error>;
    fn disp_scheduler_schedule_end_cleanup(&self, state: &mut State, object: ObjectRef, controller: SeatId, due_turn: u64, kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind, live: &[SeatId]) -> Result<(), StateError>;
    fn rules_execute_grant_cast_permission(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: &CastPermissionGrant) -> Result<np_rules_effects_rules::EffectProgress, Error>;
    fn lib_receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error>;
    fn lib_reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        cards: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error>;
    fn lib_reveal_until_resolve_prefix_damaged(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        damaged_player: bool,
        top: bool,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_reveal_until_prefix_plan_damaged(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        damaged_player: bool,
    ) -> Result<np_rules_effects_library::host::PrefixPlan, Error>;
    fn lib_private_selection_matches_land_selector(
        &self,
        definition: &CardDefinition,
        selector: Option<&LandSelector>,
    ) -> bool;
    fn lib_amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool;
    fn lib_bindings_bound_target_group(
        &self,
        entry: &StackEntry,
        group: u16,
    ) -> Result<Vec<Target>, Error>;
    fn lib_bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        players: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error>;
    fn lib_bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error>;
    fn lib_library_mill(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        player: &np_card_program::artifacts::library::MillPlayer,
        count: u16,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_library_reveal_each_top_lose_mana_value_to_hand(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn lib_library_mill_enchanted_player_by_graveyard_arrivals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        _arrivals: &[ZoneArrival],
    ) -> Result<bool, Error>;
    fn lib_library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        _position: Option<LibraryPosition>,
        cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn lib_library_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_discover_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: DiscoverRequest,
        selection: &Selection,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_discover_execute_for_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        actor: SeatId,
        max_mana_value: u32,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_venture_wizard_finish_draws(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error>;
    fn lib_venture_wizard_frame(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn lib_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn lib_token_die_draw_count(&self, state: &State, entry: &StackEntry) -> Result<u32, Error>;
    fn lib_private_selection_hand_redraw_player(
        &self,
        state: &State,
        entry: &StackEntry,
        event_player: bool,
    ) -> Result<Option<SeatId>, Error>;
    fn lib_creature_modifiers_toxic_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn lib_linked_exile_copied_subtype_return(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn lib_linked_exile_committed_subtype_draw(
        &self,
        state: &State,
        entry: &StackEntry,
        subtypes: &[String],
    ) -> Result<bool, Error>;
    fn lib_counter_placement_entered_creature_draw_committed(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> bool;
    fn lib_zone_results_departure_demands(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, np_rules_effects_library::host::DepartureDemand>, Error>;
    fn lib_modifiers_modify_all_matching_permanents_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
        modifier: &Modifier,
    ) -> Result<(), Error>;
    fn lib_tokens_create_one_definition_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        assigned: &[(SeatId, u32)],
    ) -> Result<bool, Error>;
    fn lib_tokens_create_with_flags(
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
    ) -> Result<bool, Error>;
    fn lib_tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
    ) -> Result<bool, Error>;
    fn lib_amounts_read_turn_history(
        &self,
        state: &State,
        seat: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i64>, Error>;
    fn lib_amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn lib_amounts_magnitude_with_subject_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error>;
    fn lib_amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn lib_amounts_current_turn_events<'a>(&self, state: &'a State) -> Result<Vec<&'a Event>, Error>;
    fn lib_batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        msg: &'static str,
    ) -> Result<DamageSource, Error>;
    fn lib_bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error>;
    fn lib_bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error>;
    fn lib_bindings_legal_player_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<Option<SeatId>, Error>;
    fn lib_bindings_declared_player_target(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<SeatId, Error>;
    fn lib_bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error>;
    fn lib_bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef>;
    fn lib_bank_play_permissions(
        &self,
        state: &mut State,
        proof: &np_rules_effects_library::host::ExilePlayProof,
    ) -> Result<(), EventError>;
    fn disp_state_bank_play_permissions(&self, state: &mut State, proof: &np_rules_effects_dispatch::host::FaceUpExileProof) -> Result<(), StateError>;
    fn disp_pending_held_zone_choice<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ZoneChoice>;
    fn disp_pending_actor(&self, pending: &PendingInstruction) -> SeatId;
    fn disp_private_choice_requires_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool;
    fn disp_counter_kind_choice_rule_for_operation(&self, operation: &np_card_program::artifacts::Operation) -> np_rules_state_data::effects::counter_kind_choice::Rule;
    fn lib_miracle_slot(&self, reveal: &MiracleReveal, state: &State, catalog: &Catalog, seat: SeatId) -> Result<ChoiceSlot, Error>;
    fn lib_miracle_respond(&self, reveal: &MiracleReveal, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &Selection) -> Result<(), Error>;
    fn disp_private_choice_has_nonempty_variable_window(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool;
    fn disp_pending_owned_path<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a InstructionPath>;
    fn disp_pending_resolution_mana_request<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ResolutionManaRequest>;
    fn disp_continuation_optional_effect_body<'a>(&self, cont: &EffectContinuation, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]>;
    fn disp_continuation_child_cast_offers(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<np_rules_state_data::wire::Offer>, Error>;
    fn disp_continuation_quote_child_cast(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &np_rules_state_data::wire::Offer, prefix: &Selection) -> Result<np_rules_effects_dispatch::host::PaymentQuote, Error>;
    fn disp_continuation_miracle_reveal_source(&self, cont: &EffectContinuation) -> Option<ObjectRef>;
    fn disp_continuation_choice_slots(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error>;
    fn disp_continuation_authorized_library_prompt<'a>(&self, cont: &'a EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<np_rules_effects_dispatch::host::AuthorizedLibraryPrompt<'a>>, Error>;
    fn disp_continuation_authorized_private_prompt(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<np_rules_effects_dispatch::host::AuthorizedPrivatePrompt>, Error>;
    fn disp_continuation_tomb_prompt(&self, cont: &EffectContinuation) -> Option<np_rules_effects_dispatch::host::TombPrompt>;
    fn disp_paid_cost_departure_for_source(&self, paid: &PaidCostReceipt) -> Option<np_rules_effects_dispatch::host::PaidSourceDeparture>;
    fn lib_bindings_target_context(&self, entry: &StackEntry) -> np_rules_effects_library::host::MatchContext;
    fn rules_active_source_abilities<'a>(&self, state: &'a State, catalog: &'a Catalog, object: ObjectRef) -> Result<Option<np_rules_effects_rules::host::ActiveAbilities<'a>>, Error>;
}
