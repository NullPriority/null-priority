//! Host trait bridging `np-rules-events-core` to unextracted `rules-runtime` modules.
//!
//! Only genuine cross-module callbacks live here (layer evaluation, combat/scheduler/effects
//! hooks, state mutations, and sibling `events::*` modules outside this crate's extraction).
//! Pure data reads over `np-rules-state-data` live directly in `crate::compat`.

use np_card_program::artifacts::activation_requirements::ActivationSourcePayment;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CounterKind, ManaColor, ObjectPredicate,
};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::event_spec::subscriptions::CaseSolveCondition;
use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_rules_state_data::combat::BlockAssignment;
use np_rules_state_data::effects::delayed::{
    DelayClock, DelayRepetition, DelayedTrigger, DelayedTriggerId,
};
use np_rules_state_data::events::departures::{DepartureReceipt, PrivateZoneLink};
use np_rules_state_data::events::{
    DamageSource, EventError, EventId, EventKind, EventState, ModifierId, NewDamageModifier,
    Trigger, TriggerContext, TriggerSpec,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{AttachmentEffect, Card, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::Error;

use crate::subscriptions::{Observer, Subscription};

/// Active object-to-object attachment link returned by [`EventsCoreHost::current_object_attachment`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    pub effect: Option<AttachmentEffect>,
}

/// Match context passed to layer predicate/condition/quantity evaluators.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Layer read stage mirroring `rules-runtime/src/game/layers::ReadStage`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    Printed,
    Base,
    Complete,
}

/// Registration options for a delayed trigger (mirrors `effects::delayed::DelayedRegistration`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DelayedRegistration {
    pub repetition: DelayRepetition,
    pub expires_turn: Option<u64>,
    pub referred: Vec<ObjectRef>,
}

/// Stable reference wrapper for a delayed trigger ID.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, serde::Serialize, serde::Deserialize)]
#[serde(transparent)]
pub struct DelayedTriggerRef(pub DelayedTriggerId);

/// Boundary descriptor used when advancing delayed triggers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DelayBoundary {
    Legacy(DelayClock),
    Actual {
        event: EventId,
        turn: u64,
        cleanup: bool,
        clock: Option<DelayClock>,
    },
    Attack {
        event: EventId,
        turn: u64,
        clock: DelayClock,
    },
}

impl DelayBoundary {
    pub fn clock(self) -> Option<DelayClock> {
        match self {
            Self::Legacy(clock) => Some(clock),
            Self::Actual { clock, .. } => clock,
            Self::Attack { clock, .. } => Some(clock),
        }
    }

    pub fn event(self) -> Option<EventId> {
        match self {
            Self::Legacy(_) => None,
            Self::Actual { event, .. } | Self::Attack { event, .. } => Some(event),
        }
    }
}

/// Result of planning a delayed-trigger cut before committing events.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DelayCut {
    pub rows: Vec<DelayedTrigger>,
    pub fired: Vec<DelayedTrigger>,
}

