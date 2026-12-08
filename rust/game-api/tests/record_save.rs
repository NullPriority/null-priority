use null_priority_game_api::{GameRecordDirectory, JournalUpdate, RecordUpdate};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::{fs, path::PathBuf};
use tempfile::TempDir;

const GAME_ID: &str = "game-001";
const COMMITTED_ROWS: &[u8] = b"{\"sequence\":1}\n";

fn state_hash(revision: u64) -> String {
    let canonical = serde_json::to_vec(&serde_json::json!({
        "capabilities": {}, "events": [], "game_id": GAME_ID, "revision": revision,
    }))
    .unwrap();
    ring::digest::digest(&ring::digest::SHA256, &canonical)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn manifest(hash: &str) -> Vec<u8> {
    serde_json::to_vec(&serde_json::json!({
        "schema_version": 3, "game_id": GAME_ID, "final_state_hash": hash,
    }))
    .unwrap()
}

fn checkpoint(hash: &str, revision: u64) -> Vec<u8> {
    serde_json::to_vec(&serde_json::json!({
        "schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": hash,
        "state": {"game_id": GAME_ID, "revision": revision},
    }))
    .unwrap()
}

fn setup() -> (TempDir, PathBuf, GameRecordDirectory) {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path().join(GAME_ID);
    fs::create_dir(&dir).unwrap();
    let before = state_hash(1);
    fs::write(dir.join("manifest.json"), manifest(&before)).unwrap();
    fs::write(dir.join("checkpoint.json"), checkpoint(&before, 1)).unwrap();
    fs::write(dir.join("commands.jsonl"), COMMITTED_ROWS).unwrap();
    fs::write(dir.join("opportunities.jsonl"), b"").unwrap();
    let owner = GameRecordDirectory::open(root.path(), GAME_ID).unwrap();
    (root, dir, owner)
}

#[test]
fn commit_updates_checkpoint_journals_and_manifest_together() {
    let (_root, dir, mut owner) = setup();
    let after = state_hash(2);
    let next_manifest = manifest(&after);
    let next_checkpoint = checkpoint(&after, 2);
    owner
        .commit(RecordUpdate {
            previous_state_hash: &state_hash(1),
            manifest: &next_manifest,
            checkpoint: &next_checkpoint,
            journals: [
                JournalUpdate::Append {
                    previous_bytes: COMMITTED_ROWS.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Replace(b"{\"event\":2}\n"),
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap();
    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), next_manifest);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        next_checkpoint
    );
    assert_eq!(
        fs::read(dir.join("commands.jsonl")).unwrap(),
        b"{\"sequence\":1}\n{\"sequence\":2}\n"
    );
    assert_eq!(
        fs::read(dir.join("events.jsonl")).unwrap(),
        b"{\"event\":2}\n"
    );
    assert!(!dir.join(".record-save-pending").exists());
}

#[test]
fn a_late_prefix_failure_restores_previous_bytes_and_removes_new_components() {
    let (_root, dir, mut owner) = setup();
    let before = state_hash(1);
    let after = state_hash(2);
    let error = owner
        .commit(RecordUpdate {
            previous_state_hash: &before,
            manifest: &manifest(&after),
            checkpoint: &checkpoint(&after, 2),
            journals: [
                JournalUpdate::Append {
                    previous_bytes: COMMITTED_ROWS.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Replace(b"{\"event\":2}\n"),
                JournalUpdate::Replace(b"{\"decision\":2}\n"),
                JournalUpdate::Append {
                    previous_bytes: 22,
                    suffix: b"{\"opportunity\":2}\n",
                },
            ],
        })
        .unwrap_err();
    assert_eq!(
        error.to_string(),
        "The journal prefix changed after the command was prepared"
    );
    assert_eq!(
        fs::read(dir.join("manifest.json")).unwrap(),
        manifest(&before)
    );
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        checkpoint(&before, 1)
    );
    assert_eq!(
        fs::read(dir.join("commands.jsonl")).unwrap(),
        COMMITTED_ROWS
    );
    assert!(!dir.join("events.jsonl").exists());
    assert!(!dir.join("decisions.jsonl").exists());
    assert!(!dir.join(".record-save-pending").exists());
}

#[test]
fn a_wrong_prepared_state_hash_rolls_back_appended_commands() {
    let (_root, dir, mut owner) = setup();
    let before = state_hash(1);
    let after = state_hash(2);
    let error = owner
        .commit(RecordUpdate {
            previous_state_hash: &before,
            manifest: &manifest(&after),
            checkpoint: &checkpoint(&after, 3),
            journals: [
                JournalUpdate::Append {
                    previous_bytes: COMMITTED_ROWS.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap_err();
    assert!(error.to_string().contains("state hash"));
    assert_eq!(
        owner.read_verified_checkpoint().unwrap().state_hash(),
        before
    );
    assert_eq!(
        fs::read(dir.join("commands.jsonl")).unwrap(),
        COMMITTED_ROWS
    );
    assert!(!dir.join(".record-save-pending").exists());
}

#[derive(Deserialize)]
struct InterruptedRecord {
    root: PathBuf,
    game_id: String,
    original_sha256: BTreeMap<String, String>,
    removed: Vec<String>,
}

#[test]
fn restores_the_backup_left_by_the_pinned_python_writer() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_INTERRUPTED_RECORD_FIXTURE") else {
        return;
    };
    let fixture: InterruptedRecord =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    let dir = fixture.root.join(&fixture.game_id);
    assert!(dir.join(".record-save-pending").is_dir());
    let mut owner = GameRecordDirectory::open(&fixture.root, &fixture.game_id).unwrap();
    owner.recover_interrupted_save().unwrap();
    for (name, expected) in fixture.original_sha256 {
        let bytes = fs::read(dir.join(&name)).unwrap();
        let digest: String = ring::digest::digest(&ring::digest::SHA256, &bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
        assert_eq!(digest, expected, "{name}");
    }
    for name in fixture.removed {
        assert!(!dir.join(&name).exists(), "{name}");
    }
    assert!(!dir.join(".record-save-pending").exists());
    owner.recover_interrupted_save().unwrap();
}
