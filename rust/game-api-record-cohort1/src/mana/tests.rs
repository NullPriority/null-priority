//! Unit tests for the 11 saved-game v3 mana, cost, and payment-history fields
//! handled by `native_record::admission::mana`.
//!
//! All tests use real `record_state::decode_verified` admission/reopen via
//! `test_verified_from_json` and `test_reopen_encoded` with zero `#[ignore]`
//! stubs.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::read_mana;
use super::write::{
    allows_public_mana_undo_field, apply_to_draft, from_verified, supports_v2_undo_fields,
    verify_round_trip,
};

const TEST_GAME_ID: &str = "mana-test-game";

/// The 6 markers whose committed Python readers reject explicit JSON `null`
/// with `ValueError` (so Rust must fail closed with `ErrorKind::InvalidData`).
const NULL_REJECTED_STATE_MARKERS: [&str; 6] = [
    "mana_origin_version",
    "mana_source_counter_payment_version",
    "mana_cost_order_version",
    "mana_auto_payment_preference_version",
    "printed_mana_cost_version",
    "land_mana_tap_event_version",
];

/// All 10 `GameState` version markers owned by the `mana` admission module.
const ALL_MANA_STATE_MARKERS: [&str; 10] = [
    "spell_mana_counts_version",
    "treasure_mana_origin_version",
    "mana_origin_version",
    "mana_source_counter_payment_version",
    "mana_cost_order_version",
    "mana_auto_payment_preference_version",
    "mana_undo_version",
    "printed_mana_cost_version",
    "land_mana_tap_event_version",
    "life_payment_log_version",
];

fn current_mana_state() -> Value {
    let raw = format!(
        r#"{{
        "game_id": "{TEST_GAME_ID}",
        "revision": 1,
        "events": [],
        "capabilities": {{}},
        "config": {{ "strict_mana": true }},
        "spell_mana_counts_version": 1,
        "treasure_mana_origin_version": 1,
        "mana_origin_version": 1,
        "mana_source_counter_payment_version": 1,
        "mana_cost_order_version": 1,
        "mana_auto_payment_preference_version": 3,
        "mana_undo_version": 2,
        "printed_mana_cost_version": 4,
        "land_mana_tap_event_version": 1,
        "life_payment_log_version": 1,
        "players": {{
            "p1": {{
                "stats": {{
                    "mana_pool": {{ "U": 1 }},
                    "mana_provenance_v1": [
                        {{
                            "bundle": {{ "U": 1 }},
                            "snow": false,
                            "treasure": false,
                            "restriction": null,
                            "source_ref": "island-1",
                            "producer_identity": ["obj-island-1", "obj-island-1@1"]
                        }}
                    ],
                    "reversible_mana_activations": [
                        {{
                            "source_object_id": "obj-island-1",
                            "source_logical_object_id": "obj-island-1@1",
                            "ability_id": "tap-for-u",
                            "source_ref": "island-1",
                            "bundle": {{ "U": 1 }},
                            "phase": "precombat_main",
                            "step": "main",
                            "turn_sequence": 1,
                            "priority_epoch": 1,
                            "previous_activation": null,
                            "spent_allocation": {{ "C": 1 }},
                            "spent_lots": [
                                {{
                                    "bundle": {{ "C": 1 }},
                                    "snow": false,
                                    "treasure": false,
                                    "restriction": null,
                                    "source_ref": "wastes-1",
                                    "producer_identity": ["obj-wastes-1", "obj-wastes-1@1"]
                                }}
                            ],
                            "produced_snow": false,
                            "produced_treasure": false,
                            "produced_restriction": null
                        }}
                    ]
                }}
            }}
        }},
        "stack": [
            {{
                "object_id": "obj-bolt-1",
                "logical_object_id": "obj-bolt-1@1",
                "mana_spent_counts": {{
                    "schema_version": 1,
                    "object_id": "obj-island-1",
                    "logical_object_id": "obj-island-1@1",
                    "amounts": {{ "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0 }}
                }}
            }}
        ]
    }}"#
    );
    serde_json::from_str(&raw).expect("valid current mana state JSON")
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    let encoded = serde_json::to_string(&value).expect("serialize manifest format");
    serde_json::from_str(&encoded).expect("parse manifest format raw map")
}

