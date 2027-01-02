#![cfg(feature = "native-game")]

//! Independent unit tests for the 7 `schedule` legacy version markers:
//! - `priority_concession_stabilization_version`
//! - `elimination_event_publication_version`
//! - `post_resolution_priority_version`
//! - `departed_turn_boundary_version`
//! - `GameConfig.priority_special_actions_version`
//! - `GameConfig.mulligan_bottom_on_keep_version`
//! - `GameConfig.opening_draw_step_version`
//!
//! Covers full current round-trip, 4->2 survivor pods preserving original
//! `roster_len == 4`, `config`, and markers, departed-seat priority rejection,
//! explicit `null` strictness on the 6 null-strict markers plus manifest `null`
//! rejection on `departed_turn_boundary_version`, companion seat validation
//! (`priority_concession_resume_from` and `post_resolution_priority_seat`),
//! behavioral helpers (`extra_q_filters_departed`, `special_actions_enabled`,
//! `omits_opening_draw_step`, `publishes_elimination_snapshot`), Vanguard
//! `mulligan_bottom_on_keep_version: 1` round-trip, wrong types, unsupported
//! versions, manifest parity, and rollback-unchanged guarantees.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::read::{
    BinaryVersion, DepartedTurnVersion, ScheduleAdmissionInput, read_schedule,
};
use super::write::{
    apply_to_draft, extra_q_filters_departed, from_verified, omits_opening_draw_step,
    publishes_elimination_snapshot, special_actions_enabled, verify_round_trip,
};

const GAME_ID: &str = "game-schedule-test-001";

const SIX_NULL_STRICT_STATE_MARKERS: &[&str] = &[
    "priority_concession_stabilization_version",
    "elimination_event_publication_version",
    "post_resolution_priority_version",
];

const SIX_NULL_STRICT_CONFIG_MARKERS: &[&str] = &[
    "priority_special_actions_version",
    "mulligan_bottom_on_keep_version",
    "opening_draw_step_version",
];

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn raw_config_map(state: &Value) -> BTreeMap<String, Value> {
    state["config"]
        .as_object()
        .expect("state.config must be an object")
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect()
}

fn raw_config_from_verified(verified: &VerifiedCheckpoint) -> BTreeMap<String, Box<RawValue>> {
    let raw = verified
        .state_member("config")
        .expect("test state has config object");
    serde_json::from_str(raw.get()).expect("valid raw config map")
}

fn raw_config_from_value_map(config: &BTreeMap<String, Value>) -> BTreeMap<String, Box<RawValue>> {
    config
        .iter()
        .map(|(k, v)| {
            (
                k.clone(),
                serde_json::value::to_raw_value(v).expect("serialize config value"),
            )
        })
        .collect()
}

fn read_schedule_admission(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> std::io::Result<ScheduleAdmissionInput> {
    let config_raw = raw_config_from_verified(verified);
    read_schedule(verified, &config_raw, manifest_format)
}

fn full_current_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 12,
        "events": [],
        "capabilities": {},
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": 1,
        "turn_order": ["p1", "p2", "p3", "p4"],
        "eliminated_players": [],
        "priority_player": "p1",
        "priority_passes": [],
        "priority_epoch": 3,
        "players": {
            "p1": { "in_game": true, "life": 40 },
            "p2": { "in_game": true, "life": 40 },
            "p3": { "in_game": true, "life": 40 },
            "p4": { "in_game": true, "life": 40 }
        },
        "config": {
            "format_name": "commander",
            "profile": "commander_pod",
            "max_players": 4,
            "priority_special_actions_version": 1,
            "mulligan_bottom_on_keep_version": 1,
            "opening_draw_step_version": 1
        }
    })
}

fn full_current_manifest() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": 1,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }))
}

