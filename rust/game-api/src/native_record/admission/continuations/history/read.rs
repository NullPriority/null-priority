//! Strict saved-game v3 read-side admission validator for the 15 `history`
//! fields:
//! - `GameState.events`
//! - `GameConfig.trace_level`
//! - `Event.revision`
//! - `Event.turn_sequence` (JSON key `"turn"`)
//! - `Event.active_player`
//! - `Event.phase`
//! - `Event.step`
//! - `Event.actor`
//! - `Event.code`
//! - `Event.summary`
//! - `Event.details`
//! - `Event.visibility`
//! - `Event.importance`
//! - `Event.changed_objects`
//! - `Event.changed_players`
//!
//! Reuses `crate::record_event::{GameEvent, TraceLevel}` and `admission/mod.rs`
//! codecs without inventing a parallel event store. Non-standard `trace_level`
//! values (`"minimal"`, `"debug"`) and unmodeled native `events::Event`
//! metadata fail closed with `io::ErrorKind::Unsupported`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::events::{
    Event, EventId, EventKind, EventTimePhase, EventTimeStamp,
};
use _quorune_rules_native::game::scheduler::{SchedulerEvent, Step as SchedulerStep};
use serde_json::{Map, Value, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_i64, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};
use crate::record_event::{GameEvent, TraceLevel};

/// Event codes omitted at `trace_level == "standard"` (`quorune/record.py`).
pub(crate) const STANDARD_OMIT_CODES: &[&str] = &[
    "decision.response",
    "mana.empty",
    "permanent.untap",
    "priority.pass",
    "step.begin",
    "turn.cleanup",
];

/// Event codes omitted at `trace_level == "minimal"` (`quorune/record.py`).
pub(crate) const MINIMAL_OMIT_CODES: &[&str] = &[
    "card.draw",
    "card.draw.private",
    "decision.response",
    "draw.skip",
    "library.shuffle",
    "mana.ability",
    "mana.empty",
    "mana.produce",
    "permanent.untap",
    "priority.pass",
    "step.begin",
    "turn.cleanup",
    "zone.move",
];

/// Event codes whose `summary` is retained on public activity rows at
/// `trace_level == "standard"` (`quorune/record.py:147-149`).
pub(crate) const STANDARD_ACTIVITY_SUMMARY_CODES: &[&str] = &[
    "land.play",
    "stack.activate",
    "stack.cast",
    "stack.copy",
    "stack.counter",
    "stack.resolve",
    "stack.trigger",
    "turn.begin",
];

/// Required/private event codes that must carry an explicit non-empty
/// `visibility` audience list so hidden information never leaks.
pub(crate) const PRIVATE_EVENT_CODES: &[&str] = &["card.draw.private"];

/// Validated read-side admission payload for the `history` field family.
/// Holds the decoded `crate::record_event::GameEvent` receipts directly rather
/// than introducing a parallel event type.
pub(crate) struct HistoryAdmissionInput {
    pub(crate) trace_level: TraceLevel,
    pub(crate) events: Vec<GameEvent>,
    pub(crate) event_sequence: u64,
    pub(crate) seats: Vec<String>,
}

/// Strictly parse `config.trace_level` as one of `"minimal"`, `"standard"`, or
/// `"debug"`. Wrong JSON types return `InvalidData`; unknown strings return
/// `Unsupported`.
pub(crate) fn parse_trace_level(raw: &RawValue, path: &str) -> io::Result<TraceLevel> {
    let text = parse_exact_string(raw, path)?;
    match text.as_str() {
        "minimal" => Ok(TraceLevel::Minimal),
        "standard" => Ok(TraceLevel::Standard),
        "debug" => Ok(TraceLevel::Debug),
        _ => Err(unsupported(path)),
    }
}

/// Canonical lowercase string form of `TraceLevel`.
pub(crate) const fn trace_level_as_str(level: TraceLevel) -> &'static str {
    match level {
        TraceLevel::Minimal => "minimal",
        TraceLevel::Standard => "standard",
        TraceLevel::Debug => "debug",
    }
}

