//! Strict saved-game v3 reader for the 10 assigned `combat` fields:
//! - 9 `GameState.*_version` markers
//! - `GameConfig.token_attack_history_version`
//!
//! Plus lossless admission decoding for `state.combat` participation fields
//! (including closed `AttackBand` validation), `state.extra_combat_phases`,
//! and immutable `SealedBlockCharacteristics` / block-pair binding verification.
//!
//! Rules derive from `marker-codec-summary.json` and the committed Python
//! producer/consumer audit (`prep/combat/combat-read.md`,
//! `quorune/commander.py`, `quorune/record_state_provenance.py`,
//! `quorune/banding_model.py`, `quorune/block_characteristic_model.py`,
//! `quorune/rules/block_characteristics.py`, commit `603d938d3`).

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_i64,
    parse_exact_string, parse_exact_u64, read_checkpoint_marker, read_map_marker,
    read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

// ---------------------------------------------------------------------------
// Marker specs (exact `marker-codec-summary.json` + provenance rules)
// ---------------------------------------------------------------------------

/// `GameState.commander_damage_identity_version`: absent/`null` -> legacy Oracle-ID
/// (`None`); strict Rust rejects `1` on state as `Unsupported` per `commander.py:96-98`
/// (`identity_version != 2`). Manifest `format` maps state `None -> 1`, valid `[1, 2]`,
/// and rejects explicit `null`.
pub(crate) const COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "commander_damage_identity_version",
    "state.commander_damage_identity_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[2],
);

/// `GameState.ninjutsu_reveal_version`: absent -> `None`; explicit `null` rejected
/// per `ninjutsu_reveal_version.py:15-16`; only `1`. Manifest rejects explicit `null`.
pub(crate) const NINJUTSU_REVEAL_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "ninjutsu_reveal_version",
    "state.ninjutsu_reveal_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.qualified_attack_facts_version`: absent/`null` -> `None`; historical
/// `1`/`2` and current `3` accepted. Not validated in `record_state_provenance.py`.
pub(crate) const QUALIFIED_ATTACK_FACTS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "qualified_attack_facts_version",
    "state.qualified_attack_facts_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2, 3],
);

/// `GameState.battle_cry_resolution_version`: absent/`null` -> `None`; only `1`.
/// Manifest maps `None -> 0`, valid `[0, 1]`, and rejects explicit `null`.
pub(crate) const BATTLE_CRY_RESOLUTION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "battle_cry_resolution_version",
    "state.battle_cry_resolution_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.ninjutsu_band_retention_version`: absent/`null` -> `None`; only `1`.
/// Manifest rejects explicit `null` and requires exact match when present.
pub(crate) const NINJUTSU_BAND_RETENTION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "ninjutsu_band_retention_version",
    "state.ninjutsu_band_retention_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.attacking_entry_publication_version`: absent/`null` -> `None`;
/// historical `1` and current `2` accepted. Manifest rejects explicit `null`.
pub(crate) const ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "attacking_entry_publication_version",
    "state.attacking_entry_publication_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameState.enlist_offer_version`: absent -> `None`; explicit `null` rejected
/// per `model.py:900-906`; only `1`. Manifest rejects explicit `null`.
pub(crate) const ENLIST_OFFER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "enlist_offer_version",
    "state.enlist_offer_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.block_characteristics_version`: absent/`null` -> `None`; only `1`.
/// Manifest maps `None -> 0`, valid `[0, 1]`, and rejects explicit `null`.
pub(crate) const BLOCK_CHARACTERISTICS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "block_characteristics_version",
    "state.block_characteristics_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.unblocked_attacker_event_version`: absent/`null` -> `None`;
/// historical `1` and current `2` accepted. Manifest maps `None -> 0`,
/// valid `[0, 1, 2]`, and rejects explicit `null`.
pub(crate) const UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "unblocked_attacker_event_version",
    "state.unblocked_attacker_event_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// `GameConfig.token_attack_history_version`: absent -> `None`; explicit `null`
