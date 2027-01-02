#![cfg(feature = "native-game")]

//! Unit tests for the 23 `yield_policy` continuation fields:
//! `PlayerState.yield_policy` plus all 22 inner fields of `YieldPolicy`.

use std::io::ErrorKind;

use _np_rules_native::priority::yield_policy::{
    ChangeEpochs, ControlScope, OpenGrant, Phase, Step, TurnClock, WindowTime, YieldInvalidation,
    YieldMode, YieldStopStep, YieldWindow,
};
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_to_draft, apply_yield_policy, evaluate_extended_lifetime_invalidation,
    evaluate_invalidation, evaluate_restored_consent_invalidation,
    validate_monotonic_step_occurrence, validate_restored_consent, verify_round_trip,
};
use super::read::{
    decode_signature_hex, parse_legacy_yield_policy, read_all_yield_policies,
    read_player_yield_policy,
};

const GAME_ID: &str = "game-yield-policy-test-001";
const ACTION_SIG: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const ACTION_SIG_2: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
const STACK_SIG: &str = "1111111111111111111111111111111111111111111111111111111111111111";
const STACK_SIG_2: &str = "2222222222222222222222222222222222222222222222222222222222222222";

fn raw_from_value(value: &Value) -> Box<RawValue> {
    RawValue::from_string(serde_json::to_string(value).expect("serialize JSON value"))
        .expect("valid RawValue")
}

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn neutral_yield_json() -> Value {
    json!({
        "mode": "none",
        "created_revision": 0,
        "created_event_sequence": 0,
        "created_stack_change_epoch": 0,
        "created_public_change_epoch": 0,
        "created_draw_epoch": 0,
        "created_action_change_epoch": 0,
        "created_turn_sequence": 0,
        "created_priority_epoch": 0,
        "created_active_player": null,
        "created_phase": null,
        "created_step": null,
        "created_land_plays_remaining": null,
        "action_signature": null,
        "stack_signature": null,
        "expires_turn_sequence": null,
        "expires_on_stack_change": true,
        "expires_on_hand_change": true,
        "expires_on_battlefield_change": true,
        "stop_phase": null,
        "stop_step": null,
        "note": ""
    })
}

fn active_yield_json(mode: &str) -> Value {
    json!({
        "mode": mode,
        "created_revision": 10,
        "created_event_sequence": 25,
        "created_stack_change_epoch": 3,
        "created_public_change_epoch": 4,
        "created_draw_epoch": 2,
        "created_action_change_epoch": 5,
        "created_turn_sequence": 2,
        "created_priority_epoch": 7,
        "created_active_player": "p1",
        "created_phase": "precombat_main",
        "created_step": "main",
        "created_land_plays_remaining": 1,
        "action_signature": ACTION_SIG,
        "stack_signature": STACK_SIG,
        "expires_turn_sequence": 9,
        "expires_on_stack_change": false,
        "expires_on_hand_change": false,
        "expires_on_battlefield_change": false,
        "stop_phase": "combat",
        "stop_step": "combat_damage",
        "note": "yield through combat setup"
    })
}

fn state_with_policies(p1_policy: Value, p2_policy: Value) -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 10,
        "events": [],
        "capabilities": {},
        "players": {
            "p1": {
                "seat": "p1",
                "life": 40,
                "yield_policy": p1_policy
            },
            "p2": {
                "seat": "p2",
                "life": 38,
                "yield_policy": p2_policy
            }
        }
    })
}

fn base_window<'a>(
    action_sig: &'a [u8; 32],
    stack_sig: &'a [u8; 32],
) -> YieldWindow<'a, &'a str, [u8; 32], [u8; 32]> {
    YieldWindow {
        scope: ControlScope {
            seat: "p2",
            actor: "p2",
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        },
        time: WindowTime {
            revision: 10,
            event_sequence: 25,
            opportunity_sequence: 12,
            turn: TurnClock {
                turn_sequence: 2,
                step_occurrence: 0,
                step: Step::PrecombatMain,
            },
            priority_epoch: 7,
        },
        active_player: Some("p1"),
        holder_on_active_turn: false,
        epochs: ChangeEpochs {
            stack: 3,
            public: 4,
            draw: 2,
            action: 5,
        },
        land_plays_remaining: 1,
        action_signature: action_sig,
        stack_signature: stack_sig,
    }
}

