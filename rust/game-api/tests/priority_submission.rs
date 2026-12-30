use _np_rules_native::priority::PriorityFollowup;
use null_priority_game_api::{
    CommandEnvelope, CommandGate, CommandReceipt, GameRecordDirectory, PreparedPriorityPass,
    PriorityControl, PriorityDecisions, PriorityJournalContext, PrioritySubmissionError,
    PriorityWindowRead,
};
use serde::Deserialize;
use serde_json::{Value, json, value::RawValue};
use std::{fs, path::PathBuf};

#[derive(Deserialize)]
struct SavedPass {
    checkpoint: Value,
    state_hash: String,
    after_state_hash: String,
    after_checkpoint: Value,
    durable_events: Vec<Value>,
    opportunities: Vec<Value>,
    journal_context: PriorityJournalContext,
    command_journal: Value,
    decision_journal: Value,
    principal: String,
    controller: Option<String>,
    actor_in_game: bool,
    request: Value,
    receipt: CommandReceipt,
    completed: Vec<Value>,
    actor: String,
    actor_state: Value,
    priority: Option<String>,
    priority_passes: Vec<String>,
    event_sequence: u64,
    events: Vec<Value>,
}

#[derive(Deserialize)]
struct SavedNextWindow {
    frame: Value,
    offers: Box<RawValue>,
    opportunity: Value,
    controller: Option<String>,
    decision: Value,
}

