//! Unit tests for the 8 saved-game v3 damage, replacement, and event-receipt
//! fields handled by `native_record::admission::events`:
//! - `tap_state_event_version`
//! - `shield_counter_damage_version`
//! - `damage_prevention_result_version`
//! - `ability_source_information_version`
//! - `permanent_event_state_version`
//! - `effect_destruction_replacement_version`
//! - `unearth_leave_replacement_version`
//! - `counter_quantity_provenance_version`
//!
//! All tests use real `record_state::decode_verified` admission and cold reopen
//! via `test_verified_from_json` and `test_reopen_encoded` with zero `#[ignore]`
//! stubs.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::*;
use super::write::*;

const TEST_GAME_ID: &str = "events-test-game-001";

/// All 8 `GameState` version markers owned by the `events` admission module.
const ALL_EVENT_MARKERS: [&str; 8] = [
    "tap_state_event_version",
    "shield_counter_damage_version",
    "damage_prevention_result_version",
    "ability_source_information_version",
    "permanent_event_state_version",
    "effect_destruction_replacement_version",
    "unearth_leave_replacement_version",
    "counter_quantity_provenance_version",
];

/// State markers whose committed Python readers reject explicit JSON `null`
/// (`damage_modifier_state.py:25-31`, `damage_source.py:75-81`).
const NULL_REJECTED_STATE_MARKERS: [&str; 2] = [
    "shield_counter_damage_version",
    "damage_prevention_result_version",
];

/// State markers whose committed Python readers accept explicit JSON `null` as
/// historical `None` while preserving `MarkerPresence::Null` on wire inspection.
const NULL_ACCEPTED_STATE_MARKERS: [&str; 6] = [
    "tap_state_event_version",
    "ability_source_information_version",
    "permanent_event_state_version",
    "effect_destruction_replacement_version",
    "unearth_leave_replacement_version",
    "counter_quantity_provenance_version",
];

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn current_events_state() -> Value {
    json!({
        "game_id": TEST_GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "config": {},
        "tap_state_event_version": 1,
        "shield_counter_damage_version": 1,
        "damage_prevention_result_version": 1,
        "ability_source_information_version": 4,
        "permanent_event_state_version": 2,
        "effect_destruction_replacement_version": 1,
        "unearth_leave_replacement_version": 1,
        "counter_quantity_provenance_version": 1,
        "cards": {
            "c1": {
                "object_id": "c1",
                "object_kind": "card",
                "zone": "battlefield",
                "unearthed": true,
                "counters": {
                    "shield": 1
                }
            },
            "c2": {
                "object_id": "c2",
                "object_kind": "card",
                "zone": "battlefield",
                "unearthed": false,
                "counters": {
                    "shield": 0
                }
            }
        }
    })
}

fn current_manifest_format() -> BTreeMap<String, Box<RawValue>> {
    // `record_state_provenance.py` validates 5 of the 8 markers in manifest.format;
    // ability_source_information_version, effect_destruction_replacement_version,
    // and counter_quantity_provenance_version are absent from manifest provenance.
    manifest_format_map(json!({
        "tap_state_event_version": 1,
        "shield_counter_damage_version": 1,
        "damage_prevention_result_version": 1,
        "permanent_event_state_version": 2,
        "unearth_leave_replacement_version": 1
    }))
}

#[test]
fn full_eight_field_current_round_trip_preserves_exact_markers() {
    let state = current_events_state();
    let manifest = current_manifest_format();
    let verified = verified_from_value(&state);

    let admitted = read_events(&verified, Some(&manifest)).expect("admit current 8-field state");
    assert_eq!(
        admitted.spec.tap_state_event.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        admitted.spec.shield_counter_damage.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        admitted.spec.damage_prevention_result.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        admitted.spec.ability_source_information.wire,
        MarkerPresence::Version(4)
    );
    assert_eq!(
        admitted.spec.permanent_event_state.wire,
        MarkerPresence::Version(2)
    );
    assert_eq!(
        admitted.spec.effect_destruction_replacement.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        admitted.spec.unearth_leave_replacement.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        admitted.spec.counter_quantity_provenance.wire,
        MarkerPresence::Version(1)
    );
    assert_eq!(admitted.shield_counter_card_count, 1);
    assert_eq!(admitted.unearthed_battlefield_card_count, 1);

    let projection = from_verified(admitted);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply events projection");
    let encoded = draft.encode().expect("encode events draft");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen events");

    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("verify current 8-field round-trip");

    for (key, expected) in [
        ("tap_state_event_version", "1"),
        ("shield_counter_damage_version", "1"),
        ("damage_prevention_result_version", "1"),
        ("ability_source_information_version", "4"),
        ("permanent_event_state_version", "2"),
        ("effect_destruction_replacement_version", "1"),
        ("unearth_leave_replacement_version", "1"),
        ("counter_quantity_provenance_version", "1"),
    ] {
        assert_eq!(
            reopened.state_member(key).map(|raw| raw.get().trim()),
            Some(expected),
            "expected `{key}` to survive cold reopen verbatim"
        );
    }
}

