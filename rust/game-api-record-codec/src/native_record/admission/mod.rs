//! Shared strict admission parsing primitives for Game Record v3 checkpoints.
//!
//! Extracted from `null-priority-game-api` so marker decoding, exact literal
//! parsers, unique-key object readers, and test checkpoint builders live in
//! one place with zero duplicate parsing logic.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;
use std::io;

use serde::de::{DeserializeOwned, DeserializeSeed, MapAccess, Visitor};
use serde_json::{Value, value::RawValue};

use crate::native_record::dialect::{LegacyDialect, MarkerPresence};
use crate::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

/// Policy governing explicit JSON `null` on a version marker key.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum NullPolicy {
    /// Explicit `null` is malformed (`io::ErrorKind::InvalidData`).
    RejectMalformed,
    /// Explicit `null` is accepted as historical `None` while preserving
    /// `MarkerPresence::Null` for lossless wire inspection.
    AcceptAsNone,
}

/// Policy governing key omission on a version marker.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AbsentPolicy {
    /// Key omission is malformed (`io::ErrorKind::InvalidData`).
    RejectMalformed,
    /// Key omission represents historical `None` (`MarkerPresence::Absent`).
    AcceptAsNone,
}

/// Verified per-marker codec specification derived from the committed Python
/// producer/consumer code and `waves/state-first/coordinator/marker-codec.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MarkerSpec {
    pub wire_name: &'static str,
    pub path: &'static str,
    pub absent: AbsentPolicy,
    pub null: NullPolicy,
    pub supported: &'static [u64],
}

impl MarkerSpec {
    pub const fn new(
        wire_name: &'static str,
        path: &'static str,
        absent: AbsentPolicy,
        null: NullPolicy,
        supported: &'static [u64],
    ) -> Self {
        Self {
            wire_name,
            path,
            absent,
            null,
            supported,
        }
    }
}

/// Parse an exact JSON non-negative integer literal (no `bool`, string, float,
/// exponent, negative sign, leading zero other than `"0"`, or trailing junk).
/// Required because `serde_json` enables `arbitrary_precision`.
pub fn parse_exact_u64(raw: &RawValue, path: &str) -> io::Result<u64> {
    let text = raw.get().trim();
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return Err(malformed(path));
    }
    if text.len() > 1 && text.starts_with('0') {
        return Err(malformed(path));
    }
    text.parse::<u64>().map_err(|_| malformed(path))
}

/// Parse an exact JSON integer literal (allows `-` for negative ints, rejects
/// `bool`, string, float, exponent, leading zero).
pub fn parse_exact_i64(raw: &RawValue, path: &str) -> io::Result<i64> {
    let text = raw.get().trim();
    let digits = text.strip_prefix('-').unwrap_or(text);
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(malformed(path));
    }
    if (digits.len() > 1 && digits.starts_with('0')) || text == "-0" {
        return Err(malformed(path));
    }
    text.parse::<i64>().map_err(|_| malformed(path))
}

/// Parse an exact JSON boolean (`true` or `false`).
pub fn parse_exact_bool(raw: &RawValue, path: &str) -> io::Result<bool> {
    match raw.get().trim() {
        "true" => Ok(true),
        "false" => Ok(false),
        _ => Err(malformed(path)),
    }
}

/// Parse an exact JSON string.
pub fn parse_exact_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let text = raw.get().trim();
    if !text.starts_with('"') {
        return Err(malformed(path));
    }
    serde_json::from_str::<String>(text).map_err(|_| malformed(path))
}

/// Check whether a raw JSON snippet is literally `null`.
pub fn is_json_null(raw: &RawValue) -> bool {
    raw.get().trim() == "null"
}

