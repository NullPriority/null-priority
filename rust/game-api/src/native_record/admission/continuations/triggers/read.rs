//! Strict saved-game v3 read-side admission validator for the 16 `triggers`
//! continuation fields:
//! - `GameState.delayed_triggers`
//! - `GameState.pending_trigger_batches`
//! - `DelayedTrigger.{trigger_id, ref, controller, label, source_object_id,
//!   event_kind, condition, stack_template, source_logical_object_id, once,
//!   created_turn_sequence, expires_turn_sequence, active, referred_object_ids}`
//!
//! Purely typed Rust 2024 module with zero `serde_json::Value` catch-alls.
//! Reuses `admission/mod.rs` helpers, `native_record_state::{malformed, unsupported}`,
//! and `_np_rules_native::game::events::triggers::{DelayClock, DelayedTriggerId, TriggerId}`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::events::{
    DelayClock, DelayRepetition, DelayedTriggerId, TriggerId, UsageLimit,
};
use _np_rules_native::game::state::SeatId;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

pub(crate) const DELAYED_TRIGGERS_KEY: &str = "delayed_triggers";
pub(crate) const PENDING_TRIGGER_BATCHES_KEY: &str = "pending_trigger_batches";
pub(crate) const PENDING_BATCH_SCHEMA_VERSION: u64 = 1;

const DELAYED_TRIGGER_KEYS: &[&str] = &[
    "trigger_id",
    "ref",
    "controller",
    "label",
    "source_object_id",
    "event_kind",
    "condition",
    "stack_template",
    "source_logical_object_id",
    "once",
    "created_turn_sequence",
    "expires_turn_sequence",
    "active",
    "referred_object_ids",
    "cause",
];

const PENDING_BATCH_KEYS: &[&str] = &[
    "batch_id",
    "ref",
    "apnap_order",
    "groups",
    "turn_sequence",
    "priority_epoch",
    "placement_started",
    "schema_version",
];

const PENDING_GROUP_KEYS: &[&str] = &["controller", "items", "second_pass"];
const PENDING_ITEM_KEYS: &[&str] = &["ref", "trigger_id", "label"];
const STOCK_PENDING_ITEM_KEYS: &[&str] = &[
    "stack_id",
    "ref",
    "kind",
    "controller",
    "label",
    "card_object_id",
    "source_object_id",
    "semantic_key",
    "targets",
    "modes",
    "x_value",
    "chosen_face",
    "notes",
    "default_destination",
    "visibility",
    "context",
    "referred_object_ids",
    "trigger_id",
];
const STOCK_PENDING_TRIGGER_ONLY_KEYS: &[&str] = &[
    "stack_id",
    "kind",
    "controller",
    "card_object_id",
    "source_object_id",
    "semantic_key",
    "targets",
    "modes",
    "x_value",
    "chosen_face",
    "notes",
    "default_destination",
    "visibility",
    "context",
    "referred_object_ids",
];
const STOCK_TRIGGER_KINDS: &[&str] = &[
    "triggered_ability",
    "granted_triggered_ability",
    "triggered_ability_copy",
];

/// Structured trigger family tag derived strictly from wire metadata
/// (never from card names).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) enum TriggerFamily {
    #[default]
    Standard,
    Soulbond,
    Echo,
    Ward,
    BattleZeroDefense,
    SagaFinalChapter,
}

impl TriggerFamily {
    pub(crate) fn parse_wire(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "standard" => Ok(Self::Standard),
            "soulbond" => Ok(Self::Soulbond),
            "echo" => Ok(Self::Echo),
            "ward" => Ok(Self::Ward),
            "battle_zero_defense" => Ok(Self::BattleZeroDefense),
            "saga_final_chapter" => Ok(Self::SagaFinalChapter),
            _ => Err(malformed(path)),
        }
    }
}

/// Map a wire `trigger_limit` tag directly onto `rules-runtime`'s `UsageLimit`.
pub(crate) fn parse_usage_limit(raw: &str, path: &str) -> io::Result<UsageLimit> {
    match raw {
        "once_per_turn_live_incarnation" | "live_incarnation" => {
            Ok(UsageLimit::OncePerTurnLiveIncarnation)
        }
        "once_per_turn_event_incarnation" | "event_incarnation" => {
            Ok(UsageLimit::OncePerTurnEventIncarnation)
        }
        "once_per_turn_optional_result" => Ok(UsageLimit::OncePerTurnOptionalResult),
        _ => Err(malformed(path)),
    }
}

