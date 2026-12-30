//! Write-side checkpoint projection, visibility/reveal helpers, and cold-reopen
//! round-trip verification for the 11 saved-game v3 `characteristics`
//! `StateMarker` fields:
//! - `continuous_dependency_order_version` (`1`; null rejected on load and provenance)
//! - `phasing_lifecycle_version` (`1`, `2`, `3`)
//! - `transform_timestamp_version` (`1`)
//! - `modal_dfc_transform_version` (`1`)
//! - `transform_event_characteristics_version` (`1`)
//! - `face_status_timestamp_version` (`1`)
//! - `keyword_counter_timestamp_version` (`1`, `2`)
//! - `split_permanent_face_values_version` (`1`, `2`)
//! - `face_down_characteristics_version` (`1`)
//! - `face_down_departure_reveal_version` (`1`; null permitted on load and provenance)
//! - `characteristic_query_boundary_version` (`1`, `2`, `3`, `4`)
//!
//! Preserves exact wire presence (`Absent`, `Null`, historical `Version(v)`, and
//! current `Version(v)`) without upgrading historical markers, coercing `Absent`
//! and `Null`, leaking face-down card definitions, or mutating `draft` on error.

use std::io;

use crate::native_record::admission::{
    MarkerSpec, NullPolicy, read_checkpoint_marker, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    BinaryMarker, CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC,
    CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC, CharacteristicQueryBoundaryVersion,
    CharacteristicsAdmission, CharacteristicsDialect, DependencyOrderVersion,
    FACE_DOWN_CHARACTERISTICS_VERSION_SPEC, FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC,
    FACE_STATUS_TIMESTAMP_VERSION_SPEC, KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC,
    KeywordCounterTimestampVersion, MODAL_DFC_TRANSFORM_VERSION_SPEC,
    PHASING_LIFECYCLE_VERSION_SPEC, PhasingLifecycleVersion,
    SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC, SplitPermanentFaceValuesVersion,
    TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC, TRANSFORM_TIMESTAMP_VERSION_SPEC,
    read_characteristics,
};

/// Immutable, validated checkpoint projection of all 11 `characteristics`
/// version markers.
///
/// Retains both the typed [`CharacteristicsDialect`] and the exact incoming
/// [`MarkerPresence`] for every marker so `Absent`, `Null`, historical
/// `Version(v)`, and current `Version(v)` round-trip losslessly.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CharacteristicsProjection {
    pub(crate) dialect: CharacteristicsDialect,
    pub(crate) continuous_dependency_order_version: MarkerPresence,
    pub(crate) phasing_lifecycle_version: MarkerPresence,
    pub(crate) transform_timestamp_version: MarkerPresence,
    pub(crate) modal_dfc_transform_version: MarkerPresence,
    pub(crate) transform_event_characteristics_version: MarkerPresence,
    pub(crate) face_status_timestamp_version: MarkerPresence,
    pub(crate) keyword_counter_timestamp_version: MarkerPresence,
    pub(crate) split_permanent_face_values_version: MarkerPresence,
    pub(crate) face_down_characteristics_version: MarkerPresence,
    pub(crate) face_down_departure_reveal_version: MarkerPresence,
    pub(crate) characteristic_query_boundary_version: MarkerPresence,
}

impl CharacteristicsProjection {
    /// Returns all 11 `(spec, presence)` pairs in canonical declaration order.
    fn marker_entries(&self) -> [(MarkerSpec, MarkerPresence); 11] {
        [
            (
                CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC,
                self.continuous_dependency_order_version,
            ),
            (PHASING_LIFECYCLE_VERSION_SPEC, self.phasing_lifecycle_version),
            (
                TRANSFORM_TIMESTAMP_VERSION_SPEC,
                self.transform_timestamp_version,
            ),
            (
                MODAL_DFC_TRANSFORM_VERSION_SPEC,
                self.modal_dfc_transform_version,
            ),
            (
                TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC,
                self.transform_event_characteristics_version,
            ),
            (
                FACE_STATUS_TIMESTAMP_VERSION_SPEC,
                self.face_status_timestamp_version,
            ),
            (
                KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC,
                self.keyword_counter_timestamp_version,
            ),
            (
                SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC,
                self.split_permanent_face_values_version,
            ),
            (
                FACE_DOWN_CHARACTERISTICS_VERSION_SPEC,
                self.face_down_characteristics_version,
            ),
            (
                FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC,
                self.face_down_departure_reveal_version,
            ),
            (
                CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC,
                self.characteristic_query_boundary_version,
            ),
        ]
    }
}

