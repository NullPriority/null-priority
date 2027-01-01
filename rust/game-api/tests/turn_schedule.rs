use null_priority_game_api::{GameRecordDirectory, TurnAdvanceState, VerifiedCheckpoint};
use serde::Deserialize;
use serde_json::{Value, json};
use std::fs;
use std::path::Path;

fn write_checkpoint_dir(root: &Path, state: &Value) {
    let game = state["game_id"].as_str().unwrap();
    let dir = root.join(game);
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
}

fn make_checkpoint(state: &Value) -> VerifiedCheckpoint {
    let root = tempfile::tempdir().unwrap();
    let game = state["game_id"].as_str().unwrap();
    write_checkpoint_dir(root.path(), state);
    GameRecordDirectory::open(root.path(), game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
}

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
    use _np_rules_native::priority::PriorityFollowup;
    use null_priority_game_api::{PriorityWindow, StepEntryPreparation, prepare_step_entry};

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
    let before = make_checkpoint(&dup_turn_skip);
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
    let before_inactive = make_checkpoint(&inactive_draw);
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
        let cp = make_checkpoint(&state);
        let mut window = PriorityWindow::from_checkpoint(&cp).unwrap();
        assert_eq!(
            window.pass("B", false).unwrap().followup,
            PriorityFollowup::GivePriority(expected_next.into())
        );
    }
}

