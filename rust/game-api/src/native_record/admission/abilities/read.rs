//! Strict read-side admission validator for the 8 assigned `abilities` fields:
//! - 6 `GameState.*_version` markers:
//!   - `evoke_resolution_version` (absent -> `None`, rejects `null`, `[3]`)
//!   - `discard_effect_origin_version` (absent -> `None`, rejects `null`, `[1]`)
//!   - `discard_event_journal_version` (absent -> `None`, rejects `null`, `[1]`)
//!   - `saga_intrinsic_ability_version` (absent/`null` -> `None`, `[1, 2]`; manifest rejects `null`, `None->0`, `[0, 1, 2]`)
//!   - `rad_trigger_version` (absent -> `None`, rejects `null`, `[1]`)
//!   - `legend_rule_choice_version` (absent/`null` -> `None`, `[1]`; manifest rejects `null`, `None->0`, `[0, 1]`)
//! - 2 `GameConfig.*_version` markers:
//!   - `identical_trigger_order_version` (absent -> `None`, rejects `null`, `[1, 2]`)
//!   - `connive_occurrence_type_version` (absent -> `None`, rejects `null`, `[1]`)
//!
//! Zero `serde_json::Value` catch-alls. Reuses `crate::native_record::admission`,
//! `crate::native_record::dialect::MarkerPresence`,
//! `crate::native_record_state::{malformed, unsupported}`, and
//! `crate::VerifiedCheckpoint`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_string,
    parse_exact_u64, read_checkpoint_marker, read_map_marker, read_unique_raw_map,
    validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

const DISCARD_ORIGIN_KEYS: [&str; 4] = ["controller", "kind", "schema_version", "stack_ref"];
const CONNIVE_SNAPSHOT_KEYS: [&str; 6] = [
    "controller",
    "logical_object_id",
    "object_id",
    "ref",
    "schema_version",
    "types",
];
const LEGEND_BATCH_OPERATION_ID: &str = "selection.nontarget.legend-batch.v1";
const LEGEND_PLAN_KEYS: [&str; 5] = ["frame", "groups", "kept", "player_order", "schema_version"];
const LEGEND_FRAME_KEYS: [&str; 8] = [
    "active_player",
    "active_seats",
    "battlefield",
    "phase",
    "stack_refs",
    "step",
    "turn_order",
    "turn_sequence",
];
const LEGEND_GROUP_KEYS: [&str; 3] = ["candidates", "controller", "name"];
const LEGEND_CANDIDATE_KEYS: [&str; 3] = ["logical_object_id", "object_id", "ref"];

// ---------------------------------------------------------------------------
// Marker specs (exact `marker-codec-summary.json` + provenance rules)
// ---------------------------------------------------------------------------

/// `GameState.evoke_resolution_version`: absent -> `None`; explicit `null`
/// rejected; only `3`. Provenance checks exact match (manifest rejects `null`).
pub(crate) const EVOKE_RESOLUTION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "evoke_resolution_version",
    "state.evoke_resolution_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[3],
);

/// `GameState.discard_effect_origin_version`: absent -> `None`; explicit `null`
/// rejected; only `1`. Provenance checks exact match (manifest rejects `null`).
pub(crate) const DISCARD_EFFECT_ORIGIN_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "discard_effect_origin_version",
    "state.discard_effect_origin_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.discard_event_journal_version`: absent -> `None`; explicit `null`
/// rejected; only `1`. Provenance checks exact match (manifest rejects `null`).
pub(crate) const DISCARD_EVENT_JOURNAL_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "discard_event_journal_version",
    "state.discard_event_journal_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.saga_intrinsic_ability_version`: absent/`null` -> `None` in
/// `GameState`; historical `1` and current `2`. Manifest rejects `null`, maps
/// absent to `0`, and accepts `[0, 1, 2]`.
pub(crate) const SAGA_INTRINSIC_ABILITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "saga_intrinsic_ability_version",
    "state.saga_intrinsic_ability_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameState.rad_trigger_version`: absent -> `None`; explicit `null` rejected;
/// only `1`. Provenance checks exact match (manifest rejects `null`).
pub(crate) const RAD_TRIGGER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "rad_trigger_version",
    "state.rad_trigger_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.legend_rule_choice_version`: absent/`null` -> `None` in
/// `GameState`; only `1`. Manifest rejects `null`, maps absent to `0`, and
/// accepts `[0, 1]`.
pub(crate) const LEGEND_RULE_CHOICE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "legend_rule_choice_version",
    "state.legend_rule_choice_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameConfig.identical_trigger_order_version`: absent -> `None`; explicit
