//! Host trait bridging `np-rules-effects-zones` to unextracted `rules-runtime` modules.
//!
//! Only genuine cross-module callbacks live here (layer evaluation, events/replacements,
//! combat/attachments/actions/scheduler hooks, and unextracted sibling `effects::*` helpers).
//! Pure-data helpers over `np-rules-state-data` / `np-card-program` live in `crate::compat`.

use std::collections::BTreeMap;
use std::fmt;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::{
    ControlTarget, ReanimateDelayedDeparture, TokenCleanup,
};
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::CombatImpulse;
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, CounterKind, Keyword, ManaBundle,
    ManaColor, ManaRetention, ManaSpendRestriction, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement,
};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::cost::CostDeclaration;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::damage::{
    DamageContinuation, DamageProposal, DamageSource, DamageTarget, ReplacementChoice,
    ReplacementSelection, SourceColors,
};
use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
use np_rules_state_data::events::destruction_regeneration::{
    DestructionContinuation, DestructionProposal,
};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    MadnessRedirect, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, Trigger};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentTarget, Card, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId,
    State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};

use crate::compat::{EffectProgress, MatchContext};

macro_rules! opaque_handle {
    ($(#[$meta:meta])* $name:ident) => {
        $(#[$meta])*
        pub struct $name(pub Box<dyn std::any::Any>);

        impl fmt::Debug for $name {
            fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str(concat!(stringify!($name), "(..)"))
            }
        }

        impl $name {
            pub fn new<T: 'static>(value: T) -> Self {
                Self(Box::new(value))
            }

            pub fn downcast_ref<T: 'static>(&self) -> Option<&T> {
                self.0.downcast_ref::<T>()
            }

            pub fn downcast_mut<T: 'static>(&mut self) -> Option<&mut T> {
                self.0.downcast_mut::<T>()
            }

            pub fn into_inner<T: 'static>(self) -> Result<T, Self> {
                match self.0.downcast::<T>() {
                    Ok(boxed) => Ok(*boxed),
                    Err(any) => Err(Self(any)),
                }
            }
        }
    };
}

opaque_handle!(
    /// Opaque handle carrying a host-owned `events::ZoneDraft` between prepare/resume and commit.
    ZoneDraft
);
opaque_handle!(
    /// Opaque handle carrying a host-owned `events::DamageDraft` between prepare/resume and commit.
    DamageDraft
);
opaque_handle!(
    /// Opaque handle carrying a host-owned `events::DestructionDraft` between prepare and finish.
    DestructionDraft
);
opaque_handle!(
    /// Opaque handle carrying a host-owned `events::PreparedCounters`.
    PreparedCounters
);
opaque_handle!(
    /// Opaque handle carrying a host-owned `events::FaceUpExileProof`.
    FaceUpExileProof
);

/// Progress result of preparing or resuming a zone transition.
#[derive(Debug)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// Progress result of preparing or resuming a damage batch.
#[derive(Debug)]
pub enum DamageProgress {
    Complete(DamageDraft),
    Awaiting(DamageContinuation),
}

/// Progress result of preparing a destruction batch.
#[derive(Debug)]
pub enum DestructionProgress {
    Complete(DestructionDraft),
    Awaiting(DestructionContinuation),
}

/// Progress result of preparing a single draw.
#[derive(Debug)]
pub enum DrawProgress {
    Prohibited,
    Empty,
    Zone(ZoneProgress),
}

/// Committed outcome of a single draw attempt.
#[derive(Clone, Debug, Eq, PartialEq)]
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

/// Mode for single-draw preparation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawMode {
    Opening,
    DuringPlay,
}

/// Bridge DTO mirroring `actions::targets::TargetContext`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

/// Bridge DTO mirroring `events::life::LifeGainPlan`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    FixedMany { seats: Vec<SeatId>, amount: u32 },
    ActualLossSum { seat: SeatId },
}

/// Bridge DTO mirroring `events::life::LifeBatch`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LifeBatch {
    pub losses: Vec<(SeatId, u32)>,
    pub gain: LifeGainPlan,
    pub source: Option<DamageSource>,
    pub cause: Option<EventId>,
}

