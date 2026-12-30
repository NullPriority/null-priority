//! Saved-game v3 admission, restoration, and replay modules for the 94 assigned
//! legacy fields under `private/gemini-native-1230`.
//!
//! Shared parent wiring (`native_record.rs`, `dialect.rs`, `native_record_state.rs`,
//! and `rules-runtime`) stays exclusively with Codex. All submodules reuse the
//! existing `VerifiedCheckpoint`, `CheckpointDraft`, `native_record_state`,
//! `native_record::dialect`, and `_quorune_rules_native::game` types without
//! introducing a second game state, Python callback, invented default, card-name
//! dispatch, or silent fallback.

use std::collections::BTreeMap;
use std::fmt;
use std::io;

use serde::de::{DeserializeOwned, DeserializeSeed, MapAccess, Visitor};
use serde_json::{Value, value::RawValue};

use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

/// Policy governing explicit JSON `null` on a version marker key.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum NullPolicy {
    /// Explicit `null` is malformed (`io::ErrorKind::InvalidData`).
    RejectMalformed,
    /// Explicit `null` is accepted as historical `None` while preserving
    /// `MarkerPresence::Null` for lossless wire inspection.
    AcceptAsNone,
}

/// Policy governing key omission on a version marker.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AbsentPolicy {
    /// Key omission is malformed (`io::ErrorKind::InvalidData`).
    RejectMalformed,
    /// Key omission represents historical `None` (`MarkerPresence::Absent`).
    AcceptAsNone,
}

/// Verified per-marker codec specification derived from the committed Python
/// producer/consumer code and `waves/state-first/coordinator/marker-codec.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct MarkerSpec {
    pub(crate) wire_name: &'static str,
    pub(crate) path: &'static str,
    pub(crate) absent: AbsentPolicy,
    pub(crate) null: NullPolicy,
    pub(crate) supported: &'static [u64],
}

