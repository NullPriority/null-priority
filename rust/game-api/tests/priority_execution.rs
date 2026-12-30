use _quorune_rules_native::priority::{PriorityFollowup, PriorityRound};
use serde::Deserialize;
use serde_json::{Value, value::RawValue};
use std::{fs, path::PathBuf};

#[derive(Deserialize)]
struct RecordedPass {
    actor: String,
    current: Option<String>,
    passes: Vec<String>,
    order: Vec<String>,
    active: Vec<String>,
    stack_waiting: bool,
    automatic: bool,
    next_seat: Option<String>,
    remaining_passes: Option<Vec<String>>,
    followup: Option<String>,
    event_summary: Option<String>,
    error: Option<String>,
}

#[test]
fn rust_priority_transitions_match_the_pinned_and_retained_reference() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_PASS_FIXTURES") else {
        return;
    };
    let cases: Vec<RecordedPass> =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!cases.is_empty());
    for (index, case) in cases.into_iter().enumerate() {
        let mut round = PriorityRound::new(case.current.clone(), case.passes.clone());
        match round.pass(
            &case.actor,
            &case.order,
            &case.active,
            case.stack_waiting,
            case.automatic,
        ) {
            Ok(transition) => {
                assert!(case.error.is_none(), "case {index}");
                let followup = match transition.followup {
                    PriorityFollowup::GivePriority(seat) => {
                        assert_eq!(Some(seat), case.next_seat, "case {index}");
                        "GivePriority"
                    }
                    PriorityFollowup::ResolveStack => "ResolveStack",
                    PriorityFollowup::AdvanceStep => "AdvanceStep",
                };
                assert_eq!(Some(followup), case.followup.as_deref(), "case {index}");
                assert_eq!(round.seat(), case.next_seat.as_deref(), "case {index}");
                assert_eq!(
                    round.passes(),
                    case.remaining_passes.unwrap(),
                    "case {index}"
                );
                assert_eq!(
                    transition.event.map(|event| event.summary()),
                    case.event_summary,
                    "case {index}"
                );
            }
            Err(error) => {
                assert_eq!(Some(format!("{error:?}")), case.error, "case {index}");
                assert_eq!(round.seat(), case.current.as_deref(), "case {index}");
                assert_eq!(round.passes(), case.passes, "case {index}");
            }
        }
    }
}

#[test]
fn native_priority_decisions_match_pinned_scopes_and_responses() {
    use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
    use null_priority_game_api::{PriorityControl, PriorityDecisions, PriorityIssue};
    use std::collections::BTreeMap;

    #[derive(Deserialize)]
    struct Case {
        controller: Option<String>,
        counter: u64,
        revision: u64,
        allowed_actions: Vec<String>,
        payload: Box<RawValue>,
        decision: Value,
        grants: BTreeMap<String, Vec<String>>,
        responder: String,
        response_id: String,
        response: Box<RawValue>,
        completed: Value,
    }
    let Some(path) = std::env::var_os("NULL_PRIORITY_DECISION_FIXTURES") else {
        return;
    };
    let cases: Vec<Case> = serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!cases.is_empty());
    for case in cases {
        let live = PriorityControl {
            actor_in_game: true,
            controller: case.controller.as_deref(),
        };
        let mut owner = PriorityDecisions::new(case.counter);
        owner
            .issue(PriorityIssue {
                actor: "A",
                revision: case.revision,
                allowed_actions: case.allowed_actions,
                payload: case.payload,
                control: live,
            })
            .unwrap();
        assert_eq!(
            serde_json::to_value(owner.pending().unwrap()).unwrap(),
            case.decision
        );
        assert_eq!(owner.counter(), case.counter + 1);
        assert!(owner.grant_for("spectator", live).is_none());
        for (principal, actions) in case.grants {
            let grant = owner.grant_for(&principal, live).unwrap();
            assert_eq!(grant.legal_action_ids, actions);
            assert_eq!(
                URL_SAFE_NO_PAD
                    .decode(grant.token.strip_prefix("c_").unwrap())
                    .unwrap()
                    .len(),
                32
            );
        }
        let disappeared = PriorityControl {
            actor_in_game: false,
            controller: live.controller,
        };
        assert!(owner.grant_for(&case.responder, disappeared).is_none());
        let token = owner
            .grant_for(&case.responder, live)
            .unwrap()
            .token
            .to_owned();
        if case.controller.is_some() {
            assert!(
                owner
                    .grant_for(
                        &case.responder,
                        PriorityControl {
                            actor_in_game: true,
                            controller: None
                        }
                    )
                    .is_none()
            );
        }
        assert!(
            owner
                .respond_and_close("spectator", &token, &case.response_id, &case.response, live)
                .is_err()
        );
        let completed = owner
            .respond_and_close(
                &case.responder,
                &token,
                &case.response_id,
                &case.response,
                live,
            )
            .unwrap();
        assert_eq!(serde_json::to_value(completed).unwrap(), case.completed);
        assert!(owner.pending().is_none());
        assert!(owner.grant_for(&case.responder, live).is_none());
    }
}

#[test]
fn rust_http_priority_hands_off_two_native_commands_and_reopens() {
    exercise_http_priority(false);
}

#[test]
fn rust_http_commits_final_pass_and_begins_combat() {
    exercise_http_priority(true);
}