fn base_grant() -> OpenGrant<&'static str, u64> {
    OpenGrant {
        scope: ControlScope {
            seat: "p2",
            actor: "p2",
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        },
        decision: 42,
        active_player: Some("p1"),
        issued_at: WindowTime {
            revision: 9,
            event_sequence: 24,
            opportunity_sequence: 12,
            turn: TurnClock {
                turn_sequence: 2,
                step_occurrence: 0,
                step: Step::PrecombatMain,
            },
            priority_epoch: 7,
        },
    }
}

#[test]
fn neutral_none_yield_policy_round_trips() {
    let state = state_with_policies(neutral_yield_json(), neutral_yield_json());
    let verified = verified_from_value(&state);

    let parsed = read_player_yield_policy(&verified, "p1").expect("neutral yield parses");
    assert!(parsed.is_neutral());
    assert_eq!(parsed.policy.mode, YieldMode::None);
    apply_yield_policy("p1", &parsed).expect("neutral yield applies cleanly");

    let mut draft = verified.draft();
    apply_to_draft("p1", &parsed, &mut draft).expect("apply neutral policy to draft");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
    verify_round_trip("p1", &parsed, &reopened).expect("round-trip matches");
}

#[test]
fn all_23_fields_and_stock_lifetime_terms_round_trip() {
    let active = active_yield_json("until_public_change");
    let state = state_with_policies(neutral_yield_json(), active.clone());
    let verified = verified_from_value(&state);

    let all = read_all_yield_policies(&verified, &["p1".to_owned(), "p2".to_owned()])
        .expect("read all player policies");
    let parsed = all.get("p2").expect("p2 policy present");

    assert_eq!(parsed.policy.mode, YieldMode::UntilPublicChange);
    assert_eq!(parsed.policy.created_revision, 10);
    assert_eq!(parsed.policy.created_event_sequence, 25);
    assert_eq!(parsed.policy.created_stack_change_epoch, 3);
    assert_eq!(parsed.policy.created_public_change_epoch, 4);
    assert_eq!(parsed.policy.created_draw_epoch, 2);
    assert_eq!(parsed.policy.created_action_change_epoch, 5);
    assert_eq!(parsed.policy.created_turn_sequence, 2);
    assert_eq!(parsed.policy.created_priority_epoch, 7);
    assert_eq!(parsed.policy.created_active_player.as_deref(), Some("p1"));
    assert_eq!(parsed.policy.created_phase, Some(Phase::PrecombatMain));
    assert_eq!(parsed.policy.created_step, Some(Step::PrecombatMain));
    assert_eq!(parsed.created_step_wire.as_deref(), Some("main"));
    assert_eq!(parsed.policy.created_land_plays_remaining, Some(1));
    assert_eq!(parsed.action_signature_hex.as_deref(), Some(ACTION_SIG));
    assert_eq!(parsed.stack_signature_hex.as_deref(), Some(STACK_SIG));
    assert_eq!(parsed.policy.expires_turn_sequence, Some(9));
    assert!(!parsed.policy.expires_on_stack_change);
    assert!(!parsed.policy.expires_on_hand_change);
    assert!(!parsed.policy.expires_on_battlefield_change);
    assert_eq!(parsed.policy.stop_phase, Some(Phase::Combat));
    assert_eq!(parsed.policy.stop_step, Some(YieldStopStep::EitherCombatDamage));
    assert_eq!(parsed.stop_step_wire.as_deref(), Some("combat_damage"));
    assert_eq!(parsed.policy.note, "yield through combat setup");

    assert_eq!(parsed.to_json_value(), active);

    let mut draft = verified.draft();
    apply_to_draft("p2", parsed, &mut draft).expect("apply active policy to draft");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
    verify_round_trip("p2", parsed, &reopened).expect("all 23 fields round-trip losslessly");
}

