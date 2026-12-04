use null_priority_game_api::{GameEvent, TraceLevel};
use serde::Deserialize;
use serde_json::Value;
use std::{collections::BTreeMap, fs, path::PathBuf};

#[derive(Deserialize)]
struct EventWitness {
    event: GameEvent,
    expected: BTreeMap<String, Option<Value>>,
}

#[test]
fn generated_trace_policy_matches_the_pinned_event_projector() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_RECORD_EVENT_FIXTURES") else {
        return;
    };
    let fixtures: Vec<EventWitness> =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!fixtures.is_empty());
    for witness in fixtures {
        for (name, expected) in witness.expected {
            let level: TraceLevel = serde_json::from_value(Value::String(name.clone())).unwrap();
            assert_eq!(
                witness.event.trace_row(level),
                expected,
                "event {} {} at {name}",
                witness.event.id,
                witness.event.code,
            );
        }
    }
}
