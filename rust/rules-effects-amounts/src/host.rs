//! Object-safe host trait bridging `np-rules-effects-amounts` to `np-rules-effects-core`.

use std::any::Any;
use std::sync::Arc;

use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::quantity::{EffectiveStat, QueryQuantity, QueryReduction};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardId, CardType, CounterKind, ObjectPredicate, TargetRequirement,
    TriggerEvent,
};
use np_card_program::event_spec::EventTimePhase;
use np_rules_state_data::actions::QuotedManaPrice;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt, PaidObjectCost};
use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
use np_rules_state_data::events::{
    CommittedTapCause, DamageSource, DepartureCause, Event, EventError, EventId, EventKind,
    PaidDepartureKind, ZoneArrival, ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, StackId, State, StateError, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Target};
use serde::{Deserialize, Serialize};

use crate::EffectProgress;

/// Canonical 5 basic land types (matches `layers::BASIC_LAND_TYPES`).
pub const BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains,
    BasicLandType::Island,
    BasicLandType::Swamp,
    BasicLandType::Mountain,
    BasicLandType::Forest,
];

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RevealedCreature {
    pub object: ObjectRef,
    pub colorless: bool,
    pub power: Option<i32>,
    pub mana_value: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ExtendedReduction {
    Count,
    MaximumNameCount,
    Maximum(EffectiveStat),
    MaximumPowerOrToughness,
    Minimum(EffectiveStat),
    Sum(EffectiveStat),
    DistinctTypes,
    DistinctPermanentTypes,
    DistinctSubtypes,
    DistinctColors,
    DistinctPublicNames,
    Distinct(EffectiveStat),
    MaximumManaValue,
    SumManaValue,
    DistinctManaValues,
    NamedCounterTotal(CounterKind),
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
pub enum CounterDirection {
    Place,
    Remove,
    PayRemoval,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub before: u32,
    pub after: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt {
    pub event: EventId,
    pub update: CounterAmountUpdate,
}

#[derive(Clone)]
pub struct PreparedCounters(pub Arc<dyn Any + Send + Sync>);

impl PreparedCounters {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self {
        Self(Arc::new(value))
    }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> {
        self.0.downcast_ref::<T>()
    }
}

impl std::fmt::Debug for PreparedCounters {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PreparedCounters").finish_non_exhaustive()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval {
    pub payer: SeatId,
    pub ability: String,
    pub slot: CostSlotId,
    pub subject: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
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

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: QuotedSlotDomain,
}

impl QuoteDomainUpdate {
    pub fn constrained(slot: &ChoiceSlot) -> Self {
        Self {
            slot: slot.id.clone(),
            domain: QuotedSlotDomain::Constrained {
                min: slot.min,
                max: slot.max,
                options: slot.options.clone(),
            },
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain {
    Unchanged,
    Inactive,
    Constrained {
        min: u16,
        max: u16,
        options: Vec<ChoiceValue>,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EventTimeInfo {
    pub turn_sequence: u64,
    pub phase: EventTimePhase,
    pub active_player: Option<SeatId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CrimeRecord {
    pub event: EventId,
    pub stack: StackId,
    pub actor: SeatId,
    pub turn_sequence: u64,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EventChanges {
    pub objects: Vec<ObjectRef>,
    pub players: Vec<SeatId>,
}

/// Object-safe host trait bridging `np-rules-effects-amounts` to `np-rules-effects-core`.
pub trait EffectsAmountsHost {
    // --- Runtime / core host delegations ---
    fn target_is_legal(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error>;
    fn resolution_ability<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error>;
    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, StateError>;
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn read_quantity(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error>;
    fn read_source_stat(&self, state: &State, catalog: &Catalog, source: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error>;
    fn read_target_stat(&self, state: &State, catalog: &Catalog, target: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error>;
    fn reduce_extended(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, reduction: ExtendedReduction, context: MatchContext, stage: ReadStage, members: Vec<ObjectRef>) -> Result<i64, Error>;
    fn count_controlled_type(&self, state: &State, catalog: &Catalog, seat: SeatId, card_type: CardType) -> Result<i32, Error>;
    fn mana_value_of(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<u32>, Error>;
    fn controller_largest_creature_type_group(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i32>, Error>;
    fn event_time_info(&self, state: &State, event: EventId) -> Option<EventTimeInfo>;
    fn has_event_time(&self, state: &State) -> bool;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError>;
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn damage_source_for_object(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<DamageSource>, EventError>;
    fn prepare_resolved_counters_with_actor(&self, state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<PreparedCounters, EventError>;
    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError>;
    fn prepare_counter_payment(&self, state: &State, paid: &PaidCounterRemoval) -> Result<PreparedCounters, EventError>;
    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError>;
    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError>;
    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError>;
    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<EventId, EventError>;
    fn revealed_payment_verify(&self, state: &State, paid: &PaidCostReceipt, choice: PaidObjectCost, require_colorless: bool) -> Result<RevealedCreature, Error>;
    fn bound_enlist_donor(&self, state: &State, catalog: &Catalog, cause: EventId, source: ObjectRef, controller: SeatId, card: &CardId, ability: &str, require_live: bool) -> Option<ObjectRef>;
    fn controlled_trample_damage_total(&self, state: &State, event: EventId, controller: SeatId, recipient: SeatId) -> Result<u32, EventError>;
    fn controller_tokens_created_this_turn(&self, state: &State, creator: SeatId) -> Result<i64, EventError>;
    fn is_trample_damage_cohort(&self, event: &TriggerEvent) -> bool;
    fn crime_events_in_turn(&self, state: &State, turn_sequence: u64, actor: Option<SeatId>) -> Vec<CrimeRecord>;
    fn has_committed_crime_in_turn(&self, state: &State, turn_sequence: u64, actor: SeatId) -> bool;
    fn damage_received_in_turn_rows(&self, rows: &[&Event], controller: SeatId) -> Result<i64, EventError>;
    fn event_changes_seats(&self, state: &State, id: EventId) -> Option<EventChanges>;
    fn paid_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn paid_selected_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn occurrence_paid_reflexive_creature_facts(&self, state: &State, cause: EventId, payer: SeatId, source: ObjectRef, ability: &str) -> Option<CharacteristicFacts>;
    fn execute_v4_path(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath) -> Result<EffectProgress, Error>;
    fn enqueue_reflexive_after(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, committed_cause: Option<EventId>) -> Result<bool, Error>;

    // --- Delegations to `np-rules-effects-core` bindings/optional/path/lib helpers ---
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error>;
    fn target_context(&self, entry: &StackEntry) -> TargetContext;
    fn current_bound_target(&self, state: &State, entry: &StackEntry, slot: usize) -> Result<Option<Target>, Error>;
    fn context_player(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error>;
    fn blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn bound_player_set(&self, state: &State, entry: &StackEntry, recipient: &RecipientRef) -> Result<Vec<SeatId>, Error>;
    fn legal_target_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error>;
    fn prior_zone_target<'a>(&self, state: &'a State, entry: &StackEntry, slot: usize) -> Result<&'a DepartureReceipt, Error>;
    fn prior_zone_target_in<'a>(&self, state: &'a State, entry: &StackEntry, slot: usize, origin: Zone) -> Result<&'a DepartureReceipt, Error>;
    fn paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn paid_spell_receipt<'a>(&self, entry: &'a StackEntry) -> Result<&'a PaidCostReceipt, Error>;
    fn paid_spell_declaration<'catalog, 'frame>(&self, catalog: &'catalog Catalog, entry: &'frame StackEntry) -> Result<(&'catalog CostSpec, &'frame CostDeclaration), Error>;
    fn optional_choice_anchor(&self, entry: &StackEntry) -> Result<(StackId, usize), Error>;
    fn path_operation_at<'a>(&self, catalog: &'a Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<&'a Operation, Error>;
    fn path_enter_branch(&self, operation: &Operation, path: &InstructionPath, branch: InstructionBranch) -> Result<Option<InstructionPath>, Error>;
    fn path_after_child_commit(&self, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<Option<InstructionPath>, Error>;
}

const _: Option<&dyn EffectsAmountsHost> = None;