#[test]
fn stock_lifetime_fields_do_not_suppress_live_invalidation() {
    let raw = raw_from_value(&active_yield_json("until_public_change"));
    let parsed = parse_legacy_yield_policy(&raw, "players.p2.yield_policy").expect("parse active");
    let action_sig = decode_signature_hex(ACTION_SIG).expect("valid action sig");
    let action_sig_2 = decode_signature_hex(ACTION_SIG_2).expect("valid action sig 2");
    let stack_sig = decode_signature_hex(STACK_SIG).expect("valid stack sig");
    let stack_sig_2 = decode_signature_hex(STACK_SIG_2).expect("valid stack sig 2");

    // Unchanged board keeps yield active.
    let same = base_window(&action_sig, &stack_sig);
    assert_eq!(evaluate_invalidation(&parsed, &same, false), None);

    // Stack epoch/signature change still invalidates despite expires_on_stack_change = false.
    let mut stack_changed = base_window(&action_sig, &stack_sig_2);
    stack_changed.epochs.stack += 1;
    assert_eq!(
        evaluate_invalidation(&parsed, &stack_changed, false),
        Some(YieldInvalidation::Stack)
    );

    // Draw epoch change still invalidates despite expires_on_hand_change = false.
    let mut draw_changed = base_window(&action_sig, &stack_sig);
    draw_changed.epochs.draw += 1;
    assert_eq!(
        evaluate_invalidation(&parsed, &draw_changed, false),
        Some(YieldInvalidation::Draw)
    );

    // Action epoch change still invalidates despite expires_on_hand_change = false.
    let mut action_epoch_changed = base_window(&action_sig, &stack_sig);
    action_epoch_changed.epochs.action += 1;
    assert_eq!(
        evaluate_invalidation(&parsed, &action_epoch_changed, false),
        Some(YieldInvalidation::ActionChange)
    );

    // Public epoch change still invalidates despite expires_on_battlefield_change = false.
    let mut public_changed = base_window(&action_sig, &stack_sig);
    public_changed.epochs.public += 1;
    assert_eq!(
        evaluate_invalidation(&parsed, &public_changed, false),
        Some(YieldInvalidation::PublicChange)
    );

    // Land plays or action signature mismatch invalidates with ActionChange.
    let mut lands_changed = base_window(&action_sig, &stack_sig);
    lands_changed.land_plays_remaining = 0;
    assert_eq!(
        evaluate_invalidation(&parsed, &lands_changed, false),
        Some(YieldInvalidation::ActionChange)
    );

    let action_sig_changed = base_window(&action_sig_2, &stack_sig);
    assert_eq!(
        evaluate_invalidation(&parsed, &action_sig_changed, false),
        Some(YieldInvalidation::ActionChange)
    );
}

#[test]
fn all_four_modes_parse_and_invalidate_by_precedence() {
    let action_sig = decode_signature_hex(ACTION_SIG).expect("valid action sig");
    let stack_sig = decode_signature_hex(STACK_SIG).expect("valid stack sig");

    let none_raw = raw_from_value(&neutral_yield_json());
    let none = parse_legacy_yield_policy(&none_raw, "p").expect("none parses");
    assert_eq!(none.policy.mode, YieldMode::None);
    assert_eq!(
        evaluate_invalidation(&none, &base_window(&action_sig, &stack_sig), true),
        None
    );

    let my_turn_raw = raw_from_value(&active_yield_json("until_my_turn"));
    let my_turn = parse_legacy_yield_policy(&my_turn_raw, "p").expect("until_my_turn parses");
    assert_eq!(my_turn.policy.mode, YieldMode::UntilMyTurn);
    let mut active_turn_window = base_window(&action_sig, &stack_sig);
    active_turn_window.holder_on_active_turn = true;
    assert_eq!(
        evaluate_invalidation(&my_turn, &active_turn_window, false),
        Some(YieldInvalidation::Phase)
    );

    let auto_raw = raw_from_value(&active_yield_json("auto_if_no_response"));
    let auto = parse_legacy_yield_policy(&auto_raw, "p").expect("auto_if_no_response parses");
    assert_eq!(auto.policy.mode, YieldMode::AutoIfNoResponse);
    assert_eq!(
        evaluate_invalidation(&auto, &base_window(&action_sig, &stack_sig), false),
        None
    );
    assert_eq!(
        evaluate_invalidation(&auto, &base_window(&action_sig, &stack_sig), true),
        Some(YieldInvalidation::ActionChange)
    );
}

