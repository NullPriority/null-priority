use _np_rules_native::priority::{PriorityFollowup, PriorityRound};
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
    use _np_rules_native::priority::PriorityPassError;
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

fn synthetic_sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn write_synthetic_game(
    root: &std::path::Path,
    game_id: &str,
    state: &Value,
    status: &str,
) {
    let dir = root.join(game_id);
    fs::create_dir_all(&dir).unwrap();
    let hash = synthetic_sha256_hex(&serde_json::to_vec(state).unwrap());
    let manifest = serde_json::json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
        "status": status,
        "semantics_fingerprint": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    });
    let checkpoint = serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": state,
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
        let path = dir.join(journal);
        if !path.exists() {
            fs::write(path, b"").unwrap();
        }
    }
}

fn synthetic_frame(
    seat: &str,
    revision: u64,
    event_sequence: u64,
    opportunity_sequence: u64,
    turn_sequence: u64,
    held: bool,
    auto_pass_empty: bool,
    stack: Value,
    yield_policy: Value,
) -> null_priority_game_api::PriorityFrame {
    serde_json::from_value(serde_json::json!({
        "seat": seat,
        "revision": revision,
        "event_sequence": event_sequence,
        "opportunity_sequence": opportunity_sequence,
        "turn_sequence": turn_sequence,
        "step_occurrence": 3,
        "priority_epoch": 1,
        "active_player": "A",
        "phase": "precombat_main",
        "step": "main",
        "held": held,
        "auto_pass_empty": auto_pass_empty,
        "manual_main": false,
        "special_actions": false,
        "shared_rooms": false,
        "land_plays_remaining": 0,
        "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
        "stack": stack,
        "yield_policy": yield_policy,
        "optimization": {},
    }))
    .unwrap()
}

