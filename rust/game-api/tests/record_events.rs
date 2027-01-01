mod common;

use common::sha256;
use null_priority_game_api::{
    BrowserCommandAuth, GameEvent, GameRecordDirectory, JournalUpdate, RecordUpdate, TraceLevel,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs, io, path::PathBuf};

#[derive(Deserialize)]
struct EventWitness {
    event: GameEvent,
    expected: BTreeMap<String, Option<Value>>,
}

#[test]
fn generated_trace_policy_matches_the_pinned_event_projector() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_RECORD_EVENT_FIXTURES") else {
        return;
    };
    let fixtures: Vec<EventWitness> =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!fixtures.is_empty());
    for witness in fixtures {
        for (name, expected) in witness.expected {
            let level: TraceLevel = serde_json::from_value(Value::String(name.clone())).unwrap();
            assert_eq!(
                witness.event.trace_row(level),
                expected,
                "event {} {} at {name}",
                witness.event.id,
                witness.event.code,
            );
        }
    }
}

fn sample_event(code: &str, importance: i64, details: serde_json::Map<String, Value>) -> GameEvent {
    GameEvent {
        id: 42,
        revision: 7,
        turn: 3,
        active_player: Some("A".into()),
        phase: "combat".into(),
        step: "declare_attackers".into(),
        actor: Some("A".into()),
        code: code.into(),
        details,
        visibility: vec!["A".into(), "B".into(), "spectator".into()],
        importance,
        changed_objects: vec!["A1".into()],
        changed_players: vec!["B".into()],
        summary: "Deterministic fixture event".into(),
    }
}

#[test]
fn trace_level_filters_exact_event_codes_and_importance() {
    let standard_dropped = [
        "decision.response",
        "mana.empty",
        "permanent.untap",
        "priority.pass",
        "step.begin",
        "turn.cleanup",
    ];
    for code in standard_dropped {
        let event = sample_event(code, 10, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some(), "{code} debug");
        assert!(
            event.trace_row(TraceLevel::Standard).is_none(),
            "{code} standard"
        );
        assert!(
            event.trace_row(TraceLevel::Minimal).is_none(),
            "{code} minimal"
        );
    }

    let minimal_only_dropped = [
        "card.draw",
        "card.draw.private",
        "draw.skip",
        "library.shuffle",
        "mana.ability",
        "mana.produce",
        "zone.move",
    ];
    for code in minimal_only_dropped {
        let event = sample_event(code, 10, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some(), "{code} debug");
        assert!(
            event.trace_row(TraceLevel::Standard).is_some(),
            "{code} standard"
        );
        assert!(
            event.trace_row(TraceLevel::Minimal).is_none(),
            "{code} minimal"
        );
    }

    for importance in [0, -1, i64::MIN] {
        let event = sample_event("spell.cast", importance, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some());
        assert!(event.trace_row(TraceLevel::Standard).is_some());
        assert!(event.trace_row(TraceLevel::Minimal).is_none());
    }

    for code in ["combat.attack", "combat.damage"] {
        let empty = sample_event(code, 2, serde_json::Map::new());
        assert!(empty.trace_row(TraceLevel::Standard).is_some());
        assert!(empty.trace_row(TraceLevel::Minimal).is_none(), "{code} empty");

        let mut details = serde_json::Map::new();
        details.insert("amount".into(), Value::from(3));
        let populated = sample_event(code, 2, details);
        assert!(
            populated.trace_row(TraceLevel::Minimal).is_some(),
            "{code} populated"
        );
    }
}

#[test]
fn trace_row_summary_and_visibility_redaction_roundtrips() {
    let empty = sample_event("combat.end", 1, serde_json::Map::new());
    for level in [TraceLevel::Debug, TraceLevel::Standard, TraceLevel::Minimal] {
        let row = empty.trace_row(level).unwrap();
        assert_eq!(row["summary"], "Deterministic fixture event");
        assert_eq!(
            row["visibility"],
            serde_json::json!(["A", "B", "spectator"])
        );
    }

    let mut details = serde_json::Map::new();
    details.insert("attackers".into(), Value::from(2));
    let populated = sample_event("combat.end", 1, details);
    let debug_row = populated.trace_row(TraceLevel::Debug).unwrap();
    assert_eq!(debug_row["summary"], "Deterministic fixture event");
    assert_eq!(
        debug_row["visibility"],
        serde_json::json!(["A", "B", "spectator"])
    );
    for level in [TraceLevel::Standard, TraceLevel::Minimal] {
        let row = populated.trace_row(level).unwrap();
        assert!(row.get("summary").is_none());
        assert_eq!(row["details"]["attackers"], 2);
        assert_eq!(
            row["visibility"],
            serde_json::json!(["A", "B", "spectator"])
        );
    }

    let encoded = serde_json::to_vec(&populated).unwrap();
    let decoded: GameEvent = serde_json::from_slice(&encoded).unwrap();
    assert_eq!(
        decoded.trace_row(TraceLevel::Standard),
        populated.trace_row(TraceLevel::Standard)
    );
    assert!(serde_json::from_value::<TraceLevel>(Value::String("verbose".into())).is_err());
}