/// Single boundary adapter between `admission` submodules and the parent
/// `native_record::dialect::LegacyDialect` / `game::rules_profile` owner
/// (`StateMarker`, `ConfigMarker`, `MarkerPresence`, `stock_wire_probe()`).
///
/// Marker decoding is owned once inside `LegacyDialect::decode_marker_raw` /
/// `LegacyDialect::decode_marker_for_spec` and routed through
/// `LegacyDialect::state_marker` and `LegacyDialect::config_marker`.
/// `rules_profile::ConfigMarker::MulliganBottomOnKeepVersion` pins `Some(1)`
/// in `rules-runtime/src/game/rules_profile.rs` and matches
/// `schedule::read::MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC` and
/// `native_record::opening`.
///
/// Error classification contract:
/// - `io::ErrorKind::InvalidData` (`malformed`): wrong JSON type, leading zero,
///   float/exponent/bool/string, forbidden key omission, forbidden explicit `null`,
///   or manifest/state provenance mismatch.
/// - `io::ErrorKind::Unsupported` (`unsupported`): syntactically valid unsigned
///   integer outside `spec.supported` (including unknown version numbers or `0`
///   where absent/null is the legacy encoding), or an unknown `*_version` key.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MarkerAdapterTarget {
    /// Wire marker belongs to `StateMarker` (`state.<wire_name>`).
    State,
    /// Wire marker belongs to `ConfigMarker` (`config.<wire_name>`).
    Config,
}

/// Checks whether a state marker name is registered in the parent
/// `native_record::dialect::LegacyDialect` table (single source of truth).
pub fn dialect_knows_state_marker(wire_name: &str) -> bool {
    LegacyDialect::knows_state_marker(wire_name)
}

/// Checks whether a config marker name is registered in the parent
/// `native_record::dialect::LegacyDialect` table (single source of truth).
pub fn dialect_knows_config_marker(wire_name: &str) -> bool {
    LegacyDialect::knows_config_marker(wire_name)
}

/// Read a marker strictly through the single coordinator adapter, rejecting
/// unregistered state or config marker names as `Unsupported` before decoding.
#[allow(dead_code)]
pub fn read_marker_via_adapter(
    target: MarkerAdapterTarget,
    raw: Option<&RawValue>,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    let known = match target {
        MarkerAdapterTarget::State => dialect_knows_state_marker(spec.wire_name),
        MarkerAdapterTarget::Config => dialect_knows_config_marker(spec.wire_name),
    };
    if !known {
        return Err(unsupported(spec.path));
    }
    read_marker_strict(raw, spec)
}

/// Strictly decode one version marker according to `spec` by delegating
/// through `LegacyDialect::decode_marker_for_spec` (`state_marker` /
/// `config_marker`) with zero duplicate marker parsing:
/// - `None` (absent): `MarkerPresence::Absent` or `InvalidData`
/// - `null`: `MarkerPresence::Null` or `InvalidData`
/// - non-integer / negative / bool / float / string: `InvalidData`
/// - integer in `spec.supported`: `MarkerPresence::Version(v)`
/// - integer outside `spec.supported` (including `0` or future): `Unsupported`
///
/// Note: codec acceptance of a historical integer does NOT grant operational
/// live-rules support — callers must gate execution explicitly on the decoded
/// dialect variant.
pub fn read_marker_strict(raw: Option<&RawValue>, spec: MarkerSpec) -> io::Result<MarkerPresence> {
    LegacyDialect::decode_marker_for_spec(
        raw,
        spec.wire_name,
        spec.path,
        spec.absent == AbsentPolicy::AcceptAsNone,
        spec.null == NullPolicy::AcceptAsNone,
        spec.supported,
    )
}

/// Read a version marker directly from a `VerifiedCheckpoint`.
pub fn read_checkpoint_marker(
    verified: &VerifiedCheckpoint,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    read_marker_strict(verified.state_member(spec.wire_name), spec)
}

/// Read a version marker directly from a `CheckpointDraft`.
pub fn read_draft_marker(
    draft: &CheckpointDraft<'_>,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    read_marker_strict(draft.state_member(spec.wire_name), spec)
}

/// Read a version marker from a raw JSON object map (e.g. `config` or `manifest.format`).
pub fn read_map_marker(
    map: &BTreeMap<String, Box<RawValue>>,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    read_marker_strict(map.get(spec.wire_name).map(Box::as_ref), spec)
}

