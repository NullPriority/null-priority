//! Write-side checkpoint projection and round-trip verification for the 11
//! saved-game v3 registration and deck-identity fields.
//!
//! All registration fields are immutable across ordinary priority transitions.
//! This module preserves exact wire presence (`Absent` vs `Null` vs `Version(1)`)
//! and never invents defaults, synthesizes `initial_identity`, strips
//! `printing`, or leaks private card registration for hidden opponent objects.

use std::collections::BTreeMap;
use std::io;

use serde::de::DeserializeOwned;
use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{
    read_unique_raw_map, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::malformed;
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    CommanderPairingKind, RawFormatProfile, RegisteredIdentityMode,
    REGISTERED_IDENTITY_VERSION_SPEC, VerifiedCardRegistration,
    VerifiedConfigRegistration, VerifiedRegistration,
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
/// - Writes `registered_identity_version` verbatim via
///   [`write_state_marker_presence`] without coercing `Absent`, `Null`, or
///   `Version(1)`.
/// - Writes `format_name`, `review_profile`, `profile`, and `max_players` with
///   their exact validated wire values.
/// - Fails closed with `malformed` if `deck_names` or `commander_oracle_ids`
///   are missing, contain duplicate keys, or mutated on `draft`.
pub(crate) fn apply_to_draft(
    projection: &RegistrationProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    let draft_deck_names: BTreeMap<String, String> =
        read_draft_object_typed(draft, "deck_names")?;
    if draft_deck_names != projection.deck_names {
        return Err(malformed("deck_names"));
    }

    let draft_commander_oracle_ids: BTreeMap<String, Vec<String>> =
        read_draft_object_typed(draft, "commander_oracle_ids")?;
    if draft_commander_oracle_ids != projection.commander_oracle_ids {
        return Err(malformed("commander_oracle_ids"));
    }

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

/// Re-decode all 11 registration fields from a cold-reopened checkpoint and
/// confirm exact equality with `projection`.
pub(crate) fn verify_round_trip(
    projection: &RegistrationProjection,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_verified = super::read::read_registration(reopened, manifest_format)?;
    let reopened_projection = from_verified(reopened_verified);

    if reopened_projection.registered_identity_version
        != projection.registered_identity_version
        || reopened_projection.identity_mode != projection.identity_mode
    {
        return Err(malformed(REGISTERED_IDENTITY_VERSION_SPEC.path));
    }
    if reopened_projection.config != projection.config {
        return Err(malformed("config"));
    }
    if reopened_projection.deck_names != projection.deck_names {
        return Err(malformed("deck_names"));
    }
    if reopened_projection.commander_oracle_ids != projection.commander_oracle_ids {
        return Err(malformed("commander_oracle_ids"));
    }
    if reopened_projection.commander_pairings != projection.commander_pairings {
        return Err(malformed("players.commander_pairing"));
    }
    if reopened_projection.cards != projection.cards {
        return Err(malformed("cards"));
    }

    Ok(())
}

/// Visibility boundary for card registration metadata.
///
/// `commander_oracle_ids` is public for designated commanders; `printing` and
/// `initial_identity` are visible for public zones and the object's owner, and
/// must never leak for hidden opponent non-commander cards.
pub(crate) fn should_expose_private_registration(
    zone: &str,
    is_owner: bool,
    is_revealed: bool,
) -> bool {
    matches!(zone, "command" | "battlefield" | "graveyard" | "stack")
        || is_owner
        || is_revealed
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

fn read_draft_object_typed<T: DeserializeOwned>(
    draft: &CheckpointDraft<'_>,
    key: &str,
) -> io::Result<BTreeMap<String, T>> {
    let raw = draft.state_member(key).ok_or_else(|| malformed(key))?;
    let map = read_unique_raw_map(raw, key)?;
    let mut out = BTreeMap::new();
    for (entry_key, entry_raw) in map {
        let value: T =
            serde_json::from_str(entry_raw.get()).map_err(|_| malformed(key))?;
        out.insert(entry_key, value);
    }
    Ok(out)
}

