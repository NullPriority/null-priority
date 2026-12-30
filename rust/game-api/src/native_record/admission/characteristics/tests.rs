use std::collections::BTreeMap;
use std::io::{self, ErrorKind};

use serde_json::{Value, json, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use crate::native_record::dialect::MarkerPresence;

use super::read::*;
use super::write::*;

const GAME_ID: &str = "game-characteristics-test-001";

/// All 11 assigned `characteristics` markers with their current supported version.
const CURRENT_MARKERS: &[(&str, u64)] = &[
    ("continuous_dependency_order_version", 1),
    ("phasing_lifecycle_version", 3),
    ("transform_timestamp_version", 1),
    ("modal_dfc_transform_version", 1),
    ("transform_event_characteristics_version", 1),
    ("face_status_timestamp_version", 1),
    ("keyword_counter_timestamp_version", 2),
    ("split_permanent_face_values_version", 2),
    ("face_down_characteristics_version", 1),
    ("face_down_departure_reveal_version", 1),
    ("characteristic_query_boundary_version", 4),
];

/// The 10 markers for which `record_state_provenance.py` rejects explicit JSON `null`
/// in `manifest.format` (only `face_down_departure_reveal_version` allows manifest `null`).
const MANIFEST_NULL_REJECTED_MARKERS: &[&str] = &[
    "continuous_dependency_order_version",
    "phasing_lifecycle_version",
    "transform_timestamp_version",
    "modal_dfc_transform_version",
    "transform_event_characteristics_version",
    "face_status_timestamp_version",
    "keyword_counter_timestamp_version",
    "split_permanent_face_values_version",
    "face_down_characteristics_version",
    "characteristic_query_boundary_version",
];

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn current_manifest_format() -> BTreeMap<String, Box<RawValue>> {
    let mut map = serde_json::Map::new();
    for &(name, version) in CURRENT_MARKERS {
        map.insert(name.to_owned(), json!(version));
    }
    manifest_format_map(Value::Object(map))
}

fn base_current_state() -> Value {
    let mut state = json!({
        "game_id": GAME_ID,
        "revision": 4,
        "timestamp_sequence": 10,
        "game_over": false,
        "events": [],
        "capabilities": {},
        "players": {
            "p1": {
                "seat": "p1",
                "life": 40,
                "counters": {},
                "counter_timestamps": {}
            },
            "p2": {
                "seat": "p2",
                "life": 40,
                "counters": {},
                "counter_timestamps": {}
            }
        },
        "cards": {
            "10000000-0000-5000-8000-000000000001": {
                "object_id": "10000000-0000-5000-8000-000000000001",
                "owner": "p1",
                "controller": "p1",
                "zone": "battlefield",
                "printed_name": "Secret Morph",
                "face_down": false,
                "phased_out": false,
                "counters": {},
                "keyword_counter_timestamps": {}
            },
            "10000000-0000-5000-8000-000000000002": {
                "object_id": "10000000-0000-5000-8000-000000000002",
                "owner": "p2",
                "controller": "p2",
                "zone": "battlefield",
                "printed_name": "Hidden Creature",
                "face_down": true,
                "phased_out": false,
                "counters": {},
                "keyword_counter_timestamps": {}
            }
        }
    });
    let obj = state.as_object_mut().expect("state object");
    for &(name, version) in CURRENT_MARKERS {
        obj.insert(name.to_owned(), json!(version));
    }
    state
}

fn raw_member_string(verified: &VerifiedCheckpoint, key: &str) -> Option<String> {
    verified.state_member(key).map(|raw| raw.get().to_owned())
}

fn snapshot_state_bytes(verified: &VerifiedCheckpoint) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    for key in [
        "timestamp_sequence",
        "game_over",
        "players",
        "cards",
        "events",
    ] {
        if let Some(raw) = verified.state_member(key) {
            out.insert(key.to_owned(), raw.get().to_owned());
        }
    }
    for &(name, _) in CURRENT_MARKERS {
        if let Some(raw) = verified.state_member(name) {
            out.insert(name.to_owned(), raw.get().to_owned());
        }
    }
    out
}

