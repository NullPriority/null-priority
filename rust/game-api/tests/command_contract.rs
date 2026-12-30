mod common;

use common::sha256;
use null_priority_game_api::{
    CommandAdmission, CommandEnvelope, CommandGate, CommandReceipt, CommandView, EnvelopeError,
    GAME_COMMAND_PATH, GameCommandAuthority, GameLifecycle, GameRecordDirectory, HttpFailure,
    JournalReceiptFailure, JournalUpdate, RecordUpdate, RequestFingerprint, serve_command_request,
    submit_command,
};
use serde::Deserialize;
use serde_json::Value;
use std::path::PathBuf;

#[derive(Deserialize)]
struct Case {
    name: String,
    body: String,
    command_id: Option<String>,
    revision: Option<String>,
    fingerprint: Option<String>,
    error: Option<String>,
}

#[test]
fn generated_command_fixtures() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_COMMAND_FIXTURES") else {
        return;
    };
    let cases: Vec<Case> =
        serde_json::from_slice(&std::fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!cases.is_empty());
    for case in cases {
        match CommandEnvelope::decode(case.body.as_bytes()) {
            Ok(command) => {
                assert!(case.error.is_none(), "{}", case.name);
                assert_eq!(
                    Some(command.request_fingerprint().unwrap().to_string()),
                    case.fingerprint,
                    "{}",
                    case.name
                );
                assert_eq!(Some(command.command_id), case.command_id, "{}", case.name);
                assert_eq!(
                    Some(command.expected_view_revision.to_string()),
                    case.revision,
                    "{}",
                    case.name
                );
            }
            Err(error) => assert_eq!(Some(error.to_string()), case.error, "{}", case.name),
        }
    }
}

#[derive(Deserialize)]
struct GateCase {
    name: String,
    body: String,
    view: SavedView,
    principal: String,
    committed: Option<Prior>,
    execute: Option<usize>,
    receipt: Option<CommandReceipt>,
}

#[derive(Deserialize)]
struct SavedView {
    revision: u64,
    status: String,
    administrative_stop: bool,
    player_in_game: bool,
    pending_decision_id: Option<String>,
    capability: Option<String>,
    legal_action_ids: Vec<String>,
}

#[derive(Deserialize)]
struct Prior {
    fingerprint: String,
    receipt: CommandReceipt,
}

#[test]
fn admission_matches_the_pinned_game_service() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_ADMISSION_FIXTURES") else {
        return;
    };
    let cases: Vec<GateCase> =
        serde_json::from_slice(&std::fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!cases.is_empty());
    for case in cases {
        let mut gate = CommandGate::new("game-1".into());
        if let Some(prior) = case.committed {
            gate.remember(
                "pilot:A",
                RequestFingerprint::from_hex(&prior.fingerprint).unwrap(),
                prior.receipt,
            )
            .unwrap();
        }
        let command = CommandEnvelope::decode(case.body.as_bytes()).unwrap();
        let actions: Vec<_> = case
            .view
            .legal_action_ids
            .iter()
            .map(String::as_str)
            .collect();
        let view = CommandView {
            revision: case.view.revision,
            lifecycle: match case.view.status.as_str() {
                "created" => GameLifecycle::Created,
                "in_progress" => GameLifecycle::InProgress,
                "paused" => GameLifecycle::Paused {
                    administrative_stop: case.view.administrative_stop,
                },
                status => GameLifecycle::Inactive(status),
            },
            player_in_game: Some(case.view.player_in_game),
            pending_decision_id: case.view.pending_decision_id.as_deref(),
            capability: case.view.capability.as_deref(),
            legal_action_ids: &actions,
        };
        match gate.admit(&case.principal, &command, &view) {
            CommandAdmission::Execute {
                action_position, ..
            } => assert_eq!(Some(action_position), case.execute, "{}", case.name),
            CommandAdmission::Reject { receipt, .. } | CommandAdmission::Replay(receipt) => {
                assert_eq!(Some(receipt), case.receipt, "{}", case.name)
            }
        }
    }
}

#[derive(Deserialize)]
struct ArchivedJournal {
    journal: PathBuf,
    journal_sha256: String,
    game_id: String,
    receipt_count: usize,
    receipt_index_sha256: String,
}

#[test]
fn receipt_index_matches_retained_game_records() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_JOURNAL_RECEIPT_FIXTURES") else {
        return;
    };
    let fixtures: Vec<ArchivedJournal> =
        serde_json::from_slice(&std::fs::read(PathBuf::from(path)).unwrap()).unwrap();
    for (index, fixture) in fixtures.into_iter().enumerate() {
        let bytes = std::fs::read(fixture.journal).unwrap();
        assert_eq!(sha256(&bytes), fixture.journal_sha256, "archive {index}");
        let gate = CommandGate::from_verified_journal(fixture.game_id, bytes.as_slice()).unwrap();
        let mut receipts: Vec<_> = gate
            .committed_receipts()
            .map(|(principal, command, fingerprint, receipt)| {
                (principal, command, fingerprint.to_string(), receipt)
            })
            .collect();
        receipts.sort_unstable_by_key(|(principal, command, _, _)| (*principal, *command));
        assert_eq!(receipts.len(), fixture.receipt_count, "archive {index}");
        assert_eq!(
            sha256(&serde_json::to_vec(&receipts).unwrap()),
            fixture.receipt_index_sha256,
            "archive {index}"
        );
    }
}

#[test]
fn corrupt_receipt_metadata_cannot_leave_a_partial_index() {
    let fingerprint = "0".repeat(64);
    let receipt = CommandReceipt {
        ok: true,
        code: "accepted".into(),
        summary: "fixture".into(),
        game_id: "game-1".into(),
        command_id: "fixture-1".into(),
        decision_id: Some("decision-1".into()),
        state_revision: 1,
        state_changed: true,
        event_ids: vec![1],
        replayed: false,
    };
    let encoder = |fingerprint: &str| {
        serde_json::json!({
            "principal": "pilot:A", "client_command_id": "fixture-1",
            "client_request_fingerprint": fingerprint, "client_receipt": &receipt,
        })
    };
    let row = encoder(&fingerprint);
    let valid = format!("{{}}\n{row}\n{row}\n");
    let gate = CommandGate::from_verified_journal("game-1".into(), valid.as_bytes()).unwrap();
    assert_eq!(gate.committed_receipts().count(), 1);
    let invalid = format!("{row}\n{}\n", encoder(&"1".repeat(64)));
    let Err(error) = CommandGate::from_verified_journal("game-1".into(), invalid.as_bytes()) else {
        panic!("conflicting commits must reject the restored index");
    };
    assert_eq!(error.line, 2);
    assert_eq!(error.failure, JournalReceiptFailure::InconsistentReceipt);
}

struct RecordingAuthority {
    calls: Vec<&'static str>,
    gate: CommandGate,
    journal: Vec<u8>,
    record: Option<GameRecordDirectory>,
}

impl Default for RecordingAuthority {
    fn default() -> Self {
        Self {
            calls: Vec::new(),
            gate: CommandGate::new("game-1".into()),
            journal: Vec::new(),
            record: None,
        }
    }
}

impl GameCommandAuthority for RecordingAuthority {
    type AuthenticatedRequest = bool;
    type Admission = String;

    fn admit(&mut self, game_id: &str, request: &bool) -> Result<String, HttpFailure> {
        self.calls.push("admission");
        if *request {
            Ok(game_id.to_owned())
        } else {
            Err(HttpFailure {
                status: 403,
                detail: "No game access".into(),
            })
        }
    }

