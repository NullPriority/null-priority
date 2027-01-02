#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub)]
//!
//! Authoritative game-state helper methods and extension traits extracted from
//! `rules-runtime/src/game/state.rs` and `state/`.

#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
use crate::ext_prelude::*;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub use host::{MatchContext, SourceTransition, StateHost, TransactionJournal};

#[cfg(feature = "native-game")]
pub use self::legacy_stack::LegacyPriorityAuthorityExt;

#[cfg(feature = "native-game")]
pub use np_game_state::core::{
    AbilityResolutionEntry, AcquiredControlTurnCount, BestowForm, COMMANDER_DECK_SIZE,
    DistinctTriggerModeEntry, EmblemObject, FixtureCard, FixturePlayer,
    GameFormat, GameResult, HiddenInformationMode, ManaPool, PlayerSetup, StockImportOrigin,
    TraceLevel, VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION, commander_review, enabled, is_enabled,
    is_false, is_standard_seat_limit, is_zero_u8, standard_seat_limit, validate_emblems,
    zone_is_indexed, zone_is_public,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::state::{UntapSourceLock, Card, Player, GameConfig, State};

#[cfg(feature = "native-game")]
pub mod archive;
#[cfg(feature = "native-game")]
mod card_store;
#[cfg(feature = "native-game")]
mod counters;
#[cfg(feature = "native-game")]
mod entry_designation;
#[cfg(feature = "native-game")]
mod exile_links;
#[cfg(feature = "native-game")]
mod goad;
#[cfg(feature = "native-game")]
pub mod legacy;
#[cfg(feature = "native-game")]
pub mod legacy_stack;
#[cfg(feature = "native-game")]
mod library;
#[cfg(feature = "native-game")]
mod library_disclosure;
#[cfg(feature = "native-game")]
mod links;
#[cfg(feature = "native-game")]
mod mana;
#[cfg(feature = "native-game")]
mod object_forms;
#[cfg(feature = "native-game")]
mod objects;
#[cfg(feature = "native-game")]
mod play_permissions;
#[cfg(feature = "native-game")]
mod preparation;
#[cfg(feature = "native-game")]
mod player_counters;
#[cfg(feature = "native-game")]
mod private_domains;
#[cfg(feature = "native-game")]
mod registration;
#[cfg(feature = "native-game")]
mod transaction;
#[cfg(feature = "native-game")]
mod upkeep_clock;

#[cfg(feature = "native-game")]
pub use entry_designation::SiegeMode;
#[cfg(feature = "native-game")]
pub use exile_links::{ChampionPairKey, ExileLink, ExileLinkLifetime};
#[cfg(feature = "native-game")]
pub use goad::{GoadDesignation, GoadExpiry};
#[cfg(feature = "native-game")]
pub use links::ObjectLki;
#[cfg(feature = "native-game")]
pub use mana::{
    ManaClearBoundary, ManaConversionLot, ManaRetention, ManaSourceLot, ReversibleManaStamp, SpentManaPortion,
};
#[cfg(feature = "native-game")]
pub use object_forms::{
    CopiedTokenForm, FaceDownForm, FaceState, RoomDoor, RoomDoorTransition, SharedTypeDoors,
    SyntheticTokenForm,
};
#[cfg(feature = "native-game")]
pub use objects::{LibraryPosition, ZoneArrival, ZoneMoveAuthority};
#[cfg(feature = "native-game")]
pub use play_permissions::PreparedPlayPermission;
#[cfg(feature = "native-game")]
pub use play_permissions::ConsumedPlayPermission;
#[cfg(feature = "native-game")]
pub use play_permissions::ExileDesignationKind;
#[cfg(feature = "native-game")]
pub use play_permissions::{
    PermittedPlayPrice, PlayPermissionDuration, PlayPermissionId, PlayPermissionView,
};
#[cfg(feature = "native-game")]
pub use player_counters::{PlayerCounterName, PlayerCounterTransition};
#[cfg(feature = "native-game")]
pub use private_domains::{PrivateDomain, PrivateZoneScope};
#[cfg(feature = "native-game")]
pub use registration::{
    OrderedMatchSetup, OrderedSeatSetup, RegisteredCopy, RegisteredMatchSetup, RegisteredSeatSetup,
    resolve_ordered_setup,
};
#[cfg(feature = "native-game")]
pub use np_game_state::rule_modes::{
    ControlHistoryMode, CounterTimestampSemantics, LibraryKnowledgeMode,
    PermanentEntryIdentityMode, StateRuleModes,
};
#[cfg(feature = "native-game")]
pub use upkeep_clock::{UpkeepBoundary, UpkeepStamp};
#[cfg(feature = "native-game")]
mod rng;
#[cfg(feature = "native-game")]
pub use rng::StockOpeningProof;
#[cfg(all(test, feature = "native-game"))]
#[cfg(all(test, feature = "native-game"))]
mod tests;

#[cfg(feature = "native-game")]
use std::collections::{BTreeMap, BTreeSet};

#[cfg(feature = "native-game")]
use serde::{Deserialize, Serialize};

#[cfg(feature = "native-game")]
use np_rules_state_data::{
    artifacts::{CardId, CardType, Catalog},
    combat::CombatState,
    effects::spell_names::SpellNameLedger,
    events::EventState,
    layers::{PermanentStatuses, SoulbondPair, TimedModifier},
    rules_profile::{RulesEdition, RulesProfile, SemanticPolicy},
    scheduler::SchedulerState,
};

#[cfg(feature = "native-game")]
pub use np_game_types::identity::{CommanderDesignationId, ObjectId, ObjectRef, PhysicalCardId, SeatId, StackId};
#[cfg(feature = "native-game")]
pub use np_game_types::object::{AttachmentEffect, AttachmentTarget, ObjectKind, Zone};

#[cfg(feature = "native-game")]
pub use self::counters::{StateCountersExt, StateCountersExt2};
#[cfg(feature = "native-game")]
pub use self::entry_designation::StateEntryDesignationExt;
#[cfg(feature = "native-game")]
pub use self::exile_links::StateExileLinksExt;
#[cfg(feature = "native-game")]
pub use self::goad::StateGoadExt;
#[cfg(feature = "native-game")]
pub use self::legacy::{CardLegacyExt, StateLegacyExt};
#[cfg(feature = "native-game")]
pub use self::library::StateLibraryExt;
#[cfg(feature = "native-game")]
pub use self::library_disclosure::StateLibraryDisclosureExt;
#[cfg(feature = "native-game")]
pub use self::links::StateLinksExt;
#[cfg(feature = "native-game")]
pub use self::mana::StateManaExt;
#[cfg(feature = "native-game")]
pub use self::object_forms::StateObjectFormsExt;
#[cfg(feature = "native-game")]
pub use self::objects::{CardObjectsExt, StateObjectsExt};
#[cfg(feature = "native-game")]
pub use self::play_permissions::{
    ConsumedPlayPermissionExt, ExileDesignationKindExt, GraveyardCastKindExt,
    PlayPermissionDurationExt, TemporaryCastTimingGrantExt,
};
#[cfg(feature = "native-game")]
pub use self::play_permissions::StatePlayPermissionsExt;
#[cfg(feature = "native-game")]
pub use self::player_counters::{PlayerCountersExt, StatePlayerCountersExt};
#[cfg(feature = "native-game")]
pub use self::preparation::StatePreparationExt;
#[cfg(feature = "native-game")]
pub use self::private_domains::StatePrivateDomainsExt;
#[cfg(feature = "native-game")]
pub use self::registration::{GameConfigRegistrationExt, StateRegistrationExt};
#[cfg(feature = "native-game")]
pub use self::rng::StateRngExt;
#[cfg(feature = "native-game")]
pub use self::transaction::StateTransactionExt;
#[cfg(feature = "native-game")]
pub use self::upkeep_clock::{PlayerUpkeepClockExt, StateUpkeepClockExt};
#[cfg(feature = "native-game")]
pub use self::exile_links::StateExileLinksPureExt;
#[cfg(feature = "native-game")]
pub use self::goad::StateGoadPureExt;
#[cfg(feature = "native-game")]
pub use self::library::StateLibraryPureExt;
#[cfg(feature = "native-game")]
pub use self::library_disclosure::StateLibraryDisclosurePureExt;
#[cfg(feature = "native-game")]
pub use self::links::StateLinksPureExt;
#[cfg(feature = "native-game")]
pub use self::mana::StateManaPureExt;
#[cfg(feature = "native-game")]
pub use self::object_forms::StateObjectFormsPureExt;
#[cfg(feature = "native-game")]
pub use self::objects::StateObjectsPureExt;
#[cfg(feature = "native-game")]
pub use self::play_permissions::StatePlayPermissionsPureExt;
#[cfg(feature = "native-game")]
pub use self::registration::StateRegistrationPureExt;

#[cfg(feature = "native-game")]
pub trait CardExt: Sized {
    fn goad_designations(&self) -> &[GoadDesignation];
    fn is_suspected(&self) -> bool;
    fn set_suspected(&mut self, value: bool);
    fn is_prepared(&self) -> bool;
    fn permanent_statuses(&self) -> PermanentStatuses;
    fn world_supertype_timestamp(&self) -> Option<u64>;
    fn face_state(&self) -> FaceState;
    fn transformed_timestamp(&self) -> Option<u64>;
    fn saga_final_chapter(&self) -> Option<u32>;
    fn acquired_control_turn_count(&self) -> Option<AcquiredControlTurnCount>;
    fn commander_zone_choice_occurrence(&self) -> Option<ObjectRef>;
    fn index_seat(&self) -> SeatId;
    fn is_bestowed(&self) -> bool;
    fn bestow_reverted_on_stack(&self) -> bool;
    fn clear_attachment(&mut self);
}

#[cfg(feature = "native-game")]
impl CardExt for Card {
    fn goad_designations(&self) -> &[GoadDesignation] {
        &self.goad_designations
    }
    fn is_suspected(&self) -> bool {
        self.suspected
    }
    fn set_suspected(&mut self, value: bool) {
        self.suspected = value;
    }
    fn is_prepared(&self) -> bool {
        !self.prepared.is_empty()
    }
    fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }
    fn world_supertype_timestamp(&self) -> Option<u64> {
        self.world_supertype_timestamp
    }
    fn face_state(&self) -> FaceState {
        if self.flipped {
            FaceState::Back
        } else {
            self.face_state
        }
    }
    fn transformed_timestamp(&self) -> Option<u64> {
        self.transformed_timestamp
    }
    fn saga_final_chapter(&self) -> Option<u32> {
        self.saga_final_chapter
    }
    fn acquired_control_turn_count(&self) -> Option<AcquiredControlTurnCount> {
        self.acquired_control_turn_count
    }
    fn commander_zone_choice_occurrence(&self) -> Option<ObjectRef> {
        (self.commander.is_some()
            && !self.commander_zone_pending
            && matches!(self.zone, Zone::Graveyard | Zone::Exile))
        .then(|| self.reference())
    }
    fn index_seat(&self) -> SeatId {
        if self.zone == Zone::Battlefield {
            self.controller
        } else {
            self.owner
        }
    }
    fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(BestowForm::Bestowed)
    }
    fn bestow_reverted_on_stack(&self) -> bool {
        self.bestow_form == Some(BestowForm::RevertedOnStack)
    }
    fn clear_attachment(&mut self) {
        self.bestow_form = None;
        self.attached_to = None;
        self.attachment_timestamp = None;
        self.attachment_effect = None;
    }
}