fn read_admission(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CharacteristicsAdmission> {
    read_characteristics(verified, manifest_format)
}

fn assert_invalid_data<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(&format!("expected InvalidData for {context}"));
    assert_eq!(
        err.kind(),
        ErrorKind::InvalidData,
        "expected InvalidData for {context}, got {err:?}"
    );
}

fn assert_rejected<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(&format!("expected rejection for {context}"));
    assert!(
        matches!(err.kind(), ErrorKind::InvalidData | ErrorKind::Unsupported),
        "expected InvalidData or Unsupported for {context}, got {err:?}"
    );
}

#[test]
fn current_all_11_markers_round_trip_and_cold_reopen() {
    let state = base_current_state();
    let manifest = current_manifest_format();
    let verified = verified_from_value(&state);
    let before = snapshot_state_bytes(&verified);

    let admission = read_admission(&verified, Some(&manifest))
        .expect("current 11-field characteristics state must decode");
    let projection = from_verified(&admission);
    assert!(
        shared_rooms_enabled(&admission.dialect),
        "split_permanent_face_values_version == 2 must enable shared rooms"
    );

    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft)
        .expect("project current characteristics markers to draft");
    verify_round_trip(&projection, &verified, Some(&manifest))
        .expect("verify_round_trip must accept unchanged 11-marker state");

    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID)
        .expect("cold reopen encoded checkpoint");

    assert_eq!(
        snapshot_state_bytes(&reopened),
        before,
        "cold reopen must preserve all 11 markers, timestamp_sequence, cards, players, and events verbatim"
    );

    let reopened_admission = read_admission(&reopened, Some(&manifest))
        .expect("reopened checkpoint must re-admit cleanly");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("verify_round_trip must accept cold-reopened checkpoint");
    assert!(shared_rooms_enabled(&reopened_admission.dialect));
}

#[test]
fn single_marker_absent_does_not_drop_or_rewrite_other_10() {
    let mut state = base_current_state();
    let mut manifest = current_manifest_format();
    state
        .as_object_mut()
        .expect("state object")
        .remove("face_status_timestamp_version");
    manifest.remove("face_status_timestamp_version");

    let verified = verified_from_value(&state);
    let admission = read_admission(&verified, Some(&manifest))
        .expect("absent face_status_timestamp_version must be accepted");

    let projection = from_verified(&admission);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("project draft");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");

    assert_eq!(
        raw_member_string(&reopened, "face_status_timestamp_version"),
        None,
        "absent marker must remain omitted on wire"
    );
    for &(name, expected) in CURRENT_MARKERS {
        if name == "face_status_timestamp_version" {
            continue;
        }
        assert_eq!(
            raw_member_string(&reopened, name),
            Some(expected.to_string()),
            "sibling marker {name} must not be dropped or rewritten"
        );
    }
}

#[test]
fn historical_multi_version_markers_preserve_without_silent_upgrade() {
    let historical_cases: &[(&str, &[u64], u64)] = &[
        ("phasing_lifecycle_version", &[1, 2], 3),
        ("keyword_counter_timestamp_version", &[1], 2),
        ("split_permanent_face_values_version", &[1], 2),
        ("characteristic_query_boundary_version", &[1, 2, 3], 4),
    ];

    for &(field, historical_versions, current_version) in historical_cases {
        for &hist in historical_versions {
            let mut state = base_current_state();
            let mut manifest = current_manifest_format();
            state
                .as_object_mut()
                .expect("state object")
                .insert(field.to_owned(), json!(hist));
            manifest.insert(
                field.to_owned(),
                RawValue::from_string(hist.to_string()).expect("raw version"),
            );

            let verified = verified_from_value(&state);
            let admission = read_admission(&verified, Some(&manifest)).unwrap_or_else(|e| {
                panic!("historical {field}={hist} must be accepted, got {e:?}")
            });

            if field == "split_permanent_face_values_version" {
                assert!(
                    !shared_rooms_enabled(&admission.dialect),
                    "shared_rooms_enabled must be false for split_permanent_face_values_version={hist}"
                );
            }

            let projection = from_verified(&admission);
            let mut draft = verified.draft();
            apply_to_draft(&projection, &mut draft)
                .unwrap_or_else(|e| panic!("project {field}={hist} failed: {e:?}"));
            verify_round_trip(&projection, &verified, Some(&manifest))
                .unwrap_or_else(|e| panic!("verify_round_trip {field}={hist} failed: {e:?}"));

            let encoded = draft.encode().expect("encode draft");
            let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
            assert_eq!(
                raw_member_string(&reopened, field),
                Some(hist.to_string()),
                "{field}={hist} must NOT silently upgrade to {current_version}"
            );
        }
    }
}

