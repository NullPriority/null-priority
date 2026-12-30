//! Strict read-side admission validator for the 7 `schedule` version markers
//! (`4 GameState`, `3 GameConfig`) and 4->2 survivor pod lifecycle invariants:
//!
//! `GameState` markers:
//! - `priority_concession_stabilization_version`
//! - `elimination_event_publication_version`
//! - `post_resolution_priority_version`
//! - `departed_turn_boundary_version`
//!
//! `GameConfig` markers:
//! - `priority_special_actions_version`
//! - `mulligan_bottom_on_keep_version`
//! - `opening_draw_step_version`
//!
//! Shared parent wiring (`native_record.rs`, `dialect.rs`,
//! `native_record_state.rs`, and `rules-runtime`) stays exclusively with Codex.
//! This module avoids `serde_json::Value` catch-alls and parses strictly from
//! `RawValue` snippets via `crate::native_record::admission` helpers.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_i64,
    parse_exact_string, parse_exact_u64, read_checkpoint_marker, read_checkpoint_object,
    read_map_marker, read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Exact marker spec for `GameState.priority_concession_stabilization_version`.
/// Absent represents legacy `None`; explicit JSON `null` is rejected as malformed.
pub(crate) const PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "priority_concession_stabilization_version",
    "state.priority_concession_stabilization_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameState.elimination_event_publication_version`.
/// Absent represents legacy `None`; explicit JSON `null` is rejected as malformed.
pub(crate) const ELIMINATION_EVENT_PUBLICATION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "elimination_event_publication_version",
    "state.elimination_event_publication_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameState.post_resolution_priority_version`.
/// Absent represents legacy `None`; explicit JSON `null` is rejected as malformed.
pub(crate) const POST_RESOLUTION_PRIORITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "post_resolution_priority_version",
    "state.post_resolution_priority_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameState.departed_turn_boundary_version`.
/// `GameState.from_dict` coerces explicit JSON `null` to `None`, while
/// `manifest.format.departed_turn_boundary_version: null` is rejected during
/// provenance parity validation (`quorune/record_state_provenance.py:404-409`).
pub(crate) const DEPARTED_TURN_BOUNDARY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "departed_turn_boundary_version",
    "state.departed_turn_boundary_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameConfig.priority_special_actions_version`.
/// Absent represents legacy `None`; explicit JSON `null` is rejected as malformed.
pub(crate) const PRIORITY_SPECIAL_ACTIONS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "priority_special_actions_version",
    "config.priority_special_actions_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameConfig.mulligan_bottom_on_keep_version`.
/// Absent represents legacy `None` (immediate bottoming); explicit JSON `null`
/// is rejected as malformed.
///
/// Vanguard non-opening formats require `1` (`quorune/vanguard.py:77,129`).
///
/// NOTE: `native_record::dialect::ConfigMarker::MulliganBottomOnKeepVersion`
/// (`dialect.rs:120`) currently pins `None`, which rejects Vanguard's live `1`
/// until Codex updates `dialect.rs` to `Some(1)`.
pub(crate) const MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mulligan_bottom_on_keep_version",
    "config.mulligan_bottom_on_keep_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameConfig.opening_draw_step_version`.
/// Absent represents legacy `None`; explicit JSON `null` is rejected as malformed.
pub(crate) const OPENING_DRAW_STEP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "opening_draw_step_version",
    "config.opening_draw_step_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const MIN_POD_SEATS: usize = 2;
const MAX_POD_SEATS: usize = 6;

/// Strict binary version marker whose wire codec rejects explicit JSON `null`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BinaryVersion {
    Absent,
    V1,
}

impl BinaryVersion {
    pub(crate) fn from_presence(presence: MarkerPresence, path: &str) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(path)),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn is_enabled(self) -> bool {
        matches!(self, Self::V1)
    }
}

/// Preserved wire dialect for `GameState.departed_turn_boundary_version`.
/// State decoding accepts explicit JSON `null` as historical `None`, while
/// `manifest.format` strictly rejects explicit `null`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DepartedTurnVersion {
    Absent,
    ExplicitNullStateOnly,
    V1,
}

impl DepartedTurnVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::ExplicitNullStateOnly),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(DEPARTED_TURN_BOUNDARY_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::ExplicitNullStateOnly => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn is_enabled(self) -> bool {
        matches!(self, Self::V1)
    }
}

