//! Object-safe host trait bridging `np-rules-effects-private` to unextracted
//! `rules-runtime` modules (layers, events, scheduler, combat, actions, effects
//! siblings, and state private-domain/RNG operations).
//!
//! Pure data reads over `np-rules-state-data` and `np-card-program` live in
//! `crate::compat`.

use np_card_program::artifacts::cost::CostSlotId;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{LibraryInstruction, RevealedSearchPartition};
use np_card_program::artifacts::quantity::{AmountExpr, EffectiveStat, TurnMetric};
use np_card_program::artifacts::{
    CardId, CounterKind, ManaColor, ManaCost, ObjectPredicate, Operation, RecipientRef,
};
use np_card_program::layer_spec::{Duration, Modifier};
use np_card_program::permission_spec::static_permissions::StaticActionPermission;
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::library::LibraryRequest;
use np_rules_state_data::effects::{EffectContinuation, EffectResultReceipt, PendingInstruction};
use np_rules_state_data::events::damage::{DamageContinuation, DamageProposal, DamageSource, DamageTarget};
use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
use np_rules_state_data::events::event_time_index::EventTimePhase;
use np_rules_state_data::events::library_disclosure::{ExileFace, LibraryRevealReceipt};
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId, EventKind, TriggerContext};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry, Step};
use np_rules_state_data::state::{
    ExileLinkLifetime, LibraryPosition, ManaPool, ObjectRef, PermittedPlayPrice,
    PlayPermissionDuration, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, StateError,
    Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};
use std::any::Any;
use std::collections::BTreeMap;
use std::sync::Arc;

/// Mirror of `events::event_time_index::EventTimeStamp`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EventTimeStamp {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub phase: EventTimePhase,
    pub step: Step,
    pub step_occurrence: u64,
}

/// Mirror of `actions::resolution_payment::ResolutionPaymentAnswer`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ResolutionPaymentAnswer {
    Declined,
    Paid(ManaPool),
}

/// Match context passed to layer predicate evaluators.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Effective outcome when evaluating active `FixedLibrarySearchRule` sources.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LibrarySearchDecision {
    Allowed,
    Prohibited,
    TopOnly { count: u32 },
}

/// One static permission bound to its live source occurrence and controller.
#[derive(Clone, Copy, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub permission: StaticActionPermission,
}

/// Outcome of a single instruction executed inside `np-rules-effects-private`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

/// Pending decision returned by an effect instruction.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

/// Progress returned by an effect instruction handler.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

/// Progress returned by `effects::library` / `reveal_until` operations.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LibraryProgress {
    Complete,
    Pending(LibraryRequest),
}

/// Progress returned by zone replacement planning.
#[derive(Clone, Debug)]
pub enum ZoneProgress {
    Complete(ZoneDraftHandle),
    Awaiting(ZoneContinuation),
}

/// Opaque handle carrying a host-owned `events::ZoneDraft` without global state.
#[derive(Clone)]
pub struct ZoneDraftHandle(pub Arc<dyn Any + Send + Sync>);

impl ZoneDraftHandle {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }

    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for ZoneDraftHandle {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ZoneDraftHandle").finish_non_exhaustive()
    }
}

/// Progress returned by damage replacement planning.
#[derive(Clone, Debug)]
pub enum DamageProgress {
    Complete(DamageDraftHandle),
    Awaiting(DamageContinuation),
}

/// Opaque handle carrying a host-owned `events::DamageDraft` without global state.
#[derive(Clone)]
pub struct DamageDraftHandle(pub Arc<dyn Any + Send + Sync>);

impl DamageDraftHandle {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }

    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for DamageDraftHandle {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DamageDraftHandle").finish_non_exhaustive()
    }
}

/// Progress returned by counter placement/removal replacement planning.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum CounterProgress {
    Complete,
    Pending(PendingInstruction),
}

/// Direction of a resolved counter leg.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
    PayRemoval,
}

/// Resolved counter movement leg passed to `commit_counters_with_catalog`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

/// Committed library action summary published through `events::publish_library_result`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CommittedLibraryAction {
    pub actor: SeatId,
    pub library_owner: SeatId,
    pub kind: LibraryActionKind,
    pub cause: Option<EventId>,
}

/// Additional departure metadata requested when committing a zone change.
#[derive(Clone, Debug, Default, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
    #[serde(default)]
    pub counters: bool,
    #[serde(default)]
    pub modified: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
}

/// Life gain calculation attached to a simultaneous life batch.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    FixedMany { seats: Vec<SeatId>, amount: u32 },
    ActualLossSum { seat: SeatId },
}

/// Simultaneous life loss + gain batch passed to `events::apply_life_batch`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LifeBatch {
    pub losses: Vec<(SeatId, u32)>,
    pub gain: LifeGainPlan,
    pub source: Option<DamageSource>,
    pub cause: Option<EventId>,
}

/// Batch goad result returned by `EffectsPrivateHost::execute_goad_many`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct GoadBatchResult {
    pub goaded: Vec<(ObjectRef, EventId)>,
    pub skipped: Vec<ObjectRef>,
}

