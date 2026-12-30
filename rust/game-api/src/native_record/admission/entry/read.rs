//! Strict read-side admission and domain validation for the 8 saved-game v3
//! `entry` markers (`GameState.*_version`):
//! - `fetch_entry_placement_version`
//! - `committed_library_search_version`
//! - `explore_action_version`
//! - `evolve_entrant_lki_version`
//! - `entry_timestamp_version`
//! - `library_selection_knowledge_version`
//! - `land_entry_affordability_version`
//! - `battlefield_entry_player_version`
//!
//! Purely typed Rust 2024 module with zero `serde_json::Value` catch-alls.
//! Exact state null/absent/version rules match `marker-codec-summary.json`,
//! and manifest `format` parity matches `quorune/record_state_provenance.py`
//! on pinned commit `603d938d30b221d5b47772f92d67f7d4201e5edd`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::{ObjectRef, SeatId};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_i64,
    parse_exact_string, parse_exact_u64, read_checkpoint_marker, read_unique_raw_map,
    validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

// ---------------------------------------------------------------------------
// Marker specs (exact `marker-codec-summary.json` rules)
// ---------------------------------------------------------------------------

/// `GameState.fetch_entry_placement_version` (`library_search_selectors.py:144-150`).
/// Absent -> `None`; explicit `null` rejected; only `1`. Manifest rejects `null`.
pub(crate) const FETCH_ENTRY_PLACEMENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "fetch_entry_placement_version",
    "state.fetch_entry_placement_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.committed_library_search_version` (`library_search_selectors.py:18-24`).
/// Absent -> `None`; explicit `null` rejected; only `1`. Manifest rejects `null`.
pub(crate) const COMMITTED_LIBRARY_SEARCH_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "committed_library_search_version",
    "state.committed_library_search_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.explore_action_version` (`explore_action_model.py:8-13`).
/// State accepts absent and explicit `null` as `None`; only `1`.
/// Manifest `format` rejects explicit `null` (`record_state_provenance.py:432-433`).
pub(crate) const EXPLORE_ACTION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "explore_action_version",
    "state.explore_action_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.evolve_entrant_lki_version` (`evolve.py:41-44`).
/// State accepts absent and explicit `null` as `None`; only `1`.
/// Manifest `format` rejects explicit `null` (`record_state_provenance.py:338-341`).
pub(crate) const EVOLVE_ENTRANT_LKI_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "evolve_entrant_lki_version",
    "state.evolve_entrant_lki_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.entry_timestamp_version` (`rules/batched_entry_choices.py:114-120`).
/// Absent -> `None`; explicit `null` rejected; only `1`. Manifest rejects `null`.
pub(crate) const ENTRY_TIMESTAMP_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "entry_timestamp_version",
    "state.entry_timestamp_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.library_selection_knowledge_version` (`library_selection_knowledge_model.py:4-7`).
/// State accepts absent and explicit `null` as `None`; only `1`.
/// Manifest `format` rejects explicit `null` (`record_state_provenance.py:500-502`).
pub(crate) const LIBRARY_SELECTION_KNOWLEDGE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "library_selection_knowledge_version",
    "state.library_selection_knowledge_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.land_entry_affordability_version` (`model.py:978-981`).
/// State accepts absent and explicit `null` as `None`; only `1`.
/// Manifest `format` allows explicit `null` if state is `None`
/// (`record_state_provenance.py:362-365`).
pub(crate) const LAND_ENTRY_AFFORDABILITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "land_entry_affordability_version",
    "state.land_entry_affordability_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.battlefield_entry_player_version` (`permanent_event_state_model.py:9-15`).
/// Absent -> `None`; explicit `null` rejected; accepts historical `1` (events only)
/// and current `2` (CR 110.2a controller + events). Manifest rejects `null`.
pub(crate) const BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "battlefield_entry_player_version",
    "state.battlefield_entry_player_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2],
);

const EVOLVE_OBSERVATION_KEYS: [&str; 4] = [
    "last_known",
    "reference",
    "schema_version",
    "zone_change_counter",
];

