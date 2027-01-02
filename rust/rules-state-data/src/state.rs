//! Extracted pure data types from `rules-runtime/src/game/state.rs`.

pub mod card_store;
pub mod object_forms;
pub mod play_permissions;

pub use np_game_state::core::{
    AbilityId, AbilityResolutionEntry, AcquiredControlTurnCount, AttachmentEffect,
    AttachmentTarget, BestowForm, COMMANDER_DECK_SIZE, CardId, CommanderDesignationId,
    DistinctTriggerModeEntry, EmblemObject, FixtureCard, FixturePlayer, GameFormat, GameResult,
    HiddenInformationMode, ManaPool, ModeId, ObjectId, ObjectKind, ObjectRef, PhysicalCardId,
    PlayerSetup, SeatId, StackId, StateError, StockImportOrigin, TraceLevel,
    VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION, Zone, commander_review, enabled, is_enabled,
    is_false, is_standard_seat_limit, is_zero_u8, standard_seat_limit, validate_emblems,
    zone_is_indexed, zone_is_public};
pub use np_game_state::exile_links::{ChampionPairKey, ExileLink, ExileLinkLifetime};
pub use np_game_state::goad::{GoadDesignation, GoadExpiry};
pub use np_game_state::legacy;
pub use np_game_state::legacy_stack;
pub use np_game_state::library::{self, HandKnowledge, LibraryKnowledge};
pub use np_game_state::library_disclosure::{self, LibraryTopDisclosure};
pub use np_game_state::links::ObjectLki;
pub use np_game_state::mana::{
    ManaClearBoundary, ManaConversionLot, ManaRetention, ManaSourceLot, ReversibleManaStamp,
    SpentManaPortion};
pub use np_game_state::object_forms::{
    CopiedTokenForm, FaceDownForm, FaceDownMetadata, FaceState, RoomDoor, RoomDoorTransition,
    SharedTypeDoors, SyntheticTokenForm};
pub use np_game_state::objects::LibraryPosition;
pub use np_game_state::player_counters::{PlayerCounterName, PlayerCounterTransition};
pub use np_game_state::preparation::{self, PreparedStatus};
pub use np_game_state::private_domains::{PreparedLibraryParcel, PrivateDomain, PrivateZoneScope};
pub use np_game_state::registration::{
    self, MatchRegistration, OpeningCard, OrderedSeatSetup, RegisteredCopy, RegisteredSeatSetup};
pub use np_game_state::rng::{self, RngState, StockOpeningProof};
pub use np_game_state::rule_modes::{
    ControlHistoryMode, CounterTimestampSemantics, LibraryKnowledgeMode,
    PermanentEntryIdentityMode, StateRuleModes};
pub use np_game_state::upkeep_clock::{UpkeepBoundary, UpkeepStamp};
pub use np_game_types::object::SiegeMode;
pub use self::card_store::CardStore;
pub use self::play_permissions::{
    ConsumedPlayPermission, ExileDesignation, ExileDesignationKind, GraveyardCastDesignation,
    GraveyardCastKind, LibraryTopLifePlayGrant, NextUncounterableGrant, Permission,
    PermittedPlayPrice, PlayPermissionDuration, PlayPermissionId, PlayPermissions,
    ResolutionFreeCast, ResolutionGraveyardCast, ResolvedNextSpellCostGrant,
    TemporaryCastTimingGrant, TurnCastReceipt};

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{
    artifacts::{CardType, Catalog},
    combat::CombatState,
    effects::spell_names::SpellNameLedger,
    events::EventState,
    layers::{PermanentStatuses, SoulbondPair, TimedModifier},
    rules_profile::{RulesEdition, RulesProfile, SemanticPolicy},
    scheduler::SchedulerState};