fn exercise_http_priority(advance: bool) {
    use null_priority_game_api::{
        BrowserCommandAuth, BrowserCommandIdentity, CheckpointDraft, CommandEnvelope,
        CommandReceipt, GAME_COMMAND_PATH, GameCommandAuthority, GameEvent, GameRecordDirectory,
        HttpFailure, NativePriorityGame, NativePriorityRules, NativeStepRules,
        PreparedPriorityPass, PriorityControl, PriorityDecisions, PriorityIssue,
        PriorityReadCursor, PriorityWindowRead, StepRuleContext, StepSkipSource,
        VerifiedCheckpoint, serve_browser_command_request,
    };
    use serde_json::json;
    use std::{
        collections::BTreeMap,
        io::{self, Read, Write},
        net::TcpStream,
        sync::mpsc,
        time::Duration,
    };

    const GAME: &str = "test-priority-1";
    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    type Headers = Vec<(String, String)>;
    #[derive(Deserialize)]
    struct BrowserFixture {
        database: String,
        namespace: u16,
        passed: std::collections::BTreeMap<String, Headers>,
        rejected: Vec<(Headers, u16, String)>,
        seat_move_guest: String,
    }
    let Some(path) = std::env::var_os("NULL_PRIORITY_BROWSER_AUTH_FIXTURE") else {
        return;
    };
    let path = PathBuf::from(path);
    let fixture: BrowserFixture = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    let fixture_store = path.parent().unwrap().join(&fixture.database);

    fn issue(decisions: &mut PriorityDecisions, actor: &str, revision: u64) {
        let hints = json!({"stack": [],"legal": {"actions":[{"id":"pass","action":"pass"}]},
                           "yield_modes":["none"]});
        decisions
            .issue(PriorityIssue {
                actor,
                revision,
                allowed_actions: vec!["pass".into(), "concede".into()],
                payload: serde_json::value::to_raw_value(&hints).unwrap(),
                control: LIVE,
            })
            .unwrap();
    }

    fn documents(
        revision: u64,
        event_sequence: u64,
        priority: &str,
        passes: &[String],
        players: &Value,
        decisions: &PriorityDecisions,
    ) -> (Vec<u8>, Vec<u8>) {
        let state = json!({
            "game_id": GAME, "revision": revision, "priority_player": priority, "priority_passes": passes,
            "turn_order": ["A", "B", "C", "D"], "players": players,
            "event_sequence":event_sequence, "turn_sequence":1, "active_player":"A",
            "phase":"precombat_main", "step":"main", "phase_index":3,"priority_epoch":1,"combat":{},
            "config":{"trace_level":"debug"},
            "stack": [], "events": [], "capabilities": {}, "pending_decision":decisions.pending(),
            "ref_counters":{"decision":decisions.counter(), "retained_counter":42},
            "opportunity_sequence":0, "action_opportunities":[],
            "unrelated_compatibility_field":{"preserve":[null,42]},
        });
        let digest =
            ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap());
        let hash: String = digest
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
        let manifest = json!({"schema_version":3, "game_id":GAME, "final_state_hash":hash,
            "status":"created","semantics_fingerprint":FINGERPRINT,
            "replay":{"verification":"verified","scope":"before"},"custom_metadata":{"keep":true}});
        let checkpoint = json!({"schema_version":3, "kind":"authoritative-checkpoint", "state_hash":hash, "state":state});
        (
            serde_json::to_vec(&manifest).unwrap(),
            serde_json::to_vec(&checkpoint).unwrap(),
        )
    }

    struct FixtureRules(bool);

    impl NativePriorityRules for FixtureRules {
        fn semantics_fingerprint(&self) -> &str {
            FINGERPRINT
        }

        fn step_owner(&mut self) -> Option<&mut dyn NativeStepRules> {
            if self.0 { Some(self) } else { None }
        }

        fn read_window(
            &mut self,
            checkpoint: &VerifiedCheckpoint,
            _submitted: &PreparedPriorityPass,
            cursor: PriorityReadCursor<'_>,
        ) -> io::Result<PriorityWindowRead> {
            self.ordinary_window(checkpoint, cursor)
        }
    }

    impl NativeStepRules for FixtureRules {
        fn retained_mana(
            &mut self,
            _prior: &VerifiedCheckpoint,
        ) -> io::Result<BTreeMap<String, Vec<String>>> {
            Ok(BTreeMap::new())
        }

        fn static_skips(
            &mut self,
            _state: &CheckpointDraft<'_>,
            _step: &str,
        ) -> io::Result<Vec<StepSkipSource>> {
            Ok(Vec::new())
        }

        fn before_entry(
            &mut self,
            _state: &mut CheckpointDraft<'_>,
            step: &StepRuleContext,
        ) -> io::Result<Vec<GameEvent>> {
            assert_eq!((step.phase, step.step), ("combat", "beginning_combat"));
            assert_eq!(step.active_player, "A");
            Ok(Vec::new())
        }

        fn after_entry(
            &mut self,
            state: &mut CheckpointDraft<'_>,
            _: &StepRuleContext,
        ) -> io::Result<Vec<GameEvent>> {
            let combat: Value =
                serde_json::from_str(state.state_member("combat").unwrap().get()).unwrap();
            assert_eq!(combat["damage_sequence_id"], "CD1");
            Ok(Vec::new())
        }

        fn read_priority(
            &mut self,
            draft: &CheckpointDraft<'_>,
            cursor: PriorityReadCursor<'_>,
        ) -> io::Result<PriorityWindowRead> {
            assert_eq!(cursor.seat, "A");
            let players: Value =
                serde_json::from_str(draft.state_member("players").unwrap().get()).unwrap();
            let frame = serde_json::from_value(json!({
                "seat":"A","revision":cursor.revision,"event_sequence":cursor.event_sequence,
                "opportunity_sequence":cursor.opportunity_sequence,"turn_sequence":1,"priority_epoch":2,
                "active_player":"A","phase":"combat","step":"beginning_combat","held":true,
                "auto_pass_empty":true,"manual_main":false,"special_actions":false,"shared_rooms":false,
                "land_plays_remaining":0,"epochs":{"stack":0,"draw":0,"action":0,"public":0},"stack":[],
                "yield_policy":players["A"]["yield_policy"],
                "optimization":players["A"]["stats"].get("decision_optimization").cloned().unwrap_or(json!({})),
            })).unwrap();
            let offers = serde_json::value::to_raw_value(&json!({
                "actions":[{"id":"pass","action":"pass","label":"Pass priority"}]
            }))
            .unwrap();
            Ok(PriorityWindowRead {
                frame,
                offers,
                controller: None,
            })
        }
    }

    impl FixtureRules {
        fn ordinary_window(
            &mut self,
            checkpoint: &VerifiedCheckpoint,
            cursor: PriorityReadCursor<'_>,
        ) -> std::io::Result<PriorityWindowRead> {
            let players: Value =
                serde_json::from_str(checkpoint.state_member("players").unwrap().get()).unwrap();
            let player = &players[cursor.seat];
            let frame = serde_json::from_value(json!({
                "seat":cursor.seat,"revision":cursor.revision,"event_sequence":cursor.event_sequence,
                "opportunity_sequence":cursor.opportunity_sequence,"turn_sequence":1,"priority_epoch":1,
                "active_player":"A","phase":"precombat_main","step":"main",
                "held":cursor.seat != "C","auto_pass_empty":true,"manual_main":false,
                "special_actions":false,"shared_rooms":false,"land_plays_remaining":0,
                "epochs":{"stack":0,"draw":0,"action":0,"public":0},
                "stack":[],"yield_policy":player.get("yield_policy").cloned().unwrap_or(json!({"mode":"none"})),
                "optimization":player["stats"].get("decision_optimization").cloned().unwrap_or(json!({})),
            })).unwrap();
            Ok(PriorityWindowRead {
                frame,
                offers: serde_json::value::to_raw_value(
                    &json!({"actions":[{"id":"pass","action":"pass","label":"Pass priority"}]}),
                )
                .unwrap(),
                controller: None,
            })
        }
    }

    struct Authority {
        game: NativePriorityGame<FixtureRules>,
        reassign_seat: Option<PathBuf>,
    }

    impl Authority {
        fn reopen(root: &std::path::Path, advance: bool) -> Self {
            Self {
                game: NativePriorityGame::open(root, GAME, FixtureRules(advance)).unwrap(),
                reassign_seat: None,
            }
        }
    }

    impl GameCommandAuthority for Authority {
        type AuthenticatedRequest = BrowserCommandIdentity;
        type Admission = <NativePriorityGame<FixtureRules> as GameCommandAuthority>::Admission;

        fn admit(
            &mut self,
            game_id: &str,
            identity: &BrowserCommandIdentity,
        ) -> Result<Self::Admission, HttpFailure> {
            if let Some(path) = self.reassign_seat.take() {
                let store = rusqlite::Connection::open(path).unwrap();
                assert_eq!(
                    store
                        .execute(
                            "UPDATE room_seats SET seat='changed' WHERE guest_id=?",
                            [identity.guest_id()],
                        )
                        .unwrap(),
                    1
                );
            }
            self.game.admit(game_id, identity)
        }

        fn submit_durable(
            &mut self,
            admission: Self::Admission,
            envelope: CommandEnvelope,
        ) -> Result<CommandReceipt, HttpFailure> {
            self.game.submit_durable(admission, envelope)
        }
    }

    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let address = server.server_addr().to_ip().unwrap();
    let (send_view, receive_view) = mpsc::channel();
    let rejected_count = fixture.rejected.len();
    let namespace = fixture.namespace;
    let test_final_pass = fixture.passed.contains_key("D");
    let moved_guest = fixture.seat_move_guest;
    let receiver = std::thread::spawn(move || {
        let temp = tempfile::tempdir().unwrap();
        let auth_path = temp.path().join("control-plane.sqlite3");
        fs::copy(fixture_store, &auth_path).unwrap();
        let auth = BrowserCommandAuth::open(&auth_path, Some(namespace)).unwrap();
        let dir = temp.path().join(GAME);
        fs::create_dir(&dir).unwrap();
        let mut decisions = PriorityDecisions::new(0);
        issue(&mut decisions, "A", 0);
        let players = json!({"A":{"in_game":true}, "B":{"in_game":true}, "C":{"in_game":true}, "D":{"in_game":true}});
        let (manifest, checkpoint) = documents(0, 0, "A", &[], &players, &decisions);
        fs::write(dir.join("manifest.json"), manifest).unwrap();
        fs::write(dir.join("checkpoint.json"), checkpoint).unwrap();
        fs::write(dir.join("commands.jsonl"), b"").unwrap();
        fs::write(dir.join("events.jsonl"), b"").unwrap();
        fs::write(dir.join("opportunities.jsonl"), b"").unwrap();
        let mut owner = Authority::reopen(temp.path(), advance);
        let receive = || {
            server
                .recv_timeout(Duration::from_secs(10))
                .unwrap()
                .unwrap()
        };
        for _ in 0..rejected_count {
            serve_browser_command_request(receive(), &mut owner, &auth).unwrap();
        }
        for principal in ["pilot:A", "pilot:B"] {
            assert!(owner.game.priority_grant("spectator").is_none());
            let grant = owner.game.priority_grant(principal).unwrap();
            send_view
                .send((grant.decision_id.to_owned(), grant.token.to_owned()))
                .unwrap();
            if principal == "pilot:A" {
                serve_browser_command_request(receive(), &mut owner, &auth).unwrap();
            }
            serve_browser_command_request(receive(), &mut owner, &auth).unwrap();
        }
        let prior_token = owner
            .game
            .priority_grant("pilot:D")
            .unwrap()
            .token
            .to_owned();
        drop(owner);
        let mut reopened = Authority::reopen(temp.path(), advance);
        let fresh = reopened.game.priority_grant("pilot:D").unwrap();
        assert_eq!(fresh.decision_id, "D3");
        assert_ne!(fresh.token, prior_token);
        assert!(reopened.game.priority_grant("pilot:A").is_none());
        assert!(reopened.game.priority_grant("pilot:B").is_none());
        assert!(reopened.game.priority_grant("pilot:C").is_none());
        if test_final_pass {
            let files = [
                "manifest.json",
                "checkpoint.json",
                "commands.jsonl",
                "events.jsonl",
                "decisions.jsonl",
                "opportunities.jsonl",
            ];
            let originals = files.map(|name| fs::read(dir.join(name)).unwrap());
            send_view
                .send((fresh.decision_id.into(), fresh.token.into()))
                .unwrap();
            serve_browser_command_request(receive(), &mut reopened, &auth).unwrap();
            if advance {
                assert_eq!(
                    reopened.game.priority_grant("pilot:A").unwrap().decision_id,
                    "D4"
                );
                drop(reopened);
                reopened = Authority::reopen(temp.path(), advance);
                assert_eq!(
                    reopened.game.priority_grant("pilot:A").unwrap().decision_id,
                    "D4"
                );
                serve_browser_command_request(receive(), &mut reopened, &auth).unwrap();
            } else {
                assert_eq!(
                    files.map(|name| fs::read(dir.join(name)).unwrap()),
                    originals
                );
                assert!(reopened.game.priority_grant("pilot:D").is_some());
            }
        }
        serve_browser_command_request(receive(), &mut reopened, &auth).unwrap();
        reopened.reassign_seat = Some(auth_path.clone());
        serve_browser_command_request(receive(), &mut reopened, &auth).unwrap();
        let new_seat: String = rusqlite::Connection::open(auth_path)
            .unwrap()
            .query_row(
                "SELECT seat FROM room_seats WHERE guest_id=?",
                [moved_guest],
                |row| row.get(0),
            )
            .unwrap();
        assert_eq!(new_seat, "changed");
        let checkpoint = GameRecordDirectory::open(temp.path(), GAME)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap();
        let committed_final = test_final_pass && advance;
        assert_eq!(checkpoint.revision(), if committed_final { 3 } else { 2 });
        let manifest: Value =
            serde_json::from_slice(&fs::read(dir.join("manifest.json")).unwrap()).unwrap();
        assert_eq!(manifest["status"], "in_progress");
        assert_eq!(manifest["final_state_hash"], checkpoint.state_hash());
        assert_eq!(manifest["custom_metadata"], json!({"keep":true}));
        assert_eq!(manifest["replay"]["verification"], "not_run");
        assert!(manifest["replay"].get("scope").is_none());
        assert_eq!(
            checkpoint.state_member("priority_player").unwrap().get(),
            if committed_final { "\"A\"" } else { "\"D\"" }
        );
        assert_eq!(
            checkpoint.state_member("priority_passes").unwrap().get(),
            if committed_final {
                "[]"
            } else {
                "[\"A\",\"B\",\"C\"]"
            }
        );
        assert_eq!(checkpoint.state_member("capabilities").unwrap().get(), "{}");
        assert_eq!(
            checkpoint
                .state_member("opportunity_sequence")
                .unwrap()
                .get(),
            if committed_final { "4" } else { "3" }
        );
        assert_eq!(
            checkpoint
                .state_member("unrelated_compatibility_field")
                .unwrap()
                .get(),
            r#"{"preserve":[null,42]}"#
        );
        let opportunities: Vec<Value> = fs::read_to_string(dir.join("opportunities.jsonl"))
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(
            opportunities
                .iter()
                .map(|row| row["seat"].as_str().unwrap())
                .collect::<Vec<_>>(),
            if committed_final {
                &["B", "C", "D", "A"][..]
            } else {
                &["B", "C", "D"][..]
            }
        );
        assert_eq!(opportunities[1]["outcome"], "pass_only_auto_pass");
        assert_eq!(opportunities[1]["event_sequence"], 4);
        assert!(opportunities[1].get("decision_id").is_none());
        assert_eq!(opportunities[2]["decision_id"], "D3");
        assert_eq!(
            serde_json::from_str::<Vec<Value>>(
                checkpoint
                    .state_member("action_opportunities")
                    .unwrap()
                    .get()
            )
            .unwrap(),
            opportunities
        );
        assert!(
            !fs::read_to_string(dir.join("checkpoint.json"))
                .unwrap()
                .contains(&prior_token)
        );
        assert_eq!(
            fs::read_to_string(dir.join("commands.jsonl"))
                .unwrap()
                .lines()
                .count(),
            if committed_final { 3 } else { 2 }
        );
        let decisions: Vec<Value> = fs::read_to_string(dir.join("decisions.jsonl"))
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(decisions.len(), if committed_final { 3 } else { 2 });
        for (index, row) in decisions.iter().enumerate() {
            assert_eq!(row["sequence"], index + 1);
            assert_eq!(row["decision_id"], format!("D{}", index + 1));
            assert_eq!(row["kind"], "priority");
            assert_eq!(row["action"], "pass");
            assert_eq!(row["capability_id"].as_str().unwrap().len(), 64);
        }
        let journal = fs::read_to_string(dir.join("events.jsonl")).unwrap();
        let entries: Vec<Value> = journal
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(entries.len(), if committed_final { 7 } else { 4 });
        if committed_final {
            assert_eq!(entries[6]["code"], "step.begin");
            assert_eq!(entries[6]["step"], "beginning_combat");
            assert_eq!(opportunities[3]["decision_id"], "D4");
        }
        for (pair, actor) in entries.chunks_exact(2).zip(["A", "B"]) {
            assert_eq!(pair[0]["code"], "decision.response");
            assert_eq!(pair[0]["visibility"], json!([actor, "analyst"]));
            let row = &pair[1];
            assert_eq!(row["code"], "priority.pass");
            assert_eq!(row["summary"], format!("{actor} passed priority."));
            assert_eq!(
                row["visibility"],
                json!(["A", "B", "C", "D", "arbiter", "analyst", "spectator"])
            );
        }
    });
    let path = GAME_COMMAND_PATH.replace("{game_id}", GAME);
    let post = |request_headers: &Headers, body: &str, status: u16| -> Value {
        let mut client = TcpStream::connect(address).unwrap();
        client
            .set_read_timeout(Some(Duration::from_secs(10)))
            .unwrap();
        write!(client, "POST {path} HTTP/1.1\r\nHost: {address}\r\n").unwrap();
        for (key, value) in request_headers {
            write!(client, "{key}: {value}\r\n").unwrap();
        }
        write!(
            client,
            "Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        )
        .unwrap();
        let mut response = String::new();
        client.read_to_string(&mut response).unwrap();
        let (headers, payload) = response.split_once("\r\n\r\n").unwrap();
        assert!(headers.starts_with(&format!("HTTP/1.1 {status} ")));
        assert!(
            headers
                .to_ascii_lowercase()
                .lines()
                .any(|line| line == "cache-control: no-store")
        );
        serde_json::from_str(payload).unwrap()
    };
    for (headers, status, detail) in fixture.rejected {
        let wire = post(&headers, "invalid JSON", status);
        assert_eq!(wire, json!({"detail":detail}));
    }
    let mut first_body = String::new();
    for (revision, seat) in [(0, "A"), (1, "B")] {
        let (decision, token) = receive_view.recv_timeout(Duration::from_secs(10)).unwrap();
        assert_eq!(decision, format!("D{}", revision + 1));
        let body = json!({"protocol_version":"3.0","game_id":GAME,"command_id":format!("fixture-pass-{seat}"),
            "decision_id":decision,"action_id":"pass","capability":token,"expected_view_revision":revision,"choices":{}}).to_string();
        if seat == "A" {
            first_body.clone_from(&body);
            let other_seat = post(&fixture.passed["B"], &body, 200);
            assert_eq!(other_seat["receipt"]["code"], "unauthorized_capability");
            assert_eq!(other_seat["receipt"]["state_changed"], false);
        }
        let wire = post(&fixture.passed[seat], &body, 200);
        assert_eq!(wire["receipt"]["summary"], "Accepted pass");
        assert_eq!(wire["receipt"]["state_revision"], revision + 1);
        assert_eq!(
            wire["receipt"]["event_ids"],
            json!([revision * 2 + 1, revision * 2 + 2])
        );
        assert_eq!(wire["receipt"]["replayed"], false);
    }
    if let Some(headers) = fixture.passed.get("D") {
        let (decision, token) = receive_view.recv_timeout(Duration::from_secs(10)).unwrap();
        let final_pass = json!({"protocol_version":"3.0","game_id":GAME,"command_id":"fixture-final-pass",
            "decision_id":decision,"action_id":"pass","capability":token,"expected_view_revision":2,"choices":{}}).to_string();
        if advance {
            let accepted = post(headers, &final_pass, 200);
            assert_eq!(accepted["receipt"]["state_revision"], 3);
            assert_eq!(accepted["receipt"]["event_ids"], json!([5, 6, 7]));
            let retry = post(headers, &final_pass, 200);
            assert_eq!(retry["receipt"]["replayed"], true);
            assert_eq!(retry["receipt"]["event_ids"], json!([5, 6, 7]));
        } else {
            assert_eq!(
                post(headers, &final_pass, 501),
                json!({"detail":"This command requires a rules continuation outside the native priority handoff"})
            );
        }
    }
    let replay = post(&fixture.passed["legacy"], &first_body, 200);
    assert_eq!(replay["receipt"]["state_revision"], 1);
    assert_eq!(replay["receipt"]["replayed"], true);
    assert_eq!(
        post(&fixture.passed["A"], &first_body, 403),
        json!({"detail":"The game seat changed"})
    );
    receiver.join().unwrap();
}

