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

fn sample_event(code: &str, importance: i64, details: serde_json::Map<String, Value>) -> GameEvent {
    GameEvent {
        id: 42,
        revision: 7,
        turn: 3,
        active_player: Some("A".into()),
        phase: "combat".into(),
        step: "declare_attackers".into(),
        actor: Some("A".into()),
        code: code.into(),
        details,
        visibility: vec!["A".into(), "B".into(), "spectator".into()],
        importance,
        changed_objects: vec!["A1".into()],
        changed_players: vec!["B".into()],
        summary: "Deterministic fixture event".into(),
    }
}

#[test]
fn trace_level_filters_exact_event_codes_and_importance() {
    let standard_dropped = [
        "decision.response",
        "mana.empty",
        "permanent.untap",
        "priority.pass",
        "step.begin",
        "turn.cleanup",
    ];
    for code in standard_dropped {
        let event = sample_event(code, 10, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some(), "{code} debug");
        assert!(
            event.trace_row(TraceLevel::Standard).is_none(),
            "{code} standard"
        );
        assert!(
            event.trace_row(TraceLevel::Minimal).is_none(),
            "{code} minimal"
        );
    }

    let minimal_only_dropped = [
        "card.draw",
        "card.draw.private",
        "draw.skip",
        "library.shuffle",
        "mana.ability",
        "mana.produce",
        "zone.move",
    ];
    for code in minimal_only_dropped {
        let event = sample_event(code, 10, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some(), "{code} debug");
        assert!(
            event.trace_row(TraceLevel::Standard).is_some(),
            "{code} standard"
        );
        assert!(
            event.trace_row(TraceLevel::Minimal).is_none(),
            "{code} minimal"
        );
    }

    for importance in [0, -1, i64::MIN] {
        let event = sample_event("spell.cast", importance, serde_json::Map::new());
        assert!(event.trace_row(TraceLevel::Debug).is_some());
        assert!(event.trace_row(TraceLevel::Standard).is_some());
        assert!(event.trace_row(TraceLevel::Minimal).is_none());
    }

    for code in ["combat.attack", "combat.damage"] {
        let empty = sample_event(code, 2, serde_json::Map::new());
        assert!(empty.trace_row(TraceLevel::Standard).is_some());
        assert!(empty.trace_row(TraceLevel::Minimal).is_none(), "{code} empty");

        let mut details = serde_json::Map::new();
        details.insert("amount".into(), Value::from(3));
        let populated = sample_event(code, 2, details);
        assert!(
            populated.trace_row(TraceLevel::Minimal).is_some(),
            "{code} populated"
        );
    }
}

#[test]
fn trace_row_summary_and_visibility_redaction_roundtrips() {
    let empty = sample_event("combat.end", 1, serde_json::Map::new());
    for level in [TraceLevel::Debug, TraceLevel::Standard, TraceLevel::Minimal] {
        let row = empty.trace_row(level).unwrap();
        assert_eq!(row["summary"], "Deterministic fixture event");
        assert_eq!(
            row["visibility"],
            serde_json::json!(["A", "B", "spectator"])
        );
    }

    let mut details = serde_json::Map::new();
    details.insert("attackers".into(), Value::from(2));
    let populated = sample_event("combat.end", 1, details);
    let debug_row = populated.trace_row(TraceLevel::Debug).unwrap();
    assert_eq!(debug_row["summary"], "Deterministic fixture event");
    assert_eq!(
        debug_row["visibility"],
        serde_json::json!(["A", "B", "spectator"])
    );
    for level in [TraceLevel::Standard, TraceLevel::Minimal] {
        let row = populated.trace_row(level).unwrap();
        assert!(row.get("summary").is_none());
        assert_eq!(row["details"]["attackers"], 2);
        assert_eq!(
            row["visibility"],
            serde_json::json!(["A", "B", "spectator"])
        );
    }

    let encoded = serde_json::to_vec(&populated).unwrap();
    let decoded: GameEvent = serde_json::from_slice(&encoded).unwrap();
    assert_eq!(
        decoded.trace_row(TraceLevel::Standard),
        populated.trace_row(TraceLevel::Standard)
    );
    assert!(serde_json::from_value::<TraceLevel>(Value::String("verbose".into())).is_err());
}
