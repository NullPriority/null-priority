//! Strict read-side admission validator for the 11 `characteristics`
//! `GameState` version markers and their associated card/player payloads:
//! - `continuous_dependency_order_version` (`1`; null rejected on load and provenance)
//! - `phasing_lifecycle_version` (`1`, `2`, `3`; null rejected in manifest provenance)
//! - `transform_timestamp_version` (`1`; null rejected in manifest provenance)
//! - `modal_dfc_transform_version` (`1`; null rejected in manifest provenance)
//! - `transform_event_characteristics_version` (`1`; null rejected in manifest provenance)
//! - `face_status_timestamp_version` (`1`; null rejected in manifest provenance)
//! - `keyword_counter_timestamp_version` (`1`, `2`; null rejected in manifest provenance)
//! - `split_permanent_face_values_version` (`1`, `2`; null rejected in manifest provenance)
//! - `face_down_characteristics_version` (`1`; null rejected in manifest provenance)
//! - `face_down_departure_reveal_version` (`1`; null accepted on load and provenance)
//! - `characteristic_query_boundary_version` (`1`, `2`, `3`, `4`; null rejected in manifest provenance)
//!
//! Zero `serde_json::Value` catch-alls: all wire inspection uses `&RawValue`,
//! `read_unique_raw_map`, and the exact literal parsers from `admission/mod.rs`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_string,
    parse_exact_u64, read_checkpoint_marker, read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Exact marker spec for `GameState.continuous_dependency_order_version`.
/// Per `read_continuous_dependency_order_version`, explicit JSON `null` is
/// malformed on both checkpoint load and manifest provenance.
pub(crate) const CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "continuous_dependency_order_version",
    "state.continuous_dependency_order_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameState.phasing_lifecycle_version`.
/// Historical versions `1` and `2` remain valid alongside current `3`.
pub(crate) const PHASING_LIFECYCLE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "phasing_lifecycle_version",
    "state.phasing_lifecycle_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2, 3],
);

/// Exact marker spec for `GameState.transform_timestamp_version`.
pub(crate) const TRANSFORM_TIMESTAMP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "transform_timestamp_version",
    "state.transform_timestamp_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.modal_dfc_transform_version`.
pub(crate) const MODAL_DFC_TRANSFORM_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "modal_dfc_transform_version",
    "state.modal_dfc_transform_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.transform_event_characteristics_version`.
pub(crate) const TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "transform_event_characteristics_version",
    "state.transform_event_characteristics_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.face_status_timestamp_version`.
pub(crate) const FACE_STATUS_TIMESTAMP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "face_status_timestamp_version",
    "state.face_status_timestamp_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.keyword_counter_timestamp_version`.
/// Historical version `1` (keyword-only card counters) remains valid alongside
/// current version `2` (all card counters + player counter timestamps).
pub(crate) const KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "keyword_counter_timestamp_version",
    "state.keyword_counter_timestamp_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// Exact marker spec for `GameState.split_permanent_face_values_version`.
/// Historical version `1` remains valid alongside current version `2` (Rooms).
pub(crate) const SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "split_permanent_face_values_version",
    "state.split_permanent_face_values_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// Exact marker spec for `GameState.face_down_characteristics_version`.
pub(crate) const FACE_DOWN_CHARACTERISTICS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "face_down_characteristics_version",
    "state.face_down_characteristics_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.face_down_departure_reveal_version`.
/// The only `characteristics` marker where manifest provenance permits explicit `null`.
pub(crate) const FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "face_down_departure_reveal_version",
    "state.face_down_departure_reveal_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.characteristic_query_boundary_version`.
/// Historical versions `1`, `2`, and `3` remain valid alongside current `4`.
pub(crate) const CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "characteristic_query_boundary_version",
    "state.characteristic_query_boundary_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2, 3, 4],
);

/// Closed CR 122.1b keyword-counter vocabulary matching `quorune/keyword_counters.py`
/// (15 ordinary mechanics + `"trample over planeswalkers"` + 16 qualified hexproof variants).
const V1_KEYWORD_COUNTER_NAMES: &[&str] = &[
    "flying",
    "first strike",
    "double strike",
    "deathtouch",
    "decayed",
    "exalted",
    "haste",
    "hexproof",
    "indestructible",
    "lifelink",
    "menace",
    "reach",
    "shadow",
    "trample",
    "vigilance",
    "trample over planeswalkers",
    "hexproof from activated and triggered abilities",
    "hexproof from artifacts",
    "hexproof from battles",
    "hexproof from black",
    "hexproof from blue",
    "hexproof from creatures",
    "hexproof from enchantments",
    "hexproof from green",
    "hexproof from instants",
    "hexproof from lands",
    "hexproof from monocolored",
    "hexproof from multicolored",
    "hexproof from planeswalkers",
    "hexproof from red",
    "hexproof from sorceries",
    "hexproof from white",
];

const MORPH_FACE_DOWN_ANNOTATION: &str = "face_down_characteristics";
const EFFECT_FACE_DOWN_ANNOTATION: &str = "turned_face_down_by_effect";
const MORPH_METHOD_ANNOTATION: &str = "face_down_method";
const CLOAK_MARKER: &str = "cloaked_card";
const MANIFEST_MARKER: &str = "manifested_card";

/// Preserved wire dialect for `GameState.continuous_dependency_order_version`.
/// Explicit JSON `null` is rejected during admission.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DependencyOrderVersion {
    LegacyAbsent,
    V1,
}

impl DependencyOrderVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyAbsent),
            MarkerPresence::Null => Err(malformed(CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => {
                Err(unsupported(CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::LegacyAbsent => MarkerPresence::Absent,
            Self::V1 => MarkerPresence::Version(1),
        }
    }
}

/// Preserved wire dialect for `GameState.phasing_lifecycle_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum PhasingLifecycleVersion {
    Absent,
    Null,
    V1,
    V2,
    V3,
}

impl PhasingLifecycleVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(3) => Ok(Self::V3),
            MarkerPresence::Version(_) => Err(unsupported(PHASING_LIFECYCLE_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
            Self::V2 => MarkerPresence::Version(2),
            Self::V3 => MarkerPresence::Version(3),
        }
    }
}

