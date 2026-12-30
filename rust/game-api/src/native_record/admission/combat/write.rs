//! Write-side checkpoint projection, behavioral guards, and cold-reopen
//! round-trip verification for the 10 saved-game v3 `combat` fields:
//! - 9 `StateMarker` version markers (`commander_damage_identity_version`,
//!   `ninjutsu_reveal_version`, `qualified_attack_facts_version`,
//!   `battle_cry_resolution_version`, `ninjutsu_band_retention_version`,
//!   `attacking_entry_publication_version`, `enlist_offer_version`,
//!   `block_characteristics_version`, `unblocked_attacker_event_version`)
//! - 1 `ConfigMarker` (`token_attack_history_version`)
//!
//! Drafted outside Git against `admission/mod.rs` and `prep/combat/combat-write.md`.
//! All writes preserve exact `MarkerPresence` (`Absent`, `Null`, or historical
//! `Version(v)`) — never upgrading `qualified_attack_facts_version` `1..2` → `3`,
//! `attacking_entry_publication_version` `1` → `2`, or
//! `unblocked_attacker_event_version` `1` → `2`, and never accepting explicit
//! `null` for `ninjutsu_reveal_version`, `enlist_offer_version`, or
//! `token_attack_history_version`.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{
    MarkerSpec, NullPolicy, read_checkpoint_marker, read_map_marker,
    validate_manifest_marker_parity, write_config_marker_presence, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC, AttackingEntryPublicationMode,
    BATTLE_CRY_RESOLUTION_VERSION_SPEC, BLOCK_CHARACTERISTICS_VERSION_SPEC,
    COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC, CombatDialect, ENLIST_OFFER_VERSION_SPEC,
    NINJUTSU_BAND_RETENTION_VERSION_SPEC, NINJUTSU_REVEAL_VERSION_SPEC,
    NinjutsuBandRetentionMode, QUALIFIED_ATTACK_FACTS_VERSION_SPEC,
    TOKEN_ATTACK_HISTORY_VERSION_SPEC, UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC,
    UnblockedAttackerEventMode,
};

/// Lossless projection of the 9 combat `GameState` version markers and 1
/// `GameConfig` version marker, retained across checkpoint writes and verified
/// on cold reopen.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CombatProjection {
    pub(crate) dialect: CombatDialect,
    pub(crate) commander_damage_identity_version: MarkerPresence,
    pub(crate) ninjutsu_reveal_version: MarkerPresence,
    pub(crate) qualified_attack_facts_version: MarkerPresence,
    pub(crate) battle_cry_resolution_version: MarkerPresence,
    pub(crate) ninjutsu_band_retention_version: MarkerPresence,
    pub(crate) attacking_entry_publication_version: MarkerPresence,
    pub(crate) enlist_offer_version: MarkerPresence,
    pub(crate) block_characteristics_version: MarkerPresence,
    pub(crate) unblocked_attacker_event_version: MarkerPresence,
    pub(crate) token_attack_history_version: MarkerPresence,
}

impl CombatProjection {
    /// Returns all 9 state `(spec, presence)` pairs in canonical declaration order.
    fn state_marker_entries(&self) -> [(MarkerSpec, MarkerPresence); 9] {
        [
            (
                COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC,
                self.commander_damage_identity_version,
            ),
            (NINJUTSU_REVEAL_VERSION_SPEC, self.ninjutsu_reveal_version),
            (
                QUALIFIED_ATTACK_FACTS_VERSION_SPEC,
                self.qualified_attack_facts_version,
            ),
            (
                BATTLE_CRY_RESOLUTION_VERSION_SPEC,
                self.battle_cry_resolution_version,
            ),
            (
                NINJUTSU_BAND_RETENTION_VERSION_SPEC,
                self.ninjutsu_band_retention_version,
            ),
            (
                ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC,
                self.attacking_entry_publication_version,
            ),
            (ENLIST_OFFER_VERSION_SPEC, self.enlist_offer_version),
            (
                BLOCK_CHARACTERISTICS_VERSION_SPEC,
                self.block_characteristics_version,
            ),
            (
                UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC,
                self.unblocked_attacker_event_version,
            ),
        ]
    }