/// Bridge DTO mirroring `events::life_replacement::LifeChangeResolution`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LifeChangeResolution {
    pub gain: u32,
    pub loss: u32,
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

/// Bridge DTO mirroring `attachments::AuraEntry`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntry {
    SpellTarget(ObjectRef),
    SpellTargetPlayer(SeatId),
    EffectRecipient(ObjectRef),
    EffectPlayer(SeatId),
    Unspecified,
}

/// Bridge DTO mirroring `attachments::AuraEntryFailure`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntryFailure {
    RemainInOrigin,
    StackToOwnersGraveyard,
}

/// Bridge DTO mirroring `attachments::AuraPlacement`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraPlacement {
    Spell,
    Effect,
}

/// Bridge DTO mirroring `attachments::PreparedAuraAttachment`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedAuraAttachment {
    pub source: ObjectRef,
    pub origin: Zone,
    pub controller: SeatId,
    pub recipient: AttachmentTarget,
    pub placement: AuraPlacement,
}

/// Bridge DTO mirroring `attachments::AuraEntryProgress`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AuraEntryProgress {
    Attach(PreparedAuraAttachment),
    Choose(AuraEntryChoice),
    NoEntry(AuraEntryFailure),
}

/// Bridge DTO mirroring `combat::protection::ProtectionSource`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProtectionSource {
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub colors: SourceColors,
    pub mana_value: Option<u32>,
    pub controller: Option<SeatId>,
}

impl ProtectionSource {
    pub fn from_facts(facts: &CharacteristicFacts) -> Self {
        use crate::compat::SourceColorsExt as _;
        Self {
            card_types: facts.types.clone(),
            subtypes: facts.subtypes.clone(),
            colors: SourceColors::from_colors(&facts.colors),
            mana_value: facts.mana_value,
            controller: Some(facts.controller),
        }
    }
}

/// Bridge DTO mirroring `effects::mode_body::AdmittedInstruction`.
#[derive(Clone, Debug)]
pub struct AdmittedInstruction<'a> {
    pub mode: Option<np_card_program::artifacts::cost::ModeId>,
    pub path: InstructionPath,
    pub operation: &'a Operation,
    pub body: &'a [Operation],
}

/// Bridge DTO mirroring `effects::mana_op::ManaRecipient`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ManaRecipient {
    #[default]
    Controller,
    ContextPlayer,
}

/// Bridge DTO mirroring `effects::counter_followup::CounterDestination`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum CounterDestination {
    #[default]
    Graveyard,
    Exile,
    OwnerHand,
    OwnerLibraryTop,
    OwnerLibraryBottom,
}

/// Bridge DTO mirroring `effects::batch::canonical::PreparedCanonicalEffect`.
#[derive(Clone, Debug)]
pub enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    DrawMany { plan: Vec<(SeatId, u32)> },
    Destruction(Vec<DestructionProposal>),
}

/// Bridge DTO mirroring `effects::dungeon::DungeonId`.
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct DungeonId(pub String);

/// Bridge DTO mirroring `effects::dungeon::DungeonRoomRef`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DungeonRoomRef {
    pub dungeon: DungeonId,
    pub room: u8,
}

/// Lightweight read frame delegating `current` queries to [`EffectsZonesHost`].
pub struct CharacteristicRead<'a> {
    host: &'a dyn EffectsZonesHost,
    state: &'a State,
    catalog: &'a Catalog,
}

impl<'a> CharacteristicRead<'a> {
    pub fn new(host: &'a dyn EffectsZonesHost, state: &'a State, catalog: &'a Catalog) -> Self {
        Self {
            host,
            state,
            catalog,
        }
    }

    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host
            .current_characteristics(self.state, self.catalog, object)
    }
}

