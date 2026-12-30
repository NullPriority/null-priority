//! Read-side admission and validation for the 11 saved-game v3 `casting` fields
//! (`10` `GameState.*_version` markers + `GameConfig.strict_timing`).
//!
//! Purely typed Rust 2024 module with zero `serde_json::Value` catch-alls.
//! Reuses `crate::native_record::admission`, `crate::native_record::dialect`,
//! `crate::native_record_state::{malformed, unsupported}`, and
//! `_quorune_rules_native::game::state::Zone`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::Zone;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, parse_exact_bool, read_checkpoint_marker,
    read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// `GameState.declare_attack_cast_version` (`model.py:1127`, `record_state_provenance.py:385-389`).
/// Model accepts absent and explicit `null` as `None`; manifest rejects explicit `null`.
pub(crate) const DECLARE_ATTACK_CAST_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "declare_attack_cast_version",
    "state.declare_attack_cast_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.cast_face_offers_version` (`model.py:1129`, `cast_face_offers.py`).
/// Accepts historical `1` (adventure/DFC front-face narrowing) and current `2` (+ Omen binding).
pub(crate) const CAST_FACE_OFFERS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "cast_face_offers_version",
    "state.cast_face_offers_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameState.legendary_sorcery_rule_version` (`model.py:1130`, `cast_event_type_model.py:25-26`).
/// Rejects explicit `null`.
pub(crate) const LEGENDARY_SORCERY_RULE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "legendary_sorcery_rule_version",
    "state.legendary_sorcery_rule_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.cast_source_placement_version` (`model.py:1131`, `record_state_provenance.py:435-437`).
/// Rejects explicit `null`; cross-field invariant requires `== 1` whenever
/// `target_announcement_timing_version == 1`. Manifest rejects explicit `null`.
pub(crate) const CAST_SOURCE_PLACEMENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "cast_source_placement_version",
    "state.cast_source_placement_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.target_announcement_timing_version` (`model.py:1132`, `cast_source_placement_model.py:29-30`).
/// Rejects explicit `null`. Requires `cast_source_placement_version == 1` when set to `1`.
pub(crate) const TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "target_announcement_timing_version",
    "state.target_announcement_timing_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.ward_mana_offer_version` (`model.py:1133`, `stack_resolution_authority_model.py:36-39`).
pub(crate) const WARD_MANA_OFFER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "ward_mana_offer_version",
    "state.ward_mana_offer_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.cast_event_type_snapshot_version` (`model.py:1134`, `cast_event_type_model.py:43-44`).
/// Rejects explicit `null`.
pub(crate) const CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "cast_event_type_snapshot_version",
    "state.cast_event_type_snapshot_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.card_play_event_fact_version` (`model.py:1135`, `cast_event_type_model.py:76-77`).
/// Rejects explicit `null`.
pub(crate) const CARD_PLAY_EVENT_FACT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "card_play_event_fact_version",
    "state.card_play_event_fact_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.stack_resolution_authority_version` (`model.py:1161`, `record_state_provenance.py:376-381`).
/// Accepts historical `1` and current `2` (`COPIED_SPELL_ENTRY_AUTHORITY_VERSION`);
/// manifest rejects explicit `null`.
pub(crate) const STACK_RESOLUTION_AUTHORITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "stack_resolution_authority_version",
    "state.stack_resolution_authority_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameState.ward_discard_order_version` (`model.py:1170`, `record_state_provenance.py:399-403`).
/// Model accepts absent and explicit `null` as `None`; manifest rejects explicit `null`.
pub(crate) const WARD_DISCARD_ORDER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "ward_discard_order_version",
    "state.ward_discard_order_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Decoded version for `cast_face_offers_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum CastFaceOffersVersion {
    Absent,
    /// Historical v1: adventure + DFC front-face narrowing, no Omen binding.
    V1,
    /// Current v2: adds Omen binding/resolution and v2 exact preparation-name lookup.
    V2,
}

