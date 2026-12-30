#![cfg(feature = "native-game")]
#![recursion_limit = "256"]

use std::{fs, io, path::PathBuf, sync::Arc};

use _np_rules_native::game::Catalog;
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
    use _np_rules_native::game::{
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
    use _np_rules_native::game::{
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

fn sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn canonical_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), serde_json::json!([]));
    map.insert("capabilities".into(), serde_json::json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    sha256_hex(&serde_json::to_vec(&normalized).unwrap())
}

#[test]
fn all_78_dialect_markers_and_mulligan_bottom_on_keep_are_registered_and_consistent() {
    use std::collections::BTreeSet;
    use _np_rules_native::game::rules_profile::{
        ConfigMarker, StateMarker, StockCodecOutcome,
    };

    assert_eq!(StateMarker::ALL.len(), 72);
    assert_eq!(ConfigMarker::ALL.len(), 6);
    assert_eq!(StateMarker::ALL.len() + ConfigMarker::ALL.len(), 78);

    let mut state_names = BTreeSet::new();
    for &marker in StateMarker::ALL {
        let name = marker.wire_name();
        assert!(state_names.insert(name), "duplicate state marker {name}");
        assert!(name.ends_with("_version"), "{name}");
        assert!(StateMarker::includes(name), "{name}");
        let supported = marker
            .supported_value()
            .unwrap_or_else(|| panic!("state marker {name} missing supported_value"));
        let probe = marker.stock_wire_probe();
        assert!(
            probe.accepted_small_integers.contains(&supported),
            "state marker {name} supported {supported} missing from probe"
        );
    }
    assert!(!StateMarker::includes("unknown_future_state_version"));

    let mut config_names = BTreeSet::new();
    for &marker in ConfigMarker::ALL {
        let name = marker.wire_name();
        assert!(config_names.insert(name), "duplicate config marker {name}");
        assert!(name.ends_with("_version"), "{name}");
        assert!(ConfigMarker::includes(name), "{name}");
        let supported = marker
            .supported_value()
            .unwrap_or_else(|| panic!("config marker {name} missing supported_value"));
        let probe = marker.stock_wire_probe();
        assert_eq!(
            probe.explicit_null,
            StockCodecOutcome::DecodeRejected,
            "config marker {name} must reject explicit null"
        );
        assert!(
            probe.accepted_small_integers.contains(&supported),
            "config marker {name} supported {supported} missing from probe"
        );
    }
    assert!(!ConfigMarker::includes("unknown_future_config_version"));

    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion.wire_name(),
        "mulligan_bottom_on_keep_version"
    );
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion.supported_value(),
        Some(1)
    );
    assert_eq!(
        ConfigMarker::MulliganBottomOnKeepVersion
            .stock_wire_probe()
            .accepted_small_integers,
        &[1]
    );
}