/// Untap-step prohibition tied to continuous tapping or continuous control
/// of this source incarnation since resolution (CR 611.2a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSourceLock {
    /// Absent for the original continuously tapped lock.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub controller: Option<SeatId>,
    pub source: ObjectRef,
    pub snapshot: super::layers::SourceContinuitySnapshot}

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
    pub acquired_control_turn_count: Option<AcquiredControlTurnCount>,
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
    pub counter_timestamps: BTreeMap<String, u64>,
    pub face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face_down_form: Option<FaceDownForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub turn_face_up_cost: Option<super::artifacts::ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub manifest_arrival: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "FaceState::is_default")]
    pub face_state: FaceState,
    #[serde(default, skip_serializing_if = "is_false")]
    pub flipped: bool,
    /// Death event that set this battlefield incarnation's entry type.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enchantment_return: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub transformed_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub saga_final_chapter: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copied_token_form: Option<CopiedTokenForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub synthetic_token_form: Option<SyntheticTokenForm>,
    pub phased_out: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub goad_designations: Vec<GoadDesignation>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub suspected: bool,
    #[serde(default, skip_serializing_if = "PermanentStatuses::is_empty")]
    pub permanent_statuses: PermanentStatuses,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub world_supertype_timestamp: Option<u64>,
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
    pub bestow_form: Option<BestowForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_effect: Option<AttachmentEffect>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_activation_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_exerted_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub activation_uses: BTreeMap<super::artifacts::AbilityId, u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_color: Option<super::artifacts::ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_creature_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_opponent: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_siege_mode: Option<SiegeMode>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stack_play_permission: Option<ConsumedPlayPermission>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub registered_copy: Option<RegisteredCopy>,
    pub attachments: BTreeSet<ObjectRef>,
    pub has_left_battlefield: bool,
    #[serde(default, skip_serializing_if = "preparation::PreparedStatus::is_empty")]
    pub prepared: preparation::PreparedStatus,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub prototyped: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub merged_cards: Vec<CardId>,
    #[serde(default)]
    pub mutation_count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub legacy_identity: Option<legacy::LegacyObjectIdentity>}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Player {
    pub id: SeatId,
    pub label: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub imported_deck_name: Option<String>,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub player_counters: BTreeMap<PlayerCounterName, u32>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub counter_timestamps: BTreeMap<PlayerCounterName, u64>,
    pub in_game: bool,
    pub mana: ManaPool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub mana_lots: Vec<ManaSourceLot>,
    pub turns_begun: u64,
    pub last_turn_started_at: u64,
    #[serde(default, skip_serializing_if = "is_false")]
    pub hexproof_until_end_of_turn: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub lands_prohibited_next_untap: bool,
    /// Controllers barred from attacking this player and their planeswalkers
    /// until this player's next actual turn.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub attack_truces: BTreeSet<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub upkeep_boundary: Option<UpkeepBoundary>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub imported_last_upkeep: Option<u64>,
    pub land_plays_remaining: u32,
    pub max_hand_size: usize,
    pub mulligans_taken: u32,
    pub kept_hand: bool,
    pub attempted_empty_draw: bool,
    pub commander_casts: BTreeMap<CommanderDesignationId, u32>,
    pub commander_damage: BTreeMap<CommanderDesignationId, u32>,
    pub zones: BTreeMap<Zone, Vec<ObjectId>>,
    pub attachments: BTreeSet<ObjectRef>,
    pub shuffle_count: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ring_state: Option<crate::effects::tempt::RingState>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub citys_blessing: bool,
    /// CR 702.179: Player's speed designation (`1..=4`), or `None` if no speed.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speed: Option<u8>,
    /// CR 702.179c: Whether this player's speed has already increased this turn.
    #[serde(default)]
    pub speed_increased_this_turn: bool}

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
    pub setup_profile: super::artifacts::RulesSetupProfile}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct State {
    pub game_id: String,
    pub first_player: SeatId,
    pub config: GameConfig,
    pub players: Vec<Player>,
    pub cards: card_store::CardStore,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub library_knowledge: BTreeMap<ObjectId, library::LibraryKnowledge>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub hand_knowledge: BTreeMap<ObjectId, library::HandKnowledge>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub library_top_disclosures: BTreeMap<SeatId, library_disclosure::LibraryTopDisclosure>,
    #[serde(
        default,
        skip_serializing_if = "play_permissions::PlayPermissions::is_default"
    )]
    pub play_permissions: play_permissions::PlayPermissions,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub exile_links: Vec<ExileLink>,
    #[serde(
        default,
        deserialize_with = "object_forms::deserialize_soulbond_pairs",
        skip_serializing_if = "Option::is_none"
    )]
    pub soulbond_pairs: Option<Vec<SoulbondPair>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spell_name_ledger: Option<SpellNameLedger>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_land_play_grant: Option<super::events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub registration: Option<registration::MatchRegistration>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub tombstones: BTreeMap<ObjectId, ObjectLki>,
    pub revision: u64,
    pub timestamp: u64,
    pub next_object: u64,
    pub next_physical: u64,
    pub result: Option<GameResult>,
    pub rng: rng::RngState,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub isolated_import_aliases: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stock_import_origin: Option<StockImportOrigin>,
    #[serde(default, skip_serializing_if = "designations_is_empty")]
    pub designations: super::effects::designations::DesignationState,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dungeon_state: Option<super::effects::dungeon::DungeonState>,
    pub scheduler: SchedulerState,
    pub events: EventState,
    pub combat: CombatState,
    pub continuous_effects: Vec<TimedModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub control_effects: Vec<super::effects::ControlEffect>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub detain_designations: Vec<crate::effects::goad::DetainDesignation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub forced_attack_targets: Vec<crate::effects::tokens::encore::ForcedAttackTarget>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub emblems: Vec<EmblemObject>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub regeneration_prohibited: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub death_exile_marks: Vec<super::events::DeathExileMark>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub earthbend_return_marks: Vec<crate::effects::earthbend::EarthbendReturnMark>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub damage_pairs_this_turn: Vec<(ObjectRef, ObjectRef)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ability_resolutions_this_turn: Vec<AbilityResolutionEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub distinct_trigger_modes_this_turn: Vec<DistinctTriggerModeEntry>}