    fn submit_durable(
        &mut self,
        admission: String,
        envelope: CommandEnvelope,
    ) -> Result<CommandReceipt, HttpFailure> {
        assert_eq!(admission, envelope.game_id);
        assert_eq!(
            envelope.choices.get(),
            r#"{"$serde_json::private::Number":"7"}"#
        );
        let view = CommandView {
            revision: 0,
            lifecycle: GameLifecycle::InProgress,
            player_in_game: Some(true),
            pending_decision_id: Some("decision-1"),
            capability: Some("fixture-token"),
            legal_action_ids: &["action-1"],
        };
        let fingerprint = match self.gate.admit("pilot:A", &envelope, &view) {
            CommandAdmission::Execute { fingerprint, .. } => fingerprint,
            CommandAdmission::Replay(receipt) => {
                self.calls.push("replay");
                return Ok(receipt);
            }
            CommandAdmission::Reject { receipt, .. } => return Ok(receipt),
        };
        self.calls.push("commit");
        let receipt = CommandReceipt {
            ok: true,
            code: "accepted".into(),
            summary: "Fixture committed".into(),
            game_id: envelope.game_id,
            command_id: envelope.command_id,
            decision_id: Some(envelope.decision_id),
            state_revision: 1,
            state_changed: true,
            event_ids: vec![1],
            replayed: false,
        };
        let mut command = serde_json::to_vec(&serde_json::json!({
            "principal": "pilot:A", "client_command_id": &receipt.command_id,
            "client_request_fingerprint": fingerprint.to_string(), "client_receipt": &receipt,
        }))
        .unwrap();
        command.push(b'\n');
        if let Some(record) = &mut self.record {
            let (manifest, checkpoint) =
                fixture_checkpoint(&receipt.game_id, receipt.state_revision);
            record
                .commit(RecordUpdate {
                    previous_state_hash: &fixture_state_hash(&receipt.game_id, 0),
                    manifest: &manifest,
                    checkpoint: &checkpoint,
                    journals: [
                        JournalUpdate::Append {
                            previous_bytes: self.journal.len() as u64,
                            suffix: &command,
                        },
                        JournalUpdate::Unchanged,
                        JournalUpdate::Unchanged,
                        JournalUpdate::Unchanged,
                    ],
                })
                .map_err(|_| HttpFailure {
                    status: 500,
                    detail: "Could not commit fixture".into(),
                })?;
        }
        self.journal.extend(command);
        self.gate
            .remember("pilot:A", fingerprint, receipt.clone())
            .unwrap();
        Ok(receipt)
    }
}

fn fixture_state_hash(game_id: &str, revision: u64) -> String {
    let canonical = serde_json::to_vec(&serde_json::json!({
        "capabilities": {}, "events": [], "game_id": game_id, "revision": revision,
    }))
    .unwrap();
    sha256(&canonical)
}

fn fixture_checkpoint(game_id: &str, revision: u64) -> (Vec<u8>, Vec<u8>) {
    let hash = fixture_state_hash(game_id, revision);
    let manifest =
        serde_json::json!({"game_id": game_id, "schema_version": 3, "final_state_hash": hash});
    let checkpoint = serde_json::json!({
        "schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": hash,
        "state": {"game_id": game_id, "revision": revision},
    });
    (
        serde_json::to_vec(&manifest).unwrap(),
        serde_json::to_vec(&checkpoint).unwrap(),
    )
}

#[test]
fn rust_command_handler_orders_admission_decode_and_durable_submission() {
    assert_eq!(GAME_COMMAND_PATH, "/api/v1/games/{game_id}/commands");
    let mut owner = RecordingAuthority::default();
    let denied = submit_command(&mut owner, "game-1", &false, b"malformed");
    assert!(matches!(denied, Err(HttpFailure { status: 403, .. })));
    let malformed = submit_command(&mut owner, "game-1", &true, b"malformed");
    assert!(matches!(malformed, Err(HttpFailure { status: 422, .. })));
    assert_eq!(owner.calls, ["admission", "admission"]);

    let body = br#"{"protocol_version":"3.0","game_id":"game-1","command_id":"request-7",
        "decision_id":"decision-1","action_id":"action-1","capability":"fixture-token",
        "expected_view_revision":0,"choices":{"$serde_json::private::Number":"7"}}"#;
    let Ok(response) = submit_command(&mut owner, "game-1", &true, body) else {
        panic!("the valid request must reach the Rust command owner");
    };
    assert_eq!(
        owner.calls,
        ["admission", "admission", "admission", "commit"]
    );
    let wire: Value = serde_json::to_value(response).unwrap();
    assert_eq!(wire["receipt"]["command_id"], "request-7");
    assert_eq!(wire["receipt"]["state_revision"], 1);
    assert!(wire["receipt"].get("capability").is_none());
}

#[test]
fn real_http_command_request_runs_through_the_rust_listener() {
    use std::io::{Read, Write};
    use std::net::TcpStream;
    use std::time::Duration;

    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let address = server.server_addr().to_ip().unwrap();
    let receiver = std::thread::spawn(move || {
        let root = tempfile::tempdir().unwrap();
        let game_id = "game-001";
        let directory = root.path().join(game_id);
        std::fs::create_dir(&directory).unwrap();
        let (manifest, checkpoint) = fixture_checkpoint(game_id, 0);
        std::fs::write(directory.join("manifest.json"), manifest).unwrap();
        std::fs::write(directory.join("checkpoint.json"), checkpoint).unwrap();
        let journal_path = directory.join("commands.jsonl");
        std::fs::write(&journal_path, b"").unwrap();
        let mut owner = RecordingAuthority {
            gate: CommandGate::new(game_id.into()),
            record: Some(GameRecordDirectory::open(root.path(), game_id).unwrap()),
            ..RecordingAuthority::default()
        };
        for replayed in [false, true] {
            if replayed {
                owner.record = Some(GameRecordDirectory::open(root.path(), game_id).unwrap());
                assert_eq!(
                    owner
                        .record
                        .as_ref()
                        .unwrap()
                        .read_verified_checkpoint()
                        .unwrap()
                        .revision(),
                    1
                );
                owner.gate = CommandGate::from_verified_journal(
                    game_id.into(),
                    std::io::BufReader::new(std::fs::File::open(&journal_path).unwrap()),
                )
                .unwrap();
            }
            let request = server
                .recv_timeout(Duration::from_secs(10))
                .unwrap()
                .unwrap();
            serve_command_request(request, &mut owner, |_| Ok(true)).unwrap();
        }
        assert_eq!(owner.calls, ["admission", "commit", "admission", "replay"]);
        assert_eq!(std::fs::read(&journal_path).unwrap(), owner.journal);
    });

    let body = r#"{"protocol_version":"3.0","game_id":"game-001","command_id":"request-7","decision_id":"decision-1","action_id":"action-1","capability":"fixture-token","expected_view_revision":0,"choices":{"$serde_json::private::Number":"7"}}"#;
    let path = GAME_COMMAND_PATH.replace("{game_id}", "game%2D001");
    for replayed in [false, true] {
        let mut client = TcpStream::connect(address).unwrap();
        client
            .set_read_timeout(Some(Duration::from_secs(10)))
            .unwrap();
        write!(client, "POST {path} HTTP/1.1\r\nHost: {address}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
               body.len()).unwrap();
        let mut response = String::new();
        client.read_to_string(&mut response).unwrap();
        let (headers, body) = response.split_once("\r\n\r\n").unwrap();
        assert!(headers.starts_with("HTTP/1.1 200 "));
        let value: Value = serde_json::from_str(body).unwrap();
        assert_eq!(value["receipt"]["command_id"], "request-7");
        assert_eq!(value["receipt"]["event_ids"], serde_json::json!([1]));
        assert_eq!(value["receipt"]["replayed"], replayed);
        assert!(value["receipt"].get("capability").is_none());
    }
    receiver.join().unwrap();
}

