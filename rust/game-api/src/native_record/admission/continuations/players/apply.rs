//! Write-side checkpoint projection, rollback-safe draft application,
//! owning-seat privacy projection, and cold-reopen round-trip verification for
//! the 13 `players` continuation fields.
//!
//! All invariants are verified before mutating `draft` so any error leaves the
//! draft byte-identical (rollback-on-error). Empty `departed_life`, `counters`,
//! `attachments`, and `counter_timestamps` are omitted on write to preserve
//! historical v3 canonical hashes (`model.py:451,1404`).

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::PlayerCounterName;
use serde_json::{Map, Value};

use crate::native_record::admission::{
    raw_object_to_value_map, read_draft_object, validate_trimmed_id,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::malformed;
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AdmittedPlayerResources, AdmittedPlayersState, CLOSED_STATS_KEYS, CLOSED_ZONE_KEYS,
    read_players_state,
};

/// Seat-projected view of a player's continuation fields that strictly redacts
/// private review metadata (`decision_notes`, `rules_seen`) and hidden
/// `draw_history` entries for non-owning viewers.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ViewerPlayerProjection {
    pub(crate) seat: String,
    pub(crate) in_game: bool,
    pub(crate) life: Option<i32>,
    pub(crate) conceded: Option<bool>,
    pub(crate) eliminated: Option<bool>,
    pub(crate) poison: u32,
    pub(crate) energy: u32,
    pub(crate) counters: BTreeMap<String, u32>,
    pub(crate) attachments: BTreeSet<String>,
    pub(crate) commander_casts: BTreeMap<String, u32>,
    pub(crate) commander_damage_received: BTreeMap<String, u32>,
    pub(crate) draw_history_count: usize,
    /// Only populated when `viewer_seat == Some(target_seat)`.
    pub(crate) draw_history_raw: Vec<String>,
    /// Only populated when `viewer_seat == Some(target_seat)`.
    pub(crate) decision_notes_raw: Vec<String>,
    /// Only populated when `viewer_seat == Some(target_seat)`.
    pub(crate) rules_seen: Vec<String>,
}

/// Project one player's continuation state for `viewer_seat`.
/// Opposing seats and public viewers (`None`) never receive `decision_notes`,
/// `rules_seen`, or raw `draw_history` payloads.
pub(crate) fn project_player_for_viewer(
    state: &AdmittedPlayersState,
    target_seat: &str,
    viewer_seat: Option<&str>,
) -> Option<ViewerPlayerProjection> {
    let player = state.players.get(target_seat)?;
    let is_owner = viewer_seat == Some(target_seat);
    Some(ViewerPlayerProjection {
        seat: player.seat.clone(),
        in_game: player.in_game,
        life: player.life,
        conceded: player.conceded,
        eliminated: player.eliminated,
        poison: player.poison,
        energy: player.energy,
        counters: player.counters.clone(),
        attachments: player.attachments.clone(),
        commander_casts: player.commander_casts.clone(),
        commander_damage_received: player.commander_damage_received.clone(),
        draw_history_count: player.draw_history_count,
        draw_history_raw: if is_owner {
            player.draw_history_raw.clone()
        } else {
            Vec::new()
        },
        decision_notes_raw: if is_owner {
            player.decision_notes_raw.clone()
        } else {
            Vec::new()
        },
        rules_seen: if is_owner {
            player.rules_seen.clone()
        } else {
            Vec::new()
        },
    })
}

