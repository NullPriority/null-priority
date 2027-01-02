//! Unit tests for the 8 saved-game v3 `abilities` fields handled by
//! `native_record::admission::abilities`.
//!
//! All tests use real `record_state::decode_verified` admission/reopen via
//! `test_verified_from_json` and `test_reopen_encoded` with zero `#[ignore]`
//! stubs.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::{
    AbilitiesAdmissionInput, AbilitiesDialect, BinaryVersion, EvokeResolutionVersion,
    EvokeSourceIdentityVersion, IdenticalTriggerOrderVersion, LegendDecisionMode,
    ResolvingStackKind, SagaIntrinsicAbilityVersion, read_abilities, validate_discard_origin,
    validate_evoke_context, validate_legend_decision,
};
use super::write::{
    apply_to_draft, auto_order_policy, from_verified, saga_allows_read_ahead_grants,
    verify_round_trip,
};

const GAME_ID: &str = "game-abilities-test-001";

/// The 6 markers whose committed Python readers reject explicit JSON `null`
/// with `ValueError` (must fail closed with `ErrorKind::InvalidData`).
const NULL_REJECTED_STATE_MARKERS: [&str; 4] = [
    "evoke_resolution_version",
    "discard_effect_origin_version",
    "discard_event_journal_version",
    "rad_trigger_version",
];

const NULL_REJECTED_CONFIG_MARKERS: [&str; 2] = [
    "identical_trigger_order_version",
    "connive_occurrence_type_version",
];

/// The 2 state markers that tolerate `null` in `GameState.from_dict` while
/// rejecting explicit `null` in `manifest.format` provenance checks.
const MANIFEST_NULL_REJECTED_MARKERS: [&str; 2] = [
    "saga_intrinsic_ability_version",
    "legend_rule_choice_version",
];

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn raw_config_map(verified: &VerifiedCheckpoint) -> BTreeMap<String, Box<RawValue>> {
    let Some(config_raw) = verified.state_member("config") else {
        return BTreeMap::new();
    };
    serde_json::from_str(config_raw.get()).expect("config JSON object")
}

fn raw_value(value: Value) -> Box<RawValue> {
    RawValue::from_string(serde_json::to_string(&value).expect("serialize raw JSON"))
        .expect("valid RawValue")
}

fn raw_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid raw JSON map")
}

fn read_from_verified(
    verified: &VerifiedCheckpoint,
    manifest: Option<&BTreeMap<String, Box<RawValue>>>,
) -> std::io::Result<AbilitiesAdmissionInput> {
    let config = raw_config_map(verified);
    read_abilities(verified, &config, manifest)
}

fn base_dialect() -> AbilitiesDialect {
    AbilitiesDialect {
        evoke_resolution: EvokeResolutionVersion::Absent,
        discard_effect_origin: BinaryVersion::Absent,
        discard_event_journal: BinaryVersion::Absent,
        saga_intrinsic_ability: SagaIntrinsicAbilityVersion::Absent,
        rad_trigger: BinaryVersion::Absent,
        legend_rule_choice: BinaryVersion::Absent,
        identical_trigger_order: IdenticalTriggerOrderVersion::Absent,
        connive_occurrence_type: BinaryVersion::Absent,
    }
}

fn full_current_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "evoke_resolution_version": 3,
        "discard_effect_origin_version": 1,
        "discard_event_journal_version": 1,
        "saga_intrinsic_ability_version": 2,
        "rad_trigger_version": 1,
        "legend_rule_choice_version": 1,
        "config": {
            "identical_trigger_order_version": 2,
            "connive_occurrence_type_version": 1
        }
    })
}

fn full_current_manifest() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "evoke_resolution_version": 3,
        "discard_effect_origin_version": 1,
        "discard_event_journal_version": 1,
        "saga_intrinsic_ability_version": 2,
        "rad_trigger_version": 1,
        "legend_rule_choice_version": 1
    }))
}

fn all_absent_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "config": {}
    })
}

