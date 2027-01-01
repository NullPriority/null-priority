//! Authoritative owned state for a native game.

pub mod archive;
mod card_store;
mod counters;
mod entry_designation;
mod exile_links;
mod goad;
pub mod legacy;
pub mod legacy_stack;
mod library;
mod library_disclosure;
mod links;
mod mana;
mod object_forms;
mod objects;
mod play_permissions;
mod preparation;
mod player_counters;
mod private_domains;
mod registration;
mod rule_modes;
mod transaction;
mod upkeep_clock;

pub use entry_designation::SiegeMode;
pub use exile_links::{ChampionPairKey, ExileLink, ExileLinkLifetime};
pub use goad::{GoadDesignation, GoadExpiry};
pub use links::ObjectLki;
pub use mana::{
    ManaClearBoundary, ManaConversionLot, ManaRetention, ManaSourceLot, ReversibleManaStamp, SpentManaPortion,
};
pub use object_forms::{
    CopiedTokenForm, FaceDownForm, FaceState, RoomDoor, RoomDoorTransition, SharedTypeDoors,
    SyntheticTokenForm,
};
pub use objects::LibraryPosition;
pub(crate) use play_permissions::ConsumedPlayPermission;
pub(crate) use play_permissions::ExileDesignationKind;
pub use play_permissions::{
    PermittedPlayPrice, PlayPermissionDuration, PlayPermissionId, PlayPermissionView,
};
pub use player_counters::{PlayerCounterName, PlayerCounterTransition};
pub use private_domains::{PrivateDomain, PrivateZoneScope};
pub use registration::{
    OrderedMatchSetup, OrderedSeatSetup, RegisteredCopy, RegisteredMatchSetup, RegisteredSeatSetup,
    resolve_ordered_setup,
};
pub use rule_modes::{
    ControlHistoryMode, CounterTimestampSemantics, LibraryKnowledgeMode,
    PermanentEntryIdentityMode, StateRuleModes,
};
pub use upkeep_clock::{UpkeepBoundary, UpkeepStamp};
mod rng;
pub use rng::StockOpeningProof;
#[cfg(test)]
mod tests;

use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::{self, Display, Formatter},
};

use serde::{Deserialize, Serialize};

use super::{
    artifacts::{CardId, CardType, Catalog},
    combat::CombatState,
    effects::spell_names::SpellNameLedger,
    events::EventState,
    layers::{PermanentStatuses, SoulbondPair, TimedModifier},
    rules_profile::{RulesEdition, RulesProfile, SemanticPolicy},
    scheduler::SchedulerState,
};

const COMMANDER_DECK_SIZE: usize = 100;
const VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION: u32 = 3;

macro_rules! identity {
    ($name:ident, $inner:ty) => {
        #[derive(
            Clone,
            Copy,
            Debug,
            Default,
            Deserialize,
            Eq,
            Hash,
            Ord,
            PartialEq,
            PartialOrd,
            Serialize,
        )]
        #[serde(transparent)]
        pub struct $name(pub $inner);
    };
}

