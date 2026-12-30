//! Write-side checkpoint projection, event-fact helpers, and cold-reopen
//! round-trip verification for the 11 saved-game v3 casting fields:
//! - 10 `StateMarker` version markers (`declare_attack_cast_version`,
//!   `cast_face_offers_version`, `legendary_sorcery_rule_version`,
//!   `cast_source_placement_version`, `target_announcement_timing_version`,
//!   `ward_mana_offer_version`, `cast_event_type_snapshot_version`,
//!   `card_play_event_fact_version`, `stack_resolution_authority_version`,
//!   `ward_discard_order_version`)
//! - `GameConfig.strict_timing`
//!
//! Preserves exact wire presence (`Absent`, `Null`, historical `Version(1)`, and
//! current `Version(2)`) without coercing historical markers, silently flipping
//! `strict_timing: false -> true`, or mutating `draft`/`config_out` on error.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::write_state_marker_presence;
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    CARD_PLAY_EVENT_FACT_VERSION_SPEC, CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC,
    CAST_FACE_OFFERS_VERSION_SPEC, CAST_SOURCE_PLACEMENT_VERSION_SPEC, CastingAdmissionInput,
    CastingDialect, DECLARE_ATTACK_CAST_VERSION_SPEC, FlagVersion,
    LEGENDARY_SORCERY_RULE_VERSION_SPEC, STACK_RESOLUTION_AUTHORITY_VERSION_SPEC,
    TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC, WARD_DISCARD_ORDER_VERSION_SPEC,
    WARD_MANA_OFFER_VERSION_SPEC, read_casting,
};

/// Immutable, validated casting marker and `strict_timing` projection retained
/// across checkpoint writes and verified on cold reopen.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CastingProjection {
    pub(crate) dialect: CastingDialect,
    pub(crate) declare_attack_cast_version: MarkerPresence,
    pub(crate) cast_face_offers_version: MarkerPresence,
    pub(crate) legendary_sorcery_rule_version: MarkerPresence,
    pub(crate) cast_source_placement_version: MarkerPresence,
    pub(crate) target_announcement_timing_version: MarkerPresence,
    pub(crate) ward_mana_offer_version: MarkerPresence,
    pub(crate) cast_event_type_snapshot_version: MarkerPresence,
    pub(crate) card_play_event_fact_version: MarkerPresence,
    pub(crate) stack_resolution_authority_version: MarkerPresence,
    pub(crate) ward_discard_order_version: MarkerPresence,
    pub(crate) strict_timing: bool,
}

/// Convert a validated `CastingAdmissionInput` into an immutable
/// `CastingProjection`, preserving exact `Absent`, `Null`, historical
/// `Version(1)`, and current `Version(2)` presence without rewrites.
pub(crate) fn from_verified(input: CastingAdmissionInput) -> CastingProjection {
    let dialect = input.dialect;
    let presence = input.presence;
    CastingProjection {
        dialect,
        declare_attack_cast_version: presence.declare_attack_cast,
        cast_face_offers_version: presence.cast_face_offers,
        legendary_sorcery_rule_version: presence.legendary_sorcery_rule,
        cast_source_placement_version: presence.cast_source_placement,
        target_announcement_timing_version: presence.target_announcement_timing,
        ward_mana_offer_version: presence.ward_mana_offer,
        cast_event_type_snapshot_version: presence.cast_event_type_snapshot,
        card_play_event_fact_version: presence.card_play_event_fact,
        stack_resolution_authority_version: presence.stack_resolution_authority,
        ward_discard_order_version: presence.ward_discard_order,
        strict_timing: dialect.strict_timing,
    }
}

/// Apply all 10 casting state markers and `config.strict_timing` onto `draft`
/// and `config_out`.
///
/// Validates all invariants before mutating either output so errors leave
/// `draft` and `config_out` untouched (rollback-on-error):
/// - Rejects `target_announcement_timing_version == 1` when
///   `cast_source_placement_version != 1`.
/// - Rejects explicit `null` on markers where Python `read_*` or provenance
///   forbids `null`.
/// - Preserves exact `Absent`, `Null` (where permitted), and historical
///   `Version(1)` vs `Version(2)` values verbatim.
/// - Rejects `strict_timing == false` as `Unsupported` instead of flipping it
///   to `true` until `rules-runtime` models `GameConfig.strict_timing`.
pub(crate) fn apply_to_draft(
    projection: &CastingProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_projection(projection)?;

    write_state_marker_presence(
        draft,
        DECLARE_ATTACK_CAST_VERSION_SPEC.wire_name,
        projection.declare_attack_cast_version,
    )?;
    write_state_marker_presence(
        draft,
        CAST_FACE_OFFERS_VERSION_SPEC.wire_name,
        projection.cast_face_offers_version,
    )?;
    write_state_marker_presence(
        draft,
        LEGENDARY_SORCERY_RULE_VERSION_SPEC.wire_name,
        projection.legendary_sorcery_rule_version,
    )?;
    write_state_marker_presence(
        draft,
        CAST_SOURCE_PLACEMENT_VERSION_SPEC.wire_name,
        projection.cast_source_placement_version,
    )?;
    write_state_marker_presence(
        draft,
        TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.wire_name,
        projection.target_announcement_timing_version,
    )?;
    write_state_marker_presence(
        draft,
        WARD_MANA_OFFER_VERSION_SPEC.wire_name,
        projection.ward_mana_offer_version,
    )?;
    write_state_marker_presence(
        draft,
        CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.wire_name,
        projection.cast_event_type_snapshot_version,
    )?;
    write_state_marker_presence(
        draft,
        CARD_PLAY_EVENT_FACT_VERSION_SPEC.wire_name,
        projection.card_play_event_fact_version,
    )?;
    write_state_marker_presence(
        draft,
        STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.wire_name,
        projection.stack_resolution_authority_version,
    )?;
    write_state_marker_presence(
        draft,
        WARD_DISCARD_ORDER_VERSION_SPEC.wire_name,
        projection.ward_discard_order_version,
    )?;

    config_out.insert(
        "strict_timing".to_owned(),
        Value::Bool(projection.strict_timing),
    );
    Ok(())
}

