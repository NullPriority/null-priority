//! Strict fail-closed decoder for the 11 legacy Commander registration fields:
//! - state: `deck_names`, `commander_oracle_ids`, `registered_identity_version`
//! - config: `format_name`, `review_profile`, `profile`, `max_players`
//! - players: `commander_pairing`
//! - cards: `printed_name`, `printing`, `initial_identity`
//!
//! No `serde_json::Value` catch-alls are used. All objects reject duplicate keys
//! and all integer/boolean/string fields are parsed strictly under `serde_json`'s
//! `arbitrary_precision` feature.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::{
    artifacts::{CapabilityProfile, CardPrinting, Catalog, PrintingMarks},
    state::GameFormat,
};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_string,
    parse_exact_u64, read_checkpoint_marker, read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Wire marker specification for `state.registered_identity_version`.
///
/// Historical checkpoints may omit the key or serialize explicit `null` (Python
/// `GameState.to_dict()` emits `null` when `None`, while `record_state_provenance.py`
/// omits the key from `manifest.format` when `None`). Version `1` freezes
/// registration identity snapshots across all physical commander cards.
pub(crate) const REGISTERED_IDENTITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "registered_identity_version",
    "state.registered_identity_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const MIN_PLAYERS: u64 = 2;
const MAX_SUPPORTED_PLAYERS: u64 = 6;
const MAX_COMMANDERS_PER_SEAT: usize = 2;

const MAX_SET_CODE_LEN: usize = 16;
const MAX_COLLECTOR_NUMBER_LEN: usize = 25;
const MAX_LANGUAGE_LEN: usize = 12;
const MAX_FINISH_LEN: usize = 20;
const MAX_PROVIDER_ID_LEN: usize = 36;
const MAX_PRINTING_FACES: usize = 10;
const MAX_FACE_NAME_LEN: usize = 140;
const MAX_PRINTING_MARK_LEN: usize = 256;

/// Raw `config.profile` wire value before resolving `"auto"` against CR 800.1
/// starting player count.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum RawFormatProfile {
    Auto,
    CommanderDuel,
    CommanderMultiplayer,
}

impl RawFormatProfile {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::CommanderDuel => "commander_duel",
            Self::CommanderMultiplayer => "commander_multiplayer",
        }
    }

    fn parse_exact(value: &str) -> Option<Self> {
        match value {
            "auto" => Some(Self::Auto),
            "commander_duel" => Some(Self::CommanderDuel),
            "commander_multiplayer" => Some(Self::CommanderMultiplayer),
            _ => None,
        }
    }
}

/// Effective Commander format profile resolved from `config.profile` and
/// `turn_order.len()` per CR 800.1.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ResolvedFormatProfile {
    CommanderDuel,
    CommanderMultiplayer,
}

impl ResolvedFormatProfile {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::CommanderDuel => "commander_duel",
            Self::CommanderMultiplayer => "commander_multiplayer",
        }
    }

    pub(crate) const fn for_player_count(player_count: usize) -> Self {
        if player_count == 2 {
            Self::CommanderDuel
        } else {
            Self::CommanderMultiplayer
        }
    }
}

/// Closed Commander pairing declaration enum matching
/// `quorune/commander_pairing_model.py` verbatim (including Unicode em-dash U+2014).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
pub(crate) enum CommanderPairingKind {
    #[serde(rename = "partner")]
    Partner,
    #[serde(rename = "partner with")]
    PartnerWith,
    #[serde(rename = "choose a background")]
    ChooseABackground,
    #[serde(rename = "doctor's companion")]
    DoctorsCompanion,
    #[serde(rename = "partner\u{2014}character select")]
    PartnerCharacterSelect,
    #[serde(rename = "partner\u{2014}father & son")]
    PartnerFatherAndSon,
    #[serde(rename = "partner\u{2014}friends forever")]
    PartnerFriendsForever,
    #[serde(rename = "partner\u{2014}survivors")]
    PartnerSurvivors,
}

impl CommanderPairingKind {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Partner => "partner",
            Self::PartnerWith => "partner with",
            Self::ChooseABackground => "choose a background",
            Self::DoctorsCompanion => "doctor's companion",
            Self::PartnerCharacterSelect => "partner\u{2014}character select",
            Self::PartnerFatherAndSon => "partner\u{2014}father & son",
            Self::PartnerFriendsForever => "partner\u{2014}friends forever",
            Self::PartnerSurvivors => "partner\u{2014}survivors",
        }
    }

    pub(crate) fn parse_exact(value: &str) -> Option<Self> {
        match value {
            "partner" => Some(Self::Partner),
            "partner with" => Some(Self::PartnerWith),
            "choose a background" => Some(Self::ChooseABackground),
            "doctor's companion" => Some(Self::DoctorsCompanion),
            "partner\u{2014}character select" => Some(Self::PartnerCharacterSelect),
            "partner\u{2014}father & son" => Some(Self::PartnerFatherAndSon),
            "partner\u{2014}friends forever" => Some(Self::PartnerFriendsForever),
            "partner\u{2014}survivors" => Some(Self::PartnerSurvivors),
            _ => None,
        }
    }
}