pub fn designations_is_empty(designations: &super::effects::designations::DesignationState) -> bool {
    designations.monarch.is_none() && designations.day_night.is_none()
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
            setup_profile: super::artifacts::RulesSetupProfile::Auto}
    }
}

impl Card {
    /// Sentinel value stored in `Card.activation_uses` for an `ExhaustOnce` ability
    /// that has been activated on this permanent incarnation (CR 702.177).
    pub const PACKED_EXHAUST_USED: u64 = u64::MAX;

    pub fn reference(&self) -> ObjectRef {
        ObjectRef {
            id: self.id,
            incarnation: self.incarnation,
        }
    }
}

impl From<&Card> for ObjectLki {
    fn from(card: &Card) -> Self {
        Self {
            reference: card.reference(),
            physical: card.physical,
            definition: card.definition.clone(),
            kind: card.kind,
            owner: card.owner,
            controller: card.controller,
            zone: card.zone,
            timestamp: card.timestamp,
            commander: card.commander,
            counters: card.counters.clone(),
            tapped: card.tapped,
            face_down: card.face_down,
            copied_token_form: card.copied_token_form.clone(),
            synthetic_token_form: card.synthetic_token_form.clone(),
            phased_out: card.phased_out,
        }
    }
}

pub fn canonical_counter_name(name: &str) -> String {
    let normalized = name
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let stem = normalized
        .strip_suffix(" counters")
        .or_else(|| normalized.strip_suffix(" counter"))
        .filter(|prefix| !prefix.is_empty())
        .unwrap_or(&normalized);
    match stem {
        "first_strike" | "first-strike" => "first strike".to_owned(),
        "double_strike" | "double-strike" => "double strike".to_owned(),
        "plus_one_plus_one" => "+1/+1".to_owned(),
        "minus_one_minus_one" => "-1/-1".to_owned(),
        _ => stem.to_owned(),
    }
}

fn validated_counter_name(name: &str) -> Result<String, StateError> {
    if name.chars().any(char::is_control) {
        return Err(StateError::InvalidMutation(
            "counter name contains control characters",
        ));
    }
    let canonical = canonical_counter_name(name);
    if canonical.is_empty() {
        return Err(StateError::InvalidMutation("counter name is empty"));
    }
    Ok(canonical)
}

impl State {
    pub fn rules_profile(&self) -> &RulesProfile {
        &self.config.rules_profile
    }

    pub fn game_id(&self) -> &str {
        &self.game_id
    }

    pub fn config(&self) -> &GameConfig {
        &self.config
    }

    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub fn turn_sequence(&self) -> u64 {
        self.scheduler.turn.number
    }

    pub fn active_player(&self) -> SeatId {
        self.scheduler.turn.active
    }

    pub fn result(&self) -> Option<GameResult> {
        self.result
    }

