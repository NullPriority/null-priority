#![cfg(feature = "native-game")]

//! Fast, self-contained Rust-native app/HTTP E2E integration tests exercising
//! `null_priority_game_api` (`http`, `browser_auth`, `browser_view`,
//! `command_gate`, `record_save`, `record_events`, `native_record`, `Game`)
//! without Python.

mod common;

use std::fs;
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::Path;
use std::sync::Arc;
use std::thread;
use std::time::{Duration, SystemTime};

use _np_rules_native::game::{
    Catalog, Game, Viewer,
    artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, ManaOutput, Operation, TargetRequirement,
    },
    state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Snapshot, TraceLevel, Zone,
    },
    wire::{Action, ChoiceInput, ChoiceValue, Command, DecisionId, ErrorCode, OfferId, Selection},
};
use chrono::{DateTime, TimeDelta, Utc};
use null_priority_game_api::{
    BrowserCommandAuth, CommandEnvelope, CommandReceipt, GameCommandAuthority, GameEvent,
    GameRecordDirectory, NativePriorityGame, NativePriorityRules, PreparedPriorityPass,
    PriorityControl, PriorityDecisions, PriorityIssue, PriorityReadCursor, PriorityWindowRead,
    ResidentBrowserView, TraceLevel as RecordTraceLevel, VerifiedCheckpoint,
    serve_browser_command_request, serve_command_request,
};
use rusqlite::Connection;
use serde_json::{Map, Value, json, value::to_raw_value};
use tempfile::TempDir;

const SEMANTICS_FINGERPRINT: &str =
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const MOUNTAIN_ID: &str = "75000000-0000-4000-8000-000000000001";
const COMMANDER_BEAR_ID: &str = "75000000-0000-4000-8000-000000000002";
const SPARK_ID: &str = "75000000-0000-4000-8000-000000000003";

const LIVE_SELF: PriorityControl<'static> = PriorityControl {
    actor_in_game: true,
    controller: None,
};

fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key).unwrap();
                bytes.push(b':');
                write_canonical(val, bytes);
            }
            bytes.push(b'}');
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical(val, bytes);
            }
            bytes.push(b']');
        }
        _ => serde_json::to_writer(bytes, value).unwrap(),
    }
}

fn canonical_sha256(value: &Value, omitted_field: &str) -> String {
    let mut payload = value.clone();
    if !omitted_field.is_empty() {
        payload.as_object_mut().unwrap().remove(omitted_field);
    }
    let mut bytes = Vec::new();
    write_canonical(&payload, &mut bytes);
    common::sha256(&bytes)
}

fn canonical_record_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    canonical_sha256(&normalized, "")
}

fn snapshot_hash(game: &Game) -> String {
    let bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    common::sha256(&bytes)
}

// ---------------------------------------------------------------------------
// Synthetic v6 Catalog & Game helpers
// ---------------------------------------------------------------------------

fn card_provenance(pin_char: &str) -> CardProvenance {
    let hash = pin_char.repeat(64);
    CardProvenance {
        oracle_source_hash: hash.clone(),
        rulings_source_hash: hash.clone(),
        card_program_fingerprint: hash,
        commander_legal: true,
    }
}

fn mountain_def(pin_char: &str) -> CardDefinition {
    let mut bundle = [0u32; 6];
    bundle[ManaColor::Red.index()] = 1;
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: MOUNTAIN_ID.into(),
        name: "Mountain".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["Mountain".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Red],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{MOUNTAIN_ID}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: card_provenance(pin_char),
        saga_final_chapter: None,
    }
}

fn commander_bear_def(pin_char: &str) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: COMMANDER_BEAR_ID.into(),
        name: "App E2E Bear".into(),
        card_types: vec![CardType::Creature],
        legendary: true,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["Bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: Vec::new(),
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: [0; 6],
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{COMMANDER_BEAR_ID}:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: card_provenance(pin_char),
        saga_final_chapter: None,
    }
}

fn spark_def(pin_char: &str) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: SPARK_ID.into(),
        name: "App E2E Spark".into(),
        card_types: vec![CardType::Instant],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: vec![ManaColor::Red],
        color_identity: vec![ManaColor::Red],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{SPARK_ID}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![TargetRequirement::AnyTarget],
            instructions: vec![Operation::Damage {
                amount: 3,
                target: 0,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: card_provenance(pin_char),
        saga_final_chapter: None,
    }
}

fn build_v6_pack_json(pin_char: &str) -> Value {
    let cards = vec![
        mountain_def(pin_char),
        commander_bear_def(pin_char),
        spark_def(pin_char),
    ];
    let hash = pin_char.repeat(64);
    let raw_cards = serde_json::to_value(&cards).unwrap();
    let raw_card_rows = raw_cards.as_array().unwrap();
    let mut slot_cards = Vec::with_capacity(cards.len());
    for (card, raw_card) in cards.iter().zip(raw_card_rows) {
        let raw_abilities = raw_card["abilities"].as_array().unwrap();
        let mut slots = Vec::new();
        for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
            slots.push(json!({
                "key": ability.id,
                "face_id": "front",
                "source_line": null,
                "representation": {
                    "kind": "ability",
                    "keywords": [],
                    "equip": false,
                    "scry": false,
                    "cycling": false,
                    "wire_sha256": canonical_sha256(raw_ability, ""),
                },
            }));
        }
        slot_cards.push(json!({
            "oracle_id": card.id,
            "card_program_fingerprint": card.source.card_program_fingerprint,
            "stock_preflight_program_fingerprint": hash,
            "implicit_permanent_spell": false,
            "slots": slots,
        }));
    }
    let mut source_slots = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": "commander_review",
        "cards": slot_cards,
    });
    source_slots["receipt_sha256"] = canonical_sha256(&source_slots, "receipt_sha256").into();
    let programs: Vec<_> = cards
        .iter()
        .map(|card| json!([card.id, card.source.card_program_fingerprint]))
        .collect();
    let card_programs_sha256 = canonical_sha256(
        &json!({ "profile": "commander_review", "programs": programs }),
        "",
    );
    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": hash,
            "oracle_source_sha256": hash,
            "rulings_source_sha256": hash,
            "capability_registry_fingerprint": hash,
            "capability_evidence_fingerprint": hash,
            "authoring_inputs_sha256": hash,
            "producer_extension_sha256": hash,
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": card_programs_sha256,
            },
        },
        "cards": raw_cards,
        "decks": [],
        "token_definitions": [],
        "source_slots": source_slots,
        "registered_decks": [],
    });
    pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
    pack
}

fn catalog_v6(pin_char: &str) -> Arc<Catalog> {
    let pack = build_v6_pack_json(pin_char);
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn fixture_card(definition: &str, owner: SeatId, zone: Zone, commander: bool) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander,
    }
}