#[test]
fn verified_stock_opening_inputs_and_legacy_archive_fail_closed() {
    use std::collections::BTreeMap;
    use _np_rules_native::game::state::{StateError, archive::LegacyCheckpointArchive};
    use null_priority_game_api::native_record::opening::VerifiedStockOpeningInputs;

    let bogus = b"{}";
    assert_eq!(
        VerifiedStockOpeningInputs::verify(bogus, &"0".repeat(64))
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
    let bogus_digest = sha256_hex(bogus);
    assert!(VerifiedStockOpeningInputs::verify(bogus, &bogus_digest).is_err());

    let bad_schema = serde_json::to_vec(&serde_json::json!({
        "schema": 2,
        "source_commit": "0".repeat(40),
        "source_tree": "0".repeat(40),
        "capture_sha256": "0".repeat(64),
        "game_id": "game-001",
        "initial_state_hash": "0".repeat(64),
        "initial_checkpoint": "{}",
        "final_state_hash": "0".repeat(64),
        "semantics_fingerprint": "0".repeat(64),
        "record_sha256": {},
        "seats": [
            {"key": "A", "label": "A", "entries": [], "objects": []},
            {"key": "B", "label": "B", "entries": [], "objects": []},
        ],
        "chance": {},
    }))
    .unwrap();
    let bad_schema_digest = sha256_hex(&bad_schema);
    assert_eq!(
        VerifiedStockOpeningInputs::verify(&bad_schema, &bad_schema_digest)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Historical versions and wrong kinds fail closed in LegacyCheckpointArchive.
    for version in [0_u32, 1, 2, 4] {
        let envelope = serde_json::json!({
            "schema_version": version,
            "kind": "authoritative-checkpoint",
            "state": {"game_id": "arch-001", "players": {}, "cards": {}},
        })
        .to_string();
        assert!(matches!(
            LegacyCheckpointArchive::parse(envelope),
            Err(StateError::Unsupported(_))
        ));
    }
    let wrong_kind = serde_json::json!({
        "schema_version": 3,
        "kind": "temporary-checkpoint",
        "state": {"game_id": "arch-001", "players": {}, "cards": {}},
    })
    .to_string();
    assert!(matches!(
        LegacyCheckpointArchive::parse(wrong_kind),
        Err(StateError::Unsupported(_))
    ));
    assert!(matches!(
        LegacyCheckpointArchive::parse("{malformed".into()),
        Err(StateError::InvalidSnapshot(_))
    ));
    let missing_players = serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state": {"game_id": "arch-001", "cards": {}},
    })
    .to_string();
    assert!(matches!(
        LegacyCheckpointArchive::parse(missing_players),
        Err(StateError::InvalidSnapshot(_))
    ));

    let valid = serde_json::json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state": {"game_id": "arch-001", "players": {}, "cards": {}, "unknown_marker": 99},
    })
    .to_string();
    let archive = LegacyCheckpointArchive::parse(valid.clone()).unwrap();
    assert_eq!(archive.game_id(), "arch-001");
    assert_eq!(archive.original(), valid);
    let mut bad_members = BTreeMap::new();
    bad_members.insert("checkpoint.json".into(), b"{}".to_vec());
    assert!(matches!(
        archive.clone().with_members(bad_members),
        Err(StateError::InvalidSnapshot(_))
    ));
    let mut empty_key = BTreeMap::new();
    empty_key.insert(String::new(), b"{}".to_vec());
    assert!(matches!(
        archive.clone().with_members(empty_key),
        Err(StateError::InvalidSnapshot(_))
    ));
    let mut good_members = BTreeMap::new();
    good_members.insert("manifest.json".into(), b"{}".to_vec());
    let archive = archive.with_members(good_members).unwrap();
    assert_eq!(archive.members().len(), 1);
    assert!(matches!(
        archive.into_native(),
        Err(StateError::Unsupported(_))
    ));
}

