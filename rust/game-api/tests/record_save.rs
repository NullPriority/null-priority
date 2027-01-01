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

fn sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn write_canonical_json(value: &serde_json::Value, out: &mut Vec<u8>) {
    match value {
        serde_json::Value::Object(map) => {
            out.push(b'{');
            let mut entries: Vec<_> = map.iter().collect();
            entries.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, entry)) in entries.into_iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, key).unwrap();
                out.push(b':');
                write_canonical_json(entry, out);
            }
            out.push(b'}');
        }
        serde_json::Value::Array(items) => {
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                write_canonical_json(item, out);
            }
            out.push(b']');
        }
        _ => serde_json::to_writer(out, value).unwrap(),
    }
}

fn canonical_state_hash(state: &serde_json::Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), serde_json::json!([]));
    map.insert("capabilities".into(), serde_json::json!({}));
    if map.get("monarch").is_some_and(serde_json::Value::is_null) {
        map.remove("monarch");
    }
    let mut bytes = Vec::new();
    write_canonical_json(&normalized, &mut bytes);
    sha256_hex(&bytes)
}

fn unchanged_journals<'a>() -> [JournalUpdate<'a>; 4] {
    [
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
    ]
}

#[test]
fn cold_reopen_enforces_schema_versions_and_preserves_state_version_vocabulary_markers() {
    let (root, dir, mut owner) = setup();
    let before = state_hash(1);
    let orig_manifest = fs::read(dir.join("manifest.json")).unwrap();
    let orig_checkpoint = fs::read(dir.join("checkpoint.json")).unwrap();

    // Reject absent, null, wrong-type, historical (1, 2), and unsupported (0, 4, 99)
    // schema_version in both manifest and checkpoint without mutating committed bytes.
    let bad_manifest_cases = [
        serde_json::json!({ "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": null, "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": "3", "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": 0, "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": 1, "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": 2, "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": 4, "game_id": GAME_ID, "final_state_hash": before }),
        serde_json::json!({ "schema_version": 99, "game_id": GAME_ID, "final_state_hash": before }),
    ];
    let valid_checkpoint = checkpoint(&before, 2);
    for case in bad_manifest_cases {
        let bytes = serde_json::to_vec(&case).unwrap();
        let err = owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &bytes,
                checkpoint: &valid_checkpoint,
                journals: unchanged_journals(),
            })
            .unwrap_err();
        assert_eq!(err.kind(), std::io::ErrorKind::InvalidData, "{case}");
    }

    let bad_checkpoint_cases = [
        serde_json::json!({
            "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": null, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": "3", "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": 0, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": 1, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": 2, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": 4, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
        serde_json::json!({
            "schema_version": 99, "kind": "authoritative-checkpoint", "state_hash": before,
            "state": {"game_id": GAME_ID, "revision": 2},
        }),
    ];
    let valid_manifest = manifest(&before);
    for case in bad_checkpoint_cases {
        let bytes = serde_json::to_vec(&case).unwrap();
        let err = owner
            .commit(RecordUpdate {
                previous_state_hash: &before,
                manifest: &valid_manifest,
                checkpoint: &bytes,
                journals: unchanged_journals(),
            })
            .unwrap_err();
        assert_eq!(err.kind(), std::io::ErrorKind::InvalidData, "{case}");
    }

    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), orig_manifest);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        orig_checkpoint
    );

    // State version vocabulary markers covering absent (omitted), explicit null,
    // current, and supported-historical values round-trip identically on cold reopen.
    let marker_state = serde_json::json!({
        "game_id": GAME_ID,
        "revision": 2,
        "events": [],
        "capabilities": {},
        // departed_turn_boundary_version intentionally absent
        "registered_identity_version": null,
        "state_version": 3,
        "control_history_version": 1,
        "mana_auto_payment_preference_version": 2,
        "characteristic_query_boundary_version": 3,
        "stack_resolution_authority_version": 1,
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
    });
    let mut marker_hash_state = marker_state.clone();
    marker_hash_state
        .as_object_mut()
        .unwrap()
        .insert("action_opportunities".into(), serde_json::json!([]));
    let marker_hash = canonical_state_hash(&marker_hash_state);
    let marker_manifest = manifest(&marker_hash);
    let marker_checkpoint = serde_json::to_vec(&serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": marker_hash,
        "opportunity_journal_rows": 0,
        "state": marker_state,
    }))
    .unwrap();
    owner
        .commit(RecordUpdate {
            previous_state_hash: &before,
            manifest: &marker_manifest,
            checkpoint: &marker_checkpoint,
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
        .unwrap();

    drop(owner);
    let reopened = GameRecordDirectory::open(root.path(), GAME_ID).unwrap();
    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), marker_manifest);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        marker_checkpoint
    );
    let verified = reopened.read_verified_checkpoint().unwrap();
    assert_eq!(verified.state_hash(), marker_hash);
    assert!(verified.state_member("departed_turn_boundary_version").is_none());
    assert_eq!(
        verified
            .state_member("registered_identity_version")
            .unwrap()
            .get(),
        "null"
    );
    assert_eq!(verified.state_member("state_version").unwrap().get(), "3");
    assert_eq!(
        verified
            .state_member("control_history_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        verified
            .state_member("mana_auto_payment_preference_version")
            .unwrap()
            .get(),
        "2"
    );
    assert_eq!(
        verified
            .state_member("characteristic_query_boundary_version")
            .unwrap()
            .get(),
        "3"
    );
    assert_eq!(
        verified
            .state_member("stack_resolution_authority_version")
            .unwrap()
            .get(),
        "1"
    );

    // Explicit null opportunity_journal_rows is rejected on cold reopen.
    let null_rows_checkpoint = serde_json::to_vec(&serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": marker_hash,
        "opportunity_journal_rows": null,
        "state": marker_state,
    }))
    .unwrap();
    fs::write(dir.join("checkpoint.json"), &null_rows_checkpoint).unwrap();
    assert_eq!(
        reopened.read_verified_checkpoint().unwrap_err().kind(),
        std::io::ErrorKind::InvalidData
    );
}