fn pod_4_to_2_state() -> Value {
    let mut state = full_current_state();
    let obj = state.as_object_mut().expect("state object");
    obj.insert("eliminated_players".to_owned(), json!(["p2", "p4"]));
    obj.insert("priority_player".to_owned(), json!("p3"));
    obj.insert("priority_passes".to_owned(), json!(["p1"]));
    obj.insert("priority_concession_resume_from".to_owned(), json!("p2"));
    obj.insert("post_resolution_priority_seat".to_owned(), json!("p3"));
    obj.insert(
        "players".to_owned(),
        json!({
            "p1": { "in_game": true, "life": 31 },
            "p2": { "in_game": false, "life": 0, "departed_life": 14 },
            "p3": { "in_game": true, "life": 28 },
            "p4": { "in_game": false, "life": 0, "departed_life": 7 }
        }),
    );
    state
}

fn legacy_absent_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "turn_order": ["p1", "p2"],
        "eliminated_players": [],
        "priority_player": "p1",
        "priority_passes": [],
        "priority_epoch": 0,
        "players": {
            "p1": { "in_game": true, "life": 20 },
            "p2": { "in_game": true, "life": 20 }
        },
        "config": {
            "format_name": "standard",
            "max_players": 2
        }
    })
}

fn encode_and_reopen(
    verified: &VerifiedCheckpoint,
    admission: &ScheduleAdmissionInput,
    config: &mut BTreeMap<String, Value>,
) -> VerifiedCheckpoint {
    let projection = from_verified(admission.clone());
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft, config).expect("apply_to_draft must succeed");
    let encoded = draft.encode().expect("encode checkpoint draft");
    test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen must succeed")
}

fn snapshot_state_markers(verified: &VerifiedCheckpoint) -> BTreeMap<&'static str, Option<String>> {
    let keys = [
        "priority_concession_stabilization_version",
        "elimination_event_publication_version",
        "post_resolution_priority_version",
        "departed_turn_boundary_version",
        "priority_concession_resume_from",
        "post_resolution_priority_seat",
        "priority_player",
        "priority_passes",
        "config",
    ];
    keys.into_iter()
        .map(|k| (k, verified.state_member(k).map(|r| r.get().to_owned())))
        .collect()
}

// 1. Full 7-field current round-trip
#[test]
fn schedule_full_7_field_current_round_trip_verifies_after_cold_reopen() {
    let state = full_current_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let admission = read_schedule_admission(&verified, Some(&manifest))
        .expect("full 7-field current schedule should admit cleanly");

    assert_eq!(
        admission.state_markers.priority_concession_stabilization,
        BinaryVersion::V1
    );
    assert_eq!(
        admission.state_markers.elimination_event_publication,
        BinaryVersion::V1
    );
    assert_eq!(
        admission.state_markers.post_resolution_priority,
        BinaryVersion::V1
    );
    assert_eq!(
        admission.state_markers.departed_turn_boundary,
        DepartedTurnVersion::V1
    );
    assert_eq!(
        admission.config_markers.priority_special_actions,
        BinaryVersion::V1
    );
    assert_eq!(
        admission.config_markers.mulligan_bottom_on_keep,
        BinaryVersion::V1
    );
    assert_eq!(
        admission.config_markers.opening_draw_step,
        BinaryVersion::V1
    );
    assert_eq!(admission.roster_len, 4);
    assert_eq!(admission.live_seats, vec!["p1", "p2", "p3", "p4"]);
    assert!(admission.departed_seats.is_empty());

    assert!(extra_q_filters_departed(&admission.state_markers));
    assert!(special_actions_enabled(&admission.config_markers));
    assert!(omits_opening_draw_step(&admission.config_markers));
    assert!(publishes_elimination_snapshot(
        &admission.state_markers,
        admission.live_seats.len()
    ));

    let mut config = raw_config_map(&state);
    let reopened = encode_and_reopen(&verified, &admission, &mut config);
    let projection = from_verified(admission.clone());
    verify_round_trip(
        &projection,
        &reopened,
        &raw_config_from_value_map(&config),
        Some(&manifest),
    )
    .expect("round-trip verification must succeed after cold reopen");

    let reread = read_schedule_admission(&reopened, Some(&manifest))
        .expect("reopened checkpoint must re-admit identically");
    assert_eq!(reread, admission);
    assert_eq!(config["max_players"], json!(4));
    assert_eq!(config["profile"], json!("commander_pod"));
    assert_eq!(config["priority_special_actions_version"], json!(1));
    assert_eq!(config["mulligan_bottom_on_keep_version"], json!(1));
    assert_eq!(config["opening_draw_step_version"], json!(1));
}

