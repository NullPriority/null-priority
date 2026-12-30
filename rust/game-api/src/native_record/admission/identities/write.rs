//! Projection, monotonic counter updates, and round-trip verification for the
//! 9 `identities` fields.
//!
//! Never coerces version markers (`Absent`, `Null`, `Version(v)`), never drops
//! untouched `ref_counters` keys, never invents defaults, and fails closed on
//! overflow or round-trip drift.

use std::collections::BTreeMap;
use std::io;

use serde_json::value::{RawValue, to_raw_value};

use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
    write_state_marker_presence,
};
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
    if actual.zone_change_counter != expected.zone_change_counter {
        return Err(malformed("cards.zone_change_counter"));
    }
    if actual.zone != expected.zone {
        return Err(malformed("cards.zone"));
    }
    if actual.owner != expected.owner {
        return Err(malformed("cards.owner"));
    }
    if actual.controller != expected.controller {
        return Err(malformed("cards.controller"));
    }
    if actual.is_commander != expected.is_commander {
        return Err(malformed("cards.is_commander"));
    }
    if actual.commander_designation_id != expected.commander_designation_id {
        return Err(malformed("cards.commander_designation_id"));
    }
    if actual.logical_object_id() != expected.logical_object_id() {
        return Err(malformed("cards.logical_object_id"));
    }
    Ok(())
}

/// Verify that an event or alias reference binds strictly to the exact admitted
/// object incarnation (`object_id@zone_change_counter`), stable `object_id`, and
/// live public `ref`. Rejects stale incarnations after zone changes and any
/// mismatched ID or alias.
pub(crate) fn verify_event_or_alias_binding(
    expected: &ValidatedCardIdentity,
    claimed_object_id: &str,
    claimed_logical_id: &str,
    claimed_ref: &str,
) -> io::Result<()> {
    if claimed_object_id.is_empty() || claimed_object_id != expected.object_id {
        return Err(malformed("cards.object_id"));
    }
    if claimed_logical_id.is_empty() || claimed_logical_id != expected.logical_object_id() {
        return Err(malformed("cards.logical_object_id"));
    }
    if claimed_ref.is_empty() || claimed_ref != expected.public_ref {
        return Err(malformed("cards.ref"));
    }
    Ok(())
}

