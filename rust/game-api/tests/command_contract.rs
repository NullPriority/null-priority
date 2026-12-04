use null_priority_game_api::{
    CommandAdmission, CommandEnvelope, CommandGate, CommandReceipt, CommandView, GAME_COMMAND_PATH,
    GameCommandAuthority, GameLifecycle, GameRecordDirectory, HttpFailure, JournalReceiptFailure,
    JournalUpdate, RecordUpdate, RequestFingerprint, serve_command_request, submit_command,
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
    fn sha256(bytes: &[u8]) -> String {
        ring::digest::digest(&ring::digest::SHA256, bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }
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
    ring::digest::digest(&ring::digest::SHA256, &canonical)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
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