    pub fn player(&self, seat: SeatId) -> Result<&Player, StateError> {
        self.players
            .get(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }

    pub fn card(&self, id: ObjectId) -> Option<&Card> {
        self.cards.get(&id)
    }

    pub fn cards(&self) -> impl Iterator<Item = &Card> + '_ {
        self.cards.values()
    }

    pub fn object(&self, reference: ObjectRef) -> Result<&Card, StateError> {
        let card = self
            .card(reference.id)
            .ok_or(StateError::UnknownObject(reference.id))?;
        if card.incarnation != reference.incarnation {
            return Err(StateError::StaleObject(reference));
        }
        Ok(card)
    }

    pub fn require_battlefield_object(&self, reference: ObjectRef) -> Result<&Card, StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield {
            return Err(StateError::WrongZone(card.zone));
        }
        Ok(card)
    }

    pub fn objects_in(&self, seat: SeatId, zone: Zone) -> &[ObjectId] {
        self.player(seat)
            .ok()
            .and_then(|player| player.zones.get(&zone))
            .map_or(&[], Vec::as_slice)
    }

    pub fn battlefield(&self) -> impl Iterator<Item = &Card> + '_ {
        self.players.iter().flat_map(|player| {
            self.objects_in(player.id, Zone::Battlefield)
                .iter()
                .filter_map(|id| self.card(*id))
        })
    }

    pub fn commander_definition(&self, designation: CommanderDesignationId) -> Option<&str> {
        self.cards()
            .find(|card| card.commander == Some(designation))
            .map(|card| card.definition.as_str())
    }

    pub fn registration_id(&self, seat: SeatId) -> Option<&str> {
        self.registration
            .as_ref()?
            .seats
            .get(usize::from(seat.0))
            .map(String::as_str)
    }

    pub fn registered_copy(&self, object: ObjectRef) -> Result<Option<RegisteredCopy>, StateError> {
        Ok(self.object(object)?.registered_copy)
    }

    pub fn rng_position(&self, stream: Option<&str>) -> u64 {
        self.rng.position(stream)
    }

    pub fn counter_count(&self, object: ObjectRef, name: &str) -> Result<u32, StateError> {
        let canonical = validated_counter_name(name)?;
        Ok(self
            .object(object)?
            .counters
            .get(&canonical)
            .copied()
            .unwrap_or(0))
    }

    pub fn counter_kind_count(
        &self,
        object: ObjectRef,
        counter: super::artifacts::CounterKind,
    ) -> Result<u32, StateError> {
        Ok(self
            .object(object)?
            .counters
            .get(counter.name())
            .copied()
            .unwrap_or(0))
    }

    pub fn chosen_color(&self, occurrence: ObjectRef) -> Option<super::artifacts::ManaColor> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_color).flatten()
    }

    pub fn chosen_creature_type(&self, occurrence: ObjectRef) -> Option<&str> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down)
            .then_some(card.chosen_creature_type.as_deref())
            .flatten()
    }

    pub fn chosen_player(&self, occurrence: ObjectRef) -> Option<SeatId> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_player).flatten()
    }

    pub fn chosen_opponent(&self, occurrence: ObjectRef) -> Option<SeatId> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_opponent).flatten()
    }

    pub fn chosen_siege_mode(&self, occurrence: ObjectRef) -> Option<SiegeMode> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down)
            .then_some(card.chosen_siege_mode)
            .flatten()
    }

    pub fn copied_token_form(&self, occurrence: ObjectRef) -> Option<&CopiedTokenForm> {
        self.object(occurrence).ok()?.copied_token_form.as_ref()
    }

    pub fn face_down_form(&self, occurrence: ObjectRef) -> Option<FaceDownForm> {
        let card = self.object(occurrence).ok()?;
        (card.face_down
            && (card.zone == Zone::Battlefield
                || card.zone == Zone::Stack
                    && card.face_down_form == Some(FaceDownForm::Disguise)))
            .then_some(card.face_down_form.unwrap_or(FaceDownForm::Manifest))
    }

    pub fn turn_face_up_cost(&self, occurrence: ObjectRef) -> Option<super::artifacts::ManaCost> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && card.zone == Zone::Battlefield)
            .then_some(card.turn_face_up_cost)
            .flatten()
    }
}