fn round_trip_dialect(
    verified: &VerifiedCheckpoint,
    manifest: Option<&BTreeMap<String, Box<RawValue>>>,
) -> (AbilitiesDialect, VerifiedCheckpoint, BTreeMap<String, Value>) {
    let admitted = read_from_verified(verified, manifest).expect("valid abilities dialect");
    let dialect = admitted.dialect;
    let projection = from_verified(admitted);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out).expect("apply abilities dialect");
    let config_raw_out: BTreeMap<String, Box<RawValue>> = config_out
        .iter()
        .map(|(k, v)| (k.clone(), raw_value(v.clone())))
        .collect();
    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen checkpoint");
    verify_round_trip(&projection, &reopened, Some(&config_raw_out), manifest)
        .expect("verify abilities round-trip after cold reopen");
    (dialect, reopened, config_out)
}

#[test]
fn abilities_full_8_field_current_round_trip_verifies_after_cold_reopen() {
    let state = full_current_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let (dialect, reopened, config_out) = round_trip_dialect(&verified, Some(&manifest));

    assert_eq!(dialect.evoke_resolution, EvokeResolutionVersion::V3);
    assert_eq!(dialect.discard_effect_origin, BinaryVersion::V1);
    assert_eq!(dialect.discard_event_journal, BinaryVersion::V1);
    assert_eq!(
        dialect.saga_intrinsic_ability,
        SagaIntrinsicAbilityVersion::V2
    );
    assert_eq!(dialect.rad_trigger, BinaryVersion::V1);
    assert_eq!(dialect.legend_rule_choice, BinaryVersion::V1);
    assert_eq!(
        dialect.identical_trigger_order,
        IdenticalTriggerOrderVersion::V2
    );
    assert_eq!(dialect.connive_occurrence_type, BinaryVersion::V1);

    assert_eq!(
        reopened
            .state_member("evoke_resolution_version")
            .unwrap()
            .get(),
        "3"
    );
    assert_eq!(
        reopened
            .state_member("discard_effect_origin_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        reopened
            .state_member("discard_event_journal_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        reopened
            .state_member("saga_intrinsic_ability_version")
            .unwrap()
            .get(),
        "2"
    );
    assert_eq!(
        reopened.state_member("rad_trigger_version").unwrap().get(),
        "1"
    );
    assert_eq!(
        reopened
            .state_member("legend_rule_choice_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        config_out.get("identical_trigger_order_version"),
        Some(&json!(2))
    );
    assert_eq!(
        config_out.get("connive_occurrence_type_version"),
        Some(&json!(1))
    );
}

#[test]
fn abilities_all_absent_historical_baseline_stays_omitted() {
    let verified = verified_from_value(&all_absent_state());
    let manifest = manifest_format_map(json!({}));

    let (dialect, reopened, config_out) = round_trip_dialect(&verified, Some(&manifest));

    assert_eq!(dialect.evoke_resolution, EvokeResolutionVersion::Absent);
    assert_eq!(dialect.discard_effect_origin, BinaryVersion::Absent);
    assert_eq!(dialect.discard_event_journal, BinaryVersion::Absent);
    assert_eq!(
        dialect.saga_intrinsic_ability,
        SagaIntrinsicAbilityVersion::Absent
    );
    assert_eq!(dialect.rad_trigger, BinaryVersion::Absent);
    assert_eq!(dialect.legend_rule_choice, BinaryVersion::Absent);
    assert_eq!(
        dialect.identical_trigger_order,
        IdenticalTriggerOrderVersion::Absent
    );
    assert_eq!(dialect.connive_occurrence_type, BinaryVersion::Absent);

    for key in [
        "evoke_resolution_version",
        "discard_effect_origin_version",
        "discard_event_journal_version",
        "saga_intrinsic_ability_version",
        "rad_trigger_version",
        "legend_rule_choice_version",
    ] {
        assert!(
            reopened.state_member(key).is_none(),
            "absent marker {key} must remain omitted on reopen"
        );
    }
    assert!(!config_out.contains_key("identical_trigger_order_version"));
    assert!(!config_out.contains_key("connive_occurrence_type_version"));
}

#[test]
fn abilities_historical_v1_saga_and_identical_trigger_order_never_upgrade_to_v2() {
    let mut state = full_current_state();
    state["saga_intrinsic_ability_version"] = json!(1);
    state["config"]["identical_trigger_order_version"] = json!(1);

    let mut manifest = full_current_manifest();
    manifest.insert(
        "saga_intrinsic_ability_version".to_owned(),
        RawValue::from_string("1".to_owned()).unwrap(),
    );

    let verified = verified_from_value(&state);
    let (dialect, reopened, config_out) = round_trip_dialect(&verified, Some(&manifest));

    assert_eq!(
        dialect.saga_intrinsic_ability,
        SagaIntrinsicAbilityVersion::V1
    );
    assert_eq!(
        dialect.identical_trigger_order,
        IdenticalTriggerOrderVersion::V1
    );
    assert_eq!(
        reopened
            .state_member("saga_intrinsic_ability_version")
            .unwrap()
            .get(),
        "1",
        "saga_intrinsic_ability_version=1 must never be upgraded to 2"
    );
    assert_eq!(
        config_out.get("identical_trigger_order_version"),
        Some(&json!(1)),
        "identical_trigger_order_version=1 must never be upgraded to 2"
    );
}

#[test]
fn abilities_discard_origin_and_journal_support_11_none1_and_1none_pairs() {
    for (origin, journal) in [(Some(1), Some(1)), (None, Some(1)), (Some(1), None)] {
        let mut state = full_current_state();
        let mut manifest = full_current_manifest();

        match origin {
            Some(v) => {
                state["discard_effect_origin_version"] = json!(v);
                manifest.insert(
                    "discard_effect_origin_version".to_owned(),
                    RawValue::from_string(v.to_string()).unwrap(),
                );
            }
            None => {
                state
                    .as_object_mut()
                    .unwrap()
                    .remove("discard_effect_origin_version");
                manifest.remove("discard_effect_origin_version");
            }
        }
        match journal {
            Some(v) => {
                state["discard_event_journal_version"] = json!(v);
                manifest.insert(
                    "discard_event_journal_version".to_owned(),
                    RawValue::from_string(v.to_string()).unwrap(),
                );
            }
            None => {
                state
                    .as_object_mut()
                    .unwrap()
                    .remove("discard_event_journal_version");
                manifest.remove("discard_event_journal_version");
            }
        }

        let verified = verified_from_value(&state);
        let (dialect, reopened, _) = round_trip_dialect(&verified, Some(&manifest));

        assert_eq!(
            dialect.discard_effect_origin,
            if origin.is_some() {
                BinaryVersion::V1
            } else {
                BinaryVersion::Absent
            }
        );
        assert_eq!(
            dialect.discard_event_journal,
            if journal.is_some() {
                BinaryVersion::V1
            } else {
                BinaryVersion::Absent
            }
        );
        assert_eq!(
            reopened
                .state_member("discard_effect_origin_version")
                .is_some(),
            origin.is_some()
        );
        assert_eq!(
            reopened
                .state_member("discard_event_journal_version")
                .is_some(),
            journal.is_some()
        );
    }
}

#[test]
fn abilities_explicit_null_rejected_on_all_6_null_strict_markers() {
    for marker in NULL_REJECTED_STATE_MARKERS {
        let mut state = full_current_state();
        state[marker] = Value::Null;
        let verified = verified_from_value(&state);
        let err = read_from_verified(&verified, None)
            .expect_err(&format!("explicit null on state.{marker} must reject"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "state.{marker} null must return InvalidData"
        );
    }

    for marker in NULL_REJECTED_CONFIG_MARKERS {
        let mut state = full_current_state();
        state["config"][marker] = Value::Null;
        let verified = verified_from_value(&state);
        let err = read_from_verified(&verified, None)
            .expect_err(&format!("explicit null on config.{marker} must reject"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "config.{marker} null must return InvalidData"
        );
    }
}

#[test]
fn abilities_saga_and_legend_accept_state_null_but_reject_manifest_null() {
    for marker in MANIFEST_NULL_REJECTED_MARKERS {
        let mut state = full_current_state();
        state[marker] = Value::Null;
        let mut manifest = full_current_manifest();
        manifest.remove(marker);

        // State null without manifest null is accepted as historical None.
        let verified = verified_from_value(&state);
        let dialect = read_from_verified(&verified, Some(&manifest))
            .expect(&format!("state.{marker}: null should be accepted as None"))
            .dialect;
        match marker {
            "saga_intrinsic_ability_version" => {
                assert_eq!(
                    dialect.saga_intrinsic_ability,
                    SagaIntrinsicAbilityVersion::Absent
                );
            }
            "legend_rule_choice_version" => {
                assert_eq!(dialect.legend_rule_choice, BinaryVersion::Absent);
            }
            _ => unreachable!(),
        }

        // Explicit null in manifest.format must fail provenance validation.
        let mut null_manifest = manifest.clone();
        null_manifest.insert(
            marker.to_owned(),
            RawValue::from_string("null".to_owned()).unwrap(),
        );
        let err = read_from_verified(&verified, Some(&null_manifest))
            .expect_err(&format!("manifest.format.{marker}: null must reject"));
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "manifest.format.{marker}: null must return InvalidData"
        );
    }
}

#[test]
fn abilities_manifest_and_checkpoint_mismatch_fails_closed() {
    let verified = verified_from_value(&full_current_state());

    for (marker, wrong_manifest_value) in [
        ("evoke_resolution_version", "null"),
        ("discard_effect_origin_version", "null"),
        ("discard_event_journal_version", "null"),
        ("saga_intrinsic_ability_version", "1"),
        ("rad_trigger_version", "null"),
        ("legend_rule_choice_version", "null"),
    ] {
        let mut manifest = full_current_manifest();
        if wrong_manifest_value == "null" {
            manifest.remove(marker);
        } else {
            manifest.insert(
                marker.to_owned(),
                RawValue::from_string(wrong_manifest_value.to_owned()).unwrap(),
            );
        }
        let err = read_from_verified(&verified, Some(&manifest))
            .expect_err(&format!("manifest mismatch for {marker} must fail"));
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn abilities_auto_order_policy_distinguishes_absent_v1_and_v2() {
    let absent = AbilitiesDialect {
        identical_trigger_order: IdenticalTriggerOrderVersion::Absent,
        ..base_dialect()
    };
    let v1 = AbilitiesDialect {
        identical_trigger_order: IdenticalTriggerOrderVersion::V1,
        ..base_dialect()
    };
    let v2 = AbilitiesDialect {
        identical_trigger_order: IdenticalTriggerOrderVersion::V2,
        ..base_dialect()
    };

    assert_eq!(auto_order_policy(&absent, true), (false, false));
    assert_eq!(auto_order_policy(&v1, true), (true, false));
    assert_eq!(auto_order_policy(&v2, false), (true, false));
    assert_eq!(auto_order_policy(&v2, true), (true, true));
}

#[test]
fn abilities_saga_allows_read_ahead_grants_only_on_v2() {
    let absent = AbilitiesDialect {
        saga_intrinsic_ability: SagaIntrinsicAbilityVersion::Absent,
        ..base_dialect()
    };
    let v1 = AbilitiesDialect {
        saga_intrinsic_ability: SagaIntrinsicAbilityVersion::V1,
        ..base_dialect()
    };
    let v2 = AbilitiesDialect {
        saga_intrinsic_ability: SagaIntrinsicAbilityVersion::V2,
        ..base_dialect()
    };

    assert!(!saga_allows_read_ahead_grants(&absent));
    assert!(!saga_allows_read_ahead_grants(&v1));
    assert!(saga_allows_read_ahead_grants(&v2));
}

#[test]
fn abilities_validate_evoke_context_allows_historical_v2_when_absent_and_rejects_bad_evoke() {
    let ctx_v3 = raw_map(json!({
        "evoke": true,
        "evoke_source_identity_version": 3,
        "source_logical_object_id": "obj-mulldrifter@1"
    }));
    let ctx_v2 = raw_map(json!({
        "evoke": true,
        "evoke_source_identity_version": 2,
        "source_logical_object_id": "obj-mulldrifter@1"
    }));

    let parsed_v3 = validate_evoke_context(&ctx_v3, "state.stack[0].context")
        .expect("v3 evoke context must validate")
        .expect("evoke context must be present");
    assert_eq!(
        parsed_v3.source_identity_version,
        EvokeSourceIdentityVersion::V3
    );
    assert_eq!(parsed_v3.source_logical_object_id, "obj-mulldrifter@1");

    let parsed_v2 = validate_evoke_context(&ctx_v2, "state.stack[0].context")
        .expect("historical v2 evoke context must validate")
        .expect("evoke context must be present");
    assert_eq!(
        parsed_v2.source_identity_version,
        EvokeSourceIdentityVersion::V2
    );

    // Absent evoke_source_identity_version returns Ok(None).
    assert_eq!(
        validate_evoke_context(&raw_map(json!({})), "state.stack[0].context")
            .expect("absent evoke_source_identity_version must be Ok(None)"),
        None
    );

    // evoke != true (false or absent) must always reject.
    let ctx_evoke_false = raw_map(json!({
        "evoke": false,
        "evoke_source_identity_version": 3,
        "source_logical_object_id": "obj-mulldrifter@1"
    }));
    let ctx_evoke_missing = raw_map(json!({
        "evoke_source_identity_version": 3,
        "source_logical_object_id": "obj-mulldrifter@1"
    }));
    for bad in [&ctx_evoke_false, &ctx_evoke_missing] {
        assert_eq!(
            validate_evoke_context(bad, "state.stack[0].context")
                .expect_err("evoke != true must reject")
                .kind(),
            ErrorKind::InvalidData
        );
    }

    // Empty or missing source_logical_object_id must reject.
    let ctx_empty_source = raw_map(json!({
        "evoke": true,
        "evoke_source_identity_version": 3,
        "source_logical_object_id": ""
    }));
    assert_eq!(
        validate_evoke_context(&ctx_empty_source, "state.stack[0].context")
            .expect_err("empty source_logical_object_id must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Unsupported version must reject.
    let ctx_bad_version = raw_map(json!({
        "evoke": true,
        "evoke_source_identity_version": 4,
        "source_logical_object_id": "obj-mulldrifter@1"
    }));
    assert!(matches!(
        validate_evoke_context(&ctx_bad_version, "state.stack[0].context")
            .expect_err("unsupported evoke_source_identity_version must reject")
            .kind(),
        ErrorKind::InvalidData | ErrorKind::Unsupported
    ));
}

#[test]
fn abilities_validate_discard_origin_rejects_mismatched_stack_ref_controller_or_schema() {
    let valid_origin = raw_value(json!({
        "schema_version": 1,
        "stack_ref": "stack-item-wits-end",
        "controller": "p1",
        "kind": "spell"
    }));

    let parsed = validate_discard_origin(
        &valid_origin,
        Some("stack-item-wits-end"),
        Some("p1"),
        "state.stack[0].context._discard_effect_origin",
    )
    .expect("matching discard origin must validate");
    assert_eq!(parsed.kind, ResolvingStackKind::Spell);

    // Mismatched stack_ref.
    assert_eq!(
        validate_discard_origin(
            &valid_origin,
            Some("stack-other"),
            Some("p1"),
            "state.stack[0].context._discard_effect_origin",
        )
        .expect_err("mismatched stack_ref must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Mismatched controller.
    assert_eq!(
        validate_discard_origin(
            &valid_origin,
            Some("stack-item-wits-end"),
            Some("p2"),
            "state.stack[0].context._discard_effect_origin",
        )
        .expect_err("mismatched controller must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Wrong schema_version.
    let bad_schema = raw_value(json!({
        "schema_version": 2,
        "stack_ref": "stack-item-wits-end",
        "controller": "p1",
        "kind": "spell"
    }));
    assert!(matches!(
        validate_discard_origin(
            &bad_schema,
            Some("stack-item-wits-end"),
            Some("p1"),
            "state.stack[0].context._discard_effect_origin",
        )
        .expect_err("schema_version != 1 must reject")
        .kind(),
        ErrorKind::InvalidData | ErrorKind::Unsupported
    ));

    // Non-resolving kind.
    let bad_kind = raw_value(json!({
        "schema_version": 1,
        "stack_ref": "stack-item-wits-end",
        "controller": "p1",
        "kind": "land"
    }));
    assert_eq!(
        validate_discard_origin(
            &bad_kind,
            Some("stack-item-wits-end"),
            Some("p1"),
            "state.stack[0].context._discard_effect_origin",
        )
        .expect_err("non-resolving kind must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Absent marker on state must reject bound discard origin on stack.
    let mut state = full_current_state();
    state
        .as_object_mut()
        .unwrap()
        .remove("discard_effect_origin_version");
    state["stack"] = json!([{
        "ref": "stack-item-wits-end",
        "controller": "p1",
        "context": {
            "_discard_effect_origin": {
                "schema_version": 1,
                "stack_ref": "stack-item-wits-end",
                "controller": "p1",
                "kind": "spell"
            }
        }
    }]);
    let verified = verified_from_value(&state);
    assert_eq!(
        read_from_verified(&verified, None)
            .expect_err("absent discard_effect_origin_version must reject bound origin")
            .kind(),
        ErrorKind::InvalidData
    );
}

fn legend_plan_value(groups: Value) -> Value {
    json!({
        "schema_version": 1,
        "frame": {
            "active_player": "p1",
            "active_seats": ["p1", "p2"],
            "battlefield": [
                { "object_id": "obj-cmd-1" },
                { "object_id": "obj-cmd-2" }
            ],
            "phase": "main",
            "stack_refs": [],
            "step": "precombat",
            "turn_order": ["p1", "p2"],
            "turn_sequence": 1
        },
        "groups": groups,
        "kept": ["obj-cmd-1"],
        "player_order": ["p1", "p2"]
    })
}

fn legend_decision_raw(plan: Value) -> Box<RawValue> {
    raw_value(json!({
        "continuation": {
            "selection": {
                "operation_id": "selection.nontarget.legend-batch.v1",
                "payload": {
                    "plan": plan
                }
            }
        }
    }))
}

#[test]
fn abilities_validate_legend_decision_checks_version_frame_order_and_duplicate_groups() {
    let valid_group = json!({
        "controller": "p1",
        "name": "Legendary Test",
        "candidates": [
            { "object_id": "obj-cmd-1", "logical_object_id": "loid-1", "ref": "ref-1" },
            { "object_id": "obj-cmd-2", "logical_object_id": "loid-2", "ref": "ref-2" }
        ]
    });
    let valid_decision = legend_decision_raw(legend_plan_value(json!([valid_group.clone()])));

    assert_eq!(
        validate_legend_decision(
            Some(&valid_decision),
            BinaryVersion::V1,
            "state.pending_decision",
        )
        .expect("matching v1 legend plan must validate"),
        LegendDecisionMode::StateBasedBatch
    );

    // Absent/legacy version rejects pending legend batch plan.
    assert_eq!(
        validate_legend_decision(
            Some(&valid_decision),
            BinaryVersion::Absent,
            "state.pending_decision",
        )
        .expect_err("absent legend_rule_choice_version must reject batch plan")
        .kind(),
        ErrorKind::InvalidData
    );

    // Controller not present in player_order must reject.
    let bad_controller_group = json!({
        "controller": "p3",
        "name": "Legendary Test",
        "candidates": [
            { "object_id": "obj-cmd-1", "logical_object_id": "loid-1", "ref": "ref-1" },
            { "object_id": "obj-cmd-2", "logical_object_id": "loid-2", "ref": "ref-2" }
        ]
    });
    let bad_controller = legend_decision_raw(legend_plan_value(json!([bad_controller_group])));
    assert_eq!(
        validate_legend_decision(
            Some(&bad_controller),
            BinaryVersion::V1,
            "state.pending_decision",
        )
        .expect_err("controller outside player_order must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Duplicate object_id within a group must reject.
    let dup_cand_group = json!({
        "controller": "p1",
        "name": "Legendary Test",
        "candidates": [
            { "object_id": "obj-cmd-1", "logical_object_id": "loid-1", "ref": "ref-1" },
            { "object_id": "obj-cmd-1", "logical_object_id": "loid-1", "ref": "ref-1" }
        ]
    });
    let dup_cand = legend_decision_raw(legend_plan_value(json!([dup_cand_group])));
    assert_eq!(
        validate_legend_decision(
            Some(&dup_cand),
            BinaryVersion::V1,
            "state.pending_decision",
        )
        .expect_err("duplicate candidate object_id must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Empty groups must reject.
    let empty_groups = legend_decision_raw(legend_plan_value(json!([])));
    assert_eq!(
        validate_legend_decision(
            Some(&empty_groups),
            BinaryVersion::V1,
            "state.pending_decision",
        )
        .expect_err("empty legend groups must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Absent pending_decision returns mode matching version.
    assert_eq!(
        validate_legend_decision(None, BinaryVersion::Absent, "state.pending_decision")
            .expect("absent decision must validate"),
        LegendDecisionMode::LegacySingle
    );
}

#[test]
fn abilities_wrong_types_future_versions_and_rollback_leave_checkpoint_unchanged() {
    let bad_state_cases: [(&str, Value); 19] = [
        ("evoke_resolution_version", json!(2)),
        ("evoke_resolution_version", json!(4)),
        ("evoke_resolution_version", json!(true)),
        ("evoke_resolution_version", json!("3")),
        ("evoke_resolution_version", json!(3.0)),
        ("evoke_resolution_version", json!(-1)),
        ("discard_effect_origin_version", json!(0)),
        ("discard_effect_origin_version", json!(2)),
        ("discard_effect_origin_version", json!(true)),
        ("discard_event_journal_version", json!(0)),
        ("discard_event_journal_version", json!(2)),
        ("discard_event_journal_version", json!("1")),
        ("saga_intrinsic_ability_version", json!(0)),
        ("saga_intrinsic_ability_version", json!(3)),
        ("saga_intrinsic_ability_version", json!(true)),
        ("saga_intrinsic_ability_version", json!(2.0)),
        ("rad_trigger_version", json!(0)),
        ("rad_trigger_version", json!(2)),
        ("legend_rule_choice_version", json!(2)),
    ];

    for (marker, bad_value) in bad_state_cases {
        let mut state = full_current_state();
        state[marker] = bad_value.clone();
        let verified = verified_from_value(&state);
        let before_hash = verified.state_hash().to_owned();
        let before_raw = verified
            .state_member(marker)
            .map(|r| r.get().to_owned());

        let err = read_from_verified(&verified, None)
            .expect_err(&format!("state.{marker}={bad_value} must fail"));
        assert!(
            matches!(err.kind(), ErrorKind::InvalidData | ErrorKind::Unsupported),
            "unexpected error kind {:?} for state.{marker}={bad_value}",
            err.kind()
        );
        assert_eq!(
            verified.state_hash(),
            before_hash,
            "failed admission must not mutate state_hash"
        );
        assert_eq!(
            verified.state_member(marker).map(|r| r.get().to_owned()),
            before_raw,
            "failed admission must not mutate state.{marker}"
        );
    }

    let bad_config_cases: [(&str, Value); 8] = [
        ("identical_trigger_order_version", json!(0)),
        ("identical_trigger_order_version", json!(3)),
        ("identical_trigger_order_version", json!(true)),
        ("identical_trigger_order_version", json!(1.0)),
        ("identical_trigger_order_version", json!("2")),
        ("connive_occurrence_type_version", json!(0)),
        ("connive_occurrence_type_version", json!(2)),
        ("connive_occurrence_type_version", json!(true)),
    ];

    for (marker, bad_value) in bad_config_cases {
        let mut state = full_current_state();
        state["config"][marker] = bad_value.clone();
        let verified = verified_from_value(&state);
        let before_hash = verified.state_hash().to_owned();

        let err = read_from_verified(&verified, None)
            .expect_err(&format!("config.{marker}={bad_value} must fail"));
        assert!(
            matches!(err.kind(), ErrorKind::InvalidData | ErrorKind::Unsupported),
            "unexpected error kind {:?} for config.{marker}={bad_value}",
            err.kind()
        );
        assert_eq!(
            verified.state_hash(),
            before_hash,
            "failed admission must not mutate state_hash"
        );
    }

    // Touch MarkerPresence to match module convention.
    let _ = MarkerPresence::Absent;
}