/// Reject any `trace_level` other than `"standard"` with `Unsupported` until
/// parent `native_record.rs` and `GameEvent::trace_row` widen support.
pub(crate) fn require_standard_trace_level(level: TraceLevel, path: &str) -> io::Result<()> {
    match level {
        TraceLevel::Standard => Ok(()),
        TraceLevel::Minimal | TraceLevel::Debug => Err(unsupported(path)),
    }
}

/// Validate a single `GameEvent` receipt against monotonic `event_id` ordering,
/// known seat labels, and private-event audience requirements.
pub(crate) fn validate_event_receipt(
    event: &GameEvent,
    expected_prev_id: Option<u64>,
    seats: &[&str],
) -> io::Result<()> {
    if event.id == 0 {
        return Err(malformed("state.events.id"));
    }
    if let Some(prev) = expected_prev_id
        && event.id <= prev
    {
        return Err(malformed("state.events.id"));
    }
    if event.code.is_empty() || event.code.trim() != event.code {
        return Err(malformed("state.events.code"));
    }
    if let Some(active) = event.active_player.as_deref() {
        validate_seat_label(active, seats, "state.events.active_player")?;
    }
    if let Some(actor) = event.actor.as_deref() {
        validate_seat_label(actor, seats, "state.events.actor")?;
    }
    for player in &event.changed_players {
        validate_seat_label(player, seats, "state.events.changed_players")?;
    }
    let is_private = PRIVATE_EVENT_CODES.contains(&event.code.as_str());
    for audience in &event.visibility {
        if audience.is_empty() || audience.trim() != audience {
            return Err(malformed("state.events.visibility"));
        }
        if audience == "spectator" {
            if is_private {
                return Err(malformed("state.events.visibility"));
            }
        } else {
            validate_seat_label(audience, seats, "state.events.visibility")?;
        }
    }
    if is_private && event.visibility.is_empty() {
        return Err(malformed("state.events.visibility"));
    }
    Ok(())
}

/// Validate an ordered sequence of `GameEvent` receipts: strict monotonic
/// `id > 0`, monotonic non-decreasing `revision` and `turn`, consistent
/// `(phase, step)` labels, and per-event audience/seat invariants. Returns the
/// last `event_id` if non-empty.
pub(crate) fn validate_event_receipt_sequence(
    events: &[GameEvent],
    expected_prev_id: Option<u64>,
    seats: &[&str],
) -> io::Result<Option<u64>> {
    let mut prev_id = expected_prev_id;
    let mut prev_revision: Option<u64> = None;
    let mut prev_turn: Option<u64> = None;
    for event in events {
        validate_event_receipt(event, prev_id, seats)?;
        validate_event_phase_step(&event.phase, &event.step, "state.events.step")?;
        if let Some(rev) = prev_revision
            && event.revision < rev
        {
            return Err(malformed("state.events.revision"));
        }
        if let Some(turn) = prev_turn
            && event.turn < turn
        {
            return Err(malformed("state.events.turn"));
        }
        prev_id = Some(event.id);
        prev_revision = Some(event.revision);
        prev_turn = Some(event.turn);
    }
    Ok(prev_id)
}

/// Validate a non-empty `(phase, step)` pair against the closed turn structure,
/// accepting legacy `"main"` / `"end_step"` / `"first_strike_damage"` wire aliases.
pub(crate) fn validate_event_phase_step(phase: &str, step: &str, path: &str) -> io::Result<()> {
    if phase.is_empty() && step.is_empty() {
        return Ok(());
    }
    if phase.is_empty() || step.is_empty() {
        return Err(malformed(path));
    }
    let valid = match phase {
        "opening" => step == "opening",
        "beginning" => matches!(step, "untap" | "upkeep" | "draw"),
        "precombat_main" => matches!(step, "precombat_main" | "main"),
        "combat" => matches!(
            step,
            "beginning_combat"
                | "declare_attackers"
                | "declare_blockers"
                | "first_strike_damage"
                | "combat_damage"
                | "end_combat"
        ),
        "postcombat_main" => matches!(step, "postcombat_main" | "main"),
        "ending" => matches!(step, "end" | "end_step" | "cleanup"),
        _ => false,
    };
    if !valid {
        return Err(malformed(path));
    }
    Ok(())
}

