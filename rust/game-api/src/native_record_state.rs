//! Decode the verified ordinary priority subset without retaining raw state.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::{
    artifacts::Catalog,
    events::EventId,
    scheduler::Step,
    state::{
        GameConfig, ManaPool, ReversibleManaStamp, SeatId, State, Zone,
        legacy::{
            LegacyManaSource, LegacyPriorityCandidate, LegacyPriorityCard, LegacyPriorityPlayer,
        },
        legacy_stack::{HistoricalObjectOccurrence, LegacyPriorityAuthority, LegacyStackRegion},
    },
};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json, value::RawValue};

use crate::native_record::{
    dialect::{LegacyDialect, MarkerPresence, StateMarker},
    fixed_basic_source,
    stack::{self, HistoricPriorityBoundary, StackSource},
};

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
    "departed_life",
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
    "post_resolution_priority_seat",
    "priority_concession_resume_from",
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
    "activation_uses",
    "active_face",
    "annotations",
    "attached_to",
    "attachment_effect",
    "attachment_timestamp",
    "attachments",
    "attacking",
    "battle_protector",
    "blocking",
    "chosen_color",
    "chosen_creature_type",
    "chosen_opponent",
    "chosen_player",
    "chosen_siege_mode",
    "class_level",
    "commander_designation_id",
    "commander_zone_choice_logical_id",
    "controller",
    "copied_token_form",
    "counters",
    "deathtouch_damage",
    "entered_battlefield_turn_sequence",
    "exile_designation",
    "face_down",
    "face_down_form",
    "goad_designations",
    "goaded_by",
    "harnessed",
    "has_left_battlefield",
    "initial_identity",
    "is_commander",
    "is_token",
    "keyword_counter_timestamps",
    "known_to",
    "manifest_arrival",
    "marked_damage",
    "monstrous_value",
    "object_id",
    "object_kind",
    "oracle_id",
    "owner",
    "permanent_statuses",
    "phased_out",
    "phasing_record",
    "printing",
    "printed_name",
    "ref",
    "regeneration_shields",
    "registered_copy",
    "renowned",
    "revealed_to",
    "shared_type_doors",
    "source_continuity",
    "suspected_at",
    "tapped",
    "temporary_keywords",
    "transform_count",
    "turn_face_up_cost",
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