#[test]
fn native_manual_pass_matches_retained_command_state_events_and_receipt() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_PASS_SUBMISSIONS") else {
        return;
    };
    let cases: Vec<SavedPass> =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!cases.is_empty());
    let windows: Vec<SavedNextWindow> = std::env::var_os("NULL_PRIORITY_WINDOW_FIXTURES")
        .map(|path| serde_json::from_slice(&fs::read(path).unwrap()).unwrap())
        .unwrap_or_default();
    let root = tempfile::tempdir().unwrap();
    for (index, case) in cases.into_iter().enumerate() {
        let case_root = root.path().join(index.to_string());
        let game = case.checkpoint["game_id"].as_str().unwrap();
        let directory = case_root.join(game);
        fs::create_dir_all(&directory).unwrap();
        let manifest =
            json!({"schema_version":3, "game_id":game, "final_state_hash":case.state_hash});
        let mut checkpoint = json!({"schema_version":3, "kind":"authoritative-checkpoint",
                                "state_hash":case.state_hash, "state":case.checkpoint});
        let externalize = index % 2 == 1;
        let previous_opportunities = case.checkpoint["action_opportunities"].as_array().unwrap();
        if externalize {
            checkpoint["opportunity_journal_rows"] = json!(previous_opportunities.len());
            checkpoint["state"]
                .as_object_mut()
                .unwrap()
                .remove("action_opportunities");
        }
        let mut journal_prefix = Vec::new();
        for row in previous_opportunities {
            serde_json::to_writer(&mut journal_prefix, row).unwrap();
            journal_prefix.push(b'\n');
        }
        fs::write(directory.join("opportunities.jsonl"), &journal_prefix).unwrap();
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
        let mut record = GameRecordDirectory::open(&case_root, game).unwrap();
        let checkpoint = record.read_verified_checkpoint().unwrap();
        let control = PriorityControl {
            actor_in_game: case.actor_in_game,
            controller: case.controller.as_deref(),
        };
        let decisions = PriorityDecisions::from_checkpoint(&checkpoint, control).unwrap();
        let prior = decisions.grant_for(&case.principal, control).unwrap();
        let mut body = case.request;
        body["capability"] = json!(prior.token);
        let mut envelope = CommandEnvelope::decode(&serde_json::to_vec(&body).unwrap()).unwrap();
        assert_eq!(checkpoint.revision() + 1, case.receipt.state_revision);
        let original_choices = std::mem::replace(
            &mut envelope.choices,
            serde_json::value::to_raw_value(
                &json!({"ignored_activation_ids":["unsupported"],"pass_turn_sequence":0}),
            )
            .unwrap(),
        );
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &checkpoint,
                &decisions,
                &case.principal,
                &envelope,
                control
            ),
            Err(PrioritySubmissionError::StaleTurn)
        ));
        envelope.choices = original_choices;
        let prepared = PreparedPriorityPass::prepare(
            &checkpoint,
            &decisions,
            &case.principal,
            &envelope,
            control,
        )
        .unwrap_or_else(|error| panic!("retained submission {index}: {error:?}"));
        assert_eq!(prepared.actor, case.actor);
        assert_eq!(
            serde_json::to_value(&prepared.actor_state).unwrap(),
            case.actor_state
        );
        assert_eq!(
            case.completed,
            [serde_json::to_value(&prepared.completed_decision).unwrap()]
        );
        assert_eq!(
            prepared.followup,
            PriorityFollowup::GivePriority(case.priority.clone().unwrap())
        );
        assert_eq!(prepared.remaining_passes, case.priority_passes);
        assert_eq!(
            case.events,
            prepared
                .events
                .iter()
                .map(|event| serde_json::to_value(event).unwrap())
                .collect::<Vec<_>>()
        );
        let receipt = prepared
            .receipt(case.receipt.state_revision, case.event_sequence)
            .unwrap();
        assert_eq!(receipt, case.receipt);
        assert_eq!(
            decisions.grant_for(&case.principal, control).unwrap().token,
            envelope.capability
        );
        assert!(prepared.decisions.pending().is_none());
        if !windows.is_empty() {
            let case_window = windows
                .iter()
                .find(|window| window.frame["revision"] == prepared.revision)
                .expect("saved pass has a following window");
            let sequence = case_window.frame["opportunity_sequence"].as_u64().unwrap();
            let continued = prepared
                .continue_round(sequence, |cursor| {
                    assert_eq!(cursor.seat, case_window.frame["seat"].as_str().unwrap());
                    Ok(PriorityWindowRead {
                        frame: serde_json::from_value(case_window.frame.clone()).unwrap(),
                        offers: case_window.offers.clone(),
                        controller: case_window.controller.clone(),
                    })
                })
                .unwrap();
            assert_eq!(continued.windows.len(), 1);
            assert_eq!(continued.windows[0].opportunity, case_window.opportunity);
            assert_eq!(continued.passes, case.priority_passes);
            assert_eq!(
                serde_json::to_value(continued.decisions.pending()).unwrap(),
                case_window.decision
            );
            let stage = prepared
                .stage_priority_handoff(&checkpoint, &continued)
                .unwrap();
            let after: Value = serde_json::from_slice(&stage.checkpoint.bytes).unwrap();
            let expected = case.after_checkpoint.as_object().unwrap();
            let actual = after["state"].as_object().unwrap();
            if externalize {
                assert!(!actual.contains_key("action_opportunities"));
                assert_eq!(
                    after["opportunity_journal_rows"],
                    previous_opportunities.len() + case.opportunities.len()
                );
            }
            let mismatch: std::collections::BTreeSet<_> = actual
                .keys()
                .chain(expected.keys())
                .filter(|key| !externalize || key.as_str() != "action_opportunities")
                .filter(|key| actual.get(*key) != expected.get(*key))
                .collect();
            assert!(
                mismatch.is_empty(),
                "saved revision {} differs in {mismatch:?}",
                prepared.revision
            );
            assert_eq!(stage.checkpoint.state_hash, case.after_state_hash);
            assert_eq!(stage.receipt, case.receipt);
            assert_eq!(jsonl(&stage.event_suffix), case.durable_events);
            assert_eq!(jsonl(&stage.opportunity_suffix), case.opportunities);
            let journals = prepared
                .stage_priority_journals(&checkpoint, &stage, &case.journal_context)
                .unwrap();
            let current_capability: String =
                ring::digest::digest(&ring::digest::SHA256, envelope.capability.as_bytes())
                    .as_ref()
                    .iter()
                    .map(|byte| format!("{byte:02x}"))
                    .collect();
            check_row(
                &journals.command_suffix,
                case.command_journal,
                &current_capability,
                "command",
            );
            check_row(
                &journals.decision_suffix,
                case.decision_journal,
                &current_capability,
                "decision",
            );
            for capability in after["active_capabilities"].as_array().unwrap() {
                assert_eq!(
                    capability["decision_id"],
                    after["state"]["pending_decision"]["decision_id"]
                );
                assert_eq!(capability["id"].as_str().unwrap().len(), 64);
            }
            let manifest = serde_json::to_vec(&json!({"schema_version":3,
                "game_id":game, "final_state_hash":stage.checkpoint.state_hash}))
            .unwrap();
            record
                .commit_priority_handoff(&stage, &journals, &manifest)
                .unwrap();
            let gate = CommandGate::from_verified_journal(
                game.into(),
                std::io::BufReader::new(fs::File::open(directory.join("commands.jsonl")).unwrap()),
            )
            .unwrap();
            let reloaded = gate
                .committed_receipts()
                .next()
                .expect("committed client receipt");
            assert_eq!(reloaded.0, case.principal);
            assert_eq!(reloaded.3, &case.receipt);
            let reopened = record.read_verified_checkpoint().unwrap();
            assert_eq!(reopened.state_hash(), case.after_state_hash);
            let reopened_opportunities: Value =
                serde_json::from_str(reopened.state_member("action_opportunities").unwrap().get())
                    .unwrap();
            assert_eq!(
                reopened_opportunities,
                case.after_checkpoint["action_opportunities"]
            );
        }
    }
}