/// Preserved wire presence for v1 toggle markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BinaryMarker {
    Absent,
    Null,
    V1,
}

impl BinaryMarker {
    pub(crate) fn from_presence(presence: MarkerPresence, path: &str) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn is_enabled(self) -> bool {
        matches!(self, Self::V1)
    }
}

/// Preserved wire dialect for `GameState.keyword_counter_timestamp_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum KeywordCounterTimestampVersion {
    Absent,
    Null,
    V1,
    V2,
}

impl KeywordCounterTimestampVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => {
                Err(unsupported(KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
            Self::V2 => MarkerPresence::Version(2),
        }
    }

    pub(crate) const fn allows_card_counter_timestamps(self) -> bool {
        matches!(self, Self::V1 | Self::V2)
    }

    pub(crate) const fn allows_player_counter_timestamps(self) -> bool {
        matches!(self, Self::V2)
    }

    pub(crate) const fn allows_non_keyword_card_counters(self) -> bool {
        matches!(self, Self::V2)
    }
}

/// Preserved wire dialect for `GameState.split_permanent_face_values_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum SplitPermanentFaceValuesVersion {
    Absent,
    Null,
    V1,
    V2,
}

impl SplitPermanentFaceValuesVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => {
                Err(unsupported(SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
            Self::V2 => MarkerPresence::Version(2),
        }
    }

    pub(crate) const fn shared_rooms_enabled(self) -> bool {
        matches!(self, Self::V2)
    }
}

/// Preserved wire dialect for `GameState.characteristic_query_boundary_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum CharacteristicQueryBoundaryVersion {
    Absent,
    Null,
    V1,
    V2,
    V3,
    V4,
}

impl CharacteristicQueryBoundaryVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(3) => Ok(Self::V3),
            MarkerPresence::Version(4) => Ok(Self::V4),
            MarkerPresence::Version(_) => {
                Err(unsupported(CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
            Self::V2 => MarkerPresence::Version(2),
            Self::V3 => MarkerPresence::Version(3),
            Self::V4 => MarkerPresence::Version(4),
        }
    }
}

/// Exact typed dialect covering all 11 `characteristics` `GameState` markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CharacteristicsDialect {
    pub(crate) continuous_dependency_order_version: DependencyOrderVersion,
    pub(crate) phasing_lifecycle_version: PhasingLifecycleVersion,
    pub(crate) transform_timestamp_version: BinaryMarker,
    pub(crate) modal_dfc_transform_version: BinaryMarker,
    pub(crate) transform_event_characteristics_version: BinaryMarker,
    pub(crate) face_status_timestamp_version: BinaryMarker,
    pub(crate) keyword_counter_timestamp_version: KeywordCounterTimestampVersion,
    pub(crate) split_permanent_face_values_version: SplitPermanentFaceValuesVersion,
    pub(crate) face_down_characteristics_version: BinaryMarker,
    pub(crate) face_down_departure_reveal_version: BinaryMarker,
    pub(crate) characteristic_query_boundary_version: CharacteristicQueryBoundaryVersion,
}

/// Closed physical+logical object identity (`quorune/continuous_effect_values.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ContinuousObjectIdentity {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
}

/// Closed retained continuity epochs (`quorune/source_continuity.py`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct SourceContinuitySnapshot {
    pub(crate) control_epoch: u64,
    pub(crate) untap_epoch: u64,
    pub(crate) phase_epoch: u64,
}

/// Closed phase-in restriction tied to one uninterrupted control interval
/// (`quorune/source_control_phase_in_model.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SourceControlPhaseInRestriction {
    pub(crate) source: ContinuousObjectIdentity,
    pub(crate) controller: String,
    pub(crate) continuity: SourceContinuitySnapshot,
}

/// Strictly validated `CardInstance.phasing_record` (`quorune/phasing_model.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PhasingRecordInput {
    pub(crate) return_seat: String,
    pub(crate) attached_object: Option<ContinuousObjectIdentity>,
    pub(crate) attached_player: Option<String>,
    pub(crate) indirect: bool,
    pub(crate) departed_ready: bool,
    pub(crate) source_control_restriction: Option<SourceControlPhaseInRestriction>,
    pub(crate) battlefield_departure_hold: Option<ContinuousObjectIdentity>,
    pub(crate) linked_phase_in_tapped: bool,
}

/// Strictly validated `CardInstance.shared_type_doors` (`quorune/shared_type_doors.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SharedTypeDoorsInput {
    pub(crate) faces: [String; 2],
    pub(crate) unlocked: Vec<String>,
    pub(crate) printed: bool,
}

/// Validated player and card counter timestamps pinned against `timestamp_sequence`
/// and `keyword_counter_timestamp_version`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ValidatedCounterTimestamps {
    pub(crate) player_stamps: BTreeMap<String, BTreeMap<String, u64>>,
    pub(crate) card_stamps: BTreeMap<String, BTreeMap<String, u64>>,
}

/// Closed face-down origin marker kinds matching `quorune/morph.py` and `manifest.py`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum FaceDownMethodKind {
    Morph,
    Megamorph,
    Disguise,
    Cloak,
    Manifest,
    Effect,
}

/// Concealment and retained-status validation record for a face-down object.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedFaceDownCard {
    pub(crate) object_id: String,
    pub(crate) owner: String,
    pub(crate) public_ref: String,
    pub(crate) zone: String,
    pub(crate) method: Option<FaceDownMethodKind>,
    pub(crate) has_validated_mask: bool,
    /// Always `true`: underlying printed/face values must never be projected
    /// while `face_down` is `true`.
    pub(crate) concealed: bool,
}

