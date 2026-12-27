use null_priority_game_api::TurnAdvanceState;
use serde::Deserialize;
use serde_json::{Value, json};
use std::fs;

#[derive(Deserialize)]
struct Fixture {
    name: String,
    input: TurnAdvanceState,
    expected: Value,
}

#[test]
fn native_turn_scheduler_matches_the_pinned_turn_owner() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_TURN_SCHEDULE_FIXTURES") else {
        return;
    };
    let fixtures: Vec<Fixture> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert!(!fixtures.is_empty());
    for fixture in fixtures {
        let result = fixture
            .input
            .advance()
            .unwrap_or_else(|error| panic!("{}: {error}", fixture.name));
        assert_eq!(
            serde_json::to_value(result).unwrap(),
            fixture.expected,
            "{}",
            fixture.name
        );
    }
}

#[test]
fn scheduler_rejects_a_phase_grant_from_another_turn() {
    let mut input = json!({
        "phase":"precombat_main","step":"main","phase_index":3,"turn_sequence":14,
        "main_phase_extra_combats":{
            "schema_version":1,"after_phase":"precombat_main","turn_sequence":13,
            "pending":[{"kind":"combat","grant":"s1"}],"engaged":false,"combat_grant":null
        }
    });
    let state: TurnAdvanceState = serde_json::from_value(input.clone()).unwrap();
    assert!(state.advance().is_err());
    input["main_phase_extra_combats"] = Value::Null;
    assert!(serde_json::from_value::<TurnAdvanceState>(input).is_err());
}

#[test]
fn no_attack_carries_held_triggers_but_cleanup_does_not() {
    for (phase, step, index, target, carry) in [
        ("combat", "declare_attackers", 5, "end_combat", true),
        ("ending", "cleanup", 11, "cleanup", false),
    ] {
        let state: TurnAdvanceState = serde_json::from_value(json!({
            "phase": phase, "step": step, "phase_index": index, "turn_sequence": 14
        }))
        .unwrap();
        let plan = serde_json::to_value(state.advance().unwrap()).unwrap();
        assert_eq!(plan["entry"]["step"], target);
        assert_eq!(plan["entry"]["carry_held_triggers"], carry);
    }
}