identity!(SeatId, u16);
identity!(ObjectId, u64);
identity!(PhysicalCardId, u64);
identity!(StackId, u64);
identity!(CommanderDesignationId, PhysicalCardId);

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectRef {
    pub id: ObjectId,
    pub incarnation: u32,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Zone {
    Library,
    Hand,
    Battlefield,
    Graveyard,
    Exile,
    Command,
    Stack,
    Outside,
}

impl Zone {
    fn is_indexed(self) -> bool {
        !matches!(self, Self::Stack | Self::Outside)
    }

    pub(crate) fn is_public(self) -> bool {
        matches!(
            self,
            Self::Battlefield | Self::Graveyard | Self::Exile | Self::Command | Self::Stack
        )
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObjectKind {
    Card,
    Token,
    /// CR 704.5e / 707.10 / 707.12: a non-token copy of a spell or card
    /// (no physical card, distinct from both `Card` and `Token`).
    Copy,
}

impl ObjectKind {
    pub const fn is_card(self) -> bool {
        matches!(self, Self::Card)
    }

    pub const fn is_token(self) -> bool {
        matches!(self, Self::Token)
    }

    pub const fn is_copy(self) -> bool {
        matches!(self, Self::Copy)
    }

    /// True for non-physical objects (`Token` or `Copy`) that have no `PhysicalCardId`.
    pub const fn is_synthetic(self) -> bool {
        matches!(self, Self::Token | Self::Copy)
    }

    pub const fn has_physical_card(self) -> bool {
        matches!(self, Self::Card)
    }

    /// CR 704.5d / 704.5e: returns `true` when this object kind must cease to exist
    /// in `zone` during state-based actions.
    pub const fn ceases_in_zone(self, zone: Zone) -> bool {
        match self {
            Self::Card => false,
            Self::Token => !matches!(zone, Zone::Battlefield | Zone::Outside),
            Self::Copy => !matches!(zone, Zone::Stack | Zone::Battlefield | Zone::Outside),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachmentTarget {
    Object(ObjectRef),
    Player(SeatId),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentEffect {
    RemoveCreatureType,
}

/// The controller's own begun-turn count at this occurrence's acquisition.
/// Historical fixtures may precede their controller's first represented turn.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged)]
pub enum AcquiredControlTurnCount {
    Count(u64),
    BeforeFirstRepresentedTurn(i64),
}

impl AcquiredControlTurnCount {
    fn previously_held(self, turns_begun: u64) -> bool {
        match self {
            Self::Count(acquired) => acquired < turns_begun,
            Self::BeforeFirstRepresentedTurn(value) => value < 0,
        }
    }
}

fn is_zero_u8(value: &u8) -> bool {
    *value == 0
}

fn is_false(value: &bool) -> bool {
    !*value
}

/// Untap-step prohibition tied to continuous tapping or continuous control
/// of this source incarnation since resolution (CR 611.2a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSourceLock {
    /// Absent for the original continuously tapped lock.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub controller: Option<SeatId>,
    pub source: ObjectRef,
    pub snapshot: super::layers::SourceContinuitySnapshot,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Card {
    pub id: ObjectId,
    pub incarnation: u32,
    pub physical: Option<PhysicalCardId>,
    pub definition: CardId,
    pub kind: ObjectKind,
    pub public_ref: String,
    pub commander: Option<CommanderDesignationId>,
    pub commander_zone_pending: bool,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub timestamp: u64,
    pub control_since: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    acquired_control_turn_count: Option<AcquiredControlTurnCount>,
    pub control_timestamp: u64,
    pub entered_on: u64,
    pub tapped: bool,
    #[serde(default, skip_serializing_if = "is_zero_u8")]
    pub next_untap_skip_steps: u8,
    /// Unlike a controller-relative prohibition, "your next untap step"
    /// expires on the original actor's step even after a control change.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub skip_untap_for: BTreeSet<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub untap_locks_while_source_tapped: Vec<UntapSourceLock>,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    pub counters: BTreeMap<String, u32>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    counter_timestamps: BTreeMap<String, u64>,
    pub face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    face_down_form: Option<FaceDownForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    turn_face_up_cost: Option<super::artifacts::ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    manifest_arrival: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "FaceState::is_default")]
    face_state: FaceState,
    #[serde(default, skip_serializing_if = "is_false")]
    flipped: bool,
    /// Death event that set this battlefield incarnation's entry type.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    enchantment_return: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    transformed_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    saga_final_chapter: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    copied_token_form: Option<CopiedTokenForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    synthetic_token_form: Option<SyntheticTokenForm>,
    pub phased_out: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    goad_designations: Vec<GoadDesignation>,
    #[serde(default, skip_serializing_if = "is_false")]
    suspected: bool,
    #[serde(default, skip_serializing_if = "PermanentStatuses::is_empty")]
    permanent_statuses: PermanentStatuses,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    world_supertype_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub phasing_record: Option<super::layers::PhasingRecord>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_continuity: Option<super::layers::SourceContinuityHistory>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub battle_protector: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unlocked_doors: Option<SharedTypeDoors>,
    pub known_to: BTreeSet<SeatId>,
    pub revealed_to: BTreeSet<SeatId>,
    pub attached_to: Option<AttachmentTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    bestow_form: Option<BestowForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_effect: Option<AttachmentEffect>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_activation_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_exerted_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    activation_uses: BTreeMap<super::artifacts::AbilityId, u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_color: Option<super::artifacts::ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_creature_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_opponent: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_siege_mode: Option<SiegeMode>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    stack_play_permission: Option<ConsumedPlayPermission>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    registered_copy: Option<RegisteredCopy>,
    pub attachments: BTreeSet<ObjectRef>,
    pub has_left_battlefield: bool,
    #[serde(default, skip_serializing_if = "preparation::PreparedStatus::is_empty")]
    prepared: preparation::PreparedStatus,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub prototyped: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub merged_cards: Vec<CardId>,
    #[serde(default)]
    pub mutation_count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    legacy_identity: Option<legacy::LegacyObjectIdentity>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum BestowForm {
    Bestowed,
    RevertedOnStack,
}

impl Card {
    pub fn goad_designations(&self) -> &[GoadDesignation] {
        &self.goad_designations
    }

    pub fn is_suspected(&self) -> bool {
        self.suspected
    }

    pub(crate) fn set_suspected(&mut self, value: bool) {
        self.suspected = value;
    }

    pub fn is_prepared(&self) -> bool {
        !self.prepared.is_empty()
    }

    pub fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }

    pub fn world_supertype_timestamp(&self) -> Option<u64> {
        self.world_supertype_timestamp
    }

    pub fn face_state(&self) -> FaceState {
        if self.flipped {
            FaceState::Back
        } else {
            self.face_state
        }
    }

    pub fn transformed_timestamp(&self) -> Option<u64> {
        self.transformed_timestamp
    }

    pub fn saga_final_chapter(&self) -> Option<u32> {
        self.saga_final_chapter
    }

    pub fn acquired_control_turn_count(&self) -> Option<AcquiredControlTurnCount> {
        self.acquired_control_turn_count
    }

    /// The command-zone option was decided for this exact graveyard or exile occurrence.
    pub fn commander_zone_choice_occurrence(&self) -> Option<ObjectRef> {
        (self.commander.is_some()
            && !self.commander_zone_pending
            && matches!(self.zone, Zone::Graveyard | Zone::Exile))
        .then(|| self.reference())
    }

    pub fn reference(&self) -> ObjectRef {
        ObjectRef {
            id: self.id,
            incarnation: self.incarnation,
        }
    }

    fn index_seat(&self) -> SeatId {
        if self.zone == Zone::Battlefield {
            self.controller
        } else {
            self.owner
        }
    }

    pub(crate) fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(BestowForm::Bestowed)
    }

    pub(crate) fn bestow_reverted_on_stack(&self) -> bool {
        self.bestow_form == Some(BestowForm::RevertedOnStack)
    }

    pub(super) fn clear_attachment(&mut self) {
        self.bestow_form = None;
        self.attached_to = None;
        self.attachment_timestamp = None;
        self.attachment_effect = None;
    }
}

/// CR 114: Command-zone emblem created by an effect.
///
/// Emblems are distinct from cards, tokens, and copies: they live exclusively in
/// the command zone, carry only compiled ability references, and are never
/// indexed in `CardStore` or subject to zone-based SBA removal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemObject {
    pub id: ObjectId,
    pub emblem_id: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ability_ids: Vec<super::artifacts::AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    pub timestamp: u64,
}

pub type ManaPool = [u32; 6];

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Player {
    pub id: SeatId,
    pub label: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    imported_deck_name: Option<String>,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    player_counters: BTreeMap<PlayerCounterName, u32>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    counter_timestamps: BTreeMap<PlayerCounterName, u64>,
    pub in_game: bool,
    pub mana: ManaPool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    mana_lots: Vec<ManaSourceLot>,
    pub turns_begun: u64,
    pub last_turn_started_at: u64,
    #[serde(default, skip_serializing_if = "is_false")]
    pub(crate) hexproof_until_end_of_turn: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub(crate) lands_prohibited_next_untap: bool,
    /// Controllers barred from attacking this player and their planeswalkers
    /// until this player's next actual turn.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub(crate) attack_truces: BTreeSet<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    upkeep_boundary: Option<UpkeepBoundary>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    imported_last_upkeep: Option<u64>,
    pub land_plays_remaining: u32,
    pub max_hand_size: usize,
    pub mulligans_taken: u32,
    pub kept_hand: bool,
    pub attempted_empty_draw: bool,
    pub commander_casts: BTreeMap<CommanderDesignationId, u32>,
    pub commander_damage: BTreeMap<CommanderDesignationId, u32>,
    zones: BTreeMap<Zone, Vec<ObjectId>>,
    attachments: BTreeSet<ObjectRef>,
    shuffle_count: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ring_state: Option<crate::game::effects::tempt::RingState>,
    #[serde(default, skip_serializing_if = "is_false")]
    citys_blessing: bool,
    /// CR 702.179: Player's speed designation (`1..=4`), or `None` if no speed.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speed: Option<u8>,
    /// CR 702.179c: Whether this player's speed has already increased this turn.
    #[serde(default)]
    pub speed_increased_this_turn: bool,
}

impl Player {
    pub fn attachments(&self) -> &BTreeSet<ObjectRef> {
        &self.attachments
    }

    pub fn has_citys_blessing(&self) -> bool {
        self.citys_blessing
    }

    pub(crate) fn set_citys_blessing(&mut self, value: bool) {
        self.citys_blessing = value;
    }

    /// CR 702.179b: Initialize speed from `None` to `Some(1)`.
    /// Returns `true` if speed was newly set; leaves existing speed and
    /// `speed_increased_this_turn` unchanged otherwise.
    pub fn start_your_engines_speed(&mut self) -> bool {
        if self.speed.is_none() {
            self.speed = Some(1);
            true
        } else {
            false
        }
    }

    /// CR 702.179c: Increase speed by 1 (up to 4) when this player has a speed
    /// in `1..=3` and has not already increased speed this turn.
    pub fn increase_speed_if_eligible(&mut self) -> bool {
        if self.speed_increased_this_turn {
            return false;
        }
        match self.speed {
            Some(current @ 1..=3) => {
                self.speed = Some(current + 1);
                self.speed_increased_this_turn = true;
                true
            }
            _ => false,
        }
    }

    /// Reset the per-turn CR 702.179c speed-increase guard.
    pub fn reset_speed_turn_flag(&mut self) {
        self.speed_increased_this_turn = false;
    }

    pub(super) fn clear_mana_state(&mut self) {
        self.mana = ManaPool::default();
        self.mana_lots.clear();
    }

    fn new(id: SeatId, label: String, life: i32, max_hand_size: usize) -> Self {
        Self {
            id,
            label,
            imported_deck_name: None,
            life,
            poison: 0,
            energy: 0,
            player_counters: BTreeMap::new(),
            counter_timestamps: BTreeMap::new(),
            in_game: true,
            mana: ManaPool::default(),
            mana_lots: Vec::new(),
            turns_begun: 0,
            last_turn_started_at: 0,
            hexproof_until_end_of_turn: false,
            lands_prohibited_next_untap: false,
            attack_truces: BTreeSet::new(),
            upkeep_boundary: None,
            imported_last_upkeep: None,
            land_plays_remaining: 1,
            max_hand_size,
            mulligans_taken: 0,
            kept_hand: false,
            attempted_empty_draw: false,
            commander_casts: BTreeMap::new(),
            commander_damage: BTreeMap::new(),
            zones: BTreeMap::new(),
            attachments: BTreeSet::new(),
            shuffle_count: 0,
            ring_state: None,
            citys_blessing: false,
            speed: None,
            speed_increased_this_turn: false,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GameFormat {
    Traditional,
    Constructed,
    #[default]
    Commander,
}

impl GameFormat {
    fn is_commander(value: &Self) -> bool {
        *value == Self::Commander
    }

    pub const fn capability_profile(self) -> super::artifacts::CapabilityProfile {
        use super::artifacts::CapabilityProfile;
        match self {
            Self::Traditional => CapabilityProfile::Traditional,
            Self::Commander | Self::Constructed => CapabilityProfile::CommanderReview,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct GameConfig {
    #[serde(skip_serializing_if = "GameFormat::is_commander")]
    pub format: GameFormat,
    #[serde(skip_serializing_if = "commander_review")]
    pub review_profile: super::artifacts::CapabilityProfile,
    pub starting_life: i32,
    pub opening_hand_size: usize,
    pub max_hand_size: usize,
    pub free_mulligans: Option<u32>,
    pub first_player_draws_on_turn_one: Option<bool>,
    pub poison_to_lose: u32,
    pub commander_damage_to_lose: u32,
    #[serde(skip_serializing_if = "HiddenInformationMode::is_default")]
    pub hidden_information_mode: HiddenInformationMode,
    #[serde(skip_serializing_if = "TraceLevel::is_standard")]
    pub trace_level: TraceLevel,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub priority_controls: bool,
    #[serde(default, skip_serializing_if = "RulesProfile::is_established")]
    pub rules_profile: RulesProfile,
    #[serde(default, skip_serializing_if = "SemanticPolicy::is_trusted_only")]
    pub semantic_policy: SemanticPolicy,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub auto_resolve_registered_semantics: bool,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub strict_timing: bool,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub strict_mana: bool,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub auto_untap: bool,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub auto_draw: bool,
    #[serde(default = "enabled", skip_serializing_if = "is_enabled")]
    pub realistic_mulligan_guard: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub auto_pass_empty_priority: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub manual_active_main_phase: Option<bool>,
    #[serde(
        default = "standard_seat_limit",
        skip_serializing_if = "is_standard_seat_limit"
    )]
    pub max_players: usize,
    #[serde(
        default,
        skip_serializing_if = "super::artifacts::RulesSetupProfile::is_auto"
    )]
    pub setup_profile: super::artifacts::RulesSetupProfile,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum HiddenInformationMode {
    #[default]
    SeatProjected,
}

impl HiddenInformationMode {
    fn is_default(&self) -> bool {
        *self == Self::default()
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TraceLevel {
    Minimal,
    #[default]
    Standard,
    Debug,
}

impl TraceLevel {
    fn is_standard(&self) -> bool {
        *self == Self::Standard
    }
}

fn enabled() -> bool {
    true
}

fn is_enabled(value: &bool) -> bool {
    *value
}

fn standard_seat_limit() -> usize {
    6
}

fn is_standard_seat_limit(value: &usize) -> bool {
    *value == standard_seat_limit()
}

fn commander_review(profile: &super::artifacts::CapabilityProfile) -> bool {
    *profile == super::artifacts::CapabilityProfile::CommanderReview
}

impl Default for GameConfig {
    fn default() -> Self {
        Self {
            format: GameFormat::Commander,
            review_profile: super::artifacts::CapabilityProfile::CommanderReview,
            starting_life: 40,
            opening_hand_size: 7,
            max_hand_size: 7,
            free_mulligans: None,
            first_player_draws_on_turn_one: None,
            poison_to_lose: 10,
            commander_damage_to_lose: 21,
            hidden_information_mode: HiddenInformationMode::default(),
            trace_level: TraceLevel::default(),
            priority_controls: false,
            rules_profile: RulesProfile::default(),
            semantic_policy: SemanticPolicy::default(),
            auto_resolve_registered_semantics: true,
            strict_timing: true,
            strict_mana: true,
            auto_untap: true,
            auto_draw: true,
            realistic_mulligan_guard: true,
            auto_pass_empty_priority: None,
            manual_active_main_phase: None,
            max_players: standard_seat_limit(),
            setup_profile: super::artifacts::RulesSetupProfile::Auto,
        }
    }
}

impl GameConfig {
    fn select_catalog_rules(&mut self, catalog: &Catalog) -> Result<(), StateError> {
        let expected = RulesProfile::for_catalog_schema(catalog.schema_version());
        if self.rules_profile != RulesProfile::default() && self.rules_profile != expected {
            return Err(StateError::Unsupported(
                "rules profile does not match the verified Catalog",
            ));
        }
        self.rules_profile = expected;
        Ok(())
    }

    pub fn effective_free_mulligans(&self, player_count: usize) -> u32 {
        self.free_mulligans.unwrap_or(u32::from(player_count >= 3))
    }

    pub fn effective_first_player_draws(&self, player_count: usize) -> bool {
        player_count >= 3 || self.first_player_draws_on_turn_one.unwrap_or(false)
    }

    fn check(&self) -> Result<(), StateError> {
        if self.format == GameFormat::Traditional {
            return Err(StateError::Unsupported(
                "this game format has no native setup and turn contract",
            ));
        }
        if self.starting_life <= 0
            || self.opening_hand_size > COMMANDER_DECK_SIZE - 1
            || self.poison_to_lose == 0
            || self.commander_damage_to_lose == 0
            || self.max_players < 2
        {
            return Err(StateError::InvalidSetup("invalid rules configuration"));
        }
        self.check_registered_constructed_config()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerSetup {
    pub label: String,
    pub library: Vec<CardId>,
    pub commanders: Vec<CardId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckSetup {
    pub game_id: String,
    pub players: Vec<PlayerSetup>,
    pub seed: u64,
    pub first_player: SeatId,
    pub config: GameConfig,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixturePlayer {
    pub label: String,
    pub life: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixtureCard {
    pub definition: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub tapped: bool,
    pub commander: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Fixture {
    pub game_id: String,
    pub seed: u64,
    pub first_player: SeatId,
    pub config: GameConfig,
    pub players: Vec<FixturePlayer>,
    pub cards: Vec<FixtureCard>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GameResult {
    Winner(SeatId),
    Draw,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum StateError {
    InvalidSetup(&'static str),
    Deck(super::wire::Error),
    InvalidSnapshot(&'static str),
    Unsupported(&'static str),
    UnknownSeat(SeatId),
    UnknownObject(ObjectId),
    StaleObject(ObjectRef),
    UnknownCard(CardId),
    WrongZone(Zone),
    InvalidMutation(&'static str),
    Limit(&'static str),
}

impl Display for StateError {
    fn fmt(&self, out: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidSetup(reason) => write!(out, "invalid game setup: {reason}"),
            Self::Deck(error) => Display::fmt(error, out),
            Self::InvalidSnapshot(reason) => write!(out, "invalid native snapshot: {reason}"),
            Self::Unsupported(reason) => write!(out, "unsupported native state: {reason}"),
            Self::UnknownSeat(seat) => write!(out, "unknown seat {}", seat.0),
            Self::UnknownObject(id) => write!(out, "unknown object {}", id.0),
            Self::StaleObject(reference) => {
                write!(
                    out,
                    "stale object {}@{}",
                    reference.id.0, reference.incarnation
                )
            }
            Self::UnknownCard(definition) => write!(out, "unknown card definition {definition}"),
            Self::WrongZone(zone) => write!(out, "object cannot move from or to {zone:?}"),
            Self::InvalidMutation(reason) => write!(out, "invalid state mutation: {reason}"),
            Self::Limit(resource) => write!(out, "{resource} limit exhausted"),
        }
    }
}

impl std::error::Error for StateError {}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct State {
    game_id: String,
    first_player: SeatId,
    config: GameConfig,
    players: Vec<Player>,
    cards: card_store::CardStore,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    library_knowledge: BTreeMap<ObjectId, library::LibraryKnowledge>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    hand_knowledge: BTreeMap<ObjectId, library::HandKnowledge>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    library_top_disclosures: BTreeMap<SeatId, library_disclosure::LibraryTopDisclosure>,
    #[serde(
        default,
        skip_serializing_if = "play_permissions::PlayPermissions::is_default"
    )]
    play_permissions: play_permissions::PlayPermissions,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    exile_links: Vec<ExileLink>,
    #[serde(
        default,
        deserialize_with = "object_forms::deserialize_soulbond_pairs",
        skip_serializing_if = "Option::is_none"
    )]
    soulbond_pairs: Option<Vec<SoulbondPair>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    spell_name_ledger: Option<SpellNameLedger>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    last_land_play_grant: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    registration: Option<registration::MatchRegistration>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    tombstones: BTreeMap<ObjectId, ObjectLki>,
    revision: u64,
    timestamp: u64,
    next_object: u64,
    next_physical: u64,
    result: Option<GameResult>,
    rng: rng::RngState,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    isolated_import_aliases: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    stock_import_origin: Option<StockImportOrigin>,
    #[serde(default, skip_serializing_if = "designations_is_empty")]
    pub(crate) designations: super::effects::designations::DesignationState,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) dungeon_state: Option<super::effects::dungeon::DungeonState>,
    pub(crate) scheduler: SchedulerState,
    pub(crate) events: EventState,
    pub(crate) combat: CombatState,
    pub(crate) continuous_effects: Vec<TimedModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) control_effects: Vec<super::effects::ControlEffect>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) detain_designations: Vec<crate::game::effects::goad::DetainDesignation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) forced_attack_targets: Vec<crate::game::effects::tokens::encore::ForcedAttackTarget>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub emblems: Vec<EmblemObject>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) regeneration_prohibited: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) death_exile_marks: Vec<super::events::DeathExileMark>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) earthbend_return_marks: Vec<crate::game::effects::earthbend::EarthbendReturnMark>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) damage_pairs_this_turn: Vec<(ObjectRef, ObjectRef)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) ability_resolutions_this_turn: Vec<AbilityResolutionEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) distinct_trigger_modes_this_turn: Vec<DistinctTriggerModeEntry>,
}

/// Per-incarnation, per-ability count of resolutions that began during the
/// current turn (for `PublicCondition::AbilityResolutionOrdinal`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AbilityResolutionEntry {
    pub source: ObjectRef,
    pub ability: String,
    pub count: u32,
}

/// Per-incarnation, per-ability set of modes already chosen during the current
/// turn for `distinct_trigger_modes_this_turn` triggers (CR 400.7, 700.2g).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DistinctTriggerModeEntry {
    pub source: ObjectRef,
    pub ability: String,
    pub modes: Vec<crate::game::artifacts::cost::ModeId>,
}

fn designations_is_empty(designations: &super::effects::designations::DesignationState) -> bool {
    designations.monarch().is_none() && designations.day_night().is_none()
}

/// Identity of the independently verified stock checkpoint that admitted a
/// historical profile. This value does not authorize a snapshot by itself.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StockImportOrigin {
    checkpoint_hash: String,
    origin_revision: u64,
}

impl StockImportOrigin {
    pub fn new(checkpoint_hash: String, origin_revision: u64) -> Result<Self, StateError> {
        let origin = Self {
            checkpoint_hash,
            origin_revision,
        };
        origin.validate()?;
        Ok(origin)
    }

    fn validate(&self) -> Result<(), StateError> {
        if self.checkpoint_hash.len() != 64
            || !self
                .checkpoint_hash
                .bytes()
                .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
        {
            return Err(StateError::InvalidSnapshot(
                "invalid verified stock checkpoint identity",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    version: u32,
    catalog_fingerprint: String,
    state: State,
}

/// Trusted position metadata for preserving native snapshot lineage.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SnapshotTimeline {
    pub revision: u64,
    pub turn: crate::game::scheduler::TurnState,
    pub event: crate::game::events::EventId,
    pub decision_id: Option<crate::game::wire::DecisionId>,
    pub decision_owner: Option<SeatId>,
    pub decision_kind: Option<crate::game::wire::DecisionKind>,
    pub result: Option<GameResult>,
}

impl Snapshot {
    pub fn timeline_anchor(&self) -> SnapshotTimeline {
        let state = &self.state;
        SnapshotTimeline {
            revision: state.revision(),
            turn: state.scheduler.turn.clone(),
            event: crate::game::events::tail(state),
            decision_id: state.scheduler.pending.as_ref().map(|pending| pending.id),
            decision_owner: crate::game::scheduler::decision_owner(state),
            decision_kind: crate::game::scheduler::decision_kind(state),
            result: state.result(),
        }
    }

    pub fn state(&self) -> &State {
        &self.state
    }

    pub fn restore(self, catalog: &Catalog) -> Result<State, StateError> {
        if self.version == VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION
            || self.state.stock_import_origin.is_some()
            || self.state.rng.has_stock_opening()
        {
            return Err(StateError::Unsupported(
                "historical snapshot needs its verified stock anchor",
            ));
        }
        let expected = RulesProfile::for_catalog_schema(catalog.schema_version());
        self.restore_for_profile(catalog, &expected)
    }

    /// Reopen only against the actual game admitted from the verified
    /// stock checkpoint. An incoming profile cannot act as its own anchor.
    pub(super) fn restore_with_stock_anchor(
        self,
        catalog: &Catalog,
        anchor: &State,
    ) -> Result<State, StateError> {
        if anchor.rng.has_stock_opening() {
            if anchor.rules_profile().edition() != RulesEdition::StateAuthority
                || !self.state.rng.same_stock_opening(&anchor.rng)
                || self.state.stock_import_origin.is_some()
                || self.state.config != anchor.config
                || self.state.game_id != anchor.game_id
                || self.state.first_player != anchor.first_player
                || self.state.registration != anchor.registration
                || self.state.revision < anchor.revision
            {
                return Err(StateError::InvalidSnapshot(
                    "historical opening snapshot differs from its stock anchor",
                ));
            }
            let state = self.restore_for_profile(catalog, anchor.rules_profile())?;
            state.verify_stock_chance_progress()?;
            return Ok(state);
        }
        if self.state.rng.has_stock_opening() {
            return Err(StateError::InvalidSnapshot("stock opening has the wrong anchor"));
        }
        let origin = anchor
            .stock_import_origin
            .as_ref()
            .ok_or(StateError::InvalidSnapshot(
                "restore anchor has no verified stock lineage",
            ))?;
        if anchor.rules_profile().edition() != RulesEdition::VerifiedStockV3
            || self.state.stock_import_origin.as_ref() != Some(origin)
            || self.state.game_id != anchor.game_id
            || self.state.revision < origin.origin_revision
        {
            return Err(StateError::InvalidSnapshot(
                "historical snapshot differs from its stock anchor",
            ));
        }
        self.restore_for_profile(catalog, anchor.rules_profile())
    }

    fn restore_for_profile(
        mut self,
        catalog: &Catalog,
        expected: &RulesProfile,
    ) -> Result<State, StateError> {
        let profile = &self.state.config.rules_profile;
        if self.version != self.state.native_snapshot_version() || profile != expected {
            return Err(StateError::Unsupported("native snapshot version"));
        }
        if self.catalog_fingerprint != catalog.fingerprint() {
            return Err(StateError::InvalidSnapshot("catalog fingerprint mismatch"));
        }
        if crate::game::events::has_event_time(&self.state) != (catalog.schema_version() >= 6) {
            return Err(StateError::InvalidSnapshot(
                "event-time authority differs from the snapshot catalog contract",
            ));
        }
        self.state
            .events
            .normalize_legacy_departures()
            .map_err(|_| {
                StateError::InvalidSnapshot("invalid historical event departure history")
            })?;
        self.state.validate(catalog)?;
        crate::game::events::player_speed::validate_designations(&self.state, catalog)?;
        Ok(self.state)
    }
}

impl State {
    pub fn new(catalog: &Catalog, setup: DeckSetup) -> Result<Self, StateError> {
        let DeckSetup {
            game_id,
            players,
            seed,
            first_player,
            mut config,
        } = setup;
        config.select_catalog_rules(catalog)?;
        if config.format == GameFormat::Constructed {
            return Err(StateError::Unsupported(
                "Constructed setup requires a verified deck registration",
            ));
        }
        let labels = players
            .iter()
            .map(|player| (player.label.clone(), config.starting_life));
        let mut state = Self::empty(game_id, seed, first_player, config.clone(), labels)?;
        for (index, player) in players.into_iter().enumerate() {
            let seat = SeatId(index as u16);
            catalog
                .validate_deck(&player.commanders, &player.library)
                .map_err(StateError::Deck)?;
            let commander = registration::OpeningCard {
                definition: player.commanders[0].clone(),
                commander: true,
                registered_copy: None,
            };
            let main = player
                .library
                .into_iter()
                .map(|definition| registration::OpeningCard {
                    definition,
                    commander: false,
                    registered_copy: None,
                });
            state.insert_opening_inventory(seat, std::iter::once(commander).chain(main))?;
        }
        state.validate(catalog)?;
        Ok(state)
    }

    pub fn from_fixture(catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError> {
        let Fixture {
            game_id,
            seed,
            first_player,
            mut config,
            players,
            cards,
        } = fixture;
        config.select_catalog_rules(catalog)?;
        let labels = players
            .into_iter()
            .map(|player| (player.label, player.life));
        let mut state = Self::empty(game_id, seed, first_player, config, labels)?;
        for card in cards {
            if matches!(card.zone, Zone::Stack | Zone::Outside) {
                return Err(StateError::Unsupported(
                    "fixture requires an ordinary seat zone",
                ));
            }
            let battlefield_room = card.zone == Zone::Battlefield
                && catalog.card(&card.definition).is_some_and(|definition| definition.printed_room_faces().is_some());
            let object = state.insert_card(card, ObjectKind::Card)?;
            if battlefield_room {
                state.install_room_entry(catalog, object, None)?;
            }
        }
        state.validate(catalog)?;
        Ok(state)
    }

    pub(crate) fn empty(
        game_id: String,
        seed: u64,
        first_player: SeatId,
        config: GameConfig,
        labels: impl IntoIterator<Item = (String, i32)>,
    ) -> Result<Self, StateError> {
        config.check()?;
        if game_id.trim().is_empty() {
            return Err(StateError::InvalidSetup("game id is required"));
        }
        let labels: Vec<_> = labels.into_iter().collect();
        if !(2..=6).contains(&labels.len())
            || labels.len() > config.max_players
            || usize::from(first_player.0) >= labels.len()
        {
            return Err(StateError::InvalidSetup(
                "invalid seat order or starting player",
            ));
        }
        if config.format == GameFormat::Commander {
            config.setup_profile.resolve(labels.len()).map_err(|_| {
                StateError::InvalidSetup("Commander profile differs from the original seating")
            })?;
        } else if !config.setup_profile.is_auto() {
            return Err(StateError::InvalidSetup(
                "Commander setup profile cannot select another rules format",
            ));
        }
        let mut seen = BTreeSet::new();
        let mut players = Vec::with_capacity(labels.len());
        for (index, (label, life)) in labels.into_iter().enumerate() {
            if label.trim().is_empty() || !seen.insert(label.clone()) {
                return Err(StateError::InvalidSetup(
                    "seat labels must be distinct and nonempty",
                ));
            }
            players.push(Player::new(
                SeatId(index as u16),
                label,
                life,
                config.max_hand_size,
            ));
        }
        let spell_name_ledger = (config.rules_profile.edition() == RulesEdition::StateAuthority)
            .then(SpellNameLedger::with_cast_history);
        Ok(Self {
            game_id,
            first_player,
            config,
            players,
            cards: card_store::CardStore::default(),
            library_knowledge: BTreeMap::new(),
            hand_knowledge: BTreeMap::new(),
            library_top_disclosures: BTreeMap::new(),
            play_permissions: play_permissions::PlayPermissions::default(),
            exile_links: Vec::new(),
            soulbond_pairs: None,
            spell_name_ledger,
            last_land_play_grant: None,
            registration: None,
            tombstones: BTreeMap::new(),
            revision: 0,
            timestamp: 0,
            next_object: 0,
            next_physical: 0,
            result: None,
            rng: rng::RngState::new(seed),
            isolated_import_aliases: false,
            stock_import_origin: None,
            designations: super::effects::designations::DesignationState::default(),
            dungeon_state: None,
            scheduler: SchedulerState::default(),
            events: EventState::default(),
            combat: CombatState::default(),
            continuous_effects: Vec::new(),
            control_effects: Vec::new(),
            detain_designations: Vec::new(),
            forced_attack_targets: Vec::new(),
            emblems: Vec::new(),
            regeneration_prohibited: Vec::new(),
            death_exile_marks: Vec::new(),
            earthbend_return_marks: Vec::new(),
            damage_pairs_this_turn: Vec::new(),
            ability_resolutions_this_turn: Vec::new(),
            distinct_trigger_modes_this_turn: Vec::new(),
        })
    }

    pub fn monarch(&self) -> Option<SeatId> {
        self.designations.monarch()
    }

    pub fn is_night(&self) -> bool {
        self.designations.is_night()
    }

    pub(crate) fn designations_mut(
        &mut self,
    ) -> &mut super::effects::designations::DesignationState {
        &mut self.designations
    }

    #[allow(dead_code)]
    pub(crate) fn validate_designations(&self) -> Result<(), StateError> {
        self.designations.validate(self)
    }

    /// CR 114: Create a command-zone emblem owned and controlled by `controller`.
    ///
    /// Validates the controller seat and non-empty `emblem_id` before advancing
    /// `next_object` or `timestamp`.
    pub fn create_emblem(
        &mut self,
        controller: SeatId,
        emblem_id: CardId,
        ability_ids: Vec<super::artifacts::AbilityId>,
        source: Option<ObjectRef>,
    ) -> Result<ObjectId, StateError> {
        if emblem_id.trim().is_empty() {
            return Err(StateError::InvalidMutation("emblem_id must not be empty"));
        }
        if ability_ids
            .iter()
            .any(|ability_id| ability_id.trim().is_empty())
        {
            return Err(StateError::InvalidMutation(
                "emblem ability_id must not be empty",
            ));
        }
        self.player(controller)?;
        let id = self
            .next_object
            .checked_add(1)
            .ok_or(StateError::Limit("object identity"))?;
        let timestamp = self.next_timestamp()?;
        self.next_object = id;
        let object_id = ObjectId(id);
        self.emblems.push(EmblemObject {
            id: object_id,
            emblem_id,
            owner: controller,
            controller,
            ability_ids,
            source,
            timestamp,
        });
        Ok(object_id)
    }

    /// Validate command-zone emblem invariants (non-empty `emblem_id`, valid
    /// owner/controller seats, non-zero unique IDs within `next_object`, and
    /// bounded timestamps).
    pub fn validate_emblems(&self) -> Result<(), StateError> {
        let mut seen_ids = BTreeSet::new();
        for emblem in &self.emblems {
            if emblem.emblem_id.trim().is_empty() {
                return Err(StateError::InvalidSnapshot("emblem_id must not be empty"));
            }
            self.player(emblem.owner)?;
            self.player(emblem.controller)?;
            if emblem.id.0 == 0
                || emblem.id.0 > self.next_object
                || !seen_ids.insert(emblem.id)
                || self.cards.contains_key(&emblem.id)
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid emblem object identity",
                ));
            }
            if emblem.timestamp == 0 || emblem.timestamp > self.timestamp {
                return Err(StateError::InvalidSnapshot("invalid emblem timestamp"));
            }
            if emblem
                .ability_ids
                .iter()
                .any(|ability_id| ability_id.trim().is_empty())
            {
                return Err(StateError::InvalidSnapshot(
                    "emblem ability_id must not be empty",
                ));
            }
        }
        Ok(())
    }

    pub(crate) fn take_ring_state(
        &mut self,
        seat: SeatId,
    ) -> crate::game::effects::tempt::RingState {
        self.players
            .iter_mut()
            .find(|player| player.id == seat)
            .and_then(|player| player.ring_state.take())
            .unwrap_or_default()
    }

    pub(crate) fn set_ring_state(
        &mut self,
        seat: SeatId,
        ring: crate::game::effects::tempt::RingState,
    ) {
        if let Some(player) = self.players.iter_mut().find(|player| player.id == seat) {
            player.ring_state = (!ring.is_empty()).then_some(ring);
        }
    }

    pub fn initiative(&self) -> Option<SeatId> {
        self.dungeon_state.as_ref().and_then(|d| d.initiative())
    }

    pub fn dungeon_journey(
        &self,
        seat: SeatId,
    ) -> Option<&crate::game::effects::dungeon::DungeonJourney> {
        self.dungeon_state.as_ref().and_then(|d| d.journey(seat))
    }

    pub(crate) fn take_dungeon_state(&mut self) -> crate::game::effects::dungeon::DungeonState {
        self.dungeon_state.take().unwrap_or_default()
    }

    pub(crate) fn set_dungeon_state(
        &mut self,
        mut dungeon: crate::game::effects::dungeon::DungeonState,
    ) {
        dungeon.prune_empty();
        self.dungeon_state = (!dungeon.is_empty()).then_some(dungeon);
    }

    pub(crate) fn validate_dungeon_state(&self) -> Result<(), StateError> {
        if let Some(dungeon) = &self.dungeon_state {
            dungeon.validate(self)?;
        }
        Ok(())
    }

    pub fn has_citys_blessing(&self, seat: SeatId) -> bool {
        self.player(seat).is_ok_and(Player::has_citys_blessing)
    }

    /// CR 702.131: Grant the city's blessing to `seat` for the rest of the game.
    /// Returns `Ok(true)` if the player did not already have it.
    pub(crate) fn grant_citys_blessing(&mut self, seat: SeatId) -> Result<bool, StateError> {
        let player = self.player_mut(seat)?;
        let gained = !player.citys_blessing;
        player.set_citys_blessing(true);
        Ok(gained)
    }

    pub(crate) fn detain_designations(
        &self,
    ) -> &[crate::game::effects::goad::DetainDesignation] {
        &self.detain_designations
    }

    pub(crate) fn forced_attack_player(&self, attacker: ObjectRef, turn: u64) -> Option<SeatId> {
        self.forced_attack_targets
            .iter()
            .find(|entry| entry.attacker == attacker && entry.turn == turn)
            .filter(|entry| {
                self.object(attacker)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    && self.player(entry.defender).is_ok_and(|player| player.in_game)
            })
            .map(|entry| entry.defender)
    }

    pub fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot {
        self.clone().into_snapshot(catalog_fingerprint)
    }

    pub(crate) fn grant_additional_land_play(
        &mut self,
        actor: SeatId,
        cause: super::events::EventId,
    ) -> Result<(), StateError> {
        use super::{
            events::{EventKind, event_at},
            scheduler::turn,
        };
        let current = turn(self);
        let player = self.require_live_seat(
            actor,
            "additional land play lacks its current unused grant",
        )?;
        if current.active != actor
            || self.last_land_play_grant.is_some_and(|last| last >= cause)
            || !matches!(event_at(self, cause).map(|event| &event.kind),
                Some(EventKind::AdditionalLandPlayGranted { seat, turn })
                    if *seat == actor && *turn == current.number)
        {
            return Err(StateError::InvalidMutation(
                "additional land play lacks its current unused grant",
            ));
        }
        let allowance = player
            .land_plays_remaining
            .checked_add(1)
            .ok_or(StateError::Limit("land play allowance"))?;
        self.player_mut(actor)?.land_plays_remaining = allowance;
        self.last_land_play_grant = Some(cause);
        Ok(())
    }

    pub(crate) fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot {
        Snapshot {
            version: self.native_snapshot_version(),
            catalog_fingerprint: catalog_fingerprint.to_owned(),
            state: self,
        }
    }

    fn native_snapshot_version(&self) -> u32 {
        if self.rng.has_stock_opening() {
            VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION
        } else {
            self.config.rules_profile.native_snapshot_version()
        }
    }

    pub fn rules_profile(&self) -> &RulesProfile {
        &self.config.rules_profile
    }

    pub fn soulbond_pairs(&self) -> &[SoulbondPair] {
        self.soulbond_pairs.as_deref().unwrap_or_default()
    }

    pub(crate) fn spell_name_ledger(&self) -> Option<&SpellNameLedger> {
        self.spell_name_ledger.as_ref()
    }

    pub(crate) fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger> {
        self.spell_name_ledger.as_mut()
    }

    /// Physical commander designation keeps the original Oracle definition
    /// after ordinary movement and departure from the game.
    pub fn commander_definition(&self, designation: CommanderDesignationId) -> Option<&str> {
        self.cards()
            .find(|card| card.commander == Some(designation))
            .map(|card| card.definition.as_str())
    }

    pub fn game_id(&self) -> &str {
        &self.game_id
    }

    pub fn config(&self) -> &GameConfig {
        &self.config
    }

    pub fn starting_player(&self) -> SeatId {
        self.first_player
    }

    pub(crate) fn expire_player_hexproof(&mut self) {
        for player in &mut self.players {
            player.hexproof_until_end_of_turn = false;
        }
    }

    pub fn players(&self) -> &[Player] {
        &self.players
    }

    pub fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    pub fn player(&self, seat: SeatId) -> Result<&Player, StateError> {
        self.players
            .get(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }

    pub(crate) fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players
            .get_mut(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }

    pub(super) fn require_live_seat(
        &self,
        seat: SeatId,
        reason: &'static str,
    ) -> Result<&Player, StateError> {
        let player = self.player(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
    }

    pub(super) fn require_live_seat_mut(
        &mut self,
        seat: SeatId,
        reason: &'static str,
    ) -> Result<&mut Player, StateError> {
        let player = self.player_mut(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
    }

    pub(super) fn records_acquisition_timestamps(&self) -> bool {
        self.rules_profile()
            .state_modes()
            .control_history
            .records_acquisition_timestamps()
    }

    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub(crate) fn advance_revision(&mut self) -> Result<u64, StateError> {
        self.revision = self
            .revision
            .checked_add(1)
            .ok_or(StateError::Limit("revision"))?;
        Ok(self.revision)
    }

    pub fn timestamp(&self) -> u64 {
        self.timestamp
    }

    pub(crate) fn next_timestamp(&mut self) -> Result<u64, StateError> {
        self.timestamp = self
            .timestamp
            .checked_add(1)
            .ok_or(StateError::Limit("timestamp"))?;
        Ok(self.timestamp)
    }

    pub fn turn_sequence(&self) -> u64 {
        self.scheduler.turn.number
    }

    pub fn active_player(&self) -> SeatId {
        self.scheduler.turn.active
    }

    pub fn scheduler(&self) -> &SchedulerState {
        &self.scheduler
    }

    pub fn combat(&self) -> &CombatState {
        &self.combat
    }

    pub fn result(&self) -> Option<GameResult> {
        self.result
    }

    pub(crate) fn set_result(&mut self, value: GameResult) {
        self.result = Some(value);
    }

    /// In the admitted individual-life formats, departure freezes the player's
    /// actual final life total. The retained seat is the sole owner of that value.
    pub fn departed_life(&self, seat: SeatId) -> Option<i32> {
        let player = self.player(seat).ok()?;
        (!player.in_game).then_some(player.life)
    }

    pub(crate) fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError> {
        let player = self.require_live_seat_mut(seat, "life total is final after departure")?;
        player.life = player
            .life
            .checked_add(delta)
            .ok_or(StateError::Limit("life"))?;
        Ok(player.life)
    }

    /// The shared CR 302.6 control-history answer used by attacks and tap costs.
    pub(crate) fn controlled_since_own_turn_start(&self, card: &Card) -> Result<bool, StateError> {
        let player = self.player(card.controller)?;
        if card.zone != Zone::Battlefield || !player.in_game {
            return Ok(false);
        }
        Ok(card.acquired_control_turn_count.map_or_else(
            || card.control_timestamp < player.last_turn_started_at,
            |acquired| acquired.previously_held(player.turns_begun),
        ))
    }

    pub(crate) fn begin_player_turn(&mut self, seat: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        let player = self.require_live_seat(seat, "departed seat cannot begin a turn")?;
        let count = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("turn count"))?;
        let timestamp = self.next_timestamp()?;
        let player = self.player_mut(seat)?;
        player.turns_begun = count;
        player.attack_truces.clear();
        player.last_turn_started_at = timestamp;
        player.land_plays_remaining = 1;
        // CR 514.3a. Cleanup can create another priority window and repeat
        // within this turn. Only an actual new turn resets "chosen this turn".
        self.expire_distinct_trigger_modes();
        self.expire_temporary_cast_permissions_on_turn_start(seat, count);
        Ok(self.expire_goad_designations(seat, count))
    }

    pub(crate) fn eliminate_many(
        &mut self,
        seats: &[SeatId],
    ) -> Result<Vec<(ObjectRef, ObjectRef)>, StateError> {
        let cohort: BTreeSet<_> = seats.iter().copied().collect();
        if cohort.len() != seats.len() {
            return Err(StateError::InvalidMutation("duplicate departing seat"));
        }
        for seat in seats {
            self.require_live_seat(*seat, "seat already left the game")?;
        }
        let departing: Vec<_> = self
            .cards
            .values()
            .filter(|card| cohort.contains(&card.owner) && card.zone != Zone::Outside)
            .map(Card::reference)
            .collect();
        let foreign_spells: Vec<_> = self
            .cards
            .values()
            .filter(|card| {
                card.zone == Zone::Stack
                    && cohort.contains(&card.controller)
                    && !cohort.contains(&card.owner)
            })
            .map(Card::reference)
            .collect();
        let released: Vec<_> = self
            .cards
            .values()
            .filter(|card| {
                !cohort.contains(&card.owner)
                    && cohort.contains(&card.controller)
                    && card.zone == Zone::Battlefield
            })
            .map(|card| (card.reference(), card.owner))
            .collect();
        let control_clock_count = if self.records_acquisition_timestamps() {
            released.len()
        } else {
            0
        };
        let count = departing
            .len()
            .checked_add(control_clock_count)
            .and_then(|count| count.checked_add(foreign_spells.len()))
            .ok_or(StateError::Limit("timestamps"))?;
        let mut clock = self
            .timestamp
            .checked_add(count as u64)
            .ok_or(StateError::Limit("timestamps"))?;
        for reference in departing.iter().chain(&foreign_spells) {
            reference
                .incarnation
                .checked_add(1)
                .ok_or(StateError::Limit("object incarnation"))?;
        }
        for (reference, owner) in &released {
            if !self.player(*owner)?.in_game {
                return Err(StateError::InvalidSnapshot(
                    "departing controller has a permanent with an inactive owner",
                ));
            }
            object_forms::continued_source(
                self.object(*reference)?.source_continuity,
                super::layers::SourceTransition::ControlChanged,
                &mut clock,
            )?;
        }
        if let Some(dungeon) = &mut self.dungeon_state {
            for seat in seats {
                dungeon.journeys.remove(seat);
            }
            if dungeon.is_empty() {
                self.dungeon_state = None;
            }
        }
        let mut departures = Vec::with_capacity(departing.len() + foreign_spells.len());
        for reference in departing {
            let arrival = self.move_object(reference, Zone::Outside, None)?;
            departures.push((reference, arrival));
        }
        for (reference, owner) in released {
            self.change_control(reference, owner)?;
        }
        for reference in foreign_spells {
            let arrival = self.move_object(reference, Zone::Exile, None)?;
            departures.push((reference, arrival));
        }
        let retired_protectors: Vec<_> = self
            .cards()
            .filter(|card| {
                card.battle_protector
                    .is_some_and(|protector| cohort.contains(&protector))
            })
            .map(Card::reference)
            .collect();
        for battle in retired_protectors {
            self.object_mut(battle)?.battle_protector = None;
        }
        for player in &mut self.players {
            player.attack_truces.retain(|seat| !cohort.contains(seat) && !cohort.contains(&player.id));
        }
        for seat in seats {
            self.forget_player_play_permissions(*seat);
            let player_attachments = self.player(*seat)?.attachments.clone();
            for attachment in player_attachments {
                self.detach(attachment)?;
            }
            let player = self.player_mut(*seat)?;
            player.in_game = false;
            player.clear_mana_state();
        }
        Ok(departures)
    }

    pub(crate) fn clear_mana(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.player_mut(seat)?.clear_mana_state();
        Ok(())
    }

    pub(crate) fn set_mana(&mut self, seat: SeatId, mana: ManaPool) -> Result<(), StateError> {
        let current = self.player(seat)?.mana;
        let debit = std::array::from_fn(|color| current[color].saturating_sub(mana[color]));
        self.spend_mana(seat, debit, ManaPool::default())?;
        self.player_mut(seat).expect("verified mana seat").mana = mana;
        Ok(())
    }

    pub(crate) fn add_mana(
        &mut self,
        seat: SeatId,
        bundle: ManaPool,
    ) -> Result<ManaPool, StateError> {
        let player = self.player_mut(seat)?;
        let next = mana::checked_add_mana_pool(player.mana, bundle, StateError::Limit("mana pool"))?;
        player.mana = next;
        Ok(next)
    }

    pub(crate) fn spend_land_play(&mut self, seat: SeatId) -> Result<(), StateError> {
        let player = self.player_mut(seat)?;
        player.land_plays_remaining = player
            .land_plays_remaining
            .checked_sub(1)
            .ok_or(StateError::InvalidMutation("no land plays remain"))?;
        Ok(())
    }

    pub(crate) fn commander_damage(
        &mut self,
        seat: SeatId,
        commander: CommanderDesignationId,
        amount: u32,
    ) -> Result<(), StateError> {
        let damage = self
            .player_mut(seat)?
            .commander_damage
            .entry(commander)
            .or_default();
        *damage = damage
            .checked_add(amount)
            .ok_or(StateError::Limit("commander damage"))?;
        Ok(())
    }

    pub(crate) fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef) {
        if !self.damage_pairs_this_turn.contains(&(source, target)) {
            self.damage_pairs_this_turn.push((source, target));
        }
    }

    pub(crate) fn expire_damage_pairs(&mut self) {
        self.damage_pairs_this_turn.clear();
    }

    pub(crate) fn record_ability_resolution(&mut self, source: ObjectRef, ability: &str) -> u32 {
        if let Some(entry) = self
            .ability_resolutions_this_turn
            .iter_mut()
            .find(|entry| entry.source == source && entry.ability == ability)
        {
            entry.count = entry.count.saturating_add(1);
            return entry.count;
        }
        self.ability_resolutions_this_turn
            .push(AbilityResolutionEntry {
                source,
                ability: ability.to_owned(),
                count: 1,
            });
        1
    }

    pub(crate) fn ability_resolution_count(&self, source: ObjectRef, ability: &str) -> u32 {
        self.ability_resolutions_this_turn
            .iter()
            .find(|entry| entry.source == source && entry.ability == ability)
            .map_or(0, |entry| entry.count)
    }

    pub(crate) fn expire_ability_resolutions(&mut self) {
        self.ability_resolutions_this_turn.clear();
    }

    pub(crate) fn record_distinct_trigger_mode(
        &mut self,
        source: ObjectRef,
        ability: &str,
        mode: crate::game::artifacts::cost::ModeId,
    ) {
        if let Some(entry) = self
            .distinct_trigger_modes_this_turn
            .iter_mut()
            .find(|entry| entry.source == source && entry.ability == ability)
        {
            if !entry.modes.contains(&mode) {
                entry.modes.push(mode);
            }
            return;
        }
        self.distinct_trigger_modes_this_turn
            .push(DistinctTriggerModeEntry {
                source,
                ability: ability.to_owned(),
                modes: vec![mode],
            });
    }

    pub(crate) fn distinct_trigger_modes_used(
        &self,
        source: ObjectRef,
        ability: &str,
    ) -> std::collections::BTreeSet<crate::game::artifacts::cost::ModeId> {
        self.distinct_trigger_modes_this_turn
            .iter()
            .find(|entry| entry.source == source && entry.ability == ability)
            .map(|entry| entry.modes.iter().copied().collect())
            .unwrap_or_default()
    }

    pub(crate) fn expire_distinct_trigger_modes(&mut self) {
        self.distinct_trigger_modes_this_turn.clear();
    }

    pub(crate) fn record_commander_cast(
        &mut self,
        seat: SeatId,
        commander: CommanderDesignationId,
    ) -> Result<(), StateError> {
        let casts = self
            .player_mut(seat)?
            .commander_casts
            .entry(commander)
            .or_default();
        *casts = casts
            .checked_add(1)
            .ok_or(StateError::Limit("commander casts"))?;
        Ok(())
    }
}

#[cfg(test)]
mod speed_tests {
    use super::*;

    #[test]
    fn player_speed_helpers_follow_cr_702_179_and_serde_defaults() {
        let mut player = Player::new(SeatId(0), "p0".into(), 40, 7);
        assert_eq!(player.speed, None);
        assert!(!player.speed_increased_this_turn);

        // Default serialization omits `speed` (skip_serializing_if = None).
        let default_json = serde_json::to_string(&player).expect("serialize default player");
        assert!(!default_json.contains("\"speed\""));
        assert!(default_json.contains("\"speed_increased_this_turn\":false"));

        // Deserializing legacy Player JSON without either field uses defaults.
        let mut legacy_value: serde_json::Value =
            serde_json::from_str(&default_json).expect("parse player value");
        let map = legacy_value.as_object_mut().expect("player object");
        map.remove("speed");
        map.remove("speed_increased_this_turn");
        let legacy_player: Player =
            serde_json::from_value(legacy_value).expect("deserialize legacy player");
        assert_eq!(legacy_player.speed, None);
        assert!(!legacy_player.speed_increased_this_turn);

        // Cannot increase before starting engines.
        assert!(!player.increase_speed_if_eligible());
        assert_eq!(player.speed, None);
        assert!(!player.speed_increased_this_turn);

        // Start your engines sets speed to 1 without consuming the turn increase.
        assert!(player.start_your_engines_speed());
        assert_eq!(player.speed, Some(1));
        assert!(!player.speed_increased_this_turn);
        assert!(!player.start_your_engines_speed());
        assert_eq!(player.speed, Some(1));

        // Eligible once per turn from 1 -> 2 -> 3 -> 4, capped at 4.
        assert!(player.increase_speed_if_eligible());
        assert_eq!(player.speed, Some(2));
        assert!(player.speed_increased_this_turn);
        assert!(!player.increase_speed_if_eligible());
        assert_eq!(player.speed, Some(2));

        player.reset_speed_turn_flag();
        assert!(!player.speed_increased_this_turn);
        assert!(player.increase_speed_if_eligible());
        assert_eq!(player.speed, Some(3));

        // Active state roundtrip.
        let active_json = serde_json::to_string(&player).expect("serialize active player");
        assert!(active_json.contains("\"speed\":3"));
        assert!(active_json.contains("\"speed_increased_this_turn\":true"));
        let decoded: Player =
            serde_json::from_str(&active_json).expect("deserialize active player");
        assert_eq!(decoded.speed, Some(3));
        assert!(decoded.speed_increased_this_turn);

        player.reset_speed_turn_flag();
        assert!(player.increase_speed_if_eligible());
        assert_eq!(player.speed, Some(4));
        assert!(player.speed_increased_this_turn);

        // Max speed (4) never increases further.
        player.reset_speed_turn_flag();
        assert!(!player.increase_speed_if_eligible());
        assert_eq!(player.speed, Some(4));
        assert!(!player.speed_increased_this_turn);

        // Out-of-range values fail closed without mutation.
        for bad in [0_u8, 5_u8] {
            player.speed = Some(bad);
            player.reset_speed_turn_flag();
            assert!(!player.increase_speed_if_eligible());
            assert_eq!(player.speed, Some(bad));
            assert!(!player.speed_increased_this_turn);
        }
    }
}

#[cfg(test)]
mod mutation_tests {
    use super::*;

    fn legacy_card_json() -> serde_json::Value {
        serde_json::json!({
            "id": 1,
            "incarnation": 0,
            "physical": null,
            "definition": "card-base",
            "kind": "card",
            "public_ref": "obj-1",
            "commander": null,
            "commander_zone_pending": false,
            "owner": 0,
            "controller": 0,
            "zone": "battlefield",
            "timestamp": 1,
            "control_since": 1,
            "control_timestamp": 1,
            "entered_on": 1,
            "tapped": false,
            "marked_damage": 0,
            "deathtouch_damage": false,
            "counters": {},
            "face_down": false,
            "phased_out": false,
            "known_to": [],
            "revealed_to": [],
            "attached_to": null,
            "attachments": [],
            "has_left_battlefield": false
        })
    }

    #[test]
    fn card_mutation_fields_default_and_roundtrip() {
        let mut card: Card =
            serde_json::from_value(legacy_card_json()).expect("deserialize legacy card");
        assert!(card.merged_cards.is_empty());
        assert_eq!(card.mutation_count, 0);

        // Default serialization omits empty merged_cards and serializes mutation_count: 0.
        let default_json = serde_json::to_string(&card).expect("serialize default card");
        assert!(!default_json.contains("\"merged_cards\""));
        assert!(default_json.contains("\"mutation_count\":0"));

        // Non-empty / non-zero mutation fields roundtrip cleanly.
        card.merged_cards.push("card-gemrazer".to_string());
        card.merged_cards.push("card-auspicious-starrix".to_string());
        card.mutation_count = 2;

        let active_json = serde_json::to_string(&card).expect("serialize mutated card");
        assert!(active_json.contains("\"merged_cards\":[\"card-gemrazer\",\"card-auspicious-starrix\"]"));
        assert!(active_json.contains("\"mutation_count\":2"));

        let decoded: Card = serde_json::from_str(&active_json).expect("deserialize mutated card");
        assert_eq!(decoded.merged_cards, card.merged_cards);
        assert_eq!(decoded.mutation_count, 2);
    }
}

#[cfg(test)]
mod emblem_tests {
    use super::*;

    fn empty_state() -> State {
        State::empty(
            "emblem-state-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state")
    }

    #[test]
    fn emblems_serde_default_roundtrip_create_and_validate() {
        let mut state = empty_state();
        assert!(state.emblems.is_empty());
        assert!(state.validate_emblems().is_ok());

        // Default serialization omits empty `emblems`.
        let default_json = serde_json::to_string(&state).expect("serialize default state");
        assert!(!default_json.contains("\"emblems\""));

        // Deserializing legacy State JSON without `emblems` defaults to empty.
        let decoded_default: State =
            serde_json::from_str(&default_json).expect("deserialize legacy state");
        assert!(decoded_default.emblems.is_empty());

        // Invalid inputs fail atomically without advancing counters.
        assert_eq!(
            state.create_emblem(SeatId(0), "   ".into(), vec![], None),
            Err(StateError::InvalidMutation("emblem_id must not be empty"))
        );
        assert_eq!(
            state.create_emblem(SeatId(0), "emblem:test".into(), vec![" ".into()], None),
            Err(StateError::InvalidMutation(
                "emblem ability_id must not be empty"
            ))
        );
        assert_eq!(
            state.create_emblem(SeatId(9), "emblem:test".into(), vec![], None),
            Err(StateError::UnknownSeat(SeatId(9)))
        );
        assert!(state.emblems.is_empty());
        assert_eq!(state.next_object, 0);
        assert_eq!(state.timestamp, 0);

        // Creating emblems allocates unique object IDs and timestamps.
        let first_id = state
            .create_emblem(
                SeatId(1),
                "emblem:elspeth:0".into(),
                vec!["emblem:elspeth:0:static:0".into()],
                None,
            )
            .expect("create first emblem");
        let second_id = state
            .create_emblem(
                SeatId(0),
                "emblem:teferi:0".into(),
                vec![],
                Some(ObjectRef {
                    id: ObjectId(7),
                    incarnation: 2,
                }),
            )
            .expect("create second emblem");
        assert_eq!(first_id, ObjectId(1));
        assert_eq!(second_id, ObjectId(2));
        assert_eq!(state.next_object, 2);
        assert_eq!(state.timestamp, 2);
        assert_eq!(state.emblems.len(), 2);
        assert_eq!(state.emblems[0].owner, SeatId(1));
        assert_eq!(state.emblems[0].controller, SeatId(1));
        assert_eq!(state.emblems[0].emblem_id, "emblem:elspeth:0");
        assert_eq!(
            state.emblems[0].ability_ids,
            vec!["emblem:elspeth:0:static:0".to_string()]
        );
        assert_eq!(state.emblems[0].source, None);
        assert_eq!(state.emblems[0].timestamp, 1);
        assert_eq!(
            state.emblems[1].source,
            Some(ObjectRef {
                id: ObjectId(7),
                incarnation: 2,
            })
        );
        assert!(state.validate_emblems().is_ok());

        // Roundtrip serialization preserves emblems and omits optional defaults.
        let active_json = serde_json::to_string(&state).expect("serialize state with emblems");
        assert!(active_json.contains("\"emblems\""));
        let decoded: State =
            serde_json::from_str(&active_json).expect("deserialize state with emblems");
        assert_eq!(decoded.emblems, state.emblems);

        // `deny_unknown_fields` enforced on EmblemObject.
        let raw = r#"{"id":1,"emblem_id":"e1","owner":0,"controller":0,"timestamp":1,"extra":true}"#;
        assert!(serde_json::from_str::<EmblemObject>(raw).is_err());

        // `validate_emblems` rejects empty emblem_id, bad seat, bad id, duplicate id, bad timestamp, empty ability_id.
        let mut bad = state.clone();
        bad.emblems[0].emblem_id = "  ".into();
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::InvalidSnapshot("emblem_id must not be empty"))
        );

        let mut bad = state.clone();
        bad.emblems[0].controller = SeatId(42);
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::UnknownSeat(SeatId(42)))
        );

        let mut bad = state.clone();
        bad.emblems[0].owner = SeatId(42);
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::UnknownSeat(SeatId(42)))
        );

        let mut bad = state.clone();
        bad.emblems[1].id = bad.emblems[0].id;
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::InvalidSnapshot(
                "invalid emblem object identity"
            ))
        );

        let mut bad = state.clone();
        bad.emblems[0].timestamp = 0;
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::InvalidSnapshot("invalid emblem timestamp"))
        );

        let mut bad = state.clone();
        bad.emblems[0].ability_ids.push("".into());
        assert_eq!(
            bad.validate_emblems(),
            Err(StateError::InvalidSnapshot(
                "emblem ability_id must not be empty"
            ))
        );
    }
}

