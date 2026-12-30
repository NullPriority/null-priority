//! Strict saved-game v3 reader for the 11 assigned `mana` fields:
//! - 10 `GameState.*_version` markers
//! - `GameConfig.strict_mana`
//!
//! Plus lossless admission decoding for `players.<seat>.stats.mana_provenance_v1`,
//! `players.<seat>.stats.reversible_mana_activations`, and stack-entry
//! `mana_spent_counts`.
//!
//! Rules derive from `marker-codec-summary.json` and the committed Python
//! producer/consumer audit (`prep/mana/mana-read.md`, commit `603d938d3`).

use std::collections::BTreeMap;
use std::io;

use _quorune_rules_native::game::{
    artifacts::ManaSpendRestriction,
    state::{ManaPool, legacy_stack::HistoricalObjectOccurrence},
};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_string,
    parse_exact_u64, read_checkpoint_marker, read_checkpoint_object, read_unique_raw_map,
    validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

const MANA_SYMBOLS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const MANA_LOT_KEYS: &[&str] = &[
    "bundle",
    "producer_identity",
    "restriction",
    "retention",
    "snow",
    "source_ref",
    "treasure",
];

const MANA_UNDO_KEYS: &[&str] = &[
    "ability_id",
    "bundle",
    "phase",
    "previous_activation",
    "priority_epoch",
    "produced_restriction",
    "produced_snow",
    "produced_treasure",
    "source_logical_object_id",
    "source_object_id",
    "source_ref",
    "spent_allocation",
    "spent_lots",
    "step",
    "turn_sequence",
];

const SPELL_MANA_COUNTS_KEYS: &[&str] = &[
    "amounts",
    "logical_object_id",
    "object_id",
    "schema_version",
];

// ---------------------------------------------------------------------------
// Marker specs (exact `marker-codec-summary.json` + provenance rules)
// ---------------------------------------------------------------------------

/// `GameState.spell_mana_counts_version`: absent/`null` -> `None`; only `1`.
/// Not checked in `record_state_provenance.py`.
pub(crate) const SPELL_MANA_COUNTS_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "spell_mana_counts_version",
    "state.spell_mana_counts_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.treasure_mana_origin_version`: absent/`null` -> `None` in model;
/// only `1`. Manifest `format` rejects explicit `null` in provenance.
pub(crate) const TREASURE_MANA_ORIGIN_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "treasure_mana_origin_version",
    "state.treasure_mana_origin_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// `GameState.mana_origin_version`: absent -> `None`; explicit `null` rejected;
/// only `1`.
pub(crate) const MANA_ORIGIN_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mana_origin_version",
    "state.mana_origin_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.mana_source_counter_payment_version`: absent -> `None`; explicit
/// `null` rejected; only `1`.
pub(crate) const MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mana_source_counter_payment_version",
    "state.mana_source_counter_payment_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.mana_cost_order_version`: absent -> `None`; explicit `null`
/// rejected; only `1`.
pub(crate) const MANA_COST_ORDER_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mana_cost_order_version",
    "state.mana_cost_order_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.mana_auto_payment_preference_version`: absent -> `None`; explicit
/// `null` rejected; historical `1`/`2` and current `3` accepted.
pub(crate) const MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mana_auto_payment_preference_version",
    "state.mana_auto_payment_preference_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2, 3],
);

/// `GameState.mana_undo_version`: absent/`null` preserved for legacy v1;
/// only `2` accepted on strict admission.
///
/// Note: `marker-codec-summary.json` reports `ints=[1,2,3,4,5,6]` and weird
/// values accepted solely because Python `model.py:1607` has no validator.
/// Strict admission accepts only `2` and rejects `1` and `3+` as `Unsupported`.
/// Not checked in `record_state_provenance.py`.
pub(crate) const MANA_UNDO_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "mana_undo_version",
    "state.mana_undo_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[2],
);

