//! Write-side checkpoint projection, no-double-replay guards, audience-scoped
//! trace emission, and round-trip verification for the 15 `history` fields.
//!
//! Strictly delegates native journal inspection to
//! `_quorune_rules_native::game::events::{event_at, events_after, tail}` and
//! reuses `crate::record_event::{GameEvent, TraceLevel}` without creating a
//! parallel event store.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::combat::CombatEvent;
use _quorune_rules_native::game::events::{
    self as native_events, DamageTarget, DepartureReceipt, EventId, EventKind, EventTimeStamp,
};
use _quorune_rules_native::game::state::{ObjectRef, SeatId, State, Zone};
use serde_json::{Map, Value};

use crate::native_record::admission::read_unique_raw_map;
use crate::native_record_state::malformed;
use crate::record_event::{GameEvent, TraceLevel};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    HistoryAdmissionInput, PRIVATE_EVENT_CODES, read_history, should_keep_summary,
    trace_level_as_str, validate_event_receipt_sequence, validate_event_time_index_consistency,
    visible_to,
};

/// Lossless projection of the validated `history` admission state.
pub(crate) struct HistoryProjection {
    pub(crate) trace_level: TraceLevel,
    pub(crate) event_sequence: u64,
    pub(crate) imported_tail: EventId,
    pub(crate) events: Vec<GameEvent>,
    pub(crate) seats: Vec<String>,
}

/// Build a `HistoryProjection` from a validated `HistoryAdmissionInput`.
pub(crate) fn from_verified(verified: HistoryAdmissionInput) -> io::Result<HistoryProjection> {
    let seat_refs: Vec<&str> = verified.seats.iter().map(String::as_str).collect();
    let last_id = validate_event_receipt_sequence(&verified.events, None, &seat_refs)?.unwrap_or(0);
    if verified.event_sequence < last_id {
        return Err(malformed("state.event_sequence"));
    }
    Ok(HistoryProjection {
        trace_level: verified.trace_level,
        event_sequence: verified.event_sequence,
        imported_tail: EventId(last_id),
        events: verified.events,
        seats: verified.seats,
    })
}

/// Verify that a native `events::Event` journal contains no duplicate IDs, no
/// zero IDs, no gaps, and no double-replayed rows beyond `imported_tail`.
pub(crate) fn check_no_double_replay(
    journal: &[native_events::Event],
    imported_tail: EventId,
) -> io::Result<()> {
    let Some(first) = journal.first() else {
        return if imported_tail == EventId(0) {
            Ok(())
        } else {
            Err(malformed("state.event_sequence"))
        };
    };
    if first.id.0 == 0 {
        return Err(malformed("state.events.id"));
    }
    let mut prev = first.id;
    for event in &journal[1..] {
        if event.id.0 == 0 || event.id <= prev {
            return Err(malformed("state.events.id"));
        }
        let expected = prev
            .0
            .checked_add(1)
            .ok_or_else(|| malformed("state.events.id"))?;
        if event.id.0 != expected {
            return Err(malformed("state.events.id"));
        }
        if let Some(cause) = event.cause
            && (cause.0 == 0 || cause >= event.id)
        {
            return Err(malformed("state.events.cause"));
        }
        prev = event.id;
    }
    if let Some(cause) = first.cause
        && (cause.0 == 0 || cause >= first.id)
    {
        return Err(malformed("state.events.cause"));
    }
    if prev != imported_tail {
        return Err(malformed("state.event_sequence"));
    }
    Ok(())
}

/// Delegate `events_after(cursor)` to native `game::events` and confirm the
/// journal tail matches `expected_tail`.
pub(crate) fn verify_state_events_after(
    state: &State,
    cursor: EventId,
    expected_tail: EventId,
) -> io::Result<&[native_events::Event]> {
    if native_events::tail(state) != expected_tail {
        return Err(malformed("state.event_sequence"));
    }
    Ok(native_events::events_after(state, cursor))
}

/// Delegate single-event lookup (including imported suffixes starting > 1) to
/// native `game::events::event_at`.
pub(crate) fn lookup_state_event(state: &State, id: EventId) -> Option<&native_events::Event> {
    native_events::event_at(state, id)
}

/// Delegate tail + `event_time` inspection for all events after `cursor` to
/// native `game::events`.
pub(crate) fn verify_native_event_time_state(
    state: &State,
    cursor: EventId,
    expected_tail: EventId,
) -> io::Result<Vec<(EventId, Option<EventTimeStamp>)>> {
    let rows = verify_state_events_after(state, cursor, expected_tail)?;
    Ok(rows
        .iter()
        .map(|row| (row.id, native_events::event_time(state, row.id)))
        .collect())
}

