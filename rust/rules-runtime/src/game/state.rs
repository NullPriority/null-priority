//! Authoritative owned state for a native game.

pub mod archive;
mod card_store;
mod counters;
mod entry_designation;
pub mod legacy;
pub mod legacy_stack;
mod library;
mod library_disclosure;
mod links;
mod mana;
mod objects;
mod play_permissions;
mod private_domains;
mod registration;
mod transaction;
mod upkeep_clock;

pub use links::ObjectLki;
pub use mana::{ManaSourceLot, ReversibleManaStamp};
pub(crate) use play_permissions::ConsumedPlayPermission;
pub use play_permissions::{PermittedPlayPrice, PlayPermissionId, PlayPermissionView};
pub use private_domains::{PrivateDomain, PrivateZoneScope};
pub use registration::{RegisteredCopy, RegisteredMatchSetup, RegisteredSeatSetup};
pub use upkeep_clock::{UpkeepBoundary, UpkeepStamp};
mod rng;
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
    events::EventState,
    layers::TimedModifier,
    scheduler::SchedulerState,
};

const NATIVE_STATE_VERSION: u32 = 1;
const COMMANDER_DECK_SIZE: usize = 100;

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

    fn is_public(self) -> bool {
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
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachmentTarget {
    Object(ObjectRef),
    Player(SeatId),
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
    pub control_timestamp: u64,
    pub entered_on: u64,
    pub tapped: bool,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    pub counters: BTreeMap<String, u32>,
    pub face_down: bool,
    pub phased_out: bool,
    pub known_to: BTreeSet<SeatId>,
    pub revealed_to: BTreeSet<SeatId>,
    pub attached_to: Option<AttachmentTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_activation_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    chosen_color: Option<super::artifacts::ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    stack_play_permission: Option<ConsumedPlayPermission>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    registered_copy: Option<RegisteredCopy>,
    pub attachments: BTreeSet<ObjectRef>,
    pub has_left_battlefield: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    legacy_identity: Option<legacy::LegacyObjectIdentity>,
}

impl Card {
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
}

pub type ManaPool = [u32; 6];

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Player {
    pub id: SeatId,
    pub label: String,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub in_game: bool,
    pub mana: ManaPool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    mana_lots: Vec<ManaSourceLot>,
    pub turns_begun: u64,
    pub last_turn_started_at: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    upkeep_boundary: Option<UpkeepBoundary>,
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
}

impl Player {
    fn new(id: SeatId, label: String, life: i32, max_hand_size: usize) -> Self {
        Self {
            id,
            label,
            life,
            poison: 0,
            energy: 0,
            in_game: true,
            mana: ManaPool::default(),
            mana_lots: Vec::new(),
            turns_begun: 0,
            last_turn_started_at: 0,
            upkeep_boundary: None,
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
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub priority_controls: bool,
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
            priority_controls: false,
        }
    }
}

impl GameConfig {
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
    library_top_disclosures: BTreeMap<SeatId, library_disclosure::LibraryTopDisclosure>,
    #[serde(
        default,
        skip_serializing_if = "play_permissions::PlayPermissions::is_default"
    )]
    play_permissions: play_permissions::PlayPermissions,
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
    pub(crate) scheduler: SchedulerState,
    pub(crate) events: EventState,
    pub(crate) combat: CombatState,
    pub(crate) continuous_effects: Vec<TimedModifier>,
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

    pub fn restore(mut self, catalog: &Catalog) -> Result<State, StateError> {
        if self.version != NATIVE_STATE_VERSION {
            return Err(StateError::Unsupported("native snapshot version"));
        }
        if self.catalog_fingerprint != catalog.fingerprint() {
            return Err(StateError::InvalidSnapshot("catalog fingerprint mismatch"));
        }
        self.state
            .events
            .normalize_legacy_departures()
            .map_err(|_| {
                StateError::InvalidSnapshot("invalid historical event departure history")
            })?;
        self.state.validate(catalog)?;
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
            config,
        } = setup;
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
            let commander = &player.commanders[0];
            state.insert_card(
                FixtureCard {
                    definition: commander.clone(),
                    owner: seat,
                    controller: seat,
                    zone: Zone::Command,
                    tapped: false,
                    commander: true,
                },
                ObjectKind::Card,
            )?;
            for definition in player.library {
                state.insert_card(
                    FixtureCard {
                        definition,
                        owner: seat,
                        controller: seat,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )?;
            }
            state.shuffle_opening(seat)?;
        }
        state.validate(catalog)?;
        Ok(state)
    }

    pub fn from_fixture(catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError> {
        let Fixture {
            game_id,
            seed,
            first_player,
            config,
            players,
            cards,
        } = fixture;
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
            state.insert_card(card, ObjectKind::Card)?;
        }
        state.validate(catalog)?;
        Ok(state)
    }

    fn empty(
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
        if !(2..=6).contains(&labels.len()) || usize::from(first_player.0) >= labels.len() {
            return Err(StateError::InvalidSetup(
                "invalid seat order or starting player",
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
        Ok(Self {
            game_id,
            first_player,
            config,
            players,
            cards: card_store::CardStore::default(),
            library_knowledge: BTreeMap::new(),
            library_top_disclosures: BTreeMap::new(),
            play_permissions: play_permissions::PlayPermissions::default(),
            registration: None,
            tombstones: BTreeMap::new(),
            revision: 0,
            timestamp: 0,
            next_object: 0,
            next_physical: 0,
            result: None,
            rng: rng::RngState::new(seed),
            isolated_import_aliases: false,
            scheduler: SchedulerState::default(),
            events: EventState::default(),
            combat: CombatState::default(),
            continuous_effects: Vec::new(),
        })
    }

    pub fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot {
        self.clone().into_snapshot(catalog_fingerprint)
    }

    pub(crate) fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot {
        Snapshot {
            version: NATIVE_STATE_VERSION,
            catalog_fingerprint: catalog_fingerprint.to_owned(),
            state: self,
        }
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

    pub(crate) fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError> {
        let player = self.player_mut(seat)?;
        player.life = player
            .life
            .checked_add(delta)
            .ok_or(StateError::Limit("life"))?;
        Ok(player.life)
    }

    pub(crate) fn begin_player_turn(&mut self, seat: SeatId) -> Result<(), StateError> {
        let count = self
            .player(seat)?
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("turn count"))?;
        let timestamp = self.next_timestamp()?;
        let player = self.player_mut(seat)?;
        player.turns_begun = count;
        player.last_turn_started_at = timestamp;
        player.land_plays_remaining = 1;
        Ok(())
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
            if !self.player(*seat)?.in_game {
                return Err(StateError::InvalidMutation("seat already left the game"));
            }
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
        let count = departing
            .len()
            .checked_add(released.len())
            .and_then(|count| count.checked_add(foreign_spells.len()))
            .ok_or(StateError::Limit("timestamps"))?;
        self.timestamp
            .checked_add(count as u64)
            .ok_or(StateError::Limit("timestamps"))?;
        for reference in departing.iter().chain(&foreign_spells) {
            reference
                .incarnation
                .checked_add(1)
                .ok_or(StateError::Limit("object incarnation"))?;
        }
        for (_, owner) in &released {
            if !self.player(*owner)?.in_game {
                return Err(StateError::InvalidSnapshot(
                    "departing controller has a permanent with an inactive owner",
                ));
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
        for seat in seats {
            self.forget_player_play_permissions(*seat);
            let player = self.player_mut(*seat)?;
            player.in_game = false;
            player.mana = ManaPool::default();
            player.mana_lots.clear();
        }
        Ok(departures)
    }

    pub(crate) fn clear_mana(&mut self, seat: SeatId) -> Result<(), StateError> {
        let player = self.player_mut(seat)?;
        player.mana = ManaPool::default();
        player.mana_lots.clear();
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
        let mut next = player.mana;
        for (slot, amount) in next.iter_mut().zip(bundle) {
            *slot = slot
                .checked_add(amount)
                .ok_or(StateError::Limit("mana pool"))?;
        }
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
