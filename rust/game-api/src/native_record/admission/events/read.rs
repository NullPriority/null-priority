//! Strict saved-game v3 read-side admission validator for the 8 `events` fields:
//! `tap_state_event_version`, `shield_counter_damage_version`,
//! `damage_prevention_result_version`, `ability_source_information_version`,
//! `permanent_event_state_version`, `effect_destruction_replacement_version`,
//! `unearth_leave_replacement_version`, and `counter_quantity_provenance_version`.
//!
//! Purely typed Rust 2024 module with zero `serde_json::Value` catch-alls.
//! Rules derive from `marker-codec-summary.json`, `prep/events/events-read.md`,
//! `record_state_provenance.py`, `replacement_decisions.py:925-926`,
//! `damage_modifier_state.py:25-31`, `damage_source.py:75-81`, and `unearth.py:280-281`.

use std::collections::BTreeMap;
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_i64,
    parse_exact_string, read_checkpoint_marker, read_unique_raw_map,
    validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

// ---------------------------------------------------------------------------
// Marker specs (exact `marker-codec-summary.json` rules)
// ---------------------------------------------------------------------------

/// `GameState.tap_state_event_version` (`model.py:1045`, `record_state_provenance.py:417-419`).
/// State accepts absent and explicit `null` as `None`; manifest rejects explicit `null`,
/// maps absent/`None` to `0`, and accepts only `[0, 1]`.
pub(crate) const TAP_STATE_EVENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "tap_state_event_version",
    "state.tap_state_event_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.shield_counter_damage_version` (`model.py:1068`, `damage_modifier_state.py:25-31`).
/// State accepts absent as `None` and rejects explicit `null`; manifest rejects explicit `null`.
pub(crate) const SHIELD_COUNTER_DAMAGE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "shield_counter_damage_version",
    "state.shield_counter_damage_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.damage_prevention_result_version` (`model.py:1069`, `damage_source.py:75-81`).
/// State accepts absent as `None` and rejects explicit `null`; manifest rejects explicit `null`.
pub(crate) const DAMAGE_PREVENTION_RESULT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "damage_prevention_result_version",
    "state.damage_prevention_result_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.ability_source_information_version` (`model.py:1126`).
/// Accepts absent, explicit `null`, historical `1..=3`, and current `4`.
/// Not checked in `record_state_provenance.py`.
pub(crate) const ABILITY_SOURCE_INFORMATION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "ability_source_information_version",
    "state.ability_source_information_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2, 3, 4],
);

/// `GameState.permanent_event_state_version` (`model.py:1165`, `record_state_provenance.py:524-527`).
/// State accepts absent, explicit `null`, historical `1`, and current `2`;
/// manifest rejects explicit `null`, maps absent/`None` to `0`, and accepts only `[0, 1, 2]`.
pub(crate) const PERMANENT_EVENT_STATE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "permanent_event_state_version",
    "state.permanent_event_state_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameState.effect_destruction_replacement_version` (`model.py:1174`).
/// Accepts absent and explicit `null` as `None`; only `1`.
/// Not checked in `record_state_provenance.py`.
pub(crate) const EFFECT_DESTRUCTION_REPLACEMENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "effect_destruction_replacement_version",
    "state.effect_destruction_replacement_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.unearth_leave_replacement_version` (`model.py:1182`, `record_state_provenance.py:513-516`).
/// State and manifest both accept absent and explicit `null` as `None`; only `1`.
pub(crate) const UNEARTH_LEAVE_REPLACEMENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "unearth_leave_replacement_version",
    "state.unearth_leave_replacement_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.counter_quantity_provenance_version` (`model.py:1183`).
/// Accepts absent and explicit `null` as `None`; only `1`.
/// Not checked in `record_state_provenance.py`.
pub(crate) const COUNTER_QUANTITY_PROVENANCE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "counter_quantity_provenance_version",
    "state.counter_quantity_provenance_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

// ---------------------------------------------------------------------------
// Typed version enums & admission payload
// ---------------------------------------------------------------------------

/// Decoded version for single-version (`1`) `events` markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BinaryVersion {
    Legacy,
    V1,
}

