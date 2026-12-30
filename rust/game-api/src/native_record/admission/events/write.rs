//! Write-side checkpoint projection, behavioral binding, and round-trip
//! verification for the 8 saved-game v3 event/damage/replacement markers.
//!
//! Preserves exact wire presence (`Absent` vs `Null` vs historical/current
//! `Version(v)`) for all 8 markers without silently upgrading historical
//! dialects, never emits explicit JSON `null` for
//! `shield_counter_damage_version` or `damage_prevention_result_version`, and
//! keeps hidden-information masking strict under
//! `ability_source_information_version == 4`.

use std::collections::BTreeMap;
use std::io;

use serde_json::value::RawValue;

use crate::native_record::admission::write_state_marker_presence;
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

/// Local CR 616 replacement class mirror for unearth leave replacements.
/// Maps directly to `_quorune_rules_native::game::events::replacement_order::ReplacementClass`
/// once Codex exports `pub use replacement_order::ReplacementClass;` from `game/events.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum UnearthReplacementClass {
    SelfReplacement,
    Other,
}

use super::read::{
    AbilitySourceInfoVersion, BinaryVersion, EventsAdmissionInput, EventsReadSpec, MarkerMode,
    PermanentEventStateVer, read_events,
};

const TAP_STATE_EVENT_VERSION_KEY: &str = "tap_state_event_version";
const SHIELD_COUNTER_DAMAGE_VERSION_KEY: &str = "shield_counter_damage_version";
const DAMAGE_PREVENTION_RESULT_VERSION_KEY: &str = "damage_prevention_result_version";
const ABILITY_SOURCE_INFORMATION_VERSION_KEY: &str = "ability_source_information_version";
const PERMANENT_EVENT_STATE_VERSION_KEY: &str = "permanent_event_state_version";
const EFFECT_DESTRUCTION_REPLACEMENT_VERSION_KEY: &str = "effect_destruction_replacement_version";
const UNEARTH_LEAVE_REPLACEMENT_VERSION_KEY: &str = "unearth_leave_replacement_version";
const COUNTER_QUANTITY_PROVENANCE_VERSION_KEY: &str = "counter_quantity_provenance_version";

/// Lossless checkpoint projection of the 8 validated event/damage/replacement
/// version markers and their admission-time cross-field invariants.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct EventsProjection {
    pub(crate) spec: EventsReadSpec,
    pub(crate) has_damage_proposal_continuation: bool,
    pub(crate) shield_counter_card_count: usize,
    pub(crate) unearthed_battlefield_card_count: usize,
}

/// Convert a validated `EventsAdmissionInput` into an `EventsProjection`
/// without rewriting any marker presence or upgrading any historical version.
pub(crate) fn from_verified(verified: EventsAdmissionInput) -> EventsProjection {
    EventsProjection {
        spec: verified.spec,
        has_damage_proposal_continuation: verified.has_damage_proposal_continuation,
        shield_counter_card_count: verified.shield_counter_card_count,
        unearthed_battlefield_card_count: verified.unearthed_battlefield_card_count,
    }
}