pub(crate) const MANA_SYMBOLS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
pub(crate) const EVENT_OBSERVERS: [&str; 3] = ["arbiter", "analyst", "spectator"];
pub(crate) const PLAYER_ZONES: &[(Zone, &str)] = &[
    (Zone::Library, "library"),
    (Zone::Hand, "hand"),
    (Zone::Battlefield, "battlefield"),
    (Zone::Exile, "exile"),
    (Zone::Graveyard, "graveyard"),
    (Zone::Command, "command"),
    (Zone::Outside, "outside"),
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

/// Decodes a required checkpoint member, mapping deserialization failures to
/// `ErrorKind::InvalidData` via [`malformed`] (distinct from
/// `checkpoint_io::read_member`, which maps them to `ErrorKind::Other`).
pub(crate) fn raw_member<T: DeserializeOwned>(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<T> {
    verified
        .state_member(key)
        .and_then(|raw| serde_json::from_str(raw.get()).ok())
        .ok_or_else(|| malformed(key))
}

/// Decodes an optional checkpoint member, mapping deserialization failures to
/// `ErrorKind::InvalidData` via [`malformed`] (distinct from
/// `checkpoint_io::read_optional_member`, which maps them to `ErrorKind::Other`).
pub(crate) fn optional_member<T: DeserializeOwned>(
    verified: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<Option<T>> {
    verified
        .state_member(key)
        .map(|raw| serde_json::from_str(raw.get()).map_err(|_| malformed(key)))
        .transpose()
}

pub(crate) fn logical_object_id(object_id: &str, incarnation: impl std::fmt::Display) -> String {
    format!("{object_id}@{incarnation}")
}

pub(crate) fn parse_logical_incarnation(logical: &str, object_id: &str) -> Option<u32> {
    logical
        .strip_prefix(object_id)?
        .strip_prefix('@')?
        .parse()
        .ok()
}

pub(crate) fn mana_total(pool: ManaPool) -> u64 {
    pool.iter().map(|&units| u64::from(units)).sum()
}

pub(crate) fn bump_u64(current: u64, delta: u64, path: &str) -> io::Result<u64> {
    current.checked_add(delta).ok_or_else(|| malformed(path))
}

pub(crate) fn phase_step(verified: &VerifiedCheckpoint) -> io::Result<(String, String)> {
    Ok((raw_member(verified, "phase")?, raw_member(verified, "step")?))
}

pub(crate) fn step_from_phase_step(phase: &str, step: &str) -> io::Result<Step> {
    match (phase, step) {
        ("precombat_main", "main") => Ok(Step::PrecombatMain),
        ("postcombat_main", "main") => Ok(Step::PostcombatMain),
        ("beginning", "upkeep") => Ok(Step::Upkeep),
        ("beginning", "draw") => Ok(Step::Draw),
        ("ending", "end_step") => Ok(Step::End),
        ("combat", "beginning_combat") => Ok(Step::BeginningCombat),
        _ => Err(unsupported("state.phase+step")),
    }
}

pub(crate) fn player_label<'a>(state: &'a State, seat: SeatId) -> io::Result<&'a str> {
    state
        .player(seat)
        .map(|player| player.label.as_str())
        .map_err(io::Error::other)
}

pub(crate) fn player_labels(state: &State) -> Vec<&str> {
    state
        .players()
        .iter()
        .map(|player| player.label.as_str())
        .collect()
}

pub(crate) fn public_event_visibility(state: &State) -> Vec<&str> {
    let mut visibility = player_labels(state);
    visibility.extend(EVENT_OBSERVERS);
    visibility
}

pub(crate) fn require_empty_mana_pool(pool: &Value, path: &str) -> io::Result<()> {
    let Some(map) = pool.as_object() else {
        return Err(malformed(path));
    };
    if map.values().any(|amount| amount.as_u64() != Some(0)) {
        return Err(unsupported(path));
    }
    Ok(())
}

pub(crate) fn strip_offer_envelope(mut offered: Value, path: &str) -> io::Result<Value> {
    let body = offered.as_object_mut().ok_or_else(|| malformed(path))?;
    body.remove("id");
    body.remove("action");
    Ok(offered)
}

pub(crate) fn seat_id(seats: &[String], label: &str, path: &str) -> io::Result<SeatId> {
    seats
        .iter()
        .position(|seat| seat == label)
        .and_then(|index| u16::try_from(index).ok())
        .map(SeatId)
        .ok_or_else(|| malformed(path))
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

pub(crate) fn decode(
    verified: &VerifiedCheckpoint,
    catalog: &Catalog,
) -> io::Result<(LegacyPriorityCandidate, LegacyDialect, Value)> {
    decode_in_scope(verified, catalog, false)
}

pub(crate) fn decode_verified_control_history(
    verified: &VerifiedCheckpoint,
    catalog: &Catalog,
) -> io::Result<(LegacyPriorityCandidate, LegacyDialect, Value)> {
    decode_in_scope(verified, catalog, true)
}

fn decode_in_scope(
    verified: &VerifiedCheckpoint,
    catalog: &Catalog,
    verified_control_history: bool,
) -> io::Result<(LegacyPriorityCandidate, LegacyDialect, Value)> {
    for key in verified.state_member_names() {
        if !TOP_LEVEL.contains(&key) && !LegacyDialect::knows_state_marker(key) {
            return Err(unsupported(&format!("state.{key}")));
        }
    }
    if optional_member::<bool>(verified, "game_over")?.unwrap_or(false) {
        return Err(unsupported("the verified historical match is terminal"));
    }
    let config_markers = raw_member::<BTreeMap<String, Box<RawValue>>>(verified, "config")?;
    let dialect = if verified_control_history {
        LegacyDialect::decode_for_verified_control_history(verified, &config_markers)?
    } else {
        LegacyDialect::decode(verified, &config_markers)?
    };
    for key in [
        "annotations",
        "capabilities",
        "continuous_effects",
        "damage_prevention_shields",
        "damage_redirections",
        "delayed_triggers",
        "draw",
        "events",
        "extra_turns",
        "game_over",
        "monarch",
        "pending_trigger_batches",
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
    let seats: Vec<String> = raw_member(verified, "turn_order")?;
    if !(2..=6).contains(&seats.len()) || seats.iter().collect::<BTreeSet<_>>().len() != seats.len()
    {
        return Err(malformed("turn_order"));
    }
    reject_unconverted_priority_anchors(verified, &seats)?;
    let active: String = raw_member(verified, "active_player")?;
    let priority: String = raw_member(verified, "priority_player")?;
    let passes: Vec<String> = raw_member(verified, "priority_passes")?;
    let eliminated = validate_eliminated_players(verified, &seats, &active, &priority, &passes)?;
    let timestamp_sequence: u64 = raw_member(verified, "timestamp_sequence")?;
    let commander_identity_v2 =
        dialect.state_marker(StateMarker::CommanderDamageIdentityVersion)
            == MarkerPresence::Version(2);
    let turn: u64 = raw_member(verified, "turn_sequence")?;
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
    if field::<String>(&raw_turn, "player")? != active {
        return Err(malformed("current_turn.player"));
    }
    let (phase_name, step_name) = phase_step(verified)?;
    let step = step_from_phase_step(&phase_name, &step_name)?;
    let refs: BTreeMap<String, u64> = raw_member(verified, "ref_counters")?;
    validate_combat_boundary(
        &raw_member(verified, "combat")?,
        step,
        &seats,
        &active,
        &eliminated,
        refs.get("CD").copied(),
    )?;
    validate_history_boundary(verified, step, &seats)?;
    let legacy_config: Value = raw_member(verified, "config")?;
    let config = &legacy_config;
    allow_keys(config, "config", CONFIG_KEYS)?;
    require_neutral(
        config,
        "config",
        &[
            "archenemy_seat",
            "giant_order",
            "giant_teams",
            "multiplayer",
            "vanguard_modifiers",
        ],
    )?;
    let strict_mana: bool = field(config, "strict_mana")?;
    let strict_timing: bool = field(config, "strict_timing")?;
    if field::<String>(config, "format_name")? != "commander"
        || field::<String>(config, "review_profile")? != "commander_review"
        || field::<bool>(config, "auto_pass_empty_priority")?
        || !strict_mana
        || !strict_timing
    {
        return Err(unsupported("state.config ordinary priority profile"));
    }
    let seed = field(config, "seed")?;
    let config = GameConfig {
        starting_life: field(config, "starting_life")?,
        opening_hand_size: field(config, "opening_hand_size")?,
        max_hand_size: 7,
        free_mulligans: optional(config, "free_mulligans")?,
        first_player_draws_on_turn_one: optional(config, "first_player_draws_on_turn_one")?,
        poison_to_lose: field(config, "poison_to_lose")?,
        commander_damage_to_lose: field(config, "commander_damage_to_lose")?,
        hidden_information_mode: optional(config, "hidden_information_mode")?.unwrap_or_default(),
        trace_level: optional(config, "trace_level")?.unwrap_or_default(),
        auto_resolve_registered_semantics: match config.get("auto_resolve_registered_semantics") {
            None => true,
            Some(Value::Bool(value)) => *value,
            Some(_) => return Err(malformed("config.auto_resolve_registered_semantics")),
        },
        auto_untap: optional(config, "auto_untap")?.unwrap_or(true),
        auto_draw: optional(config, "auto_draw")?.unwrap_or(true),
        realistic_mulligan_guard: optional(config, "realistic_mulligan_guard")?.unwrap_or(true),
        auto_pass_empty_priority: Some(false),
        manual_active_main_phase: optional(config, "manual_active_main_phase")?,
        max_players: config
            .get("max_players")
            .map(|_| field(config, "max_players"))
            .transpose()?
            .unwrap_or(6),
        setup_profile: config
            .get("profile")
            .map(|_| field(config, "profile"))
            .transpose()?
            .unwrap_or_default(),
        strict_mana,
        strict_timing,
        priority_controls: false,
        format: _quorune_rules_native::game::state::GameFormat::Commander,
        review_profile: _quorune_rules_native::game::artifacts::CapabilityProfile::CommanderReview,
        ..GameConfig::default()
    };
    let game_id: String = raw_member(verified, "game_id")?;
    let shared_rooms =
        optional_member::<u64>(verified, "split_permanent_face_values_version")? == Some(2);
    let registered_identity =
        dialect.state_marker(StateMarker::RegisteredIdentityVersion) == MarkerPresence::Version(1);
    let mut raw_cards = raw_member::<BTreeMap<String, Value>>(verified, "cards")?
        .into_iter()
        .map(|(key, raw)| {
            let card = decode_card(
                raw,
                &key,
                &seats,
                catalog,
                registered_identity,
                timestamp_sequence,
                turn,
            )?;
            Ok((key, card))
        })
        .collect::<io::Result<BTreeMap<_, _>>>()?;
    let native_stack_counter = refs.get("S").copied().unwrap_or_default();
    let stack_input = if raw_member::<Vec<Box<RawValue>>>(verified, "stack")?.is_empty() {
        stack::ImportedStackRegion {
            stack: LegacyStackRegion {
                next_stack: native_stack_counter,
                spells: Vec::new(),
            },
            physical_cards: Vec::new(),
        }
    } else {
        let sources = raw_cards
            .iter()
            .map(|(key, card)| {
                (
                    key.as_str(),
                    StackSource {
                        id: &card.historical_object_id,
                        definition: &card.definition,
                        public_ref: &card.historical_ref,
                        name: &card.printed_name,
                        controller: card.controller,
                        zone: card.zone,
                        incarnation: card.incarnation,
                    },
                )
            })
            .collect();
        stack::read_stack(
            verified
                .state_member("stack")
                .ok_or_else(|| malformed("stack"))?,
            &game_id,
            &seats,
            &sources,
            native_stack_counter,
            &dialect.ordinary_cast()?,
        )?
    };
    let (authority, _envelope) = stack::read_priority_authority(
        verified
            .state_member("pending_decision")
            .ok_or_else(|| malformed("pending_decision"))?,
        &seats,
        HistoricPriorityBoundary {
            revision: verified.revision(),
            decision_counter: refs
                .get("decision")
                .copied()
                .ok_or_else(|| malformed("ref_counters.decision"))?,
            active: &active,
            priority: &priority,
            passes: &passes,
            turn,
            step,
            step_occurrence: raw_member(verified, "phase_index")?,
            priority_epoch: raw_member(verified, "priority_epoch")?,
            shared_rooms,
        },
        &stack_input.stack,
    )?;
    let mut raw_players: BTreeMap<String, Value> = raw_member(verified, "players")?;
    let mut deck_names: BTreeMap<String, String> = raw_member(verified, "deck_names")?;
    let mut players = Vec::with_capacity(seats.len());
    let mut cards = Vec::with_capacity(raw_cards.len());
    for seat in &seats {
        let row = raw_players
            .remove(seat)
            .ok_or_else(|| malformed("players"))?;
        let player = decode_player(
            &row,
            seat,
            deck_names.remove(seat),
            &eliminated,
            timestamp_sequence,
            commander_identity_v2,
        )?;
        let in_game = player.in_game;
        players.push(player);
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
            if !in_game && !members.is_empty() {
                return Err(malformed(&format!("players.{seat}.zones.{name}")));
            }
            for key in members {
                let card = raw_cards
                    .remove(&key)
                    .ok_or_else(|| malformed("duplicate or absent card membership"))?;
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
    if !deck_names.is_empty() {
        return Err(malformed("deck_names contains an unknown seat"));
    }
    for key in stack_input.physical_cards {
        cards.push(
            raw_cards
                .remove(&key)
                .ok_or_else(|| malformed("duplicate or absent physical stack object"))?,
        );
    }
    if !raw_cards.is_empty() || !raw_players.is_empty() {
        return Err(unsupported("state.cards/players unindexed members"));
    }
    let registered: BTreeMap<String, Vec<String>> = raw_member(verified, "commander_oracle_ids")?;
    if registered.len() != seats.len() {
        return Err(malformed("commander_oracle_ids"));
    }
    for (index, seat) in seats.iter().enumerate() {
        let path = format!("commander_oracle_ids.{seat}");
        let declared = registered.get(seat).ok_or_else(|| malformed(&path))?;
        let mut physical = cards.iter().filter(|card| {
            card.owner == SeatId(index as u16) && card.commander_designation.is_some()
        });
        let first = match (
            players[index].in_game,
            declared.as_slice(),
            physical.next(),
            physical.next(),
        ) {
            (_, [definition], Some(card), None) if definition == &card.definition => card,
            // Eliminated seats have emptied zones (CR 800.4a), so their commander
            // need not remain physically present unless another seat controls it.
            (false, [definition], None, None) if !definition.is_empty() => continue,
            (_, [_, _], Some(_), Some(_)) | (false, [_, _], None, None) => {
                return Err(unsupported(&format!("{path} paired physical commanders")));
            }
            _ => return Err(malformed(&path)),
        };
        let expected = format!("commander:{seat}:1");
        if first.commander_designation.as_deref() != Some(expected.as_str()) {
            return Err(malformed(&format!(
                "cards.{}.commander_designation_id",
                first.historical_object_id,
            )));
        }
    }
    bind_reversible_sources(&mut players, &cards, &authority, catalog)?;
    Ok((
        LegacyPriorityCandidate {
            game_id,
            revision: verified.revision(),
            timestamp: timestamp_sequence,
            seed,
            config,
            players,
            cards,
            authority,
            stack: stack_input.stack,
            event_through: EventId(raw_member(verified, "event_sequence")?),
        },
        dialect,
        legacy_config,
    ))
}

fn bind_reversible_sources(
    players: &mut [LegacyPriorityPlayer],
    cards: &[LegacyPriorityCard],
    authority: &LegacyPriorityAuthority,
    catalog: &Catalog,
) -> io::Result<()> {
    for (index, player) in players.iter_mut().enumerate() {
        let count = player.mana_sources.len();
        for (position, lot) in player.mana_sources.iter_mut().enumerate() {
            let Some(stamp) = &mut lot.reversible else {
                continue;
            };
            let path = format!("players.{}.stats.reversible_mana_activations", player.label);
            if index != usize::from(authority.actor.0) || position + 1 != count {
                return Err(unsupported(&path));
            }
            if stamp.turn_sequence != authority.turn
                || stamp.step != authority.step
                || stamp.priority_epoch != authority.priority_epoch
            {
                return Err(malformed(&path));
            }
            let object = cards
                .iter()
                .find(|card| card.historical_object_id == lot.source.id)
                .filter(|card| {
                    card.incarnation == lot.source.incarnation
                        && card.historical_ref == lot.public_ref
                        && card.controller == authority.actor
                        && card.zone == Zone::Battlefield
                        && card.tapped
                        && card.last_activation_turn == Some(authority.turn)
                })
                .ok_or_else(|| malformed(&path))?;
            let definition = catalog
                .card(&object.definition)
                .ok_or_else(|| malformed(&path))?;
            let [program] = definition.abilities.as_slice() else {
                return Err(unsupported(&path));
            };
            let (wire, color) =
                fixed_basic_source(definition, program).ok_or_else(|| unsupported(&path))?;
            if stamp.ability != wire || mana_total(lot.bundle) != 1 || lot.bundle[color.index()] != 1
            {
                return Err(malformed(&path));
            }
            stamp.ability.clone_from(&program.id);
        }
    }
    Ok(())
}

fn validate_combat_boundary(
    combat: &Value,
    step: Step,
    seats: &[String],
    active: &str,
    eliminated: &BTreeSet<String>,
    sequence: Option<u64>,
) -> io::Result<()> {
    allow_keys(combat, "combat", COMBAT_KEYS)?;
    let combat = combat
        .as_object()
        .ok_or_else(|| malformed("state.combat"))?;
    if step != Step::BeginningCombat {
        if combat.values().all(neutral) {
            return Ok(());
        }
        return Err(unsupported("unconverted historical combat state"));
    }
    let at = seats
        .iter()
        .position(|seat| seat == active)
        .ok_or_else(|| malformed("combat active pilot"))?;
    let defenders = seats
        .iter()
        .cycle()
        .skip(at + 1)
        .take(seats.len() - 1)
        .filter(|seat| !eliminated.contains(*seat))
        .collect::<Vec<_>>();
    let expected = sequence
        .filter(|count| *count != 0)
        .map(|count| format!("CD{count}"));
    if expected.as_deref() != combat.get("damage_sequence_id").and_then(Value::as_str)
        || expected.is_none()
        || combat.get("defending_players") != Some(&json!(defenders))
        || combat.iter().any(|(key, value)| {
            !matches!(key.as_str(), "damage_sequence_id" | "defending_players") && !neutral(value)
        })
    {
        return Err(unsupported(
            "unconverted beginning-combat declaration or sequence",
        ));
    }
    Ok(())
}

fn validate_history_boundary(
    verified: &VerifiedCheckpoint,
    step: Step,
    seats: &[String],
) -> io::Result<()> {
    if let Some(history) = optional_member::<Value>(verified, "turn_history")? {
        let history = history
            .as_object()
            .ok_or_else(|| malformed("turn_history"))?;
        for (key, value) in history {
            match key.as_str() {
                "turn_sequence"
                    if value.as_u64() == Some(raw_member(verified, "turn_sequence")?) => {}
                "first_combat_progress"
                    if value.as_str() == Some("pending") && step != Step::BeginningCombat => {}
                "first_combat_progress"
                    if value.as_str() == Some("beginning_combat")
                        && step == Step::BeginningCombat => {}
                "combat_phases_begun"
                    if value.as_u64() == Some(u64::from(step == Step::BeginningCombat))
                        || step != Step::BeginningCombat && neutral(value) => {}
                "events" => {
                    for entry in value
                        .as_array()
                        .ok_or_else(|| malformed("turn_history.events"))?
                    {
                        allow_keys(
                            entry,
                            "turn_history.events",
                            &[
                                "actor",
                                "amount",
                                "creature_subtypes",
                                "kind",
                                "object_incarnation",
                                "origin",
                                "spell_colors",
                                "target",
                                "target_kind",
                                "target_object_incarnation",
                                "token",
                                "types",
                            ],
                        )?;
                        match entry["kind"].as_str() {
                            Some(
                                "permanent_entered"
                                | "land_played"
                                | "spell_mana_spent"
                                | "spell_cast"
                                | "crime_committed"
                                | "player_lost_life"
                                | "player_damaged"
                                | "card_arrived_graveyard",
                            ) => {}
                            _ => {
                                return Err(unsupported(
                                    "turn_history event requires an unconverted active-history mechanic",
                                ));
                            }
                        }
                    }
                }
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
        if let Some(row) = history.get("history") {
            allow_keys(row, "history", &["names_by_controller", "schema_version"])?;
            let names: Option<BTreeMap<String, Vec<String>>> =
                optional(row, "names_by_controller")?;
            if names.is_some_and(|names| {
                names.into_iter().any(|(controller, entries)| {
                    !seats.contains(&controller)
                        || entries.iter().any(|name| name.is_empty())
                        || entries.iter().collect::<BTreeSet<_>>().len() != entries.len()
                })
            }) {
                return Err(malformed(
                    "resolved name history has an unknown controller or invalid names",
                ));
            }
        }
        if let Some(row) = history.get("cast_history") {
            allow_keys(row, "cast_history", &["counts_by_caster", "schema_version"])?;
            let _: Option<BTreeMap<String, BTreeMap<String, u64>>> =
                optional(row, "counts_by_caster")?;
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireManaLot {
    bundle: BTreeMap<String, u32>,
    producer_identity: [String; 2],
    restriction: Option<()>,
    snow: bool,
    source_ref: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireManaUndo {
    ability_id: String,
    bundle: BTreeMap<String, u32>,
    phase: String,
    previous_activation: Option<(String, u64)>,
    priority_epoch: u64,
    source_logical_object_id: String,
    source_object_id: String,
    source_ref: String,
    step: String,
    turn_sequence: u64,
}

fn mana_bundle(pool: BTreeMap<String, u32>) -> io::Result<ManaPool> {
    let mut result = [0; 6];
    for (key, amount) in pool {
        let index = MANA_SYMBOLS
            .iter()
            .position(|symbol| *symbol == key)
            .ok_or_else(|| malformed("legacy mana symbol"))?;
        result[index] = amount;
    }
    Ok(result)
}

fn parse_mana_sources(stats: Option<&Value>, pool: ManaPool) -> io::Result<Vec<LegacyManaSource>> {
    let Some(stats) = stats else {
        return Ok(Vec::new());
    };
    let rows: Vec<WireManaLot> = optional(stats, "mana_provenance_v1")?.unwrap_or_default();
    let mut reversible: Vec<WireManaUndo> =
        optional(stats, "reversible_mana_activations")?.unwrap_or_default();
    let mut result = Vec::with_capacity(rows.len());
    for row in rows {
        if row.restriction.is_some() || row.snow {
            return Err(unsupported("legacy restricted or snow mana attribution"));
        }
        let [id, logical] = row.producer_identity;
        let incarnation = parse_logical_incarnation(&logical, &id)
            .ok_or_else(|| malformed("mana_provenance_v1.producer_identity"))?;
        let receipt = reversible
            .iter()
            .position(|receipt| {
                receipt.source_object_id == id
                    && receipt.source_logical_object_id == logical
                    && receipt.source_ref == row.source_ref
                    && receipt.bundle == row.bundle
            })
            .map(|index| reversible.remove(index));
        let reversible = if let Some(receipt) = receipt {
            let step = match (receipt.phase.as_str(), receipt.step.as_str()) {
                ("precombat_main", "main") => Step::PrecombatMain,
                ("postcombat_main", "main") => Step::PostcombatMain,
                _ => return Err(unsupported("legacy reversible mana step")),
            };
            let bundle = mana_bundle(row.bundle.clone())?;
            let mut before_pool = pool;
            for (balance, amount) in before_pool.iter_mut().zip(bundle) {
                *balance = balance
                    .checked_sub(amount)
                    .ok_or_else(|| malformed("legacy reversible mana exceeds pool"))?;
            }
            let previous_activation_turn = match receipt.previous_activation {
                Some((prior, turn)) if prior == logical && turn <= receipt.turn_sequence => {
                    Some(turn)
                }
                Some(_) => return Err(malformed("legacy previous activation identity")),
                None => None,
            };
            Some(ReversibleManaStamp {
                ability: receipt.ability_id,
                turn_sequence: receipt.turn_sequence,
                priority_epoch: receipt.priority_epoch,
                step,
                before_pool,
                previous_activation_turn,
            })
        } else {
            None
        };
        result.push(LegacyManaSource {
            source: HistoricalObjectOccurrence { id, incarnation },
            public_ref: row.source_ref,
            bundle: mana_bundle(row.bundle)?,
            reversible,
        });
    }
    if !reversible.is_empty() {
        return Err(malformed(
            "legacy reversible mana is not backed by a production lot",
        ));
    }
    Ok(result)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireLandPlayAccounting {
    version: u32,
    base_allowance: u32,
    played: u32,
}

fn validate_eliminated_players(
    verified: &VerifiedCheckpoint,
    seats: &[String],
    active: &str,
    priority: &str,
    passes: &[String],
) -> io::Result<BTreeSet<String>> {
    let eliminated_list =
        optional_member::<Vec<String>>(verified, "eliminated_players")?.unwrap_or_default();
    let mut eliminated = BTreeSet::new();
    for seat in eliminated_list {
        if !seats.contains(&seat)
            || seat == active
            || seat == priority
            || passes.contains(&seat)
            || !eliminated.insert(seat)
        {
            return Err(malformed("state.eliminated_players"));
        }
    }
    if seats.len().saturating_sub(eliminated.len()) < 2 {
        return Err(malformed("state.eliminated_players"));
    }
    if let Some(departed_life) =
        optional_member::<BTreeMap<String, i64>>(verified, "departed_life")?
    {
        for seat in departed_life.keys() {
            if !seats.contains(seat) || !eliminated.contains(seat) {
                return Err(malformed("state.departed_life"));
            }
        }
    }
    Ok(eliminated)
}

fn validate_upkeep_timestamp(
    last_upkeep: Option<u64>,
    timestamp_sequence: u64,
    turns_begun: u64,
    player_path: &str,
) -> io::Result<()> {
    if let Some(ts) = last_upkeep
        && (ts > timestamp_sequence || (ts > 0 && turns_begun == 0))
    {
        return Err(malformed(&format!("{player_path}.last_upkeep_timestamp")));
    }
    Ok(())
}

fn validate_commander_ledger(
    ledger: &BTreeMap<String, u32>,
    path: &str,
    identity_v2: bool,
) -> io::Result<()> {
    for key in ledger.keys() {
        if key.is_empty() || key.trim() != key {
            return Err(malformed(path));
        }
        if identity_v2 && key.starts_with("oracle:") {
            return Err(malformed(path));
        }
    }
    Ok(())
}

fn decode_player(
    row: &Value,
    seat: &str,
    deck_name: Option<String>,
    eliminated: &BTreeSet<String>,
    timestamp_sequence: u64,
    commander_identity_v2: bool,
) -> io::Result<LegacyPriorityPlayer> {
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
    if field::<String>(row, "seat")? != seat {
        return Err(malformed(&format!("{path}.seat")));
    }
    let in_game: bool = field(row, "in_game")?;
    if in_game == eliminated.contains(seat) {
        return Err(malformed(&format!("{path}.in_game")));
    }
    if !field::<bool>(row, "kept_hand")? {
        return Err(unsupported(&path));
    }
    let policy: Value = field(row, "yield_policy")?;
    allow_keys(&policy, &format!("{path}.yield_policy"), YIELD_KEYS)?;
    if policy.get("mode").and_then(Value::as_str) != Some("none") {
        return Err(unsupported(&format!("{path}.yield_policy")));
    }
    let stats = row.get("stats");
    if let Some(stats) = stats {
        allow_keys(
            stats,
            &format!("{path}.stats"),
            &[
                "cards_drawn_by_turn",
                "cards_drawn_in_draw_step_by_turn",
                "decision_optimization",
                "shuffle_count",
                "lands_played_by_turn",
                "land_play_accounting_v2",
                "mana_provenance_v1",
                "reversible_mana_activations",
            ],
        )?;
    }
    let land_plays_remaining = field(row, "land_plays_remaining")?;
    if let Some(accounting) = stats
        .map(|s| optional::<WireLandPlayAccounting>(s, "land_play_accounting_v2"))
        .transpose()?
        .flatten()
    {
        let accounting_path = format!("{path}.stats.land_play_accounting_v2");
        if accounting.version != 2 || accounting.base_allowance != 1 || accounting.played > 1 {
            return Err(unsupported(&accounting_path));
        }
        if accounting.base_allowance - accounting.played != land_plays_remaining {
            return Err(malformed(&accounting_path));
        }
    }
    let mana = mana_bundle(field(row, "mana_pool")?)?;
    let mana_sources = parse_mana_sources(stats, mana)?;
    if !in_game {
        if mana != [0; 6] {
            return Err(malformed(&format!("{path}.mana_pool")));
        }
        if !mana_sources.is_empty() {
            return Err(malformed(&format!("{path}.stats.mana_provenance_v1")));
        }
    }
    let turns_begun: u64 = field(row, "turns_begun")?;
    let last_upkeep_timestamp: Option<u64> = optional(row, "last_upkeep_timestamp")?;
    validate_upkeep_timestamp(last_upkeep_timestamp, timestamp_sequence, turns_begun, &path)?;
    let commander_casts: BTreeMap<String, u32> = field(row, "commander_casts")?;
    let commander_damage: BTreeMap<String, u32> = field(row, "commander_damage_received")?;
    validate_commander_ledger(
        &commander_casts,
        &format!("{path}.commander_casts"),
        commander_identity_v2,
    )?;
    validate_commander_ledger(
        &commander_damage,
        &format!("{path}.commander_damage_received"),
        commander_identity_v2,
    )?;
    Ok(LegacyPriorityPlayer {
        label: seat.into(),
        deck_name,
        in_game,
        life: field(row, "life")?,
        poison: field(row, "poison")?,
        energy: field(row, "energy")?,
        mana,
        mana_sources,
        turns_begun,
        last_upkeep_timestamp,
        land_plays_remaining,
        max_hand_size: field(row, "max_hand_size")?,
        mulligans_taken: field(row, "mulligans_taken")?,
        attempted_empty_draw: field(row, "attempted_empty_draw")?,
        commander_casts,
        commander_damage,
    })
}

fn decode_card(
    row: Value,
    key: &str,
    seats: &[String],
    catalog: &Catalog,
    registered_identity: bool,
    timestamp_sequence: u64,
    turn_sequence: u64,
) -> io::Result<LegacyPriorityCard> {
    let path = format!("cards.{key}");
    allow_keys(&row, &path, CARD_KEYS)?;
    validate_physical_object_kind(&row, &path)?;
    require_neutral(
        &row,
        &path,
        &[
            "active_face",
            "attached_to",
            "attachments",
            "attacking",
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
        ],
    )?;
    if field::<String>(&row, "object_id")? != key {
        return Err(malformed(&path));
    }
    let zone: Zone = field(&row, "zone")?;
    let face_down = matches!(row.get("face_down"), Some(Value::Bool(true)));
    validate_extended_card_fields(
        &row,
        &path,
        seats,
        zone,
        face_down,
        timestamp_sequence,
        turn_sequence,
    )?;
    let commander_designation: Option<String> = optional(&row, "commander_designation_id")?;
    if field::<bool>(&row, "is_commander")? != commander_designation.is_some() {
        return Err(unsupported(&format!("{path}.commander_designation_id")));
    }
    let incarnation = field(&row, "zone_change_counter")?;
    let annotations: Value = field(&row, "annotations")?;
    allow_keys(
        &annotations,
        &format!("{path}.annotations"),
        &["last_permanent_activation"],
    )?;
    let legal_current_choice = logical_object_id(key, incarnation);
    let last_activation_turn =
        match optional::<(String, u64)>(&annotations, "last_permanent_activation")? {
            Some((id, turn)) if id == legal_current_choice && zone == Zone::Battlefield => {
                Some(turn)
            }
            Some(_) => return Err(malformed("last_permanent_activation")),
            None => None,
        };

    let prior_choice: Option<String> = optional(&row, "commander_zone_choice_logical_id")?;
    if prior_choice
        .as_ref()
        .is_some_and(|choice| choice != &legal_current_choice)
    {
        return Err(unsupported(&format!(
            "{path}.commander_zone_choice_logical_id"
        )));
    }
    let owner = seat_id(seats, &field::<String>(&row, "owner")?, &path)?;
    let mut known_to = decode_seats(&row, "known_to", seats)?;
    let mut revealed_to = decode_seats(&row, "revealed_to", seats)?;
    if zone == Zone::Stack && revealed_to.is_empty() && known_to.iter().copied().eq([owner]) {
        // The old physical card retains the prior hand knowledge. Its stack
        // frame (validated separately with full roster visibility) is public.
        // Preserve the wire values and derive the native public incarnation.
        known_to = (0..seats.len()).map(|index| SeatId(index as u16)).collect();
        revealed_to.clone_from(&known_to);
    }
    let definition: String = field(&row, "oracle_id")?;
    if registered_identity
        && commander_designation.is_some()
        && row.get("initial_identity").is_none()
    {
        return Err(malformed(&format!("{path}.initial_identity")));
    }
    verify_original_color_identity(&row, &path, &definition, catalog)?;
    // A nonempty Stock printing needs an exact physical-copy pin in the
    // Catalog before this boundary can restore and project it.
    match row.get("printing") {
        None | Some(Value::Null) => {}
        Some(Value::Object(value)) if !value.is_empty() => {
            return Err(unsupported(&format!(
                "{path}.printing requires a Catalog copy pin"
            )));
        }
        Some(_) => return Err(malformed(&format!("{path}.printing"))),
    }
    let counters: BTreeMap<String, u32> = field(&row, "counters")?;
    if counters.get("lore").copied().unwrap_or(0) > 0 {
        return Err(unsupported(&format!(
            "{path}.counters.lore (Saga chapter state)"
        )));
    }
    Ok(LegacyPriorityCard {
        definition,
        printed_name: field(&row, "printed_name")?,
        historical_object_id: key.into(),
        historical_ref: field(&row, "ref")?,
        commander_zone_pending: commander_designation.is_some()
            && prior_choice.is_none()
            && matches!(zone, Zone::Graveyard | Zone::Exile),
        commander_designation,
        owner,
        controller: seat_id(seats, &field::<String>(&row, "controller")?, &path)?,
        zone,
        incarnation,
        timestamp: field(&row, "zone_timestamp")?,
        acquired_control_turn_count: field(&row, "acquired_control_turn_count")?,
        control_timestamp: optional(&row, "acquired_control_timestamp")?.unwrap_or(0),
        entered_on: field(&row, "entered_battlefield_turn_sequence")?,
        last_activation_turn,
        tapped: field(&row, "tapped")?,
        marked_damage: field(&row, "marked_damage")?,
        deathtouch_damage: field(&row, "deathtouch_damage")?,
        counters,
        known_to,
        revealed_to,
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireInitialIdentity {
    oracle_id: String,
    printed: Vec<String>,
}

fn verify_original_color_identity(
    row: &Value,
    path: &str,
    definition: &str,
    catalog: &Catalog,
) -> io::Result<()> {
    use _quorune_rules_native::game::artifacts::ManaColor;

    let Some(raw) = row.get("initial_identity") else {
        return Ok(());
    };
    let field = format!("{path}.initial_identity");
    let identity: WireInitialIdentity =
        serde_json::from_value(raw.clone()).map_err(|_| malformed(&field))?;
    if identity.oracle_id != definition
        || identity.printed.windows(2).any(|pair| pair[0] >= pair[1])
        || identity
            .printed
            .iter()
            .any(|item| !matches!(item.as_str(), "W" | "U" | "B" | "R" | "G"))
    {
        return Err(malformed(&field));
    }
    let original = catalog
        .original_card_identity(definition)
        .ok_or_else(|| unsupported(&field))?;
    let mut printed = original
        .printed_colors
        .iter()
        .filter_map(|color| match color {
            ManaColor::White => Some("W"),
            ManaColor::Blue => Some("U"),
            ManaColor::Black => Some("B"),
            ManaColor::Red => Some("R"),
            ManaColor::Green => Some("G"),
            ManaColor::Colorless => None,
        })
        .collect::<Vec<_>>();
    printed.sort_unstable();
    printed.dedup();
    if !identity.printed.iter().map(String::as_str).eq(printed) {
        return Err(unsupported(&field));
    }
    Ok(())
}

fn validate_extended_card_fields(
    row: &Value,
    path: &str,
    seats: &[String],
    zone: Zone,
    face_down: bool,
    timestamp_sequence: u64,
    turn_sequence: u64,
) -> io::Result<()> {
    if let Some(value) = row.get("world_supertype_timestamp")
        && !value.is_null()
    {
        let field_path = format!("{path}.world_supertype_timestamp");
        let stamp = value.as_u64().ok_or_else(|| malformed(&field_path))?;
        if stamp == 0 || stamp > timestamp_sequence || zone != Zone::Battlefield {
            return Err(malformed(&field_path));
        }
        return Err(unsupported(&field_path));
    }

    for key in ["battle_protector", "chosen_player", "chosen_opponent"] {
        let Some(value) = row.get(key) else {
            continue;
        };
        if value.is_null() {
            continue;
        }
        let field_path = format!("{path}.{key}");
        let label = value.as_str().ok_or_else(|| malformed(&field_path))?;
        if label.is_empty() || label.trim() != label || !seats.iter().any(|seat| seat == label) {
            return Err(malformed(&field_path));
        }
        if zone != Zone::Battlefield || (key != "battle_protector" && face_down) {
            return Err(malformed(&field_path));
        }
        return Err(unsupported(&field_path));
    }

    if let Some(value) = row.get("chosen_creature_type")
        && !value.is_null()
    {
        let field_path = format!("{path}.chosen_creature_type");
        let text = value.as_str().ok_or_else(|| malformed(&field_path))?;
        if text.is_empty() || text.trim() != text || text.chars().any(char::is_control) {
            return Err(malformed(&field_path));
        }
        if zone != Zone::Battlefield || face_down {
            return Err(malformed(&field_path));
        }
        return Err(unsupported(&field_path));
    }

    if let Some(value) = row.get("chosen_color")
        && !value.is_null()
    {
        let field_path = format!("{path}.chosen_color");
        let text = value.as_str().ok_or_else(|| malformed(&field_path))?;
        if !matches!(
            text.to_ascii_lowercase().as_str(),
            "white" | "w" | "blue" | "u" | "black" | "b" | "red" | "r" | "green" | "g"
        ) || zone != Zone::Battlefield
            || face_down
        {
            return Err(malformed(&field_path));
        }
        return Err(unsupported(&field_path));
    }

    if let Some(value) = row.get("chosen_siege_mode")
        && !value.is_null()
    {
        let field_path = format!("{path}.chosen_siege_mode");
        let text = value.as_str().ok_or_else(|| malformed(&field_path))?;
        if !matches!(text.to_ascii_lowercase().as_str(), "khans" | "dragons")
            || zone != Zone::Battlefield
            || face_down
        {
            return Err(malformed(&field_path));
        }
        return Err(unsupported(&field_path));
    }

    let explicit_face_down_form = match row.get("face_down_form") {
        None | Some(Value::Null) => None,
        Some(value) => {
            let field_path = format!("{path}.face_down_form");
            let form = value.as_str().ok_or_else(|| malformed(&field_path))?;
            if !matches!(
                form,
                "manifest" | "morph" | "disguise" | "cloak" | "megamorph"
            ) {
                return Err(malformed(&field_path));
            }
            if !face_down {
                return Err(malformed(&field_path));
            }
            Some(form)
        }
    };
    let has_turn_face_up_cost = match row.get("turn_face_up_cost") {
        None | Some(Value::Null) => false,
        Some(_) => {
            let field_path = format!("{path}.turn_face_up_cost");
            if !face_down
                || matches!(explicit_face_down_form, Some("manifest" | "cloak"))
            {
                return Err(malformed(&field_path));
            }
            true
        }
    };
    if let Some(form) = explicit_face_down_form {
        return Err(unsupported(&format!("{path}.face_down_form ({form})")));
    }
    if has_turn_face_up_cost {
        return Err(unsupported(&format!("{path}.turn_face_up_cost")));
    }

    if let Some(value) = row.get("exile_designation")
        && !value.is_null()
    {
        let field_path = format!("{path}.exile_designation");
        if zone != Zone::Exile {
            return Err(malformed(&field_path));
        }
        allow_keys(
            value,
            &field_path,
            &["actor", "issued_own_turn", "issued_turn", "kind"],
        )?;
        let actor = field::<String>(value, "actor")?;
        if !seats.iter().any(|seat| seat == &actor) {
            return Err(malformed(&format!("{field_path}.actor")));
        }
        let kind = field::<String>(value, "kind")?;
        let expects_face_down = match kind.as_str() {
            "suspend" | "madness" | "plot" | "warp" | "rebound" | "adventure" => false,
            "foretell" => true,
            _ => return Err(malformed(&format!("{field_path}.kind"))),
        };
        let issued_own_turn: u64 = field(value, "issued_own_turn")?;
        let issued_turn: u64 = field(value, "issued_turn")?;
        if issued_own_turn > issued_turn || issued_turn > turn_sequence {
            return Err(malformed(&field_path));
        }
        if expects_face_down != face_down {
            return Err(malformed(&format!("{path}.face_down")));
        }
        return Err(unsupported(&format!("{field_path} ({kind})")));
    }

    require_neutral(
        row,
        path,
        &[
            "activation_uses",
            "attachment_effect",
            "attachment_timestamp",
            "copied_token_form",
            "goad_designations",
            "manifest_arrival",
            "permanent_statuses",
            "registered_copy",
        ],
    )
}

fn validate_physical_object_kind(row: &Value, path: &str) -> io::Result<()> {
    match row.get("object_kind") {
        None => Ok(()),
        Some(Value::String(kind)) if kind == "card" => Ok(()),
        Some(Value::String(kind))
            if matches!(
                kind.as_str(),
                "token" | "copy" | "spell_copy" | "card_copy" | "emblem" | "dungeon"
            ) =>
        {
            Err(unsupported(&format!("{path}.object_kind")))
        }
        _ => Err(malformed(&format!("{path}.object_kind"))),
    }
}

#[cfg(test)]
mod legacy_object_kind_tests {
    use super::validate_physical_object_kind;
    use serde_json::json;
    use std::io::ErrorKind;

    #[test]
    fn omitted_physical_kind_differs_from_null_and_known_unimplemented_kinds() {
        assert!(validate_physical_object_kind(&json!({}), "cards.P1").is_ok());
        assert!(validate_physical_object_kind(&json!({"object_kind":"card"}), "cards.P1").is_ok());
        for malformed in [
            json!(null),
            json!(true),
            json!(42),
            json!("unregistered-kind"),
        ] {
            let error =
                validate_physical_object_kind(&json!({"object_kind": malformed}), "cards.P1")
                    .unwrap_err();
            assert_eq!(error.kind(), ErrorKind::InvalidData);
        }
        let unsupported =
            validate_physical_object_kind(&json!({"object_kind":"spell_copy"}), "cards.P1")
                .unwrap_err();
        assert_eq!(unsupported.kind(), ErrorKind::Unsupported);
        let copy_kind =
            validate_physical_object_kind(&json!({"object_kind":"copy"}), "cards.P1")
                .unwrap_err();
        assert_eq!(copy_kind.kind(), ErrorKind::Unsupported);
    }

    #[test]
    fn extended_card_fields_fail_closed_distinguishing_absent_null_malformed_and_unsupported() {
        use _quorune_rules_native::game::state::Zone;
        let seats = vec!["p1".to_owned(), "p2".to_owned()];

        // Absent and explicit null are neutral on legacy rows.
        assert!(
            super::validate_extended_card_fields(
                &json!({}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .is_ok()
        );
        assert!(
            super::validate_extended_card_fields(
                &json!({
                    "world_supertype_timestamp": null,
                    "battle_protector": null,
                    "chosen_creature_type": null,
                    "chosen_player": null,
                    "chosen_opponent": null,
                    "chosen_color": null,
                    "chosen_siege_mode": null,
                    "face_down_form": null,
                    "turn_face_up_cost": null,
                    "exile_designation": null,
                }),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .is_ok()
        );

        // world_supertype_timestamp: 0 or >clock is malformed; valid stamp is unsupported.
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"world_supertype_timestamp": 0}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"world_supertype_timestamp": 11}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"world_supertype_timestamp": 5}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::Unsupported
        );

        // battle_protector / chosen_player / chosen_opponent / chosen_creature_type.
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"battle_protector": "p9"}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidData
        );
        for valid in [
            json!({"battle_protector": "p2"}),
            json!({"chosen_player": "p1"}),
            json!({"chosen_opponent": "p2"}),
            json!({"chosen_creature_type": "Elf"}),
            json!({"chosen_color": "blue"}),
            json!({"chosen_siege_mode": "khans"}),
        ] {
            assert_eq!(
                super::validate_extended_card_fields(
                    &valid,
                    "cards.o1",
                    &seats,
                    Zone::Battlefield,
                    false,
                    10,
                    2,
                )
                .unwrap_err()
                .kind(),
                ErrorKind::Unsupported
            );
        }

        // face_down_form + turn_face_up_cost validation.
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"face_down_form": "cloak", "turn_face_up_cost": "1U"}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                true,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"face_down_form": "megamorph"}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                false,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_extended_card_fields(
                &json!({"face_down_form": "megamorph", "turn_face_up_cost": "2G"}),
                "cards.o1",
                &seats,
                Zone::Battlefield,
                true,
                10,
                2,
            )
            .unwrap_err()
            .kind(),
            ErrorKind::Unsupported
        );

        // exile_designation: Madness/Warp/Plot/Foretell/Suspend/Rebound/Adventure.
        for (kind, is_fd) in [
            ("madness", false),
            ("warp", false),
            ("plot", false),
            ("suspend", false),
            ("rebound", false),
            ("adventure", false),
            ("foretell", true),
        ] {
            let row = json!({
                "exile_designation": {
                    "actor": "p1",
                    "kind": kind,
                    "issued_own_turn": 1,
                    "issued_turn": 2,
                }
            });
            assert_eq!(
                super::validate_extended_card_fields(
                    &row,
                    "cards.o1",
                    &seats,
                    Zone::Exile,
                    is_fd,
                    10,
                    2,
                )
                .unwrap_err()
                .kind(),
                ErrorKind::Unsupported,
                "exile_designation {kind}"
            );
            assert_eq!(
                super::validate_extended_card_fields(
                    &row,
                    "cards.o1",
                    &seats,
                    Zone::Exile,
                    !is_fd,
                    10,
                    2,
                )
                .unwrap_err()
                .kind(),
                ErrorKind::InvalidData,
                "exile_designation {kind} face_down mismatch"
            );
        }
    }

    #[test]
    fn eliminated_players_and_departed_life_validation() {
        use crate::checkpoint_io::{sha256_hex, write_canonical_json};
        use crate::record_layout::RECORD_SCHEMA_VERSION;
        use crate::record_state::decode_verified;
        use std::io::Cursor;

        fn verify(state: serde_json::Value) -> crate::VerifiedCheckpoint {
            let raw_state = serde_json::to_string(&state).unwrap();
            let raw_val: &serde_json::value::RawValue = serde_json::from_str(&raw_state).unwrap();
            let mut canonical = String::new();
            write_canonical_json(&mut canonical, raw_val).unwrap();
            let hash = sha256_hex(canonical.as_bytes());
            let payload = serde_json::to_vec(&json!({
                "schema_version": RECORD_SCHEMA_VERSION,
                "kind": "authoritative-checkpoint",
                "state_hash": hash,
                "active_capabilities": [],
                "state": state,
            }))
            .unwrap();
            decode_verified(&payload, "elim-test-01", &hash, || Ok(None::<Cursor<&[u8]>>))
                .unwrap()
        }

        let seats: Vec<String> = ["p1", "p2", "p3"].into_iter().map(String::from).collect();
        let valid = verify(json!({
            "game_id": "elim-test-01",
            "revision": 1,
            "events": [],
            "capabilities": {},
            "eliminated_players": ["p2"],
            "departed_life": {"p2": -3},
        }));
        let elim = super::validate_eliminated_players(&valid, &seats, "p1", "p3", &[]).unwrap();
        assert_eq!(elim.len(), 1);
        assert!(elim.contains("p2"));

        // Non-terminal match cannot leave fewer than 2 live seats.
        let too_few = verify(json!({
            "game_id": "elim-test-01",
            "revision": 1,
            "events": [],
            "capabilities": {},
            "eliminated_players": ["p2", "p3"],
        }));
        assert_eq!(
            super::validate_eliminated_players(&too_few, &seats, "p1", "p1", &[])
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );

        // Eliminated player cannot hold active/priority/pass or live departed_life.
        assert_eq!(
            super::validate_eliminated_players(&valid, &seats, "p2", "p3", &[])
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_eliminated_players(&valid, &seats, "p1", "p2", &[])
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_eliminated_players(&valid, &seats, "p1", "p3", &["p2".into()])
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
        let bad_departed = verify(json!({
            "game_id": "elim-test-01",
            "revision": 1,
            "events": [],
            "capabilities": {},
            "eliminated_players": ["p2"],
            "departed_life": {"p3": 10},
        }));
        assert_eq!(
            super::validate_eliminated_players(&bad_departed, &seats, "p1", "p3", &[])
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
    }

    #[test]
    fn commander_ledger_and_upkeep_timestamp_invariants() {
        use std::collections::BTreeMap;

        let mut ok_ledger = BTreeMap::new();
        ok_ledger.insert("commander:p1:1".to_owned(), 7);
        assert!(super::validate_commander_ledger(&ok_ledger, "damage", true).is_ok());

        let mut oracle_key = BTreeMap::new();
        oracle_key.insert("oracle:abc".to_owned(), 3);
        assert!(super::validate_commander_ledger(&oracle_key, "damage", false).is_ok());
        assert_eq!(
            super::validate_commander_ledger(&oracle_key, "damage", true)
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );

        let mut padded_key = BTreeMap::new();
        padded_key.insert(" commander:p1:1".to_owned(), 1);
        assert_eq!(
            super::validate_commander_ledger(&padded_key, "damage", false)
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );

        assert!(super::validate_upkeep_timestamp(None, 10, 0, "players.p1").is_ok());
        assert!(super::validate_upkeep_timestamp(Some(0), 10, 0, "players.p1").is_ok());
        assert!(super::validate_upkeep_timestamp(Some(10), 10, 1, "players.p1").is_ok());
        assert_eq!(
            super::validate_upkeep_timestamp(Some(11), 10, 1, "players.p1")
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            super::validate_upkeep_timestamp(Some(1), 10, 0, "players.p1")
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
    }
}

fn reject_unconverted_priority_anchors(
    verified: &VerifiedCheckpoint,
    seats: &[String],
) -> io::Result<()> {
    for (key, marker) in [
        (
            "priority_concession_resume_from",
            "priority_concession_stabilization_version",
        ),
        (
            "post_resolution_priority_seat",
            "post_resolution_priority_version",
        ),
    ] {
        let Some(seat) = optional_member::<String>(verified, key)? else {
            continue;
        };
        seat_id(seats, &seat, key)?;
        if optional_member::<u64>(verified, marker)? != Some(1) {
            return Err(malformed(key));
        }
        if key == "priority_concession_resume_from" {
            let players: BTreeMap<String, Value> = raw_member(verified, "players")?;
            if players.get(&seat).and_then(|player| player.get("in_game"))
                != Some(&Value::Bool(false))
            {
                return Err(malformed(key));
            }
        }
        return Err(unsupported(&format!(
            "state.{key} needs its scheduler continuation"
        )));
    }
    Ok(())
}

fn decode_seats(row: &Value, key: &str, seats: &[String]) -> io::Result<BTreeSet<SeatId>> {
    let labels: Vec<String> = field(row, key)?;
    let count = labels.len();
    let ids = labels
        .into_iter()
        .map(|label| seat_id(seats, &label, key))
        .collect::<io::Result<BTreeSet<_>>>()?;
    if ids.len() != count {
        return Err(malformed(key));
    }
    Ok(ids)
}

// Catalog generation's current v3 priority compatibility versions. Absent
// markers retain the legacy absence shape; new present values need evidence.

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