fn directional_checkpoint(
    direction: Option<Value>,
    a_live: bool,
    waiting: bool,
) -> null_priority_game_api::VerifiedCheckpoint {
    use null_priority_game_api::GameRecordDirectory;
    use serde_json::json;

    let temp = tempfile::tempdir().unwrap();
    let game = "direction-001";
    let directory = temp.path().join(game);
    fs::create_dir(&directory).unwrap();
    let mut state = json!({
        "game_id":game, "revision":2, "events":[], "capabilities":{},
        "turn_order":["A","B","C","D"], "priority_player":"B",
        "players":{"A":{"in_game":a_live},"B":{},"C":{},"D":{}},
        "priority_passes":[], "stack":[], "action_opportunities":[]
    });
    if waiting {
        state["stack"] = json!([{"ref":"S1"}]);
    }
    if let Some(value) = direction {
        state["turn_direction"] = value;
    }
    let digest = ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap());
    let hash: String = digest
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let manifest = json!({"schema_version":3,"game_id":game,"final_state_hash":hash});
    let checkpoint = json!({
        "schema_version":3, "kind":"authoritative-checkpoint", "state_hash":hash, "state":state,
    });
    fs::write(
        directory.join("manifest.json"),
        serde_json::to_vec(&manifest).unwrap(),
    )
    .unwrap();
    fs::write(
        directory.join("checkpoint.json"),
        serde_json::to_vec(&checkpoint).unwrap(),
    )
    .unwrap();
    GameRecordDirectory::open(temp.path(), game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
}