fn jsonl(bytes: &[u8]) -> Vec<Value> {
    bytes
        .split(|byte| *byte == b'\n')
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_slice(line).unwrap())
        .collect()
}

fn check_row(bytes: &[u8], mut expected: Value, capability_id: &str, journal: &str) {
    let previous = expected["capability_id"].as_str().unwrap();
    assert_eq!(previous.len(), 64);
    // Reopening a saved record issues fresh ephemeral capabilities.
    expected["capability_id"] = json!(capability_id);
    let rows = jsonl(bytes);
    assert_eq!(rows.len(), 1);
    let row = rows[0].as_object().unwrap();
    let expected = expected.as_object().unwrap();
    let changed: std::collections::BTreeSet<_> = row
        .keys()
        .chain(expected.keys())
        .filter(|key| row.get(*key) != expected.get(*key))
        .collect();
    assert!(changed.is_empty(), "{journal} fields differ: {changed:?}");
}

fn standalone_submission_checkpoint(
    players: Value,
    eliminated: Value,
    decisions: &PriorityDecisions,
    stack: Value,
) -> (tempfile::TempDir, null_priority_game_api::VerifiedCheckpoint) {
    let temp = tempfile::tempdir().unwrap();
    let game = "sub-reject-001";
    let dir = temp.path().join(game);
    fs::create_dir(&dir).unwrap();
    let state = json!({
        "game_id": game, "revision": 5, "event_sequence": 10, "turn_sequence": 2,
        "active_player": "A", "phase": "precombat_main", "step": "main", "phase_index": 3,
        "priority_epoch": 1, "priority_player": "A", "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"], "players": players,
        "eliminated_players": eliminated, "stack": stack, "events": [],
        "capabilities": {}, "pending_decision": decisions.pending(),
        "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    let hash: String =
        ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": game, "final_state_hash": hash
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": hash, "state": state
        }))
        .unwrap(),
    )
    .unwrap();
    let cp = GameRecordDirectory::open(temp.path(), game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    (temp, cp)
}

