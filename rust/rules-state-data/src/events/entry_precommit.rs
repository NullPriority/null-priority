//! Extracted pure data types from `rules-runtime/src/game/events/entry_precommit.rs`.

pub mod mana_spend;

use super::EventError;
use super::zone::{
    ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection};
use super::{EventKind};
use crate::artifacts::cost::{KickerEntryCounterSpec, PaidCostReceipt};
use crate::artifacts::entry::{
    BasicLandType, CounterReplacementCondition, DevourMultiplier, DevourQuality,
    EntryCounterEffectScope, EntryCounterRelation, EntryCounterTargetKind, EntryRule,
    ExternalEntryCounterAmount, ExternalEntryRelation, LandCountMetric,
    compute_dynamic_entry_amount, kicker_entry_keyword_counter};
use crate::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, TurnMetric, ZoneScope};
use crate::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    Keyword, ManaColor};
use crate::layers::{
    CharacteristicFacts};
use crate::scheduler::{SchedulerEvent, StackKind};
use crate::state::{Card, ObjectRef, SeatId, SiegeMode, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeOption {
    pub ability: AbilityId,
    pub amount: u32,
    pub before: i32}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureTypeOption {
    pub ability: AbilityId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub options: Vec<String>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SeatOption {
    pub ability: AbilityId,
    pub candidates: Vec<SeatId>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RevealHandOption {
    pub ability: AbilityId,
    pub candidates: Vec<ObjectRef>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
pub struct OptionalCountersOption {
    pub ability: AbilityId,
    pub counter: CounterKind,
    pub amount: u32}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct KeywordCounterOption {
    pub ability: AbilityId,
    pub options: [crate::artifacts::instruction::CounterKeyword; 2],
    // Replacement effects are applied independently to each alternative.
    pub amounts: [Option<EntryCounters>; 2]}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
pub struct RiotOption {
    pub ability: AbilityId,
    pub amount: u32}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
pub struct TributeOption {
    pub ability: AbilityId,
    pub amount: u32,
    pub link_id: String,
    pub candidates: Vec<SeatId>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReadAheadOption {
    pub ability: AbilityId,
    pub chapters: Vec<u8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provider: Option<ObjectRef>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EntryPlan {
    pub subject: ObjectRef,
    pub controller: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_paid_haste: Option<mana_spend::PaidEntryHaste>,
    pub tapped: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub prepared: bool,
    pub counters: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keyword_counter: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keyword_choice: Option<KeywordCounterOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub optional_counters: Option<OptionalCountersOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub riot: Option<RiotOption>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub granted_riot: Vec<(ObjectRef, AbilityId)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tribute: Option<TributeOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub read_ahead: Option<ReadAheadOption>,
    pub life: Option<LifeOption>,
    pub color: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub excluded_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub creature_type: Option<CreatureTypeOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub player: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub opponent: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub siege_mode: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reveal_hand: Option<RevealHandOption>,
    // Even with an automatic answer, the live check-land outcome is part
    // of the immutable draft and must still match at completion.
    pub extended: bool}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EntryCounters {
    pub kind: CounterKind,
    pub amount: u32}