#[test]
fn priority_window_execution_covers_pending_holds_manual_main_and_group_decision() {
    use _np_rules_native::priority::window::{
        ActivationWaiver, Disposition, HoldSettings, HoldStop, IssueReason, ManualMain, NextTurn,
        OfferFact, OfferMeaning, PassTurn, RequestError, WindowBoundary, WindowError, WindowFacts,
        WindowPolicies, WindowRules, YieldInput, plan_window,
    };
    use _np_rules_native::priority::yield_policy::{
        ChangeEpochs, ControlScope, OpenGrant, Step, TurnClock, WindowTime, YieldWindow,
    };

    let scope = |seat: &'static str| ControlScope {
        seat,
        actor: seat,
        timeline_generation: 1,
        occupant_generation: 1,
        control_generation: 1,
    };
    let time_at = |rev: u64, ev: u64, turn_sequence: u64, step: Step| WindowTime {
        revision: rev,
        event_sequence: ev,
        opportunity_sequence: 1,
        turn: TurnClock {
            turn_sequence,
            step_occurrence: 1,
            step,
        },
        priority_epoch: 1,
    };
    let position_for = |seat: &'static str, active: &'static str, time: WindowTime| YieldWindow {
        scope: scope(seat),
        time,
        active_player: Some(active),
        holder_on_active_turn: seat == active,
        epochs: ChangeEpochs::default(),
        land_plays_remaining: 0,
        action_signature: &0u8,
        stack_signature: &0u8,
    };
    let pass_only: [OfferFact<&str, &str>; 1] = [OfferFact {
        id: "pass",
        meaning: OfferMeaning::Pass,
    }];

    // Pending decision is kept intact rather than consumed by auto-pass.
    let grant = OpenGrant {
        scope: scope("A"),
        decision: 77u64,
        active_player: Some("A"),
        issued_at: time_at(2, 4, 1, Step::PrecombatMain),
    };
    let kept = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Pending(&grant),
            position: position_for("A", "A", time_at(2, 5, 1, Step::PrecombatMain)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: true,
                manual_main: ManualMain::Disabled,
            },
            holds: None,
            yielded: YieldInput::None,
        },
    )
    .unwrap();
    assert_eq!(kept.outcome, Disposition::KeepDecision(77));
    assert_eq!(kept.yield_invalidation, None);
    assert!(!kept.matched_hold);

    // Pending grant rejects a mismatched seat and a grant from a future event.
    let foreign_err = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Pending(&grant),
            position: position_for("B", "A", time_at(2, 5, 1, Step::PrecombatMain)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules::default(),
            holds: None,
            yielded: YieldInput::None,
        },
    )
    .err();
    assert_eq!(
        foreign_err,
        Some(WindowError::StaleGrant(RequestError::ForeignPilot))
    );
    let future_err = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Pending(&grant),
            position: position_for("A", "A", time_at(2, 3, 1, Step::PrecombatMain)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules::default(),
            holds: None,
            yielded: YieldInput::None,
        },
    )
    .err();
    assert_eq!(
        future_err,
        Some(WindowError::StaleGrant(RequestError::StaleWindow))
    );

    // Multi-member group decisions cannot be waived by scalar policies.
    let group = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::<&str, ()>::Ready {
                members: &["A", "B"],
            },
            position: position_for("A", "A", time_at(2, 4, 1, Step::PrecombatMain)),
            active_turn_members: &["A", "B"],
            next_turn: NextTurn::Known(&["C"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: true,
                manual_main: ManualMain::Hold,
            },
            holds: None,
            yielded: YieldInput::None,
        },
    )
    .unwrap();
    assert_eq!(group.outcome, Disposition::Issue(IssueReason::GroupDecision));
    assert!(group.manual_active_main);

    // Explicit step hold and BeforeOwnTurn override auto-pass.
    let combat_hold = HoldSettings {
        scope: scope("B"),
        preserve_empty: false,
        stops: vec![HoldStop::Step(Step::BeginningCombat), HoldStop::BeforeOwnTurn],
        seat_stops: Vec::new(),
        pass_turn: None,
    };
    let held_combat = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
            position: position_for("B", "A", time_at(3, 6, 1, Step::BeginningCombat)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["C"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: true,
                manual_main: ManualMain::Disabled,
            },
            holds: Some(&combat_hold),
            yielded: YieldInput::None,
        },
    )
    .unwrap();
    assert_eq!(held_combat.outcome, Disposition::Issue(IssueReason::HeldStop));
    assert!(held_combat.matched_hold);

    let held_end = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
            position: position_for("B", "A", time_at(3, 7, 1, Step::End)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: true,
                manual_main: ManualMain::Disabled,
            },
            holds: Some(&combat_hold),
            yielded: YieldInput::None,
        },
    )
    .unwrap();
    assert_eq!(held_end.outcome, Disposition::Issue(IssueReason::HeldStop));
    assert!(held_end.matched_hold);

    // Manual main, unknown offer, meaningful offer, and explicit pass.
    let manual_main = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::<&str, ()>::Ready { members: &["A"] },
            position: position_for("A", "A", time_at(4, 8, 1, Step::PrecombatMain)),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: true,
                manual_main: ManualMain::Hold,
            },
            holds: None,
            yielded: YieldInput::None,
        },
    )
    .unwrap();
    assert_eq!(
        manual_main.outcome,
        Disposition::Issue(IssueReason::ManualMain)
    );
    assert!(manual_main.manual_active_main);

    let unknown_offers: [OfferFact<&str, &str>; 2] = [
        OfferFact {
            id: "pass",
            meaning: OfferMeaning::Pass,
        },
        OfferFact {
            id: "special:?",
            meaning: OfferMeaning::Unknown,
        },
    ];
    assert_eq!(
        plan_window(
            &WindowFacts {
                boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
                position: position_for("B", "A", time_at(4, 8, 1, Step::Upkeep)),
                active_turn_members: &["A"],
                next_turn: NextTurn::Known(&["B"]),
                stack_waiting: false,
                offers: &unknown_offers,
            },
            WindowPolicies {
                rules: WindowRules {
                    auto_pass_empty: true,
                    manual_main: ManualMain::Disabled,
                },
                holds: None,
                yielded: YieldInput::None,
            },
        )
        .unwrap()
        .outcome,
        Disposition::Issue(IssueReason::UnknownOffer)
    );

    let meaningful_offers: [OfferFact<&str, &str>; 2] = [
        OfferFact {
            id: "pass",
            meaning: OfferMeaning::Pass,
        },
        OfferFact {
            id: "cast:bolt",
            meaning: OfferMeaning::Meaningful,
        },
    ];
    assert_eq!(
        plan_window(
            &WindowFacts {
                boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
                position: position_for("B", "A", time_at(4, 8, 1, Step::Upkeep)),
                active_turn_members: &["A"],
                next_turn: NextTurn::Known(&["B"]),
                stack_waiting: false,
                offers: &meaningful_offers,
            },
            WindowPolicies {
                rules: WindowRules {
                    auto_pass_empty: true,
                    manual_main: ManualMain::Disabled,
                },
                holds: None,
                yielded: YieldInput::None,
            },
        )
        .unwrap()
        .outcome,
        Disposition::Issue(IssueReason::MeaningfulOffer)
    );

    assert_eq!(
        plan_window(
            &WindowFacts {
                boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
                position: position_for("B", "A", time_at(4, 8, 1, Step::Upkeep)),
                active_turn_members: &["A"],
                next_turn: NextTurn::Known(&["B"]),
                stack_waiting: false,
                offers: &pass_only,
            },
            WindowPolicies {
                rules: WindowRules {
                    auto_pass_empty: false,
                    manual_main: ManualMain::Disabled,
                },
                holds: None,
                yielded: YieldInput::None,
            },
        )
        .unwrap()
        .outcome,
        Disposition::Issue(_np_rules_native::priority::window::IssueReason::ExplicitPass)
    );

    // Waived activation skips the window; confirmed return concedes on own turn.
    let waived_offers: [OfferFact<&str, &str>; 2] = [
        OfferFact {
            id: "pass",
            meaning: OfferMeaning::Pass,
        },
        OfferFact {
            id: "act:1",
            meaning: OfferMeaning::WaivableActivation("act:1"),
        },
    ];
    let waived_holds = HoldSettings {
        scope: scope("B"),
        preserve_empty: false,
        stops: Vec::new(),
        seat_stops: Vec::new(),
        pass_turn: Some(PassTurn {
            resume_after_turn: 1,
            concede_on_return: true,
            activation_waiver: Some(ActivationWaiver {
                turn_sequence: 1,
                offers: vec!["act:1"],
            }),
        }),
    };
    assert_eq!(
        plan_window(
            &WindowFacts {
                boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
                position: position_for("B", "A", time_at(5, 9, 1, Step::Upkeep)),
                active_turn_members: &["A"],
                next_turn: NextTurn::Known(&["B"]),
                stack_waiting: false,
                offers: &waived_offers,
            },
            WindowPolicies {
                rules: WindowRules {
                    auto_pass_empty: false,
                    manual_main: ManualMain::Disabled,
                },
                holds: Some(&waived_holds),
                yielded: YieldInput::None,
            },
        )
        .unwrap()
        .outcome,
        Disposition::WaivedActivations
    );
    assert_eq!(
        plan_window(
            &WindowFacts {
                boundary: WindowBoundary::<&str, ()>::Ready { members: &["B"] },
                position: position_for("B", "B", time_at(6, 12, 2, Step::Upkeep)),
                active_turn_members: &["B"],
                next_turn: NextTurn::Known(&["C"]),
                stack_waiting: false,
                offers: &pass_only,
            },
            WindowPolicies {
                rules: WindowRules::default(),
                holds: Some(&waived_holds),
                yielded: YieldInput::None,
            },
        )
        .unwrap()
        .outcome,
        Disposition::DeferredConcession
    );
}