fn scoped_event(id: u64, revision: u64, code: &str, visibility: &[&str], with_details: bool) -> GameEvent {
    let mut details = serde_json::Map::new();
    if with_details {
        details.insert("card_ref".into(), json!("priv-ref-secret"));
    }
    GameEvent {
        id,
        revision,
        turn: 1,
        active_player: Some("A".into()),
        phase: "precombat_main".into(),
        step: "precombat_main".into(),
        actor: Some("A".into()),
        code: code.into(),
        details,
        visibility: visibility.iter().map(|s| (*s).into()).collect(),
        importance: 2,
        changed_objects: Vec::new(),
        changed_players: vec!["A".into()],
        summary: format!("Scoped event {code}"),
    }
}

#[test]
fn disclosure_scopes_isolate_private_and_pilot_events_across_2p_and_4p() {
    let rosters: [&[&str]; 2] = [&["A", "B"], &["A", "B", "C", "D"]];
    let private_codes = [
        "card.draw.private",
        "decision.response",
        "library.scry",
        "library.surveil",
        "library.explore",
        "hand.inspect",
    ];
    for roster in rosters {
        let owner = roster[0];
        let pilot_vis = format!("pilot:{owner}");
        for code in private_codes {
            let own = scoped_event(10, 3, code, &[owner], true);
            assert!(own.is_private_code(), "{code}");
            assert!(!own.is_public(roster), "{code}");
            assert!(!own.visible_to(None, roster), "{code}");
            assert!(!own.visible_to(Some("spectator"), roster), "{code}");
            assert!(own.visible_to(Some(owner), roster), "{code}");
            assert!(
                own.public_trace_row(TraceLevel::Debug, None, roster)
                    .is_none(),
                "{code} spectator"
            );
            let owner_row = own
                .public_trace_row(TraceLevel::Debug, Some(owner), roster)
                .expect("owner sees private event");
            assert_eq!(owner_row["details"]["card_ref"], "priv-ref-secret");
            for opponent in &roster[1..] {
                assert!(!own.visible_to(Some(opponent), roster), "{code} {opponent}");
                assert!(
                    own.public_trace_row(TraceLevel::Debug, Some(opponent), roster)
                        .is_none(),
                    "{code} {opponent}"
                );
            }

            let pilot_only = scoped_event(11, 3, code, &[pilot_vis.as_str()], true);
            assert!(pilot_only.visible_to(Some(owner), roster));
            assert!(!pilot_only.visible_to(None, roster));
            for opponent in &roster[1..] {
                assert!(!pilot_only.visible_to(Some(opponent), roster));
            }

            // Fail closed even if visibility is empty or poisoned with spectator / full roster.
            for bad_vis in [vec![], vec!["spectator"], roster.to_vec()] {
                let poisoned = scoped_event(12, 3, code, &bad_vis, true);
                assert!(!poisoned.is_public(roster), "{code} {bad_vis:?}");
                assert!(!poisoned.visible_to(None, roster), "{code} {bad_vis:?}");
                assert!(
                    !poisoned.visible_to(Some("spectator"), roster),
                    "{code} {bad_vis:?}"
                );
            }
            let empty = scoped_event(13, 3, code, &[], true);
            assert!(!empty.visible_to(Some(owner), roster), "{code} empty owner");
        }

        // Pilot-prefixed non-private event stays scoped to that seat.
        let restricted = scoped_event(14, 4, "zone.move", &[pilot_vis.as_str()], false);
        assert!(!restricted.is_public(roster));
        assert!(restricted.visible_to(Some(owner), roster));
        assert!(!restricted.visible_to(None, roster));
        for opponent in &roster[1..] {
            assert!(!restricted.visible_to(Some(opponent), roster));
        }

        // Shared event covering the full roster is public.
        let shared = scoped_event(15, 4, "turn.begin", roster, false);
        assert!(shared.is_public(roster));
        assert!(shared.visible_to(None, roster));
        for seat in roster {
            assert!(
                shared
                    .public_trace_row(TraceLevel::Minimal, Some(seat), roster)
                    .is_some()
            );
        }
    }

    // Partial visibility in a 4P game must stay hidden from unincluded seats and spectators.
    let roster_4p = ["A", "B", "C", "D"];
    let partial = scoped_event(16, 5, "zone.move", &["A", "B"], false);
    assert!(!partial.is_public(&roster_4p));
    assert!(partial.visible_to(Some("A"), &roster_4p));
    assert!(partial.visible_to(Some("B"), &roster_4p));
    assert!(!partial.visible_to(Some("C"), &roster_4p));
    assert!(!partial.visible_to(Some("D"), &roster_4p));
    assert!(!partial.visible_to(None, &roster_4p));
}