fn valid_envelope_json(overrides: &[(&str, serde_json::Value)]) -> Vec<u8> {
    let mut map = serde_json::Map::from_iter([
        ("protocol_version".into(), serde_json::json!("3.0")),
        ("game_id".into(), serde_json::json!("game-001")),
        ("command_id".into(), serde_json::json!("cmd-1")),
        ("decision_id".into(), serde_json::json!("decision-1")),
        ("action_id".into(), serde_json::json!("action-1")),
        ("capability".into(), serde_json::json!("cap-token-1")),
        ("expected_view_revision".into(), serde_json::json!(0)),
        ("choices".into(), serde_json::json!({"b": 1, "a": 2})),
    ]);
    for (k, v) in overrides {
        map.insert((*k).into(), v.clone());
    }
    serde_json::to_vec(&serde_json::Value::Object(map)).unwrap()
}

fn base_view<'a>(
    lifecycle: GameLifecycle<'a>,
    player_in_game: Option<bool>,
    actions: &'a [&'a str],
) -> CommandView<'a> {
    CommandView {
        revision: 0,
        lifecycle,
        player_in_game,
        pending_decision_id: Some("decision-1"),
        capability: Some("cap-token-1"),
        legal_action_ids: actions,
    }
}

#[test]
fn envelope_decode_rejects_malformed_unknown_missing_and_invalid_fields() {
    assert_eq!(
        CommandEnvelope::decode(b"{bad json").err(),
        Some(EnvelopeError::InvalidJson)
    );
    for non_obj in [b"[]".as_slice(), b"\"str\"", b"42", b"null"] {
        assert_eq!(
            CommandEnvelope::decode(non_obj).err(),
            Some(EnvelopeError::Object)
        );
    }

    let unknown = valid_envelope_json(&[("extra_field", serde_json::json!(1))]);
    assert!(matches!(
        CommandEnvelope::decode(&unknown),
        Err(EnvelopeError::UnknownFields(keys)) if keys == vec!["extra_field"]
    ));

    let missing = br#"{"protocol_version":"3.0","game_id":"game-001"}"#;
    assert!(matches!(
        CommandEnvelope::decode(missing),
        Err(EnvelopeError::MissingFields(keys)) if !keys.is_empty()
    ));

    for bad_choices in [
        serde_json::json!([]),
        serde_json::json!("x"),
        serde_json::json!(null),
    ] {
        let body = valid_envelope_json(&[("choices", bad_choices)]);
        assert_eq!(
            CommandEnvelope::decode(&body).err(),
            Some(EnvelopeError::Choices)
        );
    }

    for bad_rev in [
        serde_json::json!(1.5),
        serde_json::json!("0"),
        serde_json::json!(true),
        serde_json::json!(null),
    ] {
        let body = valid_envelope_json(&[("expected_view_revision", bad_rev)]);
        assert_eq!(
            CommandEnvelope::decode(&body).err(),
            Some(EnvelopeError::Revision)
        );
    }

    for field in [
        "protocol_version",
        "game_id",
        "decision_id",
        "action_id",
        "capability",
    ] {
        let body = valid_envelope_json(&[(field, serde_json::json!(""))]);
        assert_eq!(
            CommandEnvelope::decode(&body).err(),
            Some(EnvelopeError::NonemptyString(field))
        );
    }

    for bad_cmd_id in [
        serde_json::json!(""),
        serde_json::json!(0),
        serde_json::json!(0.0),
    ] {
        let body = valid_envelope_json(&[("command_id", bad_cmd_id)]);
        assert_eq!(
            CommandEnvelope::decode(&body).err(),
            Some(EnvelopeError::CommandId)
        );
    }

    // Legacy normalization: -0 revision becomes 0, true command_id becomes "True",
    // and fingerprints are independent of object key order.
    let neg_zero = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":true,"decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":-0,"choices":{"b":1,"a":2}}"#;
    let reordered = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"True","decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":0,"choices":{"a":2,"b":1}}"#;
    let left = CommandEnvelope::decode(neg_zero).unwrap();
    let right = CommandEnvelope::decode(reordered).unwrap();
    assert_eq!(left.command_id, "True");
    assert_eq!(left.expected_view_revision.as_u64(), Some(0));
    assert_eq!(
        left.request_fingerprint().unwrap(),
        right.request_fingerprint().unwrap()
    );

    assert!(RequestFingerprint::from_hex(&"0".repeat(63)).is_none());
    assert!(RequestFingerprint::from_hex(&"A".repeat(64)).is_none());
    assert!(RequestFingerprint::from_hex(&"z".repeat(64)).is_none());
    assert!(RequestFingerprint::from_hex(&"a".repeat(64)).is_some());
}