/// Write a `MarkerPresence` back to a `CheckpointDraft` verbatim.
/// Note: per `marker-codec.json`, Python `to_dict` omits `None` markers; callers
/// that enforce canonical omission should pass `MarkerPresence::Absent` when
/// emitting stock-normalized checkpoints, or preserve the exact incoming presence
/// when auditing round-trips.
pub fn write_state_marker_presence(
    draft: &mut CheckpointDraft<'_>,
    wire_name: &str,
    presence: MarkerPresence,
) -> io::Result<()> {
    match presence {
        MarkerPresence::Absent => draft.remove(wire_name),
        MarkerPresence::Null => draft.set(wire_name, &Value::Null),
        MarkerPresence::Version(value) => draft.set(wire_name, &value),
    }
}

/// Write a `MarkerPresence` back to a mutable `config` map verbatim.
pub fn write_config_marker_presence(
    config: &mut BTreeMap<String, Value>,
    wire_name: &str,
    presence: MarkerPresence,
) {
    match presence {
        MarkerPresence::Absent => {
            config.remove(wire_name);
        }
        MarkerPresence::Null => {
            config.insert(wire_name.to_owned(), Value::Null);
        }
        MarkerPresence::Version(value) => {
            config.insert(wire_name.to_owned(), Value::from(value));
        }
    }
}

/// Validate that a manifest `format` marker matches the checkpoint state marker.
/// - `allow_manifest_null`: whether an explicit `null` key in `manifest.format` is legal
///   (normalizing to `missing_maps_to`, matching absent/null state markers).
/// - `missing_maps_to`: optional sentinel value (e.g. `Some(0)` or `Some(1)` for
///   `commander_damage_identity_version`) that an absent state/manifest key represents.
pub fn validate_manifest_marker_parity(
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
    wire_name: &str,
    path: &str,
    state_presence: MarkerPresence,
    allow_manifest_null: bool,
    missing_maps_to: Option<u64>,
    allowed_manifest_values: &[u64],
) -> io::Result<()> {
    let Some(format) = manifest_format else {
        return Ok(());
    };
    let state_effective = match state_presence {
        MarkerPresence::Absent | MarkerPresence::Null => missing_maps_to,
        MarkerPresence::Version(v) => Some(v),
    };
    let manifest_raw = format.get(wire_name).map(Box::as_ref);
    let manifest_effective = match manifest_raw {
        None => missing_maps_to,
        Some(raw) if is_json_null(raw) => {
            if allow_manifest_null {
                missing_maps_to
            } else {
                return Err(malformed(path));
            }
        }
        Some(raw) => {
            let v = parse_exact_u64(raw, path)?;
            if !allowed_manifest_values.contains(&v) {
                return Err(unsupported(path));
            }
            Some(v)
        }
    };
    if manifest_effective != state_effective {
        return Err(malformed(path));
    }
    Ok(())
}

/// Strictly deserialize a JSON object into `BTreeMap<String, Box<RawValue>>`,
/// rejecting duplicate keys (which `serde_json`'s default map deserializer
/// silently overwrites last-key-wins) and non-object inputs.
pub fn read_unique_raw_map(
    raw: &RawValue,
    path: &str,
) -> io::Result<BTreeMap<String, Box<RawValue>>> {
    struct UniqueMapVisitor;

    impl<'de> Visitor<'de> for UniqueMapVisitor {
        type Value = BTreeMap<String, Box<RawValue>>;

        fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
            formatter.write_str("a JSON object with unique keys")
        }

        fn visit_map<A>(self, mut map: A) -> Result<Self::Value, A::Error>
        where
            A: MapAccess<'de>,
        {
            let mut out = BTreeMap::new();
            while let Some((key, value)) = map.next_entry::<String, Box<RawValue>>()? {
                if out.insert(key, value).is_some() {
                    return Err(serde::de::Error::custom("duplicate JSON object key"));
                }
            }
            Ok(out)
        }
    }

    struct UniqueMapSeed;
    impl<'de> DeserializeSeed<'de> for UniqueMapSeed {
        type Value = BTreeMap<String, Box<RawValue>>;
        fn deserialize<D>(self, deserializer: D) -> Result<Self::Value, D::Error>
        where
            D: serde::Deserializer<'de>,
        {
            deserializer.deserialize_map(UniqueMapVisitor)
        }
    }

    let mut de = serde_json::Deserializer::from_str(raw.get());
    let out = UniqueMapSeed
        .deserialize(&mut de)
        .map_err(|_| malformed(path))?;
    de.end().map_err(|_| malformed(path))?;
    Ok(out)
}