#[test]
fn manual_pass_rejects_stale_foreign_replayed_and_eliminated_submissions() {
    use null_priority_game_api::{
        DecisionError, PriorityContinuationError, PriorityFrame, PriorityIssue,
    };

    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 5,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: serde_json::value::to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [
                    {"id": "pass", "action": "pass"},
                    {"id": "concede", "action": "concede"}
                ]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control: LIVE,
        })
        .unwrap();
    let token = decisions.grant_for("pilot:A", LIVE).unwrap().token.to_owned();
    let all_live = json!({
        "A": {"in_game": true}, "B": {"in_game": true},
        "C": {"in_game": true}, "D": {"in_game": true}
    });
    let (_tmp, cp) = standalone_submission_checkpoint(all_live.clone(), json!([]), &decisions, json!([]));

    let decode = |game: &str, dec: &str, rev: u64, action: &str, cap: &str, choices: Value| {
        CommandEnvelope::decode(
            &serde_json::to_vec(&json!({
                "protocol_version": "3.0", "game_id": game, "command_id": "cmd-test",
                "decision_id": dec, "action_id": action, "capability": cap,
                "expected_view_revision": rev, "choices": choices
            }))
            .unwrap(),
        )
        .unwrap()
    };

    // Foreign principal, wrong token, wrong decision_id, wrong revision, wrong game_id.
    for (principal, env) in [
        ("pilot:B", decode("sub-reject-001", "D1", 5, "pass", &token, json!({}))),
        ("pilot:A", decode("sub-reject-001", "D1", 5, "pass", "c_bad", json!({}))),
        ("pilot:A", decode("sub-reject-001", "D9", 5, "pass", &token, json!({}))),
        ("pilot:A", decode("sub-reject-001", "D1", 4, "pass", &token, json!({}))),
        ("pilot:A", decode("other-game", "D1", 5, "pass", &token, json!({}))),
    ] {
        assert!(matches!(
            PreparedPriorityPass::prepare(&cp, &decisions, principal, &env, LIVE),
            Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
        ));
    }

    // Non-pass action, unknown choice, stale turn, invalid/stale activation stops, yield modes.
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode("sub-reject-001", "D1", 5, "concede", &token, json!({})),
            LIVE
        ),
        Err(PrioritySubmissionError::UnsupportedAction)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode("sub-reject-001", "D1", 5, "pass", &token, json!({"bogus": true})),
            LIVE
        ),
        Err(PrioritySubmissionError::InvalidChoices(keys)) if keys == ["bogus"]
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode("sub-reject-001", "D1", 5, "pass", &token, json!({"pass_turn_sequence": 1})),
            LIVE
        ),
        Err(PrioritySubmissionError::StaleTurn)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode(
                "sub-reject-001",
                "D1",
                5,
                "pass",
                &token,
                json!({"pass_turn_sequence": 2, "ignored_activation_ids": ["a", "a"]})
            ),
            LIVE
        ),
        Err(PrioritySubmissionError::InvalidActivationStops)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode(
                "sub-reject-001",
                "D1",
                5,
                "pass",
                &token,
                json!({"pass_turn_sequence": 2, "ignored_activation_ids": ["missing"]})
            ),
            LIVE
        ),
        Err(PrioritySubmissionError::StaleActivationStop)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode("sub-reject-001", "D1", 5, "pass", &token, json!({"yield": "until_public_change"})),
            LIVE
        ),
        Err(PrioritySubmissionError::YieldContinuation)
    ));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &decode("sub-reject-001", "D1", 5, "pass", &token, json!({"yield": "bogus_mode"})),
            LIVE
        ),
        Err(PrioritySubmissionError::InvalidYield)
    ));

    // Eliminated via control, checkpoint eliminated_players, or checkpoint in_game: false.
    let valid_env = decode("sub-reject-001", "D1", 5, "pass", &token, json!({}));
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &cp,
            &decisions,
            "pilot:A",
            &valid_env,
            PriorityControl {
                actor_in_game: false,
                controller: None
            }
        ),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));
    let (_tmp_e, elim_cp) =
        standalone_submission_checkpoint(all_live, json!(["A"]), &decisions, json!([]));
    assert!(matches!(
        PreparedPriorityPass::prepare(&elim_cp, &decisions, "pilot:A", &valid_env, LIVE),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));
    let a_out = json!({
        "A": {"in_game": false}, "B": {"in_game": true},
        "C": {"in_game": true}, "D": {"in_game": true}
    });
    let (_tmp_o, out_cp) =
        standalone_submission_checkpoint(a_out, json!([]), &decisions, json!([]));
    assert!(matches!(
        PreparedPriorityPass::prepare(&out_cp, &decisions, "pilot:A", &valid_env, LIVE),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));

    // Valid pass succeeds without mutating original decisions; replaying on closed decisions fails.
    let prepared =
        PreparedPriorityPass::prepare(&cp, &decisions, "pilot:A", &valid_env, LIVE).unwrap();
    assert!(decisions.pending().is_some());
    assert!(prepared.decisions.pending().is_none());
    assert_eq!(prepared.followup, PriorityFollowup::GivePriority("B".into()));
    assert_eq!(prepared.remaining_passes, ["A"]);
    assert!(matches!(
        PreparedPriorityPass::prepare(&cp, &prepared.decisions, "pilot:A", &valid_env, LIVE),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));

    // continue_round rejects stale PriorityWindowRead frames.
    let stale_frame = |seat: &str, rev: u64, ev: u64, opp: u64, phase: &str, stack: Value| {
        let frame: PriorityFrame = serde_json::from_value(json!({
            "seat": seat, "revision": rev, "event_sequence": ev,
            "opportunity_sequence": opp, "turn_sequence": 2, "step_occurrence": 3, "priority_epoch": 1,
            "active_player": "A", "phase": phase, "step": "main",
            "held": true, "auto_pass_empty": true, "manual_main": false,
            "special_actions": false, "shared_rooms": false, "land_plays_remaining": 0,
            "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
            "stack": stack, "yield_policy": {"mode": "none"}, "optimization": {},
        }))
        .unwrap();
        PriorityWindowRead {
            frame,
            offers: serde_json::value::to_raw_value(&json!({"actions": [{"id": "pass", "action": "pass"}]}))
                .unwrap(),
            controller: None,
        }
    };
    for bad in [
        stale_frame("C", 6, 12, 0, "precombat_main", json!([])),
        stale_frame("B", 5, 12, 0, "precombat_main", json!([])),
        stale_frame("B", 6, 11, 0, "precombat_main", json!([])),
        stale_frame("B", 6, 12, 1, "precombat_main", json!([])),
        stale_frame("B", 6, 12, 0, "postcombat_main", json!([])),
        stale_frame(
            "B",
            6,
            12,
            0,
            "precombat_main",
            json!([{"ref":"S1","kind":"spell","controller":"A","label":"Bolt","source_object_id":null,"card_object_id":null,"semantic_key":null,"targets":[],"modes":[],"x_value":null}]),
        ),
    ] {
        let mut once = Some(bad);
        assert!(matches!(
            prepared.continue_round(0, |_| Ok(once.take().unwrap())),
            Err(PriorityContinuationError::StaleWindow)
        ));
    }

    // stage_priority_handoff rejects a round that finishes with AdvanceStep.
    let advance = prepared
        .continue_round(0, |cursor| {
            Ok(stale_frame(
                cursor.seat,
                cursor.revision,
                cursor.event_sequence,
                cursor.opportunity_sequence,
                "precombat_main",
                json!([]),
            )
            .with_held(false))
        })
        .unwrap();
    assert_eq!(advance.stop, PriorityFollowup::AdvanceStep);
    assert!(prepared.stage_priority_handoff(&cp, &advance).is_err());
}

