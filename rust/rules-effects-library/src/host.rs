//! Host trait bridging `np-rules-effects-library` to unextracted
//! `rules-runtime` modules (layers, events, scheduler, combat, actions, and
//! sibling `effects::*` handlers).
//!
//! Only genuine cross-module callbacks live here. Pure data helpers over
//! `np-rules-state-data`, `np-card-program`, and `np-game-types` live directly
//! in `crate::compat`.

use std::any::Any;
use std::collections::BTreeMap;
use std::sync::Arc;

use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::instruction::{DrawOffer, PublicDrawCount};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{ImpulseDuration, RemainderOrder};
use np_card_program::artifacts::quantity::{AmountExpr, PublicCondition, TurnMetric};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardType, CounterKind, ManaColor, ManaCost,
    ObjectPredicate, Operation, TargetRequirement,
};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
use np_rules_state_data::effects::{EffectContinuation, PendingInstruction};
use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
use np_rules_state_data::events::library_disclosure::{ExileFace, LibraryRevealReceipt};
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind,
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection};

/// Bridge DTO mirroring `events::departures::DepartureDemand`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DepartureDemand {
    pub effective: bool,
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
    pub counters: bool,
    pub modified: bool,
    pub attacking: bool,
}

/// Bridge DTO mirroring `events::counters::CounterDirection`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
    PayRemoval,
}

/// Bridge DTO mirroring `events::counters::ResolvedCounterLeg`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

/// Bridge DTO mirroring `events::library_results::EntryRequirement`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryRequirement {
    Normal,
    Tapped,
}

/// Resolution outcome for a single instruction (mirrors `effects::InstructionOutcome`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

/// Decision suspension payload (mirrors `effects::EffectDecision`).
#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

/// Effect execution progress (mirrors `effects::EffectProgress`).
#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

/// Match context passed to layer predicate/condition evaluators.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Opaque type-erased draft token for prepared zone changes.
#[derive(Clone)]
pub struct ZoneDraft(pub Arc<dyn Any + Send + Sync>);

impl std::fmt::Debug for ZoneDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ZoneDraft").finish_non_exhaustive()
    }
}

/// Zone-change preparation progress.
#[derive(Clone, Debug)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// Opaque type-erased draft token for prepared damage batches.
#[derive(Clone)]
pub struct DamageDraft(pub Arc<dyn Any + Send + Sync>);

impl std::fmt::Debug for DamageDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DamageDraft").finish_non_exhaustive()
    }
}

/// Damage preparation progress.
#[derive(Clone, Debug)]
pub enum DamageProgress {
    Complete(DamageDraft),
    Awaiting(DamageContinuation),
}

/// Opaque type-erased draft token for prepared counter placements.
#[derive(Clone)]
pub struct CounterDraft(pub Arc<dyn Any + Send + Sync>);

impl std::fmt::Debug for CounterDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("CounterDraft").finish_non_exhaustive()
    }
}

/// Opaque proof returned by `publish_face_up_exile_with_duration`.
#[derive(Clone)]
pub struct ExilePlayProof(pub Arc<dyn Any + Send + Sync>, pub Vec<ZoneArrival>);

impl ExilePlayProof {
    pub fn arrivals(&self) -> &[ZoneArrival] {
        &self.1
    }
}

impl std::fmt::Debug for ExilePlayProof {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ExilePlayProof")
            .field("arrivals", &self.1.len())
            .finish()
    }
}

/// Draw mode (mirrors `events::draw_progress::DrawMode`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawMode {
    OpeningHand,
    TurnDraw,
    DuringPlay,
}

/// Draw preparation progress (mirrors `events::draw_progress::DrawProgress`).
#[derive(Clone, Debug)]
pub enum DrawProgress {
    Prohibited,
    Empty,
    Zone(ZoneProgress),
}

/// Result of committing a single draw attempt (mirrors `events::draw_progress::DrawResult`).
#[derive(Clone, Debug)]
pub enum DrawResult {
    Prohibited,
    ExiledForTurn,
    Empty,
    Drawn {
        card: ObjectRef,
        event: EventId,
        arrival: ZoneArrival,
    },
    Replaced {
        arrival: ZoneArrival,
    },
}