/// Read a required JSON object member from a `VerifiedCheckpoint` with duplicate-key rejection.
pub fn read_checkpoint_object(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<BTreeMap<String, Box<RawValue>>> {
    let raw = verified.state_member(key).ok_or_else(|| malformed(key))?;
    read_unique_raw_map(raw, key)
}

/// Read a typed field from a raw JSON object map using `serde`, mapping errors to `malformed(path)`.
pub fn read_typed_field<T: DeserializeOwned>(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<T> {
    let raw = map.get(key).ok_or_else(|| malformed(path))?;
    serde_json::from_str(raw.get()).map_err(|_| malformed(path))
}

/// Validate a non-empty, whitespace-trimmed identifier (seat ID, object ID,
/// turn ID, counter name, or action key).
pub fn validate_trimmed_id(value: &str, path: &str) -> io::Result<()> {
    if value.is_empty() || value.trim() != value {
        return Err(malformed(path));
    }
    Ok(())
}

/// Validate that every key in `map` belongs to the closed `allowed` set.
pub fn validate_closed_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    allowed: &[&str],
    path: &str,
) -> io::Result<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(malformed(path));
        }
    }
    Ok(())
}

/// Parse an exact non-empty JSON string literal.
pub fn parse_exact_nonempty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

/// Read a required non-empty JSON string from an optional raw member.
pub fn read_required_string(raw: Option<&RawValue>, path: &str) -> io::Result<String> {
    let raw = raw.ok_or_else(|| malformed(path))?;
    parse_exact_nonempty_string(raw, path)
}

/// Read a required exact JSON `u64` from an optional raw member.
pub fn read_required_u64(raw: Option<&RawValue>, path: &str) -> io::Result<u64> {
    let raw = raw.ok_or_else(|| malformed(path))?;
    parse_exact_u64(raw, path)
}

/// Read an optional exact JSON `bool` with an explicit `null` policy.
pub fn read_optional_bool_strict(
    raw: Option<&RawValue>,
    path: &str,
    null: NullPolicy,
) -> io::Result<Option<bool>> {
    match raw {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => match null {
            NullPolicy::AcceptAsNone => Ok(None),
            NullPolicy::RejectMalformed => Err(malformed(path)),
        },
        Some(raw) => parse_exact_bool(raw, path).map(Some),
    }
}

/// Read an optional exact JSON `u64` with an explicit `null` policy.
pub fn read_optional_u64_strict(
    raw: Option<&RawValue>,
    path: &str,
    null: NullPolicy,
) -> io::Result<Option<u64>> {
    match raw {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => match null {
            NullPolicy::AcceptAsNone => Ok(None),
            NullPolicy::RejectMalformed => Err(malformed(path)),
        },
        Some(raw) => parse_exact_u64(raw, path).map(Some),
    }
}

/// Read an optional exact JSON `u32` with an explicit `null` policy.
pub fn read_optional_u32_strict(
    raw: Option<&RawValue>,
    path: &str,
    null: NullPolicy,
) -> io::Result<Option<u32>> {
    let Some(value) = read_optional_u64_strict(raw, path, null)? else {
        return Ok(None);
    };
    u32::try_from(value).map(Some).map_err(|_| malformed(path))
}

/// Read an optional exact JSON `i32` with an explicit `null` policy.
pub fn read_optional_i32_strict(
    raw: Option<&RawValue>,
    path: &str,
    null: NullPolicy,
) -> io::Result<Option<i32>> {
    match raw {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => match null {
            NullPolicy::AcceptAsNone => Ok(None),
            NullPolicy::RejectMalformed => Err(malformed(path)),
        },
        Some(raw) => {
            let value = parse_exact_i64(raw, path)?;
            i32::try_from(value).map(Some).map_err(|_| malformed(path))
        }
    }
}

/// Read an optional exact non-empty JSON string with an explicit `null` policy.
pub fn read_optional_nonempty_string(
    raw: Option<&RawValue>,
    path: &str,
    null: NullPolicy,
) -> io::Result<Option<String>> {
    match raw {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => match null {
            NullPolicy::AcceptAsNone => Ok(None),
            NullPolicy::RejectMalformed => Err(malformed(path)),
        },
        Some(raw) => parse_exact_nonempty_string(raw, path).map(Some),
    }
}