const EVOLVE_CHARACTERISTICS_KEYS: [&str; 3] = ["is_creature", "power", "toughness"];

// ---------------------------------------------------------------------------
// Typed dialect & admission structures
// ---------------------------------------------------------------------------

/// Decoded version for single-version (`1`) entry markers.
/// Distinguishes `Absent` from `AbsentFromNull` for lossless wire auditing
/// while both represent historical `None` semantically.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BinaryVersion {
    Absent,
    AbsentFromNull,
    V1,
}

impl BinaryVersion {
    pub(crate) fn from_presence(presence: MarkerPresence, spec: MarkerSpec) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => match spec.null {
                NullPolicy::AcceptAsNone => Ok(Self::AbsentFromNull),
                NullPolicy::RejectMalformed => Err(malformed(spec.path)),
            },
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(spec.path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::AbsentFromNull => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    /// Canonical wire presence emitted by Python `to_dict` (omits `None` markers).
    pub(crate) const fn canonical_presence(self) -> MarkerPresence {
        match self {
            Self::Absent | Self::AbsentFromNull => MarkerPresence::Absent,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn is_v1(self) -> bool {
        matches!(self, Self::V1)
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent | Self::AbsentFromNull => None,
            Self::V1 => Some(1),
        }
    }
}

/// Decoded version for `GameState.battlefield_entry_player_version`.
/// Explicit JSON `null` is rejected during admission.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BattlefieldEntryPlayerVersion {
    Absent,
    /// Historical v1: records `putting_player` on events only; default controller stays owner.
    V1EventsOnly,
    /// Current v2: CR 110.2a `putting_player` defaults destination controller + events.
    V2ControllerAndEvents,
}

impl BattlefieldEntryPlayerVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1EventsOnly),
            MarkerPresence::Version(2) => Ok(Self::V2ControllerAndEvents),
            MarkerPresence::Version(_) => {
                Err(unsupported(BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::V1EventsOnly => MarkerPresence::Version(1),
            Self::V2ControllerAndEvents => MarkerPresence::Version(2),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1EventsOnly => Some(1),
            Self::V2ControllerAndEvents => Some(2),
        }
    }

    pub(crate) const fn records_putting_player_events(self) -> bool {
        matches!(self, Self::V1EventsOnly | Self::V2ControllerAndEvents)
    }

    pub(crate) const fn defaults_controller_to_putting_player(self) -> bool {
        matches!(self, Self::V2ControllerAndEvents)
    }
}

/// Typed admission dialect covering all 8 `entry` markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EntryDialect {
    pub(crate) fetch_entry_placement: BinaryVersion,
    pub(crate) committed_library_search: BinaryVersion,
    pub(crate) explore_action: BinaryVersion,
    pub(crate) evolve_entrant_lki: BinaryVersion,
    pub(crate) entry_timestamp: BinaryVersion,
    pub(crate) library_selection_knowledge: BinaryVersion,
    pub(crate) land_entry_affordability: BinaryVersion,
    pub(crate) battlefield_entry_player: BattlefieldEntryPlayerVersion,
}

/// Exact incoming wire presence for lossless round-trip verification in `write.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EntryPresence {
    pub(crate) fetch_entry_placement: MarkerPresence,
    pub(crate) committed_library_search: MarkerPresence,
    pub(crate) explore_action: MarkerPresence,
    pub(crate) evolve_entrant_lki: MarkerPresence,
    pub(crate) entry_timestamp: MarkerPresence,
    pub(crate) library_selection_knowledge: MarkerPresence,
    pub(crate) land_entry_affordability: MarkerPresence,
    pub(crate) battlefield_entry_player: MarkerPresence,
}

/// Full read-side admission output for the `entry` marker family.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EntryAdmissionInput {
    pub(crate) dialect: EntryDialect,
    pub(crate) presence: EntryPresence,
}