#[test]
fn stop_phase_and_step_aliases_and_rejections() {
    let action_sig = decode_signature_hex(ACTION_SIG).expect("valid action sig");
    let stack_sig = decode_signature_hex(STACK_SIG).expect("valid stack sig");

    // Legacy "combat_damage" maps to EitherCombatDamage and matches both steps.
    let raw = raw_from_value(&active_yield_json("until_public_change"));
    let parsed = parse_legacy_yield_policy(&raw, "p").expect("combat_damage alias parses");
    assert_eq!(parsed.policy.stop_step, Some(YieldStopStep::EitherCombatDamage));

    let mut first_strike = base_window(&action_sig, &stack_sig);
    first_strike.time.turn.step = Step::FirstStrikeDamage;
    assert_eq!(
        evaluate_invalidation(&parsed, &first_strike, false),
        Some(YieldInvalidation::Phase)
    );

    let mut normal_damage = base_window(&action_sig, &stack_sig);
    normal_damage.time.turn.step = Step::CombatDamage;
    assert_eq!(
        evaluate_invalidation(&parsed, &normal_damage, false),
        Some(YieldInvalidation::Phase)
    );

    // Legacy "main" alias resolves via postcombat_main.
    let mut post_main = active_yield_json("until_public_change");
    post_main["created_phase"] = json!("postcombat_main");
    post_main["created_step"] = json!("main");
    post_main["stop_phase"] = json!("postcombat_main");
    post_main["stop_step"] = json!("main");
    let post_parsed = parse_legacy_yield_policy(&raw_from_value(&post_main), "p")
        .expect("postcombat_main alias parses");
    assert_eq!(post_parsed.policy.created_step, Some(Step::PostcombatMain));
    assert_eq!(
        post_parsed.policy.stop_step,
        Some(YieldStopStep::Exact(Step::PostcombatMain))
    );

    // Reject Opening, Untap, mismatched stop_phase/stop_step, and invalid "main" phase.
    for (phase, step) in [
        ("opening", "opening"),
        ("beginning", "untap"),
        ("combat", "upkeep"),
        ("combat", "main"),
    ] {
        let mut bad = active_yield_json("until_public_change");
        bad["stop_phase"] = json!(phase);
        bad["stop_step"] = json!(step);
        let err = parse_legacy_yield_policy(&raw_from_value(&bad), "p")
            .expect_err("invalid stop_phase/stop_step must fail");
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn rejects_unknown_duplicate_and_malformed_keys() {
    // Unknown key.
    let mut unknown = neutral_yield_json();
    unknown["extra_field"] = json!(true);
    let err = parse_legacy_yield_policy(&raw_from_value(&unknown), "p")
        .expect_err("unknown key must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Duplicate key.
    let dup = RawValue::from_string(r#"{"mode":"none","mode":"none"}"#.to_owned())
        .expect("valid raw JSON");
    let err = parse_legacy_yield_policy(&dup, "p").expect_err("duplicate key must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Uppercase / short signature hex.
    let mut bad_sig = active_yield_json("until_public_change");
    bad_sig["action_signature"] = json!("AAAA");
    let err = parse_legacy_yield_policy(&raw_from_value(&bad_sig), "p")
        .expect_err("bad signature must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Leading-zero integer (rejected by JSON / exact u64 parser) and null on non-nullable field.
    assert!(
        RawValue::from_string(r#"{"mode":"none","created_revision":01}"#.to_owned()).is_err(),
        "leading zero integer must fail raw JSON syntax"
    );
    let quoted_num = RawValue::from_string(r#"{"mode":"none","created_revision":"01"}"#.to_owned())
        .expect("valid raw JSON");
    assert_eq!(
        parse_legacy_yield_policy(&quoted_num, "p")
            .expect_err("string created_revision must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    let mut null_mode = neutral_yield_json();
    null_mode["mode"] = Value::Null;
    assert_eq!(
        parse_legacy_yield_policy(&raw_from_value(&null_mode), "p")
            .expect_err("null mode must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn explicit_unsupported_for_active_live_apply_and_signature_mismatch() {
    let raw = raw_from_value(&active_yield_json("until_public_change"));
    let parsed = parse_legacy_yield_policy(&raw, "players.p2.yield_policy").expect("parse active");
    let err = apply_yield_policy("p2", &parsed)
        .expect_err("active yield live apply must return Unsupported on base");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
    assert!(err.to_string().contains("signature representation mismatch"));
}

#[test]
fn validate_restored_consent_authority_and_scope_guards() {
    let action_sig = decode_signature_hex(ACTION_SIG).expect("valid action sig");
    let stack_sig = decode_signature_hex(STACK_SIG).expect("valid stack sig");
    let raw = raw_from_value(&active_yield_json("until_public_change"));
    let parsed = parse_legacy_yield_policy(&raw, "players.p2.yield_policy").expect("parse active");
    let installed_at = WindowTime {
        revision: 10,
        event_sequence: 25,
        opportunity_sequence: 12,
        turn: TurnClock {
            turn_sequence: 2,
            step_occurrence: 0,
            step: Step::PrecombatMain,
        },
        priority_epoch: 7,
    };

    // Valid grant + unchanged window succeeds.
    let window = base_window(&action_sig, &stack_sig);
    let consent = validate_restored_consent("p2", &parsed, base_grant(), installed_at, &window)
        .expect("valid restored consent");
    assert_eq!(consent.invalidation(&window, false), None);

    // Foreign actor fails with InvalidData (wrong_scope).
    let mut wrong_scope_grant = base_grant();
    wrong_scope_grant.scope.actor = "p3";
    let err = validate_restored_consent("p2", &parsed, wrong_scope_grant, installed_at, &window)
        .expect_err("foreign actor must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert!(err.to_string().contains("wrong_scope"));

    // Forward board epoch still validates and cleanly invalidates instead of failing restore.
    let mut advanced = base_window(&action_sig, &stack_sig);
    advanced.epochs.stack += 1;
    let consent = validate_restored_consent("p2", &parsed, base_grant(), installed_at, &advanced)
        .expect("forward epoch validates cleanly");
    assert_eq!(
        consent.invalidation(&advanced, false),
        Some(YieldInvalidation::Stack)
    );
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields_and_cold_reopens() {
    let target_json = active_yield_json("until_public_change");
    let target = parse_legacy_yield_policy(&raw_from_value(&target_json), "players.p2.yield_policy")
        .expect("parse target");

    // Start from a draft whose p2.yield_policy has dropped/mutated fields.
    let mutated_state = json!({
        "game_id": GAME_ID,
        "revision": 10,
        "events": [],
        "capabilities": {},
        "players": {
            "p1": {
                "seat": "p1",
                "life": 40,
                "yield_policy": neutral_yield_json()
            },
            "p2": {
                "seat": "p2",
                "life": 38,
                "yield_policy": {
                    "mode": "none",
                    "note": "clobbered"
                }
            }
        }
    });
    let verified = verified_from_value(&mutated_state);
    let mut draft = verified.draft();
    apply_to_draft("p2", &target, &mut draft).expect("restore dropped/mutated fields");

    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
    verify_round_trip("p2", &target, &reopened).expect("restored policy matches target");

    // Sibling seat p1 remained untouched.
    let p1 = read_player_yield_policy(&reopened, "p1").expect("p1 still readable");
    assert!(p1.is_neutral());
}

#[test]
fn apply_to_draft_rolls_back_on_error() {
    let state = state_with_policies(neutral_yield_json(), neutral_yield_json());
    let verified = verified_from_value(&state);
    let before = verified.draft().encode().expect("encode baseline").bytes;

    let mut bad_policy = parse_legacy_yield_policy(
        &raw_from_value(&active_yield_json("until_public_change")),
        "players.p2.yield_policy",
    )
    .expect("parse active");
    bad_policy.policy.stack_signature = None;

    let mut draft = verified.draft();
    let err = apply_to_draft("p2", &bad_policy, &mut draft)
        .expect_err("unbound active policy must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(draft.encode().expect("encode after error").bytes, before);

    let err = apply_to_draft("missing_seat", &parse_legacy_yield_policy(
        &raw_from_value(&neutral_yield_json()),
        "players.missing_seat.yield_policy",
    ).expect("parse neutral"), &mut draft)
    .expect_err("missing seat must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(draft.encode().expect("encode after missing seat").bytes, before);
}

#[test]
fn real_stock_neutral_yield_policy_shape_admits_without_carryover() {
    let stock_state = state_with_policies(neutral_yield_json(), neutral_yield_json());
    let verified = verified_from_value(&stock_state);
    let all = read_all_yield_policies(&verified, &["p1".to_owned(), "p2".to_owned()])
        .expect("stock neutral yield policies must parse");
    for (seat, parsed) in &all {
        assert!(parsed.is_neutral());
        assert_eq!(parsed.policy.mode, YieldMode::None);
        assert!(parsed.policy.expires_on_stack_change);
        assert!(parsed.policy.expires_on_hand_change);
        assert!(parsed.policy.expires_on_battlefield_change);
        apply_yield_policy(seat, parsed).expect("stock neutral yield policy applies cleanly");
    }
}

#[test]
fn rejects_opening_stop_phase_even_without_step_and_bad_expiry_turn() {
    let mut opening_phase = active_yield_json("until_public_change");
    opening_phase["stop_phase"] = json!("opening");
    opening_phase["stop_step"] = Value::Null;
    assert_eq!(
        parse_legacy_yield_policy(&raw_from_value(&opening_phase), "p")
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut bad_expiry = active_yield_json("until_public_change");
    bad_expiry["expires_turn_sequence"] = json!(2);
    let parsed_bad_expiry =
        parse_legacy_yield_policy(&raw_from_value(&bad_expiry), "players.p2.yield_policy")
            .expect("wire parses");
    assert_eq!(
        apply_yield_policy("p2", &parsed_bad_expiry)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn monotonic_step_occurrence_and_all_restored_invalidation_variants() {
    let action_sig = decode_signature_hex(ACTION_SIG).expect("valid action sig");
    let stack_sig = decode_signature_hex(STACK_SIG).expect("valid stack sig");
    let stack_sig_2 = decode_signature_hex(STACK_SIG_2).expect("valid stack sig 2");
    let raw = raw_from_value(&active_yield_json("until_public_change"));
    let parsed = parse_legacy_yield_policy(&raw, "players.p2.yield_policy").expect("parse active");

    let installed_at = WindowTime {
        revision: 10,
        event_sequence: 25,
        opportunity_sequence: 12,
        turn: TurnClock {
            turn_sequence: 2,
            step_occurrence: 3,
            step: Step::PrecombatMain,
        },
        priority_epoch: 7,
    };
    let mut grant = base_grant();
    grant.issued_at = WindowTime {
        revision: 9,
        event_sequence: 24,
        opportunity_sequence: 12,
        turn: installed_at.turn,
        priority_epoch: 7,
    };

    // Monotonic step_occurrence checks
    let mut same_turn_forward = installed_at;
    same_turn_forward.turn.step_occurrence = 4;
    same_turn_forward.turn.step = Step::BeginningCombat;
    validate_monotonic_step_occurrence(&installed_at, &same_turn_forward, "w")
        .expect("forward step_occurrence allowed");

    let mut same_turn_regressed = installed_at;
    same_turn_regressed.turn.step_occurrence = 2;
    assert_eq!(
        validate_monotonic_step_occurrence(&installed_at, &same_turn_regressed, "w")
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut same_occ_diff_step = installed_at;
    same_occ_diff_step.turn.step = Step::BeginningCombat;
    assert_eq!(
        validate_monotonic_step_occurrence(&installed_at, &same_occ_diff_step, "w")
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut next_turn_reset = installed_at;
    next_turn_reset.turn.turn_sequence = 3;
    next_turn_reset.turn.step_occurrence = 0;
    next_turn_reset.turn.step = Step::Upkeep;
    validate_monotonic_step_occurrence(&installed_at, &next_turn_reset, "w")
        .expect("next turn resets step_occurrence");

    let mut window = base_window(&action_sig, &stack_sig);
    window.time = installed_at;
    let consent = validate_restored_consent("p2", &parsed, grant, installed_at, &window)
        .expect("valid restored consent");

    // Step occurrence regression triggers Authority invalidation on restored consent
    let mut regressed_window = base_window(&action_sig, &stack_sig);
    regressed_window.time = same_turn_regressed;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &regressed_window, false),
        Some(YieldInvalidation::Authority)
    );

    // EitherCombatDamage triggers Phase on both FirstStrikeDamage and CombatDamage
    let mut fs_window = base_window(&action_sig, &stack_sig);
    fs_window.time = same_turn_forward;
    fs_window.time.turn.step = Step::FirstStrikeDamage;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &fs_window, false),
        Some(YieldInvalidation::Phase)
    );
    let mut cd_window = fs_window;
    cd_window.time.turn.step = Step::CombatDamage;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &cd_window, false),
        Some(YieldInvalidation::Phase)
    );

    // Upkeep exact stop round-trips and invalidates only at Upkeep
    let mut upkeep_json = active_yield_json("until_public_change");
    upkeep_json["stop_phase"] = json!("beginning");
    upkeep_json["stop_step"] = json!("upkeep");
    let upkeep_parsed = parse_legacy_yield_policy(&raw_from_value(&upkeep_json), "p")
        .expect("upkeep stop parses");
    assert_eq!(
        upkeep_parsed.policy.stop_step,
        Some(YieldStopStep::Exact(Step::Upkeep))
    );
    let upkeep_consent =
        validate_restored_consent("p2", &upkeep_parsed, grant, installed_at, &window)
            .expect("upkeep consent valid");
    let mut upkeep_win = base_window(&action_sig, &stack_sig);
    upkeep_win.time = next_turn_reset;
    assert_eq!(
        evaluate_restored_consent_invalidation(&upkeep_consent, &upkeep_win, false),
        Some(YieldInvalidation::Phase)
    );
    upkeep_win.time.turn.step = Step::Draw;
    upkeep_win.time.turn.step_occurrence = 1;
    assert_eq!(
        evaluate_restored_consent_invalidation(&upkeep_consent, &upkeep_win, false),
        None
    );

    // Stack / Draw / PublicChange on restored consent
    let mut stack_win = base_window(&action_sig, &stack_sig_2);
    stack_win.time = installed_at;
    stack_win.epochs.stack += 1;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &stack_win, false),
        Some(YieldInvalidation::Stack)
    );
    let mut draw_win = base_window(&action_sig, &stack_sig);
    draw_win.time = installed_at;
    draw_win.epochs.draw += 1;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &draw_win, false),
        Some(YieldInvalidation::Draw)
    );
    let mut public_win = base_window(&action_sig, &stack_sig);
    public_win.time = installed_at;
    public_win.epochs.public += 1;
    assert_eq!(
        evaluate_restored_consent_invalidation(&consent, &public_win, false),
        Some(YieldInvalidation::PublicChange)
    );

    // Extended lifetime terms: TurnExpired and HandChange
    let mut turn_expired_win = base_window(&action_sig, &stack_sig);
    turn_expired_win.time = installed_at;
    turn_expired_win.time.turn.turn_sequence = 9;
    assert_eq!(
        evaluate_extended_lifetime_invalidation(&parsed, &turn_expired_win, false, false),
        Some(YieldInvalidation::TurnExpired)
    );
    // Active policy with expires_on_hand_change: false ignores hand_changed
    assert_eq!(
        evaluate_extended_lifetime_invalidation(&parsed, &window, true, false),
        None
    );
    let mut hand_json = active_yield_json("until_public_change");
    hand_json["expires_on_hand_change"] = json!(true);
    let hand_parsed =
        parse_legacy_yield_policy(&raw_from_value(&hand_json), "p").expect("hand policy parses");
    assert_eq!(
        evaluate_extended_lifetime_invalidation(&hand_parsed, &window, true, false),
        Some(YieldInvalidation::HandChange)
    );

    // Round-trip of first_strike_damage stop_step alias
    let mut fs_stop_json = active_yield_json("until_public_change");
    fs_stop_json["stop_phase"] = json!("combat");
    fs_stop_json["stop_step"] = json!("first_strike_damage");
    let fs_parsed = parse_legacy_yield_policy(&raw_from_value(&fs_stop_json), "p")
        .expect("first_strike_damage stop parses");
    assert_eq!(
        fs_parsed.policy.stop_step,
        Some(YieldStopStep::Exact(Step::FirstStrikeDamage))
    );
    assert_eq!(fs_parsed.to_json_value(), fs_stop_json);
}

#[test]
fn apply_to_draft_rejects_mismatched_created_phase_step() {
    let state = json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "players": {
            "p1": { "yield_policy": neutral_yield_json() },
            "p2": { "yield_policy": neutral_yield_json() }
        }
    });
    let verified = verified_from_value(&state);
    let mut parsed = read_player_yield_policy(&verified, "p1").expect("neutral policy reads");
    parsed.policy.created_phase = Some(Phase::Beginning);
    parsed.policy.created_step = Some(Step::PrecombatMain);
    let mut draft = verified.draft();
    assert_eq!(
        apply_to_draft("p1", &parsed, &mut draft)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}
