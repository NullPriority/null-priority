//! Object-safe host trait bridging `np-rules-effects-core` to unextracted `rules-runtime` modules.

use std::any::Any;
use std::collections::BTreeMap;
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup};
use np_card_program::artifacts::cost::{CostSlotId, ModeId};
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PaidObjectCost};
pub use np_card_program::combat_spec::CreatureDamageMode;
use np_card_program::event_spec::EventTimePhase;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::instruction::{
    CreatureDamageCohort, DeathExileScope, EventObjectRef, Operation,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{
    AmountExpr, EffectiveStat, PublicCondition, QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardType, CounterKind, ManaCost, ManaRetention,
    ManaSpendRestriction, ObjectPredicate, TargetRequirement,
};
use np_rules_state_data::artifacts::Catalog;
pub use np_card_program::layer_spec::{Duration, Modifier};
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_rules_state_data::actions::{QuotedManaPrice, ResolutionManaRequest};
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger};
use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
use np_rules_state_data::events::{
    CommittedTapCause, DamageContinuation, DamageProposal, DamageSource, DamageTarget,
    DepartureCause, DestructionContinuation, DestructionProposal, Event, EventError, EventId,
    EventKind, LibraryRevealReceipt, ModifierId, NewDamageModifier, TriggerContext, ZoneArrival,
    ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentTarget, Card, ManaPool, ObjectRef, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};
use serde::{Deserialize, Serialize};

use crate::EffectProgress;