#[test]
fn priority_uses_direction_from_verified_record_without_reseating() {
    use null_priority_game_api::PriorityWindow;
    use serde_json::json;

    for (direction, live, expected) in [
        (None, true, "C"),
        (Some(json!({"version":1,"reversals":1})), true, "A"),
        (Some(json!({"version":1,"reversals":1})), false, "D"),
        (Some(json!({"version":1,"reversals":2})), false, "C"),
    ] {
        let before = directional_checkpoint(direction, live, false);
        let mut window = PriorityWindow::from_checkpoint(&before).unwrap();
        let outcome = window.pass("B", false).unwrap();
        assert_eq!(
            outcome.followup,
            PriorityFollowup::GivePriority(expected.to_owned())
        );
        let physical: Value =
            serde_json::from_str(before.state_member("turn_order").unwrap().get()).unwrap();
        assert_eq!(physical, json!(["A", "B", "C", "D"]));
    }

    for waiting in [false, true] {
        let checkpoint =
            directional_checkpoint(Some(json!({"version":1,"reversals":1})), true, waiting);
        let mut window = PriorityWindow::from_checkpoint(&checkpoint).unwrap();
        let order = ["B", "A", "D", "C"];
        for (index, seat) in order.iter().enumerate() {
            assert_eq!(window.round().seat(), Some(*seat));
            assert_eq!(window.round().passes(), &order[..index]);
            let result = window.pass(seat, index % 2 == 1).unwrap();
            let expected = match order.get(index + 1) {
                Some(next) => PriorityFollowup::GivePriority((*next).to_owned()),
                None if waiting => PriorityFollowup::ResolveStack,
                None => PriorityFollowup::AdvanceStep,
            };
            assert_eq!(result.followup, expected);
        }
        assert_eq!(window.round().seat(), None);
        assert!(window.round().passes().is_empty());
    }
}