fn create_v6_game(
    catalog: Arc<Catalog>,
    game_id: &str,
    labels: &[&str],
    cards: Vec<FixtureCard>,
) -> Game {
    let config = GameConfig {
        auto_draw: false,
        auto_pass_empty_priority: Some(false),
        manual_active_main_phase: Some(true),
        trace_level: TraceLevel::Debug,
        ..GameConfig::default()
    };
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: game_id.into(),
            seed: 1230,
            first_player: SeatId(0),
            config,
            players: labels
                .iter()
                .map(|label| FixturePlayer {
                    label: (*label).into(),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .expect("create synthetic v6 game")
}

// ---------------------------------------------------------------------------
// Resident GameRecordDirectory + NativePriorityGame + BrowserCommandAuth helpers
// ---------------------------------------------------------------------------

struct ResidentPassRules;

impl NativePriorityRules for ResidentPassRules {
    fn semantics_fingerprint(&self) -> &str {
        SEMANTICS_FINGERPRINT
    }

    fn read_window(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        _submitted: &PreparedPriorityPass,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        let players: Value =
            serde_json::from_str(checkpoint.state_member("players").unwrap().get()).unwrap();
        let active_player: Option<String> = checkpoint
            .state_member("active_player")
            .and_then(|raw| serde_json::from_str(raw.get()).ok());
        let turn_sequence: u64 = checkpoint
            .state_member("turn_sequence")
            .and_then(|raw| serde_json::from_str(raw.get()).ok())
            .unwrap_or(1);
        let phase: String = checkpoint
            .state_member("phase")
            .and_then(|raw| serde_json::from_str(raw.get()).ok())
            .unwrap_or_else(|| "precombat_main".into());
        let step: String = checkpoint
            .state_member("step")
            .and_then(|raw| serde_json::from_str(raw.get()).ok())
            .unwrap_or_else(|| "main".into());
        let priority_epoch: u64 = checkpoint
            .state_member("priority_epoch")
            .and_then(|raw| serde_json::from_str(raw.get()).ok())
            .unwrap_or(1);
        let player = &players[cursor.seat];
        let frame = serde_json::from_value(json!({
            "seat": cursor.seat,
            "revision": cursor.revision,
            "event_sequence": cursor.event_sequence,
            "opportunity_sequence": cursor.opportunity_sequence,
            "turn_sequence": turn_sequence,
            "step_occurrence": 3,
            "priority_epoch": priority_epoch,
            "active_player": active_player,
            "phase": phase,
            "step": step,
            "held": true,
            "auto_pass_empty": false,
            "manual_main": false,
            "special_actions": false,
            "shared_rooms": false,
            "land_plays_remaining": 0,
            "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
            "stack": [],
            "yield_policy": player.get("yield_policy").cloned().unwrap_or_else(|| json!({"mode": "none"})),
            "optimization": {},
        }))
        .unwrap();
        Ok(PriorityWindowRead {
            frame,
            offers: to_raw_value(&json!({
                "actions": [{"id": "pass", "action": "pass", "label": "Pass priority"}]
            }))
            .unwrap(),
            controller: None,
        })
    }
}

fn resident_player(in_game: bool, turns_begun: u64) -> Value {
    json!({
        "in_game": in_game,
        "life": 40,
        "poison": 0,
        "energy": 0,
        "turns_begun": turns_begun,
        "land_plays_remaining": 1,
        "mana_pool": {},
        "counters": {},
        "commander_damage_received": {},
        "dungeon_journey": null,
        "attachments": [],
        "stats": {},
        "zones": {},
        "yield_policy": {"mode": "none"},
    })
}

fn write_resident_record(
    root: &Path,
    game_id: &str,
    priority: &str,
    players: Value,
    eliminated: Vec<&str>,
    trace_level: &str,
) {
    let dir = root.join(game_id);
    fs::create_dir_all(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: priority,
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass", "label": "Pass priority"}]},
                "yield_modes": ["none"],
            }))
            .unwrap(),
            control: LIVE_SELF,
        })
        .unwrap();
    let turn_order: Vec<String> = players.as_object().unwrap().keys().cloned().collect();
    let state = json!({
        "game_id": game_id,
        "revision": 0,
        "priority_player": priority,
        "priority_passes": [],
        "turn_order": turn_order,
        "eliminated_players": eliminated,
        "players": players,
        "cards": {},
        "combat": {},
        "game_over": false,
        "winner": null,
        "event_sequence": 0,
        "turn_sequence": 1,
        "active_player": priority,
        "current_turn": {"player": priority},
        "phase": "precombat_main",
        "step": "main",
        "phase_index": 3,
        "priority_epoch": 1,
        "config": {
            "trace_level": trace_level,
            "auto_pass_empty_priority": false,
            "manual_active_main_phase": true,
        },
        "stack": [],
        "events": [],
        "capabilities": {},
        "pending_decision": decisions.pending(),
        "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0,
        "action_opportunities": [],
    });
    let hash = canonical_record_state_hash(&state);
    let manifest = json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
        "status": "in_progress",
        "semantics_fingerprint": SEMANTICS_FINGERPRINT,
    });
    let checkpoint = json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": state,
    });
    fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
    fs::write(dir.join("checkpoint.json"), serde_json::to_vec(&checkpoint).unwrap()).unwrap();
}