/// `null` rejected; historical `1` and current `2`. Config-only marker.
pub(crate) const IDENTICAL_TRIGGER_ORDER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "identical_trigger_order_version",
    "config.identical_trigger_order_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2],
);

/// `GameConfig.connive_occurrence_type_version`: absent -> `None`; explicit
/// `null` rejected; only `1`. Config-only marker.
pub(crate) const CONNIVE_OCCURRENCE_TYPE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "connive_occurrence_type_version",
    "config.connive_occurrence_type_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

// ---------------------------------------------------------------------------
// Version enums & dialect structs
// ---------------------------------------------------------------------------

/// Decoded version for `GameState.evoke_resolution_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum EvokeResolutionVersion {
    Absent,
    V3,
}

impl EvokeResolutionVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(EVOKE_RESOLUTION_VERSION_SPEC.path)),
            MarkerPresence::Version(3) => Ok(Self::V3),
            MarkerPresence::Version(_) => Err(unsupported(EVOKE_RESOLUTION_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::V3 => MarkerPresence::Version(3),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V3 => Some(3),
        }
    }
}

/// Per-trigger identity version stored inside `StackItem.context.evoke_source_identity_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum EvokeSourceIdentityVersion {
    /// Historical v2 trigger: sacrifice requires unchanged control.
    V2,
    /// Current v3 trigger (CR 702.74a): delegates sacrifice to the permanent's current controller.
    V3,
}

impl EvokeSourceIdentityVersion {
    pub(crate) fn from_u64(value: u64, path: &str) -> io::Result<Self> {
        match value {
            2 => Ok(Self::V2),
            3 => Ok(Self::V3),
            _ => Err(unsupported(path)),
        }
    }

    pub(crate) const fn version_number(self) -> u64 {
        match self {
            Self::V2 => 2,
            Self::V3 => 3,
        }
    }

    pub(crate) const fn delegates_to_current_controller(self) -> bool {
        matches!(self, Self::V3)
    }
}

/// Decoded version for single-version (`1`) markers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BinaryVersion {
    Absent,
    V1,
}

impl BinaryVersion {
    pub(crate) fn from_presence(presence: MarkerPresence, spec: MarkerSpec) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => match spec.null {
                NullPolicy::AcceptAsNone => Ok(Self::Absent),
                NullPolicy::RejectMalformed => Err(malformed(spec.path)),
            },
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(spec.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1 => Some(1),
        }
    }

    pub(crate) const fn is_enabled(self) -> bool {
        matches!(self, Self::V1)
    }
}

/// Decoded version for `GameState.saga_intrinsic_ability_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum SagaIntrinsicAbilityVersion {
    Absent,
    /// Historical v1: intrinsic abilities without granted read-ahead entry chapters.
    V1,
    /// Current v2: intrinsic abilities plus granted read-ahead entry chapters.
    V2,
}

impl SagaIntrinsicAbilityVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::Absent),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => Err(unsupported(SAGA_INTRINSIC_ABILITY_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1 => Some(1),
            Self::V2 => Some(2),
        }
    }

    pub(crate) const fn supports_read_ahead_grants(self) -> bool {
        matches!(self, Self::V2)
    }

    pub(crate) const fn respects_removed_abilities(self) -> bool {
        matches!(self, Self::V1 | Self::V2)
    }
}

/// Decoded version for `GameConfig.identical_trigger_order_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum IdenticalTriggerOrderVersion {
    Absent,
    /// Historical v1: auto-orders equivalent untargeted triggers without `ignores_draw_ordinals`.
    V1,
    /// Current v2: auto-orders equivalent untargeted triggers and honors `ignores_draw_ordinals`.
    V2,
}

impl IdenticalTriggerOrderVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(IDENTICAL_TRIGGER_ORDER_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => {
                Err(unsupported(IDENTICAL_TRIGGER_ORDER_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1 => Some(1),
            Self::V2 => Some(2),
        }
    }

    pub(crate) const fn auto_orders_equivalent(self) -> bool {
        matches!(self, Self::V1 | Self::V2)
    }

    pub(crate) const fn honors_ignore_draw_ordinals(self) -> bool {
        matches!(self, Self::V2)
    }
}

/// Legend-rule choice settlement mode selected by `legend_rule_choice_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum LegendDecisionMode {
    LegacySingle,
    StateBasedBatch,
}

impl LegendDecisionMode {
    pub(crate) const fn from_version(version: BinaryVersion) -> Self {
        match version {
            BinaryVersion::Absent => Self::LegacySingle,
            BinaryVersion::V1 => Self::StateBasedBatch,
        }
    }
}