/// Perform a zone-change mutation for `object_id` on `draft`'s `state.cards`
/// map using `permanent_entry_counter(old.zone_change_counter, dialect)`,
/// incrementing incarnation under `V1Successor` and failing closed on unknown
/// objects, same-zone no-ops, invalid inputs, dungeon invariant violations,
/// draft/projection drift, or counter overflow without modifying `draft`.
pub(crate) fn transition_object_zone_on_draft(
    projection: &IdentityProjection,
    draft: &mut CheckpointDraft<'_>,
    object_id: &str,
    new_zone: &str,
    new_controller: Option<&str>,
) -> io::Result<ValidatedCardIdentity> {
    if new_zone.is_empty() || new_zone.trim() != new_zone {
        return Err(malformed("cards.zone"));
    }
    if let Some(controller) = new_controller
        && (controller.is_empty() || controller.trim() != controller)
    {
        return Err(malformed("cards.controller"));
    }
    let dialect =
        PermanentEntryDialect::from_presence(projection.permanent_entry_identity_version)?;
    let old = projection
        .objects
        .get(object_id)
        .ok_or_else(|| malformed("cards.object_id"))?;
    if new_zone == old.zone {
        return Err(malformed("cards.zone"));
    }
    let next_controller = new_controller.unwrap_or(old.controller.as_str());
    if old.kind == StockObjectKind::Dungeon
        && (new_zone != "command" || old.owner != next_controller || old.is_commander)
    {
        return Err(malformed("cards.object_kind"));
    }
    let next_zcc_u64 = permanent_entry_counter(u64::from(old.zone_change_counter), dialect)?;
    let next_zcc =
        u32::try_from(next_zcc_u64).map_err(|_| malformed("cards.zone_change_counter"))?;

    let raw_cards = draft
        .state_member("cards")
        .ok_or_else(|| malformed("state.cards"))?;
    let mut cards_map = read_unique_raw_map(raw_cards, "state.cards")?;
    let card_path = format!("cards.{object_id}");
    let raw_card = cards_map
        .get(object_id)
        .ok_or_else(|| malformed(&format!("{card_path}.object_id")))?;
    let mut card_map = read_unique_raw_map(raw_card, &card_path)?;

    let draft_object_id = card_map
        .get("object_id")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.object_id")))?;
    if parse_exact_string(draft_object_id, &format!("{card_path}.object_id"))? != old.object_id {
        return Err(malformed(&format!("{card_path}.object_id")));
    }
    let draft_ref = card_map
        .get("ref")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.ref")))?;
    if parse_exact_string(draft_ref, &format!("{card_path}.ref"))? != old.public_ref {
        return Err(malformed(&format!("{card_path}.ref")));
    }
    let draft_zone = card_map
        .get("zone")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.zone")))?;
    if parse_exact_string(draft_zone, &format!("{card_path}.zone"))? != old.zone {
        return Err(malformed(&format!("{card_path}.zone")));
    }
    let draft_zcc = card_map
        .get("zone_change_counter")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.zone_change_counter")))?;
    let draft_zcc_val = u32::try_from(parse_exact_u64(
        draft_zcc,
        &format!("{card_path}.zone_change_counter"),
    )?)
    .map_err(|_| malformed(&format!("{card_path}.zone_change_counter")))?;
    if draft_zcc_val != old.zone_change_counter {
        return Err(malformed(&format!("{card_path}.zone_change_counter")));
    }
    let draft_owner = card_map
        .get("owner")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.owner")))?;
    if parse_exact_string(draft_owner, &format!("{card_path}.owner"))? != old.owner {
        return Err(malformed(&format!("{card_path}.owner")));
    }
    let draft_controller = card_map
        .get("controller")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{card_path}.controller")))?;
    if parse_exact_string(draft_controller, &format!("{card_path}.controller"))? != old.controller
    {
        return Err(malformed(&format!("{card_path}.controller")));
    }
    let draft_is_commander = match card_map.get("is_commander").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, &format!("{card_path}.is_commander"))?,
    };
    if draft_is_commander != old.is_commander {
        return Err(malformed(&format!("{card_path}.is_commander")));
    }
    let draft_designation = match card_map.get("commander_designation_id").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let value = parse_exact_string(raw, &format!("{card_path}.commander_designation_id"))?;
            if value.is_empty() || value.trim() != value || !draft_is_commander {
                return Err(malformed(&format!("{card_path}.commander_designation_id")));
            }
            Some(value)
        }
    };
    if draft_designation != old.commander_designation_id {
        return Err(malformed(&format!("{card_path}.commander_designation_id")));
    }

    card_map.insert(
        "zone".to_owned(),
        to_raw_value(new_zone).map_err(io::Error::other)?,
    );
    card_map.insert(
        "zone_change_counter".to_owned(),
        to_raw_value(&next_zcc).map_err(io::Error::other)?,
    );
    card_map.insert(
        "controller".to_owned(),
        to_raw_value(next_controller).map_err(io::Error::other)?,
    );
    let updated_raw = to_raw_value(&card_map).map_err(io::Error::other)?;
    cards_map.insert(object_id.to_owned(), updated_raw);
    draft.set("cards", &cards_map)?;

    let mut updated = old.clone();
    updated.zone_change_counter = next_zcc;
    updated.zone = new_zone.to_owned();
    updated.controller = next_controller.to_owned();
    Ok(updated)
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
/// regressed), and all bound object identity fields (stable ID, ref, kind,
/// `is_token`, incarnation, zone, owner, controller, commander role and
/// designation, and `logical_object_id`).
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
