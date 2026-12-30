//! Unit tests for the 15 saved-game v3 `history` fields handled by
//! `native_record::admission::continuations::history`.
//!
//! Covers causal ordering, non-1-based imported suffixes, all 13 per-event
//! metadata fields, `trace_level` parsing/parity/`Unsupported` gating,
//! unmodeled native metadata `Unsupported` gating, audience filtering (private
//! events never leak), no-double-replay deduplication, `apply_to_draft`
//! restoration, cold reopen, and rollback-on-error.

use std::io::ErrorKind;

use _quorune_rules_native::game::events::{Event as NativeEvent, EventId, EventKind};
use _quorune_rules_native::game::state::SeatId;
use serde_json::{Value, json, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use crate::record_event::{GameEvent, TraceLevel};

use super::apply::*;
use super::read::*;

const TEST_GAME_ID: &str = "history-test-game-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn raw_json(value: Value) -> Box<RawValue> {
    RawValue::from_string(serde_json::to_string(&value).expect("serialize raw JSON"))
        .expect("valid RawValue")
}

fn sample_history_state() -> Value {
    json!({
        "game_id": TEST_GAME_ID,
        "revision": 7,
        "event_sequence": 21,
        "config": {
            "trace_level": "standard"
        },
        "players": {
            "p1": { "life": 40 },
            "p2": { "life": 40 }
        },
        "events": [
            {
                "id": 19,
                "revision": 5,
                "turn": 2,
                "active_player": null,
                "phase": "beginning",
                "step": "upkeep",
                "actor": null,
                "code": "turn.begin",
                "summary": "Turn 2 begins",
                "details": { "turn": 2 },
                "visibility": [],
                "importance": 1,
                "changed_objects": [],
                "changed_players": ["p1"]
            },
            {
                "id": 20,
                "revision": 6,
                "turn": 2,
                "active_player": "p1",
                "phase": "precombat_main",
                "step": "main",
                "actor": "p1",
                "code": "card.draw.private",
                "summary": "p1 draws a hidden card",
                "details": { "card_id": "c7" },
                "visibility": ["p1"],
                "importance": 1,
                "changed_objects": ["c7"],
                "changed_players": ["p1"]
            },
            {
                "id": 21,
                "revision": 7,
                "turn": 2,
                "active_player": "p1",
                "phase": "precombat_main",
                "step": "main",
                "actor": "p1",
                "code": "stack.cast",
                "summary": "p1 casts Sol Ring",
                "details": { "object_id": "c1" },
                "visibility": [],
                "importance": 2,
                "changed_objects": ["c1"],
                "changed_players": ["p1", "p2"]
            }
        ]
    })
}

fn make_native_event(id: u64, cause: Option<u64>) -> NativeEvent {
    NativeEvent {
        id: EventId(id),
        cause: cause.map(EventId),
        kind: EventKind::CardDrawn {
            seat: SeatId(0),
            facts: None,
        },
    }
}

#[test]
fn admits_all_fifteen_fields_and_non_one_based_causal_order() {
    let verified = verified_from_value(&sample_history_state());
    let admitted = read_history(&verified).expect("admit valid history state");
    assert_eq!(trace_level_as_str(admitted.trace_level), "standard");
    assert_eq!(admitted.event_sequence, 21);
    assert_eq!(admitted.events.len(), 3);

    let first = &admitted.events[0];
    assert_eq!(first.id, 19);
    assert_eq!(first.revision, 5);
    assert_eq!(first.turn, 2);
    assert_eq!(first.active_player, None);
    assert_eq!(first.phase, "beginning");
    assert_eq!(first.step, "upkeep");
    assert_eq!(first.actor, None);
    assert_eq!(first.code, "turn.begin");
    assert_eq!(first.summary, "Turn 2 begins");
    assert_eq!(first.details.get("turn"), Some(&json!(2)));
    assert!(first.visibility.is_empty());
    assert_eq!(first.importance, 1);
    assert!(first.changed_objects.is_empty());
    assert_eq!(first.changed_players, vec!["p1"]);

    let third = &admitted.events[2];
    assert_eq!(third.id, 21);
    assert_eq!(third.revision, 7);
    assert_eq!(third.active_player.as_deref(), Some("p1"));
    assert_eq!(third.phase, "precombat_main");
    assert_eq!(third.step, "main");
    assert_eq!(third.actor.as_deref(), Some("p1"));
    assert_eq!(third.code, "stack.cast");
    assert_eq!(third.summary, "p1 casts Sol Ring");
    assert_eq!(third.importance, 2);
    assert_eq!(third.changed_objects, vec!["c1"]);
    assert_eq!(third.changed_players, vec!["p1", "p2"]);
}