/// Write all 8 event/damage/replacement markers onto `draft`, preserving exact
/// `Absent`, `Null`, and historical/current `Version(v)` shapes.
///
/// - Never emits explicit JSON `null` for `shield_counter_damage_version` or
///   `damage_prevention_result_version` (fails closed with `malformed`).
/// - Rejects any mismatch between a marker's wire presence and typed mode.
/// - Preserves historical versions (`1..=3` for
///   `ability_source_information_version`, `1` for
///   `permanent_event_state_version`) verbatim without upgrading.
pub(crate) fn apply_to_draft(
    projection: &EventsProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let spec = &projection.spec;

    validate_binary_marker(
        spec.tap_state_event,
        true,
        "state.tap_state_event_version",
    )?;
    validate_binary_marker(
        spec.shield_counter_damage,
        false,
        "state.shield_counter_damage_version",
    )?;
    validate_binary_marker(
        spec.damage_prevention_result,
        false,
        "state.damage_prevention_result_version",
    )?;
    validate_ability_source_info_marker(
        spec.ability_source_information,
        "state.ability_source_information_version",
    )?;
    validate_permanent_event_state_marker(
        spec.permanent_event_state,
        "state.permanent_event_state_version",
    )?;
    validate_binary_marker(
        spec.effect_destruction_replacement,
        true,
        "state.effect_destruction_replacement_version",
    )?;
    validate_binary_marker(
        spec.unearth_leave_replacement,
        true,
        "state.unearth_leave_replacement_version",
    )?;
    validate_binary_marker(
        spec.counter_quantity_provenance,
        true,
        "state.counter_quantity_provenance_version",
    )?;

    if projection.has_damage_proposal_continuation
        && spec.damage_prevention_result.mode != BinaryVersion::V1
    {
        return Err(malformed("state.damage_prevention_result_version"));
    }

    write_state_marker_presence(
        draft,
        TAP_STATE_EVENT_VERSION_KEY,
        spec.tap_state_event.wire,
    )?;
    write_state_marker_presence(
        draft,
        SHIELD_COUNTER_DAMAGE_VERSION_KEY,
        spec.shield_counter_damage.wire,
    )?;
    write_state_marker_presence(
        draft,
        DAMAGE_PREVENTION_RESULT_VERSION_KEY,
        spec.damage_prevention_result.wire,
    )?;
    write_state_marker_presence(
        draft,
        ABILITY_SOURCE_INFORMATION_VERSION_KEY,
        spec.ability_source_information.wire,
    )?;
    write_state_marker_presence(
        draft,
        PERMANENT_EVENT_STATE_VERSION_KEY,
        spec.permanent_event_state.wire,
    )?;
    write_state_marker_presence(
        draft,
        EFFECT_DESTRUCTION_REPLACEMENT_VERSION_KEY,
        spec.effect_destruction_replacement.wire,
    )?;
    write_state_marker_presence(
        draft,
        UNEARTH_LEAVE_REPLACEMENT_VERSION_KEY,
        spec.unearth_leave_replacement.wire,
    )?;
    write_state_marker_presence(
        draft,
        COUNTER_QUANTITY_PROVENANCE_VERSION_KEY,
        spec.counter_quantity_provenance.wire,
    )?;

    Ok(())
}

/// Re-decode `reopened` via `read_events` and confirm exact preservation of all
/// 8 version markers (both wire presence and typed mode) and the pending
/// `damage_proposal_ids` continuation invariant.
pub(crate) fn verify_round_trip(
    projection: &EventsProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let actual = from_verified(read_events(reopened, manifest_format)?);

    if actual.spec.tap_state_event != projection.spec.tap_state_event {
        return Err(malformed("state.tap_state_event_version"));
    }
    if actual.spec.shield_counter_damage != projection.spec.shield_counter_damage {
        return Err(malformed("state.shield_counter_damage_version"));
    }
    if actual.spec.damage_prevention_result != projection.spec.damage_prevention_result {
        return Err(malformed("state.damage_prevention_result_version"));
    }
    if actual.spec.ability_source_information != projection.spec.ability_source_information {
        return Err(malformed("state.ability_source_information_version"));
    }
    if actual.spec.permanent_event_state != projection.spec.permanent_event_state {
        return Err(malformed("state.permanent_event_state_version"));
    }
    if actual.spec.effect_destruction_replacement != projection.spec.effect_destruction_replacement
    {
        return Err(malformed("state.effect_destruction_replacement_version"));
    }
    if actual.spec.unearth_leave_replacement != projection.spec.unearth_leave_replacement {
        return Err(malformed("state.unearth_leave_replacement_version"));
    }
    if actual.spec.counter_quantity_provenance != projection.spec.counter_quantity_provenance {
        return Err(malformed("state.counter_quantity_provenance_version"));
    }
    if actual.has_damage_proposal_continuation != projection.has_damage_proposal_continuation {
        return Err(malformed("state.damage_proposal_ids"));
    }

    Ok(())
}