/// Decoded version for `stack_resolution_authority_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StackResolutionAuthorityVersion {
    Absent,
    /// Historical v1: intrinsic empty-spell admission and resolve-time arbiter suppression.
    V1,
    /// Current v2: adds copied-spell kicker inheritance (`COPIED_SPELL_ENTRY_AUTHORITY_VERSION`).
    V2,
}

/// Decoded version for single-version (`1`) flag markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum FlagVersion {
    Absent,
    V1,
}

/// Typed admission record for all 11 `casting` fields.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CastingDialect {
    pub(crate) declare_attack_cast: FlagVersion,
    pub(crate) cast_face_offers: CastFaceOffersVersion,
    pub(crate) legendary_sorcery_rule: FlagVersion,
    pub(crate) cast_source_placement: FlagVersion,
    pub(crate) target_announcement_timing: FlagVersion,
    pub(crate) ward_mana_offer: FlagVersion,
    pub(crate) cast_event_type_snapshot: FlagVersion,
    pub(crate) card_play_event_fact: FlagVersion,
    pub(crate) stack_resolution_authority: StackResolutionAuthorityVersion,
    pub(crate) ward_discard_order: FlagVersion,
    pub(crate) strict_timing: bool,
}

/// Exact incoming wire presence for lossless round-trip verification in `write.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CastingPresence {
    pub(crate) declare_attack_cast: MarkerPresence,
    pub(crate) cast_face_offers: MarkerPresence,
    pub(crate) legendary_sorcery_rule: MarkerPresence,
    pub(crate) cast_source_placement: MarkerPresence,
    pub(crate) target_announcement_timing: MarkerPresence,
    pub(crate) ward_mana_offer: MarkerPresence,
    pub(crate) cast_event_type_snapshot: MarkerPresence,
    pub(crate) card_play_event_fact: MarkerPresence,
    pub(crate) stack_resolution_authority: MarkerPresence,
    pub(crate) ward_discard_order: MarkerPresence,
    pub(crate) strict_timing_present: bool,
}

/// Full read-side admission output for the `casting` field family.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CastingAdmissionInput {
    pub(crate) dialect: CastingDialect,
    pub(crate) presence: CastingPresence,
}

/// Stack entry kind checked during cast-frame validation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StackFrameKind {
    Spell,
    SpellCopy,
    ActivatedAbility,
    TriggeredAbility,
}

/// Target category used to reject role flips between declared and live targets.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum TargetCategory {
    Player,
    Permanent,
    Spell,
    Card,
}

/// Per-target role/zone/controller binding verified against declared target order.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct TargetRoleCheck {
    pub(crate) target_ref: String,
    pub(crate) expected_category: TargetCategory,
    pub(crate) actual_category: TargetCategory,
    pub(crate) actual_zone: Option<Zone>,
    pub(crate) expected_controller: Option<String>,
    pub(crate) actual_controller: Option<String>,
}

/// Typed cast provenance inputs for validating a single stack frame without `Value`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct StackFrameCheck {
    pub(crate) kind: StackFrameKind,
    pub(crate) card_object_id: String,
    pub(crate) card_live_zone: Option<Zone>,
    pub(crate) card_controller: Option<String>,
    pub(crate) frame_controller: String,
    pub(crate) source_object_id: Option<String>,
    pub(crate) source_exists: bool,
    pub(crate) chosen_face: Option<String>,
    pub(crate) omen_face: Option<String>,
    pub(crate) has_adventure_resolution: bool,
    pub(crate) has_copy_permanent_spell: bool,
    pub(crate) cast_origin: Zone,
    pub(crate) default_destination: Zone,
    pub(crate) target_order: Vec<String>,
    pub(crate) target_groups: Vec<(String, Vec<String>)>,
    pub(crate) targets_chosen_at_creation: bool,
    pub(crate) targets_revalidated: bool,
    pub(crate) target_roles: Vec<TargetRoleCheck>,
}