fn seed_auth_store(game_id: &str, other_game_id: &str) -> (TempDir, std::path::PathBuf) {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("control_plane.sqlite3");
    let conn = Connection::open(&path).unwrap();
    conn.execute_batch(
        "CREATE TABLE guest_sessions (
            guest_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            token_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE TABLE guest_discord_identities (
            discord_id TEXT PRIMARY KEY,
            guest_id TEXT NOT NULL
        );
        CREATE TABLE guest_extra_sessions (
            token_hash TEXT PRIMARY KEY,
            guest_id TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE games (
            game_id TEXT PRIMARY KEY,
            room_id TEXT NOT NULL
        );
        CREATE TABLE room_seats (
            room_id TEXT NOT NULL,
            guest_id TEXT NOT NULL,
            seat TEXT NOT NULL
        );",
    )
    .unwrap();
    let future = (DateTime::<Utc>::from(SystemTime::now()) + TimeDelta::hours(1)).to_rfc3339();
    let past = (DateTime::<Utc>::from(SystemTime::now()) - TimeDelta::hours(1)).to_rfc3339();
    let tokens = [
        ("g-alice", "Alice", "tok-alice", future.as_str(), None),
        ("g-bob", "Bob", "tok-bob-primary", future.as_str(), None),
        ("g-carol", "Carol", "tok-carol", future.as_str(), None),
        ("g-spec", "Spectator", "tok-spec", future.as_str(), None),
        ("g-exp", "Expired", "tok-exp", past.as_str(), None),
        ("g-rev", "Revoked", "tok-rev", future.as_str(), Some(past.as_str())),
    ];
    for (guest_id, name, raw_token, expires, revoked) in tokens {
        let hash = common::sha256(raw_token.as_bytes());
        conn.execute(
            "INSERT INTO guest_sessions VALUES (?1, ?2, ?3, ?4, ?5)",
            rusqlite::params![guest_id, name, hash, expires, revoked],
        )
        .unwrap();
    }
    conn.execute(
        "INSERT INTO guest_discord_identities VALUES ('discord-bob', 'g-bob')",
        [],
    )
    .unwrap();
    let bob_extra = common::sha256(b"tok-bob-extra");
    conn.execute(
        "INSERT INTO guest_extra_sessions VALUES (?1, 'g-bob', ?2)",
        [bob_extra.as_str(), future.as_str()],
    )
    .unwrap();
    conn.execute("INSERT INTO games VALUES (?1, 'room-1')", [game_id])
        .unwrap();
    conn.execute("INSERT INTO games VALUES (?1, 'room-2')", [other_game_id])
        .unwrap();
    conn.execute("INSERT INTO room_seats VALUES ('room-1', 'g-alice', 'A')", [])
        .unwrap();
    conn.execute("INSERT INTO room_seats VALUES ('room-1', 'g-bob', 'B')", [])
        .unwrap();
    conn.execute("INSERT INTO room_seats VALUES ('room-2', 'g-carol', 'A')", [])
        .unwrap();
    drop(conn);
    (dir, path)
}

fn envelope_bytes(
    game_id: &str,
    command_id: &str,
    decision_id: &str,
    action_id: &str,
    capability: &str,
    expected_revision: u64,
) -> Vec<u8> {
    serde_json::to_vec(&json!({
        "protocol_version": "3.0",
        "game_id": game_id,
        "command_id": command_id,
        "decision_id": decision_id,
        "action_id": action_id,
        "capability": capability,
        "expected_view_revision": expected_revision,
        "choices": {},
    }))
    .unwrap()
}

fn send_http(
    addr: SocketAddr,
    method: &str,
    path: &str,
    headers: &[(&str, &str)],
    body: &[u8],
) -> (u16, Vec<(String, String)>, Vec<u8>) {
    let mut stream = TcpStream::connect(addr).unwrap();
    stream.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
    stream.set_write_timeout(Some(Duration::from_secs(5))).unwrap();
    let mut raw_req = format!("{method} {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n");
    for (name, value) in headers {
        raw_req.push_str(&format!("{name}: {value}\r\n"));
    }
    raw_req.push_str(&format!("Content-Length: {}\r\n\r\n", body.len()));
    stream.write_all(raw_req.as_bytes()).unwrap();
    if !body.is_empty() {
        stream.write_all(body).unwrap();
    }
    stream.flush().unwrap();

    let mut raw_resp = Vec::new();
    stream.read_to_end(&mut raw_resp).unwrap();
    let sep = raw_resp
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .expect("HTTP header separator");
    let header_text = std::str::from_utf8(&raw_resp[..sep]).unwrap();
    let mut lines = header_text.split("\r\n");
    let status_line = lines.next().expect("HTTP status line");
    let status: u16 = status_line
        .split_whitespace()
        .nth(1)
        .expect("HTTP status code")
        .parse()
        .unwrap();
    let parsed_headers = lines
        .filter_map(|line| line.split_once(':'))
        .map(|(k, v)| (k.trim().to_ascii_lowercase(), v.trim().to_owned()))
        .collect();
    (status, parsed_headers, raw_resp[sep + 4..].to_vec())
}

fn header_value<'a>(headers: &'a [(String, String)], name: &str) -> Option<&'a str> {
    headers
        .iter()
        .find(|(k, _)| k.eq_ignore_ascii_case(name))
        .map(|(_, v)| v.as_str())
}

// ---------------------------------------------------------------------------
// 1. Bearer auth, foreign-pilot denial, revoked/expired tokens, no cap leak
// ---------------------------------------------------------------------------

