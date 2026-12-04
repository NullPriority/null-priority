use null_priority_game_api::{
    GameRecordDirectory, StepEntryPreparation, StepSkipSource, prepare_step_entry,
    step_entry_target,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs};

#[derive(Deserialize)]
struct Witness {
    name: String,
    input: Value,
    state_hash: String,
    static_skips: BTreeMap<String, Vec<StepSkipSource>>,
    selected: Option<String>,
    forecast: bool,
    expected: Value,
    events: Vec<Value>,
    choice: Option<Value>,
}

#[test]
fn native_step_entry_matches_pinned_skip_choices_events_and_state() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_STEP_ENTRY_FIXTURES") else {
        return;
    };
    let cases: Vec<Witness> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    let root = tempfile::tempdir().unwrap();
    for (index, case) in cases.into_iter().enumerate() {
        let records = root.path().join(index.to_string());
        let game = case.input["game_id"].as_str().unwrap();
        let directory = records.join(game);
        fs::create_dir_all(&directory).unwrap();
        fs::write(
            directory.join("manifest.json"),
            json!({
                "schema_version":3,"game_id":game,"final_state_hash":case.state_hash
            })
            .to_string(),
        )
        .unwrap();
        fs::write(directory.join("checkpoint.json"), json!({
            "schema_version":3,"kind":"authoritative-checkpoint","state_hash":case.state_hash,"state":case.input
        }).to_string()).unwrap();
        let records = GameRecordDirectory::open(&records, game).unwrap();
        let before = records.read_verified_checkpoint().unwrap();
        let mut draft = before.draft();
        let mut events = Vec::new();
        let mut selected = case.selected.as_deref();
        let choice = loop {
            let (_, step) = step_entry_target(&draft).unwrap();
            let sources = case
                .static_skips
                .get(step)
                .map(Vec::as_slice)
                .unwrap_or_default();
            match prepare_step_entry(&before, &mut draft, sources, selected.take())
                .unwrap_or_else(|error| panic!("{}: {error}", case.name))
            {
                StepEntryPreparation::ChooseSkip {
                    chooser,
                    event_id,
                    options,
                } => {
                    break Some(json!({"chooser":chooser,"event_id":event_id,"options":options}));
                }
                StepEntryPreparation::Skipped { events: skipped } => {
                    events.extend(
                        skipped
                            .iter()
                            .map(|event| serde_json::to_value(event).unwrap()),
                    );
                }
                StepEntryPreparation::Enter(prepared) => {
                    let entered = prepared.apply(&mut draft).unwrap();
                    if case.forecast {
                        let state: Value =
                            serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
                        let previous = state["state"]["event_sequence"].as_u64().unwrap();
                        draft.set("event_sequence", &(previous + 1)).unwrap();
                    }
                    events.push(serde_json::to_value(entered.finish(&mut draft).unwrap()).unwrap());
                    break None;
                }
                StepEntryPreparation::ResumeTurnEnd => {
                    panic!("{}: unexpected pending turn end", case.name)
                }
            }
        };
        let current: Value = serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
        let body = &current["state"];
        assert_eq!(events, case.events, "{}: events", case.name);
        assert_eq!(choice, case.choice, "{}: choice", case.name);
        for (key, expected) in case.expected.as_object().unwrap() {
            let default = match key.as_str() {
                "inserted_main_phase_count" => json!(0),
                "scheduled_turn_skips" => json!([]),
                _ => Value::Null,
            };
            assert_eq!(
                body.get(key).unwrap_or(&default),
                expected,
                "{}: {key}",
                case.name
            );
        }
        assert_eq!(
            records.read_verified_checkpoint().unwrap().state_hash(),
            case.state_hash
        );
    }
}