/// Bind the CR 616 replacement class for unearth leave replacements from the
/// admitted `unearth_leave_replacement_version` dialect:
/// - `Version(1)` (`BinaryVersion::V1`) => `UnearthReplacementClass::Other`
/// - `Absent` / `Null` (`BinaryVersion::Legacy`) => `UnearthReplacementClass::SelfReplacement`
pub(crate) fn unearth_replacement_class(spec: &EventsReadSpec) -> UnearthReplacementClass {
    match spec.unearth_leave_replacement.mode {
        BinaryVersion::V1 => UnearthReplacementClass::Other,
        BinaryVersion::Legacy => UnearthReplacementClass::SelfReplacement,
    }
}

/// Hidden-information projection for `public_source_name` under
/// `ability_source_information_version`:
/// - Versions `Legacy`, `1`, `2`, `3`: returns `None` (omit field).
/// - Version `4`:
///   - `"battlefield"` or `"stack"`: returns `Some(!face_down)` (`Some(true)`
///     for face-up name, `Some(false)` to mask face-down sources to `""`).
///   - `"graveyard"`: returns `Some(true)` when face-up, `None` when face-down.
///   - Any other (private) zone: returns `None`.
pub(crate) fn allows_public_source_name(
    spec: &EventsReadSpec,
    zone: &str,
    face_down: bool,
) -> Option<bool> {
    match spec.ability_source_information.mode {
        AbilitySourceInfoVersion::V4 => match zone {
            "battlefield" | "stack" => Some(!face_down),
            "graveyard" => {
                if face_down {
                    None
                } else {
                    Some(true)
                }
            }
            _ => None,
        },
        AbilitySourceInfoVersion::Legacy
        | AbilitySourceInfoVersion::V1
        | AbilitySourceInfoVersion::V2
        | AbilitySourceInfoVersion::V3 => None,
    }
}

fn validate_binary_marker(
    marker: MarkerMode<BinaryVersion>,
    allow_null: bool,
    path: &str,
) -> io::Result<()> {
    match (marker.wire, marker.mode) {
        (MarkerPresence::Absent, BinaryVersion::Legacy) => Ok(()),
        (MarkerPresence::Null, BinaryVersion::Legacy) if allow_null => Ok(()),
        (MarkerPresence::Null, _) => Err(malformed(path)),
        (MarkerPresence::Version(1), BinaryVersion::V1) => Ok(()),
        (MarkerPresence::Version(_), BinaryVersion::V1) => Err(unsupported(path)),
        _ => Err(malformed(path)),
    }
}

fn validate_ability_source_info_marker(
    marker: MarkerMode<AbilitySourceInfoVersion>,
    path: &str,
) -> io::Result<()> {
    match (marker.wire, marker.mode) {
        (MarkerPresence::Absent | MarkerPresence::Null, AbilitySourceInfoVersion::Legacy)
        | (MarkerPresence::Version(1), AbilitySourceInfoVersion::V1)
        | (MarkerPresence::Version(2), AbilitySourceInfoVersion::V2)
        | (MarkerPresence::Version(3), AbilitySourceInfoVersion::V3)
        | (MarkerPresence::Version(4), AbilitySourceInfoVersion::V4) => Ok(()),
        (
            MarkerPresence::Version(_),
            AbilitySourceInfoVersion::V1
            | AbilitySourceInfoVersion::V2
            | AbilitySourceInfoVersion::V3
            | AbilitySourceInfoVersion::V4,
        ) => Err(unsupported(path)),
        _ => Err(malformed(path)),
    }
}

fn validate_permanent_event_state_marker(
    marker: MarkerMode<PermanentEventStateVer>,
    path: &str,
) -> io::Result<()> {
    match (marker.wire, marker.mode) {
        (MarkerPresence::Absent | MarkerPresence::Null, PermanentEventStateVer::Legacy)
        | (MarkerPresence::Version(1), PermanentEventStateVer::V1)
        | (MarkerPresence::Version(2), PermanentEventStateVer::V2) => Ok(()),
        (
            MarkerPresence::Version(_),
            PermanentEventStateVer::V1 | PermanentEventStateVer::V2,
        ) => Err(unsupported(path)),
        _ => Err(malformed(path)),
    }
}