#[test]
fn priority_rejects_noncanonical_direction_before_use() {
    use null_priority_game_api::PriorityWindow;
    use serde_json::json;

    for bad in [
        json!({"version":1,"reversals":9223372036854775808u64}),
        json!({"version":true,"reversals":1}),
        json!({"version":1,"reversals":"1"}),
        Value::Null,
        json!([1, 1]),
        json!({}),
        json!({"version":1,"reversals":true}),
        json!({"version":2,"reversals":1}),
        json!({"version":1,"reversals":1.5}),
        json!({"version":1,"reversals":0}),
        json!({"version":1,"reversals":-1}),
        json!({"version":1,"reversals":1,"seat":"D"}),
    ] {
        let before = directional_checkpoint(Some(bad), true, false);
        assert!(PriorityWindow::from_checkpoint(&before).is_err());
    }
}

fn four_player_checkpoint(
    priority: Option<&str>,
    passes: &[&str],
    direction: Option<Value>,
    players: Value,
    stack: Value,
    last_normal_turn_player: Option<&str>,
) -> null_priority_game_api::VerifiedCheckpoint {
    use null_priority_game_api::GameRecordDirectory;
    use serde_json::json;

    let temp = tempfile::tempdir().unwrap();
    let game = "four-player-001";
    let directory = temp.path().join(game);
    fs::create_dir(&directory).unwrap();
    let mut state = json!({
        "game_id": game, "revision": 0, "events": [], "capabilities": {},
        "turn_order": ["A", "B", "C", "D"], "priority_player": priority,
        "players": players, "priority_passes": passes, "stack": stack,
        "action_opportunities": []
    });
    if let Some(value) = direction {
        state["turn_direction"] = value;
    }
    if let Some(cursor) = last_normal_turn_player {
        state["last_normal_turn_player"] = json!(cursor);
    }
    let digest = ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap());
    let hash: String = digest
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let manifest = json!({"schema_version": 3, "game_id": game, "final_state_hash": hash});
    let checkpoint = json!({
        "schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": hash, "state": state,
    });
    fs::write(
        directory.join("manifest.json"),
        serde_json::to_vec(&manifest).unwrap(),
    )
    .unwrap();
    fs::write(
        directory.join("checkpoint.json"),
        serde_json::to_vec(&checkpoint).unwrap(),
    )
    .unwrap();
    GameRecordDirectory::open(temp.path(), game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
}

