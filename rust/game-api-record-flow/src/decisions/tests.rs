//! Focused unit tests for the 18 saved-game v3 `decisions` continuation fields.
//!
//! Uses synthetic capability tokens exclusively; never logs, echoes, or
//! persists raw bearer secrets.

use std::collections::BTreeMap;
use std::io;

use _np_rules_native::game::events::ReplacementResumeKind;
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use serde_json::{Value, value::to_raw_value};

use null_priority_record_codec::decision::PriorityControl;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_decisions, apply_to_draft, assert_no_cross_actor_payload_leak, assert_no_secret_leakage,
    validate_concede_authority, validate_held_decision_reply, validate_held_decision_restore,
    validate_library_partition_reply, validate_replacement_order_resume,
};
use super::read::{
    CAPABILITIES_KEY, HIDDEN_INFORMATION_MODE_KEY, HeldDecisionFamily, LibraryPartitionKind,
    PENDING_DECISION_KEY, ReplacementOrderKind, classify_held_decision_kind,
    project_decision_payload_for_viewer, read_capability_meta, read_decisions, read_held_decision,
};

fn seats() -> Vec<String> {
    vec!["p1".to_owned(), "p2".to_owned()]
}

fn control_in_game() -> PriorityControl<'static> {
    PriorityControl {
        actor_in_game: true,
        controller: None,
    }
}

fn ordinary_priority_state_json() -> &'static str {
    r#"{
        "game_id": "g-decisions-1",
        "revision": 3,
        "ref_counters": {"decision": 2},
        "capabilities": {},
        "config": {"hidden_information_mode": "seat-projected"},
        "pending_decision": {
            "decision_id": "D2",
            "kind": "priority",
            "role": "pilot",
            "actors": ["p1"],
            "allowed_actions": ["pass", "concede"],
            "payload_by_actor": {
                "p1": {
                    "legal": {
                        "actions": [
                            {"id": "pass", "action": "pass"},
                            {"id": "concede", "action": "concede"}
                        ]
                    }
                }
            },
            "simultaneous": false,
            "responses": {},
            "continuation": {},
            "created_revision": 3
        }
    }"#
}

#[test]
fn ordinary_priority_round_trip_and_cold_reopen() {
    let verified = test_verified_from_json(ordinary_priority_state_json());
    let env = read_decisions(&verified, &seats()).expect("ordinary priority should admit");
    assert_eq!(env.hidden_information_mode, "seat-projected");
    assert_eq!(env.decision_counter, 2);
    assert_eq!(env.revision, 3);
    let pending = env.pending_decision.as_ref().expect("pending decision");
    assert_eq!(pending.decision_id, "D2");
    assert_eq!(pending.actors, vec!["p1"]);
    assert_eq!(pending.allowed_actions, vec!["pass", "concede"]);

    // Restore dropped/mutated fields on a transient draft, encode, and cold-reopen.
    let mut draft = verified.draft();
    draft
        .set(PENDING_DECISION_KEY, &Value::Null)
        .expect("drop pending_decision on transient draft");
    draft
        .set("ref_counters", &serde_json::json!({"decision": 0}))
        .expect("mutate ref_counters on transient draft");
    let mut config_out = BTreeMap::new();
    apply_to_draft(&env, &mut draft, &mut config_out).expect("apply_to_draft succeeds");
    assert_eq!(
        config_out.get(HIDDEN_INFORMATION_MODE_KEY),
        Some(&Value::String("seat-projected".to_owned()))
    );

    let owner = apply_decisions(&env, &verified, control_in_game())
        .expect("delegate priority window to PriorityDecisions");
    let grant = owner
        .grant_for("pilot:p1", control_in_game())
        .expect("fresh ephemeral grant minted for pilot:p1");
    let synthetic_token = grant.token.to_owned();
    assert_eq!(grant.legal_action_ids, vec!["pass", "concede"]);

    let caps = owner.checkpoint_capabilities();
    let encoded = draft
        .encode_with_capabilities(&caps)
        .expect("encode checkpoint with metadata-only capabilities");
    assert_no_secret_leakage(&encoded.bytes, &[&synthetic_token])
        .expect("raw bearer token must never appear in encoded bytes");

    let reopened = test_reopen_encoded(&encoded, "g-decisions-1").expect("cold reopen succeeds");
    let reopened_caps = reopened
        .state_member(CAPABILITIES_KEY)
        .expect("capabilities member exists");
    assert_eq!(reopened_caps.get().trim(), "{}");

    let reopened_env = read_decisions(&reopened, &seats()).expect("read_decisions after reopen");
    let reopened_pending = reopened_env
        .pending_decision
        .as_ref()
        .expect("pending preserved");
    assert_eq!(reopened_pending.decision_id, "D2");
    assert_eq!(reopened_env.decision_counter, 2);

    // Freshly minted ephemeral token on reopen differs from prior token.
    let reopened_owner = apply_decisions(&reopened_env, &reopened, control_in_game())
        .expect("reopen PriorityDecisions");
    let reopened_grant = reopened_owner
        .grant_for("pilot:p1", control_in_game())
        .expect("reopen grant");
    assert_ne!(reopened_grant.token, synthetic_token);
}