/// Validated `GameState` schedule markers and their companion seat anchors.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ScheduleStateMarkers {
    pub(crate) priority_concession_stabilization: BinaryVersion,
    pub(crate) elimination_event_publication: BinaryVersion,
    pub(crate) post_resolution_priority: BinaryVersion,
    pub(crate) departed_turn_boundary: DepartedTurnVersion,
    /// Requires `priority_concession_stabilization == BinaryVersion::V1`,
    /// membership in `turn_order`, and `in_game == false`.
    pub(crate) priority_concession_resume_from: Option<String>,
    /// Requires `post_resolution_priority == BinaryVersion::V1` and membership
    /// in `turn_order`.
    pub(crate) post_resolution_priority_seat: Option<String>,
}

/// Validated `GameConfig` schedule markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ScheduleConfigMarkers {
    pub(crate) priority_special_actions: BinaryVersion,
    pub(crate) mulligan_bottom_on_keep: BinaryVersion,
    pub(crate) opening_draw_step: BinaryVersion,
}

/// Validated read-side schedule admission payload preserving original roster
/// sizing (`roster_len = turn_order.len()`) alongside live/departed pod state.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ScheduleAdmissionInput {
    pub(crate) state_markers: ScheduleStateMarkers,
    pub(crate) config_markers: ScheduleConfigMarkers,
    pub(crate) turn_order: Vec<String>,
    /// Original roster length (`turn_order.len()`), never surviving `in_game` count.
    pub(crate) roster_len: usize,
    pub(crate) live_seats: Vec<String>,
    pub(crate) departed_seats: Vec<String>,
    pub(crate) eliminated_players: Vec<String>,
    pub(crate) departed_life: BTreeMap<String, i64>,
    pub(crate) game_over: bool,
    pub(crate) priority_player: Option<String>,
    pub(crate) priority_passes: Vec<String>,
    pub(crate) priority_epoch: u64,
}

impl ScheduleAdmissionInput {
    /// Observer departure snapshots are prepared only when
    /// `elimination_event_publication_version == 1` and at least two survivors remain.
    pub(crate) fn prepares_elimination_snapshot(&self) -> bool {
        self.state_markers.elimination_event_publication.is_enabled() && self.live_seats.len() >= 2
    }
}

