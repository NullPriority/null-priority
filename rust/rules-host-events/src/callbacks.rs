//! Callback boundary for upward calls that `np-rules-host-events` cannot satisfy
//! directly from its crate dependencies (`np-rules-state`, `np-rules-layers`,
//! `np-rules-combat`, `np-rules-events-*`).
//!
//! Covers:
//! - `StateHost`, `LayerHost`, and `CombatHost` accessors for hosted calls in
//!   `np-rules-state`, `np-rules-layers`, and `np-rules-combat`.
//! - Upward calls into `actions`, `effects` (including `delayed`), `scheduler`,
//!   and `artifacts::cost`.

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::cost::{CostSlotId, CostSpec, KickerEntryCounterSpec};
use np_card_program::artifacts::{AbilityDefinition, AbilityId, CardDefinition, CardId, ManaCost};
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_rules_combat::combat::PaidUnblockedDeparture;
use np_rules_combat::host::CombatHost;
use np_rules_events_core::host::{DelayBoundary, DelayCut, DelayedRegistration};
use np_rules_layers::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger, DelayedTriggerId};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventError, EventId, Trigger, TriggerSpec};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

/// Minimal snapshot of `scheduler::turn(state)` for delayed-boundary helpers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TurnSnapshot {
    pub number: u64,
    pub step: Step,
}

/// Upward callbacks supplied by `np-rules-native` (`rules-runtime`).
pub trait EventsHostCallbacks {
    type StateHost: StateHost;
    type LayerHost: LayerHost + 'static;
    type CombatHost: CombatHost;

    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &'static Self::LayerHost;
    fn combat_host(&self) -> &Self::CombatHost;

    // -------------------------------------------------------------------------
    // Upward calls into `actions`
    // -------------------------------------------------------------------------

    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool;

    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool;