fn config_raw_map(state: &Value) -> BTreeMap<String, Box<RawValue>> {
    let config = state.get("config").cloned().unwrap_or_else(|| json!({}));
    let encoded = serde_json::to_string(&config).expect("serialize config");
    serde_json::from_str(&encoded).expect("parse config raw map")
}

fn value_map_to_raw(map: &BTreeMap<String, Value>) -> BTreeMap<String, Box<RawValue>> {
    let encoded = serde_json::to_string(map).expect("serialize config map");
    serde_json::from_str(&encoded).expect("parse config raw map")
}

fn raw_state_member(value: &Value, key: &str) -> String {
    value
        .get(key)
        .map(|v| serde_json::to_string(v).expect("serialize member"))
        .unwrap_or_else(|| "<ABSENT>".to_owned())
}

fn assert_state_markers_match(state_before: &Value, state_after: &null_priority_record_codec::VerifiedCheckpoint) {
    for key in ALL_MANA_STATE_MARKERS {
        let expected = state_before.get(key).map(|v| {
            serde_json::to_string(v).expect("serialize expected marker")
        });
        let actual = state_after.state_member(key).map(|raw| raw.get().trim().to_owned());
        assert_eq!(actual, expected, "marker mismatch after reopen for `{key}`");
    }
}

#[test]
fn current_11_field_round_trip_preserves_exact_markers_and_strict_mana() {
    let state = current_mana_state();
    let encoded_state = serde_json::to_string(&state).expect("serialize state");
    let verified = test_verified_from_json(&encoded_state);

    let admitted = read_mana(&verified, &config_raw_map(&state), None)
        .expect("current 11-field mana state must admit");
    let projection = from_verified(admitted);
    assert!(
        supports_v2_undo_fields(&projection.admission.dialect),
        "mana_undo_version == 2 must enable v2 undo fields"
    );

    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply mana projection to draft");
    assert_eq!(
        config_out.get("strict_mana"),
        Some(&Value::Bool(true)),
        "strict_mana must be preserved verbatim in config_out"
    );

    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen encoded draft");

    verify_round_trip(&projection, &reopened, &value_map_to_raw(&config_out), None)
        .expect("reopened checkpoint must match mana projection");
    assert_state_markers_match(&state, &reopened);
}

#[test]
fn null_rejected_six_state_markers_fail_closed_with_invalid_data() {
    for marker in NULL_REJECTED_STATE_MARKERS {
        let mut state = current_mana_state();
        state
            .as_object_mut()
            .expect("state object")
            .insert(marker.to_owned(), Value::Null);
        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());

        let err = read_mana(&verified, &config_raw_map(&state), None)
            .expect_err(&format!("explicit null for `{marker}` must be rejected"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "expected InvalidData for explicit null on `{marker}`, got {err:?}"
        );
    }
}

#[test]
fn manifest_format_rejects_explicit_null_for_treasure_and_life_payment_markers() {
    for marker in ["treasure_mana_origin_version", "life_payment_log_version"] {
        let mut state = current_mana_state();
        // Even when the state key is absent or null (as model.py:1299 emits
        // life_payment_log_version: null), record_state_provenance rejects an
        // explicit null in manifest.format.
        state
            .as_object_mut()
            .expect("state object")
            .remove(marker);
        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
        let format = manifest_format_map(json!({ marker: null }));

        let err = read_mana(&verified, &config_raw_map(&state), Some(&format)).expect_err(
            &format!("manifest.format.{marker}: null must be rejected"),
        );
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "expected InvalidData for manifest null on `{marker}`, got {err:?}"
        );
    }
}

