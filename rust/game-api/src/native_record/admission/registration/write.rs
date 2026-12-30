//! Write-side checkpoint projection and round-trip verification for the 11
//! saved-game v3 registration and deck-identity fields.
//!
//! All registration fields are immutable across ordinary priority transitions.
//! This module preserves exact wire presence (`Absent` vs `Null` vs `Version(1)`)
//! and never invents defaults, synthesizes `initial_identity`, strips
//! `printing`, or leaks private card registration for hidden opponent objects.

use std::collections::BTreeMap;
use std::io;

use _quorune_rules_native::game::artifacts::Catalog;
use serde_json::{Value, value::RawValue};

use crate::native_record::admission::write_state_marker_presence;
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::malformed;
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    CommanderPairingKind, REGISTERED_IDENTITY_VERSION_SPEC, RawFormatProfile,
    RegisteredIdentityMode, VerifiedCardRegistration, VerifiedConfigRegistration,
    VerifiedRegistration,
};

/// Immutable, validated registration metadata retained across an ordinary
/// checkpoint write and verified on cold reopen.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct RegistrationProjection {
    pub(crate) config: VerifiedConfigRegistration,
    pub(crate) deck_names: BTreeMap<String, String>,
    pub(crate) commander_oracle_ids: BTreeMap<String, Vec<String>>,
    pub(crate) commander_pairings: BTreeMap<String, CommanderPairingKind>,
    pub(crate) identity_mode: RegisteredIdentityMode,
    pub(crate) registered_identity_version: MarkerPresence,
    pub(crate) cards: BTreeMap<String, VerifiedCardRegistration>,
}

/// Convert a decoded `VerifiedRegistration` into an immutable write projection,
/// preserving exact `MarkerPresence` for `registered_identity_version` and
/// raw/omitted presence for `commander_pairing`, `printing`, and
/// `initial_identity`.
pub(crate) fn from_verified(verified: VerifiedRegistration) -> RegistrationProjection {
    let registered_identity_version = identity_mode_marker(verified.identity_mode);
    RegistrationProjection {
        config: verified.config,
        deck_names: verified.deck_names,
        commander_oracle_ids: verified.commander_oracle_ids,
        commander_pairings: verified.commander_pairings,
        identity_mode: verified.identity_mode,
        registered_identity_version,
        cards: verified.cards,
    }
}

/// Apply the immutable registration projection onto `draft` and `config_out`.
///
/// - Writes validated `deck_names` and `commander_oracle_ids` onto `draft`,
///   restoring them if dropped or replaced in a transient draft.
/// - Writes `registered_identity_version` verbatim via
///   [`write_state_marker_presence`] without coercing `Absent`, `Null`, or
///   `Version(1)`.
/// - Populates all 4 `config_out` keys (`format_name`, `review_profile`,
///   `profile`, and `max_players`) with their exact validated wire values.
pub(crate) fn apply_to_draft(
    projection: &RegistrationProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    draft.set("deck_names", &projection.deck_names)?;
    draft.set("commander_oracle_ids", &projection.commander_oracle_ids)?;

    write_state_marker_presence(
        draft,
        REGISTERED_IDENTITY_VERSION_SPEC.wire_name,
        projection.registered_identity_version,
    )?;

    config_out.insert(
        "format_name".to_owned(),
        Value::String(projection.config.raw_format_name.clone()),
    );
    config_out.insert(
        "review_profile".to_owned(),
        Value::String(projection.config.review_profile.name().to_owned()),
    );
    config_out.insert(
        "profile".to_owned(),
        Value::String(raw_profile_wire(projection.config.raw_profile).to_owned()),
    );
    config_out.insert(
        "max_players".to_owned(),
        Value::from(projection.config.max_players),
    );

    Ok(())
}