/// Convert a validated [`CharacteristicsAdmission`] into a lossless
/// [`CharacteristicsProjection`], preserving exact `Absent`, `Null`, historical
/// `Version(v)`, and current `Version(v)` marker presence without upgrading or
/// coercing any field.
pub(crate) fn from_verified(admission: &CharacteristicsAdmission) -> CharacteristicsProjection {
    let dialect = admission.dialect;
    CharacteristicsProjection {
        dialect,
        continuous_dependency_order_version: dependency_order_marker(
            dialect.continuous_dependency_order_version,
        ),
        phasing_lifecycle_version: phasing_lifecycle_marker(dialect.phasing_lifecycle_version),
        transform_timestamp_version: binary_marker(dialect.transform_timestamp_version),
        modal_dfc_transform_version: binary_marker(dialect.modal_dfc_transform_version),
        transform_event_characteristics_version: binary_marker(
            dialect.transform_event_characteristics_version,
        ),
        face_status_timestamp_version: binary_marker(dialect.face_status_timestamp_version),
        keyword_counter_timestamp_version: keyword_counter_timestamp_marker(
            dialect.keyword_counter_timestamp_version,
        ),
        split_permanent_face_values_version: split_permanent_face_values_marker(
            dialect.split_permanent_face_values_version,
        ),
        face_down_characteristics_version: binary_marker(dialect.face_down_characteristics_version),
        face_down_departure_reveal_version: binary_marker(
            dialect.face_down_departure_reveal_version,
        ),
        characteristic_query_boundary_version: characteristic_query_boundary_marker(
            dialect.characteristic_query_boundary_version,
        ),
    }
}

/// Write all 11 `characteristics` state markers verbatim onto `draft`.
///
/// Validates every marker against its `*_SPEC` before mutating `draft` so
/// errors leave the draft unchanged (rollback-on-error):
/// - `MarkerPresence::Absent` removes the key (never inserts `null` or a version).
/// - `MarkerPresence::Null` writes explicit JSON `null` only when `spec.null`
///   permits it; otherwise fails closed with `malformed(spec.path)`.
/// - `MarkerPresence::Version(v)` writes `v` verbatim when `v` is in
///   `spec.supported` (preserving historical versions without upgrading);
///   otherwise fails closed with `unsupported(spec.path)`.
pub(crate) fn apply_to_draft(
    projection: &CharacteristicsProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_projection(projection)?;

    for (spec, presence) in projection.marker_entries() {
        write_state_marker_presence(draft, spec.wire_name, presence)?;
    }
    Ok(())
}

/// Re-decode all 11 `characteristics` markers from a cold-reopened checkpoint
/// via [`read_characteristics`] and confirm exact parity with `projection`
/// (including `Absent` vs `Null` vs historical `Version(v)` vs current
/// `Version(v)`).
pub(crate) fn verify_round_trip(
    projection: &CharacteristicsProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&std::collections::BTreeMap<String, Box<serde_json::value::RawValue>>>,
) -> io::Result<()> {
    let reopened_admission = read_characteristics(reopened, manifest_format)?;
    let reopened_projection = from_verified(&reopened_admission);

    for (spec, expected) in projection.marker_entries() {
        let actual = read_checkpoint_marker(reopened, spec)?;
        if actual != expected {
            return Err(malformed(spec.path));
        }
    }

    if reopened_projection != *projection {
        return Err(malformed("state.characteristics_dialect"));
    }

    Ok(())
}

/// Returns `true` when Room doors and shared-type copy-face semantics are
/// enabled (`split_permanent_face_values_version == 2`).
pub(crate) fn shared_rooms_enabled(dialect: &CharacteristicsDialect) -> bool {
    matches!(
        dialect.split_permanent_face_values_version,
        SplitPermanentFaceValuesVersion::V2
    )
}

