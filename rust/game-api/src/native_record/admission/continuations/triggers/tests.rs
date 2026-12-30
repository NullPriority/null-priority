use std::io::ErrorKind;

use _quorune_rules_native::game::events::DelayClock;
use _quorune_rules_native::game::state::SeatId;

use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    LiveObjectIncarnation, apply_to_draft, check_native_runtime_support, fire_due_delays,
    prune_inactive_and_expired, validate_sources_and_incarnations, verify_round_trip,
};
use super::read::{DELAYED_TRIGGERS_KEY, PENDING_TRIGGER_BATCHES_KEY, read_triggers};

fn base_state_json(delayed_json: &str, batches_json: &str) -> String {
    format!(
        r#"{{"game_id":"g-trig","revision":1,"turn_sequence":4,"event_sequence":10,"turn_order":["p1","p2"],"{DELAYED_TRIGGERS_KEY}":{delayed_json},"{PENDING_TRIGGER_BATCHES_KEY}":{batches_json}}}"#
    )
}

fn p1_p2_seats() -> Vec<String> {
    vec!["p1".to_owned(), "p2".to_owned()]
}

fn sample_live_objects() -> Vec<LiveObjectIncarnation> {
    vec![LiveObjectIncarnation {
        object_id: "obj-1".to_owned(),
        logical_object_id: Some("obj-1@g2".to_owned()),
        controller: "p1".to_owned(),
        zone_change_counter: 2,
    }]
}

#[test]
fn round_trip_restores_dropped_and_mutated_fields_on_transient_draft() {
    let delayed = r#"[
        {
            "trigger_id": "1",
            "controller": "p1",
            "source_object_id": "obj-1",
            "source_logical_object_id": "obj-1@g2",
            "event_kind": "end_step",
            "condition": {"turn": 4},
            "stack_template": {"card": "c1", "ability": "a1"},
            "cause": 3
        },
        {
            "trigger_id": "2",
            "controller": "p2",
            "event_kind": "upkeep",
            "condition": {"turn": 5, "active": "p2"},
            "stack_template": {"card": "c2", "ability": "a2"},
            "cause": 5
        }
    ]"#;
    let batches = r#"[
        {
            "batch_id": "b1",
            "ref": "TB1",
            "apnap_order": ["p1", "p2"],
            "groups": [
                {
                    "controller": "p1",
                    "items": [{"ref": "TI1", "trigger_id": "1"}]
                },
                {
                    "controller": "p2",
                    "second_pass": true,
                    "items": [{"ref": "TI2", "trigger_id": "2"}]
                }
            ],
            "turn_sequence": 4,
            "priority_epoch": 2,
            "placement_started": true,
            "schema_version": 1
        }
    ]"#;

    let verified = test_verified_from_json(&base_state_json(delayed, batches));
    let input = read_triggers(&verified).expect("valid triggers checkpoint should decode");
    assert_eq!(input.delayed_triggers.len(), 2);
    assert_eq!(input.pending_trigger_batches.len(), 1);
    assert!(input.delayed_triggers[1].source_logical_object_id.is_none());
    assert!(input.delayed_triggers[1].referred_object_ids.is_empty());

    let mut draft = verified.draft();
    // Simulate dropped and mutated fields on the transient draft before restoration.
    draft.remove(DELAYED_TRIGGERS_KEY).unwrap();
    draft.set(PENDING_TRIGGER_BATCHES_KEY, &Vec::<u8>::new()).unwrap();

    apply_to_draft(&input, 4, &p1_p2_seats(), &sample_live_objects(), &mut draft)
        .expect("apply_to_draft should restore validated triggers");

    let encoded = draft.encode().expect("draft should encode");
    let reopened = test_reopen_encoded(&encoded, "g-trig").expect("cold reopen should succeed");
    verify_round_trip(&input, &reopened).expect("round-trip should preserve triggers");
}

