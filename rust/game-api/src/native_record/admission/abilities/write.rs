//! Write-side checkpoint projection, dialect policy helpers, and cold-reopen
//! round-trip verification for the 8 saved-game v3 `abilities` fields:
//! - 6 `StateMarker` version markers (`evoke_resolution_version`,
//!   `discard_effect_origin_version`, `discard_event_journal_version`,
//!   `saga_intrinsic_ability_version`, `rad_trigger_version`,
//!   `legend_rule_choice_version`)
//! - 2 `ConfigMarker` version markers (`identical_trigger_order_version`,
//!   `connive_occurrence_type_version`)
//!
//! Drafted outside Git against `admission/mod.rs` and
//! `prep/abilities/abilities-write.md`. Preserves exact wire presence
//! (`Absent`, `Null`, historical `Version(1)`, and current `Version(2)` /
//! `Version(3)`) verbatim — never promoting `saga_intrinsic_ability_version`
//! `1 -> 2` or `identical_trigger_order_version` `1 -> 2`, never mutating
//! `draft`/`config_out` on validation error, and using zero `serde_json::Value`
//! catch-alls.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, read_checkpoint_marker, read_map_marker,
    validate_manifest_marker_parity, write_config_marker_presence, write_state_marker_presence,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::*;

const EVOKE_RESOLUTION_SPEC: MarkerSpec = MarkerSpec::new(
    "evoke_resolution_version",
    "state.evoke_resolution_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[3],
);

