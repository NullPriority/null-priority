#![cfg(feature = "native-game")]

//! Independent unit tests for the 21 `turns` continuation fields covering
//! strict decoding, `apply_to_draft` restoration of dropped/mutated fields,
//! cold reopen round-trips, explicit `Unsupported` rejections for missing
//! `rules-runtime` core features, malformed rejections, and rollback-on-error.

use std::io::ErrorKind;

use _np_rules_native::game::scheduler::{Direction, Step};
use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{apply_to_draft, check_core_support, verify_round_trip};
use super::read::{TurnsAdmissionInput, read_turns};

const GAME_ID: &str = "game-turns-test-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn base_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 5,
        "events": [],
        "capabilities": {},
        "turn_order": ["p1", "p2", "p3"],
        "active_player": "p2",
        "turn_sequence": 4,
        "phase": "beginning",
        "step": "upkeep",
        "phase_index": 1,
        "current_turn": {
            "turn_id": "normal-4",
            "player": "p2",
            "created_sequence": 3
        },
        "last_normal_turn_player": "p2",
        "extra_turns": [
            {
                "turn_id": "extra-1",
                "player": "p3",
                "source": "stack:10/obj:2",
                "created_sequence": 4
            }
        ],
        "turn_direction": {
            "version": 1,
            "reversals": 3
        },
        "turn_history": {
            "schema_version": 1,
            "turn_sequence": 4
        },
        "players": {
            "p1": { "in_game": true, "life": 40, "last_upkeep_timestamp": 12 },
            "p2": { "in_game": true, "life": 40, "last_upkeep_timestamp": 19 },
            "p3": { "in_game": true, "life": 40 }
        }
    })
}

fn read_ok(state: &Value) -> TurnsAdmissionInput {
    read_turns(&verified_from_value(state)).expect("expected valid turns state")
}