#[test]
fn four_player_priority_progression_elimination_mid_window_and_stack() {
    use _quorune_rules_native::priority::PriorityPassError;
    use null_priority_game_api::PriorityWindow;
    use serde_json::json;

    let order = ["A", "B", "C", "D"].map(String::from);
    let all_live = order.clone();

    // Full 4-player rounds starting from non-first seat C, both empty and waiting stack.
    for (waiting, terminal) in [
        (false, PriorityFollowup::AdvanceStep),
        (true, PriorityFollowup::ResolveStack),
    ] {
        let mut round = PriorityRound::new(Some("C".into()), Vec::new());
        let expected = ["D", "A", "B"];
        for (idx, (actor, next)) in ["C", "D", "A"].iter().zip(expected).enumerate() {
            let transition = round
                .pass(actor, &order, &all_live, waiting, false)
                .unwrap();
            assert_eq!(transition.followup, PriorityFollowup::GivePriority(next.into()));
            assert_eq!(round.seat(), Some(next));
            assert_eq!(round.passes().len(), idx + 1);
        }
        let last = round.pass("B", &order, &all_live, waiting, false).unwrap();
        assert_eq!(last.followup, terminal);
        assert_eq!(round.seat(), None);
        assert!(round.passes().is_empty());
    }

    // Elimination mid-window: A passed, then B left the game; round skips B.
    for (waiting, terminal) in [
        (false, PriorityFollowup::AdvanceStep),
        (true, PriorityFollowup::ResolveStack),
    ] {
        let players = json!({
            "A": {"in_game": true},
            "B": {"in_game": false},
            "C": {"in_game": true},
            "D": {"in_game": true},
        });
        let stack = if waiting {
            json!([{"ref": "S1"}])
        } else {
            json!([])
        };
        let checkpoint = four_player_checkpoint(Some("C"), &["A"], None, players, stack, None);
        let mut window = PriorityWindow::from_checkpoint(&checkpoint).unwrap();
        assert_eq!(
            window.pass("C", false).unwrap().followup,
            PriorityFollowup::GivePriority("D".into())
        );
        assert_eq!(window.round().passes(), &["A", "C"][..]);
        assert_eq!(window.pass("D", false).unwrap().followup, terminal);
        assert_eq!(window.round().seat(), None);
        assert!(window.round().passes().is_empty());
    }

    // Reversed 4-player round with B eliminated mid-window (A -> D -> C).
    let players = json!({
        "A": {"in_game": true},
        "B": {"in_game": false},
        "C": {"in_game": true},
        "D": {"in_game": true},
    });
    let reversed = four_player_checkpoint(
        Some("D"),
        &["A"],
        Some(json!({"version": 1, "reversals": 1})),
        players,
        json!([]),
        Some("A"),
    );
    let mut window = PriorityWindow::from_checkpoint(&reversed).unwrap();
    assert_eq!(
        window.pass("D", false).unwrap().followup,
        PriorityFollowup::GivePriority("C".into())
    );
    assert_eq!(
        window.pass("C", false).unwrap().followup,
        PriorityFollowup::AdvanceStep
    );

    // Errors leave PriorityRound completely untouched.
    let active_no_b = ["A", "C", "D"].map(String::from);
    let mut round = PriorityRound::new(Some("C".into()), vec!["A".into()]);
    let saved = round.clone();
    assert_eq!(
        round.pass("B", &order, &active_no_b, false, false),
        Err(PriorityPassError::SeatDoesNotHavePriority)
    );
    assert_eq!(round, saved);
    let mut dup = PriorityRound::new(Some("A".into()), vec!["A".into()]);
    let dup_saved = dup.clone();
    assert_eq!(
        dup.pass("A", &order, &active_no_b, false, false),
        Err(PriorityPassError::DuplicatePass)
    );
    assert_eq!(dup, dup_saved);
    let mut foreign = PriorityRound::new(Some("Z".into()), Vec::new());
    let foreign_saved = foreign.clone();
    assert_eq!(
        foreign.pass("Z", &order, &active_no_b, false, false),
        Err(PriorityPassError::InvalidSeat)
    );
    assert_eq!(foreign, foreign_saved);

    // Direction checkpoint validation rejects mismatched roster and unknown cursor.
    let short_players = json!({"A": {}, "B": {}, "C": {}});
    let bad_roster = four_player_checkpoint(
        Some("A"),
        &[],
        Some(json!({"version": 1, "reversals": 1})),
        short_players,
        json!([]),
        None,
    );
    assert!(PriorityWindow::from_checkpoint(&bad_roster).is_err());
    let bad_cursor = four_player_checkpoint(
        Some("A"),
        &[],
        Some(json!({"version": 1, "reversals": 1})),
        json!({"A": {}, "B": {}, "C": {}, "D": {}}),
        json!([]),
        Some("Z"),
    );
    assert!(PriorityWindow::from_checkpoint(&bad_cursor).is_err());

    // Automatic pass announces unspent mana and omits empty-pool event.
    let mut mana_round = PriorityRound::new(Some("A".into()), Vec::new());
    let with_mana = mana_round
        .pass_with_mana("A", &order, &all_live, false, true, [0, 0, 0, 2, 0, 1])
        .unwrap();
    let event = with_mana.event.unwrap();
    assert_eq!(event.importance(), 1);
    assert_eq!(event.summary(), "A passed priority. Unspent mana: 2 R, 1 C.");
    let silent = mana_round
        .pass_with_mana("B", &order, &all_live, false, true, [0; 6])
        .unwrap();
    assert!(silent.event.is_none());
}