trait WindowHeldExt {
    fn with_held(self, held: bool) -> Self;
}

impl WindowHeldExt for PriorityWindowRead {
    fn with_held(mut self, held: bool) -> Self {
        self.frame.held = held;
        self
    }
}

const LIVE_CONTROL: PriorityControl<'static> = PriorityControl {
    actor_in_game: true,
    controller: None,
};

struct RejectionFixture {
    tmp: tempfile::TempDir,
    game: &'static str,
    cp: null_priority_game_api::VerifiedCheckpoint,
    decisions: PriorityDecisions,
    token: String,
    before_hash: String,
    before_rev: u64,
    before_decision_id: String,
    before_counter: u64,
    before_players: String,
    before_manifest: Vec<u8>,
    before_checkpoint: Vec<u8>,
    gate: CommandGate,
}

fn live_players_with_yield() -> Value {
    json!({
        "A": {"in_game": true, "yield_policy": {"mode": "none"}},
        "B": {"in_game": true, "yield_policy": {"mode": "none"}},
        "C": {"in_game": true, "yield_policy": {"mode": "none"}},
        "D": {"in_game": true, "yield_policy": {"mode": "none"}}
    })
}

fn build_rejection_fixture(control: PriorityControl<'_>, players: Value) -> RejectionFixture {
    use null_priority_game_api::PriorityIssue;

    let game = "sub-reject-001";
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 5,
            allowed_actions: vec!["pass".into(), "concede".into()],
            payload: serde_json::value::to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [
                    {"id": "pass", "action": "pass"},
                    {"id": "concede", "action": "concede"}
                ]},
                "yield_modes": ["none"]
            }))
            .unwrap(),
            control,
        })
        .unwrap();
    let token_owner = control.controller.unwrap_or("A");
    let principal = format!("pilot:{token_owner}");
    let token = decisions
        .grant_for(&principal, control)
        .unwrap()
        .token
        .to_owned();
    let (tmp, cp) = standalone_submission_checkpoint(players, json!([]), &decisions, json!([]));
    let dir = tmp.path().join(game);
    let before_manifest = fs::read(dir.join("manifest.json")).unwrap();
    let before_checkpoint = fs::read(dir.join("checkpoint.json")).unwrap();
    let before_hash = cp.state_hash().to_owned();
    let before_rev = cp.revision();
    let before_decision_id = decisions.pending().unwrap().id().to_owned();
    let before_counter = decisions.counter();
    let before_players = cp.state_member("players").unwrap().get().to_owned();
    RejectionFixture {
        tmp,
        game,
        cp,
        decisions,
        token,
        before_hash,
        before_rev,
        before_decision_id,
        before_counter,
        before_players,
        before_manifest,
        before_checkpoint,
        gate: CommandGate::new(game.into()),
    }
}

