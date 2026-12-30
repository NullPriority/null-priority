#![cfg(feature = "native-game")]

//! Unit tests for the 10 `priority` continuation fields:
//! - `action_opportunities`
//! - `opportunity_sequence`
//! - `priority_concession_resume_from`
//! - `post_resolution_priority_seat`
//! - `mandatory_linked_loop`
//! - `GameConfig.priority_optimization`
//! - `GameConfig.auto_resolve_registered_semantics`
//! - `GameConfig.semantic_policy`
//! - `GameConfig.auto_pass_empty_priority`
//! - `GameConfig.manual_active_main_phase`

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_priority_fields, apply_to_draft, clear_post_resolution_priority_seat, verify_round_trip,
};
use super::read::{
    AdmittedPriorityFields, LoopWatchFamily, LoopWatchWire, read_priority_fields,
};

const GAME_ID: &str = "game-priority-test-001";
const VALID_ANCHOR: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn default_seats() -> Vec<String> {
    vec!["p1".to_owned(), "p2".to_owned(), "p3".to_owned(), "p4".to_owned()]
}

fn all_live_players() -> BTreeMap<String, bool> {
    default_seats().into_iter().map(|s| (s, true)).collect()
}

fn raw_config_map(state: &Value) -> BTreeMap<String, Value> {
    state["config"]
        .as_object()
        .expect("state.config must be an object")
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect()
}

fn neutral_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "turn_order": ["p1", "p2", "p3", "p4"],
        "action_opportunities": [],
        "opportunity_sequence": 0,
        "mandatory_linked_loop": {
            "schema_version": 2,
            "anchor": null,
            "cursor": null,
            "stride": 1,
            "distance": 0,
            "family": null
        },
        "config": {
            "priority_optimization": "conservative-yield",
            "auto_resolve_registered_semantics": true,
            "semantic_policy": "arbitrate_or_pause",
            "auto_pass_empty_priority": false,
            "manual_active_main_phase": false
        }
    })
}

fn encode_with_config(
    draft: &mut crate::CheckpointDraft<'_>,
    config_out: &BTreeMap<String, Value>,
) -> crate::EncodedCheckpoint {
    draft
        .set("config", config_out)
        .expect("write updated config map");
    draft.encode().expect("encode checkpoint draft")
}

#[test]
fn neutral_priority_state_reads_and_applies() {
    let state = neutral_state();
    let verified = verified_from_value(&state);
    let seats = default_seats();
    let players = all_live_players();

    let fields = read_priority_fields(&verified, &seats, &players)
        .expect("neutral priority state must admit cleanly");
    assert_eq!(fields.opportunity_count, 0);
    assert_eq!(fields.opportunity_sequence, 0);
    assert_eq!(fields.priority_concession_resume_from, None);
    assert_eq!(fields.post_resolution_priority_seat, None);
    assert!(
        fields
            .mandatory_linked_loop
            .as_ref()
            .is_some_and(LoopWatchWire::is_neutral)
    );
    assert!(!fields.config_flags.auto_pass_empty_priority);
    assert!(!fields.config_flags.manual_active_main_phase);

    let applied = apply_priority_fields(&fields).expect("neutral priority state must apply");
    assert_eq!(applied.opportunity_sequence, 0);
    assert_eq!(applied.opportunity_count, 0);
    assert!(!applied.auto_pass_empty_priority);
    assert!(!applied.manual_active_main_phase);
}

#[test]
fn action_opportunities_and_sequence_cold_reopen_round_trip() {
    let mut state = neutral_state();
    state["action_opportunities"] = json!([
        { "seq": 0, "seat": "p1", "phase": "main1", "note": "inert-historical" },
        { "seq": 1, "seat": "p2", "phase": "main1", "window": "simultaneous-response" }
    ]);
    state["opportunity_sequence"] = json!(2);
    state["config"]["manual_active_main_phase"] = json!(true);

    let verified = verified_from_value(&state);
    let seats = default_seats();
    let players = all_live_players();
    let fields = read_priority_fields(&verified, &seats, &players)
        .expect("valid opportunities and sequence must admit");
    assert_eq!(fields.opportunity_count, 2);
    assert_eq!(fields.opportunity_sequence, 2);
    assert!(fields.config_flags.manual_active_main_phase);

    let mut draft = verified.draft();
    let mut config_out = raw_config_map(&state);
    apply_to_draft(&fields, &mut draft, &mut config_out).expect("apply_to_draft succeeds");
    let encoded = encode_with_config(&mut draft, &config_out);
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen succeeds");
    verify_round_trip(&fields, &reopened, &seats, &players).expect("round trip matches");

    let applied = apply_priority_fields(&fields).expect("manual_active_main_phase applies");
    assert!(applied.manual_active_main_phase);
    assert_eq!(applied.opportunity_sequence, 2);
}

