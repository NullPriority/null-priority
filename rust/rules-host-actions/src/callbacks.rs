//! Minimal upward callback boundary for `np-rules-host-actions`.
//!
//! Supplies:
//! - Direct-dependency host references (`StateHost`, `LayerHost`, `CombatHost`,
//!   `EventsCoreHost`, `EventOccurrencesHost`, `EventsZonesHost`,
//!   `EventsDomainsHost`) and the concrete `ProvisionalCast` type.
//! - Only true upward calls into `effects`, `scheduler`, `rules_profile`, and
//!   small runtime-only `artifacts` helpers that live in `np-rules-native`.

use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, FixedAlternatePayment,
};
use np_card_program::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardFaceDefinition, CardFaceRef, ManaColor, ManaCost,
};
use np_rules_actions_casting::host as ch;
use np_rules_actions_targets::host as th;
use np_rules_combat::host::CombatHost;
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_layers::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_state_data::artifacts::cost::{CostDeclaration, PaidCostReceipt, PaidObjectCost};
use np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{DepartureReceipt, EventId, EventKind, PaidDepartureKind, ZoneArrival};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::{StackEntry, StackObject};
use np_rules_state_data::state::{Card, FaceState, ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

/// Upward callbacks supplied by `np-rules-native` (`rules-runtime`) to
/// [`crate::ActionsAdapter`].
pub trait ActionsHostCallbacks {
    type StateHost: StateHost;
    type LayerHost: LayerHost + 'static;
    type CombatHost: CombatHost;
    type EventsCoreHost: EventsCoreHost;
    type EventsOccurrencesHost: EventOccurrencesHost;
    type EventsZonesHost: EventsZonesHost;
    type EventsDomainsHost: EventsDomainsHost;
    type ProvisionalCast: Send + Sync + 'static;

    // -------------------------------------------------------------------------
    // Direct-dependency host accessors
    // -------------------------------------------------------------------------

    fn state_host(&self) -> &Self::StateHost;
    fn layer_host(&self) -> &'static Self::LayerHost;
    fn combat_host(&self) -> &Self::CombatHost;
    fn events_core_host(&self) -> &Self::EventsCoreHost;
    fn events_occurrences_host(&self) -> &Self::EventsOccurrencesHost;
    fn events_zones_host(&self) -> &Self::EventsZonesHost;
    fn events_domains_host(&self) -> &Self::EventsDomainsHost;

    // -------------------------------------------------------------------------
    // Rules profile flags
    // -------------------------------------------------------------------------

    fn is_state_authority(&self, state: &State) -> bool;
    fn target_announcements_before_payment(&self, state: &State) -> bool;

    // -------------------------------------------------------------------------
    // Small runtime-only `artifacts` helpers
    // -------------------------------------------------------------------------

    fn blocked_by_target_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: Option<ObjectRef>,
        source_stack: Option<StackId>,
        target_card: &Card,
        target_facts: &CharacteristicFacts,
        source_facts: Option<&CharacteristicFacts>,
    ) -> Result<bool, Error>;

    fn validate_life_payment_receipt(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error>;

    fn validate_required_colored_mana(
        &self,
        spent: ManaPool,
        declaration: &CostDeclaration,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error>;

    fn validate_paid_cost_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error>;

    fn checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error>;

    fn spell_ability<'a>(
        &self,
        definition: &'a CardDefinition,
    ) -> Option<&'a AbilityDefinition>;

    fn bound_fixed_alternate<'a>(
        &self,
        definition: &'a CardDefinition,
        spell: &'a AbilityDefinition,
    ) -> Option<(&'a AlternativeCastCondition, &'a FixedAlternatePayment)>;

    fn graveyard_payment<'a>(
        &self,
        definition: &'a CardDefinition,
        spell: &'a AbilityDefinition,
    ) -> Option<(ManaCost, u32, Option<CardFaceDefinition>, Option<ActivationSpec>)>;

    // -------------------------------------------------------------------------
    // Upward calls into `effects`
    // -------------------------------------------------------------------------

    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId>;

    fn effects_payment_modifiers(
        &self,
        state: &State,
        actor: SeatId,
        authored: Option<&CostSpec>,
    ) -> Vec<CostPaymentModifier>;

    fn effects_active_static_payment_grants(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: &Card,
        face: FaceState,
        method: CastMethod,
    ) -> Result<Vec<StaticCastPaymentSource>, Error>;

    fn effects_controller_at_payment(
        &self,
        state: &State,
        at: EventId,
        source: ObjectRef,
    ) -> Option<SeatId>;

    #[allow(clippy::too_many_arguments)]
    fn effects_static_payment_record_paid(
        &self,
        state: &mut State,
        actor: SeatId,
        spell: ObjectRef,
        ability: &str,
        arrival_event: EventId,
        static_payments: &[StaticCastPaymentSource],
        cost: Option<&CostSpec>,
        paid_modifiers: &[PaidObjectCost],
        convoke: &[(ObjectRef, Option<ManaColor>)],
    ) -> Result<(), Error>;

    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool;

    fn effects_temporary_activation_def<'a>(
        &self,
        catalog: &'a Catalog,
        ability: &str,
    ) -> Option<&'a AbilityDefinition>;

    fn effects_temporary_activation_active<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        source: ObjectRef,
    ) -> Result<Vec<&'a AbilityDefinition>, Error>;

    fn effects_can_activate_equip_at_instant(
        &self,
        state: &State,
        controller: SeatId,
        permissions: &[ch::StaticPermissionSource],
    ) -> bool;

    fn effects_can_play_land_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        permissions: &[ch::StaticPermissionSource],
    ) -> bool;

    fn effects_can_play_forest_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<bool, Error>;

    fn effects_has_battlefield_top_library_land_action_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error>;

    fn effects_has_battlefield_top_library_spell_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        face: CardFaceRef<'_>,
    ) -> Result<bool, Error>;

    fn effects_may_play_own_discarded_land(
        &self,
        state: &State,
        printed: &CardDefinition,
        actor: SeatId,
        source: ObjectRef,
    ) -> bool;

    fn effects_effective_tap_mana_multiplier(
        &self,
        state: &State,
        actor: SeatId,
        is_basic_land: bool,
        permissions: &[ch::StaticPermissionSource],
    ) -> Result<u32, Error>;

    fn effects_static_mana_spending_modes(
        &self,
        state: &State,
        actor: SeatId,
        permissions: &[ch::StaticPermissionSource],
    ) -> Vec<np_card_program::permission_spec::static_permissions::StaticManaSpendingMode>;

    fn effects_can_activate_controlled_creature_as_haste(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error>;

    fn effects_controlled_planeswalker_loyalty_cap(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<u32, Error>;

    fn effects_source_has_self_loyalty_instant(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<bool, Error>;

    fn effects_cast_prohibition(
        &self,
        world: &ch::CastRuleWorld,
        caster: SeatId,
        spell: &ch::SpellQueryView,
        x_value: Option<u32>,
        x_unannounced: bool,
    ) -> Option<ch::CastProhibitionReason>;

    fn effects_cast_timing_query(
        &self,
        world: &ch::CastRuleWorld,
        caster: SeatId,
        spell: &ch::SpellQueryView,
    ) -> bool;

    fn effects_turn_manifested_face_up(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error>;

    // -------------------------------------------------------------------------
    // Upward calls into `scheduler`
    // -------------------------------------------------------------------------

    fn scheduler_active_player(&self, state: &State) -> SeatId;

    fn scheduler_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32>;

    fn scheduler_validate_locked_allocation(
        &self,
        targets: &[Target],
        minimum: usize,
        maximum: usize,
        quantity: th::QuantityRule,
        selected: &[th::AllocatedTarget],
        completeness: th::ReplyCompleteness,
    ) -> Result<th::AllocationProgress, Error>;

    fn scheduler_priority_window_clock(&self, state: &State) -> ch::WindowTime;

    fn scheduler_upkeep_completed(&self, state: &State) -> Option<bool>;

    fn scheduler_suspend_hand_timing(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<bool, Error>;

    fn scheduler_suspend_finish_exile(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        exile: ObjectRef,
        event: EventId,
    ) -> Result<(), Error>;

    fn scheduler_suspend_valid_live_count(&self, state: &State, object: ObjectRef) -> bool;

    fn scheduler_validate_child_cast_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        origin: Zone,
    ) -> Result<(), Error>;

    fn scheduler_begin_cast_placement(
        &self,
        state: &mut State,
        object: StackObject,
        declaration: &CostDeclaration,
        default_destination: Zone,
        arrival_event: EventId,
        child: Option<&ChildQuote>,
    ) -> Result<(Self::ProvisionalCast, StackId, EventId), Error>;

    fn scheduler_provisional_ids(&self, provisional: &Self::ProvisionalCast) -> (StackId, EventId);

    fn scheduler_emit_commander_flashback_locked(
        &self,
        state: &mut State,
        seat: SeatId,
        spell: ObjectRef,
        colored: [u32; 6],
        generic: u64,
    ) -> Result<(), Error>;

    fn scheduler_current_turn_events(&self, state: &State) -> Result<Vec<np_rules_state_data::events::Event>, Error>;

    fn scheduler_child_cipher_creation_event(
        &self,
        child: &ChildQuote,
        catalog: &Catalog,
        state: &State,
    ) -> Result<Option<EventId>, Error>;

    fn scheduler_child_validate_arrival(
        &self,
        child: &ChildQuote,
        catalog: &Catalog,
        state: &State,
        event: EventId,
        object: ObjectRef,
    ) -> Result<(), Error>;

    fn scheduler_child_parent_id(&self, child: &ChildQuote) -> StackId;

    fn scheduler_child_mana(&self, child: &ChildQuote) -> np_rules_state_data::scheduler::child_cast::ChildMana;

    fn scheduler_child_permits_foreign_exile(
        &self,
        mana: np_rules_state_data::scheduler::child_cast::ChildMana,
    ) -> bool;

    // -------------------------------------------------------------------------
    // Upward wrappers for `np-rules-events-departures` and `events::library_*`
    // -------------------------------------------------------------------------

    fn events_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
    ) -> Option<&'a DepartureReceipt>;

    fn events_paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, np_rules_state_data::events::EventError>;

    fn events_paid_selected_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, np_rules_state_data::events::EventError>;

    fn events_publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, np_rules_state_data::events::EventError>;

    fn events_publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, np_rules_state_data::events::EventError>;

    fn events_publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        library_owner: SeatId,
        kind: np_rules_state_data::events::library_results::LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, np_rules_state_data::events::EventError>;
}