/// Typed admission record for all 8 `abilities` markers (6 state + 2 config).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct AbilitiesDialect {
    pub(crate) evoke_resolution: EvokeResolutionVersion,
    pub(crate) discard_effect_origin: BinaryVersion,
    pub(crate) discard_event_journal: BinaryVersion,
    pub(crate) saga_intrinsic_ability: SagaIntrinsicAbilityVersion,
    pub(crate) rad_trigger: BinaryVersion,
    pub(crate) legend_rule_choice: BinaryVersion,
    pub(crate) identical_trigger_order: IdenticalTriggerOrderVersion,
    pub(crate) connive_occurrence_type: BinaryVersion,
}

impl AbilitiesDialect {
    pub(crate) const fn legend_decision_mode(self) -> LegendDecisionMode {
        LegendDecisionMode::from_version(self.legend_rule_choice)
    }
}

/// Exact incoming wire presence for lossless round-trip verification in `write.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct AbilitiesPresence {
    pub(crate) evoke_resolution: MarkerPresence,
    pub(crate) discard_effect_origin: MarkerPresence,
    pub(crate) discard_event_journal: MarkerPresence,
    pub(crate) saga_intrinsic_ability: MarkerPresence,
    pub(crate) rad_trigger: MarkerPresence,
    pub(crate) legend_rule_choice: MarkerPresence,
    pub(crate) identical_trigger_order: MarkerPresence,
    pub(crate) connive_occurrence_type: MarkerPresence,
}

// ---------------------------------------------------------------------------
// Wire payload types
// ---------------------------------------------------------------------------

/// Resolving stack entry kinds permitted in `DiscardEffectOrigin`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ResolvingStackKind {
    Spell,
    SpellCopy,
    ActivatedAbility,
    TriggeredAbility,
}

impl ResolvingStackKind {
    pub(crate) fn parse(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "spell" => Ok(Self::Spell),
            "spell_copy" => Ok(Self::SpellCopy),
            "activated_ability" => Ok(Self::ActivatedAbility),
            "triggered_ability" => Ok(Self::TriggeredAbility),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Spell => "spell",
            Self::SpellCopy => "spell_copy",
            Self::ActivatedAbility => "activated_ability",
            Self::TriggeredAbility => "triggered_ability",
        }
    }
}

/// Closed v1 wire shape for `quorune.discard_effect_origin.DiscardEffectOrigin`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct DiscardEffectOriginWire {
    pub(crate) stack_ref: String,
    pub(crate) controller: String,
    pub(crate) kind: ResolvingStackKind,
}

/// Validated evoke trigger identity payload from `StackItem.context`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct EvokeTriggerContext {
    pub(crate) source_identity_version: EvokeSourceIdentityVersion,
    pub(crate) source_logical_object_id: String,
}

/// Closed v1 wire shape for connive departure/occurrence type snapshots.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ConniveTypeSnapshot {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
    pub(crate) card_ref: String,
    pub(crate) controller: String,
    pub(crate) types: Vec<String>,
}

impl ConniveTypeSnapshot {
    pub(crate) fn from_raw(raw: &RawValue, path: &str) -> io::Result<Self> {
        let map = read_unique_raw_map(raw, path)?;
        ensure_exact_keys(&map, &CONNIVE_SNAPSHOT_KEYS, path)?;

        let schema_version = parse_exact_u64(
            map["schema_version"].as_ref(),
            &format!("{path}.schema_version"),
        )?;
        if schema_version != 1 {
            return Err(unsupported(&format!("{path}.schema_version")));
        }

        let object_id = read_non_empty_string(map["object_id"].as_ref(), &format!("{path}.object_id"))?;
        let logical_object_id = read_non_empty_string(
            map["logical_object_id"].as_ref(),
            &format!("{path}.logical_object_id"),
        )?;
        let card_ref = read_non_empty_string(map["ref"].as_ref(), &format!("{path}.ref"))?;
        let controller =
            read_non_empty_string(map["controller"].as_ref(), &format!("{path}.controller"))?;

        let raw_types = read_raw_array(map["types"].as_ref(), &format!("{path}.types"))?;
        let mut types: Vec<String> = Vec::with_capacity(raw_types.len());
        for (idx, entry) in raw_types.iter().enumerate() {
            let entry_path = format!("{path}.types[{idx}]");
            let value = parse_exact_string(entry.as_ref(), &entry_path)?;
            if value.is_empty() || value.trim() != value || value != value.to_ascii_lowercase() {
                return Err(malformed(&entry_path));
            }
            if let Some(last) = types.last()
                && value.as_str() <= last.as_str()
            {
                return Err(malformed(&entry_path));
            }
            types.push(value);
        }

        Ok(Self {
            object_id,
            logical_object_id,
            card_ref,
            controller,
            types,
        })
    }