/// Complete validated read-side admission payload for the 11 `characteristics`
/// fields and their associated state invariants.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CharacteristicsAdmission {
    pub(crate) dialect: CharacteristicsDialect,
    pub(crate) timestamp_sequence: u64,
    pub(crate) game_over: bool,
    pub(crate) player_seats: BTreeSet<String>,
    pub(crate) counter_timestamps: ValidatedCounterTimestamps,
    pub(crate) phased_records: BTreeMap<String, PhasingRecordInput>,
    pub(crate) shared_type_doors: BTreeMap<String, SharedTypeDoorsInput>,
    pub(crate) face_down_cards: BTreeMap<String, ValidatedFaceDownCard>,
    pub(crate) transform_counts: BTreeMap<String, u64>,
    pub(crate) active_faces: BTreeMap<String, Option<String>>,
}

impl CharacteristicsAdmission {
    /// Returns `true` when `object_id` is face-down and its underlying face
    /// values must stay concealed from public projection.
    pub(crate) fn is_face_down_concealed(&self, object_id: &str) -> bool {
        self.face_down_cards
            .get(object_id)
            .is_some_and(|card| card.concealed)
    }

    /// Returns `true` if underlying face values may be publicly projected for
    /// `object_id` (false whenever the object is face-down).
    pub(crate) fn allows_public_face_projection(&self, object_id: &str) -> bool {
        !self.is_face_down_concealed(object_id)
    }

    /// Validates a CR 708.9 departure-reveal scope and returns the object IDs
    /// eligible for reveal in canonical `(owner, ref, object_id)` order.
    ///
    /// Under `face_down_departure_reveal_version == 1`:
    /// - `departing == None` (global reveal) requires `game_over == true`.
    /// - `departing == Some(seats)` rejects empty/whitespace/duplicate/unknown seats.
    /// - Only physical `battlefield`/`stack` face-down cards owned by a departing
    ///   seat (or any seat when global at game end) are returned.
    pub(crate) fn resolve_departure_reveal_targets(
        &self,
        departing: Option<&[&str]>,
        game_over: bool,
    ) -> io::Result<Vec<String>> {
        if !self.dialect.face_down_departure_reveal_version.is_enabled() {
            return Ok(Vec::new());
        }
        let owners = match departing {
            None => {
                if !game_over {
                    return Err(malformed(FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC.path));
                }
                None
            }
            Some(seats) => {
                let mut set = BTreeSet::new();
                for &seat in seats {
                    if seat.is_empty()
                        || seat.trim() != seat
                        || !self.player_seats.contains(seat)
                        || !set.insert(seat)
                    {
                        return Err(malformed(FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC.path));
                    }
                }
                Some(set)
            }
        };

        let mut targets: Vec<(&str, &str, &str)> = self
            .face_down_cards
            .values()
            .filter(|card| {
                matches!(card.zone.as_str(), "battlefield" | "stack")
                    && owners
                        .as_ref()
                        .is_none_or(|set| set.contains(card.owner.as_str()))
            })
            .map(|card| {
                (
                    card.owner.as_str(),
                    card.public_ref.as_str(),
                    card.object_id.as_str(),
                )
            })
            .collect();
        targets.sort_unstable();
        Ok(targets.into_iter().map(|(_, _, oid)| oid.to_owned()).collect())
    }
}

