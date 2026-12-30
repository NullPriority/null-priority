//! Strict read-side admission validator for the 10 `priority` continuation fields:
//!
//! `GameState`:
//! - `action_opportunities`
//! - `opportunity_sequence`
//! - `priority_concession_resume_from`
//! - `post_resolution_priority_seat`
//! - `mandatory_linked_loop`
//!
//! `GameConfig`:
//! - `priority_optimization`
//! - `auto_resolve_registered_semantics`
//! - `semantic_policy`
//! - `auto_pass_empty_priority`
//! - `manual_active_main_phase`
//!
//! Reuses `crate::native_record::admission` helpers,
//! `crate::native_record::admission::schedule::read` marker specs, and
//! `crate::native_record_state::{malformed, unsupported}`. Never leaks private
//! hand/library contents in error messages.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::{Value, json, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::schedule::read::{
    BinaryVersion, POST_RESOLUTION_PRIORITY_VERSION_SPEC,
    PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC,
};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_checkpoint_marker,
    read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

pub(crate) const ACTION_OPPORTUNITIES_FIELD: &str = "action_opportunities";
pub(crate) const OPPORTUNITY_SEQUENCE_FIELD: &str = "opportunity_sequence";
pub(crate) const PRIORITY_CONCESSION_RESUME_FROM_FIELD: &str = "priority_concession_resume_from";
pub(crate) const POST_RESOLUTION_PRIORITY_SEAT_FIELD: &str = "post_resolution_priority_seat";
pub(crate) const MANDATORY_LINKED_LOOP_FIELD: &str = "mandatory_linked_loop";

pub(crate) const CONFIG_PRIORITY_OPTIMIZATION_FIELD: &str = "priority_optimization";
pub(crate) const CONFIG_AUTO_RESOLVE_REGISTERED_SEMANTICS_FIELD: &str =
    "auto_resolve_registered_semantics";
pub(crate) const CONFIG_SEMANTIC_POLICY_FIELD: &str = "semantic_policy";
pub(crate) const CONFIG_AUTO_PASS_EMPTY_PRIORITY_FIELD: &str = "auto_pass_empty_priority";
pub(crate) const CONFIG_MANUAL_ACTIVE_MAIN_PHASE_FIELD: &str = "manual_active_main_phase";

const V1_LOOP_KEYS: &[&str] = &["anchor", "cursor", "distance", "schema_version", "stride"];
const V2_LOOP_KEYS: &[&str] = &[
    "anchor",
    "cursor",
    "distance",
    "family",
    "schema_version",
    "stride",
];

/// Proof family carried by an active version-2 `MandatoryLinkedLoopWatch`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum LoopWatchFamily {
    LinkedExile,
    ReceivedDamage,
}

impl LoopWatchFamily {
    pub(crate) const fn as_wire(self) -> &'static str {
        match self {
            Self::LinkedExile => "linked_exile",
            Self::ReceivedDamage => "received_damage",
        }
    }

    pub(crate) fn from_wire(value: &str) -> io::Result<Self> {
        match value {
            "linked_exile" => Ok(Self::LinkedExile),
            "received_damage" => Ok(Self::ReceivedDamage),
            _ => Err(malformed("state.mandatory_linked_loop.family")),
        }
    }
}

/// Strictly decoded Brent recurrence watch (`MandatoryLinkedLoopWatch`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LoopWatchWire {
    pub(crate) schema_version: u64,
    pub(crate) anchor: Option<String>,
    pub(crate) cursor: Option<String>,
    pub(crate) stride: u64,
    pub(crate) distance: u64,
    pub(crate) family: Option<LoopWatchFamily>,
}

impl LoopWatchWire {
    /// Returns `true` when the watch carries an active recurrence anchor.
    pub(crate) fn is_active(&self) -> bool {
        self.anchor.is_some()
    }

    /// Returns `true` when the watch is empty/neutral (no active progress).
    pub(crate) fn is_neutral(&self) -> bool {
        self.anchor.is_none()
            && self.cursor.is_none()
            && self.stride == 1
            && self.distance == 0
            && self.family.is_none()
    }

