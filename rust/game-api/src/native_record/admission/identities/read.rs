//! Strict read-side admission validator for the 9 `identities` fields:
//! `control_history_version`, `state_version`, `ref_counters`,
//! `permanent_entry_identity_version`, `token_copy_value_version`,
//! `predefined_token_name_version`, `CardInstance.object_id`,
//! `CardInstance.ref`, and `CardInstance.object_kind`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, is_json_null, parse_exact_bool, parse_exact_string,
    parse_exact_u64, read_checkpoint_marker, read_unique_raw_map, validate_manifest_marker_parity,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Exact marker spec for `GameState.state_version` (only v3 is supported;
/// historical v2 is rejected as `Unsupported`, absent/`null` as malformed).
pub(crate) const STATE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "state_version",
    "state.state_version",
    AbsentPolicy::RejectMalformed,
    NullPolicy::RejectMalformed,
    &[3],
);

/// Exact marker spec for `GameState.control_history_version`.
pub(crate) const CONTROL_HISTORY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "control_history_version",
    "state.control_history_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1, 2],
);

/// Exact marker spec for `GameState.permanent_entry_identity_version`.
/// Explicit JSON `null` is rejected as malformed per `read_permanent_entry_identity`.
pub(crate) const PERMANENT_ENTRY_IDENTITY_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "permanent_entry_identity_version",
    "state.permanent_entry_identity_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::RejectMalformed,
    &[1],
);

/// Exact marker spec for `GameState.token_copy_value_version`.
pub(crate) const TOKEN_COPY_VALUE_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "token_copy_value_version",
    "state.token_copy_value_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Exact marker spec for `GameState.predefined_token_name_version`.
pub(crate) const PREDEFINED_TOKEN_NAME_VERSION_SPEC: MarkerSpec = MarkerSpec::new(
    "predefined_token_name_version",
    "state.predefined_token_name_version",
    AbsentPolicy::AcceptAsNone,
    NullPolicy::AcceptAsNone,
    &[1],
);

/// Live ref prefixes whose monotonic counters are verified against issued wire refs.
const FLOOR_PREFIXES: &[&str] = &[
    "CD", "C", "S", "T", "O", "E", "D", "manifest", "decision", "N", "X",
];

/// Preserved wire dialect for `GameState.control_history_version`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ControlHistoryDialect {
    LegacyAbsent,
    LegacyNull,
    V1Timestamps,
    V2LayerCustody,
}

impl ControlHistoryDialect {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyAbsent),
            MarkerPresence::Null => Ok(Self::LegacyNull),
            MarkerPresence::Version(1) => Ok(Self::V1Timestamps),
            MarkerPresence::Version(2) => Ok(Self::V2LayerCustody),
            MarkerPresence::Version(_) => Err(unsupported(CONTROL_HISTORY_VERSION_SPEC.path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::LegacyAbsent => MarkerPresence::Absent,
            Self::LegacyNull => MarkerPresence::Null,
            Self::V1Timestamps => MarkerPresence::Version(1),
            Self::V2LayerCustody => MarkerPresence::Version(2),
        }
    }

    pub(crate) const fn tracks_timestamps(self) -> bool {
        matches!(self, Self::V1Timestamps | Self::V2LayerCustody)
    }

    pub(crate) const fn uses_layer_custody(self) -> bool {
        matches!(self, Self::V2LayerCustody)
    }
}

/// Preserved wire dialect for `GameState.permanent_entry_identity_version`.
/// Explicit JSON `null` is rejected during admission.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum PermanentEntryDialect {
    LegacyAbsent,
    V1Successor,
}

impl PermanentEntryDialect {
    pub(crate) fn from_presence(presence: MarkerPresence) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::LegacyAbsent),
            MarkerPresence::Null => Err(malformed(PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.path)),
            MarkerPresence::Version(1) => Ok(Self::V1Successor),
            MarkerPresence::Version(_) => {
                Err(unsupported(PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.path))
            }
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::LegacyAbsent => MarkerPresence::Absent,
            Self::V1Successor => MarkerPresence::Version(1),
        }
    }

    /// Map a stack item's `zone_change_counter` to the immediate permanent successor.
    pub(crate) fn permanent_entry_counter(self, stack_counter: u64) -> io::Result<u64> {
        match self {
            Self::LegacyAbsent => Ok(stack_counter),
            Self::V1Successor => stack_counter
                .checked_add(1)
                .ok_or_else(|| malformed(PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.path)),
        }
    }
}