#[test]
fn rejects_stale_source_logical_object_id_incarnation() {
    let delayed = r#"[{
        "trigger_id": "1",
        "controller": "p1",
        "source_object_id": "obj-1",
        "source_logical_object_id": "obj-1@g1",
        "event_kind": "end_step",
        "condition": {"turn": 4},
        "stack_template": {"card": "c1", "ability": "a1"}
    }]"#;
    let verified = test_verified_from_json(&base_state_json(delayed, "[]"));
    let input = read_triggers(&verified).expect("syntax valid");

    let err = validate_sources_and_incarnations(&input, &p1_p2_seats(), &sample_live_objects())
        .expect_err("stale incarnation must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn one_shot_expiry_and_inactive_queue_removal() {
    let delayed = r#"[
        {
            "trigger_id": "1",
            "controller": "p1",
            "event_kind": "end_step",
            "condition": {"turn": 4},
            "stack_template": {"card": "c1", "ability": "a1"},
            "once": true,
            "created_turn_sequence": 2,
            "expires_turn_sequence": 5,
            "active": true
        },
        {
            "trigger_id": "2",
            "controller": "p1",
            "event_kind": "end_step",
            "condition": {"turn": 4},
            "stack_template": {"card": "c2", "ability": "a2"},
            "once": false,
            "created_turn_sequence": 2,
            "expires_turn_sequence": 6,
            "active": true
        },
        {
            "trigger_id": "3",
            "controller": "p1",
            "event_kind": "end_step",
            "condition": {"turn": 4},
            "stack_template": {"card": "c3", "ability": "a3"},
            "active": false
        },
        {
            "trigger_id": "4",
            "controller": "p1",
            "event_kind": "upkeep",
            "condition": {"turn": 3, "active": "p1"},
            "stack_template": {"card": "c4", "ability": "a4"},
            "created_turn_sequence": 1,
            "expires_turn_sequence": 3,
            "active": true
        }
    ]"#;
    let verified = test_verified_from_json(&base_state_json(delayed, "[]"));
    let mut input = read_triggers(&verified).expect("should decode");

    let fired = fire_due_delays(&mut input, DelayClock::EndStep { turn: 4 }, 4, &p1_p2_seats());
    assert_eq!(fired.len(), 2, "only live, unexpired due EndStep delays fire");
    assert_eq!(fired[0].trigger_id, "1");
    assert_eq!(fired[1].trigger_id, "2");
    assert_eq!(input.delayed_triggers.len(), 1, "one-shot, inactive, and expired removed");
    assert_eq!(input.delayed_triggers[0].trigger_id, "2");

    // Departed controller pruning.
    let removed = prune_inactive_and_expired(&mut input, 4, &["p2".to_owned()]);
    assert_eq!(removed, 1);
    assert!(input.delayed_triggers.is_empty());

    // Verify Upkeep clock matching helper via SeatId.
    let upkeep = r#"[{
        "trigger_id": "5",
        "controller": "p1",
        "event_kind": "upkeep",
        "condition": {"turn": 4, "active": "p1"},
        "stack_template": {"card": "c5", "ability": "a5"}
    }]"#;
    let mut upkeep_input = read_triggers(&test_verified_from_json(&base_state_json(upkeep, "[]")))
        .expect("upkeep delay decodes");
    let upkeep_fired = fire_due_delays(
        &mut upkeep_input,
        DelayClock::Upkeep {
            turn: 4,
            active: SeatId(0),
        },
        4,
        &p1_p2_seats(),
    );
    assert_eq!(upkeep_fired.len(), 1);
    assert!(upkeep_input.delayed_triggers.is_empty());
}