/// Refuse any disagreement between the immutable `projection` and a verified
/// checkpoint (and optional pinned `Catalog`).
///
/// Unlike [`apply_to_draft`], which writes validated projection values onto a
/// transient draft, this check strictly fails closed whenever a checkpoint's
/// registration metadata — including `initial_identity`, `printing`,
/// `commander_oracle_ids`, `deck_names`, `config`, `players.commander_pairing`,
/// or `registered_identity_version` — disagrees with the verified registration
/// or catalog.
pub(crate) fn verify_immutable_registration_against_state(
    projection: &RegistrationProjection,
    checkpoint: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
    catalog: Option<&Catalog>,
) -> io::Result<()> {
    let verified = super::read::read_registration(checkpoint, manifest_format)?;
    if let Some(catalog) = catalog {
        verified.validate_against_catalog(catalog)?;
    }
    let actual_projection = from_verified(verified);
    compare_projections(projection, &actual_projection)
}

/// Re-decode all 11 registration fields from a cold-reopened checkpoint and
/// confirm exact equality with `projection`.
pub(crate) fn verify_round_trip(
    projection: &RegistrationProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_verified = super::read::read_registration(reopened, manifest_format)?;
    let reopened_projection = from_verified(reopened_verified);
    compare_projections(projection, &reopened_projection)
}

fn compare_projections(
    expected: &RegistrationProjection,
    actual: &RegistrationProjection,
) -> io::Result<()> {
    if actual.registered_identity_version != expected.registered_identity_version
        || actual.identity_mode != expected.identity_mode
    {
        return Err(malformed(REGISTERED_IDENTITY_VERSION_SPEC.path));
    }
    if actual.config != expected.config {
        return Err(malformed("config"));
    }
    if actual.deck_names != expected.deck_names {
        return Err(malformed("deck_names"));
    }
    if actual.commander_oracle_ids != expected.commander_oracle_ids {
        return Err(malformed("commander_oracle_ids"));
    }
    if actual.commander_pairings != expected.commander_pairings {
        return Err(malformed("players.commander_pairing"));
    }
    if actual.cards != expected.cards {
        return Err(malformed("cards"));
    }

    Ok(())
}

/// Verified view-capability and object-visibility facts supplied by the native
/// projection owner when checking registration metadata disclosure.
///
/// The native projection owner decides visibility and aliases; this admission
/// module never grants disclosure authority from raw zone strings.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct RegistrationVisibilityFacts {
    pub(crate) is_public_zone: bool,
    pub(crate) viewer_is_owner: bool,
    pub(crate) is_face_down: bool,
    pub(crate) viewer_can_view_face_down: bool,
    pub(crate) is_explicitly_revealed_to_viewer: bool,
    pub(crate) is_designated_commander_oracle_id: bool,
}

/// Whether card-level `printing` and `initial_identity` metadata may be
/// exposed to the viewer described by `facts`.
///
/// A face-down object (including a face-down battlefield or stack card) ALWAYS
/// denies `printing` and `initial_identity` unless
/// `viewer_can_view_face_down || is_explicitly_revealed_to_viewer`.
pub(crate) const fn registration_metadata_visible(facts: RegistrationVisibilityFacts) -> bool {
    if facts.is_face_down {
        return facts.viewer_can_view_face_down || facts.is_explicitly_revealed_to_viewer;
    }
    facts.is_public_zone || facts.viewer_is_owner || facts.is_explicitly_revealed_to_viewer
}

/// Whether a registered commander `oracle_id` entry may be exposed to the
/// viewer described by `facts`.
pub(crate) const fn commander_oracle_id_visible(facts: RegistrationVisibilityFacts) -> bool {
    facts.is_designated_commander_oracle_id || registration_metadata_visible(facts)
}

fn identity_mode_marker(mode: RegisteredIdentityMode) -> MarkerPresence {
    match mode {
        RegisteredIdentityMode::HistoricalNone(presence) => presence,
        RegisteredIdentityMode::FrozenV1 => MarkerPresence::Version(1),
    }
}

fn raw_profile_wire(profile: RawFormatProfile) -> &'static str {
    match profile {
        RawFormatProfile::Auto => "auto",
        RawFormatProfile::CommanderDuel => "commander_duel",
        RawFormatProfile::CommanderMultiplayer => "commander_multiplayer",
    }
}