/// Preserved wire presence for v1 toggle markers (`token_copy_value_version`
/// and `predefined_token_name_version`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ToggleVersion {
    Absent,
    Null,
    V1,
}

impl ToggleVersion {
    pub(crate) fn from_presence(presence: MarkerPresence, path: &str) -> io::Result<Self> {
        match presence {
            MarkerPresence::Absent => Ok(Self::Absent),
            MarkerPresence::Null => Ok(Self::Null),
            MarkerPresence::Version(1) => Ok(Self::V1),
            MarkerPresence::Version(_) => Err(unsupported(path)),
        }
    }

    pub(crate) const fn presence(self) -> MarkerPresence {
        match self {
            Self::Absent => MarkerPresence::Absent,
            Self::Null => MarkerPresence::Null,
            Self::V1 => MarkerPresence::Version(1),
        }
    }

    pub(crate) const fn is_enabled(self) -> bool {
        matches!(self, Self::V1)
    }
}

/// All 6 stock `CardInstance.object_kind` values accepted by Python.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StockObjectKind {
    Card,
    Token,
    SpellCopy,
    CardCopy,
    Emblem,
    Dungeon,
}

impl StockObjectKind {
    pub(crate) fn parse(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "card" => Ok(Self::Card),
            "token" => Ok(Self::Token),
            "spell_copy" => Ok(Self::SpellCopy),
            "card_copy" => Ok(Self::CardCopy),
            "emblem" => Ok(Self::Emblem),
            "dungeon" => Ok(Self::Dungeon),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Card => "card",
            Self::Token => "token",
            Self::SpellCopy => "spell_copy",
            Self::CardCopy => "card_copy",
            Self::Emblem => "emblem",
            Self::Dungeon => "dungeon",
        }
    }

    pub(crate) const fn is_token(self) -> bool {
        matches!(self, Self::Token)
    }
}

/// Preserved wire presence of `CardInstance.object_kind` (absent defaults to
/// `"card"`; explicit JSON `null` is rejected during admission).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ObjectKindPresence {
    AbsentDefaultCard,
    Explicit(StockObjectKind),
}

impl ObjectKindPresence {
    pub(crate) const fn kind(self) -> StockObjectKind {
        match self {
            Self::AbsentDefaultCard => StockObjectKind::Card,
            Self::Explicit(kind) => kind,
        }
    }
}

/// Validated `GameState.ref_counters` retaining every counter key verbatim.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ValidatedRefCounters {
    counters: BTreeMap<String, u64>,
}

impl ValidatedRefCounters {
    pub(crate) fn from_map(counters: BTreeMap<String, u64>) -> Self {
        Self { counters }
    }

    pub(crate) fn get(&self, key: &str) -> Option<u64> {
        self.counters.get(key).copied()
    }

    pub(crate) fn counters(&self) -> &BTreeMap<String, u64> {
        &self.counters
    }

    pub(crate) fn counters_mut(&mut self) -> &mut BTreeMap<String, u64> {
        &mut self.counters
    }

    pub(crate) fn into_inner(self) -> BTreeMap<String, u64> {
        self.counters
    }

    pub(crate) fn increment(&mut self, key: &str) -> io::Result<u64> {
        let current = self.counters.get(key).copied().unwrap_or(0);
        let next = current
            .checked_add(1)
            .ok_or_else(|| malformed(&format!("state.ref_counters.{key}")))?;
        self.counters.insert(key.to_owned(), next);
        Ok(next)
    }

    pub(crate) fn ensure_floor(&self, prefix: &str, issued: u64, path: &str) -> io::Result<()> {
        let current = self.counters.get(prefix).copied().unwrap_or(0);
        if current < issued {
            return Err(malformed(path));
        }
        Ok(())
    }
}

/// Validated identity metadata for one object entry under `state.cards`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedCardIdentity {
    pub(crate) object_id: String,
    pub(crate) public_ref: String,
    pub(crate) kind_presence: ObjectKindPresence,
    pub(crate) kind: StockObjectKind,
    pub(crate) is_token: bool,
    pub(crate) zone_change_counter: u32,
    pub(crate) zone: String,
    pub(crate) owner: String,
    pub(crate) controller: String,
    pub(crate) is_commander: bool,
    pub(crate) commander_designation_id: Option<String>,
}

impl ValidatedCardIdentity {
    pub(crate) fn logical_object_id(&self) -> String {
        format!("{}@{}", self.object_id, self.zone_change_counter)
    }
}