/// Strictly parse a JSON array into borrowed `&RawValue` elements, rejecting
/// non-arrays and trailing garbage.
pub fn read_raw_array<'a>(raw: &'a RawValue, path: &str) -> io::Result<Vec<&'a RawValue>> {
    let trimmed = raw.get().trim();
    if !trimmed.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<&'a RawValue>>(trimmed).map_err(|_| malformed(path))
}

/// Strictly parse a JSON array of exact strings.
pub fn read_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(parse_exact_string(item, path)?);
    }
    Ok(out)
}

/// Strictly parse a non-empty JSON array of unique, trimmed, non-empty seat IDs.
pub fn read_unique_seat_order(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen = BTreeSet::new();
    for item in items {
        let seat = parse_exact_string(item, path)?;
        validate_trimmed_id(&seat, path)?;
        if !seen.insert(seat.clone()) {
            return Err(malformed(path));
        }
        out.push(seat);
    }
    if out.is_empty() {
        return Err(malformed(path));
    }
    Ok(out)
}

/// Strictly parse an optional JSON array of objects, rejecting duplicate keys
/// within each element via `read_unique_raw_map`.
pub fn read_object_array_raw(
    raw: Option<&RawValue>,
    path: &str,
) -> io::Result<Vec<String>> {
    let Some(raw) = raw else {
        return Ok(Vec::new());
    };
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let _ = read_unique_raw_map(item, &item_path)?;
        out.push(item.get().to_owned());
    }
    Ok(out)
}

/// Strictly validate a counter-timestamp map against `timestamp_sequence` and
/// the positive counter snapshot.
pub fn read_counter_stamp_map_strict(
    raw_stamps: Option<&RawValue>,
    path: &str,
    timestamp_sequence: u64,
    snapshot: &BTreeMap<String, u64>,
) -> io::Result<BTreeMap<String, u64>> {
    let mut out = BTreeMap::new();
    let Some(raw) = raw_stamps else {
        return Ok(out);
    };
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let map = read_unique_raw_map(raw, path)?;
    for (name, raw_stamp) in map {
        validate_trimmed_id(&name, path)?;
        let stamp_path = format!("{path}.{name}");
        let stamp = parse_exact_u64(&raw_stamp, &stamp_path)?;
        if stamp == 0 || stamp > timestamp_sequence {
            return Err(malformed(&stamp_path));
        }
        let amount = snapshot.get(&name).copied().unwrap_or(0);
        if amount == 0 {
            return Err(malformed(&stamp_path));
        }
        out.insert(name, stamp);
    }
    Ok(out)
}

/// Validate `state.departed_life` against the set of departed (`!in_game`) seats.
pub fn read_departed_life_map(
    verified: &VerifiedCheckpoint,
    departed_seats: &BTreeSet<String>,
) -> io::Result<BTreeMap<String, i64>> {
    let Some(raw) = verified.state_member("departed_life") else {
        return Ok(BTreeMap::new());
    };
    let raw_map = read_unique_raw_map(raw, "state.departed_life")?;
    let mut departed_life = BTreeMap::new();
    for (seat, raw_total) in raw_map {
        let path = format!("state.departed_life.{seat}");
        if !departed_seats.contains(&seat) {
            return Err(malformed(&path));
        }
        let life = parse_exact_i64(&raw_total, &path)?;
        departed_life.insert(seat, life);
    }
    Ok(departed_life)
}

/// Read a required JSON object member from a `CheckpointDraft` with
/// duplicate-key rejection.
pub fn read_draft_object(
    draft: &CheckpointDraft<'_>,
    key: &str,
) -> io::Result<BTreeMap<String, Box<RawValue>>> {
    let raw = draft.state_member(key).ok_or_else(|| malformed(key))?;
    read_unique_raw_map(raw, key)
}

/// Decode a raw JSON object into `serde_json::Map<String, Value>` after
/// rejecting duplicate keys via `read_unique_raw_map`.
pub fn raw_object_to_value_map(
    raw: &RawValue,
    path: &str,
) -> io::Result<serde_json::Map<String, Value>> {
    let fields = read_unique_raw_map(raw, path)?;
    let mut obj = serde_json::Map::with_capacity(fields.len());
    for (field, raw_val) in fields {
        let value: Value = serde_json::from_str(raw_val.get())
            .map_err(|_| malformed(&format!("{path}.{field}")))?;
        obj.insert(field, value);
    }
    Ok(obj)
}