#[test]
fn event_time_exile_links_player_counters_commander_id_and_face_down_forms_roundtrip() {
    use _np_rules_native::game::{
        events::{EventId, EventTimePhase, EventTimeStamp},
        rules_profile::{RulesEdition, RulesProfile},
        scheduler::Step,
        state::{
            CommanderDesignationId, ExileLink, ExileLinkLifetime, FaceDownForm, ObjectId,
            ObjectRef, PhysicalCardId, PlayerCounterName, SeatId,
        },
    };

    // Rules profile schema editions.
    let established = RulesProfile::for_catalog_schema(5);
    assert_eq!(established.edition(), RulesEdition::Established);
    assert_eq!(established.native_snapshot_version(), 1);
    let current = RulesProfile::for_catalog_schema(6);
    assert_eq!(current.edition(), RulesEdition::StateAuthority);
    assert_eq!(current.native_snapshot_version(), 2);

    // EventTimeStamp / EventTimePhase round-trip and deny_unknown_fields.
    let stamp = EventTimeStamp {
        revision: 14,
        turn_sequence: 3,
        active_player: Some(SeatId(1)),
        phase: EventTimePhase::Combat,
        step: Step::EndCombat,
        step_occurrence: 11,
    };
    let stamp_json = serde_json::to_string(&stamp).unwrap();
    let stamp_round: EventTimeStamp = serde_json::from_str(&stamp_json).unwrap();
    assert_eq!(stamp_round, stamp);
    let mut stamp_extra: Value = serde_json::from_str(&stamp_json).unwrap();
    stamp_extra["extra"] = serde_json::json!(true);
    assert!(serde_json::from_value::<EventTimeStamp>(stamp_extra).is_err());

    // ExileLink / ExileLinkLifetime round-trip and deny_unknown_fields.
    for lifetime in [
        ExileLinkLifetime::ReturnOnSourceDeparture,
        ExileLinkLifetime::LinkedSourceEffect,
    ] {
        let link = ExileLink {
            source: ObjectRef {
                id: ObjectId(10),
                incarnation: 1,
            },
            subject: ObjectRef {
                id: ObjectId(22),
                incarnation: 2,
            },
            arrival_event: EventId(9),
            lifetime,
        };
        let encoded = serde_json::to_string(&link).unwrap();
        let decoded: ExileLink = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, link);
        let mut extra: Value = serde_json::from_str(&encoded).unwrap();
        extra["bogus"] = serde_json::json!(1);
        assert!(serde_json::from_value::<ExileLink>(extra).is_err());
    }

    // CommanderDesignationId transparent serde.
    let cmd_id = CommanderDesignationId(PhysicalCardId(77));
    let cmd_json = serde_json::to_string(&cmd_id).unwrap();
    assert_eq!(cmd_json, "77");
    assert_eq!(serde_json::from_str::<CommanderDesignationId>(&cmd_json).unwrap(), cmd_id);

    // PlayerCounterName canonicalization & properties.
    for (name, dedicated, lethal) in [
        (PlayerCounterName::poison(), true, true),
        (PlayerCounterName::energy(), true, false),
        (PlayerCounterName::experience(), false, false),
        (PlayerCounterName::rad(), false, false),
        (PlayerCounterName::ticket(), false, false),
        (PlayerCounterName::acorn(), false, false),
    ] {
        assert!(name.is_known_player_counter());
        assert_eq!(name.is_dedicated_field(), dedicated);
        assert_eq!(name.is_lethal_at_ten(), lethal);
        let encoded = serde_json::to_string(&name).unwrap();
        let decoded: PlayerCounterName = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, name);
    }
    assert!(PlayerCounterName::new("  ").is_err());
    assert!(serde_json::from_str::<PlayerCounterName>("\"Poison\"").is_err());
    assert_eq!(PlayerCounterName::new("  RAD ").unwrap().as_str(), "rad");

    // FaceDownForm invariants (manifest, morph, disguise, cloak, megamorph).
    for (form, ward_two, printed_cost, keyword_cost, megamorph_counter) in [
        (FaceDownForm::Manifest, false, true, false, false),
        (FaceDownForm::Morph, false, false, true, false),
        (FaceDownForm::Disguise, true, false, true, false),
        (FaceDownForm::Cloak, true, true, false, false),
        (FaceDownForm::Megamorph, false, false, true, true),
    ] {
        assert_eq!(form.base_power_toughness(), (2, 2));
        assert!(form.is_colorless_nameless());
        assert!(form.is_turn_face_up_special_action());
        assert_eq!(form.grants_ward_two(), ward_two);
        assert_eq!(form.uses_printed_mana_cost(), printed_cost);
        assert_eq!(form.uses_face_down_keyword_cost(), keyword_cost);
        assert_eq!(form.grants_megamorph_counter(), megamorph_counter);
        let encoded = serde_json::to_string(&form).unwrap();
        assert_eq!(serde_json::from_str::<FaceDownForm>(&encoded).unwrap(), form);
    }
}