#[test]
fn priority_decisions_scope_delegation_replay_and_revocation() {
    use null_priority_game_api::{
        DecisionError, PriorityControl, PriorityDecisions, PriorityIssue,
    };
    use serde_json::{json, value::to_raw_value};

    let delegated = PriorityControl {
        actor_in_game: true,
        controller: Some("C"),
    };
    let hints = to_raw_value(&json!({
        "stack": [],
        "legal": {"actions": [
            {"id": "pass", "action": "pass"},
            {"id": "concede", "action": "concede"}
        ]},
        "yield_modes": ["none"]
    }))
    .unwrap();
    let empty = to_raw_value(&json!({})).unwrap();
    let mut owner = PriorityDecisions::new(10);
    owner
        .issue(PriorityIssue {
            actor: "A",
            revision: 3,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: hints.clone(),
            control: delegated,
        })
        .unwrap();
    assert_eq!(owner.counter(), 11);

    // Double-issue while pending is rejected.
    assert_eq!(
        owner
            .issue(PriorityIssue {
                actor: "B",
                revision: 3,
                allowed_actions: vec!["pass".into()],
                payload: hints,
                control: PriorityControl {
                    actor_in_game: true,
                    controller: None,
                },
            })
            .unwrap_err(),
        DecisionError::PendingDecision
    );

    // Other seats and spectators receive no grants.
    for principal in ["pilot:B", "pilot:D", "spectator"] {
        assert!(owner.grant_for(principal, delegated).is_none());
    }
    let controller_grant = owner.grant_for("pilot:C", delegated).unwrap();
    assert_eq!(controller_grant.legal_action_ids, ["pass"]);
    let controller_token = controller_grant.token.to_owned();
    let owner_grant = owner.grant_for("pilot:A", delegated).unwrap();
    assert_eq!(owner_grant.legal_action_ids, ["concede"]);
    let owner_token = owner_grant.token.to_owned();

    // Controller cannot concede; owner cannot pass; wrong token or stale control fails.
    assert_eq!(
        owner
            .respond_and_close("pilot:C", &controller_token, "concede", &empty, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        owner
            .respond_and_close("pilot:A", &owner_token, "pass", &empty, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        owner
            .respond_and_close("pilot:C", "c_wrong", "pass", &empty, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    for stale in [
        PriorityControl {
            actor_in_game: true,
            controller: None,
        },
        PriorityControl {
            actor_in_game: true,
            controller: Some("D"),
        },
        PriorityControl {
            actor_in_game: false,
            controller: Some("C"),
        },
    ] {
        assert!(owner.grant_for("pilot:C", stale).is_none());
        assert_eq!(
            owner
                .respond_and_close("pilot:C", &controller_token, "pass", &empty, stale)
                .err(),
            Some(DecisionError::Unauthorized)
        );
    }

    // Valid delegated response closes decision; replaying it fails.
    let closed = owner
        .respond_and_close("pilot:C", &controller_token, "pass", &empty, delegated)
        .unwrap();
    assert_eq!(closed.id(), "D11");
    assert!(owner.pending().is_none());
    assert_eq!(
        owner
            .respond_and_close("pilot:C", &controller_token, "pass", &empty, delegated)
            .err(),
        Some(DecisionError::Unauthorized)
    );
}

#[test]
fn priority_handoff_save_reopen_eliminates_seat_and_rejects_stale_or_replayed_commands() {
    use null_priority_game_api::{
        CommandAdmission, CommandEnvelope, CommandGate, CommandView, GameLifecycle,
        GameRecordDirectory, PreparedPriorityPass, PriorityControl, PriorityDecisions,
        PriorityFrame, PriorityIssue, PriorityJournalContext, PrioritySubmissionError,
        PriorityWindowRead, WindowOutcome,
    };
    use serde_json::{json, value::to_raw_value};
    use std::collections::BTreeMap;

    const GAME: &str = "handoff-4p-001";
    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME);
    fs::create_dir(&dir).unwrap();
    let mut decisions = PriorityDecisions::new(0);
    let hints = to_raw_value(&json!({
        "stack": [],
        "legal": {"actions": [{"id": "pass", "action": "pass"}]},
        "yield_modes": ["none"]
    }))
    .unwrap();
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: hints,
            control: LIVE,
        })
        .unwrap();
    let state = json!({
        "game_id": GAME, "revision": 0, "priority_player": "A", "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true}, "B": {"in_game": true},
            "C": {"in_game": true}, "D": {"in_game": true}
        },
        "event_sequence": 0, "turn_sequence": 1, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": 3, "priority_epoch": 1,
        "combat": {}, "stack": [], "events": [], "capabilities": {},
        "pending_decision": decisions.pending(), "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    let hash: String =
        ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
    let manifest = json!({
        "schema_version": 3, "game_id": GAME, "final_state_hash": hash,
        "status": "created", "semantics_fingerprint": FINGERPRINT,
    });
    let checkpoint = json!({
        "schema_version": 3, "kind": "authoritative-checkpoint",
        "state_hash": hash, "state": state,
    });
    fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&checkpoint).unwrap(),
    )
    .unwrap();
    for journal in [
        "commands.jsonl",
        "events.jsonl",
        "decisions.jsonl",
        "opportunities.jsonl",
    ] {
        fs::write(dir.join(journal), b"").unwrap();
    }

    let mut record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let before = record.read_verified_checkpoint().unwrap();
    let token_a = decisions.grant_for("pilot:A", LIVE).unwrap().token.to_owned();
    let env_a_body = json!({
        "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-a-1",
        "decision_id": "D1", "action_id": "pass", "capability": token_a,
        "expected_view_revision": 0, "choices": {}
    });
    let env_a = CommandEnvelope::decode(&serde_json::to_vec(&env_a_body).unwrap()).unwrap();
    let prepared_a =
        PreparedPriorityPass::prepare(&before, &decisions, "pilot:A", &env_a, LIVE).unwrap();
    let make_read = |seat: &str, rev: u64, ev: u64, opp: u64, held: bool| -> PriorityWindowRead {
        let frame: PriorityFrame = serde_json::from_value(json!({
            "seat": seat, "revision": rev, "event_sequence": ev,
            "opportunity_sequence": opp, "turn_sequence": 1, "step_occurrence": 3, "priority_epoch": 1,
            "active_player": "A", "phase": "precombat_main", "step": "main",
            "held": held, "auto_pass_empty": true, "manual_main": false,
            "special_actions": false, "shared_rooms": false, "land_plays_remaining": 0,
            "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
            "stack": [], "yield_policy": {"mode": "none"}, "optimization": {},
        }))
        .unwrap();
        PriorityWindowRead {
            frame,
            offers: to_raw_value(&json!({"actions": [{"id": "pass", "action": "pass"}]})).unwrap(),
            controller: None,
        }
    };
    let cont_a = prepared_a
        .continue_round(0, |cursor| {
            Ok(make_read(
                cursor.seat,
                cursor.revision,
                cursor.event_sequence,
                cursor.opportunity_sequence,
                true,
            ))
        })
        .unwrap();
    assert_eq!(cont_a.windows.len(), 1);
    assert_eq!(cont_a.windows[0].outcome, WindowOutcome::PilotTaskIssued);
    let pre_reopen_token_b = cont_a
        .decisions
        .grant_for("pilot:B", LIVE)
        .unwrap()
        .token
        .to_owned();
    let stage_a = prepared_a.stage_priority_handoff(&before, &cont_a).unwrap();
    let journals_a = prepared_a
        .stage_priority_journals(
            &before,
            &stage_a,
            &PriorityJournalContext {
                prior_commands: 0,
                prior_decisions: 0,
                semantics_fingerprint: FINGERPRINT.into(),
                priority_window_holds: BTreeMap::new(),
                rejected_attempts: 0,
                observation: Default::default(),
            },
        )
        .unwrap();
    let manifest_a = serde_json::to_vec(&json!({
        "schema_version": 3, "game_id": GAME,
        "final_state_hash": stage_a.checkpoint.state_hash,
        "status": "in_progress", "semantics_fingerprint": FINGERPRINT,
    }))
    .unwrap();
    record
        .commit_priority_handoff(&stage_a, &journals_a, &manifest_a)
        .unwrap();
    drop(record);

    // Reopen from disk: fresh token for B, no grant for A/C/D, replay & stale rejections.
    let mut reopened_record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let reopened = reopened_record.read_verified_checkpoint().unwrap();
    assert_eq!(reopened.revision(), 1);
    let reopened_decisions = PriorityDecisions::from_checkpoint(&reopened, LIVE).unwrap();
    let fresh_b = reopened_decisions.grant_for("pilot:B", LIVE).unwrap();
    assert_eq!(fresh_b.decision_id, "D2");
    assert_ne!(fresh_b.token, pre_reopen_token_b);
    for other in ["pilot:A", "pilot:C", "pilot:D", "spectator"] {
        assert!(reopened_decisions.grant_for(other, LIVE).is_none());
    }
    let fresh_token_b = fresh_b.token.to_owned();

    let gate = CommandGate::from_verified_journal(
        GAME.into(),
        std::io::BufReader::new(fs::File::open(dir.join("commands.jsonl")).unwrap()),
    )
    .unwrap();
    let view_b = CommandView {
        revision: 1,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some("D2"),
        capability: Some(&fresh_token_b),
        legal_action_ids: &["pass"],
    };
    match gate.admit("pilot:A", &env_a, &view_b) {
        CommandAdmission::Replay(receipt) => {
            assert!(receipt.replayed);
            assert_eq!(receipt.state_revision, 1);
            assert_eq!(receipt.event_ids, vec![1, 2]);
        }
        _ => panic!("expected idempotent replay of committed command"),
    }
    let mut conflict_body = env_a_body.clone();
    conflict_body["decision_id"] = json!("D2");
    let conflict_env = CommandEnvelope::decode(&serde_json::to_vec(&conflict_body).unwrap()).unwrap();
    match gate.admit("pilot:A", &conflict_env, &view_b) {
        CommandAdmission::Reject { receipt, .. } => {
            assert_eq!(receipt.code, "idempotency_conflict");
        }
        _ => panic!("expected idempotency conflict"),
    }
    for (cmd_id, decision_id, rev, cap, action, in_game, expected_code) in [
        ("cmd-stale-dec", "D1", 1, fresh_token_b.as_str(), "pass", true, "stale_decision"),
        ("cmd-stale-rev", "D2", 0, fresh_token_b.as_str(), "pass", true, "stale_view"),
        ("cmd-stale-cap", "D2", 1, pre_reopen_token_b.as_str(), "pass", true, "unauthorized_capability"),
        ("cmd-stale-act", "D2", 1, fresh_token_b.as_str(), "cast:c1", true, "stale_action"),
        ("cmd-elim-seat", "D2", 1, fresh_token_b.as_str(), "pass", false, "player_not_active"),
    ] {
        let env = CommandEnvelope::decode(
            &serde_json::to_vec(&json!({
                "protocol_version": "3.0", "game_id": GAME, "command_id": cmd_id,
                "decision_id": decision_id, "action_id": action, "capability": cap,
                "expected_view_revision": rev, "choices": {}
            }))
            .unwrap(),
        )
        .unwrap();
        let view = CommandView {
            revision: 1,
            lifecycle: GameLifecycle::InProgress,
            player_in_game: Some(in_game),
            pending_decision_id: Some("D2"),
            capability: Some(&fresh_token_b),
            legal_action_ids: &["pass"],
        };
        match gate.admit("pilot:B", &env, &view) {
            CommandAdmission::Reject { receipt, .. } => {
                assert_eq!(receipt.code, expected_code, "{cmd_id}");
            }
            _ => panic!("expected rejection for {cmd_id}"),
        }
    }

    // Stale turn and unknown choice rejected before mutation.
    let stale_turn_env = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-b-stale",
            "decision_id": "D2", "action_id": "pass", "capability": fresh_token_b,
            "expected_view_revision": 1, "choices": {"pass_turn_sequence": 0}
        }))
        .unwrap(),
    )
    .unwrap();
    assert!(matches!(
        PreparedPriorityPass::prepare(&reopened, &reopened_decisions, "pilot:B", &stale_turn_env, LIVE),
        Err(PrioritySubmissionError::StaleTurn)
    ));

    // Advance B with C auto-passed to D (D3), commit, and reopen.
    let env_b = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-b-2",
            "decision_id": "D2", "action_id": "pass", "capability": fresh_token_b,
            "expected_view_revision": 1, "choices": {}
        }))
        .unwrap(),
    )
    .unwrap();
    let prepared_b =
        PreparedPriorityPass::prepare(&reopened, &reopened_decisions, "pilot:B", &env_b, LIVE)
            .unwrap();
    let cont_b = prepared_b
        .continue_round(1, |cursor| {
            Ok(make_read(
                cursor.seat,
                cursor.revision,
                cursor.event_sequence,
                cursor.opportunity_sequence,
                cursor.seat != "C",
            ))
        })
        .unwrap();
    assert_eq!(cont_b.windows.len(), 2);
    assert_eq!(cont_b.windows[0].outcome, WindowOutcome::PassOnlyAutoPass);
    assert_eq!(cont_b.windows[1].outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(cont_b.passes, ["A", "B", "C"]);
    let stage_b = prepared_b.stage_priority_handoff(&reopened, &cont_b).unwrap();
    let journals_b = prepared_b
        .stage_priority_journals(
            &reopened,
            &stage_b,
            &PriorityJournalContext {
                prior_commands: 1,
                prior_decisions: 1,
                semantics_fingerprint: FINGERPRINT.into(),
                priority_window_holds: BTreeMap::new(),
                rejected_attempts: 0,
                observation: Default::default(),
            },
        )
        .unwrap();
    let manifest_b = serde_json::to_vec(&json!({
        "schema_version": 3, "game_id": GAME,
        "final_state_hash": stage_b.checkpoint.state_hash,
        "status": "in_progress", "semantics_fingerprint": FINGERPRINT,
    }))
    .unwrap();
    reopened_record
        .commit_priority_handoff(&stage_b, &journals_b, &manifest_b)
        .unwrap();
    let final_cp = reopened_record.read_verified_checkpoint().unwrap();
    assert_eq!(final_cp.revision(), 2);
    assert_eq!(final_cp.state_member("priority_player").unwrap().get(), "\"D\"");
    assert_eq!(
        final_cp.state_member("priority_passes").unwrap().get(),
        "[\"A\",\"B\",\"C\"]"
    );
}
