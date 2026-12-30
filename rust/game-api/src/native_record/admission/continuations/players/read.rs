//! Strict fail-closed read-side admission decoder for the 13 `players`
//! continuation fields:
//! 1. `GameState.departed_life`
//! 2. `PlayerState.poison`
//! 3. `PlayerState.energy`
//! 4. `PlayerState.counters`
//! 5. `PlayerState.zones`
//! 6. `PlayerState.attachments`
//! 7. `PlayerState.commander_casts`
//! 8. `PlayerState.commander_damage_received`
//! 9. `PlayerState.draw_history`
//! 10. `PlayerState.decision_notes`
//! 11. `PlayerState.rules_seen`
//! 12. `PlayerState.stats`
//! 13. `PlayerState.counter_timestamps`
//!
//! No `serde_json::Value` catch-alls are used on the admission path. All
//! helpers reuse `crate::native_record::admission::*` exact parsers and
//! duplicate-key rejection.
//!
//! Note on reuse: `admission::schedule::read::read_departed_life` and
//! `admission::characteristics::read::read_players_counter_timestamps` are
//! private to their modules (`fn`, not `pub(crate)`). Because this continuation
//! cell may not edit sibling files, the helpers below mirror those exact
//! validated invariants using `admission/mod.rs` primitives directly.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::PlayerCounterName;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
pub(crate) use crate::native_record::admission::characteristics::read::KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC;
pub(crate) use crate::native_record::admission::combat::read::COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC;
use crate::native_record::admission::{
    NullPolicy, parse_exact_bool, parse_exact_string, parse_exact_u64, read_checkpoint_marker,
    read_checkpoint_object, read_counter_stamp_map_strict, read_departed_life_map,
    read_object_array_raw, read_optional_bool_strict, read_optional_i32_strict,
    read_optional_u32_strict, read_optional_u64_strict, read_string_array, read_unique_raw_map,
    validate_trimmed_id, validate_turn_count_map,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Closed set of legal `PlayerState.zones` keys.
pub(crate) const CLOSED_ZONE_KEYS: &[&str] = &[
    "library",
    "hand",
    "battlefield",
    "graveyard",
    "exile",
    "command",
    "outside",
];

/// Closed set of legal `PlayerState.stats` keys (matches
/// `native_record_state.rs::decode_player`).
pub(crate) const CLOSED_STATS_KEYS: &[&str] = &[
    "cards_drawn_by_turn",
    "cards_drawn_in_draw_step_by_turn",
    "decision_optimization",
    "last_active_turn_actions",
    "shuffle_count",
    "tokens_created_by_turn",
    "lands_played_by_turn",
    "land_play_accounting_v2",
    "mana_provenance_v1",
    "reversible_mana_activations",
];

/// Validated `stats.land_play_accounting_v2` payload.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct LandPlayAccountingV2 {
    pub(crate) version: u32,
    pub(crate) base_allowance: u32,
    pub(crate) played: u32,
}

/// Validated subset of `PlayerState.stats` keys.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct AdmittedPlayerStats {
    pub(crate) shuffle_count: Option<u64>,
    pub(crate) land_play_accounting_v2: Option<LandPlayAccountingV2>,
    /// Preserved raw JSON snippets for all present stats keys (sorted).
    pub(crate) raw_entries: BTreeMap<String, String>,
}

/// Validated per-player continuation resources across the 13 `players` fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AdmittedPlayerResources {
    pub(crate) seat: String,
    pub(crate) in_game: bool,
    pub(crate) life: Option<i32>,
    pub(crate) conceded: Option<bool>,
    pub(crate) eliminated: Option<bool>,
    pub(crate) poison: u32,
    pub(crate) energy: u32,
    /// Normalized non-poison/non-energy positive counters only (sorted).
    pub(crate) counters: BTreeMap<String, u32>,
    /// Closed player zone map (`library`, `hand`, `battlefield`, `graveyard`,
    /// `exile`, `command`, `outside`).
    pub(crate) zones: BTreeMap<String, Vec<String>>,
    /// Unique nonempty object IDs for reciprocal CR 303.4c/701.3 attachments.
    pub(crate) attachments: BTreeSet<String>,
    pub(crate) commander_casts: BTreeMap<String, u32>,
    pub(crate) commander_damage_received: BTreeMap<String, u32>,
    /// Validated player counter timestamps (`1..=timestamp_sequence`).
    pub(crate) counter_timestamps: BTreeMap<String, u64>,
    pub(crate) draw_history_count: usize,
    /// Raw JSON object snippets preserved strictly for owning-seat scope.
    pub(crate) draw_history_raw: Vec<String>,
    pub(crate) decision_notes_count: usize,
    /// Raw JSON object snippets preserved strictly for owning-seat scope.
    pub(crate) decision_notes_raw: Vec<String>,
    /// Player-private review list of seen rule identifiers (`owner: app`).
    pub(crate) rules_seen: Vec<String>,
    pub(crate) stats: AdmittedPlayerStats,
    /// Optional `land_plays_remaining` captured for accounting reconciliation.
    pub(crate) land_plays_remaining: Option<u32>,
}