#[test]
fn cold_reopen_preserves_bytes_hashes_and_rejects_tamper_for_2p_and_4p_eliminated_seats() {
    for (game_id, turn_order, eliminated, departed_life) in [
        (
            "elim-2p-01",
            serde_json::json!(["A", "B"]),
            serde_json::json!(["B"]),
            serde_json::json!({"B": 0}),
        ),
        (
            "elim-4p-01",
            serde_json::json!(["A", "B", "C", "D"]),
            serde_json::json!(["B", "D"]),
            serde_json::json!({"B": -2, "D": 0}),
        ),
    ] {
        let root = tempfile::tempdir().unwrap();
        let dir = root.path().join(game_id);
        fs::create_dir(&dir).unwrap();
        let initial_state = serde_json::json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
            "turn_order": turn_order,
            "eliminated_players": [],
            "departed_life": {},
        });
        let initial_hash = canonical_state_hash(&initial_state);
        fs::write(
            dir.join("manifest.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema_version": 3, "game_id": game_id, "final_state_hash": initial_hash,
            }))
            .unwrap(),
        )
        .unwrap();
        fs::write(
            dir.join("checkpoint.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema_version": 3, "kind": "authoritative-checkpoint",
                "state_hash": initial_hash, "state": initial_state,
            }))
            .unwrap(),
        )
        .unwrap();
        fs::write(dir.join("commands.jsonl"), COMMITTED_ROWS).unwrap();
        fs::write(dir.join("opportunities.jsonl"), b"").unwrap();

        let mut owner = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let next_state = serde_json::json!({
            "game_id": game_id,
            "revision": 2,
            "events": [],
            "capabilities": {},
            "turn_order": turn_order,
            "eliminated_players": eliminated,
            "departed_life": departed_life,
        });
        let next_hash = canonical_state_hash(&next_state);
        let next_manifest = serde_json::to_vec(&serde_json::json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": next_hash,
        }))
        .unwrap();
        let next_checkpoint = serde_json::to_vec(&serde_json::json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": next_hash, "state": next_state,
        }))
        .unwrap();
        owner
            .commit(RecordUpdate {
                previous_state_hash: &initial_hash,
                manifest: &next_manifest,
                checkpoint: &next_checkpoint,
                journals: [
                    JournalUpdate::Append {
                        previous_bytes: COMMITTED_ROWS.len() as u64,
                        suffix: b"{\"sequence\":2}\n",
                    },
                    JournalUpdate::Replace(b"{\"event\":2}\n"),
                    JournalUpdate::Replace(b"{\"decision\":2}\n"),
                    JournalUpdate::Unchanged,
                ],
            })
            .unwrap();
        drop(owner);

        // Cold reopen confirms exact bytes and SHA-256 digests.
        let reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let disk_manifest = fs::read(dir.join("manifest.json")).unwrap();
        let disk_checkpoint = fs::read(dir.join("checkpoint.json")).unwrap();
        assert_eq!(disk_manifest, next_manifest);
        assert_eq!(disk_checkpoint, next_checkpoint);
        assert_eq!(sha256_hex(&disk_manifest), sha256_hex(&next_manifest));
        assert_eq!(sha256_hex(&disk_checkpoint), sha256_hex(&next_checkpoint));
        let verified = reopened.read_verified_checkpoint().unwrap();
        assert_eq!(verified.state_hash(), next_hash);
        assert_eq!(verified.revision(), 2);
        let saved_eliminated: serde_json::Value = serde_json::from_str(
            verified
                .state_member("eliminated_players")
                .unwrap()
                .get(),
        )
        .unwrap();
        assert_eq!(saved_eliminated, eliminated);

        // Tamper: byte flip in checkpoint.json fails closed.
        let mut flipped = disk_checkpoint.clone();
        let pos = flipped.iter().position(|b| *b == b'2').unwrap();
        flipped[pos] = b'9';
        fs::write(dir.join("checkpoint.json"), &flipped).unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Tamper: truncated checkpoint.json fails closed.
        fs::write(
            dir.join("checkpoint.json"),
            &disk_checkpoint[..disk_checkpoint.len() / 2],
        )
        .unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Tamper: trailing garbage fails closed.
        let mut trailing = disk_checkpoint.clone();
        trailing.extend_from_slice(b"junk");
        fs::write(dir.join("checkpoint.json"), &trailing).unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Tamper: manifest hash mismatch fails closed.
        fs::write(dir.join("checkpoint.json"), &disk_checkpoint).unwrap();
        let bogus_manifest = serde_json::to_vec(&serde_json::json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": "f".repeat(64),
        }))
        .unwrap();
        fs::write(dir.join("manifest.json"), &bogus_manifest).unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Tamper: malformed manifest JSON fails closed.
        fs::write(dir.join("manifest.json"), b"{corrupt").unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Tamper: wrong game_id in manifest fails closed.
        fs::write(
            dir.join("manifest.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema_version": 3, "game_id": "foreign-game-99", "final_state_hash": next_hash,
            }))
            .unwrap(),
        )
        .unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );

        // Restore valid manifest/checkpoint and verify unrecovered marker fails closed.
        fs::write(dir.join("manifest.json"), &disk_manifest).unwrap();
        fs::write(dir.join("checkpoint.json"), &disk_checkpoint).unwrap();
        fs::create_dir(dir.join(".record-save-pending")).unwrap();
        assert_eq!(
            reopened.read_verified_checkpoint().unwrap_err().kind(),
            std::io::ErrorKind::InvalidData
        );
    }
}