#[cfg(feature = "native-game")]
pub trait PlayerExt: Sized {
    fn attachments(&self) -> &BTreeSet<ObjectRef>;
    fn has_citys_blessing(&self) -> bool;
    fn set_citys_blessing(&mut self, value: bool);
    fn start_your_engines_speed(&mut self) -> bool;
    fn increase_speed_if_eligible(&mut self) -> bool;
    fn reset_speed_turn_flag(&mut self);
    fn clear_mana_state(&mut self);
    fn new(id: SeatId, label: String, life: i32, max_hand_size: usize) -> Self;
}

#[cfg(feature = "native-game")]
impl PlayerExt for Player {
    fn attachments(&self) -> &BTreeSet<ObjectRef> {
        &self.attachments
    }
    fn has_citys_blessing(&self) -> bool {
        self.citys_blessing
    }
    fn set_citys_blessing(&mut self, value: bool) {
        self.citys_blessing = value;
    }
    fn start_your_engines_speed(&mut self) -> bool {
        if self.speed.is_none() {
            self.speed = Some(1);
            true
        } else {
            false
        }
    }
    fn increase_speed_if_eligible(&mut self) -> bool {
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
    fn reset_speed_turn_flag(&mut self) {
        self.speed_increased_this_turn = false;
    }
    fn clear_mana_state(&mut self) {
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

#[cfg(feature = "native-game")]
pub trait GameConfigExt: Sized {
    fn select_catalog_rules(&mut self, catalog: &Catalog) -> Result<(), StateError>;
    fn effective_free_mulligans(&self, player_count: usize) -> u32;
    fn effective_first_player_draws(&self, player_count: usize) -> bool;
    fn check(&self) -> Result<(), StateError>;
}

#[cfg(feature = "native-game")]
impl GameConfigExt for GameConfig {
    fn select_catalog_rules(&mut self, catalog: &Catalog) -> Result<(), StateError> {
        let expected = RulesProfile::for_catalog_schema(catalog.schema_version());
        if self.rules_profile != RulesProfile::default() && self.rules_profile != expected {
            return Err(StateError::Unsupported("rules profile does not match the verified Catalog"));
        }
        self.rules_profile = expected;
        Ok(())
    }
    fn effective_free_mulligans(&self, player_count: usize) -> u32 {
        self.free_mulligans.unwrap_or(u32::from(player_count >= 3))
    }
    fn effective_first_player_draws(&self, player_count: usize) -> bool {
        player_count >= 3 || self.first_player_draws_on_turn_one.unwrap_or(false)
    }
    fn check(&self) -> Result<(), StateError> {
        if self.format == GameFormat::Traditional {
            return Err(StateError::Unsupported("this game format has no native setup and turn contract"));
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

#[cfg(feature = "native-game")]
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckSetup {
    pub game_id: String,
    pub players: Vec<PlayerSetup>,
    pub seed: u64,
    pub first_player: SeatId,
    pub config: GameConfig,
}

#[cfg(feature = "native-game")]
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

#[cfg(feature = "native-game")]
pub use np_game_types::error::StateError;

#[cfg(feature = "native-game")]
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    version: u32,
    catalog_fingerprint: String,
    state: State,
}

/// Trusted position metadata for preserving native snapshot lineage.
#[cfg(feature = "native-game")]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SnapshotTimeline {
    pub revision: u64,
    pub turn: np_rules_state_data::scheduler::TurnState,
    pub event: np_rules_state_data::events::EventId,
    pub decision_id: Option<np_rules_state_data::wire::DecisionId>,
    pub decision_owner: Option<SeatId>,
    pub decision_kind: Option<np_rules_state_data::wire::DecisionKind>,
    pub result: Option<GameResult>,
}

#[cfg(feature = "native-game")]
impl Snapshot {
    pub fn timeline_anchor(&self, host: &impl StateHost) -> SnapshotTimeline {
        let state = &self.state;
        SnapshotTimeline {
            revision: state.revision(),
            turn: state.scheduler.turn.clone(),
            event: host::event_tail(state),
            decision_id: state.scheduler.pending.as_ref().map(|pending| pending.id),
            decision_owner: host.decision_owner(state),
            decision_kind: host.decision_kind(state),
            result: state.result(),
        }
    }

    pub fn state(&self) -> &State {
        &self.state
    }

    pub fn restore(self, host: &impl StateHost, catalog: &Catalog) -> Result<State, StateError> {
        if self.version == VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION
            || self.state.stock_import_origin.is_some()
            || self.state.rng.has_stock_opening()
        {
            return Err(StateError::Unsupported("historical snapshot needs its verified stock anchor"));
        }
        let expected = RulesProfile::for_catalog_schema(catalog.schema_version());
        self.restore_for_profile(host, catalog, &expected)
    }

    /// Reopen only against the actual game admitted from the verified
    /// stock checkpoint. An incoming profile cannot act as its own anchor.
    pub fn restore_with_stock_anchor(self, host: &impl StateHost, catalog: &Catalog, anchor: &State) -> Result<State, StateError> {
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
                return Err(StateError::InvalidSnapshot("historical opening snapshot differs from its stock anchor"));
            }
            let state = self.restore_for_profile(host, catalog, anchor.rules_profile())?;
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
            return Err(StateError::InvalidSnapshot("historical snapshot differs from its stock anchor"));
        }
        self.restore_for_profile(host, catalog, anchor.rules_profile())
    }

    fn restore_for_profile(mut self, host: &impl StateHost, catalog: &Catalog, expected: &RulesProfile) -> Result<State, StateError> {
        let profile = &self.state.config.rules_profile;
        if self.version != self.state.native_snapshot_version() || profile != expected {
            return Err(StateError::Unsupported("native snapshot version"));
        }
        if self.catalog_fingerprint != catalog.fingerprint() {
            return Err(StateError::InvalidSnapshot("catalog fingerprint mismatch"));
        }
        if host::has_event_time(&self.state) != (catalog.schema_version() >= 6) {
            return Err(StateError::InvalidSnapshot("event-time authority differs from the snapshot catalog contract"));
        }
        host.normalize_legacy_departures(&mut self.state)
            .map_err(|_| {
                StateError::InvalidSnapshot("invalid historical event departure history")
            })?;
        self.state.validate(host, catalog)?;
        host.validate_player_speed_designations(&self.state, catalog)?;
        Ok(self.state)
    }
}

#[cfg(feature = "native-game")]
pub trait StatePureExt: Sized {
    fn empty(game_id: String, seed: u64, first_player: SeatId, config: GameConfig, labels: impl IntoIterator<Item = (String, i32)>) -> Result<Self, StateError>;
    fn monarch(&self) -> Option<SeatId>;
    fn is_night(&self) -> bool;
    fn designations_mut(&mut self) -> &mut np_rules_state_data::effects::designations::DesignationState;
    fn create_emblem(
        &mut self,
        controller: SeatId,
        emblem_id: CardId,
        ability_ids: Vec<np_rules_state_data::artifacts::AbilityId>,
        source: Option<ObjectRef>,
    ) -> Result<ObjectId, StateError>;
    fn validate_emblems(&self) -> Result<(), StateError>;
    fn take_ring_state(&mut self, seat: SeatId) -> np_rules_state_data::effects::tempt::RingState;
    fn set_ring_state(&mut self, seat: SeatId, ring: np_rules_state_data::effects::tempt::RingState);
    fn initiative(&self) -> Option<SeatId>;
    fn dungeon_journey(&self, seat: SeatId) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney>;
    fn take_dungeon_state(&mut self) -> np_rules_state_data::effects::dungeon::DungeonState;
    fn set_dungeon_state(&mut self, dungeon: np_rules_state_data::effects::dungeon::DungeonState);
    fn has_citys_blessing(&self, seat: SeatId) -> bool;
    fn grant_citys_blessing(&mut self, seat: SeatId) -> Result<bool, StateError>;
    fn detain_designations(&self) -> &[np_rules_state_data::effects::goad::DetainDesignation];
    fn forced_attack_player(&self, attacker: ObjectRef, turn: u64) -> Option<SeatId>;
    fn grant_additional_land_play(&mut self, actor: SeatId, cause: np_rules_state_data::events::EventId) -> Result<(), StateError>;
    fn native_snapshot_version(&self) -> u32;
    fn soulbond_pairs(&self) -> &[SoulbondPair];
    fn spell_name_ledger(&self) -> Option<&SpellNameLedger>;
    fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger>;
    fn starting_player(&self) -> SeatId;
    fn expire_player_hexproof(&mut self);
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
    fn require_live_seat(&self, seat: SeatId, reason: &'static str) -> Result<&Player, StateError>;
    fn require_live_seat_mut(&mut self, seat: SeatId, reason: &'static str) -> Result<&mut Player, StateError>;
    fn records_acquisition_timestamps(&self) -> bool;
    fn advance_revision(&mut self) -> Result<u64, StateError>;
    fn timestamp(&self) -> u64;
    fn next_timestamp(&mut self) -> Result<u64, StateError>;
    fn scheduler(&self) -> &SchedulerState;
    fn combat(&self) -> &CombatState;
    fn set_result(&mut self, value: GameResult);
    fn departed_life(&self, seat: SeatId) -> Option<i32>;
    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError>;
    fn controlled_since_own_turn_start(&self, card: &Card) -> Result<bool, StateError>;
    fn begin_player_turn(&mut self, seat: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn clear_mana(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn add_mana(&mut self, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, StateError>;
    fn spend_land_play(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn commander_damage(&mut self, seat: SeatId, commander: CommanderDesignationId, amount: u32) -> Result<(), StateError>;
    fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef);
    fn expire_damage_pairs(&mut self);
    fn record_ability_resolution(&mut self, source: ObjectRef, ability: &str) -> u32;
    fn ability_resolution_count(&self, source: ObjectRef, ability: &str) -> u32;
    fn expire_ability_resolutions(&mut self);
    fn record_distinct_trigger_mode(&mut self, source: ObjectRef, ability: &str, mode: np_rules_state_data::artifacts::cost::ModeId);
    fn distinct_trigger_modes_used(&self, source: ObjectRef, ability: &str) -> std::collections::BTreeSet<np_rules_state_data::artifacts::cost::ModeId>;
    fn expire_distinct_trigger_modes(&mut self);
    fn record_commander_cast(&mut self, seat: SeatId, commander: CommanderDesignationId) -> Result<(), StateError>;
}

#[cfg(feature = "native-game")]
pub trait StateExt: StatePureExt {
    fn new(host: &impl StateHost, catalog: &Catalog, setup: DeckSetup) -> Result<Self, StateError>;
    fn from_fixture(host: &impl StateHost, catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError>;
    fn validate_designations(&self, host: &impl StateHost) -> Result<(), StateError>;
    fn validate_dungeon_state(&self, host: &impl StateHost) -> Result<(), StateError>;
    fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot;
    fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot;
    fn eliminate_many(&mut self, host: &impl StateHost, seats: &[SeatId]) -> Result<Vec<(ObjectRef, ObjectRef)>, StateError>;
    fn set_mana(&mut self, host: &impl StateHost, seat: SeatId, mana: ManaPool) -> Result<(), StateError>;
}

#[cfg(feature = "native-game")]
impl StatePureExt for State {
    fn empty(game_id: String, seed: u64, first_player: SeatId, config: GameConfig, labels: impl IntoIterator<Item = (String, i32)>) -> Result<Self, StateError> {
        config.check()?;
        if game_id.trim().is_empty() {
            return Err(StateError::InvalidSetup("game id is required"));
        }
        let labels: Vec<_> = labels.into_iter().collect();
        if !(2..=6).contains(&labels.len())
            || labels.len() > config.max_players
            || usize::from(first_player.0) >= labels.len()
        {
            return Err(StateError::InvalidSetup("invalid seat order or starting player"));
        }
        if config.format == GameFormat::Commander {
            config.setup_profile.resolve(labels.len()).map_err(|_| {
                StateError::InvalidSetup("Commander profile differs from the original seating")
            })?;
        } else if !config.setup_profile.is_auto() {
            return Err(StateError::InvalidSetup("Commander setup profile cannot select another rules format"));
        }
        let mut seen = BTreeSet::new();
        let mut players = Vec::with_capacity(labels.len());
        for (index, (label, life)) in labels.into_iter().enumerate() {
            if label.trim().is_empty() || !seen.insert(label.clone()) {
                return Err(StateError::InvalidSetup("seat labels must be distinct and nonempty"));
            }
            players.push(Player::new(
                SeatId(index as u16),
                label,
                life,
                config.max_hand_size,
            ));
        }
        let spell_name_ledger = (config.rules_profile.edition() == RulesEdition::StateAuthority)
            .then(host::spell_name_ledger_with_cast_history);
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
            designations: np_rules_state_data::effects::designations::DesignationState::default(),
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
    fn monarch(&self) -> Option<SeatId> {
        self.designations.monarch
    }
    fn is_night(&self) -> bool {
        matches!(
            self.designations.day_night,
            Some(np_rules_state_data::effects::designations::DayNightDesignation::Night)
        )
    }
    fn designations_mut(&mut self) -> &mut np_rules_state_data::effects::designations::DesignationState {
        &mut self.designations
    }
    fn create_emblem(
        &mut self,
        controller: SeatId,
        emblem_id: CardId,
        ability_ids: Vec<np_rules_state_data::artifacts::AbilityId>,
        source: Option<ObjectRef>,
    ) -> Result<ObjectId, StateError> {
        if emblem_id.trim().is_empty() {
            return Err(StateError::InvalidMutation("emblem_id must not be empty"));
        }
        if ability_ids
            .iter()
            .any(|ability_id| ability_id.trim().is_empty())
        {
            return Err(StateError::InvalidMutation("emblem ability_id must not be empty"));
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
    fn validate_emblems(&self) -> Result<(), StateError> {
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
                return Err(StateError::InvalidSnapshot("invalid emblem object identity"));
            }
            if emblem.timestamp == 0 || emblem.timestamp > self.timestamp {
                return Err(StateError::InvalidSnapshot("invalid emblem timestamp"));
            }
            if emblem
                .ability_ids
                .iter()
                .any(|ability_id| ability_id.trim().is_empty())
            {
                return Err(StateError::InvalidSnapshot("emblem ability_id must not be empty"));
            }
        }
        Ok(())
    }
    fn take_ring_state(&mut self, seat: SeatId) -> np_rules_state_data::effects::tempt::RingState {
        self.players
            .iter_mut()
            .find(|player| player.id == seat)
            .and_then(|player| player.ring_state.take())
            .unwrap_or_default()
    }
    fn set_ring_state(&mut self, seat: SeatId, ring: np_rules_state_data::effects::tempt::RingState) {
        if let Some(player) = self.players.iter_mut().find(|player| player.id == seat) {
            player.ring_state = (!host::ring_is_empty(&ring)).then_some(ring);
        }
    }
    fn initiative(&self) -> Option<SeatId> {
        self.dungeon_state.as_ref().and_then(|d| d.initiative)
    }
    fn dungeon_journey(&self, seat: SeatId) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney> {
        self.dungeon_state.as_ref().and_then(|d| d.journeys.get(&seat))
    }
    fn take_dungeon_state(&mut self) -> np_rules_state_data::effects::dungeon::DungeonState {
        self.dungeon_state.take().unwrap_or_default()
    }
    fn set_dungeon_state(&mut self, mut dungeon: np_rules_state_data::effects::dungeon::DungeonState) {
        host::dungeon_prune_empty(&mut dungeon);
        self.dungeon_state = (!host::dungeon_is_empty(&dungeon)).then_some(dungeon);
    }
    fn has_citys_blessing(&self, seat: SeatId) -> bool {
        self.player(seat).is_ok_and(Player::has_citys_blessing)
    }
    fn grant_citys_blessing(&mut self, seat: SeatId) -> Result<bool, StateError> {
        let player = self.player_mut(seat)?;
        let gained = !player.citys_blessing;
        player.set_citys_blessing(true);
        Ok(gained)
    }
    fn detain_designations(&self) -> &[np_rules_state_data::effects::goad::DetainDesignation] {
        &self.detain_designations
    }
    fn forced_attack_player(&self, attacker: ObjectRef, turn: u64) -> Option<SeatId> {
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
    fn grant_additional_land_play(&mut self, actor: SeatId, cause: np_rules_state_data::events::EventId) -> Result<(), StateError> {
        use np_rules_state_data::events::EventKind;
        let current = host::scheduler_turn(self);
        let player = self.require_live_seat(
            actor,
            "additional land play lacks its current unused grant",
        )?;
        if current.active != actor
            || self.last_land_play_grant.is_some_and(|last| last >= cause)
            || !matches!(host::event_at(self, cause).map(|event| &event.kind),
                Some(EventKind::AdditionalLandPlayGranted { seat, turn })
                    if *seat == actor && *turn == current.number)
        {
            return Err(StateError::InvalidMutation("additional land play lacks its current unused grant"));
        }
        let allowance = player
            .land_plays_remaining
            .checked_add(1)
            .ok_or(StateError::Limit("land play allowance"))?;
        self.player_mut(actor)?.land_plays_remaining = allowance;
        self.last_land_play_grant = Some(cause);
        Ok(())
    }
    fn native_snapshot_version(&self) -> u32 {
        if self.rng.has_stock_opening() {
            VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION
        } else {
            self.config.rules_profile.native_snapshot_version()
        }
    }
    fn soulbond_pairs(&self) -> &[SoulbondPair] {
        self.soulbond_pairs.as_deref().unwrap_or_default()
    }
    fn spell_name_ledger(&self) -> Option<&SpellNameLedger> {
        self.spell_name_ledger.as_ref()
    }
    fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger> {
        self.spell_name_ledger.as_mut()
    }
    fn starting_player(&self) -> SeatId {
        self.first_player
    }
    fn expire_player_hexproof(&mut self) {
        for player in &mut self.players {
            player.hexproof_until_end_of_turn = false;
        }
    }
    fn players(&self) -> &[Player] {
        &self.players
    }
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players
            .get_mut(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }
    fn require_live_seat(&self, seat: SeatId, reason: &'static str) -> Result<&Player, StateError> {
        let player = self.player(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
    }
    fn require_live_seat_mut(&mut self, seat: SeatId, reason: &'static str) -> Result<&mut Player, StateError> {
        let player = self.player_mut(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
    }
    fn records_acquisition_timestamps(&self) -> bool {
        self.rules_profile()
            .state_modes()
            .control_history
            .records_acquisition_timestamps()
    }
    fn advance_revision(&mut self) -> Result<u64, StateError> {
        self.revision = self
            .revision
            .checked_add(1)
            .ok_or(StateError::Limit("revision"))?;
        Ok(self.revision)
    }
    fn timestamp(&self) -> u64 {
        self.timestamp
    }
    fn next_timestamp(&mut self) -> Result<u64, StateError> {
        self.timestamp = self
            .timestamp
            .checked_add(1)
            .ok_or(StateError::Limit("timestamp"))?;
        Ok(self.timestamp)
    }
    fn scheduler(&self) -> &SchedulerState {
        &self.scheduler
    }
    fn combat(&self) -> &CombatState {
        &self.combat
    }
    fn set_result(&mut self, value: GameResult) {
        self.result = Some(value);
    }
    fn departed_life(&self, seat: SeatId) -> Option<i32> {
        let player = self.player(seat).ok()?;
        (!player.in_game).then_some(player.life)
    }
    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError> {
        let player = self.require_live_seat_mut(seat, "life total is final after departure")?;
        player.life = player
            .life
            .checked_add(delta)
            .ok_or(StateError::Limit("life"))?;
        Ok(player.life)
    }
    fn controlled_since_own_turn_start(&self, card: &Card) -> Result<bool, StateError> {
        let player = self.player(card.controller)?;
        if card.zone != Zone::Battlefield || !player.in_game {
            return Ok(false);
        }
        Ok(card.acquired_control_turn_count.map_or_else(
            || card.control_timestamp < player.last_turn_started_at,
            |acquired| acquired.previously_held(player.turns_begun),
        ))
    }
    fn begin_player_turn(&mut self, seat: SeatId) -> Result<Vec<ObjectRef>, StateError> {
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
    fn clear_mana(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.player_mut(seat)?.clear_mana_state();
        Ok(())
    }
    fn add_mana(&mut self, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, StateError> {
        let player = self.player_mut(seat)?;
        let next = mana::checked_add_mana_pool(player.mana, bundle, StateError::Limit("mana pool"))?;
        player.mana = next;
        Ok(next)
    }
    fn spend_land_play(&mut self, seat: SeatId) -> Result<(), StateError> {
        let player = self.player_mut(seat)?;
        player.land_plays_remaining = player
            .land_plays_remaining
            .checked_sub(1)
            .ok_or(StateError::InvalidMutation("no land plays remain"))?;
        Ok(())
    }
    fn commander_damage(&mut self, seat: SeatId, commander: CommanderDesignationId, amount: u32) -> Result<(), StateError> {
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
    fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef) {
        if !self.damage_pairs_this_turn.contains(&(source, target)) {
            self.damage_pairs_this_turn.push((source, target));
        }
    }
    fn expire_damage_pairs(&mut self) {
        self.damage_pairs_this_turn.clear();
    }
    fn record_ability_resolution(&mut self, source: ObjectRef, ability: &str) -> u32 {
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
    fn ability_resolution_count(&self, source: ObjectRef, ability: &str) -> u32 {
        self.ability_resolutions_this_turn
            .iter()
            .find(|entry| entry.source == source && entry.ability == ability)
            .map_or(0, |entry| entry.count)
    }
    fn expire_ability_resolutions(&mut self) {
        self.ability_resolutions_this_turn.clear();
    }
    fn record_distinct_trigger_mode(&mut self, source: ObjectRef, ability: &str, mode: np_rules_state_data::artifacts::cost::ModeId) {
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
    fn distinct_trigger_modes_used(&self, source: ObjectRef, ability: &str) -> std::collections::BTreeSet<np_rules_state_data::artifacts::cost::ModeId> {
        self.distinct_trigger_modes_this_turn
            .iter()
            .find(|entry| entry.source == source && entry.ability == ability)
            .map(|entry| entry.modes.iter().copied().collect())
            .unwrap_or_default()
    }
    fn expire_distinct_trigger_modes(&mut self) {
        self.distinct_trigger_modes_this_turn.clear();
    }
    fn record_commander_cast(&mut self, seat: SeatId, commander: CommanderDesignationId) -> Result<(), StateError> {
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

#[cfg(feature = "native-game")]
impl StateExt for State {
    fn new(host: &impl StateHost, catalog: &Catalog, setup: DeckSetup) -> Result<Self, StateError> {
        let DeckSetup {
            game_id,
            players,
            seed,
            first_player,
            mut config,
        } = setup;
        config.select_catalog_rules(catalog)?;
        if config.format == GameFormat::Constructed {
            return Err(StateError::Unsupported("Constructed setup requires a verified deck registration"));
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
        state.validate(host, catalog)?;
        Ok(state)
    }
    fn from_fixture(host: &impl StateHost, catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError> {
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
                return Err(StateError::Unsupported("fixture requires an ordinary seat zone"));
            }
            let battlefield_room = card.zone == Zone::Battlefield
                && catalog.card(&card.definition).is_some_and(|definition| definition.printed_room_faces().is_some());
            let object = state.insert_card(card, ObjectKind::Card)?;
            if battlefield_room {
                state.install_room_entry(catalog, object, None)?;
            }
        }
        state.validate(host, catalog)?;
        Ok(state)
    }
    fn validate_designations(&self, host: &impl StateHost) -> Result<(), StateError> {
        host.validate_designations(self)
    }
    fn validate_dungeon_state(&self, host: &impl StateHost) -> Result<(), StateError> {
        if self.dungeon_state.is_some() {
            host.validate_dungeon_state(self)?;
        }
        Ok(())
    }
    fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot {
        self.clone().into_snapshot(catalog_fingerprint)
    }
    fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot {
        Snapshot {
            version: self.native_snapshot_version(),
            catalog_fingerprint: catalog_fingerprint.to_owned(),
            state: self,
        }
    }
    fn eliminate_many(&mut self, host: &impl StateHost, seats: &[SeatId]) -> Result<Vec<(ObjectRef, ObjectRef)>, StateError> {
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
                return Err(StateError::InvalidSnapshot("departing controller has a permanent with an inactive owner"));
            }
            object_forms::continued_source(
                self.object(*reference)?.source_continuity,
                host::SourceTransition::ControlChanged,
                &mut clock,
            )?;
        }
        if let Some(dungeon) = &mut self.dungeon_state {
            for seat in seats {
                dungeon.journeys.remove(seat);
            }
            if host::dungeon_is_empty(dungeon) {
                self.dungeon_state = None;
            }
        }
        let mut departures = Vec::with_capacity(departing.len() + foreign_spells.len());
        for reference in departing {
            let arrival = self.move_object(host, reference, Zone::Outside, None)?;
            departures.push((reference, arrival));
        }
        for (reference, owner) in released {
            self.change_control(host, reference, owner)?;
        }
        for reference in foreign_spells {
            let arrival = self.move_object(host, reference, Zone::Exile, None)?;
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
                self.detach(host, attachment)?;
            }
            let player = self.player_mut(*seat)?;
            player.in_game = false;
            player.clear_mana_state();
        }
        Ok(departures)
    }
    fn set_mana(&mut self, host: &impl StateHost, seat: SeatId, mana: ManaPool) -> Result<(), StateError> {
        let current = self.player(seat)?.mana;
        let debit = std::array::from_fn(|color| current[color].saturating_sub(mana[color]));
        self.spend_mana(host, seat, debit, ManaPool::default())?;
        self.player_mut(seat).expect("verified mana seat").mana = mana;
        Ok(())
    }
}

#[cfg(all(test, feature = "native-game"))]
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

#[cfg(all(test, feature = "native-game"))]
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

#[cfg(all(test, feature = "native-game"))]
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

#[cfg(all(test, feature = "native-game"))]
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
        use np_rules_state_data::artifacts::cost::ModeId;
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