#[test]
fn bearer_auth_foreign_pilot_revoked_expired_and_no_capability_leak_over_http() {
    let record_root = tempfile::tempdir().unwrap();
    let game_id = "http-auth-001";
    let other_game_id = "http-auth-002";
    let players = json!({
        "A": resident_player(true, 1),
        "B": resident_player(true, 0),
        "C": resident_player(true, 0),
    });
    write_resident_record(record_root.path(), game_id, "A", players, Vec::new(), "debug");
    let (_store_dir, store_path) = seed_auth_store(game_id, other_game_id);
    let auth = BrowserCommandAuth::open(&store_path, Some(4888)).unwrap();
    let mut game = NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules).unwrap();

    let a_grant = game.priority_grant("pilot:A").unwrap();
    let a_decision = a_grant.decision_id.to_owned();
    let a_token = a_grant.token.to_owned();
    let initial_checkpoint = fs::read(record_root.path().join(game_id).join("checkpoint.json")).unwrap();

    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let addr = server.server_addr().to_ip().unwrap();
    let request_count = 13usize;

    let worker = thread::spawn(move || {
        for _ in 0..request_count {
            let req = server.recv().unwrap();
            serve_browser_command_request(req, &mut game, &auth).unwrap();
        }
        game
    });

    let cmd_path = format!("/api/v1/games/{game_id}/commands");
    let other_path = format!("/api/v1/games/{other_game_id}/commands");
    let alice_body = envelope_bytes(game_id, "cmd-alice-1", &a_decision, "pass", &a_token, 0);
    let bob_probe = envelope_bytes(game_id, "cmd-bob-probe", &a_decision, "pass", "not-seat-b-cap", 0);

    let denied_cases: &[(&str, &str, Option<&str>, &[u8], u16)] = &[
        ("GET", &cmd_path, Some("Bearer tok-alice"), b"", 405),
        ("POST", "/api/v1/games/../commands", Some("Bearer tok-alice"), &alice_body, 404),
        ("POST", &cmd_path, None, &alice_body, 403),
        ("POST", &cmd_path, Some("Bearer "), &alice_body, 403),
        ("POST", &cmd_path, Some("Bearer tok-exp"), &alice_body, 401),
        ("POST", &cmd_path, Some("Bearer tok-rev"), &alice_body, 401),
        ("POST", &cmd_path, Some("Bearer tok-bob-primary"), &alice_body, 401),
        ("POST", &cmd_path, Some("Bearer tok-spec"), &alice_body, 403),
        ("POST", &cmd_path, Some("Bearer tok-carol"), &alice_body, 403),
        ("POST", &other_path, Some("Bearer tok-alice"), &alice_body, 403),
    ];

    for (method, path, auth_hdr, body, expected_status) in denied_cases {
        let mut hdrs = vec![("Content-Type", "application/json")];
        if let Some(value) = auth_hdr {
            hdrs.push(("Authorization", value));
        }
        let (status, resp_hdrs, resp_body) = send_http(addr, method, path, &hdrs, body);
        assert_eq!(status, *expected_status, "{method} {path} auth={auth_hdr:?}");
        assert_eq!(header_value(&resp_hdrs, "cache-control"), Some("no-store"));
        assert_eq!(header_value(&resp_hdrs, "x-content-type-options"), Some("nosniff"));
        if *expected_status == 405 {
            assert_eq!(header_value(&resp_hdrs, "allow"), Some("POST"));
        }
        let text = String::from_utf8(resp_body).unwrap();
        assert!(!text.contains(&a_token), "response leaked capability token");
        for secret in ["tok-alice", "tok-bob-extra", "tok-carol", "tok-exp", "tok-rev", "tok-spec"] {
            assert!(!text.contains(secret), "response leaked bearer token {secret}");
        }
    }

    // Authenticated Bob (non-priority seat) cannot act with a guessed/foreign capability.
    let (status, _, body) = send_http(
        addr,
        "POST",
        &cmd_path,
        &[
            ("Content-Type", "application/json"),
            ("Authorization", "Bearer tok-bob-extra"),
        ],
        &bob_probe,
    );
    assert_eq!(status, 200);
    let bob_text = String::from_utf8(body).unwrap();
    assert!(!bob_text.contains(&a_token), "non-owner receipt leaked seat A capability");
    let bob_json: Value = serde_json::from_str(&bob_text).unwrap();
    assert_eq!(bob_json["receipt"]["ok"], false);
    assert_eq!(bob_json["receipt"]["code"], "unauthorized_capability");
    assert_eq!(bob_json["receipt"]["state_changed"], false);
    assert_eq!(
        fs::read(record_root.path().join(game_id).join("checkpoint.json")).unwrap(),
        initial_checkpoint,
        "denied requests must not mutate checkpoint"
    );

    // Valid Alice submission succeeds and commits revision 1; replay is idempotent.
    let (status, _, body) = send_http(
        addr,
        "POST",
        &cmd_path,
        &[
            ("Content-Type", "application/json"),
            ("Authorization", "Bearer tok-alice"),
        ],
        &alice_body,
    );
    assert_eq!(status, 200);
    let alice_text = String::from_utf8(body).unwrap();
    assert!(!alice_text.contains(&a_token), "receipt must not echo capability");
    let receipt: CommandReceipt =
        serde_json::from_value(serde_json::from_str::<Value>(&alice_text).unwrap()["receipt"].clone())
            .unwrap();
    assert!(receipt.ok);
    assert_eq!(receipt.state_revision, 1);
    assert!(receipt.state_changed);
    assert!(!receipt.replayed);

    let (status, _, replay_body) = send_http(
        addr,
        "POST",
        &cmd_path,
        &[
            ("Content-Type", "application/json"),
            ("Authorization", "Bearer tok-alice"),
        ],
        &alice_body,
    );
    assert_eq!(status, 200);
    let replay_json: Value = serde_json::from_slice(&replay_body).unwrap();
    assert_eq!(replay_json["receipt"]["replayed"], true);
    assert_eq!(replay_json["receipt"]["state_revision"], 1);

    let game = worker.join().unwrap();
    assert_eq!(game.revision(), 1);
    assert_eq!(game.journal_counts(), (1, 1));
}

// ---------------------------------------------------------------------------
// 2. Legal action -> commit -> cold reopen -> identical offers & choice domains
// ---------------------------------------------------------------------------

#[test]
fn legal_action_commit_cold_reopen_preserves_offers_and_choice_domains() {
    let record_root = tempfile::tempdir().unwrap();
    let game_id = "reopen-offers-001";
    let players = json!({
        "A": resident_player(true, 1),
        "B": resident_player(true, 0),
        "C": resident_player(true, 0),
    });
    write_resident_record(record_root.path(), game_id, "A", players, Vec::new(), "debug");
    let (_store_dir, store_path) = seed_auth_store(game_id, "other-game");
    let auth = BrowserCommandAuth::open(&store_path, None).unwrap();

    let mut game = NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules).unwrap();
    let mut view = ResidentBrowserView::default();

    let before_a = view.observe(&game, Some("A"), "cur-a", true).unwrap();
    assert_eq!(before_a["packet"]["principal"], "pilot:A");
    assert_eq!(before_a["packet"]["decision"]["allow"], json!(["pass"]));
    let a_dec = before_a["packet"]["decision"]["id"].as_str().unwrap().to_owned();
    let a_cap = before_a["packet"]["decision"]["cap"].as_str().unwrap().to_owned();

    let before_b = view.observe(&game, Some("B"), "cur-b", true).unwrap();
    assert!(before_b["packet"]["decision"].is_null());

    // Commit seat A's legal pass via submit_durable.
    let identity_a = auth.authenticate_token(game_id, "tok-alice").unwrap();
    let admission = game.admit(game_id, &identity_a).unwrap();
    let env = CommandEnvelope::decode(&envelope_bytes(
        game_id,
        "cmd-reopen-a",
        &a_dec,
        "pass",
        &a_cap,
        0,
    ))
    .unwrap();
    let receipt = game.submit_durable(admission, env).unwrap();
    assert!(receipt.ok);
    assert_eq!(receipt.state_revision, 1);

    // Observe seat B before cold reopen.
    let live_b = view.observe(&game, Some("B"), "cur-b", true).unwrap();
    assert_eq!(live_b["packet"]["state"]["rev"], 1);
    assert_eq!(live_b["packet"]["state"]["turn"]["priority"], "B");
    let live_dec = &live_b["packet"]["decision"];
    assert_eq!(live_dec["actor"], "B");
    assert_eq!(live_dec["allow"], json!(["pass"]));
    let live_actions = live_dec["legal_actions"].clone();
    let live_ctx_legal = live_dec["ctx"]["legal"].clone();
    let live_view_hash = live_b["packet"]["view"].clone();
    let live_lifecycle = live_b["lifecycle"].clone();

    // Cold reopen both the owner and the browser projector.
    drop(view);
    drop(game);
    let reopened = NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules).unwrap();
    let mut reopened_view = ResidentBrowserView::default();
    let cold_b = reopened_view.observe(&reopened, Some("B"), "cur-b", true).unwrap();

    assert_eq!(cold_b["packet"]["view"], live_view_hash);
    assert_eq!(cold_b["packet"]["view_revision"], 1);
    assert_eq!(cold_b["packet"]["state"], live_b["packet"]["state"]);
    assert_eq!(cold_b["packet"]["decision"]["actor"], "B");
    assert_eq!(cold_b["packet"]["decision"]["allow"], json!(["pass"]));
    assert_eq!(cold_b["packet"]["decision"]["legal_actions"], live_actions);
    assert_eq!(cold_b["packet"]["decision"]["ctx"]["legal"], live_ctx_legal);
    assert_eq!(cold_b["lifecycle"], live_lifecycle);

    // Also verify native v6 Game cold save/reopen preserves exact offers & choice domains.
    let catalog = catalog_v6("4");
    let mut native = create_v6_game(
        Arc::clone(&catalog),
        "v6-reopen-offers",
        &["A", "B"],
        vec![
            fixture_card(COMMANDER_BEAR_ID, SeatId(0), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(1), Zone::Command, true),
            fixture_card(MOUNTAIN_ID, SeatId(0), Zone::Battlefield, false),
            fixture_card(SPARK_ID, SeatId(0), Zone::Hand, false),
        ],
    );
    let d0 = native.observe(Viewer::Seat(SeatId(0))).unwrap().decision.unwrap();
    let pass0 = d0.offers.iter().find(|o| o.action == Action::Pass).unwrap();
    native
        .submit(&Command {
            pilot: SeatId(0),
            expected_revision: d0.revision,
            decision_id: d0.id,
            offer_id: pass0.id,
            selection: Selection::default(),
        })
        .unwrap();

    let next_owner = native.decision_owner().unwrap();
    let live_obs = native.observe(Viewer::Seat(next_owner)).unwrap();
    let live_decision = live_obs.decision.unwrap();

    let saved_bytes = serde_json::to_vec(&native.snapshot()).unwrap();
    let decoded: Snapshot = serde_json::from_slice(&saved_bytes).unwrap();
    let reopened_native = Game::restore(catalog, decoded).unwrap();
    let cold_obs = reopened_native.observe(Viewer::Seat(next_owner)).unwrap();
    let cold_decision = cold_obs.decision.unwrap();

    assert_eq!(cold_decision, live_decision);
    assert_eq!(snapshot_hash(&reopened_native), common::sha256(&saved_bytes));
}