/// Complete validated identity admission payload for a `VerifiedCheckpoint`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedIdentities {
    pub(crate) game_id: String,
    pub(crate) state_version: u64,
    pub(crate) control_history: ControlHistoryDialect,
    pub(crate) permanent_entry_identity: PermanentEntryDialect,
    pub(crate) token_copy_value: ToggleVersion,
    pub(crate) predefined_token_name: ToggleVersion,
    pub(crate) ref_counters: ValidatedRefCounters,
    pub(crate) objects: BTreeMap<String, ValidatedCardIdentity>,
}

/// Read and strictly validate all 9 `identities` fields and manifest marker
/// parity without falling back to `serde_json::Value`.
pub(crate) fn read_identities(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<ValidatedIdentities> {
    let game_id = read_non_empty_trimmed_string(
        verified.state_member("game_id"),
        "state.game_id",
    )?;

    let state_version_presence = read_checkpoint_marker(verified, STATE_VERSION_SPEC)?;
    let state_version = match state_version_presence {
        MarkerPresence::Version(v) => v,
        MarkerPresence::Absent | MarkerPresence::Null => {
            return Err(malformed(STATE_VERSION_SPEC.path));
        }
    };

    let control_history_presence = read_checkpoint_marker(verified, CONTROL_HISTORY_VERSION_SPEC)?;
    let control_history = ControlHistoryDialect::from_presence(control_history_presence)?;

    let permanent_entry_presence =
        read_checkpoint_marker(verified, PERMANENT_ENTRY_IDENTITY_VERSION_SPEC)?;
    let permanent_entry_identity = PermanentEntryDialect::from_presence(permanent_entry_presence)?;

    let token_copy_presence = read_checkpoint_marker(verified, TOKEN_COPY_VALUE_VERSION_SPEC)?;
    let token_copy_value =
        ToggleVersion::from_presence(token_copy_presence, TOKEN_COPY_VALUE_VERSION_SPEC.path)?;

    let predefined_name_presence =
        read_checkpoint_marker(verified, PREDEFINED_TOKEN_NAME_VERSION_SPEC)?;
    let predefined_token_name = ToggleVersion::from_presence(
        predefined_name_presence,
        PREDEFINED_TOKEN_NAME_VERSION_SPEC.path,
    )?;

    validate_manifest_marker_parity(
        manifest_format,
        CONTROL_HISTORY_VERSION_SPEC.wire_name,
        CONTROL_HISTORY_VERSION_SPEC.path,
        control_history_presence,
        false,
        Some(0),
        &[0, 1, 2],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.wire_name,
        PERMANENT_ENTRY_IDENTITY_VERSION_SPEC.path,
        permanent_entry_presence,
        false,
        None,
        &[1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        TOKEN_COPY_VALUE_VERSION_SPEC.wire_name,
        TOKEN_COPY_VALUE_VERSION_SPEC.path,
        token_copy_presence,
        false,
        Some(0),
        &[0, 1],
    )?;
    validate_manifest_marker_parity(
        manifest_format,
        PREDEFINED_TOKEN_NAME_VERSION_SPEC.wire_name,
        PREDEFINED_TOKEN_NAME_VERSION_SPEC.path,
        predefined_name_presence,
        false,
        Some(0),
        &[0, 1],
    )?;

    let ref_counters = read_ref_counters(verified)?;
    let objects = read_card_identities(verified, &ref_counters)?;
    validate_live_ref_floors(verified, &ref_counters)?;

    Ok(ValidatedIdentities {
        game_id,
        state_version,
        control_history,
        permanent_entry_identity,
        token_copy_value,
        predefined_token_name,
        ref_counters,
        objects,
    })
}

fn read_ref_counters(verified: &VerifiedCheckpoint) -> io::Result<ValidatedRefCounters> {
    let raw = verified
        .state_member("ref_counters")
        .ok_or_else(|| malformed("state.ref_counters"))?;
    let raw_map = read_unique_raw_map(raw, "state.ref_counters")?;
    let mut counters = BTreeMap::new();
    for (key, raw_value) in raw_map {
        if key.is_empty() || key.trim() != key {
            return Err(malformed("state.ref_counters"));
        }
        let value = parse_exact_u64(&raw_value, &format!("state.ref_counters.{key}"))?;
        counters.insert(key, value);
    }
    Ok(ValidatedRefCounters::from_map(counters))
}

fn read_card_identities(
    verified: &VerifiedCheckpoint,
    ref_counters: &ValidatedRefCounters,
) -> io::Result<BTreeMap<String, ValidatedCardIdentity>> {
    let raw_cards = verified
        .state_member("cards")
        .ok_or_else(|| malformed("state.cards"))?;
    let cards_map = read_unique_raw_map(raw_cards, "state.cards")?;

    let mut objects = BTreeMap::new();
    let mut seen_refs_lower = BTreeSet::new();

    for (map_key, raw_card) in cards_map {
        let path = format!("cards.{map_key}");
        let card_map = read_unique_raw_map(&raw_card, &path)?;

        let object_id =
            read_non_empty_trimmed_string(card_map.get("object_id").map(Box::as_ref), &format!("{path}.object_id"))?;
        if object_id != map_key {
            return Err(malformed(&format!("{path}.object_id")));
        }

        let public_ref =
            read_non_empty_trimmed_string(card_map.get("ref").map(Box::as_ref), &format!("{path}.ref"))?;
        if !seen_refs_lower.insert(public_ref.to_lowercase()) {
            return Err(malformed(&format!("{path}.ref")));
        }

        let kind_path = format!("{path}.object_kind");
        let kind_presence = match card_map.get("object_kind").map(Box::as_ref) {
            None => ObjectKindPresence::AbsentDefaultCard,
            Some(raw) if is_json_null(raw) => return Err(malformed(&kind_path)),
            Some(raw) => {
                let raw_kind = parse_exact_string(raw, &kind_path)?;
                ObjectKindPresence::Explicit(StockObjectKind::parse(&raw_kind, &kind_path)?)
            }
        };
        let kind = kind_presence.kind();

        let is_token_path = format!("{path}.is_token");
        let is_token = match card_map.get("is_token").map(Box::as_ref) {
            None => false,
            Some(raw) => parse_exact_bool(raw, &is_token_path)?,
        };
        if is_token != kind.is_token() {
            return Err(malformed(&is_token_path));
        }

        let zcc_path = format!("{path}.zone_change_counter");
        let zcc_raw = card_map
            .get("zone_change_counter")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&zcc_path))?;
        let zone_change_counter = u32::try_from(parse_exact_u64(zcc_raw, &zcc_path)?)
            .map_err(|_| malformed(&zcc_path))?;

        let zone = read_non_empty_trimmed_string(
            card_map.get("zone").map(Box::as_ref),
            &format!("{path}.zone"),
        )?;
        let owner = read_non_empty_trimmed_string(
            card_map.get("owner").map(Box::as_ref),
            &format!("{path}.owner"),
        )?;
        let controller = read_non_empty_trimmed_string(
            card_map.get("controller").map(Box::as_ref),
            &format!("{path}.controller"),
        )?;

        let is_commander_path = format!("{path}.is_commander");
        let is_commander = match card_map.get("is_commander").map(Box::as_ref) {
            None => false,
            Some(raw) => parse_exact_bool(raw, &is_commander_path)?,
        };

        let commander_designation_path = format!("{path}.commander_designation_id");
        let commander_designation_id =
            match card_map.get("commander_designation_id").map(Box::as_ref) {
                None => None,
                Some(raw) if is_json_null(raw) => None,
                Some(raw) => {
                    let value = parse_exact_string(raw, &commander_designation_path)?;
                    if value.is_empty() || value.trim() != value || !is_commander {
                        return Err(malformed(&commander_designation_path));
                    }
                    Some(value)
                }
            };

        if kind == StockObjectKind::Dungeon
            && (zone != "command" || owner != controller || is_commander)
        {
            return Err(malformed(&kind_path));
        }

        check_ref_against_floor_prefixes(ref_counters, &public_ref, &format!("{path}.ref"))?;

        objects.insert(
            map_key,
            ValidatedCardIdentity {
                object_id,
                public_ref,
                kind_presence,
                kind,
                is_token,
                zone_change_counter,
                zone,
                owner,
                controller,
                is_commander,
                commander_designation_id,
            },
        );
    }

    Ok(objects)
}