#[test]
fn shared_rooms_enabled_only_on_split_permanent_face_values_v2() {
    let cases: &[(Option<Value>, bool)] = &[
        (None, false),
        (Some(json!(1)), false),
        (Some(json!(2)), true),
    ];

    for (val, expected_enabled) in cases {
        let mut state = base_current_state();
        let mut manifest = current_manifest_format();
        let obj = state.as_object_mut().expect("state object");
        match val {
            None => {
                obj.remove("split_permanent_face_values_version");
                manifest.remove("split_permanent_face_values_version");
            }
            Some(v) => {
                obj.insert("split_permanent_face_values_version".to_owned(), v.clone());
                manifest.insert(
                    "split_permanent_face_values_version".to_owned(),
                    RawValue::from_string(v.to_string()).expect("raw version"),
                );
            }
        }

        let verified = verified_from_value(&state);
        let admission = read_admission(&verified, Some(&manifest))
            .expect("split_permanent_face_values_version case must decode");
        assert_eq!(
            shared_rooms_enabled(&admission.dialect),
            *expected_enabled,
            "shared_rooms_enabled mismatch for split_permanent_face_values_version={val:?}"
        );
    }
}

#[test]
fn explicit_null_rejected_on_continuous_dependency_order_and_manifest_10_of_11() {
    // 1. Explicit null in checkpoint state MUST be rejected on continuous_dependency_order_version.
    let mut state = base_current_state();
    let mut manifest = current_manifest_format();
    state
        .as_object_mut()
        .expect("state object")
        .insert("continuous_dependency_order_version".to_owned(), Value::Null);
    manifest.remove("continuous_dependency_order_version");
    let verified = verified_from_value(&state);
    assert_invalid_data(
        read_admission(&verified, Some(&manifest)),
        "checkpoint continuous_dependency_order_version: null",
    );
    assert_invalid_data(
        read_admission(&verified, None),
        "checkpoint continuous_dependency_order_version: null (no manifest)",
    );

    // 2. Explicit null in manifest.format MUST be rejected on 10 / 11 fields.
    for &field in MANIFEST_NULL_REJECTED_MARKERS {
        let mut s = base_current_state();
        let mut m = current_manifest_format();
        s.as_object_mut().expect("state object").remove(field);
        m.insert(
            field.to_owned(),
            RawValue::from_string("null".to_owned()).expect("raw null"),
        );
        let v = verified_from_value(&s);
        assert_invalid_data(
            read_admission(&v, Some(&m)),
            &format!("manifest.format.{field}: null"),
        );
    }

    // 3. The 1/11 exception: face_down_departure_reveal_version accepts null in manifest.format
    //    when state is absent/null (per record_state_provenance.py).
    let mut s = base_current_state();
    let mut m = current_manifest_format();
    s.as_object_mut()
        .expect("state object")
        .remove("face_down_departure_reveal_version");
    m.insert(
        "face_down_departure_reveal_version".to_owned(),
        RawValue::from_string("null".to_owned()).expect("raw null"),
    );
    let v = verified_from_value(&s);
    let admission = read_admission(&v, Some(&m))
        .expect("face_down_departure_reveal_version manifest null must match absent state");
    assert_eq!(
        admission.dialect.face_down_departure_reveal_version,
        BinaryMarker::Absent
    );
}

