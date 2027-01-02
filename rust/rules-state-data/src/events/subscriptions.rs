//! Extracted pure data types from `rules-runtime/src/game/events/subscriptions.rs`.

use super::{EventError, EventId, LibraryActionKind};
use crate::artifacts::trigger::PlayerRelation;
use crate::artifacts::{AbilityId, CardType, Catalog};
use crate::layers::{
    CharacteristicFacts};
use crate::scheduler::Step;
use crate::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
pub use np_card_program::event_spec::subscriptions::*;

/// Verified paid Offspring / Squad cast-cost count carried onto the entering
/// permanent's `ZoneChanged` event (CR 702.175 / CR 702.157).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyReceipt {
    pub instance_id: String,
    pub count: u32}

/// An alternate casting method proved on the exact permanent-spell arrival.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryPaidMethod {
    Surge(EventId),
    Escape(EventId)}

/// Facts are attached only to actual committed move members. LKI is read
/// from the before window; an entering object uses its new incarnation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneDetails {
    pub before: Option<CharacteristicFacts>,
    pub token: bool,
    pub mana_value: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<crate::combat::DeclaredCommander>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicked_entry: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub paid_entry_copy: Option<PaidEntryCopyReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unpaid_tribute_link: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub madness_cast: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_paid_method: Option<EntryPaidMethod>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub promised_gift: Option<(EventId, SeatId)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub equipped: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub blocking_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub controller_attachments: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub sacrificed: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub milled: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub entered_face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entered_tapped: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_entry_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub participants: Option<super::event_context::ZoneChangeParticipants>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundMember {
    pub event: EventId,
    pub subject: ObjectRef}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UsageKey {
    pub source: ObjectRef,
    pub ability: AbilityId}

/// Charge admitted occurrences once in the global turn, independently of
/// trigger target placement, later countering or declined optional effects.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct TriggerUsage {
    pub turn: Option<u64>,
    pub used: Vec<UsageKey>}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawFacts {
    pub turn: u64,
    pub ordinal: u32,
    pub own_step_ordinal: Option<u32>}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawCounts {
    pub total: u32,
    pub own_step: u32}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct DrawHistory {
    pub turn: Option<u64>,
    pub seats: std::collections::BTreeMap<SeatId, DrawCounts>}

impl TriggerUsage {
    pub fn is_empty(&self) -> bool {
        self.used.is_empty()
    }
}

impl DrawHistory {
    pub fn is_empty(&self) -> bool {
        self.turn.is_none()
    }
}