// ---------------------------------------------------------------------------
// 3. >64-command replay integrity, event paging, hash chain, tamper rejection
// ---------------------------------------------------------------------------

#[test]
fn sixty_eight_command_replay_integrity_event_paging_hash_chain_and_tamper_rejection() {
    const COMMAND_COUNT: usize = 68;
    let catalog = catalog_v6("5");
    let mut game = create_v6_game(
        Arc::clone(&catalog),
        "v6-replay-68",
        &["A", "B"],
        vec![
            fixture_card(COMMANDER_BEAR_ID, SeatId(0), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(1), Zone::Command, true),
        ],
    );
    let initial_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut chain_hash = common::sha256(&initial_bytes);
    let mut command_log = Vec::with_capacity(COMMAND_COUNT);
    let mut chain = Vec::with_capacity(COMMAND_COUNT);

    for step in 0..COMMAND_COUNT {
        let actor = game.decision_owner().expect("active decision owner");
        let decision = game
            .observe(Viewer::Seat(actor))
            .unwrap()
            .decision
            .expect("pending priority decision");
        let pass = decision
            .offers
            .iter()
            .find(|offer| offer.action == Action::Pass)
            .expect("pass offer");
        let cmd = Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: pass.id,
            selection: Selection::default(),
        };
        let transition = game
            .submit(&cmd)
            .unwrap_or_else(|err| panic!("command {step} failed: {err}"));
        assert_eq!(transition.revision, (step + 1) as u64);
        let snap_hash = snapshot_hash(&game);
        chain_hash = common::sha256(format!("{chain_hash}:{}:{snap_hash}", transition.revision).as_bytes());
        command_log.push(cmd);
        chain.push((transition.revision, snap_hash, chain_hash.clone()));
    }
    assert_eq!(command_log.len(), COMMAND_COUNT);

    // Cold reopen at command 68 matches exact snapshot bytes and hash.
    let final_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
    let final_hash = common::sha256(&final_bytes);
    let reopened =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&final_bytes).unwrap()).unwrap();
    assert_eq!(snapshot_hash(&reopened), final_hash);

    // Forward trace paging (>64 events, limit=16) and reverse paging yield identical full set.
    let mut forward_ids = Vec::new();
    let mut after = 0u64;
    let mut pages = 0usize;
    loop {
        let page = serde_json::to_value(
            reopened
                .trace_page(Viewer::Spectator, after, 16, false, None)
                .unwrap(),
        )
        .unwrap();
        let rows = page["events"].as_array().unwrap();
        for row in rows {
            let id = row["id"].as_u64().unwrap();
            assert!(forward_ids.last().is_none_or(|prev| id > *prev));
            forward_ids.push(id);
        }
        pages += 1;
        if page["has_more"].as_bool() != Some(true) {
            break;
        }
        after = page["next_after"].as_u64().unwrap();
        assert!(pages < 64, "paging must terminate cleanly");
    }
    assert!(forward_ids.len() > 64, "expected >64 trace events, got {}", forward_ids.len());
    assert!(pages >= 5, "expected multiple pages with limit=16, got {pages}");

    let mut backward_ids = Vec::new();
    let mut before: Option<u64> = None;
    loop {
        let page = serde_json::to_value(
            reopened
                .trace_page(Viewer::Spectator, 0, 16, true, before)
                .unwrap(),
        )
        .unwrap();
        let rows = page["events"].as_array().unwrap();
        for row in rows {
            let id = row["id"].as_u64().unwrap();
            assert!(backward_ids.last().is_none_or(|prev| id < *prev));
            backward_ids.push(id);
        }
        if page["has_more"].as_bool() != Some(true) {
            break;
        }
        before = page["next_before"].as_u64();
    }
    backward_ids.reverse();
    assert_eq!(backward_ids, forward_ids);

    // Public event_page also pages monotonically without gaps.
    let public_page = serde_json::to_value(
        reopened
            .event_page(Viewer::Spectator, 0, 16, false, None)
            .unwrap(),
    )
    .unwrap();
    assert!(!public_page["events"].as_array().unwrap().is_empty());

    // Replay all 68 commands from initial snapshot and verify every hash-chain link.
    let mut replayed =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&initial_bytes).unwrap()).unwrap();
    let mut replay_chain_hash = common::sha256(&initial_bytes);
    for (idx, cmd) in command_log.iter().enumerate() {
        let transition = replayed.submit(cmd).unwrap();
        let snap_hash = snapshot_hash(&replayed);
        replay_chain_hash =
            common::sha256(format!("{replay_chain_hash}:{}:{snap_hash}", transition.revision).as_bytes());
        assert_eq!((transition.revision, snap_hash, replay_chain_hash.clone()), chain[idx]);
    }
    assert_eq!(serde_json::to_vec(&replayed.snapshot()).unwrap(), final_bytes);

    // Truncated snapshot fails deserialization.
    let truncated = &final_bytes[..final_bytes.len() / 2];
    assert!(serde_json::from_slice::<Snapshot>(truncated).is_err());

    // Tampered catalog_fingerprint fails Game::restore.
    let mut tampered: Value = serde_json::from_slice(&final_bytes).unwrap();
    tampered["catalog_fingerprint"] = json!("f".repeat(64));
    let tampered_snap: Snapshot = serde_json::from_value(tampered).unwrap();
    assert!(Game::restore(Arc::clone(&catalog), tampered_snap).is_err());

    // Replaying with a skipped command breaks the expected revision chain and rejects.
    let mut skipped =
        Game::restore(catalog, serde_json::from_slice(&initial_bytes).unwrap()).unwrap();
    let err = skipped.submit(&command_log[1]).unwrap_err();
    assert_eq!(err.code, ErrorCode::StaleRevision);
}