/// Strictly decode and validate all 11 `characteristics` markers, manifest
/// provenance parity, counter-timestamp clock/version rules, `PhasingRecord`
/// closed-key invariants, `SharedTypeDoors` invariants, and face-down
/// concealment/mask contracts.
pub(crate) fn read_characteristics(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CharacteristicsAdmission> {
    let continuous_dependency_order_presence =
        read_checkpoint_marker(verified, CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC)?;
    let continuous_dependency_order_version =
        DependencyOrderVersion::from_presence(continuous_dependency_order_presence)?;

    let phasing_lifecycle_presence =
        read_checkpoint_marker(verified, PHASING_LIFECYCLE_VERSION_SPEC)?;
    let phasing_lifecycle_version =
        PhasingLifecycleVersion::from_presence(phasing_lifecycle_presence)?;

    let transform_timestamp_presence =
        read_checkpoint_marker(verified, TRANSFORM_TIMESTAMP_VERSION_SPEC)?;
    let transform_timestamp_version = BinaryMarker::from_presence(
        transform_timestamp_presence,
        TRANSFORM_TIMESTAMP_VERSION_SPEC.path,
    )?;

    let modal_dfc_transform_presence =
        read_checkpoint_marker(verified, MODAL_DFC_TRANSFORM_VERSION_SPEC)?;
    let modal_dfc_transform_version = BinaryMarker::from_presence(
        modal_dfc_transform_presence,
        MODAL_DFC_TRANSFORM_VERSION_SPEC.path,
    )?;

    let transform_event_characteristics_presence =
        read_checkpoint_marker(verified, TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC)?;
    let transform_event_characteristics_version = BinaryMarker::from_presence(
        transform_event_characteristics_presence,
        TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC.path,
    )?;

    let face_status_timestamp_presence =
        read_checkpoint_marker(verified, FACE_STATUS_TIMESTAMP_VERSION_SPEC)?;
    let face_status_timestamp_version = BinaryMarker::from_presence(
        face_status_timestamp_presence,
        FACE_STATUS_TIMESTAMP_VERSION_SPEC.path,
    )?;

    let keyword_counter_timestamp_presence =
        read_checkpoint_marker(verified, KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC)?;
    let keyword_counter_timestamp_version =
        KeywordCounterTimestampVersion::from_presence(keyword_counter_timestamp_presence)?;

    let split_permanent_face_values_presence =
        read_checkpoint_marker(verified, SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC)?;
    let split_permanent_face_values_version =
        SplitPermanentFaceValuesVersion::from_presence(split_permanent_face_values_presence)?;

    let face_down_characteristics_presence =
        read_checkpoint_marker(verified, FACE_DOWN_CHARACTERISTICS_VERSION_SPEC)?;
    let face_down_characteristics_version = BinaryMarker::from_presence(
        face_down_characteristics_presence,
        FACE_DOWN_CHARACTERISTICS_VERSION_SPEC.path,
    )?;

    let face_down_departure_reveal_presence =
        read_checkpoint_marker(verified, FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC)?;
    let face_down_departure_reveal_version = BinaryMarker::from_presence(
        face_down_departure_reveal_presence,
        FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC.path,
    )?;

    let characteristic_query_boundary_presence =
        read_checkpoint_marker(verified, CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC)?;
    let characteristic_query_boundary_version =
        CharacteristicQueryBoundaryVersion::from_presence(characteristic_query_boundary_presence)?;

    // Manifest format parity matching `quorune/record_state_provenance.py`.
    // Explicit `null` is rejected for 10/11 markers; only
    // `face_down_departure_reveal_version` permits manifest `null`.
    validate_manifest_marker_parity(
        manifest_format,
        CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC.wire_name,
        CONTINUOUS_DEPENDENCY_ORDER_VERSION_SPEC.path,
        continuous_dependency_order_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        PHASING_LIFECYCLE_VERSION_SPEC.wire_name,
        PHASING_LIFECYCLE_VERSION_SPEC.path,
        phasing_lifecycle_presence,
        false,
        Some(0),
        &[0, 1, 2, 3],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        TRANSFORM_TIMESTAMP_VERSION_SPEC.wire_name,
        TRANSFORM_TIMESTAMP_VERSION_SPEC.path,
        transform_timestamp_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        MODAL_DFC_TRANSFORM_VERSION_SPEC.wire_name,
        MODAL_DFC_TRANSFORM_VERSION_SPEC.path,
        modal_dfc_transform_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC.wire_name,
        TRANSFORM_EVENT_CHARACTERISTICS_VERSION_SPEC.path,
        transform_event_characteristics_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        FACE_STATUS_TIMESTAMP_VERSION_SPEC.wire_name,
        FACE_STATUS_TIMESTAMP_VERSION_SPEC.path,
        face_status_timestamp_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC.wire_name,
        KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC.path,
        keyword_counter_timestamp_presence,
        false,
        Some(0),
        &[0, 1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC.wire_name,
        SPLIT_PERMANENT_FACE_VALUES_VERSION_SPEC.path,
        split_permanent_face_values_presence,
        false,
        None,
        &[1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        FACE_DOWN_CHARACTERISTICS_VERSION_SPEC.wire_name,
        FACE_DOWN_CHARACTERISTICS_VERSION_SPEC.path,
        face_down_characteristics_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC.wire_name,
        FACE_DOWN_DEPARTURE_REVEAL_VERSION_SPEC.path,
        face_down_departure_reveal_presence,
        true,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC.wire_name,
        CHARACTERISTIC_QUERY_BOUNDARY_VERSION_SPEC.path,
        characteristic_query_boundary_presence,
        false,
        Some(0),
        &[0, 1, 2, 3, 4],
    )?;

    let dialect = CharacteristicsDialect {
        continuous_dependency_order_version,
        phasing_lifecycle_version,
        transform_timestamp_version,
        modal_dfc_transform_version,
        transform_event_characteristics_version,
        face_status_timestamp_version,
        keyword_counter_timestamp_version,
        split_permanent_face_values_version,
        face_down_characteristics_version,
        face_down_departure_reveal_version,
        characteristic_query_boundary_version,
    };

    let timestamp_sequence = match verified.state_member("timestamp_sequence") {
        None => 0,
        Some(raw) => parse_exact_u64(raw, "state.timestamp_sequence")?,
    };
    let game_over = match verified.state_member("game_over") {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.game_over")?,
    };

    let (player_seats, player_stamps) = read_players_counter_timestamps(
        verified,
        timestamp_sequence,
        dialect.keyword_counter_timestamp_version,
    )?;

    let (card_stamps, phased_records, shared_type_doors, face_down_cards, transform_counts, active_faces) =
        read_cards_characteristics(
            verified,
            timestamp_sequence,
            dialect.keyword_counter_timestamp_version,
        )?;

    Ok(CharacteristicsAdmission {
        dialect,
        timestamp_sequence,
        game_over,
        player_seats,
        counter_timestamps: ValidatedCounterTimestamps {
            player_stamps,
            card_stamps,
        },
        phased_records,
        shared_type_doors,
        face_down_cards,
        transform_counts,
        active_faces,
    })
}

fn read_players_counter_timestamps(
    verified: &VerifiedCheckpoint,
    timestamp_sequence: u64,
    counter_version: KeywordCounterTimestampVersion,
) -> io::Result<(BTreeSet<String>, BTreeMap<String, BTreeMap<String, u64>>)> {
    let mut seats = BTreeSet::new();
    let mut player_stamps = BTreeMap::new();

    let Some(raw_players) = verified.state_member("players") else {
        return Ok((seats, player_stamps));
    };
    if is_json_null(raw_players) {
        return Err(malformed("state.players"));
    }
    let players_map = read_unique_raw_map(raw_players, "state.players")?;

    for (seat, raw_player) in players_map {
        let path = format!("state.players.{seat}");
        if seat.is_empty() || seat.trim() != seat {
            return Err(malformed(&path));
        }
        let player_map = read_unique_raw_map(&raw_player, &path)?;
        seats.insert(seat.clone());

        let snapshot = read_player_counter_snapshot(&player_map, &path)?;
        let stamps_path = format!("{path}.counter_timestamps");
        let stamps = read_counter_stamp_map(
            player_map.get("counter_timestamps").map(Box::as_ref),
            &stamps_path,
            timestamp_sequence,
            &snapshot,
        )?;
        if !stamps.is_empty() {
            if !counter_version.allows_player_counter_timestamps() {
                return Err(malformed(&stamps_path));
            }
            player_stamps.insert(seat, stamps);
        }
    }

    Ok((seats, player_stamps))
}

fn read_player_counter_snapshot(
    player_map: &BTreeMap<String, Box<RawValue>>,
    path: &str,
) -> io::Result<BTreeMap<String, u64>> {
    let mut snapshot = BTreeMap::new();
    for attr in ["poison", "energy"] {
        if let Some(raw) = player_map.get(attr).map(Box::as_ref) {
            let amount = parse_exact_u64(raw, &format!("{path}.{attr}"))?;
            if amount > 0 {
                snapshot.insert(attr.to_owned(), amount);
            }
        }
    }

    if let Some(raw_counters) = player_map.get("counters").map(Box::as_ref) {
        let counters_path = format!("{path}.counters");
        let counters_map = read_unique_raw_map(raw_counters, &counters_path)?;
        let mut seen = BTreeSet::new();
        for (raw_name, raw_amount) in counters_map {
            let name = normalize_counter_name(&raw_name);
            if name.is_empty()
                || name == "poison"
                || name == "energy"
                || !seen.insert(name.clone())
            {
                return Err(malformed(&counters_path));
            }
            let amount = parse_exact_u64(&raw_amount, &format!("{counters_path}.{raw_name}"))?;
            if amount > 0 {
                snapshot.insert(name, amount);
            }
        }
    }

    Ok(snapshot)
}

#[allow(clippy::type_complexity)]
fn read_cards_characteristics(
    verified: &VerifiedCheckpoint,
    timestamp_sequence: u64,
    counter_version: KeywordCounterTimestampVersion,
) -> io::Result<(
    BTreeMap<String, BTreeMap<String, u64>>,
    BTreeMap<String, PhasingRecordInput>,
    BTreeMap<String, SharedTypeDoorsInput>,
    BTreeMap<String, ValidatedFaceDownCard>,
    BTreeMap<String, u64>,
    BTreeMap<String, Option<String>>,
)> {
    let mut card_stamps = BTreeMap::new();
    let mut phased_records = BTreeMap::new();
    let mut shared_type_doors = BTreeMap::new();
    let mut face_down_cards = BTreeMap::new();
    let mut transform_counts = BTreeMap::new();
    let mut active_faces = BTreeMap::new();

    let Some(raw_cards) = verified.state_member("cards") else {
        return Ok((
            card_stamps,
            phased_records,
            shared_type_doors,
            face_down_cards,
            transform_counts,
            active_faces,
        ));
    };
    if is_json_null(raw_cards) {
        return Err(malformed("state.cards"));
    }
    let cards_map = read_unique_raw_map(raw_cards, "state.cards")?;

    for (map_key, raw_card) in cards_map {
        let path = format!("state.cards.{map_key}");
        let card_map = read_unique_raw_map(&raw_card, &path)?;

        let object_id = match card_map.get("object_id").map(Box::as_ref) {
            None => map_key.clone(),
            Some(raw) => {
                let id = parse_exact_string(raw, &format!("{path}.object_id"))?;
                if id.is_empty() || id.trim() != id || id != map_key {
                    return Err(malformed(&format!("{path}.object_id")));
                }
                id
            }
        };

        let zone = read_optional_non_empty_string(
            card_map.get("zone").map(Box::as_ref),
            &format!("{path}.zone"),
        )?
        .unwrap_or_default();

        let owner = read_optional_non_empty_string(
            card_map.get("owner").map(Box::as_ref),
            &format!("{path}.owner"),
        )?
        .unwrap_or_default();

        let public_ref = read_optional_non_empty_string(
            card_map.get("ref").map(Box::as_ref),
            &format!("{path}.ref"),
        )?
        .unwrap_or_else(|| object_id.clone());

        let phased_out = read_optional_bool(
            card_map.get("phased_out").map(Box::as_ref),
            &format!("{path}.phased_out"),
        )?;

        if let Some(record_raw) = card_map.get("phasing_record").map(Box::as_ref)
            && !is_json_null(record_raw)
        {
            let record_path = format!("{path}.phasing_record");
            if !phased_out || zone != "battlefield" {
                return Err(malformed(&record_path));
            }
            let record = read_phasing_record(record_raw, &record_path)?;
            phased_records.insert(object_id.clone(), record);
        }

        if let Some(doors_raw) = card_map.get("shared_type_doors").map(Box::as_ref)
            && !is_json_null(doors_raw)
        {
            let doors_path = format!("{path}.shared_type_doors");
            if zone != "battlefield" {
                return Err(malformed(&doors_path));
            }
            let doors = read_shared_type_doors(doors_raw, &doors_path)?;
            shared_type_doors.insert(object_id.clone(), doors);
        }

        let counters = read_card_counters(card_map.get("counters").map(Box::as_ref), &path)?;
        let stamps_path = format!("{path}.keyword_counter_timestamps");
        let stamps = read_counter_stamp_map(
            card_map
                .get("keyword_counter_timestamps")
                .map(Box::as_ref),
            &stamps_path,
            timestamp_sequence,
            &counters,
        )?;
        if !stamps.is_empty() {
            if !counter_version.allows_card_counter_timestamps() {
                return Err(malformed(&stamps_path));
            }
            if !counter_version.allows_non_keyword_card_counters()
                && stamps.keys().any(|name| !is_v1_keyword_counter(name))
            {
                return Err(malformed(&stamps_path));
            }
            card_stamps.insert(object_id.clone(), stamps);
        }

        let transform_count = match card_map.get("transform_count").map(Box::as_ref) {
            None => 0,
            Some(raw) => parse_exact_u64(raw, &format!("{path}.transform_count"))?,
        };
        if transform_count > 0 {
            transform_counts.insert(object_id.clone(), transform_count);
        }

        let active_face = match card_map.get("active_face").map(Box::as_ref) {
            None => None,
            Some(raw) if is_json_null(raw) => None,
            Some(raw) => {
                let face = parse_exact_string(raw, &format!("{path}.active_face"))?;
                if face.is_empty() || face.trim() != face {
                    return Err(malformed(&format!("{path}.active_face")));
                }
                Some(face)
            }
        };
        if active_face.is_some() {
            active_faces.insert(object_id.clone(), active_face);
        }

        let face_down = read_optional_bool(
            card_map.get("face_down").map(Box::as_ref),
            &format!("{path}.face_down"),
        )?;
        let annotations_raw = card_map.get("annotations").map(Box::as_ref);
        let validated_fd = validate_face_down_card(
            &object_id,
            &owner,
            &public_ref,
            &zone,
            face_down,
            annotations_raw,
            &path,
        )?;
        if let Some(fd) = validated_fd {
            face_down_cards.insert(object_id, fd);
        }
    }

    Ok((
        card_stamps,
        phased_records,
        shared_type_doors,
        face_down_cards,
        transform_counts,
        active_faces,
    ))
}

fn read_card_counters(
    raw_counters: Option<&RawValue>,
    path: &str,
) -> io::Result<BTreeMap<String, u64>> {
    let mut counters = BTreeMap::new();
    let Some(raw) = raw_counters else {
        return Ok(counters);
    };
    let counters_path = format!("{path}.counters");
    let map = read_unique_raw_map(raw, &counters_path)?;
    for (name, raw_amount) in map {
        let amount = parse_exact_u64(&raw_amount, &format!("{counters_path}.{name}"))?;
        counters.insert(name, amount);
    }
    Ok(counters)
}

fn read_counter_stamp_map(
    raw_stamps: Option<&RawValue>,
    path: &str,
    timestamp_sequence: u64,
    counters: &BTreeMap<String, u64>,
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
        if name.is_empty() || name.trim() != name {
            return Err(malformed(path));
        }
        let stamp_path = format!("{path}.{name}");
        let stamp = parse_exact_u64(&raw_stamp, &stamp_path)?;
        if stamp == 0 || stamp > timestamp_sequence {
            return Err(malformed(&stamp_path));
        }
        let counter_amount = counters.get(&name).copied().unwrap_or(0);
        if counter_amount == 0 {
            return Err(malformed(&stamp_path));
        }
        out.insert(name, stamp);
    }
    Ok(out)
}

fn read_phasing_record(raw: &RawValue, path: &str) -> io::Result<PhasingRecordInput> {
    let map = read_unique_raw_map(raw, path)?;
    const BASE_KEYS: &[&str] = &[
        "return_seat",
        "attached_object",
        "attached_player",
        "indirect",
        "departed_ready",
    ];
    for &key in BASE_KEYS {
        if !map.contains_key(key) {
            return Err(malformed(path));
        }
    }

    let has_restriction = map.contains_key("source_control_restriction");
    let has_hold = map.contains_key("battlefield_departure_hold");
    let has_tap = map.contains_key("linked_phase_in_tapped");

    let expected_len = BASE_KEYS.len()
        + usize::from(has_restriction)
        + usize::from(has_hold)
        + usize::from(has_tap);
    if map.len() != expected_len {
        return Err(malformed(path));
    }
    // Closed key sets from `quorune/phasing_model.py`:
    // - legacy (5)
    // - legacy | {"source_control_restriction"} (6)
    // - legacy | {"battlefield_departure_hold"} (6)
    // - legacy | {"battlefield_departure_hold", "linked_phase_in_tapped"} (7)
    if (has_restriction && (has_hold || has_tap)) || (has_tap && !has_hold) {
        return Err(malformed(path));
    }

    let return_seat = parse_exact_string(&map["return_seat"], &format!("{path}.return_seat"))?;
    if return_seat.is_empty() {
        return Err(malformed(&format!("{path}.return_seat")));
    }

    let attached_object = if is_json_null(&map["attached_object"]) {
        None
    } else {
        Some(read_continuous_object_identity(
            &map["attached_object"],
            &format!("{path}.attached_object"),
        )?)
    };

    let attached_player = if is_json_null(&map["attached_player"]) {
        None
    } else {
        let seat = parse_exact_string(&map["attached_player"], &format!("{path}.attached_player"))?;
        if seat.is_empty() || attached_object.is_some() {
            return Err(malformed(&format!("{path}.attached_player")));
        }
        Some(seat)
    };

    let indirect = parse_exact_bool(&map["indirect"], &format!("{path}.indirect"))?;
    let departed_ready =
        parse_exact_bool(&map["departed_ready"], &format!("{path}.departed_ready"))?;

    if indirect && (attached_object.is_none() || departed_ready) {
        return Err(malformed(path));
    }

    let source_control_restriction = if has_restriction {
        if indirect {
            return Err(malformed(&format!("{path}.source_control_restriction")));
        }
        Some(read_source_control_restriction(
            &map["source_control_restriction"],
            &format!("{path}.source_control_restriction"),
        )?)
    } else {
        None
    };

    let battlefield_departure_hold = if has_hold {
        if indirect || departed_ready || source_control_restriction.is_some() {
            return Err(malformed(&format!("{path}.battlefield_departure_hold")));
        }
        Some(read_continuous_object_identity(
            &map["battlefield_departure_hold"],
            &format!("{path}.battlefield_departure_hold"),
        )?)
    } else {
        None
    };

    let linked_phase_in_tapped = if has_tap {
        let value = parse_exact_bool(
            &map["linked_phase_in_tapped"],
            &format!("{path}.linked_phase_in_tapped"),
        )?;
        // Python `PhasingRecord.from_dict` requires explicit `false` when present.
        if value || battlefield_departure_hold.is_none() {
            return Err(malformed(&format!("{path}.linked_phase_in_tapped")));
        }
        false
    } else {
        true
    };

    Ok(PhasingRecordInput {
        return_seat,
        attached_object,
        attached_player,
        indirect,
        departed_ready,
        source_control_restriction,
        battlefield_departure_hold,
        linked_phase_in_tapped,
    })
}

fn read_continuous_object_identity(
    raw: &RawValue,
    path: &str,
) -> io::Result<ContinuousObjectIdentity> {
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != 2 || !map.contains_key("object_id") || !map.contains_key("logical_object_id") {
        return Err(malformed(path));
    }
    let object_id = parse_exact_string(&map["object_id"], &format!("{path}.object_id"))?;
    let logical_object_id = parse_exact_string(
        &map["logical_object_id"],
        &format!("{path}.logical_object_id"),
    )?;
    if object_id.is_empty() || logical_object_id.is_empty() {
        return Err(malformed(path));
    }
    Ok(ContinuousObjectIdentity {
        object_id,
        logical_object_id,
    })
}

fn read_source_control_restriction(
    raw: &RawValue,
    path: &str,
) -> io::Result<SourceControlPhaseInRestriction> {
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != 4
        || !map.contains_key("schema_version")
        || !map.contains_key("source")
        || !map.contains_key("controller")
        || !map.contains_key("continuity")
    {
        return Err(malformed(path));
    }
    let schema_version =
        parse_exact_u64(&map["schema_version"], &format!("{path}.schema_version"))?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }
    let source = read_continuous_object_identity(&map["source"], &format!("{path}.source"))?;
    let controller = parse_exact_string(&map["controller"], &format!("{path}.controller"))?;
    if controller.is_empty() || controller.starts_with('$') {
        return Err(malformed(&format!("{path}.controller")));
    }
    let continuity_map =
        read_unique_raw_map(&map["continuity"], &format!("{path}.continuity"))?;
    if continuity_map.len() != 3
        || !continuity_map.contains_key("control_epoch")
        || !continuity_map.contains_key("untap_epoch")
        || !continuity_map.contains_key("phase_epoch")
    {
        return Err(malformed(&format!("{path}.continuity")));
    }
    let continuity = SourceContinuitySnapshot {
        control_epoch: parse_exact_u64(
            &continuity_map["control_epoch"],
            &format!("{path}.continuity.control_epoch"),
        )?,
        untap_epoch: parse_exact_u64(
            &continuity_map["untap_epoch"],
            &format!("{path}.continuity.untap_epoch"),
        )?,
        phase_epoch: parse_exact_u64(
            &continuity_map["phase_epoch"],
            &format!("{path}.continuity.phase_epoch"),
        )?,
    };
    Ok(SourceControlPhaseInRestriction {
        source,
        controller,
        continuity,
    })
}

fn read_shared_type_doors(raw: &RawValue, path: &str) -> io::Result<SharedTypeDoorsInput> {
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != 4
        || !map.contains_key("schema_version")
        || !map.contains_key("faces")
        || !map.contains_key("unlocked")
        || !map.contains_key("printed")
    {
        return Err(malformed(path));
    }
    let schema_version =
        parse_exact_u64(&map["schema_version"], &format!("{path}.schema_version"))?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }
    let printed = parse_exact_bool(&map["printed"], &format!("{path}.printed"))?;

    let face_items = read_raw_array(&map["faces"], &format!("{path}.faces"))?;
    if face_items.len() != 2 {
        return Err(malformed(&format!("{path}.faces")));
    }
    let left = parse_exact_string(&face_items[0], &format!("{path}.faces[0]"))?;
    let right = parse_exact_string(&face_items[1], &format!("{path}.faces[1]"))?;
    if left.is_empty() || right.is_empty() || left == right {
        return Err(malformed(&format!("{path}.faces")));
    }
    let faces = [left, right];

    let unlocked_items = read_raw_array(&map["unlocked"], &format!("{path}.unlocked"))?;
    let mut unlocked = Vec::with_capacity(unlocked_items.len());
    for (idx, item) in unlocked_items.iter().enumerate() {
        unlocked.push(parse_exact_string(
            item,
            &format!("{path}.unlocked[{idx}]"),
        )?);
    }
    // Unlocked designations must match the printed door order with no duplicates or extras.
    let canonical: Vec<String> = faces
        .iter()
        .filter(|face| unlocked.iter().any(|u| u == *face))
        .cloned()
        .collect();
    if unlocked != canonical {
        return Err(malformed(&format!("{path}.unlocked")));
    }

    Ok(SharedTypeDoorsInput {
        faces,
        unlocked,
        printed,
    })
}