#[test]
fn consume_synthetic_capability_and_reject_reuse() {
    let verified = test_verified_from_json(ordinary_priority_state_json());
    let env = read_decisions(&verified, &seats()).expect("admit");
    let mut owner = apply_decisions(&env, &verified, control_in_game()).expect("owner");
    let token = owner
        .grant_for("pilot:p1", control_in_game())
        .expect("grant")
        .token
        .to_owned();

    let payload = to_raw_value(&serde_json::json!({"action": "pass"})).expect("raw payload");
    let closed = owner
        .respond_and_close("pilot:p1", &token, "pass", &payload, control_in_game())
        .expect("first consumption succeeds");
    assert_eq!(closed.id(), "D2");

    let err = owner
        .respond_and_close("pilot:p1", &token, "pass", &payload, control_in_game())
        .err()
        .expect("reuse after close must fail");
    assert_eq!(err, null_priority_record_codec::decision::DecisionError::Unauthorized);
}

#[test]
fn reject_persisted_bearer_token_without_echo() {
    let fixture = format!("c_{}", URL_SAFE_NO_PAD.encode([17_u8; 32]));
    let synthetic = fixture.as_str();
    let json = format!(
        r#"{{
            "game_id": "g-decisions-secret",
            "revision": 1,
            "ref_counters": {{"decision": 0}},
            "capabilities": {{"{synthetic}": {{"decision_id": "D1", "principal": "pilot:p1"}}}},
            "pending_decision": null
        }}"#
    );
    let verified = test_verified_from_json(&json);
    let err = read_decisions(&verified, &seats()).expect_err("non-empty capabilities rejected");
    assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    assert!(
        !err.to_string().contains(synthetic),
        "error message must never echo bearer token"
    );

    let encoded_bad = format!(r#"{{"token":"{synthetic}"}}"#);
    let leak_err = assert_no_secret_leakage(encoded_bad.as_bytes(), &[synthetic])
        .expect_err("leakage guard must fail");
    assert_eq!(leak_err.kind(), io::ErrorKind::InvalidData);
    assert!(!leak_err.to_string().contains(synthetic));
}

