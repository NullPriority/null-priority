mod common;

use common::sha256;
use null_priority_game_api::{GameRecordDirectory, JournalUpdate, RecordUpdate};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, io, path::PathBuf};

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

fn canonical_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    sha256(&serde_json::to_vec(&normalized).unwrap())
}

fn write_state_record(
    root: &std::path::Path,
    game_id: &str,
    state: &Value,
) -> (GameRecordDirectory, String) {
    let directory = root.join(game_id);
    fs::create_dir_all(&directory).unwrap();
    let hash = canonical_hash(state);
    fs::write(
        directory.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        directory.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    (GameRecordDirectory::open(root, game_id).unwrap(), hash)
}

#[test]
fn tampered_hash_malformed_json_and_unsupported_schema_version_fail_closed() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "state-verify-001";
    let dir = root.path().join(game_id);
    let state = json!({
        "game_id": game_id,
        "revision": 1,
        "events": [],
        "capabilities": {},
    });
    let (owner, valid_hash) = write_state_record(root.path(), game_id, &state);
    assert_eq!(owner.read_verified_checkpoint().unwrap().state_hash(), valid_hash);

    // Invalid game_id strings rejected by open().
    for bad_id in ["", "short", "../escape", "bad space", "_leading"] {
        assert_eq!(
            GameRecordDirectory::open(root.path(), bad_id)
                .err()
                .unwrap()
                .kind(),
            io::ErrorKind::InvalidData,
            "{bad_id:?}"
        );
    }

    // Tampered hash matching manifest but disagreeing with payload fails closed.
    let fake_hash = "a".repeat(64);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": fake_hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": fake_hash, "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    // Unsupported historical schema versions rejected in manifest and checkpoint.
    for version in [0_u32, 1, 2, 4] {
        fs::write(
            dir.join("manifest.json"),
            serde_json::to_vec(&json!({
                "schema_version": version, "game_id": game_id, "final_state_hash": valid_hash,
            }))
            .unwrap(),
        )
        .unwrap();
        fs::write(
            dir.join("checkpoint.json"),
            serde_json::to_vec(&json!({
                "schema_version": 3, "kind": "authoritative-checkpoint",
                "state_hash": valid_hash, "state": state,
            }))
            .unwrap(),
        )
        .unwrap();
        assert_eq!(
            owner.read_verified_checkpoint().err().unwrap().kind(),
            io::ErrorKind::InvalidData,
            "manifest v{version}"
        );

        fs::write(
            dir.join("manifest.json"),
            serde_json::to_vec(&json!({
                "schema_version": 3, "game_id": game_id, "final_state_hash": valid_hash,
            }))
            .unwrap(),
        )
        .unwrap();
        fs::write(
            dir.join("checkpoint.json"),
            serde_json::to_vec(&json!({
                "schema_version": version, "kind": "authoritative-checkpoint",
                "state_hash": valid_hash, "state": state,
            }))
            .unwrap(),
        )
        .unwrap();
        assert_eq!(
            owner.read_verified_checkpoint().err().unwrap().kind(),
            io::ErrorKind::InvalidData,
            "checkpoint v{version}"
        );
    }

    // Wrong kind rejected.
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "scratch-checkpoint",
            "state_hash": valid_hash, "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    // Wrong game_id inside checkpoint state rejected.
    let mut wrong_game_state = state.clone();
    wrong_game_state["game_id"] = json!("other-game-002");
    let wrong_game_hash = canonical_hash(&wrong_game_state);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": wrong_game_hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": wrong_game_hash, "state": wrong_game_state,
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    // Declared null opportunity_journal_rows rejected.
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": valid_hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": valid_hash, "opportunity_journal_rows": null, "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    // Both external opportunity_journal_rows and inline action_opportunities rejected.
    let mut inline_state = state.clone();
    inline_state["action_opportunities"] = json!([{"decision": "d1"}]);
    let inline_hash = canonical_hash(&inline_state);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "game_id": game_id, "final_state_hash": inline_hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3, "kind": "authoritative-checkpoint",
            "state_hash": inline_hash, "opportunity_journal_rows": 1, "state": inline_state,
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );

    // Malformed JSON in checkpoint and manifest rejected.
    fs::write(dir.join("checkpoint.json"), b"{not json").unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );
    fs::write(dir.join("manifest.json"), b"{not json").unwrap();
    assert_eq!(
        owner.read_verified_checkpoint().err().unwrap().kind(),
        io::ErrorKind::InvalidData
    );
}