/// Write `Some(value)` to `draft`, or remove `key` when `None`.
pub fn set_or_remove_json<T: serde::Serialize>(
    draft: &mut CheckpointDraft<'_>,
    key: &str,
    value: Option<&T>,
) -> io::Result<()> {
    match value {
        Some(v) => draft.set(key, v),
        None => draft.remove(key),
    }
}

/// Validate a `{ "<decimal_turn>": <u64> }` map (rejecting duplicate keys,
/// leading zeros on multi-digit turn keys, and non-exact unsigned counts).
pub fn validate_turn_count_map(raw: &RawValue, path: &str) -> io::Result<()> {
    let turns_map = read_unique_raw_map(raw, path)?;
    for (turn_key, count_raw) in turns_map {
        let count_path = format!("{path}.{turn_key}");
        if turn_key.is_empty()
            || !turn_key.bytes().all(|b| b.is_ascii_digit())
            || (turn_key.len() > 1 && turn_key.starts_with('0'))
        {
            return Err(malformed(&count_path));
        }
        let _ = parse_exact_u64(&count_raw, &count_path)?;
    }
    Ok(())
}

/// Build an in-memory `VerifiedCheckpoint` from a raw JSON object of state members
/// by computing its canonical authoritative hash and running `record_state::decode_verified`.
#[cfg(any(test, feature = "test-support"))]
pub fn test_verified_from_json(state_json: &str) -> VerifiedCheckpoint {
    use _np_rules_native::canonical_wire::write_string;
    use std::io::Cursor;
    let members: BTreeMap<String, Box<RawValue>> =
        serde_json::from_str(state_json).expect("valid test state JSON object");
    let game_id: String =
        serde_json::from_str(members["game_id"].get()).expect("test state has game_id");
    // Match `record_state::history::authoritative_hash` normalization verbatim:
    // replace `events` with `[]`, `capabilities` with `{}`, and omit `monarch: null`.
    let mut hash_members = members.clone();
    hash_members.insert(
        "events".to_owned(),
        RawValue::from_string("[]".to_owned()).expect("empty array JSON"),
    );
    hash_members.insert(
        "capabilities".to_owned(),
        RawValue::from_string("{}".to_owned()).expect("empty object JSON"),
    );
    if hash_members
        .get("monarch")
        .is_some_and(|value| value.get() == "null")
    {
        hash_members.remove("monarch");
    }
    let mut canonical = String::from("{");
    for (idx, (name, value)) in hash_members.iter().enumerate() {
        if idx != 0 {
            canonical.push(',');
        }
        write_string(&mut canonical, name);
        canonical.push(':');
        crate::checkpoint_io::write_canonical_json(&mut canonical, value)
            .expect("canonicalize test state member");
    }
    canonical.push('}');
    let state_hash = crate::checkpoint_io::sha256_hex(canonical.as_bytes());
    let payload = format!(
        "{{\"schema_version\":{},\"kind\":\"authoritative-checkpoint\",\"state_hash\":\"{state_hash}\",\"state\":{state_json}}}\n",
        crate::record_layout::RECORD_SCHEMA_VERSION,
    );
    crate::record_state::decode_verified(payload.as_bytes(), &game_id, &state_hash, || {
        Ok(None::<Cursor<&[u8]>>)
    })
    .expect("test checkpoint JSON must decode via record_state::decode_verified")
}

/// Cold-reopen an encoded `CheckpointDraft` through the real `record_state::decode_verified`.
#[cfg(any(test, feature = "test-support"))]
pub fn test_reopen_encoded(
    encoded: &crate::EncodedCheckpoint,
    game_id: &str,
) -> io::Result<VerifiedCheckpoint> {
    use std::io::Cursor;
    crate::record_state::decode_verified(&encoded.bytes, game_id, &encoded.state_hash, || {
        Ok(None::<Cursor<&[u8]>>)
    })
}