#[test]
fn priority_auto_pass_skips_pass_only_seats_and_stops_at_meaningful_or_held_seat() {
    use null_priority_game_api::{
        CommandEnvelope, GameRecordDirectory, PreparedPriorityPass, PriorityControl,
        PriorityDecisions, PriorityIssue, PriorityJournalContext, PriorityWindowRead,
        WindowOutcome, plan_priority_window,
    };
    use serde_json::{json, value::to_raw_value};
    use std::collections::BTreeMap;

    const GAME: &str = "autopass-4p-001";
    const FP: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    // Direct planner check: pass + ordinary mana auto-passes; non-mana ability stops.
    let mana_only_offers = to_raw_value(&json!({
        "actions": [
            {"id": "pass", "action": "pass"},
            {"id": "activate:m1:tap", "action": "activate", "kind": "mana", "source": "m1", "ability": "tap"}
        ],
        "mana_abilities": [{"s": "m1", "a": "tap"}]
    }))
    .unwrap();
    let ability_offers = to_raw_value(&json!({
        "actions": [
            {"id": "pass", "action": "pass"},
            {"id": "activate:e1:ping", "action": "activate", "kind": "activate", "source": "e1", "ability": "ping"}
        ],
        "abilities": [{"s": "e1", "a": "ping"}]
    }))
    .unwrap();
    let empty_decisions = PriorityDecisions::new(0);
    let base_frame = synthetic_frame("B", 1, 2, 0, 1, false, true, json!([]), json!({"mode": "none"}));
    assert_eq!(
        plan_priority_window(&base_frame, &mana_only_offers, LIVE, &empty_decisions)
            .unwrap()
            .outcome,
        WindowOutcome::PassOnlyAutoPass
    );
    assert_eq!(
        plan_priority_window(&base_frame, &ability_offers, LIVE, &empty_decisions)
            .unwrap()
            .outcome,
        WindowOutcome::PilotTaskIssued
    );

    // Full 4-player durable handoff: A passes, B auto-passes (pass-only), C stops (cast offer).
    let temp = tempfile::tempdir().unwrap();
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
    write_synthetic_game(temp.path(), GAME, &state, "created");
    let mut record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let before = record.read_verified_checkpoint().unwrap();
    let token_a = decisions.grant_for("pilot:A", LIVE).unwrap().token.to_owned();
    let env_a = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-auto-a-1",
            "decision_id": "D1", "action_id": "pass", "capability": token_a,
            "expected_view_revision": 0, "choices": {}
        }))
        .unwrap(),
    )
    .unwrap();
    let prepared = PreparedPriorityPass::prepare(&before, &decisions, "pilot:A", &env_a, LIVE).unwrap();
    let cont = prepared
        .continue_round(0, |cursor| {
            let offers = if cursor.seat == "C" {
                to_raw_value(&json!({
                    "actions": [
                        {"id": "pass", "action": "pass"},
                        {"id": "cast:c1", "action": "cast", "kind": "cast"}
                    ],
                    "cast": ["c1"]
                }))
                .unwrap()
            } else {
                mana_only_offers.clone()
            };
            Ok(PriorityWindowRead {
                frame: synthetic_frame(
                    cursor.seat,
                    cursor.revision,
                    cursor.event_sequence,
                    cursor.opportunity_sequence,
                    1,
                    false,
                    true,
                    json!([]),
                    json!({"mode": "none"}),
                ),
                offers,
                controller: None,
            })
        })
        .unwrap();
    assert_eq!(cont.windows.len(), 2);
    assert_eq!(cont.windows[0].seat, "B");
    assert_eq!(cont.windows[0].outcome, WindowOutcome::PassOnlyAutoPass);
    assert!(cont.windows[0].opportunity.get("decision_id").is_none());
    assert_eq!(cont.windows[1].seat, "C");
    assert_eq!(cont.windows[1].outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(cont.windows[1].opportunity["decision_id"], "D2");
    assert_eq!(cont.passes, ["A", "B"]);

    let staged = prepared.stage_priority_handoff(&before, &cont).unwrap();
    let journals = prepared
        .stage_priority_journals(
            &before,
            &staged,
            &PriorityJournalContext {
                prior_commands: 0,
                prior_decisions: 0,
                semantics_fingerprint: FP.into(),
                priority_window_holds: BTreeMap::new(),
                rejected_attempts: 0,
                observation: Default::default(),
            },
        )
        .unwrap();
    let manifest = serde_json::to_vec(&json!({
        "schema_version": 3, "game_id": GAME,
        "final_state_hash": staged.checkpoint.state_hash,
        "status": "in_progress", "semantics_fingerprint": FP,
    }))
    .unwrap();
    record
        .commit_priority_handoff(&staged, &journals, &manifest)
        .unwrap();
    drop(record);

    let reopened = GameRecordDirectory::open(temp.path(), GAME)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(reopened.revision(), 1);
    assert_eq!(reopened.state_member("priority_player").unwrap().get(), "\"C\"");
    assert_eq!(
        reopened.state_member("priority_passes").unwrap().get(),
        "[\"A\",\"B\"]"
    );
    assert_eq!(
        reopened.state_member("opportunity_sequence").unwrap().get(),
        "2"
    );
    let reopened_decisions = PriorityDecisions::from_checkpoint(&reopened, LIVE).unwrap();
    assert_eq!(
        reopened_decisions.grant_for("pilot:C", LIVE).unwrap().decision_id,
        "D2"
    );
    assert!(reopened_decisions.grant_for("pilot:B", LIVE).is_none());
}