#[cfg(feature = "native-game")]
mod live_cold_reopen {
    use super::{COMMITTED_ROWS, canonical_state_hash, sha256_hex, unchanged_journals};
    use _np_rules_native::game::{
        Catalog, Game, Observation, Viewer,
        artifacts::{
            AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost,
            ActivationRequirements, ActivationResult, ActivationSpec, ActivationTiming,
            CapabilityProfile, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
            ManaOutput,
        },
        rules_profile::{ConfigMarker, StateMarker, StockCodecOutcome},
        state::{DeckSetup, GameConfig, GameResult, PlayerSetup, SeatId, Snapshot},
        wire::{Action, ChoiceInput, ChoiceValue, Command, Selection},
    };
    use null_priority_game_api::{GameRecordDirectory, JournalUpdate, RecordUpdate};
    use serde_json::{Value, json};
    use std::fs;
    use std::sync::Arc;

    const PLAINS_ID: &str = "10000000-0000-4000-8000-000000000001";
    const ISLAND_ID: &str = "10000000-0000-4000-8000-000000000002";
    const MOUNTAIN_ID: &str = "10000000-0000-4000-8000-000000000003";
    const FOREST_ID: &str = "10000000-0000-4000-8000-000000000004";
    const CREATURES_PER_DECK: usize = 39;
    const LANDS_PER_DECK: usize = 60;

    fn card_id(group: u8, index: usize) -> String {
        format!("20000000-0000-4000-80{group:02x}-{index:012x}")
    }

