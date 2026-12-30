//! Write-side checkpoint projection, behavioral predicates, and cold-reopen
//! round-trip verification for the 7 saved-game v3 `schedule` fields:
//! - 4 `GameState` markers: `priority_concession_stabilization_version`,
//!   `elimination_event_publication_version`, `post_resolution_priority_version`,
//!   `departed_turn_boundary_version` (plus companions
//!   `priority_concession_resume_from` and `post_resolution_priority_seat`)
//! - 3 `GameConfig` markers: `priority_special_actions_version`,
//!   `mulligan_bottom_on_keep_version`, `opening_draw_step_version`
//!
//! Preserves exact wire presence (`Absent`, `Null`, `Version(1)`) without
//! coercing historical markers, preserves the original `roster_len` (never
//! shrinking to survivor count), and validates all invariants before mutating
//! `draft` or `config_out` (rollback-on-error).

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{
    write_config_marker_presence, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::*;

const CONCESSION_STABILIZATION_WIRE: &str = "priority_concession_stabilization_version";
const ELIMINATION_PUBLICATION_WIRE: &str = "elimination_event_publication_version";
const POST_RESOLUTION_PRIORITY_WIRE: &str = "post_resolution_priority_version";
const DEPARTED_TURN_BOUNDARY_WIRE: &str = "departed_turn_boundary_version";
const CONCESSION_RESUME_FROM_WIRE: &str = "priority_concession_resume_from";
const POST_RESOLUTION_SEAT_WIRE: &str = "post_resolution_priority_seat";

const SPECIAL_ACTIONS_WIRE: &str = "priority_special_actions_version";
const MULLIGAN_BOTTOM_ON_KEEP_WIRE: &str = "mulligan_bottom_on_keep_version";
const OPENING_DRAW_STEP_WIRE: &str = "opening_draw_step_version";

/// Immutable, validated schedule marker and roster-lifecycle projection
/// retained across checkpoint writes and verified on cold reopen.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ScheduleProjection {
    pub(crate) state_markers: ScheduleStateMarkers,
    pub(crate) config_markers: ScheduleConfigMarkers,
    pub(crate) priority_concession_stabilization_version: MarkerPresence,
    pub(crate) elimination_event_publication_version: MarkerPresence,
    pub(crate) post_resolution_priority_version: MarkerPresence,
    pub(crate) departed_turn_boundary_version: MarkerPresence,
    pub(crate) priority_concession_resume_from: Option<String>,
    pub(crate) post_resolution_priority_seat: Option<String>,
    pub(crate) priority_special_actions_version: MarkerPresence,
    pub(crate) mulligan_bottom_on_keep_version: MarkerPresence,
    pub(crate) opening_draw_step_version: MarkerPresence,
    /// Original `len(turn_order)` roster size; never shrunk to survivor count.
    pub(crate) roster_len: usize,
    pub(crate) live_seats: Vec<String>,
    pub(crate) departed_seats: Vec<String>,
    pub(crate) priority_epoch: u64,
}

/// Convert a validated `ScheduleAdmissionInput` into an immutable
/// `ScheduleProjection`, preserving exact `Absent`, `Null` (state-only
/// `departed_turn_boundary_version`), and `Version(1)` presence and retaining
/// the original `roster_len`.
pub(crate) fn from_verified(verified: ScheduleAdmissionInput) -> ScheduleProjection {
    let priority_concession_stabilization_version =
        binary_version_presence(verified.state_markers.priority_concession_stabilization);
    let elimination_event_publication_version =
        binary_version_presence(verified.state_markers.elimination_event_publication);
    let post_resolution_priority_version =
        binary_version_presence(verified.state_markers.post_resolution_priority);
    let departed_turn_boundary_version =
        departed_turn_presence(verified.state_markers.departed_turn_boundary);
    let priority_concession_resume_from =
        verified.state_markers.priority_concession_resume_from.clone();
    let post_resolution_priority_seat =
        verified.state_markers.post_resolution_priority_seat.clone();

    let priority_special_actions_version =
        binary_version_presence(verified.config_markers.priority_special_actions);
    let mulligan_bottom_on_keep_version =
        binary_version_presence(verified.config_markers.mulligan_bottom_on_keep);
    let opening_draw_step_version =
        binary_version_presence(verified.config_markers.opening_draw_step);

    ScheduleProjection {
        state_markers: verified.state_markers,
        config_markers: verified.config_markers,
        priority_concession_stabilization_version,
        elimination_event_publication_version,
        post_resolution_priority_version,
        departed_turn_boundary_version,
        priority_concession_resume_from,
        post_resolution_priority_seat,
        priority_special_actions_version,
        mulligan_bottom_on_keep_version,
        opening_draw_step_version,
        roster_len: verified.roster_len,
        live_seats: verified.live_seats,
        departed_seats: verified.departed_seats,
        priority_epoch: verified.priority_epoch,
    }
}