#[test]
fn active_yield_lifetime_expiry_across_cold_restore() {
    use _np_rules_native::priority::window::{
        Disposition, ManualMain, NextTurn, OfferFact, OfferMeaning, WindowBoundary, WindowFacts,
        WindowPolicies, WindowRules, YieldInput, plan_window,
    };
    use _np_rules_native::priority::yield_policy::{
        ChangeEpochs, ControlScope, OpenGrant, Phase, Step, TurnClock, WindowTime, YieldConsent,
        YieldError, YieldInvalidation, YieldMode, YieldPolicy, YieldStop, YieldStopStep,
        YieldWindow,
    };
    use null_priority_game_api::{
        GameRecordDirectory, PriorityControl, PriorityDecisions, PriorityWindowPlanError,
        WindowOutcome, plan_priority_window,
    };
    use serde_json::{json, value::to_raw_value};

    const GAME: &str = "yield-cold-restore-001";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    let scope = ControlScope {
        seat: "B",
        actor: "B",
        timeline_generation: 1,
        occupant_generation: 1,
        control_generation: 1,
    };
    let issued_at = WindowTime {
        revision: 1,
        event_sequence: 2,
        opportunity_sequence: 1,
        turn: TurnClock {
            turn_sequence: 1,
            step_occurrence: 3,
            step: Step::PrecombatMain,
        },
        priority_epoch: 1,
    };
    let installed_at = WindowTime {
        revision: 2,
        event_sequence: 2,
        opportunity_sequence: 1,
        turn: issued_at.turn,
        priority_epoch: 1,
    };
    let issuer = OpenGrant {
        scope,
        decision: 1u64,
        active_player: Some("A"),
        issued_at,
    };
    let action_sig = [0x11u8; 32];
    let stack_sig = [0x22u8; 32];
    let install_window = YieldWindow {
        scope,
        time: installed_at,
        active_player: Some("A"),
        holder_on_active_turn: false,
        epochs: ChangeEpochs::default(),
        land_plays_remaining: 0,
        action_signature: &action_sig,
        stack_signature: &stack_sig,
    };
    let issued = YieldConsent::issue(
        issuer,
        &install_window,
        YieldMode::UntilPublicChange,
        Some(YieldStop {
            phase: Phase::Combat,
            step: Some(YieldStopStep::EitherCombatDamage),
        }),
        "until-turn-3".into(),
    )
    .unwrap();
    let mut persisted_policy = issued.policy().clone();
    persisted_policy.expires_turn_sequence = Some(3);
    // Validate lifetime policy immediately before cold persistence.
    let active_consent =
        YieldConsent::from_restored(issuer, installed_at, persisted_policy, &install_window)
            .unwrap();
    assert_eq!(
        active_consent.policy().expires_turn_sequence,
        Some(3)
    );
    drop(active_consent);

    // Persist checkpoint with both typed consent stamps and legacy wire policy, then cold-reopen.
    let temp = tempfile::tempdir().unwrap();
    let empty_stack_hash = synthetic_sha256_hex(b"[]");
    let empty_actions_hash =
        synthetic_sha256_hex(br#"{"actions":[],"algorithm":"meaningful-action-signature/v1"}"#);
    let legacy_policy = json!({
        "mode": "until_public_change",
        "stack_signature": empty_stack_hash,
        "action_signature": empty_actions_hash,
        "created_land_plays_remaining": 0,
        "expires_turn_sequence": 3,
    });
    let state = json!({
        "game_id": GAME, "revision": 2, "event_sequence": 2,
        "turn_sequence": 2, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": 3, "priority_epoch": 1,
        "turn_order": ["A", "B", "C", "D"], "priority_player": "B", "priority_passes": ["A"],
        "players": {
            "A": {"in_game": true, "yield_policy": {"mode": "none"}},
            "B": {"in_game": true, "yield_policy": legacy_policy},
            "C": {"in_game": true, "yield_policy": {"mode": "none"}},
            "D": {"in_game": true, "yield_policy": {"mode": "none"}}
        },
        "yield_stamp": {
            "created_revision": 2,
            "created_event_sequence": 2,
            "created_opportunity_sequence": 1,
            "created_turn_sequence": 1,
            "created_step_occurrence": 3,
            "created_priority_epoch": 1,
            "expires_turn_sequence": 3,
            "stop_phase": "combat",
            "stop_step": "either_combat_damage",
            "note": "until-turn-3"
        },
        "stack": [], "events": [], "capabilities": {}, "action_opportunities": [],
    });
    write_synthetic_game(temp.path(), GAME, &state, "in_progress");
    drop(issued);

    // Cold restore from disk.
    let reopened = GameRecordDirectory::open(temp.path(), GAME)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    let stamp: Value = serde_json::from_str(reopened.state_member("yield_stamp").unwrap().get()).unwrap();
    let restored_policy = YieldPolicy {
        mode: YieldMode::UntilPublicChange,
        created_revision: stamp["created_revision"].as_u64().unwrap(),
        created_event_sequence: stamp["created_event_sequence"].as_u64().unwrap(),
        created_turn_sequence: stamp["created_turn_sequence"].as_u64().unwrap(),
        created_priority_epoch: stamp["created_priority_epoch"].as_u64().unwrap(),
        created_active_player: Some("A"),
        created_phase: Some(Phase::PrecombatMain),
        created_step: Some(Step::PrecombatMain),
        created_land_plays_remaining: Some(0),
        action_signature: Some(action_sig),
        stack_signature: Some(stack_sig),
        expires_turn_sequence: stamp["expires_turn_sequence"].as_u64(),
        stop_phase: Some(Phase::Combat),
        stop_step: Some(YieldStopStep::EitherCombatDamage),
        note: stamp["note"].as_str().unwrap().into(),
        ..YieldPolicy::default()
    };
    let restored =
        YieldConsent::from_restored(issuer, installed_at, restored_policy.clone(), &install_window)
            .unwrap();

    let pass_only: [OfferFact<&str, &str>; 1] = [OfferFact {
        id: "pass",
        meaning: OfferMeaning::Pass,
    }];
    let window_at = |turn_seq: u64, occ: u64, step: Step, rev: u64, ev: u64| YieldWindow {
        scope,
        time: WindowTime {
            revision: rev,
            event_sequence: ev,
            opportunity_sequence: 3,
            turn: TurnClock {
                turn_sequence: turn_seq,
                step_occurrence: occ,
                step,
            },
            priority_epoch: 2,
        },
        active_player: Some("A"),
        holder_on_active_turn: false,
        epochs: ChangeEpochs::default(),
        land_plays_remaining: 0,
        action_signature: &action_sig,
        stack_signature: &stack_sig,
    };

    // Before expiry and before stop: consented yield holds after cold restore.
    let before_expiry = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Ready { members: &["B"] },
            position: window_at(2, 1, Step::DeclareBlockers, 4, 6),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules::default(),
            holds: None,
            yielded: YieldInput::Current(&restored),
        },
    )
    .unwrap();
    assert_eq!(before_expiry.outcome, Disposition::ConsentedYield);
    assert_eq!(before_expiry.yield_invalidation, None);

    // EitherCombatDamage stop fires on both first_strike_damage and combat_damage.
    for (occ, step) in [(2, Step::FirstStrikeDamage), (3, Step::CombatDamage)] {
        let stop_plan = plan_window(
            &WindowFacts {
                boundary: WindowBoundary::Ready { members: &["B"] },
                position: window_at(2, occ, step, 5, 7),
                active_turn_members: &["A"],
                next_turn: NextTurn::Known(&["B"]),
                stack_waiting: false,
                offers: &pass_only,
            },
            WindowPolicies {
                rules: WindowRules::default(),
                holds: None,
                yielded: YieldInput::Current(&restored),
            },
        )
        .unwrap();
        assert_eq!(stop_plan.yield_invalidation, Some(YieldInvalidation::Phase));
    }

    // At turn 3, explicit lifetime expiry triggers TurnExpired and stops auto-yielding.
    let expired_plan = plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Ready { members: &["B"] },
            position: window_at(3, 1, Step::Upkeep, 6, 10),
            active_turn_members: &["A"],
            next_turn: NextTurn::Known(&["B"]),
            stack_waiting: false,
            offers: &pass_only,
        },
        WindowPolicies {
            rules: WindowRules {
                auto_pass_empty: false,
                manual_main: ManualMain::Disabled,
            },
            holds: None,
            yielded: YieldInput::Current(&restored),
        },
    )
    .unwrap();
    assert_eq!(
        expired_plan.yield_invalidation,
        Some(YieldInvalidation::TurnExpired)
    );
    assert_eq!(
        expired_plan.outcome,
        Disposition::Issue(_np_rules_native::priority::window::IssueReason::ExplicitPass)
    );

    // Tampered non-future expiry and backwards step occurrence fail restore validation.
    let mut non_future = restored_policy;
    non_future.expires_turn_sequence = Some(1);
    assert_eq!(
        YieldConsent::from_restored(issuer, installed_at, non_future, &install_window).err(),
        Some(YieldError::BadStop)
    );
    assert_eq!(
        restored.validate_restored(&window_at(1, 2, Step::PrecombatMain, 2, 2)).err(),
        Some(YieldError::StaleClock)
    );

    // Legacy planner also refuses to silently ignore expired turn_sequence after cold reopen.
    let players: Value = serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    let pass_offers = to_raw_value(&json!({"actions": [{"id": "pass", "action": "pass"}]})).unwrap();
    let decisions = PriorityDecisions::new(0);
    let mut frame = synthetic_frame(
        "B",
        2,
        2,
        0,
        2,
        false,
        false,
        json!([]),
        players["B"]["yield_policy"].clone(),
    );
    assert_eq!(
        plan_priority_window(&frame, &pass_offers, LIVE, &decisions)
            .unwrap()
            .outcome,
        WindowOutcome::SafeYield
    );
    frame.turn_sequence = 3;
    assert!(matches!(
        plan_priority_window(&frame, &pass_offers, LIVE, &decisions),
        Err(PriorityWindowPlanError::InvalidPolicy)
    ));
    frame.turn_sequence = 2;
    frame.epochs.public = 1;
    let cleared = plan_priority_window(&frame, &pass_offers, LIVE, &decisions).unwrap();
    assert_eq!(cleared.yield_invalidation, Some("public_change"));
    assert_eq!(
        serde_json::from_str::<Value>(cleared.yield_policy.get()).unwrap()["mode"],
        "none"
    );
}