/// Enforce monotonic counter floors against live issued refs outside `state.cards`:
/// `stack` (`ref`, `stack_id`), `combat.damage_sequence_id` (`CD`),
/// `current_turn.turn_id` / `turn_history[].turn_id` / `extra_turns[].turn_id` (`N`/`X`),
/// and `pending_decision.decision_id` (`decision` counter, wired as `D{n}` or `decision{n}`).
fn validate_live_ref_floors(
    verified: &VerifiedCheckpoint,
    ref_counters: &ValidatedRefCounters,
) -> io::Result<()> {
    if let Some(raw_stack) = verified.state_member("stack").filter(|r| !is_json_null(r)) {
        for (idx, item) in read_raw_array(raw_stack, "state.stack")?
            .into_iter()
            .enumerate()
        {
            let path = format!("state.stack[{idx}]");
            let map = read_unique_raw_map(&item, &path)?;
            for key in ["ref", "stack_id"] {
                if let Some(value) = read_optional_string(map.get(key).map(Box::as_ref), &format!("{path}.{key}"))? {
                    check_ref_against_floor_prefixes(ref_counters, &value, &format!("{path}.{key}"))?;
                }
            }
        }
    }

    if let Some(raw_combat) = verified.state_member("combat").filter(|r| !is_json_null(r)) {
        let combat = read_unique_raw_map(raw_combat, "state.combat")?;
        if let Some(damage_seq) = read_optional_string(
            combat.get("damage_sequence_id").map(Box::as_ref),
            "state.combat.damage_sequence_id",
        )? {
            check_ref_against_floor_prefixes(
                ref_counters,
                &damage_seq,
                "state.combat.damage_sequence_id",
            )?;
        }
    }

    if let Some(raw_turn) = verified
        .state_member("current_turn")
        .filter(|r| !is_json_null(r))
    {
        check_turn_entry_ref(raw_turn, ref_counters, "state.current_turn")?;
    }

    for array_key in ["turn_history", "extra_turns"] {
        let array_path = format!("state.{array_key}");
        if let Some(raw_array) = verified.state_member(array_key).filter(|r| !is_json_null(r)) {
            for (idx, entry) in read_raw_array(raw_array, &array_path)?
                .into_iter()
                .enumerate()
            {
                check_turn_entry_ref(&entry, ref_counters, &format!("{array_path}[{idx}]"))?;
            }
        }
    }

    if let Some(raw_decision) = verified
        .state_member("pending_decision")
        .filter(|r| !is_json_null(r))
    {
        let decision = read_unique_raw_map(raw_decision, "state.pending_decision")?;
        if let Some(decision_id) = read_optional_string(
            decision.get("decision_id").map(Box::as_ref),
            "state.pending_decision.decision_id",
        )? {
            // Active decision windows encode `decision_id` as `D{n}` backed by `ref_counters.decision`.
            let issued = match match_prefixed_ref(&decision_id, "D", "state.pending_decision.decision_id")? {
                Some(n) => Some(n),
                None => match_prefixed_ref(
                    &decision_id,
                    "decision",
                    "state.pending_decision.decision_id",
                )?,
            };
            if let Some(n) = issued {
                ref_counters.ensure_floor("decision", n, "state.ref_counters.decision")?;
            }
        }
    }

    Ok(())
}

