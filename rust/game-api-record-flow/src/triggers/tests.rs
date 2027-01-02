use std::collections::BTreeSet;
use std::io::ErrorKind;

use _np_rules_native::game::events::{DelayClock, DelayRepetition, UsageLimit};
use _np_rules_native::game::state::SeatId;

use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    LiveObjectIncarnation, TriggerRecheckOutcome, apply_to_draft, check_native_runtime_support,
    check_pending_item_runtime_support, check_registered_delay_support,
    check_trigger_limit_live_vs_event, fire_due_delays, has_waiting_trigger_for_source,
    holds_battle_or_saga_from_sba, prune_inactive_and_expired, recheck_intervening_if,
    validate_referred_lki_entries, validate_sources_and_incarnations, verify_round_trip,
};
use super::read::{
    DELAYED_TRIGGERS_KEY, PENDING_TRIGGER_BATCHES_KEY, TriggerFamily, read_triggers,
};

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

    let mut combat = input.clone();
    combat.delayed_triggers.truncate(1);
    let delay = &mut combat.delayed_triggers[0];
    delay.clock = super::read::DelayedTriggerClock::Native(DelayClock::BeginningCombat { turn: 4 });
    assert_eq!(delay.clock_turn(), Some(4));
    delay.expires_turn_sequence = Some(3);
    assert_eq!(check_registered_delay_support(delay).unwrap_err().kind(), ErrorKind::InvalidData);
    delay.expires_turn_sequence = Some(4);
    check_registered_delay_support(delay).unwrap();
    assert!(fire_due_delays(&mut combat, DelayClock::BeginningCombat { turn: 3 }, 3, &p1_p2_seats()).is_empty());
    assert!(fire_due_delays(&mut combat, DelayClock::EndOfCombat { turn: 3 }, 3, &p1_p2_seats()).is_empty());
    assert_eq!(fire_due_delays(&mut combat, DelayClock::BeginningCombat { turn: 4 }, 4, &p1_p2_seats()).len(), 1);

    // Spell-cast watchers carry a turn bound but never fire on step boundaries.
    let mut watcher = input.clone();
    watcher.delayed_triggers.truncate(1);
    let delay = &mut watcher.delayed_triggers[0];
    delay.clock = super::read::DelayedTriggerClock::Native(DelayClock::SameTurnSpellCast {
        turn: 4,
        caster: SeatId(0),
        scope: _np_rules_native::game::artifacts::instruction::NextCastSpellScope::InstantOrSorcery,
        maximum_mana_value: Some(4),
    });
    assert_eq!(delay.clock_turn(), Some(4));
    delay.expires_turn_sequence = Some(3);
    assert_eq!(check_registered_delay_support(delay).unwrap_err().kind(), ErrorKind::InvalidData);
    delay.expires_turn_sequence = Some(4);
    check_registered_delay_support(delay).expect("inclusive watcher expiry");
    assert!(fire_due_delays(&mut watcher, DelayClock::EndStep { turn: 4 }, 4, &p1_p2_seats()).is_empty());
    assert_eq!(watcher.delayed_triggers.len(), 1);
    assert_eq!(prune_inactive_and_expired(&mut watcher, 5, &p1_p2_seats()), 1);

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
fn trigger_limits_intervening_if_lki_and_specialized_families() {
    // EachBoundary repeating delayed trigger + LKI referred IDs pass registered support.
    let delayed = r#"[{
        "trigger_id": "1",
        "controller": "p1",
        "event_kind": "end_step",
        "condition": {"turn": 4},
        "stack_template": {"card": "c1", "ability": "a1"},
        "once": false,
        "created_turn_sequence": 2,
        "expires_turn_sequence": 6,
        "active": true,
        "referred_object_ids": ["lki-obj-9"]
    }]"#;
    let batches = r#"[{
        "batch_id": "b-fam-1",
        "ref": "TB1",
        "apnap_order": ["p1", "p2"],
        "groups": [
            {
                "controller": "p1",
                "items": [
                    {
                        "stack_id": "occ-battle",
                        "ref": "S1",
                        "kind": "triggered_ability",
                        "controller": "p1",
                        "label": "Battle Zero Defense",
                        "source_object_id": "battle-1",
                        "semantic_key": "battle.defeated",
                        "context": {
                            "trigger_family": "battle_zero_defense",
                            "trigger_limit": "once_per_turn_live_incarnation",
                            "intervening_condition_controller": "p1",
                            "intervening_condition": {"kind": "controls_artifact"}
                        }
                    },
                    {
                        "stack_id": "occ-saga",
                        "ref": "S2",
                        "kind": "triggered_ability",
                        "controller": "p1",
                        "label": "Saga Final Chapter",
                        "source_object_id": "saga-1",
                        "semantic_key": "saga.final",
                        "context": {
                            "trigger_family": "saga_final_chapter",
                            "trigger_limit": "once_per_turn_event_incarnation"
                        }
                    },
                    {
                        "stack_id": "occ-echo",
                        "ref": "S3",
                        "kind": "triggered_ability",
                        "controller": "p1",
                        "label": "Echo",
                        "context": {"trigger_family": "echo"}
                    },
                    {
                        "stack_id": "occ-ward",
                        "ref": "S4",
                        "kind": "triggered_ability",
                        "controller": "p1",
                        "label": "Ward",
                        "context": {"trigger_family": "ward"}
                    },
                    {
                        "stack_id": "occ-soulbond",
                        "ref": "S5",
                        "kind": "triggered_ability",
                        "controller": "p1",
                        "label": "Soulbond",
                        "context": {"trigger_family": "soulbond"}
                    }
                ]
            }
        ],
        "turn_sequence": 4,
        "priority_epoch": 1,
        "placement_started": false,
        "schema_version": 1
    }]"#;

    let verified = test_verified_from_json(&base_state_json(delayed, batches));
    let input = read_triggers(&verified).expect("specialized trigger checkpoint decodes");
    let delay = &input.delayed_triggers[0];
    assert_eq!(delay.repetition(), DelayRepetition::EachBoundary);
    check_registered_delay_support(delay).expect("v6 registered delay validates");
    validate_referred_lki_entries(delay, &["lki-obj-9".to_owned()]).expect("LKI present");
    assert_eq!(
        validate_referred_lki_entries(delay, &["other".to_owned()])
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let items = &input.pending_trigger_batches[0].groups[0].items;
    assert_eq!(items[0].trigger_family, TriggerFamily::BattleZeroDefense);
    assert_eq!(
        items[0].trigger_limit,
        Some(UsageLimit::OncePerTurnLiveIncarnation)
    );
    assert_eq!(items[1].trigger_family, TriggerFamily::SagaFinalChapter);
    assert_eq!(
        items[1].trigger_limit,
        Some(UsageLimit::OncePerTurnEventIncarnation)
    );
    assert_eq!(items[2].trigger_family, TriggerFamily::Echo);
    assert_eq!(items[3].trigger_family, TriggerFamily::Ward);
    assert_eq!(items[4].trigger_family, TriggerFamily::Soulbond);

    // Live vs event incarnation limit separation.
    let mut seen_live = BTreeSet::new();
    seen_live.insert("battle.defeated@live-1".to_owned());
    let seen_event = BTreeSet::new();
    assert!(
        !check_trigger_limit_live_vs_event(
            &items[0],
            Some("live-1"),
            Some("ev-1"),
            &seen_live,
            &seen_event,
        )
        .expect("live check")
    );
    assert!(
        check_trigger_limit_live_vs_event(
            &items[0],
            Some("live-2"),
            Some("ev-1"),
            &seen_live,
            &seen_event,
        )
        .expect("new live incarnation permitted")
    );
    assert!(
        check_trigger_limit_live_vs_event(
            &items[1],
            Some("live-1"),
            Some("ev-1"),
            &seen_live,
            &seen_event,
        )
        .expect("event scope independent of live scope")
    );

    // Intervening-if recheck and foreign controller rejection.
    assert_eq!(
        recheck_intervening_if(&items[0], true, "p1").expect("holds"),
        TriggerRecheckOutcome::Proceed
    );
    assert_eq!(
        recheck_intervening_if(&items[0], false, "p1").expect("fails"),
        TriggerRecheckOutcome::SkipOnResolution
    );
    assert_eq!(
        recheck_intervening_if(&items[0], true, "p2")
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // CR 704.5w Battle 0-defense and Saga final-chapter waiting-trigger SBA hold.
    assert!(has_waiting_trigger_for_source(&input, "battle-1"));
    assert!(holds_battle_or_saga_from_sba(&input, "battle-1"));
    assert!(holds_battle_or_saga_from_sba(&input, "saga-1"));
    assert!(!holds_battle_or_saga_from_sba(&input, "other-perm"));

    // Specialized pending trigger mechanics stay explicitly gated until runtime wiring lands.
    assert_eq!(
        check_pending_item_runtime_support(&input)
            .unwrap_err()
            .kind(),
        ErrorKind::Unsupported
    );

    // Expiry before scheduled clock turn fails closed as malformed.
    let bad_expiry = r#"[{"trigger_id":"1","controller":"p1","event_kind":"end_step","condition":{"turn":5},"stack_template":{},"created_turn_sequence":2,"expires_turn_sequence":4}]"#;
    assert_eq!(
        read_triggers(&test_verified_from_json(&base_state_json(bad_expiry, "[]")))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // Unknown intervening_condition_controller fails closed as malformed.
    let bad_ctrl = r#"[{"batch_id":"b1","ref":"TB1","apnap_order":["p1","p2"],"groups":[{"controller":"p1","items":[{"stack_id":"occ-1","ref":"S1","kind":"triggered_ability","controller":"p1","label":"Bad IC","context":{"intervening_condition_controller":"p9"}}]}],"turn_sequence":4,"priority_epoch":1,"placement_started":false,"schema_version":1}]"#;
    assert_eq!(
        read_triggers(&test_verified_from_json(&base_state_json("[]", bad_ctrl)))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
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

#[test]
fn rejects_foreign_controller_delayed_trigger_and_presence_mismatch_roundtrip() {
    let foreign_delay = r#"[{"trigger_id":"1","controller":"p99","event_kind":"end_step","condition":{"turn":4},"stack_template":{}}]"#;
    let err = read_triggers(&test_verified_from_json(&base_state_json(foreign_delay, "[]")))
        .expect_err("foreign controller delayed trigger must fail closed");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let verified = test_verified_from_json(&base_state_json("[]", "[]"));
    let mut expected = read_triggers(&verified).expect("empty triggers admit");
    expected.delayed_triggers_present = false;
    let err = verify_round_trip(&expected, &verified)
        .expect_err("absent vs [] presence mismatch must fail closed");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}
