#![cfg(feature = "native-game")]

//! Independent unit tests for the 14 `opening` continuation fields:
//! - private keys rejected on wire: `_draft_colors`, `_registered_reveals`,
//!   `_scheme_registration`
//! - state: `mulligan_round`
//! - config policy: `auto_untap`, `auto_draw`, `realistic_mulligan_guard`
//! - config variants: `giant_teams`, `vanguard_modifiers`, `archenemy_seat`,
//!   `multiplayer`, `giant_order`
//! - players: `mulligan_penalty`, `mulligan_status` (paired with
//!   `mulligans_taken` and `kept_hand`)

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{apply_to_draft, verify_round_trip, write_opening};
use super::read::{
    AdmittedOpening, MulliganStatus, OpeningPolicy, effective_free_mulligans, read_opening,
};

const GAME_ID: &str = "game-opening-test-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn config_map_from_value(state: &Value) -> BTreeMap<String, Value> {
    state["config"]
        .as_object()
        .expect("state.config must be an object")
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect()
}

fn stock_2p_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "mulligan_round": 0,
        "turn_order": ["p1", "p2"],
        "players": {
            "p1": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false,
                "hand": ["secret-a1", "secret-a2"]
            },
            "p2": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false,
                "hand": ["secret-b1", "secret-b2"]
            }
        },
        "config": {
            "format_name": "commander",
            "max_players": 2,
            "opening_hand_size": 7,
            "auto_untap": true,
            "auto_draw": true,
            "realistic_mulligan_guard": true
        }
    })
}

fn stock_4p_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "mulligan_round": 0,
        "turn_order": ["p1", "p2", "p3", "p4"],
        "players": {
            "p1": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false
            },
            "p2": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false
            },
            "p3": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false
            },
            "p4": {
                "in_game": true,
                "life": 40,
                "mulligans_taken": 0,
                "mulligan_penalty": 0,
                "mulligan_status": "pending",
                "kept_hand": false
            }
        },
        "config": {
            "format_name": "commander",
            "max_players": 4,
            "opening_hand_size": 7,
            "auto_untap": true,
            "auto_draw": true,
            "realistic_mulligan_guard": true
        }
    })
}

