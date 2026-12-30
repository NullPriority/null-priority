//! Typed one-use restore candidate for an ordinary Game Record v3 boundary.
//!
//! The record adapter proves which legacy fields have a compatible meaning
//! before constructing these values. No raw wire member enters live gameplay.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::legacy_stack::{HistoricalObjectOccurrence, LegacyPriorityAuthority, LegacyStackRegion};
use super::{
    CardId, Catalog, CommanderDesignationId, FixtureCard, GameConfig, ManaPool, ObjectKind, SeatId,
    Snapshot, State, StateError, StockImportOrigin, Zone,
};
use crate::game::{
    events::EventId,
    rules_profile::{RulesEdition, RulesProfile},
    scheduler::{Direction, Step, TurnState},
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyObjectIdentity {
    pub object_id: String,
    pub public_ref: String,
    pub commander_designation: Option<String>,
    incarnation: u32,
}

impl LegacyObjectIdentity {
    pub(super) fn incarnation(&self) -> u32 {
        self.incarnation
    }
}

impl super::Card {
    pub fn legacy_identity(&self) -> Option<&LegacyObjectIdentity> {
        self.legacy_identity.as_ref()
    }
}

pub type LegacyCounterLedger = BTreeMap<String, u32>;

pub struct LegacyPriorityPlayer {
    pub label: String,
    pub deck_name: Option<String>,
    pub in_game: bool,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub mana: ManaPool,
    pub mana_sources: Vec<LegacyManaSource>,
    pub turns_begun: u64,
    pub last_upkeep_timestamp: Option<u64>,
    pub land_plays_remaining: u32,
    pub max_hand_size: usize,
    pub mulligans_taken: u32,
    pub attempted_empty_draw: bool,
    pub commander_casts: LegacyCounterLedger,
    pub commander_damage: LegacyCounterLedger,
}

/// Verified ordinary production-attribution and reversibility facts.
pub struct LegacyManaSource {
    pub source: HistoricalObjectOccurrence,
    pub public_ref: String,
    pub bundle: ManaPool,
    pub reversible: Option<super::ReversibleManaStamp>,
}

/// Rows must be supplied in verified owner/zone membership order.
pub struct LegacyPriorityCard {
    pub definition: CardId,
    pub printed_name: String,
    pub historical_object_id: String,
    pub historical_ref: String,
    pub commander_designation: Option<String>,
    pub commander_zone_pending: bool,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub incarnation: u32,
    pub timestamp: u64,
    pub acquired_control_turn_count: super::AcquiredControlTurnCount,
    pub control_timestamp: u64,
    pub entered_on: u64,
    pub last_activation_turn: Option<u64>,
    pub tapped: bool,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    pub counters: BTreeMap<String, u32>,
    pub known_to: BTreeSet<SeatId>,
    pub revealed_to: BTreeSet<SeatId>,
}

/// A closed priority boundary. Unconverted scheduler variants cannot be put
/// into this constructor, and arbitrary legacy values do not survive it.
pub struct LegacyPriorityCandidate {
    pub game_id: String,
    pub revision: u64,
    pub timestamp: u64,
    pub seed: u64,
    pub config: GameConfig,
    pub players: Vec<LegacyPriorityPlayer>,
    pub cards: Vec<LegacyPriorityCard>,
    pub authority: LegacyPriorityAuthority,
    pub stack: LegacyStackRegion,
    pub event_through: EventId,
}

impl LegacyPriorityCandidate {
    pub fn into_native_snapshot(self, catalog: &Catalog) -> Result<Snapshot, StateError> {
        let profile = RulesProfile::for_catalog_schema(catalog.schema_version());
        self.into_state_in_profile(catalog, profile)
            .map(|state| state.into_snapshot(catalog.fingerprint()))
    }

    fn into_state_in_profile(
        self,
        catalog: &Catalog,
        profile: RulesProfile,
    ) -> Result<State, StateError> {
        let Self {
            game_id,
            revision,
            timestamp,
            seed,
            mut config,
            players,
            cards,
            authority,
            stack,
            event_through,
        } = self;
        if config.rules_profile != RulesProfile::default() && config.rules_profile != profile {
            return Err(StateError::InvalidSnapshot(
                "historical config differs from its independently selected rules profile",
            ));
        }
        config.rules_profile = profile;
        if authority.turn == 0
            || !matches!(
                authority.step,
                Step::PrecombatMain
                    | Step::PostcombatMain
                    | Step::Upkeep
                    | Step::Draw
                    | Step::End
                    | Step::BeginningCombat
            )
        {
            return Err(StateError::Unsupported(
                "historical decision is outside the ordinary priority import boundary",
            ));
        }
        let mut state = State::empty(
            game_id,
            seed,
            SeatId(0),
            config,
            players
                .iter()
                .map(|player| (player.label.clone(), player.life)),
        )?;
        // Imported object ordinals and stock gameplay timestamps have
        // independent clocks. Later native movement only advances the latter.
        state.isolated_import_aliases = true;
        state.revision = revision;
        state.scheduler.initialized = true;
        state.scheduler.turn = TurnState {
            number: authority.turn,
            active: authority.active,
            step: authority.step,
            priority: Some(authority.actor),
            direction: Direction::Forward,
        };
        let mut historic_ids = BTreeSet::new();
        let mut historic_refs = BTreeSet::new();
        let mut designations = BTreeMap::new();
        for input in cards {
            if input.historical_object_id.is_empty()
                || !historic_ids.insert(input.historical_object_id.clone())
                || input.historical_ref.is_empty()
                || !historic_refs.insert(input.historical_ref.clone())
            {
                return Err(StateError::InvalidSnapshot(
                    "bad historical object identity or stacked card",
                ));
            }
            if !catalog
                .card(&input.definition)
                .is_some_and(|card| card.name == input.printed_name && !card.token)
            {
                return Err(StateError::Unsupported(
                    "historical object has no matching immutable card definition",
                ));
            }
            let reference = state.insert_card(
                FixtureCard {
                    definition: input.definition,
                    owner: input.owner,
                    controller: input.controller,
                    zone: input.zone,
                    tapped: input.tapped,
                    commander: input.commander_designation.is_some(),
                },
                ObjectKind::Card,
            )?;
            let alias = state
                .rng
                .imported_reference_alias(&state.game_id, reference.id);
            let card = state.object_mut(reference)?;
            if let (Some(historical), Some(native)) = (&input.commander_designation, card.commander)
            {
                if historical.is_empty()
                    || designations.insert(historical.clone(), native).is_some()
                {
                    return Err(StateError::InvalidSnapshot(
                        "bad historical commander designation",
                    ));
                }
            }
            card.legacy_identity = Some(LegacyObjectIdentity {
                object_id: input.historical_object_id,
                public_ref: input.historical_ref,
                commander_designation: input.commander_designation,
                incarnation: input.incarnation,
            });
            card.incarnation = input.incarnation;
            card.timestamp = input.timestamp;
            card.public_ref = alias;
            card.control_since = 0;
            card.acquired_control_turn_count =
                (card.zone == Zone::Battlefield).then_some(input.acquired_control_turn_count);
            card.control_timestamp = input.control_timestamp;
            card.entered_on = input.entered_on;
            card.last_activation_turn = input.last_activation_turn;
            card.marked_damage = input.marked_damage;
            card.deathtouch_damage = input.deathtouch_damage;
            card.counters = input.counters;
            card.known_to = input.known_to;
            card.revealed_to = input.revealed_to;
            card.commander_zone_pending = input.commander_zone_pending;
        }
        state.timestamp = timestamp;
        for (index, historical) in players.into_iter().enumerate() {
            let seat = SeatId(index as u16);
            let player = state.player_mut(seat)?;
            player.in_game = historical.in_game;
            player.imported_deck_name = historical.deck_name;
            player.mana = historical.mana;
            player.poison = historical.poison;
            player.energy = historical.energy;
            player.turns_begun = historical.turns_begun;
            player.imported_last_upkeep = historical.last_upkeep_timestamp;
            player.land_plays_remaining = historical.land_plays_remaining;
            player.max_hand_size = historical.max_hand_size;
            player.mulligans_taken = historical.mulligans_taken;
            player.kept_hand = true;
            player.attempted_empty_draw = historical.attempted_empty_draw;
            player.commander_casts = ledger(&designations, historical.commander_casts)?;
            player.commander_damage = ledger(&designations, historical.commander_damage)?;
            for lot in historical.mana_sources {
                let source = state
                    .cards()
                    .find(|card| {
                        card.legacy_identity().is_some_and(|id| {
                            id.object_id == lot.source.id && id.public_ref == lot.public_ref
                        })
                    })
                    .ok_or(StateError::Unsupported(
                        "historical mana producer cannot be bound",
                    ))?;
                if source.incarnation != lot.source.incarnation {
                    return Err(StateError::Unsupported(
                        "historical mana producer departed its recorded incarnation",
                    ));
                }
                if lot.reversible.is_some()
                    && (source.zone != Zone::Battlefield
                        || source.controller != seat
                        || !source.tapped)
                {
                    return Err(StateError::InvalidSnapshot(
                        "historical reversal source is no longer eligible",
                    ));
                }
                state.record_mana_lot(
                    seat,
                    super::ManaSourceLot {
                        source: source.reference(),
                        bundle: lot.bundle,
                        snow: false,
                        production_event: None,
                        restriction: None,
                        reversible: lot.reversible,
                    },
                )?;
            }
        }
        if authority.step == Step::BeginningCombat {
            crate::game::combat::begin_combat(&mut state);
        }
        stack.install(&mut state, catalog, authority)?;
        state
            .events
            .install_verified_prefix(event_through)
            .map_err(|_| StateError::InvalidSnapshot("invalid verified historical event prefix"))?;
        Ok(state)
    }
}

impl State {
    pub(in crate::game) fn from_verified_stock_priority(
        catalog: &Catalog,
        candidate: LegacyPriorityCandidate,
        profile: RulesProfile,
        origin: StockImportOrigin,
    ) -> Result<Self, StateError> {
        origin.validate()?;
        if profile.edition() != RulesEdition::VerifiedStockV3
            || candidate.revision != origin.origin_revision
        {
            return Err(StateError::InvalidSnapshot(
                "verified stock import scope differs",
            ));
        }
        if catalog.schema_version() >= 6 {
            return Err(StateError::Unsupported(
                "stock prefix has no verified native event-time index for this catalog",
            ));
        }
        let mut state = candidate.into_state_in_profile(catalog, profile)?;
        state.stock_import_origin = Some(origin);
        state.validate(catalog)?;
        Ok(state)
    }
}

fn ledger(
    designations: &BTreeMap<String, CommanderDesignationId>,
    historic: LegacyCounterLedger,
) -> Result<BTreeMap<CommanderDesignationId, u32>, StateError> {
    historic
        .into_iter()
        .map(|(name, value)| {
            let current = designations.get(&name).ok_or(StateError::Unsupported(
                "historical commander ledger key lacks a physical designation",
            ))?;
            Ok((*current, value))
        })
        .collect()
}