    /// Returns the single config `(spec, presence)` pair (`token_attack_history_version`).
    fn config_marker_entry(&self) -> (MarkerSpec, MarkerPresence) {
        (
            TOKEN_ATTACK_HISTORY_VERSION_SPEC,
            self.token_attack_history_version,
        )
    }
}

/// Convert a validated `CombatDialect` into an exact `CombatProjection`,
/// preserving `Absent`, `Null`, historical `Version(v)`, and current
/// `Version(v)` without silent upgrades or coercion.
pub(crate) fn from_verified(dialect: CombatDialect) -> CombatProjection {
    CombatProjection {
        commander_damage_identity_version: dialect.commander_damage_identity_presence,
        ninjutsu_reveal_version: dialect.ninjutsu_reveal_presence,
        qualified_attack_facts_version: dialect.qualified_attack_facts_presence,
        battle_cry_resolution_version: dialect.battle_cry_resolution_presence,
        ninjutsu_band_retention_version: dialect.ninjutsu_band_retention_presence,
        attacking_entry_publication_version: dialect.attacking_entry_publication_presence,
        enlist_offer_version: dialect.enlist_offer_presence,
        block_characteristics_version: dialect.block_characteristics_presence,
        unblocked_attacker_event_version: dialect.unblocked_attacker_event_presence,
        token_attack_history_version: dialect.token_attack_history_presence,
        dialect,
    }
}

/// Build a `CombatProjection` while reading exact incoming `MarkerPresence`
/// (`Absent` vs `Null` vs historical `Version(v)`) straight from the source
/// checkpoint and raw config map for lossless wire round-tripping.
pub(crate) fn from_verified_with_source_markers(
    dialect: CombatDialect,
    source: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
) -> io::Result<CombatProjection> {
    Ok(CombatProjection {
        dialect,
        commander_damage_identity_version: read_checkpoint_marker(
            source,
            COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC,
        )?,
        ninjutsu_reveal_version: read_checkpoint_marker(source, NINJUTSU_REVEAL_VERSION_SPEC)?,
        qualified_attack_facts_version: read_checkpoint_marker(
            source,
            QUALIFIED_ATTACK_FACTS_VERSION_SPEC,
        )?,
        battle_cry_resolution_version: read_checkpoint_marker(
            source,
            BATTLE_CRY_RESOLUTION_VERSION_SPEC,
        )?,
        ninjutsu_band_retention_version: read_checkpoint_marker(
            source,
            NINJUTSU_BAND_RETENTION_VERSION_SPEC,
        )?,
        attacking_entry_publication_version: read_checkpoint_marker(
            source,
            ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC,
        )?,
        enlist_offer_version: read_checkpoint_marker(source, ENLIST_OFFER_VERSION_SPEC)?,
        block_characteristics_version: read_checkpoint_marker(
            source,
            BLOCK_CHARACTERISTICS_VERSION_SPEC,
        )?,
        unblocked_attacker_event_version: read_checkpoint_marker(
            source,
            UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC,
        )?,
        token_attack_history_version: read_map_marker(
            config_raw,
            TOKEN_ATTACK_HISTORY_VERSION_SPEC,
        )?,
    })
}

/// Write all 9 combat state markers into `draft` and
/// `token_attack_history_version` into `config_out` verbatim.
///
/// Validates every marker before mutating either output so any error leaves
/// `draft` and `config_out` untouched (rollback-on-error):
/// - `MarkerPresence::Absent` removes the key (never inserts `null` or a version).
/// - `MarkerPresence::Null` writes explicit JSON `null` only on null-allowed
///   specs; rejects `ninjutsu_reveal_version`, `enlist_offer_version`, and
///   `token_attack_history_version` with `InvalidData`.
/// - `MarkerPresence::Version(v)` writes `v` verbatim when in `spec.supported`
///   and fails with `Unsupported` otherwise (never upgrades historical versions).
pub(crate) fn apply_to_draft(
    projection: &CombatProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    for (spec, presence) in projection.state_marker_entries() {
        validate_marker_presence(spec, presence)?;
    }
    let (config_spec, config_presence) = projection.config_marker_entry();
    validate_marker_presence(config_spec, config_presence)?;

    for (spec, presence) in projection.state_marker_entries() {
        write_state_marker_presence(draft, spec.wire_name, presence)?;
    }
    write_config_marker_presence(config_out, config_spec.wire_name, config_presence);
    Ok(())
}