#[test]
fn draft_protects_owned_fields_and_roundtrips_player_counters_links_elimination_and_face_down_state()
{
    let root = tempfile::tempdir().unwrap();
    let game_id = "state-roundtrip-001";
    let state = json!({
        "game_id": game_id,
        "revision": 4,
        "events": [],
        "capabilities": {},
        "monarch": null,
        "turn_order": ["A", "B", "C"],
        "eliminated_players": ["B"],
        "departed_life": {"B": -3},
        "exile_links": [
            {
                "source": "A10",
                "subject": "C22",
                "arrival_event": 9,
                "lifetime": "return_on_source_departure",
            },
        ],
        "players": {
            "A": {
                "in_game": true,
                "poison": 3,
                "energy": 5,
                "counters": {"experience": 2, "rad": 4, "ticket": 1, "acorn": 1},
                "commander_damage_received": {"commander:C:1": 7},
                "zones": {"hand": ["A1", "A2"], "library": ["A3"]},
            },
            "B": {
                "in_game": false,
                "poison": 0,
                "energy": 0,
                "counters": {},
                "commander_damage_received": {"commander:A:1": 21},
                "zones": {"hand": [], "library": []},
            },
            "C": {
                "in_game": true,
                "poison": 0,
                "energy": 0,
                "counters": {},
                "commander_damage_received": {},
                "zones": {"hand": ["C1"], "library": ["C2"]},
            },
        },
        "cards": {
            "A5": {"object_id": "A5", "face_down": {"form": "morph"}},
            "A6": {"object_id": "A6", "face_down": {"form": "disguise"}},
            "A7": {"object_id": "A7", "face_down": {"form": "cloak"}},
            "A8": {"object_id": "A8", "face_down": {"form": "manifest"}},
            "A9": {"object_id": "A9", "zone": "exile", "foretold": true, "known_to": ["A"]},
        },
    });
    let (mut owner, hash_with_null_monarch) = write_state_record(root.path(), game_id, &state);
    let mut state_no_monarch = state.clone();
    state_no_monarch.as_object_mut().unwrap().remove("monarch");
    assert_eq!(hash_with_null_monarch, canonical_hash(&state_no_monarch));

    let verified = owner.read_verified_checkpoint().unwrap();
    let mut draft = verified.draft();
    // Owned fields cannot be overwritten or removed via draft.
    for owned in ["game_id", "events", "capabilities", "action_opportunities"] {
        assert_eq!(draft.set(owned, &json!(1)).unwrap_err().kind(), io::ErrorKind::InvalidData);
        assert_eq!(draft.remove(owned).unwrap_err().kind(), io::ErrorKind::InvalidData);
    }
    assert_eq!(draft.remove("revision").unwrap_err().kind(), io::ErrorKind::InvalidData);
    assert_eq!(
        draft.append_opportunity(&json!([1, 2])).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(
        draft.append_opportunity(&json!("not-an-object")).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );

    // Revision regression is rejected on encode.
    draft.set("revision", &3_u64).unwrap();
    assert_eq!(draft.encode().err().unwrap().kind(), io::ErrorKind::InvalidData);

    // Valid forward update with inline opportunity append and round-trip reopen.
    let mut valid_draft = verified.draft();
    valid_draft.set("revision", &5_u64).unwrap();
    let opp = json!({"decision": "d5", "seat": "A"});
    valid_draft.append_opportunity(&opp).unwrap();
    let encoded = valid_draft.encode().unwrap();

    let next_manifest = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": encoded.state_hash,
    }))
    .unwrap();
    owner
        .commit(RecordUpdate {
            previous_state_hash: verified.state_hash(),
            manifest: &next_manifest,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();

    drop(owner);
    let reopened = GameRecordDirectory::open(root.path(), game_id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(reopened.state_hash(), encoded.state_hash);
    assert_eq!(reopened.revision(), 5);
    for member in [
        "eliminated_players",
        "departed_life",
        "exile_links",
        "players",
        "cards",
    ] {
        let before_val: Value =
            serde_json::from_str(verified.state_member(member).unwrap().get()).unwrap();
        let after_val: Value =
            serde_json::from_str(reopened.state_member(member).unwrap().get()).unwrap();
        assert_eq!(after_val, before_val, "{member}");
    }
    let opps: Value =
        serde_json::from_str(reopened.state_member("action_opportunities").unwrap().get()).unwrap();
    assert_eq!(opps, json!([opp]));
}