fn snapshot_opening_draft(draft: &null_priority_record_codec::CheckpointDraft<'_>) -> BTreeMap<&'static str, Option<String>> {
    ["mulligan_round", "players", "config"]
        .into_iter()
        .map(|k| (k, draft.state_member(k).map(|r| r.get().to_owned())))
        .collect()
}

#[test]
fn stock_2p_and_4p_sequential_mulligan_and_cold_reopen() {
    assert_eq!(effective_free_mulligans(None, 2), 0);
    assert_eq!(effective_free_mulligans(None, 4), 1);

    // 2-player: p1 mulligans once (penalty=1), p2 keeps; round advances to 1.
    let v2 = verified_from_value(&stock_2p_state());
    let mut o2 = read_opening(&v2).expect("read stock 2p opening");
    assert_eq!(o2.mulligan_round, 0);
    o2.mulligan_round = 1;
    let p1 = o2.players.get_mut("p1").expect("p1");
    p1.mulligans_taken = 1;
    p1.mulligan_penalty = 1;
    let p2 = o2.players.get_mut("p2").expect("p2");
    p2.mulligan_status = MulliganStatus::Kept;
    p2.kept_hand = true;

    let mut draft = v2.draft();
    write_opening(&mut draft, &o2).expect("write_opening 2p");
    let encoded = draft.encode().expect("encode 2p draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen 2p");
    verify_round_trip(&o2, &reopened).expect("2p round-trip parity");

    // 4-player: first mulligan is free (penalty=0), second mulligan has penalty=1.
    let v4 = verified_from_value(&stock_4p_state());
    let mut o4 = read_opening(&v4).expect("read stock 4p opening");
    o4.mulligan_round = 2;
    let p1 = o4.players.get_mut("p1").expect("p1");
    p1.mulligans_taken = 1;
    p1.mulligan_penalty = 0;
    let p3 = o4.players.get_mut("p3").expect("p3");
    p3.mulligans_taken = 2;
    p3.mulligan_penalty = 1;
    let p4 = o4.players.get_mut("p4").expect("p4");
    p4.mulligan_status = MulliganStatus::Kept;
    p4.kept_hand = true;

    let mut draft4 = v4.draft();
    write_opening(&mut draft4, &o4).expect("write_opening 4p");
    let encoded4 = draft4.encode().expect("encode 4p draft");
    let reopened4 = test_reopen_encoded(&encoded4, GAME_ID).expect("reopen 4p");
    verify_round_trip(&o4, &reopened4).expect("4p round-trip parity");
}

#[test]
fn simultaneous_mid_round_preserves_independent_seats_and_hides_hands() {
    let mut state = stock_2p_state();
    state["mulligan_round"] = json!(1);
    state["players"]["p1"]["mulligan_status"] = json!("kept");
    state["players"]["p1"]["kept_hand"] = json!(true);
    state["players"]["p2"]["mulligans_taken"] = json!(1);
    state["players"]["p2"]["mulligan_penalty"] = json!(1);
    state["players"]["p2"]["mulligan_status"] = json!("pending");
    state["players"]["p2"]["kept_hand"] = json!(false);

    let verified = verified_from_value(&state);
    let opening = read_opening(&verified).expect("mid-round read succeeds");

    // AdmittedOpening carries no hand/library card order or private opening tuples.
    let debug_text = format!("{opening:?}");
    assert!(!debug_text.contains("secret-a1"));
    assert!(!debug_text.contains("secret-b1"));
    assert_eq!(opening.players["p1"].mulligan_status, MulliganStatus::Kept);
    assert_eq!(opening.players["p2"].mulligan_status, MulliganStatus::Pending);

    let mut draft = verified.draft();
    write_opening(&mut draft, &opening).expect("write_opening mid-round");
    let encoded = draft.encode().expect("encode mid-round");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen mid-round");
    verify_round_trip(&opening, &reopened).expect("mid-round parity");
}

#[test]
fn apply_to_draft_mutates_round_players_and_policy_config() {
    let state = stock_2p_state();
    let verified = verified_from_value(&state);
    let mut opening = read_opening(&verified).expect("read stock");
    opening.mulligan_round = 3;
    opening.policy = OpeningPolicy {
        auto_untap: false,
        auto_draw: false,
        realistic_mulligan_guard: false,
    };
    let p1 = opening.players.get_mut("p1").expect("p1");
    p1.mulligans_taken = 2;
    p1.mulligan_penalty = 2;
    p1.mulligan_status = MulliganStatus::Kept;
    p1.kept_hand = true;

    let mut config_out = config_map_from_value(&state);
    let mut draft = verified.draft();
    apply_to_draft(&opening, &mut draft, &mut config_out).expect("apply_to_draft succeeds");

    assert_eq!(
        draft.state_member("mulligan_round").expect("round").get(),
        "3"
    );
    assert_eq!(config_out["auto_untap"], json!(false));
    assert_eq!(config_out["auto_draw"], json!(false));
    assert_eq!(config_out["realistic_mulligan_guard"], json!(false));
    let players_json: Value =
        serde_json::from_str(draft.state_member("players").expect("players").get())
            .expect("players JSON");
    assert_eq!(players_json["p1"]["mulligans_taken"], json!(2));
    assert_eq!(players_json["p1"]["mulligan_penalty"], json!(2));
    assert_eq!(players_json["p1"]["mulligan_status"], json!("kept"));
    assert_eq!(players_json["p1"]["kept_hand"], json!(true));
    // Non-opening player fields are preserved verbatim.
    assert_eq!(players_json["p1"]["life"], json!(40));
}

#[test]
fn rollback_on_error_leaves_draft_and_config_unchanged() {
    let state = stock_2p_state();
    let verified = verified_from_value(&state);
    let mut opening = read_opening(&verified).expect("read stock");
    let mut config_out = config_map_from_value(&state);
    let config_before = config_out.clone();
    let mut draft = verified.draft();
    let draft_before = snapshot_opening_draft(&draft);

    // Penalty drift must fail before mutating draft or config_out.
    opening.mulligan_round = 9;
    opening.policy.auto_untap = false;
    opening.players.get_mut("p1").expect("p1").mulligan_penalty = 5;

    let err = apply_to_draft(&opening, &mut draft, &mut config_out)
        .expect_err("penalty drift must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(snapshot_opening_draft(&draft), draft_before);
    assert_eq!(config_out, config_before);

    // Variant key in config_out must fail with Unsupported without mutation.
    let valid_opening = read_opening(&verified).expect("valid stock");
    config_out.insert("giant_order".to_owned(), json!([["p1", "p2"], ["p3", "p4"]]));
    let config_with_variant = config_out.clone();
    let err = apply_to_draft(&valid_opening, &mut draft, &mut config_out)
        .expect_err("variant config must be rejected");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
    assert_eq!(snapshot_opening_draft(&draft), draft_before);
    assert_eq!(config_out, config_with_variant);
}

#[test]
fn absent_null_and_malformed_config_policies() {
    // Absent policy keys and mulligan_round default to true / 0.
    let mut absent_state = stock_2p_state();
    absent_state.as_object_mut().expect("state").remove("mulligan_round");
    let cfg = absent_state["config"].as_object_mut().expect("config");
    cfg.remove("auto_untap");
    cfg.remove("auto_draw");
    cfg.remove("realistic_mulligan_guard");

    let opening = read_opening(&verified_from_value(&absent_state)).expect("absent defaults ok");
    assert_eq!(opening.mulligan_round, 0);
    assert_eq!(
        opening.policy,
        OpeningPolicy {
            auto_untap: true,
            auto_draw: true,
            realistic_mulligan_guard: true,
        }
    );

    // Explicit null on any policy bool or mulligan_round -> InvalidData.
    for key in ["auto_untap", "auto_draw", "realistic_mulligan_guard"] {
        let mut null_state = stock_2p_state();
        null_state["config"][key] = Value::Null;
        let err = read_opening(&verified_from_value(&null_state))
            .expect_err("null policy bool must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData, "key={key}");

        let mut bad_state = stock_2p_state();
        bad_state["config"][key] = json!("true");
        let err = read_opening(&verified_from_value(&bad_state))
            .expect_err("string policy bool must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData, "key={key}");
    }

    let mut null_round = stock_2p_state();
    null_round["mulligan_round"] = Value::Null;
    assert_eq!(
        read_opening(&verified_from_value(&null_round))
            .expect_err("null mulligan_round must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn bottoming_status_gating() {
    // bottoming with mulligan_bottom_on_keep_version == 1 -> InvalidData
    let mut conflict = stock_2p_state();
    conflict["config"]["mulligan_bottom_on_keep_version"] = json!(1);
    conflict["players"]["p1"]["mulligans_taken"] = json!(1);
    conflict["players"]["p1"]["mulligan_penalty"] = json!(1);
    conflict["players"]["p1"]["mulligan_status"] = json!("bottoming");
    conflict["players"]["p1"]["kept_hand"] = json!(false);
    assert_eq!(
        read_opening(&verified_from_value(&conflict))
            .expect_err("bottoming with bottom_on_keep_version=1 must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // legacy bottoming (absent marker, penalty > 0, !kept_hand) -> Unsupported
    let mut legacy = stock_2p_state();
    legacy["players"]["p1"]["mulligans_taken"] = json!(1);
    legacy["players"]["p1"]["mulligan_penalty"] = json!(1);
    legacy["players"]["p1"]["mulligan_status"] = json!("bottoming");
    legacy["players"]["p1"]["kept_hand"] = json!(false);
    assert_eq!(
        read_opening(&verified_from_value(&legacy))
            .expect_err("legacy bottoming must return Unsupported")
            .kind(),
        ErrorKind::Unsupported
    );

    // bottoming with kept_hand == true -> InvalidData
    let mut invalid_kept = stock_2p_state();
    invalid_kept["players"]["p1"]["mulligans_taken"] = json!(1);
    invalid_kept["players"]["p1"]["mulligan_penalty"] = json!(1);
    invalid_kept["players"]["p1"]["mulligan_status"] = json!("bottoming");
    invalid_kept["players"]["p1"]["kept_hand"] = json!(true);
    assert_eq!(
        read_opening(&verified_from_value(&invalid_kept))
            .expect_err("bottoming + kept_hand must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn rejects_stale_mismatches_private_keys_and_variants() {
    // kept_hand true with mulligan_status pending -> InvalidData
    let mut mismatch = stock_2p_state();
    mismatch["players"]["p1"]["kept_hand"] = json!(true);
    assert_eq!(
        read_opening(&verified_from_value(&mismatch))
            .expect_err("kept_hand mismatch must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // penalty mismatch -> InvalidData
    let mut bad_penalty = stock_2p_state();
    bad_penalty["players"]["p1"]["mulligans_taken"] = json!(2);
    bad_penalty["players"]["p1"]["mulligan_penalty"] = json!(1);
    assert_eq!(
        read_opening(&verified_from_value(&bad_penalty))
            .expect_err("penalty mismatch must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // unknown mulligan_status -> InvalidData
    let mut bad_status = stock_2p_state();
    bad_status["players"]["p1"]["mulligan_status"] = json!("redrawing");
    assert_eq!(
        read_opening(&verified_from_value(&bad_status))
            .expect_err("unknown status must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // private keys on wire -> InvalidData
    for key in [
        "_draft_colors",
        "_registered_reveals",
        "_scheme_registration",
    ] {
        let mut leaked = stock_2p_state();
        leaked[key] = json!([]);
        assert_eq!(
            read_opening(&verified_from_value(&leaked))
                .expect_err("private key on wire must fail")
                .kind(),
            ErrorKind::InvalidData,
            "key={key}"
        );
    }

    // non-null variant fields -> Unsupported; explicit null -> accepted
    let variants = [
        ("giant_teams", json!({"p1": "a", "p2": "a", "p3": "b", "p4": "b"})),
        ("vanguard_modifiers", json!({"life": 3, "hand": -1})),
        ("archenemy_seat", json!("p1")),
        ("multiplayer", json!({"variant": "planechase"})),
        ("giant_order", json!([["p1", "p2"], ["p3", "p4"]])),
    ];
    for (key, value) in variants {
        let mut with_variant = stock_2p_state();
        with_variant["config"][key] = value;
        assert_eq!(
            read_opening(&verified_from_value(&with_variant))
                .expect_err("non-null variant must be Unsupported")
                .kind(),
            ErrorKind::Unsupported,
            "key={key}"
        );

        let mut with_null = stock_2p_state();
        with_null["config"][key] = Value::Null;
        let admitted: AdmittedOpening =
            read_opening(&verified_from_value(&with_null)).expect("null variant is accepted");
        assert_eq!(admitted.mulligan_round, 0);
    }

    // malformed giant_order shape -> InvalidData
    let mut bad_order = stock_2p_state();
    bad_order["config"]["giant_order"] = json!(["p1", "p2"]);
    assert_eq!(
        read_opening(&verified_from_value(&bad_order))
            .expect_err("malformed giant_order must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn mulligan_bottom_on_keep_v1_round_trip_and_invalid_versions() {
    let mut state = stock_2p_state();
    state["config"]["mulligan_bottom_on_keep_version"] = json!(1);
    state["players"]["p1"]["mulligans_taken"] = json!(1);
    state["players"]["p1"]["mulligan_penalty"] = json!(1);
    state["players"]["p1"]["mulligan_status"] = json!("kept");
    state["players"]["p1"]["kept_hand"] = json!(true);

    let verified = verified_from_value(&state);
    let opening = read_opening(&verified).expect("v1 bottom-on-keep must admit");
    assert_eq!(opening.mulligan_bottom_on_keep_version, Some(1));
    assert_eq!(opening.turn_order, vec!["p1", "p2"]);

    let mut draft = verified.draft();
    write_opening(&mut draft, &opening).expect("write v1 bottom-on-keep");
    let encoded = draft.encode().expect("encode v1 draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen v1 draft");
    verify_round_trip(&opening, &reopened).expect("v1 round-trip parity");

    for bad_ver in [json!(0), json!(2), json!(99)] {
        let mut unsupported_state = stock_2p_state();
        unsupported_state["config"]["mulligan_bottom_on_keep_version"] = bad_ver;
        assert_eq!(
            read_opening(&verified_from_value(&unsupported_state))
                .expect_err("unsupported bottom-on-keep version must fail")
                .kind(),
            ErrorKind::Unsupported
        );
    }

    for bad_lit in [Value::Null, json!("1"), json!(true)] {
        let mut malformed_state = stock_2p_state();
        malformed_state["config"]["mulligan_bottom_on_keep_version"] = bad_lit;
        assert_eq!(
            read_opening(&verified_from_value(&malformed_state))
                .expect_err("malformed bottom-on-keep literal must fail")
                .kind(),
            ErrorKind::InvalidData
        );
    }
}

#[test]
fn seat_order_and_opening_hand_size_fail_closed() {
    let mut missing_order = stock_2p_state();
    missing_order.as_object_mut().unwrap().remove("turn_order");
    assert_eq!(
        read_opening(&verified_from_value(&missing_order))
            .expect_err("missing turn_order must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut dup_order = stock_2p_state();
    dup_order["turn_order"] = json!(["p1", "p1"]);
    assert_eq!(
        read_opening(&verified_from_value(&dup_order))
            .expect_err("duplicate turn_order must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut mismatch_order = stock_2p_state();
    mismatch_order["turn_order"] = json!(["p1", "p3"]);
    assert_eq!(
        read_opening(&verified_from_value(&mismatch_order))
            .expect_err("turn_order/players mismatch must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut bad_seat_field = stock_2p_state();
    bad_seat_field["players"]["p1"]["seat"] = json!("p2");
    assert_eq!(
        read_opening(&verified_from_value(&bad_seat_field))
            .expect_err("declared seat mismatch must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut dup_giant = stock_2p_state();
    dup_giant["config"]["giant_order"] = json!([["p1", "p1"], ["p2", "p3"]]);
    assert_eq!(
        read_opening(&verified_from_value(&dup_giant))
            .expect_err("duplicate seat in giant_order must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut padded_giant = stock_2p_state();
    padded_giant["config"]["giant_order"] = json!([[" p1", "p2"], ["p3", "p4"]]);
    assert_eq!(
        read_opening(&verified_from_value(&padded_giant))
            .expect_err("padded seat in giant_order must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut huge_hand = stock_2p_state();
    huge_hand["config"]["opening_hand_size"] = json!(100);
    assert_eq!(
        read_opening(&verified_from_value(&huge_hand))
            .expect_err("opening_hand_size >= 100 must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}