/// Re-read all 9 state markers and 1 config marker from a cold-reopened
/// checkpoint and verify exact equality with `projection`, plus manifest
/// `format` parity for every marker validated by `record_state_provenance.py`.
///
/// Note: `qualified_attack_facts_version` and `token_attack_history_version`
/// are not checked in `manifest.format` by the pinned Python producer/consumer.
pub(crate) fn verify_round_trip(
    projection: &CombatProjection,
    reopened: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    for (spec, expected) in projection.state_marker_entries() {
        let actual = read_checkpoint_marker(reopened, spec)?;
        if actual != expected {
            return Err(malformed(spec.path));
        }
        if let Some((missing_maps_to, allowed_manifest_values)) = manifest_policy(spec.wire_name) {
            validate_manifest_marker_parity(
                manifest_format,
                spec.wire_name,
                spec.path,
                actual,
                false,
                missing_maps_to,
                allowed_manifest_values,
            )?;
        }
    }

    let (config_spec, expected_config) = projection.config_marker_entry();
    let actual_config = read_map_marker(config_raw, config_spec)?;
    if actual_config != expected_config {
        return Err(malformed(config_spec.path));
    }

    Ok(())
}

/// Returns `true` when `unblocked_attacker_event_version == 2`, which emits
/// `combat.player_attacked_unblocked` pairs in addition to `creature.unblocked`.
pub(crate) fn emits_player_attacked_unblocked(dialect: &CombatDialect) -> bool {
    matches!(
        dialect.unblocked_attacker_event,
        UnblockedAttackerEventMode::V2CreatureAndPlayerPair
    )
}

/// Returns `true` when the simultaneous attacking-entry publication dialect
/// retains `attack_bands` across a Ninjutsu swap
/// (`attacking_entry_publication_version == 2 && ninjutsu_band_retention_version == 1`).
pub(crate) fn preserves_ninjutsu_bands(dialect: &CombatDialect) -> bool {
    matches!(
        dialect.attacking_entry_publication,
        AttackingEntryPublicationMode::V2Simultaneous
    ) && matches!(
        dialect.ninjutsu_band_retention,
        NinjutsuBandRetentionMode::V1Retain
    )
}

/// Hidden-information guard for Ninjutsu reveals: a reveal is permitted only
/// for the exact original object, same logical incarnation, while still in hand.
pub(crate) fn allows_ninjutsu_reveal(
    same_object: bool,
    same_incarnation: bool,
    in_hand: bool,
) -> bool {
    same_object && same_incarnation && in_hand
}

fn validate_marker_presence(spec: MarkerSpec, presence: MarkerPresence) -> io::Result<()> {
    match presence {
        MarkerPresence::Absent => Ok(()),
        MarkerPresence::Null => {
            if spec.null == NullPolicy::RejectMalformed {
                Err(malformed(spec.path))
            } else {
                Ok(())
            }
        }
        MarkerPresence::Version(value) => {
            if spec.supported.contains(&value) {
                Ok(())
            } else {
                Err(unsupported(spec.path))
            }
        }
    }
}

/// Manifest `format` parity rules per `prep/combat/combat-read.md` and
/// `record_state_provenance.py`. Returns `None` for markers not validated in
/// `manifest.format` (`qualified_attack_facts_version`,
/// `token_attack_history_version`).
fn manifest_policy(wire_name: &str) -> Option<(Option<u64>, &'static [u64])> {
    match wire_name {
        "commander_damage_identity_version" => Some((Some(1), &[1, 2])),
        "ninjutsu_reveal_version" => Some((None, &[1])),
        "battle_cry_resolution_version" => Some((Some(0), &[0, 1])),
        "ninjutsu_band_retention_version" => Some((None, &[1])),
        "attacking_entry_publication_version" => Some((None, &[1, 2])),
        "enlist_offer_version" => Some((None, &[1])),
        "block_characteristics_version" => Some((Some(0), &[0, 1])),
        "unblocked_attacker_event_version" => Some((Some(0), &[0, 1, 2])),
        _ => None,
    }
}
