//! Extracted pure data types from `rules-runtime/src/game/events/zone.rs`.

use super::entry_precommit::{EntryPlan};
use super::replacement_order::{
    self, EventPath, IntrinsicRule, RuleOccurrence};
use super::{DepartureCause};
use super::{EventError, EventId, EventKind};
use crate::artifacts::attachment::AuraEnchant;
use crate::artifacts::{CardId, Catalog, ManaColor};
use crate::state::{
    CommanderDesignationId, LibraryPosition, ObjectRef, PhysicalCardId, SeatId, SiegeMode, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneProposal {
    pub object: ObjectRef,
    pub origin: Zone,
    pub owner: SeatId,
    pub destination: Zone,
    pub controller: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneSelection {
    Normal,
    Command,
    PayLife,
    EnterTapped,
    ChooseColor { color: ManaColor },
    ChooseSiegeMode { mode: SiegeMode },
    ChooseCreatureType { creature_type: String },
    ChoosePlayer { seat: SeatId },
    ChooseOpponent { seat: SeatId },
    SacrificeLand { object: ObjectRef },
    RevealFromHand { object: Option<ObjectRef> },
    EnterWithKeywordCounter { counter: crate::artifacts::instruction::CounterKeyword },
    EnterWithCounters,
    DeclineEntryCounters,
    EnterWithKeyword {
        keyword: crate::artifacts::Keyword},
    ChooseReadAheadChapter {
        chapter: u8}}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneChoiceKind {
    #[default]
    CommanderDestination,
    EntryPayLife {
        amount: u32},
    EntryColor {
        colors: Vec<ManaColor>},
    EntrySiegeMode,
    EntryCreatureType {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        options: Vec<String>},
    EntryLandSacrifice { candidates: Vec<ObjectRef> },
    EntryPlayer {
        candidates: Vec<SeatId>},
    EntryOpponent {
        candidates: Vec<SeatId>},
    RevealFromHand {
        candidates: Vec<ObjectRef>},
    EntryKeywordCounter { options: [crate::artifacts::instruction::CounterKeyword; 2] },
    EntryOptionalCounters {
        counter: crate::artifacts::CounterKind,
        amount: u32},
    EntryRiot {
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        provider: Option<ObjectRef>},
    EntryTribute {
        amount: u32},
    EntryReadAhead {
        chapters: Vec<u8>}}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChoice {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub destination: Zone,
    #[serde(default, skip_serializing_if = "ZoneChoiceKind::is_commander")]
    pub kind: ZoneChoiceKind}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneDeparture {
    pub object: ObjectRef,
    pub origin: Zone,
    pub definition: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    pub physical: Option<PhysicalCardId>,
    pub commander: Option<CommanderDesignationId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>}

/// Play-permission metadata preserved when a discarded madness card is redirected to exile.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MadnessRedirect {
    pub mana: crate::artifacts::ManaCost,
    pub entry_ability: crate::artifacts::AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cast_ability: Option<crate::artifacts::AbilityId>}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneArrival {
    pub previous: ObjectRef,
    pub object: ObjectRef,
    pub destination: Zone,
    pub event: EventId,
    pub departure: ZoneDeparture}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandSacrifice {
    pub source: ObjectRef,
    pub actor: SeatId,
    pub ability: crate::artifacts::AbilityId,
    pub candidates: Vec<ObjectRef>,
    pub failure: Zone}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneBasis {
    pub prior: Vec<ZoneDeparture>,
    pub apnap: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entries: Vec<EntryPlan>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub land_sacrifice: Option<LandSacrifice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub finality_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub unearth_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub death_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub death_library: Vec<(ObjectRef, crate::state::LibraryPosition)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub madness_redirects: Vec<(ObjectRef, MadnessRedirect)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub graveyard_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub self_shuffle: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub noncast_entry_exile: Vec<ObjectRef>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DecisionReceipt {
    pub choice: ZoneChoice,
    pub selected: ZoneSelection}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneContinuation {
    pub proposals: Vec<ZoneProposal>,
    pub basis: ZoneBasis,
    #[serde(default, skip_serializing_if = "ZoneOptions::is_empty")]
    pub options: ZoneOptions,
    pub accepted: Vec<DecisionReceipt>,
    pub choice: ZoneChoice}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneOptions {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attacking_hand_entry: Option<AttackingHandEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub enters_tapped: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub enters_transformed: Vec<ObjectRef>,
    /// Exact death event authorizing a single enchantment-form return.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enchantment_return: Option<EventId>,
    /// The exact exiled modal land played using its printed back face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub declared_back_land: Option<ObjectRef>,
    /// Committed death of the exact counterless incarnation being returned.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counterless_stun_return: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub distinct_land_entry: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub throne_entry: Option<ObjectRef>,
    /// One counter placement bound to its exact returning incarnation.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fixed_entry_counter: Option<(ObjectRef, crate::artifacts::instruction::LinkedEntryCounter)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reanimated_form: Option<(ObjectRef, crate::artifacts::instruction::ReanimatedForm)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entry_counters: Vec<ConditionalEntryCounter>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub library_positions: Vec<LibraryPlacement>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cause: Option<EventId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub milled: bool}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackingHandEntry {
    pub previous:ObjectRef,
    pub actor:SeatId,
    pub combat:EventId,
    pub aim:crate::combat::AttackRecipient,
    pub receipt:EventId}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryPlacement {
    pub object: ObjectRef,
    pub position: crate::state::LibraryPosition}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalEntryCounter {
    pub object: ObjectRef,
    pub kind: crate::artifacts::CounterKind,
    pub count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_type: Option<crate::artifacts::CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_subtype: Option<String>}

impl ZoneChoiceKind {
    pub fn is_commander(&self) -> bool {
        matches!(self, Self::CommanderDestination)
    }
}

impl ZoneOptions {
    pub fn is_empty(&self) -> bool {
        self.attacking_hand_entry.is_none()
            && self.enters_tapped.is_empty()
            && self.enters_transformed.is_empty()
            && self.enchantment_return.is_none()
            && self.declared_back_land.is_none()
            && self.counterless_stun_return.is_none()
            && self.distinct_land_entry.is_none()
            && self.throne_entry.is_none()
            && self.fixed_entry_counter.is_none()
            && self.reanimated_form.is_none()
            && self.cause.is_none()
            && self.entry_counters.is_empty()
            && self.library_positions.is_empty()
            && !self.milled
    }
}