#[test]
fn skipped_steps_departed_seats_and_reopen_reject_bad_markers() {
    use null_priority_game_api::{StepEntryPreparation, StepSkipSource, prepare_step_entry};

    let save_and_reopen = |root: &Path, game_id: &str, encoded: null_priority_game_api::EncodedCheckpoint| {
        let dir = root.join(game_id);
        fs::create_dir_all(&dir).unwrap();
        fs::write(
            dir.join("manifest.json"),
            json!({"schema_version": 3, "game_id": game_id, "final_state_hash": encoded.state_hash})
                .to_string(),
        )
        .unwrap();
        fs::write(dir.join("checkpoint.json"), &encoded.bytes).unwrap();
        GameRecordDirectory::open(root, game_id)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap()
    };

    // Competing draw skips resolve via resume_skip and persist across cold reopen.
    let competing = json!({
        "game_id": "turn-sched-skip-reopen", "revision": 2, "turn_sequence": 3, "event_sequence": 8,
        "phase": "beginning", "step": "upkeep", "phase_index": 2, "active_player": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": [],
        "scheduled_turn_skips": [
            {"grant_id": "draw-skip", "player": "A", "turn_sequence": null, "spec": {"boundary": "draw", "scope": "next", "count": 1}}
        ]
    });
    let root = tempfile::tempdir().unwrap();
    write_checkpoint_dir(root.path(), &competing);
    let before = GameRecordDirectory::open(root.path(), "turn-sched-skip-reopen")
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    let static_skips = [StepSkipSource {
        logical_object_id: "obj-1".into(),
        reference: "Static Skip".into(),
        program_key: "prog-1".into(),
        handler_index: 0,
    }];
    let mut draft = before.draft();
    let held = prepare_step_entry(&before, &mut draft, &static_skips, None).unwrap();
    let StepEntryPreparation::ChooseSkip { chooser, options, .. } = &held else {
        panic!("expected competing skip choice");
    };
    assert_eq!(chooser, "A");
    assert_eq!(options.len(), 2);
    let StepEntryPreparation::Skipped { events } = held
        .resume_skip(&before, &mut draft, &static_skips, "draw-skip")
        .unwrap()
    else {
        panic!("expected applied draw skip");
    };
    assert_eq!(events.len(), 1);
    let reopened = save_and_reopen(root.path(), "turn-sched-skip-reopen", draft.encode().unwrap());
    let mut post_draft = reopened.draft();
    let StepEntryPreparation::Enter(identity) =
        prepare_step_entry(&reopened, &mut post_draft, &[], None).unwrap()
    else {
        panic!("expected precombat_main entry after cold reopen");
    };
    assert_eq!((identity.phase, identity.step), ("precombat_main", "main"));
    assert!(reopened.state_member("scheduled_turn_skips").is_none());

    // Beginning combat entry excludes active, departed, and eliminated seats from defending_players.
    let combat_state = json!({
        "game_id": "turn-sched-departed", "revision": 3, "turn_sequence": 4, "event_sequence": 12,
        "phase": "precombat_main", "step": "main", "phase_index": 4, "active_player": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {"A": {"in_game": true}, "B": {"in_game": false}, "C": {"in_game": false}, "D": {"in_game": true}},
        "eliminated_players": ["C"],
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": []
    });
    let combat_root = tempfile::tempdir().unwrap();
    write_checkpoint_dir(combat_root.path(), &combat_state);
    let combat_before = GameRecordDirectory::open(combat_root.path(), "turn-sched-departed")
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    let mut combat_draft = combat_before.draft();
    let StepEntryPreparation::Enter(combat_id) =
        prepare_step_entry(&combat_before, &mut combat_draft, &[], None).unwrap()
    else {
        panic!("expected beginning_combat entry");
    };
    combat_id
        .apply(&mut combat_draft)
        .unwrap()
        .finish(&mut combat_draft)
        .unwrap();
    let combat_reopened = save_and_reopen(
        combat_root.path(),
        "turn-sched-departed",
        combat_draft.encode().unwrap(),
    );
    let saved_combat: Value =
        serde_json::from_str(combat_reopened.state_member("combat").unwrap().get()).unwrap();
    assert_eq!(saved_combat["defending_players"], json!(["D"]));

    // Skipping first combat marks turn_history as skipped and cancels only matching combat grant.
    let skip_combat = json!({
        "game_id": "turn-sched-skip-combat", "revision": 4, "turn_sequence": 7, "event_sequence": 20,
        "phase": "precombat_main", "step": "main", "phase_index": 4, "active_player": "A",
        "turn_order": ["A", "B"],
        "players": {"A": {"in_game": true}, "B": {"in_game": true}},
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": [],
        "turn_history": {
            "turn_sequence": 7,
            "combat_phase_history_version": 1,
            "combat_phases_begun": 0,
            "first_combat_progress": "pending"
        },
        "main_phase_extra_combats": {
            "schema_version": 1, "after_phase": "precombat_main", "turn_sequence": 7,
            "pending": [], "engaged": true, "combat_grant": "grant-1"
        },
        "delayed_triggers": [
            {"active": true, "condition": {"main_phase_combat_grant": "grant-1"}},
            {"active": true, "condition": {"main_phase_combat_grant": "grant-2"}}
        ],
        "scheduled_turn_skips": [
            {"grant_id": "skip-c", "player": "A", "turn_sequence": null, "spec": {"boundary": "combat", "scope": "next", "count": 1}}
        ]
    });
    let sc_before = make_checkpoint(&skip_combat);
    let mut sc_draft = sc_before.draft();
    assert!(matches!(
        prepare_step_entry(&sc_before, &mut sc_draft, &[], None).unwrap(),
        StepEntryPreparation::Skipped { .. }
    ));
    let sc_after: Value = serde_json::from_slice(&sc_draft.encode().unwrap().bytes).unwrap();
    assert_eq!(sc_after["state"]["turn_history"]["first_combat_progress"], "skipped");
    assert_eq!(sc_after["state"]["delayed_triggers"][0]["active"], false);
    assert_eq!(sc_after["state"]["delayed_triggers"][1]["active"], true);

    // Malformed skip and departure markers fail closed.
    for bad_grants in [
        json!([
            {"grant_id": "dup", "player": "A", "turn_sequence": null, "spec": {"boundary": "draw", "scope": "next", "count": 1}},
            {"grant_id": "dup", "player": "B", "turn_sequence": null, "spec": {"boundary": "draw", "scope": "next", "count": 1}}
        ]),
        json!([
            {"grant_id": "zero", "player": "A", "turn_sequence": null, "spec": {"boundary": "draw", "scope": "next", "count": 0}}
        ]),
        json!([
            {"grant_id": "bad-main", "player": "A", "turn_sequence": null, "spec": {"boundary": "main", "scope": "next", "count": 1}}
        ]),
        json!([
            {"grant_id": "wrong-turn", "player": "A", "turn_sequence": 1, "spec": {"boundary": "combat", "scope": "this_turn", "count": 1}}
        ]),
    ] {
        let mut bad = competing.clone();
        bad["scheduled_turn_skips"] = bad_grants;
        let cp = make_checkpoint(&bad);
        let mut d = cp.draft();
        assert!(prepare_step_entry(&cp, &mut d, &[], None).is_err());
    }
    let mut contradictory = combat_state;
    contradictory["players"]["A"]["in_game"] = json!(true);
    contradictory["eliminated_players"] = json!(["A"]);
    let cp = make_checkpoint(&contradictory);
    let mut d = cp.draft();
    assert!(prepare_step_entry(&cp, &mut d, &[], None).is_err());
}