/// Classified clock/watcher predicate for a legacy `DelayedTrigger`.
/// Only `EndStep` and `Upkeep` map directly onto `rules-runtime`'s `DelayClock`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum DelayedTriggerClock {
    /// Represented natively by `DelayClock`.
    Native(DelayClock),
    /// Non-clock event/watcher predicate lacking a native `DelayClock` variant.
    UnsupportedWatcher {
        event_kind: String,
        condition_json: String,
    },
}

/// Strictly decoded legacy `DelayedTrigger` entry (fields 3..=16).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct DelayedTriggerInput {
    pub(crate) trigger_id: String,
    pub(crate) native_id: Option<DelayedTriggerId>,
    pub(crate) reference: String,
    pub(crate) has_ref: bool,
    pub(crate) controller: String,
    pub(crate) label: String,
    pub(crate) source_object_id: Option<String>,
    pub(crate) source_logical_object_id: Option<String>,
    pub(crate) event_kind: String,
    pub(crate) condition_json: String,
    pub(crate) clock: DelayedTriggerClock,
    pub(crate) stack_template_json: String,
    pub(crate) once: bool,
    pub(crate) once_explicit: bool,
    pub(crate) created_turn_sequence: u64,
    pub(crate) created_turn_sequence_explicit: bool,
    pub(crate) expires_turn_sequence: Option<u64>,
    pub(crate) active: bool,
    pub(crate) active_explicit: bool,
    pub(crate) referred_object_ids: Vec<String>,
    pub(crate) cause: Option<u64>,
}

impl DelayedTriggerInput {
    /// Map legacy `once` flag directly onto `rules-runtime`'s `DelayRepetition`.
    pub(crate) fn repetition(&self) -> DelayRepetition {
        if self.once {
            DelayRepetition::Once
        } else {
            DelayRepetition::EachBoundary
        }
    }

    /// Return the scheduled turn number when backed by a native `DelayClock`.
    pub(crate) fn clock_turn(&self) -> Option<u64> {
        match self.clock {
            DelayedTriggerClock::Native(
                DelayClock::EndStep { turn }
                | DelayClock::BeginningCombat { turn }
                | DelayClock::EndOfCombat { turn }
                | DelayClock::Upkeep { turn, .. }
                | DelayClock::AnyUpkeep { turn }
                | DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, .. }
                | DelayClock::SameTurnSpellCast { turn, .. }
                | DelayClock::SameTurnAttack { turn, .. },
            ) => Some(turn),
            DelayedTriggerClock::UnsupportedWatcher { .. } => None,
        }
    }
}

/// One pending trigger occurrence inside a `PendingTriggerGroup`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PendingTriggerItemInput {
    pub(crate) reference: String,
    pub(crate) trigger_id: Option<String>,
    pub(crate) native_trigger_id: Option<TriggerId>,
    pub(crate) label: Option<String>,
    pub(crate) stack_id: Option<String>,
    pub(crate) kind: Option<String>,
    pub(crate) controller: Option<String>,
    pub(crate) source_object_id: Option<String>,
    pub(crate) semantic_key: Option<String>,
    pub(crate) trigger_limit: Option<UsageLimit>,
    pub(crate) has_intervening_condition: bool,
    pub(crate) intervening_condition_controller: Option<String>,
    pub(crate) trigger_target_selection_pending: bool,
    pub(crate) trigger_family: TriggerFamily,
    /// Lossless raw JSON for real stock `TriggerOccurrence.to_dict()` payloads.
    pub(crate) stock_payload_json: Option<String>,
}

/// One APNAP controller placement group inside a `PendingTriggerBatch`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PendingTriggerGroupInput {
    pub(crate) controller: String,
    pub(crate) second_pass: bool,
    pub(crate) items: Vec<PendingTriggerItemInput>,
}

/// Strictly decoded legacy `PendingTriggerBatch` entry (field 2).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PendingTriggerBatchInput {
    pub(crate) batch_id: String,
    pub(crate) reference: String,
    pub(crate) apnap_order: Vec<String>,
    pub(crate) groups: Vec<PendingTriggerGroupInput>,
    pub(crate) turn_sequence: u64,
    pub(crate) priority_epoch: u64,
    pub(crate) placement_started: bool,
    pub(crate) schema_version: u64,
}

/// Distilled admission payload for all 16 `triggers` continuation fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct TriggersAdmissionInput {
    pub(crate) delayed_triggers_present: bool,
    pub(crate) delayed_triggers: Vec<DelayedTriggerInput>,
    pub(crate) pending_batches_present: bool,
    pub(crate) pending_trigger_batches: Vec<PendingTriggerBatchInput>,
}

/// Parse a strict JSON array of raw elements without using `serde_json::Value`.
fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let trimmed = raw.get().trim();
    if !trimmed.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(trimmed).map_err(|_| malformed(path))
}

