//! Decode the verified ordinary priority subset without retaining raw state.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::{
    scheduler::Step,
    state::{
        GameConfig, SeatId, Zone,
        legacy::{LegacyPriorityCandidate, LegacyPriorityCard, LegacyPriorityPlayer},
    },
};
use serde::de::DeserializeOwned;
use serde_json::Value;

use crate::VerifiedCheckpoint;

const TOP_LEVEL: &[&str] = &[
    "action_opportunities",
    "active_player",
    "annotations",
    "capabilities",
    "cards",
    "combat",
    "commander_oracle_ids",
    "config",
    "continuous_effects",
    "current_turn",
    "damage_prevention_shields",
    "damage_redirections",
    "deck_names",
    "delayed_triggers",
    "draw",
    "eliminated_players",
    "event_sequence",
    "events",
    "extra_turns",
    "game_id",
    "game_over",
    "last_normal_turn_player",
    "monarch",
    "mandatory_linked_loop",
    "spell_resolution_name_ledger",
    "mulligan_round",
    "opportunity_sequence",
    "pending_decision",
    "pending_trigger_batches",
    "phase",
    "phase_index",
    "players",
    "priority_epoch",
    "priority_passes",
    "priority_player",
    "ref_counters",
    "revision",
    "stack",
    "started",
    "state_version",
    "step",
    "timestamp_sequence",
    "turn_history",
    "turn_order",
    "turn_sequence",
    "upkeep_completed",
    "winner",
];

const PLAYER_KEYS: &[&str] = &[
    "attachments",
    "attempted_empty_draw",
    "commander_casts",
    "commander_damage_received",
    "commander_pairing",
    "counter_timestamps",
    "counters",
    "decision_notes",
    "draw_history",
    "dungeon_journey",
    "energy",
    "in_game",
    "kept_hand",
    "land_plays_remaining",
    "last_upkeep_timestamp",
    "life",
    "mana_pool",
    "max_hand_size",
    "mulligan_penalty",
    "mulligan_status",
    "mulligans_taken",
    "name",
    "poison",
    "rules_seen",
    "seat",
    "stats",
    "turns_begun",
    "yield_policy",
    "zones",
];

const CARD_KEYS: &[&str] = &[
    "acquired_control_timestamp",
    "acquired_control_turn_count",
    "active_face",
    "annotations",
    "attached_to",
    "attachments",
    "attacking",
    "battle_protector",
    "blocking",
    "class_level",
    "commander_designation_id",
    "commander_zone_choice_logical_id",
    "controller",
    "counters",
    "deathtouch_damage",
    "entered_battlefield_turn_sequence",
    "face_down",
    "goaded_by",
    "harnessed",
    "has_left_battlefield",
    "initial_identity",
    "is_commander",
    "is_token",
    "keyword_counter_timestamps",
    "known_to",
    "marked_damage",
    "monstrous_value",
    "object_id",
    "object_kind",
    "oracle_id",
    "owner",
    "phased_out",
    "phasing_record",
    "printing",
    "printed_name",
    "ref",
    "regeneration_shields",
    "renowned",
    "revealed_to",
    "shared_type_doors",
    "source_continuity",
    "suspected_at",
    "tapped",
    "temporary_keywords",
    "transform_count",
    "unearthed",
    "world_supertype_timestamp",
    "zone",
    "zone_change_counter",
    "zone_timestamp",
];

const COMBAT_KEYS: &[&str] = &[
    "attack_target_context",
    "attackers",
    "attackers_declared",
    "attack_bands",
    "attack_requirements",
    "blocker_cursor",
    "blockers",
    "blockers_declared",
    "blocking_requirements",
    "damage_assignments",
    "damage_sequence_id",
    "damage_step_index",
    "damage_step_initialized",
    "declared_player_attacks",
    "defending_players",
    "detached_blocker_ids",
    "first_strike_step",
    "had_attacking_creature",
    "last_attacks",
    "no_combat_damage_attackers",
    "ordinary_second_damage_combatants",
    "required_attacker_identities",
    "required_attackers",
];

