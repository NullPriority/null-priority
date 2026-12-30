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

#[test]
fn extra_combat_and_inserted_main_phases_advance_in_order() {
    let mut state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "combat", "step": "end_combat", "phase_index": 8,
        "turn_sequence": 5, "extra_combat_phases": 2
    }))
    .unwrap();
    let first = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(first["finish_combat"], true);
    assert_eq!(first["entry"]["step"], "beginning_combat");
    assert_eq!(first["schedule"]["extra_combat_phases"], 1);
    state = serde_json::from_value(first["schedule"].clone()).unwrap();
    let second = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(second["entry"]["step"], "beginning_combat");
    assert!(second["schedule"].get("extra_combat_phases").is_none());
    state = serde_json::from_value(second["schedule"].clone()).unwrap();
    let third = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(third["entry"]["phase"], "postcombat_main");
    assert_eq!(third["entry"]["step"], "main");

    // Modern main_phase_combat_schedule inserts combat and postcombat_main in order.
    let mut sched_state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 5,
        "main_phase_combat_schedule": {
            "main_phase": "precombat_main",
            "pending": ["combat", "postcombat_main"],
            "active_phase": null
        }
    }))
    .unwrap();
    let to_combat = serde_json::to_value(sched_state.advance().unwrap()).unwrap();
    assert_eq!(to_combat["entry"]["step"], "beginning_combat");
    let mut end_combat_state = to_combat["schedule"].clone();
    end_combat_state["phase"] = json!("combat");
    end_combat_state["step"] = json!("end_combat");
    end_combat_state["phase_index"] = json!(8);
    sched_state = serde_json::from_value(end_combat_state).unwrap();
    let to_main = serde_json::to_value(sched_state.advance().unwrap()).unwrap();
    assert_eq!(to_main["entry"]["phase"], "postcombat_main");
    assert_eq!(
        to_main["schedule"]["main_phase_combat_schedule"]["reached_inserted_main"],
        true
    );
    let mut post_main = to_main["schedule"].clone();
    post_main["phase"] = json!("postcombat_main");
    post_main["step"] = json!("main");
    post_main["phase_index"] = json!(9);
    sched_state = serde_json::from_value(post_main).unwrap();
    let resume = serde_json::to_value(sched_state.advance().unwrap()).unwrap();
    assert_eq!(resume["entry"]["step"], "beginning_combat");
    assert!(resume["schedule"].get("main_phase_combat_schedule").is_none());

    // Invalid inserted schedules fail validation.
    for bad in [
        json!({"main_phase": "precombat_main", "pending": [], "active_phase": null}),
        json!({"main_phase": "precombat_main", "pending": ["postcombat_main"], "active_phase": null}),
        json!({"main_phase": "precombat_main", "pending": ["beginning"], "active_phase": null}),
    ] {
        let invalid: TurnAdvanceState = serde_json::from_value(json!({
            "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 5,
            "main_phase_combat_schedule": bad
        }))
        .unwrap();
        assert!(invalid.advance().is_err());
    }
}

#[test]
fn legacy_extra_combats_cancel_grant_and_validate_invariants() {
    let mut state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 7,
        "main_phase_extra_combats": {
            "schema_version": 1, "after_phase": "precombat_main", "turn_sequence": 7,
            "pending": [{"kind": "combat", "grant": "g1"}, {"kind": "main", "grant": null}],
            "engaged": false, "combat_grant": null
        }
    }))
    .unwrap();
    let step1 = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(step1["entry"]["step"], "beginning_combat");
    assert_eq!(step1["schedule"]["main_phase_extra_combats"]["combat_grant"], "g1");

    let mut after_combat = step1["schedule"].clone();
    after_combat["phase"] = json!("combat");
    after_combat["step"] = json!("end_combat");
    after_combat["phase_index"] = json!(8);
    state = serde_json::from_value(after_combat).unwrap();
    let step2 = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(step2["cancel_combat_grant"], "g1");
    assert_eq!(step2["entry"]["phase"], "postcombat_main");
    assert_eq!(
        step2["schedule"]["main_phase_extra_combats"]["reached_added_main"],
        true
    );

    let mut bad_dup: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 7,
        "main_phase_extra_combats": {
            "schema_version": 1, "after_phase": "precombat_main", "turn_sequence": 7,
            "pending": [{"kind": "combat", "grant": "g1"}, {"kind": "combat", "grant": "g1"}],
            "engaged": false, "combat_grant": null
        }
    }))
    .unwrap();
    assert!(bad_dup.advance().is_err());
    bad_dup = serde_json::from_value(json!({
        "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 7,
        "main_phase_extra_combats": {
            "schema_version": 1, "after_phase": "precombat_main", "turn_sequence": 7,
            "pending": [{"kind": "beginning", "grant": null}],
            "engaged": false, "combat_grant": null
        }
    }))
    .unwrap();
    assert!(bad_dup.advance().is_err());
}