#[test]
fn command_gate_enforces_lifecycle_eliminated_seat_idempotency_and_capability() {
    let mut gate = CommandGate::new("game-001".into());
    let envelope = CommandEnvelope::decode(&valid_envelope_json(&[])).unwrap();
    let actions = ["action-0", "action-1"];
    let active_view = base_view(GameLifecycle::InProgress, Some(true), &actions);

    let fp = match gate.admit("pilot:A", &envelope, &active_view) {
        CommandAdmission::Execute {
            fingerprint,
            action_position,
        } => {
            assert_eq!(action_position, 1);
            fingerprint
        }
        _ => panic!("valid command must execute"),
    };

    // Wrong protocol and wrong game are rejected before idempotency lookup.
    let wrong_proto = CommandEnvelope::decode(&valid_envelope_json(&[(
        "protocol_version",
        serde_json::json!("2.0"),
    )]))
    .unwrap();
    assert!(matches!(
        gate.admit("pilot:A", &wrong_proto, &active_view),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "unsupported_protocol"
    ));

    let wrong_game = CommandEnvelope::decode(&valid_envelope_json(&[(
        "game_id",
        serde_json::json!("game-999"),
    )]))
    .unwrap();
    assert!(matches!(
        gate.admit("pilot:A", &wrong_game, &active_view),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "wrong_game"
    ));

    // Lifecycle gates.
    for (lifecycle, expected_code) in [
        (
            GameLifecycle::Paused {
                administrative_stop: true,
            },
            "game_paused",
        ),
        (
            GameLifecycle::Paused {
                administrative_stop: false,
            },
            "game_paused",
        ),
        (GameLifecycle::Inactive("completed"), "game_not_active"),
    ] {
        let view = base_view(lifecycle, Some(true), &actions);
        assert!(matches!(
            gate.admit("pilot:A", &envelope, &view),
            CommandAdmission::Reject { receipt, .. } if receipt.code == expected_code
        ));
    }

    let created_view = base_view(GameLifecycle::Created, Some(true), &actions);
    assert!(matches!(
        gate.admit("pilot:A", &envelope, &created_view),
        CommandAdmission::Execute { .. }
    ));

    // Eliminated/conceded pilot seat cannot execute new commands.
    let eliminated_view = base_view(GameLifecycle::InProgress, Some(false), &actions);
    assert!(matches!(
        gate.admit("pilot:A", &envelope, &eliminated_view),
        CommandAdmission::Reject { receipt, .. }
            if receipt.code == "player_not_active"
                && receipt.summary.contains("after leaving it")
    ));

    // Stale decision, stale view revision, wrong/empty capability, unknown action.
    let stale_decision = CommandView {
        pending_decision_id: Some("decision-2"),
        ..base_view(GameLifecycle::InProgress, Some(true), &actions)
    };
    assert!(matches!(
        gate.admit("pilot:A", &envelope, &stale_decision),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "stale_decision"
    ));
    let stale_rev = CommandView {
        revision: 9,
        ..base_view(GameLifecycle::InProgress, Some(true), &actions)
    };
    assert!(matches!(
        gate.admit("pilot:A", &envelope, &stale_rev),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "stale_view"
    ));
    for cap in [None, Some(""), Some("wrong-cap")] {
        let bad_cap = CommandView {
            capability: cap,
            ..base_view(GameLifecycle::InProgress, Some(true), &actions)
        };
        assert!(matches!(
            gate.admit("pilot:A", &envelope, &bad_cap),
            CommandAdmission::Reject { receipt, .. } if receipt.code == "unauthorized_capability"
        ));
    }
    let bad_action = base_view(GameLifecycle::InProgress, Some(true), &["other-action"]);
    assert!(matches!(
        gate.admit("pilot:A", &envelope, &bad_action),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "stale_action"
    ));

    // Commit receipt, check conflict guards, replay even after seat elimination,
    // and reject reusing command_id for a different request.
    let receipt = CommandReceipt {
        ok: true,
        code: "accepted".into(),
        summary: "Committed".into(),
        game_id: "game-001".into(),
        command_id: "cmd-1".into(),
        decision_id: Some("decision-1".into()),
        state_revision: 1,
        state_changed: true,
        event_ids: vec![10],
        replayed: false,
    };
    gate.remember("pilot:A", fp, receipt.clone()).unwrap();
    assert!(gate.remember("pilot:A", fp, receipt.clone()).is_ok());

    let mut replayed_receipt = receipt.clone();
    replayed_receipt.replayed = true;
    assert!(gate.remember("pilot:A", fp, replayed_receipt).is_err());

    let mut wrong_game_receipt = receipt.clone();
    wrong_game_receipt.game_id = "other".into();
    assert!(gate.remember("pilot:A", fp, wrong_game_receipt).is_err());

    let other_fp = RequestFingerprint::from_hex(&"f".repeat(64)).unwrap();
    assert!(gate.remember("pilot:A", other_fp, receipt).is_err());

    assert!(matches!(
        gate.admit("pilot:A", &envelope, &eliminated_view),
        CommandAdmission::Replay(r) if r.replayed && r.event_ids == vec![10]
    ));

    let different_action = CommandEnvelope::decode(&valid_envelope_json(&[(
        "action_id",
        serde_json::json!("action-0"),
    )]))
    .unwrap();
    assert!(matches!(
        gate.admit("pilot:A", &different_action, &active_view),
        CommandAdmission::Reject { receipt, .. } if receipt.code == "idempotency_conflict"
    ));
}

#[test]
fn journal_receipt_recovery_rejects_every_corrupt_row_class_fail_closed() {
    let valid_fp = "a".repeat(64);
    let make_receipt = |game_id: &str, command_id: &str, replayed: bool| {
        CommandReceipt {
            ok: true,
            code: "accepted".into(),
            summary: "ok".into(),
            game_id: game_id.into(),
            command_id: command_id.into(),
            decision_id: Some("d1".into()),
            state_revision: 1,
            state_changed: true,
            event_ids: vec![1],
            replayed,
        }
    };
    let make_row = |command_id: &str, fp: &str, receipt: serde_json::Value| {
        serde_json::json!({
            "principal": "pilot:A",
            "client_command_id": command_id,
            "client_request_fingerprint": fp,
            "client_receipt": receipt,
        })
        .to_string()
    };

    // Older rows lacking metadata are skipped cleanly; valid subsequent rows load.
    let valid_row = make_row(
        "cmd-1",
        &valid_fp,
        serde_json::to_value(make_receipt("game-001", "cmd-1", false)).unwrap(),
    );
    let journal = format!("{{\"action\":\"legacy-pass\"}}\n\n{valid_row}\n");
    let gate = CommandGate::from_verified_journal("game-001".into(), journal.as_bytes()).unwrap();
    assert_eq!(gate.committed_receipts().count(), 1);

    let cases = [
        (b"[]\n".to_vec(), JournalReceiptFailure::InvalidCommand),
        (b"{bad\n".to_vec(), JournalReceiptFailure::InvalidCommand),
        (
            format!(
                "{}\n",
                make_row(
                    "cmd-1",
                    &"Z".repeat(64),
                    serde_json::to_value(make_receipt("game-001", "cmd-1", false)).unwrap(),
                )
            )
            .into_bytes(),
            JournalReceiptFailure::InvalidFingerprint,
        ),
        (
            format!(
                "{}\n",
                make_row("cmd-1", &valid_fp, serde_json::json!({"ok": true}))
            )
            .into_bytes(),
            JournalReceiptFailure::InvalidReceipt,
        ),
        (
            format!(
                "{}\n",
                make_row(
                    "cmd-1",
                    &valid_fp,
                    serde_json::to_value(make_receipt("game-001", "cmd-2", false)).unwrap(),
                )
            )
            .into_bytes(),
            JournalReceiptFailure::InconsistentReceipt,
        ),
        (
            format!(
                "{}\n",
                make_row(
                    "cmd-1",
                    &valid_fp,
                    serde_json::to_value(make_receipt("other-game", "cmd-1", false)).unwrap(),
                )
            )
            .into_bytes(),
            JournalReceiptFailure::InconsistentReceipt,
        ),
        (
            format!(
                "{}\n",
                make_row(
                    "cmd-1",
                    &valid_fp,
                    serde_json::to_value(make_receipt("game-001", "cmd-1", true)).unwrap(),
                )
            )
            .into_bytes(),
            JournalReceiptFailure::InconsistentReceipt,
        ),
    ];
    for (bytes, expected_failure) in cases {
        let error = CommandGate::from_verified_journal("game-001".into(), bytes.as_slice())
            .err()
            .expect("corrupt journal row must fail closed");
        assert_eq!(error.line, 1);
        assert_eq!(error.failure, expected_failure);
    }
}