#[test]
fn admit_verified_full_record_fails_closed_on_stale_revision_unknown_marker_and_tampered_hash() {
    use null_priority_game_api::native_record::admit_verified_full_record;
    use serde_json::json;

    let root = tempfile::tempdir().unwrap();
    let game_id = "full-admit-001";
    let dir = root.path().join(game_id);
    fs::create_dir(&dir).unwrap();
    let state = json!({
        "game_id": game_id,
        "revision": 3,
        "events": [],
        "capabilities": {},
        "config": {},
        "unknown_future_marker_version": 99,
    });
    let hash = canonical_state_hash(&state);
    let manifest_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
    }))
    .unwrap();
    let checkpoint_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": state,
    }))
    .unwrap();
    fs::write(dir.join("manifest.json"), &manifest_bytes).unwrap();
    fs::write(dir.join("checkpoint.json"), &checkpoint_bytes).unwrap();

    let directory = GameRecordDirectory::open(root.path(), game_id).unwrap();
    assert_eq!(
        admit_verified_full_record(&directory, 2)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert!(admit_verified_full_record(&directory, 3).is_err());
    assert_eq!(fs::read(dir.join("manifest.json")).unwrap(), manifest_bytes);
    assert_eq!(
        fs::read(dir.join("checkpoint.json")).unwrap(),
        checkpoint_bytes
    );

    // Tampered checkpoint payload against committed manifest hash fails closed.
    let mut flipped = state.clone();
    flipped["revision"] = json!(4);
    let flipped_bytes = serde_json::to_vec(&json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "state": flipped,
    }))
    .unwrap();
    fs::write(dir.join("checkpoint.json"), &flipped_bytes).unwrap();
    assert_eq!(
        admit_verified_full_record(&directory, 3)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
}

const SYNTHETIC_CMD_A: &str = "11111111-1111-1111-1111-111111111111";
const SYNTHETIC_CMD_B: &str = "22222222-2222-2222-2222-222222222222";

