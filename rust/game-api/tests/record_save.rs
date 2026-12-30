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

fn checkpoint_with_opportunities(hash: &str, revision: u64, rows: usize) -> Vec<u8> {
    serde_json::to_vec(&serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "opportunity_journal_rows": rows,
        "state": {"game_id": GAME_ID, "revision": revision},
    }))
    .unwrap()
}

fn state_hash_with_opportunities(revision: u64, opportunities: &[serde_json::Value]) -> String {
    let canonical = serde_json::to_vec(&serde_json::json!({
        "action_opportunities": opportunities,
        "capabilities": {},
        "events": [],
        "game_id": GAME_ID,
        "revision": revision,
    }))
    .unwrap();
    ring::digest::digest(&ring::digest::SHA256, &canonical)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

#[test]
fn atomic_commit_and_cold_reopen_preserve_exact_hash_events_decisions_and_opportunities() {
    let (root, dir, mut owner) = setup();
    let opp1 = serde_json::json!({"decision": "d1", "seat": "A"});
    let opp2 = serde_json::json!({"decision": "d2", "seat": "B"});
    let opp1_line = format!("{opp1}\n");
    let opp2_line = format!("{opp2}\n");

    let hash2 = state_hash_with_opportunities(2, std::slice::from_ref(&opp1));
    let m2 = manifest(&hash2);
    let c2 = checkpoint_with_opportunities(&hash2, 2, 1);
    owner
        .commit(RecordUpdate {
            previous_state_hash: &state_hash(1),
            manifest: &m2,
            checkpoint: &c2,
            journals: [
                JournalUpdate::Append {
                    previous_bytes: COMMITTED_ROWS.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Replace(b"{\"event\":1}\n"),
                JournalUpdate::Replace(b"{\"decision\":\"d1\"}\n"),
                JournalUpdate::Append {
                    previous_bytes: 0,
                    suffix: opp1_line.as_bytes(),
                },
            ],
        })
        .unwrap();

    drop(owner);
    let mut reopened = GameRecordDirectory::open(root.path(), GAME_ID).unwrap();
    let verified = reopened.read_verified_checkpoint().unwrap();
    assert_eq!(verified.state_hash(), hash2);
    assert_eq!(verified.revision(), 2);
    let saved_opps: serde_json::Value =
        serde_json::from_str(verified.state_member("action_opportunities").unwrap().get()).unwrap();
    assert_eq!(saved_opps, serde_json::json!([opp1]));

    let hash3 = state_hash_with_opportunities(3, &[opp1.clone(), opp2.clone()]);
    let m3 = manifest(&hash3);
    let c3 = checkpoint_with_opportunities(&hash3, 3, 2);
    let events_len = fs::read(dir.join("events.jsonl")).unwrap().len() as u64;
    let decisions_len = fs::read(dir.join("decisions.jsonl")).unwrap().len() as u64;
    reopened
        .commit(RecordUpdate {
            previous_state_hash: &hash2,
            manifest: &m3,
            checkpoint: &c3,
            journals: [
                JournalUpdate::Append {
                    previous_bytes: fs::read(dir.join("commands.jsonl")).unwrap().len() as u64,
                    suffix: b"{\"sequence\":3}\n",
                },
                JournalUpdate::Append {
                    previous_bytes: events_len,
                    suffix: b"{\"event\":2}\n",
                },
                JournalUpdate::Append {
                    previous_bytes: decisions_len,
                    suffix: b"{\"decision\":\"d2\"}\n",
                },
                JournalUpdate::Append {
                    previous_bytes: opp1_line.len() as u64,
                    suffix: opp2_line.as_bytes(),
                },
            ],
        })
        .unwrap();

    drop(reopened);
    let reopened2 = GameRecordDirectory::open(root.path(), GAME_ID).unwrap();
    let verified2 = reopened2.read_verified_checkpoint().unwrap();
    assert_eq!(verified2.state_hash(), hash3);
    assert_eq!(verified2.revision(), 3);
    let saved_opps2: serde_json::Value = serde_json::from_str(
        verified2
            .state_member("action_opportunities")
            .unwrap()
            .get(),
    )
    .unwrap();
    assert_eq!(saved_opps2, serde_json::json!([opp1, opp2]));
    assert_eq!(
        fs::read(dir.join("events.jsonl")).unwrap(),
        b"{\"event\":1}\n{\"event\":2}\n"
    );
    assert_eq!(
        fs::read(dir.join("decisions.jsonl")).unwrap(),
        b"{\"decision\":\"d1\"}\n{\"decision\":\"d2\"}\n"
    );
    assert!(!dir.join(".record-save-pending").exists());
}

#[test]
fn commit_rejects_stale_hash_wrong_game_unsupported_version_and_bad_append_without_mutation() {
    let (_root, dir, mut owner) = setup();
    let before = state_hash(1);
    let after = state_hash(2);
    let orig_manifest = fs::read(dir.join("manifest.json")).unwrap();
    let orig_checkpoint = fs::read(dir.join("checkpoint.json")).unwrap();
    fn unchanged<'a>() -> [JournalUpdate<'a>; 4] {
        [
            JournalUpdate::Unchanged,
            JournalUpdate::Unchanged,
            JournalUpdate::Unchanged,
            JournalUpdate::Unchanged,
        ]
    }

    // Stale previous_state_hash.
    let err = owner
        .commit(RecordUpdate {
            previous_state_hash: &state_hash(99),
            manifest: &manifest(&after),
            checkpoint: &checkpoint(&after, 2),
            journals: unchanged(),
        })
        .unwrap_err();
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);

    // Wrong game_id in manifest.
    let foreign_manifest = serde_json::to_vec(&serde_json::json!({
        "schema_version": 3, "game_id": "other-game", "final_state_hash": after,
    }))
    .unwrap();
    assert_eq!(
        owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &foreign_manifest,
                checkpoint: &checkpoint(&after, 2),
                journals: unchanged(),
            })
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::InvalidData
    );

    // Wrong game_id in checkpoint state.
    let foreign_checkpoint = serde_json::to_vec(&serde_json::json!({
        "schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": after,
        "state": {"game_id": "other-game", "revision": 2},
    }))
    .unwrap();
    assert_eq!(
        owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &manifest(&after),
                checkpoint: &foreign_checkpoint,
                journals: unchanged(),
            })
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::InvalidData
    );

    // Unsupported historical schema version in manifest or checkpoint.
    let old_manifest = serde_json::to_vec(&serde_json::json!({
        "schema_version": 2, "game_id": GAME_ID, "final_state_hash": after,
    }))
    .unwrap();
    let old_checkpoint = serde_json::to_vec(&serde_json::json!({
        "schema_version": 2, "kind": "authoritative-checkpoint", "state_hash": after,
        "state": {"game_id": GAME_ID, "revision": 2},
    }))
    .unwrap();
    let next_manifest = manifest(&after);
    for (m, c) in [
        (old_manifest.as_slice(), checkpoint(&after, 2)),
        (next_manifest.as_slice(), old_checkpoint),
    ] {
        assert_eq!(
            owner
                .commit(RecordUpdate {
                    previous_state_hash: &before,
                    manifest: m,
                    checkpoint: &c,
                    journals: unchanged(),
                })
                .unwrap_err()
                .kind(),
            std::io::ErrorKind::InvalidData
        );
    }

    // Manifest/checkpoint final_state_hash disagreement.
    assert_eq!(
        owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &manifest(&state_hash(3)),
                checkpoint: &checkpoint(&after, 2),
                journals: unchanged(),
            })
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::InvalidData
    );

    // Journal append missing trailing newline rolls back cleanly.
    assert_eq!(
        owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &manifest(&after),
                checkpoint: &checkpoint(&after, 2),
                journals: [
                    JournalUpdate::Append {
                        previous_bytes: COMMITTED_ROWS.len() as u64,
                        suffix: b"{\"sequence\":2}",
                    },
                    JournalUpdate::Unchanged,
                    JournalUpdate::Unchanged,
                    JournalUpdate::Unchanged,
                ],
            })
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::InvalidData
    );

    // Journal append to nonexistent file rolls back cleanly.
    assert_eq!(
        owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &manifest(&after),
                checkpoint: &checkpoint(&after, 2),
                journals: [
                    JournalUpdate::Unchanged,
                    JournalUpdate::Append {
                        previous_bytes: 0,
                        suffix: b"{\"event\":1}\n",
                    },
                    JournalUpdate::Unchanged,
                    JournalUpdate::Unchanged,
                ],
            })
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::InvalidData
    );

    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), orig_manifest);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        orig_checkpoint
    );
    assert_eq!(
        fs::read(dir.join("commands.jsonl")).unwrap(),
        COMMITTED_ROWS
    );
    assert!(!dir.join("events.jsonl").exists());
    assert!(!dir.join(".record-save-pending").exists());
}

