use null_priority_game_api::GameRecordDirectory;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, path::PathBuf};

fn sha256(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

#[derive(Deserialize)]
struct ArchivedCheckpoint {
    path: PathBuf,
    game_id: String,
    revision: u64,
    state_hash: String,
    manifest_sha256: String,
    checkpoint_sha256: String,
    opportunity_rows: usize,
    opportunity_journal_sha256: Option<String>,
}

#[test]
fn retained_checkpoints_match_the_pinned_python_reader() {
    let Some(fixture) = std::env::var_os("NULL_PRIORITY_CHECKPOINT_ARCHIVES") else {
        return;
    };
    let archives: Vec<ArchivedCheckpoint> =
        serde_json::from_slice(&fs::read(PathBuf::from(fixture)).unwrap()).unwrap();
    assert!(!archives.is_empty());
    for (index, archive) in archives.into_iter().enumerate() {
        let assert_file = |name: &str, expected: &str| {
            assert_eq!(
                sha256(&fs::read(archive.path.join(name)).unwrap()),
                expected,
                "archive {index} {name}"
            )
        };
        assert_file("manifest.json", &archive.manifest_sha256);
        assert_file("checkpoint.json", &archive.checkpoint_sha256);
        if let Some(expected) = &archive.opportunity_journal_sha256 {
            assert_file("opportunities.jsonl", expected);
        }
        let directory =
            GameRecordDirectory::open(archive.path.parent().unwrap(), &archive.game_id).unwrap();
        let checkpoint = directory
            .read_verified_checkpoint()
            .unwrap_or_else(|error| panic!("archive {index}: {error}"));
        assert_eq!(
            checkpoint.state_hash(),
            archive.state_hash,
            "archive {index}"
        );
        assert_eq!(checkpoint.revision(), archive.revision, "archive {index}");
        let opportunities = checkpoint
            .state_member("action_opportunities")
            .map(|value| {
                serde_json::from_str::<Vec<&serde_json::value::RawValue>>(value.get())
                    .unwrap()
                    .len()
            })
            .unwrap_or(0);
        assert_eq!(opportunities, archive.opportunity_rows, "archive {index}");
    }
}

#[test]
fn verifies_external_rows_before_exposing_checkpoint_state() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "game-001";
    let directory = root.path().join(game_id);
    fs::create_dir(&directory).unwrap();
    let row = json!({"decision": "first"});
    let normalized = json!({
        "game_id": game_id, "revision": 2, "events": [], "capabilities": {},
        "action_opportunities": [&row],
    });
    let state_hash = sha256(&serde_json::to_vec(&normalized).unwrap());
    let manifest = json!({"schema_version": 3, "game_id": game_id, "final_state_hash": state_hash});
    let checkpoint = json!({
        "schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": state_hash,
        "opportunity_journal_rows": 1,
        "state": {"game_id": game_id, "revision": 2, "events": [{}], "capabilities": {"legacy": null}, "monarch": null},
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
    fs::write(directory.join("opportunities.jsonl"), format!("{row}\n")).unwrap();
    let owner = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let verified = owner.read_verified_checkpoint().unwrap();
    assert_eq!(verified.state_hash(), state_hash);
    assert_eq!(verified.revision(), 2);
    let opportunities: Value =
        serde_json::from_str(verified.state_member("action_opportunities").unwrap().get()).unwrap();
    assert_eq!(opportunities, json!([row]));

    let added = json!({"decision": "café"});
    let mut draft = verified.draft();
    draft.set("_historical_prefix", &42).unwrap();
    draft.set("revision", &3).unwrap();
    draft.append_opportunity(&added).unwrap();
    let encoded = draft.encode().unwrap();
    let expected = json!({
        "_historical_prefix": 42, "game_id": game_id, "revision": 3,
        "events": [], "capabilities": {}, "action_opportunities": [row, added],
    });
    assert_eq!(
        encoded.state_hash,
        sha256(&serde_json::to_vec(&expected).unwrap())
    );
    let encoded_wire: Value = serde_json::from_slice(&encoded.bytes).unwrap();
    assert_eq!(encoded_wire["opportunity_journal_rows"], 2);
    assert!(encoded_wire["state"].get("action_opportunities").is_none());

    fs::write(
        directory.join("opportunities.jsonl"),
        format!("{row}\n{row}\n"),
    )
    .unwrap();
    let Err(error) = owner.read_verified_checkpoint() else {
        panic!("extra opportunities must invalidate the checkpoint");
    };
    assert!(error.to_string().contains("incomplete or malformed"));
    fs::write(
        directory.join("opportunities.jsonl"),
        b"{\"decision\":\"other\"}\n",
    )
    .unwrap();
    let Err(error) = owner.read_verified_checkpoint() else {
        panic!("substituted opportunities must not satisfy the stored hash");
    };
    assert!(error.to_string().contains("state hash"));
}
