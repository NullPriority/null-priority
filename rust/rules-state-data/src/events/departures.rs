//! Extracted pure data types from `rules-runtime/src/game/events/departures.rs`.

use super::{DamageSource, DamageTarget, Event, EventError, EventId, EventKind, ZoneDeparture};
use crate::artifacts::cost::CostSlotId;
use crate::artifacts::instruction_path::EffectCondition;
use crate::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity};
use crate::artifacts::{AbilityId, CardDefinition, CardType, Catalog, Keyword, Operation};
use crate::combat::{self, AttackRecipient, CombatEvent};
use crate::layers::{
    CharacteristicFacts};
use crate::scheduler::{SchedulerEvent};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::wire::Target;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidDepartureKind {
    Discard,
    Sacrifice,
    Exile,
    ReturnToOwnerHand}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DepartureCause {
    Move,
    PaidCost {
        payer: SeatId,
        ability: AbilityId,
        cost_slot: CostSlotId,
        operation: PaidDepartureKind},
    SelectedPaidCost {
        payer: SeatId,
        ability: AbilityId,
        cost_slot: CostSlotId,
        occurrence: u16,
        operation: PaidDepartureKind},
    EliminatedOwner {
        seat: SeatId}}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "operand", rename_all = "snake_case")]
pub enum QuantityDemand {
    SourceStat(EffectiveStat),
    DestroyedTargetManaValue,
    GraveyardTargetManaValue,
    AttachedQuery(QueryQuantity)}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachmentFacts {
    pub attached_to: Option<AttachmentTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_timestamp: Option<u64>,
    pub attachments: Vec<ObjectRef>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackFacts {
    pub declaration: EventId,
    /// An explicit absent edge is different from an uncaptured relationship.
    pub recipient: Option<AttackRecipient>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuantitySeal {
    pub demand: QuantityDemand,
    /// Missing power is distinct from a valid zero count.
    pub value: Option<i32>}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct DepartureFacts {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub effective: Option<CharacteristicFacts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub damage: Option<DamageSource>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub damage_while_enchanted: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub attachments: Option<AttachmentFacts>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub attack: Option<AttackFacts>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub quantities: Vec<QuantitySeal>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counters_before: Option<BTreeMap<String, u32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub modified_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attacking_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tapped_before_return: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub offering_credit: Option<crate::artifacts::ManaCost>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ordinary_squad_source: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub chosen_creature_type: Option<String>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DepartureReceipt {
    pub before: ZoneDeparture,
    pub event: EventId,
    pub destination: Zone,
    pub arrival: ObjectRef,
    pub cause: DepartureCause,
    pub facts: DepartureFacts}

/// Actual endpoints omitted from a public ZoneChanged. Stored solely in
/// the private event state and indexed by the sanitized public event.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrivateZoneLink {
    pub owner: SeatId,
    pub prior: ObjectRef,
    pub arrival: ObjectRef,
    pub origin: Zone,
    pub destination: Zone}

/// One exact-incarnation lookup shared by delayed, attacking, paid, and
/// already-placed sources. Rows are sorted by typed incarnation identity for
/// JSON-safe storage, without repeating the key outside the receipt.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct DepartureHistory(pub Vec<DepartureRow>);

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "scope", content = "receipt", rename_all = "snake_case")]
pub enum DepartureRow {
    Committed(DepartureReceipt),
    Legacy(LegacyDeparture)}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyAttackDeparture {
    pub declaration: EventId,
    pub attacker: ObjectRef,
    pub recipient: Option<AttackRecipient>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyDamageDeparture {
    pub source: DamageSource,
    pub event: EventId}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyDeparture {
    pub subject: ObjectRef,
    pub damage: Option<LegacyDamageDeparture>,
    pub attack: Option<AttackFacts>}

impl DepartureHistory {
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}