#[test]
fn accepts_real_stock_delayed_trigger_and_pending_occurrence_round_trip() {
    let delayed = r#"[{
        "trigger_id": "ab185ba7eb765ef28b05d6c907478b11",
        "ref": "DT1",
        "controller": "p1",
        "label": "Sample delay",
        "source_object_id": null,
        "event_kind": "end_step",
        "condition": {},
        "stack_template": {},
        "once": true,
        "created_turn_sequence": 1,
        "expires_turn_sequence": null,
        "active": true
    }]"#;
    let batches = r#"[{
        "batch_id": "b-stock-1",
        "ref": "TB1",
        "apnap_order": ["p1", "p2"],
        "groups": [
            {
                "controller": "p1",
                "items": [{
                    "stack_id": "occ-1",
                    "ref": "S1",
                    "kind": "triggered_ability",
                    "controller": "p1",
                    "label": "Stock ETB trigger",
                    "card_object_id": "obj-1",
                    "source_object_id": "obj-1",
                    "semantic_key": "card.etb.draw",
                    "targets": [],
                    "modes": [],
                    "x_value": null,
                    "chosen_face": null,
                    "notes": "",
                    "default_destination": null,
                    "visibility": [],
                    "context": {
                        "event": "zone.enter",
                        "source_logical_object_id": "obj-1@g2",
                        "source_zone": "battlefield",
                        "trigger_target_selection_pending": false
                    },
                    "referred_object_ids": []
                }]
            }
        ],
        "turn_sequence": 4,
        "priority_epoch": 1,
        "placement_started": false,
        "schema_version": 1
    }]"#;

    let verified = test_verified_from_json(&base_state_json(delayed, batches));
    let input = read_triggers(&verified).expect("real stock delayed + pending shapes decode");
    check_native_runtime_support(&input).expect("ordinary stock one-shot delay is supported");
    assert_eq!(input.delayed_triggers[0].trigger_id, "ab185ba7eb765ef28b05d6c907478b11");
    assert_eq!(input.delayed_triggers[0].reference, "DT1");
    assert_eq!(
        input.pending_trigger_batches[0].groups[0].items[0]
            .stack_id
            .as_deref(),
        Some("occ-1")
    );

    let mut draft = verified.draft();
    draft.remove(DELAYED_TRIGGERS_KEY).unwrap();
    draft.remove(PENDING_TRIGGER_BATCHES_KEY).unwrap();
    apply_to_draft(&input, 4, &p1_p2_seats(), &sample_live_objects(), &mut draft)
        .expect("apply_to_draft should preserve stock payloads");
    let encoded = draft.encode().expect("draft should encode");
    let reopened = test_reopen_encoded(&encoded, "g-trig").expect("cold reopen should succeed");
    verify_round_trip(&input, &reopened).expect("stock round-trip should match verbatim");

    // Controller mismatch on stock pending item -> InvalidData.
    let bad_ctrl = r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1","p2"],"groups":[{"controller":"p1","items":[{"stack_id":"occ-1","ref":"S1","kind":"triggered_ability","controller":"p2","label":"Wrong controller"}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1}]"#;
    let err = read_triggers(&test_verified_from_json(&base_state_json("[]", bad_ctrl)))
        .expect_err("mismatched item controller must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Unknown key on stock pending item -> Unsupported.
    let unknown_key = r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1"],"groups":[{"controller":"p1","items":[{"stack_id":"occ-1","ref":"S1","kind":"triggered_ability","controller":"p1","label":"Bad key","mystery":true}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1}]"#;
    let err = read_triggers(&test_verified_from_json(&base_state_json("[]", unknown_key)))
        .expect_err("unknown stock key must return Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
}

#[test]
fn explicit_unsupported_for_missing_core_features() {
    let cases = [
        (
            "legacy_string_id",
            r#"[{"trigger_id":"DT1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{}}]"#,
        ),
        (
            "non_dt_ref_field",
            r#"[{"trigger_id":"1","ref":"R1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{}}]"#,
        ),
        (
            "watcher_predicate",
            r#"[{"trigger_id":"1","controller":"p1","event_kind":"spell_cast","condition":{"next_cast_copy":true},"stack_template":{}}]"#,
        ),
        (
            "once_flag_false",
            r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"once":false}]"#,
        ),
        (
            "expires_turn_sequence",
            r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"expires_turn_sequence":5}]"#,
        ),
        (
            "active_flag_false",
            r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"active":false}]"#,
        ),
        (
            "referred_object_ids",
            r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"referred_object_ids":["obj-1","obj-1"]}]"#,
        ),
    ];

    for (name, delayed) in cases {
        let verified = test_verified_from_json(&base_state_json(delayed, "[]"));
        let input = read_triggers(&verified)
            .unwrap_or_else(|err| panic!("case {name} should decode before core gate: {err}"));
        let err = check_native_runtime_support(&input)
            .expect_err(&format!("case {name} must return Unsupported"));
        assert_eq!(err.kind(), ErrorKind::Unsupported, "case {name}");
    }
}