    pub(crate) fn is_creature(&self) -> bool {
        self.types.iter().any(|t| t == "creature")
    }
}

/// Complete read-side admission output for the `abilities` field family.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AbilitiesAdmissionInput {
    pub(crate) dialect: AbilitiesDialect,
    pub(crate) presence: AbilitiesPresence,
    pub(crate) evoke_contexts: Vec<(String, EvokeTriggerContext)>,
    pub(crate) discard_origins: Vec<(String, DiscardEffectOriginWire)>,
    pub(crate) connive_snapshots: Vec<(String, ConniveTypeSnapshot)>,
    pub(crate) has_rad_stack_item: bool,
    pub(crate) legend_decision_mode: LegendDecisionMode,
}

// ---------------------------------------------------------------------------
// Entrypoint & validators
// ---------------------------------------------------------------------------

/// Read and strictly validate all 8 `abilities` markers, manifest provenance
/// parity, stack-item contexts (evoke, rad, discard origin), and pending
/// legend-rule decision state without falling back to `serde_json::Value`.
pub(crate) fn read_abilities(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<AbilitiesAdmissionInput> {
    let evoke_presence = read_checkpoint_marker(verified, EVOKE_RESOLUTION_VERSION_SPEC)?;
    let discard_origin_presence =
        read_checkpoint_marker(verified, DISCARD_EFFECT_ORIGIN_VERSION_SPEC)?;
    let discard_journal_presence =
        read_checkpoint_marker(verified, DISCARD_EVENT_JOURNAL_VERSION_SPEC)?;
    let saga_presence = read_checkpoint_marker(verified, SAGA_INTRINSIC_ABILITY_VERSION_SPEC)?;
    let rad_presence = read_checkpoint_marker(verified, RAD_TRIGGER_VERSION_SPEC)?;
    let legend_presence = read_checkpoint_marker(verified, LEGEND_RULE_CHOICE_VERSION_SPEC)?;

    let identical_trigger_order_presence =
        read_map_marker(config_raw, IDENTICAL_TRIGGER_ORDER_VERSION_SPEC)?;
    let connive_occurrence_type_presence =
        read_map_marker(config_raw, CONNIVE_OCCURRENCE_TYPE_VERSION_SPEC)?;

    let dialect = AbilitiesDialect {
        evoke_resolution: EvokeResolutionVersion::from_presence(evoke_presence)?,
        discard_effect_origin: BinaryVersion::from_presence(
            discard_origin_presence,
            DISCARD_EFFECT_ORIGIN_VERSION_SPEC,
        )?,
        discard_event_journal: BinaryVersion::from_presence(
            discard_journal_presence,
            DISCARD_EVENT_JOURNAL_VERSION_SPEC,
        )?,
        saga_intrinsic_ability: SagaIntrinsicAbilityVersion::from_presence(saga_presence)?,
        rad_trigger: BinaryVersion::from_presence(rad_presence, RAD_TRIGGER_VERSION_SPEC)?,
        legend_rule_choice: BinaryVersion::from_presence(
            legend_presence,
            LEGEND_RULE_CHOICE_VERSION_SPEC,
        )?,
        identical_trigger_order: IdenticalTriggerOrderVersion::from_presence(
            identical_trigger_order_presence,
        )?,
        connive_occurrence_type: BinaryVersion::from_presence(
            connive_occurrence_type_presence,
            CONNIVE_OCCURRENCE_TYPE_VERSION_SPEC,
        )?,
    };

    let presence = AbilitiesPresence {
        evoke_resolution: evoke_presence,
        discard_effect_origin: discard_origin_presence,
        discard_event_journal: discard_journal_presence,
        saga_intrinsic_ability: saga_presence,
        rad_trigger: rad_presence,
        legend_rule_choice: legend_presence,
        identical_trigger_order: identical_trigger_order_presence,
        connive_occurrence_type: connive_occurrence_type_presence,
    };

    // Exact manifest provenance parity per `record_state_provenance.py`.
    validate_manifest_marker_parity(
        manifest_format,
        EVOKE_RESOLUTION_VERSION_SPEC.wire_name,
        EVOKE_RESOLUTION_VERSION_SPEC.path,
        evoke_presence,
        false,
        None,
        &[3],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        DISCARD_EFFECT_ORIGIN_VERSION_SPEC.wire_name,
        DISCARD_EFFECT_ORIGIN_VERSION_SPEC.path,
        discard_origin_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        DISCARD_EVENT_JOURNAL_VERSION_SPEC.wire_name,
        DISCARD_EVENT_JOURNAL_VERSION_SPEC.path,
        discard_journal_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        SAGA_INTRINSIC_ABILITY_VERSION_SPEC.wire_name,
        SAGA_INTRINSIC_ABILITY_VERSION_SPEC.path,
        saga_presence,
        false,
        Some(0),
        &[0, 1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        RAD_TRIGGER_VERSION_SPEC.wire_name,
        RAD_TRIGGER_VERSION_SPEC.path,
        rad_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        LEGEND_RULE_CHOICE_VERSION_SPEC.wire_name,
        LEGEND_RULE_CHOICE_VERSION_SPEC.path,
        legend_presence,
        false,
        Some(0),
        &[0, 1],
    )?;

    let (evoke_contexts, discard_origins, connive_snapshots, has_rad_stack_item) =
        read_stack_ability_contexts(verified, dialect)?;

    let legend_decision_mode = validate_legend_decision(
        verified.state_member("pending_decision"),
        dialect.legend_rule_choice,
        "state.pending_decision",
    )?;

    Ok(AbilitiesAdmissionInput {
        dialect,
        presence,
        evoke_contexts,
        discard_origins,
        connive_snapshots,
        has_rad_stack_item,
        legend_decision_mode,
    })
}

/// Strictly validate `StackItem.context` evoke source identity fields
/// (`quorune/evoke.py:222-231`). Returns `Ok(None)` when
/// `evoke_source_identity_version` is absent.
pub(crate) fn validate_evoke_context(
    raw_context: &BTreeMap<String, Box<RawValue>>,
    path: &str,
) -> io::Result<Option<EvokeTriggerContext>> {
    let Some(version_raw) = raw_context
        .get("evoke_source_identity_version")
        .map(Box::as_ref)
    else {
        return Ok(None);
    };
    let version_path = format!("{path}.evoke_source_identity_version");
    let version_num = parse_exact_u64(version_raw, &version_path)?;
    let source_identity_version = EvokeSourceIdentityVersion::from_u64(version_num, &version_path)?;

    let evoke_flag_path = format!("{path}.evoke");
    let evoke_raw = raw_context
        .get("evoke")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&evoke_flag_path))?;
    if !parse_exact_bool(evoke_raw, &evoke_flag_path)? {
        return Err(malformed(&evoke_flag_path));
    }

    let logical_path = format!("{path}.source_logical_object_id");
    let logical_raw = raw_context
        .get("source_logical_object_id")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&logical_path))?;
    let source_logical_object_id = read_non_empty_string(logical_raw, &logical_path)?;

    Ok(Some(EvokeTriggerContext {
        source_identity_version,
        source_logical_object_id,
    }))
}