/// Validated game-level `players` continuation state.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AdmittedPlayersState {
    pub(crate) timestamp_sequence: u64,
    pub(crate) keyword_counter_timestamp_version: MarkerPresence,
    pub(crate) commander_damage_identity_version: MarkerPresence,
    /// Validated departed-seat life totals (reuses `admission::read_departed_life_map`).
    pub(crate) departed_life: BTreeMap<String, i64>,
    /// Optional `state.eliminated_players` list validated against `!in_game` seats.
    pub(crate) eliminated_players: Option<Vec<String>>,
    pub(crate) players: BTreeMap<String, AdmittedPlayerResources>,
}

/// Read and strictly validate all 13 `players` continuation fields plus life,
/// elimination/concession flags, and `eliminated_players` consistency from a
/// verified checkpoint without mutating state or inventing defaults.
pub(crate) fn read_players_state(
    verified: &VerifiedCheckpoint,
) -> io::Result<AdmittedPlayersState> {
    let timestamp_sequence = read_optional_u64_strict(
        verified.state_member("timestamp_sequence"),
        "state.timestamp_sequence",
        NullPolicy::RejectMalformed,
    )?
    .unwrap_or(0);
    let keyword_counter_timestamp_version =
        read_checkpoint_marker(verified, KEYWORD_COUNTER_TIMESTAMP_VERSION_SPEC)?;
    let commander_damage_identity_version =
        read_checkpoint_marker(verified, COMMANDER_DAMAGE_IDENTITY_VERSION_SPEC)?;

    let players_map = read_checkpoint_object(verified, "players")?;
    let mut players = BTreeMap::new();
    let mut departed_set = BTreeSet::new();
    let mut global_object_ids = BTreeSet::new();

    for (seat, raw_player) in &players_map {
        let path = format!("state.players.{seat}");
        validate_trimmed_id(seat, &path)?;
        let player_map = read_unique_raw_map(raw_player, &path)?;

        if let Some(raw_seat) = player_map.get("seat").map(Box::as_ref) {
            let declared = parse_exact_string(raw_seat, &format!("{path}.seat"))?;
            if declared != *seat {
                return Err(malformed(&format!("{path}.seat")));
            }
        }

        let in_game = match player_map.get("in_game").map(Box::as_ref) {
            Some(raw) => parse_exact_bool(raw, &format!("{path}.in_game"))?,
            None => return Err(malformed(&format!("{path}.in_game"))),
        };
        let life = read_optional_i32_strict(
            player_map.get("life").map(Box::as_ref),
            &format!("{path}.life"),
            NullPolicy::RejectMalformed,
        )?;
        let conceded = read_optional_bool_strict(
            player_map.get("conceded").map(Box::as_ref),
            &format!("{path}.conceded"),
            NullPolicy::RejectMalformed,
        )?;
        let eliminated = read_optional_bool_strict(
            player_map.get("eliminated").map(Box::as_ref),
            &format!("{path}.eliminated"),
            NullPolicy::RejectMalformed,
        )?;
        if in_game && (conceded == Some(true) || eliminated == Some(true)) {
            return Err(malformed(&format!("{path}.in_game")));
        }
        if !in_game {
            departed_set.insert(seat.clone());
        }

        let poison = read_optional_u32_strict(
            player_map.get("poison").map(Box::as_ref),
            &format!("{path}.poison"),
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(0);
        let energy = read_optional_u32_strict(
            player_map.get("energy").map(Box::as_ref),
            &format!("{path}.energy"),
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(0);
        let counters = read_generic_counters(
            player_map.get("counters").map(Box::as_ref),
            &format!("{path}.counters"),
        )?;

        let snapshot = build_counter_snapshot(poison, energy, &counters);
        let counter_timestamps = read_counter_stamp_map_strict(
            player_map.get("counter_timestamps").map(Box::as_ref),
            &format!("{path}.counter_timestamps"),
            timestamp_sequence,
            &snapshot,
        )?;
        if !counter_timestamps.is_empty()
            && keyword_counter_timestamp_version != MarkerPresence::Version(2)
        {
            return Err(malformed(&format!("{path}.counter_timestamps")));
        }

        let zones = read_zones(
            player_map.get("zones").map(Box::as_ref),
            &format!("{path}.zones"),
            &mut global_object_ids,
        )?;
        let attachments = read_attachments(
            player_map.get("attachments").map(Box::as_ref),
            &format!("{path}.attachments"),
        )?;

        let commander_casts = read_commander_map(
            player_map.get("commander_casts").map(Box::as_ref),
            &format!("{path}.commander_casts"),
            commander_damage_identity_version,
        )?;
        let commander_damage_received = read_commander_map(
            player_map.get("commander_damage_received").map(Box::as_ref),
            &format!("{path}.commander_damage_received"),
            commander_damage_identity_version,
        )?;

        let draw_history_raw = read_object_array_raw(
            player_map.get("draw_history").map(Box::as_ref),
            &format!("{path}.draw_history"),
        )?;
        let decision_notes_raw = read_object_array_raw(
            player_map.get("decision_notes").map(Box::as_ref),
            &format!("{path}.decision_notes"),
        )?;
        let rules_seen = match player_map.get("rules_seen").map(Box::as_ref) {
            Some(raw) => read_string_array(raw, &format!("{path}.rules_seen"))?,
            None => Vec::new(),
        };

        let land_plays_remaining = read_optional_u32_strict(
            player_map.get("land_plays_remaining").map(Box::as_ref),
            &format!("{path}.land_plays_remaining"),
            NullPolicy::RejectMalformed,
        )?;
        let stats = read_player_stats(
            player_map.get("stats").map(Box::as_ref),
            &format!("{path}.stats"),
            land_plays_remaining,
        )?;

        players.insert(
            seat.clone(),
            AdmittedPlayerResources {
                seat: seat.clone(),
                in_game,
                life,
                conceded,
                eliminated,
                poison,
                energy,
                counters,
                zones,
                attachments,
                commander_casts,
                commander_damage_received,
                counter_timestamps,
                draw_history_count: draw_history_raw.len(),
                draw_history_raw,
                decision_notes_count: decision_notes_raw.len(),
                decision_notes_raw,
                rules_seen,
                stats,
                land_plays_remaining,
            },
        );
    }

    let eliminated_players = match verified.state_member("eliminated_players") {
        None => None,
        Some(raw) => {
            let entries = read_string_array(raw, "state.eliminated_players")?;
            let mut seen = BTreeSet::new();
            for seat in &entries {
                validate_trimmed_id(seat, "state.eliminated_players")?;
                if !players.contains_key(seat) || !seen.insert(seat.clone()) {
                    return Err(malformed("state.eliminated_players"));
                }
            }
            if seen != departed_set {
                return Err(malformed("state.eliminated_players"));
            }
            Some(entries)
        }
    };

    let departed_life = read_departed_life_checked(verified, &departed_set)?;
    for (seat, &departed_total) in &departed_life {
        if let Some(life) = players.get(seat).and_then(|p| p.life)
            && i64::from(life) != departed_total
        {
            return Err(malformed(&format!("state.departed_life.{seat}")));
        }
    }

    Ok(AdmittedPlayersState {
        timestamp_sequence,
        keyword_counter_timestamp_version,
        commander_damage_identity_version,
        departed_life,
        eliminated_players,
        players,
    })
}

/// Gate fields whose live `rules-runtime` execution owner is not yet wired.
/// Returns `io::ErrorKind::Unsupported` explicitly rather than inventing a
/// parallel game state model.
pub(crate) fn ensure_live_runtime_supported(state: &AdmittedPlayersState) -> io::Result<()> {
    for (seat, player) in &state.players {
        if !player.counters.is_empty() {
            return Err(unsupported(&format!("state.players.{seat}.counters")));
        }
        if !player.counter_timestamps.is_empty() {
            return Err(unsupported(&format!(
                "state.players.{seat}.counter_timestamps"
            )));
        }
        if state.commander_damage_identity_version != MarkerPresence::Version(2)
            && (!player.commander_casts.is_empty()
                || !player.commander_damage_received.is_empty())
        {
            return Err(unsupported("state.commander_damage_identity_version"));
        }
    }
    Ok(())
}

/// Validate `state.departed_life` against departed seats.
/// Delegates directly to `admission::read_departed_life_map`.
pub(crate) fn read_departed_life_checked(
    verified: &VerifiedCheckpoint,
    departed_set: &BTreeSet<String>,
) -> io::Result<BTreeMap<String, i64>> {
    read_departed_life_map(verified, departed_set)
}

/// Returns true when `raw_name` normalizes to one of the known
/// `rules-runtime` `PlayerCounterName` kinds (`poison`, `energy`,
/// `experience`, `rad`, `ticket`, `acorn`).
pub(crate) fn is_known_player_counter(raw_name: &str) -> bool {
    PlayerCounterName::new(raw_name).is_ok_and(|name| name.is_known_player_counter())
}

/// Normalize a generic counter name via `rules-runtime`'s `PlayerCounterName`.
pub(crate) fn normalize_counter_name(raw_name: &str) -> String {
    PlayerCounterName::new(raw_name)
        .map(|name| name.as_str().to_owned())
        .unwrap_or_else(|_| raw_name.trim().to_lowercase())
}

fn read_generic_counters(
    raw_counters: Option<&RawValue>,
    path: &str,
) -> io::Result<BTreeMap<String, u32>> {
    let mut out = BTreeMap::new();
    let Some(raw) = raw_counters else {
        return Ok(out);
    };
    let raw_map = read_unique_raw_map(raw, path)?;
    let mut seen = BTreeSet::new();
    for (raw_name, raw_amount) in raw_map {
        let canonical = PlayerCounterName::new(&raw_name).map_err(|_| malformed(path))?;
        let name = canonical.as_str().to_owned();
        if canonical.is_dedicated_field() || !seen.insert(name.clone()) {
            return Err(malformed(path));
        }
        let amount_path = format!("{path}.{raw_name}");
        let amount = parse_exact_u64(&raw_amount, &amount_path)?;
        if amount == 0 {
            return Err(malformed(&amount_path));
        }
        let amount = u32::try_from(amount).map_err(|_| malformed(&amount_path))?;
        out.insert(name, amount);
    }
    Ok(out)
}

fn build_counter_snapshot(
    poison: u32,
    energy: u32,
    counters: &BTreeMap<String, u32>,
) -> BTreeMap<String, u64> {
    let mut snapshot = BTreeMap::new();
    if poison > 0 {
        snapshot.insert(PlayerCounterName::POISON.to_owned(), u64::from(poison));
    }
    if energy > 0 {
        snapshot.insert(PlayerCounterName::ENERGY.to_owned(), u64::from(energy));
    }
    for (name, &amount) in counters {
        if amount > 0 {
            snapshot.insert(name.clone(), u64::from(amount));
        }
    }
    snapshot
}

fn read_zones(
    raw_zones: Option<&RawValue>,
    path: &str,
    global_object_ids: &mut BTreeSet<String>,
) -> io::Result<BTreeMap<String, Vec<String>>> {
    let mut out = BTreeMap::new();
    let Some(raw) = raw_zones else {
        return Ok(out);
    };
    let raw_map = read_unique_raw_map(raw, path)?;
    for (zone_name, raw_ids) in raw_map {
        if !CLOSED_ZONE_KEYS.contains(&zone_name.as_str()) {
            return Err(malformed(&format!("{path}.{zone_name}")));
        }
        let zone_path = format!("{path}.{zone_name}");
        let ids = read_string_array(&raw_ids, &zone_path)?;
        for id in &ids {
            validate_trimmed_id(id, &zone_path)?;
            if !global_object_ids.insert(id.clone()) {
                return Err(malformed(&zone_path));
            }
        }
        out.insert(zone_name, ids);
    }
    Ok(out)
}

fn read_attachments(
    raw_attachments: Option<&RawValue>,
    path: &str,
) -> io::Result<BTreeSet<String>> {
    let mut out = BTreeSet::new();
    let Some(raw) = raw_attachments else {
        return Ok(out);
    };
    let ids = read_string_array(raw, path)?;
    for id in ids {
        validate_trimmed_id(&id, path)?;
        if !out.insert(id) {
            return Err(malformed(path));
        }
    }
    Ok(out)
}

fn read_commander_map(
    raw_map: Option<&RawValue>,
    path: &str,
    identity_version: MarkerPresence,
) -> io::Result<BTreeMap<String, u32>> {
    let mut out = BTreeMap::new();
    let Some(raw) = raw_map else {
        return Ok(out);
    };
    let entries = read_unique_raw_map(raw, path)?;
    for (key, raw_value) in entries {
        let entry_path = format!("{path}.{key}");
        validate_trimmed_id(&key, &entry_path)?;
        if identity_version == MarkerPresence::Version(2) && key.starts_with("oracle:") {
            return Err(malformed(&entry_path));
        }
        let value = parse_exact_u64(&raw_value, &entry_path)?;
        let value = u32::try_from(value).map_err(|_| malformed(&entry_path))?;
        out.insert(key, value);
    }
    Ok(out)
}

fn read_player_stats(
    raw_stats: Option<&RawValue>,
    path: &str,
    land_plays_remaining: Option<u32>,
) -> io::Result<AdmittedPlayerStats> {
    let Some(raw) = raw_stats else {
        return Ok(AdmittedPlayerStats::default());
    };
    let raw_map = read_unique_raw_map(raw, path)?;
    let mut shuffle_count = None;
    let mut land_play_accounting_v2 = None;
    let mut raw_entries = BTreeMap::new();

    for (key, value) in raw_map {
        let entry_path = format!("{path}.{key}");
        if !CLOSED_STATS_KEYS.contains(&key.as_str()) {
            return Err(malformed(&entry_path));
        }
        if key == "shuffle_count" {
            shuffle_count = Some(parse_exact_u64(&value, &entry_path)?);
        } else if key == "last_active_turn_actions" {
            let actions_map = read_unique_raw_map(&value, &entry_path)?;
            for (action_name, count_raw) in actions_map {
                let count_path = format!("{entry_path}.{action_name}");
                validate_trimmed_id(&action_name, &count_path)?;
                let _ = parse_exact_u64(&count_raw, &count_path)?;
            }
        } else if matches!(
            key.as_str(),
            "cards_drawn_by_turn" | "cards_drawn_in_draw_step_by_turn" | "tokens_created_by_turn"
        ) {
            validate_turn_count_map(&value, &entry_path)?;
        } else if key == "land_play_accounting_v2" {
            let acc_map = read_unique_raw_map(&value, &entry_path)?;
            if acc_map.len() != 3 {
                return Err(malformed(&entry_path));
            }
            let version = parse_exact_u64(
                acc_map
                    .get("version")
                    .map(Box::as_ref)
                    .ok_or_else(|| malformed(&entry_path))?,
                &format!("{entry_path}.version"),
            )?;
            let base_allowance = parse_exact_u64(
                acc_map
                    .get("base_allowance")
                    .map(Box::as_ref)
                    .ok_or_else(|| malformed(&entry_path))?,
                &format!("{entry_path}.base_allowance"),
            )?;
            let played = parse_exact_u64(
                acc_map
                    .get("played")
                    .map(Box::as_ref)
                    .ok_or_else(|| malformed(&entry_path))?,
                &format!("{entry_path}.played"),
            )?;
            if version != 2 {
                return Err(unsupported(&entry_path));
            }
            let version = u32::try_from(version).map_err(|_| malformed(&entry_path))?;
            let base_allowance =
                u32::try_from(base_allowance).map_err(|_| malformed(&entry_path))?;
            let played = u32::try_from(played).map_err(|_| malformed(&entry_path))?;
            if played > base_allowance {
                return Err(malformed(&entry_path));
            }
            if let Some(remaining) = land_plays_remaining {
                if base_allowance - played != remaining {
                    return Err(malformed(&entry_path));
                }
            }
            land_play_accounting_v2 = Some(LandPlayAccountingV2 {
                version,
                base_allowance,
                played,
            });
        }
        raw_entries.insert(key, value.get().to_owned());
    }

    Ok(AdmittedPlayerStats {
        shuffle_count,
        land_play_accounting_v2,
        raw_entries,
    })
}