fn synthetic_catalog() -> Arc<Catalog> {
    use serde_json::json;

    let pin = "0".repeat(64);
    let card = |id: &str, name: &str, color: &str, colored: [u16; 6]| {
        json!({
            "id": id,
            "name": name,
            "card_types": ["creature"],
            "legendary": true,
            "basic": false,
            "token": false,
            "subtypes": ["human"],
            "power": 2,
            "toughness": 2,
            "keywords": [],
            "colors": [color],
            "color_identity": [color],
            "mana_cost": {"generic": 1, "colored": colored},
            "abilities": [{
                "id": format!("{id}:spell"),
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
        })
    };
    let card_a = card(
        SYNTHETIC_CMD_A,
        "Synthetic Vanguard A",
        "red",
        [0, 0, 0, 1, 0, 0],
    );
    let card_b = card(
        SYNTHETIC_CMD_B,
        "Synthetic Vanguard B",
        "blue",
        [0, 1, 0, 0, 0, 0],
    );
    let profile_programs = json!({
        "profile": "commander_review",
        "programs": [
            [SYNTHETIC_CMD_A, pin],
            [SYNTHETIC_CMD_B, pin],
        ],
    });
    let card_programs_sha256 = sha256_hex(&serde_json::to_vec(&profile_programs).unwrap());
    let mut pack = json!({
        "schema_version": 3,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-synthetic",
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
        "cards": [card_a, card_b],
        "decks": [],
        "token_definitions": [],
    });
    let pack_fingerprint = sha256_hex(&serde_json::to_vec(&pack).unwrap());
    pack["fingerprint"] = json!(pack_fingerprint);
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn write_synthetic_record(root: &std::path::Path, game_id: &str) -> (GameRecordDirectory, String) {
    use serde_json::json;

    let default_yield = || {
        json!({
            "action_signature": null,
            "created_action_change_epoch": 0,
            "created_active_player": null,
            "created_draw_epoch": 0,
            "created_event_sequence": 0,
            "created_land_plays_remaining": null,
            "created_phase": null,
            "created_priority_epoch": 0,
            "created_public_change_epoch": 0,
            "created_revision": 0,
            "created_stack_change_epoch": 0,
            "created_step": null,
            "created_turn_sequence": 0,
            "expires_on_battlefield_change": true,
            "expires_on_hand_change": true,
            "expires_on_stack_change": true,
            "expires_turn_sequence": null,
            "mode": "none",
            "note": "",
            "stack_signature": null,
            "stop_phase": null,
            "stop_step": null,
        })
    };
    let player = |seat: &str, name: &str, cmd_obj: &str, turns_begun: u64, upkeep: Value, land_plays: u32| {
        json!({
            "seat": seat,
            "name": name,
            "in_game": true,
            "kept_hand": true,
            "life": 40,
            "poison": 0,
            "energy": 0,
            "mana_pool": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "turns_begun": turns_begun,
            "last_upkeep_timestamp": upkeep,
            "land_plays_remaining": land_plays,
            "max_hand_size": 7,
            "mulligans_taken": 0,
            "attempted_empty_draw": false,
            "commander_casts": {},
            "commander_damage_received": {},
            "attachments": [],
            "commander_pairing": null,
            "counters": {},
            "counter_timestamps": {},
            "dungeon_journey": null,
            "stats": {"decision_optimization": {}, "shuffle_count": 0},
            "yield_policy": default_yield(),
            "zones": {
                "library": [],
                "hand": [],
                "battlefield": [],
                "exile": [],
                "graveyard": [],
                "command": [cmd_obj],
                "outside": [],
            },
        })
    };
    let commander_card = |obj_id: &str, oracle_id: &str, name: &str, public_ref: &str, owner: &str, printed: &str| {
        json!({
            "object_id": obj_id,
            "oracle_id": oracle_id,
            "printed_name": name,
            "ref": public_ref,
            "owner": owner,
            "controller": owner,
            "zone": "command",
            "zone_change_counter": 0,
            "zone_timestamp": 1,
            "acquired_control_turn_count": 0,
            "acquired_control_timestamp": 0,
            "entered_battlefield_turn_sequence": 0,
            "is_commander": true,
            "commander_designation_id": format!("commander:{owner}:1"),
            "initial_identity": {"oracle_id": oracle_id, "printed": [printed]},
            "tapped": false,
            "marked_damage": 0,
            "deathtouch_damage": false,
            "counters": {},
            "annotations": {},
            "known_to": ["A", "B"],
            "revealed_to": ["A", "B"],
        })
    };
    let state = json!({
        "action_opportunities": [],
        "active_player": "A",
        "annotations": {},
        "capabilities": {},
        "cards": {
            "obj-cmd-a": commander_card("obj-cmd-a", SYNTHETIC_CMD_A, "Synthetic Vanguard A", "A1", "A", "R"),
            "obj-cmd-b": commander_card("obj-cmd-b", SYNTHETIC_CMD_B, "Synthetic Vanguard B", "B1", "B", "U"),
        },
        "combat": {},
        "commander_oracle_ids": {
            "A": [SYNTHETIC_CMD_A],
            "B": [SYNTHETIC_CMD_B],
        },
        "config": {
            "format_name": "commander",
            "review_profile": "commander_review",
            "auto_pass_empty_priority": false,
            "strict_mana": true,
            "strict_timing": true,
            "seed": 42,
            "starting_life": 40,
            "opening_hand_size": 7,
            "poison_to_lose": 10,
            "commander_damage_to_lose": 21,
            "hidden_information_mode": "seat-projected",
            "trace_level": "standard",
            "manual_active_main_phase": true,
            "max_players": 6,
        },
        "continuous_effects": [],
        "control_history_version": 2,
        "current_turn": {
            "created_sequence": 1,
            "extra": false,
            "player": "A",
            "skip_steps": [],
            "source": null,
            "turn_id": "T1",
        },
        "damage_prevention_shields": [],
        "damage_redirections": [],
        "deck_names": {"A": "Deck A", "B": "Deck B"},
        "delayed_triggers": [],
        "departed_life": {},
        "draw": null,
        "eliminated_players": [],
        "event_sequence": 0,
        "events": [],
        "extra_turns": [],
        "game_id": game_id,
        "game_over": false,
        "keyword_counter_timestamp_version": 2,
        "library_selection_knowledge_version": 1,
        "opportunity_sequence": 0,
        "pending_decision": {
            "decision_id": "D1",
            "kind": "priority",
            "role": "pilot",
            "actors": ["A"],
            "allowed_actions": [
                "pass",
                "play_land",
                "cast",
                "activate",
                "turn_face_up",
                "suspend",
                "stage_cast_lifecycle",
                "undo_mana",
                "concede",
            ],
            "payload_by_actor": {
                "A": {
                    "legal": {
                        "actions": [{"action": "pass", "id": "pass", "label": "Pass priority"}],
                        "cast": [],
                        "lands": [],
                        "abilities": [],
                        "mana_abilities": [],
                        "special_actions": [],
                        "diagnostic": {"unpayable": [], "unresolved_cost_semantics": []},
                    },
                    "stack": [],
                    "yield_modes": [
                        "none",
                        "until_public_change",
                        "until_my_turn",
                        "auto_if_no_response",
                    ],
                },
            },
            "simultaneous": false,
            "responses": {},
            "continuation": {},
            "created_revision": 0,
        },
        "pending_trigger_batches": [],
        "permanent_entry_identity_version": 1,
        "phase": "precombat_main",
        "phase_index": 3,
        "players": {
            "A": player("A", "Player A", "obj-cmd-a", 1, json!(1), 1),
            "B": player("B", "Player B", "obj-cmd-b", 0, Value::Null, 0),
        },
        "priority_epoch": 1,
        "priority_passes": [],
        "priority_player": "A",
        "ref_counters": {"decision": 1, "CD": 0},
        "registered_identity_version": 1,
        "revision": 0,
        "stack": [],
        "started": true,
        "state_version": 3,
        "step": "main",
        "timestamp_sequence": 2,
        "turn_history": {
            "turn_sequence": 1,
            "first_combat_progress": "pending",
            "combat_phases_begun": 0,
            "events": [],
        },
        "turn_order": ["A", "B"],
        "turn_sequence": 1,
        "winner": null,
    });
    let hash = canonical_state_hash(&state);
    let dir = root.join(game_id);
    fs::create_dir(&dir).unwrap();
    let manifest = json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": hash,
        "semantics_fingerprint": "0".repeat(64),
        "format": {
            "control_history_version": 2,
            "library_selection_knowledge_version": 1,
            "permanent_entry_identity_version": 1,
            "keyword_counter_timestamp_version": 2,
            "registered_identity_version": 1,
        },
    });
    let checkpoint = json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": hash,
        "active_capabilities": [],
        "state": state,
    });
    fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
    fs::write(dir.join("checkpoint.json"), serde_json::to_vec(&checkpoint).unwrap()).unwrap();
    for journal in ["commands.jsonl", "decisions.jsonl", "opportunities.jsonl"] {
        fs::write(dir.join(journal), b"").unwrap();
    }
    (GameRecordDirectory::open(root, game_id).unwrap(), hash)
}