fn validate_face_down_card(
    object_id: &str,
    owner: &str,
    public_ref: &str,
    zone: &str,
    face_down: bool,
    annotations_raw: Option<&RawValue>,
    path: &str,
) -> io::Result<Option<ValidatedFaceDownCard>> {
    let annotations = match annotations_raw {
        None => None,
        Some(raw) if is_json_null(raw) => return Err(malformed(&format!("{path}.annotations"))),
        Some(raw) => Some(read_unique_raw_map(raw, &format!("{path}.annotations"))?),
    };

    let marker_keys = [
        CLOAK_MARKER,
        MANIFEST_MARKER,
        EFFECT_FACE_DOWN_ANNOTATION,
        MORPH_METHOD_ANNOTATION,
    ];

    if !face_down {
        if let Some(map) = &annotations
            && map.contains_key(EFFECT_FACE_DOWN_ANNOTATION)
        {
            return Err(malformed(&format!("{path}.annotations.{EFFECT_FACE_DOWN_ANNOTATION}")));
        }
        return Ok(None);
    }

    let Some(map) = annotations else {
        return Ok(Some(ValidatedFaceDownCard {
            object_id: object_id.to_owned(),
            owner: owner.to_owned(),
            public_ref: public_ref.to_owned(),
            zone: zone.to_owned(),
            method: None,
            has_validated_mask: false,
            concealed: true,
        }));
    };

    let present_markers: Vec<&str> = marker_keys
        .into_iter()
        .filter(|key| map.contains_key(*key))
        .collect();
    let has_mask_key = map.contains_key(MORPH_FACE_DOWN_ANNOTATION);
    if present_markers.is_empty() && !has_mask_key {
        return Ok(Some(ValidatedFaceDownCard {
            object_id: object_id.to_owned(),
            owner: owner.to_owned(),
            public_ref: public_ref.to_owned(),
            zone: zone.to_owned(),
            method: None,
            has_validated_mask: false,
            concealed: true,
        }));
    }

    if present_markers.len() > 1 {
        return Err(malformed(&format!("{path}.annotations")));
    }
    let Some(mask_raw) = map.get(MORPH_FACE_DOWN_ANNOTATION).map(Box::as_ref) else {
        return Err(malformed(&format!("{path}.annotations.{MORPH_FACE_DOWN_ANNOTATION}")));
    };

    let mut method = FaceDownMethodKind::Morph;
    let mut inferred_cloak_mask = false;
    if let Some(&key) = present_markers.first() {
        let marker_path = format!("{path}.annotations.{key}");
        let marker_map = read_unique_raw_map(&map[key], &marker_path)?;
        let schema_version = match marker_map.get("schema_version").map(Box::as_ref) {
            Some(raw) => parse_exact_u64(raw, &format!("{marker_path}.schema_version"))?,
            None => return Err(malformed(&format!("{marker_path}.schema_version"))),
        };
        if schema_version != 1 {
            return Err(unsupported(&format!("{marker_path}.schema_version")));
        }

        if key == MORPH_METHOD_ANNOTATION {
            if marker_map.len() != 3
                || !marker_map.contains_key("kind")
                || !marker_map.contains_key("spec_fingerprint")
            {
                return Err(malformed(&marker_path));
            }
            let kind = parse_exact_string(&marker_map["kind"], &format!("{marker_path}.kind"))?;
            method = match kind.as_str() {
                "morph" => FaceDownMethodKind::Morph,
                "megamorph" => FaceDownMethodKind::Megamorph,
                "disguise" => FaceDownMethodKind::Disguise,
                _ => return Err(malformed(&format!("{marker_path}.kind"))),
            };
            let fingerprint = parse_exact_string(
                &marker_map["spec_fingerprint"],
                &format!("{marker_path}.spec_fingerprint"),
            )?;
            if fingerprint.len() != 64
                || !fingerprint
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            {
                return Err(malformed(&format!("{marker_path}.spec_fingerprint")));
            }
        } else {
            if marker_map.len() != 1 {
                return Err(malformed(&marker_path));
            }
            method = match key {
                CLOAK_MARKER => FaceDownMethodKind::Cloak,
                MANIFEST_MARKER => FaceDownMethodKind::Manifest,
                EFFECT_FACE_DOWN_ANNOTATION => FaceDownMethodKind::Effect,
                _ => return Err(malformed(&marker_path)),
            };
        }
    } else {
        inferred_cloak_mask = true;
    }

    let expected_ward = validate_face_down_mask(
        mask_raw,
        &format!("{path}.annotations.{MORPH_FACE_DOWN_ANNOTATION}"),
        method,
        inferred_cloak_mask,
    )?;
    if inferred_cloak_mask && expected_ward {
        method = FaceDownMethodKind::Cloak;
    }

    Ok(Some(ValidatedFaceDownCard {
        object_id: object_id.to_owned(),
        owner: owner.to_owned(),
        public_ref: public_ref.to_owned(),
        zone: zone.to_owned(),
        method: Some(method),
        has_validated_mask: true,
        concealed: true,
    }))
}