#[test]
fn reject_capability_meta_anti_stale_consumed_and_extra_fields() {
    let verified = test_verified_from_json(ordinary_priority_state_json());
    let env = read_decisions(&verified, &seats()).expect("admit");
    let pending = env.pending_decision.as_ref();

    // Valid minimal CheckpointCapability shape.
    let valid_raw = to_raw_value(&serde_json::json!({
        "id": "deadbeef",
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1"
    }))
    .expect("raw");
    let meta = read_capability_meta(&valid_raw, "active_capabilities[0]", &seats(), pending, 3)
        .expect("minimal metadata accepted");
    assert_eq!(meta.principal, "pilot:p1");

    // Raw token field rejected without echoing.
    let fixture = format!("c_{}", URL_SAFE_NO_PAD.encode([34_u8; 32]));
    let synthetic = fixture.as_str();
    let with_token = to_raw_value(&serde_json::json!({
        "token": synthetic,
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1"
    }))
    .expect("raw");
    let err = read_capability_meta(&with_token, "active_capabilities[0]", &seats(), pending, 3)
        .expect_err("token in metadata rejected");
    assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    assert!(!err.to_string().contains(synthetic));

    // Consumed = true rejected as InvalidData; consumed = false rejected as Unsupported.
    let consumed_true = to_raw_value(&serde_json::json!({
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1",
        "consumed": true
    }))
    .expect("raw");
    assert_eq!(
        read_capability_meta(
            &consumed_true,
            "active_capabilities[0]",
            &seats(),
            pending,
            3
        )
        .expect_err("consumed: true rejected")
        .kind(),
        io::ErrorKind::InvalidData
    );

    let consumed_false = to_raw_value(&serde_json::json!({
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1",
        "consumed": false
    }))
    .expect("raw");
    assert_eq!(
        read_capability_meta(
            &consumed_false,
            "active_capabilities[0]",
            &seats(),
            pending,
            3
        )
        .expect_err("consumed extra metadata unsupported")
        .kind(),
        io::ErrorKind::Unsupported
    );

    // Stale created_revision rejected as InvalidData; matching rejected as Unsupported.
    let stale_rev = to_raw_value(&serde_json::json!({
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1",
        "created_revision": 2
    }))
    .expect("raw");
    assert_eq!(
        read_capability_meta(&stale_rev, "active_capabilities[0]", &seats(), pending, 3)
            .expect_err("stale created_revision rejected")
            .kind(),
        io::ErrorKind::InvalidData
    );

    let matching_rev = to_raw_value(&serde_json::json!({
        "decision_id": "D2",
        "principal": "pilot:p1",
        "actor": "p1",
        "created_revision": 3
    }))
    .expect("raw");
    assert_eq!(
        read_capability_meta(
            &matching_rev,
            "active_capabilities[0]",
            &seats(),
            pending,
            3
        )
        .expect_err("created_revision extra metadata unsupported")
        .kind(),
        io::ErrorKind::Unsupported
    );

    // Extra metadata `role`, `allowed_actions`, and `actor: null` -> Unsupported.
    for extra in [
        serde_json::json!({"decision_id": "D2", "principal": "pilot:p1", "actor": "p1", "role": "pilot"}),
        serde_json::json!({"decision_id": "D2", "principal": "pilot:p1", "actor": "p1", "allowed_actions": ["pass"]}),
        serde_json::json!({"decision_id": "D2", "principal": "pilot:p1", "actor": null}),
    ] {
        let raw = to_raw_value(&extra).expect("raw");
        assert_eq!(
            read_capability_meta(&raw, "active_capabilities[0]", &seats(), pending, 3)
                .expect_err("extra capability metadata unsupported")
                .kind(),
            io::ErrorKind::Unsupported
        );
    }
}

#[test]
fn reject_unsupported_held_decisions_and_hidden_info_mode() {
    let cases = [
        // simultaneous = true
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":true,"responses":{},"continuation":{},"created_revision":1}}"#,
        // multi-actor
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1","p2"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // partial responses
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{"p1":{"action":"pass"}},"continuation":{},"created_revision":1}}"#,
        // non-empty continuation
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{"kind":"effect"},"created_revision":1}}"#,
        // non-priority kind
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"choice.apnap","role":"pilot","actors":["p1"],"allowed_actions":["choose"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // non-pilot role
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"arbiter","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // non-seat-projected hidden_information_mode
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":0},"capabilities":{},"config":{"hidden_information_mode":"omniscient"},"pending_decision":null}"#,
        // cross-actor payload leak
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{"p2":{"secret":true}},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
    ];

    for json in cases {
        let verified = test_verified_from_json(json);
        let err = read_decisions(&verified, &seats()).expect_err("case must be Unsupported");
        assert_eq!(err.kind(), io::ErrorKind::Unsupported, "case: {json}");
    }
}