/// Read, validate, and gate all 11 `casting` fields from a verified checkpoint,
/// its raw `config` JSON object, and optional `manifest.format` map.
///
/// - If `config_raw` is `None`, falls back to `verified.state_member("config")`.
/// - Missing `config.strict_timing` defaults to `true` (matching `GameConfig`);
///   non-boolean values return `Err(malformed("config.strict_timing"))`;
///   `false` returns `Err(unsupported("config.strict_timing"))`.
/// - Enforces manifest parity only for the 6 markers emitted by
///   `record_state_provenance.py`, rejecting explicit `null` in `manifest.format`
///   for all 6.
pub(crate) fn read_casting(
    verified: &VerifiedCheckpoint,
    config_raw: Option<&RawValue>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CastingAdmissionInput> {
    let declare_attack_cast_presence =
        read_checkpoint_marker(verified, DECLARE_ATTACK_CAST_VERSION_SPEC)?;
    let cast_face_offers_presence =
        read_checkpoint_marker(verified, CAST_FACE_OFFERS_VERSION_SPEC)?;
    let legendary_sorcery_rule_presence =
        read_checkpoint_marker(verified, LEGENDARY_SORCERY_RULE_VERSION_SPEC)?;
    let cast_source_placement_presence =
        read_checkpoint_marker(verified, CAST_SOURCE_PLACEMENT_VERSION_SPEC)?;
    let target_announcement_timing_presence =
        read_checkpoint_marker(verified, TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC)?;
    let ward_mana_offer_presence =
        read_checkpoint_marker(verified, WARD_MANA_OFFER_VERSION_SPEC)?;
    let cast_event_type_snapshot_presence =
        read_checkpoint_marker(verified, CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC)?;
    let card_play_event_fact_presence =
        read_checkpoint_marker(verified, CARD_PLAY_EVENT_FACT_VERSION_SPEC)?;
    let stack_resolution_authority_presence =
        read_checkpoint_marker(verified, STACK_RESOLUTION_AUTHORITY_VERSION_SPEC)?;
    let ward_discard_order_presence =
        read_checkpoint_marker(verified, WARD_DISCARD_ORDER_VERSION_SPEC)?;

    // Validate manifest parity for the 6 provenance-tracked casting markers.
    // All 6 reject explicit `null` in `manifest.format` per `record_state_provenance.py`.
    validate_manifest_marker_parity(
        manifest_format,
        DECLARE_ATTACK_CAST_VERSION_SPEC.wire_name,
        DECLARE_ATTACK_CAST_VERSION_SPEC.path,
        declare_attack_cast_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        CAST_SOURCE_PLACEMENT_VERSION_SPEC.wire_name,
        CAST_SOURCE_PLACEMENT_VERSION_SPEC.path,
        cast_source_placement_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.wire_name,
        TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path,
        target_announcement_timing_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.wire_name,
        CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.path,
        cast_event_type_snapshot_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.wire_name,
        STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.path,
        stack_resolution_authority_presence,
        false,
        Some(0),
        &[0, 1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        WARD_DISCARD_ORDER_VERSION_SPEC.wire_name,
        WARD_DISCARD_ORDER_VERSION_SPEC.path,
        ward_discard_order_presence,
        false,
        None,
        &[1],
    )?;

    let config_map = match config_raw.or_else(|| verified.state_member("config")) {
        Some(raw) => read_unique_raw_map(raw, "config")?,
        None => return Err(malformed("config")),
    };
    let strict_timing_raw = config_map.get("strict_timing").map(Box::as_ref);
    let strict_timing_present = strict_timing_raw.is_some();
    let strict_timing = match strict_timing_raw {
        None => true,
        Some(raw) => parse_exact_bool(raw, "config.strict_timing")?,
    };

    let dialect = CastingDialect {
        declare_attack_cast: to_flag_version(
            declare_attack_cast_presence,
            DECLARE_ATTACK_CAST_VERSION_SPEC.path,
        )?,
        cast_face_offers: to_cast_face_offers_version(cast_face_offers_presence)?,
        legendary_sorcery_rule: to_flag_version(
            legendary_sorcery_rule_presence,
            LEGENDARY_SORCERY_RULE_VERSION_SPEC.path,
        )?,
        cast_source_placement: to_flag_version(
            cast_source_placement_presence,
            CAST_SOURCE_PLACEMENT_VERSION_SPEC.path,
        )?,
        target_announcement_timing: to_flag_version(
            target_announcement_timing_presence,
            TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path,
        )?,
        ward_mana_offer: to_flag_version(
            ward_mana_offer_presence,
            WARD_MANA_OFFER_VERSION_SPEC.path,
        )?,
        cast_event_type_snapshot: to_flag_version(
            cast_event_type_snapshot_presence,
            CAST_EVENT_TYPE_SNAPSHOT_VERSION_SPEC.path,
        )?,
        card_play_event_fact: to_flag_version(
            card_play_event_fact_presence,
            CARD_PLAY_EVENT_FACT_VERSION_SPEC.path,
        )?,
        stack_resolution_authority: to_stack_resolution_authority_version(
            stack_resolution_authority_presence,
        )?,
        ward_discard_order: to_flag_version(
            ward_discard_order_presence,
            WARD_DISCARD_ORDER_VERSION_SPEC.path,
        )?,
        strict_timing,
    };

    validate_casting_invariants(&dialect)?;

    let presence = CastingPresence {
        declare_attack_cast: declare_attack_cast_presence,
        cast_face_offers: cast_face_offers_presence,
        legendary_sorcery_rule: legendary_sorcery_rule_presence,
        cast_source_placement: cast_source_placement_presence,
        target_announcement_timing: target_announcement_timing_presence,
        ward_mana_offer: ward_mana_offer_presence,
        cast_event_type_snapshot: cast_event_type_snapshot_presence,
        card_play_event_fact: card_play_event_fact_presence,
        stack_resolution_authority: stack_resolution_authority_presence,
        ward_discard_order: ward_discard_order_presence,
        strict_timing_present,
    };

    Ok(CastingAdmissionInput { dialect, presence })
}

/// Validate target order, group bindings, role integrity, Omen face binding,
/// and live card/source object ownership for a single stack frame.
pub(crate) fn validate_target_order_and_source(
    frame: &StackFrameCheck,
    dialect: &CastingDialect,
) -> io::Result<()> {
    // Spells and spell copies must reference a live object on the stack controlled
    // by the frame controller (rejects ghost cards and misbound controllers).
    if matches!(frame.kind, StackFrameKind::Spell | StackFrameKind::SpellCopy) {
        if frame.card_object_id.is_empty()
            || frame.card_live_zone != Some(Zone::Stack)
            || frame.card_controller.as_deref() != Some(frame.frame_controller.as_str())
        {
            return Err(malformed("state.stack[].card_object_id"));
        }
    }

    // Explicit source references must be non-empty and resolve to an existing object.
    if let Some(source_id) = frame.source_object_id.as_deref()
        && (source_id.is_empty() || !frame.source_exists)
    {
        return Err(malformed("state.stack[].source_object_id"));
    }

    // Omen resolution context requires `cast_face_offers_version == 2` and exact face binding.
    if let Some(omen_face) = frame.omen_face.as_deref() {
        let valid = dialect.cast_face_offers == CastFaceOffersVersion::V2
            && matches!(frame.kind, StackFrameKind::Spell | StackFrameKind::SpellCopy)
            && !frame.card_object_id.is_empty()
            && !omen_face.is_empty()
            && frame.chosen_face.as_deref() == Some(omen_face)
            && !frame.has_adventure_resolution
            && !frame.has_copy_permanent_spell;
        if !valid {
            return Err(malformed("state.stack[].context.omen_resolution"));
        }
    }

    // Target refs must be non-empty and match canonical group order verbatim.
    if frame.target_order.iter().any(String::is_empty) {
        return Err(malformed("state.stack[].targets"));
    }
    let mut seen_groups = BTreeSet::new();
    for (group_name, group_refs) in &frame.target_groups {
        if group_name.is_empty() || !seen_groups.insert(group_name.as_str()) {
            return Err(malformed("state.stack[].context.target_groups"));
        }
        if group_refs.iter().any(String::is_empty) {
            return Err(malformed("state.stack[].context.target_groups"));
        }
    }
    let flattened_matches = frame
        .target_groups
        .iter()
        .flat_map(|(_, refs)| refs.iter().map(String::as_str))
        .eq(frame.target_order.iter().map(String::as_str));
    if !flattened_matches {
        return Err(malformed("state.stack[].context.target_groups"));
    }

    // Target role snapshots must bind only declared targets and preserve category,
    // required zone, and expected controller metadata (rejects role flips).
    let declared_targets: BTreeSet<&str> = frame.target_order.iter().map(String::as_str).collect();
    for role in &frame.target_roles {
        if role.target_ref.is_empty() || !declared_targets.contains(role.target_ref.as_str()) {
            return Err(malformed("state.stack[].context.target_snapshots"));
        }
        if role.actual_category != role.expected_category {
            return Err(malformed("state.stack[].context.target_snapshots"));
        }
        match role.actual_category {
            TargetCategory::Permanent if role.actual_zone != Some(Zone::Battlefield) => {
                return Err(malformed("state.stack[].context.target_snapshots"));
            }
            TargetCategory::Spell if role.actual_zone != Some(Zone::Stack) => {
                return Err(malformed("state.stack[].context.target_snapshots"));
            }
            _ => {}
        }
        if let Some(expected_ctrl) = role.expected_controller.as_deref()
            && role.actual_controller.as_deref() != Some(expected_ctrl)
        {
            return Err(malformed("state.stack[].context.target_snapshots"));
        }
    }

    // Post-revalidation / deferred-target restoration is not yet supported natively.
    if frame.targets_revalidated || !frame.targets_chosen_at_creation {
        return Err(unsupported("state.stack[].context.targets_revalidated"));
    }

    Ok(())
}

/// Canonicalize ward hand-discard candidate refs when `ward_discard_order_version == 1`.
/// Leaves legacy `Absent` candidate order untouched.
pub(crate) fn sort_ward_discard_refs(refs: &mut [String], dialect: &CastingDialect) {
    if dialect.ward_discard_order == FlagVersion::V1 {
        refs.sort();
    }
}

fn validate_casting_invariants(dialect: &CastingDialect) -> io::Result<()> {
    if dialect.target_announcement_timing == FlagVersion::V1
        && dialect.cast_source_placement != FlagVersion::V1
    {
        return Err(malformed(TARGET_ANNOUNCEMENT_TIMING_VERSION_SPEC.path));
    }
    if !dialect.strict_timing {
        return Err(unsupported("config.strict_timing"));
    }
    Ok(())
}

fn to_flag_version(presence: MarkerPresence, path: &str) -> io::Result<FlagVersion> {
    match presence {
        MarkerPresence::Absent | MarkerPresence::Null => Ok(FlagVersion::Absent),
        MarkerPresence::Version(1) => Ok(FlagVersion::V1),
        MarkerPresence::Version(_) => Err(unsupported(path)),
    }
}

fn to_cast_face_offers_version(presence: MarkerPresence) -> io::Result<CastFaceOffersVersion> {
    match presence {
        MarkerPresence::Absent | MarkerPresence::Null => Ok(CastFaceOffersVersion::Absent),
        MarkerPresence::Version(1) => Ok(CastFaceOffersVersion::V1),
        MarkerPresence::Version(2) => Ok(CastFaceOffersVersion::V2),
        MarkerPresence::Version(_) => Err(unsupported(CAST_FACE_OFFERS_VERSION_SPEC.path)),
    }
}

fn to_stack_resolution_authority_version(
    presence: MarkerPresence,
) -> io::Result<StackResolutionAuthorityVersion> {
    match presence {
        MarkerPresence::Absent | MarkerPresence::Null => Ok(StackResolutionAuthorityVersion::Absent),
        MarkerPresence::Version(1) => Ok(StackResolutionAuthorityVersion::V1),
        MarkerPresence::Version(2) => Ok(StackResolutionAuthorityVersion::V2),
        MarkerPresence::Version(_) => Err(unsupported(STACK_RESOLUTION_AUTHORITY_VERSION_SPEC.path)),
    }
}