/// Typed CR 702.100 evolve characteristic snapshot (`evolve.py:21-36`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EvolveEntrantCharacteristics {
    pub(crate) is_creature: bool,
    pub(crate) power: i64,
    pub(crate) toughness: i64,
}

impl EvolveEntrantCharacteristics {
    /// Return the intervening-if comparison for one evolve instance (`evolve.py:101-116`).
    pub(crate) const fn evolve_condition_holds(source: Self, entered: Self) -> bool {
        source.is_creature
            && entered.is_creature
            && (entered.power > source.power || entered.toughness > source.toughness)
    }
}

/// Typed, incarnation-bound evolve entrant observation (`evolve.py:51-98`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedEvolveObservation {
    pub(crate) reference: String,
    pub(crate) zone_change_counter: u64,
    pub(crate) last_known: Option<EvolveEntrantCharacteristics>,
}

/// Multi-viewer library card visibility payload for admission/restoration.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedLibraryVisibility {
    pub(crate) object: ObjectRef,
    pub(crate) known_to: BTreeSet<SeatId>,
    pub(crate) revealed_to: BTreeSet<SeatId>,
    pub(crate) top_disclosed: bool,
}

/// One seat's validated simultaneous entry timestamp permutation.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedEntryOrder {
    pub(crate) controller: SeatId,
    pub(crate) ordered_refs: Vec<String>,
}

// ---------------------------------------------------------------------------
// Checkpoint admission reader
// ---------------------------------------------------------------------------