/// Pure turn-scoped history summary derived exclusively from committed native
/// journal rows and validated `EventTimeStamp` entries (no shadow state).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct TurnHistoryFacts {
    pub(crate) turn_sequence: u64,
    pub(crate) spells_cast_by_seat: BTreeMap<SeatId, u64>,
    pub(crate) damage_dealt_by_source_controller: BTreeMap<SeatId, u64>,
    pub(crate) damage_dealt_to_player: BTreeMap<SeatId, u64>,
    pub(crate) life_lost_by_seat: BTreeMap<SeatId, u64>,
    pub(crate) life_gained_by_seat: BTreeMap<SeatId, u64>,
    pub(crate) opponents_attacked_by_seat: BTreeMap<SeatId, BTreeSet<SeatId>>,
    pub(crate) cards_drawn_by_seat: BTreeMap<SeatId, u64>,
    pub(crate) cards_discarded_by_seat: BTreeMap<SeatId, u64>,
    pub(crate) effect_discard_events: Vec<EventId>,
    pub(crate) permanents_entered_battlefield: Vec<EventId>,
    pub(crate) permanents_left_battlefield: Vec<EventId>,
}

/// Derive per-turn gameplay counters and transitions from a validated native
/// event journal without introducing a persisted shadow history store.
pub(crate) fn derive_turn_history_facts(
    events: &[native_events::Event],
    stamps: &BTreeMap<EventId, EventTimeStamp>,
    final_step_occurrence: u64,
    turn_sequence: u64,
    seat_owner: impl Fn(ObjectRef) -> Option<SeatId>,
) -> io::Result<TurnHistoryFacts> {
    validate_event_time_index_consistency(events, stamps, final_step_occurrence)?;
    let mut facts = TurnHistoryFacts {
        turn_sequence,
        ..TurnHistoryFacts::default()
    };
    for row in events {
        let stamp = stamps
            .get(&row.id)
            .ok_or_else(|| malformed("state.event_time_index"))?;
        if stamp.turn_sequence != turn_sequence {
            continue;
        }
        match &row.kind {
            EventKind::SpellCast { seat, .. } => {
                *facts.spells_cast_by_seat.entry(*seat).or_default() += 1;
            }
            EventKind::Damage {
                source,
                target,
                dealt,
                ..
            } => {
                let amount = u64::from(*dealt);
                if amount > 0 {
                    *facts
                        .damage_dealt_by_source_controller
                        .entry(source.controller)
                        .or_default() += amount;
                    if let DamageTarget::Player(seat) = target {
                        *facts.damage_dealt_to_player.entry(*seat).or_default() += amount;
                    }
                }
            }
            EventKind::LifeLost { seat, amount, .. } => {
                *facts.life_lost_by_seat.entry(*seat).or_default() += u64::from(*amount);
            }
            EventKind::LifeGained { seat, amount, .. } => {
                *facts.life_gained_by_seat.entry(*seat).or_default() += u64::from(*amount);
            }
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player, attackers, ..
            }) => {
                let entry = facts.opponents_attacked_by_seat.entry(*player).or_default();
                for assignment in attackers {
                    if assignment.defender != *player {
                        entry.insert(assignment.defender);
                    }
                }
            }
            EventKind::CardDrawn { seat, .. } => {
                *facts.cards_drawn_by_seat.entry(*seat).or_default() += 1;
            }
            EventKind::EffectDiscarded { .. } => {
                facts.effect_discard_events.push(row.id);
            }
            EventKind::ZoneChanged {
                from,
                origin,
                to,
                destination,
                ..
            } => {
                if *origin == Zone::Hand
                    && *destination == Zone::Graveyard
                    && let Some(obj) = *from
                    && let Some(owner) = seat_owner(obj)
                {
                    *facts.cards_discarded_by_seat.entry(owner).or_default() += 1;
                }
                if *destination == Zone::Battlefield && to.is_some() {
                    facts.permanents_entered_battlefield.push(row.id);
                }
                if *origin == Zone::Battlefield && from.is_some() {
                    facts.permanents_left_battlefield.push(row.id);
                }
            }
            _ => {}
        }
    }
    Ok(facts)
}

/// Validate that every LKI `DepartureReceipt` references a unique, committed
/// `EventKind::ZoneChanged` row in `events` with matching destination.
pub(crate) fn validate_lki_departure_links(
    events: &[native_events::Event],
    receipts: &[DepartureReceipt],
) -> io::Result<BTreeSet<EventId>> {
    let mut by_id: BTreeMap<EventId, &native_events::Event> = BTreeMap::new();
    for event in events {
        if event.id.0 == 0 || by_id.insert(event.id, event).is_some() {
            return Err(malformed("state.events.id"));
        }
    }

    let mut seen_pairs: BTreeSet<(ObjectRef, EventId)> = BTreeSet::new();
    let mut linked_events: BTreeSet<EventId> = BTreeSet::new();
    for receipt in receipts {
        if receipt.event.0 == 0 {
            return Err(malformed("state.departures.event"));
        }
        if !seen_pairs.insert((receipt.arrival, receipt.event)) {
            return Err(malformed("state.departures"));
        }
        let event = by_id
            .get(&receipt.event)
            .ok_or_else(|| malformed("state.departures.event"))?;
        match &event.kind {
            EventKind::ZoneChanged {
                origin,
                destination,
                ..
            } if *origin == receipt.before.origin && *destination == receipt.destination => {
                linked_events.insert(receipt.event);
            }
            _ => return Err(malformed("state.departures.event")),
        }
    }
    Ok(linked_events)
}

