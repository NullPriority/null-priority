#![cfg(feature = "native-game")]

use std::{fs, io, path::PathBuf, sync::Arc};

use _quorune_rules_native::game::Catalog;
use null_priority_game_api::{
    GameRecordDirectory, JournalUpdate, RecordUpdate, native_record::submit_priority_pass,
};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct Fixture {
    id: String,
    before: PathBuf,
    stock_after: PathBuf,
}

fn load_fixture() -> (Fixture, Arc<Catalog>) {
    let reference = std::env::var_os("NP_NATIVE_LEGACY_RECORD_FIXTURE")
        .expect("M2 exact v3 fixture receipt must be set");
    let pack =
        std::env::var_os("NP_NATIVE_CERT_PACK").expect("real admitted native v1 pack must be set");
    let row = serde_json::from_slice(&fs::read(reference).unwrap()).unwrap();
    let catalog = Arc::new(Catalog::from_json(&fs::read(pack).unwrap()).unwrap());
    (row, catalog)
}

#[test]
#[ignore = "requires verified original Game Record and its real native Catalog"]
fn explicit_stock_profile_requires_the_verified_anchor_after_actual_priority_handoff() {
    use _quorune_rules_native::game::{
        Game, Viewer,
        rules_profile::RulesEdition,
        state::{SeatId, Snapshot},
        wire::{Action, Command, Selection},
    };
    use null_priority_game_api::native_record::{
        open_verified_stock_priority, restore_verified_stock_priority_snapshot,
    };

    let (fixture, catalog) = load_fixture();
    let directory =
        GameRecordDirectory::open(fixture.before.parent().unwrap(), &fixture.id).unwrap();
    let verified = directory.read_verified_checkpoint().unwrap();
    let revision = verified.revision();
    let stock_bytes = fs::read(fixture.before.join("checkpoint.json")).unwrap();
    let foreign = open_verified_stock_priority(&directory, catalog.clone(), "B", revision)
        .err()
        .unwrap();
    assert_eq!(foreign.kind(), io::ErrorKind::PermissionDenied);
    assert_eq!(
        fs::read(fixture.before.join("checkpoint.json")).unwrap(),
        stock_bytes
    );

    let mut game =
        open_verified_stock_priority(&directory, catalog.clone(), "A", revision).unwrap();
    assert_eq!(
        game.trusted_state().rules_profile().edition(),
        RulesEdition::VerifiedStockV3
    );
    assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());
    let decision = game
        .observe(Viewer::Seat(SeatId(0)))
        .unwrap()
        .decision
        .unwrap();
    let pass = decision
        .offers
        .iter()
        .find(|offer| offer.action == Action::Pass)
        .unwrap();
    game.submit(&Command {
        pilot: SeatId(0),
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: pass.id,
        selection: Selection::default(),
    })
    .unwrap();
    assert_eq!(game.decision_owner(), Some(SeatId(1)));

    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let decoded = || serde_json::from_slice::<Snapshot>(&saved).unwrap();
    assert!(Game::restore(catalog.clone(), decoded()).is_err());
    let reopened =
        restore_verified_stock_priority_snapshot(&directory, catalog, "A", revision, decoded())
            .unwrap();
    assert_eq!(reopened.decision_owner(), Some(SeatId(1)));
    assert_eq!(serde_json::to_vec(&reopened.snapshot()).unwrap(), saved);
    assert_eq!(
        fs::read(fixture.before.join("checkpoint.json")).unwrap(),
        stock_bytes
    );
}