fn assert_record_unchanged(
    directory: &GameRecordDirectory,
    path: &std::path::Path,
    expected_hash: &str,
    manifest_bytes: &[u8],
    checkpoint_bytes: &[u8],
) {
    assert_eq!(
        directory.read_verified_checkpoint().unwrap().state_hash(),
        expected_hash
    );
    assert_eq!(fs::read(path.join("manifest.json")).unwrap(), manifest_bytes);
    assert_eq!(
        fs::read(path.join("checkpoint.json")).unwrap(),
        checkpoint_bytes
    );
}

#[test]
fn synthetic_native_record_import_act_save_reopen_and_continue() {
    use _np_rules_native::game::{
        Game, Viewer,
        rules_profile::RulesEdition,
        state::{SeatId, Snapshot},
        wire::{Action, Command, Selection},
    };
    use null_priority_game_api::native_record::{
        open_verified_stock_priority, restore_verified_stock_priority_snapshot,
    };

    let catalog = synthetic_catalog();
    let root = tempfile::tempdir().unwrap();
    let game_id = "synth-e2e-001";
    let (mut directory, initial_hash) = write_synthetic_record(root.path(), game_id);

    // Import into stock-anchored native Game, act legally, save snapshot, and cold reopen.
    let mut game =
        open_verified_stock_priority(&directory, Arc::clone(&catalog), "A", 0).unwrap();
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
    let decode = || serde_json::from_slice::<Snapshot>(&saved).unwrap();
    assert!(Game::restore(Arc::clone(&catalog), decode()).is_err());
    let restored =
        restore_verified_stock_priority_snapshot(&directory, Arc::clone(&catalog), "A", 0, decode())
            .unwrap();
    assert_eq!(restored.decision_owner(), Some(SeatId(1)));
    assert_eq!(serde_json::to_vec(&restored.snapshot()).unwrap(), saved);

    // Durable v3 handoff: import -> pass by A -> save -> cold reopen -> pass by B -> combat.
    let handoff_1 = submit_priority_pass(&mut directory, Arc::clone(&catalog), "A", 0).unwrap();
    assert_eq!(handoff_1.revision, 1);
    assert_eq!(handoff_1.next_priority, "B");
    assert_eq!(handoff_1.before_hash, initial_hash);
    assert_ne!(handoff_1.after_hash, initial_hash);
    drop(directory);

    let mut reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let verified_1 = reopened.read_verified_checkpoint().unwrap();
    assert_eq!(verified_1.revision(), 1);
    assert_eq!(verified_1.state_hash(), handoff_1.after_hash);

    let handoff_2 = submit_priority_pass(&mut reopened, Arc::clone(&catalog), "B", 1).unwrap();
    assert_eq!(handoff_2.revision, 2);
    assert_eq!(handoff_2.next_priority, "A");
    assert_eq!(handoff_2.before_hash, handoff_1.after_hash);
    assert_ne!(handoff_2.after_hash, handoff_1.after_hash);
    drop(reopened);

    let final_dir = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let verified_2 = final_dir.read_verified_checkpoint().unwrap();
    assert_eq!(verified_2.revision(), 2);
    assert_eq!(verified_2.state_hash(), handoff_2.after_hash);
    assert_eq!(
        serde_json::from_str::<String>(verified_2.state_member("phase").unwrap().get()).unwrap(),
        "combat"
    );
    assert_eq!(
        serde_json::from_str::<String>(verified_2.state_member("step").unwrap().get()).unwrap(),
        "beginning_combat"
    );
    assert_eq!(
        serde_json::from_str::<String>(verified_2.state_member("priority_player").unwrap().get())
            .unwrap(),
        "A"
    );

    let dir_path = root.path().join(game_id);
    let commands: Vec<Value> = fs::read_to_string(dir_path.join("commands.jsonl"))
        .unwrap()
        .lines()
        .filter(|line| !line.trim().is_empty())
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    assert_eq!(commands.len(), 2);
    assert_eq!(commands[0]["command_id"], "C1");
    assert_eq!(commands[0]["actor"], "A");
    assert_eq!(commands[1]["command_id"], "C2");
    assert_eq!(commands[1]["actor"], "B");
    assert_eq!(
        fs::read_to_string(dir_path.join("decisions.jsonl"))
            .unwrap()
            .lines()
            .filter(|line| !line.trim().is_empty())
            .count(),
        2
    );
    assert_eq!(
        fs::read_to_string(dir_path.join("opportunities.jsonl"))
            .unwrap()
            .lines()
            .filter(|line| !line.trim().is_empty())
            .count(),
        2
    );
}