    /// Serialize verbatim to JSON, omitting `family` for schema version 1.
    pub(crate) fn to_json_value(&self) -> Value {
        if self.schema_version == 2 {
            json!({
                "schema_version": self.schema_version,
                "anchor": self.anchor,
                "cursor": self.cursor,
                "stride": self.stride,
                "distance": self.distance,
                "family": self.family.map(LoopWatchFamily::as_wire),
            })
        } else {
            json!({
                "schema_version": self.schema_version,
                "anchor": self.anchor,
                "cursor": self.cursor,
                "stride": self.stride,
                "distance": self.distance,
            })
        }
    }
}

/// The 5 `GameConfig` priority and semantic policy flags.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PriorityConfigFlags {
    pub(crate) priority_optimization: String,
    pub(crate) auto_resolve_registered_semantics: bool,
    pub(crate) semantic_policy: String,
    pub(crate) auto_pass_empty_priority: bool,
    pub(crate) manual_active_main_phase: bool,
}

/// Validated read-side admission payload for all 10 `priority` fields.
#[derive(Clone, Debug)]
pub(crate) struct AdmittedPriorityFields {
    /// Raw historical opportunity rows preserved losslessly (inline or external journal).
    pub(crate) action_opportunities: Vec<Box<RawValue>>,
    pub(crate) opportunity_count: usize,
    pub(crate) opportunity_sequence: u64,
    pub(crate) priority_concession_resume_from: Option<String>,
    pub(crate) post_resolution_priority_seat: Option<String>,
    pub(crate) mandatory_linked_loop: Option<LoopWatchWire>,
    pub(crate) config_flags: PriorityConfigFlags,
}

impl AdmittedPriorityFields {
    /// Compare raw JSON opportunity rows verbatim for round-trip parity.
    pub(crate) fn opportunity_raw_texts(&self) -> Vec<&str> {
        self.action_opportunities
            .iter()
            .map(|raw| raw.get().trim())
            .collect()
    }
}

/// Read and strictly validate all 10 `priority` continuation fields directly
/// from `RawValue` members of `verified`.
///
/// - Rejects explicit `null` for `priority_concession_resume_from` and
///   `post_resolution_priority_seat` (absent encodes `None`).
/// - Reuses `schedule::read` marker specs to enforce
///   `priority_concession_stabilization_version == 1` and
///   `post_resolution_priority_version == 1` prerequisites.
/// - Requires `priority_concession_resume_from` to be a departed seat
///   (`players_in_game[seat] == false`).
/// - Enforces `action_opportunities.len() == opportunity_sequence`.
/// - Validates Brent witness invariants (`stride` power of 2,
///   `0 <= distance < stride`, 64-hex lowercase `anchor`, v2 `family`).
pub(crate) fn read_priority_fields(
    verified: &VerifiedCheckpoint,
    seats: &[String],
    players_in_game: &BTreeMap<String, bool>,
) -> io::Result<AdmittedPriorityFields> {
    let seat_set: BTreeSet<&str> = seats.iter().map(String::as_str).collect();

    let action_opportunities = read_action_opportunities(verified)?;
    let opportunity_count = action_opportunities.len();
    let opportunity_sequence = read_opportunity_sequence(verified)?;
    if opportunity_count as u64 != opportunity_sequence {
        return Err(malformed("state.opportunity_sequence"));
    }

    let concession_version = BinaryVersion::from_presence(
        read_checkpoint_marker(verified, PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC)?,
        PRIORITY_CONCESSION_STABILIZATION_VERSION_SPEC.path,
    )?;
    let post_resolution_version = BinaryVersion::from_presence(
        read_checkpoint_marker(verified, POST_RESOLUTION_PRIORITY_VERSION_SPEC)?,
        POST_RESOLUTION_PRIORITY_VERSION_SPEC.path,
    )?;

    let priority_concession_resume_from = read_concession_resume_from(
        verified,
        concession_version,
        &seat_set,
        players_in_game,
    )?;
    let post_resolution_priority_seat = read_post_resolution_priority_seat(
        verified,
        post_resolution_version,
        &seat_set,
        players_in_game,
    )?;

    let mandatory_linked_loop = read_mandatory_linked_loop(verified)?;
    let config_flags = read_priority_config_flags(verified)?;

    Ok(AdmittedPriorityFields {
        action_opportunities,
        opportunity_count,
        opportunity_sequence,
        priority_concession_resume_from,
        post_resolution_priority_seat,
        mandatory_linked_loop,
        config_flags,
    })
}