/// Reject unknown keys on a closed JSON object as `Unsupported`.
fn reject_unknown_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    allowed: &[&str],
    path: &str,
) -> io::Result<()> {
    if let Some(key) = map.keys().find(|k| !allowed.contains(&k.as_str())) {
        return Err(unsupported(&format!("{path}.{key}")));
    }
    Ok(())
}

/// Parse a required non-empty string field from a raw object map.
fn read_required_nonempty_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<String> {
    let raw = map.get(key).ok_or_else(|| malformed(path))?;
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

/// Parse an optional non-empty string field (absent or `null` -> `None`).
fn read_optional_nonempty_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<String>> {
    let Some(raw) = map.get(key) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(Some(value))
}

/// Parse a strictly positive decimal `u64` ID (no leading zeros).
/// Returns `None` for legacy non-numeric string IDs.
fn parse_native_u64_id(raw_id: &str) -> Option<u64> {
    if raw_id.is_empty() || !raw_id.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    if raw_id.len() > 1 && raw_id.starts_with('0') {
        return None;
    }
    let parsed = raw_id.parse::<u64>().ok()?;
    (parsed > 0).then_some(parsed)
}

/// Return true for a stock 32-character lowercase hexadecimal UUIDv5 `trigger_id`.
pub(crate) fn is_stock_hex_uuid(raw_id: &str) -> bool {
    raw_id.len() == 32
        && raw_id
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// Return true for a stock delayed-trigger reference (`DT<positive-int>`).
pub(crate) fn is_stock_dt_ref(reference: &str) -> bool {
    reference
        .strip_prefix("DT")
        .and_then(parse_native_u64_id)
        .is_some()
}

/// Classify a delayed trigger's `(event_kind, condition)` into either a native
/// `DelayClock` (`EndStep` / `Upkeep`) or `DelayedTriggerClock::UnsupportedWatcher`.
fn classify_delay_clock(
    event_kind: &str,
    condition_map: &BTreeMap<String, Box<RawValue>>,
    condition_json: &str,
    turn_order: &[String],
    default_turn: u64,
    path: &str,
) -> io::Result<DelayedTriggerClock> {
    match event_kind {
        "end_step" => {
            if condition_map.is_empty() {
                return Ok(DelayedTriggerClock::Native(DelayClock::EndStep {
                    turn: default_turn,
                }));
            }
            if condition_map.len() == 1 {
                if let Some(turn_raw) = condition_map.get("turn") {
                    let turn = parse_exact_u64(turn_raw, &format!("{path}.turn"))?;
                    return Ok(DelayedTriggerClock::Native(DelayClock::EndStep { turn }));
                }
            }
            Ok(DelayedTriggerClock::UnsupportedWatcher {
                event_kind: event_kind.to_owned(),
                condition_json: condition_json.to_owned(),
            })
        }
        "upkeep" => {
            if condition_map.len() == 2 {
                if let (Some(turn_raw), Some(active_raw)) =
                    (condition_map.get("turn"), condition_map.get("active"))
                {
                    let turn = parse_exact_u64(turn_raw, &format!("{path}.turn"))?;
                    let active_seat = if is_json_null(active_raw) {
                        return Err(malformed(&format!("{path}.active")));
                    } else if active_raw.get().trim().starts_with('"') {
                        let label = parse_exact_string(active_raw, &format!("{path}.active"))?;
                        let index = turn_order
                            .iter()
                            .position(|s| s == &label)
                            .ok_or_else(|| malformed(&format!("{path}.active")))?;
                        SeatId(
                            u16::try_from(index)
                                .map_err(|_| malformed(&format!("{path}.active")))?,
                        )
                    } else {
                        let seat_num = parse_exact_u64(active_raw, &format!("{path}.active"))?;
                        SeatId(
                            u16::try_from(seat_num)
                                .map_err(|_| malformed(&format!("{path}.active")))?,
                        )
                    };
                    return Ok(DelayedTriggerClock::Native(DelayClock::Upkeep {
                        turn,
                        active: active_seat,
                    }));
                }
            }
            Ok(DelayedTriggerClock::UnsupportedWatcher {
                event_kind: event_kind.to_owned(),
                condition_json: condition_json.to_owned(),
            })
        }
        _ => Ok(DelayedTriggerClock::UnsupportedWatcher {
            event_kind: event_kind.to_owned(),
            condition_json: condition_json.to_owned(),
        }),
    }
}

/// Strictly decode `referred_object_ids`, rejecting empty entries and
/// deduplicating duplicates while preserving first-seen order.
fn read_referred_object_ids(
    map: &BTreeMap<String, Box<RawValue>>,
    path: &str,
) -> io::Result<Vec<String>> {
    let Some(raw) = map.get("referred_object_ids") else {
        return Ok(Vec::new());
    };
    let elements = read_raw_array(raw, path)?;
    let mut seen = BTreeSet::new();
    let mut out = Vec::with_capacity(elements.len());
    for elem in elements {
        let id = parse_exact_string(&elem, path)?;
        if id.is_empty() {
            return Err(malformed(path));
        }
        if seen.insert(id.clone()) {
            out.push(id);
        }
    }
    Ok(out)
}

fn read_turn_order(verified: &VerifiedCheckpoint) -> io::Result<Vec<String>> {
    let Some(raw) = verified.state_member("turn_order") else {
        return Ok(Vec::new());
    };
    let elements = read_raw_array(raw, "state.turn_order")?;
    let mut seats = Vec::with_capacity(elements.len());
    for elem in elements {
        let seat = parse_exact_string(&elem, "state.turn_order")?;
        if seat.is_empty() {
            return Err(malformed("state.turn_order"));
        }
        seats.push(seat);
    }
    Ok(seats)
}

fn read_optional_state_u64(verified: &VerifiedCheckpoint, key: &str) -> io::Result<Option<u64>> {
    let Some(raw) = verified.state_member(key) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    parse_exact_u64(raw, &format!("state.{key}")).map(Some)
}

fn read_delayed_trigger(
    raw: &RawValue,
    index: usize,
    turn_order: &[String],
    state_turn_sequence: Option<u64>,
    state_event_sequence: Option<u64>,
) -> io::Result<DelayedTriggerInput> {
    let path = format!("state.delayed_triggers[{index}]");
    let map = read_unique_raw_map(raw, &path)?;
    reject_unknown_keys(&map, DELAYED_TRIGGER_KEYS, &path)?;

    let trigger_id = read_required_nonempty_string(&map, "trigger_id", &format!("{path}.trigger_id"))?;
    let native_id = parse_native_u64_id(&trigger_id).map(DelayedTriggerId);

    let has_ref = map.contains_key("ref");
    let reference = if has_ref {
        read_required_nonempty_string(&map, "ref", &format!("{path}.ref"))?
    } else {
        String::new()
    };

    let controller =
        read_required_nonempty_string(&map, "controller", &format!("{path}.controller"))?;
    if !turn_order.is_empty() && !turn_order.contains(&controller) {
        return Err(malformed(&format!("{path}.controller")));
    }

    let label = match map.get("label") {
        None => String::new(),
        Some(raw) => parse_exact_string(raw, &format!("{path}.label"))?,
    };

    let source_object_id =
        read_optional_nonempty_string(&map, "source_object_id", &format!("{path}.source_object_id"))?;
    let source_logical_object_id = read_optional_nonempty_string(
        &map,
        "source_logical_object_id",
        &format!("{path}.source_logical_object_id"),
    )?;
    if source_object_id.is_none() && source_logical_object_id.is_some() {
        return Err(malformed(&format!("{path}.source_logical_object_id")));
    }

    let event_kind =
        read_required_nonempty_string(&map, "event_kind", &format!("{path}.event_kind"))?;

    let (created_turn_sequence, created_turn_sequence_explicit) =
        match map.get("created_turn_sequence") {
            None => (0, false),
            Some(raw) => (
                parse_exact_u64(raw, &format!("{path}.created_turn_sequence"))?,
                true,
            ),
        };
    if let Some(current_turn) = state_turn_sequence {
        if created_turn_sequence > current_turn {
            return Err(malformed(&format!("{path}.created_turn_sequence")));
        }
    }

    let condition_raw = map
        .get("condition")
        .ok_or_else(|| malformed(&format!("{path}.condition")))?;
    let condition_map = read_unique_raw_map(condition_raw, &format!("{path}.condition"))?;
    let condition_json = condition_raw.get().trim().to_owned();
    let clock = classify_delay_clock(
        &event_kind,
        &condition_map,
        &condition_json,
        turn_order,
        state_turn_sequence.unwrap_or(created_turn_sequence),
        &format!("{path}.condition"),
    )?;

    let stack_template_raw = map
        .get("stack_template")
        .ok_or_else(|| malformed(&format!("{path}.stack_template")))?;
    let _stack_template_map =
        read_unique_raw_map(stack_template_raw, &format!("{path}.stack_template"))?;
    let stack_template_json = stack_template_raw.get().trim().to_owned();

    let (once, once_explicit) = match map.get("once") {
        None => (true, false),
        Some(raw) => (parse_exact_bool(raw, &format!("{path}.once"))?, true),
    };

    let expires_turn_sequence = match map.get("expires_turn_sequence") {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let expires = parse_exact_u64(raw, &format!("{path}.expires_turn_sequence"))?;
            if expires < created_turn_sequence {
                return Err(malformed(&format!("{path}.expires_turn_sequence")));
            }
            if let DelayedTriggerClock::Native(
                DelayClock::EndStep { turn }
                | DelayClock::BeginningCombat { turn }
                | DelayClock::EndOfCombat { turn }
                | DelayClock::Upkeep { turn, .. }
                | DelayClock::AnyUpkeep { turn }
                | DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, .. }
                | DelayClock::SameTurnSpellCast { turn, .. }
                | DelayClock::SameTurnAttack { turn, .. },
            ) = clock
                && expires < turn
            {
                return Err(malformed(&format!("{path}.expires_turn_sequence")));
            }
            Some(expires)
        }
    };

    let (active, active_explicit) = match map.get("active") {
        None => (true, false),
        Some(raw) => (parse_exact_bool(raw, &format!("{path}.active"))?, true),
    };

    let referred_object_ids =
        read_referred_object_ids(&map, &format!("{path}.referred_object_ids"))?;

    let cause = match map.get("cause") {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let cause_id = parse_exact_u64(raw, &format!("{path}.cause"))?;
            if cause_id == 0 {
                return Err(malformed(&format!("{path}.cause")));
            }
            if let Some(last_event) = state_event_sequence {
                if cause_id > last_event {
                    return Err(malformed(&format!("{path}.cause")));
                }
            }
            Some(cause_id)
        }
    };

    Ok(DelayedTriggerInput {
        trigger_id,
        native_id,
        reference,
        has_ref,
        controller,
        label,
        source_object_id,
        source_logical_object_id,
        event_kind,
        condition_json,
        clock,
        stack_template_json,
        once,
        once_explicit,
        created_turn_sequence,
        created_turn_sequence_explicit,
        expires_turn_sequence,
        active,
        active_explicit,
        referred_object_ids,
        cause,
    })
}