/// Read, strictly validate, and verify manifest `format` parity for all 8
/// `entry` markers from a `VerifiedCheckpoint` without `serde_json::Value`.
pub(crate) fn read_entry(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<EntryAdmissionInput> {
    let fetch_entry_placement_presence =
        read_checkpoint_marker(verified, FETCH_ENTRY_PLACEMENT_VERSION_SPEC)?;
    let committed_library_search_presence =
        read_checkpoint_marker(verified, COMMITTED_LIBRARY_SEARCH_VERSION_SPEC)?;
    let explore_action_presence = read_checkpoint_marker(verified, EXPLORE_ACTION_VERSION_SPEC)?;
    let evolve_entrant_lki_presence =
        read_checkpoint_marker(verified, EVOLVE_ENTRANT_LKI_VERSION_SPEC)?;
    let entry_timestamp_presence = read_checkpoint_marker(verified, ENTRY_TIMESTAMP_VERSION_SPEC)?;
    let library_selection_knowledge_presence =
        read_checkpoint_marker(verified, LIBRARY_SELECTION_KNOWLEDGE_VERSION_SPEC)?;
    let land_entry_affordability_presence =
        read_checkpoint_marker(verified, LAND_ENTRY_AFFORDABILITY_VERSION_SPEC)?;
    let battlefield_entry_player_presence =
        read_checkpoint_marker(verified, BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC)?;

    // Manifest `format` parity rules per `quorune/record_state_provenance.py`:
    // - 7 of 8 reject explicit `null` in `manifest.format`.
    // - Only `land_entry_affordability_version` accepts explicit `null` when state is `None`.
    // - `explore_action_version` and `library_selection_knowledge_version` map absent -> `0`.
    validate_manifest_marker_parity(
        manifest_format,
        FETCH_ENTRY_PLACEMENT_VERSION_SPEC.wire_name,
        FETCH_ENTRY_PLACEMENT_VERSION_SPEC.path,
        fetch_entry_placement_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        COMMITTED_LIBRARY_SEARCH_VERSION_SPEC.wire_name,
        COMMITTED_LIBRARY_SEARCH_VERSION_SPEC.path,
        committed_library_search_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        EXPLORE_ACTION_VERSION_SPEC.wire_name,
        EXPLORE_ACTION_VERSION_SPEC.path,
        explore_action_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        EVOLVE_ENTRANT_LKI_VERSION_SPEC.wire_name,
        EVOLVE_ENTRANT_LKI_VERSION_SPEC.path,
        evolve_entrant_lki_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        ENTRY_TIMESTAMP_VERSION_SPEC.wire_name,
        ENTRY_TIMESTAMP_VERSION_SPEC.path,
        entry_timestamp_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        LIBRARY_SELECTION_KNOWLEDGE_VERSION_SPEC.wire_name,
        LIBRARY_SELECTION_KNOWLEDGE_VERSION_SPEC.path,
        library_selection_knowledge_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        LAND_ENTRY_AFFORDABILITY_VERSION_SPEC.wire_name,
        LAND_ENTRY_AFFORDABILITY_VERSION_SPEC.path,
        land_entry_affordability_presence,
        true,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC.wire_name,
        BATTLEFIELD_ENTRY_PLAYER_VERSION_SPEC.path,
        battlefield_entry_player_presence,
        false,
        None,
        &[1, 2],
    )?;

    let dialect = EntryDialect {
        fetch_entry_placement: BinaryVersion::from_presence(
            fetch_entry_placement_presence,
            FETCH_ENTRY_PLACEMENT_VERSION_SPEC,
        )?,
        committed_library_search: BinaryVersion::from_presence(
            committed_library_search_presence,
            COMMITTED_LIBRARY_SEARCH_VERSION_SPEC,
        )?,
        explore_action: BinaryVersion::from_presence(
            explore_action_presence,
            EXPLORE_ACTION_VERSION_SPEC,
        )?,
        evolve_entrant_lki: BinaryVersion::from_presence(
            evolve_entrant_lki_presence,
            EVOLVE_ENTRANT_LKI_VERSION_SPEC,
        )?,
        entry_timestamp: BinaryVersion::from_presence(
            entry_timestamp_presence,
            ENTRY_TIMESTAMP_VERSION_SPEC,
        )?,
        library_selection_knowledge: BinaryVersion::from_presence(
            library_selection_knowledge_presence,
            LIBRARY_SELECTION_KNOWLEDGE_VERSION_SPEC,
        )?,
        land_entry_affordability: BinaryVersion::from_presence(
            land_entry_affordability_presence,
            LAND_ENTRY_AFFORDABILITY_VERSION_SPEC,
        )?,
        battlefield_entry_player: BattlefieldEntryPlayerVersion::from_presence(
            battlefield_entry_player_presence,
        )?,
    };

    let presence = EntryPresence {
        fetch_entry_placement: fetch_entry_placement_presence,
        committed_library_search: committed_library_search_presence,
        explore_action: explore_action_presence,
        evolve_entrant_lki: evolve_entrant_lki_presence,
        entry_timestamp: entry_timestamp_presence,
        library_selection_knowledge: library_selection_knowledge_presence,
        land_entry_affordability: land_entry_affordability_presence,
        battlefield_entry_player: battlefield_entry_player_presence,
    };

    Ok(EntryAdmissionInput { dialect, presence })
}

// ---------------------------------------------------------------------------
// Domain validators & helpers
// ---------------------------------------------------------------------------

/// Strictly decode the closed `evolve_entrant_observation` JSON object (`evolve.py:80-89`).
/// Rejects duplicate/missing/extra keys, explicit `null` `schema_version`, non-exact ints,
/// and non-boolean `is_creature`.
pub(crate) fn parse_evolve_observation_raw(
    raw: &RawValue,
    path: &str,
) -> io::Result<VerifiedEvolveObservation> {
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != EVOLVE_OBSERVATION_KEYS.len()
        || !EVOLVE_OBSERVATION_KEYS
            .iter()
            .all(|key| map.contains_key(*key))
    {
        return Err(malformed(path));
    }

    let schema_path = format!("{path}.schema_version");
    let schema_raw = map
        .get("schema_version")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&schema_path))?;
    if is_json_null(schema_raw) {
        return Err(malformed(&schema_path));
    }
    let schema_version = parse_exact_u64(schema_raw, &schema_path)?;
    if schema_version != 1 {
        return Err(unsupported(&schema_path));
    }

    let ref_path = format!("{path}.reference");
    let reference = parse_exact_string(
        map.get("reference")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&ref_path))?,
        &ref_path,
    )?;
    if reference.is_empty() {
        return Err(malformed(&ref_path));
    }

    let zcc_path = format!("{path}.zone_change_counter");
    let zone_change_counter = parse_exact_u64(
        map.get("zone_change_counter")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&zcc_path))?,
        &zcc_path,
    )?;

    let lk_path = format!("{path}.last_known");
    let lk_raw = map
        .get("last_known")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&lk_path))?;
    let last_known = if is_json_null(lk_raw) {
        None
    } else {
        let lk_map = read_unique_raw_map(lk_raw, &lk_path)?;
        if lk_map.len() != EVOLVE_CHARACTERISTICS_KEYS.len()
            || !EVOLVE_CHARACTERISTICS_KEYS
                .iter()
                .all(|key| lk_map.contains_key(*key))
        {
            return Err(malformed(&lk_path));
        }
        let is_creature = parse_exact_bool(
            lk_map
                .get("is_creature")
                .map(Box::as_ref)
                .ok_or_else(|| malformed(&format!("{lk_path}.is_creature")))?,
            &format!("{lk_path}.is_creature"),
        )?;
        let power = parse_exact_i64(
            lk_map
                .get("power")
                .map(Box::as_ref)
                .ok_or_else(|| malformed(&format!("{lk_path}.power")))?,
            &format!("{lk_path}.power"),
        )?;
        let toughness = parse_exact_i64(
            lk_map
                .get("toughness")
                .map(Box::as_ref)
                .ok_or_else(|| malformed(&format!("{lk_path}.toughness")))?,
            &format!("{lk_path}.toughness"),
        )?;
        Some(EvolveEntrantCharacteristics {
            is_creature,
            power,
            toughness,
        })
    };

    Ok(VerifiedEvolveObservation {
        reference,
        zone_change_counter,
        last_known,
    })
}