/// rejected; only `1`. Not validated in `record_state_provenance.py`.
pub(crate) const TOKEN_ATTACK_HISTORY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "token_attack_history_version",
    "config.token_attack_history_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

// ---------------------------------------------------------------------------
// Typed dialect enums
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum CommanderDamageIdentityMode {
    LegacyOracleId,
    V2Designation,
}

impl CommanderDamageIdentityMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyOracleId),
            MarkerPresence::Version(2) => Ok(Self::V2Designation),
            MarkerPresence::Version(_) => {
                Err(unsupported(COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyOracleId => None,
            Self::V2Designation => Some(2),
        }
    }

    /// Effective `manifest.format.commander_damage_identity_version` value
    /// (`None -> 1`, `2 -> 2`).
    pub(crate) const fn manifest_version(self) -> u64 {
        match self {
            Self::LegacyOracleId => 1,
            Self::V2Designation => 2,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum NinjutsuRevealMode {
    LegacyUnscoped,
    V1PerActivation,
}

impl NinjutsuRevealMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyUnscoped),
            MarkerPresence::Null => Err(malformed(NINJUTSU_REVEAL_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1PerActivation),
            MarkerPresence::Version(_) => Err(unsupported(NINJUTSU_REVEAL_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyUnscoped => None,
            Self::V1PerActivation => Some(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum QualifiedAttackFactsMode {
    LegacyNone,
    V1,
    V2,
    V3EffectiveStatsAndKeywords,
}

impl QualifiedAttackFactsMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyNone),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(3) => Ok(Self::V3EffectiveStatsAndKeywords),
            MarkerPresence::Version(_) => Err(unsupported(QUALIFIED_ATTACK_FACTS_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyNone => None,
            Self::V1 => Some(1),
            Self::V2 => Some(2),
            Self::V3EffectiveStatsAndKeywords => Some(3),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BattleCryResolutionMode {
    LegacyDeclaredSet,
    V1LiveAttackers,
}

impl BattleCryResolutionMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyDeclaredSet),
            MarkerPresence::Version(1) => Ok(Self::V1LiveAttackers),
            MarkerPresence::Version(_) => Err(unsupported(BATTLE_CRY_RESOLUTION_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyDeclaredSet => None,
            Self::V1LiveAttackers => Some(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum NinjutsuBandRetentionMode {
    LegacyClearBands,
    V1Retain,
}

impl NinjutsuBandRetentionMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyClearBands),
            MarkerPresence::Version(1) => Ok(Self::V1Retain),
            MarkerPresence::Version(_) => Err(unsupported(NINJUTSU_BAND_RETENTION_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyClearBands => None,
            Self::V1Retain => Some(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AttackingEntryPublicationMode {
    LegacyNone,
    V1SubscriberSimultaneous,
    V2Simultaneous,
}

impl AttackingEntryPublicationMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyNone),
            MarkerPresence::Version(1) => Ok(Self::V1SubscriberSimultaneous),
            MarkerPresence::Version(2) => Ok(Self::V2Simultaneous),
            MarkerPresence::Version(_) => {
                Err(unsupported(ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyNone => None,
            Self::V1SubscriberSimultaneous => Some(1),
            Self::V2Simultaneous => Some(2),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum EnlistOfferMode {
    LegacyPreFix,
    V1PostFix,
}

impl EnlistOfferMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyPreFix),
            MarkerPresence::Null => Err(malformed(ENLIST_OFFER_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1PostFix),
            MarkerPresence::Version(_) => Err(unsupported(ENLIST_OFFER_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyPreFix => None,
            Self::V1PostFix => Some(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BlockCharacteristicsMode {
    LegacyNone,
    V1Sealed,
}

impl BlockCharacteristicsMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyNone),
            MarkerPresence::Version(1) => Ok(Self::V1Sealed),
            MarkerPresence::Version(_) => Err(unsupported(BLOCK_CHARACTERISTICS_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyNone => None,
            Self::V1Sealed => Some(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum UnblockedAttackerEventMode {
    LegacyNone,
    V1CreatureOnly,
    V2CreatureAndPlayerPair,
}

impl UnblockedAttackerEventMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::LegacyNone),
            MarkerPresence::Version(1) => Ok(Self::V1CreatureOnly),
            MarkerPresence::Version(2) => Ok(Self::V2CreatureAndPlayerPair),
            MarkerPresence::Version(_) => {
                Err(unsupported(UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyNone => None,
            Self::V1CreatureOnly => Some(1),
            Self::V2CreatureAndPlayerPair => Some(2),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum TokenAttackHistoryMode {
    LegacyDisabled,
    V1TurnHistory,
}

impl TokenAttackHistoryMode {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyDisabled),
            MarkerPresence::Null => Err(malformed(TOKEN_ATTACK_HISTORY_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1TurnHistory),
            MarkerPresence::Version(_) => Err(unsupported(TOKEN_ATTACK_HISTORY_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::LegacyDisabled => None,
            Self::V1TurnHistory => Some(1),
        }
    }
}

// ---------------------------------------------------------------------------
// Aggregate dialect & participation types
// ---------------------------------------------------------------------------

/// Decoded dialect for all 10 assigned `combat` fields.
///
/// Exact incoming `MarkerPresence` values (including `Absent` vs `Null` on the
/// 7 null-accepting markers) are preserved so writers can round-trip without
/// silently rewriting wire presence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct CombatDialect {
    pub(crate) commander_damage_identity: CommanderDamageIdentityMode,
    pub(crate) ninjutsu_reveal: NinjutsuRevealMode,
    pub(crate) qualified_attack_facts: QualifiedAttackFactsMode,
    pub(crate) battle_cry_resolution: BattleCryResolutionMode,
    pub(crate) ninjutsu_band_retention: NinjutsuBandRetentionMode,
    pub(crate) attacking_entry_publication: AttackingEntryPublicationMode,
    pub(crate) enlist_offer: EnlistOfferMode,
    pub(crate) block_characteristics: BlockCharacteristicsMode,
    pub(crate) unblocked_attacker_event: UnblockedAttackerEventMode,
    pub(crate) token_attack_history: TokenAttackHistoryMode,

    pub(crate) commander_damage_identity_presence: MarkerPresence,
    pub(crate) ninjutsu_reveal_presence: MarkerPresence,
    pub(crate) qualified_attack_facts_presence: MarkerPresence,
    pub(crate) battle_cry_resolution_presence: MarkerPresence,
    pub(crate) ninjutsu_band_retention_presence: MarkerPresence,
    pub(crate) attacking_entry_publication_presence: MarkerPresence,
    pub(crate) enlist_offer_presence: MarkerPresence,
    pub(crate) block_characteristics_presence: MarkerPresence,
    pub(crate) unblocked_attacker_event_presence: MarkerPresence,
    pub(crate) token_attack_history_presence: MarkerPresence,
}

/// Returns `true` when Ninjutsu/attacking-entry resolution unconditionally uses
/// the simultaneous battlefield move path (`publication == 2 && retention == 1`),
/// matching `combat_entry_activations.py:454-458`.
///
/// Note: when an attacking-entry copy subscriber is active, `publication == 1`
/// also takes the simultaneous path; callers with subscriber context should
/// check `dialect.attacking_entry_publication != AttackingEntryPublicationMode::LegacyNone`.
pub(crate) const fn uses_simultaneous_attacking_entry(dialect: CombatDialect) -> bool {
    matches!(
        (
            dialect.attacking_entry_publication,
            dialect.ninjutsu_band_retention,
        ),
        (
            AttackingEntryPublicationMode::V2Simultaneous,
            NinjutsuBandRetentionMode::V1Retain,
        )
    )
}

/// One physical/logical participant incarnation in an attack band or block pair.
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) struct ParticipantIncarnation {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
}

/// Closed CR 702.22c attack band matching `quorune/banding_model.py:AttackBand`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedBand {
    pub(crate) members: Vec<ParticipantIncarnation>,
}

/// Validated combat-participation snapshot read from `state.combat` (when
/// present and non-null) and turn-level extra-combat counter.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CombatParticipation {
    pub(crate) damage_sequence_id: Option<String>,
    pub(crate) defending_players: Vec<String>,
    pub(crate) bands: Vec<VerifiedBand>,
    pub(crate) attackers_declared: bool,
    pub(crate) blockers_declared: bool,
    pub(crate) attackers: BTreeMap<String, String>,
    pub(crate) blockers: BTreeMap<String, Vec<String>>,
    pub(crate) detached_blocker_ids: Option<Vec<String>>,
}

/// Complete validated read payload for the `combat` admission module.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CombatAdmissionInput {
    pub(crate) dialect: CombatDialect,
    pub(crate) combat: Option<CombatParticipation>,
    pub(crate) extra_combat_phases: u64,
}

/// Event kind for a single per-pair block transition binding check.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum BlockPairEventKind {
    CreatureBlocks,
    CreatureBecomesBlockedBy,
}

impl BlockPairEventKind {
    pub(crate) fn parse(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "creature.blocks" => Ok(Self::CreatureBlocks),
            "creature.becomes_blocked_by" => Ok(Self::CreatureBecomesBlockedBy),
            _ => Err(malformed(path)),
        }
    }
}

/// One sealed attacker/blocker assignment pair in a `BlockTransitionEvent`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct BlockAssignmentPair {
    pub(crate) attacker_object_id: String,
    pub(crate) blocker_object_id: String,
}

/// Immutable sealed public creature characteristics for one blocking counterpart
/// (`quorune/block_characteristic_model.py:validate_block_characteristics`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SealedBlockCharacteristics {
    pub(crate) schema_version: u64,
    pub(crate) object_id: String,
    pub(crate) reference: String,
    pub(crate) logical_object_id: String,
    pub(crate) owner: String,
    pub(crate) controller: String,
    pub(crate) power: Option<i64>,
    pub(crate) toughness: Option<i64>,
    pub(crate) types: Vec<String>,
    pub(crate) subtypes: Vec<String>,
    pub(crate) supertypes: Vec<String>,
    pub(crate) colors: Vec<String>,
    pub(crate) keywords: Vec<String>,
}

/// Sealed participant record associating public reference with physical/logical identity.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct BlockParticipant {
    pub(crate) reference: String,
    pub(crate) incarnation: ParticipantIncarnation,
}

// ---------------------------------------------------------------------------
// Entrypoint
// ---------------------------------------------------------------------------

/// Strictly decode all 10 `combat` markers, verify `manifest.format` parity
/// (excluding the 2 unvalidated markers `qualified_attack_facts_version` and
/// `token_attack_history_version`), and validate `state.combat` participation
/// and `state.extra_combat_phases` without using `serde_json::Value`.
pub(crate) fn read_combat(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CombatAdmissionInput> {
    let dialect = read_combat_dialect(verified, config_raw, manifest_format)?;
    let combat = read_combat_participation(verified)?;
    let extra_combat_phases = read_extra_combat_phases(verified)?;
    Ok(CombatAdmissionInput {
        dialect,
        combat,
        extra_combat_phases,
    })
}

fn read_combat_dialect(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CombatDialect> {
    let commander_damage_identity_presence =
        read_checkpoint_marker(verified, COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC)?;
    let ninjutsu_reveal_presence =
        read_checkpoint_marker(verified, NINJUTSU_REVEAL_VERSION_SPEC)?;
    let qualified_attack_facts_presence =
        read_checkpoint_marker(verified, QUALIFIED_ATTACK_FACTS_VERSION_SPEC)?;
    let battle_cry_resolution_presence =
        read_checkpoint_marker(verified, BATTLE_CRY_RESOLUTION_VERSION_SPEC)?;
    let ninjutsu_band_retention_presence =
        read_checkpoint_marker(verified, NINJUTSU_BAND_RETENTION_VERSION_SPEC)?;
    let attacking_entry_publication_presence =
        read_checkpoint_marker(verified, ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC)?;
    let enlist_offer_presence = read_checkpoint_marker(verified, ENLIST_OFFER_VERSION_SPEC)?;
    let block_characteristics_presence =
        read_checkpoint_marker(verified, BLOCK_CHARACTERISTICS_VERSION_SPEC)?;
    let unblocked_attacker_event_presence =
        read_checkpoint_marker(verified, UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC)?;
    let token_attack_history_presence =
        read_map_marker(config_raw, TOKEN_ATTACK_HISTORY_VERSION_SPEC)?;

    // Provenance parity checks matching `quorune/record_state_provenance.py`.
    // `qualified_attack_facts_version` and `token_attack_history_version` are
    // intentionally omitted because `record_state_provenance.py` does not
    // validate them. All 8 validated markers reject explicit `null` in
    // `manifest.format`.
    validate_manifest_marker_parity(
        manifest_format,
        COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC.wire_name,
        COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC.path,
        commander_damage_identity_presence,
        false,
        Some(1),
        &[1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        NINJUTSU_REVEAL_VERSION_SPEC.wire_name,
        NINJUTSU_REVEAL_VERSION_SPEC.path,
        ninjutsu_reveal_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        BATTLE_CRY_RESOLUTION_VERSION_SPEC.wire_name,
        BATTLE_CRY_RESOLUTION_VERSION_SPEC.path,
        battle_cry_resolution_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        NINJUTSU_BAND_RETENTION_VERSION_SPEC.wire_name,
        NINJUTSU_BAND_RETENTION_VERSION_SPEC.path,
        ninjutsu_band_retention_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC.wire_name,
        ATTACKING_ENTRY_PUBLICATION_VERSION_SPEC.path,
        attacking_entry_publication_presence,
        false,
        None,
        &[1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        ENLIST_OFFER_VERSION_SPEC.wire_name,
        ENLIST_OFFER_VERSION_SPEC.path,
        enlist_offer_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        BLOCK_CHARACTERISTICS_VERSION_SPEC.wire_name,
        BLOCK_CHARACTERISTICS_VERSION_SPEC.path,
        block_characteristics_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC.wire_name,
        UNBLOCKED_ATTACKER_EVENT_VERSION_SPEC.path,
        unblocked_attacker_event_presence,
        false,
        Some(0),
        &[0, 1, 2],
    )?;

    Ok(CombatDialect {
        commander_damage_identity: CommanderDamageIdentityMode::from_presence(
            commander_damage_identity_presence,
        )?,
        ninjutsu_reveal: NinjutsuRevealMode::from_presence(ninjutsu_reveal_presence)?,
        qualified_attack_facts: QualifiedAttackFactsMode::from_presence(
            qualified_attack_facts_presence,
        )?,
        battle_cry_resolution: BattleCryResolutionMode::from_presence(
            battle_cry_resolution_presence,
        )?,
        ninjutsu_band_retention: NinjutsuBandRetentionMode::from_presence(
            ninjutsu_band_retention_presence,
        )?,
        attacking_entry_publication: AttackingEntryPublicationMode::from_presence(
            attacking_entry_publication_presence,
        )?,
        enlist_offer: EnlistOfferMode::from_presence(enlist_offer_presence)?,
        block_characteristics: BlockCharacteristicsMode::from_presence(
            block_characteristics_presence,
        )?,
        unblocked_attacker_event: UnblockedAttackerEventMode::from_presence(
            unblocked_attacker_event_presence,
        )?,
        token_attack_history: TokenAttackHistoryMode::from_presence(
            token_attack_history_presence,
        )?,
        commander_damage_identity_presence,
        ninjutsu_reveal_presence,
        qualified_attack_facts_presence,
        battle_cry_resolution_presence,
        ninjutsu_band_retention_presence,
        attacking_entry_publication_presence,
        enlist_offer_presence,
        block_characteristics_presence,
        unblocked_attacker_event_presence,
        token_attack_history_presence,
    })
}

// ---------------------------------------------------------------------------
// Block pair binding verification (`rules/block_characteristics.py:49-65`)
// ---------------------------------------------------------------------------

/// Verify that `facts` is a valid sealed CR 509.3 snapshot bound to the exact
/// counterpart incarnation and selected `(attacker, blocker)` pair of the
/// transition event.
pub(crate) fn verify_block_pair_binding(
    event: BlockPairEventKind,
    source_ref: &str,
    counterpart_ref: &str,
    participants: &[BlockParticipant],
    assignments: &[BlockAssignmentPair],
    facts: &SealedBlockCharacteristics,
) -> io::Result<()> {
    const PATH: &str = "combat.block_characteristics";
    validate_sealed_block_characteristics(facts, PATH)?;

    if source_ref.is_empty() || counterpart_ref.is_empty() {
        return Err(malformed(PATH));
    }
    if counterpart_ref != facts.reference {
        return Err(malformed(PATH));
    }

    let source = participants
        .iter()
        .find(|p| p.reference == source_ref)
        .ok_or_else(|| malformed(PATH))?;
    let counterpart = participants
        .iter()
        .find(|p| p.reference == counterpart_ref)
        .ok_or_else(|| malformed(PATH))?;

    if counterpart.incarnation.object_id != facts.object_id
        || counterpart.incarnation.logical_object_id != facts.logical_object_id
    {
        return Err(malformed(PATH));
    }

    let (attacker_id, blocker_id) = match event {
        BlockPairEventKind::CreatureBlocks => (
            counterpart.incarnation.object_id.as_str(),
            source.incarnation.object_id.as_str(),
        ),
        BlockPairEventKind::CreatureBecomesBlockedBy => (
            source.incarnation.object_id.as_str(),
            counterpart.incarnation.object_id.as_str(),
        ),
    };

    if !assignments
        .iter()
        .any(|a| a.attacker_object_id == attacker_id && a.blocker_object_id == blocker_id)
    {
        return Err(malformed(PATH));
    }
    Ok(())
}

/// Validate closed schema and canonical public vocabularies matching
/// `quorune/block_characteristic_model.py:validate_block_characteristics`.
pub(crate) fn validate_sealed_block_characteristics(
    facts: &SealedBlockCharacteristics,
    path: &str,
) -> io::Result<()> {
    if facts.schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }
    for (field, value) in [
        ("object_id", facts.object_id.as_str()),
        ("reference", facts.reference.as_str()),
        ("logical_object_id", facts.logical_object_id.as_str()),
        ("owner", facts.owner.as_str()),
        ("controller", facts.controller.as_str()),
    ] {
        if value.is_empty() {
            return Err(malformed(&format!("{path}.{field}")));
        }
    }

    for (field, values) in [
        ("types", facts.types.as_slice()),
        ("subtypes", facts.subtypes.as_slice()),
        ("supertypes", facts.supertypes.as_slice()),
        ("keywords", facts.keywords.as_slice()),
    ] {
        let mut seen = BTreeSet::new();
        for term in values {
            if term.is_empty() || term.to_lowercase() != *term || !seen.insert(term.as_str()) {
                return Err(malformed(&format!("{path}.{field}")));
            }
        }
    }

    let mut seen_colors = BTreeSet::new();
    for color in &facts.colors {
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G")
            || !seen_colors.insert(color.as_str())
        {
            return Err(malformed(&format!("{path}.colors")));
        }
    }

    if !facts.types.iter().any(|t| t == "creature") {
        return Err(malformed(&format!("{path}.types")));
    }
    Ok(())
}

/// Parse a sealed block-characteristics object with strict closed key checking.
pub(crate) fn parse_sealed_block_characteristics(
    raw: &RawValue,
    path: &str,
) -> io::Result<SealedBlockCharacteristics> {
    const CLOSED_KEYS: &[&str] = &[
        "colors",
        "controller",
        "keywords",
        "logical_object_id",
        "object_id",
        "owner",
        "power",
        "reference",
        "schema_version",
        "subtypes",
        "supertypes",
        "toughness",
        "types",
    ];
    let map = read_unique_raw_map(raw, path)?;
    require_exact_keys(&map, CLOSED_KEYS, path)?;

    let schema_version = parse_exact_u64(
        map["schema_version"].as_ref(),
        &format!("{path}.schema_version"),
    )?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }

    let facts = SealedBlockCharacteristics {
        schema_version,
        object_id: parse_exact_string(map["object_id"].as_ref(), &format!("{path}.object_id"))?,
        reference: parse_exact_string(map["reference"].as_ref(), &format!("{path}.reference"))?,
        logical_object_id: parse_exact_string(
            map["logical_object_id"].as_ref(),
            &format!("{path}.logical_object_id"),
        )?,
        owner: parse_exact_string(map["owner"].as_ref(), &format!("{path}.owner"))?,
        controller: parse_exact_string(map["controller"].as_ref(), &format!("{path}.controller"))?,
        power: parse_optional_i64(map["power"].as_ref(), &format!("{path}.power"))?,
        toughness: parse_optional_i64(map["toughness"].as_ref(), &format!("{path}.toughness"))?,
        types: parse_string_array(map["types"].as_ref(), &format!("{path}.types"))?,
        subtypes: parse_string_array(map["subtypes"].as_ref(), &format!("{path}.subtypes"))?,
        supertypes: parse_string_array(map["supertypes"].as_ref(), &format!("{path}.supertypes"))?,
        colors: parse_string_array(map["colors"].as_ref(), &format!("{path}.colors"))?,
        keywords: parse_string_array(map["keywords"].as_ref(), &format!("{path}.keywords"))?,
    };
    validate_sealed_block_characteristics(&facts, path)?;
    Ok(facts)
}

// ---------------------------------------------------------------------------
// `state.combat` & `state.extra_combat_phases` parsing
// ---------------------------------------------------------------------------

fn read_combat_participation(
    verified: &VerifiedCheckpoint,
) -> io::Result<Option<CombatParticipation>> {
    let Some(combat_raw) = verified.state_member("combat") else {
        return Ok(None);
    };
    if is_json_null(combat_raw) {
        return Ok(None);
    }
    let map = read_unique_raw_map(combat_raw, "state.combat")?;

    let damage_sequence_id = match map.get("damage_sequence_id").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_nonempty_string(
            raw,
            "state.combat.damage_sequence_id",
        )?),
    };

    let defending_players = match map.get("defending_players").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_string_array(raw, "state.combat.defending_players")?,
    };

    let bands = match map.get("attack_bands").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_attack_bands(raw, "state.combat.attack_bands")?,
    };

    let attackers_declared = match map.get("attackers_declared").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.attackers_declared")?,
    };

    let blockers_declared = match map.get("blockers_declared").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.blockers_declared")?,
    };

    let attackers = match map.get("attackers").map(Box::as_ref) {
        None => BTreeMap::new(),
        Some(raw) => parse_string_map(raw, "state.combat.attackers")?,
    };

    let blockers = match map.get("blockers").map(Box::as_ref) {
        None => BTreeMap::new(),
        Some(raw) => parse_string_vec_map(raw, "state.combat.blockers")?,
    };

    // Per `CombatState.from_dict` (`quorune/model.py:661-662`), explicit `null`
    // for `detached_blocker_ids` is rejected; absence retains historical `None`.
    let detached_blocker_ids = match map.get("detached_blocker_ids").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => {
            return Err(malformed("state.combat.detached_blocker_ids"));
        }
        Some(raw) => Some(parse_string_array(
            raw,
            "state.combat.detached_blocker_ids",
        )?),
    };

    Ok(Some(CombatParticipation {
        damage_sequence_id,
        defending_players,
        bands,
        attackers_declared,
        blockers_declared,
        attackers,
        blockers,
        detached_blocker_ids,
    }))
}

fn read_extra_combat_phases(verified: &VerifiedCheckpoint) -> io::Result<u64> {
    let Some(raw) = verified.state_member("extra_combat_phases") else {
        return Ok(0);
    };
    if is_json_null(raw) {
        return Err(malformed("state.extra_combat_phases"));
    }
    parse_exact_u64(raw, "state.extra_combat_phases")
}

/// Strictly parse `state.combat.attack_bands` matching
/// `quorune/banding_model.py:AttackBand.from_dict` and `normalize_attack_bands`.
fn parse_attack_bands(raw: &RawValue, path: &str) -> io::Result<Vec<VerifiedBand>> {
    let items = read_raw_array(raw, path)?;
    let mut bands = Vec::with_capacity(items.len());
    let mut global_members = BTreeSet::new();

    for (idx, item) in items.iter().enumerate() {
        let band_path = format!("{path}[{idx}]");
        let band_map = read_unique_raw_map(item.as_ref(), &band_path)?;
        require_exact_keys(&band_map, &["members"], &band_path)?;

        let members_path = format!("{band_path}.members");
        let member_items = read_raw_array(band_map["members"].as_ref(), &members_path)?;
        if member_items.is_empty() {
            return Err(malformed(&members_path));
        }

        let mut members = Vec::with_capacity(member_items.len());
        let mut band_object_ids = BTreeSet::new();
        for (m_idx, member_raw) in member_items.iter().enumerate() {
            let member_path = format!("{members_path}[{m_idx}]");
            let member_map = read_unique_raw_map(member_raw.as_ref(), &member_path)?;
            require_exact_keys(&member_map, &["logical_object_id", "object_id"], &member_path)?;

            let object_id = parse_nonempty_string(
                member_map["object_id"].as_ref(),
                &format!("{member_path}.object_id"),
            )?;
            let logical_object_id = parse_nonempty_string(
                member_map["logical_object_id"].as_ref(),
                &format!("{member_path}.logical_object_id"),
            )?;
            if !band_object_ids.insert(object_id.clone())
                || !global_members.insert(object_id.clone())
            {
                return Err(malformed(&member_path));
            }
            members.push(ParticipantIncarnation {
                object_id,
                logical_object_id,
            });
        }

        members.sort();
        bands.push(VerifiedBand { members });
    }

    bands.sort_by(|a, b| a.members.cmp(&b.members));
    Ok(bands)
}

// ---------------------------------------------------------------------------
// Strict raw JSON helpers (zero `serde_json::Value`)
// ---------------------------------------------------------------------------

fn require_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() || !expected.iter().all(|key| map.contains_key(*key)) {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}

fn parse_nonempty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

fn parse_optional_i64(raw: &RawValue, path: &str) -> io::Result<Option<i64>> {
    if is_json_null(raw) {
        return Ok(None);
    }
    parse_exact_i64(raw, path).map(Some)
}

fn parse_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_exact_string(item.as_ref(), &format!("{path}[{idx}]"))?);
    }
    Ok(out)
}

fn parse_string_map(raw: &RawValue, path: &str) -> io::Result<BTreeMap<String, String>> {
    let map = read_unique_raw_map(raw, path)?;
    let mut out = BTreeMap::new();
    for (key, value_raw) in map {
        let value = parse_exact_string(value_raw.as_ref(), &format!("{path}.{key}"))?;
        out.insert(key, value);
    }
    Ok(out)
}

fn parse_string_vec_map(raw: &RawValue, path: &str) -> io::Result<BTreeMap<String, Vec<String>>> {
    let map = read_unique_raw_map(raw, path)?;
    let mut out = BTreeMap::new();
    for (key, value_raw) in map {
        let values = parse_string_array(value_raw.as_ref(), &format!("{path}.{key}"))?;
        out.insert(key, values);
    }
    Ok(out)
}