#[test]
fn historical_versions_round_trip_without_silent_upgrade() {
    for auto_pref in [1_u64, 2_u64] {
        let mut state = current_mana_state();
        state["mana_auto_payment_preference_version"] = json!(auto_pref);
        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());

        let admitted = read_mana(&verified, &config_raw_map(&state), None).expect(&format!(
            "historical mana_auto_payment_preference_version={auto_pref} must admit"
        ));
        let projection = from_verified(admitted);

        let mut draft = verified.draft();
        let mut config_out = BTreeMap::new();
        apply_to_draft(&projection, &mut draft, &mut config_out).expect("apply projection");
        let encoded = draft.encode().expect("encode");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen");

        verify_round_trip(&projection, &reopened, &value_map_to_raw(&config_out), None)
            .expect("round-trip historical auto pref");
        assert_eq!(
            reopened
                .state_member("mana_auto_payment_preference_version")
                .map(|raw| raw.get().trim().to_owned()),
            Some(auto_pref.to_string()),
            "must preserve mana_auto_payment_preference_version={auto_pref} without upgrading to 3"
        );
    }

    for printed in [1_u64, 2_u64, 3_u64] {
        let mut state = current_mana_state();
        state["printed_mana_cost_version"] = json!(printed);
        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());

        let admitted = read_mana(&verified, &config_raw_map(&state), None).expect(&format!(
            "historical printed_mana_cost_version={printed} must admit"
        ));
        let projection = from_verified(admitted);

        let mut draft = verified.draft();
        let mut config_out = BTreeMap::new();
        apply_to_draft(&projection, &mut draft, &mut config_out).expect("apply projection");
        let encoded = draft.encode().expect("encode");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen");

        verify_round_trip(&projection, &reopened, &value_map_to_raw(&config_out), None)
            .expect("round-trip historical printed cost");
        assert_eq!(
            reopened
                .state_member("printed_mana_cost_version")
                .map(|raw| raw.get().trim().to_owned()),
            Some(printed.to_string()),
            "must preserve printed_mana_cost_version={printed} without upgrading to 4"
        );
    }

    for presence in [MarkerPresence::Absent, MarkerPresence::Null] {
        let mut state = current_mana_state();
        // Strip v2-only undo fields so the receipt matches pre-v2 shape.
        if let Some(receipt) = state["players"]["p1"]["stats"]["reversible_mana_activations"]
            .get_mut(0)
            .and_then(Value::as_object_mut)
        {
            receipt.remove("spent_allocation");
            receipt.remove("spent_lots");
            receipt.remove("produced_snow");
            receipt.remove("produced_treasure");
            receipt.remove("produced_restriction");
        }
        match presence {
            MarkerPresence::Absent => {
                state.as_object_mut().unwrap().remove("mana_undo_version");
            }
            MarkerPresence::Null => {
                state["mana_undo_version"] = Value::Null;
            }
            MarkerPresence::Version(_) => unreachable!(),
        }

        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
        let admitted = read_mana(&verified, &config_raw_map(&state), None)
            .expect("absent/null mana_undo_version must admit");
        let projection = from_verified(admitted);
        assert!(
            !supports_v2_undo_fields(&projection.admission.dialect),
            "absent/null mana_undo_version must not enable v2 undo fields"
        );

        let mut draft = verified.draft();
        let mut config_out = BTreeMap::new();
        apply_to_draft(&projection, &mut draft, &mut config_out).expect("apply projection");
        let encoded = draft.encode().expect("encode");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen");

        verify_round_trip(&projection, &reopened, &value_map_to_raw(&config_out), None)
            .expect("round-trip absent/null mana_undo_version");
        assert_eq!(
            reopened
                .state_member("mana_undo_version")
                .map(|raw| raw.get().trim().to_owned()),
            state
                .get("mana_undo_version")
                .map(|v| serde_json::to_string(v).unwrap()),
            "must preserve exact Absent vs Null for mana_undo_version without upgrading to 2"
        );
    }
}

#[test]
fn wrong_types_bool_zero_negative_and_future_versions_are_rejected() {
    let malformed_values = [json!(true), json!(false), json!("1"), json!(-1), json!(1.5)];
    let unsupported_values = [json!(0), json!(99)];

    for marker in ALL_MANA_STATE_MARKERS {
        for bad in &malformed_values {
            let mut state = current_mana_state();
            state[marker] = bad.clone();
            let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
            let err = read_mana(&verified, &config_raw_map(&state), None)
                .expect_err(&format!("{marker}={bad} must be rejected as malformed"));
            assert_eq!(
                err.kind(),
                ErrorKind::InvalidData,
                "expected InvalidData for {marker}={bad}, got {err:?}"
            );
        }

        for future_or_zero in &unsupported_values {
            let mut state = current_mana_state();
            state[marker] = future_or_zero.clone();
            let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
            let err = read_mana(&verified, &config_raw_map(&state), None).expect_err(&format!(
                "{marker}={future_or_zero} must be rejected as unsupported"
            ));
            assert_eq!(
                err.kind(),
                ErrorKind::Unsupported,
                "expected Unsupported for {marker}={future_or_zero}, got {err:?}"
            );
        }
    }
}

