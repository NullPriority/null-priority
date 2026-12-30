//! Projection, lossless checkpoint write-back, and round-trip verification for
//! the 8 `entry` saved-game v3 version markers.
//!
//! Preserves exact wire presence (`Absent`, `Null`, historical `Version(1)`, and
//! current `Version(2)`) verbatim, rejects explicit `null` on the 4 markers
//! where Python `GameState.from_dict` forbids it, enforces manifest `format`
//! parity (allowing explicit `null` in `format` only for
//! `land_entry_affordability_version`), and never introduces defaults or
//! `serde_json::Value` catch-alls.

use std::collections::BTreeMap;
use std::io;

use serde_json::value::RawValue;

use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, read_checkpoint_marker, validate_manifest_marker_parity,
    write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::*;

const FETCH_ENTRY_PLACEMENT_SPEC: MarkerSpec = MarkerSpec::new(
    "fetch_entry_placement_version",
    "state.fetch_entry_placement_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const COMMITTED_LIBRARY_SEARCH_SPEC: MarkerSpec = MarkerSpec::new(
    "committed_library_search_version",
    "state.committed_library_search_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const EXPLORE_ACTION_SPEC: MarkerSpec = MarkerSpec::new(
    "explore_action_version",
    "state.explore_action_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const EVOLVE_ENTRANT_LKI_SPEC: MarkerSpec = MarkerSpec::new(
    "evolve_entrant_lki_version",
    "state.evolve_entrant_lki_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const ENTRY_TIMESTAMP_SPEC: MarkerSpec = MarkerSpec::new(
    "entry_timestamp_version",
    "state.entry_timestamp_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const LIBRARY_SELECTION_KNOWLEDGE_SPEC: MarkerSpec = MarkerSpec::new(
    "library_selection_knowledge_version",
    "state.library_selection_knowledge_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const LAND_ENTRY_AFFORDABILITY_SPEC: MarkerSpec = MarkerSpec::new(
    "land_entry_affordability_version",
    "state.land_entry_affordability_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const BATTLEFIELD_ENTRY_PLAYER_SPEC: MarkerSpec = MarkerSpec::new(
    "battlefield_entry_player_version",
    "state.battlefield_entry_player_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2],
);

/// Lossless checkpoint projection of the 8 `entry` version markers.
///
/// Retains both the typed [`EntryDialect`] and the exact [`MarkerPresence`] for
/// every field so `Absent`, `Null`, historical `Version(1)`, and current
/// `Version(2)` round-trip without coercion.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EntryProjection {
    pub(crate) dialect: EntryDialect,
    pub(crate) fetch_entry_placement_version: MarkerPresence,
    pub(crate) committed_library_search_version: MarkerPresence,
    pub(crate) explore_action_version: MarkerPresence,
    pub(crate) evolve_entrant_lki_version: MarkerPresence,
    pub(crate) entry_timestamp_version: MarkerPresence,
    pub(crate) library_selection_knowledge_version: MarkerPresence,
    pub(crate) land_entry_affordability_version: MarkerPresence,
    pub(crate) battlefield_entry_player_version: MarkerPresence,
}

/// Convert a validated [`EntryDialect`] into a lossless [`EntryProjection`],
/// preserving `Absent`, `Null`, historical `Version(1)`, and `Version(2)`.
pub(crate) fn from_verified(dialect: EntryDialect) -> EntryProjection {
    EntryProjection {
        dialect,
        fetch_entry_placement_version: binary_version_presence(dialect.fetch_entry_placement),
        committed_library_search_version: binary_version_presence(
            dialect.committed_library_search,
        ),
        explore_action_version: binary_version_presence(dialect.explore_action),
        evolve_entrant_lki_version: binary_version_presence(dialect.evolve_entrant_lki),
        entry_timestamp_version: binary_version_presence(dialect.entry_timestamp),
        library_selection_knowledge_version: binary_version_presence(
            dialect.library_selection_knowledge,
        ),
        land_entry_affordability_version: binary_version_presence(
            dialect.land_entry_affordability,
        ),
        battlefield_entry_player_version: battlefield_entry_player_presence(
            dialect.battlefield_entry_player,
        ),
    }
}