fn read_action_opportunities(verified: &VerifiedCheckpoint) -> io::Result<Vec<Box<RawValue>>> {
    let Some(raw) = verified.state_member(ACTION_OPPORTUNITIES_FIELD) else {
        return Ok(Vec::new());
    };
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed("state.action_opportunities"));
    }
    let rows = serde_json::from_str::<Vec<Box<RawValue>>>(text)
        .map_err(|_| malformed("state.action_opportunities"))?;
    for row in &rows {
        // Validate each historical row is a well-formed JSON object with unique
        // keys without copying or exposing private contents in error strings.
        let _ = read_unique_raw_map(row, "state.action_opportunities")?;
    }
    Ok(rows)
}

fn read_opportunity_sequence(verified: &VerifiedCheckpoint) -> io::Result<u64> {
    let Some(raw) = verified.state_member(OPPORTUNITY_SEQUENCE_FIELD) else {
        return Ok(0);
    };
    parse_exact_u64(raw, "state.opportunity_sequence")
}

fn read_concession_resume_from(
    verified: &VerifiedCheckpoint,
    version: BinaryVersion,
    seat_set: &BTreeSet<&str>,
    players_in_game: &BTreeMap<String, bool>,
) -> io::Result<Option<String>> {
    let Some(raw) = verified.state_member(PRIORITY_CONCESSION_RESUME_FROM_FIELD) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Err(malformed("state.priority_concession_resume_from"));
    }
    let seat = parse_exact_string(raw, "state.priority_concession_resume_from")?;
    if !version.is_enabled() || !seat_set.contains(seat.as_str()) {
        return Err(malformed("state.priority_concession_resume_from"));
    }
    match players_in_game.get(&seat) {
        Some(false) => Ok(Some(seat)),
        _ => Err(malformed("state.priority_concession_resume_from")),
    }
}

fn read_post_resolution_priority_seat(
    verified: &VerifiedCheckpoint,
    version: BinaryVersion,
    seat_set: &BTreeSet<&str>,
    players_in_game: &BTreeMap<String, bool>,
) -> io::Result<Option<String>> {
    let Some(raw) = verified.state_member(POST_RESOLUTION_PRIORITY_SEAT_FIELD) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Err(malformed("state.post_resolution_priority_seat"));
    }
    let seat = parse_exact_string(raw, "state.post_resolution_priority_seat")?;
    if !version.is_enabled() || !seat_set.contains(seat.as_str()) {
        return Err(malformed("state.post_resolution_priority_seat"));
    }
    if players_in_game.get(&seat) == Some(&false) {
        return Err(malformed("state.post_resolution_priority_seat"));
    }
    Ok(Some(seat))
}

fn read_mandatory_linked_loop(verified: &VerifiedCheckpoint) -> io::Result<Option<LoopWatchWire>> {
    let Some(raw) = verified.state_member(MANDATORY_LINKED_LOOP_FIELD) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let map = read_unique_raw_map(raw, "state.mandatory_linked_loop")?;
    let schema_raw = map
        .get("schema_version")
        .map(Box::as_ref)
        .ok_or_else(|| malformed("state.mandatory_linked_loop.schema_version"))?;
    let schema_version = parse_exact_u64(schema_raw, "state.mandatory_linked_loop.schema_version")?;
    let expected_keys = match schema_version {
        1 => V1_LOOP_KEYS,
        2 => V2_LOOP_KEYS,
        _ => return Err(unsupported("state.mandatory_linked_loop.schema_version")),
    };
    check_exact_keys(&map, expected_keys, "state.mandatory_linked_loop")?;

    let anchor = read_optional_string(&map, "anchor", "state.mandatory_linked_loop.anchor")?;
    let cursor = read_optional_string(&map, "cursor", "state.mandatory_linked_loop.cursor")?;
    let stride_raw = map
        .get("stride")
        .map(Box::as_ref)
        .ok_or_else(|| malformed("state.mandatory_linked_loop.stride"))?;
    let stride = parse_exact_u64(stride_raw, "state.mandatory_linked_loop.stride")?;
    let distance_raw = map
        .get("distance")
        .map(Box::as_ref)
        .ok_or_else(|| malformed("state.mandatory_linked_loop.distance"))?;
    let distance = parse_exact_u64(distance_raw, "state.mandatory_linked_loop.distance")?;
    let family = if schema_version == 2 {
        match read_optional_string(&map, "family", "state.mandatory_linked_loop.family")? {
            Some(value) => Some(LoopWatchFamily::from_wire(&value)?),
            None => None,
        }
    } else {
        None
    };

    let watch = LoopWatchWire {
        schema_version,
        anchor,
        cursor,
        stride,
        distance,
        family,
    };
    validate_loop_watch(&watch)?;
    Ok(Some(watch))
}