impl BinaryVersion {
    pub(crate) fn from_presence(presence: MarkerPresence, spec: MarkerSpec) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Legacy),
            MarkerPresence::Null => match spec.null {
                NullPolicy::AcceptAsNone => Ok(Self::Legacy),
                NullPolicy::RejectMalformed => Err(malformed(spec.path)),
            },
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(spec.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Legacy => None,
            Self::V1 => Some(1),
        }
    }
}

/// Decoded version for `GameState.ability_source_information_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AbilitySourceInfoVersion {
    Legacy,
    V1,
    V2,
    V3,
    V4,
}

impl AbilitySourceInfoVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::Legacy),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(3) => Ok(Self::V3),
            MarkerPresence::Version(4) => Ok(Self::V4),
            MarkerPresence::Version(_) => Err(unsupported(ABILITY_SOURCE_INFORMATION_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Legacy => None,
            Self::V1 => Some(1),
            Self::V2 => Some(2),
            Self::V3 => Some(3),
            Self::V4 => Some(4),
        }
    }
}

/// Decoded version for `GameState.permanent_event_state_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum PermanentEventStateVer {
    Legacy,
    V1,
    V2,
}

impl PermanentEventStateVer {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::Legacy),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => Err(unsupported(PERMANENT_EVENT_STATE_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Legacy => None,
            Self::V1 => Some(1),
            Self::V2 => Some(2),
        }
    }
}

/// Lossless pairing of exact incoming wire presence and typed decoded version.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct MarkerMode<T> {
    pub(crate) wire: MarkerPresence,
    pub(crate) mode: T,
}

/// Validated marker specification for all 8 `events` `GameState` markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EventsReadSpec {
    pub(crate) tap_state_event: MarkerMode<BinaryVersion>,
    pub(crate) shield_counter_damage: MarkerMode<BinaryVersion>,
    pub(crate) damage_prevention_result: MarkerMode<BinaryVersion>,
    pub(crate) ability_source_information: MarkerMode<AbilitySourceInfoVersion>,
    pub(crate) permanent_event_state: MarkerMode<PermanentEventStateVer>,
    pub(crate) effect_destruction_replacement: MarkerMode<BinaryVersion>,
    pub(crate) unearth_leave_replacement: MarkerMode<BinaryVersion>,
    pub(crate) counter_quantity_provenance: MarkerMode<BinaryVersion>,
}

/// Full read-side admission output for the `events` field family.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct EventsAdmissionInput {
    pub(crate) spec: EventsReadSpec,
    pub(crate) has_damage_proposal_continuation: bool,
    pub(crate) shield_counter_card_count: usize,
    pub(crate) unearthed_battlefield_card_count: usize,
}

// ---------------------------------------------------------------------------
// Entrypoint
// ---------------------------------------------------------------------------