const YIELD_KEYS: &[&str] = &[
    "action_signature",
    "created_action_change_epoch",
    "created_active_player",
    "created_draw_epoch",
    "created_event_sequence",
    "created_land_plays_remaining",
    "created_phase",
    "created_priority_epoch",
    "created_public_change_epoch",
    "created_revision",
    "created_stack_change_epoch",
    "created_step",
    "created_turn_sequence",
    "expires_on_battlefield_change",
    "expires_on_hand_change",
    "expires_on_stack_change",
    "expires_turn_sequence",
    "mode",
    "note",
    "stack_signature",
    "stop_phase",
    "stop_step",
];

const CONFIG_KEYS: &[&str] = &[
    "archenemy_seat",
    "auto_draw",
    "auto_pass_empty_priority",
    "auto_resolve_registered_semantics",
    "auto_untap",
    "commander_damage_to_lose",
    "connive_occurrence_type_version",
    "first_player_draws_on_turn_one",
    "format_name",
    "free_mulligans",
    "giant_order",
    "giant_teams",
    "hidden_information_mode",
    "identical_trigger_order_version",
    "manual_active_main_phase",
    "max_players",
    "mulligan_bottom_on_keep_version",
    "multiplayer",
    "opening_draw_step_version",
    "opening_hand_size",
    "poison_to_lose",
    "priority_optimization",
    "priority_special_actions_version",
    "profile",
    "realistic_mulligan_guard",
    "review_profile",
    "seed",
    "semantic_policy",
    "starting_life",
    "strict_mana",
    "strict_timing",
    "token_attack_history_version",
    "trace_level",
    "vanguard_modifiers",
];

pub(crate) fn malformed(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        format!("invalid legacy checkpoint field {path}"),
    )
}

pub(crate) fn unsupported(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        format!("legacy gameplay field {path} has no compatible native boundary"),
    )
}

