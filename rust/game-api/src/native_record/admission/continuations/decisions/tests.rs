//! Focused unit tests for the 18 saved-game v3 `decisions` continuation fields.
//!
//! Uses synthetic capability tokens exclusively; never logs, echoes, or
//! persists raw bearer secrets.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::to_raw_value};

use crate::decision::PriorityControl;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_decisions, apply_to_draft, assert_no_secret_leakage, validate_concede_authority,
};
use super::read::{
    CAPABILITIES_KEY, HIDDEN_INFORMATION_MODE_KEY, PENDING_DECISION_KEY, read_capability_meta,
    read_decisions,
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
    assert_eq!(err, crate::decision::DecisionError::Unauthorized);
}

#[test]
fn reject_persisted_bearer_token_without_echo() {
    let synthetic = "c_SYNTHETIC_SECRET_SHOULD_NOT_ECHO_999";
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
    let synthetic = "c_SYNTHETIC_META_TOKEN_123";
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