#[test]
fn historical_ability_source_and_permanent_event_state_preserved_without_upgrade() {
    for hist_ver in [1_u64, 2, 3] {
        let mut state = current_events_state();
        state["ability_source_information_version"] = json!(hist_ver);
        let manifest = current_manifest_format();
        let verified = verified_from_value(&state);

        let admitted = read_events(&verified, Some(&manifest))
            .expect("historical ability_source_information_version must be accepted");
        assert_eq!(
            admitted.spec.ability_source_information.wire,
            MarkerPresence::Version(hist_ver)
        );

        let projection = from_verified(admitted);
        let mut draft = verified.draft();
        apply_to_draft(&projection, &mut draft).expect("apply historical ability_source projection");
        let encoded = draft.encode().expect("encode draft");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen");
        verify_round_trip(&projection, &reopened, Some(&manifest))
            .expect("verify round-trip without upgrading ability_source_information_version");
        assert_eq!(
            reopened
                .state_member("ability_source_information_version")
                .map(|raw| raw.get().trim()),
            Some(hist_ver.to_string()).as_deref(),
            "historical ability_source_information_version={hist_ver} must not upgrade to 4"
        );
    }

    // Historical permanent_event_state_version == 1 must stay 1 (not upgrade to 2).
    let mut state = current_events_state();
    state["permanent_event_state_version"] = json!(1);
    let mut manifest = current_manifest_format();
    manifest.insert(
        "permanent_event_state_version".to_owned(),
        RawValue::from_string("1".to_owned()).expect("raw 1"),
    );
    let verified = verified_from_value(&state);
    let admitted = read_events(&verified, Some(&manifest))
        .expect("historical permanent_event_state_version=1 must be accepted");
    assert_eq!(
        admitted.spec.permanent_event_state.wire,
        MarkerPresence::Version(1)
    );

    let projection = from_verified(admitted);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply historical permanent_event_state");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("verify round-trip without upgrading permanent_event_state_version");
    assert_eq!(
        reopened
            .state_member("permanent_event_state_version")
            .map(|raw| raw.get().trim()),
        Some("1"),
        "historical permanent_event_state_version=1 must not upgrade to 2"
    );
}