/// Visibility boundary for public face projection.
///
/// Underlying face definitions must never be exposed while `face_down` is
/// `true`.
pub(crate) fn public_face_projection_allowed(face_down: bool) -> bool {
    !face_down
}

/// Whether CR 708.9 departure reveal is allowed for a face-down object.
///
/// Under `face_down_departure_reveal_version == 1`, reveal fires on
/// `game_over || owner_departing` (never for non-owner departure before game
/// end). Under legacy absent/null dialects, CR 708.9 departure reveal is off.
pub(crate) fn departure_reveal_allowed(
    version: BinaryMarker,
    game_over: bool,
    owner_departing: bool,
) -> bool {
    match version {
        BinaryMarker::V1 => game_over || owner_departing,
        BinaryMarker::Absent | BinaryMarker::Null => false,
    }
}

fn validate_projection(projection: &CharacteristicsProjection) -> io::Result<()> {
    for (spec, presence) in projection.marker_entries() {
        match presence {
            MarkerPresence::Absent => {}
            MarkerPresence::Null => {
                if spec.null == NullPolicy::RejectMalformed {
                    return Err(malformed(spec.path));
                }
            }
            MarkerPresence::Version(v) => {
                if !spec.supported.contains(&v) {
                    return Err(unsupported(spec.path));
                }
            }
        }
    }

    Ok(())
}

fn dependency_order_marker(version: DependencyOrderVersion) -> MarkerPresence {
    match version {
        DependencyOrderVersion::LegacyAbsent => MarkerPresence::Absent,
        DependencyOrderVersion::V1 => MarkerPresence::Version(1),
    }
}

fn phasing_lifecycle_marker(version: PhasingLifecycleVersion) -> MarkerPresence {
    match version {
        PhasingLifecycleVersion::Absent => MarkerPresence::Absent,
        PhasingLifecycleVersion::Null => MarkerPresence::Null,
        PhasingLifecycleVersion::V1 => MarkerPresence::Version(1),
        PhasingLifecycleVersion::V2 => MarkerPresence::Version(2),
        PhasingLifecycleVersion::V3 => MarkerPresence::Version(3),
    }
}

fn binary_marker(version: BinaryMarker) -> MarkerPresence {
    match version {
        BinaryMarker::Absent => MarkerPresence::Absent,
        BinaryMarker::Null => MarkerPresence::Null,
        BinaryMarker::V1 => MarkerPresence::Version(1),
    }
}

fn keyword_counter_timestamp_marker(version: KeywordCounterTimestampVersion) -> MarkerPresence {
    match version {
        KeywordCounterTimestampVersion::Absent => MarkerPresence::Absent,
        KeywordCounterTimestampVersion::Null => MarkerPresence::Null,
        KeywordCounterTimestampVersion::V1 => MarkerPresence::Version(1),
        KeywordCounterTimestampVersion::V2 => MarkerPresence::Version(2),
    }
}

fn split_permanent_face_values_marker(version: SplitPermanentFaceValuesVersion) -> MarkerPresence {
    match version {
        SplitPermanentFaceValuesVersion::Absent => MarkerPresence::Absent,
        SplitPermanentFaceValuesVersion::Null => MarkerPresence::Null,
        SplitPermanentFaceValuesVersion::V1 => MarkerPresence::Version(1),
        SplitPermanentFaceValuesVersion::V2 => MarkerPresence::Version(2),
    }
}

fn characteristic_query_boundary_marker(
    version: CharacteristicQueryBoundaryVersion,
) -> MarkerPresence {
    match version {
        CharacteristicQueryBoundaryVersion::Absent => MarkerPresence::Absent,
        CharacteristicQueryBoundaryVersion::Null => MarkerPresence::Null,
        CharacteristicQueryBoundaryVersion::V1 => MarkerPresence::Version(1),
        CharacteristicQueryBoundaryVersion::V2 => MarkerPresence::Version(2),
        CharacteristicQueryBoundaryVersion::V3 => MarkerPresence::Version(3),
        CharacteristicQueryBoundaryVersion::V4 => MarkerPresence::Version(4),
    }
}