/// Re-decode all 11 casting fields from a cold-reopened checkpoint and confirm
/// exact parity with `projection` (including `Absent` vs `Null` vs historical
/// `Version(1)` vs `Version(2)` and exact `strict_timing`).
pub(crate) fn verify_round_trip(
    projection: &CastingProjection,
    reopened: &VerifiedCheckpoint,
    config_raw: Option<&RawValue>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_input = read_casting(reopened, config_raw, manifest_format)?;
    let reopened_projection = from_verified(reopened_input);

    check_marker_eq(
        reopened_projection.declare_attack_cast_version,
        projection.declare_attack_cast_version,
        DECLARE_ATTACK_CAST_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.cast_face_offers_version,
        projection.cast_face_offers_version,
        CAST_FACE_OFFERS_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.legendary_sorcery_rule_version,
        projection.legendary_sorcery_rule_version,
        LEGENDARY_SORCERY_RULE_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.cast_source_placement_version,
        projection.cast_source_placement_version,
        CAST_SOURCE_PLACEMENT_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.target_announcement_timing_version,
        projection.target_announcement_timing_version,
        TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.ward_mana_offer_version,
        projection.ward_mana_offer_version,
        WARD_MANA_OFFER_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.cast_event_type_snapshot_version,
        projection.cast_event_type_snapshot_version,
        CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.card_play_event_fact_version,
        projection.card_play_event_fact_version,
        CARD_PLAY_EVENT_FACT_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.stack_resolution_authority_version,
        projection.stack_resolution_authority_version,
        STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.path,
    )?;
    check_marker_eq(
        reopened_projection.ward_discard_order_version,
        projection.ward_discard_order_version,
        WARD_DISCARD_ORDER_VERSION_SPEC.path,
    )?;

    if reopened_projection.strict_timing != projection.strict_timing {
        return Err(malformed("config.strict_timing"));
    }
    if reopened_projection.dialect != projection.dialect {
        return Err(malformed("state.casting_dialect"));
    }
    Ok(())
}

/// Select the `type_line` emitted on cast events per
/// `cast_event_type_model.py`:
/// - When `cast_event_type_snapshot_version == 1`, require a non-empty
///   `effective` stack type line and emit it.
/// - When absent, emit `declared` verbatim.
pub(crate) fn cast_event_type_line<'a>(
    dialect: &CastingDialect,
    declared: &'a str,
    effective: Option<&'a str>,
) -> io::Result<&'a str> {
    if dialect.cast_event_type_snapshot == FlagVersion::V1 {
        let type_line = effective
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .ok_or_else(|| malformed(CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.path))?;
        Ok(type_line)
    } else {
        Ok(declared)
    }
}

/// Compute the optional `physical_card` event fact for `spell.cast`,
/// `spell.cast_or_copy`, and `land.play` events per `cast_event_type_model.py`:
/// - When `card_play_event_fact_version == 1`, emit `Some(is_physical_card)`.
/// - When absent, omit the field (`None`).
pub(crate) fn card_play_physical_fact(
    dialect: &CastingDialect,
    is_physical_card: bool,
) -> Option<bool> {
    if dialect.card_play_event_fact == FlagVersion::V1 {
        Some(is_physical_card)
    } else {
        None
    }
}

fn validate_projection(projection: &CastingProjection) -> io::Result<()> {
    // Forbidden explicit nulls per Python read_* and provenance rules.
    for (presence, path) in [
        (
            projection.legendary_sorcery_rule_version,
            LEGENDARY_SORCERY_RULE_VERSION_SPEC.path,
        ),
        (
            projection.cast_event_type_snapshot_version,
            CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.path,
        ),
        (
            projection.card_play_event_fact_version,
            CARD_PLAY_EVENT_FACT_VERSION_SPEC.path,
        ),
        (
            projection.target_announcement_timing_version,
            TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path,
        ),
        (
            projection.declare_attack_cast_version,
            DECLARE_ATTACK_CAST_VERSION_SPEC.path,
        ),
        (
            projection.cast_source_placement_version,
            CAST_SOURCE_PLACEMENT_VERSION_SPEC.path,
        ),
        (
            projection.stack_resolution_authority_version,
            STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.path,
        ),
        (
            projection.ward_discard_order_version,
            WARD_DISCARD_ORDER_VERSION_SPEC.path,
        ),
    ] {
        if presence == MarkerPresence::Null {
            return Err(malformed(path));
        }
    }

    // Cross-field invariant: target_announcement_timing == 1 => cast_source_placement == 1.
    if projection.target_announcement_timing_version == MarkerPresence::Version(1)
        && projection.cast_source_placement_version != MarkerPresence::Version(1)
    {
        return Err(malformed(TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path));
    }

    // Native rules-runtime GameConfig does not yet model strict_timing = false.
    if !projection.strict_timing {
        return Err(unsupported("config.strict_timing"));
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
