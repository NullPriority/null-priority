//! Typed one-use restore candidate for an ordinary Game Record v3 boundary.
//!
//! The record adapter proves which legacy fields have a compatible meaning
//! before constructing these values. No raw wire member enters live gameplay.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Map, Value};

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

    pub fn validate(&self) -> Result<(), StateError> {
        if self.object_id.is_empty()
            || self.public_ref.is_empty()
            || self
                .commander_designation
                .as_deref()
                .is_some_and(str::is_empty)
        {
            return Err(StateError::InvalidSnapshot(
                "bad historical object identity",
            ));
        }
        Ok(())
    }
}

/// Exact wire presence of a field in a historical save without inventing defaults.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyFieldPresence<T> {
    Missing,
    Null,
    Present(T),
}

impl<T> LegacyFieldPresence<T> {
    pub const fn is_missing(&self) -> bool {
        matches!(self, Self::Missing)
    }

    pub const fn is_null(&self) -> bool {
        matches!(self, Self::Null)
    }

    pub const fn is_present(&self) -> bool {
        matches!(self, Self::Present(_))
    }

    pub const fn as_present(&self) -> Option<&T> {
        match self {
            Self::Present(value) => Some(value),
            Self::Missing | Self::Null => None,
        }
    }

    pub fn into_present(self) -> Option<T> {
        match self {
            Self::Present(value) => Some(value),
            Self::Missing | Self::Null => None,
        }
    }
}

impl<'a> LegacyFieldPresence<&'a Value> {
    pub fn from_raw_map(map: &'a Map<String, Value>, key: &str) -> Self {
        match map.get(key) {
            None => Self::Missing,
            Some(Value::Null) => Self::Null,
            Some(value) => Self::Present(value),
        }
    }
}

impl<T: DeserializeOwned> LegacyFieldPresence<T> {
    pub fn from_json_map(map: &Map<String, Value>, key: &str) -> Result<Self, StateError> {
        match map.get(key) {
            None => Ok(Self::Missing),
            Some(Value::Null) => Ok(Self::Null),
            Some(value) => serde_json::from_value(value.clone())
                .map(Self::Present)
                .map_err(|_| StateError::InvalidSnapshot("malformed historical save field")),
        }
    }
}

/// Classification of a historical save field across missing, null, supported
/// historical, and current schema values. Unsupported values fail closed.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyFieldAdmission<T> {
    Missing,
    Null,
    Historical(T),
    Current(T),
}

impl<T> LegacyFieldAdmission<T> {
    pub const fn is_absent_or_null(&self) -> bool {
        matches!(self, Self::Missing | Self::Null)
    }

    pub const fn as_historical(&self) -> Option<&T> {
        match self {
            Self::Historical(value) => Some(value),
            Self::Missing | Self::Null | Self::Current(_) => None,
        }
    }

    pub const fn as_current(&self) -> Option<&T> {
        match self {
            Self::Current(value) => Some(value),
            Self::Missing | Self::Null | Self::Historical(_) => None,
        }
    }
}

/// Distinguish missing, null, current, and supported historical values for a
/// JSON save field without collapsing states or inventing defaults.
pub fn classify_legacy_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    allow_null: bool,
    is_supported_historical: impl FnOnce(&Value) -> bool,
    is_current: impl FnOnce(&Value) -> bool,
) -> Result<LegacyFieldAdmission<&'a Value>, StateError> {
    match LegacyFieldPresence::from_raw_map(map, key) {
        LegacyFieldPresence::Missing => Ok(LegacyFieldAdmission::Missing),
        LegacyFieldPresence::Null if allow_null => Ok(LegacyFieldAdmission::Null),
        LegacyFieldPresence::Null => Err(StateError::InvalidSnapshot(
            "null value is not allowed for historical field",
        )),
        LegacyFieldPresence::Present(value) => {
            if is_current(value) {
                Ok(LegacyFieldAdmission::Current(value))
            } else if is_supported_historical(value) {
                Ok(LegacyFieldAdmission::Historical(value))
            } else {
                Err(StateError::Unsupported(
                    "historical field value is outside admitted compatibility states",
                ))
            }
        }
    }
}