#[test]
fn atomic_command_save_and_reopen_preserves_idempotency_receipt_and_checkpoint_hash() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "game-001";
    let dir = root.path().join(game_id);
    std::fs::create_dir(&dir).unwrap();
    let (manifest, checkpoint) = fixture_checkpoint(game_id, 0);
    std::fs::write(dir.join("manifest.json"), manifest).unwrap();
    std::fs::write(dir.join("checkpoint.json"), checkpoint).unwrap();
    let journal_path = dir.join("commands.jsonl");
    std::fs::write(&journal_path, b"").unwrap();

    let mut owner = RecordingAuthority {
        gate: CommandGate::new(game_id.into()),
        record: Some(GameRecordDirectory::open(root.path(), game_id).unwrap()),
        ..RecordingAuthority::default()
    };
    let body = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"request-7","decision_id":"decision-1","action_id":"action-1","capability":"fixture-token","expected_view_revision":0,"choices":{"$serde_json::private::Number":"7"}}"#;
    let first = submit_command(&mut owner, game_id, &true, body)
        .unwrap_or_else(|_| panic!("first commit must succeed"));
    assert!(!first.receipt.replayed);
    assert_eq!(first.receipt.state_revision, 1);
    let committed_hash = owner
        .record
        .as_ref()
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
        .state_hash()
        .to_owned();
    assert_eq!(committed_hash, fixture_state_hash(game_id, 1));
    drop(owner);

    let reopened_record = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let reopened_cp = reopened_record.read_verified_checkpoint().unwrap();
    assert_eq!(reopened_cp.state_hash(), committed_hash);
    assert_eq!(reopened_cp.revision(), 1);
    let reopened_gate = CommandGate::from_verified_journal(
        game_id.into(),
        std::io::BufReader::new(std::fs::File::open(&journal_path).unwrap()),
    )
    .unwrap();
    let mut reopened_owner = RecordingAuthority {
        gate: reopened_gate,
        record: Some(reopened_record),
        ..RecordingAuthority::default()
    };
    let replayed = submit_command(&mut reopened_owner, game_id, &true, body)
        .unwrap_or_else(|_| panic!("replayed commit must succeed"));
    assert!(replayed.receipt.replayed);
    assert_eq!(replayed.receipt.command_id, first.receipt.command_id);
    assert_eq!(replayed.receipt.event_ids, first.receipt.event_ids);
    assert_eq!(replayed.receipt.state_revision, first.receipt.state_revision);
    assert_eq!(reopened_owner.calls, ["admission", "replay"]);
}