/// Apply all 4 state markers, 2 companion seat anchors, and 3 config markers
/// onto `draft` and `config_out`.
///
/// Validates all marker and roster invariants before mutating either output so
/// any failure leaves `draft` and `config_out` unchanged (rollback-on-error):
/// - Preserves exact `Absent`, `Null` (state-only
///   `departed_turn_boundary_version`), and `Version(1)` wire forms.
/// - Rejects explicit `Null` on the 6 strict binary version markers.
/// - Verifies `turn_order` length on `draft` matches the original `roster_len`
///   and never shrinks the roster to the survivor count.
pub(crate) fn apply_to_draft(
    projection: &ScheduleProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_projection(projection)?;
    validate_draft_roster_len(draft, projection.roster_len)?;

    write_state_marker_presence(
        draft,
        CONCESSION_STABILIZATION_WIRE,
        projection.priority_concession_stabilization_version,
    )?;
    write_state_marker_presence(
        draft,
        ELIMINATION_PUBLICATION_WIRE,
        projection.elimination_event_publication_version,
    )?;
    write_state_marker_presence(
        draft,
        POST_RESOLUTION_PRIORITY_WIRE,
        projection.post_resolution_priority_version,
    )?;
    write_state_marker_presence(
        draft,
        DEPARTED_TURN_BOUNDARY_WIRE,
        projection.departed_turn_boundary_version,
    )?;

    match &projection.priority_concession_resume_from {
        Some(seat) => draft.set(CONCESSION_RESUME_FROM_WIRE, seat)?,
        None => draft.remove(CONCESSION_RESUME_FROM_WIRE)?,
    }
    match &projection.post_resolution_priority_seat {
        Some(seat) => draft.set(POST_RESOLUTION_SEAT_WIRE, seat)?,
        None => draft.remove(POST_RESOLUTION_SEAT_WIRE)?,
    }

    write_config_marker_presence(
        config_out,
        SPECIAL_ACTIONS_WIRE,
        projection.priority_special_actions_version,
    );
    write_config_marker_presence(
        config_out,
        MULLIGAN_BOTTOM_ON_KEEP_WIRE,
        projection.mulligan_bottom_on_keep_version,
    );
    write_config_marker_presence(
        config_out,
        OPENING_DRAW_STEP_WIRE,
        projection.opening_draw_step_version,
    );

    Ok(())
}

/// Re-decode all 7 schedule markers, companion seat anchors, and roster
/// lifecycle fields from a cold-reopened checkpoint and confirm exact parity
/// with `projection`.
pub(crate) fn verify_round_trip(
    projection: &ScheduleProjection,
    reopened: &VerifiedCheckpoint,
    config: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_verified = read_schedule(reopened, config, manifest_format)?;
    let reopened_projection = from_verified(reopened_verified);

    check_marker_eq(
        reopened_projection.priority_concession_stabilization_version,
        projection.priority_concession_stabilization_version,
        "state.priority_concession_stabilization_version",
    )?;
    check_marker_eq(
        reopened_projection.elimination_event_publication_version,
        projection.elimination_event_publication_version,
        "state.elimination_event_publication_version",
    )?;
    check_marker_eq(
        reopened_projection.post_resolution_priority_version,
        projection.post_resolution_priority_version,
        "state.post_resolution_priority_version",
    )?;
    check_marker_eq(
        reopened_projection.departed_turn_boundary_version,
        projection.departed_turn_boundary_version,
        "state.departed_turn_boundary_version",
    )?;
    if reopened_projection.priority_concession_resume_from
        != projection.priority_concession_resume_from
    {
        return Err(malformed("state.priority_concession_resume_from"));
    }
    if reopened_projection.post_resolution_priority_seat
        != projection.post_resolution_priority_seat
    {
        return Err(malformed("state.post_resolution_priority_seat"));
    }

    check_marker_eq(
        reopened_projection.priority_special_actions_version,
        projection.priority_special_actions_version,
        "config.priority_special_actions_version",
    )?;
    check_marker_eq(
        reopened_projection.mulligan_bottom_on_keep_version,
        projection.mulligan_bottom_on_keep_version,
        "config.mulligan_bottom_on_keep_version",
    )?;
    check_marker_eq(
        reopened_projection.opening_draw_step_version,
        projection.opening_draw_step_version,
        "config.opening_draw_step_version",
    )?;

    if reopened_projection.roster_len != projection.roster_len {
        return Err(malformed("state.turn_order"));
    }
    if reopened_projection.live_seats != projection.live_seats {
        return Err(malformed("state.turn_order"));
    }
    if reopened_projection.departed_seats != projection.departed_seats {
        return Err(malformed("state.eliminated_players"));
    }
    if reopened_projection.priority_epoch != projection.priority_epoch {
        return Err(malformed("state.priority_epoch"));
    }

    Ok(())
}

/// Whether `extra_q` projection filters departed seats (`departed_turn_boundary_version == 1`).
pub(crate) fn extra_q_filters_departed(state_markers: &ScheduleStateMarkers) -> bool {
    matches!(
        state_markers.departed_turn_boundary,
        DepartedTurnVersion::V1
    )
}