/// Immutable printed color identity snapshot for a physical card.
///
/// Matches Python `IdentitySnapshot.from_dict`: exact keys `{"oracle_id", "printed"}`
/// (rejecting `chosen`, `designation`, `paragraph`, and any other extra keys),
/// canonical lowercase UUID `oracle_id` matching the owning card, and `printed`
/// strictly sorted in ascending ASCII order without duplicates over `{'B','G','R','U','W'}`
/// (matching Python `tuple(sorted(set(printed))) == printed`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub(crate) struct IdentitySnapshot {
    pub(crate) oracle_id: String,
    pub(crate) printed: Vec<char>,
}

impl IdentitySnapshot {
    /// Validate invariants against an owning card's `oracle_id`.
    pub(crate) fn is_valid(&self, expected_oracle_id: &str) -> bool {
        is_canonical_uuid(&self.oracle_id)
            && self.oracle_id == expected_oracle_id
            && is_sorted_unique_identity(&self.printed)
    }
}

/// Decoded state of `state.registered_identity_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum RegisteredIdentityMode {
    /// Absent or explicit `null` in historical checkpoints.
    HistoricalNone(MarkerPresence),
    /// Version `1`: registration snapshots are frozen for every physical commander.
    FrozenV1,
}

impl RegisteredIdentityMode {
    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::HistoricalNone(presence) => presence,
            Self::FrozenV1 => MarkerPresence::Version(1),
        }
    }
}

/// Strictly validated CR 213 printing marks (`printing.marks`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub(crate) struct VerifiedPrintingMarks {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) rarity: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) promotion: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) version: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) credit: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) legal: Option<String>,
}

impl VerifiedPrintingMarks {
    pub(crate) fn to_printing_marks(&self) -> PrintingMarks {
        PrintingMarks {
            rarity: self.rarity.clone(),
            promotion: self.promotion.clone(),
            version: self.version.clone(),
            credit: self.credit.clone(),
            legal: self.legal.clone(),
        }
    }

    fn is_empty(&self) -> bool {
        self.rarity.is_none()
            && self.promotion.is_none()
            && self.version.is_none()
            && self.credit.is_none()
            && self.legal.is_none()
    }
}

/// Strictly validated physical printing metadata (`cards.<id>.printing`).
///
/// Fails closed on explicit `null`, empty `{}`, duplicate/unknown keys, non-strings,
/// non-canonical `scryfall_id`, out-of-range lengths/counts, and malformed `marks`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub(crate) struct VerifiedPrinting {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) scryfall_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) set_code: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) collector_number: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) language: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) finish: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) provider_id: Option<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub(crate) faces: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) marks: Option<VerifiedPrintingMarks>,
}

impl VerifiedPrinting {
    pub(crate) fn to_card_printing(&self) -> CardPrinting {
        CardPrinting {
            scryfall_id: self.scryfall_id.clone(),
            set_code: self.set_code.clone(),
            collector_number: self.collector_number.clone(),
            language: self.language.clone(),
            finish: self.finish.clone(),
            provider_id: self.provider_id.clone(),
            faces: self.faces.clone(),
            marks: self
                .marks
                .as_ref()
                .map(VerifiedPrintingMarks::to_printing_marks),
        }
    }

    fn is_empty(&self) -> bool {
        self.scryfall_id.is_none()
            && self.set_code.is_none()
            && self.collector_number.is_none()
            && self.language.is_none()
            && self.finish.is_none()
            && self.provider_id.is_none()
            && self.faces.is_empty()
            && self.marks.is_none()
    }
}

/// Strictly validated `config` registration fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedConfigRegistration {
    pub(crate) raw_format_name: String,
    pub(crate) format: GameFormat,
    pub(crate) review_profile: CapabilityProfile,
    pub(crate) raw_profile: RawFormatProfile,
    pub(crate) effective_profile: ResolvedFormatProfile,
    pub(crate) max_players: u8,
}