// 2. 4->2 survivor pod preserving original roster_len == 4, config, and markers
#[test]
fn schedule_pod_4_to_2_preserves_original_roster_len_config_and_markers() {
    let state = pod_4_to_2_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let admission = read_schedule_admission(&verified, Some(&manifest))
        .expect("4->2 survivor pod must admit cleanly");

    assert_eq!(admission.roster_len, 4);
    assert_eq!(admission.live_seats, vec!["p1", "p3"]);
    assert_eq!(admission.departed_seats, vec!["p2", "p4"]);
    assert_eq!(
        admission.state_markers.priority_concession_resume_from.as_deref(),
        Some("p2")
    );
    assert_eq!(
        admission.state_markers.post_resolution_priority_seat.as_deref(),
        Some("p3")
    );
    assert!(publishes_elimination_snapshot(
        &admission.state_markers,
        admission.live_seats.len()
    ));
    assert!(extra_q_filters_departed(&admission.state_markers));

    let mut config = raw_config_map(&state);
    let reopened = encode_and_reopen(&verified, &admission, &mut config);
    let projection = from_verified(admission.clone());
    verify_round_trip(
        &projection,
        &reopened,
        &raw_config_from_value_map(&config),
        Some(&manifest),
    )
    .expect("4->2 pod must verify cleanly after cold reopen");

    let reread = read_schedule_admission(&reopened, Some(&manifest))
        .expect("reopened 4->2 pod must re-admit identically");
    assert_eq!(reread.roster_len, 4);
    assert_eq!(reread.live_seats, vec!["p1", "p3"]);
    assert_eq!(reread.departed_seats, vec!["p2", "p4"]);
    assert_eq!(config["max_players"], json!(4));
    assert_eq!(config["profile"], json!("commander_pod"));
    assert_eq!(
        reopened
            .state_member("priority_concession_resume_from")
            .map(RawValue::get),
        Some("\"p2\"")
    );
    assert_eq!(
        reopened
            .state_member("post_resolution_priority_seat")
            .map(RawValue::get),
        Some("\"p3\"")
    );
}