/// Whether priority special actions are enabled (`priority_special_actions_version == 1`).
pub(crate) fn special_actions_enabled(config_markers: &ScheduleConfigMarkers) -> bool {
    matches!(
        config_markers.priority_special_actions,
        BinaryVersion::V1
    )
}

/// Whether the turn-1 opening draw step itself is omitted per CR 103.8a-b
/// (`opening_draw_step_version == 1`).
pub(crate) fn omits_opening_draw_step(config_markers: &ScheduleConfigMarkers) -> bool {
    matches!(config_markers.opening_draw_step, BinaryVersion::V1)
}

/// Whether observer departure snapshots are published for an elimination event:
/// requires `elimination_event_publication_version == 1` and at least 2 survivors.
pub(crate) fn publishes_elimination_snapshot(
    state_markers: &ScheduleStateMarkers,
    survivors_len: usize,
) -> bool {
    matches!(
        state_markers.elimination_event_publication,
        BinaryVersion::V1
    ) && survivors_len >= 2
}

fn validate_projection(projection: &ScheduleProjection) -> io::Result<()> {
    for (presence, path) in [
        (
            projection.priority_concession_stabilization_version,
            "state.priority_concession_stabilization_version",
        ),
        (
            projection.elimination_event_publication_version,
            "state.elimination_event_publication_version",
        ),
        (
            projection.post_resolution_priority_version,
            "state.post_resolution_priority_version",
        ),
        (
            projection.priority_special_actions_version,
            "config.priority_special_actions_version",
        ),
        (
            projection.mulligan_bottom_on_keep_version,
            "config.mulligan_bottom_on_keep_version",
        ),
        (
            projection.opening_draw_step_version,
            "config.opening_draw_step_version",
        ),
    ] {
        validate_strict_binary_presence(presence, path)?;
    }

    match projection.departed_turn_boundary_version {
        MarkerPresence::Absent | MarkerPresence::Null | MarkerPresence::Version(1) => {}
        MarkerPresence::Version(_) => return Err(unsupported("state.departed_turn_boundary_version")),
    }

    // Preserve original roster cardinality; never shrink roster_len to survivors.
    let combined_len = projection
        .live_seats
        .len()
        .checked_add(projection.departed_seats.len())
        .ok_or_else(|| malformed("state.turn_order"))?;
    if projection.roster_len != combined_len {
        return Err(malformed("state.turn_order"));
    }

    if let Some(seat) = projection.priority_concession_resume_from.as_deref() {
        if projection.priority_concession_stabilization_version != MarkerPresence::Version(1) {
            return Err(malformed("state.priority_concession_resume_from"));
        }
        if !projection.departed_seats.iter().any(|s| s == seat) {
            return Err(malformed("state.priority_concession_resume_from"));
        }
    }

    if let Some(seat) = projection.post_resolution_priority_seat.as_deref() {
        if projection.post_resolution_priority_version != MarkerPresence::Version(1) {
            return Err(malformed("state.post_resolution_priority_seat"));
        }
        let in_roster = projection.live_seats.iter().any(|s| s == seat)
            || projection.departed_seats.iter().any(|s| s == seat);
        if !in_roster {
            return Err(malformed("state.post_resolution_priority_seat"));
        }
    }

    Ok(())
}

fn validate_strict_binary_presence(presence: MarkerPresence, path: &str) -> io::Result<()> {
    match presence {
        MarkerPresence::Absent | MarkerPresence::Version(1) => Ok(()),
        MarkerPresence::Null => Err(malformed(path)),
        MarkerPresence::Version(_) => Err(unsupported(path)),
    }
}

fn validate_draft_roster_len(draft: &CheckpointDraft<'_>, expected_len: usize) -> io::Result<()> {
    let raw = draft
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let turn_order: Vec<String> =
        serde_json::from_str(raw.get()).map_err(|_| malformed("state.turn_order"))?;
    if turn_order.len() != expected_len {
        return Err(malformed("state.turn_order"));
    }
    Ok(())
}

fn check_marker_eq(
    actual: MarkerPresence,
    expected: MarkerPresence,
    path: &str,
) -> io::Result<()> {
    if actual != expected {
        return Err(malformed(path));
    }
    Ok(())
}

fn binary_version_presence(version: BinaryVersion) -> MarkerPresence {
    match version {
        BinaryVersion::Absent => MarkerPresence::Absent,
        BinaryVersion::V1 => MarkerPresence::Version(1),
    }
}

fn departed_turn_presence(version: DepartedTurnVersion) -> MarkerPresence {
    match version {
        DepartedTurnVersion::Absent => MarkerPresence::Absent,
        DepartedTurnVersion::ExplicitNullStateOnly => MarkerPresence::Null,
        DepartedTurnVersion::V1 => MarkerPresence::Version(1),
    }
}