/// Host callbacks for unextracted `rules-runtime` modules (including sibling
/// `events` files outside `np-rules-events-core`).
pub trait EventsCoreHost {
    // --- State mutations & unextracted state queries ---
    fn change_control(
        &self,
        state: &mut State,
        permanent: ObjectRef,
        controller: SeatId,
    ) -> Result<(), StateError>;
    fn set_battle_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError>;
    fn card_live_programs<'a>(
        &self,
        definition: &'a CardDefinition,
        card: &Card,
    ) -> Vec<&'a AbilityDefinition>;

    // --- Layers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn layers_matches_source_facts(
        &self,
        object: Option<ObjectRef>,
        controller: SeatId,
        colors: &[ManaColor],
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn layers_select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        definition: &CardDefinition,
        ability_id: &str,
    ) -> bool;
    fn attachment_flags(&self, state: &State, catalog: &Catalog, card: &Card) -> (bool, bool);
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: MatchContext,
        amount: Option<i32>,
    ) -> Result<bool, Error>;
    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i32>, Error>;

    // --- Attachments & combat ---
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error>;
    fn attack_scope_receipt(&self, state: &State) -> Option<EventId>;
    fn effective_blocks(&self, state: &State) -> Vec<BlockAssignment>;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger>;
    fn miracle_permission_ability_id<'a>(&self, catalog: &'a Catalog, card: &str) -> Option<&'a str>;
    fn miracle_revealed(
        &self,
        state: &State,
        controller: SeatId,
        source: ObjectRef,
        card: &str,
        cause: EventId,
    ) -> bool;
    fn suspend_permission_ability_id<'a>(&self, catalog: &'a Catalog, card: &str) -> Option<&'a str>;
    fn cascade_is_trigger(&self, trigger: &Trigger) -> bool;

    // --- Effects (cases, delayed triggers, stack cause) ---
    fn is_case(&self, catalog: &Catalog, card: &Card) -> bool;
    fn case_solve_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        condition: CaseSolveCondition,
    ) -> Result<bool, Error>;
    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId>;
    fn valid_created_token_group(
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

    // --- Actions ---
    fn validate_graveyard_flashback_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError>;

    // --- Sibling unextracted `events::*` modules ---
    fn validate_remaining_event_state(&self, events: &EventState) -> Result<(), EventError>;
    fn validate_remaining_event_timing(
        &self,
        events: &EventState,
        committed_turn: u64,
    ) -> Result<(), EventError>;
    fn validate_remaining_event_catalog(
        &self,
        events: &EventState,
        catalog: &Catalog,
    ) -> Result<(), EventError>;
    fn validate_remaining_turn_occurrences(&self, state: &State) -> Result<(), EventError>;
    fn normalize_legacy_departures(&self, events: &mut EventState) -> Result<(), EventError>;
    fn private_zone_link_validate_participants(
        &self,
        link: &PrivateZoneLink,
        state: &State,
        event: EventId,
        owner: SeatId,
    ) -> bool;
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn counter_placement_creature_fact(
        &self,
        state: &State,
        catalog: &Catalog,
        arrived: ObjectRef,
    ) -> Result<Option<bool>, EventError>;
    fn discover_counter_placed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        placed: EventId,
        arrived: ObjectRef,
        counter: &str,
        amount: u32,
    ) -> Result<(), EventError>;
    fn is_face_down_or_phased_out_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        arrived: ObjectRef,
    ) -> Result<bool, EventError>;
    fn is_inherent_player_speed_trigger(&self, trigger: &Trigger) -> bool;
    fn put_counter_on_creature_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError>;
    fn historical_first_draw(
        &self,
        state: &State,
        seat: SeatId,
        card: ObjectRef,
        definition_id: &str,
        draw: EventId,
    ) -> bool;
    fn validate_final_action_mana(&self, state: &State, kind: &EventKind) -> Result<(), EventError>;
    fn damage_source_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<DamageSource>, EventError>;
    fn register_damage_modifier(
        &self,
        state: &mut State,
        spec: NewDamageModifier,
    ) -> Result<ModifierId, EventError>;
    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn source_programs_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError>;
    fn enqueue_discovery(
        &self,
        state: &mut State,
        cause: EventId,
        spec: TriggerSpec,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
    ) -> Result<(), EventError>;
    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        items: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
    ) -> Result<(), EventError>;
    fn publish_timing_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: EventId,
        zones: &[Zone],
        matcher: &mut dyn FnMut(
            &State,
            &Catalog,
            &Subscription,
            Observer,
        ) -> Result<Option<TriggerContext>, EventError>,
    ) -> Result<(), EventError>;

    /// Optional profiling hook (no-op by default).
    fn profile_scope(&self, _name: &'static str) {}
}

/// Convenience helper for payer cost checks (re-exported signature preserved).
#[allow(dead_code)]
pub(crate) type PayerPrice = ActivationSourcePayment;
#[allow(dead_code)]
pub(crate) type CounterKindRef = CounterKind;