#[test]
fn additional_beginning_phases_and_additional_end_steps_advance_and_validate() {
    let mut state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "postcombat_main", "step": "main", "phase_index": 9, "turn_sequence": 4,
        "additional_beginning_phases": {"pending": 2, "active": false, "draws_completed": 0}
    }))
    .unwrap();
    let enter1 = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(enter1["entry"]["phase"], "beginning");
    assert_eq!(enter1["entry"]["step"], "untap");
    assert_eq!(enter1["schedule"]["additional_beginning_phases"]["pending"], 1);
    assert_eq!(enter1["schedule"]["additional_beginning_phases"]["active"], true);

    let mut draw1 = enter1["schedule"].clone();
    draw1["phase"] = json!("beginning");
    draw1["step"] = json!("draw");
    draw1["phase_index"] = json!(2);
    state = serde_json::from_value(draw1).unwrap();
    let enter2 = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(enter2["entry"]["step"], "untap");
    assert_eq!(enter2["schedule"]["additional_beginning_phases"]["pending"], 0);

    let mut draw2 = enter2["schedule"].clone();
    draw2["phase"] = json!("beginning");
    draw2["step"] = json!("draw");
    draw2["phase_index"] = json!(2);
    state = serde_json::from_value(draw2).unwrap();
    let done = serde_json::to_value(state.advance().unwrap()).unwrap();
    assert_eq!(done["entry"]["step"], "end_step");
    assert!(done["schedule"].get("additional_beginning_phases").is_none());

    let bad_beg: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "postcombat_main", "step": "main", "phase_index": 9, "turn_sequence": 4,
        "additional_beginning_phases": {"pending": 0, "active": false, "draws_completed": 0}
    }))
    .unwrap();
    assert!(bad_beg.advance().is_err());

    // Additional end steps consume pending ids sequentially before cleanup.
    let mut end_state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "ending", "step": "end_step", "phase_index": 10, "turn_sequence": 4,
        "additional_end_steps": {"schema_version": 1, "turn_sequence": 4, "entered": [0], "pending": [1, 2]}
    }))
    .unwrap();
    let e1 = serde_json::to_value(end_state.advance().unwrap()).unwrap();
    assert_eq!(e1["entry"]["step"], "end_step");
    assert_eq!(e1["schedule"]["additional_end_steps"]["entered"], json!([0, 1]));
    end_state = serde_json::from_value(e1["schedule"].clone()).unwrap();
    let e2 = serde_json::to_value(end_state.advance().unwrap()).unwrap();
    assert_eq!(e2["entry"]["step"], "end_step");
    assert_eq!(e2["schedule"]["additional_end_steps"]["pending"], json!([]));
    end_state = serde_json::from_value(e2["schedule"].clone()).unwrap();
    let e3 = serde_json::to_value(end_state.advance().unwrap()).unwrap();
    assert_eq!(e3["entry"]["step"], "cleanup");

    for bad in [
        json!({"schema_version": 2, "turn_sequence": 4, "entered": [0], "pending": [1]}),
        json!({"schema_version": 1, "turn_sequence": 3, "entered": [0], "pending": [1]}),
        json!({"schema_version": 1, "turn_sequence": 4, "entered": [1], "pending": [0]}),
        json!({"schema_version": 1, "turn_sequence": 4, "entered": [0], "pending": [2]}),
        json!({"schema_version": 1, "turn_sequence": 4, "entered": [0], "pending": []}),
    ] {
        let invalid: TurnAdvanceState = serde_json::from_value(json!({
            "phase": "ending", "step": "end_step", "phase_index": 10, "turn_sequence": 4,
            "additional_end_steps": bad
        }))
        .unwrap();
        assert!(invalid.advance().is_err());
    }
}