/// Read and strictly validate all 7 `schedule` markers, manifest provenance
/// parity, companion seat anchors, and 4->2 survivor pod lifecycle invariants
/// without falling back to `serde_json::Value`.
pub(crate) fn read_schedule(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<ScheduleAdmissionInput> {
    let concession_presence =
        read_checkpoint_marker(verified, PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC)?;
    let priority_concession_stabilization = BinaryVersion::from_presence(
        concession_presence,
        PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC.path,
    )?;

    let elimination_presence =
        read_checkpoint_marker(verified, ELIMINATION_EVENT_PUBLICATION_VERSION_SPEC)?;
    let elimination_event_publication = BinaryVersion::from_presence(
        elimination_presence,
        ELIMINATION_EVENT_PUBLICATION_VERSION_SPEC.path,
    )?;

    let post_resolution_presence =
        read_checkpoint_marker(verified, POST_RESOLUTION_PRIORITY_VERSION_SPEC)?;
    let post_resolution_priority = BinaryVersion::from_presence(
        post_resolution_presence,
        POST_RESOLUTION_PRIORITY_VERSION_SPEC.path,
    )?;

    let departed_turn_presence =
        read_checkpoint_marker(verified, DEPARTED_TURN_BOUNDARY_VERSION_SPEC)?;
    let departed_turn_boundary = DepartedTurnVersion::from_presence(departed_turn_presence)?;

    // Manifest format rejects explicit `null` for all 4 state markers,
    // including `departed_turn_boundary_version`.
    validate_manifest_marker_parity(
        manifest_format,
        PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC.wire_name,
        PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC.path,
        concession_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        ELIMINATION_EVENT_PUBLICATION_VERSION_SPEC.wire_name,
        ELIMINATION_EVENT_PUBLICATION_VERSION_SPEC.path,
        elimination_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        POST_RESOLUTION_PRIORITY_VERSION_SPEC.wire_name,
        POST_RESOLUTION_PRIORITY_VERSION_SPEC.path,
        post_resolution_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        DEPARTED_TURN_BOUNDARY_VERSION_SPEC.wire_name,
        DEPARTED_TURN_BOUNDARY_VERSION_SPEC.path,
        departed_turn_presence,
        false,
        None,
        &[1],
    )?;

    let special_actions_presence =
        read_map_marker(config_raw, PRIORITY_SPECIAL_ACTIONS_VERSION_SPEC)?;
    let priority_special_actions = BinaryVersion::from_presence(
        special_actions_presence,
        PRIORITY_SPECIAL_ACTIONS_VERSION_SPEC.path,
    )?;

    let mulligan_bottom_presence =
        read_map_marker(config_raw, MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC)?;
    let mulligan_bottom_on_keep = BinaryVersion::from_presence(
        mulligan_bottom_presence,
        MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC.path,
    )?;

    let opening_draw_presence = read_map_marker(config_raw, OPENING_DRAW_STEP_VERSION_SPEC)?;
    let opening_draw_step = BinaryVersion::from_presence(
        opening_draw_presence,
        OPENING_DRAW_STEP_VERSION_SPEC.path,
    )?;

    let config_markers = ScheduleConfigMarkers {
        priority_special_actions,
        mulligan_bottom_on_keep,
        opening_draw_step,
    };

    let (turn_order, turn_order_set) = read_turn_order(verified)?;
    let roster_len = turn_order.len();

    let (live_seats, departed_seats, departed_set) =
        read_player_liveness(verified, &turn_order, &turn_order_set)?;

    let game_over = match verified.state_member("game_over") {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.game_over")?,
    };
    if !game_over && live_seats.len() < 2 {
        return Err(malformed("state.players"));
    }

    let eliminated_players =
        read_eliminated_players(verified, &turn_order_set, &departed_set)?;
    let departed_life = read_departed_life(verified, &departed_set)?;

    let priority_player =
        read_priority_player(verified, &turn_order_set, &departed_set)?;
    let priority_passes =
        read_priority_passes(verified, &turn_order_set, &departed_set)?;

    let priority_epoch = match verified.state_member("priority_epoch") {
        None => 0,
        Some(raw) => parse_exact_u64(raw, "state.priority_epoch")?,
    };

    let priority_concession_resume_from = read_concession_resume_from(
        verified,
        priority_concession_stabilization,
        &turn_order_set,
        &departed_set,
    )?;
    let post_resolution_priority_seat = read_post_resolution_priority_seat(
        verified,
        post_resolution_priority,
        &turn_order_set,
    )?;

    let state_markers = ScheduleStateMarkers {
        priority_concession_stabilization,
        elimination_event_publication,
        post_resolution_priority,
        departed_turn_boundary,
        priority_concession_resume_from,
        post_resolution_priority_seat,
    };

    Ok(ScheduleAdmissionInput {
        state_markers,
        config_markers,
        turn_order,
        roster_len,
        live_seats,
        departed_seats,
        eliminated_players,
        departed_life,
        game_over,
        priority_player,
        priority_passes,
        priority_epoch,
    })
}

fn read_turn_order(verified: &VerifiedCheckpoint) -> io::Result<(Vec<String>, BTreeSet<String>)> {
    let raw = verified
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let seats = read_string_array(raw, "state.turn_order")?;
    if !(MIN_POD_SEATS..=MAX_POD_SEATS).contains(&seats.len()) {
        return Err(malformed("state.turn_order"));
    }
    let mut seen = BTreeSet::new();
    for seat in &seats {
        if seat.is_empty() || seat.trim() != seat || !seen.insert(seat.clone()) {
            return Err(malformed("state.turn_order"));
        }
    }
    Ok((seats, seen))
}

fn read_player_liveness(
    verified: &VerifiedCheckpoint,
    turn_order: &[String],
    turn_order_set: &BTreeSet<String>,
) -> io::Result<(Vec<String>, Vec<String>, BTreeSet<String>)> {
    let players_map = read_checkpoint_object(verified, "players")?;
    if players_map.len() != turn_order.len() {
        return Err(malformed("state.players"));
    }
    for key in players_map.keys() {
        if !turn_order_set.contains(key) {
            return Err(malformed(&format!("state.players.{key}")));
        }
    }

    let mut live_seats = Vec::new();
    let mut departed_seats = Vec::new();
    let mut departed_set = BTreeSet::new();

    for seat in turn_order {
        let path = format!("state.players.{seat}");
        let raw_player = players_map
            .get(seat)
            .ok_or_else(|| malformed(&path))?;
        let player_map = read_unique_raw_map(raw_player, &path)?;

        if let Some(raw_seat) = player_map.get("seat").map(Box::as_ref) {
            let declared = parse_exact_string(raw_seat, &format!("{path}.seat"))?;
            if declared != *seat {
                return Err(malformed(&format!("{path}.seat")));
            }
        }

        let in_game_path = format!("{path}.in_game");
        let raw_in_game = player_map
            .get("in_game")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&in_game_path))?;
        if parse_exact_bool(raw_in_game, &in_game_path)? {
            live_seats.push(seat.clone());
        } else {
            departed_seats.push(seat.clone());
            departed_set.insert(seat.clone());
        }
    }

    Ok((live_seats, departed_seats, departed_set))
}