#[test]
#[ignore = "requires verified original Game Record and its real native Catalog"]
fn stock_priority_rejects_disagreement_on_state_modes_and_registration() {
    use null_priority_game_api::native_record::open_verified_stock_priority;

    let (fixture, catalog) = load_fixture();
    let temp = tempfile::tempdir().unwrap();
    let directory = copy_record(&fixture.before, temp.path(), &fixture.id);
    let copy = temp.path().join(&fixture.id);
    let checkpoint_path = copy.join("checkpoint.json");
    let checkpoint_bytes = fs::read(&checkpoint_path).unwrap();
    let revision = directory.read_verified_checkpoint().unwrap().revision();
    open_verified_stock_priority(&directory, catalog.clone(), "A", revision).unwrap();

    let manifest_path = copy.join("manifest.json");
    let original: Value = serde_json::from_slice(&fs::read(&manifest_path).unwrap()).unwrap();
    for (key, expected) in [
        ("control_history_version", 2),
        ("library_selection_knowledge_version", 1),
        ("permanent_entry_identity_version", 1),
        ("keyword_counter_timestamp_version", 2),
        ("registered_identity_version", 1),
    ] {
        assert_eq!(original["format"][key], expected);
        for replacement in [None, Some(Value::Null), Some(Value::from(0))] {
            let mut altered = original.clone();
            let format = altered["format"].as_object_mut().unwrap();
            match replacement {
                Some(value) => {
                    format.insert(key.into(), value);
                }
                None => {
                    format.remove(key);
                }
            }
            let manifest_bytes = serde_json::to_vec(&altered).unwrap();
            fs::write(&manifest_path, &manifest_bytes).unwrap();
            let error = open_verified_stock_priority(&directory, catalog.clone(), "A", revision)
                .err()
                .expect("misbound stock state mode");
            assert_eq!(error.kind(), io::ErrorKind::InvalidData);
            assert!(error.to_string().contains(key), "{error}");
            assert_eq!(fs::read(&manifest_path).unwrap(), manifest_bytes);
            assert_eq!(fs::read(&checkpoint_path).unwrap(), checkpoint_bytes);
        }
    }
}

/// Keep a failure actionable without printing private zone contents.
fn first_difference(actual: &Value, reference: &Value, path: &str) -> Option<String> {
    if actual == reference {
        return None;
    }
    match (actual, reference) {
        (Value::Object(actual), Value::Object(reference)) => {
            for key in actual.keys().chain(reference.keys()) {
                let label = if key.len() <= 64
                    && (key.len() <= 24 || key.contains('_'))
                    && key
                        .bytes()
                        .all(|byte| byte.is_ascii_alphabetic() || byte == b'_')
                {
                    key.as_str()
                } else {
                    "<key>"
                };
                let nested = format!("{path}.{label}");
                match (actual.get(key), reference.get(key)) {
                    (Some(left), Some(right)) => {
                        if let Some(difference) = first_difference(left, right, &nested) {
                            return Some(difference);
                        }
                    }
                    _ => return Some(nested),
                }
            }
            Some(path.to_owned())
        }
        (Value::Array(actual), Value::Array(reference)) => {
            for (index, (left, right)) in actual.iter().zip(reference).enumerate() {
                let nested = format!("{path}[{index}]");
                if let Some(difference) = first_difference(left, right, &nested) {
                    return Some(difference);
                }
            }
            Some(format!("{path}.length"))
        }
        _ => Some(path.to_owned()),
    }
}