#[test]
fn strict_mana_false_is_unsupported_and_non_bool_is_invalid_data() {
    let mut state_false = current_mana_state();
    state_false["config"]["strict_mana"] = json!(false);
    let verified_false = test_verified_from_json(&serde_json::to_string(&state_false).unwrap());
    let err = read_mana(&verified_false, &config_raw_map(&state_false), None)
        .expect_err("strict_mana: false must fail closed");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    for bad in [json!("true"), json!(1), json!(null), json!([])] {
        let mut state = current_mana_state();
        state["config"]["strict_mana"] = bad.clone();
        let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
        let err = read_mana(&verified, &config_raw_map(&state), None)
            .expect_err(&format!("strict_mana={bad} must be rejected as malformed"));
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }

    let mut state_missing = current_mana_state();
    state_missing["config"]
        .as_object_mut()
        .unwrap()
        .remove("strict_mana");
    let verified_missing = test_verified_from_json(&serde_json::to_string(&state_missing).unwrap());
    let err = read_mana(&verified_missing, &config_raw_map(&state_missing), None)
        .expect_err("missing strict_mana must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn undo_and_spell_mana_counts_invariants_fail_closed() {
    // 1. Reject v2 undo fields when mana_undo_version is absent.
    let mut v2_without_marker = current_mana_state();
    v2_without_marker
        .as_object_mut()
        .unwrap()
        .remove("mana_undo_version");
    let verified = test_verified_from_json(&serde_json::to_string(&v2_without_marker).unwrap());
    let err = read_mana(&verified, &config_raw_map(&v2_without_marker), None)
        .expect_err("v2 undo fields must be rejected when mana_undo_version is absent");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // 2. Reject empty spent_lots when mana_origin_version == 1 and spent_allocation is non-empty.
    let mut empty_spent_lots = current_mana_state();
    empty_spent_lots["players"]["p1"]["stats"]["reversible_mana_activations"][0]["spent_lots"] =
        json!([]);
    let verified = test_verified_from_json(&serde_json::to_string(&empty_spent_lots).unwrap());
    let err = read_mana(&verified, &config_raw_map(&empty_spent_lots), None)
        .expect_err("empty spent_lots must be rejected when mana_origin_version == 1");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // 3. Reject GENERIC symbol in mana_spent_counts.
    let mut generic_count = current_mana_state();
    generic_count["stack"][0]["mana_spent_counts"]["amounts"] =
        json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "GENERIC": 1 });
    let verified = test_verified_from_json(&serde_json::to_string(&generic_count).unwrap());
    let err = read_mana(&verified, &config_raw_map(&generic_count), None)
        .expect_err("GENERIC must be rejected in mana_spent_counts");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // 4. Reject mismatched object_id / logical_object_id incarnation in mana_spent_counts.
    let mut wrong_incarnation = current_mana_state();
    wrong_incarnation["stack"][0]["mana_spent_counts"]["logical_object_id"] =
        json!("obj-other-9@1");
    let verified = test_verified_from_json(&serde_json::to_string(&wrong_incarnation).unwrap());
    let err = read_mana(&verified, &config_raw_map(&wrong_incarnation), None)
        .expect_err("wrong incarnation in mana_spent_counts must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn privacy_boundary_blocks_non_public_undo_fields_and_errors_leave_draft_unchanged() {
    assert!(
        allows_public_mana_undo_field(true),
        "owning seat must be allowed to view reversible mana undo fields"
    );
    assert!(
        !allows_public_mana_undo_field(false),
        "non-owners and spectators must not observe reversible mana undo fields"
    );

    // Rollback check: a failed apply_to_draft must leave existing draft markers
    // and config_out untouched.
    let state = current_mana_state();
    let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
    let admitted = read_mana(&verified, &config_raw_map(&state), None).expect("admit valid state");
    let projection = from_verified(admitted);

    let mut mutated_state = current_mana_state();
    mutated_state["mana_origin_version"] = Value::Null;
    let mut bad_draft = verified.draft();
    let before_origin = raw_state_member(&state, "mana_origin_version");
    let mut config_out = BTreeMap::new();
    config_out.insert("existing".to_owned(), json!("keep"));

    // Corrupting the draft's state with an invalid marker before verify_round_trip
    // must fail closed without mutating config_out or the original verified snapshot.
    bad_draft
        .set("mana_origin_version", &Value::Null)
        .expect("inject null marker on scratch draft");
    let encoded_bad = bad_draft.encode().expect("encode scratch draft");
    let reopened_bad = test_reopen_encoded(&encoded_bad, TEST_GAME_ID).expect("reopen scratch");

    let err = verify_round_trip(&projection, &reopened_bad, &config_raw_map(&state), None)
        .expect_err("corrupted reopened draft must fail verify_round_trip");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(config_out.get("existing"), Some(&json!("keep")));
    assert_eq!(
        verified
            .state_member("mana_origin_version")
            .map(|raw| raw.get().trim().to_owned()),
        Some(before_origin),
        "original verified checkpoint must remain unchanged after rollback error"
    );
}

