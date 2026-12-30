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

#[cfg(feature = "native-game")]
mod native_end_to_end {
    use super::{GameRecordDirectory, JournalUpdate, RecordUpdate, Value, canonical_hash, fs, io, json, sha256, write_state_record};
    use _np_rules_native::game::{
        Catalog, Game, Viewer,
        state::{DeckSetup, GameConfig, ObjectRef, PlayerSetup, SeatId, Snapshot, StateError, Zone},
        wire::{Action, Command, Selection},
    };
    use null_priority_game_api::native_record::admit_verified_full_record;
    use std::path::Path;
    use std::sync::Arc;

    const OID_ELMAR: &str = "11111111-1111-4111-8111-111111111101";
    const OID_FOREST: &str = "22222222-2222-4222-8222-222222222202";
    const OID_GREYMOND: &str = "33333333-3333-4333-8333-333333333301";
    const OID_PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
    const OID_ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
    const SCRYFALL_PIN_1: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1";
    const SCRYFALL_PIN_2: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2";

    fn write_state_record_with_manifest_format(
        root: &Path,
        game_id: &str,
        state: &Value,
        manifest_format: Option<Value>,
    ) -> (GameRecordDirectory, String) {
        let directory = root.join(game_id);
        fs::create_dir_all(&directory).unwrap();
        let hash = canonical_hash(state);
        let mut manifest = json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": hash,
        });
        if let Some(format) = manifest_format {
            manifest["format"] = format;
        }
        fs::write(
            directory.join("manifest.json"),
            serde_json::to_vec(&manifest).unwrap(),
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

    fn valid_printing_json(scryfall_id: &str, face_name: &str) -> Value {
        json!({
            "scryfall_id": scryfall_id,
            "set_code": "slx",
            "collector_number": "1",
            "language": "en",
            "finish": "nonfoil",
            "provider_id": "scryfall:1",
            "faces": [face_name],
            "marks": {
                "rarity": "M",
                "promotion": "universes_within",
                "version": "1",
                "credit": "Illus. Artist Name",
                "legal": "TM & © Wizards of the Coast"
            }
        })
    }

    fn full_commander_state(game_id: &str) -> Value {
        let neutral_yield_policy = json!({
            "mode": "none",
            "created_revision": 0,
            "created_event_sequence": 0,
            "created_stack_change_epoch": 0,
            "created_public_change_epoch": 0,
            "created_draw_epoch": 0,
            "created_action_change_epoch": 0,
            "created_turn_sequence": 0,
            "created_priority_epoch": 0,
            "created_active_player": null,
            "created_phase": null,
            "created_step": null,
            "created_land_plays_remaining": null,
            "action_signature": null,
            "stack_signature": null,
            "expires_turn_sequence": null,
            "expires_on_stack_change": true,
            "expires_on_hand_change": true,
            "expires_on_battlefield_change": true,
            "stop_phase": null,
            "stop_step": null,
            "note": "",
        });
        json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
            "state_version": 3,
            "registered_identity_version": 1,
            "turn_order": ["p1", "p2"],
            "active_player": "p1",
            "turn_sequence": 1,
            "phase": "precombat_main",
            "step": "main",
            "phase_index": 1,
            "ref_counters": {"C": 4},
            "config": {
                "format_name": "commander",
                "review_profile": "commander_review",
                "profile": "commander_duel",
                "max_players": 2,
                "strict_mana": true,
                "strict_timing": true,
                "priority_optimization": "auto",
                "auto_resolve_registered_semantics": true,
                "semantic_policy": "trusted_only",
                "auto_pass_empty_priority": true,
                "manual_active_main_phase": true,
                "auto_untap": true,
                "auto_draw": true,
                "realistic_mulligan_guard": true,
                "opening_hand_size": 7,
                "free_mulligans": 0,
            },
            "deck_names": {
                "p1": "Elmar Humans",
                "p2": "Greymond Soldiers",
            },
            "commander_oracle_ids": {
                "p1": [OID_ELMAR],
                "p2": [OID_GREYMOND],
            },
            "players": {
                "p1": {
                    "seat": "p1",
                    "name": "Alice",
                    "in_game": true,
                    "life": 40,
                    "mulligans_taken": 0,
                    "mulligan_penalty": 0,
                    "mulligan_status": "kept",
                    "kept_hand": true,
                    "yield_policy": neutral_yield_policy.clone(),
                    "zones": {"command": ["c1"], "library": ["c2"]},
                },
                "p2": {
                    "seat": "p2",
                    "name": "Bob",
                    "in_game": true,
                    "life": 40,
                    "mulligans_taken": 0,
                    "mulligan_penalty": 0,
                    "mulligan_status": "kept",
                    "kept_hand": true,
                    "yield_policy": neutral_yield_policy,
                    "zones": {"command": ["c3"], "library": ["c4"]},
                },
            },
            "cards": {
                "c1": {
                    "object_id": "c1",
                    "ref": "C1",
                    "owner": "p1",
                    "controller": "p1",
                    "oracle_id": OID_ELMAR,
                    "printed_name": "Elmar, Ulvenwald Informant",
                    "is_commander": true,
                    "is_token": false,
                    "zone": "command",
                    "zone_change_counter": 0,
                    "tapped": false,
                    "commander_designation_id": "cmd:p1:c1",
                    "initial_identity": {"oracle_id": OID_ELMAR, "printed": ["G", "R"]},
                    "printing": valid_printing_json(SCRYFALL_PIN_1, "Elmar, Ulvenwald Informant"),
                },
                "c2": {
                    "object_id": "c2",
                    "ref": "C2",
                    "owner": "p1",
                    "controller": "p1",
                    "oracle_id": OID_FOREST,
                    "printed_name": "Forest",
                    "is_commander": false,
                    "is_token": false,
                    "zone": "library",
                    "zone_change_counter": 0,
                    "tapped": false,
                },
                "c3": {
                    "object_id": "c3",
                    "ref": "C3",
                    "owner": "p2",
                    "controller": "p2",
                    "oracle_id": OID_GREYMOND,
                    "printed_name": "Greymond, Avacyn's Stalwart",
                    "is_commander": true,
                    "is_token": false,
                    "zone": "command",
                    "zone_change_counter": 0,
                    "tapped": false,
                    "commander_designation_id": "cmd:p2:c3",
                    "initial_identity": {"oracle_id": OID_GREYMOND, "printed": ["W"]},
                    "printing": valid_printing_json(SCRYFALL_PIN_2, "Greymond, Avacyn's Stalwart"),
                },
                "c4": {
                    "object_id": "c4",
                    "ref": "C4",
                    "owner": "p2",
                    "controller": "p2",
                    "oracle_id": OID_PLAINS,
                    "printed_name": "Plains",
                    "is_commander": false,
                    "is_token": false,
                    "zone": "library",
                    "zone_change_counter": 0,
                    "tapped": false,
                },
            },
        })
    }

    fn synthetic_commander_catalog() -> Arc<Catalog> {
        let pin = "0".repeat(64);
        let commander = json!({
            "id": OID_ISAMARU,
            "name": "Isamaru, Hound of Konda",
            "card_types": ["creature"],
            "legendary": true,
            "basic": false,
            "token": false,
            "subtypes": ["Dog"],
            "power": 2,
            "toughness": 2,
            "keywords": [],
            "colors": ["white"],
            "color_identity": ["white"],
            "mana_cost": {"generic": 0, "colored": [1, 0, 0, 0, 0, 0]},
            "abilities": [{
                "id": format!("{OID_ISAMARU}:spell"),
                "kind": {"kind": "spell"},
                "targets": [],
                "instructions": [],
            }],
            "source": {
                "oracle_source_hash": pin,
                "rulings_source_hash": pin,
                "card_program_fingerprint": pin,
                "commander_legal": true,
            },
        });
        let plains = json!({
            "id": OID_PLAINS,
            "name": "Plains",
            "card_types": ["land"],
            "legendary": false,
            "basic": true,
            "token": false,
            "subtypes": ["Plains"],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": [],
            "color_identity": ["white"],
            "mana_cost": null,
            "abilities": [{
                "id": format!("{OID_PLAINS}:mana"),
                "kind": {
                    "kind": "activated",
                    "activation": {
                        "timing": "priority",
                        "cost": {
                            "mana": {"generic": 0, "colored": [0, 0, 0, 0, 0, 0]},
                            "tap_source": true,
                            "sacrifice_source": false,
                        },
                        "result": {
                            "kind": "mana",
                            "value": {
                                "kind": "fixed_bundle",
                                "value": [1, 0, 0, 0, 0, 0],
                            },
                        },
                    },
                },
                "targets": [],
                "instructions": [],
            }],
            "source": {
                "oracle_source_hash": pin,
                "rulings_source_hash": pin,
                "card_program_fingerprint": pin,
                "commander_legal": true,
            },
        });
        let card_programs_sha256 = sha256(
            &serde_json::to_vec(&json!({
                "profile": "commander_review",
                "programs": [[OID_ISAMARU, pin], [OID_PLAINS, pin]],
            }))
            .unwrap(),
        );
        let mut pack = json!({
            "schema_version": 3,
            "fingerprint": "",
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v0-test-fixture",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": pin,
                "oracle_source_sha256": pin,
                "rulings_source_sha256": pin,
                "capability_registry_fingerprint": pin,
                "capability_evidence_fingerprint": pin,
                "authoring_inputs_sha256": pin,
                "producer_extension_sha256": pin,
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256,
                },
            },
            "cards": [commander, plains],
            "decks": [],
            "token_definitions": [],
        });
        let mut payload = pack.clone();
        payload.as_object_mut().unwrap().remove("fingerprint");
        pack["fingerprint"] = json!(sha256(&serde_json::to_vec(&payload).unwrap()));
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
    ) -> Action {
        let owner = game.decision_owner().expect("pending decision owner");
        let decision = game
            .observe(Viewer::Seat(owner))
            .unwrap()
            .decision
            .expect("owner sees pending decision");
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .expect("expected legal offer");
        let action = offer.action.clone();
        game.submit(&Command {
            pilot: owner,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        })
        .unwrap();
        action
    }

    #[test]
    fn full_record_registration_commander_printing_roundtrips_and_rejects_bad_authority() {
        let root = tempfile::tempdir().unwrap();
        let game_id = "reg-e2e-001";
        let state = full_commander_state(game_id);
        let manifest_format = json!({
            "name": "commander",
            "review_profile": "commander_review",
            "profile": "commander_duel",
            "registered_identity_version": 1,
        });
        let (mut owner, _) = write_state_record_with_manifest_format(
            root.path(),
            game_id,
            &state,
            Some(manifest_format.clone()),
        );
        let admitted = admit_verified_full_record(&owner, 1).unwrap();
        assert_eq!(admitted.revision, 1);
        assert_eq!(admitted.turn_order, vec!["p1", "p2"]);
        assert_eq!(admitted.player_count, 2);

        // Save forward revision retaining registration, designation, printing, and initial_identity.
        let verified = owner.read_verified_checkpoint().unwrap();
        let mut draft = verified.draft();
        draft.set("revision", &2_u64).unwrap();
        draft.set("opportunity_sequence", &1_u64).unwrap();
        draft.append_opportunity(&json!({"decision": "d2", "seat": "p1"})).unwrap();
        let encoded = draft.encode().unwrap();
        let next_manifest = serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": encoded.state_hash,
            "format": manifest_format,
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

        // Cold reopen and continue admission at revision 2.
        let reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let continued = admit_verified_full_record(&reopened, 2).unwrap();
        assert_eq!(continued.revision, 2);
        assert_eq!(continued.state_hash, encoded.state_hash);
        let reopened_cp = reopened.read_verified_checkpoint().unwrap();
        let reopened_cards: Value =
            serde_json::from_str(reopened_cp.state_member("cards").unwrap().get()).unwrap();
        assert_eq!(reopened_cards["c1"]["commander_designation_id"], "cmd:p1:c1");
        assert_eq!(reopened_cards["c1"]["printing"]["scryfall_id"], SCRYFALL_PIN_1);
        assert_eq!(reopened_cards["c1"]["initial_identity"]["oracle_id"], OID_ELMAR);

        // Negative commander designation / printing authority cases fail closed.
        let mut missing_desig = state.clone();
        missing_desig["cards"]["c1"].as_object_mut().unwrap().remove("commander_designation_id");
        let mut wrong_owner_desig = state.clone();
        wrong_owner_desig["cards"]["c1"]["commander_designation_id"] = json!("cmd:p2:c1");
        let mut dup_desig = state.clone();
        dup_desig["cards"]["c3"]["commander_designation_id"] = json!("cmd:p1:c1");
        let mut missing_init_id = state.clone();
        missing_init_id["cards"]["c1"].as_object_mut().unwrap().remove("initial_identity");
        let mut mismatched_oracle = state.clone();
        mismatched_oracle["commander_oracle_ids"]["p1"] = json!([OID_FOREST]);
        let mut bad_printing = state.clone();
        bad_printing["cards"]["c1"]["printing"]["scryfall_id"] = json!("not-a-uuid");

        for (idx, (label, bad_state, fmt)) in [
            ("missing_designation", missing_desig, Some(manifest_format.clone())),
            ("wrong_owner_designation", wrong_owner_desig, Some(manifest_format.clone())),
            ("duplicate_designation", dup_desig, Some(manifest_format.clone())),
            ("missing_initial_identity", missing_init_id, Some(manifest_format.clone())),
            ("mismatched_commander_oracle_ids", mismatched_oracle, Some(manifest_format.clone())),
            ("malformed_printing_uuid", bad_printing, Some(manifest_format.clone())),
            (
                "manifest_registered_identity_mismatch",
                state.clone(),
                Some(json!({
                    "name": "commander",
                    "review_profile": "commander_review",
                    "profile": "commander_duel",
                    "registered_identity_version": 0,
                })),
            ),
        ]
        .into_iter()
        .enumerate()
        {
            let bad_id = format!("reg-bad-{idx:03}");
            let (bad_dir, _) = write_state_record_with_manifest_format(root.path(), &bad_id, &bad_state, fmt);
            assert_eq!(
                admit_verified_full_record(&bad_dir, 1).unwrap_err().kind(),
                io::ErrorKind::InvalidData,
                "{label}"
            );
        }
    }

    #[test]
    fn full_record_config_rewrite_and_marker_variants_enforce_presence_and_reject_invalid() {
        let root = tempfile::tempdir().unwrap();
        let base_state = full_commander_state("cfg-base-001");

        // All 6 config markers: absent OK, current OK, historical (where supported) OK,
        // explicit null InvalidData, unsupported integer Unsupported, malformed literal InvalidData.
        let mut case_idx = 0usize;
        for (marker, valid_versions, bad_versions) in [
            ("identical_trigger_order_version", &[1_u64, 2][..], &[0_u64, 3, 99][..]),
            ("connive_occurrence_type_version", &[1_u64][..], &[0_u64, 2, 99][..]),
            ("token_attack_history_version", &[1_u64][..], &[0_u64, 2, 99][..]),
            ("priority_special_actions_version", &[1_u64][..], &[0_u64, 2, 99][..]),
            ("mulligan_bottom_on_keep_version", &[1_u64][..], &[0_u64, 2, 99][..]),
            ("opening_draw_step_version", &[1_u64][..], &[0_u64, 2, 99][..]),
        ] {
            for &ver in valid_versions {
                let id = format!("cfg-ok-{case_idx:03}");
                case_idx += 1;
                let mut st = base_state.clone();
                st["game_id"] = json!(id);
                st["config"][marker] = json!(ver);
                let (dir, _) = write_state_record_with_manifest_format(root.path(), &id, &st, None);
                assert_eq!(admit_verified_full_record(&dir, 1).unwrap().revision, 1, "{marker}={ver}");
            }
            for (tag, val, expected_kind) in [
                ("null", json!(null), io::ErrorKind::InvalidData),
                ("string", json!("1"), io::ErrorKind::InvalidData),
                ("bool", json!(true), io::ErrorKind::InvalidData),
                ("float", json!(1.0), io::ErrorKind::InvalidData),
            ] {
                let id = format!("cfg-mal-{case_idx:03}");
                case_idx += 1;
                let mut st = base_state.clone();
                st["game_id"] = json!(id);
                st["config"][marker] = val;
                let (dir, _) = write_state_record_with_manifest_format(root.path(), &id, &st, None);
                assert_eq!(
                    admit_verified_full_record(&dir, 1).unwrap_err().kind(),
                    expected_kind,
                    "{marker} {tag}"
                );
            }
            for &bad_ver in bad_versions {
                let id = format!("cfg-uns-{case_idx:03}");
                case_idx += 1;
                let mut st = base_state.clone();
                st["game_id"] = json!(id);
                st["config"][marker] = json!(bad_ver);
                let (dir, _) = write_state_record_with_manifest_format(root.path(), &id, &st, None);
                assert_eq!(
                    admit_verified_full_record(&dir, 1).unwrap_err().kind(),
                    io::ErrorKind::Unsupported,
                    "{marker}={bad_ver}"
                );
            }
        }

        // Historical absent and explicit null for state.registered_identity_version
        // (without frozen initial_identity snapshots) are admitted verbatim.
        for (label, presence) in [("absent", None), ("null", Some(Value::Null))] {
            let id = format!("cfg-reg-{label}-001");
            let mut st = base_state.clone();
            st["game_id"] = json!(id);
            st["cards"]["c1"].as_object_mut().unwrap().remove("initial_identity");
            st["cards"]["c3"].as_object_mut().unwrap().remove("initial_identity");
            match presence {
                None => {
                    st.as_object_mut().unwrap().remove("registered_identity_version");
                }
                Some(v) => {
                    st["registered_identity_version"] = v;
                }
            }
            let (dir, _) = write_state_record_with_manifest_format(root.path(), &id, &st, None);
            assert_eq!(admit_verified_full_record(&dir, 1).unwrap().revision, 1, "reg {label}");
        }

        // Unsupported and malformed registered_identity_version values fail closed.
        for (tag, val, expected_kind) in [
            ("zero", json!(0), io::ErrorKind::Unsupported),
            ("future", json!(2), io::ErrorKind::Unsupported),
            ("string", json!("1"), io::ErrorKind::InvalidData),
            ("bool", json!(true), io::ErrorKind::InvalidData),
        ] {
            let id = format!("cfg-reg-bad-{tag}");
            let mut st = base_state.clone();
            st["game_id"] = json!(id);
            st["registered_identity_version"] = val;
            let (dir, _) = write_state_record_with_manifest_format(root.path(), &id, &st, None);
            assert_eq!(
                admit_verified_full_record(&dir, 1).unwrap_err().kind(),
                expected_kind,
                "reg {tag}"
            );
        }
    }

    #[test]
    fn live_game_create_moved_incarnation_commander_save_cold_reopen_and_continue() {
        let catalog = synthetic_commander_catalog();
        let game_id = "live-game-e2e-001";
        let mut game = Game::create(
            Arc::clone(&catalog),
            DeckSetup {
                game_id: game_id.into(),
                players: ["A", "B"]
                    .map(|label| PlayerSetup {
                        label: label.into(),
                        library: vec![OID_PLAINS.into(); 99],
                        commanders: vec![OID_ISAMARU.into()],
                    })
                    .to_vec(),
                seed: 547,
                first_player: SeatId(0),
                config: GameConfig::default(),
            },
        )
        .unwrap();

        // Opening Keep decisions for both seats, then pass to PrecombatMain where PlayLand is legal.
        for _ in 0..2 {
            submit_matching(&mut game, |action| matches!(action, Action::Keep));
        }
        for _ in 0..16 {
            let owner = game.decision_owner().unwrap();
            let has_play_land = game
                .observe(Viewer::Seat(owner))
                .unwrap()
                .decision
                .unwrap()
                .offers
                .iter()
                .any(|offer| matches!(offer.action, Action::PlayLand { .. }));
            if has_play_land {
                break;
            }
            submit_matching(&mut game, |action| matches!(action, Action::Pass));
        }

        // Play a Plains from hand (incarnation 1 after opening draw) -> battlefield (incarnation 2).
        let played = submit_matching(&mut game, |action| matches!(action, Action::PlayLand { .. }));
        let Action::PlayLand { source: hand_ref } = played else {
            panic!("expected PlayLand");
        };
        assert_eq!(hand_ref.incarnation, 1);
        assert_eq!(
            game.trusted_state().object(hand_ref).unwrap_err(),
            StateError::StaleObject(hand_ref)
        );
        let land_bf_ref = ObjectRef {
            id: hand_ref.id,
            incarnation: 2,
        };
        assert_eq!(
            game.trusted_state().object(land_bf_ref).unwrap().zone,
            Zone::Battlefield
        );

        // Save snapshot inside a GameRecordDirectory checkpoint and cold reopen.
        let root = tempfile::tempdir().unwrap();
        let snap1 = serde_json::to_value(game.snapshot()).unwrap();
        let rev1 = game.trusted_state().revision();
        let (owner, _) = write_state_record(
            root.path(),
            game_id,
            &json!({
                "game_id": game_id,
                "revision": rev1,
                "events": [],
                "capabilities": {},
                "native_snapshot": snap1,
            }),
        );
        drop(owner);
        drop(game);

        let mut reopened_dir = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let verified1 = reopened_dir.read_verified_checkpoint().unwrap();
        let raw_snap1: Value =
            serde_json::from_str(verified1.state_member("native_snapshot").unwrap().get()).unwrap();
        let decoded1: Snapshot = serde_json::from_value(raw_snap1.clone()).unwrap();

        // Wrong catalog fingerprint and unsupported snapshot version fail closed on restore.
        let mut bad_fp = raw_snap1.clone();
        bad_fp["catalog_fingerprint"] = json!("f".repeat(64));
        assert!(
            Game::restore(
                Arc::clone(&catalog),
                serde_json::from_value::<Snapshot>(bad_fp).unwrap()
            )
            .is_err()
        );
        let mut bad_ver = raw_snap1;
        bad_ver["version"] = json!(99);
        assert!(
            Game::restore(
                Arc::clone(&catalog),
                serde_json::from_value::<Snapshot>(bad_ver).unwrap()
            )
            .is_err()
        );

        let mut resumed = Game::restore(Arc::clone(&catalog), decoded1).unwrap();
        assert_eq!(
            resumed.trusted_state().object(hand_ref).unwrap_err(),
            StateError::StaleObject(hand_ref)
        );
        assert_eq!(
            resumed.trusted_state().object(land_bf_ref).unwrap().zone,
            Zone::Battlefield
        );

        // Continue: tap the moved Plains for W, then cast the commander from the command zone.
        submit_matching(&mut resumed, |action| {
            matches!(action, Action::Activate { source, .. } if *source == land_bf_ref)
        });
        let cast_action = submit_matching(&mut resumed, |action| matches!(action, Action::Cast { .. }));
        let Action::Cast {
            source: cmd_zone_ref,
            ..
        } = cast_action
        else {
            panic!("expected commander Cast");
        };
        assert_eq!(cmd_zone_ref.incarnation, 0);
        assert_eq!(
            resumed.trusted_state().object(cmd_zone_ref).unwrap_err(),
            StateError::StaleObject(cmd_zone_ref)
        );
        let cmd_stack_ref = ObjectRef {
            id: cmd_zone_ref.id,
            incarnation: 1,
        };
        let cmd_stack = resumed.trusted_state().object(cmd_stack_ref).unwrap();
        assert_eq!(cmd_stack.zone, Zone::Stack);
        let designation = cmd_stack.commander.expect("commander designation preserved");

        // Commit second save after moving commander onto the stack, then cold reopen and resolve.
        let rev2 = resumed.trusted_state().revision();
        assert!(rev2 > rev1);
        let mut draft = verified1.draft();
        draft.set("revision", &rev2).unwrap();
        draft
            .set("native_snapshot", &serde_json::to_value(resumed.snapshot()).unwrap())
            .unwrap();
        let encoded2 = draft.encode().unwrap();
        let manifest2 = serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": encoded2.state_hash,
        }))
        .unwrap();
        reopened_dir
            .commit(RecordUpdate {
                previous_state_hash: verified1.state_hash(),
                manifest: &manifest2,
                checkpoint: &encoded2.bytes,
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap();
        drop(reopened_dir);
        drop(resumed);

        let final_dir = GameRecordDirectory::open(root.path(), game_id).unwrap();
        let verified2 = final_dir.read_verified_checkpoint().unwrap();
        let decoded2: Snapshot =
            serde_json::from_str(verified2.state_member("native_snapshot").unwrap().get()).unwrap();
        let mut final_game = Game::restore(catalog, decoded2).unwrap();
        assert_eq!(
            final_game.trusted_state().object(cmd_stack_ref).unwrap().zone,
            Zone::Stack
        );
        assert_eq!(
            final_game.trusted_state().object(cmd_stack_ref).unwrap().commander,
            Some(designation)
        );
        for _ in 0..2 {
            submit_matching(&mut final_game, |action| matches!(action, Action::Pass));
        }
        let cmd_bf_ref = ObjectRef {
            id: cmd_zone_ref.id,
            incarnation: 2,
        };
        let cmd_bf = final_game.trusted_state().object(cmd_bf_ref).unwrap();
        assert_eq!(cmd_bf.zone, Zone::Battlefield);
        assert_eq!(cmd_bf.commander, Some(designation));
        assert_eq!(
            final_game.trusted_state().object(cmd_stack_ref).unwrap_err(),
            StateError::StaleObject(cmd_stack_ref)
        );
    }
}