pub(crate) fn raw_member<T: DeserializeOwned>(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<T> {
    verified
        .state_member(key)
        .and_then(|raw| serde_json::from_str(raw.get()).ok())
        .ok_or_else(|| malformed(key))
}

pub(crate) fn optional_member<T: DeserializeOwned>(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<Option<T>> {
    verified
        .state_member(key)
        .map(|raw| serde_json::from_str(raw.get()).map_err(|_| malformed(key)))
        .transpose()
}

fn field<T: DeserializeOwned>(row: &Value, key: &str) -> io::Result<T> {
    row.get(key)
        .ok_or_else(|| malformed(key))
        .and_then(|value| serde_json::from_value(value.clone()).map_err(|_| malformed(key)))
}

fn optional<T: DeserializeOwned>(row: &Value, key: &str) -> io::Result<Option<T>> {
    row.get(key)
        .filter(|v| !v.is_null())
        .map(|v| serde_json::from_value(v.clone()).map_err(|_| malformed(key)))
        .transpose()
}

fn neutral(value: &Value) -> bool {
    matches!(value, Value::Null | Value::Bool(false))
        || value.as_u64() == Some(0)
        || value.as_array().is_some_and(Vec::is_empty)
        || value.as_object().is_some_and(serde_json::Map::is_empty)
}

fn require_neutral(row: &Value, context: &str, keys: &[&str]) -> io::Result<()> {
    for key in keys {
        if row.get(*key).is_some_and(|value| !neutral(value)) {
            return Err(unsupported(&format!("{context}.{key}")));
        }
    }
    Ok(())
}

fn allow_keys(row: &Value, path: &str, known: &[&str]) -> io::Result<()> {
    let map = row.as_object().ok_or_else(|| malformed(path))?;
    if let Some(key) = map.keys().find(|key| !known.contains(&key.as_str())) {
        return Err(unsupported(&format!("{path}.{key}")));
    }
    Ok(())
}

fn current_seat(seats: &[String], label: &str, path: &str) -> io::Result<SeatId> {
    seats
        .iter()
        .position(|seat| seat == label)
        .map(|index| SeatId(index as u16))
        .ok_or_else(|| malformed(path))
}

pub(crate) fn decode(verified: &VerifiedCheckpoint) -> io::Result<LegacyPriorityCandidate> {
    for key in verified.state_member_names() {
        if !TOP_LEVEL.contains(&key) && !VERSION_MARKERS.iter().any(|(field, _)| *field == key) {
            return Err(unsupported(&format!("state.{key}")));
        }
    }
    for &(key, supported) in VERSION_MARKERS {
        if let Some(value) = optional_member::<Value>(verified, key)? {
            if !value.is_null() && value.as_u64() != Some(supported) {
                return Err(unsupported(&format!("state.{key} version")));
            }
        }
    }
    for key in [
        "annotations",
        "capabilities",
        "continuous_effects",
        "damage_prevention_shields",
        "damage_redirections",
        "delayed_triggers",
        "draw",
        "eliminated_players",
        "events",
        "extra_turns",
        "game_over",
        "monarch",
        "pending_trigger_batches",
        "stack",
        "winner",
    ] {
        if optional_member::<Value>(verified, key)?.is_some_and(|value| !neutral(&value)) {
            return Err(unsupported(&format!("state.{key}")));
        }
    }
    if !raw_member::<bool>(verified, "started")?
        || raw_member::<u32>(verified, "state_version")? != 3
    {
        return Err(unsupported("state.started/state_version"));
    }
    let combat = raw_member::<Value>(verified, "combat")?;
    allow_keys(&combat, "combat", COMBAT_KEYS)?;
    if !combat
        .as_object()
        .ok_or_else(|| malformed("state.combat"))?
        .values()
        .all(neutral)
    {
        return Err(unsupported("state.combat"));
    }
    let seats: Vec<String> = raw_member(verified, "turn_order")?;
    if !(2..=6).contains(&seats.len()) || seats.iter().collect::<BTreeSet<_>>().len() != seats.len()
    {
        return Err(malformed("turn_order"));
    }
    let active = current_seat(
        &seats,
        &raw_member::<String>(verified, "active_player")?,
        "active_player",
    )?;
    let priority = current_seat(
        &seats,
        &raw_member::<String>(verified, "priority_player")?,
        "priority_player",
    )?;
    let passes = raw_member::<Vec<String>>(verified, "priority_passes")?
        .into_iter()
        .map(|label| current_seat(&seats, &label, "priority_passes"))
        .collect::<io::Result<Vec<_>>>()?;
    let raw_turn: Value = raw_member(verified, "current_turn")?;
    allow_keys(
        &raw_turn,
        "current_turn",
        &[
            "created_sequence",
            "extra",
            "player",
            "skip_steps",
            "source",
            "turn_id",
        ],
    )?;
    require_neutral(
        &raw_turn,
        "current_turn",
        &["extra", "skip_steps", "source"],
    )?;
    if field::<String>(&raw_turn, "player")? != seats[usize::from(active.0)] {
        return Err(malformed("current_turn.player"));
    }
    let step = match (
        raw_member::<String>(verified, "phase")?.as_str(),
        raw_member::<String>(verified, "step")?.as_str(),
    ) {
        ("precombat_main", "main") => Step::PrecombatMain,
        ("postcombat_main", "main") => Step::PostcombatMain,
        ("beginning", "upkeep") => Step::Upkeep,
        ("beginning", "draw") => Step::Draw,
        ("ending", "end_step") => Step::End,
        _ => return Err(unsupported("state.phase+step")),
    };
    validate_history_boundary(verified)?;
    let pending: Value = raw_member(verified, "pending_decision")?;
    allow_keys(
        &pending,
        "pending_decision",
        &[
            "actors",
            "allowed_actions",
            "continuation",
            "created_revision",
            "decision_id",
            "kind",
            "payload_by_actor",
            "responses",
            "role",
            "simultaneous",
        ],
    )?;
    require_neutral(
        &pending,
        "pending_decision",
        &["continuation", "responses", "simultaneous"],
    )?;
    let actor = &seats[usize::from(priority.0)];
    if field::<String>(&pending, "kind")? != "priority"
        || field::<String>(&pending, "role")? != "pilot"
        || field::<Vec<String>>(&pending, "actors")? != [actor.as_str()]
        || !field::<Vec<String>>(&pending, "allowed_actions")?
            .iter()
            .any(|action| action == "pass")
        || field::<u64>(&pending, "created_revision")? != verified.revision()
    {
        return Err(unsupported("state.pending_decision authority"));
    }
    let id = field::<String>(&pending, "decision_id")?;
    let decision: u64 = id
        .strip_prefix('D')
        .and_then(|raw| raw.parse().ok())
        .ok_or_else(|| malformed("decision_id"))?;
    let refs: BTreeMap<String, u64> = raw_member(verified, "ref_counters")?;
    if refs.get("decision") != Some(&decision) {
        return Err(malformed("ref_counters.decision"));
    }
    let config: Value = raw_member(verified, "config")?;
    allow_keys(&config, "config", CONFIG_KEYS)?;
    require_neutral(
        &config,
        "config",
        &[
            "archenemy_seat",
            "giant_order",
            "giant_teams",
            "multiplayer",
            "vanguard_modifiers",
        ],
    )?;
    if field::<String>(&config, "format_name")? != "commander"
        || field::<String>(&config, "review_profile")? != "commander_review"
        || field::<bool>(&config, "auto_pass_empty_priority")?
        || !field::<bool>(&config, "strict_mana")?
        || !field::<bool>(&config, "strict_timing")?
    {
        return Err(unsupported("state.config ordinary priority profile"));
    }
    let seed = field(&config, "seed")?;
    let config = GameConfig {
        starting_life: field(&config, "starting_life")?,
        opening_hand_size: field(&config, "opening_hand_size")?,
        max_hand_size: 7,
        free_mulligans: optional(&config, "free_mulligans")?,
        first_player_draws_on_turn_one: optional(&config, "first_player_draws_on_turn_one")?,
        poison_to_lose: field(&config, "poison_to_lose")?,
        commander_damage_to_lose: field(&config, "commander_damage_to_lose")?,
    };
    let mut raw_cards: BTreeMap<String, Value> = raw_member(verified, "cards")?;
    let mut raw_players: BTreeMap<String, Value> = raw_member(verified, "players")?;
    let mut players = Vec::with_capacity(seats.len());
    let mut cards = Vec::with_capacity(raw_cards.len());
    for seat in &seats {
        let row = raw_players
            .remove(seat)
            .ok_or_else(|| malformed("players"))?;
        players.push(decode_player(&row, seat)?);
        let zones = field::<BTreeMap<String, Vec<String>>>(&row, "zones")?;
        for (name, members) in zones {
            let zone = match name.as_str() {
                "library" => Zone::Library,
                "hand" => Zone::Hand,
                "battlefield" => Zone::Battlefield,
                "graveyard" => Zone::Graveyard,
                "exile" => Zone::Exile,
                "command" => Zone::Command,
                "outside" if members.is_empty() => continue,
                _ => return Err(unsupported(&format!("players.{seat}.zones.{name}"))),
            };
            for key in members {
                let raw = raw_cards
                    .remove(&key)
                    .ok_or_else(|| malformed("duplicate or absent card membership"))?;
                let card = decode_card(raw, &key, &seats)?;
                let index = if zone == Zone::Battlefield {
                    card.controller
                } else {
                    card.owner
                };
                if zone != card.zone || seats[usize::from(index.0)] != *seat {
                    return Err(malformed(
                        "card membership does not match zone and owner/controller",
                    ));
                }
                cards.push(card);
            }
        }
    }
    if !raw_cards.is_empty() || !raw_players.is_empty() {
        return Err(unsupported("state.cards/players unindexed members"));
    }
    let registered: BTreeMap<String, Vec<String>> = raw_member(verified, "commander_oracle_ids")?;
    if registered.len() != seats.len() {
        return Err(malformed("commander_oracle_ids"));
    }
    for (index, seat) in seats.iter().enumerate() {
        let expected = cards
            .iter()
            .filter(|card| {
                card.owner == SeatId(index as u16) && card.commander_designation.is_some()
            })
            .map(|card| card.definition.as_str())
            .collect::<Vec<_>>();
        if registered
            .get(seat)
            .map(|ids| ids.iter().map(String::as_str).collect::<Vec<_>>())
            != Some(expected)
        {
            return Err(malformed(
                "registered physical commander does not match legacy declaration",
            ));
        }
    }
    Ok(LegacyPriorityCandidate {
        game_id: raw_member(verified, "game_id")?,
        revision: verified.revision(),
        timestamp: raw_member(verified, "timestamp_sequence")?,
        seed,
        config,
        players,
        cards,
        active,
        priority,
        passes,
        decision,
        turn: raw_member(verified, "turn_sequence")?,
        step,
    })
}

fn validate_history_boundary(verified: &VerifiedCheckpoint) -> io::Result<()> {
    if let Some(history) = optional_member::<Value>(verified, "turn_history")? {
        let history = history
            .as_object()
            .ok_or_else(|| malformed("turn_history"))?;
        for (key, value) in history {
            match key.as_str() {
                "turn_sequence"
                    if value.as_u64() == Some(raw_member(verified, "turn_sequence")?) => {}
                "first_combat_progress" if value.as_str() == Some("pending") => {}
                "events" | "combat_phases_begun" if neutral(value) => {}
                key if TURN_HISTORY_MARKERS.contains(&key) && value.as_u64().is_some() => {}
                _ => return Err(unsupported(&format!("turn_history.{key}"))),
            }
        }
    }
    if let Some(history) = optional_member::<Value>(verified, "spell_resolution_name_ledger")? {
        allow_keys(
            &history,
            "spell_resolution_name_ledger",
            &["cast_history", "history", "pending", "schema_version"],
        )?;
        require_neutral(&history, "spell_resolution_name_ledger", &["pending"])?;
        for (key, book) in [
            ("cast_history", "counts_by_caster"),
            ("history", "names_by_controller"),
        ] {
            if let Some(row) = history.get(key) {
                allow_keys(row, key, &[book, "schema_version"])?;
                require_neutral(row, key, &[book])?;
            }
        }
    }
    if let Some(watch) = optional_member::<Value>(verified, "mandatory_linked_loop")? {
        allow_keys(
            &watch,
            "mandatory_linked_loop",
            &[
                "anchor",
                "cursor",
                "distance",
                "family",
                "schema_version",
                "stride",
            ],
        )?;
        require_neutral(
            &watch,
            "mandatory_linked_loop",
            &["anchor", "cursor", "distance", "family"],
        )?;
    }
    Ok(())
}

fn decode_player(row: &Value, seat: &str) -> io::Result<LegacyPriorityPlayer> {
    let path = format!("players.{seat}");
    allow_keys(row, &path, PLAYER_KEYS)?;
    require_neutral(
        row,
        &path,
        &[
            "attachments",
            "commander_pairing",
            "counters",
            "counter_timestamps",
            "dungeon_journey",
        ],
    )?;
    if field::<String>(row, "seat")? != seat
        || !field::<bool>(row, "in_game")?
        || !field::<bool>(row, "kept_hand")?
    {
        return Err(unsupported(&path));
    }
    let policy: Value = field(row, "yield_policy")?;
    allow_keys(&policy, &format!("{path}.yield_policy"), YIELD_KEYS)?;
    if policy.get("mode").and_then(Value::as_str) != Some("none") {
        return Err(unsupported(&format!("{path}.yield_policy")));
    }
    if let Some(stats) = row.get("stats") {
        allow_keys(
            stats,
            &format!("{path}.stats"),
            &[
                "cards_drawn_by_turn",
                "cards_drawn_in_draw_step_by_turn",
                "decision_optimization",
                "shuffle_count",
                "lands_played_by_turn",
            ],
        )?;
    }
    let pool: BTreeMap<String, u32> = field(row, "mana_pool")?;
    let mut mana = [0; 6];
    for (key, amount) in pool {
        let index = ["W", "U", "B", "R", "G", "C"]
            .iter()
            .position(|color| *color == key)
            .ok_or_else(|| malformed("player.mana_pool"))?;
        mana[index] = amount;
    }
    Ok(LegacyPriorityPlayer {
        label: seat.into(),
        life: field(row, "life")?,
        poison: field(row, "poison")?,
        energy: field(row, "energy")?,
        mana,
        turns_begun: field(row, "turns_begun")?,
        last_upkeep_timestamp: optional(row, "last_upkeep_timestamp")?.unwrap_or(0),
        land_plays_remaining: field(row, "land_plays_remaining")?,
        max_hand_size: field(row, "max_hand_size")?,
        mulligans_taken: field(row, "mulligans_taken")?,
        attempted_empty_draw: field(row, "attempted_empty_draw")?,
        commander_casts: field(row, "commander_casts")?,
        commander_damage: field(row, "commander_damage_received")?,
    })
}

fn decode_card(row: Value, key: &str, seats: &[String]) -> io::Result<LegacyPriorityCard> {
    let path = format!("cards.{key}");
    allow_keys(&row, &path, CARD_KEYS)?;
    require_neutral(
        &row,
        &path,
        &[
            "active_face",
            "annotations",
            "attached_to",
            "attachments",
            "attacking",
            "battle_protector",
            "blocking",
            "class_level",
            "face_down",
            "goaded_by",
            "harnessed",
            "has_left_battlefield",
            "is_token",
            "keyword_counter_timestamps",
            "monstrous_value",
            "phased_out",
            "phasing_record",
            "regeneration_shields",
            "renowned",
            "shared_type_doors",
            "source_continuity",
            "suspected_at",
            "temporary_keywords",
            "transform_count",
            "unearthed",
            "world_supertype_timestamp",
        ],
    )?;
    if field::<String>(&row, "object_id")? != key
        || optional::<String>(&row, "object_kind")?
            .as_deref()
            .unwrap_or("card")
            != "card"
    {
        return Err(malformed(&path));
    }
    let zone: Zone = field(&row, "zone")?;
    let commander_designation: Option<String> = optional(&row, "commander_designation_id")?;
    if field::<bool>(&row, "is_commander")? != commander_designation.is_some() {
        return Err(unsupported(&format!("{path}.commander_designation_id")));
    }
    let incarnation = field(&row, "zone_change_counter")?;
    let prior_choice: Option<String> = optional(&row, "commander_zone_choice_logical_id")?;
    let legal_current_choice = format!("{key}@{incarnation}");
    if prior_choice
        .as_ref()
        .is_some_and(|choice| choice != &legal_current_choice)
    {
        return Err(unsupported(&format!(
            "{path}.commander_zone_choice_logical_id"
        )));
    }
    Ok(LegacyPriorityCard {
        definition: field(&row, "oracle_id")?,
        printed_name: field(&row, "printed_name")?,
        historical_object_id: key.into(),
        historical_ref: field(&row, "ref")?,
        commander_zone_pending: commander_designation.is_some()
            && prior_choice.is_none()
            && matches!(zone, Zone::Graveyard | Zone::Exile),
        commander_designation,
        owner: current_seat(seats, &field::<String>(&row, "owner")?, &path)?,
        controller: current_seat(seats, &field::<String>(&row, "controller")?, &path)?,
        zone,
        incarnation,
        timestamp: field(&row, "zone_timestamp")?,
        control_since: field(&row, "acquired_control_turn_count")?,
        control_timestamp: optional(&row, "acquired_control_timestamp")?.unwrap_or(0),
        entered_on: field(&row, "entered_battlefield_turn_sequence")?,
        tapped: field(&row, "tapped")?,
        marked_damage: field(&row, "marked_damage")?,
        deathtouch_damage: field(&row, "deathtouch_damage")?,
        counters: field(&row, "counters")?,
        known_to: decode_seats(&row, "known_to", seats)?,
        revealed_to: decode_seats(&row, "revealed_to", seats)?,
    })
}

fn decode_seats(row: &Value, key: &str, seats: &[String]) -> io::Result<BTreeSet<SeatId>> {
    let labels: Vec<String> = field(row, key)?;
    let count = labels.len();
    let ids = labels
        .into_iter()
        .map(|label| current_seat(seats, &label, key))
        .collect::<io::Result<BTreeSet<_>>>()?;
    if ids.len() != count {
        return Err(malformed(key));
    }
    Ok(ids)
}

// Catalog generation's current v3 priority compatibility versions. Absent
// markers retain the legacy absence shape; new present values need evidence.
const VERSION_MARKERS: &[(&str, u64)] = &[
    ("ability_source_information_version", 4),
    ("attacking_entry_publication_version", 2),
    ("battle_cry_resolution_version", 1),
    ("battlefield_entry_player_version", 2),
    ("block_characteristics_version", 1),
    ("card_play_event_fact_version", 1),
    ("cast_event_type_snapshot_version", 1),
    ("cast_face_offers_version", 2),
    ("cast_source_placement_version", 1),
    ("characteristic_query_boundary_version", 4),
    ("commander_damage_identity_version", 2),
    ("committed_library_search_version", 1),
    ("continuous_dependency_order_version", 1),
    ("control_history_version", 2),
    ("counter_quantity_provenance_version", 1),
    ("damage_prevention_result_version", 1),
    ("declare_attack_cast_version", 1),
    ("departed_turn_boundary_version", 1),
    ("discard_effect_origin_version", 1),
    ("discard_event_journal_version", 1),
    ("effect_destruction_replacement_version", 1),
    ("elimination_event_publication_version", 1),
    ("enlist_offer_version", 1),
    ("entry_timestamp_version", 1),
    ("evoke_resolution_version", 3),
    ("evolve_entrant_lki_version", 1),
    ("explore_action_version", 1),
    ("face_down_characteristics_version", 1),
    ("face_down_departure_reveal_version", 1),
    ("face_status_timestamp_version", 1),
    ("fetch_entry_placement_version", 1),
    ("keyword_counter_timestamp_version", 2),
    ("land_entry_affordability_version", 1),
    ("land_mana_tap_event_version", 1),
    ("legend_rule_choice_version", 1),
    ("legendary_sorcery_rule_version", 1),
    ("library_selection_knowledge_version", 1),
    ("life_payment_log_version", 1),
    ("mana_auto_payment_preference_version", 3),
    ("mana_cost_order_version", 1),
    ("mana_origin_version", 1),
    ("mana_source_counter_payment_version", 1),
    ("mana_undo_version", 2),
    ("modal_dfc_transform_version", 1),
    ("ninjutsu_band_retention_version", 1),
    ("ninjutsu_reveal_version", 1),
    ("permanent_entry_identity_version", 1),
    ("permanent_event_state_version", 2),
    ("phasing_lifecycle_version", 3),
    ("post_resolution_priority_version", 1),
    ("predefined_token_name_version", 1),
    ("printed_mana_cost_version", 4),
    ("priority_concession_stabilization_version", 1),
    ("qualified_attack_facts_version", 3),
    ("rad_trigger_version", 1),
    ("registered_identity_version", 1),
    ("saga_intrinsic_ability_version", 2),
    ("shield_counter_damage_version", 1),
    ("spell_mana_counts_version", 1),
    ("split_permanent_face_values_version", 2),
    ("stack_resolution_authority_version", 2),
    ("tap_state_event_version", 1),
    ("target_announcement_timing_version", 1),
    ("token_copy_value_version", 1),
    ("transform_event_characteristics_version", 1),
    ("transform_timestamp_version", 1),
    ("treasure_mana_origin_version", 1),
    ("unblocked_attacker_event_version", 2),
    ("unearth_leave_replacement_version", 1),
    ("ward_discard_order_version", 1),
    ("ward_mana_offer_version", 1),
];

const TURN_HISTORY_MARKERS: &[&str] = &[
    "schema_version",
    "arrival_history_version",
    "combat_phase_history_version",
    "committed_occurrence_history_version",
    "controlled_creature_counter_history_version",
    "creature_counter_placement_history_version",
    "creature_spell_counter_history_version",
    "crew_history_version",
    "crime_history_version",
    "cycling_history_version",
    "damage_life_history_version",
    "death_name_history_version",
    "departure_history_version",
    "draw_identity_history_version",
    "entry_creature_subtype_history_version",
    "equip_activation_history_version",
    "exert_occurrence_history_version",
    "first_life_gain_history_version",
    "graveyard_type_history_version",
    "land_play_history_version",
    "loyalty_permission_history_version",
    "mill_history_version",
    "permanent_counter_receipt_history_version",
    "permanent_death_history_version",
    "permanent_entry_token_history_version",
    "plus_one_counter_placement_history_version",
    "public_movement_history_version",
    "spell_cast_value_history_version",
    "spell_color_history_version",
    "spell_mana_history_version",
    "spell_origin_history_version",
    "treasure_cast_history_version",
    "venture_history_version",
];