#[test]
fn decodes_core_turn_fields_and_reversal_parity() {
    let input = read_ok(&base_state());
    assert_eq!(input.active_player, "p2");
    assert_eq!(input.turn_sequence, 4);
    assert_eq!(input.step, Step::Upkeep);
    assert_eq!(input.phase_index, 1);
    assert_eq!(input.last_normal_turn_player.as_deref(), Some("p2"));
    assert_eq!(input.turn_reversal_count, 3);
    assert_eq!(input.direction(), Direction::Reverse);
    assert_eq!(input.player_last_upkeep_timestamp.get("p1"), Some(&12));
    assert_eq!(input.player_last_upkeep_timestamp.get("p2"), Some(&19));
    assert_eq!(input.player_last_upkeep_timestamp.get("p3"), Some(&0));

    let cur = input.current_turn.as_ref().expect("current_turn present");
    assert_eq!(cur.turn_id, "normal-4");
    assert_eq!(cur.source, None);
    assert_eq!(cur.created_sequence, 3);

    assert_eq!(input.extra_turns.len(), 1);
    assert_eq!(input.extra_turns[0].turn_id, "extra-1");
    assert_eq!(input.extra_turns[0].source.as_deref(), Some("stack:10/obj:2"));
    assert_eq!(input.extra_turns[0].created_sequence, 4);
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields_across_cold_reopen() {
    let state = base_state();
    let expected = read_ok(&state);

    // Mutate and drop fields on a transient draft before restoring.
    let mut mutated = state.clone();
    mutated.as_object_mut().unwrap().remove("current_turn");
    mutated.as_object_mut().unwrap().remove("last_normal_turn_player");
    mutated.as_object_mut().unwrap().remove("extra_turns");
    mutated.as_object_mut().unwrap().remove("turn_direction");
    mutated.as_object_mut().unwrap().remove("turn_history");
    mutated["phase_index"] = json!(99);
    mutated["players"]["p2"]["last_upkeep_timestamp"] = json!(1);
    let mutated_cp = verified_from_value(&mutated);
    let mut draft = mutated_cp.draft();
    apply_to_draft(&expected, &mut draft).expect("apply_to_draft restores fields");
    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen succeeds");
    verify_round_trip(&expected, &reopened).expect("round-trip matches expected");
}

#[test]
fn rejects_unsupported_missing_core_features_explicitly() {
    let mut state = base_state();
    state["next_player_untap_restrictions"] = json!([
        { "schema_version": 1, "player": "p1", "scope": "lands" }
    ]);
    let input = read_ok(&state);
    let err = check_core_support(&input)
        .expect_err("untap restrictions must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let mut step_skip = base_state();
    step_skip["scheduled_turn_skips"] = json!([
        {
            "grant_id": "skip-1",
            "player": "p2",
            "spec": { "boundary": "draw", "scope": "next", "count": 1 },
            "turn_sequence": null
        }
    ]);
    let skip_input = read_ok(&step_skip);
    let err = check_core_support(&skip_input)
        .expect_err("step-level skip must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let mut entry_skip = base_state();
    entry_skip["current_turn"]["skip_steps"] = json!(["draw"]);
    let entry_input = read_ok(&entry_skip);
    let err = check_core_support(&entry_input)
        .expect_err("TurnEntry.skip_steps must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let mut upkeep = base_state();
    upkeep["upkeep_completed"] = json!(true);
    let upkeep_input = read_ok(&upkeep);
    let err = check_core_support(&upkeep_input)
        .expect_err("upkeep_completed must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let mut queue = base_state();
    queue["extra_combat_phases"] = json!(2);
    let queue_input = read_ok(&queue);
    let err = check_core_support(&queue_input)
        .expect_err("inserted combat queue must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
}

#[test]
fn rollback_on_error_leaves_draft_unchanged() {
    let state = base_state();
    let mut invalid_input = read_ok(&state);
    // Inject invalid active player / current_turn mismatch.
    invalid_input.current_turn.as_mut().unwrap().player = "p3".into();

    let cp = verified_from_value(&state);
    let before_hash = cp.state_hash().to_owned();
    let mut draft = cp.draft();
    let err = apply_to_draft(&invalid_input, &mut draft)
        .expect_err("mismatched current_turn.player must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    let encoded = draft.encode().expect("draft remains valid after rollback");
    assert_eq!(encoded.state_hash, before_hash);
}

#[test]
fn rejects_malformed_wire_invariants() {
    // extra_combat_phases: 0
    let mut bad = base_state();
    bad["extra_combat_phases"] = json!(0);
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // extra_combat_phases: null
    let mut bad = base_state();
    bad["extra_combat_phases"] = Value::Null;
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // additional_beginning_phases inactive and empty
    let mut bad = base_state();
    bad["additional_beginning_phases"] = json!({
        "pending": 0,
        "active": false,
        "draws_completed": 0
    });
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // additional_end_steps ordinary un-inserted
    let mut bad = base_state();
    bad["phase"] = json!("ending");
    bad["step"] = json!("end_step");
    bad["additional_end_steps"] = json!({
        "schema_version": 1,
        "turn_sequence": 4,
        "entered": [0],
        "pending": []
    });
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // main_phase_combat_schedule main not following combat
    let mut bad = base_state();
    bad["main_phase_combat_schedule"] = json!({
        "schema_version": 1,
        "after_phase": "precombat_main",
        "turn_sequence": 4,
        "pending": [{ "kind": "main", "grant": null }],
        "engaged": false,
        "combat_grant": null
    });
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // scheduled_turn_skips NEXT with non-null turn_sequence
    let mut bad = base_state();
    bad["scheduled_turn_skips"] = json!([
        {
            "grant_id": "skip-bad",
            "player": "p2",
            "spec": { "boundary": "turn", "scope": "next", "count": 1 },
            "turn_sequence": 4
        }
    ]);
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // next_player_untap_restrictions unsorted seats
    let mut bad = base_state();
    bad["next_player_untap_restrictions"] = json!([
        { "schema_version": 1, "player": "p2", "scope": "lands" },
        { "schema_version": 1, "player": "p1", "scope": "lands" }
    ]);
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // extra_turns[*] with extra: false is contradictory and malformed.
    let mut bad = base_state();
    bad["extra_turns"][0]["extra"] = json!(false);
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // current_turn with extra: true and no source is malformed.
    let mut bad = base_state();
    bad["current_turn"]["extra"] = json!(true);
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);

    // turn_direction reversals: 0
    let mut bad = base_state();
    bad["turn_direction"] = json!({ "version": 1, "reversals": 0 });
    assert_eq!(read_turns(&verified_from_value(&bad)).unwrap_err().kind(), ErrorKind::InvalidData);
}

#[test]
fn accepts_real_stock_current_turn_extra_false_and_upkeep_completed_false() {
    let stock_state = json!({
        "game_id": GAME_ID,
        "revision": 5,
        "events": [],
        "capabilities": {},
        "turn_order": ["A", "B"],
        "active_player": "A",
        "turn_sequence": 1,
        "phase": "precombat_main",
        "step": "main",
        "phase_index": 1,
        "current_turn": {
            "created_sequence": 0,
            "extra": false,
            "player": "A",
            "skip_steps": [],
            "source": null,
            "turn_id": "N1"
        },
        "last_normal_turn_player": "A",
        "extra_turns": [],
        "upkeep_completed": false,
        "turn_history": {
            "schema_version": 1,
            "turn_sequence": 1
        },
        "players": {
            "A": { "in_game": true, "life": 40 },
            "B": { "in_game": true, "life": 40 }
        }
    });

    let cp = verified_from_value(&stock_state);
    let input = read_turns(&cp).expect("stock baseline turn state must admit");
    assert_eq!(input.upkeep_completed, Some(false));
    let cur = input.current_turn.as_ref().expect("current_turn present");
    assert_eq!(cur.extra, Some(false));
    assert_eq!(cur.turn_id, "N1");
    check_core_support(&input)
        .expect("upkeep_completed: false must pass core support gate");

    // Round-trip preserves extra: false and upkeep_completed: false verbatim.
    let mut draft = cp.draft();
    draft.remove("current_turn").expect("drop current_turn");
    draft.remove("upkeep_completed").expect("drop upkeep_completed");
    apply_to_draft(&input, &mut draft).expect("apply_to_draft restores stock turn fields");
    let encoded = draft.encode().expect("encode restored stock draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen succeeds");
    verify_round_trip(&input, &reopened).expect("stock turn round-trip matches");

    // Active extra turn on current_turn with extra: true and source is also accepted.
    let mut extra_cur = stock_state;
    extra_cur["current_turn"]["extra"] = json!(true);
    extra_cur["current_turn"]["source"] = json!("stack:10/obj:2");
    let extra_input = read_ok(&extra_cur);
    assert_eq!(extra_input.current_turn.as_ref().unwrap().extra, Some(true));
    check_core_support(&extra_input).expect("active extra turn with false upkeep passes gate");
}

#[test]
fn rejects_duplicate_skip_steps_unknown_player_and_stale_clocks() {
    let mut dup_skip = base_state();
    dup_skip["current_turn"]["skip_steps"] = json!(["draw", "draw"]);
    assert_eq!(
        read_turns(&verified_from_value(&dup_skip))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut extra_player = base_state();
    extra_player["players"]["p9"] = json!({ "in_game": true, "life": 40 });
    assert_eq!(
        read_turns(&verified_from_value(&extra_player))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut stale_upkeep = base_state();
    stale_upkeep["timestamp_sequence"] = json!(15);
    assert_eq!(
        read_turns(&verified_from_value(&stale_upkeep))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut future_history = base_state();
    future_history["turn_history"]["turn_sequence"] = json!(5);
    assert_eq!(
        read_turns(&verified_from_value(&future_history))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn accepts_whole_turn_skip_and_respects_upkeep_clock_bound() {
    let mut state = base_state();
    state["timestamp_sequence"] = json!(19);
    state["scheduled_turn_skips"] = json!([
        {
            "grant_id": "skip-turn-1",
            "player": "p3",
            "spec": { "boundary": "turn", "scope": "next", "count": 1 },
            "turn_sequence": null
        }
    ]);

    let cp = verified_from_value(&state);
    let input = read_turns(&cp).expect("whole-turn skip with bounded clock admits");
    check_core_support(&input).expect("whole-turn skip passes core support gate");

    let mut draft = cp.draft();
    draft.remove("scheduled_turn_skips").expect("drop skips");
    apply_to_draft(&input, &mut draft).expect("restore whole-turn skip");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen draft");
    verify_round_trip(&input, &reopened).expect("round-trip matches");
}

#[test]
fn apply_to_draft_validate_before_apply_rejects_corrupted_skips_and_history() {
    let state = base_state();
    let cp = verified_from_value(&state);
    let before_hash = cp.state_hash().to_owned();

    let mut bad_rev = read_ok(&state);
    bad_rev.turn_reversal_count = u64::MAX;
    let mut draft = cp.draft();
    assert_eq!(
        apply_to_draft(&bad_rev, &mut draft).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(draft.encode().unwrap().state_hash, before_hash);

    let mut bad_hist = read_ok(&state);
    bad_hist.turn_history.as_mut().unwrap().turn_sequence = 99;
    let mut draft = cp.draft();
    assert_eq!(
        apply_to_draft(&bad_hist, &mut draft).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(draft.encode().unwrap().state_hash, before_hash);

    let mut bad_skip_steps = read_ok(&state);
    bad_skip_steps.current_turn.as_mut().unwrap().skip_steps =
        vec!["upkeep".to_owned(), "upkeep".to_owned()];
    let mut draft = cp.draft();
    assert_eq!(
        apply_to_draft(&bad_skip_steps, &mut draft).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(draft.encode().unwrap().state_hash, before_hash);

    let mut bad_ts_seat = read_ok(&state);
    bad_ts_seat.player_last_upkeep_timestamp.insert("p99".to_owned(), 1);
    let mut draft = cp.draft();
    assert_eq!(
        apply_to_draft(&bad_ts_seat, &mut draft).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(draft.encode().unwrap().state_hash, before_hash);
}