/// Strictly validate a closed v1 `DiscardEffectOrigin` object and optionally
/// assert parity with the resolving stack entry's `ref` and `controller`
/// (`quorune/discard_effect_origin.py:30-35,134-141`).
pub(crate) fn validate_discard_origin(
    raw: &RawValue,
    expected_stack_ref: Option<&str>,
    expected_controller: Option<&str>,
    path: &str,
) -> io::Result<DiscardEffectOriginWire> {
    let map = read_unique_raw_map(raw, path)?;
    ensure_exact_keys(&map, &DISCARD_ORIGIN_KEYS, path)?;

    let schema_version = parse_exact_u64(
        map["schema_version"].as_ref(),
        &format!("{path}.schema_version"),
    )?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }

    let stack_ref = read_non_empty_string(map["stack_ref"].as_ref(), &format!("{path}.stack_ref"))?;
    let controller =
        read_non_empty_string(map["controller"].as_ref(), &format!("{path}.controller"))?;
    let kind_str = read_non_empty_string(map["kind"].as_ref(), &format!("{path}.kind"))?;
    let kind = ResolvingStackKind::parse(&kind_str, &format!("{path}.kind"))?;

    if let Some(expected) = expected_stack_ref
        && stack_ref != expected
    {
        return Err(malformed(&format!("{path}.stack_ref")));
    }
    if let Some(expected) = expected_controller
        && controller != expected
    {
        return Err(malformed(&format!("{path}.controller")));
    }

    Ok(DiscardEffectOriginWire {
        stack_ref,
        controller,
        kind,
    })
}