const DISCARD_EFFECT_ORIGIN_SPEC: MarkerSpec = MarkerSpec::new(
    "discard_effect_origin_version",
    "state.discard_effect_origin_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const DISCARD_EVENT_JOURNAL_SPEC: MarkerSpec = MarkerSpec::new(
    "discard_event_journal_version",
    "state.discard_event_journal_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const SAGA_INTRINSIC_ABILITY_SPEC: MarkerSpec = MarkerSpec::new(
    "saga_intrinsic_ability_version",
    "state.saga_intrinsic_ability_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

const RAD_TRIGGER_SPEC: MarkerSpec = MarkerSpec::new(
    "rad_trigger_version",
    "state.rad_trigger_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

const LEGEND_RULE_CHOICE_SPEC: MarkerSpec = MarkerSpec::new(
    "legend_rule_choice_version",
    "state.legend_rule_choice_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

const IDENTICAL_TRIGGER_ORDER_SPEC: MarkerSpec = MarkerSpec::new(
    "identical_trigger_order_version",
    "config.identical_trigger_order_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2],
);

const CONNIVE_OCCURRENCE_TYPE_SPEC: MarkerSpec = MarkerSpec::new(
    "connive_occurrence_type_version",
    "config.connive_occurrence_type_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Manifest parity rules for the 6 state markers (from `abilities-read.md`).
/// Provenance rejects explicit `null` in `manifest.format` for every marker,
/// even on the 2 state markers where `GameState.from_dict` accepts `null`.
struct StateManifestRule {
    spec: MarkerSpec,
    missing_maps_to: Option<u64>,
    allowed_manifest_values: &'static [u64],
}

const STATE_MANIFEST_RULES: [StateManifestRule; 6] = [
    StateManifestRule {
        spec: EVOKE_RESOLUTION_SPEC,
        missing_maps_to: None,
        allowed_manifest_values: &[3],
    },
    StateManifestRule {
        spec: DISCARD_EFFECT_ORIGIN_SPEC,
        missing_maps_to: None,
        allowed_manifest_values: &[1],
    },
    StateManifestRule {
        spec: DISCARD_EVENT_JOURNAL_SPEC,
        missing_maps_to: None,
        allowed_manifest_values: &[1],
    },
    StateManifestRule {
        spec: SAGA_INTRINSIC_ABILITY_SPEC,
        missing_maps_to: Some(0),
        allowed_manifest_values: &[0, 1, 2],
    },
    StateManifestRule {
        spec: RAD_TRIGGER_SPEC,
        missing_maps_to: None,
        allowed_manifest_values: &[1],
    },
    StateManifestRule {
        spec: LEGEND_RULE_CHOICE_SPEC,
        missing_maps_to: Some(0),
        allowed_manifest_values: &[0, 1],
    },
];

/// Immutable, validated projection of all 6 state and 2 config `abilities`
/// dialect markers retained across checkpoint writes and verified on cold
/// reopen.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AbilitiesProjection {
    pub(crate) dialect: AbilitiesDialect,
    pub(crate) evoke_resolution_version: MarkerPresence,
    pub(crate) discard_effect_origin_version: MarkerPresence,
    pub(crate) discard_event_journal_version: MarkerPresence,
    pub(crate) saga_intrinsic_ability_version: MarkerPresence,
    pub(crate) rad_trigger_version: MarkerPresence,
    pub(crate) legend_rule_choice_version: MarkerPresence,
    pub(crate) identical_trigger_order_version: MarkerPresence,
    pub(crate) connive_occurrence_type_version: MarkerPresence,
    pub(crate) legend_decision_mode: LegendDecisionMode,
}

impl AbilitiesProjection {
    fn state_entries(&self) -> [(MarkerSpec, MarkerPresence); 6] {
        [
            (EVOKE_RESOLUTION_SPEC, self.evoke_resolution_version),
            (
                DISCARD_EFFECT_ORIGIN_SPEC,
                self.discard_effect_origin_version,
            ),
            (
                DISCARD_EVENT_JOURNAL_SPEC,
                self.discard_event_journal_version,
            ),
            (
                SAGA_INTRINSIC_ABILITY_SPEC,
                self.saga_intrinsic_ability_version,
            ),
            (RAD_TRIGGER_SPEC, self.rad_trigger_version),
            (LEGEND_RULE_CHOICE_SPEC, self.legend_rule_choice_version),
        ]
    }

    fn config_entries(&self) -> [(MarkerSpec, MarkerPresence); 2] {
        [
            (
                IDENTICAL_TRIGGER_ORDER_SPEC,
                self.identical_trigger_order_version,
            ),
            (
                CONNIVE_OCCURRENCE_TYPE_SPEC,
                self.connive_occurrence_type_version,
            ),
        ]
    }
}

/// Convert a verified `AbilitiesAdmissionInput` into an immutable
/// `AbilitiesProjection`, preserving exact wire presence (`Absent`, `Null`,
/// historical `Version(1)`, and current `Version(2)` / `Version(3)`) without
/// promotion.
pub(crate) fn from_verified(output: AbilitiesAdmissionInput) -> AbilitiesProjection {
    let presence = output.presence;
    AbilitiesProjection {
        evoke_resolution_version: presence.evoke_resolution,
        discard_effect_origin_version: presence.discard_effect_origin,
        discard_event_journal_version: presence.discard_event_journal,
        saga_intrinsic_ability_version: presence.saga_intrinsic_ability,
        rad_trigger_version: presence.rad_trigger,
        legend_rule_choice_version: presence.legend_rule_choice,
        identical_trigger_order_version: presence.identical_trigger_order,
        connive_occurrence_type_version: presence.connive_occurrence_type,
        legend_decision_mode: output.legend_decision_mode,
        dialect: output.dialect,
    }
}

/// Build an `AbilitiesProjection` while reading exact incoming
/// `MarkerPresence` (`Absent` vs `Null` vs historical `Version(v)`) from the
/// source checkpoint and optional raw `config` map so null-allowed markers and
/// historical versions round-trip losslessly.
pub(crate) fn from_verified_with_source_markers(
    output: AbilitiesAdmissionInput,
    source: &VerifiedCheckpoint,
    config_raw: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<AbilitiesProjection> {
    let identical_trigger_order_version = match config_raw {
        Some(map) => read_map_marker(map, IDENTICAL_TRIGGER_ORDER_SPEC)?,
        None => MarkerPresence::Absent,
    };
    let connive_occurrence_type_version = match config_raw {
        Some(map) => read_map_marker(map, CONNIVE_OCCURRENCE_TYPE_SPEC)?,
        None => MarkerPresence::Absent,
    };

    Ok(AbilitiesProjection {
        evoke_resolution_version: read_checkpoint_marker(source, EVOKE_RESOLUTION_SPEC)?,
        discard_effect_origin_version: read_checkpoint_marker(source, DISCARD_EFFECT_ORIGIN_SPEC)?,
        discard_event_journal_version: read_checkpoint_marker(source, DISCARD_EVENT_JOURNAL_SPEC)?,
        saga_intrinsic_ability_version: read_checkpoint_marker(
            source,
            SAGA_INTRINSIC_ABILITY_SPEC,
        )?,
        rad_trigger_version: read_checkpoint_marker(source, RAD_TRIGGER_SPEC)?,
        legend_rule_choice_version: read_checkpoint_marker(source, LEGEND_RULE_CHOICE_SPEC)?,
        identical_trigger_order_version,
        connive_occurrence_type_version,
        legend_decision_mode: output.legend_decision_mode,
        dialect: output.dialect,
    })
}

/// Apply all 6 state markers to `draft` and both config markers to
/// `config_out`, preserving exact `Absent`, `Null` (where permitted), and
/// historical `Version(1)` vs `Version(2)` values verbatim.
///
/// Validates every marker before mutating either output so validation errors
/// leave `draft` and `config_out` untouched.
pub(crate) fn apply_to_draft(
    projection: &AbilitiesProjection,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    for (spec, presence) in projection.state_entries() {
        validate_marker_presence(spec, presence)?;
    }
    for (spec, presence) in projection.config_entries() {
        validate_marker_presence(spec, presence)?;
    }

    for (spec, presence) in projection.state_entries() {
        write_state_marker_presence(draft, spec.wire_name, presence)?;
    }
    for (spec, presence) in projection.config_entries() {
        write_config_marker_presence(config_out, spec.wire_name, presence);
    }

    Ok(())
}

/// Re-read all 6 state markers from `reopened`, verify exact manifest parity
/// when `manifest_format` is provided (rejecting explicit manifest `null` for
/// all 6 state markers), and verify exact presence for both config markers in
/// `config_raw`.
pub(crate) fn verify_round_trip(
    projection: &AbilitiesProjection,
    reopened: &VerifiedCheckpoint,
    config_raw: Option<&BTreeMap<String, Box<RawValue>>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let expected_state = projection.state_entries();
    for (rule, (spec, expected)) in STATE_MANIFEST_RULES.iter().zip(expected_state.into_iter()) {
        debug_assert_eq!(rule.spec.wire_name, spec.wire_name);
        let actual = read_checkpoint_marker(reopened, spec)?;
        if actual != expected {
            return Err(malformed(spec.path));
        }
        validate_manifest_marker_parity(
            manifest_format,
            spec.wire_name,
            spec.path,
            actual,
            false,
            rule.missing_maps_to,
            rule.allowed_manifest_values,
        )?;
    }

    for (spec, expected) in projection.config_entries() {
        let actual = match config_raw {
            Some(map) => read_map_marker(map, spec)?,
            None => MarkerPresence::Absent,
        };
        if actual != expected {
            return Err(malformed(spec.path));
        }
    }

    Ok(())
}

/// Resolve the interchangeable-trigger auto-ordering policy for the admitted
/// `identical_trigger_order_version`:
/// - returns `(auto_order_enabled, ignore_draw_ordinals)`
/// - `Absent => (false, false)` (manual `TriggerOrder`)
/// - `V1 => (true, false)` (auto-order without ignoring draw ordinals)
/// - `V2 => (true, program_ignores_draw_ordinals)` (auto-order honoring program)
pub(crate) fn auto_order_policy(
    dialect: &AbilitiesDialect,
    program_ignores_draw_ordinals: bool,
) -> (bool, bool) {
    match dialect.identical_trigger_order {
        IdenticalTriggerOrderVersion::Absent => (false, false),
        IdenticalTriggerOrderVersion::V1 => (true, false),
        IdenticalTriggerOrderVersion::V2 => (true, program_ignores_draw_ordinals),
    }
}

/// Returns `true` when `saga_intrinsic_ability_version == 2` (intrinsic
/// abilities plus read-ahead grants). Returns `false` for `Absent` or
/// historical `V1` (intrinsic abilities without read-ahead grants).
pub(crate) fn saga_allows_read_ahead_grants(dialect: &AbilitiesDialect) -> bool {
    matches!(
        dialect.saga_intrinsic_ability,
        SagaIntrinsicAbilityVersion::V2
    )
}

fn validate_marker_presence(spec: MarkerSpec, presence: MarkerPresence) -> io::Result<()> {
    match presence {
        MarkerPresence::Absent => Ok(()),
        MarkerPresence::Null => match spec.null {
            NullPolicy::AcceptAsNone => Ok(()),
            NullPolicy::RejectMalformed => Err(malformed(spec.path)),
        },
        MarkerPresence::Version(v) => {
            if spec.supported.contains(&v) {
                Ok(())
            } else {
                Err(unsupported(spec.path))
            }
        }
    }
}