#[test]
fn command_contract_action_shapes_and_delegated_concede_bounds() {
    use null_priority_game_api::{
        DecisionError, PriorityControl, PriorityDecisions, PriorityIssue,
    };
    use serde_json::{json, value::to_raw_value};

    // Nested choices preserve array order, normalize -0, handle >2^53 integers,
    // and produce key-order-invariant request fingerprints.
    let nested_a = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-1","decision_id":"decision-1","action_id":"action-1","capability":"cap-a","expected_view_revision":0,"choices":{"nested":{"y":true,"x":null},"list":[1,-0,false,9007199254740993],"a":"hi"}}"#;
    let nested_b = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-1","decision_id":"decision-1","action_id":"action-1","capability":"cap-b","expected_view_revision":-0,"choices":{"a":"hi","list":[1,0,false,9007199254740993],"nested":{"x":null,"y":true}}}"#;
    let env_a = CommandEnvelope::decode(nested_a).unwrap();
    let env_b = CommandEnvelope::decode(nested_b).unwrap();
    assert_eq!(
        env_a.request_fingerprint().unwrap(),
        env_b.request_fingerprint().unwrap()
    );

    // Non-finite numbers decode as RawValue but reject before idempotency lookup.
    let non_finite = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-nf","decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":0,"choices":{"x":1e999}}"#;
    let nf_env = CommandEnvelope::decode(non_finite).unwrap();
    assert!(nf_env.request_fingerprint().is_err());
    let gate = CommandGate::new("game-001".into());
    let actions = ["action-1"];
    assert!(matches!(
        gate.admit(
            "pilot:A",
            &nf_env,
            &base_view(GameLifecycle::InProgress, Some(true), &actions)
        ),
        CommandAdmission::Reject { receipt, fingerprint: None }
            if receipt.code == "invalid_envelope" && !receipt.ok && !receipt.state_changed
    ));

    // command_id length and format bounds (128 accepted, 129/control/leading-_ rejected)
    // plus legacy normalization for true, positive ints, and floats.
    let max_id = "a".repeat(128);
    assert_eq!(
        CommandEnvelope::decode(&valid_envelope_json(&[("command_id", json!(max_id))]))
            .unwrap()
            .command_id,
        max_id
    );
    for bad_id in [
        json!("a".repeat(129)),
        json!("_leading"),
        json!("bad\n"),
        json!("cafe\u{00e9}"),
        json!(-0),
    ] {
        assert_eq!(
            CommandEnvelope::decode(&valid_envelope_json(&[("command_id", bad_id)])).err(),
            Some(EnvelopeError::CommandId)
        );
    }
    let float_id = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":1.5,"decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":0,"choices":{}}"#;
    assert_eq!(CommandEnvelope::decode(float_id).unwrap().command_id, "1.5");
    let int_id = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":42,"decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":0,"choices":{}}"#;
    assert_eq!(CommandEnvelope::decode(int_id).unwrap().command_id, "42");

    // expected_view_revision bounds: u64::MAX matches exact revision; -1 and u64::MAX+1 reject as stale_view.
    let max_rev_bytes = format!(
        r#"{{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-max","decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":{},"choices":{{}}}}"#,
        u64::MAX
    );
    let max_rev_env = CommandEnvelope::decode(max_rev_bytes.as_bytes()).unwrap();
    let max_view = CommandView {
        revision: u64::MAX,
        ..base_view(GameLifecycle::InProgress, Some(true), &actions)
    };
    assert!(matches!(
        gate.admit("pilot:A", &max_rev_env, &max_view),
        CommandAdmission::Execute { action_position: 0, .. }
    ));
    for out_of_range in ["-1", "18446744073709551616"] {
        let body = format!(
            r#"{{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-oor","decision_id":"decision-1","action_id":"action-1","capability":"cap-token-1","expected_view_revision":{out_of_range},"choices":{{}}}}"#
        );
        let env = CommandEnvelope::decode(body.as_bytes()).unwrap();
        assert!(matches!(
            gate.admit(
                "pilot:A",
                &env,
                &base_view(GameLifecycle::InProgress, Some(true), &actions)
            ),
            CommandAdmission::Reject { receipt, .. } if receipt.code == "stale_view"
        ));
    }

    // Delegated priority decision isolates concede/concede_self to the seat owner
    // and rejects malformed catalogs, double-issues, and forged payloads.
    let delegated = PriorityControl {
        actor_in_game: true,
        controller: Some("B"),
    };
    let mut decisions = PriorityDecisions::new(0);
    let dup_payload = to_raw_value(&json!({
        "legal": {"actions": [{"id": "dup", "action": "pass"}, {"id": "dup", "action": "pass"}]}
    }))
    .unwrap();
    assert_eq!(
        decisions
            .issue(PriorityIssue {
                actor: "A",
                revision: 1,
                allowed_actions: vec!["pass".into()],
                payload: dup_payload,
                control: delegated,
            })
            .err(),
        Some(DecisionError::InvalidCatalog)
    );
    let payload = to_raw_value(&json!({
        "legal": {"actions": [
            {"id": "pass", "action": "pass"},
            {"id": "concede", "action": "concede"},
            {"id": "concede_self", "action": "concede_self"}
        ]}
    }))
    .unwrap();
    assert_eq!(
        decisions
            .issue(PriorityIssue {
                actor: "A",
                revision: 1,
                allowed_actions: vec!["".into()],
                payload: payload.clone(),
                control: delegated,
            })
            .err(),
        Some(DecisionError::InvalidCatalog)
    );
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 1,
            allowed_actions: vec!["pass".into(), "concede".into(), "concede_self".into()],
            payload: payload.clone(),
            control: delegated,
        })
        .unwrap();
    assert_eq!(
        decisions
            .issue(PriorityIssue {
                actor: "B",
                revision: 1,
                allowed_actions: vec!["pass".into()],
                payload,
                control: PriorityControl {
                    actor_in_game: true,
                    controller: None,
                },
            })
            .err(),
        Some(DecisionError::PendingDecision)
    );

    let ctrl_grant = decisions.grant_for("pilot:B", delegated).unwrap();
    assert_eq!(ctrl_grant.legal_action_ids, ["pass"]);
    let ctrl_token = ctrl_grant.token.to_owned();
    let owner_grant = decisions.grant_for("pilot:A", delegated).unwrap();
    assert_eq!(owner_grant.legal_action_ids, ["concede", "concede_self"]);
    let owner_token = owner_grant.token.to_owned();
    let empty_obj = to_raw_value(&json!({})).unwrap();
    let non_obj = to_raw_value(&json!([])).unwrap();
    let mismatched = to_raw_value(&json!({"action": "concede"})).unwrap();

    for forbidden in ["concede", "concede_self"] {
        assert_eq!(
            decisions
                .respond_and_close("pilot:B", &ctrl_token, forbidden, &empty_obj, delegated)
                .err(),
            Some(DecisionError::Unauthorized)
        );
    }
    assert_eq!(
        decisions
            .respond_and_close("pilot:A", &owner_token, "pass", &empty_obj, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        decisions
            .respond_and_close("spectator", &ctrl_token, "pass", &empty_obj, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        decisions
            .respond_and_close("pilot:B", "", "pass", &empty_obj, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        decisions
            .respond_and_close("pilot:B", &ctrl_token, "pass", &non_obj, delegated)
            .err(),
        Some(DecisionError::InvalidResponse)
    );
    assert_eq!(
        decisions
            .respond_and_close("pilot:B", &ctrl_token, "pass", &mismatched, delegated)
            .err(),
        Some(DecisionError::InvalidResponse)
    );
    assert!(
        decisions
            .respond_and_close("pilot:B", &ctrl_token, "pass", &empty_obj, delegated)
            .is_ok()
    );
    assert_eq!(
        decisions
            .respond_and_close("pilot:B", &ctrl_token, "pass", &empty_obj, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
}

#[test]
fn priority_submission_selection_bounds_and_typed_error_codes() {
    use null_priority_game_api::{
        DecisionError, PreparedPriorityPass, PriorityControl, PriorityDecisions, PriorityIssue,
        PrioritySubmissionError,
    };
    use serde_json::{json, value::to_raw_value};

    const GAME: &str = "contract-bounds-001";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    let make_cp = |in_game: bool, eliminated: Vec<&str>, decisions: &PriorityDecisions| {
        let temp = tempfile::tempdir().unwrap();
        let dir = temp.path().join(GAME);
        std::fs::create_dir(&dir).unwrap();
        let state = json!({
            "game_id": GAME,
            "revision": 3,
            "event_sequence": 10,
            "turn_sequence": 2,
            "priority_epoch": 1,
            "active_player": "A",
            "phase": "precombat_main",
            "step": "main",
            "phase_index": 3,
            "priority_player": "A",
            "priority_passes": [],
            "turn_order": ["A", "B", "C", "D"],
            "eliminated_players": eliminated,
            "players": {
                "A": {"in_game": in_game},
                "B": {"in_game": true},
                "C": {"in_game": true},
                "D": {"in_game": true},
            },
            "stack": [],
            "events": [],
            "capabilities": {},
            "pending_decision": decisions.pending(),
            "ref_counters": {"decision": decisions.counter()},
            "action_opportunities": [],
        });
        let hash = sha256(&serde_json::to_vec(&state).unwrap());
        let manifest = json!({"schema_version": 3, "game_id": GAME, "final_state_hash": hash});
        let checkpoint = json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": hash, "state": state
        });
        std::fs::write(
            dir.join("manifest.json"),
            serde_json::to_vec(&manifest).unwrap(),
        )
        .unwrap();
        std::fs::write(
            dir.join("checkpoint.json"),
            serde_json::to_vec(&checkpoint).unwrap(),
        )
        .unwrap();
        let cp = GameRecordDirectory::open(temp.path(), GAME)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap();
        (temp, cp)
    };

    let mut decisions = PriorityDecisions::new(5);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 3,
            allowed_actions: vec!["pass".into(), "concede".into(), "activate".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [
                    {"id": "pass", "action": "pass"},
                    {"id": "concede", "action": "concede"},
                    {"id": "act-1", "action": "activate", "mana_ability": false},
                    {"id": "mana-1", "action": "activate", "mana_ability": true}
                ]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: LIVE,
        })
        .unwrap();
    let token = decisions
        .grant_for("pilot:A", LIVE)
        .unwrap()
        .token
        .to_owned();
    let (_tmp_live, cp_live) = make_cp(true, vec![], &decisions);

    let decode = |action: &str, rev: u64, dec: &str, tok: &str, choices: Value| {
        CommandEnvelope::decode(
            &serde_json::to_vec(&json!({
                "protocol_version": "3.0",
                "game_id": GAME,
                "command_id": "cmd-bounds-1",
                "decision_id": dec,
                "action_id": action,
                "capability": tok,
                "expected_view_revision": rev,
                "choices": choices,
            }))
            .unwrap(),
        )
        .unwrap()
    };

    // Valid activation stop and all accepted no-op yield shapes.
    assert!(
        PreparedPriorityPass::prepare(
            &cp_live,
            &decisions,
            "pilot:A",
            &decode(
                "pass",
                3,
                "D6",
                &token,
                json!({"pass_turn_sequence": 2, "ignored_activation_ids": ["act-1"]})
            ),
            LIVE,
        )
        .is_ok()
    );
    for noop_yield in [
        json!(""),
        json!("none"),
        json!(null),
        json!(false),
        json!(0),
        json!([]),
        json!({}),
    ] {
        assert!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode("pass", 3, "D6", &token, json!({"yield": noop_yield})),
                LIVE,
            )
            .is_ok()
        );
    }

    // Typed rejection codes for action shape, selection bounds, and yield modes.
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp_live,
            &decisions,
            "pilot:A",
            &decode("concede", 3, "D6", &token, json!({})),
            LIVE,
        ),
        Err(PrioritySubmissionError::UnsupportedAction)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp_live,
            &decisions,
            "pilot:A",
            &decode("pass", 3, "D6", &token, json!({"unexpected": 1})),
            LIVE,
        ),
        Err(PrioritySubmissionError::InvalidChoices(keys)) if keys == ["unexpected"]
    ));
    for stale_choices in [
        json!({"ignored_activation_ids": ["act-1"]}),
        json!({"pass_turn_sequence": 99}),
    ] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode("pass", 3, "D6", &token, stale_choices),
                LIVE,
            ),
            Err(PrioritySubmissionError::StaleTurn)
        ));
    }
    for bad_stops in [
        json!(["act-1", "act-1"]),
        json!([123]),
        json!("act-1"),
    ] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode(
                    "pass",
                    3,
                    "D6",
                    &token,
                    json!({"pass_turn_sequence": 2, "ignored_activation_ids": bad_stops})
                ),
                LIVE,
            ),
            Err(PrioritySubmissionError::InvalidActivationStops)
        ));
    }
    // Mana ability IDs are excluded from activation stops.
    for non_stop in ["mana-1", "unknown-stop"] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode(
                    "pass",
                    3,
                    "D6",
                    &token,
                    json!({"pass_turn_sequence": 2, "ignored_activation_ids": [non_stop]})
                ),
                LIVE,
            ),
            Err(PrioritySubmissionError::StaleActivationStop)
        ));
    }
    for continuation in [
        "until_public_change",
        "until_my_turn",
        "auto_if_no_response",
    ] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode("pass", 3, "D6", &token, json!({"yield": continuation})),
                LIVE,
            ),
            Err(PrioritySubmissionError::YieldContinuation)
        ));
    }
    for invalid_yield in [json!("bogus"), json!(true), json!(1), json!(["none"])] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                "pilot:A",
                &decode("pass", 3, "D6", &token, json!({"yield": invalid_yield})),
                LIVE,
            ),
            Err(PrioritySubmissionError::InvalidYield)
        ));
    }
    for (principal, rev, dec, tok) in [
        ("pilot:B", 3, "D6", token.as_str()),
        ("pilot:A", 2, "D6", token.as_str()),
        ("pilot:A", 3, "D9", token.as_str()),
        ("pilot:A", 3, "D6", "c_wrong"),
    ] {
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &cp_live,
                &decisions,
                principal,
                &decode("pass", rev, dec, tok, json!({})),
                LIVE,
            ),
            Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
        ));
    }

    // Eliminated actor via in_game=false or eliminated_players rejects with Unauthorized.
    let (_tmp_out, cp_out) = make_cp(false, vec![], &decisions);
    let (_tmp_elim, cp_elim) = make_cp(true, vec!["A"], &decisions);
    let valid_pass = decode("pass", 3, "D6", &token, json!({}));
    for cp in [&cp_out, &cp_elim] {
        assert!(matches!(
            PreparedPriorityPass::prepare(cp, &decisions, "pilot:A", &valid_pass, LIVE),
            Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
        ));
    }
}

