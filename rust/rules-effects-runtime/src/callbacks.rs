//! Compact upward callback trait for `np-rules-effects-runtime`.
//!
//! Exposes the existing sub-host getters (`StateHost`, `LayerHost`, `CombatHost`,
//! `EventsCoreHost`, `EventOccurrencesHost`, `EventsZonesHost`, `EventsDomainsHost`,
//! and `EffectsBoardCallbacks`), plus ONLY the true upward calls into `actions::*`,
//! `scheduler::*`, and runtime-only helpers outside this crate's dependencies.

#![allow(clippy::all)]

use std::ops::Range;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::cost::ModeId;
use np_card_program::artifacts::instruction::{CastPermissionGrant, MixedOwnerDestination, Operation};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{AbilityDefinition, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_combat::host::CombatHost;
use np_rules_effects_dispatch::host::{
    BoundAbilityBody, OpaqueValue, PaymentQuote as LPaymentQuote, TargetContext,
};
use np_rules_effects_library::host::ScryPartition as LScryPartition;
use np_rules_effects_rules::host::{
    ChildRequest as RChildRequest, ResolutionPaymentAnswer as RResolutionPaymentAnswer,
};
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_host_effects_board::EffectsBoardCallbacks;
use np_rules_layers::host::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::effects::dungeon::DungeonRoomRef;
use np_rules_state_data::events::damage::{ReplacementChoice, ReplacementSelection};
use np_rules_state_data::events::destruction_regeneration::{DestructionChoice, DestructionSelection};
use np_rules_state_data::events::triggers::Trigger;
use np_rules_state_data::events::zone::{ZoneChoice, ZoneSelection};
use np_rules_state_data::events::{Event, EventId};
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::types::TurnState;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Action, ChoiceSlot, Error, Offer, Selection, Target};

use crate::types::EffectProgress;

/// Upward callbacks required by `np-rules-effects-runtime`.
pub trait EffectsRuntimeCallbacks: Copy + Clone + Default {
    type StateHost: StateHost;
    type BoardCallbacks: EffectsBoardCallbacks + Copy + Clone + Default;

    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &dyn LayerHost;
    fn combat_host(&self) -> &dyn CombatHost;
    fn events_core_host(&self) -> &dyn EventsCoreHost;
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost;
    fn events_zones_host(&self) -> &dyn EventsZonesHost;
    fn events_domains_host(&self) -> &dyn EventsDomainsHost;
    fn board_callbacks(&self) -> Self::BoardCallbacks;