#[test]
fn post_resolution_priority_retention_and_stack_round_handoff() {
    use null_priority_game_api::{
        CommandEnvelope, DecisionError, GameRecordDirectory, PreparedPriorityPass,
        PriorityControl, PriorityDecisions, PriorityIssue, PriorityWindow, PriorityWindowRead,
    };
    use serde_json::{json, value::to_raw_value};

    const GAME: &str = "post-res-4p-001";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    let stack_item = json!({
        "ref": "S1",
        "kind": "spell",
        "controller": "C",
        "label": "Shock",
        "source_object_id": "O1",
        "card_object_id": "C1",
        "semantic_key": "shock",
        "targets": [],
        "modes": [],
        "x_value": null,
    });
    let stack_cp = four_player_checkpoint(
        Some("C"),
        &[],
        None,
        json!({"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}}),
        json!([stack_item]),
        None,
    );
    let mut stack_window = PriorityWindow::from_checkpoint(&stack_cp).unwrap();
    for (actor, next) in [("C", "D"), ("D", "A"), ("A", "B")] {
        assert_eq!(
            stack_window.pass(actor, false).unwrap().followup,
            PriorityFollowup::GivePriority(next.into())
        );
    }
    assert_eq!(
        stack_window.pass("B", false).unwrap().followup,
        PriorityFollowup::ResolveStack
    );
    assert_eq!(stack_window.round().seat(), None);
    assert!(stack_window.round().passes().is_empty());

    // Terminal ResolveStack pass cannot be committed through ordinary priority handoff.
    let temp = tempfile::tempdir().unwrap();
    let mut term_decisions = PriorityDecisions::new(0);
    let hints = to_raw_value(&json!({
        "stack": [{"id": "S1", "label": "Shock", "controller": "C"}],
        "legal": {"actions": [{"id": "pass", "action": "pass"}]},
        "yield_modes": ["none"]
    }))
    .unwrap();
    term_decisions
        .issue(PriorityIssue {
            actor: "B",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: hints,
            control: LIVE,
        })
        .unwrap();
    let term_state = json!({
        "game_id": GAME, "revision": 0, "priority_player": "B",
        "priority_passes": ["C", "D", "A"],
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
        "event_sequence": 0, "turn_sequence": 1, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": 3, "priority_epoch": 1,
        "combat": {}, "stack": [stack_item], "events": [], "capabilities": {},
        "pending_decision": term_decisions.pending(), "ref_counters": {"decision": term_decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    write_synthetic_game(temp.path(), GAME, &term_state, "in_progress");
    let term_cp = GameRecordDirectory::open(temp.path(), GAME)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    let tok_b = term_decisions.grant_for("pilot:B", LIVE).unwrap().token.to_owned();
    let env_b = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-resolve-b",
            "decision_id": "D1", "action_id": "pass", "capability": tok_b,
            "expected_view_revision": 0, "choices": {}
        }))
        .unwrap(),
    )
    .unwrap();
    let prepared_b =
        PreparedPriorityPass::prepare(&term_cp, &term_decisions, "pilot:B", &env_b, LIVE).unwrap();
    assert_eq!(prepared_b.followup, PriorityFollowup::ResolveStack);
    let cont_b = prepared_b
        .continue_round(0, |_| -> std::io::Result<PriorityWindowRead> {
            panic!("ResolveStack must not open an ordinary seat window");
        })
        .unwrap();
    assert_eq!(cont_b.stop, PriorityFollowup::ResolveStack);
    assert!(prepared_b.stage_priority_handoff(&term_cp, &cont_b).is_err());

    // After stack resolution settles, active player A retains post-resolution priority across cold reopen.
    let mut retained_decisions = PriorityDecisions::new(4);
    retained_decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 5,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}, {"id": "concede", "action": "concede"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: LIVE,
        })
        .unwrap();
    let retained_state = json!({
        "game_id": "post-res-retained-001", "revision": 5, "priority_player": "A", "priority_passes": [],
        "post_resolution_priority_version": 1, "post_resolution_priority_seat": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
        "event_sequence": 12, "turn_sequence": 1, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": 3, "priority_epoch": 2,
        "combat": {}, "stack": [], "events": [], "capabilities": {},
        "pending_decision": retained_decisions.pending(), "ref_counters": {"decision": retained_decisions.counter()},
        "opportunity_sequence": 4, "action_opportunities": [],
    });
    write_synthetic_game(temp.path(), "post-res-retained-001", &retained_state, "in_progress");
    let retained_cp = GameRecordDirectory::open(temp.path(), "post-res-retained-001")
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(
        retained_cp
            .state_member("post_resolution_priority_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        retained_cp
            .state_member("post_resolution_priority_seat")
            .unwrap()
            .get(),
        "\"A\""
    );
    let mut restored_decisions = PriorityDecisions::from_checkpoint(&retained_cp, LIVE).unwrap();
    for other in ["pilot:B", "pilot:C", "pilot:D", "spectator"] {
        assert!(restored_decisions.grant_for(other, LIVE).is_none());
    }
    let grant_a_token = restored_decisions
        .grant_for("pilot:A", LIVE)
        .unwrap()
        .token
        .to_owned();
    let empty_payload = to_raw_value(&json!({})).unwrap();
    assert_eq!(
        restored_decisions
            .respond_and_close("pilot:B", &grant_a_token, "pass", &empty_payload, LIVE)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    let mut retained_window = PriorityWindow::from_checkpoint(&retained_cp).unwrap();
    assert_eq!(retained_window.round().seat(), Some("A"));
    assert_eq!(
        retained_window.pass("A", false).unwrap().followup,
        PriorityFollowup::GivePriority("B".into())
    );
    assert_eq!(
        restored_decisions
            .respond_and_close("pilot:A", &grant_a_token, "pass", &empty_payload, LIVE)
            .unwrap()
            .id(),
        "D5"
    );
}

#[test]
fn concession_and_elimination_resume_in_four_player_pod() {
    use _np_rules_native::priority::PriorityPassError;
    use null_priority_game_api::{
        DecisionError, GameRecordDirectory, PriorityControl, PriorityDecisions, PriorityIssue,
        PriorityWindow,
    };
    use serde_json::{json, value::to_raw_value};

    let temp = tempfile::tempdir().unwrap();

    // Seat B conceded mid-round after A passed; priority resumes at C with B excluded.
    let mut resume_decisions = PriorityDecisions::new(2);
    let live_ctrl = PriorityControl {
        actor_in_game: true,
        controller: None,
    };
    resume_decisions
        .issue(PriorityIssue {
            actor: "C",
            revision: 4,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}, {"id": "concede", "action": "concede"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: live_ctrl,
        })
        .unwrap();
    let single_elim_state = json!({
        "game_id": "concede-resume-4p-001", "revision": 4,
        "priority_player": "C", "priority_passes": ["A", "B"],
        "priority_concession_resume_from": "B",
        "eliminated_players": ["B"],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true},
            "B": {"in_game": false},
            "C": {"in_game": true},
            "D": {"in_game": true}
        },
        "event_sequence": 9, "turn_sequence": 1, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": 3, "priority_epoch": 2,
        "combat": {}, "stack": [], "events": [], "capabilities": {},
        "pending_decision": resume_decisions.pending(), "ref_counters": {"decision": resume_decisions.counter()},
        "opportunity_sequence": 3, "action_opportunities": [],
    });
    write_synthetic_game(temp.path(), "concede-resume-4p-001", &single_elim_state, "in_progress");
    let cp = GameRecordDirectory::open(temp.path(), "concede-resume-4p-001")
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(
        cp.state_member("priority_concession_resume_from")
            .unwrap()
            .get(),
        "\"B\""
    );
    let mut window = PriorityWindow::from_checkpoint(&cp).unwrap();
    assert_eq!(window.active_seats(), &["A", "C", "D"]);
    assert_eq!(window.next_live_after("A"), Some("C"));
    assert_eq!(window.round().passes(), &["A"]);
    assert_eq!(window.pass("B", false), Err(PriorityPassError::InvalidSeat));
    assert_eq!(
        window.pass("C", false).unwrap().followup,
        PriorityFollowup::GivePriority("D".into())
    );
    assert_eq!(
        window.pass("D", false).unwrap().followup,
        PriorityFollowup::AdvanceStep
    );

    // Eliminated seat B cannot obtain a grant or respond even on a decision referencing B.
    let mut dead_decisions = PriorityDecisions::new(0);
    dead_decisions
        .issue(PriorityIssue {
            actor: "B",
            revision: 4,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}, {"id": "concede", "action": "concede"}]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: live_ctrl,
        })
        .unwrap();
    let live_tok = dead_decisions.grant_for("pilot:B", live_ctrl).unwrap().token.to_owned();
    let dead_ctrl = PriorityControl {
        actor_in_game: false,
        controller: None,
    };
    assert!(dead_decisions.grant_for("pilot:B", dead_ctrl).is_none());
    let empty_payload = to_raw_value(&json!({})).unwrap();
    assert_eq!(
        dead_decisions
            .respond_and_close("pilot:B", &live_tok, "concede", &empty_payload, dead_ctrl)
            .err(),
        Some(DecisionError::Unauthorized)
    );
    assert_eq!(
        dead_decisions
            .respond_and_close("pilot:B", &live_tok, "pass", &empty_payload, dead_ctrl)
            .err(),
        Some(DecisionError::Unauthorized)
    );

    // Double elimination mid-round (B and D eliminated) closes cleanly after surviving seat C passes.
    for (waiting, expected) in [
        (false, PriorityFollowup::AdvanceStep),
        (true, PriorityFollowup::ResolveStack),
    ] {
        let double_elim_state = json!({
            "game_id": "concede-double-4p", "revision": 5,
            "priority_player": "C", "priority_passes": ["A", "B", "D"],
            "eliminated_players": ["B", "D"],
            "turn_order": ["A", "B", "C", "D"],
            "players": {
                "A": {"in_game": true},
                "B": {"in_game": false},
                "C": {"in_game": true},
                "D": {"in_game": false}
            },
            "stack": if waiting { json!([{"ref": "S1"}]) } else { json!([]) },
            "events": [], "capabilities": {}, "action_opportunities": [],
        });
        write_synthetic_game(temp.path(), "concede-double-4p", &double_elim_state, "in_progress");
        let double_cp = GameRecordDirectory::open(temp.path(), "concede-double-4p")
            .unwrap()
            .read_verified_checkpoint()
            .unwrap();
        let mut double_window = PriorityWindow::from_checkpoint(&double_cp).unwrap();
        assert_eq!(double_window.active_seats(), &["A", "C"]);
        assert_eq!(double_window.round().passes(), &["A"]);
        assert_eq!(double_window.pass("C", false).unwrap().followup, expected);
        assert_eq!(double_window.round().seat(), None);
        assert!(double_window.round().passes().is_empty());
    }
}