/// Validate that an evolve entrant observation binds the exact entering
/// incarnation `(expected_ref, expected_zcc)` and does not attach LKI when
/// `evolve_entrant_lki_version` is absent (`evolve.py:92-98`).
pub(crate) fn validate_evolve_observation(
    dialect: EntryDialect,
    expected_ref: &str,
    expected_zcc: u64,
    raw: &VerifiedEvolveObservation,
) -> io::Result<()> {
    const PATH: &str = "evolve_entrant_observation";
    if expected_ref.is_empty() || raw.reference.is_empty() {
        return Err(malformed(PATH));
    }
    if raw.reference != expected_ref || raw.zone_change_counter != expected_zcc {
        return Err(malformed(PATH));
    }
    if !dialect.evolve_entrant_lki.is_v1() && raw.last_known.is_some() {
        return Err(malformed(&format!("{PATH}.last_known")));
    }
    Ok(())
}

/// Compute positional knowledge viewers after a library remainder is reordered
/// (`library_selection_knowledge_model.py:10-18`).
///
/// - `None` retains prior positional knowledge (public look under legacy dialect
///   or single/zero-card remainder).
/// - `Some(viewers)` replaces prior viewers (`BTreeSet::new()` clears knowledge
///   when `v1 && count > 1 && is_random`).
pub(crate) fn remainder_knowledge_viewers(
    dialect: EntryDialect,
    player: SeatId,
    looked_are_public: bool,
    is_random: bool,
    count: usize,
) -> Option<BTreeSet<SeatId>> {
    if dialect.library_selection_knowledge.is_v1() && count > 1 {
        return if is_random {
            Some(BTreeSet::new())
        } else {
            Some(BTreeSet::from([player]))
        };
    }
    if looked_are_public {
        None
    } else {
        Some(BTreeSet::from([player]))
    }
}