/// `GameState.printed_mana_cost_version`: absent -> `None`; explicit `null`
/// rejected; historical `1`/`2`/`3` and current `4` accepted.
pub(crate) const PRINTED_MANA_COST_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "printed_mana_cost_version",
    "state.printed_mana_cost_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1, 2, 3, 4],
);

/// `GameState.land_mana_tap_event_version`: absent -> `None`; explicit `null`
/// rejected; only `1`.
pub(crate) const LAND_MANA_TAP_EVENT_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "land_mana_tap_event_version",
    "state.land_mana_tap_event_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// `GameState.life_payment_log_version`: absent/`null` -> `None` in model
/// (`model.py:1299` emits `null` unconditionally); only `1`. Manifest `format`
/// rejects explicit `null` in provenance.
pub(crate) const LIFE_PAYMENT_LOG_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "life_payment_log_version",
    "state.life_payment_log_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

// ---------------------------------------------------------------------------
// Typed dialect & admission inputs
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum PrintedManaCostVersion {
    Absent,
    V1,
    V2Snow,
    V3StrictX,
    V4Phyrexian,
}

impl PrintedManaCostVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(PRINTED_MANA_COST_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(2) => Ok(Self::V2Snow),
            MarkerPresence::Version(3) => Ok(Self::V3StrictX),
            MarkerPresence::Version(4) => Ok(Self::V4Phyrexian),
            MarkerPresence::Version(_) => Err(unsupported(PRINTED_MANA_COST_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1 => Some(1),
            Self::V2Snow => Some(2),
            Self::V3StrictX => Some(3),
            Self::V4Phyrexian => Some(4),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ManaAutoPaymentPreferenceVersion {
    Absent,
    V1PreferLowLife,
    V2PreferLowLife,
    V3Unified,
}

impl ManaAutoPaymentPreferenceVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Err(malformed(MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1PreferLowLife),
            MarkerPresence::Version(2) => Ok(Self::V2PreferLowLife),
            MarkerPresence::Version(3) => Ok(Self::V3Unified),
            MarkerPresence::Version(_) => {
                Err(unsupported(MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V1PreferLowLife => Some(1),
            Self::V2PreferLowLife => Some(2),
            Self::V3Unified => Some(3),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ManaUndoVersion {
    Absent,
    V2,
}

impl ManaUndoVersion {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(Self::Absent),
            MarkerPresence::Version(2) => Ok(Self::V2),
            MarkerPresence::Version(_) => Err(unsupported(MANA_UNDO_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn version_number(self) -> Option<u64> {
        match self {
            Self::Absent => None,
            Self::V2 => Some(2),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum FlagVersion {
    Absent,
    V1,
}

impl FlagVersion {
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
}

/// Decoded dialect for all 11 assigned `mana` fields.
///
/// Exact incoming `MarkerPresence` values (including `Absent` vs `Null` on the
/// 4 null-allowed markers) are retained so writers can round-trip without
/// silently rewriting wire presence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ManaDialectVersions {
    pub(crate) spell_mana_counts: FlagVersion,
    pub(crate) treasure_mana_origin: FlagVersion,
    pub(crate) mana_origin: FlagVersion,
    pub(crate) mana_source_counter_payment: FlagVersion,
    pub(crate) mana_cost_order: FlagVersion,
    pub(crate) mana_auto_payment_preference: ManaAutoPaymentPreferenceVersion,
    pub(crate) mana_undo: ManaUndoVersion,
    pub(crate) printed_mana_cost: PrintedManaCostVersion,
    pub(crate) land_mana_tap_event: FlagVersion,
    pub(crate) life_payment_log: FlagVersion,
    pub(crate) strict_mana: bool,

    pub(crate) spell_mana_counts_presence: MarkerPresence,
    pub(crate) treasure_mana_origin_presence: MarkerPresence,
    pub(crate) mana_undo_presence: MarkerPresence,
    pub(crate) life_payment_log_presence: MarkerPresence,
}

impl ManaDialectVersions {
    pub(crate) const fn mana_origin_presence(self) -> MarkerPresence {
        match self.mana_origin {
            FlagVersion::Absent => MarkerPresence::Absent,
            FlagVersion::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn mana_source_counter_payment_presence(self) -> MarkerPresence {
        match self.mana_source_counter_payment {
            FlagVersion::Absent => MarkerPresence::Absent,
            FlagVersion::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn mana_cost_order_presence(self) -> MarkerPresence {
        match self.mana_cost_order {
            FlagVersion::Absent => MarkerPresence::Absent,
            FlagVersion::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn mana_auto_payment_preference_presence(self) -> MarkerPresence {
        match self.mana_auto_payment_preference.version_number() {
            None => MarkerPresence::Absent,
            Some(v) => MarkerPresence::Version(v),
        }
    }

    pub(crate) const fn printed_mana_cost_presence(self) -> MarkerPresence {
        match self.printed_mana_cost.version_number() {
            None => MarkerPresence::Absent,
            Some(v) => MarkerPresence::Version(v),
        }
    }

    pub(crate) const fn land_mana_tap_event_presence(self) -> MarkerPresence {
        match self.land_mana_tap_event {
            FlagVersion::Absent => MarkerPresence::Absent,
            FlagVersion::V1 => MarkerPresence::Version(1),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ManaRetention {
    EndOfCombat,
    EndOfTurn,
    Indefinite,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ManaLotInput {
    pub(crate) bundle: ManaPool,
    pub(crate) snow: bool,
    pub(crate) treasure: bool,
    pub(crate) restriction: Option<ManaSpendRestriction>,
    pub(crate) retention: Option<ManaRetention>,
    pub(crate) source_ref: Option<String>,
    pub(crate) producer_identity: Option<HistoricalObjectOccurrence>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ManaUndoReceiptInput {
    pub(crate) ability_id: String,
    pub(crate) bundle: ManaPool,
    pub(crate) phase: String,
    pub(crate) step: String,
    pub(crate) turn_sequence: u64,
    pub(crate) priority_epoch: u64,
    pub(crate) source_object_id: String,
    pub(crate) source_logical_object_id: String,
    pub(crate) source_ref: String,
    pub(crate) previous_activation: Option<(String, u64)>,
    // v2 receipt fields (optional on v1/legacy receipts)
    pub(crate) spent_allocation: Option<ManaPool>,
    pub(crate) spent_lots: Vec<ManaLotInput>,
    pub(crate) produced_snow: Option<bool>,
    pub(crate) produced_treasure: Option<bool>,
    pub(crate) produced_restriction: Option<ManaSpendRestriction>,
}

impl ManaUndoReceiptInput {
    pub(crate) fn source_occurrence(&self) -> io::Result<HistoricalObjectOccurrence> {
        parse_logical_occurrence(
            &self.source_object_id,
            &self.source_logical_object_id,
            "stats.reversible_mana_activations.source_logical_object_id",
        )
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SpellManaSpentCountsInput {
    pub(crate) source: HistoricalObjectOccurrence,
    pub(crate) amounts: ManaPool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ManaAdmissionInput {
    pub(crate) dialect: ManaDialectVersions,
    pub(crate) seat_lots: BTreeMap<String, Vec<ManaLotInput>>,
    pub(crate) seat_undo_stack: BTreeMap<String, Vec<ManaUndoReceiptInput>>,
    pub(crate) stack_spell_mana_counts: Vec<SpellManaSpentCountsInput>,
}

// ---------------------------------------------------------------------------
// Entrypoint
// ---------------------------------------------------------------------------

pub(crate) fn read_mana(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<ManaAdmissionInput> {
    let dialect = read_mana_dialect(verified, config_raw, manifest_format)?;
    let (seat_lots, seat_undo_stack) = read_player_mana_stats(verified)?;
    for (seat, receipts) in &seat_undo_stack {
        for (idx, receipt) in receipts.iter().enumerate() {
            let path = format!("players.{seat}.stats.reversible_mana_activations[{idx}]");
            if !matches!(dialect.mana_undo, ManaUndoVersion::V2)
                && (receipt.spent_allocation.is_some()
                    || !receipt.spent_lots.is_empty()
                    || receipt.produced_snow.is_some()
                    || receipt.produced_treasure.is_some()
                    || receipt.produced_restriction.is_some())
            {
                return Err(malformed(&path));
            }
            if matches!(dialect.mana_origin, FlagVersion::V1)
                && receipt
                    .spent_allocation
                    .is_some_and(|alloc| alloc.iter().any(|&n| n > 0))
                && receipt.spent_lots.is_empty()
            {
                return Err(malformed(&format!("{path}.spent_lots")));
            }
        }
    }
    let stack_spell_mana_counts = read_stack_spell_mana_counts(verified)?;
    Ok(ManaAdmissionInput {
        dialect,
        seat_lots,
        seat_undo_stack,
        stack_spell_mana_counts,
    })
}

fn read_mana_dialect(
    verified: &VerifiedCheckpoint,
    config_raw: &BTreeMap<String, Box<RawValue>>,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<ManaDialectVersions> {
    let spell_mana_counts_presence =
        read_checkpoint_marker(verified, SPELL_MANA_COUNTS_VERSION_SPEC)?;
    let treasure_mana_origin_presence =
        read_checkpoint_marker(verified, TREASURE_MANA_ORIGIN_VERSION_SPEC)?;
    let mana_origin_presence = read_checkpoint_marker(verified, MANA_ORIGIN_VERSION_SPEC)?;
    let mana_source_counter_payment_presence =
        read_checkpoint_marker(verified, MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC)?;
    let mana_cost_order_presence = read_checkpoint_marker(verified, MANA_COST_ORDER_VERSION_SPEC)?;
    let mana_auto_payment_preference_presence =
        read_checkpoint_marker(verified, MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC)?;
    let mana_undo_presence = read_checkpoint_marker(verified, MANA_UNDO_VERSION_SPEC)?;
    let printed_mana_cost_presence =
        read_checkpoint_marker(verified, PRINTED_MANA_COST_VERSION_SPEC)?;
    let land_mana_tap_event_presence =
        read_checkpoint_marker(verified, LAND_MANA_TAP_EVENT_VERSION_SPEC)?;
    let life_payment_log_presence =
        read_checkpoint_marker(verified, LIFE_PAYMENT_LOG_VERSION_SPEC)?;

    // Provenance parity checks (spell_mana_counts_version and mana_undo_version
    // are intentionally omitted because `record_state_provenance.py` does not
    // check them). Note that `treasure_mana_origin_version` and
    // `life_payment_log_version` reject explicit `null` in `manifest.format`.
    for (spec, presence) in [
        (
            TREASURE_MANA_ORIGIN_VERSION_SPEC,
            treasure_mana_origin_presence,
        ),
        (MANA_ORIGIN_VERSION_SPEC, mana_origin_presence),
        (
            MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC,
            mana_source_counter_payment_presence,
        ),
        (MANA_COST_ORDER_VERSION_SPEC, mana_cost_order_presence),
        (
            MANA_AUTO_PAYMENT_PREFERENCE_VERSION_SPEC,
            mana_auto_payment_preference_presence,
        ),
        (PRINTED_MANA_COST_VERSION_SPEC, printed_mana_cost_presence),
        (
            LAND_MANA_TAP_EVENT_VERSION_SPEC,
            land_mana_tap_event_presence,
        ),
        (LIFE_PAYMENT_LOG_VERSION_SPEC, life_payment_log_presence),
    ] {
        validate_manifest_marker_parity(
            manifest_format,
            spec.wire_name,
            spec.path,
            presence,
            false,
            None,
            spec.supported,
        )?;
    }

    let strict_mana_raw = config_raw
        .get("strict_mana")
        .map(Box::as_ref)
        .ok_or_else(|| malformed("config.strict_mana"))?;
    let strict_mana = parse_exact_bool(strict_mana_raw, "config.strict_mana")?;
    if !strict_mana {
        return Err(unsupported("config.strict_mana"));
    }

    Ok(ManaDialectVersions {
        spell_mana_counts: FlagVersion::from_presence(
            spell_mana_counts_presence,
            SPELL_MANA_COUNTS_VERSION_SPEC,
        )?,
        treasure_mana_origin: FlagVersion::from_presence(
            treasure_mana_origin_presence,
            TREASURE_MANA_ORIGIN_VERSION_SPEC,
        )?,
        mana_origin: FlagVersion::from_presence(mana_origin_presence, MANA_ORIGIN_VERSION_SPEC)?,
        mana_source_counter_payment: FlagVersion::from_presence(
            mana_source_counter_payment_presence,
            MANA_SOURCE_COUNTER_PAYMENT_VERSION_SPEC,
        )?,
        mana_cost_order: FlagVersion::from_presence(
            mana_cost_order_presence,
            MANA_COST_ORDER_VERSION_SPEC,
        )?,
        mana_auto_payment_preference: ManaAutoPaymentPreferenceVersion::from_presence(
            mana_auto_payment_preference_presence,
        )?,
        mana_undo: ManaUndoVersion::from_presence(mana_undo_presence)?,
        printed_mana_cost: PrintedManaCostVersion::from_presence(printed_mana_cost_presence)?,
        land_mana_tap_event: FlagVersion::from_presence(
            land_mana_tap_event_presence,
            LAND_MANA_TAP_EVENT_VERSION_SPEC,
        )?,
        life_payment_log: FlagVersion::from_presence(
            life_payment_log_presence,
            LIFE_PAYMENT_LOG_VERSION_SPEC,
        )?,
        strict_mana,
        spell_mana_counts_presence,
        treasure_mana_origin_presence,
        mana_undo_presence,
        life_payment_log_presence,
    })
}

// ---------------------------------------------------------------------------
// Player mana stats (`mana_provenance_v1`, `reversible_mana_activations`)
// ---------------------------------------------------------------------------

type SeatManaStats = (
    BTreeMap<String, Vec<ManaLotInput>>,
    BTreeMap<String, Vec<ManaUndoReceiptInput>>,
);

fn read_player_mana_stats(verified: &VerifiedCheckpoint) -> io::Result<SeatManaStats> {
    let players = read_checkpoint_object(verified, "players")?;
    let mut seat_lots = BTreeMap::new();
    let mut seat_undo_stack = BTreeMap::new();

    for (seat, player_raw) in players {
        let player_path = format!("players.{seat}");
        let player_map = read_unique_raw_map(player_raw.as_ref(), &player_path)?;
        let Some(stats_raw) = player_map.get("stats").map(Box::as_ref) else {
            continue;
        };
        if is_json_null(stats_raw) {
            continue;
        }
        let stats_path = format!("{player_path}.stats");
        let stats_map = read_unique_raw_map(stats_raw, &stats_path)?;

        if let Some(lots_raw) = stats_map.get("mana_provenance_v1").map(Box::as_ref)
            && !is_json_null(lots_raw)
        {
            let lots_path = format!("{stats_path}.mana_provenance_v1");
            let lots = parse_mana_lot_array(lots_raw, &lots_path)?;
            if !lots.is_empty() {
                seat_lots.insert(seat.clone(), lots);
            }
        }

        if let Some(undo_raw) = stats_map
            .get("reversible_mana_activations")
            .map(Box::as_ref)
            && !is_json_null(undo_raw)
        {
            let undo_path = format!("{stats_path}.reversible_mana_activations");
            let receipts = parse_mana_undo_array(undo_raw, &undo_path)?;
            if !receipts.is_empty() {
                seat_undo_stack.insert(seat, receipts);
            }
        }
    }

    Ok((seat_lots, seat_undo_stack))
}

fn parse_mana_lot_array(raw: &RawValue, path: &str) -> io::Result<Vec<ManaLotInput>> {
    let items: Vec<Box<RawValue>> = serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let mut lots = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        lots.push(parse_mana_lot(item.as_ref(), &item_path)?);
    }
    Ok(lots)
}

fn parse_mana_lot(raw: &RawValue, path: &str) -> io::Result<ManaLotInput> {
    let map = read_unique_raw_map(raw, path)?;
    allow_keys(&map, MANA_LOT_KEYS, path)?;

    let bundle_raw = map
        .get("bundle")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{path}.bundle")))?;
    let bundle = parse_mana_bundle(bundle_raw, &format!("{path}.bundle"))?;

    let snow = parse_optional_bool(&map, "snow", &format!("{path}.snow"))?;
    let treasure = parse_optional_bool(&map, "treasure", &format!("{path}.treasure"))?;
    let restriction = parse_mana_restriction(
        map.get("restriction").map(Box::as_ref),
        &format!("{path}.restriction"),
    )?;
    let retention = parse_mana_retention(
        map.get("retention").map(Box::as_ref),
        &format!("{path}.retention"),
    )?;
    let source_ref = parse_optional_nonempty_string(
        map.get("source_ref").map(Box::as_ref),
        &format!("{path}.source_ref"),
    )?;
    let producer_identity = match map.get("producer_identity").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_producer_identity(
            raw,
            &format!("{path}.producer_identity"),
        )?),
    };

    Ok(ManaLotInput {
        bundle,
        snow,
        treasure,
        restriction,
        retention,
        source_ref,
        producer_identity,
    })
}

fn parse_mana_undo_array(raw: &RawValue, path: &str) -> io::Result<Vec<ManaUndoReceiptInput>> {
    let items: Vec<Box<RawValue>> = serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let mut receipts = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        receipts.push(parse_mana_undo_receipt(item.as_ref(), &item_path)?);
    }
    Ok(receipts)
}

fn parse_mana_undo_receipt(raw: &RawValue, path: &str) -> io::Result<ManaUndoReceiptInput> {
    let map = read_unique_raw_map(raw, path)?;
    allow_keys(&map, MANA_UNDO_KEYS, path)?;

    let ability_id = require_nonempty_string(&map, "ability_id", path)?;
    let bundle_raw = map
        .get("bundle")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{path}.bundle")))?;
    let bundle = parse_mana_bundle(bundle_raw, &format!("{path}.bundle"))?;
    let phase = require_nonempty_string(&map, "phase", path)?;
    let step = require_nonempty_string(&map, "step", path)?;
    let turn_sequence = require_u64(&map, "turn_sequence", path)?;
    let priority_epoch = require_u64(&map, "priority_epoch", path)?;
    let source_object_id = require_nonempty_string(&map, "source_object_id", path)?;
    let source_logical_object_id =
        require_nonempty_string(&map, "source_logical_object_id", path)?;
    let source_ref = require_nonempty_string(&map, "source_ref", path)?;

    let _ = parse_logical_occurrence(
        &source_object_id,
        &source_logical_object_id,
        &format!("{path}.source_logical_object_id"),
    )?;

    let previous_activation = match map.get("previous_activation").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_previous_activation(
            raw,
            &format!("{path}.previous_activation"),
        )?),
    };

    let spent_allocation = match map.get("spent_allocation").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_mana_bundle(raw, &format!("{path}.spent_allocation"))?),
    };

    let spent_lots = match map.get("spent_lots").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) if is_json_null(raw) => Vec::new(),
        Some(raw) => parse_mana_lot_array(raw, &format!("{path}.spent_lots"))?,
    };

    let produced_snow = match map.get("produced_snow").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_exact_bool(raw, &format!("{path}.produced_snow"))?),
    };

    let produced_treasure = match map.get("produced_treasure").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_exact_bool(raw, &format!("{path}.produced_treasure"))?),
    };

    let produced_restriction = parse_mana_restriction(
        map.get("produced_restriction").map(Box::as_ref),
        &format!("{path}.produced_restriction"),
    )?;

    Ok(ManaUndoReceiptInput {
        ability_id,
        bundle,
        phase,
        step,
        turn_sequence,
        priority_epoch,
        source_object_id,
        source_logical_object_id,
        source_ref,
        previous_activation,
        spent_allocation,
        spent_lots,
        produced_snow,
        produced_treasure,
        produced_restriction,
    })
}

// ---------------------------------------------------------------------------
// Stack `mana_spent_counts`
// ---------------------------------------------------------------------------

fn read_stack_spell_mana_counts(
    verified: &VerifiedCheckpoint,
) -> io::Result<Vec<SpellManaSpentCountsInput>> {
    let Some(stack_raw) = verified.state_member("stack") else {
        return Ok(Vec::new());
    };
    if is_json_null(stack_raw) {
        return Ok(Vec::new());
    }
    let items: Vec<Box<RawValue>> =
        serde_json::from_str(stack_raw.get()).map_err(|_| malformed("state.stack"))?;
    let mut out = Vec::new();
    for (idx, item) in items.iter().enumerate() {
        let entry_path = format!("state.stack[{idx}]");
        let entry_map = read_unique_raw_map(item.as_ref(), &entry_path)?;
        let Some(counts_raw) = entry_map.get("mana_spent_counts").map(Box::as_ref) else {
            continue;
        };
        if is_json_null(counts_raw) {
            continue;
        }
        let counts_path = format!("{entry_path}.mana_spent_counts");
        out.push(parse_spell_mana_spent_counts(counts_raw, &counts_path)?);
    }
    Ok(out)
}

fn parse_spell_mana_spent_counts(
    raw: &RawValue,
    path: &str,
) -> io::Result<SpellManaSpentCountsInput> {
    let map = read_unique_raw_map(raw, path)?;
    allow_keys(&map, SPELL_MANA_COUNTS_KEYS, path)?;

    let schema_version = require_u64(&map, "schema_version", path)?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }
    let object_id = require_nonempty_string(&map, "object_id", path)?;
    let logical_object_id = require_nonempty_string(&map, "logical_object_id", path)?;
    let source = parse_logical_occurrence(
        &object_id,
        &logical_object_id,
        &format!("{path}.logical_object_id"),
    )?;
    let amounts_raw = map
        .get("amounts")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("{path}.amounts")))?;
    let amounts = parse_full_mana_counts(amounts_raw, &format!("{path}.amounts"))?;

    Ok(SpellManaSpentCountsInput { source, amounts })
}

// ---------------------------------------------------------------------------
// Strict primitive & enum decoders
// ---------------------------------------------------------------------------

fn allow_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    allowed: &[&str],
    path: &str,
) -> io::Result<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(malformed(&format!("{path}.{key}")));
        }
    }
    Ok(())
}

fn require_nonempty_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<String> {
    let field_path = format!("{path}.{key}");
    let raw = map
        .get(key)
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&field_path))?;
    let text = parse_exact_string(raw, &field_path)?;
    if text.is_empty() {
        return Err(malformed(&field_path));
    }
    Ok(text)
}

fn parse_optional_nonempty_string(
    raw: Option<&RawValue>,
    path: &str,
) -> io::Result<Option<String>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let text = parse_exact_string(raw, path)?;
    if text.is_empty() {
        return Err(malformed(path));
    }
    Ok(Some(text))
}

fn require_u64(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<u64> {
    let field_path = format!("{path}.{key}");
    let raw = map
        .get(key)
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&field_path))?;
    parse_exact_u64(raw, &field_path)
}

fn parse_optional_bool(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<bool> {
    match map.get(key).map(Box::as_ref) {
        None => Ok(false),
        Some(raw) => parse_exact_bool(raw, path),
    }
}

fn parse_mana_bundle(raw: &RawValue, path: &str) -> io::Result<ManaPool> {
    let map = read_unique_raw_map(raw, path)?;
    let mut pool = ManaPool::default();
    for (symbol, amount_raw) in map {
        let index = MANA_SYMBOLS
            .iter()
            .position(|known| *known == symbol)
            .ok_or_else(|| malformed(&format!("{path}.{symbol}")))?;
        let amount = parse_exact_u64(amount_raw.as_ref(), &format!("{path}.{symbol}"))?;
        pool[index] = u32::try_from(amount).map_err(|_| malformed(&format!("{path}.{symbol}")))?;
    }
    Ok(pool)
}

fn parse_full_mana_counts(raw: &RawValue, path: &str) -> io::Result<ManaPool> {
    let map = read_unique_raw_map(raw, path)?;
    if map.len() != MANA_SYMBOLS.len() {
        return Err(malformed(path));
    }
    let mut pool = ManaPool::default();
    for (index, symbol) in MANA_SYMBOLS.iter().enumerate() {
        let amount_raw = map
            .get(*symbol)
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&format!("{path}.{symbol}")))?;
        let amount = parse_exact_u64(amount_raw, &format!("{path}.{symbol}"))?;
        pool[index] = u32::try_from(amount).map_err(|_| malformed(&format!("{path}.{symbol}")))?;
    }
    Ok(pool)
}

fn parse_mana_restriction(
    raw: Option<&RawValue>,
    path: &str,
) -> io::Result<Option<ManaSpendRestriction>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    match parse_exact_string(raw, path)?.as_str() {
        "creature_spell_only" => Ok(Some(ManaSpendRestriction::CreatureSpellOnly)),
        _ => Err(unsupported(path)),
    }
}