#[test]
fn first_strike_damage_and_inserted_beginning_steps_advance_and_hide_annotations() {
    let mut fs_state: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "combat", "step": "combat_damage", "phase_index": 7, "turn_sequence": 3,
        "combat": {"first_strike_step": true, "damage_step_index": 0}
    }))
    .unwrap();
    let first = serde_json::to_value(fs_state.advance().unwrap()).unwrap();
    assert_eq!(first["entry"]["step"], "combat_damage");
    assert_eq!(first["schedule"]["combat"]["damage_step_index"], 1);
    fs_state = serde_json::from_value(first["schedule"].clone()).unwrap();
    let second = serde_json::to_value(fs_state.advance().unwrap()).unwrap();
    assert_eq!(second["entry"]["step"], "end_combat");

    let upkeep: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "beginning", "step": "upkeep", "phase_index": 1, "turn_sequence": 3,
        "upkeep_completed": false
    }))
    .unwrap();
    let after_upkeep = serde_json::to_value(upkeep.advance().unwrap()).unwrap();
    assert_eq!(after_upkeep["schedule"]["upkeep_completed"], true);

    let inserted: TurnAdvanceState = serde_json::from_value(json!({
        "phase": "precombat_main", "step": "main", "phase_index": 3, "turn_sequence": 4,
        "annotations": [{"kind": "turn.insert_steps", "turn": 4, "anchor": "precombat_main",
                         "entered": false, "pending": ["upkeep", "draw"]}]
    }))
    .unwrap();
    let plan = serde_json::to_value(inserted.advance().unwrap()).unwrap();
    assert_eq!(plan["entry"]["phase"], "beginning");
    assert_eq!(plan["entry"]["step"], "upkeep");
    assert!(plan["schedule"].get("annotations").is_none());
}

#[test]
fn step_skips_turn_order_reversal_and_inactive_seats_advance_cleanly() {
    use _quorune_rules_native::priority::PriorityFollowup;
    use null_priority_game_api::{
        GameRecordDirectory, PriorityWindow, StepEntryPreparation, prepare_step_entry,
    };

    let make_cp = |state: &Value| {
        let root = tempfile::tempdir().unwrap();
        let game = state["game_id"].as_str().unwrap();
        let dir = root.path().join(game);
        fs::create_dir_all(&dir).unwrap();
        let hash: String =
            ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(state).unwrap())
                .as_ref()
                .iter()
                .map(|byte| format!("{byte:02x}"))
                .collect();
        fs::write(
            dir.join("manifest.json"),
            json!({"schema_version": 3, "game_id": game, "final_state_hash": hash}).to_string(),
        )
        .unwrap();
        fs::write(
            dir.join("checkpoint.json"),
            json!({"schema_version": 3, "kind": "authoritative-checkpoint", "state_hash": hash, "state": state})
                .to_string(),
        )
        .unwrap();
        GameRecordDirectory::open(root.path(), game)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap()
    };

    // Turn skips reject duplicate entries for the same player.
    let dup_turn_skip = json!({
        "game_id": "turn-sched-001", "revision": 1, "turn_sequence": 2, "event_sequence": 5,
        "phase": "beginning", "step": "untap", "phase_index": 0, "active_player": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": [],
        "scheduled_turn_skips": [
            {"grant_id": "t1", "player": "B", "turn_sequence": null, "spec": {"boundary": "turn", "scope": "next", "count": 1}},
            {"grant_id": "t2", "player": "B", "turn_sequence": null, "spec": {"boundary": "turn", "scope": "next", "count": 1}}
        ]
    });
    let before = make_cp(&dup_turn_skip);
    let mut draft = before.draft();
    assert!(prepare_step_entry(&before, &mut draft, &[], None).is_err());

    // in_game: false active player bypasses step skip grants and enters cleanly.
    let inactive_draw = json!({
        "game_id": "turn-sched-001", "revision": 1, "turn_sequence": 2, "event_sequence": 5,
        "phase": "beginning", "step": "draw", "phase_index": 2, "active_player": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": false}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": [],
        "scheduled_turn_skips": [
            {"grant_id": "d1", "player": "A", "turn_sequence": null, "spec": {"boundary": "draw", "scope": "next", "count": 1}}
        ]
    });
    let before_inactive = make_cp(&inactive_draw);
    let mut draft_inactive = before_inactive.draft();
    assert!(matches!(
        prepare_step_entry(&before_inactive, &mut draft_inactive, &[], None).unwrap(),
        StepEntryPreparation::Enter(_)
    ));

    // Turn order reversals skip in_game: false seats (odd reverses, even restores).
    for (reversals, expected_next) in [(1_u64, "D"), (2, "C"), (3, "D")] {
        let state = json!({
            "game_id": "turn-sched-001", "revision": 1, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "B",
            "players": {"A": {"in_game": false}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
            "priority_passes": [], "stack": [], "action_opportunities": [],
            "turn_direction": {"version": 1, "reversals": reversals}
        });
        let cp = make_cp(&state);
        let mut window = PriorityWindow::from_checkpoint(&cp).unwrap();
        assert_eq!(
            window.pass("B", false).unwrap().followup,
            PriorityFollowup::GivePriority(expected_next.into())
        );
    }
}