    fn provenance() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        }
    }

    fn basic_land(id: &str, name: &str, subtype: &str, color: ManaColor) -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![subtype.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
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
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn creature_card(
        id: String,
        name: String,
        color: ManaColor,
        legendary: bool,
        generic: u16,
        power: i32,
        toughness: i32,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.clone(),
            name,
            card_types: vec![CardType::Creature],
            legendary,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["soldier".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords: Vec::new(),
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost { generic, colored }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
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
            }],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn build_commander_fixture(seats: usize) -> (Arc<Catalog>, Vec<PlayerSetup>) {
        assert!((2..=4).contains(&seats));
        let specs = [
            ("A", PLAINS_ID, "Plains", "plains", ManaColor::White, 1u8),
            ("B", ISLAND_ID, "Island", "island", ManaColor::Blue, 2u8),
            ("C", MOUNTAIN_ID, "Mountain", "mountain", ManaColor::Red, 3u8),
            ("D", FOREST_ID, "Forest", "forest", ManaColor::Green, 4u8),
        ];
        let mut cards = Vec::new();
        let mut players = Vec::new();
        for &(label, land_id, land_name, subtype, color, group) in &specs[..seats] {
            cards.push(basic_land(land_id, land_name, subtype, color));
            let commander_id = card_id(group, 0);
            cards.push(creature_card(
                commander_id.clone(),
                format!("Commander {label}"),
                color,
                true,
                1,
                2,
                2,
            ));
            let mut library = Vec::with_capacity(CREATURES_PER_DECK + LANDS_PER_DECK);
            for index in 1..=CREATURES_PER_DECK {
                let id = card_id(group, index);
                let generic = (index % 4) as u16;
                let power = 1 + (index % 4) as i32;
                let toughness = 1 + ((index + 1) % 4) as i32;
                cards.push(creature_card(
                    id.clone(),
                    format!("Troop {label}-{index}"),
                    color,
                    false,
                    generic,
                    power,
                    toughness,
                ));
                library.push(id);
            }
            for _ in 0..LANDS_PER_DECK {
                library.push(land_id.to_owned());
            }
            assert_eq!(library.len(), 99);
            players.push(PlayerSetup {
                label: label.into(),
                library,
                commanders: vec![commander_id],
            });
        }
        let programs: Vec<(&str, &str)> = cards
            .iter()
            .map(|card| (card.id.as_str(), card.source.card_program_fingerprint.as_str()))
            .collect();
        let profile_sha = canonical_state_hash_raw(&json!({
            "profile": CapabilityProfile::CommanderReview,
            "programs": programs,
        }));
        let mut pack = json!({
            "schema_version": 3,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v0-test-fixture",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": "0".repeat(64),
                "oracle_source_sha256": "0".repeat(64),
                "rulings_source_sha256": "0".repeat(64),
                "capability_registry_fingerprint": "0".repeat(64),
                "capability_evidence_fingerprint": "0".repeat(64),
                "authoring_inputs_sha256": "0".repeat(64),
                "producer_extension_sha256": "0".repeat(64),
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": profile_sha,
                },
            },
            "cards": cards,
            "decks": [],
            "token_definitions": [],
        });
        let fp = canonical_state_hash_raw(&pack);
        pack["fingerprint"] = json!(fp);
        let bytes = serde_json::to_vec(&pack).unwrap();
        let catalog = Arc::new(Catalog::from_json(&bytes).unwrap());
        (catalog, players)
    }

    fn canonical_state_hash_raw(value: &Value) -> String {
        let mut bytes = Vec::new();
        super::write_canonical_json(value, &mut bytes);
        sha256_hex(&bytes)
    }

    fn keep_all_opening_hands(game: &mut Game) {
        let mut steps = 0;
        while let Some(owner) = game.decision_owner() {
            let decision = game.observe(Viewer::Seat(owner)).unwrap().decision.unwrap();
            let Some(keep) = decision.offers.iter().find(|offer| offer.action == Action::Keep)
            else {
                break;
            };
            game.submit(&Command {
                pilot: owner,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: keep.id,
                selection: Selection::default(),
            })
            .unwrap();
            steps += 1;
            assert!(steps <= 8, "opening keep loop exceeded bound");
        }
    }

    fn advance_to_seat(game: &mut Game, target: SeatId) {
        let mut steps = 0;
        while game.decision_owner() != Some(target) {
            let owner = game.decision_owner().expect("live game must have decision owner");
            let decision = game.observe(Viewer::Seat(owner)).unwrap().decision.unwrap();
            let pass = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Pass && offer.choices.is_empty())
                .expect("ordinary pass offer must exist");
            game.submit(&Command {
                pilot: owner,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
            steps += 1;
            assert!(steps <= 32, "did not reach seat {target:?} within bound");
        }
    }

    fn concede_seat(game: &mut Game, seat: SeatId) {
        advance_to_seat(game, seat);
        let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
        let concede = decision
            .offers
            .iter()
            .find(|offer| offer.action == Action::Concede)
            .expect("concede offer must exist at priority");
        game.submit(&Command {
            pilot: seat,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: concede.id,
            selection: Selection {
                choices: vec![ChoiceInput {
                    slot: "concede".into(),
                    values: vec![ChoiceValue::Option {
                        id: "confirm".into(),
                    }],
                }],
            },
        })
        .unwrap();
    }

    fn assert_observations_identical(before: &Observation, after: &Observation, context: &str) {
        assert_eq!(before.game_id, after.game_id, "{context}: game_id");
        assert_eq!(before.viewer, after.viewer, "{context}: viewer");
        assert_eq!(before.revision, after.revision, "{context}: revision");
        assert_eq!(before.event, after.event, "{context}: event");
        assert_eq!(before.passes, after.passes, "{context}: passes");
        assert_eq!(before.turn, after.turn, "{context}: turn");
        assert_eq!(before.attacks, after.attacks, "{context}: attacks");
        assert_eq!(before.blocks, after.blocks, "{context}: blocks");
        assert_eq!(before.result, after.result, "{context}: result");
        assert_eq!(before.decision, after.decision, "{context}: decision/offers");
        assert_eq!(before.players.len(), after.players.len(), "{context}: players len");
        for (lhs, rhs) in before.players.iter().zip(after.players.iter()) {
            assert_eq!(lhs.seat, rhs.seat, "{context}: seat");
            assert_eq!(lhs.label, rhs.label, "{context}: label");
            assert_eq!(lhs.life, rhs.life, "{context}: life");
            assert_eq!(lhs.poison, rhs.poison, "{context}: poison");
            assert_eq!(lhs.energy, rhs.energy, "{context}: energy");
            assert_eq!(lhs.turns_begun, rhs.turns_begun, "{context}: turns_begun");
            assert_eq!(
                lhs.land_plays_remaining, rhs.land_plays_remaining,
                "{context}: land_plays_remaining"
            );
            assert_eq!(lhs.eliminated, rhs.eliminated, "{context}: eliminated");
            assert_eq!(lhs.mana, rhs.mana, "{context}: mana");
            assert_eq!(lhs.hand_count, rhs.hand_count, "{context}: hand_count");
            assert_eq!(lhs.library_count, rhs.library_count, "{context}: library_count");
            fn refs(
                cards: &[_np_rules_native::game::view::CardView],
            ) -> Vec<(&str, Option<&str>, bool)> {
                cards
                    .iter()
                    .map(|c| (c.public_ref.as_str(), c.definition.as_deref(), c.tapped))
                    .collect()
            }
            assert_eq!(refs(&lhs.hand), refs(&rhs.hand), "{context}: hand");
            assert_eq!(
                refs(&lhs.known_library_top),
                refs(&rhs.known_library_top),
                "{context}: known_library_top"
            );
            assert_eq!(
                refs(&lhs.battlefield),
                refs(&rhs.battlefield),
                "{context}: battlefield"
            );
            assert_eq!(
                refs(&lhs.graveyard),
                refs(&rhs.graveyard),
                "{context}: graveyard"
            );
            assert_eq!(refs(&lhs.exile), refs(&rhs.exile), "{context}: exile");
            assert_eq!(refs(&lhs.command), refs(&rhs.command), "{context}: command");
        }
    }

    fn save_and_cold_reopen(
        root: &std::path::Path,
        game_id: &str,
        previous_hash: Option<&str>,
        previous_command_bytes: u64,
        revision: u64,
        catalog: &Arc<Catalog>,
        live: &Game,
    ) -> (Game, String, Vec<u8>, Vec<u8>, Vec<u8>) {
        let dir = root.join(game_id);
        let snap_bytes = serde_json::to_vec(&live.snapshot()).unwrap();
        let snap_value: Value = serde_json::from_slice(&snap_bytes).unwrap();
        let state = json!({
            "game_id": game_id,
            "revision": revision,
            "events": [],
            "capabilities": {},
            "native_snapshot": snap_value,
        });
        let state_hash = canonical_state_hash(&state);
        let manifest_bytes = serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": state_hash,
        }))
        .unwrap();
        let checkpoint_bytes = serde_json::to_vec(&json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": state_hash,
            "state": state,
        }))
        .unwrap();

        let cmd_line = format!("{{\"sequence\":{revision}}}\n");
        if let Some(prev_hash) = previous_hash {
            let mut owner = GameRecordDirectory::open(root, game_id).unwrap();
            owner
                .commit(RecordUpdate {
                    previous_state_hash: prev_hash,
                    manifest: &manifest_bytes,
                    checkpoint: &checkpoint_bytes,
                    journals: [
                        JournalUpdate::Append {
                            previous_bytes: previous_command_bytes,
                            suffix: cmd_line.as_bytes(),
                        },
                        JournalUpdate::Unchanged,
                        JournalUpdate::Unchanged,
                        JournalUpdate::Unchanged,
                    ],
                })
                .unwrap();
        } else {
            fs::create_dir(&dir).unwrap();
            fs::write(dir.join("manifest.json"), &manifest_bytes).unwrap();
            fs::write(dir.join("checkpoint.json"), &checkpoint_bytes).unwrap();
            fs::write(dir.join("commands.jsonl"), COMMITTED_ROWS).unwrap();
            fs::write(dir.join("opportunities.jsonl"), b"").unwrap();
        }

        let reopened_dir = GameRecordDirectory::open(root, game_id).unwrap();
        assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), manifest_bytes);
        assert_eq!(
            fs::read(dir.join("checkpoint.json")).unwrap(),
            checkpoint_bytes
        );
        let verified = reopened_dir.read_verified_checkpoint().unwrap();
        assert_eq!(verified.state_hash(), state_hash);
        assert_eq!(verified.revision(), revision);
        let raw_snap = verified.state_member("native_snapshot").unwrap().get();
        let reopened_snap: Snapshot = serde_json::from_str(raw_snap).unwrap();
        assert_eq!(serde_json::to_vec(&reopened_snap).unwrap(), snap_bytes);
        let reopened_game = Game::restore(Arc::clone(catalog), reopened_snap).unwrap();
        assert_eq!(
            serde_json::to_vec(&reopened_game.snapshot()).unwrap(),
            snap_bytes
        );
        (
            reopened_game,
            state_hash,
            manifest_bytes,
            checkpoint_bytes,
            snap_bytes,
        )
    }

    fn verify_all_views_match(
        live: &Game,
        reopened: &Game,
        seats: u16,
        eliminated: &[SeatId],
        label: &str,
    ) {
        for seat_idx in 0..seats {
            let seat = SeatId(seat_idx);
            let before = live.observe(Viewer::Seat(seat)).unwrap();
            let after = reopened.observe(Viewer::Seat(seat)).unwrap();
            assert_observations_identical(&before, &after, &format!("{label} seat {seat_idx}"));
            if eliminated.contains(&seat) {
                assert_eq!(
                    after.viewer,
                    Viewer::Spectator,
                    "{label}: eliminated seat {seat_idx} must project as spectator"
                );
                assert!(
                    after.decision.is_none(),
                    "{label}: eliminated seat {seat_idx} must have no decision offers"
                );
                assert!(
                    after.players[usize::from(seat_idx)].eliminated,
                    "{label}: seat {seat_idx} must report eliminated"
                );
            }
        }
        let spec_before = live.observe(Viewer::Spectator).unwrap();
        let spec_after = reopened.observe(Viewer::Spectator).unwrap();
        assert_observations_identical(&spec_before, &spec_after, &format!("{label} spectator"));
        assert!(spec_after.decision.is_none());
        assert!(
            spec_after.players.iter().all(|p| p.hand.is_empty()),
            "{label}: spectator must never observe private hands"
        );
    }

    fn assert_snapshot_tamper_rejected(catalog: &Arc<Catalog>, snap_bytes: &[u8]) {
        // Truncated / malformed snapshot JSON.
        assert!(serde_json::from_slice::<Snapshot>(&snap_bytes[..snap_bytes.len() / 2]).is_err());

        // Missing snapshot version.
        let mut missing_ver: Value = serde_json::from_slice(snap_bytes).unwrap();
        missing_ver.as_object_mut().unwrap().remove("version");
        assert!(serde_json::from_value::<Snapshot>(missing_ver).is_err());

        // Unsupported snapshot versions (0, 99).
        for version in [0_u32, 99] {
            let mut bad_ver: Value = serde_json::from_slice(snap_bytes).unwrap();
            bad_ver["version"] = json!(version);
            let decoded: Snapshot = serde_json::from_value(bad_ver).unwrap();
            assert!(
                Game::restore(Arc::clone(catalog), decoded).is_err(),
                "snapshot version {version} must be rejected"
            );
        }

        // Wrong catalog fingerprint.
        let mut bad_fp: Value = serde_json::from_slice(snap_bytes).unwrap();
        bad_fp["catalog_fingerprint"] = json!("0".repeat(64));
        let decoded: Snapshot = serde_json::from_value(bad_fp).unwrap();
        assert!(Game::restore(Arc::clone(catalog), decoded).is_err());
    }

    #[test]
    fn live_2p_cold_save_reopen_preserves_bytes_hashes_views_and_rejects_tamper() {
        let game_id = "live-2p-cold-01";
        let (catalog, players) = build_commander_fixture(2);
        let mut live = Game::create(
            Arc::clone(&catalog),
            DeckSetup {
                game_id: game_id.into(),
                players,
                seed: 20261230,
                first_player: SeatId(0),
                config: GameConfig::default(),
            },
        )
        .unwrap();
        keep_all_opening_hands(&mut live);

        // Save/reopen mid-game while both seats are live and verify identical next legal offers.
        let root = tempfile::tempdir().unwrap();
        let (reopened_live, hash1, _m1, _c1, snap1) =
            save_and_cold_reopen(root.path(), game_id, None, 0, 1, &catalog, &live);
        assert!(reopened_live.decision_owner().is_some());
        verify_all_views_match(&live, &reopened_live, 2, &[], "2p-live");
        assert_snapshot_tamper_rejected(&catalog, &snap1);

        // Eliminate seat B via concession, commit update, cold reopen, and verify terminal views.
        let mut progressed = reopened_live;
        concede_seat(&mut progressed, SeatId(1));
        assert!(progressed.is_over());
        let cmd_len = fs::read(root.path().join(game_id).join("commands.jsonl"))
            .unwrap()
            .len() as u64;
        let (reopened_done, _hash2, m2, c2, snap2) = save_and_cold_reopen(
            root.path(),
            game_id,
            Some(&hash1),
            cmd_len,
            2,
            &catalog,
            &progressed,
        );
        verify_all_views_match(
            &progressed,
            &reopened_done,
            2,
            &[SeatId(1)],
            "2p-after-concede",
        );
        assert_eq!(
            reopened_done.observe(Viewer::Spectator).unwrap().result,
            Some(GameResult::Winner(SeatId(0)))
        );
        assert_snapshot_tamper_rejected(&catalog, &snap2);

        // Disk corruption of committed checkpoint fails closed on cold reopen.
        let dir = root.path().join(game_id);
        let mut corrupted = c2.clone();
        let flip = corrupted.len() / 2;
        corrupted[flip] ^= 0x01;
        fs::write(dir.join("checkpoint.json"), &corrupted).unwrap();
        assert_eq!(
            GameRecordDirectory::open(root.path(), game_id)
                .unwrap()
                .read_verified_checkpoint()
                .unwrap_err()
                .kind(),
            std::io::ErrorKind::InvalidData
        );
        fs::write(dir.join("checkpoint.json"), &c2).unwrap();
        assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), m2);
    }

    #[test]
    fn live_4p_cold_save_reopen_with_eliminated_seats_preserves_offers_and_views() {
        let game_id = "live-4p-cold-01";
        let (catalog, players) = build_commander_fixture(4);
        let mut live = Game::create(
            Arc::clone(&catalog),
            DeckSetup {
                game_id: game_id.into(),
                players,
                seed: 20261231,
                first_player: SeatId(0),
                config: GameConfig::default(),
            },
        )
        .unwrap();
        keep_all_opening_hands(&mut live);

        // Eliminate seat B (1 eliminated, 3 surviving) and cold save/reopen.
        concede_seat(&mut live, SeatId(1));
        assert!(!live.is_over());
        let root = tempfile::tempdir().unwrap();
        let (reopened_1, hash1, _m1, _c1, snap1) =
            save_and_cold_reopen(root.path(), game_id, None, 0, 1, &catalog, &live);
        assert_eq!(reopened_1.decision_owner(), live.decision_owner());
        verify_all_views_match(
            &live,
            &reopened_1,
            4,
            &[SeatId(1)],
            "4p-one-eliminated",
        );
        assert_snapshot_tamper_rejected(&catalog, &snap1);

        // Resume from reopened game, eliminate seat D (2 eliminated, 2 surviving), and cold reopen.
        let mut progressed = reopened_1;
        concede_seat(&mut progressed, SeatId(3));
        assert!(!progressed.is_over());
        let cmd_len = fs::read(root.path().join(game_id).join("commands.jsonl"))
            .unwrap()
            .len() as u64;
        let (reopened_2, hash2, _m2, c2, snap2) = save_and_cold_reopen(
            root.path(),
            game_id,
            Some(&hash1),
            cmd_len,
            2,
            &catalog,
            &progressed,
        );
        assert_eq!(reopened_2.decision_owner(), progressed.decision_owner());
        verify_all_views_match(
            &progressed,
            &reopened_2,
            4,
            &[SeatId(1), SeatId(3)],
            "4p-two-eliminated",
        );
        assert_snapshot_tamper_rejected(&catalog, &snap2);

        // Stale base hash commit fails closed without altering disk bytes.
        let dir = root.path().join(game_id);
        let mut owner = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let err = owner
            .commit(RecordUpdate {
                previous_state_hash: &hash1,
                manifest: &fs::read(dir.join("manifest.json")).unwrap(),
                checkpoint: &c2,
                journals: unchanged_journals(),
            })
            .unwrap_err();
        assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);
        assert_eq!(
            owner.read_verified_checkpoint().unwrap().state_hash(),
            hash2
        );
    }

    #[test]
    fn version_vocabulary_markers_classify_absent_null_current_historical_and_unsupported() {
        assert_eq!(StateMarker::ALL.len(), 72);
        assert_eq!(ConfigMarker::ALL.len(), 6);

        // Absent (omitted) & null dialect classifications.
        assert_eq!(
            StateMarker::DepartedTurnBoundaryVersion.stock_wire_probe().omitted,
            StockCodecOutcome::Accepted
        );
        assert_eq!(
            StateMarker::DepartedTurnBoundaryVersion.stock_wire_probe().explicit_null,
            StockCodecOutcome::Accepted
        );
        assert_eq!(
            StateMarker::CastSourcePlacementVersion.stock_wire_probe().omitted,
            StockCodecOutcome::DecodeRejected
        );
        for null_strict in [
            StateMarker::EliminationEventPublicationVersion,
            StateMarker::PriorityConcessionStabilizationVersion,
            StateMarker::PostResolutionPriorityVersion,
        ] {
            assert_eq!(
                null_strict.stock_wire_probe().explicit_null,
                StockCodecOutcome::DecodeRejected,
                "{}",
                null_strict.wire_name()
            );
        }
        for marker in ConfigMarker::ALL {
            assert_eq!(
                marker.stock_wire_probe().explicit_null,
                StockCodecOutcome::DecodeRejected,
                "{}",
                marker.wire_name()
            );
        }

        // Current & supported-historical integer versions.
        for (marker, current, historical) in [
            (StateMarker::ControlHistoryVersion, 2_u64, &[1_u64][..]),
            (StateMarker::StackResolutionAuthorityVersion, 2, &[1][..]),
            (StateMarker::ManaAutoPaymentPreferenceVersion, 3, &[1, 2][..]),
            (StateMarker::CharacteristicQueryBoundaryVersion, 4, &[1, 2, 3][..]),
            (StateMarker::PrintedManaCostVersion, 4, &[1, 2, 3][..]),
        ] {
            let probe = marker.stock_wire_probe();
            assert_eq!(marker.supported_value(), Some(current));
            assert!(probe.accepted_small_integers.contains(&current));
            for prev in historical {
                assert!(
                    probe.accepted_small_integers.contains(prev),
                    "{} missing historical version {prev}",
                    marker.wire_name()
                );
            }
            assert!(!probe.accepted_small_integers.contains(&99));
            assert_eq!(probe.million, StockCodecOutcome::DecodeRejected);
        }

        // Open-range integer markers still pin explicit supported values.
        assert_eq!(StateMarker::StateVersion.supported_value(), Some(3));
        assert_eq!(
            StateMarker::CommanderDamageIdentityVersion.supported_value(),
            Some(2)
        );
        assert_eq!(
            ConfigMarker::MulliganBottomOnKeepVersion.supported_value(),
            Some(1)
        );
        assert_eq!(
            ConfigMarker::OpeningDrawStepVersion.supported_value(),
            Some(1)
        );
        assert_eq!(
            ConfigMarker::PrioritySpecialActionsVersion.supported_value(),
            Some(1)
        );

        // Unknown / unsupported future marker names are never admitted by vocabulary.
        assert!(!StateMarker::includes("unsupported_future_version"));
        assert!(!ConfigMarker::includes("unsupported_future_version"));
    }
}
