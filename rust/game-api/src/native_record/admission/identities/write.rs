//! Projection, monotonic counter updates, and round-trip verification for the
//! 9 `identities` fields.
//!
//! Never coerces version markers (`Absent`, `Null`, `Version(v)`), never drops
//! untouched `ref_counters` keys, never invents defaults, and fails closed on
//! overflow or round-trip drift.

use std::collections::BTreeMap;
use std::io;

use serde_json::value::RawValue;

use crate::native_record::admission::write_state_marker_presence;
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    CONTROL_HISTORY_VERSION_SPEC, ControlHistoryDialect, ObjectKindPresence,
    PERMANENT_ENTRY_IDENTITY_VERSION_SPEC, PREDEFINED_TOKEN_NAME_VERSION_SPEC,
    PermanentEntryDialect, STATE_VERSION_SPEC, StockObjectKind, TOKEN_COPY_VALUE_VERSION_SPEC,
    ToggleVersion, ValidatedCardIdentity, ValidatedIdentities, read_identities,
};

/// Lossless checkpoint projection of the 5 identity/schema version markers,
/// the complete `ref_counters` map, and every admitted object identity.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct IdentityProjection {
    pub(crate) game_id: String,
    pub(crate) state_version: MarkerPresence,
    pub(crate) control_history_version: MarkerPresence,
    pub(crate) permanent_entry_identity_version: MarkerPresence,
    pub(crate) token_copy_value_version: MarkerPresence,
    pub(crate) predefined_token_name_version: MarkerPresence,
    pub(crate) ref_counters: BTreeMap<String, u64>,
    pub(crate) objects: BTreeMap<String, ValidatedCardIdentity>,
}

fn control_history_presence(dialect: ControlHistoryDialect) -> MarkerPresence {
    match dialect {
        ControlHistoryDialect::LegacyAbsent => MarkerPresence::Absent,
        ControlHistoryDialect::LegacyNull => MarkerPresence::Null,
        ControlHistoryDialect::V1Timestamps => MarkerPresence::Version(1),
        ControlHistoryDialect::V2LayerCustody => MarkerPresence::Version(2),
    }
}

fn permanent_entry_presence(dialect: PermanentEntryDialect) -> MarkerPresence {
    match dialect {
        PermanentEntryDialect::LegacyAbsent => MarkerPresence::Absent,
        PermanentEntryDialect::V1Successor => MarkerPresence::Version(1),
    }
}

fn toggle_version_presence(version: ToggleVersion) -> MarkerPresence {
    match version {
        ToggleVersion::Absent => MarkerPresence::Absent,
        ToggleVersion::Null => MarkerPresence::Null,
        ToggleVersion::V1 => MarkerPresence::Version(1),
    }
}

fn check_state_version_supported(presence: MarkerPresence) -> io::Result<()> {
    match presence {
        MarkerPresence::Version(v) if STATE_VERSION_SPEC.supported.contains(&v) => Ok(()),
        MarkerPresence::Version(_) => Err(unsupported(STATE_VERSION_SPEC.path)),
        MarkerPresence::Absent | MarkerPresence::Null => Err(malformed(STATE_VERSION_SPEC.path)),
    }
}

fn verify_object_identity_match(
    expected: &ValidatedCardIdentity,
    actual: &ValidatedCardIdentity,
) -> io::Result<()> {
    if actual.object_id != expected.object_id {
        return Err(malformed("cards.object_id"));
    }
    if actual.public_ref != expected.public_ref {
        return Err(malformed("cards.ref"));
    }
    if actual.kind != expected.kind || actual.is_token != expected.is_token {
        return Err(malformed("cards.object_kind"));
    }
    let presence_matches = match (expected.kind_presence, actual.kind_presence) {
        (ObjectKindPresence::AbsentDefaultCard, ObjectKindPresence::AbsentDefaultCard) => {
            expected.kind == StockObjectKind::Card
        }
        (ObjectKindPresence::Explicit(a), ObjectKindPresence::Explicit(b)) => a == b,
        _ => false,
    };
    if !presence_matches {
        return Err(malformed("cards.object_kind"));
    }
    Ok(())
}

/// Build an exact `IdentityProjection` from validated `read_identities` output
/// without rewriting any marker presence or dropping any counter key.
pub(crate) fn from_verified(verified: ValidatedIdentities) -> IdentityProjection {
    IdentityProjection {
        game_id: verified.game_id,
        state_version: MarkerPresence::Version(verified.state_version),
        control_history_version: control_history_presence(verified.control_history),
        permanent_entry_identity_version: permanent_entry_presence(
            verified.permanent_entry_identity,
        ),
        token_copy_value_version: toggle_version_presence(verified.token_copy_value),
        predefined_token_name_version: toggle_version_presence(verified.predefined_token_name),
        ref_counters: verified.ref_counters.counters().clone(),
        objects: verified.objects,
    }
}