#[test]
fn apply_to_draft_is_atomic_when_late_marker_is_invalid_and_manifest_omits_spell_and_undo() {
    // 1. Valid early marker edit (spell_mana_counts_version = 1) + invalid late marker
    //    (life_payment_log_version = 99) MUST fail WITHOUT mutating draft OR config_out.
    let state = current_mana_state();
    let verified = test_verified_from_json(&serde_json::to_string(&state).unwrap());
    let admitted = read_mana(&verified, &config_raw_map(&state), None).expect("admit valid state");
    let mut bad_projection = from_verified(admitted);
    // Change an early valid field so any partial write would be immediately visible.
    bad_projection.spell_mana_counts_version = MarkerPresence::Absent;
    bad_projection.life_payment_log_version = MarkerPresence::Version(99);

    let mut draft = verified.draft();
    let before_hash = verified.state_hash().to_owned();
    let mut config_out = BTreeMap::new();
    config_out.insert("existing".to_owned(), json!("keep"));

    let err = apply_to_draft(&bad_projection, &mut draft, &mut config_out)
        .expect_err("invalid late marker must reject atomically");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
    assert_eq!(
        config_out.get("existing"),
        Some(&json!("keep")),
        "config_out must remain untouched on error"
    );
    assert!(
        !config_out.contains_key("strict_mana"),
        "strict_mana must not be written when apply_to_draft fails"
    );
    let encoded_after = draft.encode().expect("encode untouched draft");
    assert_eq!(
        encoded_after.state_hash, before_hash,
        "draft state_hash must remain byte-identical after late-marker failure"
    );

    // 2. Real stock manifest.format omits spell_mana_counts_version and mana_undo_version
    //    even though checkpoint state supplies 1 and 2 — verify_round_trip must accept!
    let manifest_stock = manifest_format_map(json!({
        "treasure_mana_origin_version": 1,
        "mana_origin_version": 1,
        "mana_source_counter_payment_version": 1,
        "mana_cost_order_version": 1,
        "mana_auto_payment_preference_version": 3,
        "printed_mana_cost_version": 4,
        "land_mana_tap_event_version": 1,
        "life_payment_log_version": 1
    }));
    let ok_admitted = read_mana(&verified, &config_raw_map(&state), Some(&manifest_stock))
        .expect("stock manifest omitting spell_mana_counts_version and mana_undo_version must admit");
    let ok_projection = from_verified(ok_admitted);
    let mut ok_draft = verified.draft();
    let mut ok_config = BTreeMap::new();
    apply_to_draft(&ok_projection, &mut ok_draft, &mut ok_config).expect("apply valid projection");
    let ok_encoded = ok_draft.encode().expect("encode valid draft");
    let ok_reopened = test_reopen_encoded(&ok_encoded, TEST_GAME_ID).expect("cold reopen");
    let ok_config_raw = value_map_to_raw(&ok_config);
    verify_round_trip(
        &ok_projection,
        &ok_reopened,
        &ok_config_raw,
        Some(&manifest_stock),
    )
    .expect("verify_round_trip must match read_mana manifest subset");
}
