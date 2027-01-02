//! Host boundary trait decoupling `np-rules-events-domains` from unextracted
//! `np-rules-native` subsystems (`layers`, `combat`, `scheduler`, `actions`,
//! `attachments`, `effects`, `state` mutations, and sibling unextracted `events` modules).
//!
//! All calls into unextracted runtime modules flow through [`EventsDomainsHost`],
//! keeping `np-rules-events-domains` pure, deterministic, `#![forbid(unsafe_code)]`,
//! and free of circular dependencies.

use crate::events::damage::PreventionAftermath;
use crate::events::{
    CommittedTapCause, CounterAmountUpdate, DamageSource, DepartureCause, DepartureDemand,
    DepartureReceipt, DrawFacts, DrawMode, EventError, EventId, EventKind, PaidDepartureKind,
    Trigger, TriggerContext, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft, ZoneOptions,
    ZoneProgress, ZoneProposal,
};
use crate::game::artifacts::activation::ActivationResult;
use crate::game::artifacts::cost::CostSpec;
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardType, Catalog, CounterKind, ManaColor,
    ManaSpendRestriction, ObjectPredicate, QueryQuantity, TriggerEvent,
};
use crate::game::combat::AttackRecipient;
use crate::game::layers::CharacteristicFacts;
use crate::game::scheduler::{SchedulerEvent, StackEntry, Step};
use crate::game::state::{
    Card, ManaSourceLot, ObjectRef, SeatId, State, StateError, Zone,
};
use crate::game::wire::{Error, Viewer};
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::DamagePreventionScope;
use np_card_program::event_spec::Timing;
use np_rules_state_data::events::modifiers::ScopedPreventionRule;

/// Predicate matching context passed across the host boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Read stage passed to `read_quantity_wide`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Active-object attachment link returned across the host boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
}

/// Replacement rule offer metadata returned for prevention/damage replacement.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageReplacementOffer {
    pub rule: ScopedPreventionRule,
}

/// Protection check input for damage resolution.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageProtectionCheck {
    pub source: Option<ObjectRef>,
    pub colors: Vec<ManaColor>,
    pub card_types: Vec<CardType>,
    pub quality: ProtectionQuality,
}

/// Borrowed read frame pairing immutable state, catalog, and [`EventsDomainsHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    pub state: &'a State,
    pub catalog: &'a Catalog,
    pub host: &'a dyn EventsDomainsHost,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn EventsDomainsHost) -> Self {
        Self { state, catalog, host }
    }

    #[inline]
    pub fn state(&self) -> &'a State {
        self.state
    }

    #[inline]
    pub fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    #[inline]
    pub fn host(&self) -> &'a dyn EventsDomainsHost {
        self.host
    }

    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }

    #[inline]
    pub fn target_facts(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }

    #[inline]
    pub fn ability_available(&self, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        self.host.ability_available(self.state, self.catalog, source, ability)
    }

    #[inline]
    pub fn player_has_protection_from_opponents(&self, seat: SeatId) -> Result<bool, Error> {
        self.host.player_has_protection_from_opponents(self.state, self.catalog, seat)
    }
}