    // --- actions::* upward calls ---
    fn actions_resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn actions_commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<RResolutionPaymentAnswer, Error>;
    fn actions_bound_ability_body<'a>(
        &self,
        ability: &'a AbilityDefinition,
        paid: Option<&PaidCostReceipt>,
    ) -> Result<BoundAbilityBody<'a>, Error>;
    fn actions_bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        wanted: TargetGroupId,
    ) -> Result<&'a [Target], Error>;
    fn actions_bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn actions_count_legal_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<usize, Error>;
    fn actions_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn actions_validate_resolution_shared_types(
        &self,
        state: &State,
        catalog: &Catalog,
        authored: &[TargetGroup],
        declared: &[DeclaredTargetGroup],
        targets: &[Target],
    ) -> Result<bool, Error>;
    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn actions_disguise_reveal_current(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), Error>;
    fn actions_disguise_is_program(&self, ability: Option<&str>) -> bool;
    fn actions_disguise_spell_program(&self) -> &'static AbilityDefinition;
    fn actions_ninjutsu_execute_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;

    // --- scheduler::* upward calls ---
    fn scheduler_dungeon_announcement(
        &self,
        state: &State,
        stack: StackId,
        room: DungeonRoomRef,
    ) -> Option<(EventId, EventId, SeatId, bool)>;
    fn scheduler_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger>;
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState;
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn scheduler_child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
    ) -> Result<Option<Offer>, Error>;
    fn scheduler_child_cast_quote_declared_opaque(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
        prefix: &Selection,
    ) -> Result<OpaqueValue, Error>;
    fn scheduler_child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn scheduler_discover_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<ChildQuote>, Error>;
    fn scheduler_discover_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Vec<Offer>, Error>;
    fn scheduler_discover_quote_declared(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        prefix: &Selection,
    ) -> Result<np_rules_effects_library::host::PaymentQuote, Error>;
    fn scheduler_discover_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn scheduler_discover_cast(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn scheduler_historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        placement: &Event,
        receipt: EventId,
        initial: &[Target],
        expected: &[Target],
    ) -> bool;
    fn scheduler_restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool;
    fn scheduler_original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<EventId>;
    fn scheduler_paid_or_inherited_gift(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error>;
    fn scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error>;
    fn scheduler_counter_opponents_stack_abilities(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn scheduler_copy_stack_item_during_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        parent: &StackEntry,
        original: StackId,
        targets: Option<Vec<Target>>,
    ) -> Result<Option<StackId>, Error>;
    fn scheduler_exile_stack_spells(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<bool, Error>;
    fn scheduler_move_spell_by_effect(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
        destination: MixedOwnerDestination,
    ) -> Result<bool, Error>;
    fn scheduler_return_spell_to_hand(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error>;
    fn scheduler_granted_stack_program(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<AbilityDefinition>;
    fn scheduler_schedule_extra_turn(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<bool, Error>;
    fn scheduler_schedule_turn_skip(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<bool, Error>;
    fn scheduler_miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal>;
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn scheduler_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error>;
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot;
    fn scheduler_decode_damage_replacement(
        &self,
        choice: &ReplacementChoice,
        selection: &Selection,
    ) -> Result<ReplacementSelection, Error>;
    fn scheduler_damage_source_choice_slot(
        &self,
        candidates: &[ObjectRef],
    ) -> Result<ChoiceSlot, Error>;
    fn scheduler_decode_damage_source_choice(
        &self,
        candidates: &[ObjectRef],
        selection: &Selection,
    ) -> Result<ObjectRef, Error>;
    fn scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot;
    fn scheduler_decode_destruction_replacement(
        &self,
        choice: &DestructionChoice,
        selection: &Selection,
    ) -> Result<DestructionSelection, Error>;
    fn scheduler_optional_effect_slot(&self) -> ChoiceSlot;
    fn scheduler_decode_optional_effect(&self, selection: &Selection) -> Result<bool, Error>;
    fn scheduler_madness_cast_slot(&self) -> ChoiceSlot;
    fn scheduler_decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error>;
    fn scheduler_decode_selection_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn scheduler_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn scheduler_decode_scry_partition(
        &self,
        selection: &Selection,
        offered: &[ObjectRef],
    ) -> Result<LScryPartition, Error>;
    fn scheduler_reply_madness_cast_slot_id(&self) -> &'static str;
    fn scheduler_reply_selection_cards_slot_id(&self) -> &'static str;
    fn scheduler_receipt_seal_repeated_effect_choice(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        slot: ChoiceSlot,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn scheduler_receipt_validate_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error>;
    fn scheduler_receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error>;
    fn scheduler_receipt_seal_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<NativeDecisionReceipt, Error>;
    fn scheduler_end_cleanups_schedule(
        &self,
        state: &mut State,
        object: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind,
        live: &[SeatId],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn events_bank_play_permissions(
        &self,
        state: &mut State,
        proof: &np_rules_effects_dispatch::host::FaceUpExileProof,
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn events_departure_effective<'a>(
        &self,
        receipt: &'a np_rules_state_data::events::departures::DepartureReceipt,
    ) -> Option<&'a np_rules_state_data::layers::CharacteristicFacts>;
    fn scheduler_miracle_slot(
        &self,
        reveal: &MiracleReveal,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<ChoiceSlot, Error>;
    fn scheduler_miracle_respond(
        &self,
        reveal: &MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn actions_paid_cost_departure_for_source(
        &self,
        paid: &PaidCostReceipt,
    ) -> Option<np_rules_effects_dispatch::host::PaidSourceDeparture>;
    fn layers_active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<np_rules_effects_rules::host::ActiveAbilities<'a>>, Error>;
    fn events_commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: np_rules_events_core::subscriptions::DrawMode,
        draft: Option<np_rules_events_zones::events::zone::ZoneDraft>,
    ) -> Result<np_rules_events_domains::draw_progress::DrawResult, np_rules_state_data::events::EventError>;

    // --- events_departures callbacks (avoids extra dep in Cargo.toml) ---
    fn events_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
    ) -> Option<&'a np_rules_state_data::events::departures::DepartureReceipt>;
    fn events_publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: np_rules_state_data::events::EventKind,
    ) -> Result<EventId, np_rules_state_data::events::EventError>;
    fn events_publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, np_rules_state_data::events::EventError>;
    fn events_publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
        price: np_rules_state_data::state::PermittedPlayPrice,
        duration: np_rules_state_data::state::PlayPermissionDuration,
    ) -> Result<np_rules_effects_dispatch::host::FaceUpExileProof, np_rules_state_data::events::EventError>;
    fn events_validate_destruction_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &np_rules_state_data::events::destruction_regeneration::DestructionContinuation,
    ) -> Result<(), np_rules_state_data::events::EventError>;
    fn events_resume_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: np_rules_state_data::events::destruction_regeneration::DestructionContinuation,
        selection: DestructionSelection,
    ) -> Result<np_rules_effects_dispatch::host::DestructionProgress, np_rules_state_data::events::EventError>;

    // --- Runtime-only helpers ---
    fn runtime_execute_grant_cast_permission(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &CastPermissionGrant,
    ) -> Result<EffectProgress, Error>;
}