#[test]
fn validate_concede_self_authority_rules() {
    let actions = vec!["concede_self".to_owned()];
    validate_concede_authority("pilot:p1", "p1", "pilot", &actions, 4, 5)
        .expect("matching principal, role, action, and rev+1 accepted");

    assert_eq!(
        validate_concede_authority("pilot:p2", "p1", "pilot", &actions, 4, 5)
            .expect_err("foreign principal rejected")
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(
        validate_concede_authority("pilot:p1", "p1", "arbiter", &actions, 4, 5)
            .expect_err("non-pilot role unsupported")
            .kind(),
        io::ErrorKind::Unsupported
    );
    assert_eq!(
        validate_concede_authority("pilot:p1", "p1", "pilot", &["pass".to_owned()], 4, 5)
            .expect_err("wrong allowed_actions rejected")
            .kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(
        validate_concede_authority("pilot:p1", "p1", "pilot", &actions, 3, 5)
            .expect_err("stale revision rejected")
            .kind(),
        io::ErrorKind::InvalidData
    );
}

#[test]
fn reject_malformed_duplicate_keys_and_preserve_draft_on_error() {
    let bad_cases = [
        // duplicate key in pending_decision
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // explicit null hidden_information_mode
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":0},"capabilities":{},"config":{"hidden_information_mode":null},"pending_decision":null}"#,
        // stale created_revision
        r#"{"game_id":"g","revision":2,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // wrong decision_id format
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"X1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // decision_id != ref_counters.decision
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":5},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // unknown actor seat
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p9"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":1}}"#,
        // non-integer created_revision
        r#"{"game_id":"g","revision":1,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"decision_id":"D1","kind":"priority","role":"pilot","actors":["p1"],"allowed_actions":["pass"],"payload_by_actor":{},"simultaneous":false,"responses":{},"continuation":{},"created_revision":"1"}}"#,
    ];

    for json in bad_cases {
        let verified = test_verified_from_json(json);
        let err = read_decisions(&verified, &seats()).expect_err("malformed case rejected");
        assert_eq!(err.kind(), io::ErrorKind::InvalidData, "case: {json}");
    }

    // Rollback check: failing apply_to_draft leaves draft and config_out untouched.
    let verified = test_verified_from_json(ordinary_priority_state_json());
    let mut env = read_decisions(&verified, &seats()).expect("admit");
    env.hidden_information_mode = "omniscient".to_owned();

    let mut draft = verified.draft();
    let before_pending = draft
        .state_member(PENDING_DECISION_KEY)
        .expect("before")
        .get()
        .to_owned();
    let mut config_out = BTreeMap::new();
    config_out.insert("sentinel".to_owned(), Value::Bool(true));

    let err = apply_to_draft(&env, &mut draft, &mut config_out)
        .expect_err("invalid mode must fail before mutation");
    assert_eq!(err.kind(), io::ErrorKind::Unsupported);
    assert_eq!(
        draft.state_member(PENDING_DECISION_KEY).unwrap().get(),
        before_pending
    );
    assert_eq!(config_out.len(), 1);
    assert_eq!(config_out.get("sentinel"), Some(&Value::Bool(true)));
}