#[test]
fn synthetic_native_record_rejects_stale_revision_wrong_actor_and_malformed_markers() {
    use null_priority_game_api::native_record::open_verified_stock_priority;
    use serde_json::json;

    let catalog = synthetic_catalog();
    let root = tempfile::tempdir().unwrap();
    let game_id = "synth-reject-001";
    let (mut directory, initial_hash) = write_synthetic_record(root.path(), game_id);
    let path = root.path().join(game_id);
    let manifest_0 = fs::read(path.join("manifest.json")).unwrap();
    let checkpoint_0 = fs::read(path.join("checkpoint.json")).unwrap();

    // Wrong actor and stale revision leave authoritative state hash and bytes unchanged.
    assert_eq!(
        open_verified_stock_priority(&directory, Arc::clone(&catalog), "B", 0)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::PermissionDenied
    );
    assert_eq!(
        submit_priority_pass(&mut directory, Arc::clone(&catalog), "B", 0)
            .unwrap_err()
            .kind(),
        io::ErrorKind::PermissionDenied
    );
    assert_eq!(
        submit_priority_pass(&mut directory, Arc::clone(&catalog), "A", 1)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_record_unchanged(&directory, &path, &initial_hash, &manifest_0, &checkpoint_0);

    // Advance once to revision 1 (priority now on B) and verify stale/foreign rejections after reopen.
    let handoff = submit_priority_pass(&mut directory, Arc::clone(&catalog), "A", 0).unwrap();
    drop(directory);
    let mut reopened = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let manifest_1 = fs::read(path.join("manifest.json")).unwrap();
    let checkpoint_1 = fs::read(path.join("checkpoint.json")).unwrap();
    assert_eq!(
        submit_priority_pass(&mut reopened, Arc::clone(&catalog), "A", 1)
            .unwrap_err()
            .kind(),
        io::ErrorKind::PermissionDenied
    );
    assert_eq!(
        submit_priority_pass(&mut reopened, Arc::clone(&catalog), "B", 0)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_record_unchanged(&reopened, &path, &handoff.after_hash, &manifest_1, &checkpoint_1);

    // Unknown *_version marker fails closed without mutating authoritative hash or files.
    let unk_root = tempfile::tempdir().unwrap();
    let mut unk_dir = copy_record(&path, unk_root.path(), game_id);
    let unk_path = unk_root.path().join(game_id);
    let verified = unk_dir.read_verified_checkpoint().unwrap();
    let mut draft = verified.draft();
    draft.set("unknown_future_marker_version", &json!(99)).unwrap();
    let encoded = draft.encode().unwrap();
    let mut manifest: Value =
        serde_json::from_slice(&fs::read(unk_path.join("manifest.json")).unwrap()).unwrap();
    manifest["final_state_hash"] = json!(encoded.state_hash);
    let unk_manifest = serde_json::to_vec(&manifest).unwrap();
    unk_dir
        .commit(RecordUpdate {
            previous_state_hash: verified.state_hash(),
            manifest: &unk_manifest,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();
    assert_eq!(
        submit_priority_pass(&mut unk_dir, Arc::clone(&catalog), "B", 1)
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );
    assert_record_unchanged(
        &unk_dir,
        &unk_path,
        &encoded.state_hash,
        &unk_manifest,
        &encoded.bytes,
    );

    // Malformed non-integer marker value fails closed on both ordinary and stock admission.
    let bad_root = tempfile::tempdir().unwrap();
    let mut bad_dir = copy_record(&path, bad_root.path(), game_id);
    let bad_path = bad_root.path().join(game_id);
    let verified = bad_dir.read_verified_checkpoint().unwrap();
    let mut draft = verified.draft();
    draft.set("control_history_version", &json!("2")).unwrap();
    let encoded = draft.encode().unwrap();
    let mut manifest: Value =
        serde_json::from_slice(&fs::read(bad_path.join("manifest.json")).unwrap()).unwrap();
    manifest["final_state_hash"] = json!(encoded.state_hash);
    let bad_manifest = serde_json::to_vec(&manifest).unwrap();
    bad_dir
        .commit(RecordUpdate {
            previous_state_hash: verified.state_hash(),
            manifest: &bad_manifest,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();
    assert_eq!(
        submit_priority_pass(&mut bad_dir, Arc::clone(&catalog), "B", 1)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(
        open_verified_stock_priority(&bad_dir, Arc::clone(&catalog), "B", 1)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_record_unchanged(
        &bad_dir,
        &bad_path,
        &encoded.state_hash,
        &bad_manifest,
        &encoded.bytes,
    );

    // Misbound manifest.format marker fails closed without mutating authoritative hash or files.
    let fmt_root = tempfile::tempdir().unwrap();
    let fmt_dir = copy_record(&path, fmt_root.path(), game_id);
    let fmt_path = fmt_root.path().join(game_id);
    let mut fmt_manifest: Value = serde_json::from_slice(&manifest_1).unwrap();
    fmt_manifest["format"]["control_history_version"] = json!(1);
    let fmt_manifest_bytes = serde_json::to_vec(&fmt_manifest).unwrap();
    fs::write(fmt_path.join("manifest.json"), &fmt_manifest_bytes).unwrap();
    assert_eq!(
        open_verified_stock_priority(&fmt_dir, catalog, "B", 1)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_record_unchanged(
        &fmt_dir,
        &fmt_path,
        &handoff.after_hash,
        &fmt_manifest_bytes,
        &checkpoint_1,
    );
}
