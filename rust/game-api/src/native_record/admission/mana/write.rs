//! Native admission writer, projection, and round-trip verifier for the 11
//! `mana` dialect fields (10 `GameState.*_version` markers + `GameConfig.strict_mana`).
//!
//! Drafted outside Git against `admission/mod.rs` and `prep/mana/mana-write.md`.
//! All writes preserve exact `MarkerPresence` (`Absent`, `Null`, or historical
//! `Version(v)`) — never upgrading `printed_mana_cost_version` `1..3` → `4`,
//! `mana_auto_payment_preference_version` `1..2` → `3`, or `mana_undo_version`
//! `1` → `2`.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{
    MarkerSpec, NullPolicy, parse_exact_bool, read_checkpoint_marker,
    validate_manifest_marker_parity, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

#[allow(unused_imports)]
use super::read::{
    FlagVersion, LAND_MANA_TAP_EVENT_VERSION_SPEC, LIFE_PAYMENT_LOG_VERSION_SPEC,
    MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC, MANA_COST_ORDER_VERSION_SPEC,
    MANA_ORIGIN_VERSION_SPEC, MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC, MANA_UNDO_VERSION_SPEC,
    ManaAdmissionInput, ManaAutoPaymentPreferenceVersion, ManaDialectVersions, ManaLotInput,
    ManaUndoReceiptInput, ManaUndoVersion, PRINTED_MANA_COST_VERSION_SPEC,
    PrintedManaCostVersion, SPELL_MANA_COUNTS_VERSION_SPEC, TREASURE_MANA_ORIGIN_VERSION_SPEC,
    read_mana,
};

/// Projection of verified mana admission data onto wire-level state markers,
/// `GameConfig.strict_mana`, and the validated lots / undo stacks / spell mana
/// counts ready for native state attachment once Codex exposes the core APIs.
#[derive(Clone, Debug)]
pub(crate) struct ManaProjection {
    pub(crate) spell_mana_counts_version: MarkerPresence,
    pub(crate) treasure_mana_origin_version: MarkerPresence,
    pub(crate) mana_origin_version: MarkerPresence,
    pub(crate) mana_source_counter_payment_version: MarkerPresence,
    pub(crate) mana_cost_order_version: MarkerPresence,
    pub(crate) mana_auto_payment_preference_version: MarkerPresence,
    pub(crate) mana_undo_version: MarkerPresence,
    pub(crate) printed_mana_cost_version: MarkerPresence,
    pub(crate) land_mana_tap_event_version: MarkerPresence,
    pub(crate) life_payment_log_version: MarkerPresence,
    pub(crate) strict_mana: bool,
    pub(crate) admission: ManaAdmissionInput,
}

impl ManaProjection {
    /// Returns all 10 `(spec, presence)` pairs in canonical declaration order.
    fn marker_entries(&self) -> [(MarkerSpec, MarkerPresence); 10] {
        [
            (SPELL_MANA_COUNTS_VERSION_SPEC, self.spell_mana_counts_version),
            (
                TREASURE_MANA_ORIGIN_VERSION_SPEC,
                self.treasure_mana_origin_version,
            ),
            (MANA_ORIGIN_VERSION_SPEC, self.mana_origin_version),
            (
                MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC,
                self.mana_source_counter_payment_version,
            ),
            (MANA_COST_ORDER_VERSION_SPEC, self.mana_cost_order_version),
            (
                MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC,
                self.mana_auto_payment_preference_version,
            ),
            (MANA_UNDO_VERSION_SPEC, self.mana_undo_version),
            (PRINTED_MANA_COST_VERSION_SPEC, self.printed_mana_cost_version),
            (
                LAND_MANA_TAP_EVENT_VERSION_SPEC,
                self.land_mana_tap_event_version,
            ),
            (LIFE_PAYMENT_LOG_VERSION_SPEC, self.life_payment_log_version),
        ]
    }
}

/// Build a `ManaProjection` from a verified `ManaAdmissionInput`, capturing
/// the exact marker presence for all 10 `GameState.*_version` markers and
/// `GameConfig.strict_mana`.
pub(crate) fn from_verified(input: ManaAdmissionInput) -> ManaProjection {
    let dialect = &input.dialect;
    ManaProjection {
        spell_mana_counts_version: dialect.spell_mana_counts_presence,
        treasure_mana_origin_version: dialect.treasure_mana_origin_presence,
        mana_origin_version: dialect.mana_origin_presence(),
        mana_source_counter_payment_version: dialect.mana_source_counter_payment_presence(),
        mana_cost_order_version: dialect.mana_cost_order_presence(),
        mana_auto_payment_preference_version: dialect.mana_auto_payment_preference_presence(),
        mana_undo_version: dialect.mana_undo_presence,
        printed_mana_cost_version: dialect.printed_mana_cost_presence(),
        land_mana_tap_event_version: dialect.land_mana_tap_event_presence(),
        life_payment_log_version: dialect.life_payment_log_presence,
        strict_mana: dialect.strict_mana,
        admission: input,
    }
}