#[test]
fn absent_and_null_state_and_manifest_policies_enforced() {
    // All 8 markers may be absent on historical checkpoints without upgrade.
    let mut all_absent = current_events_state();
    let obj = all_absent.as_object_mut().expect("state object");
    for key in ALL_EVENT_MARKERS {
        obj.remove(key);
    }
    let absent_manifest = manifest_format_map(json!({}));
    let verified_absent = verified_from_value(&all_absent);
    let admitted = read_events(&verified_absent, Some(&absent_manifest))
        .expect("all 8 absent markers must be accepted as historical");
    assert_eq!(admitted.spec.tap_state_event.wire, MarkerPresence::Absent);
    assert_eq!(
        admitted.spec.shield_counter_damage.wire,
        MarkerPresence::Absent
    );
    assert_eq!(
        admitted.spec.damage_prevention_result.wire,
        MarkerPresence::Absent
    );
    assert_eq!(
        admitted.spec.unearth_leave_replacement.wire,
        MarkerPresence::Absent
    );

    // Explicit JSON null on shield_counter_damage_version and
    // damage_prevention_result_version MUST be rejected as InvalidData.
    for key in NULL_REJECTED_STATE_MARKERS {
        let mut s = current_events_state();
        s[key] = Value::Null;
        let err = read_events(&verified_from_value(&s), None)
            .expect_err("explicit null must be rejected");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "explicit null on `{key}` must fail with InvalidData"
        );
    }

    // Explicit JSON null on the remaining 6 markers is accepted as MarkerPresence::Null.
    for key in NULL_ACCEPTED_STATE_MARKERS {
        let mut s = current_events_state();
        s[key] = Value::Null;
        let verified = verified_from_value(&s);
        let admitted =
            read_events(&verified, None).expect("nullable event marker must accept explicit null");
        let projection = from_verified(admitted);
        let mut draft = verified.draft();
        apply_to_draft(&projection, &mut draft).expect("apply null marker projection");
        let encoded = draft.encode().expect("encode draft");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen");
        assert_eq!(
            reopened.state_member(key).map(|raw| raw.get().trim()),
            Some("null"),
            "nullable marker `{key}` must preserve explicit null on wire audit"
        );
    }

    // Manifest explicit null MUST be rejected on tap_state_event_version (prov:417-419)
    // and permanent_event_state_version (prov:524-527).
    for manifest_null_rejected in ["tap_state_event_version", "permanent_event_state_version"] {
        let mut s = current_events_state();
        s.as_object_mut().unwrap().remove(manifest_null_rejected);
        let mut manifest = current_manifest_format();
        manifest.insert(
            manifest_null_rejected.to_owned(),
            RawValue::from_string("null".to_owned()).expect("raw null"),
        );
        let err = read_events(&verified_from_value(&s), Some(&manifest))
            .expect_err("manifest null must be rejected");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "manifest null on `{manifest_null_rejected}` must fail with InvalidData"
        );
    }

    // Manifest explicit null IS accepted on unearth_leave_replacement_version (prov:513-516)
    // when state marker is absent/null.
    let mut s = current_events_state();
    s.as_object_mut()
        .unwrap()
        .remove("unearth_leave_replacement_version");
    let mut manifest = current_manifest_format();
    manifest.insert(
        "unearth_leave_replacement_version".to_owned(),
        RawValue::from_string("null".to_owned()).expect("raw null"),
    );
    read_events(&verified_from_value(&s), Some(&manifest))
        .expect("manifest null on unearth_leave_replacement_version must be accepted");
}

#[test]
fn unearth_replacement_class_distinguishes_v1_from_historical() {
    // Version 1 => UnearthReplacementClass::Other (unearth.py:282).
    let v1_admitted = read_events(&verified_from_value(&current_events_state()), None)
        .expect("admit current unearth marker");
    assert_eq!(
        unearth_replacement_class(&v1_admitted.spec),
        UnearthReplacementClass::Other
    );

    // Absent => UnearthReplacementClass::SelfReplacement (unearth.py:282-283).
    let mut absent_state = current_events_state();
    absent_state
        .as_object_mut()
        .unwrap()
        .remove("unearth_leave_replacement_version");
    let absent_admitted =
        read_events(&verified_from_value(&absent_state), None).expect("admit absent unearth");
    assert_eq!(
        unearth_replacement_class(&absent_admitted.spec),
        UnearthReplacementClass::SelfReplacement
    );

    // Explicit null => UnearthReplacementClass::SelfReplacement.
    let mut null_state = current_events_state();
    null_state["unearth_leave_replacement_version"] = Value::Null;
    let null_admitted =
        read_events(&verified_from_value(&null_state), None).expect("admit null unearth");
    assert_eq!(
        unearth_replacement_class(&null_admitted.spec),
        UnearthReplacementClass::SelfReplacement
    );
}

#[test]
fn allows_public_source_name_enforces_v4_zone_and_face_down_privacy() {
    // v4: allowed only in public zones ("battlefield", "stack", "graveyard"),
    // and face-down objects on battlefield/stack are masked (empty string / not exposed).
    let v4_admitted = read_events(&verified_from_value(&current_events_state()), None)
        .expect("admit v4 ability_source_information_version");

    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "battlefield", false),
        Some(true)
    );
    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "stack", false),
        Some(true)
    );
    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "graveyard", false),
        Some(true)
    );

    // Face-down sources on battlefield/stack must be masked; graveyard/private zones return None.
    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "battlefield", true),
        Some(false)
    );
    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "stack", true),
        Some(false)
    );
    assert_eq!(
        allows_public_source_name(&v4_admitted.spec, "graveyard", true),
        None
    );

    // Private/hidden zones never expose public_source_name.
    for private_zone in ["hand", "library", "exile", "command"] {
        assert_eq!(
            allows_public_source_name(&v4_admitted.spec, private_zone, false),
            None,
            "v4 must not expose public_source_name in `{private_zone}`"
        );
    }

    // Historical v1/v2/v3 never emit public_source_name even in public zones.
    for hist_ver in [1_u64, 2, 3] {
        let mut s = current_events_state();
        s["ability_source_information_version"] = json!(hist_ver);
        let admitted = read_events(&verified_from_value(&s), None).expect("admit historical");
        assert_eq!(
            allows_public_source_name(&admitted.spec, "battlefield", false),
            None,
            "historical ability_source_information_version={hist_ver} must not emit public_source_name"
        );
    }
}