#[test]
fn held_decision_families_replacement_resumes_replies_and_privacy() {
    let s = seats();
    // All 12 ReplacementResumeKind tags classify round-trip via rules-runtime.
    for resume in ReplacementResumeKind::ALL {
        let kind = format!("replacement.order.{}", resume.tag());
        assert_eq!(
            classify_held_decision_kind(&kind).expect("resume tag classifies"),
            HeldDecisionFamily::ReplacementOrder(ReplacementOrderKind::Resume(resume))
        );
    }

    // Surveil / Explore / Scry / Search partition invariants.
    let inspected = vec!["c1".to_owned(), "c2".to_owned()];
    let mut surveil_ok = BTreeMap::new();
    surveil_ok.insert("top".to_owned(), vec!["c1".to_owned()]);
    surveil_ok.insert("graveyard".to_owned(), vec!["c2".to_owned()]);
    validate_library_partition_reply(LibraryPartitionKind::Surveil, &inspected, &surveil_ok)
        .expect("surveil bijection");
    validate_library_partition_reply(LibraryPartitionKind::Explore, &inspected, &surveil_ok)
        .expect("explore bijection");
    assert_eq!(
        validate_library_partition_reply(LibraryPartitionKind::Scry, &inspected, &surveil_ok)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    let mut missing_card = BTreeMap::new();
    missing_card.insert("top".to_owned(), vec!["c1".to_owned()]);
    assert_eq!(
        validate_library_partition_reply(LibraryPartitionKind::Surveil, &inspected, &missing_card)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    let mut search_ok = BTreeMap::new();
    search_ok.insert("battlefield".to_owned(), vec!["c2".to_owned()]);
    validate_library_partition_reply(LibraryPartitionKind::Search, &inspected, &search_ok)
        .expect("search subset");

    // Replacement resume continuation validation.
    let repl_raw = to_raw_value(&serde_json::json!({
        "decision_id": "D4",
        "kind": "replacement.order.draw_dredge_mill",
        "role": "pilot",
        "actors": ["p1"],
        "allowed_actions": ["apply", "decline"],
        "payload_by_actor": {"p1": {"note": "p1-only-marker"}},
        "simultaneous": false,
        "responses": {},
        "continuation": {
            "resume_kind": "draw_dredge_mill",
            "root_event": 7,
            "actor": "p1",
            "accepted": []
        },
        "created_revision": 4
    }))
    .expect("raw");
    let (fam, view) = read_held_decision(&repl_raw, &s, 4, 4).expect("held replacement");
    assert_eq!(
        fam,
        HeldDecisionFamily::ReplacementOrder(ReplacementOrderKind::Resume(
            ReplacementResumeKind::DrawDredgeMill
        ))
    );
    validate_held_decision_restore(&view, fam, &s, 4, 4).expect("restore validates");
    let resumed_kind =
        validate_replacement_order_resume(&view.continuation, &s).expect("resume kind");
    assert_eq!(
        resumed_kind,
        ReplacementOrderKind::Resume(ReplacementResumeKind::DrawDredgeMill)
    );
    // Privacy: p2 cannot view p1's payload; p1's payload does not contain foreign secrets.
    assert!(project_decision_payload_for_viewer(&view, "p2").is_none());
    assert!(project_decision_payload_for_viewer(&view, "p1").is_some());
    assert_no_cross_actor_payload_leak(&view, "p1", &["p2-secret"]).expect("isolated");
    assert_eq!(
        assert_no_cross_actor_payload_leak(&view, "p1", &["p1-only-marker"])
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Choose cards APNAP + hidden info isolation.
    let apnap_raw = to_raw_value(&serde_json::json!({
        "decision_id": "D5",
        "kind": "choose_cards_apnap",
        "role": "pilot",
        "actors": ["p1", "p2"],
        "allowed_actions": ["choose"],
        "payload_by_actor": {
            "p1": {"hand_hint": "p1-private"},
            "p2": {"hand_hint": "p2-private"}
        },
        "simultaneous": true,
        "responses": {},
        "continuation": {"apnap_order": ["p1", "p2"], "min": 1, "max": 1},
        "created_revision": 5
    }))
    .expect("raw");
    let (apnap_fam, apnap_view) = read_held_decision(&apnap_raw, &s, 5, 5).expect("apnap parses");
    validate_held_decision_restore(&apnap_view, apnap_fam, &s, 5, 5).expect("apnap valid");
    assert_no_cross_actor_payload_leak(&apnap_view, "p1", &["p2-private"]).expect("p1 isolated");
    assert_no_cross_actor_payload_leak(&apnap_view, "p2", &["p1-private"]).expect("p2 isolated");

    // Battle protector: self-protection rejected on reply and restore.
    let bp_raw = to_raw_value(&serde_json::json!({
        "decision_id": "D6",
        "kind": "battle_protector",
        "role": "pilot",
        "actors": ["p1"],
        "allowed_actions": ["choose"],
        "payload_by_actor": {},
        "simultaneous": false,
        "responses": {},
        "continuation": {"battle_object_id": "battle-1", "protector_candidates": ["p2"]},
        "created_revision": 6
    }))
    .expect("raw");
    let (bp_fam, bp_view) = read_held_decision(&bp_raw, &s, 6, 6).expect("bp parses");
    validate_held_decision_restore(&bp_view, bp_fam, &s, 6, 6).expect("bp valid");
    let self_reply = to_raw_value(&serde_json::json!({"protector": "p1"})).expect("raw");
    assert_eq!(
        validate_held_decision_reply(&bp_view, bp_fam, 6, 6, "p1", "choose", &self_reply)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    let ok_bp_reply = to_raw_value(&serde_json::json!({"protector": "p2"})).expect("raw");
    validate_held_decision_reply(&bp_view, bp_fam, 6, 6, "p1", "choose", &ok_bp_reply)
        .expect("valid protector reply");

    // Madness, controlled attachment set, attack tax, optional effect, optional mana.
    for (raw_json, rev, actor, action, bad_reply, good_reply) in [
        (
            serde_json::json!({
                "decision_id": "D7", "kind": "madness_cast_choice", "role": "pilot",
                "actors": ["p1"], "allowed_actions": ["cast", "decline"],
                "payload_by_actor": {}, "simultaneous": false, "responses": {},
                "continuation": {"card_object_id": "mad-1"}, "created_revision": 7
            }),
            7u64,
            "p1",
            "cast",
            serde_json::json!({"card_object_id": "wrong-card"}),
            serde_json::json!({"card_object_id": "mad-1"}),
        ),
        (
            serde_json::json!({
                "decision_id": "D8", "kind": "controlled_attachment_set", "role": "pilot",
                "actors": ["p1"], "allowed_actions": ["choose"],
                "payload_by_actor": {}, "simultaneous": false, "responses": {},
                "continuation": {"recipient": "c1", "candidates": ["eq-1", "eq-2"]}, "created_revision": 8
            }),
            8u64,
            "p1",
            "choose",
            serde_json::json!({"selected": ["foreign-aura"]}),
            serde_json::json!({"selected": ["eq-2"]}),
        ),
        (
            serde_json::json!({
                "decision_id": "D9", "kind": "attack_tax", "role": "pilot",
                "actors": ["p1"], "allowed_actions": ["pay", "decline"],
                "payload_by_actor": {}, "simultaneous": false, "responses": {},
                "continuation": {"tax_amount": 2}, "created_revision": 9
            }),
            9u64,
            "p1",
            "pay",
            serde_json::json!({"paid_amount": 1}),
            serde_json::json!({"paid_amount": 2}),
        ),
        (
            serde_json::json!({
                "decision_id": "D10", "kind": "optional_effect", "role": "pilot",
                "actors": ["p1"], "allowed_actions": ["apply", "decline"],
                "payload_by_actor": {}, "simultaneous": false, "responses": {},
                "continuation": {}, "created_revision": 10
            }),
            10u64,
            "p1",
            "apply",
            serde_json::json!({"decision_id": "D999"}),
            serde_json::json!({"decision_id": "D10"}),
        ),
        (
            serde_json::json!({
                "decision_id": "D11", "kind": "optional_mana_payment", "role": "pilot",
                "actors": ["p1"], "allowed_actions": ["pay", "decline"],
                "payload_by_actor": {}, "simultaneous": false, "responses": {},
                "continuation": {"payer": "p1"}, "created_revision": 11
            }),
            11u64,
            "p1",
            "pay",
            serde_json::json!({"decision_id": "D1"}),
            serde_json::json!({"decision_id": "D11"}),
        ),
    ] {
        let raw = to_raw_value(&raw_json).expect("raw");
        let (fam, view) = read_held_decision(&raw, &s, rev, rev).expect("held parses");
        validate_held_decision_restore(&view, fam, &s, rev, rev).expect("restore valid");
        let bad = to_raw_value(&bad_reply).expect("raw");
        assert_eq!(
            validate_held_decision_reply(&view, fam, rev, rev, actor, action, &bad)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        let good = to_raw_value(&good_reply).expect("raw");
        validate_held_decision_reply(&view, fam, rev, rev, actor, action, &good)
            .expect("good reply accepted");
        // Stale revision rejected.
        assert_eq!(
            validate_held_decision_reply(&view, fam, rev + 1, rev, actor, action, &good)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }
}

#[test]
fn accepts_stock_initial_mulligan_declare_and_rejects_malformed_continuation() {
    let mulligan_json = r#"{
        "game_id": "g-sram-init",
        "revision": 0,
        "ref_counters": {"decision": 1, "yield_change:draw:A": 7, "yield_change:draw:B": 7},
        "capabilities": {},
        "config": {"hidden_information_mode": "seat-projected"},
        "pending_decision": {
            "actors": ["A"],
            "allowed_actions": ["keep", "mulligan"],
            "continuation": {
                "actors": ["A", "B"],
                "index": 0,
                "mulliganers": [],
                "round": 1
            },
            "created_revision": 0,
            "decision_id": "D1",
            "kind": "mulligan.declare",
            "payload_by_actor": {
                "A": {
                    "bottom_on_keep": 0,
                    "free_mulligans": 0,
                    "hand_size": 7,
                    "mulligans_taken": 0
                }
            },
            "responses": {},
            "role": "pilot",
            "simultaneous": false
        }
    }"#;
    let ab = vec!["A".to_owned(), "B".to_owned()];
    let verified = test_verified_from_json(mulligan_json);
    let env = read_decisions(&verified, &ab).expect("stock mulligan.declare must admit");
    assert!(env.active_capabilities.is_empty());
    let pending = env.pending_decision.as_ref().expect("pending decision");
    assert_eq!(pending.kind, "mulligan.declare");
    assert_eq!(pending.decision_id, "D1");
    assert_eq!(pending.actors, vec!["A"]);
    assert_eq!(pending.continuation.len(), 4);

    // Non-priority mulligan.declare remains rejected on priority-only apply path.
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    let err = apply_to_draft(&env, &mut draft, &mut config_out)
        .expect_err("priority-only apply must keep mulligan.declare gated");
    assert_eq!(err.kind(), io::ErrorKind::Unsupported);

    // Missing continuation key, wrong index, round=0, unknown mulliganer, extra key, bad action.
    let bad_mulligans = [
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","mulligan"],"continuation":{"actors":["A","B"],"index":0,"round":1},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","mulligan"],"continuation":{"actors":["A","B"],"index":1,"mulliganers":[],"round":1},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","mulligan"],"continuation":{"actors":["A","B"],"index":0,"mulliganers":[],"round":0},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","mulligan"],"continuation":{"actors":["A","B"],"index":0,"mulliganers":["Z"],"round":1},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","mulligan"],"continuation":{"actors":["A","B"],"index":0,"mulliganers":[],"round":1,"extra":true},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
        r#"{"game_id":"g","revision":0,"ref_counters":{"decision":1},"capabilities":{},"pending_decision":{"actors":["A"],"allowed_actions":["keep","pass"],"continuation":{"actors":["A","B"],"index":0,"mulliganers":[],"round":1},"created_revision":0,"decision_id":"D1","kind":"mulligan.declare","payload_by_actor":{},"responses":{},"role":"pilot","simultaneous":false}}"#,
    ];
    for bad in bad_mulligans {
        let v = test_verified_from_json(bad);
        let err = read_decisions(&v, &ab).expect_err("malformed mulligan.declare rejected");
        assert_eq!(err.kind(), io::ErrorKind::InvalidData, "case: {bad}");
    }
}

#[test]
fn rejects_stale_resume_mismatch_duplicate_actions_and_missing_reply_fields() {
    let s = seats();
    // Newly aligned Sweep #1/#2 prompt families classify cleanly.
    for (tag, expected) in [
        ("choose_siege_mode", HeldDecisionFamily::ChooseSiegeMode),
        ("madness_discard", HeldDecisionFamily::MadnessDiscard),
        ("draw.library_bottom", HeldDecisionFamily::DrawReplacement),
        ("sba.legend", HeldDecisionFamily::SbaChoice),
        ("zone.entry_color", HeldDecisionFamily::ZoneChoice),
        ("replacement.choice", HeldDecisionFamily::ReplacementChoice),
        ("mode_selection", HeldDecisionFamily::ModeSelection),
        ("cost_slots", HeldDecisionFamily::CostSlots),
        ("allocated_amounts", HeldDecisionFamily::AllocatedAmounts),
        ("equip_grant", HeldDecisionFamily::EquipGrant),
        ("block_only", HeldDecisionFamily::BlockOnly),
        ("attack_aim", HeldDecisionFamily::AttackAim),
        ("combat.attackers", HeldDecisionFamily::CombatPrompt),
    ] {
        assert_eq!(
            classify_held_decision_kind(tag).expect("prompt family classifies"),
            expected,
            "tag: {tag}"
        );
    }

    // Forged replacement resume_kind mismatch fails closed on restore.
    let mismatch_raw = to_raw_value(&serde_json::json!({
        "decision_id": "D4",
        "kind": "replacement.order.draw_dredge_mill",
        "role": "pilot",
        "actors": ["p1"],
        "allowed_actions": ["apply", "decline"],
        "payload_by_actor": {},
        "simultaneous": false,
        "responses": {},
        "continuation": {
            "resume_kind": "turn_start_skip",
            "root_event": 7,
            "actor": "p1",
            "accepted": []
        },
        "created_revision": 4
    }))
    .expect("raw");
    let (fam, view) = read_held_decision(&mismatch_raw, &s, 4, 4).expect("parses header");
    assert_eq!(
        validate_held_decision_restore(&view, fam, &s, 4, 4)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Duplicate allowed_actions rejected on read.
    let dup_action = to_raw_value(&serde_json::json!({
        "decision_id": "D2",
        "kind": "optional_effect",
        "role": "pilot",
        "actors": ["p1"],
        "allowed_actions": ["apply", "apply"],
        "payload_by_actor": {},
        "simultaneous": false,
        "responses": {},
        "continuation": {},
        "created_revision": 2
    }))
    .expect("raw");
    assert_eq!(
        read_held_decision(&dup_action, &s, 2, 2)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // LibraryPartition reply omitting buckets fails closed.
    let surveil_raw = to_raw_value(&serde_json::json!({
        "decision_id": "D3",
        "kind": "library.surveil",
        "role": "pilot",
        "actors": ["p1"],
        "allowed_actions": ["choose"],
        "payload_by_actor": {},
        "simultaneous": false,
        "responses": {},
        "continuation": {"inspected": ["c1"]},
        "created_revision": 3
    }))
    .expect("raw");
    let (sfam, sview) = read_held_decision(&surveil_raw, &s, 3, 3).expect("surveil parses");
    let empty_reply = to_raw_value(&serde_json::json!({})).expect("raw");
    assert_eq!(
        validate_held_decision_reply(&sview, sfam, 3, 3, "p1", "choose", &empty_reply)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // ChooseCardsApnap requires min/max and validates operation + selected bounds.
    let apnap_missing = to_raw_value(&serde_json::json!({
        "decision_id": "D5",
        "kind": "choose_cards_apnap",
        "role": "pilot",
        "actors": ["p1", "p2"],
        "allowed_actions": ["choose"],
        "payload_by_actor": {},
        "simultaneous": true,
        "responses": {},
        "continuation": {"apnap_order": ["p1", "p2"]},
        "created_revision": 5
    }))
    .expect("raw");
    let (afam, aview) = read_held_decision(&apnap_missing, &s, 5, 5).expect("apnap header");
    assert_eq!(
        validate_held_decision_restore(&aview, afam, &s, 5, 5)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    let apnap_ok = to_raw_value(&serde_json::json!({
        "decision_id": "D5",
        "kind": "choose_cards_apnap",
        "role": "pilot",
        "actors": ["p1", "p2"],
        "allowed_actions": ["choose"],
        "payload_by_actor": {},
        "simultaneous": true,
        "responses": {},
        "continuation": {
            "apnap_order": ["p1", "p2"],
            "operation": "discard",
            "min": 1,
            "max": 1,
            "candidates": ["c1", "c2"]
        },
        "created_revision": 5
    }))
    .expect("raw");
    let (afam2, aview2) = read_held_decision(&apnap_ok, &s, 5, 5).expect("apnap ok");
    validate_held_decision_restore(&aview2, afam2, &s, 5, 5).expect("apnap restore ok");
    let bad_sel = to_raw_value(&serde_json::json!({"selected": []})).expect("raw");
    assert_eq!(
        validate_held_decision_reply(&aview2, afam2, 5, 5, "p1", "choose", &bad_sel)
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
    let good_sel = to_raw_value(&serde_json::json!({"selected": ["c1"]})).expect("raw");
    validate_held_decision_reply(&aview2, afam2, 5, 5, "p1", "choose", &good_sel)
        .expect("apnap reply ok");
}