/// Validate all 13 `players` invariants prior to mutating `draft`.
pub(crate) fn validate_players_state(state: &AdmittedPlayersState) -> io::Result<()> {
    let mut departed_seats = BTreeSet::new();
    let mut global_object_ids = BTreeSet::new();

    for (key, player) in &state.players {
        let path = format!("state.players.{key}");
        validate_trimmed_id(key, &path)?;
        if key != &player.seat {
            return Err(malformed(&path));
        }
        if player.in_game && (player.conceded == Some(true) || player.eliminated == Some(true)) {
            return Err(malformed(&format!("{path}.in_game")));
        }
        if !player.in_game {
            departed_seats.insert(key.clone());
        }

        let mut seen_counters = BTreeSet::new();
        for (name, &amount) in &player.counters {
            let canonical = PlayerCounterName::new(name)
                .map_err(|_| malformed(&format!("{path}.counters")))?;
            let norm = canonical.as_str().to_owned();
            if norm != *name
                || canonical.is_dedicated_field()
                || amount == 0
                || !seen_counters.insert(norm)
            {
                return Err(malformed(&format!("{path}.counters")));
            }
        }

        let mut snapshot = BTreeMap::new();
        if player.poison > 0 {
            snapshot.insert(PlayerCounterName::POISON.to_owned(), u64::from(player.poison));
        }
        if player.energy > 0 {
            snapshot.insert(PlayerCounterName::ENERGY.to_owned(), u64::from(player.energy));
        }
        for (name, &amount) in &player.counters {
            snapshot.insert(name.clone(), u64::from(amount));
        }

        if !player.counter_timestamps.is_empty()
            && state.keyword_counter_timestamp_version != MarkerPresence::Version(2)
        {
            return Err(malformed(&format!("{path}.counter_timestamps")));
        }
        for (name, &stamp) in &player.counter_timestamps {
            let stamp_path = format!("{path}.counter_timestamps.{name}");
            if stamp == 0
                || stamp > state.timestamp_sequence
                || snapshot.get(name).copied().unwrap_or(0) == 0
            {
                return Err(malformed(&stamp_path));
            }
        }

        for (zone, ids) in &player.zones {
            if !CLOSED_ZONE_KEYS.contains(&zone.as_str()) {
                return Err(malformed(&format!("{path}.zones.{zone}")));
            }
            for id in ids {
                if id.is_empty() || id.trim() != id || !global_object_ids.insert(id.clone()) {
                    return Err(malformed(&format!("{path}.zones.{zone}")));
                }
            }
        }

        for id in &player.attachments {
            if id.is_empty() || id.trim() != id {
                return Err(malformed(&format!("{path}.attachments")));
            }
        }

        for key in player.commander_casts.keys() {
            if key.is_empty()
                || key.trim() != key
                || (state.commander_damage_identity_version == MarkerPresence::Version(2)
                    && key.starts_with("oracle:"))
            {
                return Err(malformed(&format!("{path}.commander_casts.{key}")));
            }
        }
        for key in player.commander_damage_received.keys() {
            if key.is_empty()
                || key.trim() != key
                || (state.commander_damage_identity_version == MarkerPresence::Version(2)
                    && key.starts_with("oracle:"))
            {
                return Err(malformed(&format!(
                    "{path}.commander_damage_received.{key}"
                )));
            }
        }

        for stat_key in player.stats.raw_entries.keys() {
            if !CLOSED_STATS_KEYS.contains(&stat_key.as_str()) {
                return Err(malformed(&format!("{path}.stats.{stat_key}")));
            }
        }
        if let Some(acc) = player.stats.land_play_accounting_v2 {
            if acc.version != 2 || acc.played > acc.base_allowance {
                return Err(malformed(&format!("{path}.stats.land_play_accounting_v2")));
            }
            if let Some(remaining) = player.land_plays_remaining {
                if acc.base_allowance - acc.played != remaining {
                    return Err(malformed(&format!("{path}.stats.land_play_accounting_v2")));
                }
            }
        }
    }

    if let Some(ref eliminated) = state.eliminated_players {
        let mut seen = BTreeSet::new();
        for seat in eliminated {
            validate_trimmed_id(seat, "state.eliminated_players")?;
            if !state.players.contains_key(seat) || !seen.insert(seat.clone()) {
                return Err(malformed("state.eliminated_players"));
            }
        }
        if seen != departed_seats {
            return Err(malformed("state.eliminated_players"));
        }
    }

    for (seat, &departed_total) in &state.departed_life {
        if !departed_seats.contains(seat) {
            return Err(malformed(&format!("state.departed_life.{seat}")));
        }
        if let Some(life) = state.players.get(seat).and_then(|p| p.life)
            && i64::from(life) != departed_total
        {
            return Err(malformed(&format!("state.departed_life.{seat}")));
        }
    }

    Ok(())
}

/// Apply all validated `players` continuation fields onto `draft`.
///
/// Pre-validates and builds the complete replacement `players` JSON object
/// before mutating `draft`, guaranteeing rollback-on-error (draft remains
/// byte-identical on failure).
pub(crate) fn apply_to_draft(
    draft: &mut CheckpointDraft<'_>,
    state: &AdmittedPlayersState,
) -> io::Result<()> {
    validate_players_state(state)?;

    let existing_players = read_draft_object(draft, "players")?;
    if existing_players.len() != state.players.len() {
        return Err(malformed("state.players"));
    }

    let mut updated_players = BTreeMap::new();
    for (seat, raw_player) in &existing_players {
        let resource = state
            .players
            .get(seat)
            .ok_or_else(|| malformed(&format!("state.players.{seat}")))?;
        let updated_obj = merge_player_object(seat, raw_player.get(), resource)?;
        updated_players.insert(seat.clone(), Value::Object(updated_obj));
    }

    // All validation and serialization succeeded — commit edits to draft.
    draft.set("players", &updated_players)?;
    if state.departed_life.is_empty() {
        draft.remove("departed_life")?;
    } else {
        draft.set("departed_life", &state.departed_life)?;
    }
    match state.eliminated_players {
        Some(ref eliminated) => draft.set("eliminated_players", eliminated)?,
        None => draft.remove("eliminated_players")?,
    }

    Ok(())
}

/// Alias matching `SPEC.md` section 2 API surface.
#[allow(dead_code)]
pub(crate) fn write_players_state(
    draft: &mut CheckpointDraft<'_>,
    state: &AdmittedPlayersState,
) -> io::Result<()> {
    apply_to_draft(draft, state)
}