fn decode_submission(
    game: &str,
    command_id: &str,
    decision_id: &str,
    action_id: &str,
    capability: &str,
    expected_view_revision: u64,
    choices: Value,
) -> CommandEnvelope {
    CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0",
            "game_id": game,
            "command_id": command_id,
            "decision_id": decision_id,
            "action_id": action_id,
            "capability": capability,
            "expected_view_revision": expected_view_revision,
            "choices": choices
        }))
        .unwrap(),
    )
    .unwrap()
}

fn assert_gate_rejected(
    gate: &CommandGate,
    principal: &str,
    env: &CommandEnvelope,
    view: &null_priority_game_api::CommandView<'_>,
    expected_code: &str,
    expected_rev: u64,
) {
    let null_priority_game_api::CommandAdmission::Reject { receipt, .. } =
        gate.admit(principal, env, view)
    else {
        panic!("expected CommandGate rejection ({expected_code}) for {principal}");
    };
    assert!(!receipt.ok);
    assert_eq!(receipt.code, expected_code);
    assert!(!receipt.state_changed);
    assert_eq!(receipt.state_revision, expected_rev);
    assert!(receipt.event_ids.is_empty());
    assert!(!receipt.replayed);
}

fn assert_fixture_unchanged(
    fixture: &RejectionFixture,
    control: PriorityControl<'_>,
) -> null_priority_game_api::VerifiedCheckpoint {
    assert_eq!(fixture.cp.state_hash(), fixture.before_hash);
    assert_eq!(fixture.cp.revision(), fixture.before_rev);
    assert_eq!(
        fixture.decisions.pending().unwrap().id(),
        fixture.before_decision_id
    );
    assert_eq!(fixture.decisions.counter(), fixture.before_counter);
    assert!(fixture.gate.committed_receipts().next().is_none());

    let dir = fixture.tmp.path().join(fixture.game);
    assert_eq!(
        fs::read(dir.join("manifest.json")).unwrap(),
        fixture.before_manifest
    );
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        fixture.before_checkpoint
    );
    let reopened = GameRecordDirectory::open(fixture.tmp.path(), fixture.game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(reopened.state_hash(), fixture.before_hash);
    assert_eq!(reopened.revision(), fixture.before_rev);
    assert_eq!(
        reopened.state_member("players").unwrap().get(),
        fixture.before_players
    );
    let reopened_decisions = PriorityDecisions::from_checkpoint(&reopened, control).unwrap();
    assert_eq!(
        reopened_decisions.pending().unwrap().id(),
        fixture.before_decision_id
    );
    assert_eq!(reopened_decisions.counter(), fixture.before_counter);
    reopened
}

#[test]
fn stale_revision_rejection_leaves_state_hash_and_revision_unchanged() {
    use null_priority_game_api::{CommandView, DecisionError, GameLifecycle};

    let fixture = build_rejection_fixture(LIVE_CONTROL, live_players_with_yield());
    let grant = fixture
        .decisions
        .grant_for("pilot:A", LIVE_CONTROL)
        .unwrap();
    let view = CommandView {
        revision: fixture.before_rev,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some(grant.decision_id),
        capability: Some(grant.token),
        legal_action_ids: grant.legal_action_ids.as_slice(),
    };
    for (cmd, bad_rev) in [("cmd-stale-old", 4), ("cmd-stale-future", 6)] {
        let env = decode_submission(
            fixture.game,
            cmd,
            &fixture.before_decision_id,
            "pass",
            &fixture.token,
            bad_rev,
            json!({}),
        );
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &fixture.cp,
                &fixture.decisions,
                "pilot:A",
                &env,
                LIVE_CONTROL
            ),
            Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
        ));
        assert_gate_rejected(
            &fixture.gate,
            "pilot:A",
            &env,
            &view,
            "stale_view",
            fixture.before_rev,
        );
    }
    assert_fixture_unchanged(&fixture, LIVE_CONTROL);
}