/// Verify a newer state field in a historical save is absent, optionally null,
/// or explicitly neutral. Non-neutral values fail closed instead of defaulting.
pub fn require_neutral_or_absent_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    allow_null: bool,
    is_neutral: impl FnOnce(&Value) -> bool,
) -> Result<LegacyFieldPresence<&'a Value>, StateError> {
    match LegacyFieldPresence::from_raw_map(map, key) {
        LegacyFieldPresence::Missing => Ok(LegacyFieldPresence::Missing),
        LegacyFieldPresence::Null if allow_null => Ok(LegacyFieldPresence::Null),
        LegacyFieldPresence::Null => Err(StateError::InvalidSnapshot(
            "null value is not allowed for neutral historical field",
        )),
        LegacyFieldPresence::Present(value) => {
            if is_neutral(value) {
                Ok(LegacyFieldPresence::Present(value))
            } else {
                Err(StateError::Unsupported(
                    "historical save carries non-neutral state for an unsupported field",
                ))
            }
        }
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
        let player_count = u16::try_from(players.len())
            .map_err(|_| StateError::InvalidSnapshot("too many historical players"))?;
        if player_count == 0
            || authority.actor.0 >= player_count
            || authority.active.0 >= player_count
            || !players[usize::from(authority.actor.0)].in_game
        {
            return Err(StateError::InvalidSnapshot(
                "historical priority authority refers to an invalid or departed seat",
            ));
        }
        let records_acquisition = profile
            .state_modes()
            .control_history
            .records_acquisition_timestamps();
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
            if input.timestamp > timestamp
                || input.control_timestamp > timestamp
                || (input.control_timestamp != 0 && !records_acquisition)
                || input
                    .last_activation_turn
                    .is_some_and(|turn| input.zone != Zone::Battlefield || turn > authority.turn)
                || (input.zone != Zone::Battlefield
                    && (input.tapped
                        || input.marked_damage != 0
                        || input.deathtouch_damage
                        || !input.counters.is_empty()))
                || input.counters.iter().any(|(name, value)| {
                    *value == 0
                        || name.is_empty()
                        || name.trim() != name
                        || name.chars().any(char::is_control)
                })
            {
                return Err(StateError::InvalidSnapshot(
                    "historical card carries invalid clock, zone, or counter state",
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
            match (&input.commander_designation, card.commander) {
                (Some(historical), Some(native)) => {
                    if historical.is_empty()
                        || designations.insert(historical.clone(), native).is_some()
                    {
                        return Err(StateError::InvalidSnapshot(
                            "bad historical commander designation",
                        ));
                    }
                }
                (None, None) => {}
                _ => {
                    return Err(StateError::InvalidSnapshot(
                        "historical commander designation disagrees with native assignment",
                    ));
                }
            }
            if input.commander_zone_pending
                && (card.commander.is_none() || !matches!(card.zone, Zone::Graveyard | Zone::Exile))
            {
                return Err(StateError::InvalidSnapshot(
                    "historical commander zone pending flag is invalid for this object",
                ));
            }
            let legacy_identity = LegacyObjectIdentity {
                object_id: input.historical_object_id,
                public_ref: input.historical_ref,
                commander_designation: input.commander_designation,
                incarnation: input.incarnation,
            };
            legacy_identity.validate()?;
            card.legacy_identity = Some(legacy_identity);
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
            let seat = SeatId(
                u16::try_from(index)
                    .map_err(|_| StateError::InvalidSnapshot("historical seat index overflow"))?,
            );
            if historical
                .last_upkeep_timestamp
                .is_some_and(|clock| clock > timestamp || (clock > 0 && historical.turns_begun == 0))
            {
                return Err(StateError::InvalidSnapshot("invalid imported upkeep clock"));
            }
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
                        retain_until: None,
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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn legacy_field_presence_and_admission_distinguish_missing_null_historical_and_current() {
        let map: Map<String, Value> = serde_json::from_value(json!({
            "null_field": null,
            "old_mode": "v1",
            "new_mode": "v2",
            "bad_mode": "v9",
            "neutral_empty": [],
            "non_neutral": ["active"],
            "typed_count": 3,
            "typed_bad": "three"
        }))
        .unwrap();

        assert_eq!(
            LegacyFieldPresence::from_raw_map(&map, "absent"),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            LegacyFieldPresence::from_raw_map(&map, "null_field"),
            LegacyFieldPresence::Null
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "absent").unwrap(),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "null_field").unwrap(),
            LegacyFieldPresence::Null
        );
        assert_eq!(
            LegacyFieldPresence::<u32>::from_json_map(&map, "typed_count").unwrap(),
            LegacyFieldPresence::Present(3)
        );
        assert!(LegacyFieldPresence::<u32>::from_json_map(&map, "typed_bad").is_err());

        let is_hist = |v: &Value| v.as_str() == Some("v1");
        let is_curr = |v: &Value| v.as_str() == Some("v2");
        assert_eq!(
            classify_legacy_field(&map, "absent", true, is_hist, is_curr).unwrap(),
            LegacyFieldAdmission::Missing
        );
        assert_eq!(
            classify_legacy_field(&map, "null_field", true, is_hist, is_curr).unwrap(),
            LegacyFieldAdmission::Null
        );
        assert!(classify_legacy_field(&map, "null_field", false, is_hist, is_curr).is_err());
        assert_eq!(
            classify_legacy_field(&map, "old_mode", false, is_hist, is_curr)
                .unwrap()
                .as_historical()
                .and_then(|v| v.as_str()),
            Some("v1")
        );
        assert_eq!(
            classify_legacy_field(&map, "new_mode", false, is_hist, is_curr)
                .unwrap()
                .as_current()
                .and_then(|v| v.as_str()),
            Some("v2")
        );
        assert!(matches!(
            classify_legacy_field(&map, "bad_mode", false, is_hist, is_curr),
            Err(StateError::Unsupported(_))
        ));

        let is_empty_array = |v: &Value| v.as_array().is_some_and(Vec::is_empty);
        assert_eq!(
            require_neutral_or_absent_field(&map, "absent", true, is_empty_array).unwrap(),
            LegacyFieldPresence::Missing
        );
        assert_eq!(
            require_neutral_or_absent_field(&map, "null_field", true, is_empty_array).unwrap(),
            LegacyFieldPresence::Null
        );
        assert!(require_neutral_or_absent_field(&map, "null_field", false, is_empty_array).is_err());
        assert!(
            require_neutral_or_absent_field(&map, "neutral_empty", false, is_empty_array)
                .unwrap()
                .is_present()
        );
        assert!(matches!(
            require_neutral_or_absent_field(&map, "non_neutral", false, is_empty_array),
            Err(StateError::Unsupported(_))
        ));
    }

    #[test]
    fn legacy_object_identity_round_trips_and_rejects_empty_fields() {
        let valid = LegacyObjectIdentity {
            object_id: "0123456789abcdef0123456789abcdef".into(),
            public_ref: "C1".into(),
            commander_designation: Some("CMD1".into()),
            incarnation: 2,
        };
        valid.validate().unwrap();
        let json = serde_json::to_string(&valid).unwrap();
        let round: LegacyObjectIdentity = serde_json::from_str(&json).unwrap();
        assert_eq!(round, valid);

        let empty_cmd = LegacyObjectIdentity {
            commander_designation: Some(String::new()),
            ..valid.clone()
        };
        assert!(empty_cmd.validate().is_err());
        assert!(
            serde_json::from_str::<LegacyObjectIdentity>(
                "{\"object_id\":\"a\",\"public_ref\":\"C1\",\"commander_designation\":null,\"incarnation\":0,\"extra\":1}"
            )
            .is_err()
        );
    }
}