/// Map a native `scheduler::Step` to its authoritative `EventTimePhase`,
/// matching `rules-runtime::game::events::event_time_index`.
pub(crate) const fn expected_event_time_phase(step: SchedulerStep) -> EventTimePhase {
    match step {
        SchedulerStep::Opening => EventTimePhase::Setup,
        SchedulerStep::Untap | SchedulerStep::Upkeep | SchedulerStep::Draw => {
            EventTimePhase::Beginning
        }
        SchedulerStep::PrecombatMain => EventTimePhase::PrecombatMain,
        SchedulerStep::BeginningCombat
        | SchedulerStep::DeclareAttackers
        | SchedulerStep::DeclareBlockers
        | SchedulerStep::CombatDamage
        | SchedulerStep::EndCombat => EventTimePhase::Combat,
        SchedulerStep::PostcombatMain => EventTimePhase::PostcombatMain,
        SchedulerStep::End | SchedulerStep::Cleanup => EventTimePhase::Ending,
    }
}

/// Strictly validate `event_time_index` turn/step/occurrence consistency across
/// a native event journal:
/// - Every journal row has an exact matching stamp in `stamps`, and no orphan
///   stamps exist outside `events`.
/// - `stamp.phase` equals `expected_event_time_phase(stamp.step)`.
/// - `stamp.revision` is monotonically non-decreasing.
/// - `TurnBegan` increments `turn` strictly by 1 and sets `active_player`.
/// - `StepBegan` matches the active turn, forbids `Step::Opening`, and
///   increments `step_occurrence` strictly by 1.
/// - The final accumulated `step_occurrence` equals `final_step_occurrence`.
pub(crate) fn validate_event_time_index_consistency(
    events: &[Event],
    stamps: &BTreeMap<EventId, EventTimeStamp>,
    final_step_occurrence: u64,
) -> io::Result<()> {
    if stamps.len() != events.len() {
        return Err(malformed("state.event_time_index"));
    }

    let mut seen_ids = BTreeSet::new();
    let mut turn = 0_u64;
    let mut active = None;
    let mut step = SchedulerStep::Opening;
    let mut occurrence = 0_u64;
    let mut prev_revision: Option<u64> = None;

    for row in events {
        if row.id.0 == 0 || !seen_ids.insert(row.id) {
            return Err(malformed("state.events.id"));
        }
        let stamp = stamps
            .get(&row.id)
            .ok_or_else(|| malformed("state.event_time_index"))?;
        if stamp.phase != expected_event_time_phase(stamp.step) {
            return Err(malformed("state.event_time_index.phase"));
        }
        if let Some(prev_rev) = prev_revision
            && stamp.revision < prev_rev
        {
            return Err(malformed("state.event_time_index.revision"));
        }
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active: owner, number }) => {
                if turn.checked_add(1) != Some(number) {
                    return Err(malformed("state.event_time_index.turn"));
                }
                turn = number;
                active = Some(owner);
            }
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: owner,
                step: entered,
            }) => {
                if active != Some(owner) || entered == SchedulerStep::Opening {
                    return Err(malformed("state.event_time_index.step"));
                }
                step = entered;
                occurrence = occurrence
                    .checked_add(1)
                    .ok_or_else(|| malformed("state.event_time_index.step_occurrence"))?;
            }
            _ => {}
        }
        if (
            stamp.turn_sequence,
            stamp.active_player,
            stamp.step,
            stamp.step_occurrence,
        ) != (turn, active, step, occurrence)
        {
            return Err(malformed("state.event_time_index"));
        }
        prev_revision = Some(stamp.revision);
    }

    if occurrence != final_step_occurrence {
        return Err(malformed("state.event_time_index.step_occurrence"));
    }
    Ok(())
}

/// Audience check for a `GameEvent`. Empty `visibility` is public (visible to
/// every viewer); non-empty `visibility` restricts delivery strictly to listed
/// seat labels (or `"spectator"` for spectator view). Private event codes in
/// `PRIVATE_EVENT_CODES` are never delivered to `"spectator"` or with empty
/// visibility.
pub(crate) fn visible_to(event: &GameEvent, viewer: &str) -> bool {
    if PRIVATE_EVENT_CODES.contains(&event.code.as_str()) {
        if viewer == "spectator" || event.visibility.is_empty() {
            return false;
        }
        return event.visibility.iter().any(|entry| entry == viewer);
    }
    if event.visibility.is_empty() {
        return true;
    }
    event.visibility.iter().any(|entry| entry == viewer)
}