#[test]
fn rejects_zero_duplicate_out_of_order_ids_and_revision_regression() {
    let mut zero = sample_history_state();
    zero["events"][0]["id"] = json!(0);
    assert_eq!(
        read_history(&verified_from_value(&zero))
            .err().expect("id 0 must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut dup = sample_history_state();
    dup["events"][1]["id"] = json!(19);
    assert_eq!(
        read_history(&verified_from_value(&dup))
            .err().expect("duplicate event id must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut reversed = sample_history_state();
    reversed["events"][1]["id"] = json!(18);
    assert_eq!(
        read_history(&verified_from_value(&reversed))
            .err().expect("out-of-order event id must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut rev_back = sample_history_state();
    rev_back["events"][2]["revision"] = json!(4);
    assert_eq!(
        read_history(&verified_from_value(&rev_back))
            .err().expect("decreasing revision must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut short_seq = sample_history_state();
    short_seq["event_sequence"] = json!(20);
    assert_eq!(
        read_history(&verified_from_value(&short_seq))
            .err().expect("event_sequence below last event id must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn private_events_never_leak_to_unauthorized_observers_or_spectators() {
    let verified = verified_from_value(&sample_history_state());
    let admitted = read_history(&verified).expect("admit valid history state");

    let p1_rows = project_visible_rows(&admitted.events, "p1", TraceLevel::Standard)
        .expect("project p1 rows");
    assert_eq!(p1_rows.len(), 3);
    assert_eq!(p1_rows[1]["code"], json!("card.draw.private"));

    let p2_rows = project_visible_rows(&admitted.events, "p2", TraceLevel::Standard)
        .expect("project p2 rows");
    assert_eq!(p2_rows.len(), 2);
    assert!(p2_rows.iter().all(|row| row["code"] != "card.draw.private"));

    let spectator_rows = project_visible_rows(&admitted.events, "spectator", TraceLevel::Standard)
        .expect("project spectator rows");
    assert_eq!(spectator_rows.len(), 2);
    assert!(spectator_rows.iter().all(|row| row["code"] != "card.draw.private"));

    let mut leaked_private = sample_history_state();
    leaked_private["events"][1]["visibility"] = json!([]);
    assert_eq!(
        read_history(&verified_from_value(&leaked_private))
            .err().expect("private event with empty visibility must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut spectator_private = sample_history_state();
    spectator_private["events"][1]["visibility"] = json!(["spectator"]);
    assert_eq!(
        read_history(&verified_from_value(&spectator_private))
            .err().expect("private event with spectator visibility must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let forged_private = GameEvent {
        id: 20,
        revision: 6,
        turn: 2,
        active_player: Some("p1".to_owned()),
        phase: "precombat_main".to_owned(),
        step: "main".to_owned(),
        actor: Some("p1".to_owned()),
        code: "card.draw.private".to_owned(),
        details: serde_json::Map::new(),
        visibility: vec!["spectator".to_owned()],
        importance: 1,
        changed_objects: vec!["c7".to_owned()],
        changed_players: vec!["p1".to_owned()],
        summary: "p1 draws a hidden card".to_owned(),
    };
    assert!(!visible_to(&forged_private, "spectator"));
    assert_eq!(
        project_visible_rows(&[forged_private], "spectator", TraceLevel::Standard)
            .err().expect("project_visible_rows must reject spectator on private event")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut unknown_seat = sample_history_state();
    unknown_seat["events"][1]["visibility"] = json!(["p9"]);
    assert_eq!(
        read_history(&verified_from_value(&unknown_seat))
            .err().expect("unknown audience seat must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn trace_level_parsing_unsupported_gating_and_summary_retention_parity() {
    assert_eq!(
        trace_level_as_str(
            parse_trace_level(&raw_json(json!("minimal")), "config.trace_level")
                .expect("parse minimal")
        ),
        "minimal"
    );
    assert_eq!(
        trace_level_as_str(
            parse_trace_level(&raw_json(json!("standard")), "config.trace_level")
                .expect("parse standard")
        ),
        "standard"
    );
    assert_eq!(
        trace_level_as_str(
            parse_trace_level(&raw_json(json!("debug")), "config.trace_level")
                .expect("parse debug")
        ),
        "debug"
    );
    assert_eq!(
        parse_trace_level(&raw_json(json!("verbose")), "config.trace_level")
            .err().expect("unknown trace_level must be Unsupported")
            .kind(),
        ErrorKind::Unsupported
    );
    assert_eq!(
        parse_trace_level(&raw_json(json!(42)), "config.trace_level")
            .err().expect("non-string trace_level must be InvalidData")
            .kind(),
        ErrorKind::InvalidData
    );

    // Read-side admission accepts minimal and debug trace levels; live-projector
    // support gating remains explicit via `require_standard_trace_level`.
    for label in ["minimal", "debug"] {
        let mut s = sample_history_state();
        s["config"]["trace_level"] = json!(label);
        let verified = verified_from_value(&s);
        let admitted = read_history(&verified).expect("read_history admits stock trace_level");
        assert_eq!(trace_level_as_str(admitted.trace_level), label);
        assert_eq!(
            require_standard_trace_level(admitted.trace_level, "config.trace_level")
                .err().expect("live-projector gate rejects non-standard trace_level")
                .kind(),
            ErrorKind::Unsupported
        );
        let proj = from_verified(admitted).expect("projection preserves trace_level");
        let mut draft = verified.draft();
        apply_to_draft(&proj, &mut draft).expect("apply preserves trace_level");
        let encoded = draft.encode().expect("encode");
        let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen");
        verify_round_trip(&proj, &reopened).expect("round-trip preserves trace_level");
    }

    let verified = verified_from_value(&sample_history_state());
    let admitted = read_history(&verified).expect("admit standard history");
    let cast = &admitted.events[2];
    assert!(should_keep_summary(cast, TraceLevel::Standard));
    assert!(should_keep_summary(cast, TraceLevel::Debug));
    assert!(!should_keep_summary(cast, TraceLevel::Minimal));

    let rows = project_visible_rows(&admitted.events, "p1", TraceLevel::Standard)
        .expect("project standard rows");
    assert_eq!(rows[0]["summary"], json!("Turn 2 begins"));
    assert_eq!(rows[2]["summary"], json!("p1 casts Sol Ring"));
    assert!(rows[1].get("summary").is_none());

    let mut minimal_pass = GameEvent {
        id: 22,
        revision: 7,
        turn: 2,
        active_player: Some("p1".to_owned()),
        phase: "precombat_main".to_owned(),
        step: "main".to_owned(),
        actor: Some("p1".to_owned()),
        code: "combat.attack".to_owned(),
        details: serde_json::Map::new(),
        visibility: Vec::new(),
        importance: 1,
        changed_objects: Vec::new(),
        changed_players: Vec::new(),
        summary: "attack".to_owned(),
    };
    assert!(minimal_pass.trace_row(TraceLevel::Minimal).is_none());
    minimal_pass.importance = 0;
    minimal_pass.code = "stack.cast".to_owned();
    assert!(minimal_pass.trace_row(TraceLevel::Minimal).is_none());
}

#[test]
fn unmodeled_native_event_metadata_returns_unsupported() {
    let bare = GameEvent {
        id: 1,
        revision: 0,
        turn: 0,
        active_player: None,
        phase: String::new(),
        step: String::new(),
        actor: None,
        code: "card.draw".to_owned(),
        details: serde_json::Map::new(),
        visibility: Vec::new(),
        importance: 1,
        changed_objects: Vec::new(),
        changed_players: Vec::new(),
        summary: String::new(),
    };
    ensure_native_event_metadata_supported(&bare, "state.events[0]")
        .expect("bare native-equivalent event passes");

    let verified = verified_from_value(&sample_history_state());
    let admitted = read_history(&verified).expect("admit rich metadata event");
    assert_eq!(
        ensure_native_event_metadata_supported(&admitted.events[0], "state.events[0]")
            .err().expect("rich metadata must fail closed as Unsupported")
            .kind(),
        ErrorKind::Unsupported
    );
}

#[test]
fn no_double_replay_checks_imported_suffix_and_causal_links() {
    let journal = [
        make_native_event(19, None),
        make_native_event(20, Some(19)),
        make_native_event(21, Some(20)),
    ];
    check_no_double_replay(&journal, EventId(21)).expect("contiguous suffix passes");
    assert_eq!(
        check_no_double_replay(&journal, EventId(22))
            .err().expect("mismatched tail must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let duplicated = [
        make_native_event(19, None),
        make_native_event(19, None),
    ];
    assert_eq!(
        check_no_double_replay(&duplicated, EventId(19))
            .err().expect("duplicate event must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let gapped = [
        make_native_event(19, None),
        make_native_event(21, Some(19)),
    ];
    assert_eq!(
        check_no_double_replay(&gapped, EventId(21))
            .err().expect("gapped journal must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let bad_cause = [
        make_native_event(19, None),
        make_native_event(20, Some(20)),
    ];
    assert_eq!(
        check_no_double_replay(&bad_cause, EventId(20))
            .err().expect("self-causal event must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn apply_to_draft_restores_dropped_fields_cold_reopens_and_rolls_back_on_error() {
    let base_verified = verified_from_value(&sample_history_state());
    let base_hash = base_verified.state_hash().to_owned();
    let projection = from_verified(read_history(&base_verified).expect("admit base"))
        .expect("build projection");

    // `events` is owner-managed on `CheckpointDraft`; direct removal must fail.
    let mut draft = base_verified.draft();
    assert_eq!(
        draft
            .remove("events")
            .err()
            .expect("owner must forbid removing events directly")
            .kind(),
        ErrorKind::InvalidData
    );
    draft.set("event_sequence", &json!(0)).expect("mutate event_sequence");
    draft
        .set("config", &json!({ "trace_level": "debug" }))
        .expect("mutate trace_level");

    apply_to_draft(&projection, &mut draft).expect("restore history fields onto draft");
    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen restored draft");
    verify_round_trip(&projection, &reopened).expect("round-trip matches exactly");

    // Atomic rollback check: malformed `config` must fail before writing `event_sequence`.
    let mut bad_cfg_draft = base_verified.draft();
    bad_cfg_draft
        .set("event_sequence", &json!(0))
        .expect("set event_sequence");
    bad_cfg_draft
        .set("config", &json!("not-an-object"))
        .expect("corrupt config");
    assert_eq!(
        apply_to_draft(&projection, &mut bad_cfg_draft)
            .err().expect("malformed config must fail apply_to_draft")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        bad_cfg_draft
            .state_member("event_sequence")
            .map(|raw| raw.get().trim()),
        Some("0")
    );

    // Rollback check: corrupting a scratch draft fails verify_round_trip without touching base.
    let mut bad_draft = base_verified.draft();
    bad_draft
        .set("event_sequence", &json!(99))
        .expect("corrupt event_sequence on scratch draft");
    let bad_encoded = bad_draft.encode().expect("encode corrupt draft");
    let bad_reopened = test_reopen_encoded(&bad_encoded, TEST_GAME_ID).expect("reopen corrupt");
    assert_eq!(
        verify_round_trip(&projection, &bad_reopened)
            .err().expect("corrupted round-trip must fail")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(base_verified.state_hash(), base_hash);
    assert_eq!(
        base_verified
            .state_member("event_sequence")
            .map(|raw| raw.get().trim()),
        Some("21")
    );
}