/// Object-safe host trait bridging `np-rules-effects-zones` to unextracted `rules-runtime` modules.
pub trait EffectsZonesHost {
    // --- Pending actor / frame helpers ---
    fn pending_instruction_actor(&self, pending: &PendingInstruction) -> SeatId;
    fn pending_instruction_owned_path(&self, pending: &PendingInstruction) -> Option<InstructionPath>;
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error>;
    fn current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<AdmittedInstruction<'a>>, Error>;
    fn next_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a Operation>, Error>;
    fn path_operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error>;
    fn path_enter_branch(
        &self,
        operation: &Operation,
        path: &InstructionPath,
        branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error>;
    fn path_after_child_commit(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<InstructionPath>, Error>;

    // --- Layer queries & modifiers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn printed_mana_value(
        &self,
        catalog: &Catalog,
        definition_id: &str,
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
    fn layers_add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error>;
    fn layers_add_zone_object_keywords(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        keywords: Vec<Keyword>,
    ) -> Result<(), Error>;

    // --- Actions / combat / attachments ---
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        wanted: TargetGroupId,
    ) -> Result<&'a [Target], Error>;
    fn sealed_counter_prohibition(&self, entry: &StackEntry) -> bool;
    fn protected_from(
        &self,
        grants: &[ProtectionQuality],
        source: Option<ProtectionSource>,
    ) -> Result<bool, Error>;
    fn combat_attack_choice_values(&self, aims: &[AttackRecipient]) -> Vec<ChoiceValue>;
    fn combat_attacking_entry_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error>;
    fn combat_beginning_combat_receipt(&self, state: &State) -> Option<EventId>;
    fn prepare_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        source: ObjectRef,
        controller: SeatId,
        entry: AuraEntry,
    ) -> Result<AuraEntryProgress, Error>;
    fn resume_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        choice: &AuraEntryChoice,
        selected: ObjectRef,
    ) -> Result<PreparedAuraAttachment, Error>;
    fn aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        reply: &Selection,
    ) -> Result<ZoneSelection, Error>;
    fn damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot;
    fn decode_damage_replacement(
        &self,
        choice: &ReplacementChoice,
        selection: &Selection,
    ) -> Result<ReplacementSelection, Error>;
    fn original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error>;
    fn original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error>;

    // --- Event reads ---
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn journal<'a>(&self, state: &'a State) -> &'a [Event];
    fn has_event_time(&self, state: &State) -> bool;
    fn event_turn_sequence(&self, state: &State, event: EventId) -> Option<u64>;
    fn is_controller_end_step(&self, state: &State, controller: SeatId, occurrence: EventId) -> bool;
    fn departure<'a>(&self, state: &'a State, reference: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn controller_had_battlefield_departure_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> bool;
    fn mana_added_by_ability_this_turn(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, EventError>;
    fn shares_public_name(&self, first: &str, second: &str) -> bool;
    fn madness_discard_redirect(
        &self,
        definition: &CardDefinition,
    ) -> Result<Option<MadnessRedirect>, EventError>;
    fn waiting_triggers_for_source(&self, state: &State, object: ObjectRef) -> Vec<Trigger>;
    fn can_pay_life_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<bool, EventError>;

    // --- Event mutations & pipelines ---
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn move_zone(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
    ) -> Result<ZoneArrival, EventError>;
    fn zone_draft_mark_source_sacrifice(
        &self,
        draft: &mut ZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> Result<(), EventError>;
    fn prepare_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, EventError>;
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
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn prepare_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError>;
    fn resume_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        suspended: DamageContinuation,
        selection: ReplacementSelection,
    ) -> Result<DamageProgress, EventError>;
    fn validate_damage_continuation_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        suspended: &DamageContinuation,
    ) -> Result<(), EventError>;
    fn commit_damage_with_catalog_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DamageDraft,
        cause: Option<EventId>,
    ) -> Result<(), EventError>;
    fn prepare_draw_one(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<DrawProgress, EventError>;
    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
        saved: &ZoneContinuation,
    ) -> Result<(), EventError>;
    fn commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
        draft: Option<ZoneDraft>,
    ) -> Result<DrawResult, EventError>;
    fn prepare_destruction_progress(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DestructionProposal>,
        companions: Vec<ZoneProposal>,
    ) -> Result<DestructionProgress, EventError>;
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: LifeBatch,
    ) -> Result<(), EventError>;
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
    fn pay_life_with_event(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn resolve_life_loss(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        is_radiation: bool,
    ) -> Result<LifeChangeResolution, EventError>;
    fn prepare_resolved_counters(
        &self,
        state: &State,
        legs: Vec<ResolvedCounterLeg>,
    ) -> Result<PreparedCounters, EventError>;
    fn commit_counters(
        &self,
        state: &mut State,
        prepared: PreparedCounters,
    ) -> Result<Vec<EventId>, EventError>;
    fn commit_counters_recording_types(
        &self,
        state: &mut State,
        catalog: Option<&Catalog>,
        prepared: PreparedCounters,
    ) -> Result<Vec<EventId>, EventError>;
    fn commit_effect_sacrifices(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_ordinary_tap(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Option<EventId>, EventError>;
    fn produce_chosen_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        bundle: ManaBundle,
        amount: u32,
        combination: bool,
        colors: [bool; 5],
    ) -> Result<EventId, EventError>;
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: SeatId,
        bundle: ManaBundle,
        retain_until: ManaRetention,
        restriction: Option<ManaSpendRestriction>,
    ) -> Result<EventId, EventError>;
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;
    fn publish_airbend_arrival(
        &self,
        state: &mut State,
        arrival: &ZoneArrival,
    ) -> Result<(), EventError>;
    fn publish_attacking_opponent_top(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError>;
    fn publish_combat_impulse_exile(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: EventId,
        mode: CombatImpulse,
    ) -> Result<FaceUpExileProof, EventError>;
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;
    fn publish_end_step_opponent_top(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrival: &ZoneArrival,
        end_step: EventId,
    ) -> Result<FaceUpExileProof, EventError>;
    fn publish_exploited(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        sacrificed: ObjectRef,
        controller: SeatId,
        zone_event: EventId,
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
    fn publish_opponent_top_for_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError>;
    fn publish_opponent_top_prefix_until_next_own_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError>;

    // --- Unextracted sibling `effects::*` helpers ---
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
    fn bindings_declared_target_groups<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error>;
    fn bindings_effective_target_groups<'a>(
        &self,
        state: &'a State,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error>;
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
    fn bindings_paid_spell_declaration<'catalog, 'frame>(
        &self,
        catalog: &'catalog Catalog,
        entry: &'frame StackEntry,
    ) -> Result<(&'catalog CostSpec, &'frame CostDeclaration), Error>;
    fn layers_mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;
    fn bindings_prior_zone_target_in<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        slot: usize,
        origin: Zone,
    ) -> Result<&'a DepartureReceipt, Error>;
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error>;
    fn bindings_target_context(&self, entry: &StackEntry) -> TargetContext;
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error>;
    fn batch_bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error>;
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<DamageSource, Error>;
    fn batch_validate_damageable_target(
        &self,
        state: &State,
        catalog: &Catalog,
        target: DamageTarget,
    ) -> Result<(), Error>;
    fn ordinary_zone_options(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        proposals: &[ZoneProposal],
    ) -> Result<ZoneOptions, Error>;
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
        path: &InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn finish_zone_change_with_attachment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
        progress: ZoneProgress,
        attachment: Option<&PreparedAuraAttachment>,
    ) -> Result<EffectProgress, Error>;
    fn finish_sweep_destruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        progress: DestructionProgress,
    ) -> Result<EffectProgress, Error>;
    fn finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: DamageProgress,
    ) -> Result<EffectProgress, Error>;
    fn commit_counter_legs(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        legs: Vec<ResolvedCounterLeg>,
    ) -> Result<bool, Error>;
    fn create_token_for(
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
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<EffectProgress, Error>;
    fn modifiers_modify_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        modifier: &Modifier,
        condition: Option<&ObjectPredicate>,
    ) -> Result<bool, Error>;
    fn gain_control_chosen_control_subject(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ControlTarget,
    ) -> Result<Option<ObjectRef>, Error>;
    fn gain_control_transfer_to_chosen_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ControlTarget,
        recipient: SeatId,
    ) -> Result<bool, Error>;
    fn movement_proposals(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
    ) -> Result<Vec<ZoneProposal>, Error>;
    fn seal_tomb_reply(
        &self,
        receipt: np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn seal_effect_objects(
        &self,
        receipt: np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<np_rules_state_data::scheduler::NativeDecisionReceipt, Error>;
    fn validate_effect_objects(
        &self,
        receipt: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn attached_permanent_resolve_attached_permanent(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        required_types: &[CardType],
        required_color: Option<ManaColor>,
    ) -> Result<Option<ObjectRef>, Error>;
    fn counter_followup_authorize_stack_counter_target(
        &self,
        state: &State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error>;
    fn counter_followup_counter_context_target_with_destination(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
        destination: CounterDestination,
    ) -> Result<bool, Error>;
    fn counter_followup_static_uncounterable(
        &self,
        state: &State,
        catalog: &Catalog,
        target_entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn delayed_schedule_register_reanimation_departure(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        arrival: &ZoneArrival,
        departure: &ReanimateDelayedDeparture,
    ) -> Result<(), Error>;
    fn discover_mana_value(&self, card: &CardDefinition) -> u32;
    fn discover_shuffle_then_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        object: ObjectRef,
        owner: SeatId,
        limit: u32,
    ) -> Result<EffectProgress, Error>;
    fn lone_blocker_slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<(SeatId, ChoiceSlot)>, Error>;
    fn lone_blocker_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        except: Option<ObjectRef>,
    ) -> Result<EffectProgress, Error>;
    fn prevention_redirect_controlled_damage_to(
        &self,
        state: &mut State,
        entry: &StackEntry,
        permanent: ObjectRef,
    ) -> Result<bool, Error>;
    fn admission_is_named_hand_cast_win(
        &self,
        ability: &AbilityDefinition,
        op: &Operation,
    ) -> bool;
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), EventError>;
    fn shuffle_library(
        &self,
        state: &mut State,
        owner: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        bound: u64,
    ) -> Result<u64, np_rules_state_data::state::StateError>;
    fn recognized_incarnation(&self, state: &State, reference: ObjectRef) -> bool;
    fn has_terminal_source_move(&self, tail: &[Operation]) -> bool;
    fn exile_proof_arrivals<'a>(&self, proof: &'a FaceUpExileProof) -> &'a [ObjectRef];
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &FaceUpExileProof,
    ) -> Result<(), EventError>;
    fn mark_exile_designation(
        &self,
        state: &mut State,
        owner: SeatId,
        object: ObjectRef,
        designation: np_rules_state_data::state::ExileDesignationKind,
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn clear_exile_designation(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Option<np_rules_state_data::state::ExileDesignation>;
    fn has_live_madness(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn bind_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn linked_exile_return_targets(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<(ObjectRef, SeatId)>;
    fn validate_distinct_opponent_battlefield_targets(
        &self,
        state: &State,
        actor: SeatId,
        targets: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError>;
    fn mana_op_execute_for_recipient(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        color: ManaColor,
        amount: &AmountExpr,
        retain_until: ManaRetention,
        spend_restriction: Option<ManaSpendRestriction>,
        recipient: ManaRecipient,
    ) -> Result<Option<EventId>, Error>;
    fn departed_return_on_departure_sources(
        &self,
        state: &State,
    ) -> Vec<ObjectRef>;
    fn return_linked_exiled_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Result<Vec<(np_rules_state_data::state::ExileLink, SeatId)>, np_rules_state_data::state::StateError>;
    fn prepared_counters_bind_entry_actors(
        &self,
        prepared: &mut PreparedCounters,
        state: &State,
    ) -> Result<(), EventError>;
    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef>;
    fn scry_candidates(
        &self,
        state: &State,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError>;
    fn linked_exile_return_targets_checked(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Result<Vec<(ObjectRef, SeatId)>, np_rules_state_data::state::StateError>;
    fn drain_exile_links_for_source(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<np_rules_state_data::state::ExileLink>;
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error>;
}