/// Validates the closed 11-key layer-1b face-down characteristic mask from
/// `quorune/morph.py:validated_face_down_mask`. Returns `true` when the mask
/// carries `["Ward {2}"]`.
fn validate_face_down_mask(
    raw: &RawValue,
    path: &str,
    method: FaceDownMethodKind,
    allow_either_ward: bool,
) -> io::Result<bool> {
    let map = read_unique_raw_map(raw, path)?;
    const KEYS: &[&str] = &[
        "name",
        "mana_cost",
        "mana_value",
        "text",
        "supertypes",
        "card_types",
        "subtypes",
        "colors",
        "abilities",
        "power",
        "toughness",
    ];
    if map.len() != KEYS.len() || KEYS.iter().any(|k| !map.contains_key(*k)) {
        return Err(malformed(path));
    }

    if !parse_exact_string(&map["name"], &format!("{path}.name"))?.is_empty()
        || !parse_exact_string(&map["mana_cost"], &format!("{path}.mana_cost"))?.is_empty()
        || parse_exact_u64(&map["mana_value"], &format!("{path}.mana_value"))? != 0
        || !parse_exact_string(&map["text"], &format!("{path}.text"))?.is_empty()
        || !read_raw_array(&map["supertypes"], &format!("{path}.supertypes"))?.is_empty()
        || !read_raw_array(&map["subtypes"], &format!("{path}.subtypes"))?.is_empty()
        || !read_raw_array(&map["colors"], &format!("{path}.colors"))?.is_empty()
        || parse_exact_u64(&map["power"], &format!("{path}.power"))? != 2
        || parse_exact_u64(&map["toughness"], &format!("{path}.toughness"))? != 2
    {
        return Err(malformed(path));
    }

    let card_types = read_raw_array(&map["card_types"], &format!("{path}.card_types"))?;
    if card_types.len() != 1
        || parse_exact_string(&card_types[0], &format!("{path}.card_types[0]"))? != "Creature"
    {
        return Err(malformed(&format!("{path}.card_types")));
    }

    let abilities = read_raw_array(&map["abilities"], &format!("{path}.abilities"))?;
    let has_ward = match abilities.len() {
        0 => false,
        1 => {
            if parse_exact_string(&abilities[0], &format!("{path}.abilities[0]"))? != "Ward {2}" {
                return Err(malformed(&format!("{path}.abilities")));
            }
            true
        }
        _ => return Err(malformed(&format!("{path}.abilities"))),
    };

    let requires_ward = matches!(
        method,
        FaceDownMethodKind::Disguise | FaceDownMethodKind::Cloak
    );
    if !allow_either_ward && has_ward != requires_ward {
        return Err(malformed(&format!("{path}.abilities")));
    }

    Ok(has_ward)
}

fn read_optional_bool(raw: Option<&RawValue>, path: &str) -> io::Result<bool> {
    match raw {
        None => Ok(false),
        Some(value) => parse_exact_bool(value, path),
    }
}

fn read_optional_non_empty_string(
    raw: Option<&RawValue>,
    path: &str,
) -> io::Result<Option<String>> {
    match raw {
        None => Ok(None),
        Some(value) => {
            let text = parse_exact_string(value, path)?;
            if text.is_empty() || text.trim() != text {
                return Err(malformed(path));
            }
            Ok(Some(text))
        }
    }
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}

fn normalize_counter_name(name: &str) -> String {
    name.split_whitespace()
        .map(str::to_lowercase)
        .collect::<Vec<_>>()
        .join(" ")
}

fn is_v1_keyword_counter(name: &str) -> bool {
    let normalized = name.to_lowercase();
    V1_KEYWORD_COUNTER_NAMES.contains(&normalized.as_str())
}