/// Re-decode all 13 `players` continuation fields from a cold-reopened
/// checkpoint and verify exact parity with `expected`.
pub(crate) fn verify_round_trip(
    expected: &AdmittedPlayersState,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_players_state(reopened)?;
    if actual != *expected {
        return Err(malformed("state.players"));
    }
    Ok(())
}

fn merge_player_object(
    seat: &str,
    existing_json: &str,
    resource: &AdmittedPlayerResources,
) -> io::Result<Map<String, Value>> {
    let path = format!("state.players.{seat}");
    let raw_value: Box<serde_json::value::RawValue> =
        serde_json::from_str(existing_json).map_err(|_| malformed(&path))?;
    let mut obj = raw_object_to_value_map(&raw_value, &path)?;

    obj.insert("in_game".to_owned(), Value::from(resource.in_game));
    if let Some(life) = resource.life {
        obj.insert("life".to_owned(), Value::from(life));
    }
    if let Some(conceded) = resource.conceded {
        obj.insert("conceded".to_owned(), Value::from(conceded));
    }
    if let Some(eliminated) = resource.eliminated {
        obj.insert("eliminated".to_owned(), Value::from(eliminated));
    }
    obj.insert("poison".to_owned(), Value::from(resource.poison));
    obj.insert("energy".to_owned(), Value::from(resource.energy));

    if resource.counters.is_empty() {
        obj.remove("counters");
    } else {
        let map: Map<String, Value> = resource
            .counters
            .iter()
            .map(|(k, &v)| (k.clone(), Value::from(v)))
            .collect();
        obj.insert("counters".to_owned(), Value::Object(map));
    }

    if resource.attachments.is_empty() {
        obj.remove("attachments");
    } else {
        let list: Vec<Value> = resource
            .attachments
            .iter()
            .map(|id| Value::from(id.as_str()))
            .collect();
        obj.insert("attachments".to_owned(), Value::Array(list));
    }

    if resource.counter_timestamps.is_empty() {
        obj.remove("counter_timestamps");
    } else {
        let map: Map<String, Value> = resource
            .counter_timestamps
            .iter()
            .map(|(k, &v)| (k.clone(), Value::from(v)))
            .collect();
        obj.insert("counter_timestamps".to_owned(), Value::Object(map));
    }

    if !resource.zones.is_empty() {
        let zones_map: Map<String, Value> = resource
            .zones
            .iter()
            .map(|(zone, ids)| {
                let arr: Vec<Value> = ids.iter().map(|id| Value::from(id.as_str())).collect();
                (zone.clone(), Value::Array(arr))
            })
            .collect();
        obj.insert("zones".to_owned(), Value::Object(zones_map));
    }

    if resource.commander_casts.is_empty() {
        obj.remove("commander_casts");
    } else {
        let map: Map<String, Value> = resource
            .commander_casts
            .iter()
            .map(|(k, &v)| (k.clone(), Value::from(v)))
            .collect();
        obj.insert("commander_casts".to_owned(), Value::Object(map));
    }

    if resource.commander_damage_received.is_empty() {
        obj.remove("commander_damage_received");
    } else {
        let map: Map<String, Value> = resource
            .commander_damage_received
            .iter()
            .map(|(k, &v)| (k.clone(), Value::from(v)))
            .collect();
        obj.insert("commander_damage_received".to_owned(), Value::Object(map));
    }

    if resource.draw_history_raw.is_empty() {
        obj.remove("draw_history");
    } else {
        let arr: Vec<Value> = resource
            .draw_history_raw
            .iter()
            .map(|s| serde_json::from_str(s).map_err(|_| malformed(&format!("{path}.draw_history"))))
            .collect::<io::Result<_>>()?;
        obj.insert("draw_history".to_owned(), Value::Array(arr));
    }

    if resource.decision_notes_raw.is_empty() {
        obj.remove("decision_notes");
    } else {
        let arr: Vec<Value> = resource
            .decision_notes_raw
            .iter()
            .map(|s| {
                serde_json::from_str(s).map_err(|_| malformed(&format!("{path}.decision_notes")))
            })
            .collect::<io::Result<_>>()?;
        obj.insert("decision_notes".to_owned(), Value::Array(arr));
    }

    if resource.rules_seen.is_empty() {
        obj.remove("rules_seen");
    } else {
        let arr: Vec<Value> = resource
            .rules_seen
            .iter()
            .map(|id| Value::from(id.as_str()))
            .collect();
        obj.insert("rules_seen".to_owned(), Value::Array(arr));
    }

    if resource.stats.raw_entries.is_empty() {
        obj.remove("stats");
    } else {
        let mut stats_map = Map::new();
        for (k, raw_v) in &resource.stats.raw_entries {
            let value: Value = serde_json::from_str(raw_v)
                .map_err(|_| malformed(&format!("{path}.stats.{k}")))?;
            stats_map.insert(k.clone(), value);
        }
        obj.insert("stats".to_owned(), Value::Object(stats_map));
    }

    if let Some(remaining) = resource.land_plays_remaining {
        obj.insert("land_plays_remaining".to_owned(), Value::from(remaining));
    }

    Ok(obj)
}