impl MarkerSpec {
    pub(crate) const fn new(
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
pub(crate) fn parse_exact_u64(raw: &RawValue, path: &str) -> io::Result<u64> {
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
pub(crate) fn parse_exact_i64(raw: &RawValue, path: &str) -> io::Result<i64> {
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
pub(crate) fn parse_exact_bool(raw: &RawValue, path: &str) -> io::Result<bool> {
    match raw.get().trim() {
        "true" => Ok(true),
        "false" => Ok(false),
        _ => Err(malformed(path)),
    }
}

/// Parse an exact JSON string.
pub(crate) fn parse_exact_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let text = raw.get().trim();
    if !text.starts_with('"') {
        return Err(malformed(path));
    }
    serde_json::from_str::<String>(text).map_err(|_| malformed(path))
}

/// Check whether a raw JSON snippet is literally `null`.
pub(crate) fn is_json_null(raw: &RawValue) -> bool {
    raw.get().trim() == "null"
}

/// Single boundary adapter between `admission` submodules and the parent
/// `native_record::dialect::LegacyDialect` / future `game::rules_profile`
/// owner (`StateMarker`, `ConfigMarker`, `MarkerPresence`, `stock_wire_probe()`).
///
/// On issued base `ec8e46604fcd`, `LegacyDialect` keeps its maps private,
/// exposes only `knows_state_marker`, and rejects multi-version integers and
/// `ConfigMarker::MulliganBottomOnKeepVersion`. Once Codex integrates active W
/// (`game::rules_profile::{StateMarker, ConfigMarker, MarkerPresence}` and
/// typed `LegacyDialect` getters), replace the `read_marker_strict` dispatch
/// inside this single module rather than maintaining per-team version tables.
///
/// Error classification contract:
/// - `io::ErrorKind::InvalidData` (`malformed`): wrong JSON type, leading zero,
///   float/exponent/bool/string, forbidden key omission, forbidden explicit `null`,
///   or manifest/state provenance mismatch.
/// - `io::ErrorKind::Unsupported` (`unsupported`): syntactically valid unsigned
///   integer outside `spec.supported` (including unknown version numbers or `0`
///   where absent/null is the legacy encoding), or an unknown `*_version` key.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MarkerAdapterTarget {
    /// Wire marker belongs to `StateMarker` (`state.<wire_name>`).
    State,
    /// Wire marker belongs to `ConfigMarker` (`config.<wire_name>`).
    Config,
}

/// Checks whether a state marker name is registered in the parent
/// `native_record::dialect::LegacyDialect` table (single source of truth).
pub(crate) fn dialect_knows_state_marker(wire_name: &str) -> bool {
    crate::native_record::dialect::LegacyDialect::knows_state_marker(wire_name)
}

/// Read a marker strictly through the single coordinator adapter, rejecting
/// unregistered state marker names as `Unsupported` before decoding.
#[allow(dead_code)]
pub(crate) fn read_marker_via_adapter(
    target: MarkerAdapterTarget,
    raw: Option<&RawValue>,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    if target == MarkerAdapterTarget::State && !dialect_knows_state_marker(spec.wire_name) {
        return Err(unsupported(spec.path));
    }
    read_marker_strict(raw, spec)
}

/// Strictly decode one version marker according to `spec`:
/// - `None` (absent): `MarkerPresence::Absent` or `InvalidData`
/// - `null`: `MarkerPresence::Null` or `InvalidData`
/// - non-integer / negative / bool / float / string: `InvalidData`
/// - integer in `spec.supported`: `MarkerPresence::Version(v)`
/// - integer outside `spec.supported` (including `0` or future): `Unsupported`
///
/// Note: codec acceptance of a historical integer does NOT grant operational
/// live-rules support — callers must gate execution explicitly on the decoded
/// dialect variant.
pub(crate) fn read_marker_strict(raw: Option<&RawValue>, spec: MarkerSpec) -> io::Result<MarkerPresence> {
    let Some(raw) = raw else {
        return match spec.absent {
            AbsentPolicy::AcceptAsNone => Ok(MarkerPresence::Absent),
            AbsentPolicy::RejectMalformed => Err(malformed(spec.path)),
        };
    };
    if is_json_null(raw) {
        return match spec.null {
            NullPolicy::AcceptAsNone => Ok(MarkerPresence::Null),
            NullPolicy::RejectMalformed => Err(malformed(spec.path)),
        };
    }
    let value = parse_exact_u64(raw, spec.path)?;
    if spec.supported.contains(&value) {
        Ok(MarkerPresence::Version(value))
    } else {
        Err(unsupported(spec.path))
    }
}

/// Read a version marker directly from a `VerifiedCheckpoint`.
pub(crate) fn read_checkpoint_marker(
    verified: &VerifiedCheckpoint,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    read_marker_strict(verified.state_member(spec.wire_name), spec)
}

/// Read a version marker directly from a `CheckpointDraft`.
pub(crate) fn read_draft_marker(
    draft: &CheckpointDraft<'_>,
    spec: MarkerSpec,
) -> io::Result<MarkerPresence> {
    read_marker_strict(draft.state_member(spec.wire_name), spec)
}

/// Read a version marker from a raw JSON object map (e.g. `config` or `manifest.format`).
pub(crate) fn read_map_marker(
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
pub(crate) fn write_state_marker_presence(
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
pub(crate) fn write_config_marker_presence(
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
/// - `allow_manifest_null`: whether an explicit `null` key in `manifest.format` is legal.
/// - `missing_maps_to`: optional sentinel value (e.g. `Some(0)` or `Some(1)` for
///   `commander_damage_identity_version`) that an absent state/manifest key represents.
pub(crate) fn validate_manifest_marker_parity(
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
                None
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
pub(crate) fn read_unique_raw_map(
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
pub(crate) fn read_checkpoint_object(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<BTreeMap<String, Box<RawValue>>> {
    let raw = verified.state_member(key).ok_or_else(|| malformed(key))?;
    read_unique_raw_map(raw, key)
}

/// Read a typed field from a raw JSON object map using `serde`, mapping errors to `malformed(path)`.
pub(crate) fn read_typed_field<T: DeserializeOwned>(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<T> {
    let raw = map.get(key).ok_or_else(|| malformed(path))?;
    serde_json::from_str(raw.get()).map_err(|_| malformed(path))
}

/// Build an in-memory `VerifiedCheckpoint` from a raw JSON object of state members
/// by computing its canonical authoritative hash and running `record_state::decode_verified`.
#[cfg(test)]
pub(crate) fn test_verified_from_json(state_json: &str) -> VerifiedCheckpoint {
    use _quorune_rules_native::canonical_wire::write_string;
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
        crate::fingerprint::write_value(&mut canonical, value)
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
#[cfg(test)]
pub(crate) fn test_reopen_encoded(
    encoded: &crate::EncodedCheckpoint,
    game_id: &str,
) -> io::Result<VerifiedCheckpoint> {
    use std::io::Cursor;
    crate::record_state::decode_verified(&encoded.bytes, game_id, &encoded.state_hash, || {
        Ok(None::<Cursor<&[u8]>>)
    })
}

pub(crate) mod registration {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod identities {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod mana {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod casting {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod characteristics {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod combat {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod events {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod entry {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod abilities {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod schedule {
    pub(crate) mod read;
    pub(crate) mod write;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod continuations;