pub(crate) fn validate_loop_watch(watch: &LoopWatchWire) -> io::Result<()> {
    match watch.schema_version {
        1 | 2 => {}
        _ => return Err(unsupported("state.mandatory_linked_loop.schema_version")),
    }
    if watch.anchor.is_none() {
        if !watch.is_neutral() {
            return Err(malformed("state.mandatory_linked_loop"));
        }
        return Ok(());
    }
    let anchor = watch.anchor.as_deref().unwrap_or_default();
    if anchor.len() != 64
        || !anchor
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(malformed("state.mandatory_linked_loop.anchor"));
    }
    let Some(cursor) = watch.cursor.as_deref() else {
        return Err(malformed("state.mandatory_linked_loop.cursor"));
    };
    if cursor.is_empty() {
        return Err(malformed("state.mandatory_linked_loop.cursor"));
    }
    if watch.stride < 1 || !watch.stride.is_power_of_two() {
        return Err(malformed("state.mandatory_linked_loop.stride"));
    }
    if watch.distance >= watch.stride {
        return Err(malformed("state.mandatory_linked_loop.distance"));
    }
    if watch.schema_version == 2 {
        if watch.family.is_none() {
            return Err(malformed("state.mandatory_linked_loop.family"));
        }
    } else if watch.family.is_some() {
        return Err(malformed("state.mandatory_linked_loop.family"));
    }
    Ok(())
}

fn read_priority_config_flags(verified: &VerifiedCheckpoint) -> io::Result<PriorityConfigFlags> {
    let raw = verified
        .state_member("config")
        .ok_or_else(|| malformed("config"))?;
    let config = read_unique_raw_map(raw, "config")?;

    let priority_optimization = parse_exact_string(
        config
            .get(CONFIG_PRIORITY_OPTIMIZATION_FIELD)
            .map(Box::as_ref)
            .ok_or_else(|| malformed("config.priority_optimization"))?,
        "config.priority_optimization",
    )?;
    if priority_optimization.is_empty() {
        return Err(malformed("config.priority_optimization"));
    }
    let auto_resolve_registered_semantics = parse_exact_bool(
        config
            .get(CONFIG_AUTO_RESOLVE_REGISTERED_SEMANTICS_FIELD)
            .map(Box::as_ref)
            .ok_or_else(|| malformed("config.auto_resolve_registered_semantics"))?,
        "config.auto_resolve_registered_semantics",
    )?;
    let semantic_policy = parse_exact_string(
        config
            .get(CONFIG_SEMANTIC_POLICY_FIELD)
            .map(Box::as_ref)
            .ok_or_else(|| malformed("config.semantic_policy"))?,
        "config.semantic_policy",
    )?;
    if semantic_policy.is_empty() {
        return Err(malformed("config.semantic_policy"));
    }
    let auto_pass_empty_priority = parse_exact_bool(
        config
            .get(CONFIG_AUTO_PASS_EMPTY_PRIORITY_FIELD)
            .map(Box::as_ref)
            .ok_or_else(|| malformed("config.auto_pass_empty_priority"))?,
        "config.auto_pass_empty_priority",
    )?;
    let manual_active_main_phase = parse_exact_bool(
        config
            .get(CONFIG_MANUAL_ACTIVE_MAIN_PHASE_FIELD)
            .map(Box::as_ref)
            .ok_or_else(|| malformed("config.manual_active_main_phase"))?,
        "config.manual_active_main_phase",
    )?;

    Ok(PriorityConfigFlags {
        priority_optimization,
        auto_resolve_registered_semantics,
        semantic_policy,
        auto_pass_empty_priority,
        manual_active_main_phase,
    })
}

fn read_optional_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<String>> {
    let raw = map.get(key).map(Box::as_ref).ok_or_else(|| malformed(path))?;
    if is_json_null(raw) {
        return Ok(None);
    }
    parse_exact_string(raw, path).map(Some)
}

fn check_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() {
        return Err(malformed(path));
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(malformed(path));
        }
    }
    Ok(())
}