/// Compute the stack-to-battlefield `zone_change_counter` under the admitted
/// `permanent_entry_identity_version` dialect.
pub(crate) fn permanent_entry_counter(
    stack_counter: u64,
    dialect: PermanentEntryDialect,
) -> io::Result<u64> {
    match dialect {
        PermanentEntryDialect::V1Successor => stack_counter
            .checked_add(1)
            .ok_or_else(|| malformed("card.zone_change_counter")),
        PermanentEntryDialect::LegacyAbsent => Ok(stack_counter),
    }
}

/// Monotonically advance `counters[prefix]` by `delta` with overflow checking,
/// rejecting empty or whitespace-bearing prefixes and preserving every other
/// key verbatim.
pub(crate) fn advance_ref_counters(
    counters: &mut BTreeMap<String, u64>,
    prefix: &str,
    delta: u64,
) -> io::Result<u64> {
    if prefix.is_empty() || prefix.chars().any(char::is_whitespace) {
        return Err(malformed("ref_counters"));
    }
    let current = counters.get(prefix).copied().unwrap_or(0);
    let next = current
        .checked_add(delta)
        .ok_or_else(|| malformed("ref_counters"))?;
    if delta > 0 || counters.contains_key(prefix) {
        counters.insert(prefix.to_owned(), next);
    }
    Ok(next)
}

/// Explicitly write all 5 identity/schema version markers and `ref_counters`
/// onto `draft`, preserving exact `Absent`, `Null`, or `Version(v)` shapes
/// and every pre-existing counter key.
pub(crate) fn apply_to_draft(
    projection: &IdentityProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    check_state_version_supported(projection.state_version)?;
    write_state_marker_presence(
        draft,
        STATE_VERSION_SPEC.wire_name,
        projection.state_version,
    )?;
    write_state_marker_presence(
        draft,
        CONTROL_HISTORY_VERSION_SPEC.wire_name,
        projection.control_history_version,
    )?;
    write_state_marker_presence(
        draft,
        PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.wire_name,
        projection.permanent_entry_identity_version,
    )?;
    write_state_marker_presence(
        draft,
        TOKEN_COPY_VALUE_VERSION_SPEC.wire_name,
        projection.token_copy_value_version,
    )?;
    write_state_marker_presence(
        draft,
        PREDEFINED_TOKEN_NAME_VERSION_SPEC.wire_name,
        projection.predefined_token_name_version,
    )?;
    draft.set("ref_counters", &projection.ref_counters)
}

/// Re-decode `reopened` via `read_identities` and verify exact preservation of
/// `game_id`, all 5 version markers, every `ref_counters` key (never dropped or
/// regressed), and all `object_id`/`ref`/`object_kind` identities.
pub(crate) fn verify_round_trip(
    projection: &IdentityProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let actual = read_identities(reopened, manifest_format)?;
    if actual.game_id != projection.game_id {
        return Err(malformed("game_id"));
    }
    if MarkerPresence::Version(actual.state_version) != projection.state_version {
        return Err(malformed(STATE_VERSION_SPEC.path));
    }
    if control_history_presence(actual.control_history) != projection.control_history_version {
        return Err(malformed(CONTROL_HISTORY_VERSION_SPEC.path));
    }
    if permanent_entry_presence(actual.permanent_entry_identity)
        != projection.permanent_entry_identity_version
    {
        return Err(malformed(PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.path));
    }
    if toggle_version_presence(actual.token_copy_value) != projection.token_copy_value_version {
        return Err(malformed(TOKEN_COPY_VALUE_VERSION_SPEC.path));
    }
    if toggle_version_presence(actual.predefined_token_name)
        != projection.predefined_token_name_version
    {
        return Err(malformed(PREDEFINED_TOKEN_NAME_VERSION_SPEC.path));
    }
    for (key, expected_value) in &projection.ref_counters {
        let Some(actual_value) = actual.ref_counters.counters().get(key) else {
            return Err(malformed("ref_counters"));
        };
        if actual_value < expected_value {
            return Err(malformed("ref_counters"));
        }
    }
    if actual.objects.len() != projection.objects.len() {
        return Err(malformed("cards"));
    }
    for (key, expected_card) in &projection.objects {
        let Some(actual_card) = actual.objects.get(key) else {
            return Err(malformed("cards.object_id"));
        };
        verify_object_identity_match(expected_card, actual_card)?;
    }
    Ok(())
}