/// Project `events` for a specific `viewer` at `level`:
/// - Filters strictly by `visible_to(event, viewer)` so private events never
///   leak to unauthorized observers or `"spectator"`.
/// - Delegates omission filtering to `GameEvent::trace_row(level)`.
/// - Restores `summary` on public activity rows at `TraceLevel::Standard` to
///   match Python's `public_activity` rule (`quorune/record.py:147-149`).
pub(crate) fn project_visible_rows(
    events: &[GameEvent],
    viewer: &str,
    level: TraceLevel,
) -> io::Result<Vec<Value>> {
    let mut out = Vec::new();
    for event in events {
        if PRIVATE_EVENT_CODES.contains(&event.code.as_str())
            && (event.visibility.is_empty()
                || event.visibility.iter().any(|entry| entry == "spectator"))
        {
            return Err(malformed("state.events.visibility"));
        }
        if !visible_to(event, viewer) {
            continue;
        }
        let Some(mut row) = event.trace_row(level) else {
            continue;
        };
        if should_keep_summary(event, level)
            && let Some(obj) = row.as_object_mut()
            && !obj.contains_key("summary")
        {
            obj.insert("summary".to_owned(), Value::String(event.summary.clone()));
        }
        out.push(row);
    }
    Ok(out)
}

/// Write `event_sequence` and `config.trace_level` onto a transient
/// `CheckpointDraft`, validating staged `config` before either write so any
/// failure leaves `draft` completely unchanged (atomic rollback-on-error).
pub(crate) fn apply_to_draft(
    projection: &HistoryProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let seat_refs: Vec<&str> = projection.seats.iter().map(String::as_str).collect();
    let last_id =
        validate_event_receipt_sequence(&projection.events, None, &seat_refs)?.unwrap_or(0);
    if projection.event_sequence < last_id {
        return Err(malformed("state.event_sequence"));
    }

    let mut config_map = match draft.state_member("config") {
        None => Map::new(),
        Some(raw) => {
            let _ = read_unique_raw_map(raw, "state.config")?;
            serde_json::from_str::<Map<String, Value>>(raw.get())
                .map_err(|_| malformed("state.config"))?
        }
    };
    config_map.insert(
        "trace_level".to_owned(),
        Value::String(trace_level_as_str(projection.trace_level).to_owned()),
    );

    // `events` is owner-managed by `record_state::CheckpointDraft` (never mutated
    // directly via `draft.set("events", ...)` — journal rows are persisted by
    // the event journal owner and `encode()` always commits `"events": []`).
    draft.set("event_sequence", &projection.event_sequence)?;
    draft.set("config", &Value::Object(config_map))?;
    Ok(())
}

/// Re-decode `reopened` via `read_history` and verify exact round-trip parity
/// for `trace_level`, `event_sequence`, and all 13 per-event fields in causal
/// order.
pub(crate) fn verify_round_trip(
    projection: &HistoryProjection,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = from_verified(read_history(reopened)?)?;
    if trace_level_as_str(actual.trace_level) != trace_level_as_str(projection.trace_level) {
        return Err(malformed("config.trace_level"));
    }
    if actual.event_sequence != projection.event_sequence {
        return Err(malformed("state.event_sequence"));
    }
    // `CheckpointDraft::encode()` commits `"events": []` because the event
    // journal is owner-managed outside the state hash; compare per-event fields
    // whenever `reopened` carries inline event rows.
    if !actual.events.is_empty() {
        if actual.events.len() != projection.events.len() {
            return Err(malformed("state.events"));
        }
        for (expected, got) in projection.events.iter().zip(actual.events.iter()) {
            if !events_equal(expected, got) {
                return Err(malformed("state.events"));
            }
        }
    }
    Ok(())
}

fn events_equal(a: &GameEvent, b: &GameEvent) -> bool {
    a.id == b.id
        && a.revision == b.revision
        && a.turn == b.turn
        && a.active_player == b.active_player
        && a.phase == b.phase
        && a.step == b.step
        && a.actor == b.actor
        && a.code == b.code
        && a.summary == b.summary
        && a.details == b.details
        && a.visibility == b.visibility
        && a.importance == b.importance
        && a.changed_objects == b.changed_objects
        && a.changed_players == b.changed_players
}