// 3. Departed seat rejected as priority_player / priority_passes
#[test]
fn schedule_rejects_departed_seat_as_priority_player_or_priority_passes() {
    let manifest = full_current_manifest();

    // Departed seat as priority_player
    let mut bad_priority = pod_4_to_2_state();
    bad_priority["priority_player"] = json!("p2");
    let verified_priority = verified_from_value(&bad_priority);
    let before = snapshot_state_markers(&verified_priority);
    let err = read_schedule_admission(&verified_priority, Some(&manifest))
        .expect_err("departed seat as priority_player must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(snapshot_state_markers(&verified_priority), before);

    // Departed seat inside priority_passes
    let mut bad_passes = pod_4_to_2_state();
    bad_passes["priority_passes"] = json!(["p1", "p4"]);
    let verified_passes = verified_from_value(&bad_passes);
    let before = snapshot_state_markers(&verified_passes);
    let err = read_schedule_admission(&verified_passes, Some(&manifest))
        .expect_err("departed seat in priority_passes must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(snapshot_state_markers(&verified_passes), before);

    // Departed seat in both priority_player and priority_passes
    let mut bad_both = pod_4_to_2_state();
    bad_both["priority_player"] = json!("p4");
    bad_both["priority_passes"] = json!(["p2"]);
    let verified_both = verified_from_value(&bad_both);
    let err = read_schedule_admission(&verified_both, Some(&manifest))
        .expect_err("departed seats in both priority fields must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

// 4. Explicit null rejected on the 6 null-strict markers + manifest null rejected on departed_turn_boundary_version
#[test]
fn schedule_rejects_explicit_null_for_all_six_strict_markers_individually() {
    let manifest = full_current_manifest();

    for key in SIX_NULL_STRICT_STATE_MARKERS {
        let mut state = full_current_state();
        state[*key] = Value::Null;
        let verified = verified_from_value(&state);
        let before = snapshot_state_markers(&verified);
        let err = read_schedule_admission(&verified, Some(&manifest))
            .expect_err(&format!("explicit null must be rejected for state.{key}"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "state.{key}: null must return InvalidData"
        );
        assert_eq!(snapshot_state_markers(&verified), before);
    }

    for key in SIX_NULL_STRICT_CONFIG_MARKERS {
        let mut state = full_current_state();
        state["config"][*key] = Value::Null;
        let verified = verified_from_value(&state);
        let before = snapshot_state_markers(&verified);
        let err = read_schedule_admission(&verified, Some(&manifest))
            .expect_err(&format!("explicit null must be rejected for config.{key}"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "config.{key}: null must return InvalidData"
        );
        assert_eq!(snapshot_state_markers(&verified), before);
    }

    // State departed_turn_boundary_version: null is tolerated as ExplicitNullStateOnly,
    // but manifest.format.departed_turn_boundary_version: null MUST be rejected.
    let mut state_null = full_current_state();
    state_null["departed_turn_boundary_version"] = Value::Null;
    let verified_null = verified_from_value(&state_null);

    let manifest_no_departed = manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let admitted = read_schedule_admission(&verified_null, Some(&manifest_no_departed))
        .expect("state departed_turn_boundary_version: null should coerce to legacy");
    assert_eq!(
        admitted.state_markers.departed_turn_boundary,
        DepartedTurnVersion::ExplicitNullStateOnly
    );
    assert!(!extra_q_filters_departed(&admitted.state_markers));

    let manifest_with_null = manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": null,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let err = read_schedule_admission(&verified_null, Some(&manifest_with_null))
        .expect_err("manifest departed_turn_boundary_version: null must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

// 5. Companion validation: priority_concession_resume_from & post_resolution_priority_seat
#[test]
fn schedule_validates_priority_concession_resume_from_and_post_resolution_priority_seat() {
    let manifest = full_current_manifest();

    // Valid companions on 4->2 pod
    let valid = pod_4_to_2_state();
    let admitted = read_schedule_admission(&verified_from_value(&valid), Some(&manifest))
        .expect("valid companion seats should admit");
    assert_eq!(
        admitted.state_markers.priority_concession_resume_from.as_deref(),
        Some("p2")
    );
    assert_eq!(
        admitted.state_markers.post_resolution_priority_seat.as_deref(),
        Some("p3")
    );

    // priority_concession_resume_from not in turn_order -> InvalidData
    let mut bad_resume_unknown = pod_4_to_2_state();
    bad_resume_unknown["priority_concession_resume_from"] = json!("p99");
    let err = read_schedule_admission(&verified_from_value(&bad_resume_unknown), Some(&manifest))
        .expect_err("unknown priority_concession_resume_from must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // priority_concession_resume_from still in_game == true -> InvalidData
    let mut bad_resume_live = pod_4_to_2_state();
    bad_resume_live["priority_concession_resume_from"] = json!("p1");
    let err = read_schedule_admission(&verified_from_value(&bad_resume_live), Some(&manifest))
        .expect_err("live seat as priority_concession_resume_from must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // priority_concession_resume_from with wrong type -> InvalidData
    let mut bad_resume_type = pod_4_to_2_state();
    bad_resume_type["priority_concession_resume_from"] = json!(2);
    let err = read_schedule_admission(&verified_from_value(&bad_resume_type), Some(&manifest))
        .expect_err("non-string priority_concession_resume_from must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // priority_concession_resume_from present when stabilization version absent -> InvalidData
    let mut bad_resume_unmarked = pod_4_to_2_state();
    bad_resume_unmarked
        .as_object_mut()
        .expect("state object")
        .remove("priority_concession_stabilization_version");
    let err = read_schedule_admission(&verified_from_value(&bad_resume_unmarked), Some(&manifest))
        .expect_err("priority_concession_resume_from without version 1 must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // post_resolution_priority_seat not in turn_order -> InvalidData
    let mut bad_post_unknown = pod_4_to_2_state();
    bad_post_unknown["post_resolution_priority_seat"] = json!("p99");
    let err = read_schedule_admission(&verified_from_value(&bad_post_unknown), Some(&manifest))
        .expect_err("unknown post_resolution_priority_seat must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // post_resolution_priority_seat with wrong type -> InvalidData
    let mut bad_post_type = pod_4_to_2_state();
    bad_post_type["post_resolution_priority_seat"] = json!(true);
    let err = read_schedule_admission(&verified_from_value(&bad_post_type), Some(&manifest))
        .expect_err("non-string post_resolution_priority_seat must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // post_resolution_priority_seat present when post_resolution_priority_version absent -> InvalidData
    let mut bad_post_unmarked = pod_4_to_2_state();
    bad_post_unmarked
        .as_object_mut()
        .expect("state object")
        .remove("post_resolution_priority_version");
    let err = read_schedule_admission(&verified_from_value(&bad_post_unmarked), Some(&manifest))
        .expect_err("post_resolution_priority_seat without version 1 must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

// 6. extra_q_filters_departed matrix
#[test]
fn schedule_extra_q_filters_departed_only_when_version_1() {
    let manifest_v1 = full_current_manifest();
    let v1 = read_schedule_admission(&verified_from_value(&full_current_state()), Some(&manifest_v1))
        .expect("v1 departed_turn_boundary should admit");
    assert!(extra_q_filters_departed(&v1.state_markers));

    let mut absent_state = full_current_state();
    absent_state
        .as_object_mut()
        .expect("state object")
        .remove("departed_turn_boundary_version");
    let manifest_absent = manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let absent = read_schedule_admission(&verified_from_value(&absent_state), Some(&manifest_absent))
        .expect("absent departed_turn_boundary should admit");
    assert_eq!(
        absent.state_markers.departed_turn_boundary,
        DepartedTurnVersion::Absent
    );
    assert!(!extra_q_filters_departed(&absent.state_markers));

    let mut null_state = full_current_state();
    null_state["departed_turn_boundary_version"] = Value::Null;
    let null_admitted =
        read_schedule_admission(&verified_from_value(&null_state), Some(&manifest_absent))
            .expect("state-level null departed_turn_boundary should admit as legacy");
    assert_eq!(
        null_admitted.state_markers.departed_turn_boundary,
        DepartedTurnVersion::ExplicitNullStateOnly
    );
    assert!(!extra_q_filters_departed(&null_admitted.state_markers));
}

// 7. special_actions_enabled & omits_opening_draw_step matrix
#[test]
fn schedule_special_actions_enabled_and_omits_opening_draw_step_matrix() {
    let current = read_schedule_admission(
        &verified_from_value(&full_current_state()),
        Some(&full_current_manifest()),
    )
    .expect("current state should admit");
    assert!(special_actions_enabled(&current.config_markers));
    assert!(omits_opening_draw_step(&current.config_markers));

    let legacy = legacy_absent_state();
    let legacy_verified = verified_from_value(&legacy);
    let legacy_admitted = read_schedule_admission(&legacy_verified, None)
        .expect("legacy absent state should admit");
    assert!(!special_actions_enabled(&legacy_admitted.config_markers));
    assert!(!omits_opening_draw_step(&legacy_admitted.config_markers));
    assert!(!extra_q_filters_departed(&legacy_admitted.state_markers));
    assert!(!publishes_elimination_snapshot(
        &legacy_admitted.state_markers,
        legacy_admitted.live_seats.len()
    ));

    // Canonical omission on round-trip (absent markers must not be materialized as null or 1)
    let mut config = raw_config_map(&legacy);
    let reopened = encode_and_reopen(&legacy_verified, &legacy_admitted, &mut config);
    let projection = from_verified(legacy_admitted.clone());
    verify_round_trip(
        &projection,
        &reopened,
        &raw_config_from_value_map(&config),
        None,
    )
    .expect("legacy absent state must round-trip cleanly");
    for key in SIX_NULL_STRICT_STATE_MARKERS {
        assert!(reopened.state_member(key).is_none(), "state.{key} must stay absent");
    }
    assert!(reopened.state_member("departed_turn_boundary_version").is_none());
    for key in SIX_NULL_STRICT_CONFIG_MARKERS {
        assert!(!config.contains_key(*key), "config.{key} must stay absent");
    }
}

// 8. publishes_elimination_snapshot (>= 2 survivors only)
#[test]
fn schedule_publishes_elimination_snapshot_only_with_at_least_two_survivors() {
    let manifest = full_current_manifest();

    // 4->3 (3 survivors) with version 1 -> true
    let mut pod_4_to_3 = full_current_state();
    pod_4_to_3["eliminated_players"] = json!(["p2"]);
    pod_4_to_3["players"]["p2"] = json!({ "in_game": false, "life": 0, "departed_life": 12 });
    let admitted_3 = read_schedule_admission(&verified_from_value(&pod_4_to_3), Some(&manifest))
        .expect("4->3 pod should admit");
    assert_eq!(admitted_3.live_seats.len(), 3);
    assert!(publishes_elimination_snapshot(
        &admitted_3.state_markers,
        admitted_3.live_seats.len()
    ));

    // 4->2 (2 survivors) with version 1 -> true
    let admitted_2 = read_schedule_admission(&verified_from_value(&pod_4_to_2_state()), Some(&manifest))
        .expect("4->2 pod should admit");
    assert_eq!(admitted_2.live_seats.len(), 2);
    assert!(publishes_elimination_snapshot(
        &admitted_2.state_markers,
        admitted_2.live_seats.len()
    ));

    // 4->1 (1 survivor, terminal) with version 1 -> false
    let mut pod_4_to_1 = full_current_state();
    pod_4_to_1["game_over"] = json!(true);
    pod_4_to_1["eliminated_players"] = json!(["p2", "p3", "p4"]);
    pod_4_to_1["priority_player"] = json!("p1");
    pod_4_to_1["players"] = json!({
        "p1": { "in_game": true, "life": 15 },
        "p2": { "in_game": false, "life": 0, "departed_life": 11 },
        "p3": { "in_game": false, "life": 0, "departed_life": 6 },
        "p4": { "in_game": false, "life": 0, "departed_life": 3 }
    });
    let admitted_1 = read_schedule_admission(&verified_from_value(&pod_4_to_1), Some(&manifest))
        .expect("4->1 terminal pod should admit");
    assert_eq!(admitted_1.live_seats.len(), 1);
    assert!(!publishes_elimination_snapshot(
        &admitted_1.state_markers,
        admitted_1.live_seats.len()
    ));

    // 4->2 with elimination_event_publication_version absent -> false
    let mut pod_unmarked = pod_4_to_2_state();
    pod_unmarked
        .as_object_mut()
        .expect("state object")
        .remove("elimination_event_publication_version");
    let manifest_unmarked = manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": 1,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let admitted_unmarked =
        read_schedule_admission(&verified_from_value(&pod_unmarked), Some(&manifest_unmarked))
            .expect("unmarked 4->2 pod should admit");
    assert_eq!(admitted_unmarked.live_seats.len(), 2);
    assert!(!publishes_elimination_snapshot(
        &admitted_unmarked.state_markers,
        admitted_unmarked.live_seats.len()
    ));
}

// 9. Vanguard mulligan_bottom_on_keep_version: 1 round-trip
#[test]
fn schedule_mulligan_bottom_on_keep_version_1_and_absent_round_trip() {
    let state = json!({
        "game_id": GAME_ID,
        "revision": 2,
        "events": [],
        "capabilities": {},
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": 1,
        "turn_order": ["p1", "p2"],
        "eliminated_players": [],
        "priority_player": "p1",
        "priority_passes": [],
        "priority_epoch": 1,
        "players": {
            "p1": { "in_game": true, "life": 20 },
            "p2": { "in_game": true, "life": 20 }
        },
        "config": {
            "format_name": "vanguard",
            "max_players": 2,
            "priority_special_actions_version": 1,
            "mulligan_bottom_on_keep_version": 1,
            "opening_draw_step_version": 1
        }
    });
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let admission = read_schedule_admission(&verified, Some(&manifest))
        .expect("vanguard mulligan_bottom_on_keep_version: 1 must be supported");
    assert_eq!(
        admission.config_markers.mulligan_bottom_on_keep,
        BinaryVersion::V1
    );

    let mut config = raw_config_map(&state);
    let reopened = encode_and_reopen(&verified, &admission, &mut config);
    let projection = from_verified(admission.clone());
    verify_round_trip(
        &projection,
        &reopened,
        &raw_config_from_value_map(&config),
        Some(&manifest),
    )
    .expect("mulligan_bottom_on_keep_version: 1 must survive cold reopen");
    assert_eq!(config["mulligan_bottom_on_keep_version"], json!(1));
    assert_eq!(config["format_name"], json!("vanguard"));

    // Absent variant must remain absent after round-trip
    let mut absent_state = state.clone();
    absent_state["config"]
        .as_object_mut()
        .expect("config object")
        .remove("mulligan_bottom_on_keep_version");
    let absent_manifest = manifest_format_map(json!({
        "priority_concession_stabilization_version": 1,
        "elimination_event_publication_version": 1,
        "post_resolution_priority_version": 1,
        "departed_turn_boundary_version": 1,
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1
    }));
    let absent_verified = verified_from_value(&absent_state);
    let absent_admission = read_schedule_admission(&absent_verified, Some(&absent_manifest))
        .expect("absent mulligan_bottom_on_keep_version must admit");
    assert_eq!(
        absent_admission.config_markers.mulligan_bottom_on_keep,
        BinaryVersion::Absent
    );
    let mut absent_config = raw_config_map(&absent_state);
    let absent_reopened = encode_and_reopen(&absent_verified, &absent_admission, &mut absent_config);
    let absent_projection = from_verified(absent_admission.clone());
    verify_round_trip(
        &absent_projection,
        &absent_reopened,
        &raw_config_from_value_map(&absent_config),
        Some(&absent_manifest),
    )
    .expect("absent mulligan_bottom_on_keep_version must round-trip");
    assert!(!absent_config.contains_key("mulligan_bottom_on_keep_version"));
}

// 10. Wrong types / future versions + rollback unchanged
#[test]
fn schedule_rejects_wrong_types_and_future_versions_without_mutation() {
    let manifest = full_current_manifest();
    let wrong_values = [json!(true), json!("1"), json!(1.0), json!(-1), json!([]), json!({})];
    let unsupported_values = [json!(0), json!(2), json!(99)];

    let all_state_keys = [
        "priority_concession_stabilization_version",
        "elimination_event_publication_version",
        "post_resolution_priority_version",
        "departed_turn_boundary_version",
    ];

    for key in all_state_keys {
        for bad in &wrong_values {
            let mut state = full_current_state();
            state[key] = bad.clone();
            let verified = verified_from_value(&state);
            let before = snapshot_state_markers(&verified);
            let err = read_schedule_admission(&verified, Some(&manifest))
                .expect_err(&format!("wrong type {bad} on state.{key} must fail"));
            assert_eq!(err.kind(), ErrorKind::InvalidData);
            assert_eq!(snapshot_state_markers(&verified), before);
        }
        for future in &unsupported_values {
            let mut state = full_current_state();
            state[key] = future.clone();
            let verified = verified_from_value(&state);
            let before = snapshot_state_markers(&verified);
            let err = read_schedule_admission(&verified, Some(&manifest))
                .expect_err(&format!("unsupported version {future} on state.{key} must fail"));
            assert_eq!(err.kind(), ErrorKind::Unsupported);
            assert_eq!(snapshot_state_markers(&verified), before);
        }
    }

    for key in SIX_NULL_STRICT_CONFIG_MARKERS {
        for bad in &wrong_values {
            let mut state = full_current_state();
            state["config"][*key] = bad.clone();
            let verified = verified_from_value(&state);
            let before = snapshot_state_markers(&verified);
            let err = read_schedule_admission(&verified, Some(&manifest))
                .expect_err(&format!("wrong type {bad} on config.{key} must fail"));
            assert_eq!(err.kind(), ErrorKind::InvalidData);
            assert_eq!(snapshot_state_markers(&verified), before);
        }
        for future in &unsupported_values {
            let mut state = full_current_state();
            state["config"][*key] = future.clone();
            let verified = verified_from_value(&state);
            let before = snapshot_state_markers(&verified);
            let err = read_schedule_admission(&verified, Some(&manifest))
                .expect_err(&format!("unsupported version {future} on config.{key} must fail"));
            assert_eq!(err.kind(), ErrorKind::Unsupported);
            assert_eq!(snapshot_state_markers(&verified), before);
        }
    }
}

// 11. Manifest format parity mismatch rejection
#[test]
fn schedule_rejects_manifest_format_parity_mismatch() {
    let state = full_current_state();
    let verified = verified_from_value(&state);

    let missing_departed = manifest_format_map(json!({
        "opening_draw_step_version": 1,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let err = read_schedule_admission(&verified, Some(&missing_departed))
        .expect_err("state departed_turn_boundary_version: 1 vs absent manifest must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mismatched_opening = manifest_format_map(json!({
        "departed_turn_boundary_version": 1,
        "opening_draw_step_version": 2,
        "priority_special_actions_version": 1,
        "mulligan_bottom_on_keep_version": 1
    }));
    let err = read_schedule_admission(&verified, Some(&mismatched_opening))
        .expect_err("manifest opening_draw_step_version: 2 must fail");
    assert!(matches!(
        err.kind(),
        ErrorKind::InvalidData | ErrorKind::Unsupported
    ));

    // State absent vs manifest 1
    let legacy_verified = verified_from_value(&legacy_absent_state());
    let manifest_claims_v1 = manifest_format_map(json!({
        "departed_turn_boundary_version": 1
    }));
    let err = read_schedule_admission(&legacy_verified, Some(&manifest_claims_v1))
        .expect_err("state absent vs manifest 1 must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

// 12. verify_round_trip rejects tampered marker presence without mutating inputs
#[test]
fn schedule_verify_round_trip_rejects_tampered_marker_without_mutation() {
    let state = full_current_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);
    let admission = read_schedule_admission(&verified, Some(&manifest))
        .expect("current state should admit");

    let mut tampered_config = raw_config_map(&state);
    tampered_config.remove("mulligan_bottom_on_keep_version");
    let before_config = tampered_config.clone();
    let projection = from_verified(admission);
    let err = verify_round_trip(
        &projection,
        &verified,
        &raw_config_from_value_map(&tampered_config),
        Some(&manifest),
    )
    .expect_err("tampered config missing mulligan_bottom_on_keep_version must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(tampered_config, before_config);
}