/// Object-safe boundary into unextracted `np-rules-native` subsystems.
pub trait EventsDomainsHost {
    // --- Core event journal / emission ---
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn event_time(
        &self,
        state: &State,
        id: EventId,
    ) -> Option<crate::events::EventTimeStamp>;
    fn emit_optional_cause(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn require_live_seat(&self, state: &State, seat: SeatId) -> Result<(), EventError>;
    fn require_optional_cause(
        &self,
        state: &State,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn require_nonzero_event(&self, id: EventId) -> Result<(), EventError>;

    // --- Sibling unextracted events modules ---
    fn departure(&self, state: &State, object: ObjectRef) -> Option<DepartureReceipt>;
    fn paid_departure(
        &self,
        state: &State,
        object: ObjectRef,
        departure_event: EventId,
        actor: SeatId,
        ability: &str,
        slot: crate::game::artifacts::cost::CostSlotId,
        kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError>;
    fn paid_selected_departure(
        &self,
        state: &State,
        object: ObjectRef,
        departure_event: EventId,
        actor: SeatId,
        ability: &str,
        slot: crate::game::artifacts::cost::CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<DepartureReceipt, EventError>;
    fn move_zone_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        cause: DepartureCause,
        demand: DepartureDemand,
    ) -> Result<ZoneArrival, EventError>;
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: std::collections::BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn publish_exile_draw_permissions(
        &self,
        state: &mut State,
        seat: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError>;
    fn damage_source_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<DamageSource, EventError>;
    fn discover_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        seat: SeatId,
        direction: np_card_program::artifacts::trigger::LifeDirection,
    ) -> Result<(), EventError>;
    fn discover_counter_placed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        object: ObjectRef,
        counter: &str,
        amount: u32,
    ) -> Result<(), EventError>;
    fn discover_counter_removed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        object: ObjectRef,
        counter: &str,
        amount: u32,
        before: u32,
        after: u32,
    ) -> Result<(), EventError>;
    fn commit_ordered_counter_amounts(
        &self,
        state: &mut State,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError>;
    fn publish_timing_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        timing: Timing,
        context: TriggerContext,
        cause: EventId,
    ) -> Result<(), EventError>;
    fn publish_committed_draw_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;
    fn publish_first_draw_reveal(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        drawn: ObjectRef,
        cause: EventId,
    ) -> Result<(), EventError>;
    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError>;
    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError>;
    fn enqueue_suspend(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        cause: EventId,
        context: TriggerContext,
    ) -> Result<(), EventError>;
    fn active_granted_trigger_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, EventError>;
    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(String, Vec<AbilityDefinition>)>, EventError>;
    fn apnap_ranks(&self, state: &State) -> Vec<(SeatId, usize)>;
    fn modifier_active_prevent_all_damage(
        &self,
        state: &State,
        catalog: &Catalog,
        target: Option<ObjectRef>,
    ) -> Result<bool, EventError>;

    // --- Layers / characteristics ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;
    fn active_granted_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error>;
    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error>;
    fn player_has_protection_from_opponents(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error>;
    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: MatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error>;
    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error>;
    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool;
    fn matches_predicate_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool;
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;
    fn count_controlled_distinct_basic_land_types(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<u32, Error>;
    fn controller_largest_creature_type_group(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<u32, Error>;
    fn match_outcome_prohibited(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        win: bool,
    ) -> Result<bool, Error>;

    // --- Combat / attachments / effects / actions / scheduler ---
    fn protected_from(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        source_colors: &[ManaColor],
        source_types: &[CardType],
        source_ref: Option<ObjectRef>,
    ) -> Result<bool, Error>;
    fn current_attackers(&self, state: &State) -> Vec<ObjectRef>;
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error>;
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn active_player(&self, state: &State) -> SeatId;
    fn reveal_current_disguise(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError>;
    fn reveal_foretold_cards(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), EventError>;
    fn effective_tap_mana_multiplier(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        source: ObjectRef,
    ) -> Result<u32, Error>;
    fn apply_global_activation_cost_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: &crate::game::artifacts::activation::ActivationSpec,
        base: crate::game::artifacts::ManaCost,
        declared_targets: Option<&[ObjectRef]>,
    ) -> Result<crate::game::artifacts::ManaCost, Error>;
    fn is_temporary_black_mana_ability(
        &self,
        state: &State,
        source: ObjectRef,
        ability: &AbilityId,
    ) -> bool;
    fn synthesized_intrinsic_mana_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Option<AbilityDefinition>;
    fn synthesized_intrinsic_mana_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Vec<AbilityDefinition>;
    fn miracle_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: ObjectRef,
    ) -> Result<bool, Error>;
    fn temporary_activation_active(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error>;
    fn gather_with_counter_removals(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[np_rules_state_data::events::damage::DamageProposal],
        active: &[np_rules_state_data::events::damage::DamageModifier],
    ) -> Result<
        (
            Vec<np_rules_state_data::events::modifiers::CatalogModifier>,
            Vec<(
                np_rules_state_data::events::damage::ModifierId,
                np_rules_state_data::events::damage::CounterRemovalSpec,
            )>,
        ),
        EventError,
    >;
    fn gather_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<
        Vec<(
            SeatId,
            np_card_program::artifacts::damage_rules::PreventionProhibition,
        )>,
        EventError,
    >;
    fn gather_scoped_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[np_rules_state_data::events::damage::DamageProposal],
        active: &[np_rules_state_data::events::damage::DamageModifier],
    ) -> Result<Vec<ScopedPreventionRule>, EventError>;
    fn is_goaded_including_attached(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error>;
    #[allow(clippy::too_many_arguments)]
    fn catalog_modifier_matches_with_subtypes(
        &self,
        provider: &np_rules_state_data::events::modifiers::CatalogModifier,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
        target_is_snow: bool,
        target_is_attacking: bool,
        target_subtypes: &[String],
    ) -> bool;
    fn live_soulbond_partner(
        &self,
        state: &State,
        catalog: &Catalog,
        recipient: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error>;
    fn discover_dealt(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        target: np_rules_state_data::events::damage::DamageTarget,
        combat: bool,
    ) -> Result<(), EventError>;
    fn remove_counters_of_name(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError>;
    fn add_counters(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError>;
    fn mill_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        count: usize,
        cause: EventId,
    ) -> Result<(), EventError>;
    fn create_and_publish_tokens(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        token: &str,
        count: usize,
    ) -> Result<(), EventError>;
    fn mark_permanent_activation(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<(), StateError>;
    fn record_activation_use_with_limit(
        &self,
        state: &mut State,
        object: ObjectRef,
        ability: &str,
        limit: u32,
    ) -> Result<(), StateError>;
    fn activation_uses_this_turn(&self, state: &State, object: ObjectRef, ability: &str) -> u32;
    fn commit_mana_production_state(
        &self,
        state: &mut State,
        actor: SeatId,
        tap_source: Option<ObjectRef>,
        lots: &[np_game_state::mana::ManaSourceLot],
    ) -> Result<(), StateError>;
    fn commit_departed_mana_production(
        &self,
        state: &mut State,
        actor: SeatId,
        lots: &[np_game_state::mana::ManaSourceLot],
        source: ObjectRef,
        departure_event: EventId,
    ) -> Result<(), StateError>;
    fn exert_permanent(&self, state: &mut State, object: ObjectRef) -> Result<(), StateError>;
    fn publish_exerted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        ability: &str,
    ) -> Result<Option<EventId>, EventError>;
    fn bind_mana_production_events(
        &self,
        state: &mut State,
        actor: SeatId,
        first_new_lot: usize,
        ids: &[EventId],
    ) -> Result<(), StateError>;
    fn prohibit_actor_untap(
        &self,
        state: &mut State,
        source: ObjectRef,
        actor: SeatId,
    ) -> Result<(), StateError>;
    fn clear_mana_reversibility(&self, state: &mut State, actor: SeatId) -> Result<(), StateError>;
    fn mark_source_sacrifice(
        &self,
        draft: &mut ZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> Result<(), EventError>;
    fn record_mana_lot(
        &self,
        state: &mut State,
        actor: SeatId,
        lot: np_game_state::mana::ManaSourceLot,
    ) -> Result<(), StateError>;
    fn bound_ability_body(
        &self,
        state: &State,
        catalog: &Catalog,
        ability: &str,
    ) -> Option<Vec<np_card_program::artifacts::Operation>>;
    fn bound_group<'a>(
        &self,
        groups: &[np_card_program::artifacts::action_targets::DeclaredTargetGroup],
        targets: &'a [np_rules_state_data::wire::Target],
        group: np_card_program::artifacts::action_targets::TargetGroupId,
    ) -> Result<&'a [np_rules_state_data::wire::Target], Error>;
    fn active_granted_ability_kinds(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<np_card_program::artifacts::continuous::GrantedAbility>, Error>;
    fn mana_multiplier_factor(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        is_basic_land: bool,
        excluded: &[ObjectRef],
    ) -> Result<u32, Error>;
    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError>;
}