/// Write all 8 `entry` version markers onto `draft` verbatim, failing closed
/// if any presence violates its [`MarkerSpec`] null or supported-version policy.
pub(crate) fn apply_to_draft(
    projection: &EntryProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    for (spec, presence) in projection_entries(projection) {
        validate_presence_for_spec(spec, presence)?;
        write_state_marker_presence(draft, spec.wire_name, presence)?;
    }
    Ok(())
}

/// Re-decode all 8 `entry` version markers from a cold-reopened checkpoint,
/// validate manifest `format` parity (allowing explicit `null` in `format` only
/// for `land_entry_affordability_version`), and assert exact `MarkerPresence`
/// equality with `projection`.
pub(crate) fn verify_round_trip(
    projection: &EntryProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    for (spec, expected) in projection_entries(projection) {
        validate_presence_for_spec(spec, expected)?;
        let actual = read_checkpoint_marker(reopened, spec)?;
        if actual != expected {
            return Err(malformed(spec.path));
        }
        let allow_manifest_null = spec.wire_name == LAND_ENTRY_AFFORDABILITY_SPEC.wire_name;
        validate_manifest_marker_parity(
            manifest_format,
            spec.wire_name,
            spec.path,
            actual,
            allow_manifest_null,
            None,
            spec.supported,
        )?;
    }
    Ok(())
}

/// Whether battlefield entry uses CR 110.2a `putting_player` for controller
/// determination in addition to entry events.
///
/// Only [`BattlefieldEntryPlayerVersion::V2ControllerAndEvents`] enables this;
/// historical [`BattlefieldEntryPlayerVersion::V1EventsOnly`] and
/// [`BattlefieldEntryPlayerVersion::Absent`] return `false`.
pub(crate) fn entry_controller_uses_putting_player(dialect: EntryDialect) -> bool {
    matches!(
        dialect.battlefield_entry_player,
        BattlefieldEntryPlayerVersion::V2ControllerAndEvents
    )
}

fn projection_entries(projection: &EntryProjection) -> [(MarkerSpec, MarkerPresence); 8] {
    [
        (
            FETCH_ENTRY_PLACEMENT_SPEC,
            projection.fetch_entry_placement_version,
        ),
        (
            COMMITTED_LIBRARY_SEARCH_SPEC,
            projection.committed_library_search_version,
        ),
        (EXPLORE_ACTION_SPEC, projection.explore_action_version),
        (
            EVOLVE_ENTRANT_LKI_SPEC,
            projection.evolve_entrant_lki_version,
        ),
        (ENTRY_TIMESTAMP_SPEC, projection.entry_timestamp_version),
        (
            LIBRARY_SELECTION_KNOWLEDGE_SPEC,
            projection.library_selection_knowledge_version,
        ),
        (
            LAND_ENTRY_AFFORDABILITY_SPEC,
            projection.land_entry_affordability_version,
        ),
        (
            BATTLEFIELD_ENTRY_PLAYER_SPEC,
            projection.battlefield_entry_player_version,
        ),
    ]
}

fn validate_presence_for_spec(spec: MarkerSpec, presence: MarkerPresence) -> io::Result<()> {
    match presence {
        MarkerPresence::Absent => match spec.absent {
            AbsentPolicy::AcceptAsNone => Ok(()),
            AbsentPolicy::RejectMalformed => Err(malformed(spec.path)),
        },
        MarkerPresence::Null => match spec.null {
            NullPolicy::AcceptAsNone => Ok(()),
            NullPolicy::RejectMalformed => Err(malformed(spec.path)),
        },
        MarkerPresence::Version(v) => {
            if spec.supported.contains(&v) {
                Ok(())
            } else {
                Err(unsupported(spec.path))
            }
        }
    }
}

fn binary_version_presence(version: BinaryVersion) -> MarkerPresence {
    match version {
        BinaryVersion::Absent => MarkerPresence::Absent,
        BinaryVersion::AbsentFromNull => MarkerPresence::Null,
        BinaryVersion::V1 => MarkerPresence::Version(1),
    }
}

fn battlefield_entry_player_presence(version: BattlefieldEntryPlayerVersion) -> MarkerPresence {
    match version {
        BattlefieldEntryPlayerVersion::Absent => MarkerPresence::Absent,
        BattlefieldEntryPlayerVersion::V1EventsOnly => MarkerPresence::Version(1),
        BattlefieldEntryPlayerVersion::V2ControllerAndEvents => MarkerPresence::Version(2),
    }
}