/// Draw replacement specification (mirrors `events::draw_progress::DrawReplacementSpec`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawReplacementSpec {
    Dredge { mill_count: u16 },
    WinEmptyLibrary,
    ExileTopTwoForTurnPlay,
    MultiplyDraws { factor: u32 },
}

/// Outcome of a draw replacement (mirrors `events::draw_progress::DrawReplacementOutcome`).
#[derive(Clone, Debug)]
pub enum DrawReplacementOutcome {
    Dredged {
        milled: Vec<ZoneArrival>,
        returned: ZoneArrival,
    },
    WonEmptyLibrary {
        winner: SeatId,
        event: EventId,
    },
    WinProhibited,
}

/// Result of committing one draw with live replacement hooks.
#[derive(Clone, Debug)]
pub enum DrawWithReplacementResult {
    Draw(DrawResult),
    Replaced(DrawReplacementOutcome),
}

/// Life-gain plan inside a [`LifeBatch`].
#[derive(Clone, Debug)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    FixedMany { seats: Vec<SeatId>, amount: u32 },
    ActualLossSum { seat: SeatId },
}

/// Batch of simultaneous life losses and optional gain.
#[derive(Clone, Debug)]
pub struct LifeBatch {
    pub losses: Vec<(SeatId, u32)>,
    pub gain: LifeGainPlan,
    pub source: Option<DamageSource>,
    pub cause: Option<EventId>,
}

/// Committed library action descriptor (mirrors `events::CommittedLibraryAction`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CommittedLibraryAction {
    pub actor: SeatId,
    pub library_owner: SeatId,
    pub kind: LibraryActionKind,
    pub cause: Option<EventId>,
}

/// Admitted instruction descriptor (mirrors `effects::mode_body::AdmittedInstruction`).
#[derive(Clone, Debug)]
pub struct AdmittedInstruction<'a> {
    pub operation: &'a Operation,
    pub path: InstructionPath,
}

/// Prepared canonical effect result (mirrors `effects::batch::canonical::PreparedCanonicalEffect`).
#[derive(Clone, Debug)]
pub enum PreparedCanonicalEffect {
    Draw { seat: SeatId, amount: u32 },
    DrawMany { plan: Vec<(SeatId, u32)> },
    Other,
}

/// Prefix plan for reveal-until library effects.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum PrefixPlan {
    Skip,
    Order(SeatId, Vec<ObjectRef>),
    Other,
}

/// Decoded scry partition result.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ScryPartition {
    pub top: Vec<ObjectRef>,
    pub bottom: Vec<ObjectRef>,
}

/// Opaque type-erased wrapper carrying the host's real `actions::PaymentQuote` without loss.
#[derive(Clone)]
pub struct PaymentQuote(pub Arc<dyn Any + Send + Sync>);

impl PaymentQuote {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }

    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for PaymentQuote {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PaymentQuote").finish_non_exhaustive()
    }
}