/// Canonical 5 basic land types (matches `layers::BASIC_LAND_TYPES`).
pub const BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains, BasicLandType::Island, BasicLandType::Swamp,
    BasicLandType::Mountain, BasicLandType::Forest,
];
/// Reply slot name matching `scheduler::replies::SELECTION_CARDS`.
pub const SELECTION_CARDS: &str = "selection_cards";

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext { pub controller: SeatId, pub source: Option<ObjectRef> }

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct TargetContext { pub actor: SeatId, pub source: Option<ObjectRef>, pub source_stack: Option<np_rules_state_data::state::StackId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage { StablePublic, Complete }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RevealedCreature { pub object: ObjectRef, pub colorless: bool, pub power: Option<i32>, pub mana_value: u32 }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ExtendedReduction {
    Count, MaximumNameCount, Maximum(EffectiveStat), MaximumPowerOrToughness,
    Minimum(EffectiveStat), Sum(EffectiveStat), DistinctTypes, DistinctPermanentTypes,
    DistinctSubtypes, DistinctColors, DistinctPublicNames, Distinct(EffectiveStat),
    MaximumManaValue, SumManaValue, DistinctManaValues, NamedCounterTotal(CounterKind),
}
impl From<QueryReduction> for ExtendedReduction {
    fn from(v: QueryReduction) -> Self {
        match v {
            QueryReduction::Count => Self::Count,
            QueryReduction::MaximumNameCount => Self::MaximumNameCount,
            QueryReduction::Maximum(s) => Self::Maximum(s),
            QueryReduction::MaximumPowerOrToughness => Self::MaximumPowerOrToughness,
            QueryReduction::Minimum(s) => Self::Minimum(s),
            QueryReduction::Sum(s) => Self::Sum(s),
            QueryReduction::DistinctTypes => Self::DistinctTypes,
            QueryReduction::DistinctPermanentTypes => Self::DistinctPermanentTypes,
            QueryReduction::DistinctSubtypes => Self::DistinctSubtypes,
            QueryReduction::DistinctColors => Self::DistinctColors,
            QueryReduction::DistinctPublicNames => Self::DistinctPublicNames,
            QueryReduction::Distinct(s) => Self::Distinct(s),
            QueryReduction::MaximumManaValue => Self::MaximumManaValue,
            QueryReduction::SumManaValue => Self::SumManaValue,
            QueryReduction::DistinctManaValues => Self::DistinctManaValues,
            QueryReduction::NamedCounterTotal(k) => Self::NamedCounterTotal(k),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PermanentStatusChange {
    BecomeMonstrous(u32), BecomeRenowned, Harness,
    SetClassLevel { expected: Option<u8>, level: u8 }, Unearth, BecomeSaddled, SolveCase,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection { Place, Remove, PayRemoval }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef, pub counter: CounterKind, pub direction: CounterDirection,
    pub amount: u32, pub cause: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate { pub object: ObjectRef, pub counter: CounterKind, pub before: u32, pub after: u32 }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt { pub event: EventId, pub update: CounterAmountUpdate }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntry { SpellTarget(ObjectRef), SpellTargetPlayer(SeatId), EffectRecipient(ObjectRef), EffectPlayer(SeatId), Unspecified }

#[derive(Clone)]
pub struct PreparedCounters(pub Arc<dyn Any + Send + Sync>);

impl PreparedCounters {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self { Self(Arc::new(value)) }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> { self.0.downcast_ref::<T>() }
}

impl std::fmt::Debug for PreparedCounters {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PreparedCounters").finish_non_exhaustive()
    }
}

#[derive(Clone)]
pub struct DestructionDraft(pub Arc<dyn Any + Send + Sync>);

impl DestructionDraft {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self { Self(Arc::new(value)) }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> { self.0.downcast_ref::<T>() }
}

impl std::fmt::Debug for DestructionDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DestructionDraft").finish_non_exhaustive()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval { pub payer: SeatId, pub ability: String, pub slot: CostSlotId, pub subject: ObjectRef, pub counter: CounterKind, pub amount: u32 }

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool, pub attachments: bool, pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
    #[serde(default)] pub counters: bool,
    #[serde(default)] pub modified: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LifeGainPlan { None, Fixed { seat: SeatId, amount: u32 }, FixedMany { seats: Vec<SeatId>, amount: u32 }, ActualLossSum { seat: SeatId } }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LifeBatch { pub losses: Vec<(SeatId, u32)>, pub gain: LifeGainPlan, pub source: Option<DamageSource>, pub cause: Option<EventId> }

#[derive(Clone)]
pub struct DamageDraft {
    pub handle: Arc<dyn Any + Send + Sync>,
    pub original_rows: Vec<(Option<ObjectRef>, DamageTarget, u32, bool)>,
    pub originally_proposed: Vec<ObjectRef>,
    pub original_damaged_creatures: Vec<ObjectRef>,
}
impl Default for DamageDraft {
    fn default() -> Self {
        Self {
            handle: Arc::new(()),
            original_rows: Vec::new(),
            originally_proposed: Vec::new(),
            original_damaged_creatures: Vec::new(),
        }
    }
}
impl std::fmt::Debug for DamageDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DamageDraft")
            .field("original_rows", &self.original_rows.len())
            .finish_non_exhaustive()
    }
}
impl DamageDraft {
    pub fn original_dealt_by(&self, source: Option<ObjectRef>) -> Result<u32, EventError> {
        self.original_rows.iter().filter(|(s, _, _, _)| *s == source)
            .try_fold(0u32, |t, (_, _, a, _)| t.checked_add(*a).ok_or(EventError::Invalid("original dealt damage exceeds u32")))
    }
    pub fn original_positive_damage(&self, source: Option<ObjectRef>) -> impl Iterator<Item = (DamageTarget, u32, bool)> + '_ {
        self.original_rows.iter().filter(move |(s, _, a, _)| *a > 0 && *s == source).map(|(_, t, a, d)| (*t, *a, *d))
    }
    pub fn originally_proposed_objects(&self) -> Vec<ObjectRef> { self.originally_proposed.clone() }
    pub fn original_damaged_creatures(&self) -> Vec<ObjectRef> { self.original_damaged_creatures.clone() }
}

#[derive(Clone, Debug)]
pub enum DamageProgress { Complete(DamageDraft), Awaiting(DamageContinuation) }

#[derive(Clone)]
pub struct ZoneDraft(pub Arc<dyn Any + Send + Sync>);

impl Default for ZoneDraft {
    fn default() -> Self { Self(Arc::new(())) }
}

impl ZoneDraft {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self { Self(Arc::new(value)) }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> { self.0.downcast_ref::<T>() }
}

impl std::fmt::Debug for ZoneDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ZoneDraft").finish_non_exhaustive()
    }
}