#[test]
fn foreign_pilot_rejection_leaves_state_hash_and_revision_unchanged() {
    use null_priority_game_api::{CommandView, DecisionError, GameLifecycle};

    let fixture = build_rejection_fixture(LIVE_CONTROL, live_players_with_yield());
    assert!(
        fixture
            .decisions
            .grant_for("pilot:B", LIVE_CONTROL)
            .is_none()
    );
    let foreign_env = decode_submission(
        fixture.game,
        "cmd-foreign-pilot",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:B",
            &foreign_env,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));
    let foreign_view = CommandView {
        revision: fixture.before_rev,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some(fixture.before_decision_id.as_str()),
        capability: None,
        legal_action_ids: &[],
    };
    assert_gate_rejected(
        &fixture.gate,
        "pilot:B",
        &foreign_env,
        &foreign_view,
        "unauthorized_capability",
        fixture.before_rev,
    );
    assert_fixture_unchanged(&fixture, LIVE_CONTROL);

    let delegated = PriorityControl {
        actor_in_game: true,
        controller: Some("B"),
    };
    let delegated_fixture = build_rejection_fixture(delegated, live_players_with_yield());
    let ctrl_grant = delegated_fixture
        .decisions
        .grant_for("pilot:B", delegated)
        .unwrap();
    let ctrl_view = CommandView {
        revision: delegated_fixture.before_rev,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some(ctrl_grant.decision_id),
        capability: Some(ctrl_grant.token),
        legal_action_ids: ctrl_grant.legal_action_ids.as_slice(),
    };
    let concede_env = decode_submission(
        delegated_fixture.game,
        "cmd-delegated-concede",
        &delegated_fixture.before_decision_id,
        "concede",
        &delegated_fixture.token,
        delegated_fixture.before_rev,
        json!({}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &delegated_fixture.cp,
            &delegated_fixture.decisions,
            "pilot:B",
            &concede_env,
            delegated
        ),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));
    assert_gate_rejected(
        &delegated_fixture.gate,
        "pilot:B",
        &concede_env,
        &ctrl_view,
        "stale_action",
        delegated_fixture.before_rev,
    );
    assert_fixture_unchanged(&delegated_fixture, delegated);
}

#[test]
fn forged_intent_rejection_leaves_state_hash_and_revision_unchanged() {
    use null_priority_game_api::DecisionError;

    let fixture = build_rejection_fixture(LIVE_CONTROL, live_players_with_yield());
    let forged_action = decode_submission(
        fixture.game,
        "cmd-forged-action",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({"action": "concede"}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:A",
            &forged_action,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::InvalidChoices(keys)) if keys == ["action"]
    ));
    let forged_actor = decode_submission(
        fixture.game,
        "cmd-forged-actor",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({"actor": "B"}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:A",
            &forged_actor,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::InvalidChoices(keys)) if keys == ["actor"]
    ));
    let forged_turn = decode_submission(
        fixture.game,
        "cmd-forged-turn",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({"pass_turn_sequence": 1}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:A",
            &forged_turn,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::StaleTurn)
    ));
    let forged_stop = decode_submission(
        fixture.game,
        "cmd-forged-stop",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({"pass_turn_sequence": 2, "ignored_activation_ids": ["forged-stop"]}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:A",
            &forged_stop,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::StaleActivationStop)
    ));

    let mut forged_decisions = fixture.decisions.clone();
    let forged_payload = serde_json::value::to_raw_value(&json!({"action": "concede"})).unwrap();
    assert_eq!(
        forged_decisions
            .respond_and_close(
                "pilot:A",
                &fixture.token,
                "pass",
                &forged_payload,
                LIVE_CONTROL
            )
            .err(),
        Some(DecisionError::InvalidResponse)
    );
    assert_eq!(
        forged_decisions.pending().unwrap().id(),
        fixture.before_decision_id
    );
    assert_fixture_unchanged(&fixture, LIVE_CONTROL);
}

#[test]
fn wrong_offer_id_rejection_leaves_state_hash_and_revision_unchanged() {
    use null_priority_game_api::{CommandView, DecisionError, GameLifecycle};

    let fixture = build_rejection_fixture(LIVE_CONTROL, live_players_with_yield());
    let grant = fixture
        .decisions
        .grant_for("pilot:A", LIVE_CONTROL)
        .unwrap();
    let view = CommandView {
        revision: fixture.before_rev,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some(grant.decision_id),
        capability: Some(grant.token),
        legal_action_ids: grant.legal_action_ids.as_slice(),
    };
    for (cmd, wrong_offer) in [
        ("cmd-wrong-offer-1", "pass_wrong_offer"),
        ("cmd-wrong-offer-2", "offer-999"),
    ] {
        let env = decode_submission(
            fixture.game,
            cmd,
            &fixture.before_decision_id,
            wrong_offer,
            &fixture.token,
            fixture.before_rev,
            json!({}),
        );
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &fixture.cp,
                &fixture.decisions,
                "pilot:A",
                &env,
                LIVE_CONTROL
            ),
            Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
        ));
        assert_gate_rejected(
            &fixture.gate,
            "pilot:A",
            &env,
            &view,
            "stale_action",
            fixture.before_rev,
        );
    }
    assert_fixture_unchanged(&fixture, LIVE_CONTROL);
}