use crate::library::LibraryProgress;
/// Object-safe host trait for all unextracted `rules-runtime` dependencies used
/// by `np-rules-effects-library`.
pub trait EffectsLibraryHost {
    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error>;
    fn miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal>;
    fn miracle_slot(
        &self,
        reveal: &MiracleReveal,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<ChoiceSlot, Error>;
    fn miracle_respond(
        &self,
        reveal: &MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error>;

    // --- Event journal & queries ---
    fn journal<'a>(&self, state: &'a State) -> &'a [Event];
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn event_tail(&self, state: &State) -> EventId;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn hand_change_owner(&self, state: &State, event: EventId) -> Option<SeatId>;
    fn is_library_departure_for(&self, state: &State, event: &Event, seat: SeatId) -> bool;
    fn drawn_card_matches(
        &self,
        state: &State,
        seat: SeatId,
        arrival: ObjectRef,
        draw_event: EventId,
    ) -> bool;

    // --- Event mutations (zone, draw, discard, life, damage, counters, library) ---
    fn prepare_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, EventError>;
    fn prepare_zone_with_options(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError>;
    fn resume_zone_change(
        &self,
        state: &mut State,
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
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn move_zone_search_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        requirement: EntryRequirement,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        action: CommittedLibraryAction,
    ) -> Result<EventId, EventError>;
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        cards: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn reveal_public_library_top_caused(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError>;
    fn validate_held_public_library_reveal_caused(
        &self,
        state: &State,
        receipt: &LibraryRevealReceipt,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<ExilePlayProof, EventError>;
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &ExilePlayProof,
    ) -> Result<(), EventError>;

    // --- Draws & replacements ---
    fn prepare_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<DrawProgress, EventError>;
    fn commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        draft: Option<ZoneDraft>,
    ) -> Result<DrawResult, EventError>;
    fn commit_draw_one_with_replacements(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        draft: Option<ZoneDraft>,
        cause: Option<EventId>,
        dredge_source: Option<ObjectRef>,
    ) -> Result<DrawWithReplacementResult, EventError>;
    fn commit_draw_with_miracle_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        draft: Option<ZoneDraft>,
        cause: Option<EventId>,
    ) -> Result<DrawWithReplacementResult, EventError>;
    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError>;
    fn effective_draw_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<u32, EventError>;
    fn effective_draw_amount_before_attempts(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        drawn: usize,
    ) -> Result<u32, EventError>;
    fn multiply_draw_amount(
        &self,
        state: &State,
        seat: SeatId,
        amount: u32,
        replacements: &[DrawReplacementSpec],
    ) -> Result<u32, EventError>;
    fn can_apply_dredge(
        &self,
        state: &State,
        seat: SeatId,
        source: ObjectRef,
        mill_count: u16,
    ) -> bool;
    fn commit_dredge_draw(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        source: ObjectRef,
        mill_count: u16,
        cause: Option<EventId>,
    ) -> Result<DrawReplacementOutcome, EventError>;
    fn commit_win_empty_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<DrawReplacementOutcome, EventError>;
    fn available_dredge_options(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Vec<ObjectRef>;

    // --- Life, damage, counters, tap ---
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn apply_simultaneous_life_gains(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[SeatId],
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: LifeBatch,
    ) -> Result<(), EventError>;
    fn lose_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn lose_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        losses: &[(SeatId, u32)],
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError>;
    fn prepare_damage_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError>;
    fn commit_damage_with_catalog_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DamageDraft,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn commit_public_tap_state_snapshot(
        &self,
        state: &mut State,
        catalog: &Catalog,
        creatures: &[ObjectRef],
        tapped: bool,
    ) -> Result<(), EventError>;
    fn place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<(), Error>;
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CounterDraft,
    ) -> Result<(), EventError>;

    // --- Layers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn printed_mana_value_for_face(&self, definition: &CardDefinition) -> Option<u32>;
    fn count_controlled_distinct_basic_land_types(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Option<usize>, Error>;
    fn count_controlled_type(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        card_type: CardType,
    ) -> Result<usize, Error>;
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: MatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error>;
    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;

    // --- Actions ---
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: MatchContext,
        requirement: &TargetRequirement,
        target: &np_rules_state_data::wire::Target,
    ) -> Result<bool, Error>;

    // --- Unextracted sibling `effects::*` helpers ---
    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId>;
    fn current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<AdmittedInstruction<'a>>, Error>;
    fn operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn enter_branch(
        &self,
        operation: &Operation,
        current: &InstructionPath,
        branch: np_card_program::artifacts::instruction_path::InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error>;
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error>;
    fn bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef>;
    fn bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<np_rules_state_data::wire::Target>, Error>;
    fn bindings_declared_player_target(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<SeatId, Error>;
    fn bindings_legal_player_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<Option<SeatId>, Error>;
    fn bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error>;
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error>;
    fn bindings_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &np_card_program::artifacts::RecipientRef,
        msg: &'static str,
    ) -> Result<Vec<SeatId>, Error>;
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        msg: &'static str,
    ) -> Result<DamageSource, Error>;
    fn amounts_current_turn_events<'a>(&self, state: &'a State) -> Result<Vec<&'a Event>, Error>;
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn amounts_magnitude_with_subject_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error>;
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn amounts_read_turn_history(
        &self,
        state: &State,
        seat: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i64>, Error>;
    fn normalized_prepare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<PreparedCanonicalEffect>, Error>;
    fn tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
    ) -> Result<bool, Error>;
    fn tokens_create_with_flags(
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
    fn tokens_create_one_definition_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        assigned: &[(SeatId, u32)],
    ) -> Result<bool, Error>;
    fn modifiers_modify_all_matching_permanents_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
        modifier: &Modifier,
    ) -> Result<(), Error>;
    fn zone_results_departure_demands(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error>;
    fn counter_placement_entered_creature_draw_committed(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> bool;
    fn linked_exile_committed_subtype_draw(
        &self,
        state: &State,
        entry: &StackEntry,
        subtypes: &[String],
    ) -> Result<bool, Error>;
    fn linked_exile_copied_subtype_return(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn creature_modifiers_toxic_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn source_death_counter_amount(
        &self,
        state: &State,
        entry: &StackEntry,
        counter: CounterKind,
    ) -> Result<u32, Error>;
    fn entrant_power_subject(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn entry_stats(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(i32, i32), Error>;
    fn private_selection_hand_redraw_player(
        &self,
        state: &State,
        entry: &StackEntry,
        event_player: bool,
    ) -> Result<Option<SeatId>, Error>;
    fn token_die_draw_count(&self, state: &State, entry: &StackEntry) -> Result<u32, Error>;
    fn choose_option_hand_surplus_receipt(
        &self,
        state: &State,
        entry: &StackEntry,
        drawn: usize,
        required_opponent: Option<SeatId>,
    ) -> Result<u32, Error>;
    fn venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn venture_wizard_frame(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn venture_wizard_finish_draws(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error>;
    fn is_creature_subtype(&self, name: &str) -> bool;
    fn is_known_creature_type_list(&self, name: &str) -> bool;

    // --- Discover & Library-specific unextracted runtime bridges ---
    fn event_time_turn_sequence(&self, state: &State, event: EventId) -> Option<u64>;
    fn printed_mana_value_for_face_in_zone(
        &self,
        definition: &CardDefinition,
        face: np_rules_state_data::state::FaceState,
        zone: Zone,
    ) -> u32;
    fn child_cast_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<np_rules_state_data::scheduler::child_cast::ChildQuote>, Error>;
    fn discover_execute_for_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        actor: SeatId,
        max_mana_value: u32,
    ) -> Result<EffectProgress, Error>;
    fn discover_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_state_data::effects::discover::DiscoverRequest,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
    fn discover_move_validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::discover::DiscoverMove,
    ) -> Result<(), Error>;
    fn discover_move_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_state_data::effects::discover::DiscoverMove,
        selection: np_rules_state_data::events::ZoneSelection,
    ) -> Result<EffectProgress, Error>;
    fn discover_request_validate_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::discover::DiscoverRequest,
    ) -> Result<(), Error>;
    fn discover_declared_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::discover::DiscoverRequest,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error>;
    fn discover_quote_declared(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::discover::DiscoverRequest,
        offer: &np_rules_state_data::wire::Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn discover_resume_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_state_data::effects::discover::DiscoverRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn library_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        instruction: &np_card_program::artifacts::library::LibraryInstruction,
    ) -> Result<EffectProgress, Error>;
    fn library_request_validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::library::LibraryRequest,
    ) -> Result<(), Error>;
    fn library_request_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &np_rules_state_data::effects::library::LibraryRequest,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn library_request_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_state_data::effects::library::LibraryRequest,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
    fn library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        position: Option<np_rules_state_data::state::LibraryPosition>,
        cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn library_mill_enchanted_player_by_graveyard_arrivals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        arrivals: &[ZoneArrival],
    ) -> Result<bool, Error>;
    fn library_reveal_each_top_lose_mana_value_to_hand(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn library_mill(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        player: &np_card_program::artifacts::library::MillPlayer,
        count: u16,
    ) -> Result<EffectProgress, Error>;

    /// Optional profiling hook (no-op by default).
    fn profile_scope(&self, _name: &'static str) {}

    // --- Deterministic RNG (bit-identical to `rules-runtime`) ---
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, np_rules_state_data::state::StateError>;

    // --- Additional pure/cross-module bridges for full `discover.rs` body ---
    fn retained_object_owner(
        &self,
        state: &State,
        id: np_rules_state_data::state::ObjectId,
    ) -> Option<SeatId>;
    fn retained_object_definition<'a>(
        &self,
        state: &'a State,
        id: np_rules_state_data::state::ObjectId,
    ) -> Option<&'a str>;
    fn library_objects(
        &self,
        state: &State,
        seat: SeatId,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError>;
    fn shuffle_library_for_effect_event(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;
    fn decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error>;
    fn child_cast_declare_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error>;
    fn child_cast_quote_declared_action(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &np_rules_state_data::wire::Action,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn child_cast_commit_declared_action(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &np_rules_state_data::wire::Action,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error>;
    fn child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn grant_matches_child_action(
        &self,
        grant: &NativeDecisionReceipt,
        action: &np_rules_state_data::wire::Action,
    ) -> bool;
    fn prepare_zone_would_await(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<bool, EventError>;

    // --- Additional bridges for full `library.rs` body ---
    fn source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn enqueue_reflexive_operation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<(), Error>;
    fn bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error>;
    fn bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        players: &np_card_program::artifacts::RecipientRef,
    ) -> Result<Vec<SeatId>, Error>;
    fn bindings_bound_target_group(
        &self,
        entry: &StackEntry,
        group: u16,
    ) -> Result<Vec<np_rules_state_data::wire::Target>, Error>;
    fn bindings_target_context(&self, entry: &StackEntry) -> MatchContext;
    fn amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool;
    fn private_selection_matches_land_selector(
        &self,
        definition: &CardDefinition,
        selector: Option<&np_card_program::artifacts::private_selection::LandSelector>,
    ) -> bool;
    fn reveal_until_begin_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
        instruction: &np_card_program::artifacts::library::LibraryInstruction,
    ) -> Result<LibraryProgress, Error>;
    fn reveal_until_prefix_plan_damaged(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        damaged_player: bool,
    ) -> Result<PrefixPlan, Error>;
    fn reveal_until_resolve_prefix_damaged(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        damaged_player: bool,
        top: bool,
    ) -> Result<EffectProgress, Error>;
    fn reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        cards: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error>;
    fn state_begin_scry_knowledge(
        &self,
        state: &mut State,
        actor: SeatId,
        count: usize,
        cards: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn state_validate_library_selection(
        &self,
        state: &State,
        owner: SeatId,
        observed: &[ObjectRef],
        chosen: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error>;
    fn replies_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn state_record_library_knowledge(
        &self,
        state: &mut State,
        viewer: SeatId,
        owner: SeatId,
        cards: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn state_library_known_to(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn state_grant_resolution_graveyard_cast(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        b1: bool,
        b2: bool,
        b3: bool,
        b4: bool,
        b5: bool,
        b6: bool,
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn state_set_face_down(
        &self,
        state: &mut State,
        object: ObjectRef,
        face_down: bool,
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn state_attacked_opponents(&self, state: &State, actor: SeatId) -> Vec<SeatId>;
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn explorer_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(SeatId, bool, bool), Error>;
    fn replies_decode_scry_partition(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
    ) -> Result<ScryPartition, Error>;
    fn zone_details_committed_owner(
        &self,
        details: &np_rules_state_data::events::subscriptions::ZoneDetails,
    ) -> Option<SeatId>;
    fn prepare_resolved_counters_legs(
        &self,
        state: &State,
        catalog: &Catalog,
        legs: &[ResolvedCounterLeg],
        actor: SeatId,
    ) -> Result<CounterDraft, EventError>;
}