#[test]
fn browser_view_privacy_invariants_and_eliminated_seat_downgrade() {
    use null_priority_game_api::{
        NativePriorityGame, NativePriorityRules, PreparedPriorityPass, PriorityControl,
        PriorityDecisions, PriorityIssue, PriorityReadCursor, PriorityWindowRead,
        ResidentBrowserView, VerifiedCheckpoint,
    };
    use serde_json::{json, value::to_raw_value};

    const GAME: &str = "contract-privacy-001";
    const FINGERPRINT: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    struct NoAdvanceRules;
    impl NativePriorityRules for NoAdvanceRules {
        fn semantics_fingerprint(&self) -> &str {
            FINGERPRINT
        }
        fn read_window(
            &mut self,
            _checkpoint: &VerifiedCheckpoint,
            _submitted: &PreparedPriorityPass,
            _cursor: PriorityReadCursor<'_>,
        ) -> std::io::Result<PriorityWindowRead> {
            Err(std::io::Error::new(
                std::io::ErrorKind::Unsupported,
                "no handoff in privacy contract test",
            ))
        }
    }

    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME);
    std::fs::create_dir(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: PriorityControl {
                actor_in_game: true,
                controller: None,
            },
        })
        .unwrap();
    let state = json!({
        "game_id": GAME, "revision": 0, "event_sequence": 3, "turn_sequence": 1,
        "active_player": "A", "phase": "precombat_main", "step": "main", "phase_index": 3,
        "priority_epoch": 1, "priority_player": "A", "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true}, "B": {"in_game": true},
            "C": {"in_game": true}, "D": {"in_game": false}
        },
        "cards": {}, "stack": [], "combat": {}, "events": [], "capabilities": {},
        "pending_decision": decisions.pending(),
        "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    let hash = sha256(&serde_json::to_vec(&state).unwrap());
    std::fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": GAME, "final_state_hash": hash,
            "status": "created", "semantics_fingerprint": FINGERPRINT
        }))
        .unwrap(),
    )
    .unwrap();
    std::fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": hash, "state": state
        }))
        .unwrap(),
    )
    .unwrap();
    let events_jsonl = format!(
        "{}\n{}\n{}\n",
        json!({"id": 1, "revision": 0, "actor": "A", "code": "card.draw.private", "summary": "Secret draw", "visibility": [], "importance": 1, "changed_objects": []}),
        json!({"id": 2, "revision": 0, "actor": "A", "code": "decision.response", "summary": "pilot:A submitted pass for priority.", "visibility": ["A"], "importance": 0, "changed_objects": []}),
        json!({"id": 3, "revision": 0, "actor": "A", "code": "priority.pass", "summary": "A passed priority.", "visibility": ["A", "B", "C", "D", "spectator"], "importance": 1, "changed_objects": []}),
    );
    std::fs::write(dir.join("events.jsonl"), events_jsonl).unwrap();

    let game = NativePriorityGame::open(temp.path(), GAME, NoAdvanceRules).unwrap();
    assert!(game.priority_grant("pilot:A").is_some());
    for principal in ["pilot:B", "pilot:C", "pilot:D", "spectator"] {
        assert!(game.priority_grant(principal).is_none());
    }

    let mut view = ResidentBrowserView::default();
    let view_a = view.observe(&game, Some("A"), "seat-a", true).unwrap();
    assert_eq!(view_a["packet"]["principal"], "pilot:A");
    assert!(view_a["packet"]["state"]["players"]["A"].get("hand").is_some());
    for other in ["B", "C", "D"] {
        assert!(view_a["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_a["packet"]["decision"]["actor"], "A");
    assert!(view_a["packet"]["decision"]["cap"].as_str().is_some());
    assert_eq!(view_a["lifecycle"]["pending_principals"], json!(["pilot:A"]));
    let events_a = view_a["packet"]["events"].as_array().unwrap();
    assert_eq!(events_a.len(), 2);
    assert_eq!(events_a[0]["id"], 2);
    assert!(events_a[0].get("pub").is_none());
    assert_eq!(events_a[1]["id"], 3);
    assert_eq!(events_a[1]["pub"], true);

    let view_b = view.observe(&game, Some("B"), "seat-b", true).unwrap();
    assert_eq!(view_b["packet"]["principal"], "pilot:B");
    assert!(view_b["packet"]["state"]["players"]["B"].get("hand").is_some());
    for other in ["A", "C", "D"] {
        assert!(view_b["packet"]["state"]["players"][other].get("hand").is_none());
    }
    assert_eq!(view_b["packet"]["decision"], Value::Null);
    let events_b = view_b["packet"]["events"].as_array().unwrap();
    assert_eq!(events_b.len(), 1);
    assert_eq!(events_b[0]["id"], 3);

    // Eliminated seat D is downgraded to spectator: loses principal, own hand, decision, and private events.
    let view_d = view.observe(&game, Some("D"), "seat-d", true).unwrap();
    let view_spec = view.observe(&game, None, "spectator", true).unwrap();
    for observer in [&view_d, &view_spec] {
        assert_eq!(observer["packet"]["principal"], "spectator");
        assert_eq!(observer["packet"]["decision"], Value::Null);
        assert_eq!(observer["packet"]["state"]["players"]["D"]["in"], 0);
        for seat in ["A", "B", "C", "D"] {
            assert!(observer["packet"]["state"]["players"][seat].get("hand").is_none());
        }
        let events = observer["packet"]["events"].as_array().unwrap();
        assert_eq!(events.len(), 1);
        assert_eq!(events[0]["id"], 3);
        assert_eq!(events[0]["pub"], true);
    }

    // Subsequent identical observation emits a delta packet with an empty patch.
    let delta_a = view.observe(&game, Some("A"), "seat-a", false).unwrap();
    assert_eq!(delta_a["packet"]["mode"], "delta");
    assert_eq!(delta_a["packet"]["patch"], json!([]));
    assert!(delta_a["packet"].get("events").is_none());
}

#[test]
fn typed_error_codes_and_privacy_persist_across_cold_save_and_reopen() {
    use null_priority_game_api::ReceiptConflict;

    let root = tempfile::tempdir().unwrap();
    let game_id = "game-001";
    let dir = root.path().join(game_id);
    std::fs::create_dir(&dir).unwrap();
    let (manifest, checkpoint) = fixture_checkpoint(game_id, 0);
    std::fs::write(dir.join("manifest.json"), manifest).unwrap();
    std::fs::write(dir.join("checkpoint.json"), checkpoint).unwrap();
    let journal_path = dir.join("commands.jsonl");
    std::fs::write(&journal_path, b"").unwrap();

    let mut owner = RecordingAuthority {
        gate: CommandGate::new(game_id.into()),
        record: Some(GameRecordDirectory::open(root.path(), game_id).unwrap()),
        ..RecordingAuthority::default()
    };
    let body = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-cold-1","decision_id":"decision-1","action_id":"action-1","capability":"fixture-token","expected_view_revision":0,"choices":{"$serde_json::private::Number":"7"}}"#;
    let first = submit_command(&mut owner, game_id, &true, body)
        .unwrap_or_else(|_| panic!("initial durable commit must succeed"));
    assert!(!first.receipt.replayed);
    assert_eq!(first.receipt.code, "accepted");
    let committed_wire: Value = serde_json::to_value(&first).unwrap();
    assert!(committed_wire["receipt"].get("capability").is_none());
    let committed_hash = owner
        .record
        .as_ref()
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
        .state_hash()
        .to_owned();
    assert_eq!(committed_hash, fixture_state_hash(game_id, 1));
    drop(owner);

    // Cold reopen from disk preserves checkpoint hash, replay, principal isolation,
    // idempotency conflict, and every typed rejection code.
    let reopened_record = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let reopened_cp = reopened_record.read_verified_checkpoint().unwrap();
    assert_eq!(reopened_cp.state_hash(), committed_hash);
    assert_eq!(reopened_cp.revision(), 1);
    let mut gate = CommandGate::from_verified_journal(
        game_id.into(),
        std::io::BufReader::new(std::fs::File::open(&journal_path).unwrap()),
    )
    .unwrap();
    let decoded = CommandEnvelope::decode(body).unwrap();
    let actions = ["action-1"];
    let active_view = CommandView {
        revision: 0,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some("decision-1"),
        capability: Some("fixture-token"),
        legal_action_ids: &actions,
    };

    // Replay succeeds even after seat elimination and game completion, without leaking capability.
    let closed_eliminated = CommandView {
        revision: 1,
        lifecycle: GameLifecycle::Inactive("completed"),
        player_in_game: Some(false),
        pending_decision_id: None,
        capability: None,
        legal_action_ids: &[],
    };
    match gate.admit("pilot:A", &decoded, &closed_eliminated) {
        CommandAdmission::Replay(receipt) => {
            assert!(receipt.replayed);
            assert_eq!(receipt.code, "accepted");
            assert_eq!(receipt.state_revision, 1);
            assert_eq!(receipt.event_ids, vec![1]);
            assert!(
                serde_json::to_value(&receipt)
                    .unwrap()
                    .get("capability")
                    .is_none()
            );
        }
        _ => panic!("reopened gate must replay committed command"),
    }

    // Principal isolation: pilot:B does not receive pilot:A's receipt.
    assert!(matches!(
        gate.admit("pilot:B", &decoded, &active_view),
        CommandAdmission::Execute { action_position: 0, .. }
    ));

    // Reusing command_id with mutated payload conflicts after reopen.
    let mutated = br#"{"protocol_version":"3.0","game_id":"game-001","command_id":"cmd-cold-1","decision_id":"decision-1","action_id":"action-1","capability":"fixture-token","expected_view_revision":0,"choices":{"$serde_json::private::Number":"8"}}"#;
    let mutated_env = CommandEnvelope::decode(mutated).unwrap();
    assert!(matches!(
        gate.admit("pilot:A", &mutated_env, &active_view),
        CommandAdmission::Reject { receipt, fingerprint: None }
            if receipt.code == "idempotency_conflict" && !receipt.ok && !receipt.state_changed
    ));

    // Typed remember conflicts on the reopened gate.
    let bad_fp = RequestFingerprint::from_hex(&"e".repeat(64)).unwrap();
    let mut bad_receipt = first.receipt.clone();
    bad_receipt.replayed = true;
    assert_eq!(
        gate.remember("pilot:A", bad_fp, bad_receipt),
        Err(ReceiptConflict)
    );

    // Every typed admission error code for a fresh command_id after cold reopen.
    let fresh = |overrides: &[(&str, Value)]| {
        let mut base = vec![
            ("command_id", serde_json::json!("cmd-cold-2")),
            ("capability", serde_json::json!("fixture-token")),
        ];
        base.extend_from_slice(overrides);
        CommandEnvelope::decode(&valid_envelope_json(&base)).unwrap()
    };
    let cases = [
        (
            "pilot:A",
            fresh(&[("protocol_version", serde_json::json!("1.0"))]),
            &active_view,
            "unsupported_protocol",
        ),
        (
            "pilot:A",
            fresh(&[("game_id", serde_json::json!("other-game"))]),
            &active_view,
            "wrong_game",
        ),
        (
            "pilot:A",
            fresh(&[]),
            &CommandView {
                lifecycle: GameLifecycle::Paused {
                    administrative_stop: true,
                },
                ..base_view(GameLifecycle::InProgress, Some(true), &actions)
            },
            "game_paused",
        ),
        (
            "pilot:A",
            fresh(&[]),
            &CommandView {
                lifecycle: GameLifecycle::Inactive("aborted"),
                ..base_view(GameLifecycle::InProgress, Some(true), &actions)
            },
            "game_not_active",
        ),
        (
            "pilot:A",
            fresh(&[]),
            &CommandView {
                player_in_game: Some(false),
                capability: Some("fixture-token"),
                ..base_view(GameLifecycle::InProgress, Some(false), &actions)
            },
            "player_not_active",
        ),
        (
            "pilot:",
            fresh(&[]),
            &active_view,
            "player_not_active",
        ),
        (
            "pilot:A",
            fresh(&[("decision_id", serde_json::json!("decision-old"))]),
            &active_view,
            "stale_decision",
        ),
        (
            "pilot:A",
            fresh(&[("expected_view_revision", serde_json::json!(9))]),
            &active_view,
            "stale_view",
        ),
        (
            "pilot:A",
            fresh(&[("capability", serde_json::json!("wrong-token"))]),
            &active_view,
            "unauthorized_capability",
        ),
        (
            "pilot:A",
            fresh(&[("action_id", serde_json::json!("missing-action"))]),
            &active_view,
            "stale_action",
        ),
    ];
    for (principal, env, view, expected_code) in cases {
        assert!(
            matches!(
                gate.admit(principal, &env, view),
                CommandAdmission::Reject { receipt, .. }
                    if receipt.code == expected_code && !receipt.ok && !receipt.state_changed
            ),
            "expected typed error code {expected_code}"
        );
    }

    // Corrupting the persisted journal with a conflicting fingerprint fails closed on reopen.
    let mut corrupt = std::fs::read(&journal_path).unwrap();
    let conflict_row = serde_json::json!({
        "principal": "pilot:A",
        "client_command_id": "cmd-cold-1",
        "client_request_fingerprint": "f".repeat(64),
        "client_receipt": first.receipt,
    });
    corrupt.extend_from_slice(conflict_row.to_string().as_bytes());
    corrupt.push(b'\n');
    let err = CommandGate::from_verified_journal(game_id.into(), corrupt.as_slice())
        .err()
        .expect("conflicting journal row must fail closed on reopen");
    assert_eq!(err.line, 2);
    assert_eq!(err.failure, JournalReceiptFailure::InconsistentReceipt);
}