#[test]
#[ignore = "requires isolated stock Game Record receipt and the installed real M1 card pack"]
fn verified_game_record_v3_pass_matches_stock_checkpoint_and_rejects_foreign_actor() {
    let (fixture, catalog) = load_fixture();
    let root = tempfile::tempdir().unwrap();
    let copy = root.path().join(&fixture.id);
    fs::create_dir(&copy).unwrap();
    for entry in fs::read_dir(&fixture.before).unwrap() {
        let entry = entry.unwrap();
        if entry.file_type().unwrap().is_file() {
            fs::copy(entry.path(), copy.join(entry.file_name())).unwrap();
        }
    }
    let mut imported = GameRecordDirectory::open(root.path(), &fixture.id).unwrap();
    let before = imported.read_verified_checkpoint().unwrap();
    let revision = before.revision();
    let saved = fs::read(copy.join("checkpoint.json")).unwrap();
    let failed =
        submit_priority_pass(&mut imported, Arc::clone(&catalog), "B", revision).unwrap_err();
    assert_eq!(failed.kind(), io::ErrorKind::PermissionDenied);
    assert_eq!(fs::read(copy.join("checkpoint.json")).unwrap(), saved);
    let handoff = submit_priority_pass(&mut imported, Arc::clone(&catalog), "A", revision).unwrap();
    assert_eq!(handoff.revision, revision + 1);
    assert_eq!(handoff.next_priority, "B");
    assert_eq!(handoff.before_hash, before.state_hash());
    let verified_after = imported.read_verified_checkpoint().unwrap();
    assert_eq!(verified_after.state_hash(), handoff.after_hash);
    let expected = GameRecordDirectory::open(fixture.stock_after.parent().unwrap(), &fixture.id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    for member in expected.state_member_names() {
        let actual = verified_after.state_member(member).unwrap();
        let reference = expected.state_member(member).unwrap();
        let actual: Value = serde_json::from_str(actual.get()).unwrap();
        let reference: Value = serde_json::from_str(reference.get()).unwrap();
        if let Some(path) = first_difference(&actual, &reference, member) {
            panic!("first differing legacy state path: {path}");
        }
    }
    assert_eq!(verified_after.state_hash(), expected.state_hash());

    // Bearer-derived audit identity is expected to differ when restoring or
    // taking the native path. All deterministic replay fields must match.
    let read_command = |directory: &std::path::Path| {
        let bytes = fs::read_to_string(directory.join("commands.jsonl")).unwrap();
        let mut row: Value = serde_json::from_str(bytes.lines().last().unwrap()).unwrap();
        row.as_object_mut().unwrap().remove("capability_id");
        row
    };
    if let Some(path) = first_difference(
        &read_command(&copy),
        &read_command(&fixture.stock_after),
        "command",
    ) {
        panic!("first differing deterministic command path: {path}");
    }

    // Correct canonical hashes alone cannot authorize unrecognized state.
    let mut draft = verified_after.draft();
    draft
        .set(
            "unconverted_gameplay_carrier",
            &serde_json::json!({"owner":"B"}),
        )
        .unwrap();
    let encoded = draft.encode().unwrap();
    let mut manifest: Value =
        serde_json::from_slice(&fs::read(copy.join("manifest.json")).unwrap()).unwrap();
    manifest["final_state_hash"] = serde_json::json!(encoded.state_hash);
    imported
        .commit(RecordUpdate {
            previous_state_hash: verified_after.state_hash(),
            manifest: &serde_json::to_vec(&manifest).unwrap(),
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();
    let rejected_bytes = fs::read(copy.join("checkpoint.json")).unwrap();
    let unknown = submit_priority_pass(&mut imported, catalog, "B", revision + 1).unwrap_err();
    assert_eq!(unknown.kind(), io::ErrorKind::Unsupported);
    assert!(unknown.to_string().contains("unconverted_gameplay_carrier"));
    assert_eq!(
        fs::read(copy.join("checkpoint.json")).unwrap(),
        rejected_bytes
    );
}

#[derive(Deserialize)]
struct CastFrame {
    directory: PathBuf,
}

#[derive(Deserialize)]
struct CastResponseFixture {
    id: String,
    frames: std::collections::BTreeMap<String, CastFrame>,
}

fn copy_record(source: &std::path::Path, into: &std::path::Path, id: &str) -> GameRecordDirectory {
    let directory = into.join(id);
    fs::create_dir(&directory).unwrap();
    for entry in fs::read_dir(source).unwrap() {
        let entry = entry.unwrap();
        if entry.file_type().unwrap().is_file() {
            fs::copy(entry.path(), directory.join(entry.file_name())).unwrap();
        }
    }
    GameRecordDirectory::open(into, id).unwrap()
}

fn compare(
    actual: &GameRecordDirectory,
    actual_path: &std::path::Path,
    expected_path: &std::path::Path,
    id: &str,
) {
    let actual = actual.read_verified_checkpoint().unwrap();
    let frame = expected_path
        .parent()
        .and_then(std::path::Path::file_name)
        .and_then(|name| name.to_str())
        .unwrap_or("fixture");
    let expected = GameRecordDirectory::open(expected_path.parent().unwrap(), id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    for member in expected.state_member_names() {
        let left: Value = serde_json::from_str(actual.state_member(member).unwrap().get()).unwrap();
        let right: Value =
            serde_json::from_str(expected.state_member(member).unwrap().get()).unwrap();
        if let Some(path) = first_difference(&left, &right, member) {
            panic!("first differing v3 checkpoint at {frame}: {path}");
        }
    }
    assert_eq!(actual.state_hash(), expected.state_hash());
    for file in ["commands.jsonl", "events.jsonl", "opportunities.jsonl"] {
        let read = |path: &std::path::Path| {
            fs::read_to_string(path.join(file))
                .unwrap()
                .lines()
                .map(|line| {
                    let mut row: Value = serde_json::from_str(line).unwrap();
                    if file == "commands.jsonl" {
                        row.as_object_mut().unwrap().remove("capability_id");
                    }
                    row
                })
                .collect::<Vec<_>>()
        };
        if let Some(path) = first_difference(
            &Value::Array(read(actual_path)),
            &Value::Array(read(expected_path)),
            file,
        ) {
            panic!("first differing v3 journal at {frame}: {path}");
        }
    }
}

#[test]
#[ignore = "requires isolated stock cast-response Game Record v3 fixture"]
fn historical_cast_and_response_restore_nonempty_stack_and_match_stock() {
    use null_priority_game_api::native_record::{NativeRecordAction, submit_ordinary};

    let receipt = std::env::var_os("NP_NATIVE_LEGACY_STACK_FIXTURE")
        .expect("stock cast-response fixture receipt");
    let fixture: CastResponseFixture = serde_json::from_slice(&fs::read(receipt).unwrap()).unwrap();
    let pack = std::env::var_os("NP_NATIVE_GAME_PACK_V3")
        .expect("review V3 pack with witnessed reversible mana");
    let catalog = Arc::new(Catalog::from_json(&fs::read(pack).unwrap()).unwrap());
    let root = tempfile::tempdir().unwrap();
    let mut imported = copy_record(
        &fixture.frames["a-land"].directory,
        root.path(),
        &fixture.id,
    );
    let mut revision = imported.read_verified_checkpoint().unwrap().revision();
    let actual_dir = root.path().join(&fixture.id);
    revision = submit_ordinary(
        &mut imported,
        Arc::clone(&catalog),
        "A",
        revision,
        NativeRecordAction::ActivateMana { source: "A48" },
    )
    .unwrap()
    .revision;
    compare(
        &imported,
        &actual_dir,
        &fixture.frames["a-mana"].directory,
        &fixture.id,
    );
    let before = fs::read(actual_dir.join("checkpoint.json")).unwrap();

    let invalid = submit_ordinary(
        &mut imported,
        Arc::clone(&catalog),
        "A",
        revision,
        NativeRecordAction::CastPlayer {
            source: "A93",
            target: "absent",
        },
    )
    .unwrap_err();
    assert_eq!(invalid.kind(), io::ErrorKind::InvalidData);
    assert_eq!(
        fs::read(actual_dir.join("checkpoint.json")).unwrap(),
        before
    );

    revision = submit_ordinary(
        &mut imported,
        Arc::clone(&catalog),
        "A",
        revision,
        NativeRecordAction::CastPlayer {
            source: "A93",
            target: "B",
        },
    )
    .unwrap()
    .revision;
    compare(
        &imported,
        &actual_dir,
        &fixture.frames["a-cast"].directory,
        &fixture.id,
    );
    submit_priority_pass(&mut imported, Arc::clone(&catalog), "A", revision).unwrap();
    compare(
        &imported,
        &actual_dir,
        &fixture.frames["offer-b"].directory,
        &fixture.id,
    );

    revision = imported.read_verified_checkpoint().unwrap().revision();
    revision = submit_ordinary(
        &mut imported,
        Arc::clone(&catalog),
        "B",
        revision,
        NativeRecordAction::ActivateMana { source: "B23" },
    )
    .unwrap()
    .revision;
    compare(
        &imported,
        &actual_dir,
        &fixture.frames["b-mana"].directory,
        &fixture.id,
    );
    submit_ordinary(
        &mut imported,
        Arc::clone(&catalog),
        "B",
        revision,
        NativeRecordAction::CastPlayer {
            source: "B93",
            target: "A",
        },
    )
    .unwrap();
    compare(
        &imported,
        &actual_dir,
        &fixture.frames["b-cast"].directory,
        &fixture.id,
    );

    // Reimport the verified stock response boundary with one actual live
    // spell on the stack and the responding pilot's paid mana already held.
    let response_root = tempfile::tempdir().unwrap();
    let mut response = copy_record(
        &fixture.frames["b-mana"].directory,
        response_root.path(),
        &fixture.id,
    );
    let revision = response.read_verified_checkpoint().unwrap().revision();
    submit_ordinary(
        &mut response,
        catalog,
        "B",
        revision,
        NativeRecordAction::CastPlayer {
            source: "B93",
            target: "A",
        },
    )
    .unwrap();
    compare(
        &response,
        &response_root.path().join(&fixture.id),
        &fixture.frames["b-cast"].directory,
        &fixture.id,
    );
}

#[test]
#[ignore = "requires isolated stock cast-resolution Game Record v3 fixture"]
fn historical_closing_passes_resolve_both_spells_and_enter_combat() {
    use null_priority_game_api::native_record::{NativeRecordAction, submit_ordinary};
    let reference = std::env::var_os("NP_NATIVE_LEGACY_RESOLUTION_FIXTURE")
        .expect("stock cast-resolution fixture receipt");
    let fixture: CastResponseFixture =
        serde_json::from_slice(&fs::read(reference).unwrap()).unwrap();
    let pack = std::env::var_os("NP_NATIVE_GAME_PACK_V3").expect("proved native V3 pack");
    let catalog = Arc::new(Catalog::from_json(&fs::read(pack).unwrap()).unwrap());
    let root = tempfile::tempdir().unwrap();
    let mut directory = copy_record(
        &fixture.frames["b-cast"].directory,
        root.path(),
        &fixture.id,
    );
    let path = root.path().join(&fixture.id);
    let mut revision = directory.read_verified_checkpoint().unwrap().revision();
    let unchanged = fs::read(path.join("checkpoint.json")).unwrap();
    let invalid =
        submit_priority_pass(&mut directory, Arc::clone(&catalog), "A", revision).unwrap_err();
    assert_eq!(invalid.kind(), io::ErrorKind::PermissionDenied);
    assert_eq!(fs::read(path.join("checkpoint.json")).unwrap(), unchanged);
    let stale =
        submit_priority_pass(&mut directory, Arc::clone(&catalog), "B", revision - 1).unwrap_err();
    assert_eq!(stale.kind(), io::ErrorKind::InvalidData);
    assert_eq!(fs::read(path.join("checkpoint.json")).unwrap(), unchanged);
    for (actor, label) in [
        ("B", "pass-b-after-response"),
        ("A", "resolve-top-bolt"),
        ("A", "pass-first-after-top"),
        ("B", "resolve-lower-bolt"),
        ("A", "pass-first-empty"),
        ("B", "advance-empty"),
    ] {
        revision = submit_priority_pass(&mut directory, Arc::clone(&catalog), actor, revision)
            .unwrap_or_else(|error| panic!("native {label}: {error}"))
            .revision;
        compare(
            &directory,
            &path,
            &fixture.frames[label].directory,
            &fixture.id,
        );
    }
    let terminal = submit_ordinary(
        &mut directory,
        Arc::clone(&catalog),
        "A",
        revision,
        NativeRecordAction::Concede,
    )
    .unwrap_or_else(|error| panic!("native terminal_concession: {error}"));
    assert_eq!(terminal.winner.as_deref(), Some("B"));
    assert!(terminal.next_priority.is_empty());
    compare(
        &directory,
        &path,
        &fixture.frames["terminal-concession"].directory,
        &fixture.id,
    );
    let final_bytes = fs::read(path.join("checkpoint.json")).unwrap();
    let denied = submit_priority_pass(&mut directory, Arc::clone(&catalog), "B", terminal.revision)
        .unwrap_err();
    assert_eq!(denied.kind(), io::ErrorKind::Unsupported);
    assert_eq!(fs::read(path.join("checkpoint.json")).unwrap(), final_bytes);

    // Start independently from the original verified stock nonempty stack at
    // the closing holder, rather than relying on the first Rust export.
    let stock_root = tempfile::tempdir().unwrap();
    let mut stock = copy_record(
        &fixture.frames["pass-b-after-response"].directory,
        stock_root.path(),
        &fixture.id,
    );
    let stock_revision = stock.read_verified_checkpoint().unwrap().revision();
    submit_priority_pass(&mut stock, catalog, "A", stock_revision).unwrap();
    compare(
        &stock,
        &stock_root.path().join(&fixture.id),
        &fixture.frames["resolve-top-bolt"].directory,
        &fixture.id,
    );
}

#[test]
#[ignore = "requires genuine pinned stock held Scry and its native interaction Catalog"]
fn verified_stock_scry_forks_to_a_fresh_native_only_private_continuation() {
    use _quorune_rules_native::game::{
        Game,
        state::{SeatId, Snapshot, Zone},
        wire::{ChoiceInput, ChoiceValue, Command, Selection, Target, Viewer},
    };
    use null_priority_game_api::native_record::{LegacyScryForkRequest, fork_verified_scry};

    let witness = std::env::var_os("NP_NATIVE_LEGACY_SCRY_FORK_FIXTURE")
        .expect("sealed stock held Scry fixture");
    let fixture: CastResponseFixture = serde_json::from_slice(&fs::read(witness).unwrap()).unwrap();
    let pack = std::env::var_os("NP_NATIVE_SCRY_FORK_PACK")
        .expect("pinned source-qualified interaction Catalog");
    let catalog = Arc::new(Catalog::from_json(&fs::read(pack).unwrap()).unwrap());
    let open = |label: &str| {
        GameRecordDirectory::open(
            fixture.frames[label].directory.parent().unwrap(),
            &fixture.id,
        )
        .unwrap()
    };
    let ready = open("ready");
    let held = open("held");
    let read_frame =
        |label: &str, name| fs::read(fixture.frames[label].directory.join(name)).unwrap();
    let held_bytes = read_frame("held", "checkpoint.json");
    let held_commands = read_frame("held", "commands.jsonl");
    let before = ready.read_verified_checkpoint().unwrap();
    let suspended = held.read_verified_checkpoint().unwrap();
    let request = || LegacyScryForkRequest {
        ready_hash: before.state_hash(),
        held_hash: suspended.state_hash(),
        native_game_id: "verified-native-scry-branch",
        native_seed: 711,
        timeline_generation: 1,
    };
    let invalid = LegacyScryForkRequest {
        held_hash: before.state_hash(),
        ..request()
    };
    assert!(fork_verified_scry(&ready, &held, Arc::clone(&catalog), invalid).is_err());
    let fork = fork_verified_scry(&ready, &held, Arc::clone(&catalog), request()).unwrap();
    assert_eq!(fork.receipt.ancestor_game_id, fixture.id);
    assert_eq!(fork.receipt.ancestor_held_revision, suspended.revision());
    assert_eq!(fork.receipt.actor, SeatId(0));
    assert_eq!(
        fork.snapshot.state().game_id(),
        "verified-native-scry-branch"
    );
    assert_eq!(
        fork.snapshot.timeline_anchor().decision_owner,
        Some(SeatId(0))
    );
    let held_state = fork.snapshot.state();
    assert_eq!(held_state.cards().count(), 200);
    assert!(held_state.timestamp() < held_state.cards().count() as u64);
    let saved = serde_json::to_vec(&fork.snapshot).unwrap();
    let snapshot: Snapshot = serde_json::from_slice(&saved).unwrap();
    let mut resumed = Game::restore(Arc::clone(&catalog), snapshot).unwrap();
    assert!(
        resumed
            .observe(Viewer::Spectator)
            .unwrap()
            .library_advice()
            .is_none()
    );
    assert!(
        resumed
            .observe(Viewer::Seat(SeatId(1)))
            .unwrap()
            .library_advice()
            .is_none()
    );
    let private = resumed.observe(Viewer::Seat(SeatId(0))).unwrap();
    let decision = private.decision.as_ref().unwrap();
    let advice = private.library_advice().unwrap();
    let [inspected] = advice.options.as_slice() else {
        panic!("the exact held Scry has one option")
    };
    let ChoiceValue::Target {
        target: Target::Object { object },
    } = inspected.issued
    else {
        panic!("issued private object")
    };
    let reply = Command {
        pilot: SeatId(0),
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: advice.offer,
        selection: Selection {
            choices: vec![ChoiceInput {
                slot: "scry_bottom".into(),
                values: vec![inspected.issued.clone()],
            }],
        },
    };
    let foreign = Command {
        pilot: SeatId(1),
        ..reply.clone()
    };
    assert!(resumed.submit(&foreign).is_err());
    assert_eq!(serde_json::to_vec(&resumed.snapshot()).unwrap(), saved);
    resumed.submit(&reply).unwrap();
    assert_eq!(
        resumed
            .trusted_state()
            .objects_in(SeatId(0), Zone::Library)
            .first(),
        Some(&object.id)
    );
    let stock_after = open("after").read_verified_checkpoint().unwrap();
    assert_eq!(resumed.trusted_state().revision(), stock_after.revision());
    let stock_players: Value =
        serde_json::from_str(stock_after.state_member("players").unwrap().get()).unwrap();
    let state = resumed.trusted_state();
    for (zone, label) in [
        (Zone::Library, "library"),
        (Zone::Hand, "hand"),
        (Zone::Graveyard, "graveyard"),
    ] {
        let successors: Vec<_> = state
            .objects_in(SeatId(0), zone)
            .iter()
            .map(|id| {
                state
                    .card(*id)
                    .unwrap()
                    .legacy_identity()
                    .unwrap()
                    .object_id
                    .as_str()
            })
            .collect();
        assert_eq!(
            serde_json::json!(successors),
            stock_players["A"]["zones"][label]
        );
    }
    assert!(
        resumed
            .observe(Viewer::Seat(SeatId(0)))
            .unwrap()
            .stack
            .is_empty()
    );
    let post_reply = serde_json::to_vec(&resumed.snapshot()).unwrap();
    let reopened = Game::restore(catalog, serde_json::from_slice(&post_reply).unwrap()).unwrap();
    assert_eq!(
        serde_json::to_vec(&reopened.snapshot()).unwrap(),
        post_reply
    );
    assert_eq!(read_frame("held", "checkpoint.json"), held_bytes);
    assert_eq!(read_frame("held", "commands.jsonl"), held_commands);
}

#[test]
#[ignore = "requires verified original Game Record and its real native Catalog"]
fn stock_priority_rejects_unbound_commander_and_printing_after_checkpoint_verification() {
    use null_priority_game_api::native_record::open_verified_stock_priority;
    use serde_json::json;

    let (fixture, catalog) = load_fixture();
    for (key, replacement, kind) in [
        ("initial_identity", None, io::ErrorKind::InvalidData),
        (
            "commander_designation_id",
            Some(json!("commander:B:1")),
            io::ErrorKind::InvalidData,
        ),
        (
            "printing",
            Some(json!({"set_code": "lea", "collector_number": "1"})),
            io::ErrorKind::Unsupported,
        ),
    ] {
        let temp = tempfile::tempdir().unwrap();
        let mut directory = copy_record(&fixture.before, temp.path(), &fixture.id);
        let copy = temp.path().join(&fixture.id);
        let verified = directory.read_verified_checkpoint().unwrap();
        let mut cards: Value =
            serde_json::from_str(verified.state_member("cards").unwrap().get()).unwrap();
        let (_, commander) = cards
            .as_object_mut()
            .unwrap()
            .iter_mut()
            .find(|(_, card)| card["owner"] == "A" && card["is_commander"] == true)
            .unwrap();
        let row = commander.as_object_mut().unwrap();
        match replacement {
            Some(value) => {
                row.insert(key.into(), value);
            }
            None => {
                assert!(row.remove(key).is_some());
            }
        }
        let mut draft = verified.draft();
        draft.set("cards", &cards).unwrap();
        let encoded = draft.encode().unwrap();
        let manifest_path = copy.join("manifest.json");
        let mut manifest: Value =
            serde_json::from_slice(&fs::read(&manifest_path).unwrap()).unwrap();
        manifest["final_state_hash"] = json!(encoded.state_hash);
        let manifest_bytes = serde_json::to_vec(&manifest).unwrap();
        directory
            .commit(RecordUpdate {
                previous_state_hash: verified.state_hash(),
                manifest: &manifest_bytes,
                checkpoint: &encoded.bytes,
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap();
        assert_eq!(
            directory.read_verified_checkpoint().unwrap().state_hash(),
            encoded.state_hash,
        );
        let error =
            open_verified_stock_priority(&directory, catalog.clone(), "A", verified.revision())
                .err()
                .expect("unbound physical registration");
        assert_eq!(error.kind(), kind);
        assert!(error.to_string().contains(key), "{error}");
        assert_eq!(fs::read(&manifest_path).unwrap(), manifest_bytes);
        assert_eq!(
            fs::read(copy.join("checkpoint.json")).unwrap(),
            encoded.bytes,
        );
    }
}
