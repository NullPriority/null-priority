//! Extracted pure data types from `rules-runtime/src/game/events/damage.rs`.

use super::{EventError, EventId, EventKind};
use super::{modifiers, occurrences, replacement_order};
use crate::artifacts::protection::ProtectionQuality;
use crate::artifacts::{
    CardId, CardType, Catalog, CounterKind, DamagePreventionScope, Keyword, ManaColor,
    PreventionScopeContext, ResolvedScopeRefs, ScopeTargetKind};
use crate::layers::{CharacteristicFacts};
use crate::state::{CommanderDesignationId, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum DamageTarget {
    Player(SeatId),
    Object(ObjectRef)}

/// Effective actual attacker facts frozen before the simultaneous result applies.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageSourceFacts {
    pub creature: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub trample: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub goaded: bool,
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub all_creature_types: bool}

/// Full V6 protection facts captured for a damage source so extended
/// protection qualities can be evaluated alongside the V4/V5
/// `protection_creature` fallback.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageProtectionFacts {
    pub card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<u32>,
    #[serde(default, skip_serializing_if = "SourceColors::is_empty")]
    pub colors: SourceColors}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageKeywords {
    pub lifelink: bool,
    pub deathtouch: bool,
    pub infect: bool,
    pub wither: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub toxic: u32,
    pub commander: Option<CommanderDesignationId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub prevention_prohibited: bool}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSource {
    pub object: Option<ObjectRef>,
    pub controller: SeatId,
    pub keywords: DamageKeywords,
    #[serde(default, skip_serializing_if = "SourceColors::is_empty")]
    pub colors: SourceColors,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub protection_creature: Option<bool>}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(transparent)]
pub struct SourceColors(pub u8);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageProposal {
    pub source: DamageSource,
    pub target: DamageTarget,
    pub amount: u32,
    pub combat: bool}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct ModifierId(pub u64);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum DamageScope {
    Any,
    ControlledBy(SeatId),
    ControllerAndCreatures(SeatId),
    Target(DamageTarget),
    Source(ObjectRef),
    Protection(ObjectRef),
    ProtectionFromOpponents(SeatId),
    ControllerSourcesToOpponents {
        controller: SeatId,
        color: ManaColor}}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PreventionAmount {
    All,
    HalfRoundedUp,
    Fixed { amount: u32 },
    AllBut { remaining: u32 },
    AllIfAtMost { max_amount: u32 },
    Shield { remaining: u32 },
    NextInstance { limit: Option<u32> }}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PreventionAftermath {
    GainLife {
        seat: SeatId},
    Reflect {
        source: DamageSource,
        target: DamageTarget},
    MillRecipient {
        factor: u32},
    MillOpponents {
        controller: SeatId,
        factor: u32},
    PutCountersOnRecipient {
        counter: CounterKind,
        per_damage: u32},
    CreateTokens {
        controller: SeatId,
        per_damage: u32},
    ReflectToSourceController {
        source: DamageSource},
    ReflectToSourceCreatureOrController {
        source: DamageSource,
        per_damage: u32}}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum DamageModifierEffect {
    Add {
        amount: u32},
    Multiply {
        factor: u32},
    Prevent {
        amount: PreventionAmount,
        aftermath: Option<PreventionAftermath>},
    Redirect {
        target: DamageTarget},
    RedirectRemaining {
        target: DamageTarget,
        remaining: u32},
    ReplaceWithCountersAndMill {
        source_object: ObjectRef,
        counter: CounterKind,
        counter_per_damage: u32,
        mill_factor: u32}}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicShieldFilter {
    pub controller: SeatId,
    pub scope: DamagePreventionScope,
    #[serde(default)]
    pub resolved_refs: ResolvedScopeRefs}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NewDamageModifier {
    pub scope: DamageScope,
    pub effect: DamageModifierEffect,
    pub label: String,
    pub expires_after_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub application_group: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scope_filter: Option<DynamicShieldFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aftermath_token: Option<CardId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageModifier {
    pub id: ModifierId,
    pub spec: NewDamageModifier}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifierState {
    pub last_modifier: u64,
    pub last_committed: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub prevention_prohibited_turn: Option<u64>,
    pub active: Vec<DamageModifier>}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementSelection {
    /// A batch-local proposal ID. The published journal gets its own event ID.
    pub event: EventId,
    pub modifier: ModifierId}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementOption {
    pub label: String,
    pub selection: ReplacementSelection}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementChoice {
    pub actor: SeatId,
    pub alternatives: Vec<ReplacementOption>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageContinuation {
    pub proposals: Vec<DamageProposal>,
    pub basis: DamageBasis,
    pub selections: Vec<ReplacementSelection>,
    pub choice: ReplacementChoice}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectFacts {
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
    pub object: ObjectRef,
    pub controller: SeatId,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub shield_counters: u32,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub is_creature: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub is_planeswalker: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub is_battle: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub loyalty_counters: u32,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub defense_counters: u32,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub minus_one_counters: u32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes: Vec<String>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScopeObjectFacts {
    pub reference: ObjectRef,
    pub controller: SeatId,
    pub types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub colors: Vec<ManaColor>,
    pub power: Option<i32>}

/// CR 615/616 static prevention-and-counter-removal tracking for one damage batch.
/// Each applied prevention effect removes at most 1 counter of `counter_name`
/// from `subject` across a simultaneous damage cohort.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterRemovalSpec {
    pub subject: ObjectRef,
    pub counter_name: String,
    #[serde(default)]
    pub require_counter: bool,
    pub remaining: u32}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageBasis {
    pub apnap: Vec<SeatId>,
    pub life: Vec<(SeatId, i32)>,
    pub objects: Vec<ObjectFacts>,
    pub modifiers: ModifierState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub catalog_modifiers: Vec<modifiers::CatalogModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub combat_sources: Vec<(ObjectRef, CombatDamageSourceFacts)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub source_creatures: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection_sources: Vec<(ObjectRef, DamageProtectionFacts)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protected_players: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub prevention_prohibitions:
        Vec<(SeatId, crate::artifacts::damage_rules::PreventionProhibition)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub scoped_prevention_prohibitions: Vec<modifiers::ScopedPreventionRule>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub scope_objects: Vec<ScopeObjectFacts>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub counter_removal_specs: Vec<(ModifierId, CounterRemovalSpec)>}

pub fn is_zero(count: &u32) -> bool {
    *count == 0
}

impl SourceColors {
    pub fn is_empty(&self) -> bool {
        self.0 == 0
    }
}