#[test]
fn commit_with_short_opportunity_journal_rolls_back_atomically() {
    let (_root, dir, mut owner) = setup();
    let before = state_hash(1);
    let opp1 = serde_json::json!({"decision": "d1"});
    let opp2 = serde_json::json!({"decision": "d2"});
    let target_hash = state_hash_with_opportunities(2, &[opp1.clone(), opp2]);
    let opp1_line = format!("{opp1}\n");

    let error = owner
        .commit(RecordUpdate {
            previous_state_hash: &before,
            manifest: &manifest(&target_hash),
            checkpoint: &checkpoint_with_opportunities(&target_hash, 2, 2),
            journals: [
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
                JournalUpdate::Append {
                    previous_bytes: 0,
                    suffix: opp1_line.as_bytes(),
                },
            ],
        })
        .unwrap_err();
    assert_eq!(error.kind(), std::io::ErrorKind::InvalidData);
    assert_eq!(
        owner.read_verified_checkpoint().unwrap().state_hash(),
        before
    );
    assert_eq!(fs::read(dir.join("opportunities.jsonl")).unwrap(), b"");
    assert!(!dir.join(".record-save-pending").exists());
}

#[test]
fn recover_interrupted_save_truncates_partial_appends_and_rejects_corrupt_backups() {
    let (_root, dir, mut owner) = setup();
    let before = state_hash(1);
    let orig_manifest = manifest(&before);
    let orig_checkpoint = checkpoint(&before, 1);

    let pending = dir.join(".record-save-pending");
    fs::create_dir(&pending).unwrap();
    fs::write(pending.join("manifest.json"), &orig_manifest).unwrap();
    fs::write(pending.join("checkpoint.json"), &orig_checkpoint).unwrap();
    let mut extended_backup = COMMITTED_ROWS.to_vec();
    extended_backup.extend_from_slice(b"{\"sequence\":99}\n");
    fs::write(pending.join("commands.jsonl"), &extended_backup).unwrap();
    fs::write(pending.join("opportunities.jsonl"), b"").unwrap();
    fs::write(
        pending.join("journal-prefix-sizes.json"),
        serde_json::to_vec(&serde_json::json!({
            "commands.jsonl": COMMITTED_ROWS.len(),
            "opportunities.jsonl": 0,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(dir.join("events.jsonl"), b"{\"partial\":true}\n").unwrap();

    // Reading while recovery marker exists must fail closed.
    let blocked = owner.read_verified_checkpoint().err().unwrap();
    assert_eq!(blocked.kind(), std::io::ErrorKind::InvalidData);
    assert!(blocked.to_string().contains("recovered"));

    owner.recover_interrupted_save().unwrap();
    assert!(!pending.exists());
    assert!(!dir.join("events.jsonl").exists());
    assert_eq!(
        fs::read(dir.join("commands.jsonl")).unwrap(),
        COMMITTED_ROWS
    );
    assert_eq!(
        owner.read_verified_checkpoint().unwrap().state_hash(),
        before
    );
    owner.recover_interrupted_save().unwrap();

    // Incomplete backup (missing checkpoint.json) fails closed.
    fs::create_dir(&pending).unwrap();
    fs::write(pending.join("manifest.json"), &orig_manifest).unwrap();
    assert_eq!(
        owner.recover_interrupted_save().unwrap_err().kind(),
        std::io::ErrorKind::InvalidData
    );
    fs::remove_dir_all(&pending).unwrap();

    // Wrong game_id in backup manifest fails closed.
    fs::create_dir(&pending).unwrap();
    fs::write(
        pending.join("manifest.json"),
        serde_json::to_vec(&serde_json::json!({
            "schema_version": 3, "game_id": "foreign-game", "final_state_hash": before,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(pending.join("checkpoint.json"), &orig_checkpoint).unwrap();
    assert_eq!(
        owner.recover_interrupted_save().unwrap_err().kind(),
        std::io::ErrorKind::InvalidData
    );
    fs::remove_dir_all(&pending).unwrap();

    // Unknown journal name in journal-prefix-sizes.json fails closed.
    fs::create_dir(&pending).unwrap();
    fs::write(pending.join("manifest.json"), &orig_manifest).unwrap();
    fs::write(pending.join("checkpoint.json"), &orig_checkpoint).unwrap();
    fs::write(
        pending.join("journal-prefix-sizes.json"),
        serde_json::to_vec(&serde_json::json!({ "unknown.jsonl": 0 })).unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.recover_interrupted_save().unwrap_err().kind(),
        std::io::ErrorKind::InvalidData
    );
    fs::remove_dir_all(&pending).unwrap();

    // Backup journal shorter than recorded prefix length fails closed.
    fs::create_dir(&pending).unwrap();
    fs::write(pending.join("manifest.json"), &orig_manifest).unwrap();
    fs::write(pending.join("checkpoint.json"), &orig_checkpoint).unwrap();
    fs::write(pending.join("commands.jsonl"), b"short").unwrap();
    fs::write(
        pending.join("journal-prefix-sizes.json"),
        serde_json::to_vec(&serde_json::json!({ "commands.jsonl": 100 })).unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.recover_interrupted_save().unwrap_err().kind(),
        std::io::ErrorKind::InvalidData
    );
}