#[cfg(test)]
mod wave5a_ledger_tests {
    use super::*;

    fn empty_state() -> State {
        State::empty(
            "wave5a-ledger-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state")
    }

    #[test]
    fn turn_scoped_ledgers_serde_default_omission_and_roundtrip() {
        let mut state = empty_state();
        assert!(state.death_exile_marks.is_empty());
        assert!(state.damage_pairs_this_turn.is_empty());

        // Default serialization omits both empty turn-scoped ledgers.
        let default_json = serde_json::to_string(&state).expect("serialize default state");
        assert!(!default_json.contains("\"death_exile_marks\""));
        assert!(!default_json.contains("\"damage_pairs_this_turn\""));

        // Deserializing legacy State JSON without either field defaults to empty.
        let decoded_default: State =
            serde_json::from_str(&default_json).expect("deserialize legacy state");
        assert!(decoded_default.death_exile_marks.is_empty());
        assert!(decoded_default.damage_pairs_this_turn.is_empty());

        // Record damage pairs deduplicates and roundtrips cleanly.
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 0,
        };
        let target_a = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let target_b = ObjectRef {
            id: ObjectId(3),
            incarnation: 0,
        };
        state.record_damage_pair(source, target_a);
        state.record_damage_pair(source, target_a);
        state.record_damage_pair(source, target_b);
        assert_eq!(
            state.damage_pairs_this_turn,
            vec![(source, target_a), (source, target_b)]
        );