/// Return borrowed references to only the events visible to `viewer`.
pub(crate) fn filter_visible_events<'a>(events: &'a [GameEvent], viewer: &str) -> Vec<&'a GameEvent> {
    events
        .iter()
        .filter(|event| visible_to(event, viewer))
        .collect()
}

/// Python-parity `summary` retention check (`quorune/record.py:147-149`),
/// including the `public_activity` condition for `trace_level == "standard"`.
pub(crate) fn should_keep_summary(event: &GameEvent, level: TraceLevel) -> bool {
    if matches!(level, TraceLevel::Debug) || event.details.is_empty() {
        return true;
    }
    matches!(level, TraceLevel::Standard)
        && STANDARD_ACTIVITY_SUMMARY_CODES.contains(&event.code.as_str())
        && (event.visibility.is_empty() || event.visibility.iter().any(|v| v == "spectator"))
}

/// Return `Unsupported` when a `GameEvent` carries metadata that native
/// `rules_runtime::game::events::Event` (`{ id, cause, kind }`) does not yet
/// model losslessly, rather than silently dropping it or inventing a parallel
/// event store.
pub(crate) fn ensure_native_event_metadata_supported(
    event: &GameEvent,
    path: &str,
) -> io::Result<()> {
    if event.revision != 0
        || event.turn != 0
        || event.active_player.is_some()
        || !event.phase.is_empty()
        || !event.step.is_empty()
        || !event.summary.is_empty()
        || event.importance != 1
        || !event.changed_objects.is_empty()
        || !event.changed_players.is_empty()
        || !event.visibility.is_empty()
    {
        return Err(unsupported(path));
    }
    Ok(())
}

/// Read and strictly validate all 15 `history` fields from a
/// `VerifiedCheckpoint`. Accepts all stock `trace_level` values (`"minimal"`,
/// `"standard"`, `"debug"`); live-projector callers that only support
/// `"standard"` should invoke `require_standard_trace_level` explicitly.
pub(crate) fn read_history(verified: &VerifiedCheckpoint) -> io::Result<HistoryAdmissionInput> {
    let trace_level = read_config_trace_level(verified)?;
    let seats = read_known_seats(verified)?;
    let seat_refs: Vec<&str> = seats.iter().map(String::as_str).collect();
    let events = read_events_array(verified, &seat_refs)?;
    let last_id = events.last().map(|event| event.id).unwrap_or(0);
    let event_sequence = match verified.state_member("event_sequence") {
        None => last_id,
        Some(raw) if is_json_null(raw) => return Err(malformed("state.event_sequence")),
        Some(raw) => {
            let seq = parse_exact_u64(raw, "state.event_sequence")?;
            if seq < last_id {
                return Err(malformed("state.event_sequence"));
            }
            seq
        }
    };
    Ok(HistoryAdmissionInput {
        trace_level,
        events,
        event_sequence,
        seats,
    })
}

fn read_config_trace_level(verified: &VerifiedCheckpoint) -> io::Result<TraceLevel> {
    let Some(config_raw) = verified.state_member("config") else {
        return Ok(TraceLevel::Standard);
    };
    if is_json_null(config_raw) {
        return Err(malformed("state.config"));
    }
    let config = read_unique_raw_map(config_raw, "state.config")?;
    match config.get("trace_level").map(Box::as_ref) {
        None => Ok(TraceLevel::Standard),
        Some(raw) if is_json_null(raw) => Err(malformed("config.trace_level")),
        Some(raw) => parse_trace_level(raw, "config.trace_level"),
    }
}

fn read_known_seats(verified: &VerifiedCheckpoint) -> io::Result<Vec<String>> {
    let Some(players_raw) = verified.state_member("players") else {
        return Ok(Vec::new());
    };
    if is_json_null(players_raw) {
        return Err(malformed("state.players"));
    }
    let players = read_unique_raw_map(players_raw, "state.players")?;
    let mut seats = BTreeSet::new();
    for seat in players.into_keys() {
        if seat.is_empty() || seat.trim() != seat {
            return Err(malformed("state.players"));
        }
        seats.insert(seat);
    }
    Ok(seats.into_iter().collect())
}

