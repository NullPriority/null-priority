use _quorune_rules_native::priority::PriorityFollowup;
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