/// Validate `state.pending_decision` against `legend_rule_choice_version` and
/// the closed `LegendChoicePlan` wire schema
/// (`quorune/state_based_legend_model.py`, `state_based_legend_choices.py`).
pub(crate) fn validate_legend_decision(
    raw_decision: Option<&RawValue>,
    version: BinaryVersion,
    path: &str,
) -> io::Result<LegendDecisionMode> {
    let mode = LegendDecisionMode::from_version(version);
    let Some(raw_decision) = raw_decision.filter(|r| !is_json_null(r)) else {
        return Ok(mode);
    };

    let decision = read_unique_raw_map(raw_decision, path)?;
    let Some(raw_cont) = decision
        .get("continuation")
        .map(Box::as_ref)
        .filter(|r| !is_json_null(r))
    else {
        return Ok(mode);
    };
    let cont_path = format!("{path}.continuation");
    let continuation = read_unique_raw_map(raw_cont, &cont_path)?;

    if let Some(raw_sel) = continuation
        .get("selection")
        .map(Box::as_ref)
        .filter(|r| !is_json_null(r))
    {
        let sel_path = format!("{cont_path}.selection");
        let selection = read_unique_raw_map(raw_sel, &sel_path)?;
        if let Some(raw_op) = selection
            .get("operation_id")
            .map(Box::as_ref)
            .filter(|r| !is_json_null(r))
        {
            let op_id = parse_exact_string(raw_op, &format!("{sel_path}.operation_id"))?;
            if op_id == LEGEND_BATCH_OPERATION_ID {
                if !version.is_enabled() {
                    return Err(malformed(&sel_path));
                }
                let payload_path = format!("{sel_path}.payload");
                let payload_raw = selection
                    .get("payload")
                    .map(Box::as_ref)
                    .ok_or_else(|| malformed(&payload_path))?;
                let payload = read_unique_raw_map(payload_raw, &payload_path)?;
                let plan_path = format!("{payload_path}.plan");
                let plan_raw = payload
                    .get("plan")
                    .map(Box::as_ref)
                    .ok_or_else(|| malformed(&plan_path))?;
                validate_legend_choice_plan(plan_raw, &plan_path)?;
            }
        }
    }

    if let Some(raw_frame) = continuation
        .get("state_based_frame")
        .map(Box::as_ref)
        .filter(|r| !is_json_null(r))
    {
        validate_frame_legend_choices(raw_frame, version, &format!("{cont_path}.state_based_frame"))?;
    } else if let Some(raw_comp) = continuation
        .get("composition_state_based_order")
        .map(Box::as_ref)
        .filter(|r| !is_json_null(r))
    {
        let comp_path = format!("{cont_path}.composition_state_based_order");
        let comp = read_unique_raw_map(raw_comp, &comp_path)?;
        if let Some(raw_frame) = comp
            .get("state_based_frame")
            .map(Box::as_ref)
            .filter(|r| !is_json_null(r))
        {
            validate_frame_legend_choices(raw_frame, version, &format!("{comp_path}.state_based_frame"))?;
        }
    }

    Ok(mode)
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

type StackAbilityContexts = (
    Vec<(String, EvokeTriggerContext)>,
    Vec<(String, DiscardEffectOriginWire)>,
    Vec<(String, ConniveTypeSnapshot)>,
    bool,
);

fn read_stack_ability_contexts(
    verified: &VerifiedCheckpoint,
    dialect: AbilitiesDialect,
) -> io::Result<StackAbilityContexts> {
    let mut evoke_contexts = Vec::new();
    let mut discard_origins = Vec::new();
    let mut connive_snapshots = Vec::new();
    let mut has_rad_stack_item = false;

    let Some(raw_stack) = verified.state_member("stack").filter(|r| !is_json_null(r)) else {
        return Ok((evoke_contexts, discard_origins, connive_snapshots, false));
    };

    for (idx, raw_item) in read_raw_array(raw_stack, "state.stack")?
        .into_iter()
        .enumerate()
    {
        let item_path = format!("state.stack[{idx}]");
        let item = read_unique_raw_map(&raw_item, &item_path)?;

        let item_ref = match item.get("ref").map(Box::as_ref) {
            Some(r) if !is_json_null(r) => {
                Some(parse_exact_string(r, &format!("{item_path}.ref"))?)
            }
            _ => None,
        };
        let item_controller = match item.get("controller").map(Box::as_ref) {
            Some(r) if !is_json_null(r) => {
                Some(parse_exact_string(r, &format!("{item_path}.controller"))?)
            }
            _ => None,
        };
        let item_key = item_ref.clone().unwrap_or_else(|| format!("#{idx}"));

        let Some(raw_ctx) = item
            .get("context")
            .map(Box::as_ref)
            .filter(|r| !is_json_null(r))
        else {
            continue;
        };
        let ctx_path = format!("{item_path}.context");
        let ctx = read_unique_raw_map(raw_ctx, &ctx_path)?;

        if let Some(evoke_ctx) = validate_evoke_context(&ctx, &ctx_path)? {
            evoke_contexts.push((item_key.clone(), evoke_ctx));
        }

        if let Some(raw_origin) = ctx
            .get("_discard_effect_origin")
            .map(Box::as_ref)
            .filter(|r| !is_json_null(r))
        {
            if !dialect.discard_effect_origin.is_enabled() {
                return Err(malformed(&format!("{ctx_path}._discard_effect_origin")));
            }
            let origin = validate_discard_origin(
                raw_origin,
                item_ref.as_deref(),
                item_controller.as_deref(),
                &format!("{ctx_path}._discard_effect_origin"),
            )?;
            discard_origins.push((item_key.clone(), origin));
        }

        if let Some(raw_rad) = ctx.get("inherent_rad").map(Box::as_ref) {
            let rad_path = format!("{ctx_path}.inherent_rad");
            let rad_ver = parse_exact_u64(raw_rad, &rad_path)?;
            if rad_ver != 1 {
                return Err(unsupported(&rad_path));
            }
            if !dialect.rad_trigger.is_enabled() {
                return Err(malformed(&rad_path));
            }
            for sourceless_key in ["source_object_id", "card_object_id"] {
                if let Some(raw_src) = item.get(sourceless_key).map(Box::as_ref)
                    && !is_json_null(raw_src)
                {
                    return Err(malformed(&format!("{item_path}.{sourceless_key}")));
                }
            }
            if let Some(raw_targets) = item.get("targets").map(Box::as_ref)
                && !is_json_null(raw_targets)
            {
                let targets = read_raw_array(raw_targets, &format!("{item_path}.targets"))?;
                if !targets.is_empty() {
                    return Err(malformed(&format!("{item_path}.targets")));
                }
            }
            has_rad_stack_item = true;
        }

        for snap_key in ["connive_source_lki", "connive_paid_convoker_lki"] {
            if let Some(raw_snap) = ctx
                .get(snap_key)
                .map(Box::as_ref)
                .filter(|r| !is_json_null(r))
            {
                let snap_path = format!("{ctx_path}.{snap_key}");
                if !dialect.connive_occurrence_type.is_enabled() {
                    return Err(malformed(&snap_path));
                }
                let snap = ConniveTypeSnapshot::from_raw(raw_snap, &snap_path)?;
                connive_snapshots.push((format!("{item_key}:{snap_key}"), snap));
            }
        }
    }

    Ok((
        evoke_contexts,
        discard_origins,
        connive_snapshots,
        has_rad_stack_item,
    ))
}

fn validate_frame_legend_choices(
    raw_frame: &RawValue,
    version: BinaryVersion,
    path: &str,
) -> io::Result<()> {
    let frame = read_unique_raw_map(raw_frame, path)?;
    if let Some(raw_plan) = frame.get("legend_choices").map(Box::as_ref) {
        let plan_path = format!("{path}.legend_choices");
        if !version.is_enabled() {
            return Err(malformed(&plan_path));
        }
        validate_legend_choice_plan(raw_plan, &plan_path)?;
    }
    Ok(())
}

fn validate_legend_choice_plan(raw_plan: &RawValue, path: &str) -> io::Result<()> {
    let plan = read_unique_raw_map(raw_plan, path)?;
    ensure_exact_keys(&plan, &LEGEND_PLAN_KEYS, path)?;

    let schema_version = parse_exact_u64(
        plan["schema_version"].as_ref(),
        &format!("{path}.schema_version"),
    )?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }

    let frame_path = format!("{path}.frame");
    let frame = read_unique_raw_map(plan["frame"].as_ref(), &frame_path)?;
    ensure_exact_keys(&frame, &LEGEND_FRAME_KEYS, &frame_path)?;
    let _ = read_non_empty_string(frame["active_player"].as_ref(), &format!("{frame_path}.active_player"))?;
    let _ = read_non_empty_string(frame["phase"].as_ref(), &format!("{frame_path}.phase"))?;
    let _ = read_non_empty_string(frame["step"].as_ref(), &format!("{frame_path}.step"))?;
    let _ = parse_exact_u64(
        frame["turn_sequence"].as_ref(),
        &format!("{frame_path}.turn_sequence"),
    )?;
    for list_key in ["stack_refs", "turn_order", "active_seats"] {
        let list_path = format!("{frame_path}.{list_key}");
        for (idx, item) in read_raw_array(frame[list_key].as_ref(), &list_path)?
            .into_iter()
            .enumerate()
        {
            let _ = read_non_empty_string(&item, &format!("{list_path}[{idx}]"))?;
        }
    }
    let bf_path = format!("{frame_path}.battlefield");
    let mut bf_ids = BTreeSet::new();
    for (idx, row_raw) in read_raw_array(frame["battlefield"].as_ref(), &bf_path)?
        .into_iter()
        .enumerate()
    {
        let row_path = format!("{bf_path}[{idx}]");
        let row = read_unique_raw_map(&row_raw, &row_path)?;
        let oid = row
            .get("object_id")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&format!("{row_path}.object_id")))?;
        let oid_str = read_non_empty_string(oid, &format!("{row_path}.object_id"))?;
        if !bf_ids.insert(oid_str) {
            return Err(malformed(&format!("{row_path}.object_id")));
        }
    }

    let order_path = format!("{path}.player_order");
    let mut live_players = BTreeSet::new();
    for (idx, seat_raw) in read_raw_array(plan["player_order"].as_ref(), &order_path)?
        .into_iter()
        .enumerate()
    {
        let seat = read_non_empty_string(&seat_raw, &format!("{order_path}[{idx}]"))?;
        live_players.insert(seat);
    }

    let groups_path = format!("{path}.groups");
    let raw_groups = read_raw_array(plan["groups"].as_ref(), &groups_path)?;
    if raw_groups.is_empty() {
        return Err(malformed(&groups_path));
    }

    let mut seen_objects: BTreeMap<String, (String, String)> = BTreeMap::new();
    let mut seen_refs: BTreeMap<String, String> = BTreeMap::new();

    for (g_idx, group_raw) in raw_groups.into_iter().enumerate() {
        let group_path = format!("{groups_path}[{g_idx}]");
        let group = read_unique_raw_map(&group_raw, &group_path)?;
        ensure_exact_keys(&group, &LEGEND_GROUP_KEYS, &group_path)?;

        let controller = read_non_empty_string(
            group["controller"].as_ref(),
            &format!("{group_path}.controller"),
        )?;
        if !live_players.contains(&controller) {
            return Err(malformed(&format!("{group_path}.controller")));
        }
        let _ = read_non_empty_string(group["name"].as_ref(), &format!("{group_path}.name"))?;

        let cands_path = format!("{group_path}.candidates");
        let raw_cands = read_raw_array(group["candidates"].as_ref(), &cands_path)?;
        if raw_cands.len() < 2 {
            return Err(malformed(&cands_path));
        }
        let mut group_oids = BTreeSet::new();
        for (c_idx, cand_raw) in raw_cands.into_iter().enumerate() {
            let cand_path = format!("{cands_path}[{c_idx}]");
            let cand = read_unique_raw_map(&cand_raw, &cand_path)?;
            ensure_exact_keys(&cand, &LEGEND_CANDIDATE_KEYS, &cand_path)?;

            let oid = read_non_empty_string(
                cand["object_id"].as_ref(),
                &format!("{cand_path}.object_id"),
            )?;
            let loid = read_non_empty_string(
                cand["logical_object_id"].as_ref(),
                &format!("{cand_path}.logical_object_id"),
            )?;
            let cref = read_non_empty_string(cand["ref"].as_ref(), &format!("{cand_path}.ref"))?;

            if !group_oids.insert(oid.clone()) {
                return Err(malformed(&format!("{cand_path}.object_id")));
            }
            if !bf_ids.contains(&oid) {
                return Err(malformed(&format!("{cand_path}.object_id")));
            }
            match seen_objects.get(&oid) {
                Some((prev_loid, prev_ref)) if prev_loid != &loid || prev_ref != &cref => {
                    return Err(malformed(&cand_path));
                }
                None => {
                    seen_objects.insert(oid.clone(), (loid, cref.clone()));
                }
                Some(_) => {}
            }
            match seen_refs.get(&cref) {
                Some(prev_oid) if prev_oid != &oid => {
                    return Err(malformed(&format!("{cand_path}.ref")));
                }
                None => {
                    seen_refs.insert(cref, oid);
                }
                Some(_) => {}
            }
        }
    }

    let kept_path = format!("{path}.kept");
    for (idx, kept_raw) in read_raw_array(plan["kept"].as_ref(), &kept_path)?
        .into_iter()
        .enumerate()
    {
        let kept_oid = read_non_empty_string(&kept_raw, &format!("{kept_path}[{idx}]"))?;
        if !seen_objects.contains_key(&kept_oid) {
            return Err(malformed(&format!("{kept_path}[{idx}]")));
        }
    }

    Ok(())
}

fn ensure_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_non_empty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}