#[test]
fn unauthorized_yield_edit_rejection_leaves_state_hash_and_revision_unchanged() {
    use null_priority_game_api::{CommandView, DecisionError, GameLifecycle};

    let fixture = build_rejection_fixture(LIVE_CONTROL, live_players_with_yield());
    for (cmd, mode) in [
        ("cmd-yield-public", "until_public_change"),
        ("cmd-yield-turn", "until_my_turn"),
        ("cmd-yield-auto", "auto_if_no_response"),
    ] {
        let env = decode_submission(
            fixture.game,
            cmd,
            &fixture.before_decision_id,
            "pass",
            &fixture.token,
            fixture.before_rev,
            json!({"yield": mode}),
        );
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &fixture.cp,
                &fixture.decisions,
                "pilot:A",
                &env,
                LIVE_CONTROL
            ),
            Err(PrioritySubmissionError::YieldContinuation)
        ));
    }
    for (cmd, bad_yield) in [
        ("cmd-yield-invalid", json!("always_yield")),
        ("cmd-yield-obj", json!({"mode": "until_my_turn"})),
    ] {
        let env = decode_submission(
            fixture.game,
            cmd,
            &fixture.before_decision_id,
            "pass",
            &fixture.token,
            fixture.before_rev,
            json!({"yield": bad_yield}),
        );
        assert!(matches!(
            PreparedPriorityPass::prepare(
                &fixture.cp,
                &fixture.decisions,
                "pilot:A",
                &env,
                LIVE_CONTROL
            ),
            Err(PrioritySubmissionError::InvalidYield)
        ));
    }
    let foreign_yield = decode_submission(
        fixture.game,
        "cmd-foreign-yield",
        &fixture.before_decision_id,
        "pass",
        &fixture.token,
        fixture.before_rev,
        json!({"yield": "until_my_turn"}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &fixture.cp,
            &fixture.decisions,
            "pilot:B",
            &foreign_yield,
            LIVE_CONTROL
        ),
        Err(PrioritySubmissionError::Decision(DecisionError::Unauthorized))
    ));
    let foreign_view = CommandView {
        revision: fixture.before_rev,
        lifecycle: GameLifecycle::InProgress,
        player_in_game: Some(true),
        pending_decision_id: Some(fixture.before_decision_id.as_str()),
        capability: None,
        legal_action_ids: &[],
    };
    assert_gate_rejected(
        &fixture.gate,
        "pilot:B",
        &foreign_yield,
        &foreign_view,
        "unauthorized_capability",
        fixture.before_rev,
    );
    let reopened = assert_fixture_unchanged(&fixture, LIVE_CONTROL);
    let reopened_players: Value =
        serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    assert_eq!(reopened_players["A"]["yield_policy"], json!({"mode": "none"}));

    let delegated = PriorityControl {
        actor_in_game: true,
        controller: Some("B"),
    };
    let delegated_fixture = build_rejection_fixture(delegated, live_players_with_yield());
    let delegated_yield = decode_submission(
        delegated_fixture.game,
        "cmd-delegated-yield",
        &delegated_fixture.before_decision_id,
        "pass",
        &delegated_fixture.token,
        delegated_fixture.before_rev,
        json!({"yield": "until_my_turn"}),
    );
    assert!(matches!(
        PreparedPriorityPass::prepare(
            &delegated_fixture.cp,
            &delegated_fixture.decisions,
            "pilot:B",
            &delegated_yield,
            delegated
        ),
        Err(PrioritySubmissionError::YieldContinuation)
    ));
    let delegated_reopened = assert_fixture_unchanged(&delegated_fixture, delegated);
    let delegated_players: Value =
        serde_json::from_str(delegated_reopened.state_member("players").unwrap().get()).unwrap();
    assert_eq!(delegated_players["A"]["yield_policy"], json!({"mode": "none"}));
}