fn parse_mana_retention(raw: Option<&RawValue>, path: &str) -> io::Result<Option<ManaRetention>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    match parse_exact_string(raw, path)?.as_str() {
        "end_of_combat" => Ok(Some(ManaRetention::EndOfCombat)),
        "end_of_turn" => Ok(Some(ManaRetention::EndOfTurn)),
        "indefinite" => Ok(Some(ManaRetention::Indefinite)),
        _ => Err(unsupported(path)),
    }
}

fn parse_producer_identity(raw: &RawValue, path: &str) -> io::Result<HistoricalObjectOccurrence> {
    let pair: [Box<RawValue>; 2] =
        serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let id = parse_exact_string(pair[0].as_ref(), path)?;
    let logical = parse_exact_string(pair[1].as_ref(), path)?;
    parse_logical_occurrence(&id, &logical, path)
}

fn parse_logical_occurrence(
    id: &str,
    logical: &str,
    path: &str,
) -> io::Result<HistoricalObjectOccurrence> {
    if id.is_empty() {
        return Err(malformed(path));
    }
    let rest = logical
        .strip_prefix(id)
        .and_then(|tail| tail.strip_prefix('@'))
        .ok_or_else(|| malformed(path))?;
    if rest.is_empty() || !rest.bytes().all(|b| b.is_ascii_digit()) {
        return Err(malformed(path));
    }
    if rest.len() > 1 && rest.starts_with('0') {
        return Err(malformed(path));
    }
    let incarnation = rest.parse::<u32>().map_err(|_| malformed(path))?;
    Ok(HistoricalObjectOccurrence {
        id: id.to_owned(),
        incarnation,
    })
}

fn parse_previous_activation(raw: &RawValue, path: &str) -> io::Result<(String, u64)> {
    let pair: [Box<RawValue>; 2] =
        serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let logical = parse_exact_string(pair[0].as_ref(), path)?;
    if logical.is_empty() {
        return Err(malformed(path));
    }
    let turn = parse_exact_u64(pair[1].as_ref(), path)?;
    Ok((logical, turn))
}