/// Validate simultaneous battlefield entry timestamp orders against live APNAP
/// seat order and post-replacement destination controllers
/// (`rules/batched_entry_choices.py:140-184`).
///
/// - When `orders` is `None` (implicit call without a choice continuation):
///   returns `Ok(Vec::new())` when `entry_timestamp_version != 1`, fewer than
///   2 entrants, or any controller has `> 1` entrants (never infers a player's
///   permutation from physical move order); otherwise returns the unique
///   single-entrant-per-seat order in APNAP order.
/// - When `orders` is `Some(rows)`: requires `entry_timestamp_version == 1`,
///   exact APNAP order for every seat with `> 1` entrants, exact permutation
///   per seat (no duplicates, missing refs, or extra refs), and no extra rows.
pub(crate) fn validate_entry_orders(
    dialect: EntryDialect,
    apnap_seats: &[SeatId],
    expected_by_controller: &[(SeatId, Vec<String>)],
    orders: Option<&[VerifiedEntryOrder]>,
) -> io::Result<Vec<VerifiedEntryOrder>> {
    const PATH: &str = "entry_timestamp_orders";

    let mut groups: BTreeMap<SeatId, Vec<String>> = BTreeMap::new();
    for &seat in apnap_seats {
        if groups.insert(seat, Vec::new()).is_some() {
            return Err(malformed(&format!("{PATH}.apnap_seats")));
        }
    }

    let mut seen_refs: BTreeSet<&str> = BTreeSet::new();
    let mut total_entrants = 0usize;
    for (controller, refs) in expected_by_controller {
        let Some(group) = groups.get_mut(controller) else {
            return Err(malformed(&format!("{PATH}.controller")));
        };
        for entrant_ref in refs {
            if entrant_ref.is_empty() || !seen_refs.insert(entrant_ref.as_str()) {
                return Err(malformed(&format!("{PATH}.ordered_refs")));
            }
            group.push(entrant_ref.clone());
            total_entrants += 1;
        }
    }

    let Some(rows) = orders else {
        if !dialect.entry_timestamp.is_v1() || total_entrants < 2 {
            return Ok(Vec::new());
        }
        if groups.values().any(|refs| refs.len() > 1) {
            return Ok(Vec::new());
        }
        let unique = apnap_seats
            .iter()
            .filter_map(|&seat| {
                let refs = groups.get(&seat)?;
                if refs.is_empty() {
                    None
                } else {
                    Some(VerifiedEntryOrder {
                        controller: seat,
                        ordered_refs: refs.clone(),
                    })
                }
            })
            .collect();
        return Ok(unique);
    };

    if !dialect.entry_timestamp.is_v1() {
        return Err(malformed(ENTRY_TIMESTAMP_VERSION_SPEC.path));
    }

    let mut resolved = Vec::new();
    let mut index = 0usize;
    for &seat in apnap_seats {
        let group = &groups[&seat];
        if group.is_empty() {
            continue;
        }
        if group.len() == 1 {
            resolved.push(VerifiedEntryOrder {
                controller: seat,
                ordered_refs: group.clone(),
            });
            continue;
        }
        let Some(row) = rows.get(index) else {
            return Err(malformed(PATH));
        };
        if row.controller != seat {
            return Err(malformed(&format!("{PATH}.controller")));
        }
        validate_exact_permutation(&row.ordered_refs, group, &format!("{PATH}.ordered_refs"))?;
        resolved.push(VerifiedEntryOrder {
            controller: seat,
            ordered_refs: row.ordered_refs.clone(),
        });
        index += 1;
    }

    if index != rows.len() {
        return Err(malformed(PATH));
    }

    Ok(if total_entrants > 1 {
        resolved
    } else {
        Vec::new()
    })
}

fn validate_exact_permutation(
    actual: &[String],
    expected: &[String],
    path: &str,
) -> io::Result<()> {
    if actual.len() != expected.len() {
        return Err(malformed(path));
    }
    let expected_set: BTreeSet<&str> = expected.iter().map(String::as_str).collect();
    let mut seen: BTreeSet<&str> = BTreeSet::new();
    for item in actual {
        if item.is_empty() || !expected_set.contains(item.as_str()) || !seen.insert(item.as_str()) {
            return Err(malformed(path));
        }
    }
    if seen.len() != expected_set.len() {
        return Err(malformed(path));
    }
    Ok(())
}