/// Strictly parse a JSON array into owned `Box<RawValue>` elements, rejecting
/// non-arrays and trailing garbage.
pub fn read_raw_array_owned(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}

/// Strictly parse a JSON array of exact strings, reporting element-indexed
/// paths (`{path}[{idx}]`) on malformed elements.
pub fn parse_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_exact_string(item, &format!("{path}[{idx}]"))?);
    }
    Ok(out)
}

/// Read an optional exact JSON string, treating absent or explicit `null` as `None`.
pub fn read_optional_string(raw: Option<&RawValue>, path: &str) -> io::Result<Option<String>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    Ok(Some(parse_exact_string(raw, path)?))
}

/// Read `state.turn_order` as a non-empty array of unique, trimmed, non-empty seat IDs.
pub fn read_turn_order(verified: &VerifiedCheckpoint) -> io::Result<Vec<String>> {
    let raw = verified
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    read_unique_seat_order(raw, "state.turn_order")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::native_record::dialect::{ConfigMarker, StateMarker};

    fn raw(json: &str) -> Box<RawValue> {
        RawValue::from_string(json.to_owned()).expect("valid JSON snippet")
    }

    #[test]
    fn marker_strict_distinguishes_absent_null_historical_current_unsupported_and_malformed() {
        let hist_spec = MarkerSpec::new(
            "control_history_version",
            "state.control_history_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1, 2],
        );
        let strict_spec = MarkerSpec::new(
            "state_version",
            "state.state_version",
            AbsentPolicy::RejectMalformed,
            NullPolicy::RejectMalformed,
            &[3],
        );

        let null_raw = raw("null");
        let v1_raw = raw("1");
        let v2_raw = raw("2");
        let v3_raw = raw("3");
        let zero_raw = raw("0");
        let future_raw = raw("99");

        // Absent and explicit null remain distinct under AcceptAsNone.
        assert_eq!(read_marker_strict(None, hist_spec).unwrap(), MarkerPresence::Absent);
        assert_eq!(
            read_marker_strict(Some(null_raw.as_ref()), hist_spec).unwrap(),
            MarkerPresence::Null
        );
        // Supported historical and current values decode verbatim.
        assert_eq!(
            read_marker_strict(Some(v1_raw.as_ref()), hist_spec).unwrap(),
            MarkerPresence::Version(1)
        );
        assert_eq!(
            read_marker_strict(Some(v2_raw.as_ref()), hist_spec).unwrap(),
            MarkerPresence::Version(2)
        );
        // Zero and unknown integers are Unsupported, never defaulted.
        for bad_ver in [zero_raw.as_ref(), v3_raw.as_ref(), future_raw.as_ref()] {
            assert_eq!(
                read_marker_strict(Some(bad_ver), hist_spec).unwrap_err().kind(),
                io::ErrorKind::Unsupported
            );
        }
        // Non-canonical JSON literals are InvalidData.
        for bad_lit in ["\"2\"", "2.0", "true", "-1", "1e1"] {
            let bad = raw(bad_lit);
            assert_eq!(
                read_marker_strict(Some(bad.as_ref()), hist_spec)
                    .unwrap_err()
                    .kind(),
                io::ErrorKind::InvalidData,
                "bad literal {bad_lit}"
            );
        }
        // Leading-zero numbers are rejected by JSON parsing itself before marker decoding.
        assert!(RawValue::from_string("02".to_owned()).is_err());

        // Strict policy rejects both absence and explicit null as InvalidData.
        assert_eq!(
            read_marker_strict(None, strict_spec).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(
            read_marker_strict(Some(null_raw.as_ref()), strict_spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(
            read_marker_strict(Some(v3_raw.as_ref()), strict_spec).unwrap(),
            MarkerPresence::Version(3)
        );
        assert_eq!(
            read_marker_strict(Some(v2_raw.as_ref()), strict_spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn marker_adapter_and_dialect_registry_cover_all_78_markers() {
        assert_eq!(StateMarker::ALL.len(), 72);
        assert_eq!(ConfigMarker::ALL.len(), 6);
        for &marker in StateMarker::ALL {
            assert!(dialect_knows_state_marker(marker.wire_name()));
            assert!(!dialect_knows_config_marker(marker.wire_name()));
        }
        for &marker in ConfigMarker::ALL {
            assert!(dialect_knows_config_marker(marker.wire_name()));
            assert!(!dialect_knows_state_marker(marker.wire_name()));
        }

        let unknown = MarkerSpec::new(
            "mystery_future_version",
            "state.mystery_future_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1],
        );
        assert_eq!(
            read_marker_via_adapter(MarkerAdapterTarget::State, None, unknown)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
        assert_eq!(
            read_marker_via_adapter(MarkerAdapterTarget::Config, None, unknown)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );

        let cfg_spec = MarkerSpec::new(
            "mulligan_bottom_on_keep_version",
            "config.mulligan_bottom_on_keep_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1],
        );
        // Cross-table target fails closed as Unsupported.
        assert_eq!(
            read_marker_via_adapter(MarkerAdapterTarget::State, None, cfg_spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
        let one = raw("1");
        assert_eq!(
            read_marker_via_adapter(MarkerAdapterTarget::Config, Some(one.as_ref()), cfg_spec)
                .unwrap(),
            MarkerPresence::Version(1)
        );
    }

    #[test]
    fn manifest_parity_normalizes_allowed_null_to_missing_sentinel() {
        let mut fmt = BTreeMap::new();
        fmt.insert("control_history_version".to_owned(), raw("null"));

        // Allowed manifest null matches Absent/Null state when missing_maps_to is Some(0).
        validate_manifest_marker_parity(
            Some(&fmt),
            "control_history_version",
            "state.control_history_version",
            MarkerPresence::Absent,
            true,
            Some(0),
            &[0, 1, 2],
        )
        .unwrap();
        validate_manifest_marker_parity(
            Some(&fmt),
            "control_history_version",
            "state.control_history_version",
            MarkerPresence::Null,
            true,
            Some(0),
            &[0, 1, 2],
        )
        .unwrap();
        // Allowed manifest null still disagrees with an explicit Version(1) state.
        assert_eq!(
            validate_manifest_marker_parity(
                Some(&fmt),
                "control_history_version",
                "state.control_history_version",
                MarkerPresence::Version(1),
                true,
                Some(0),
                &[0, 1, 2],
            )
            .unwrap_err()
            .kind(),
            io::ErrorKind::InvalidData
        );
        // Disallowed manifest null is InvalidData.
        assert_eq!(
            validate_manifest_marker_parity(
                Some(&fmt),
                "control_history_version",
                "state.control_history_version",
                MarkerPresence::Absent,
                false,
                Some(0),
                &[0, 1, 2],
            )
            .unwrap_err()
            .kind(),
            io::ErrorKind::InvalidData
        );
        // Unsupported manifest integer is Unsupported.
        let mut bad_ver_fmt = BTreeMap::new();
        bad_ver_fmt.insert("control_history_version".to_owned(), raw("99"));
        assert_eq!(
            validate_manifest_marker_parity(
                Some(&bad_ver_fmt),
                "control_history_version",
                "state.control_history_version",
                MarkerPresence::Version(2),
                false,
                Some(0),
                &[0, 1, 2],
            )
            .unwrap_err()
            .kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn map_marker_and_config_writer_preserve_exact_presence() {
        let spec = MarkerSpec::new(
            "identical_trigger_order_version",
            "config.identical_trigger_order_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1, 2],
        );
        let mut raw_map = BTreeMap::new();
        assert_eq!(read_map_marker(&raw_map, spec).unwrap(), MarkerPresence::Absent);
        raw_map.insert("identical_trigger_order_version".to_owned(), raw("1"));
        assert_eq!(
            read_map_marker(&raw_map, spec).unwrap(),
            MarkerPresence::Version(1)
        );

        let mut cfg = BTreeMap::new();
        write_config_marker_presence(&mut cfg, spec.wire_name, MarkerPresence::Version(2));
        assert_eq!(cfg.get(spec.wire_name), Some(&Value::from(2u64)));
        write_config_marker_presence(&mut cfg, spec.wire_name, MarkerPresence::Null);
        assert_eq!(cfg.get(spec.wire_name), Some(&Value::Null));
        write_config_marker_presence(&mut cfg, spec.wire_name, MarkerPresence::Absent);
        assert!(!cfg.contains_key(spec.wire_name));
    }
}