#[cfg(feature = "native-game")]
mod native_turn_schedule_tests {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog,
        ManaColor, ManaCost, ManaOutput, Operation, TargetRequirement,
    };
    use _np_rules_native::game::events::EventKind;
    use _np_rules_native::game::scheduler::{
        self, DelayedCleanupKind, ScheduledEndCleanupQueue, SchedulerEvent, Step,
    };
    use _np_rules_native::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, ObjectRef, SeatId, Snapshot,
        Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Transition, Viewer,
    };
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    const MOUNTAIN: &str = "88000000-0000-0000-0000-000000000001";
    const EXTRA_TURN: &str = "88000000-0000-0000-0000-000000000002";
    const TOK_EOC_SAC: &str = "88000000-0000-0000-0000-000000000011";
    const TOK_EOC_EXILE: &str = "88000000-0000-0000-0000-000000000012";
    const DASH_CARD: &str = "88000000-0000-0000-0000-000000000013";
    const BLITZ_CARD: &str = "88000000-0000-0000-0000-000000000014";
    const WARP_CARD: &str = "88000000-0000-0000-0000-000000000015";
    const TOK_END_SAC: &str = "88000000-0000-0000-0000-000000000016";
    const TOK_END_EXILE: &str = "88000000-0000-0000-0000-000000000017";
    const LATER_TOK: &str = "88000000-0000-0000-0000-000000000018";

    fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                bytes.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, value)) in fields.into_iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    serde_json::to_writer(&mut *bytes, key).unwrap();
                    bytes.push(b':');
                    write_canonical(value, bytes);
                }
                bytes.push(b'}');
            }
            Value::Array(values) => {
                bytes.push(b'[');
                for (index, value) in values.iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    write_canonical(value, bytes);
                }
                bytes.push(b']');
            }
            _ => serde_json::to_writer(bytes, value).unwrap(),
        }
    }

    fn canonical_sha256(value: &Value, omitted_field: &str) -> String {
        let mut payload = value.clone();
        if !omitted_field.is_empty() {
            payload.as_object_mut().unwrap().remove(omitted_field);
        }
        let mut bytes = Vec::new();
        write_canonical(&payload, &mut bytes);
        digest(&SHA256, &bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }

    fn pin() -> String {
        "4".repeat(64)
    }

    fn provenance() -> CardProvenance {
        let hash = pin();
        CardProvenance {
            oracle_source_hash: hash.clone(),
            rulings_source_hash: hash.clone(),
            card_program_fingerprint: hash,
            commander_legal: true,
        }
    }

    fn spell_ability(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn creature_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(id, Vec::new(), Vec::new())],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn mountain_def() -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[ManaColor::Red.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: MOUNTAIN.into(),
            name: "Mountain".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Mountain".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::Red],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{MOUNTAIN}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn extra_turn_def() -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: EXTRA_TURN.into(),
            name: "Grant Extra Turn".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                EXTRA_TURN,
                vec![TargetRequirement::Player],
                vec![Operation::ExtraTurn {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Arc<Catalog> {
        let hash = pin();
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_card_rows = raw_cards.as_array().unwrap();
        let mut slot_cards = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(raw_card_rows) {
            let raw_abilities = raw_card["abilities"].as_array().unwrap();
            let mut slots = Vec::new();
            for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": canonical_sha256(raw_ability, "")
                    }
                }));
            }
            slot_cards.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": hash,
                "implicit_permanent_spell": false,
                "slots": slots
            }));
        }
        let mut source_slots = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": slot_cards
        });
        source_slots["receipt_sha256"] = canonical_sha256(&source_slots, "receipt_sha256").into();
        let programs: Vec<_> = cards
            .iter()
            .map(|card| json!([card.id, card.source.card_program_fingerprint]))
            .collect();
        let card_programs_sha256 = canonical_sha256(
            &json!({ "profile": "commander_review", "programs": programs }),
            "",
        );
        let mut pack = json!({
            "schema_version": 6,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v54",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": hash,
                "oracle_source_sha256": hash,
                "rulings_source_sha256": hash,
                "capability_registry_fingerprint": hash,
                "capability_evidence_fingerprint": hash,
                "authoring_inputs_sha256": hash,
                "producer_extension_sha256": hash,
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256
                }
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": [],
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn game_with(catalog: Arc<Catalog>, seats: usize, cards: Vec<FixtureCard>) -> Game {
        let labels = ["A", "B", "C", "D"];
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "turn-schedule-v6-live".into(),
                seed: 515,
                first_player: A,
                config: GameConfig::default(),
                players: (0..seats)
                    .map(|i| FixturePlayer {
                        label: labels[i].into(),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap()
    }

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Transition {
        let actor = game.decision_owner().expect("live pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        })
        .unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit_matching(game, |action| *action == Action::Pass, Vec::new())
    }

    fn pass_round(game: &mut Game, seats: &[SeatId]) -> Transition {
        let mut last = None;
        for &seat in seats {
            assert_eq!(game.decision_owner(), Some(seat));
            last = Some(pass(game));
        }
        last.unwrap()
    }

    fn advance_until(game: &mut Game, stop: impl Fn(u64, Step) -> bool) {
        for _ in 0..160 {
            let turn = game.observe(Viewer::Spectator).unwrap().turn;
            if stop(turn.number, turn.step) {
                return;
            }
            submit_matching(
                game,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            );
        }
        panic!("did not reach target step");
    }

    fn find_ref(game: &Game, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|c| c.owner == owner && c.zone == zone && c.definition == definition)
            .unwrap()
            .reference()
    }

    fn in_zone(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> bool {
        let obs = game.observe(Viewer::Seat(seat)).unwrap();
        let pv = obs.player(seat).unwrap();
        let cards = match zone {
            Zone::Battlefield => &pv.battlefield,
            Zone::Hand => &pv.hand,
            Zone::Graveyard => &pv.graveyard,
            Zone::Exile => &pv.exile,
            other => panic!("unexpected zone check: {other:?}"),
        };
        cards
            .iter()
            .any(|card| card.definition.as_deref() == Some(definition))
    }

    fn try_restore_json(catalog: &Arc<Catalog>, raw: &Value) -> bool {
        serde_json::from_value::<Snapshot>(raw.clone())
            .ok()
            .and_then(|snapshot| Game::restore(catalog.clone(), snapshot).ok())
            .is_some()
    }

    fn restore_json(catalog: &Arc<Catalog>, raw: &Value) -> Game {
        let snapshot: Snapshot = serde_json::from_value(raw.clone()).unwrap();
        Game::restore(catalog.clone(), snapshot).unwrap()
    }

    fn cleanup_entry(id: u64, object: ObjectRef, controller: u16, due_turn: u64, kind: &str) -> Value {
        json!({
            "id": id,
            "object": {"id": object.id.0, "incarnation": object.incarnation},
            "controller": controller,
            "due_turn": due_turn,
            "kind": kind
        })
    }

    #[test]
    fn native_end_cleanups_survive_cold_reopen_and_fire_at_exact_step() {
        let catalog = fixture_catalog_v6(vec![
            mountain_def(),
            creature_def(TOK_EOC_SAC, "Token EoC Sac"),
            creature_def(TOK_EOC_EXILE, "Token EoC Exile"),
            creature_def(DASH_CARD, "Dash Runner"),
            creature_def(BLITZ_CARD, "Blitz Raider"),
            creature_def(WARP_CARD, "Warp Wanderer"),
            creature_def(TOK_END_SAC, "Token End Sac"),
            creature_def(TOK_END_EXILE, "Token End Exile"),
            creature_def(LATER_TOK, "Later Turn Token"),
        ]);
        let mut cards = vec![
            card(TOK_EOC_SAC, A, Zone::Battlefield),
            card(TOK_EOC_EXILE, A, Zone::Battlefield),
            card(DASH_CARD, A, Zone::Battlefield),
            card(BLITZ_CARD, A, Zone::Battlefield),
            card(WARP_CARD, A, Zone::Battlefield),
            card(TOK_END_SAC, A, Zone::Battlefield),
            card(TOK_END_EXILE, A, Zone::Battlefield),
            card(LATER_TOK, A, Zone::Battlefield),
        ];
        for seat in [A, B] {
            cards.extend(std::iter::repeat_n(card(MOUNTAIN, seat, Zone::Library), 6));
        }
        let game = game_with(catalog.clone(), 2, cards);
        let warp_ref = find_ref(&game, A, Zone::Battlefield, WARP_CARD);
        let entries = vec![
            cleanup_entry(1, find_ref(&game, A, Zone::Battlefield, TOK_EOC_SAC), 0, 1, "token_sacrifice_at_end_of_combat"),
            cleanup_entry(2, find_ref(&game, A, Zone::Battlefield, TOK_EOC_EXILE), 0, 1, "token_exile_at_end_of_combat"),
            cleanup_entry(3, find_ref(&game, A, Zone::Battlefield, DASH_CARD), 0, 1, "dash_return_to_hand"),
            cleanup_entry(4, find_ref(&game, A, Zone::Battlefield, BLITZ_CARD), 0, 1, "blitz_sacrifice"),
            cleanup_entry(5, warp_ref, 0, 1, "warp_exile"),
            cleanup_entry(6, find_ref(&game, A, Zone::Battlefield, TOK_END_SAC), 0, 1, "token_sacrifice_at_end_step"),
            cleanup_entry(7, find_ref(&game, A, Zone::Battlefield, TOK_END_EXILE), 0, 1, "token_exile_at_end_step"),
            cleanup_entry(8, find_ref(&game, A, Zone::Battlefield, LATER_TOK), 0, 2, "token_exile_at_end_step"),
        ];
        let mut wire = serde_json::to_value(game.snapshot()).unwrap();
        wire["state"]["scheduler"]["end_cleanups"] = json!({"next_id": 8, "entries": entries});

        // Cold reopen before combat preserves all 8 queued entries.
        let saved_initial = serde_json::to_vec(&wire).unwrap();
        let mut reopened = restore_json(&catalog, &serde_json::from_slice(&saved_initial).unwrap());
        let after_reopen = serde_json::to_value(reopened.snapshot()).unwrap();
        assert_eq!(after_reopen["state"]["scheduler"]["end_cleanups"]["entries"].as_array().unwrap().len(), 8);

        // EndCombat fires only the two end-of-combat entries.
        advance_until(&mut reopened, |turn, step| turn == 1 && step == Step::EndCombat);
        assert!(in_zone(&reopened, A, Zone::Graveyard, TOK_EOC_SAC));
        assert!(in_zone(&reopened, A, Zone::Exile, TOK_EOC_EXILE));
        for def in [DASH_CARD, BLITZ_CARD, WARP_CARD, TOK_END_SAC, TOK_END_EXILE, LATER_TOK] {
            assert!(in_zone(&reopened, A, Zone::Battlefield, def), "{def} fired too early");
        }
        let saved_eoc = serde_json::to_vec(&reopened.snapshot()).unwrap();
        let eoc_wire: Value = serde_json::from_slice(&saved_eoc).unwrap();
        let eoc_ids: Vec<u64> = eoc_wire["state"]["scheduler"]["end_cleanups"]["entries"]
            .as_array()
            .unwrap()
            .iter()
            .map(|e| e["id"].as_u64().unwrap())
            .collect();
        assert_eq!(eoc_ids, vec![3, 4, 5, 6, 7, 8]);

        // Cold reopen after EndCombat, then advance to turn 1 End step.
        let mut reopened_after_eoc = restore_json(&catalog, &eoc_wire);
        advance_until(&mut reopened_after_eoc, |turn, step| turn == 1 && step == Step::End);
        assert!(in_zone(&reopened_after_eoc, A, Zone::Hand, DASH_CARD));
        assert!(in_zone(&reopened_after_eoc, A, Zone::Graveyard, BLITZ_CARD));
        assert!(in_zone(&reopened_after_eoc, A, Zone::Graveyard, TOK_END_SAC));
        assert!(in_zone(&reopened_after_eoc, A, Zone::Exile, WARP_CARD));
        assert!(in_zone(&reopened_after_eoc, A, Zone::Exile, TOK_END_EXILE));
        assert!(in_zone(&reopened_after_eoc, A, Zone::Battlefield, LATER_TOK));

        let end_wire = serde_json::to_value(reopened_after_eoc.snapshot()).unwrap();
        let warp_key = warp_ref.id.0.to_string();
        let designations = end_wire["state"]["play_permissions"]["exile_designations"]
            .as_object()
            .expect("warp designation recorded");
        assert_eq!(designations.get(&warp_key).unwrap()["kind"], json!("warp"));
        assert_eq!(designations.len(), 1);
        let remaining_ids: Vec<u64> = end_wire["state"]["scheduler"]["end_cleanups"]["entries"]
            .as_array()
            .unwrap()
            .iter()
            .map(|e| e["id"].as_u64().unwrap())
            .collect();
        assert_eq!(remaining_ids, vec![8]);

        // Cold reopen preserves turn-2 token cleanup and fires it only on turn 2 End.
        let saved_end = serde_json::to_vec(&end_wire).unwrap();
        let mut reopened_turn2 = restore_json(&catalog, &serde_json::from_slice(&saved_end).unwrap());
        advance_until(&mut reopened_turn2, |turn, step| turn == 2 && step == Step::End);
        assert!(in_zone(&reopened_turn2, A, Zone::Exile, LATER_TOK));
        let final_wire = serde_json::to_value(reopened_turn2.snapshot()).unwrap();
        assert!(final_wire["state"]["scheduler"].get("end_cleanups").is_none());
    }

    #[test]
    fn native_extra_turns_departed_seat_cleanups_and_malformed_markers() {
        // Extra turns run newest-first across save and cold reopen.
        let extra_catalog = fixture_catalog_v6(vec![extra_turn_def(), mountain_def()]);
        let mut extra_cards = vec![
            card(EXTRA_TURN, A, Zone::Hand),
            card(EXTRA_TURN, A, Zone::Hand),
            card(MOUNTAIN, A, Zone::Battlefield),
            card(MOUNTAIN, A, Zone::Battlefield),
        ];
        for seat in [A, B, C] {
            extra_cards.extend(std::iter::repeat_n(card(MOUNTAIN, seat, Zone::Library), 6));
        }
        let mut extra_game = game_with(extra_catalog.clone(), 3, extra_cards);
        for target in [B, C] {
            let land = extra_game
                .trusted_state()
                .cards()
                .find(|c| c.owner == A && c.zone == Zone::Battlefield && !c.tapped)
                .unwrap()
                .reference();
            submit_matching(
                &mut extra_game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                Vec::new(),
            );
            let spell = find_ref(&extra_game, A, Zone::Hand, EXTRA_TURN);
            submit_matching(
                &mut extra_game,
                |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: target },
                    }],
                }],
            );
            pass_round(&mut extra_game, &[A, B, C]);
        }
        let saved_extra = serde_json::to_vec(&extra_game.snapshot()).unwrap();
        let mut reopened_extra =
            restore_json(&extra_catalog, &serde_json::from_slice(&saved_extra).unwrap());
        let queued: Vec<_> = scheduler::extra_turns(reopened_extra.trusted_state())
            .map(|entry| entry.player)
            .collect();
        assert_eq!(queued, vec![C, B]);
        assert_eq!(scheduler::last_normal_turn_player(reopened_extra.trusted_state()), Some(A));
        let mut begun = Vec::new();
        for _ in 0..150 {
            let tr = pass(&mut reopened_extra);
            for event in tr.events {
                if let EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) = event.kind {
                    begun.push((active, number));
                }
            }
            if begun.len() == 4 {
                break;
            }
        }
        assert_eq!(begun, vec![(C, 2), (B, 3), (B, 4), (C, 5)]);

        // Departed seat concession retires its queued end_cleanup without disturbing live seat cleanups.
        let catalog = fixture_catalog_v6(vec![
            mountain_def(),
            creature_def(DASH_CARD, "Dash Runner"),
            creature_def(BLITZ_CARD, "Blitz Raider"),
        ]);
        let mut cards = vec![
            card(DASH_CARD, A, Zone::Battlefield),
            card(BLITZ_CARD, B, Zone::Battlefield),
        ];
        for seat in [A, B, C] {
            cards.extend(std::iter::repeat_n(card(MOUNTAIN, seat, Zone::Library), 4));
        }
        let game = game_with(catalog.clone(), 3, cards);
        let dash_ref = find_ref(&game, A, Zone::Battlefield, DASH_CARD);
        let blitz_ref = find_ref(&game, B, Zone::Battlefield, BLITZ_CARD);
        let mut base_wire = serde_json::to_value(game.snapshot()).unwrap();
        base_wire["state"]["scheduler"]["end_cleanups"] = json!({
            "next_id": 2,
            "entries": [
                cleanup_entry(1, dash_ref, 0, 1, "dash_return_to_hand"),
                cleanup_entry(2, blitz_ref, 1, 1, "blitz_sacrifice")
            ]
        });
        let mut pod = restore_json(&catalog, &base_wire);
        pass(&mut pod);
        assert_eq!(pod.decision_owner(), Some(B));
        submit_matching(
            &mut pod,
            |action| *action == Action::Concede,
            vec![ChoiceInput {
                slot: "concede".into(),
                values: vec![ChoiceValue::Option { id: "confirm".into() }],
            }],
        );
        assert!(!pod.trusted_state().player(B).unwrap().in_game);
        let saved_after_concede = serde_json::to_vec(&pod.snapshot()).unwrap();
        let concede_wire: Value = serde_json::from_slice(&saved_after_concede).unwrap();
        let remaining = concede_wire["state"]["scheduler"]["end_cleanups"]["entries"]
            .as_array()
            .unwrap();
        assert_eq!(remaining.len(), 1);
        assert_eq!(remaining[0]["id"], json!(1));
        let mut reopened_pod = restore_json(&catalog, &concede_wire);
        advance_until(&mut reopened_pod, |turn, step| turn == 1 && step == Step::End);
        assert!(in_zone(&reopened_pod, A, Zone::Hand, DASH_CARD));
        let drained_wire = serde_json::to_value(reopened_pod.snapshot()).unwrap();
        assert!(drained_wire["state"]["scheduler"].get("end_cleanups").is_none());

        // Malformed end_cleanups and turn_agenda markers fail closed on restore.
        let bad_cases = [
            json!({"next_id": 1, "entries": [cleanup_entry(0, dash_ref, 0, 1, "dash_return_to_hand")]}),
            json!({"next_id": 1, "entries": [cleanup_entry(2, dash_ref, 0, 1, "dash_return_to_hand")]}),
            json!({"next_id": 2, "entries": [
                cleanup_entry(1, dash_ref, 0, 1, "dash_return_to_hand"),
                cleanup_entry(1, blitz_ref, 0, 1, "blitz_sacrifice")
            ]}),
            json!({"next_id": 2, "entries": [
                cleanup_entry(2, dash_ref, 0, 1, "dash_return_to_hand"),
                cleanup_entry(1, blitz_ref, 0, 1, "blitz_sacrifice")
            ]}),
            json!({"next_id": 1, "entries": [cleanup_entry(1, dash_ref, 0, 0, "dash_return_to_hand")]}),
            json!({"next_id": 1, "entries": [cleanup_entry(1, dash_ref, 99, 1, "dash_return_to_hand")]}),
            json!({"next_id": 1, "entries": [{
                "id": 1,
                "object": {"id": dash_ref.id.0, "incarnation": dash_ref.incarnation},
                "controller": 0,
                "due_turn": 1,
                "kind": "dash_return_to_hand",
                "source": {"stack": 0, "object": null, "instruction": {"root": 0, "children": []}}
            }]}),
            json!({"next_id": 1, "entries": [cleanup_entry(1, dash_ref, 0, 1, "bogus_cleanup")]}),
            json!({"next_id": 1, "unexpected": true, "entries": []}),
        ];
        for bad in bad_cases {
            let mut candidate = base_wire.clone();
            candidate["state"]["scheduler"]["end_cleanups"] = bad;
            assert!(!try_restore_json(&catalog, &candidate), "malformed end_cleanups accepted");
        }
        let mut bad_agenda = base_wire;
        bad_agenda["state"]["scheduler"]["turn_agenda"]["extra"] = json!([{
            "id": {"kind": "extra", "id": 1},
            "player": 99,
            "created_sequence": 1,
            "source": {"stack": 1, "object": null, "instruction": {"root": 0, "children": []}},
            "grant_event": 9999
        }]);
        assert!(!try_restore_json(&catalog, &bad_agenda), "malformed turn_agenda accepted");

        // Direct ScheduledEndCleanupQueue check verifies non-live seats are skipped during drain.
        let mut queue = ScheduledEndCleanupQueue::default();
        let o1 = ObjectRef { id: ObjectId(1), incarnation: 1 };
        let o2 = ObjectRef { id: ObjectId(2), incarnation: 1 };
        queue.schedule(o1, A, 1, DelayedCleanupKind::DashReturnToHand, None, |_| true).unwrap();
        let b_id = queue.schedule(o2, B, 1, DelayedCleanupKind::BlitzSacrifice, None, |_| true).unwrap();
        assert!(queue.validate(|seat| matches!(seat, A | B)).is_ok());
        assert_eq!(queue.retire_owner(B), vec![b_id]);
        assert!(queue.drain_due_for_step(Step::EndCombat, 1, |seat| seat == A).is_empty());
        let drained = queue.drain_due_for_step(Step::End, 1, |seat| seat == A);
        assert_eq!(drained.len(), 1);
        assert_eq!(drained[0].object, o1);
        assert!(queue.is_empty());
    }
}