fn read_eliminated_players(
    verified: &VerifiedCheckpoint,
    turn_order_set: &BTreeSet<String>,
    departed_set: &BTreeSet<String>,
) -> io::Result<Vec<String>> {
    let Some(raw) = verified.state_member("eliminated_players") else {
        return if departed_set.is_empty() {
            Ok(Vec::new())
        } else {
            Err(malformed("state.eliminated_players"))
        };
    };
    let entries = read_string_array(raw, "state.eliminated_players")?;
    let mut seen = BTreeSet::new();
    for seat in &entries {
        if !turn_order_set.contains(seat) || !seen.insert(seat.clone()) {
            return Err(malformed("state.eliminated_players"));
        }
    }
    if seen != *departed_set {
        return Err(malformed("state.eliminated_players"));
    }
    Ok(entries)
}

fn read_departed_life(
    verified: &VerifiedCheckpoint,
    departed_set: &BTreeSet<String>,
) -> io::Result<BTreeMap<String, i64>> {
    let Some(raw) = verified.state_member("departed_life") else {
        return Ok(BTreeMap::new());
    };
    let raw_map = read_unique_raw_map(raw, "state.departed_life")?;
    let mut departed_life = BTreeMap::new();
    for (seat, raw_total) in raw_map {
        let path = format!("state.departed_life.{seat}");
        if !departed_set.contains(&seat) {
            return Err(malformed(&path));
        }
        let life = parse_exact_i64(&raw_total, &path)?;
        departed_life.insert(seat, life);
    }
    Ok(departed_life)
}

fn read_priority_player(
    verified: &VerifiedCheckpoint,
    turn_order_set: &BTreeSet<String>,
    departed_set: &BTreeSet<String>,
) -> io::Result<Option<String>> {
    let Some(raw) = verified.state_member("priority_player") else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let seat = parse_exact_string(raw, "state.priority_player")?;
    if !turn_order_set.contains(&seat) || departed_set.contains(&seat) {
        return Err(malformed("state.priority_player"));
    }
    Ok(Some(seat))
}

fn read_priority_passes(
    verified: &VerifiedCheckpoint,
    turn_order_set: &BTreeSet<String>,
    departed_set: &BTreeSet<String>,
) -> io::Result<Vec<String>> {
    let Some(raw) = verified.state_member("priority_passes") else {
        return Ok(Vec::new());
    };
    let passes = read_string_array(raw, "state.priority_passes")?;
    let mut seen = BTreeSet::new();
    for seat in &passes {
        if !turn_order_set.contains(seat)
            || departed_set.contains(seat)
            || !seen.insert(seat.clone())
        {
            return Err(malformed("state.priority_passes"));
        }
    }
    Ok(passes)
}

fn read_concession_resume_from(
    verified: &VerifiedCheckpoint,
    version: BinaryVersion,
    turn_order_set: &BTreeSet<String>,
    departed_set: &BTreeSet<String>,
) -> io::Result<Option<String>> {
    let Some(raw) = verified.state_member("priority_concession_resume_from") else {
        return Ok(None);
    };
    let seat = parse_exact_string(raw, "state.priority_concession_resume_from")?;
    if !version.is_enabled() || !turn_order_set.contains(&seat) || !departed_set.contains(&seat) {
        return Err(malformed("state.priority_concession_resume_from"));
    }
    Ok(Some(seat))
}

fn read_post_resolution_priority_seat(
    verified: &VerifiedCheckpoint,
    version: BinaryVersion,
    turn_order_set: &BTreeSet<String>,
) -> io::Result<Option<String>> {
    let Some(raw) = verified.state_member("post_resolution_priority_seat") else {
        return Ok(None);
    };
    let seat = parse_exact_string(raw, "state.post_resolution_priority_seat")?;
    if !version.is_enabled() || !turn_order_set.contains(&seat) {
        return Err(malformed("state.post_resolution_priority_seat"));
    }
    Ok(Some(seat))
}

fn read_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    let elements = serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))?;
    let mut out = Vec::with_capacity(elements.len());
    for element in elements {
        out.push(parse_exact_string(&element, path)?);
    }
    Ok(out)
}