        let active_json = serde_json::to_string(&state).expect("serialize state with pairs");
        assert!(active_json.contains("\"damage_pairs_this_turn\""));
        assert!(!active_json.contains("\"death_exile_marks\""));
        let decoded: State =
            serde_json::from_str(&active_json).expect("deserialize state with pairs");
        assert_eq!(decoded.damage_pairs_this_turn, state.damage_pairs_this_turn);
        assert!(decoded.death_exile_marks.is_empty());

        // Expiring clears the ledger and omits it on re-serialization.
        state.expire_damage_pairs();
        assert!(state.damage_pairs_this_turn.is_empty());
        let expired_json = serde_json::to_string(&state).expect("serialize expired state");
        assert!(!expired_json.contains("\"damage_pairs_this_turn\""));
    }

    #[test]
    fn ability_resolutions_this_turn_tracks_incarnation_roundtrips_and_expires() {
        let mut state = empty_state();
        assert!(state.ability_resolutions_this_turn.is_empty());
        let default_json = serde_json::to_string(&state).expect("serialize default state");
        assert!(!default_json.contains("ability_resolutions_this_turn"));

        let source_a = ObjectRef {
            id: ObjectId(10),
            incarnation: 0,
        };
        let source_a_blinked = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        assert_eq!(state.ability_resolution_count(source_a, "ab:1"), 0);
        assert_eq!(state.record_ability_resolution(source_a, "ab:1"), 1);
        assert_eq!(state.record_ability_resolution(source_a, "ab:1"), 2);
        assert_eq!(state.record_ability_resolution(source_a, "ab:2"), 1);
        assert_eq!(state.ability_resolution_count(source_a, "ab:1"), 2);
        assert_eq!(state.ability_resolution_count(source_a, "ab:2"), 1);
        assert_eq!(state.ability_resolution_count(source_a_blinked, "ab:1"), 0);

        let active_json = serde_json::to_string(&state).expect("serialize active state");
        assert!(active_json.contains("ability_resolutions_this_turn"));
        let decoded: State = serde_json::from_str(&active_json).expect("deserialize active state");
        assert_eq!(
            decoded.ability_resolutions_this_turn,
            state.ability_resolutions_this_turn
        );

        state.expire_ability_resolutions();
        assert_eq!(state.ability_resolution_count(source_a, "ab:1"), 0);
        let expired_json = serde_json::to_string(&state).expect("serialize expired state");
        assert!(!expired_json.contains("ability_resolutions_this_turn"));
    }

    #[test]
    fn distinct_trigger_modes_this_turn_tracks_incarnation_roundtrips_and_expires() {
        use crate::game::artifacts::cost::ModeId;
        let mut state = empty_state();
        assert!(state.distinct_trigger_modes_this_turn.is_empty());
        let default_json = serde_json::to_string(&state).expect("serialize default state");
        assert!(!default_json.contains("distinct_trigger_modes_this_turn"));

        let source_a = ObjectRef {
            id: ObjectId(10),
            incarnation: 0,
        };
        let source_a_blinked = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        assert!(state.distinct_trigger_modes_used(source_a, "ab:1").is_empty());
        state.record_distinct_trigger_mode(source_a, "ab:1", ModeId(0));
        state.record_distinct_trigger_mode(source_a, "ab:1", ModeId(0));
        state.record_distinct_trigger_mode(source_a, "ab:1", ModeId(2));
        let used = state.distinct_trigger_modes_used(source_a, "ab:1");
        assert_eq!(used.len(), 2);
        assert!(used.contains(&ModeId(0)));
        assert!(used.contains(&ModeId(2)));
        assert!(state.distinct_trigger_modes_used(source_a_blinked, "ab:1").is_empty());
        assert!(state.distinct_trigger_modes_used(source_a, "ab:2").is_empty());

        let active_json = serde_json::to_string(&state).expect("serialize active state");
        assert!(active_json.contains("distinct_trigger_modes_this_turn"));
        let decoded: State = serde_json::from_str(&active_json).expect("deserialize active state");
        assert_eq!(
            decoded.distinct_trigger_modes_this_turn,
            state.distinct_trigger_modes_this_turn
        );

        state.expire_distinct_trigger_modes();
        assert!(state.distinct_trigger_modes_used(source_a, "ab:1").is_empty());
        let expired_json = serde_json::to_string(&state).expect("serialize expired state");
        assert!(!expired_json.contains("distinct_trigger_modes_this_turn"));
    }
}