#[derive(Clone, Debug)]
pub enum ZoneProgress { Complete(ZoneDraft), Awaiting(ZoneContinuation) }

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DestructionOutcome {
    pub arrivals: Vec<ZoneArrival>, pub regenerated: Vec<ObjectRef>,
    pub umbra_protected: Vec<ObjectRef>, pub shield_protected: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AuraEntryFailure { RemainInOrigin, StackToOwnersGraveyard }

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AuraPlacement { Spell, Effect }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedAuraAttachment {
    pub source: ObjectRef, pub origin: Zone, pub controller: SeatId,
    pub recipient: AttachmentTarget, pub placement: AuraPlacement,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AuraEntryProgress { Attach(PreparedAuraAttachment), Choose(AuraEntryChoice), NoEntry(AuraEntryFailure) }

pub struct BoundAbilityBody<'a> {
    pub targets: &'a [TargetRequirement], pub target_groups: &'a [TargetGroup],
    pub instructions: &'a [Operation], pub mode: Option<ModeId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>, pub can_finish: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate { pub slot: String, pub domain: QuotedSlotDomain }
impl QuoteDomainUpdate {
    pub fn constrained(slot: &ChoiceSlot) -> Self {
        Self { slot: slot.id.clone(), domain: QuotedSlotDomain::Constrained { min: slot.min, max: slot.max, options: slot.options.clone() } }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain { Unchanged, Inactive, Constrained { min: u16, max: u16, options: Vec<ChoiceValue> } }

pub enum ResolutionPaymentAnswer { Declined, Paid(ManaPool) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EventTimeInfo { pub turn_sequence: u64, pub phase: EventTimePhase, pub active_player: Option<SeatId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourceAuraAttachment { pub source: ObjectRef, pub recipient: AttachmentTarget }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CrimeRecord { pub event: EventId, pub stack: np_rules_state_data::state::StackId, pub actor: SeatId, pub turn_sequence: u64 }

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EventChanges { pub objects: Vec<ObjectRef>, pub players: Vec<SeatId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CleanupBoundary { EndStep, Cleanup }

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ScheduledCleanup {
    pub kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind,
    pub boundary: CleanupBoundary, pub controller: SeatId, pub objects: Vec<ObjectRef>,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scheduled_trigger: Option<np_rules_state_data::effects::delayed::DelayedTriggerId>,
}

/// Object-safe host trait bridging `np-rules-effects-core` to unextracted `rules-runtime` modules.
pub trait EffectsCoreHost {
    // --- Actions ---
    fn target_is_legal(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error>;
    fn bound_mode_parts_for_entry<'a>(&self, ability: &'a AbilityDefinition, entry: &StackEntry) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn bound_ability_body<'a>(&self, ability: &'a AbilityDefinition, paid: Option<&PaidCostReceipt>) -> Result<BoundAbilityBody<'a>, Error>;
    fn spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)>;
    fn resolution_mana_quote(&self, state: &State, catalog: &Catalog, request: &ResolutionManaRequest, selection: &Selection) -> Result<PaymentQuote, Error>;
    fn resolution_mana_slots(&self, state: &State, catalog: &Catalog, request: &ResolutionManaRequest) -> Result<Vec<ChoiceSlot>, Error>;
    fn commit_resolution_mana(&self, state: &mut State, catalog: &Catalog, request: &ResolutionManaRequest, selection: &Selection) -> Result<ResolutionPaymentAnswer, Error>;
    fn resolution_ability<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error>;

    // --- State mutations ---
    fn commit_permanent_status_change(&self, state: &mut State, object: ObjectRef, change: PermanentStatusChange) -> Result<(), StateError>;
    fn validate_reanimate_target(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<(), StateError>;
    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, StateError>;

    // --- Layers ---
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn select_battlefield(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, context: MatchContext) -> Result<Vec<ObjectRef>, Error>;
    fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn add_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, modifier: Modifier) -> Result<(), Error>;
    fn add_until_end_of_turn_set(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], modifier: Modifier) -> Result<(), Error>;
    fn read_quantity(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error>;
    fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i64>, Error>;
    fn read_source_stat(&self, state: &State, catalog: &Catalog, source: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error>;
    fn read_target_stat(&self, state: &State, catalog: &Catalog, target: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error>;
    fn reduce_extended(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, reduction: ExtendedReduction, context: MatchContext, stage: ReadStage, members: Vec<ObjectRef>) -> Result<i64, Error>;
    fn count_controlled_type(&self, state: &State, catalog: &Catalog, seat: SeatId, card_type: CardType) -> Result<i32, Error>;
    fn mana_value_of(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<u32>, Error>;
    fn printed_mana_value(&self, def: &np_card_program::artifacts::CardDefinition) -> u32;
    fn public_effect_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error>;
    fn distinct_attackers_this_turn(&self, state: &State, controller: Option<SeatId>) -> Result<usize, Error>;
    fn controller_largest_creature_type_group(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i32>, Error>;
    fn unique_player_maximum(&self, state: &State, catalog: &Catalog, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric) -> Result<Option<SeatId>, Error>;

    // --- Combat ---
    fn live_battlefield_creatures(&self, state: &State, catalog: &Catalog, exclude: Option<ObjectRef>) -> Result<Vec<ObjectRef>, Error>;
    fn prepare_creature_damage(&self, state: &State, catalog: &Catalog, striker: Option<ObjectRef>, other: Option<ObjectRef>, mode: CreatureDamageMode) -> Result<Vec<DamageProposal>, Error>;
    fn prepare_cohort_damage(&self, state: &State, catalog: &Catalog, strikers: &[ObjectRef], recipients: &[ObjectRef], mode: CreatureDamageMode, skip_self: bool) -> Result<Vec<DamageProposal>, Error>;
    fn prepare_simultaneous_self_damage(&self, state: &State, catalog: &Catalog) -> Result<Vec<DamageProposal>, Error>;
    fn prepare_power_sweep(&self, state: &State, catalog: &Catalog, source: ObjectRef, spell_controller: SeatId) -> Result<Vec<DamageProposal>, Error>;
    fn prepare_power_to_own_controller(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Vec<DamageProposal>, Error>;
    fn prepare_creature_controller_hits(&self, state: &State, catalog: &Catalog, amount: u32) -> Result<Vec<DamageProposal>, Error>;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn expected_source_cost(&self, ability: &AbilityDefinition) -> Result<Option<(Zone, np_rules_state_data::events::PaidDepartureKind)>, Error>;
    fn copied_announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32>;
    fn latest_retarget_groups<'a>(&self, state: &'a State, stack_id: np_rules_state_data::state::StackId) -> Option<&'a [DeclaredTargetGroup]>;
    fn seal_effect_objects(&self, grant: np_rules_state_data::scheduler::NativeDecisionReceipt, state: &mut State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<np_rules_state_data::scheduler::NativeDecisionReceipt, Error>;
    fn validate_effect_objects(&self, grant: &np_rules_state_data::scheduler::NativeDecisionReceipt, state: &State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<(), Error>;

    // --- Attachments ---
    fn prepare_aura_entry(&self, state: &State, catalog: &Catalog, spec: &np_card_program::artifacts::attachment::AuraEnchant, source: ObjectRef, controller: SeatId, entry: AuraEntry) -> Result<AuraEntryProgress, Error>;
    fn resume_aura_entry(&self, state: &State, catalog: &Catalog, spec: &np_card_program::artifacts::attachment::AuraEnchant, choice: &AuraEntryChoice, selected: ObjectRef) -> Result<PreparedAuraAttachment, Error>;

    // --- Events ---
    fn event_time_info(&self, state: &State, event: EventId) -> Option<EventTimeInfo>;
    fn has_event_time(&self, state: &State) -> bool;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError>;
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn intervening_condition_holds(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, EventError>;
    fn damage_source_for_object(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<DamageSource>, EventError>;
    fn damage_source_for_resolution(&self, state: &State, catalog: &Catalog, reference: ObjectRef, sealed: Option<DamageSource>) -> Result<Option<DamageSource>, EventError>;
    fn damage_source_from_facts_for_catalog(&self, facts: &CharacteristicFacts, commander: Option<np_rules_state_data::state::CommanderDesignationId>, catalog: &Catalog) -> DamageSource;
    fn prepare_damage_with_catalog(&self, state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError>;
    fn commit_damage_with_catalog_cause(&self, state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>) -> Result<(), EventError>;
    fn register_damage_modifier(&self, state: &mut State, spec: NewDamageModifier) -> Result<ModifierId, EventError>;
    fn register_chosen_source_redirection(&self, state: &mut State, chosen_source: ObjectRef, subject: Option<DamageTarget>, destination: DamageTarget, version: Option<u32>, expires_after_turn: Option<u64>, label: String) -> Result<ModifierId, EventError>;
    fn register_chosen_source_shield(&self, state: &mut State, chosen_source: ObjectRef, subject: Option<DamageTarget>, limit: Option<u32>, expires_after_turn: Option<u64>, label: String) -> Result<ModifierId, EventError>;
    fn prepare_resolved_counters_with_actor(&self, state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<PreparedCounters, EventError>;
    fn commit_counters(&self, state: &mut State, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError>;
    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError>;
    fn commit_counters_recording_types(&self, state: &mut State, catalog: Option<&Catalog>, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError>;
    fn prepare_counter_payment(&self, state: &State, paid: &PaidCounterRemoval) -> Result<PreparedCounters, EventError>;
    fn validate_paid_counter_removal(&self, state: &State, removal: EventId, paid: &PaidCounterRemoval) -> Result<(), EventError>;
    fn prepare_zone_change(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, EventError>;
    fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, EventError>;
    fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_attached(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &np_card_program::artifacts::attachment::AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError>;
    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError>;
    fn prepare_destructions(&self, state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>, companions: Vec<ZoneProposal>) -> Result<DestructionDraft, EventError>;
    fn commit_destructions(&self, state: &mut State, catalog: &Catalog, draft: DestructionDraft) -> Result<DestructionOutcome, EventError>;
    fn commit_destructions_with_demands(&self, state: &mut State, catalog: &Catalog, draft: DestructionDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<DestructionOutcome, EventError>;
    fn mark_death_exile(&self, marks: &mut Vec<np_rules_state_data::events::destruction_regeneration::DeathExileMark>, subject: ObjectRef, scope: DeathExileScope, expires_in_turn: u64) -> bool;
    fn commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError>;
    fn commit_public_tap_state_snapshot(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool) -> Result<Vec<EventId>, EventError>;
    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError>;
    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError>;
    fn lose_life(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError>;
    fn lose_life_batch(&self, state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>) -> Result<Vec<EventId>, EventError>;
    fn apply_life_batch(&self, state: &mut State, catalog: &Catalog, batch: LifeBatch) -> Result<(), EventError>;
    fn produce_fixed_effect_mana(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, bundle: [u32; 6], retain_until: ManaRetention, spend_restriction: Option<ManaSpendRestriction>) -> Result<EventId, EventError>;
    fn publish_resolution_mana_paid_with_catalog(&self, state: &mut State, catalog: &Catalog, resolving: np_rules_state_data::state::StackId, payer: SeatId, spent: ManaPool, cause: Option<EventId>, target_spell: Option<np_rules_state_data::state::StackId>) -> Result<EventId, EventError>;
    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<EventId, EventError>;
    fn optional_trigger_result_available(&self, state: &State, source: ObjectRef, ability: &str) -> bool;
    fn claim_optional_trigger_result(&self, state: &mut State, source: ObjectRef, ability: &str) -> Result<bool, EventError>;
    fn reveal_public_library_top(&self, state: &mut State, owner: SeatId, shuffle: EventId) -> Result<Option<LibraryRevealReceipt>, EventError>;
    fn reveal_public_library_top_caused(&self, state: &mut State, owner: SeatId, cause: Option<EventId>) -> Result<Option<LibraryRevealReceipt>, EventError>;
    fn validate_held_public_library_reveal(&self, state: &State, receipt: &LibraryRevealReceipt) -> Result<(), EventError>;
    fn validate_held_public_library_reveal_caused(&self, state: &State, receipt: &LibraryRevealReceipt, cause: Option<EventId>) -> Result<(), EventError>;
    fn shuffle_library_for_effect(&self, state: &mut State, owner: SeatId, cause: Option<EventId>) -> Result<EventId, EventError>;
    fn validate_owner_library_shuffle(&self, state: &State, owner: SeatId, departure: EventId, shuffle: EventId) -> Result<(), EventError>;
    fn revealed_payment_verify(&self, state: &State, paid: &PaidCostReceipt, choice: PaidObjectCost, require_colorless: bool) -> Result<RevealedCreature, Error>;
    fn attack_recipient_for_trigger(&self, state: &State, context: &TriggerContext) -> Result<Option<AttackRecipient>, EventError>;
    fn defending_player_for_block_pair_trigger(&self, state: &State, context: &TriggerContext) -> Result<Option<SeatId>, EventError>;
    fn bound_enlist_donor(&self, state: &State, catalog: &Catalog, cause: EventId, source: ObjectRef, controller: SeatId, card: &np_card_program::artifacts::CardId, ability: &str, require_live: bool) -> Option<ObjectRef>;
    fn bound_zone_cohort_count(&self, state: &State, entry: &StackEntry) -> Result<u32, EventError>;
    fn controlled_trample_damage_total(&self, state: &State, event: EventId, controller: SeatId, recipient: SeatId) -> Result<u32, EventError>;
    fn controller_tokens_created_this_turn(&self, state: &State, creator: SeatId) -> Result<i64, EventError>;
    fn is_trample_damage_cohort(&self, event: &np_card_program::artifacts::TriggerEvent) -> bool;
    fn damage_dealer_attachment_observed(&self, state: &State, event: EventId, creature: ObjectRef, provider: ObjectRef) -> bool;
    fn crime_events_in_turn(&self, state: &State, turn_sequence: u64, actor: Option<SeatId>) -> Vec<CrimeRecord>;
    fn has_committed_crime_in_turn(&self, state: &State, turn_sequence: u64, actor: SeatId) -> bool;
    fn damage_received_in_turn_rows(&self, rows: &[&Event], controller: SeatId) -> Result<i64, EventError>;
    fn event_changes_seats(&self, state: &State, id: EventId) -> Option<EventChanges>;
    fn hand_change_owner(&self, state: &State, id: EventId) -> Option<SeatId>;
    fn paid_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: np_rules_state_data::events::PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn paid_selected_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: np_rules_state_data::events::PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn discard_receipt(&self, state: &State, event: EventId) -> Option<(SeatId, Vec<ObjectRef>)>;
    fn occurrence_direct_attack_seats(&self, state: &State, context: &TriggerContext) -> Result<(EventId, SeatId, SeatId), EventError>;
    fn occurrence_entry_was_kicked(&self, state: &State, source: ObjectRef, event: EventId) -> Result<bool, EventError>;
    fn occurrence_grouped_attack_drawer(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<SeatId>, EventError>;
    fn occurrence_opponent_attacking_attached_player(&self, state: &State, entry: &StackEntry) -> Result<Option<SeatId>, EventError>;
    fn occurrence_paid_reflexive_creature_facts(&self, state: &State, cause: EventId, payer: SeatId, source: ObjectRef, ability: &str) -> Option<CharacteristicFacts>;
    fn occurrence_saddled_at_source_attack(&self, state: &State, context: &TriggerContext, source: ObjectRef) -> Result<bool, EventError>;
    fn occurrence_entry_attached_player_attack_reward(&self, catalog: &Catalog, entry: &StackEntry) -> Option<AttachedPlayerAttackReward>;

    // --- Sibling unextracted `effects::*` modules ---
    fn execute_v4_path(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath) -> Result<EffectProgress, Error>;
    fn enqueue_reflexive_after(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, committed_cause: Option<EventId>) -> Result<bool, Error>;
    fn attached_creature_for_move(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<ObjectRef>, Error>;
    fn attachment_controller(&self, state: &State, catalog: &Catalog, source: ObjectRef, required_type: CardType) -> Result<Option<SeatId>, Error>;
    fn source_aura_attachment(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Option<ObjectRef>, Error>;
    fn resolve_live_event_object(&self, state: &State, entry: &StackEntry, reference: EventObjectRef, purpose: &str) -> Result<Option<ObjectRef>, Error>;
    fn draws_start(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32) -> Result<EffectProgress, Error>;
    fn draws_start_many(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>) -> Result<EffectProgress, Error>;
    fn draws_apnap_plan(&self, state: &State, seats: &[SeatId], amount: u32) -> Result<Vec<(SeatId, u32)>, Error>;
    fn library_offer_keep_or_bottom(&self, state: &mut State, entry: &StackEntry, path: InstructionPath, object: ObjectRef) -> Result<EffectProgress, Error>;
    fn death_combat_prepare(&self, state: &State, catalog: &Catalog, entry: &StackEntry, otherwise_damage: u32) -> Result<crate::batch::canonical::PreparedCanonicalEffect, Error>;
    fn delayed_register(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, clock: DelayClock, operation: &Operation) -> Result<DelayedTrigger, Error>;
    fn delayed_schedule_cleanup_for_kind(&self, state: &mut State, catalog: &Catalog, controller: SeatId, objects: &[ObjectRef], kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind, cause: EventId, spec: Option<np_rules_state_data::events::TriggerSpec>) -> Result<ScheduledCleanup, EventError>;
    fn discard_hands_optional_finish_damage(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, progress: DamageProgress) -> Result<EffectProgress, Error>;
    fn create_predefined_ability_tokens_with_flags(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &np_card_program::artifacts::CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, sacrifice_at_end: Option<np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind>) -> Result<bool, Error>;
    fn choose_option_result_due(&self, state: &State, entry: &StackEntry, path: &InstructionPath, opponents_only: bool) -> Result<bool, Error>;
    fn conditional_counter_result_due(&self, state: &State, entry: &StackEntry, price: u32, paid_only: bool) -> bool;
    fn counter_followup_optional_draw_matches(&self, state: &State, entry: &StackEntry) -> bool;
    fn named_hand_cast_after_another(&self, state: &State, entry: &StackEntry, name: &str) -> Result<bool, Error>;
    fn zone_results_departure_demands(&self, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error>;
    fn zone_results_destroy_target_facts(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<CharacteristicFacts>, Error>;
    fn zone_results_prior_zone_has_card_type(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, origin: Zone, card_type: CardType) -> Result<bool, Error>;
    fn zone_results_prior_zone_is_permanent_card(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, origin: Zone) -> Result<bool, Error>;
    fn zone_results_return_to_hand_result(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: u8, check: &np_card_program::artifacts::instruction_path::ReturnToHandCheck) -> Result<bool, Error>;
    fn zone_results_is_permanent_card_type(&self, card_type: CardType) -> bool;
    fn finish_damage(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, progress: DamageProgress) -> Result<EffectProgress, Error>;
    fn finish_zone_change(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, progress: ZoneProgress) -> Result<EffectProgress, Error>;
    fn publish_draws_to(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32) -> Result<(), Error>;

    fn profile_scope(&self, _name: &'static str) {}
}

const _: Option<&dyn EffectsCoreHost> = None;
