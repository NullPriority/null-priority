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

/// Keep a failure actionable without printing private zone contents.
fn first_difference(actual: &Value, reference: &Value, path: &str) -> Option<String> {
    if actual == reference {
        return None;
    }
    match (actual, reference) {
        (Value::Object(actual), Value::Object(reference)) => {
            for key in actual.keys().chain(reference.keys()) {
                let label = if key.len() <= 24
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

    let checkpoint_bytes = fs::read(copy.join("checkpoint.json")).unwrap();
    let closing =
        submit_priority_pass(&mut imported, Arc::clone(&catalog), "B", revision + 1).unwrap_err();
    assert_eq!(closing.kind(), io::ErrorKind::Unsupported);
    assert_eq!(
        fs::read(copy.join("checkpoint.json")).unwrap(),
        checkpoint_bytes
    );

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