#[test]
fn rollback_on_error_leaves_draft_unchanged() {
    let delayed = r#"[{
        "trigger_id": "1",
        "controller": "p1",
        "source_object_id": "obj-1",
        "source_logical_object_id": "obj-1@stale",
        "event_kind": "end_step",
        "condition": {"turn": 4},
        "stack_template": {"card": "c1", "ability": "a1"}
    }]"#;
    let verified = test_verified_from_json(&base_state_json(delayed, "[]"));
    let input = read_triggers(&verified).expect("should decode");

    let mut draft = verified.draft();
    let before_delayed = draft
        .state_member(DELAYED_TRIGGERS_KEY)
        .map(|raw| raw.get().to_owned());
    let before_batches = draft
        .state_member(PENDING_TRIGGER_BATCHES_KEY)
        .map(|raw| raw.get().to_owned());

    let err = apply_to_draft(&input, 4, &p1_p2_seats(), &sample_live_objects(), &mut draft)
        .expect_err("stale incarnation must abort apply_to_draft");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(
        draft
            .state_member(DELAYED_TRIGGERS_KEY)
            .map(|raw| raw.get().to_owned()),
        before_delayed
    );
    assert_eq!(
        draft
            .state_member(PENDING_TRIGGER_BATCHES_KEY)
            .map(|raw| raw.get().to_owned()),
        before_batches
    );
}

#[test]
fn rejects_malformed_pending_batches_and_delayed_bounds() {
    let malformed_batches = [
        r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1","p2"],"groups":[],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1}]"#,
        r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1","p2"],"groups":[{"controller":"p2","items":[{"ref":"TI1"}]},{"controller":"p1","items":[{"ref":"TI2"}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1}]"#,
        r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1","p2"],"groups":[{"controller":"p1","items":[{"ref":"TI1"}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1},{"batch_id":"b2","ref":"TB2","apnap_order":["p1","p2"],"groups":[{"controller":"p2","items":[{"ref":"TI2"}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":true,"schema_version":1}]"#,
    ];
    for batches in malformed_batches {
        let verified = test_verified_from_json(&base_state_json("[]", batches));
        let err = read_triggers(&verified).expect_err("malformed batch must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }

    let unsupported_schema = r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1"],"groups":[{"controller":"p1","items":[{"ref":"TI1"}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":2}]"#;
    let err = read_triggers(&test_verified_from_json(&base_state_json("[]", unsupported_schema)))
        .expect_err("unknown schema_version must be Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let malformed_delays = [
        r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"created_turn_sequence":4,"expires_turn_sequence":3}]"#,
        r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":4},"stack_template":{},"referred_object_ids":["obj-1",""]}]"#,
        r#"[{"trigger_id":"1","controller":"p1","source_logical_object_id":"obj-1@g1","event_kind":"end_step","condition":{"turn":4},"stack_template":{}}]"#,
    ];
    for delayed in malformed_delays {
        let verified = test_verified_from_json(&base_state_json(delayed, "[]"));
        let err = read_triggers(&verified).expect_err("malformed delayed trigger must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}