#[test]
fn counter_timestamps_enforce_clock_and_v1_v2_absent_invariants() {
    // v2 accepts player.counter_timestamps and non-keyword card counter timestamps within clock
    // when matching positive counters exist.
    let mut v2_ok = base_current_state();
    v2_ok["players"]["p1"]["poison"] = json!(1);
    v2_ok["players"]["p1"]["counter_timestamps"] = json!({ "poison": 7 });
    v2_ok["cards"]["10000000-0000-5000-8000-000000000001"]["counters"] = json!({ "charge": 1 });
    v2_ok["cards"]["10000000-0000-5000-8000-000000000001"]["keyword_counter_timestamps"] =
        json!({ "charge": 10 });
    let manifest_v2 = current_manifest_format();
    read_admission(&verified_from_value(&v2_ok), Some(&manifest_v2))
        .expect("v2 must allow player and non-keyword card counter timestamps <= clock");

    // v2 rejects player.counter_timestamps > timestamp_sequence.
    let mut v2_player_future = v2_ok.clone();
    v2_player_future["players"]["p1"]["counter_timestamps"] = json!({ "poison": 11 });
    assert_invalid_data(
        read_admission(&verified_from_value(&v2_player_future), Some(&manifest_v2)),
        "v2 player counter timestamp > timestamp_sequence",
    );

    // v2 rejects card.keyword_counter_timestamps > timestamp_sequence.
    let mut v2_card_future = v2_ok.clone();
    v2_card_future["cards"]["10000000-0000-5000-8000-000000000001"]["counters"] =
        json!({ "flying": 1 });
    v2_card_future["cards"]["10000000-0000-5000-8000-000000000001"]["keyword_counter_timestamps"] =
        json!({ "flying": 11 });
    assert_invalid_data(
        read_admission(&verified_from_value(&v2_card_future), Some(&manifest_v2)),
        "v2 card counter timestamp > timestamp_sequence",
    );

    // v1 allows keyword counter timestamp (flying <= clock) with positive counter.
    let mut manifest_v1 = current_manifest_format();
    manifest_v1.insert(
        "keyword_counter_timestamp_version".to_owned(),
        RawValue::from_string("1".to_owned()).expect("raw 1"),
    );
    let mut v1_ok = base_current_state();
    v1_ok["keyword_counter_timestamp_version"] = json!(1);
    v1_ok["cards"]["10000000-0000-5000-8000-000000000001"]["counters"] = json!({ "flying": 1 });
    v1_ok["cards"]["10000000-0000-5000-8000-000000000001"]["keyword_counter_timestamps"] =
        json!({ "flying": 9 });
    read_admission(&verified_from_value(&v1_ok), Some(&manifest_v1))
        .expect("v1 must allow keyword counter timestamp <= clock");

    // v1 rejects non-empty player.counter_timestamps.
    let mut v1_player = v1_ok.clone();
    v1_player["players"]["p1"]["poison"] = json!(1);
    v1_player["players"]["p1"]["counter_timestamps"] = json!({ "poison": 4 });
    assert_invalid_data(
        read_admission(&verified_from_value(&v1_player), Some(&manifest_v1)),
        "v1 player.counter_timestamps non-empty",
    );

    // v1 rejects non-keyword card counter ("charge").
    let mut v1_non_kw = v1_ok.clone();
    v1_non_kw["cards"]["10000000-0000-5000-8000-000000000001"]["counters"] =
        json!({ "charge": 1 });
    v1_non_kw["cards"]["10000000-0000-5000-8000-000000000001"]["keyword_counter_timestamps"] =
        json!({ "charge": 3 });
    assert_invalid_data(
        read_admission(&verified_from_value(&v1_non_kw), Some(&manifest_v1)),
        "v1 non-keyword counter timestamp",
    );

    // Absent rejects both player.counter_timestamps and card.keyword_counter_timestamps.
    let mut manifest_absent = current_manifest_format();
    manifest_absent.remove("keyword_counter_timestamp_version");
    let mut absent_player = base_current_state();
    absent_player
        .as_object_mut()
        .expect("state")
        .remove("keyword_counter_timestamp_version");
    absent_player["players"]["p1"]["poison"] = json!(1);
    absent_player["players"]["p1"]["counter_timestamps"] = json!({ "poison": 1 });
    assert_invalid_data(
        read_admission(&verified_from_value(&absent_player), Some(&manifest_absent)),
        "absent version with player.counter_timestamps",
    );

    let mut absent_card = base_current_state();
    absent_card
        .as_object_mut()
        .expect("state")
        .remove("keyword_counter_timestamp_version");
    absent_card["cards"]["10000000-0000-5000-8000-000000000001"]["counters"] =
        json!({ "flying": 1 });
    absent_card["cards"]["10000000-0000-5000-8000-000000000001"]["keyword_counter_timestamps"] =
        json!({ "flying": 1 });
    assert_invalid_data(
        read_admission(&verified_from_value(&absent_card), Some(&manifest_absent)),
        "absent version with card.keyword_counter_timestamps",
    );
}