/// Strictly validated per-card registration fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedCardRegistration {
    pub(crate) object_id: String,
    pub(crate) owner: String,
    pub(crate) oracle_id: String,
    pub(crate) printed_name: String,
    pub(crate) is_commander: bool,
    pub(crate) commander_designation_id: Option<String>,
    pub(crate) is_physical_card: bool,
    pub(crate) face_down: bool,
    pub(crate) zone: String,
    pub(crate) printing: Option<VerifiedPrinting>,
    pub(crate) initial_identity: Option<IdentitySnapshot>,
}

/// Whether `format` requires Commander-specific registration invariants
/// (non-empty physical commander bindings, pairing declarations for two
/// commanders, and frozen commander identity snapshots).
pub(crate) const fn requires_commander_registration(format: GameFormat) -> bool {
    matches!(format, GameFormat::Commander)
}

/// Complete verified registration projection extracted from a `VerifiedCheckpoint`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedRegistration {
    pub(crate) config: VerifiedConfigRegistration,
    pub(crate) deck_names: BTreeMap<String, String>,
    pub(crate) commander_oracle_ids: BTreeMap<String, Vec<String>>,
    /// Only seats with a present `commander_pairing` declaration are included;
    /// absent wire keys are omitted and explicit `null` is rejected as malformed.
    pub(crate) commander_pairings: BTreeMap<String, CommanderPairingKind>,
    pub(crate) identity_mode: RegisteredIdentityMode,
    pub(crate) cards: BTreeMap<String, VerifiedCardRegistration>,
}

impl VerifiedRegistration {
    /// Verify physical card names and non-token status against a pinned `Catalog`
    /// (matching `rules-runtime/src/game/state/legacy.rs`).
    pub(crate) fn validate_against_catalog(&self, catalog: &Catalog) -> io::Result<()> {
        for (object_id, card) in &self.cards {
            if !card.is_physical_card {
                continue;
            }
            let Some(definition) = catalog.card(&card.oracle_id) else {
                return Err(unsupported(&format!(
                    "state.cards.{object_id}.oracle_id"
                )));
            };
            if definition.token || definition.name != card.printed_name {
                return Err(unsupported(&format!(
                    "state.cards.{object_id}.printed_name"
                )));
            }
        }
        Ok(())
    }
}

/// Strict canonical lowercase UUID check (`8-4-4-4-12` lowercase ASCII hex),
/// matching `rules-runtime/src/game/artifacts/validation.rs::oracle_id`.
pub(crate) fn is_canonical_uuid(value: &str) -> bool {
    let mut components = value.split('-');
    [8usize, 4, 4, 4, 12].into_iter().all(|width| {
        components.next().is_some_and(|part| {
            part.len() == width
                && part
                    .bytes()
                    .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        })
    }) && components.next().is_none()
}