#[test]
fn cross_field_rejections_damage_proposals_unearth_zone_and_negative_shield() {
    // 1. Non-empty damage_proposal_ids requires damage_prevention_result_version == 1.
    let mut missing_damage_ver = current_events_state();
    missing_damage_ver
        .as_object_mut()
        .unwrap()
        .remove("damage_prevention_result_version");
    missing_damage_ver["pending_decision"] = json!({
        "continuation": {
            "damage_proposal_ids": ["dmg-prop-1"]
        }
    });
    let err = read_events(&verified_from_value(&missing_damage_ver), None)
        .expect_err("damage_proposal_ids without damage_prevention_result_version=1 must reject");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // 2. unearthed == true off-battlefield must fail closed.
    for bad_zone in ["graveyard", "hand", "exile", "library"] {
        let mut off_bf = current_events_state();
        off_bf["cards"]["c1"]["zone"] = json!(bad_zone);
        off_bf["cards"]["c1"]["unearthed"] = json!(true);
        let err = read_events(&verified_from_value(&off_bf), None)
            .expect_err("unearthed card outside battlefield must reject");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "unearthed card in `{bad_zone}` must reject with InvalidData"
        );
    }

    // 3. Negative shield counter count must fail closed.
    let mut neg_shield = current_events_state();
    neg_shield["cards"]["c1"]["counters"]["shield"] = json!(-1);
    let err = read_events(&verified_from_value(&neg_shield), None)
        .expect_err("negative shield counter count must reject");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn wrong_types_future_versions_and_rollback_leave_checkpoint_unchanged() {
    let base = current_events_state();
    let base_verified = verified_from_value(&base);
    let base_hash = base_verified.state_hash().to_owned();

    // Wrong types on every marker must reject as InvalidData.
    for key in ALL_EVENT_MARKERS {
        for bad in [json!(true), json!(false), json!("1"), json!(1.5), json!(-1)] {
            let mut s = current_events_state();
            s[key] = bad;
            let err = read_events(&verified_from_value(&s), None)
                .expect_err("wrong type on event marker must reject");
            assert_eq!(
                err.kind(),
                ErrorKind::InvalidData,
                "wrong type on `{key}` must fail with InvalidData"
            );
        }
    }

    // Future / out-of-range integer versions (including 0) must reject as Unsupported.
    for (key, bad_versions) in [
        ("tap_state_event_version", vec![0_u64, 2, 99]),
        ("shield_counter_damage_version", vec![0, 2, 99]),
        ("damage_prevention_result_version", vec![0, 2, 99]),
        ("ability_source_information_version", vec![0, 5, 99]),
        ("permanent_event_state_version", vec![0, 3, 99]),
        ("effect_destruction_replacement_version", vec![0, 2, 99]),
        ("unearth_leave_replacement_version", vec![0, 2, 99]),
        ("counter_quantity_provenance_version", vec![0, 2, 99]),
    ] {
        for bad_v in bad_versions {
            let mut s = current_events_state();
            s[key] = json!(bad_v);
            let err = read_events(&verified_from_value(&s), None)
                .expect_err("future/zero event marker must reject");
            assert_eq!(
                err.kind(),
                ErrorKind::Unsupported,
                "version `{bad_v}` on `{key}` must fail with Unsupported"
            );
        }
    }

    // Rollback check: corrupting a scratch draft must fail verify_round_trip
    // while leaving the original VerifiedCheckpoint hash and markers untouched.
    let admitted = read_events(&base_verified, None).expect("admit base state");
    let projection = from_verified(admitted);
    let mut bad_draft = base_verified.draft();
    bad_draft
        .set("shield_counter_damage_version", &Value::Null)
        .expect("inject null on scratch draft");
    let encoded_bad = bad_draft.encode().expect("encode scratch draft");
    let reopened_bad = test_reopen_encoded(&encoded_bad, TEST_GAME_ID).expect("reopen scratch");

    let err = verify_round_trip(&projection, &reopened_bad, None)
        .expect_err("corrupted reopened draft must fail verify_round_trip");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(base_verified.state_hash(), base_hash);
    assert_eq!(
        base_verified
            .state_member("shield_counter_damage_version")
            .map(|raw| raw.get().trim()),
        Some("1")
    );
}