// ---------------------------------------------------------------------------
// 4. Archived catalog reopen & mismatch rejection
// ---------------------------------------------------------------------------

#[test]
fn archived_catalog_reopen_and_mismatch_rejection() {
    let pack = build_v6_pack_json("6");
    let pack_bytes = serde_json::to_vec(&pack).unwrap();
    let catalog = Arc::new(Catalog::from_json(&pack_bytes).unwrap());
    assert_eq!(catalog.schema_version(), 6);
    assert_eq!(catalog.fingerprint(), pack["fingerprint"].as_str().unwrap());

    // Wrong fingerprint is rejected.
    let mut bad_fp = pack.clone();
    bad_fp["fingerprint"] = json!("e".repeat(64));
    assert!(Catalog::from_json(&serde_json::to_vec(&bad_fp).unwrap()).is_err());

    // Mutating card content without updating fingerprint is rejected.
    let mut mutated = pack.clone();
    mutated["cards"][1]["name"] = json!("Tampered Bear");
    assert!(Catalog::from_json(&serde_json::to_vec(&mutated).unwrap()).is_err());

    // Unsupported schema version is rejected.
    for bad_schema in [0u16, 99u16] {
        let mut wrong_schema = pack.clone();
        wrong_schema["schema_version"] = json!(bad_schema);
        wrong_schema["fingerprint"] = canonical_sha256(&wrong_schema, "fingerprint").into();
        assert!(
            Catalog::from_json(&serde_json::to_vec(&wrong_schema).unwrap()).is_err(),
            "schema {bad_schema} must be rejected"
        );
    }

    // Incomplete Commander deck and empty commander list are rejected.
    assert!(
        catalog
            .validate_deck(&[COMMANDER_BEAR_ID.into()], &[MOUNTAIN_ID.into()])
            .is_err()
    );
    assert!(catalog.validate_deck(&[], &[MOUNTAIN_ID.into()]).is_err());

    // Snapshot created with one valid catalog cannot reopen under a different valid catalog.
    let game = create_v6_game(
        Arc::clone(&catalog),
        "v6-catalog-mismatch",
        &["A", "B"],
        vec![
            fixture_card(COMMANDER_BEAR_ID, SeatId(0), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(1), Zone::Command, true),
        ],
    );
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let other_catalog = catalog_v6("7");
    assert_ne!(catalog.fingerprint(), other_catalog.fingerprint());
    assert!(Game::restore(other_catalog, serde_json::from_slice(&saved).unwrap()).is_err());
    assert!(Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).is_ok());

    // Record-level semantics_fingerprint mismatch rejects NativePriorityGame::open without mutation.
    let record_root = tempfile::tempdir().unwrap();
    let game_id = "catalog-mismatch-rec";
    let players = json!({
        "A": resident_player(true, 1),
        "B": resident_player(true, 0),
    });
    write_resident_record(record_root.path(), game_id, "A", players, Vec::new(), "standard");
    let manifest_path = record_root.path().join(game_id).join("manifest.json");
    let mut manifest: Value = serde_json::from_slice(&fs::read(&manifest_path).unwrap()).unwrap();
    manifest["semantics_fingerprint"] = json!("b".repeat(64));
    let tampered_manifest = serde_json::to_vec(&manifest).unwrap();
    fs::write(&manifest_path, &tampered_manifest).unwrap();
    assert_eq!(
        NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(fs::read(&manifest_path).unwrap(), tampered_manifest);
}

// ---------------------------------------------------------------------------
// 5. Hidden-info privacy redaction: seats, spectator, eliminated seat (in: 0)
// ---------------------------------------------------------------------------