/// Read and validate all 11 registration fields from `verified` (and optionally
/// verify `manifest.format` parity when `manifest_format` is provided).
pub(crate) fn read_registration(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<VerifiedRegistration> {
    let turn_order = read_turn_order(verified)?;
    let seat_set: BTreeSet<&str> = turn_order.iter().map(String::as_str).collect();

    let identity_presence = read_checkpoint_marker(verified, REGISTERED_IDENTITY_VERSION_SPEC)?;
    validate_manifest_marker_parity(
        manifest_format,
        REGISTERED_IDENTITY_VERSION_SPEC.wire_name,
        REGISTERED_IDENTITY_VERSION_SPEC.path,
        identity_presence,
        false,
        None,
        &[1],
    )?;
    let identity_mode = match identity_presence {
        MarkerPresence::Version(1) => RegisteredIdentityMode::FrozenV1,
        MarkerPresence::Absent | MarkerPresence::Null => {
            RegisteredIdentityMode::HistoricalNone(identity_presence)
        }
        MarkerPresence::Version(_) => {
            return Err(unsupported(REGISTERED_IDENTITY_VERSION_SPEC.path));
        }
    };

    let config = read_config_registration(verified, turn_order.len(), manifest_format)?;
    let deck_names = read_deck_names(verified, &seat_set)?;
    let is_commander_format = requires_commander_registration(config.format);

    let commander_oracle_ids = if is_commander_format {
        read_commander_oracle_ids(verified, &seat_set)?
    } else {
        BTreeMap::new()
    };
    let commander_pairings = if is_commander_format {
        read_commander_pairings(verified, &turn_order, &seat_set, &commander_oracle_ids)?
    } else {
        BTreeMap::new()
    };

    let (cards, physical_commanders_by_seat, any_initial_identity) =
        read_cards_registration(verified, &seat_set)?;

    if is_commander_format {
        validate_commander_registration(
            &turn_order,
            &commander_oracle_ids,
            &commander_pairings,
            &physical_commanders_by_seat,
            &cards,
            identity_mode,
            any_initial_identity,
        )?;
    }

    Ok(VerifiedRegistration {
        config,
        deck_names,
        commander_oracle_ids,
        commander_pairings,
        identity_mode,
        cards,
    })
}

fn validate_commander_registration(
    turn_order: &[String],
    commander_oracle_ids: &BTreeMap<String, Vec<String>>,
    commander_pairings: &BTreeMap<String, CommanderPairingKind>,
    physical_commanders_by_seat: &BTreeMap<String, Vec<String>>,
    cards: &BTreeMap<String, VerifiedCardRegistration>,
    identity_mode: RegisteredIdentityMode,
    any_initial_identity: bool,
) -> io::Result<()> {
    // Frozen registration invariant: if registered_identity_version == 1 OR any card
    // carries initial_identity, every physical commander card must carry a valid initial_identity.
    let frozen =
        matches!(identity_mode, RegisteredIdentityMode::FrozenV1) || any_initial_identity;

    for seat in turn_order {
        let declared = commander_oracle_ids
            .get(seat)
            .ok_or_else(|| malformed("state.commander_oracle_ids"))?;
        let physical_ids = physical_commanders_by_seat
            .get(seat.as_str())
            .map(Vec::as_slice)
            .unwrap_or(&[]);

        // A Commander registration must declare and provide at least one physical commander.
        if declared.is_empty() || physical_ids.is_empty() {
            return Err(malformed(&format!("state.commander_oracle_ids.{seat}")));
        }

        // Exact multiset match between declared oracle_ids and physical commander cards
        // owned by `seat`, independent of JSON object key iteration order.
        let mut declared_sorted: Vec<&str> = declared.iter().map(String::as_str).collect();
        declared_sorted.sort_unstable();
        let mut physical_sorted: Vec<&str> = physical_ids
            .iter()
            .map(|object_id| {
                cards
                    .get(object_id)
                    .map(|card| card.oracle_id.as_str())
                    .ok_or_else(|| malformed("state.cards"))
            })
            .collect::<io::Result<Vec<_>>>()?;
        physical_sorted.sort_unstable();
        if declared_sorted != physical_sorted {
            return Err(malformed(&format!("state.commander_oracle_ids.{seat}")));
        }

        // Two commanders on a seat require a legal commander_pairing declaration.
        if declared.len() == MAX_COMMANDERS_PER_SEAT && !commander_pairings.contains_key(seat) {
            return Err(malformed(&format!("state.players.{seat}.commander_pairing")));
        }

        if frozen {
            for object_id in physical_ids {
                let card = cards
                    .get(object_id)
                    .ok_or_else(|| malformed("state.cards"))?;
                if matches!(identity_mode, RegisteredIdentityMode::FrozenV1)
                    && card.commander_designation_id.is_none()
                {
                    return Err(malformed(&format!(
                        "state.cards.{object_id}.commander_designation_id"
                    )));
                }
                let Some(snapshot) = &card.initial_identity else {
                    return Err(malformed(&format!(
                        "state.cards.{object_id}.initial_identity"
                    )));
                };
                if !snapshot.is_valid(&card.oracle_id) {
                    return Err(malformed(&format!(
                        "state.cards.{object_id}.initial_identity"
                    )));
                }
            }
        }
    }

    Ok(())
}

fn read_turn_order(verified: &VerifiedCheckpoint) -> io::Result<Vec<String>> {
    let raw = verified
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let seats = parse_exact_string_array(raw, "state.turn_order")?;
    if seats.len() < MIN_PLAYERS as usize {
        return Err(malformed("state.turn_order"));
    }
    if seats.len() > MAX_SUPPORTED_PLAYERS as usize {
        return Err(unsupported("state.turn_order"));
    }
    let mut seen = BTreeSet::new();
    for seat in &seats {
        if seat.trim().is_empty() || !seen.insert(seat.as_str()) {
            return Err(malformed("state.turn_order"));
        }
    }
    Ok(seats)
}

fn read_config_registration(
    verified: &VerifiedCheckpoint,
    seat_count: usize,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<VerifiedConfigRegistration> {
    let raw_config = verified
        .state_member("config")
        .ok_or_else(|| malformed("state.config"))?;
    let config_map = read_unique_raw_map(raw_config, "state.config")?;

    let raw_format_name = read_required_string(&config_map, "format_name", "state.config.format_name")?;
    if raw_format_name != "commander" {
        return Err(unsupported("state.config.format_name"));
    }
    let format = GameFormat::Commander;

    let review_profile_raw =
        read_required_string(&config_map, "review_profile", "state.config.review_profile")?;
    if review_profile_raw != "commander_review" {
        return Err(unsupported("state.config.review_profile"));
    }
    let review_profile = CapabilityProfile::CommanderReview;

    let profile_str = read_required_string(&config_map, "profile", "state.config.profile")?;
    let raw_profile = RawFormatProfile::parse_exact(&profile_str)
        .ok_or_else(|| unsupported("state.config.profile"))?;
    let expected_effective = ResolvedFormatProfile::for_player_count(seat_count);
    let effective_profile = match raw_profile {
        RawFormatProfile::Auto => expected_effective,
        RawFormatProfile::CommanderDuel => {
            if expected_effective != ResolvedFormatProfile::CommanderDuel {
                return Err(malformed("state.config.profile"));
            }
            ResolvedFormatProfile::CommanderDuel
        }
        RawFormatProfile::CommanderMultiplayer => {
            if expected_effective != ResolvedFormatProfile::CommanderMultiplayer {
                return Err(malformed("state.config.profile"));
            }
            ResolvedFormatProfile::CommanderMultiplayer
        }
    };

    let max_players_raw = config_map
        .get("max_players")
        .ok_or_else(|| malformed("state.config.max_players"))?;
    let max_players_u64 = parse_exact_u64(max_players_raw, "state.config.max_players")?;
    if max_players_u64 > MAX_SUPPORTED_PLAYERS {
        return Err(unsupported("state.config.max_players"));
    }
    if max_players_u64 < MIN_PLAYERS || max_players_u64 < seat_count as u64 {
        return Err(malformed("state.config.max_players"));
    }
    let max_players = u8::try_from(max_players_u64)
        .map_err(|_| malformed("state.config.max_players"))?;

    if let Some(format_map) = manifest_format {
        check_manifest_format_string(format_map, "name", "manifest.format.name", &raw_format_name)?;
        check_manifest_format_string(
            format_map,
            "review_profile",
            "manifest.format.review_profile",
            review_profile.name(),
        )?;
        check_manifest_format_string(
            format_map,
            "profile",
            "manifest.format.profile",
            effective_profile.as_str(),
        )?;
    }

    Ok(VerifiedConfigRegistration {
        raw_format_name,
        format,
        review_profile,
        raw_profile,
        effective_profile,
        max_players,
    })
}

fn check_manifest_format_string(
    format_map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
    expected: &str,
) -> io::Result<()> {
    let Some(raw) = format_map.get(key) else {
        return Ok(());
    };
    let actual = parse_exact_string(raw, path)?;
    if actual != expected {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_deck_names(
    verified: &VerifiedCheckpoint,
    seat_set: &BTreeSet<&str>,
) -> io::Result<BTreeMap<String, String>> {
    let raw = verified
        .state_member("deck_names")
        .ok_or_else(|| malformed("state.deck_names"))?;
    let map = read_unique_raw_map(raw, "state.deck_names")?;
    ensure_exact_seat_keys(&map, seat_set, "state.deck_names")?;
    let mut out = BTreeMap::new();
    for (seat, val) in map {
        let path = format!("state.deck_names.{seat}");
        let name = parse_exact_string(&val, &path)?;
        out.insert(seat, name);
    }
    Ok(out)
}

fn read_commander_oracle_ids(
    verified: &VerifiedCheckpoint,
    seat_set: &BTreeSet<&str>,
) -> io::Result<BTreeMap<String, Vec<String>>> {
    let raw = verified
        .state_member("commander_oracle_ids")
        .ok_or_else(|| malformed("state.commander_oracle_ids"))?;
    let map = read_unique_raw_map(raw, "state.commander_oracle_ids")?;
    ensure_exact_seat_keys(&map, seat_set, "state.commander_oracle_ids")?;
    let mut out = BTreeMap::new();
    for (seat, val) in map {
        let path = format!("state.commander_oracle_ids.{seat}");
        let ids = parse_exact_string_array(&val, &path)?;
        if ids.len() > MAX_COMMANDERS_PER_SEAT {
            return Err(malformed(&path));
        }
        for id in &ids {
            if !is_canonical_uuid(id) {
                return Err(malformed(&path));
            }
        }
        out.insert(seat, ids);
    }
    Ok(out)
}

fn read_commander_pairings(
    verified: &VerifiedCheckpoint,
    turn_order: &[String],
    seat_set: &BTreeSet<&str>,
    commander_oracle_ids: &BTreeMap<String, Vec<String>>,
) -> io::Result<BTreeMap<String, CommanderPairingKind>> {
    let raw_players = verified
        .state_member("players")
        .ok_or_else(|| malformed("state.players"))?;
    let players_map = read_unique_raw_map(raw_players, "state.players")?;
    ensure_exact_seat_keys(&players_map, seat_set, "state.players")?;

    let mut pairings = BTreeMap::new();
    for seat in turn_order {
        let path = format!("state.players.{seat}");
        let raw_player = players_map
            .get(seat)
            .ok_or_else(|| malformed(&path))?;
        let player_map = read_unique_raw_map(raw_player, &path)?;
        if let Some(raw_seat) = player_map.get("seat") {
            let declared_seat = parse_exact_string(raw_seat, &format!("{path}.seat"))?;
            if declared_seat != *seat {
                return Err(malformed(&format!("{path}.seat")));
            }
        }
        if let Some(raw_pairing) = player_map.get("commander_pairing") {
            let pairing_path = format!("{path}.commander_pairing");
            if is_json_null(raw_pairing) {
                return Err(malformed(&pairing_path));
            }
            let text = parse_exact_string(raw_pairing, &pairing_path)?;
            let kind = CommanderPairingKind::parse_exact(&text)
                .ok_or_else(|| malformed(&pairing_path))?;
            if commander_oracle_ids.get(seat).map(Vec::len) != Some(MAX_COMMANDERS_PER_SEAT) {
                return Err(malformed(&pairing_path));
            }
            pairings.insert(seat.clone(), kind);
        }
    }
    Ok(pairings)
}

type CardRegistrationScan = (
    BTreeMap<String, VerifiedCardRegistration>,
    BTreeMap<String, Vec<String>>,
    bool,
);

fn is_valid_commander_designation_for_owner(designation: &str, owner: &str) -> bool {
    let Some(rest) = designation
        .strip_prefix("cmd:")
        .or_else(|| designation.strip_prefix("commander:"))
    else {
        return false;
    };
    let Some(after_seat) = rest.strip_prefix(owner) else {
        return false;
    };
    let Some(suffix) = after_seat.strip_prefix(':') else {
        return false;
    };
    !suffix.trim().is_empty()
}

fn read_cards_registration(
    verified: &VerifiedCheckpoint,
    seat_set: &BTreeSet<&str>,
) -> io::Result<CardRegistrationScan> {
    let raw_cards = verified
        .state_member("cards")
        .ok_or_else(|| malformed("state.cards"))?;
    let card_entries = read_unique_raw_map(raw_cards, "state.cards")?;

    let mut cards = BTreeMap::new();
    let mut physical_commanders_by_seat: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut seen_designations: BTreeSet<String> = BTreeSet::new();
    let mut any_initial_identity = false;

    for (key, raw_card) in card_entries {
        let path = format!("state.cards.{key}");
        let card_map = read_unique_raw_map(&raw_card, &path)?;

        let object_id = read_required_string(&card_map, "object_id", &format!("{path}.object_id"))?;
        if object_id != key {
            return Err(malformed(&format!("{path}.object_id")));
        }

        let owner = read_required_string(&card_map, "owner", &format!("{path}.owner"))?;
        if !seat_set.contains(owner.as_str()) {
            return Err(malformed(&format!("{path}.owner")));
        }

        let zone = read_required_string(&card_map, "zone", &format!("{path}.zone"))?;
        if zone.trim().is_empty() {
            return Err(malformed(&format!("{path}.zone")));
        }

        let oracle_id = read_required_string(&card_map, "oracle_id", &format!("{path}.oracle_id"))?;
        if oracle_id.is_empty() {
            return Err(malformed(&format!("{path}.oracle_id")));
        }

        let printed_name =
            read_required_string(&card_map, "printed_name", &format!("{path}.printed_name"))?;
        if printed_name.trim().is_empty() {
            return Err(malformed(&format!("{path}.printed_name")));
        }

        let object_kind = match card_map.get("object_kind") {
            None => "card".to_owned(),
            Some(raw) => {
                if is_json_null(raw) {
                    return Err(malformed(&format!("{path}.object_kind")));
                }
                parse_exact_string(raw, &format!("{path}.object_kind"))?
            }
        };

        let is_token = match card_map.get("is_token") {
            None => false,
            Some(raw) => parse_exact_bool(raw, &format!("{path}.is_token"))?,
        };

        let face_down = match card_map.get("face_down") {
            None => false,
            Some(raw) => parse_exact_bool(raw, &format!("{path}.face_down"))?,
        };

        let is_commander = match card_map.get("is_commander") {
            Some(raw) => parse_exact_bool(raw, &format!("{path}.is_commander"))?,
            None => return Err(malformed(&format!("{path}.is_commander"))),
        };

        let is_physical_card = object_kind == "card" && !is_token;

        let commander_designation_id = match card_map.get("commander_designation_id") {
            None => None,
            Some(raw) if is_json_null(raw) => None,
            Some(raw) => {
                let designation_path = format!("{path}.commander_designation_id");
                let designation = parse_exact_string(raw, &designation_path)?;
                if designation.is_empty()
                    || !is_commander
                    || !is_physical_card
                    || !is_valid_commander_designation_for_owner(&designation, &owner)
                    || !seen_designations.insert(designation.clone())
                {
                    return Err(malformed(&designation_path));
                }
                Some(designation)
            }
        };

        let printing = match card_map.get("printing") {
            None => None,
            Some(raw) => Some(read_printing(raw, &format!("{path}.printing"))?),
        };

        let initial_identity = match card_map.get("initial_identity") {
            None => None,
            Some(raw) => {
                any_initial_identity = true;
                Some(read_identity_snapshot(
                    raw,
                    &oracle_id,
                    &format!("{path}.initial_identity"),
                )?)
            }
        };

        if is_physical_card && is_commander {
            if !is_canonical_uuid(&oracle_id) {
                return Err(malformed(&format!("{path}.oracle_id")));
            }
            physical_commanders_by_seat
                .entry(owner.clone())
                .or_default()
                .push(object_id.clone());
        }

        cards.insert(
            key,
            VerifiedCardRegistration {
                object_id,
                owner,
                oracle_id,
                printed_name,
                is_commander,
                commander_designation_id,
                is_physical_card,
                face_down,
                zone,
                printing,
                initial_identity,
            },
        );
    }

    Ok((cards, physical_commanders_by_seat, any_initial_identity))
}

fn read_identity_snapshot(
    raw: &RawValue,
    expected_oracle_id: &str,
    path: &str,
) -> io::Result<IdentitySnapshot> {
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != 2 || !map.contains_key("oracle_id") || !map.contains_key("printed") {
        return Err(malformed(path));
    }

    let oracle_id = parse_exact_string(&map["oracle_id"], &format!("{path}.oracle_id"))?;
    if !is_canonical_uuid(&oracle_id) || oracle_id != expected_oracle_id {
        return Err(malformed(&format!("{path}.oracle_id")));
    }

    let raw_printed = parse_exact_string_array(&map["printed"], &format!("{path}.printed"))?;
    let mut printed = Vec::with_capacity(raw_printed.len());
    for (index, item) in raw_printed.into_iter().enumerate() {
        let mut chars = item.chars();
        let (Some(ch), None) = (chars.next(), chars.next()) else {
            return Err(malformed(&format!("{path}.printed[{index}]")));
        };
        if !matches!(ch, 'W' | 'U' | 'B' | 'R' | 'G') {
            return Err(malformed(&format!("{path}.printed[{index}]")));
        }
        printed.push(ch);
    }
    if !is_sorted_unique_identity(&printed) {
        return Err(malformed(&format!("{path}.printed")));
    }

    Ok(IdentitySnapshot { oracle_id, printed })
}

fn is_sorted_unique_identity(printed: &[char]) -> bool {
    printed
        .iter()
        .all(|ch| matches!(ch, 'W' | 'U' | 'B' | 'R' | 'G'))
        && printed.windows(2).all(|pair| pair[0] < pair[1])
}

fn read_printing(raw: &RawValue, path: &str) -> io::Result<VerifiedPrinting> {
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let map = read_unique_raw_map(raw, path)?;
    if map.is_empty() {
        return Err(malformed(path));
    }

    let mut scryfall_id = None;
    let mut set_code = None;
    let mut collector_number = None;
    let mut language = None;
    let mut finish = None;
    let mut provider_id = None;
    let mut faces = Vec::new();
    let mut marks = None;

    for (key, value) in map {
        let field_path = format!("{path}.{key}");
        match key.as_str() {
            "scryfall_id" => {
                let text = parse_exact_string(&value, &field_path)?;
                if !is_canonical_uuid(&text) {
                    return Err(malformed(&field_path));
                }
                scryfall_id = Some(text);
            }
            "set_code" => {
                set_code = Some(read_printing_text(&value, MAX_SET_CODE_LEN, &field_path)?);
            }
            "collector_number" => {
                collector_number = Some(read_printing_text(
                    &value,
                    MAX_COLLECTOR_NUMBER_LEN,
                    &field_path,
                )?);
            }
            "language" => {
                language = Some(read_printing_text(&value, MAX_LANGUAGE_LEN, &field_path)?);
            }
            "finish" => {
                finish = Some(read_printing_text(&value, MAX_FINISH_LEN, &field_path)?);
            }
            "provider_id" => {
                provider_id = Some(read_printing_text(&value, MAX_PROVIDER_ID_LEN, &field_path)?);
            }
            "faces" => {
                let raw_faces = parse_exact_string_array(&value, &field_path)?;
                if raw_faces.is_empty() || raw_faces.len() > MAX_PRINTING_FACES {
                    return Err(malformed(&field_path));
                }
                for (index, face) in raw_faces.into_iter().enumerate() {
                    if !is_valid_printing_text(&face, MAX_FACE_NAME_LEN) {
                        return Err(malformed(&format!("{field_path}[{index}]")));
                    }
                    faces.push(face);
                }
            }
            "marks" => {
                marks = Some(read_printing_marks(&value, &field_path)?);
            }
            _ => return Err(malformed(&field_path)),
        }
    }

    let printing = VerifiedPrinting {
        scryfall_id,
        set_code,
        collector_number,
        language,
        finish,
        provider_id,
        faces,
        marks,
    };
    if printing.is_empty() {
        return Err(malformed(path));
    }
    Ok(printing)
}

fn read_printing_marks(raw: &RawValue, path: &str) -> io::Result<VerifiedPrintingMarks> {
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let map = read_unique_raw_map(raw, path)?;
    if map.is_empty() {
        return Err(malformed(path));
    }

    let mut rarity = None;
    let mut promotion = None;
    let mut version = None;
    let mut credit = None;
    let mut legal = None;

    for (key, value) in map {
        let field_path = format!("{path}.{key}");
        let text = read_printing_text(&value, MAX_PRINTING_MARK_LEN, &field_path)?;
        match key.as_str() {
            "rarity" => {
                if text.len() != 1 || !text.as_bytes()[0].is_ascii_alphabetic() {
                    return Err(malformed(&field_path));
                }
                rarity = Some(text);
            }
            "promotion" => {
                promotion = Some(text);
            }
            "version" => {
                version = Some(text);
            }
            "credit" => {
                if !has_valid_illustrator(&text) {
                    return Err(malformed(&field_path));
                }
                credit = Some(text);
            }
            "legal" => {
                if !has_valid_legal_notice(&text) {
                    return Err(malformed(&field_path));
                }
                legal = Some(text);
            }
            _ => return Err(malformed(&field_path)),
        }
    }

    let marks = VerifiedPrintingMarks {
        rarity,
        promotion,
        version,
        credit,
        legal,
    };
    if marks.is_empty() {
        return Err(malformed(path));
    }
    Ok(marks)
}

fn read_printing_text(raw: &RawValue, limit: usize, path: &str) -> io::Result<String> {
    let text = parse_exact_string(raw, path)?;
    if !is_valid_printing_text(&text, limit) {
        return Err(malformed(path));
    }
    Ok(text)
}

fn is_valid_printing_text(value: &str, limit: usize) -> bool {
    !value.is_empty()
        && value.trim() == value
        && value.chars().count() <= limit
        && !value.chars().any(is_non_printable_printing_char)
}

fn is_non_printable_printing_char(ch: char) -> bool {
    ch.is_control() || matches!(ch, '\u{2028}' | '\u{2029}' | '\u{200b}' | '\u{feff}')
}

fn has_valid_illustrator(credit: &str) -> bool {
    const PREFIXES: [&str; 3] = ["Illus.", "\u{1f58c}\u{fe0f}", "\u{1f58c}"];
    let Some(rest) = PREFIXES
        .iter()
        .find_map(|prefix| credit.strip_prefix(prefix))
    else {
        return false;
    };
    !rest.trim().is_empty() && !credit.chars().any(|ch| matches!(ch, '©' | '™' | '®'))
}

fn has_valid_legal_notice(legal: &str) -> bool {
    legal.chars().any(|ch| matches!(ch, '©' | '™' | '®'))
        && !legal.contains("Illus.")
        && !legal.contains('\u{1f58c}')
}

fn ensure_exact_seat_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    seat_set: &BTreeSet<&str>,
    path: &str,
) -> io::Result<()> {
    if map.len() != seat_set.len() || !map.keys().all(|key| seat_set.contains(key.as_str())) {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_required_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<String> {
    let raw = map.get(key).ok_or_else(|| malformed(path))?;
    parse_exact_string(raw, path)
}

fn parse_exact_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    let items: Vec<Box<RawValue>> =
        serde_json::from_str(text).map_err(|_| malformed(path))?;
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.into_iter().enumerate() {
        out.push(parse_exact_string(&item, &format!("{path}[{index}]"))?);
    }
    Ok(out)
}
