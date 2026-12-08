use null_priority_game_api::{GameRecordDirectory, StepManaBoundary, prepare_combat_end};
use serde::Deserialize;
use serde_json::{Value, json};
use std::fs;

#[derive(Deserialize)]
struct Witness {
    name: String,
    state: Value,
    state_hash: String,
    after_hash: String,
    boundary: StepManaBoundary,
    sequence: u64,
    expiring_grant: Option<String>,
    expected: Value,
}

#[test]
fn combat_exit_matches_the_pinned_state_and_journal_event() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_COMBAT_END_FIXTURES") else {
        return;
    };
    let cases: Vec<Witness> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert!(!cases.is_empty());
    let root = tempfile::tempdir().unwrap();
    for (index, case) in cases.into_iter().enumerate() {
        let game_id = case.state["game_id"].as_str().unwrap();
        let records = root.path().join(index.to_string());
        let directory = records.join(game_id);
        fs::create_dir_all(&directory).unwrap();
        fs::write(
            directory.join("manifest.json"),
            json!({
                "schema_version":3, "game_id":game_id, "final_state_hash":case.state_hash
            })
            .to_string(),
        )
        .unwrap();
        fs::write(directory.join("checkpoint.json"), json!({
            "schema_version":3, "kind":"authoritative-checkpoint", "state_hash":case.state_hash, "state":case.state
        }).to_string()).unwrap();
        let records = GameRecordDirectory::open(&records, game_id).unwrap();
        let before = records.read_verified_checkpoint().unwrap();
        let prepared = prepare_combat_end(
            &before,
            &case.boundary,
            case.sequence,
            case.expiring_grant.as_deref(),
        )
        .unwrap_or_else(|error| panic!("{}: {error}", case.name));
        let snapshot = serde_json::to_value(&prepared).unwrap();
        for name in ["combat", "card_updates", "delayed_trigger_updates", "event"] {
            assert_eq!(snapshot[name], case.expected[name], "{}: {name}", case.name);
        }
        let mut draft = before.draft();
        prepared.apply(&before, &mut draft).unwrap();
        assert_eq!(
            draft.encode().unwrap().state_hash,
            case.after_hash,
            "{}",
            case.name
        );
        assert_eq!(
            records.read_verified_checkpoint().unwrap().state_hash(),
            case.state_hash
        );
    }
}