#[test]
fn phasing_record_rejects_impossible_combinations() {
    let manifest = current_manifest_format();

    let attach_id = json!({
        "object_id": "10000000-0000-5000-8000-000000000002",
        "logical_object_id": "10000000-0000-5000-8000-000000000002"
    });

    // Valid direct phasing record (closed 5-key legacy shape from `quorune/phasing_model.py`).
    let mut direct_ok = base_current_state();
    direct_ok["cards"]["10000000-0000-5000-8000-000000000001"]["phased_out"] = json!(true);
    direct_ok["cards"]["10000000-0000-5000-8000-000000000001"]["phasing_record"] = json!({
        "return_seat": "p1",
        "attached_object": null,
        "attached_player": null,
        "indirect": false,
        "departed_ready": false
    });
    read_admission(&verified_from_value(&direct_ok), Some(&manifest))
        .expect("valid direct PhasingRecord must decode");

    // Impossible combo 1: indirect == true with attached_object == null.
    let mut indirect_no_attach = direct_ok.clone();
    indirect_no_attach["cards"]["10000000-0000-5000-8000-000000000001"]["phasing_record"] = json!({
        "return_seat": "p1",
        "attached_object": null,
        "attached_player": null,
        "indirect": true,
        "departed_ready": false
    });
    assert_invalid_data(
        read_admission(&verified_from_value(&indirect_no_attach), Some(&manifest)),
        "PhasingRecord indirect=true without attached_object",
    );

    // Impossible combo 2: indirect == true with departed_ready == true.
    let mut indirect_departed = direct_ok.clone();
    indirect_departed["cards"]["10000000-0000-5000-8000-000000000001"]["phasing_record"] = json!({
        "return_seat": "p1",
        "attached_object": attach_id,
        "attached_player": null,
        "indirect": true,
        "departed_ready": true
    });
    assert_invalid_data(
        read_admission(&verified_from_value(&indirect_departed), Some(&manifest)),
        "PhasingRecord indirect=true with departed_ready=true",
    );

    // Impossible combo 3: linked_phase_in_tapped=true (must be explicit false when present).
    let mut linked_true = direct_ok.clone();
    linked_true["cards"]["10000000-0000-5000-8000-000000000001"]["phasing_record"] = json!({
        "return_seat": "p1",
        "attached_object": null,
        "attached_player": null,
        "indirect": false,
        "departed_ready": false,
        "battlefield_departure_hold": attach_id,
        "linked_phase_in_tapped": true
    });
    assert_invalid_data(
        read_admission(&verified_from_value(&linked_true), Some(&manifest)),
        "PhasingRecord linked_phase_in_tapped=true",
    );
}

