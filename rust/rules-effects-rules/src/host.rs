//! Object-safe host trait bridging `np-rules-effects-rules` to unextracted
//! `rules-runtime` modules (layers, events, scheduler, actions, combat,
//! attachments, state mutators, and sibling effects).

use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::{
    CastPermissionGrant, CounterPaymentResult, OptionalPaymentCost,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{AmountExpr, PublicCondition, QueryQuantity};
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, CardType, CounterKind, ManaColor, ManaCost, ObjectPredicate, Operation, TargetRequirement};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::declaration_rules::DeclarationRestriction;
use np_rules_state_data::effects::optional_payment::OptionalPaymentRequest;
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, ExileFace, Trigger, TriggerContext, TriggerSpec,
    ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentEffect, Card, FaceState, ObjectId, ObjectRef, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{Error, Offer, Selection, Target};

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

/// Active object-to-object attachment link.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    pub effect: Option<AttachmentEffect>,
}

/// Re-exported authoritative child cast authority DTO.
pub use np_rules_state_data::scheduler::child_cast::ChildAuthority;

/// Authoritative bridge DTO for a child cast request matching
/// `np_rules_scheduler_flows::child_cast::ChildRequest`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ChildRequest {
    pub source: ObjectRef,
    pub origin: Zone,
    pub limit: u32,
    pub authority: ChildAuthority,
}

/// Re-exported authoritative resolution mana payment request DTO.
pub use np_rules_state_data::actions::resolution_payment::ResolutionManaRequest;

/// Minimal bridge DTO for an in-resolution payment answer.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ResolutionPaymentAnswer {
    Paid(np_rules_state_data::state::ManaPool),
    Declined,
}

/// Minimal bridge DTO for counter change direction.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
}

/// Minimal bridge DTO for a resolved counter leg.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

/// Minimal bridge DTO for a committed counter delta.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub before: u32,
    pub after: u32,
}

/// Minimal bridge DTO for a committed counter receipt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt {
    pub event: EventId,
    pub update: CounterAmountUpdate,
}

/// Active abilities on a battlefield permanent paired with its registry owner
/// (the copied token's owner definition when copied, else its own printed definition).
#[derive(Clone, Debug)]
pub struct ActiveAbilities<'a> {
    pub registry_owner: &'a CardDefinition,
    pub programs: Vec<&'a AbilityDefinition>,
}