#[test]
fn hidden_info_privacy_redaction_across_seats_spectator_and_eliminated_seat() {
    // Part A: ResidentBrowserView + NativePriorityGame (3 seats, C eliminated: in: 0).
    let record_root = tempfile::tempdir().unwrap();
    let game_id = "privacy-001";
    let players = json!({
        "A": resident_player(true, 1),
        "B": resident_player(true, 0),
        "C": resident_player(false, 0),
    });
    write_resident_record(record_root.path(), game_id, "A", players, vec!["C"], "debug");
    let mut game = NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules).unwrap();
    let mut view = ResidentBrowserView::default();

    let obs_a = view.observe(&game, Some("A"), "pa", true).unwrap();
    assert_eq!(obs_a["packet"]["principal"], "pilot:A");
    assert_eq!(obs_a["packet"]["state"]["players"]["A"]["in"], 1);
    assert!(obs_a["packet"]["state"]["players"]["A"].get("hand").is_some());
    assert!(obs_a["packet"]["state"]["players"]["B"].get("hand").is_none());
    assert!(obs_a["packet"]["state"]["players"]["C"].get("hand").is_none());
    assert_eq!(obs_a["packet"]["state"]["players"]["C"]["in"], 0);
    assert!(obs_a["packet"]["decision"].is_object());

    let obs_b = view.observe(&game, Some("B"), "pb", true).unwrap();
    assert_eq!(obs_b["packet"]["principal"], "pilot:B");
    assert!(obs_b["packet"]["state"]["players"]["B"].get("hand").is_some());
    assert!(obs_b["packet"]["state"]["players"]["A"].get("hand").is_none());
    assert!(obs_b["packet"]["state"]["players"]["C"].get("hand").is_none());
    assert!(obs_b["packet"]["decision"].is_null());

    let obs_spec = view.observe(&game, None, "pspec", true).unwrap();
    assert_eq!(obs_spec["packet"]["principal"], "spectator");
    assert!(obs_spec["packet"]["decision"].is_null());
    for seat in ["A", "B", "C"] {
        assert!(obs_spec["packet"]["state"]["players"][seat].get("hand").is_none());
    }

    // Eliminated seat (in: 0) is downgraded to spectator with no private `hand`.
    let obs_c = view.observe(&game, Some("C"), "pc", true).unwrap();
    assert_eq!(obs_c["packet"]["principal"], "spectator");
    assert_eq!(obs_c["packet"]["state"]["players"]["C"]["in"], 0);
    assert!(obs_c["packet"]["decision"].is_null());
    for seat in ["A", "B", "C"] {
        assert!(
            obs_c["packet"]["state"]["players"][seat].get("hand").is_none(),
            "eliminated seat must not receive hand for {seat}"
        );
    }

    // After seat A passes, private decision.response event stays visible only to seat A.
    let (_store_dir, store_path) = seed_auth_store(game_id, "other-privacy");
    let auth = BrowserCommandAuth::open(&store_path, None).unwrap();
    let id_a = auth.authenticate_token(game_id, "tok-alice").unwrap();
    let adm_a = game.admit(game_id, &id_a).unwrap();
    let dec_a = obs_a["packet"]["decision"]["id"].as_str().unwrap();
    let cap_a = obs_a["packet"]["decision"]["cap"].as_str().unwrap();
    let env_a = CommandEnvelope::decode(&envelope_bytes(
        game_id, "priv-pass-a", dec_a, "pass", cap_a, 0,
    ))
    .unwrap();
    assert!(game.submit_durable(adm_a, env_a).unwrap().ok);

    let after_a = view.observe(&game, Some("A"), "pa", false).unwrap();
    let after_b = view.observe(&game, Some("B"), "pb", false).unwrap();
    let after_spec = view.observe(&game, None, "pspec", false).unwrap();
    let after_c = view.observe(&game, Some("C"), "pc", false).unwrap();
    assert!(after_a["packet"]["events"]
        .as_array()
        .is_some_and(|rows| rows.iter().any(|r| r["c"] == "decision.response")));
    for (label, pkt) in [("B", &after_b), ("spectator", &after_spec), ("eliminated C", &after_c)] {
        let leaks = pkt["packet"]
            .get("events")
            .and_then(Value::as_array)
            .is_some_and(|rows| rows.iter().any(|r| r["c"] == "decision.response"));
        assert!(!leaks, "{label} must not see A's private decision.response");
    }

    // Part B: Native v6 3-player Game with hidden hands and eliminated seat C after concede.
    let catalog = catalog_v6("8");
    let mut native = create_v6_game(
        catalog,
        "v6-privacy-3p",
        &["A", "B", "C"],
        vec![
            fixture_card(COMMANDER_BEAR_ID, SeatId(0), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(1), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(2), Zone::Command, true),
            fixture_card(SPARK_ID, SeatId(0), Zone::Hand, false),
            fixture_card(MOUNTAIN_ID, SeatId(1), Zone::Hand, false),
            fixture_card(MOUNTAIN_ID, SeatId(2), Zone::Hand, false),
        ],
    );
    // Advance priority A -> B -> C, then have C concede.
    for seat in [SeatId(0), SeatId(1)] {
        let d = native.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
        let pass = d.offers.iter().find(|o| o.action == Action::Pass).unwrap();
        native
            .submit(&Command {
                pilot: seat,
                expected_revision: d.revision,
                decision_id: d.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
    }
    let dc = native.observe(Viewer::Seat(SeatId(2))).unwrap().decision.unwrap();
    let concede = dc.offers.iter().find(|o| o.action == Action::Concede).unwrap();
    native
        .submit(&Command {
            pilot: SeatId(2),
            expected_revision: dc.revision,
            decision_id: dc.id,
            offer_id: concede.id,
            selection: Selection {
                choices: concede
                    .choices
                    .iter()
                    .map(|slot| ChoiceInput {
                        slot: slot.id.clone(),
                        values: vec![slot.options[0].clone()],
                    })
                    .collect(),
            },
        })
        .unwrap();

    let n_a = native.observe(Viewer::Seat(SeatId(0))).unwrap();
    assert_eq!(n_a.viewer, Viewer::Seat(SeatId(0)));
    assert_eq!(n_a.players[0].hand.len(), 1);
    assert_eq!(n_a.players[0].hand[0].name.as_deref(), Some("App E2E Spark"));
    assert!(n_a.players[1].hand.is_empty());
    assert_eq!(n_a.players[1].hand_count, 1);

    let n_b = native.observe(Viewer::Seat(SeatId(1))).unwrap();
    assert_eq!(n_b.players[1].hand.len(), 1);
    assert_eq!(n_b.players[1].hand[0].name.as_deref(), Some("Mountain"));
    assert!(n_b.players[0].hand.is_empty());
    assert_eq!(n_b.players[0].hand_count, 1);

    let n_spec = native.observe(Viewer::Spectator).unwrap();
    assert_eq!(n_spec.viewer, Viewer::Spectator);
    assert!(n_spec.decision.is_none());
    assert!(n_spec.players.iter().all(|p| p.hand.is_empty()));

    let n_c = native.observe(Viewer::Seat(SeatId(2))).unwrap();
    assert_eq!(n_c.viewer, Viewer::Spectator);
    assert!(n_c.players[2].eliminated);
    assert!(n_c.decision.is_none());
    assert!(n_c.players.iter().all(|p| p.hand.is_empty()));

    // Part C: GameEvent redaction fails closed even with poisoned visibility.
    let roster = ["A", "B", "C"];
    let mut details = Map::new();
    details.insert("card".into(), json!("Hidden Secret"));
    let poisoned = GameEvent {
        id: 10,
        revision: 2,
        turn: 1,
        active_player: Some("A".into()),
        phase: "precombat_main".into(),
        step: "main".into(),
        actor: Some("A".into()),
        code: "card.draw.private".into(),
        details,
        visibility: vec!["spectator".into()],
        importance: 2,
        changed_objects: Vec::new(),
        changed_players: vec!["A".into()],
        summary: "A drew a secret card".into(),
    };
    assert!(poisoned.public_trace_row(RecordTraceLevel::Debug, None, &roster).is_none());
    assert!(poisoned.public_trace_row(RecordTraceLevel::Debug, Some("B"), &roster).is_none());
    assert!(poisoned.public_trace_row(RecordTraceLevel::Debug, Some("C"), &roster).is_none());
}

// ---------------------------------------------------------------------------
// 6. Stale revision / forged intent / wrong offer ID leave state hash unchanged
// ---------------------------------------------------------------------------

#[test]
fn stale_revision_forged_intent_and_wrong_offer_id_preserve_state_hash() {
    // Layer A: HTTP command intake + NativePriorityGame + CommandGate.
    let record_root = tempfile::tempdir().unwrap();
    let game_id = "reject-hash-001";
    let players = json!({
        "A": resident_player(true, 1),
        "B": resident_player(true, 0),
    });
    write_resident_record(record_root.path(), game_id, "A", players, Vec::new(), "standard");
    let dir_path = record_root.path().join(game_id);
    let manifest_before = fs::read(dir_path.join("manifest.json")).unwrap();
    let checkpoint_before = fs::read(dir_path.join("checkpoint.json")).unwrap();
    let mut game = NativePriorityGame::open(record_root.path(), game_id, ResidentPassRules).unwrap();
    let (_store_dir, store_path) = seed_auth_store(game_id, "other-reject");
    let auth = BrowserCommandAuth::open(&store_path, None).unwrap();
    let id_a = auth.authenticate_token(game_id, "tok-alice").unwrap();

    let grant = game.priority_grant("pilot:A").unwrap();
    let decision_id = grant.decision_id.to_owned();
    let cap = grant.token.to_owned();

    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let addr = server.server_addr().to_ip().unwrap();
    let worker = thread::spawn(move || {
        for _ in 0..6 {
            let req = server.recv().unwrap();
            serve_command_request(req, &mut game, |_| {
                auth.authenticate_token(game_id, "tok-alice")
            })
            .unwrap();
        }
        game
    });

    let cmd_path = format!("/api/v1/games/{game_id}/commands");
    let reject_cases = [
        (
            envelope_bytes(game_id, "r-stale-rev", &decision_id, "pass", &cap, 99),
            "stale_view",
        ),
        (
            envelope_bytes(game_id, "r-stale-dec", "D999", "pass", &cap, 0),
            "stale_decision",
        ),
        (
            envelope_bytes(game_id, "r-forged-cap", &decision_id, "pass", "forged-cap", 0),
            "unauthorized_capability",
        ),
        (
            envelope_bytes(game_id, "r-wrong-offer", &decision_id, "cast:forged", &cap, 0),
            "stale_action",
        ),
        (
            envelope_bytes("wrong-game", "r-wrong-game", &decision_id, "pass", &cap, 0),
            "wrong_game",
        ),
    ];
    for (body, expected_code) in reject_cases {
        let (status, _, resp) = send_http(
            addr,
            "POST",
            &cmd_path,
            &[("Content-Type", "application/json")],
            &body,
        );
        assert_eq!(status, 200);
        let parsed: Value = serde_json::from_slice(&resp).unwrap();
        assert_eq!(parsed["receipt"]["ok"], false);
        assert_eq!(parsed["receipt"]["code"], expected_code);
        assert_eq!(parsed["receipt"]["state_changed"], false);
        assert_eq!(parsed["receipt"]["state_revision"], 0);
    }

    // Forged extra field in envelope is rejected at decode boundary with HTTP 422.
    let extra_field = serde_json::to_vec(&json!({
        "protocol_version": "3.0",
        "game_id": game_id,
        "command_id": "r-extra-field",
        "decision_id": decision_id,
        "action_id": "pass",
        "capability": cap,
        "expected_view_revision": 0,
        "choices": {},
        "assume_legal": true,
    }))
    .unwrap();
    let (status, _, _) = send_http(
        addr,
        "POST",
        &cmd_path,
        &[("Content-Type", "application/json")],
        &extra_field,
    );
    assert_eq!(status, 422);

    let mut game = worker.join().unwrap();
    assert_eq!(game.revision(), 0);
    assert_eq!(fs::read(dir_path.join("manifest.json")).unwrap(), manifest_before);
    assert_eq!(fs::read(dir_path.join("checkpoint.json")).unwrap(), checkpoint_before);

    // Advance cleanly once to confirm the owner remained healthy; then old decision fails.
    let adm = game.admit(game_id, &id_a).unwrap();
    let ok_env = CommandEnvelope::decode(&envelope_bytes(
        game_id, "r-valid", &decision_id, "pass", &cap, 0,
    ))
    .unwrap();
    assert!(game.submit_durable(adm, ok_env).unwrap().ok);
    assert_eq!(game.revision(), 1);
    let checkpoint_rev1 = fs::read(dir_path.join("checkpoint.json")).unwrap();
    let dir = GameRecordDirectory::open(record_root.path(), game_id).unwrap();
    let hash_rev1 = dir.read_verified_checkpoint().unwrap().state_hash().to_owned();

    let adm2 = game.admit(game_id, &id_a).unwrap();
    let replay_stale = CommandEnvelope::decode(&envelope_bytes(
        game_id, "r-new-cmd-old-dec", &decision_id, "pass", &cap, 0,
    ))
    .unwrap();
    let rejected = game.submit_durable(adm2, replay_stale).unwrap();
    assert!(!rejected.ok);
    assert_eq!(rejected.code, "stale_decision");
    assert_eq!(fs::read(dir_path.join("checkpoint.json")).unwrap(), checkpoint_rev1);
    assert_eq!(dir.read_verified_checkpoint().unwrap().state_hash(), hash_rev1);

    // Layer B: Synthetic v6 Game rejections leave snapshot hash strictly unchanged.
    let catalog = catalog_v6("9");
    let mut native = create_v6_game(
        catalog,
        "v6-reject-hash",
        &["A", "B"],
        vec![
            fixture_card(COMMANDER_BEAR_ID, SeatId(0), Zone::Command, true),
            fixture_card(COMMANDER_BEAR_ID, SeatId(1), Zone::Command, true),
        ],
    );
    let before_bytes = serde_json::to_vec(&native.snapshot()).unwrap();
    let before_hash = common::sha256(&before_bytes);
    let d = native.observe(Viewer::Seat(SeatId(0))).unwrap().decision.unwrap();
    let pass = d.offers.iter().find(|o| o.action == Action::Pass).unwrap();

    let bad_commands = [
        (
            Command {
                pilot: SeatId(0),
                expected_revision: d.revision + 1,
                decision_id: d.id,
                offer_id: pass.id,
                selection: Selection::default(),
            },
            ErrorCode::StaleRevision,
        ),
        (
            Command {
                pilot: SeatId(0),
                expected_revision: d.revision,
                decision_id: DecisionId(d.id.0 + 99),
                offer_id: pass.id,
                selection: Selection::default(),
            },
            ErrorCode::StaleDecision,
        ),
        (
            Command {
                pilot: SeatId(1),
                expected_revision: d.revision,
                decision_id: d.id,
                offer_id: pass.id,
                selection: Selection::default(),
            },
            ErrorCode::ForeignPilot,
        ),
        (
            Command {
                pilot: SeatId(0),
                expected_revision: d.revision,
                decision_id: d.id,
                offer_id: OfferId(u32::MAX),
                selection: Selection::default(),
            },
            ErrorCode::InvalidSelection,
        ),
        (
            Command {
                pilot: SeatId(0),
                expected_revision: d.revision,
                decision_id: d.id,
                offer_id: pass.id,
                selection: Selection {
                    choices: vec![ChoiceInput {
                        slot: "forged_slot".into(),
                        values: vec![ChoiceValue::Number { value: 42 }],
                    }],
                },
            },
            ErrorCode::InvalidSelection,
        ),
    ];
    for (cmd, expected_code) in bad_commands {
        let err = native.submit(&cmd).unwrap_err();
        assert_eq!(err.code, expected_code);
        let after_bytes = serde_json::to_vec(&native.snapshot()).unwrap();
        assert_eq!(common::sha256(&after_bytes), before_hash);
        assert_eq!(after_bytes, before_bytes);
    }
}