#[test]
fn face_down_concealment_and_departure_reveal_gating() {
    let state = base_current_state();
    let manifest = current_manifest_format();
    let verified = verified_from_value(&state);
    let admission = read_admission(&verified, Some(&manifest))
        .expect("current face-down state must decode");

    // Concealment: face-down card must NOT project public printed_name / face values.
    assert!(
        !public_face_projection_allowed(true),
        "face_down=true must suppress public face projection under face_down_characteristics_version=1"
    );
    assert!(
        !admission.allows_public_face_projection("10000000-0000-5000-8000-000000000002"),
        "face-down card must be concealed in admission index"
    );
    assert!(
        public_face_projection_allowed(false),
        "face_down=false allows public face projection"
    );

    // CR 708.9 departure reveal gating under face_down_departure_reveal_version=1:
    assert!(
        !departure_reveal_allowed(admission.dialect.face_down_departure_reveal_version, false, false),
        "non-owner departure before game end must not reveal"
    );
    assert!(
        departure_reveal_allowed(admission.dialect.face_down_departure_reveal_version, false, true),
        "owner departure must reveal"
    );
    assert!(
        departure_reveal_allowed(admission.dialect.face_down_departure_reveal_version, true, false),
        "game_over must reveal"
    );
    // Seat-scoped departing=["p1"] must NOT reveal p2's face-down permanent.
    assert!(
        admission
            .resolve_departure_reveal_targets(Some(&["p1"]), false)
            .expect("valid seat-scoped departure check")
            .is_empty(),
        "p1 leaving must not reveal p2's face-down permanent"
    );
    // Seat-scoped departing=["p2"] MUST reveal p2's face-down permanent.
    assert_eq!(
        admission
            .resolve_departure_reveal_targets(Some(&["p2"]), false)
            .expect("valid owner departure check"),
        vec!["10000000-0000-5000-8000-000000000002".to_owned()],
        "p2 leaving must reveal p2's face-down permanent"
    );
    // Global reveal (departing=None) rejected when game_over == false.
    assert_invalid_data(
        admission.resolve_departure_reveal_targets(None, false),
        "global face-down reveal with game_over=false",
    );
    // Global reveal (departing=None) allowed when game_over == true.
    assert_eq!(
        admission
            .resolve_departure_reveal_targets(None, true)
            .expect("global reveal allowed when game_over=true"),
        vec!["10000000-0000-5000-8000-000000000002".to_owned()],
        "global face-down reveal must succeed when game_over=true"
    );
    // Duplicate seat in departing list fails closed.
    assert_invalid_data(
        admission.resolve_departure_reveal_targets(Some(&["p2", "p2"]), false),
        "duplicate departing seat",
    );
}

#[test]
fn wrong_types_future_versions_and_provenance_mismatch_fail_closed_with_rollback() {
    let manifest = current_manifest_format();

    // Wrong JSON types and future/zero versions for all 11 markers.
    for &(field, current_version) in CURRENT_MARKERS {
        let bad_values = vec![
            json!(true),
            json!(false),
            json!(0),
            json!(-1),
            json!(current_version + 1),
            json!("1"),
            json!({}),
            json!([]),
        ];

        for bad in bad_values {
            let mut state = base_current_state();
            state
                .as_object_mut()
                .expect("state object")
                .insert(field.to_owned(), bad.clone());
            let verified = verified_from_value(&state);
            let before = snapshot_state_bytes(&verified);

            assert_rejected(
                read_admission(&verified, Some(&manifest)),
                &format!("{field}={bad}"),
            );
            assert_eq!(
                snapshot_state_bytes(&verified),
                before,
                "rejected decode for {field}={bad} must leave checkpoint unchanged"
            );
        }

        // Manifest vs checkpoint provenance mismatch.
        let state = base_current_state();
        let verified = verified_from_value(&state);
        let before = snapshot_state_bytes(&verified);
        let mut mismatched_manifest = current_manifest_format();
        mismatched_manifest.remove(field);

        assert_invalid_data(
            read_admission(&verified, Some(&mismatched_manifest)),
            &format!("manifest/checkpoint mismatch on {field}"),
        );
        assert_eq!(
            snapshot_state_bytes(&verified),
            before,
            "provenance mismatch on {field} must leave checkpoint unchanged"
        );
    }

    // Verify rollback on negative timestamp_sequence with face_status_timestamp_version=1.
    let mut bad_clock = base_current_state();
    bad_clock["timestamp_sequence"] = json!(-1);
    let verified = verified_from_value(&bad_clock);
    let before = snapshot_state_bytes(&verified);
    assert_invalid_data(
        read_admission(&verified, Some(&manifest)),
        "negative timestamp_sequence",
    );
    assert_eq!(
        snapshot_state_bytes(&verified),
        before,
        "negative clock rejection must leave state byte-for-byte unchanged"
    );
}