fn read_pending_batch(
    raw: &RawValue,
    index: usize,
    previous_trigger_id: &mut TriggerId,
) -> io::Result<PendingTriggerBatchInput> {
    let path = format!("state.pending_trigger_batches[{index}]");
    let map = read_unique_raw_map(raw, &path)?;
    reject_unknown_keys(&map, PENDING_BATCH_KEYS, &path)?;

    let schema_version_raw = map
        .get("schema_version")
        .ok_or_else(|| malformed(&format!("{path}.schema_version")))?;
    let schema_version =
        parse_exact_u64(schema_version_raw, &format!("{path}.schema_version"))?;
    if schema_version != PENDING_BATCH_SCHEMA_VERSION {
        return Err(unsupported(&format!("{path}.schema_version")));
    }

    let batch_id = read_required_nonempty_string(&map, "batch_id", &format!("{path}.batch_id"))?;
    let reference = read_required_nonempty_string(&map, "ref", &format!("{path}.ref"))?;

    let apnap_raw = map
        .get("apnap_order")
        .ok_or_else(|| malformed(&format!("{path}.apnap_order")))?;
    let apnap_elements = read_raw_array(apnap_raw, &format!("{path}.apnap_order"))?;
    if apnap_elements.is_empty() {
        return Err(malformed(&format!("{path}.apnap_order")));
    }
    let mut apnap_order = Vec::with_capacity(apnap_elements.len());
    let mut apnap_index = BTreeMap::new();
    for (seat_pos, elem) in apnap_elements.into_iter().enumerate() {
        let seat = parse_exact_string(&elem, &format!("{path}.apnap_order"))?;
        if seat.is_empty() || apnap_index.insert(seat.clone(), seat_pos).is_some() {
            return Err(malformed(&format!("{path}.apnap_order")));
        }
        apnap_order.push(seat);
    }

    let turn_sequence = parse_exact_u64(
        map.get("turn_sequence")
            .ok_or_else(|| malformed(&format!("{path}.turn_sequence")))?,
        &format!("{path}.turn_sequence"),
    )?;
    let priority_epoch = parse_exact_u64(
        map.get("priority_epoch")
            .ok_or_else(|| malformed(&format!("{path}.priority_epoch")))?,
        &format!("{path}.priority_epoch"),
    )?;
    let placement_started = parse_exact_bool(
        map.get("placement_started")
            .ok_or_else(|| malformed(&format!("{path}.placement_started")))?,
        &format!("{path}.placement_started"),
    )?;
    if index > 0 && placement_started {
        return Err(malformed(&format!("{path}.placement_started")));
    }

    let groups_raw = map
        .get("groups")
        .ok_or_else(|| malformed(&format!("{path}.groups")))?;
    let group_elements = read_raw_array(groups_raw, &format!("{path}.groups"))?;
    if group_elements.is_empty() {
        return Err(malformed(&format!("{path}.groups")));
    }

    let mut groups = Vec::with_capacity(group_elements.len());
    let mut seen_item_refs = BTreeSet::new();
    let mut seen_stack_ids = BTreeSet::new();
    let mut prev_order_key: Option<(bool, usize)> = None;

    for (group_idx, group_raw) in group_elements.into_iter().enumerate() {
        let gpath = format!("{path}.groups[{group_idx}]");
        let gmap = read_unique_raw_map(&group_raw, &gpath)?;
        reject_unknown_keys(&gmap, PENDING_GROUP_KEYS, &gpath)?;

        let controller =
            read_required_nonempty_string(&gmap, "controller", &format!("{gpath}.controller"))?;
        let Some(&seat_pos) = apnap_index.get(&controller) else {
            return Err(malformed(&format!("{gpath}.controller")));
        };
        let second_pass = match gmap.get("second_pass") {
            None => false,
            Some(raw) => parse_exact_bool(raw, &format!("{gpath}.second_pass"))?,
        };
        let order_key = (second_pass, seat_pos);
        if let Some(prev) = prev_order_key {
            if order_key < prev {
                return Err(malformed(&format!("{gpath}.controller")));
            }
        }
        prev_order_key = Some(order_key);

        let items_raw = gmap
            .get("items")
            .ok_or_else(|| malformed(&format!("{gpath}.items")))?;
        let item_elements = read_raw_array(items_raw, &format!("{gpath}.items"))?;
        if item_elements.is_empty() {
            return Err(malformed(&format!("{gpath}.items")));
        }

        let mut items = Vec::with_capacity(item_elements.len());
        for (item_idx, item_raw) in item_elements.into_iter().enumerate() {
            let ipath = format!("{gpath}.items[{item_idx}]");
            let imap = read_unique_raw_map(&item_raw, &ipath)?;
            let is_stock_occurrence = imap
                .keys()
                .any(|k| STOCK_PENDING_TRIGGER_ONLY_KEYS.contains(&k.as_str()));

            let item = if is_stock_occurrence {
                reject_unknown_keys(&imap, STOCK_PENDING_ITEM_KEYS, &ipath)?;
                let stack_id =
                    read_required_nonempty_string(&imap, "stack_id", &format!("{ipath}.stack_id"))?;
                if !seen_stack_ids.insert(stack_id.clone()) {
                    return Err(malformed(&format!("{ipath}.stack_id")));
                }
                let item_ref =
                    read_required_nonempty_string(&imap, "ref", &format!("{ipath}.ref"))?;
                if !seen_item_refs.insert(item_ref.clone()) {
                    return Err(malformed(&format!("{ipath}.ref")));
                }
                let kind =
                    read_required_nonempty_string(&imap, "kind", &format!("{ipath}.kind"))?;
                if !STOCK_TRIGGER_KINDS.contains(&kind.as_str()) {
                    return Err(malformed(&format!("{ipath}.kind")));
                }
                let item_controller = read_required_nonempty_string(
                    &imap,
                    "controller",
                    &format!("{ipath}.controller"),
                )?;
                if item_controller.trim() != item_controller || item_controller != controller {
                    return Err(malformed(&format!("{ipath}.controller")));
                }
                let label =
                    read_required_nonempty_string(&imap, "label", &format!("{ipath}.label"))?;
                for opt_key in [
                    "card_object_id",
                    "source_object_id",
                    "semantic_key",
                    "chosen_face",
                    "default_destination",
                ] {
                    let _ = read_optional_nonempty_string(
                        &imap,
                        opt_key,
                        &format!("{ipath}.{opt_key}"),
                    )?;
                }
                if let Some(notes_raw) = imap.get("notes") {
                    let _ = parse_exact_string(notes_raw, &format!("{ipath}.notes"))?;
                }
                if let Some(x_raw) = imap.get("x_value")
                    && !is_json_null(x_raw)
                {
                    let _ = parse_exact_u64(x_raw, &format!("{ipath}.x_value"))?;
                }
                for list_key in ["targets", "modes"] {
                    if let Some(list_raw) = imap.get(list_key) {
                        let elems = read_raw_array(list_raw, &format!("{ipath}.{list_key}"))?;
                        for elem in elems {
                            let val =
                                parse_exact_string(&elem, &format!("{ipath}.{list_key}"))?;
                            if val.is_empty() {
                                return Err(malformed(&format!("{ipath}.{list_key}")));
                            }
                        }
                    }
                }
                for unique_key in ["visibility", "referred_object_ids"] {
                    if let Some(list_raw) = imap.get(unique_key) {
                        let elems = read_raw_array(list_raw, &format!("{ipath}.{unique_key}"))?;
                        let mut seen = BTreeSet::new();
                        for elem in elems {
                            let val =
                                parse_exact_string(&elem, &format!("{ipath}.{unique_key}"))?;
                            if val.is_empty() || !seen.insert(val) {
                                return Err(malformed(&format!("{ipath}.{unique_key}")));
                            }
                        }
                    }
                }
                let mut trigger_limit = None;
                let mut has_intervening_condition = false;
                let mut intervening_condition_controller = None;
                let mut trigger_target_selection_pending = false;
                let mut trigger_family = TriggerFamily::Standard;
                if let Some(ctx_raw) = imap.get("context") {
                    let ctx_path = format!("{ipath}.context");
                    let ctx_map = read_unique_raw_map(ctx_raw, &ctx_path)?;
                    for ctx_key in [
                        "event",
                        "source_logical_object_id",
                        "source_zone",
                        "one_or_more_aggregation_id",
                    ] {
                        let _ = read_optional_nonempty_string(
                            &ctx_map,
                            ctx_key,
                            &format!("{ctx_path}.{ctx_key}"),
                        )?;
                    }
                    if let Some(ctrl_opt) = read_optional_nonempty_string(
                        &ctx_map,
                        "intervening_condition_controller",
                        &format!("{ctx_path}.intervening_condition_controller"),
                    )? {
                        if !apnap_index.contains_key(&ctrl_opt) {
                            return Err(malformed(&format!(
                                "{ctx_path}.intervening_condition_controller"
                            )));
                        }
                        intervening_condition_controller = Some(ctrl_opt);
                    }
                    if let Some(limit_str) = read_optional_nonempty_string(
                        &ctx_map,
                        "trigger_limit",
                        &format!("{ctx_path}.trigger_limit"),
                    )? {
                        trigger_limit = Some(parse_usage_limit(
                            &limit_str,
                            &format!("{ctx_path}.trigger_limit"),
                        )?);
                    }
                    if let Some(family_str) = read_optional_nonempty_string(
                        &ctx_map,
                        "trigger_family",
                        &format!("{ctx_path}.trigger_family"),
                    )? {
                        trigger_family = TriggerFamily::parse_wire(
                            &family_str,
                            &format!("{ctx_path}.trigger_family"),
                        )?;
                    }
                    if let Some(pending_raw) = ctx_map.get("trigger_target_selection_pending") {
                        trigger_target_selection_pending = parse_exact_bool(
                            pending_raw,
                            &format!("{ctx_path}.trigger_target_selection_pending"),
                        )?;
                    }
                    for obj_key in ["intervening_condition", "additional_trigger_source"] {
                        if let Some(obj_raw) = ctx_map.get(obj_key) {
                            let obj_map =
                                read_unique_raw_map(obj_raw, &format!("{ctx_path}.{obj_key}"))?;
                            if obj_key == "intervening_condition" && !obj_map.is_empty() {
                                has_intervening_condition = true;
                            }
                        }
                    }
                }
                let trigger_id = read_optional_nonempty_string(
                    &imap,
                    "trigger_id",
                    &format!("{ipath}.trigger_id"),
                )?;
                let native_trigger_id = trigger_id
                    .as_deref()
                    .and_then(parse_native_u64_id)
                    .map(TriggerId);
                if let Some(tid) = native_trigger_id {
                    if tid <= *previous_trigger_id {
                        return Err(malformed(&format!("{ipath}.trigger_id")));
                    }
                    *previous_trigger_id = tid;
                }
                let source_object_id = read_optional_nonempty_string(
                    &imap,
                    "source_object_id",
                    &format!("{ipath}.source_object_id"),
                )?;
                let semantic_key = read_optional_nonempty_string(
                    &imap,
                    "semantic_key",
                    &format!("{ipath}.semantic_key"),
                )?;
                PendingTriggerItemInput {
                    reference: item_ref,
                    trigger_id,
                    native_trigger_id,
                    label: Some(label),
                    stack_id: Some(stack_id),
                    kind: Some(kind),
                    controller: Some(item_controller),
                    source_object_id,
                    semantic_key,
                    trigger_limit,
                    has_intervening_condition,
                    intervening_condition_controller,
                    trigger_target_selection_pending,
                    trigger_family,
                    stock_payload_json: Some(item_raw.get().trim().to_owned()),
                }
            } else {
                reject_unknown_keys(&imap, PENDING_ITEM_KEYS, &ipath)?;
                let item_ref =
                    read_required_nonempty_string(&imap, "ref", &format!("{ipath}.ref"))?;
                if !seen_item_refs.insert(item_ref.clone()) {
                    return Err(malformed(&format!("{ipath}.ref")));
                }
                let trigger_id = read_optional_nonempty_string(
                    &imap,
                    "trigger_id",
                    &format!("{ipath}.trigger_id"),
                )?;
                let native_trigger_id = trigger_id
                    .as_deref()
                    .and_then(parse_native_u64_id)
                    .map(TriggerId);
                if let Some(tid) = native_trigger_id {
                    if tid <= *previous_trigger_id {
                        return Err(malformed(&format!("{ipath}.trigger_id")));
                    }
                    *previous_trigger_id = tid;
                }
                let label = match imap.get("label") {
                    None => None,
                    Some(raw) if is_json_null(raw) => None,
                    Some(raw) => Some(parse_exact_string(raw, &format!("{ipath}.label"))?),
                };
                PendingTriggerItemInput {
                    reference: item_ref,
                    trigger_id,
                    native_trigger_id,
                    label,
                    stack_id: None,
                    kind: None,
                    controller: None,
                    source_object_id: None,
                    semantic_key: None,
                    trigger_limit: None,
                    has_intervening_condition: false,
                    intervening_condition_controller: None,
                    trigger_target_selection_pending: false,
                    trigger_family: TriggerFamily::Standard,
                    stock_payload_json: None,
                }
            };
            items.push(item);
        }

        groups.push(PendingTriggerGroupInput {
            controller,
            second_pass,
            items,
        });
    }

    Ok(PendingTriggerBatchInput {
        batch_id,
        reference,
        apnap_order,
        groups,
        turn_sequence,
        priority_epoch,
        placement_started,
        schema_version,
    })
}