    fn actions_validate_cast_method_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        origin: Zone,
    ) -> Result<(), Error>;

    fn actions_graveyard_flashback_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError>;

    fn actions_disguise_arrival(&self, state: &State, permanent: ObjectRef) -> Option<EventId>;

    fn actions_disguise_is_disguised_spell(&self, entry: &StackEntry) -> bool;

    fn actions_disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost>;

    fn actions_disguise_reveal_current(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError>;

    fn actions_sneak_is_cast(&self, entry: &StackEntry) -> bool;

    fn actions_sneak_proof(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<PaidUnblockedDeparture>, Error>;

    fn actions_apply_global_activation_cost_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: &ActivationSpec,
        base: ManaCost,
        declared_targets: Option<&[ObjectRef]>,
    ) -> Result<ManaCost, Error>;

    fn actions_is_temporary_black_mana_ability(&self, card: &Card, ability: &AbilityId) -> bool;

    fn actions_synthesized_intrinsic_mana_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        ability: &str,
    ) -> Option<AbilityDefinition>;

    fn actions_synthesized_intrinsic_mana_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Vec<AbilityDefinition>;

    fn actions_bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error>;

    // -------------------------------------------------------------------------
    // Upward calls into `effects` (including `effects::delayed`)
    // -------------------------------------------------------------------------

    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId>;

    fn effects_granted_definition<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a AbilityDefinition>;

    fn effects_is_case(&self, catalog: &Catalog, card: &Card) -> bool;

    fn effects_case_solve_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        condition: CaseSolveCondition,
    ) -> Result<bool, Error>;

    fn effects_cipher_authorizes_copy_cast_move(
        &self,
        state: &State,
        catalog: &Catalog,
        proposal: &ZoneProposal,
        creation: EventId,
    ) -> bool;

    fn effects_cipher_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error>;

    fn effects_day_night_enters_on_night_face(
        &self,
        state: &State,
        catalog: &Catalog,
        definition: &CardId,
        face_down: bool,
    ) -> bool;

    fn effects_day_night_on_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), Error>;

    fn effects_reconcile_static_ascend(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error>;

    fn effects_earthbend_record_zone_arrivals(&self, state: &mut State, arrivals: &[ZoneArrival]);

    fn effects_reconcile_attached_source_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        cause: EventId,
    ) -> Result<(), Error>;

    fn effects_reconcile_departed_attachment_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ZoneArrival],
    ) -> Result<(), Error>;

    fn effects_spell_names_record_cast(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), Error>;

    fn effects_effective_tap_mana_multiplier(
        &self,
        state: &State,
        controller: SeatId,
        is_basic_land: bool,
        excluded: &[ObjectRef],
    ) -> Result<u32, Error>;

    fn effects_temporary_activation_active(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error>;

    fn effects_throne_validate_entry_option(
        &self,
        state: &State,
        catalog: &Catalog,
        options: &ZoneOptions,
        proposals: &[ZoneProposal],
    ) -> Result<(), Error>;

    fn delayed_valid_created_token_group(
        &self,
        state: &State,
        spec: &TriggerSpec,
        cause: EventId,
        referred: &[ObjectRef],
    ) -> bool;

    fn delayed_prepare_actual_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<DelayBoundary, EventError>;

    fn delayed_prepare_attack_boundary(
        &self,
        state: &State,
        event: EventId,
    ) -> Result<DelayBoundary, EventError>;

    fn delayed_prepare_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        boundary: DelayBoundary,
    ) -> Result<DelayCut, EventError>;

    fn delayed_prepare_spell_cast_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        cast_event: EventId,
        turn: u64,
        caster: SeatId,
        facts: &CharacteristicFacts,
    ) -> Result<DelayCut, EventError>;

    fn delayed_prepare_arrival_cut(
        &self,
        state: &State,
        rows: &[DelayedTrigger],
        event: EventId,
    ) -> Result<(DelayCut, Option<ObjectRef>), EventError>;

    fn delayed_new_registered(
        &self,
        state: &State,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        registration: DelayedRegistration,
        exact_linked: bool,
    ) -> Result<DelayedTrigger, EventError>;

    fn delayed_new_legacy(
        &self,
        id: DelayedTriggerId,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> DelayedTrigger;

    fn delayed_validate_receipt(
        &self,
        delay: &DelayedTrigger,
        last_event: EventId,
    ) -> Result<(), EventError>;

    fn delayed_proves_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
    ) -> bool;

    fn delayed_proves_spell_cast_firing(
        &self,
        delay: &DelayedTrigger,
        state: &State,
        boundary: EventId,
        clock: DelayClock,
        referred: &[ObjectRef],
    ) -> bool;

    fn delayed_proves_arrival_firing(
        &self,
        state: &State,
        delay: &DelayedTrigger,
        boundary: EventId,
        referred: &[ObjectRef],
    ) -> bool;

    fn delayed_valid_reanimation_cut(&self, delay: &DelayedTrigger, state: &State) -> bool;

    // -------------------------------------------------------------------------
    // Upward calls into `scheduler`
    // -------------------------------------------------------------------------

    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId>;

    fn scheduler_active_player(&self, state: &State) -> SeatId;

    fn scheduler_turn(&self, state: &State) -> TurnSnapshot;

    fn scheduler_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger>;

    fn scheduler_original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error>;

    fn scheduler_miracle_is_permission(&self, ability: &AbilityDefinition) -> bool;

    fn scheduler_miracle_permission_ability_id<'a>(
        &self,
        catalog: &'a Catalog,
        card: &str,
    ) -> Option<&'a str>;

    fn scheduler_miracle_revealed(
        &self,
        state: &State,
        controller: SeatId,
        source: ObjectRef,
        card: &str,
        cause: EventId,
    ) -> bool;

    fn scheduler_miracle_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error>;

    fn scheduler_suspend_is_permission(&self, ability: &AbilityDefinition) -> bool;

    fn scheduler_suspend_permission<'a>(
        &self,
        catalog: &'a Catalog,
        definition: &str,
    ) -> Option<&'a AbilityDefinition>;

    fn scheduler_suspend_upkeep_candidates(
        &self,
        state: &State,
        active: SeatId,
    ) -> Vec<(ObjectRef, u32)>;

    fn scheduler_suspend_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error>;

    fn scheduler_cascade_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cast: EventId,
    ) -> Result<(), Error>;

    fn scheduler_cascade_is_trigger(&self, trigger: &Trigger) -> bool;

    fn scheduler_cascade_validate_trigger(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error>;

    fn scheduler_permits_foreign_exile_placement(
        &self,
        quote: &ChildQuote,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool;

    // -------------------------------------------------------------------------
    // Upward calls into `artifacts::cost`
    // -------------------------------------------------------------------------

    fn artifacts_kicker_counters_for(
        &self,
        spec: &KickerEntryCounterSpec,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error>;

    fn artifacts_paid_cost_validate_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error>;

    fn artifacts_paid_cost_checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error>;
}