/// Object-safe host interface for `np-rules-effects-rules`.
pub trait EffectsRulesHost {
    fn commit_resolved_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        legs: Vec<ResolvedCounterLeg>,
    ) -> Result<Vec<CounterReceipt>, Error>;
    // --- Layers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn printed_mana_value(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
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
    fn active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities<'a>>, Error>;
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
    fn grant_throne_hexproof(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        player: SeatId,
    ) -> Result<(), Error>;

    // --- Attachments ---

    // --- Events ---
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event>;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn tail(&self, state: &State) -> EventId;
    fn publish_transformation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        before: CharacteristicFacts,
        from_face: FaceState,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        actor: SeatId,
        ability: &str,
        slot: np_card_program::artifacts::cost::CostSlotId,
        occurrence: u16,
    ) -> Result<(), EventError>;
    fn schedule_trigger(
        &self,
        state: &mut State,
        catalog: &Catalog,
        clock: np_rules_state_data::effects::delayed::DelayClock,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Result<np_rules_state_data::effects::delayed::DelayedTriggerId, EventError>;
    // --- Cipher ---
    fn bind_encoded_cipher(
        &self,
        state: &mut State,
        creature: ObjectRef,
        actor: SeatId,
        choice: EventId,
        arrival: &np_rules_state_data::events::ZoneArrival,
    ) -> Result<(), StateError>;
    fn valid_cipher_custody(
        &self,
        state: &State,
        link: np_rules_state_data::state::ExileLink,
        choice: EventId,
    ) -> bool;
    fn create_cipher_copy(
        &self,
        state: &mut State,
        actor: SeatId,
        original: ObjectRef,
    ) -> Result<ObjectRef, StateError>;
    // --- Transform / Designations ---
    fn transform_cohort(
        &self,
        state: &mut State,
        catalog: &Catalog,
        members: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn install_transformed_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<(), StateError>;
    // --- Dungeon / Triggers ---
    fn has_waiting_trigger_from(&self, state: &State, source: ObjectRef) -> bool;
    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError>;
    fn waiting_triggers_for_source(&self, state: &State, source: ObjectRef) -> Vec<Trigger>;
    fn move_object_outside(&self, state: &mut State, object: ObjectRef) -> Result<(), StateError>;
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        action: np_rules_state_data::events::LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;
    fn optional_payment_is_payable(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error>;
    fn optional_payment_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<np_rules_state_data::wire::ChoiceSlot>, Error>;
    fn optional_payment_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<bool, Error>;
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        bundle: [u32; 6],
    ) -> Result<(), Error>;
    fn dungeon_announcement(
        &self,
        state: &State,
        stack: np_rules_state_data::state::StackId,
    ) -> Option<(EventId, EventId, SeatId, bool)>;
    fn owner_draw_object(
        &self,
        state: &State,
        owner: SeatId,
        event: EventId,
    ) -> Option<(ObjectRef, String, Option<EventId>)>;
    fn pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger>;
    fn insert_dungeon_card(
        &self,
        state: &mut State,
        definition: &str,
        owner: SeatId,
    ) -> Result<ObjectRef, StateError>;
    fn enqueue_discovery_with_multipliers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: EventId,
        spec: TriggerSpec,
        context: TriggerContext,
        source_damage: Option<np_rules_state_data::events::DamageSource>,
        multipliable: bool,
    ) -> Result<(), EventError>;
    fn publish_dungeon_completion_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        completed: EventId,
    ) -> Result<(), EventError>;
    fn validate_room_cause(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        arrival: Option<EventId>,
        owner: SeatId,
    ) -> Result<(), EventError>;
    fn is_initiative_program(
        &self,
        catalog: &Catalog,
        card: &str,
        ability: Option<&str>,
    ) -> bool;
    // --- Delayed / Departure / Connive ---
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: np_rules_state_data::events::tap::CommittedTapCause,
    ) -> Result<Vec<EventId>, Error>;
    fn draw_and_publish(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error>;
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        amount: u32,
    ) -> Result<crate::EffectProgress, Error>;
    fn transform_object(
        &self,
        state: &mut State,
        catalog: &Catalog,
        permanent: ObjectRef,
    ) -> Result<FaceState, Error>;
    fn publish_day_night_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), Error>;
    fn set_battle_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        battle: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError>;
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
    ) -> Result<(), StateError>;
    fn exile_object_for_linked_effect(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        cause: Option<EventId>,
    ) -> Result<Option<Vec<np_rules_state_data::events::ZoneArrival>>, Error>;
    fn scry_candidates(
        &self,
        state: &State,
        actor: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn encoded_cipher_copy_source(
        &self,
        state: &State,
        link: np_rules_state_data::state::ExileLink,
        damage: EventId,
        actor: SeatId,
    ) -> Option<ObjectRef>;
    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a np_rules_state_data::state::SyntheticTokenForm>;
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<crate::EffectProgress, Error>;
    fn place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<crate::EffectProgress, Error>;
    fn child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: ChildRequest,
    ) -> Result<Option<Offer>, Error>;
    fn child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: ChildRequest,
        selection: &Selection,
        grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<crate::EffectProgress, Error>;
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        objects: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, Error>;
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<(), Error>;
    fn commit_zone_change_proposals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
        demanded: Vec<ObjectRef>,
    ) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, Error>;
    fn allows_permanent_counter_placement(
        &self,
        state: &State,
        catalog: &Catalog,
        facts: &CharacteristicFacts,
        counter: CounterKind,
    ) -> Result<bool, Error>;
    fn is_life_gain_prohibited(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error>;
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<(), Error>;
    fn apply_life_loss(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<(), Error>;
    fn layers_add_eot_modifier(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        granted: Vec<np_card_program::artifacts::continuous::GrantedAbility>,
    ) -> Result<(), Error>;
    fn layers_active_granted_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<Vec<np_card_program::artifacts::continuous::GrantedAbility>, Error>;
    fn commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<ResolutionPaymentAnswer, Error>;
    fn publish_resolution_mana_paid(
        &self,
        state: &mut State,
        catalog: &Catalog,
        stack: np_rules_state_data::state::StackId,
        payer: SeatId,
        spent: np_rules_state_data::state::ManaPool,
        cause: Option<EventId>,
        target_spell: Option<np_rules_state_data::state::StackId>,
    ) -> Result<(), Error>;
    fn historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        parent: &Event,
        announcement: EventId,
        selected: &[Target],
        expected: &[Target],
    ) -> bool;
    fn restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Option<EventId>;
    fn paid_or_inherited_gift(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error>;

    // --- Actions / Combat ---
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        requirement: &TargetRequirement,
        target: &Target,
        context: MatchContext,
    ) -> Result<bool, Error>;
    fn uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn declaration_restrictions(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Vec<DeclarationRestriction>;
    fn scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
    ) -> Result<bool, Error>;
    fn counter_payment_decline(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
        exile: bool,
        record_snapshot: bool,
    ) -> Result<bool, Error>;
}