#[test]
fn rejects_opportunity_sequence_mismatch_and_non_integer() {
    let mut mismatch = neutral_state();
    mismatch["action_opportunities"] = json!([{ "seq": 0, "seat": "p1" }]);
    mismatch["opportunity_sequence"] = json!(2);
    let err = read_priority_fields(
        &verified_from_value(&mismatch),
        &default_seats(),
        &all_live_players(),
    )
    .expect_err("sequence mismatch must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    for bad_seq in [json!("0"), json!(1.5), json!(true), json!(-1), json!(null)] {
        let mut state = neutral_state();
        state["opportunity_sequence"] = bad_seq;
        let err = read_priority_fields(
            &verified_from_value(&state),
            &default_seats(),
            &all_live_players(),
        )
        .expect_err("non-integer opportunity_sequence must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn concession_resume_and_post_resolution_validation_and_unsupported_gate() {
    let mut state = neutral_state();
    state["priority_concession_stabilization_version"] = json!(1);
    state["priority_concession_resume_from"] = json!("p2");
    state["post_resolution_priority_version"] = json!(1);
    state["post_resolution_priority_seat"] = json!("p3");

    let mut players = all_live_players();
    players.insert("p2".to_owned(), false);

    let verified = verified_from_value(&state);
    let fields = read_priority_fields(&verified, &default_seats(), &players)
        .expect("departed resume seat and known post-resolution seat must parse");
    assert_eq!(fields.priority_concession_resume_from.as_deref(), Some("p2"));
    assert_eq!(fields.post_resolution_priority_seat.as_deref(), Some("p3"));

    // Active concession/post-resolution seats are explicitly Unsupported until Codex lands owners.
    let err = apply_priority_fields(&fields).expect_err("active concession seat is unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    // Reject resume_from when seat is still alive.
    let err = read_priority_fields(&verified, &default_seats(), &all_live_players())
        .expect_err("living resume seat must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Reject explicit null for absent-means-None seat fields.
    let mut null_resume = neutral_state();
    null_resume["priority_concession_stabilization_version"] = json!(1);
    null_resume["priority_concession_resume_from"] = json!(null);
    assert_eq!(
        read_priority_fields(&verified_from_value(&null_resume), &default_seats(), &players)
            .expect_err("null resume seat must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut null_post = neutral_state();
    null_post["post_resolution_priority_version"] = json!(1);
    null_post["post_resolution_priority_seat"] = json!(null);
    assert_eq!(
        read_priority_fields(&verified_from_value(&null_post), &default_seats(), &players)
            .expect_err("null post-res seat must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Reject missing marker prerequisites.
    let mut missing_concession_marker = neutral_state();
    missing_concession_marker["priority_concession_resume_from"] = json!("p2");
    assert_eq!(
        read_priority_fields(
            &verified_from_value(&missing_concession_marker),
            &default_seats(),
            &players
        )
        .expect_err("missing concession marker must fail")
        .kind(),
        ErrorKind::InvalidData
    );

    let mut missing_post_marker = neutral_state();
    missing_post_marker["post_resolution_priority_seat"] = json!("p3");
    assert_eq!(
        read_priority_fields(
            &verified_from_value(&missing_post_marker),
            &default_seats(),
            &players
        )
        .expect_err("missing post-res marker must fail")
        .kind(),
        ErrorKind::InvalidData
    );

    // Reject unknown seats.
    let mut unknown_seat = neutral_state();
    unknown_seat["post_resolution_priority_version"] = json!(1);
    unknown_seat["post_resolution_priority_seat"] = json!("p99");
    assert_eq!(
        read_priority_fields(&verified_from_value(&unknown_seat), &default_seats(), &players)
            .expect_err("unknown seat must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn clear_post_resolution_priority_seat_removes_consumed_capability() {
    let mut state = neutral_state();
    state["post_resolution_priority_version"] = json!(1);
    state["post_resolution_priority_seat"] = json!("p3");
    let verified = verified_from_value(&state);

    let mut draft = verified.draft();
    clear_post_resolution_priority_seat(&mut draft).expect("clear succeeds");
    let encoded = draft.encode().expect("encode succeeds");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen succeeds");
    let fields = read_priority_fields(&reopened, &default_seats(), &all_live_players())
        .expect("reopened state without post-res seat admits");
    assert_eq!(fields.post_resolution_priority_seat, None);
}

#[test]
fn mandatory_linked_loop_neutral_vs_active_and_malformed() {
    // Neutral v1 passes read and apply.
    let mut v1_neutral = neutral_state();
    v1_neutral["mandatory_linked_loop"] = json!({
        "schema_version": 1,
        "anchor": null,
        "cursor": null,
        "stride": 1,
        "distance": 0
    });
    let fields = read_priority_fields(
        &verified_from_value(&v1_neutral),
        &default_seats(),
        &all_live_players(),
    )
    .expect("neutral v1 watch must admit");
    assert!(apply_priority_fields(&fields).is_ok());

    // Active v2 parses validly and gates explicitly as Unsupported.
    let mut active = neutral_state();
    active["mandatory_linked_loop"] = json!({
        "schema_version": 2,
        "anchor": VALID_ANCHOR,
        "cursor": "step-1",
        "stride": 4,
        "distance": 2,
        "family": "linked_exile"
    });
    let active_fields = read_priority_fields(
        &verified_from_value(&active),
        &default_seats(),
        &all_live_players(),
    )
    .expect("active v2 watch must parse");
    assert_eq!(
        active_fields.mandatory_linked_loop.as_ref().and_then(|w| w.family),
        Some(LoopWatchFamily::LinkedExile)
    );
    let err = apply_priority_fields(&active_fields).expect_err("active Brent witness unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    // Malformed cases: non-power-of-2 stride, distance >= stride, bad hex anchor,
    // missing v2 family, v1 with family, empty witness with non-default stride.
    let bad_watches = [
        json!({ "schema_version": 2, "anchor": VALID_ANCHOR, "cursor": "c", "stride": 3, "distance": 0, "family": "linked_exile" }),
        json!({ "schema_version": 2, "anchor": VALID_ANCHOR, "cursor": "c", "stride": 4, "distance": 4, "family": "linked_exile" }),
        json!({ "schema_version": 2, "anchor": "ZZZZ", "cursor": "c", "stride": 1, "distance": 0, "family": "linked_exile" }),
        json!({ "schema_version": 2, "anchor": VALID_ANCHOR, "cursor": "c", "stride": 2, "distance": 0, "family": null }),
        json!({ "schema_version": 1, "anchor": VALID_ANCHOR, "cursor": "c", "stride": 2, "distance": 0, "family": "linked_exile" }),
        json!({ "schema_version": 2, "anchor": null, "cursor": null, "stride": 2, "distance": 0, "family": null }),
    ];
    for watch in bad_watches {
        let mut state = neutral_state();
        state["mandatory_linked_loop"] = watch;
        let err = read_priority_fields(
            &verified_from_value(&state),
            &default_seats(),
            &all_live_players(),
        )
        .expect_err("malformed loop watch must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }

    // Unknown schema_version is Unsupported.
    let mut future = neutral_state();
    future["mandatory_linked_loop"] = json!({
        "schema_version": 99,
        "anchor": null,
        "cursor": null,
        "stride": 1,
        "distance": 0
    });
    let err = read_priority_fields(
        &verified_from_value(&future),
        &default_seats(),
        &all_live_players(),
    )
    .expect_err("unknown loop schema_version must be unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
}

#[test]
fn accepts_stock_trusted_only_semantic_policy() {
    let mut state = neutral_state();
    state["config"]["semantic_policy"] = json!("trusted_only");
    state["config"]["manual_active_main_phase"] = json!(true);
    let fields = read_priority_fields(
        &verified_from_value(&state),
        &default_seats(),
        &all_live_players(),
    )
    .expect("trusted_only semantic_policy must read");
    assert_eq!(fields.config_flags.semantic_policy, "trusted_only");
    let applied = apply_priority_fields(&fields)
        .expect("trusted_only semantic_policy must be accepted alongside arbitrate_or_pause");
    assert!(applied.manual_active_main_phase);
}

#[test]
fn unsupported_config_policy_flags_return_unsupported() {
    let cases: [(&str, Value); 4] = [
        ("auto_pass_empty_priority", json!(true)),
        ("priority_optimization", json!("aggressive-yield")),
        ("auto_resolve_registered_semantics", json!(false)),
        ("semantic_policy", json!("untrusted_custom")),
    ];
    for (key, value) in cases {
        let mut state = neutral_state();
        state["config"][key] = value;
        let fields = read_priority_fields(
            &verified_from_value(&state),
            &default_seats(),
            &all_live_players(),
        )
        .expect("syntactically valid config flag must read");
        let err = apply_priority_fields(&fields)
            .expect_err("unmodeled config policy flag must return Unsupported");
        assert_eq!(err.kind(), ErrorKind::Unsupported);
    }
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields() {
    let mut original = neutral_state();
    original["action_opportunities"] = json!([{ "seq": 0, "seat": "p1", "tag": "kept" }]);
    original["opportunity_sequence"] = json!(1);
    original["priority_concession_stabilization_version"] = json!(1);
    original["priority_concession_resume_from"] = json!("p2");
    original["post_resolution_priority_version"] = json!(1);
    original["post_resolution_priority_seat"] = json!("p3");
    original["config"]["manual_active_main_phase"] = json!(true);

    let mut players = all_live_players();
    players.insert("p2".to_owned(), false);
    let verified = verified_from_value(&original);
    let fields = read_priority_fields(&verified, &default_seats(), &players)
        .expect("original state admits");

    let mut draft = verified.draft();
    // action_opportunities is owner-managed (append-only); verify direct removal is rejected.
    assert_eq!(
        draft
            .remove("action_opportunities")
            .expect_err("checkpoint owner must forbid deleting action_opportunities")
            .kind(),
        ErrorKind::InvalidData
    );
    draft.set("opportunity_sequence", &99u64).expect("mutate seq");
    draft.remove("priority_concession_resume_from").expect("drop resume");
    draft.set("post_resolution_priority_seat", &"p1").expect("mutate post-res");
    draft.remove("mandatory_linked_loop").expect("drop loop watch");

    let mut config_out = raw_config_map(&original);
    config_out.insert("manual_active_main_phase".to_owned(), json!(false));
    config_out.insert("semantic_policy".to_owned(), json!("trusted_only"));

    apply_to_draft(&fields, &mut draft, &mut config_out).expect("restore succeeds");
    let encoded = encode_with_config(&mut draft, &config_out);
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen succeeds");
    verify_round_trip(&fields, &reopened, &default_seats(), &players)
        .expect("restored checkpoint matches original");
}

#[test]
fn apply_to_draft_rollback_on_error_leaves_draft_unchanged() {
    let state = neutral_state();
    let verified = verified_from_value(&state);
    let mut draft = verified.draft();
    let mut config_out = raw_config_map(&state);
    let before_config = config_out.clone();
    let before_seq = draft.state_member("opportunity_sequence").unwrap().get().to_owned();

    let bad_fields = AdmittedPriorityFields {
        action_opportunities: Vec::new(),
        opportunity_count: 0,
        opportunity_sequence: 0,
        priority_concession_resume_from: None,
        post_resolution_priority_seat: Some("nonexistent-seat".to_owned()),
        mandatory_linked_loop: Some(LoopWatchWire {
            schema_version: 2,
            anchor: None,
            cursor: None,
            stride: 1,
            distance: 0,
            family: None,
        }),
        config_flags: read_priority_fields(&verified, &default_seats(), &all_live_players())
            .expect("valid base flags")
            .config_flags,
    };

    let err = apply_to_draft(&bad_fields, &mut draft, &mut config_out)
        .expect_err("unknown post_resolution_priority_seat must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(
        draft.state_member("opportunity_sequence").unwrap().get(),
        before_seq
    );
    assert_eq!(config_out, before_config);
}