/// Opaque handle carrying a host-owned `state::PreparedLibraryParcel` without global state.
#[derive(Clone)]
pub struct PreparedLibraryParcelHandle(pub Arc<dyn Any + Send + Sync>);

impl PreparedLibraryParcelHandle {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }

    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for PreparedLibraryParcelHandle {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PreparedLibraryParcelHandle").finish_non_exhaustive()
    }
}

/// Opaque handle carrying a host-owned `events::PreparedCounters` without global state.
#[derive(Clone)]
pub struct PreparedCountersHandle(pub Arc<dyn Any + Send + Sync>);

impl PreparedCountersHandle {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }

    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for PreparedCountersHandle {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PreparedCountersHandle").finish_non_exhaustive()
    }
}

/// Mirror of `events::counters::CounterReceipt`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub before: u32,
    pub after: u32,
    pub event: EventId,
}

/// Opaque wrapper carrying a host-owned `events::FaceUpExileProof` plus its arrivals.
#[derive(Clone)]
pub struct FaceUpExileProof {
    pub event: Option<EventId>,
    pub arrivals: Vec<ZoneArrival>,
    pub proof: Option<Arc<dyn Any + Send + Sync>>,
}

impl std::fmt::Debug for FaceUpExileProof {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("FaceUpExileProof")
            .field("event", &self.event)
            .field("arrivals", &self.arrivals.len())
            .finish_non_exhaustive()
    }
}