fn check_turn_entry_ref(
    raw_turn: &RawValue,
    ref_counters: &ValidatedRefCounters,
    path: &str,
) -> io::Result<()> {
    let map = read_unique_raw_map(raw_turn, path)?;
    if let Some(turn_id) =
        read_optional_string(map.get("turn_id").map(Box::as_ref), &format!("{path}.turn_id"))?
    {
        check_ref_against_floor_prefixes(ref_counters, &turn_id, &format!("{path}.turn_id"))?;
    }
    Ok(())
}

fn check_ref_against_floor_prefixes(
    ref_counters: &ValidatedRefCounters,
    value: &str,
    path: &str,
) -> io::Result<()> {
    for prefix in FLOOR_PREFIXES {
        if let Some(issued) = match_prefixed_ref(value, prefix, path)? {
            ref_counters.ensure_floor(prefix, issued, &format!("state.ref_counters.{prefix}"))?;
            return Ok(());
        }
    }
    Ok(())
}

fn match_prefixed_ref(value: &str, prefix: &str, path: &str) -> io::Result<Option<u64>> {
    let Some(digits) = value.strip_prefix(prefix) else {
        return Ok(None);
    };
    if digits.is_empty()
        || digits.starts_with('0')
        || !digits.bytes().all(|b| b.is_ascii_digit())
    {
        return Ok(None);
    }
    let parsed = digits.parse::<u64>().map_err(|_| malformed(path))?;
    Ok(Some(parsed))
}

fn read_non_empty_trimmed_string(raw: Option<&RawValue>, path: &str) -> io::Result<String> {
    let raw = raw.ok_or_else(|| malformed(path))?;
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() || value.trim() != value {
        return Err(malformed(path));
    }
    Ok(value)
}

fn read_optional_string(raw: Option<&RawValue>, path: &str) -> io::Result<Option<String>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    Ok(Some(parse_exact_string(raw, path)?))
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}