/// Read and strictly validate all 8 `events` version markers, manifest
/// provenance parity (for the 5 provenance-tracked fields), and cross-field
/// invariants without falling back to `serde_json::Value`.
pub(crate) fn read_events(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<EventsAdmissionInput> {
    let tap_state_event_wire = read_checkpoint_marker(verified, TAP_STATE_EVENT_VERSION_SPEC)?;
    let shield_counter_damage_wire =
        read_checkpoint_marker(verified, SHIELD_COUNTER_DAMAGE_VERSION_SPEC)?;
    let damage_prevention_result_wire =
        read_checkpoint_marker(verified, DAMAGE_PREVENTION_RESULT_VERSION_SPEC)?;
    let ability_source_information_wire =
        read_checkpoint_marker(verified, ABILITY_SOURCE_INFORMATION_VERSION_SPEC)?;
    let permanent_event_state_wire =
        read_checkpoint_marker(verified, PERMANENT_EVENT_STATE_VERSION_SPEC)?;
    let effect_destruction_replacement_wire =
        read_checkpoint_marker(verified, EFFECT_DESTRUCTION_REPLACEMENT_VERSION_SPEC)?;
    let unearth_leave_replacement_wire =
        read_checkpoint_marker(verified, UNEARTH_LEAVE_REPLACEMENT_VERSION_SPEC)?;
    let counter_quantity_provenance_wire =
        read_checkpoint_marker(verified, COUNTER_QUANTITY_PROVENANCE_VERSION_SPEC)?;

    // Provenance parity checks for the 5 markers validated in `record_state_provenance.py`.
    // (`ability_source_information_version`, `effect_destruction_replacement_version`,
    // and `counter_quantity_provenance_version` are intentionally omitted.)
    validate_manifest_marker_parity(
        manifest_format,
        TAP_STATE_EVENT_VERSION_SPEC.wire_name,
        TAP_STATE_EVENT_VERSION_SPEC.path,
        tap_state_event_wire,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        SHIELD_COUNTER_DAMAGE_VERSION_SPEC.wire_name,
        SHIELD_COUNTER_DAMAGE_VERSION_SPEC.path,
        shield_counter_damage_wire,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        DAMAGE_PREVENTION_RESULT_VERSION_SPEC.wire_name,
        DAMAGE_PREVENTION_RESULT_VERSION_SPEC.path,
        damage_prevention_result_wire,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        PERMANENT_EVENT_STATE_VERSION_SPEC.wire_name,
        PERMANENT_EVENT_STATE_VERSION_SPEC.path,
        permanent_event_state_wire,
        false,
        Some(0),
        &[0, 1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        UNEARTH_LEAVE_REPLACEMENT_VERSION_SPEC.wire_name,
        UNEARTH_LEAVE_REPLACEMENT_VERSION_SPEC.path,
        unearth_leave_replacement_wire,
        true,
        None,
        &[1],
    )?;

    let spec = EventsReadSpec {
        tap_state_event: MarkerMode {
            wire: tap_state_event_wire,
            mode: BinaryVersion::from_presence(tap_state_event_wire, TAP_STATE_EVENT_VERSION_SPEC)?,
        },
        shield_counter_damage: MarkerMode {
            wire: shield_counter_damage_wire,
            mode: BinaryVersion::from_presence(
                shield_counter_damage_wire,
                SHIELD_COUNTER_DAMAGE_VERSION_SPEC,
            )?,
        },
        damage_prevention_result: MarkerMode {
            wire: damage_prevention_result_wire,
            mode: BinaryVersion::from_presence(
                damage_prevention_result_wire,
                DAMAGE_PREVENTION_RESULT_VERSION_SPEC,
            )?,
        },
        ability_source_information: MarkerMode {
            wire: ability_source_information_wire,
            mode: AbilitySourceInfoVersion::from_presence(ability_source_information_wire)?,
        },
        permanent_event_state: MarkerMode {
            wire: permanent_event_state_wire,
            mode: PermanentEventStateVer::from_presence(permanent_event_state_wire)?,
        },
        effect_destruction_replacement: MarkerMode {
            wire: effect_destruction_replacement_wire,
            mode: BinaryVersion::from_presence(
                effect_destruction_replacement_wire,
                EFFECT_DESTRUCTION_REPLACEMENT_VERSION_SPEC,
            )?,
        },
        unearth_leave_replacement: MarkerMode {
            wire: unearth_leave_replacement_wire,
            mode: BinaryVersion::from_presence(
                unearth_leave_replacement_wire,
                UNEARTH_LEAVE_REPLACEMENT_VERSION_SPEC,
            )?,
        },
        counter_quantity_provenance: MarkerMode {
            wire: counter_quantity_provenance_wire,
            mode: BinaryVersion::from_presence(
                counter_quantity_provenance_wire,
                COUNTER_QUANTITY_PROVENANCE_VERSION_SPEC,
            )?,
        },
    };

    // Cross-field check 1: pending `damage_proposal_ids` continuation requires
    // `damage_prevention_result_version == 1` (`replacement_decisions.py:925-926`).
    let has_damage_proposal_continuation = read_has_damage_proposal_continuation(verified)?;
    if has_damage_proposal_continuation
        && spec.damage_prevention_result.mode != BinaryVersion::V1
    {
        return Err(malformed(
            "state.pending_decision.continuation.damage_proposal_ids",
        ));
    }

    // Cross-field checks 2 & 3: non-negative shield counters and `unearthed == true`
    // restricted to `zone == "battlefield"` and `object_kind == "card"` (`unearth.py:280-281`).
    let (shield_counter_card_count, unearthed_battlefield_card_count) =
        validate_card_events_invariants(verified)?;

    Ok(EventsAdmissionInput {
        spec,
        has_damage_proposal_continuation,
        shield_counter_card_count,
        unearthed_battlefield_card_count,
    })
}

// ---------------------------------------------------------------------------
// Cross-field helpers
// ---------------------------------------------------------------------------

/// Check `state.pending_decision.continuation.damage_proposal_ids`.
/// Returns `true` when present, non-null, and non-empty.
fn read_has_damage_proposal_continuation(verified: &VerifiedCheckpoint) -> io::Result<bool> {
    let Some(decision_raw) = verified.state_member("pending_decision") else {
        return Ok(false);
    };
    if is_json_null(decision_raw) {
        return Ok(false);
    }
    let decision = read_unique_raw_map(decision_raw, "state.pending_decision")?;
    let Some(continuation_raw) = decision.get("continuation").map(Box::as_ref) else {
        return Ok(false);
    };
    if is_json_null(continuation_raw) {
        return Ok(false);
    }
    let continuation =
        read_unique_raw_map(continuation_raw, "state.pending_decision.continuation")?;
    let ids_path = "state.pending_decision.continuation.damage_proposal_ids";
    let Some(ids_raw) = continuation.get("damage_proposal_ids").map(Box::as_ref) else {
        return Ok(false);
    };
    if is_json_null(ids_raw) {
        return Ok(false);
    }
    let items = read_raw_array(ids_raw, ids_path)?;
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{ids_path}[{idx}]");
        let id = parse_exact_string(item.as_ref(), &item_path)?;
        if id.is_empty() || id.trim() != id {
            return Err(malformed(&item_path));
        }
    }
    Ok(!items.is_empty())
}

/// Validate per-card `counters.shield` (must be non-negative exact integer) and
/// `unearthed` (`true` requires `zone == "battlefield"` and `object_kind == "card"`).
/// Returns `(shield_counter_card_count, unearthed_battlefield_card_count)`.
fn validate_card_events_invariants(verified: &VerifiedCheckpoint) -> io::Result<(usize, usize)> {
    let Some(cards_raw) = verified.state_member("cards") else {
        return Ok((0, 0));
    };
    if is_json_null(cards_raw) {
        return Err(malformed("state.cards"));
    }
    let cards = read_unique_raw_map(cards_raw, "state.cards")?;

    let mut shield_counter_card_count = 0usize;
    let mut unearthed_battlefield_card_count = 0usize;

    for (object_id, card_raw) in cards {
        let card_path = format!("cards.{object_id}");
        let card = read_unique_raw_map(card_raw.as_ref(), &card_path)?;

        if let Some(counters_raw) = card.get("counters").map(Box::as_ref) {
            let counters_path = format!("{card_path}.counters");
            if is_json_null(counters_raw) {
                return Err(malformed(&counters_path));
            }
            let counters = read_unique_raw_map(counters_raw, &counters_path)?;
            if let Some(shield_raw) = counters.get("shield").map(Box::as_ref) {
                let shield_path = format!("{counters_path}.shield");
                if is_json_null(shield_raw) {
                    return Err(malformed(&shield_path));
                }
                let count = parse_exact_i64(shield_raw, &shield_path)?;
                if count < 0 {
                    return Err(malformed(&shield_path));
                }
                if count > 0 {
                    shield_counter_card_count += 1;
                }
            }
        }

        let unearthed = match card.get("unearthed").map(Box::as_ref) {
            None => false,
            Some(raw) => parse_exact_bool(raw, &format!("{card_path}.unearthed"))?,
        };
        if unearthed {
            let zone_path = format!("{card_path}.zone");
            let zone_raw = card
                .get("zone")
                .map(Box::as_ref)
                .ok_or_else(|| malformed(&zone_path))?;
            let zone = parse_exact_string(zone_raw, &zone_path)?;
            if zone != "battlefield" {
                return Err(malformed(&format!("{card_path}.unearthed")));
            }

            let kind_path = format!("{card_path}.object_kind");
            let is_card = match card.get("object_kind").map(Box::as_ref) {
                None => true,
                Some(raw) if is_json_null(raw) => return Err(malformed(&kind_path)),
                Some(raw) => parse_exact_string(raw, &kind_path)? == "card",
            };
            if !is_card {
                return Err(malformed(&format!("{card_path}.unearthed")));
            }

            unearthed_battlefield_card_count += 1;
        }
    }

    Ok((shield_counter_card_count, unearthed_battlefield_card_count))
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}