#[test]
fn record_events_save_cold_reopen_continue_and_reject_tampered_markers() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "record-events-001";
    let dir = root.path().join(game_id);
    fs::create_dir(&dir).unwrap();

    let state_hash = |revision: u64| {
        let canonical = serde_json::to_vec(&json!({
            "capabilities": {},
            "events": [],
            "game_id": game_id,
            "revision": revision,
        }))
        .unwrap();
        sha256(&canonical)
    };
    let manifest_bytes = |id: &str, version: u32, hash: &str| {
        serde_json::to_vec(&json!({
            "schema_version": version,
            "game_id": id,
            "final_state_hash": hash,
        }))
        .unwrap()
    };
    let checkpoint_bytes = |id: &str, version: u32, hash: &str, revision: u64| {
        serde_json::to_vec(&json!({
            "schema_version": version,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": { "game_id": id, "revision": revision },
        }))
        .unwrap()
    };

    let h1 = state_hash(1);
    let cmd1 = b"{\"sequence\":1}\n";
    fs::write(dir.join("manifest.json"), manifest_bytes(game_id, 3, &h1)).unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        checkpoint_bytes(game_id, 3, &h1, 1),
    )
    .unwrap();
    fs::write(dir.join("commands.jsonl"), cmd1).unwrap();
    fs::write(dir.join("opportunities.jsonl"), b"").unwrap();

    let roster = ["A", "B", "C", "D"];
    let e1 = scoped_event(1, 2, "turn.begin", &roster, false);
    let e2 = scoped_event(2, 2, "card.draw.private", &["A"], true);
    let events_rev2 = format!(
        "{}\n{}\n",
        serde_json::to_string(&e1).unwrap(),
        serde_json::to_string(&e2).unwrap()
    );

    let mut owner = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let h2 = state_hash(2);
    owner
        .commit(RecordUpdate {
            previous_state_hash: &h1,
            manifest: &manifest_bytes(game_id, 3, &h2),
            checkpoint: &checkpoint_bytes(game_id, 3, &h2, 2),
            journals: [
                JournalUpdate::Append {
                    previous_bytes: cmd1.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Replace(events_rev2.as_bytes()),
                JournalUpdate::Replace(b"{\"decision\":\"d1\"}\n"),
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap();

    // Cold reopen and verify committed event history & audience isolation.
    drop(owner);
    let mut reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let verified = reopened.read_verified_checkpoint().unwrap();
    assert_eq!(verified.state_hash(), h2);
    assert_eq!(verified.revision(), 2);
    let loaded_events: Vec<GameEvent> = fs::read_to_string(dir.join("events.jsonl"))
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    assert_eq!(loaded_events.len(), 2);
    assert!(loaded_events[0].visible_to(Some("D"), &roster));
    assert!(loaded_events[1].visible_to(Some("A"), &roster));
    assert!(!loaded_events[1].visible_to(Some("B"), &roster));
    assert!(!loaded_events[1].visible_to(None, &roster));

    // Continue with revision 3 event append.
    let e3 = scoped_event(3, 3, "spell.cast", &roster, false);
    let e3_line = format!("{}\n", serde_json::to_string(&e3).unwrap());
    let h3 = state_hash(3);
    let cmd_len = fs::read(dir.join("commands.jsonl")).unwrap().len() as u64;
    reopened
        .commit(RecordUpdate {
            previous_state_hash: &h2,
            manifest: &manifest_bytes(game_id, 3, &h3),
            checkpoint: &checkpoint_bytes(game_id, 3, &h3, 3),
            journals: [
                JournalUpdate::Append {
                    previous_bytes: cmd_len,
                    suffix: b"{\"sequence\":3}\n",
                },
                JournalUpdate::Append {
                    previous_bytes: events_rev2.len() as u64,
                    suffix: e3_line.as_bytes(),
                },
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap();

    drop(reopened);
    let mut final_dir = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let v3 = final_dir.read_verified_checkpoint().unwrap();
    assert_eq!(v3.state_hash(), h3);
    assert_eq!(v3.revision(), 3);
    let final_events: Vec<GameEvent> = fs::read_to_string(dir.join("events.jsonl"))
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    let ids: Vec<u64> = final_events.iter().map(|e| e.id).collect();
    assert_eq!(ids, vec![1, 2, 3]);

    // Tampered / malformed commit markers must fail closed without mutating committed files.
    let saved_manifest = fs::read(dir.join("manifest.json")).unwrap();
    let saved_checkpoint = fs::read(dir.join("checkpoint.json")).unwrap();
    let saved_events = fs::read(dir.join("events.jsonl")).unwrap();
    let h4 = state_hash(4);

    // Unsupported schema version, foreign game_id, stale previous hash.
    for bad_ver in [2_u32, 4] {
        assert_eq!(
            final_dir
                .commit(RecordUpdate {
                    previous_state_hash: &h3,
                    manifest: &manifest_bytes(game_id, bad_ver, &h4),
                    checkpoint: &checkpoint_bytes(game_id, 3, &h4, 4),
                    journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
                })
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }
    assert_eq!(
        final_dir
            .commit(RecordUpdate {
                previous_state_hash: &h3,
                manifest: &manifest_bytes("foreign-game-999", 3, &h4),
                checkpoint: &checkpoint_bytes(game_id, 3, &h4, 4),
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(
        final_dir
            .commit(RecordUpdate {
                previous_state_hash: &h1,
                manifest: &manifest_bytes(game_id, 3, &h4),
                checkpoint: &checkpoint_bytes(game_id, 3, &h4, 4),
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    // Append to events.jsonl missing trailing newline rolls back cleanly.
    assert_eq!(
        final_dir
            .commit(RecordUpdate {
                previous_state_hash: &h3,
                manifest: &manifest_bytes(game_id, 3, &h4),
                checkpoint: &checkpoint_bytes(game_id, 3, &h4, 4),
                journals: [
                    JournalUpdate::Unchanged,
                    JournalUpdate::Append {
                        previous_bytes: saved_events.len() as u64,
                        suffix: b"{\"id\":4}",
                    },
                    JournalUpdate::Unchanged,
                    JournalUpdate::Unchanged,
                ],
            })
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), saved_manifest);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        saved_checkpoint
    );
    assert_eq!(fs::read(dir.join("events.jsonl")).unwrap(), saved_events);

    // Pending recovery marker blocks cold reads until recovered.
    let pending = dir.join(".record-save-pending");
    fs::create_dir(&pending).unwrap();
    assert_eq!(
        final_dir.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );
    fs::remove_dir_all(&pending).unwrap();

    // Corrupt checkpoint JSON fails closed on cold reopen.
    fs::write(dir.join("checkpoint.json"), b"{corrupt").unwrap();
    let corrupt_dir = GameRecordDirectory::open(root.path(), game_id).unwrap();
    assert_eq!(
        corrupt_dir.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );
}

#[test]
fn private_bearer_auth_scopes_seat_and_rejects_expired_revoked_and_foreign_games() {
    let dir = tempfile::tempdir().unwrap();
    let db_path = dir.path().join("store.sqlite3");
    let conn = rusqlite::Connection::open(&db_path).unwrap();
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
    let future = "2099-01-01T00:00:00+00:00";
    let past = "2000-01-01T00:00:00+00:00";
    let tok_a = "bearer-secret-seat-a";
    let tok_b = "bearer-secret-seat-b";
    let tok_exp = "bearer-secret-expired";
    let tok_rev = "bearer-secret-revoked";
    let tok_spec = "bearer-secret-spectator";
    conn.execute(
        "INSERT INTO guest_sessions VALUES ('g-a', 'Alice', ?1, ?2, NULL)",
        [sha256(tok_a.as_bytes()).as_str(), future],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO guest_sessions VALUES ('g-b', 'Bob', ?1, ?2, NULL)",
        [sha256(tok_b.as_bytes()).as_str(), future],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO guest_sessions VALUES ('g-exp', 'Exp', ?1, ?2, NULL)",
        [sha256(tok_exp.as_bytes()).as_str(), past],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO guest_sessions VALUES ('g-rev', 'Rev', ?1, ?2, ?2)",
        [sha256(tok_rev.as_bytes()).as_str(), future],
    )
    .unwrap();
    conn.execute(
        "INSERT INTO guest_sessions VALUES ('g-spec', 'Spec', ?1, ?2, NULL)",
        [sha256(tok_spec.as_bytes()).as_str(), future],
    )
    .unwrap();
    conn.execute("INSERT INTO games VALUES ('game-live', 'room-1')", [])
        .unwrap();
    conn.execute("INSERT INTO games VALUES ('game-other', 'room-2')", [])
        .unwrap();
    conn.execute("INSERT INTO room_seats VALUES ('room-1', 'g-a', 'A')", [])
        .unwrap();
    conn.execute("INSERT INTO room_seats VALUES ('room-1', 'g-b', 'B')", [])
        .unwrap();
    drop(conn);

    let auth = BrowserCommandAuth::open(&db_path, None).unwrap();
    let id_a = auth.authenticate_token("game-live", tok_a).unwrap();
    assert_eq!(id_a.guest_id(), "g-a");
    assert_eq!(id_a.seat(), "A");
    assert_eq!(id_a.principal(), "pilot:A");
    assert!(!id_a.principal().contains(tok_a));

    let id_b = auth.authenticate_token("game-live", tok_b).unwrap();
    assert_eq!(id_b.seat(), "B");
    assert_eq!(id_b.principal(), "pilot:B");

    for (game, bad_token) in [
        ("game-live", ""),
        ("game-live", tok_exp),
        ("game-live", tok_rev),
        ("game-live", tok_spec),
        ("game-other", tok_a),
    ] {
        let err = auth.authenticate_token(game, bad_token).err().unwrap();
        assert!(matches!(err.status, 401 | 403), "status {}", err.status);
        if !bad_token.is_empty() {
            assert!(
                !err.detail.contains(bad_token),
                "error detail must never echo raw bearer token"
            );
        }
    }
}

#[cfg(feature = "native-game")]
mod native_e2e {
    use super::common::sha256;
    use _np_rules_native::game::{
        Catalog, Game, Viewer,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost,
            ActivationRequirements, ActivationResult, ActivationSpec, ActivationTiming,
            CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, ManaOutput, Operation,
            TriggerEvent,
        },
        events::{self, DrawReason, EventKind, EventScope, EventTimePhase},
        scheduler::{SchedulerEvent, Step},
        state::{
            DeckSetup, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, PlayerSetup,
            SeatId, Snapshot, Zone,
        },
        wire::{Action, Command, Selection, Transition},
    };
    use serde_json::{Value, json};
    use std::{collections::BTreeSet, fs, sync::Arc};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const D: SeatId = SeatId(3);
    const PLAINS: &str = "60000000-0000-0000-0000-000000000001";
    const WITNESS: &str = "60000000-0000-0000-0000-000000000002";

    fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                bytes.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, value)) in fields.into_iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    serde_json::to_writer(&mut *bytes, key).unwrap();
                    bytes.push(b':');
                    write_canonical(value, bytes);
                }
                bytes.push(b'}');
            }
            Value::Array(values) => {
                bytes.push(b'[');
                for (index, value) in values.iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    write_canonical(value, bytes);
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
        sha256(&bytes)
    }

    fn pin() -> String {
        "1".repeat(64)
    }

    fn card_provenance() -> CardProvenance {
        let hash = pin();
        CardProvenance {
            oracle_source_hash: hash.clone(),
            rulings_source_hash: hash.clone(),
            card_program_fingerprint: hash,
            commander_legal: true,
        }
    }

    fn basic_plains_def() -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[ManaColor::White.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: PLAINS.into(),
            name: "Plains".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Plains".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::White],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{PLAINS}:mana"),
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
                        requirements: ActivationRequirements::default(),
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
            source: card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn witness_commander_def() -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[ManaColor::White.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: WITNESS.into(),
            name: "Event witness commander".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["wizard".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored,
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{WITNESS}:spell"),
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
                },
                AbilityDefinition {
                    id: format!("{WITNESS}:etb"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn build_v6_catalog() -> Arc<Catalog> {
        let cards = vec![basic_plains_def(), witness_commander_def()];
        let hash = pin();
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_card_rows = raw_cards.as_array().unwrap();
        let mut slot_cards = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(raw_card_rows) {
            let raw_abilities = raw_card["abilities"].as_array().unwrap();
            let slots: Vec<Value> = card
                .abilities
                .iter()
                .zip(raw_abilities)
                .map(|(ability, raw_ability)| {
                    json!({
                        "key": ability.id,
                        "face_id": "front",
                        "source_line": null,
                        "representation": {
                            "kind": "ability",
                            "keywords": [],
                            "equip": false,
                            "scry": false,
                            "cycling": false,
                            "wire_sha256": canonical_sha256(raw_ability, "")
                        }
                    })
                })
                .collect();
            slot_cards.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": hash,
                "implicit_permanent_spell": false,
                "slots": slots
            }));
        }
        let mut source_slots = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": slot_cards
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
                    "card_programs_sha256": card_programs_sha256
                }
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": [],
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn command_for(game: &Game, predicate: impl Fn(&Action) -> bool) -> Command {
        let pilot = game.decision_owner().expect("pending decision owner");
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        Command {
            pilot,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        }
    }

    fn submit_matching(game: &mut Game, predicate: impl Fn(&Action) -> bool) -> Transition {
        let cmd = command_for(game, predicate);
        game.submit(&cmd).unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit_matching(game, |action| *action == Action::Pass)
    }

    fn find_ref(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> Option<ObjectRef> {
        game.trusted_state()
            .cards()
            .find(|card| card.owner == seat && card.zone == zone && card.definition == definition)
            .map(|card| card.reference())
    }

    fn collect_json_strings(value: &Value, out: &mut BTreeSet<String>) {
        match value {
            Value::String(text) => {
                out.insert(text.clone());
            }
            Value::Array(items) => {
                for item in items {
                    collect_json_strings(item, out);
                }
            }
            Value::Object(map) => {
                for item in map.values() {
                    collect_json_strings(item, out);
                }
            }
            _ => {}
        }
    }

    fn run_live_v6_lifecycle(seat_count: u16) {
        let catalog = build_v6_catalog();
        let labels = ["A", "B", "C", "D"];
        let mut game = Game::create(
            Arc::clone(&catalog),
            DeckSetup {
                game_id: format!("live-v6-events-{seat_count}p"),
                players: (0..seat_count)
                    .map(|idx| PlayerSetup {
                        label: labels[usize::from(idx)].into(),
                        library: vec![PLAINS.into(); 99],
                        commanders: vec![WITNESS.into()],
                    })
                    .collect(),
                seed: 6173001 + u64::from(seat_count),
                first_player: A,
                config: GameConfig {
                    first_player_draws_on_turn_one: Some(true),
                    auto_pass_empty_priority: Some(false),
                    ..GameConfig::default()
                },
            },
        )
        .unwrap();

        // Opening deal seals the setup event clock and private draw owner.
        let opening_id = events::journal(game.trusted_state())
            .iter()
            .find(|row| matches!(row.kind, EventKind::CardDrawn { seat: A, facts: None }))
            .expect("opening deal for seat A")
            .id;
        let setup_time = events::event_time(game.trusted_state(), opening_id).unwrap();
        assert_eq!(
            (
                setup_time.revision,
                setup_time.turn_sequence,
                setup_time.step_occurrence,
                setup_time.active_player,
                setup_time.phase,
                setup_time.step,
            ),
            (0, 0, 0, None, EventTimePhase::Setup, Step::Opening)
        );
        assert!(events::owner_draw_occurrence(game.trusted_state(), &Viewer::Seat(A), opening_id).is_some());
        assert!(events::owner_draw_occurrence(game.trusted_state(), &Viewer::Spectator, opening_id).is_none());
        for seat in 1..seat_count {
            assert!(
                events::owner_draw_occurrence(
                    game.trusted_state(),
                    &Viewer::Seat(SeatId(seat)),
                    opening_id,
                )
                .is_none()
            );
        }

        for _ in 0..seat_count {
            submit_matching(&mut game, |action| matches!(action, Action::Keep));
        }

        // Advance until Seat A takes its turn-1 Draw step.
        let mut stale_command = None;
        for _ in 0..16 {
            if events::journal(game.trusted_state())
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) }))
            {
                break;
            }
            let cmd = command_for(&game, |action| *action == Action::Pass);
            game.submit(&cmd).unwrap();
            stale_command = Some(cmd);
        }

        let (draw_id, movement_id, draw_time, owner_draw) = {
            let state = game.trusted_state();
            let draw = events::journal(state)
                .iter()
                .find(|row| matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) }))
                .expect("in-game draw for seat A");
            let movement = events::event_at(state, draw.cause.unwrap()).unwrap();
            let step_ev = events::event_at(state, movement.cause.unwrap()).unwrap();
            assert!(matches!(
                step_ev.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::Draw })
            ));
            assert_eq!(events::event_scope(step_ev), EventScope::Public);
            let time = events::event_time(state, draw.id).unwrap();
            assert_eq!(time, events::event_time(state, step_ev.id).unwrap());
            assert_eq!(
                (time.turn_sequence, time.active_player, time.phase, time.step),
                (1, Some(A), EventTimePhase::Beginning, Step::Draw)
            );
            assert!(time.step_occurrence > setup_time.step_occurrence);
            assert!(time.revision > setup_time.revision);
            assert_eq!(events::event_time(state, opening_id), Some(setup_time));

            let own = events::owner_draw_occurrence(state, &Viewer::Seat(A), draw.id).unwrap();
            let facts = own.facts.unwrap();
            assert_eq!((facts.turn, facts.ordinal, facts.own_step_ordinal), (1, 1, Some(1)));
            assert_eq!(own.reason, DrawReason::Occurrence(Some(step_ev.id)));
            assert_eq!(events::hand_change_owner(state, movement.id), Some(A));
            let changes = events::event_changes(state, movement.id).unwrap();
            assert_eq!(changes.players, [A]);
            assert!(changes.objects.is_empty());
            assert!(events::owner_draw_occurrence(state, &Viewer::Spectator, draw.id).is_none());
            for seat in 1..seat_count {
                assert!(
                    events::owner_draw_occurrence(state, &Viewer::Seat(SeatId(seat)), draw.id)
                        .is_none()
                );
            }
            (draw.id, movement.id, time, own)
        };

        // Private drawn card public_ref must never leak via event_page/trace_page/observe.
        let private_ref = game
            .observe(Viewer::Seat(A))
            .unwrap()
            .visible_card(owner_draw.object)
            .expect("owner sees drawn card")
            .public_ref
            .clone();
        for viewer in (1..seat_count)
            .map(|seat| Viewer::Seat(SeatId(seat)))
            .chain(std::iter::once(Viewer::Spectator))
        {
            let obs = game.observe(viewer).unwrap();
            assert!(obs.visible_card(owner_draw.object).is_none());
            let mut strings = BTreeSet::new();
            collect_json_strings(
                &serde_json::to_value(game.event_page(viewer, 0, 128, false, None).unwrap())
                    .unwrap(),
                &mut strings,
            );
            collect_json_strings(
                &serde_json::to_value(game.trace_page(viewer, 0, 128, false, None).unwrap())
                    .unwrap(),
                &mut strings,
            );
            assert!(!strings.contains(&private_ref), "{viewer:?} leaked drawn card ref");
        }

        // Advance to PrecombatMain, play Plains, tap for {W}, cast commander to emit ETB trigger sidecar.
        for _ in 0..16 {
            if game.observe(Viewer::Spectator).unwrap().turn.step == Step::PrecombatMain {
                break;
            }
            pass(&mut game);
        }
        assert_eq!(
            game.observe(Viewer::Spectator).unwrap().turn.step,
            Step::PrecombatMain
        );
        let plains = find_ref(&game, A, Zone::Hand, PLAINS).expect("plains in hand");
        submit_matching(
            &mut game,
            |action| matches!(action, Action::PlayLand { source } if *source == plains),
        );
        let plains_bf = find_ref(&game, A, Zone::Battlefield, PLAINS).expect("plains on battlefield");
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == plains_bf),
        );
        let commander = find_ref(&game, A, Zone::Command, WITNESS).expect("commander in command zone");
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == commander),
        );

        // Pass until commander resolves onto battlefield and triggers SelfEnteredBattlefield.
        for _ in 0..16 {
            if find_ref(&game, A, Zone::Battlefield, WITNESS).is_some() {
                break;
            }
            pass(&mut game);
        }
        assert!(find_ref(&game, A, Zone::Battlefield, WITNESS).is_some());
        {
            let state = game.trusted_state();
            events::validate_waiting_trigger_receipts(state, &catalog).unwrap();
            let trigger_event = events::journal(state)
                .iter()
                .find(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. }))
                .expect("ETB trigger discovery event");
            assert_eq!(events::event_scope(trigger_event), EventScope::Internal);
            let EventKind::TriggerDiscovered { occurrence } = &trigger_event.kind else {
                unreachable!();
            };
            events::validate_trigger_receipt(state, &catalog, occurrence).unwrap();
        }
        let hand_before_trigger = game
            .observe(Viewer::Seat(A))
            .unwrap()
            .player(A)
            .unwrap()
            .hand_count;
        let draws_before_trigger = events::journal(game.trusted_state())
            .iter()
            .filter(|row| matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) }))
            .count();

        // Save snapshot to disk (no raw bearer secrets persisted).
        let checkpoint = game.snapshot();
        let saved_bytes = serde_json::to_vec(&checkpoint).unwrap();
        let saved_text = std::str::from_utf8(&saved_bytes).unwrap();
        assert!(!saved_text.contains("capability_id"));
        assert!(!saved_text.contains("token_hash"));
        let dir = tempfile::tempdir().unwrap();
        let snap_path = dir.path().join("snapshot.json");
        fs::write(&snap_path, &saved_bytes).unwrap();

        // Foreign pilot and stale revision commands fail without mutating state.
        let mut foreign = command_for(&game, |action| *action == Action::Pass);
        foreign.pilot = SeatId((foreign.pilot.0 + 1) % seat_count);
        assert!(game.submit(&foreign).is_err());
        assert!(game.submit(&stale_command.unwrap()).is_err());
        assert_eq!(game.snapshot(), checkpoint);

        // Cold reopen preserves event clock, private draw owner, trigger sidecars, and projections.
        drop(game);
        let decoded: Snapshot = serde_json::from_slice(&fs::read(&snap_path).unwrap()).unwrap();
        let mut reopened = Game::restore(Arc::clone(&catalog), decoded).unwrap();
        assert_eq!(reopened.snapshot(), checkpoint);
        assert_eq!(events::event_time(reopened.trusted_state(), draw_id), Some(draw_time));
        assert_eq!(
            events::owner_draw_occurrence(reopened.trusted_state(), &Viewer::Seat(A), draw_id)
                .as_ref(),
            Some(&owner_draw)
        );
        events::validate_waiting_trigger_receipts(reopened.trusted_state(), &catalog).unwrap();

        // Continue after cold reopen to resolve the ETB trigger and draw a card.
        for _ in 0..16 {
            let draws_now = events::journal(reopened.trusted_state())
                .iter()
                .filter(|row| matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) }))
                .count();
            if draws_now > draws_before_trigger {
                break;
            }
            pass(&mut reopened);
        }
        let hand_after_trigger = reopened
            .observe(Viewer::Seat(A))
            .unwrap()
            .player(A)
            .unwrap()
            .hand_count;
        assert_eq!(hand_after_trigger, hand_before_trigger + 1);

        // Reject tampered/malformed event markers on restore.
        let mut bad_clock = serde_json::to_value(&checkpoint).unwrap();
        bad_clock["state"]["events"]["event_time"]["segments"][0]["time"]["step_occurrence"] = json!(1);
        let bad_clock: Snapshot = serde_json::from_value(bad_clock).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), bad_clock).is_err());

        let mut bad_owner = serde_json::to_value(&checkpoint).unwrap();
        bad_owner["state"]["events"]["private_zone_links"][movement_id.0.to_string().as_str()]["owner"] =
            json!(B);
        let bad_owner: Snapshot = serde_json::from_value(bad_owner).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), bad_owner).is_err());

        let mut bad_trigger_id = serde_json::to_value(&checkpoint).unwrap();
        bad_trigger_id["state"]["events"]["triggers"]["last_trigger"] = json!(0);
        if let Ok(parsed) = serde_json::from_value::<Snapshot>(bad_trigger_id) {
            if let Ok(restored) = Game::restore(Arc::clone(&catalog), parsed) {
                let trigger_event = events::journal(restored.trusted_state())
                    .iter()
                    .find(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. }))
                    .unwrap();
                let EventKind::TriggerDiscovered { occurrence } = &trigger_event.kind else {
                    unreachable!();
                };
                assert!(
                    events::validate_trigger_receipt(restored.trusted_state(), &catalog, occurrence)
                        .is_err()
                );
            }
        }

        let mut malformed_version = serde_json::to_value(&checkpoint).unwrap();
        malformed_version["state"]["events"]["event_time"]["version"] = json!("v999");
        assert!(serde_json::from_value::<Snapshot>(malformed_version).is_err());
    }

    #[test]
    fn live_v6_events_clock_triggers_disclosure_save_reopen_continue_2p() {
        run_live_v6_lifecycle(2);
    }

    #[test]
    fn live_v6_events_clock_triggers_disclosure_save_reopen_continue_4p() {
        run_live_v6_lifecycle(4);
    }

    #[test]
    fn live_v6_face_up_vs_face_down_redaction_save_reopen_and_tamper_rejection_4p() {
        let catalog = build_v6_catalog();
        let game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "live-v6-face-down-4p".into(),
                seed: 4242,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                    FixturePlayer { label: "C".into(), life: 40 },
                    FixturePlayer { label: "D".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard {
                        definition: WITNESS.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: true,
                    },
                    FixtureCard {
                        definition: WITNESS.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: PLAINS.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: PLAINS.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Exile,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let refs: Vec<ObjectRef> = game.trusted_state().cards().map(|c| c.reference()).collect();
        let face_up_ref = refs[0];
        let cloaked_ref = refs[1];
        let hand_ref = refs[2];
        let exile_ref = refs[3];

        // Configure cloaked face-down battlefield occurrence via canonical snapshot round-trip.
        let mut snap_val = serde_json::to_value(game.snapshot()).unwrap();
        let cloaked_key = cloaked_ref.id.0.to_string();
        {
            let card_obj = snap_val["state"]["cards"][cloaked_key.as_str()]
                .as_object_mut()
                .unwrap();
            card_obj.insert("face_down".into(), json!(true));
            card_obj.insert("face_down_form".into(), json!("cloak"));
            card_obj.insert("known_to".into(), json!([A]));
            card_obj.insert("revealed_to".into(), json!([]));
            card_obj.remove("turn_face_up_cost");
            card_obj.remove("manifest_arrival");
        }
        let dir = tempfile::tempdir().unwrap();
        let snap_path = dir.path().join("face-down.json");
        fs::write(&snap_path, serde_json::to_vec(&snap_val).unwrap()).unwrap();

        let decoded: Snapshot = serde_json::from_slice(&fs::read(&snap_path).unwrap()).unwrap();
        let mut reopened = Game::restore(Arc::clone(&catalog), decoded).unwrap();

        let assert_redaction = |g: &Game| {
            let owner_obs = g.observe(Viewer::Seat(A)).unwrap();
            let owner_up = owner_obs.visible_card(face_up_ref).unwrap();
            assert!(!owner_up.face_down);
            assert_eq!(owner_up.name.as_deref(), Some("Event witness commander"));
            let owner_cloak = owner_obs.visible_card(cloaked_ref).unwrap();
            assert!(owner_cloak.face_down);
            assert_eq!(owner_cloak.name.as_deref(), Some("Event witness commander"));
            assert_eq!(owner_cloak.definition.as_deref(), Some(WITNESS));
            assert!(owner_cloak.ward_two);
            assert!(owner_obs.visible_card(hand_ref).is_some());

            for viewer in [Viewer::Seat(B), Viewer::Seat(C), Viewer::Seat(D), Viewer::Spectator] {
                let obs = g.observe(viewer).unwrap();
                let up = obs.visible_card(face_up_ref).unwrap();
                assert!(!up.face_down);
                assert_eq!(up.name.as_deref(), Some("Event witness commander"));
                assert_eq!(up.definition.as_deref(), Some(WITNESS));

                let fd = obs.visible_card(cloaked_ref).unwrap();
                assert!(fd.face_down);
                assert!(fd.name.is_none());
                assert!(fd.definition.is_none());
                assert_eq!(fd.power, Some(2));
                assert_eq!(fd.toughness, Some(2));
                assert_eq!(fd.card_types, vec![CardType::Creature]);
                assert!(fd.colors.is_empty());
                assert!(fd.keywords.is_empty());
                assert!(fd.ward_two);

                assert!(obs.visible_card(hand_ref).is_none());
            }
        };

        assert_redaction(&reopened);
        // Continue with a legal action and confirm redaction persists.
        pass(&mut reopened);
        assert_redaction(&reopened);

        // Tampered face-down markers must fail closed on restore.
        let mut leaked_known = snap_val.clone();
        leaked_known["state"]["cards"][cloaked_key.as_str()]["known_to"] = json!([A, B]);
        assert!(Game::restore(Arc::clone(&catalog), serde_json::from_value(leaked_known).unwrap()).is_err());

        let mut morph_without_cost = snap_val.clone();
        morph_without_cost["state"]["cards"][cloaked_key.as_str()]["face_down_form"] = json!("morph");
        assert!(Game::restore(Arc::clone(&catalog), serde_json::from_value(morph_without_cost).unwrap()).is_err());

        let mut bad_exile_fd = snap_val;
        bad_exile_fd["state"]["cards"][exile_ref.id.0.to_string().as_str()]["face_down"] = json!(true);
        assert!(Game::restore(Arc::clone(&catalog), serde_json::from_value(bad_exile_fd).unwrap()).is_err());
    }
}