/// Object-safe host trait implemented by `rules-runtime` (and `TestHost` in unit tests).
pub trait EffectsPrivateHost {
    // --- State private domains, RNG & mutations ---
    fn inspect_private_domain(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, StateError>;
    fn inspect_cross_seat_library_top(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        requested: usize,
    ) -> Result<PrivateDomain, StateError>;
    fn validate_private_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn validate_cross_seat_library_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn record_library_knowledge(
        &self,
        state: &mut State,
        viewer: SeatId,
        owner: SeatId,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn scry_candidates(
        &self,
        state: &State,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError>;
    fn begin_scry_knowledge(
        &self,
        state: &mut State,
        owner: SeatId,
        requested: usize,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn finish_scry(
        &self,
        state: &mut State,
        owner: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError>;
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError>;
    fn first_random_draw_for_stream(
        &self,
        state: &State,
        stream: &str,
        upper: u64,
    ) -> Result<(u64, u64), StateError>;
    fn rng_position(&self, state: &State, stream: Option<&str>) -> u64;
    fn hand_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn library_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn shuffle_library(&self, state: &mut State, owner: SeatId) -> Result<(), StateError>;
    fn prepare_library_parcel(
        &self,
        state: &State,
        domain: &PrivateDomain,
        removals: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<PreparedLibraryParcelHandle, StateError>;
    fn finish_library_parcel(
        &self,
        state: &mut State,
        parcel: PreparedLibraryParcelHandle,
        actual_arrivals: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &FaceUpExileProof,
    ) -> Result<Vec<np_rules_state_data::state::PlayPermissionId>, StateError>;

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
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error>;
    fn read_target_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error>;
    fn count_controlled_type(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        card_type: np_card_program::artifacts::CardType,
    ) -> Result<i32, Error>;
    fn count_devotion(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        colors: &[ManaColor],
    ) -> Result<Option<i64>, Error>;
    fn share_creature_type(&self, left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool;
    fn share_land_type(&self, left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool;
    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<np_card_program::artifacts::AbilityDefinition>, Error>;
    fn add_copy_values_for_duration(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[ObjectRef],
        values: CopyValues,
        duration: Duration,
    ) -> Result<bool, Error>;
    fn copy_values_from_object(
        &self,
        state: &State,
        catalog: &Catalog,
        model_ref: ObjectRef,
    ) -> Result<Option<CopyValues>, Error>;
    fn chosen_type_matches(
        &self,
        state: &State,
        source: ObjectRef,
        facts: &CharacteristicFacts,
    ) -> bool;
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;

    // --- Combat ---
    fn attacking_entry_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error>;
    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId>;
    fn attack_recipient_for_declaration(
        &self,
        state: &State,
        declaration: EventId,
        attacker: ObjectRef,
    ) -> Result<Option<AttackRecipient>, Error>;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<ZoneSelection, Error>;
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn effect_continuation_actor(&self, continuation: &EffectContinuation) -> SeatId;
    fn receipt_seal_effect_objects(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error>;
    fn receipt_committed_effect_objects_event(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<EventId, Error>;
    fn receipt_validate_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn receipt_seal_optional_effect(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<NativeDecisionReceipt, Error>;
    fn receipt_validate_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error>;

    // --- Actions ---
    fn resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<ResolutionPaymentAnswer, Error>;

    // --- Events ---
    fn event_time(&self, state: &State, event: EventId) -> Option<EventTimeStamp>;
    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn departure<'a>(&self, state: &'a State, object: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: np_rules_state_data::events::PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError>;
    fn opponent_has_more_lands(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<bool, Error>;
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError>;
    fn resume_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: ZoneContinuation,
        selection: ZoneSelection,
    ) -> Result<ZoneProgress, EventError>;
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError>;
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraftHandle,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraftHandle,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_effect_sacrifices(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraftHandle,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn mark_zone_draft_effect_sacrifice(
        &self,
        draft: ZoneDraftHandle,
    ) -> Result<ZoneDraftHandle, EventError>;
    fn mark_zone_draft_opponent_sacrifices(
        &self,
        draft: ZoneDraftHandle,
        state: &State,
        proposal_owners: &[SeatId],
    ) -> Result<ZoneDraftHandle, EventError>;
    fn commit_ordinary_tap(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Option<EventId>, EventError>;
    fn prepare_player_counter_choices(
        &self,
        state: &State,
        choices: &[(SeatId, ObjectRef)],
        cause: Option<EventId>,
    ) -> Result<PreparedCountersHandle, EventError>;
    fn prepare_resolved_counters_with_actor(
        &self,
        state: &State,
        legs: Vec<ResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<PreparedCountersHandle, EventError>;
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        prepared: PreparedCountersHandle,
    ) -> Result<Vec<CounterReceipt>, EventError>;
    fn prepare_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError>;
    fn finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: DamageProgress,
    ) -> Result<EffectProgress, Error>;
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: LifeBatch,
    ) -> Result<Vec<EventId>, EventError>;
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
    ) -> Result<(), EventError>;
    fn lose_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        losses: &[(SeatId, u32)],
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError>;
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<FaceUpExileProof, EventError>;
    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        result: CommittedLibraryAction,
    ) -> Result<EventId, EventError>;
    fn publish_resolution_mana_paid_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        resolving: StackId,
        payer: SeatId,
        spent: ManaPool,
        cause: Option<EventId>,
        target_spell: Option<StackId>,
    ) -> Result<EventId, EventError>;
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        selected: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn reveal_public_library_top_caused(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError>;
    fn shuffle_library_below_selection(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
        top: &[ObjectRef],
    ) -> Result<EventId, EventError>;
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;

    // --- Effects siblings ---
    fn operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error>;
    fn evaluate_library_search_permission(
        &self,
        state: &State,
        searcher: SeatId,
        effect_controller: SeatId,
        sources: &[StaticPermissionSource],
    ) -> LibrarySearchDecision;
    fn amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool;
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn amounts_magnitude_with_subject(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error>;
    fn amounts_paid_sacrifice_receipt<'a>(
        &self,
        state: &'a State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: CostSlotId,
    ) -> Result<(ObjectRef, &'a DepartureReceipt), Error>;
    fn amounts_read_turn_history(
        &self,
        state: &State,
        controller: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i32>, Error>;
    fn amounts_signed_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<i32, Error>;
    fn batch_bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error>;
    fn batch_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
        message: &'static str,
    ) -> Result<Vec<SeatId>, Error>;
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error>;
    fn bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error>;
    fn bindings_bound_object_controller(
        &self,
        state: &State,
        entry: &StackEntry,
        object: ObjectRef,
    ) -> Result<Option<SeatId>, Error>;
    fn bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error>;
    fn bindings_bound_target_group<'a>(
        &self,
        entry: &'a StackEntry,
        group: u16,
    ) -> Result<&'a [Target], Error>;
    fn bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error>;
    fn bindings_defending_player_for_trigger(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error>;
    fn bindings_legal_target_object(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<ObjectRef>, Error>;
    fn bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef>;
    fn bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error>;
    fn bindings_paid_spell_receipt<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a PaidCostReceipt, Error>;
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error>;
    fn bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error>;
    fn conditional_counter_begin_dynamic(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
        generic_amount: u32,
    ) -> Result<EffectProgress, Error>;
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<EffectProgress, Error>;
    fn goad_execute_many(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        permanents: &[ObjectRef],
        rest_of_game: bool,
    ) -> Result<GoadBatchResult, Error>;
    fn library_finish_creature_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        looked: usize,
        bottom: usize,
        into_hand: bool,
    ) -> Result<EffectProgress, Error>;
    fn library_finish_search(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        owner: SeatId,
        moved: usize,
    ) -> Result<(), Error>;
    fn library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        move_cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn modifiers_modify_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        modifier: &Modifier,
        condition: Option<&ObjectPredicate>,
    ) -> Result<bool, Error>;
    fn optional_prepare_optional_mana(
        &self,
        entry: &StackEntry,
        payer: SeatId,
        price: &ManaCost,
        target_spell: Option<StackId>,
    ) -> Result<ResolutionManaRequest, Error>;
    fn tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        definition: &CardId,
        actor: SeatId,
        count: u32,
        attack_this_combat: bool,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create_predefined_ability_tokens(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        definition: &CardId,
        recipient: Option<&RecipientRef>,
        count: u32,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
        path: &InstructionPath,
    ) -> Result<EffectProgress, Error>;

    /// Optional profiling hook (no-op by default).
    fn profile_scope(&self, _name: &'static str) {}
}