fn read_events_array(
    verified: &VerifiedCheckpoint,
    seats: &[&str],
) -> io::Result<Vec<GameEvent>> {
    let Some(events_raw) = verified.state_member("events") else {
        return Ok(Vec::new());
    };
    if is_json_null(events_raw) {
        return Err(malformed("state.events"));
    }
    let text = events_raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed("state.events"));
    }
    let items: Vec<Box<RawValue>> =
        serde_json::from_str(text).map_err(|_| malformed("state.events"))?;
    let mut events = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let path = format!("state.events[{idx}]");
        events.push(decode_event_receipt(item.as_ref(), &path)?);
    }
    validate_event_receipt_sequence(&events, None, seats)?;
    Ok(events)
}

fn decode_event_receipt(raw: &RawValue, path: &str) -> io::Result<GameEvent> {
    let map = read_unique_raw_map(raw, path)?;
    let id = read_required_u64(&map, "id", path)?;
    let revision = read_optional_u64(&map, "revision", path, 0)?;
    let turn = read_optional_u64(&map, "turn", path, 0)?;
    let active_player = read_optional_nullable_string(&map, "active_player", path)?;
    let phase = read_optional_string(&map, "phase", path)?;
    let step = read_optional_string(&map, "step", path)?;
    let actor = read_optional_nullable_string(&map, "actor", path)?;
    let code = read_required_string(&map, "code", path)?;
    let summary = read_optional_string(&map, "summary", path)?;
    let details = read_optional_object_map(&map, "details", path)?;
    let visibility = read_optional_string_vec(&map, "visibility", path)?;
    let importance = read_optional_i64(&map, "importance", path, 1)?;
    let changed_objects = read_optional_string_vec(&map, "changed_objects", path)?;
    let changed_players = read_optional_string_vec(&map, "changed_players", path)?;

    Ok(GameEvent {
        id,
        revision,
        turn,
        active_player,
        phase,
        step,
        actor,
        code,
        details,
        visibility,
        importance,
        changed_objects,
        changed_players,
        summary,
    })
}

fn validate_seat_label(label: &str, seats: &[&str], path: &str) -> io::Result<()> {
    if label.is_empty() || label.trim() != label {
        return Err(malformed(path));
    }
    if !seats.is_empty() && !seats.contains(&label) {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_required_u64(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<u64> {
    let path = format!("{base}.{key}");
    let raw = map.get(key).map(Box::as_ref).ok_or_else(|| malformed(&path))?;
    parse_exact_u64(raw, &path)
}

fn read_optional_u64(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
    default: u64,
) -> io::Result<u64> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(default);
    };
    let path = format!("{base}.{key}");
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    parse_exact_u64(raw, &path)
}

fn read_optional_i64(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
    default: i64,
) -> io::Result<i64> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(default);
    };
    let path = format!("{base}.{key}");
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    parse_exact_i64(raw, &path)
}

fn read_required_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<String> {
    let path = format!("{base}.{key}");
    let raw = map.get(key).map(Box::as_ref).ok_or_else(|| malformed(&path))?;
    parse_exact_string(raw, &path)
}

fn read_optional_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<String> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(String::new());
    };
    let path = format!("{base}.{key}");
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    parse_exact_string(raw, &path)
}

fn read_optional_nullable_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<Option<String>> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let path = format!("{base}.{key}");
    Ok(Some(parse_exact_string(raw, &path)?))
}

fn read_optional_object_map(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<Map<String, Value>> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(Map::new());
    };
    let path = format!("{base}.{key}");
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let text = raw.get().trim();
    if !text.starts_with('{') {
        return Err(malformed(&path));
    }
    let _ = read_unique_raw_map(raw, &path)?;
    serde_json::from_str::<Map<String, Value>>(text).map_err(|_| malformed(&path))
}

fn read_optional_string_vec(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    base: &str,
) -> io::Result<Vec<String>> {
    let Some(raw) = map.get(key).map(Box::as_ref) else {
        return Ok(Vec::new());
    };
    let path = format!("{base}.{key}");
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(&path));
    }
    let items: Vec<Box<RawValue>> = serde_json::from_str(text).map_err(|_| malformed(&path))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        out.push(parse_exact_string(item.as_ref(), &item_path)?);
    }
    Ok(out)
}