/// Strictly decode and validate all 16 `triggers` continuation fields from a
/// `VerifiedCheckpoint` without mutating any state or introducing defaults for
/// invalid wire data.
pub(crate) fn read_triggers(verified: &VerifiedCheckpoint) -> io::Result<TriggersAdmissionInput> {
    let turn_order = read_turn_order(verified)?;
    let state_turn_sequence = read_optional_state_u64(verified, "turn_sequence")?;
    let state_event_sequence = read_optional_state_u64(verified, "event_sequence")?;

    let (delayed_triggers_present, delayed_triggers) =
        match verified.state_member(DELAYED_TRIGGERS_KEY) {
            None => (false, Vec::new()),
            Some(raw) => {
                let elements = read_raw_array(raw, "state.delayed_triggers")?;
                let mut seen_ids = BTreeSet::new();
                let mut seen_refs = BTreeSet::new();
                let mut previous_native_id = DelayedTriggerId(0);
                let mut decoded = Vec::with_capacity(elements.len());
                for (index, elem) in elements.into_iter().enumerate() {
                    let entry = read_delayed_trigger(
                        &elem,
                        index,
                        &turn_order,
                        state_turn_sequence,
                        state_event_sequence,
                    )?;
                    if !seen_ids.insert(entry.trigger_id.clone()) {
                        return Err(malformed(&format!(
                            "state.delayed_triggers[{index}].trigger_id"
                        )));
                    }
                    if entry.has_ref && !seen_refs.insert(entry.reference.clone()) {
                        return Err(malformed(&format!("state.delayed_triggers[{index}].ref")));
                    }
                    if let Some(native_id) = entry.native_id {
                        if native_id <= previous_native_id {
                            return Err(malformed(&format!(
                                "state.delayed_triggers[{index}].trigger_id"
                            )));
                        }
                        previous_native_id = native_id;
                    }
                    decoded.push(entry);
                }
                (true, decoded)
            }
        };

    let (pending_batches_present, pending_trigger_batches) =
        match verified.state_member(PENDING_TRIGGER_BATCHES_KEY) {
            None => (false, Vec::new()),
            Some(raw) => {
                let elements = read_raw_array(raw, "state.pending_trigger_batches")?;
                let mut seen_batch_ids = BTreeSet::new();
                let mut seen_batch_refs = BTreeSet::new();
                let mut previous_trigger_id = TriggerId(0);
                let mut decoded = Vec::with_capacity(elements.len());
                for (index, elem) in elements.into_iter().enumerate() {
                    let batch = read_pending_batch(&elem, index, &mut previous_trigger_id)?;
                    if !seen_batch_ids.insert(batch.batch_id.clone()) {
                        return Err(malformed(&format!(
                            "state.pending_trigger_batches[{index}].batch_id"
                        )));
                    }
                    if !seen_batch_refs.insert(batch.reference.clone()) {
                        return Err(malformed(&format!(
                            "state.pending_trigger_batches[{index}].ref"
                        )));
                    }
                    decoded.push(batch);
                }
                (true, decoded)
            }
        };

    Ok(TriggersAdmissionInput {
        delayed_triggers_present,
        delayed_triggers,
        pending_batches_present,
        pending_trigger_batches,
    })
}