/// Build a `ManaProjection` while reading exact incoming `MarkerPresence`
/// (`Absent` vs `Null` vs historical `Version(v)`) from the source checkpoint
/// so null-allowed markers and historical versions round-trip losslessly.
pub(crate) fn from_verified_with_source_markers(
    input: ManaAdmissionInput,
    source: &VerifiedCheckpoint,
) -> io::Result<ManaProjection> {
    let strict_mana = input.dialect.strict_mana;
    Ok(ManaProjection {
        spell_mana_counts_version: read_checkpoint_marker(source, SPELL_MANA_COUNTS_VERSION_SPEC)?,
        treasure_mana_origin_version: read_checkpoint_marker(
            source,
            TREASURE_MANA_ORIGIN_VERSION_SPEC,
        )?,
        mana_origin_version: read_checkpoint_marker(source, MANA_ORIGIN_VERSION_SPEC)?,
        mana_source_counter_payment_version: read_checkpoint_marker(
            source,
            MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC,
        )?,
        mana_cost_order_version: read_checkpoint_marker(source, MANA_COST_ORDER_VERSION_SPEC)?,
        mana_auto_payment_preference_version: read_checkpoint_marker(
            source,
            MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC,
        )?,
        mana_undo_version: read_checkpoint_marker(source, MANA_UNDO_VERSION_SPEC)?,
        printed_mana_cost_version: read_checkpoint_marker(source, PRINTED_MANA_COST_VERSION_SPEC)?,
        land_mana_tap_event_version: read_checkpoint_marker(
            source,
            LAND_MANA_TAP_EVENT_VERSION_SPEC,
        )?,
        life_payment_log_version: read_checkpoint_marker(source, LIFE_PAYMENT_LOG_VERSION_SPEC)?,
        strict_mana,
        admission: input,
    })
}

/// Write all 10 `GameState.*_version` markers verbatim into `draft` and write
/// `strict_mana` into `config_out`.
///
/// Validates ALL 10 markers AND `strict_mana` BEFORE mutating either `draft`
/// or `config_out` (atomic rollback-on-error):
/// - `MarkerPresence::Absent` removes the key (never inserts `null` or a version).
/// - `MarkerPresence::Null` writes explicit JSON `null` (only valid on
///   null-allowed specs).
/// - `MarkerPresence::Version(v)` writes `v` verbatim — never upgrades
///   `printed_mana_cost_version` `1..3` → `4`,
///   `mana_auto_payment_preference_version` `1..2` → `3`, or
///   `mana_undo_version` `1` → `2`.
pub(crate) fn apply_to_draft(
    projection: &ManaProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    // Phase 1: validate every single marker and config operand before ANY write.
    let entries = projection.marker_entries();
    for (spec, presence) in entries {
        if presence == MarkerPresence::Null && spec.null == NullPolicy::RejectMalformed {
            return Err(malformed(spec.path));
        }
        if let MarkerPresence::Version(v) = presence
            && !spec.supported.contains(&v)
        {
            return Err(unsupported(spec.path));
        }
    }
    if !projection.strict_mana {
        return Err(unsupported("config.strict_mana"));
    }

    // Phase 2: apply all validated writes.
    for (spec, presence) in entries {
        write_state_marker_presence(draft, spec.wire_name, presence)?;
    }
    config_out.insert("strict_mana".to_owned(), Value::Bool(projection.strict_mana));
    Ok(())
}

/// Verify that a cold-reopened checkpoint, config map, and optional manifest
/// `format` object preserve every marker presence and `strict_mana` value
/// recorded in `projection`.
///
/// Manifest provenance parity checks the exact same 8-marker subset as
/// `mana/read.rs` (deliberately omitting `spell_mana_counts_version` and
/// `mana_undo_version`, which stock `record_state_provenance.py` omits even
/// when the checkpoint carries values `1` and `2`).
pub(crate) fn verify_round_trip(
    projection: &ManaProjection,
    reopened: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    // Re-decode the full reopened checkpoint with the exact same reader rules.
    let _reopened_admission = super::read::read_mana(reopened, config_raw, manifest_format)?;

    for (spec, expected) in projection.marker_entries() {
        let actual = read_checkpoint_marker(reopened, spec)?;
        if actual != expected {
            return Err(malformed(spec.path));
        }
        let check_manifest = !matches!(
            spec.wire_name,
            "spell_mana_counts_version" | "mana_undo_version"
        );
        if check_manifest {
            let allow_manifest_null = !matches!(
                spec.wire_name,
                "treasure_mana_origin_version" | "life_payment_log_version"
            ) && spec.null == NullPolicy::AcceptAsNone;
            validate_manifest_marker_parity(
                manifest_format,
                spec.wire_name,
                spec.path,
                actual,
                allow_manifest_null,
                None,
                spec.supported,
            )?;
        }
    }

    let strict_raw = config_raw
        .get("strict_mana")
        .map(Box::as_ref)
        .ok_or_else(|| malformed("config.strict_mana"))?;
    let reopened_strict = parse_exact_bool(strict_raw, "config.strict_mana")?;
    if reopened_strict != projection.strict_mana {
        return Err(malformed("config.strict_mana"));
    }

    Ok(())
}

/// Returns `true` when the dialect supports v2 reversible mana undo receipt
/// fields (`spent_allocation`, `spent_lots`, `produced_snow`,
/// `produced_treasure`, `produced_restriction`).
pub(crate) fn supports_v2_undo_fields(dialect: &ManaDialectVersions) -> bool {
    matches!(dialect.mana_undo, ManaUndoVersion::V2)
}

/// Returns `true` when the dialect requires snow mana cost authority
/// (`printed_mana_cost_version >= 2`: `V2Snow`, `V3StrictX`, or `V4Phyrexian`).
pub(crate) fn requires_snow_authority(dialect: &ManaDialectVersions) -> bool {
    matches!(
        dialect.printed_mana_cost,
        PrintedManaCostVersion::V2Snow
            | PrintedManaCostVersion::V3StrictX
            | PrintedManaCostVersion::V4Phyrexian
    )
}

/// Privacy boundary: reversible mana undo receipt fields may only be exposed
/// to the owning seat (`is_owner`). Non-owners and spectators must never observe
/// them regardless of active dialect version.
pub(crate) fn allows_public_mana_undo_field(is_owner: bool) -> bool {
    is_owner
}
