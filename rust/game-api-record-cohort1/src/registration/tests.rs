use std::collections::BTreeMap;
use std::io::{self, ErrorKind};

use _np_rules_native::game::state::GameFormat;
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::read::{
    CommanderPairingKind, IdentitySnapshot, REGISTERED_IDENTITY_VERSION_SPEC, RawFormatProfile,
    ResolvedFormatProfile, VerifiedRegistration, is_canonical_uuid, read_registration,
    requires_commander_registration,
};
use super::write::{
    RegistrationProjection, RegistrationVisibilityFacts, apply_to_draft,
    commander_oracle_id_visible, from_verified, registration_metadata_visible,
    verify_immutable_registration_against_state, verify_round_trip,
};

const GAME_ID: &str = "game-reg-test-001";
const OID_ELMAR: &str = "11111111-1111-4111-8111-111111111101";
const OID_HARGILDE: &str = "11111111-1111-4111-8111-111111111102";
const OID_THRASIOS: &str = "11111111-1111-4111-8111-111111111103";
const OID_TYMNA: &str = "11111111-1111-4111-8111-111111111104";
const OID_WILSON: &str = "11111111-1111-4111-8111-111111111105";
const OID_ISLAND: &str = "22222222-2222-4222-8222-222222222201";
const OID_FOREST: &str = "22222222-2222-4222-8222-222222222202";
const OID_GREYMOND: &str = "33333333-3333-4333-8333-333333333301";
const SCRYFALL_PIN_1: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1";
const SCRYFALL_PIN_2: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2";

fn read_reg(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<VerifiedRegistration> {
    read_registration(verified, manifest_format)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn valid_printing_json(scryfall_id: &str) -> Value {
    json!({
        "scryfall_id": scryfall_id,
        "set_code": "slx",
        "collector_number": "1",
        "language": "en",
        "finish": "nonfoil",
        "provider_id": "scryfall:1",
        "faces": ["Greymond, Avacyn's Stalwart"],
        "marks": {
            "rarity": "M",
            "promotion": "universes_within",
            "version": "1",
            "credit": "Illus. Artist Name",
            "legal": "TM & © Wizards of the Coast"
        }
    })
}

fn base_card(
    object_id: &str,
    owner: &str,
    oracle_id: &str,
    printed_name: &str,
    is_commander: bool,
    initial_identity: Option<Value>,
    printing: Option<Value>,
) -> Value {
    let mut card = json!({
        "object_id": object_id,
        "owner": owner,
        "controller": owner,
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "is_commander": is_commander,
        "is_token": false,
        "zone": if is_commander { "command" } else { "library" }
    });
    let obj = card.as_object_mut().expect("card object");
    if is_commander {
        obj.insert(
            "commander_designation_id".to_owned(),
            json!(format!("cmd:{owner}:{object_id}")),
        );
    }
    if let Some(id) = initial_identity {
        obj.insert("initial_identity".to_owned(), id);
    }
    if let Some(print) = printing {
        obj.insert("printing".to_owned(), print);
    }
    card
}

fn base_duel_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "turn_order": ["p1", "p2"],
        "events": [],
        "capabilities": {},
        "registered_identity_version": 1,
        "config": {
            "format_name": "commander",
            "review_profile": "commander_review",
            "profile": "commander_duel",
            "max_players": 2
        },
        "deck_names": {
            "p1": "Elmar Humans",
            "p2": "Greymond Soldiers"
        },
        "commander_oracle_ids": {
            "p1": [OID_ELMAR],
            "p2": [OID_GREYMOND]
        },
        "players": {
            "p1": {
                "seat": "p1",
                "name": "Alice"
            },
            "p2": {
                "seat": "p2",
                "name": "Bob"
            }
        },
        "cards": {
            "c1": base_card(
                "c1",
                "p1",
                OID_ELMAR,
                "Elmar, Ulvenwald Informant",
                true,
                Some(json!({"oracle_id": OID_ELMAR, "printed": ["G", "R"]})),
                Some(valid_printing_json(SCRYFALL_PIN_1))
            ),
            "c2": base_card(
                "c2",
                "p1",
                OID_FOREST,
                "Forest",
                false,
                None,
                None
            ),
            "c3": base_card(
                "c3",
                "p2",
                OID_GREYMOND,
                "Greymond, Avacyn's Stalwart",
                true,
                Some(json!({"oracle_id": OID_GREYMOND, "printed": ["W"]})),
                Some(valid_printing_json(SCRYFALL_PIN_2))
            ),
            "c4": base_card(
                "c4",
                "p2",
                OID_ISLAND,
                "Island",
                false,
                None,
                None
            )
        }
    })
}

fn base_four_seat_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 3,
        "turn_order": ["p1", "p2", "p3", "p4"],
        "events": [],
        "capabilities": {},
        "registered_identity_version": 1,
        "config": {
            "format_name": "commander",
            "review_profile": "commander_review",
            "profile": "commander_multiplayer",
            "max_players": 6
        },
        "deck_names": {
            "p1": "Thrasios Tymna",
            "p2": "Elmar Solo",
            "p3": "Hargilde Solo",
            "p4": "Greymond Mono-White"
        },
        "commander_oracle_ids": {
            "p1": [OID_THRASIOS, OID_TYMNA],
            "p2": [OID_ELMAR],
            "p3": [OID_HARGILDE],
            "p4": [OID_GREYMOND]
        },
        "players": {
            "p1": {
                "seat": "p1",
                "name": "Seat 1",
                "commander_pairing": "partner"
            },
            "p2": { "seat": "p2", "name": "Seat 2" },
            "p3": { "seat": "p3", "name": "Seat 3" },
            "p4": { "seat": "p4", "name": "Seat 4" }
        },
        "cards": {
            "c1": base_card(
                "c1",
                "p1",
                OID_THRASIOS,
                "Thrasios, Triton Hero",
                true,
                Some(json!({"oracle_id": OID_THRASIOS, "printed": ["G", "U"]})),
                Some(valid_printing_json(SCRYFALL_PIN_1))
            ),
            "c2": base_card(
                "c2",
                "p1",
                OID_TYMNA,
                "Tymna the Weaver",
                true,
                Some(json!({"oracle_id": OID_TYMNA, "printed": ["B", "W"]})),
                None
            ),
            "c3": base_card(
                "c3",
                "p2",
                OID_ELMAR,
                "Elmar, Ulvenwald Informant",
                true,
                Some(json!({"oracle_id": OID_ELMAR, "printed": ["G", "R"]})),
                None
            ),
            "c4": base_card(
                "c4",
                "p3",
                OID_HARGILDE,
                "Hargilde, Kindly Runechanter",
                true,
                Some(json!({"oracle_id": OID_HARGILDE, "printed": ["U", "W"]})),
                None
            ),
            "c5": base_card(
                "c5",
                "p4",
                OID_GREYMOND,
                "Greymond, Avacyn's Stalwart",
                true,
                Some(json!({"oracle_id": OID_GREYMOND, "printed": ["W"]})),
                Some(valid_printing_json(SCRYFALL_PIN_2))
            )
        }
    })
}

fn round_trip_and_verify(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> (VerifiedCheckpoint, RegistrationProjection) {
    let reg = read_reg(verified, manifest_format).expect("valid registration");
    let projection = from_verified(reg);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply registration projection");
    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen checkpoint");
    verify_round_trip(&projection, &reopened, manifest_format).expect("verify round-trip");
    (reopened, projection)
}

#[test]
fn reg_live_01_duel_v1_round_trip_preserves_all_11_fields() {
    let state = base_duel_state();
    let manifest = manifest_format_map(json!({ "registered_identity_version": 1 }));
    let verified = verified_from_value(&state);

    let (reopened, _projection) = round_trip_and_verify(&verified, Some(&manifest));

    // Pinned printing survives; unpinned card stays omitted.
    let cards: Value = serde_json::from_str(reopened.state_member("cards").unwrap().get()).unwrap();
    assert!(cards["c1"].get("printing").is_some());
    assert_eq!(cards["c1"]["printing"]["marks"]["rarity"], "M");
    assert!(cards["c2"].get("printing").is_none());
    assert!(cards["c3"].get("printing").is_some());
    assert!(cards["c4"].get("printing").is_none());

    // Absent commander_pairing stays omitted.
    let players: Value =
        serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    assert!(players["p1"].get("commander_pairing").is_none());
    assert!(players["p2"].get("commander_pairing").is_none());

    // Frozen v1 marker and initial_identity preserved verbatim.
    assert_eq!(
        reopened
            .state_member("registered_identity_version")
            .unwrap()
            .get(),
        "1"
    );
    assert_eq!(
        cards["c1"]["initial_identity"],
        json!({"oracle_id": OID_ELMAR, "printed": ["G", "R"]})
    );
    assert_eq!(cards["c1"]["printed_name"], "Elmar, Ulvenwald Informant");
    assert!(is_canonical_uuid(OID_ELMAR));
    assert!(!is_canonical_uuid("not-a-uuid"));
    let _ = REGISTERED_IDENTITY_VERSION_SPEC;
    let _ = (RawFormatProfile::CommanderDuel, ResolvedFormatProfile::CommanderDuel);
}

#[test]
fn reg_live_02_four_seat_multiplayer_max_players_6_round_trip() {
    let state = base_four_seat_state();
    let manifest = manifest_format_map(json!({ "registered_identity_version": 1 }));
    let verified = verified_from_value(&state);

    let (reopened, _projection) = round_trip_and_verify(&verified, Some(&manifest));

    let config: Value =
        serde_json::from_str(reopened.state_member("config").unwrap().get()).unwrap();
    assert_eq!(config["format_name"], "commander");
    assert_eq!(config["review_profile"], "commander_review");
    assert_eq!(config["profile"], "commander_multiplayer");
    assert_eq!(config["max_players"], 6);

    let deck_names: Value =
        serde_json::from_str(reopened.state_member("deck_names").unwrap().get()).unwrap();
    assert_eq!(deck_names["p1"], "Thrasios Tymna");
    assert_eq!(deck_names["p4"], "Greymond Mono-White");

    let players: Value =
        serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    assert_eq!(players["p1"]["commander_pairing"], "partner");
    assert!(players["p2"].get("commander_pairing").is_none());
}

#[test]
fn reg_hist_registered_identity_version_boundaries_and_manifest_parity() {
    // Absent marker without initial_identity is accepted as historical None and stays absent.
    let mut absent_state = base_duel_state();
    absent_state.as_object_mut().unwrap().remove("registered_identity_version");
    absent_state["cards"]["c1"].as_object_mut().unwrap().remove("initial_identity");
    absent_state["cards"]["c3"].as_object_mut().unwrap().remove("initial_identity");
    let absent_manifest = manifest_format_map(json!({}));
    let (reopened_absent, _) =
        round_trip_and_verify(&verified_from_value(&absent_state), Some(&absent_manifest));
    assert!(reopened_absent.state_member("registered_identity_version").is_none());

    // Explicit null marker is accepted as historical None and preserved as null.
    let mut null_state = absent_state.clone();
    null_state["registered_identity_version"] = Value::Null;
    let (reopened_null, _) =
        round_trip_and_verify(&verified_from_value(&null_state), Some(&absent_manifest));
    assert_eq!(
        reopened_null
            .state_member("registered_identity_version")
            .unwrap()
            .get(),
        "null"
    );

    // Rejected values: true, false, 0, 2, "1".
    for bad in [json!(true), json!(false), json!(0), json!(2), json!("1")] {
        let mut s = base_duel_state();
        s["registered_identity_version"] = bad;
        let err = read_reg(&verified_from_value(&s), None).expect_err("must reject bad version");
        assert!(matches!(
            err.kind(),
            ErrorKind::InvalidData | ErrorKind::Unsupported
        ));
    }

    // Manifest format parity mismatch must fail closed.
    let v1_verified = verified_from_value(&base_duel_state());
    let mismatch_manifest = manifest_format_map(json!({}));
    let err = read_reg(&v1_verified, Some(&mismatch_manifest))
        .expect_err("manifest missing version 1 must fail parity");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Frozen v1 missing commander initial_identity must fail closed.
    let mut missing_cmd_id = base_duel_state();
    missing_cmd_id["cards"]["c1"].as_object_mut().unwrap().remove("initial_identity");
    let err = read_reg(&verified_from_value(&missing_cmd_id), None)
        .expect_err("frozen v1 missing commander initial_identity must reject");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn reg_commander_pairing_all_8_variants_and_rejections() {
    let all_pairings = [
        "partner",
        "partner with",
        "choose a background",
        "doctor's companion",
        "partner\u{2014}character select",
        "partner\u{2014}father & son",
        "partner\u{2014}friends forever",
        "partner\u{2014}survivors",
    ];
    for wire in all_pairings {
        let mut state = base_four_seat_state();
        state["players"]["p1"]["commander_pairing"] = json!(wire);
        let (reopened, _) = round_trip_and_verify(&verified_from_value(&state), None);
        let players: Value =
            serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
        assert_eq!(players["p1"]["commander_pairing"], json!(wire));
    }

    // Touch enum symbol to keep import verified against read.rs.
    let _ = CommanderPairingKind::Partner;

    // Explicit null rejected.
    let mut null_pairing = base_four_seat_state();
    null_pairing["players"]["p1"]["commander_pairing"] = Value::Null;
    assert_eq!(
        read_reg(&verified_from_value(&null_pairing), None)
            .expect_err("null commander_pairing must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Invalid enum string rejected.
    let mut bad_pairing = base_four_seat_state();
    bad_pairing["players"]["p1"]["commander_pairing"] = json!("partner-survivors");
    assert_eq!(
        read_reg(&verified_from_value(&bad_pairing), None)
            .expect_err("ASCII hyphen instead of em-dash must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // 1 commander with pairing rejected.
    let mut one_cmd_pairing = base_duel_state();
    one_cmd_pairing["players"]["p1"]["commander_pairing"] = json!("partner");
    assert_eq!(
        read_reg(&verified_from_value(&one_cmd_pairing), None)
            .expect_err("single commander with pairing must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // 0 commanders with pairing rejected.
    let mut zero_cmd_pairing = base_duel_state();
    zero_cmd_pairing["commander_oracle_ids"]["p1"] = json!([]);
    zero_cmd_pairing["cards"].as_object_mut().unwrap().remove("c1");
    zero_cmd_pairing["players"]["p1"]["commander_pairing"] = json!("partner");
    assert_eq!(
        read_reg(&verified_from_value(&zero_cmd_pairing), None)
            .expect_err("zero commanders with pairing must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // 3 commanders [Thrasios, Tymna, Wilson] rejected.
    let mut three_cmds = base_four_seat_state();
    three_cmds["commander_oracle_ids"]["p1"] = json!([OID_THRASIOS, OID_TYMNA, OID_WILSON]);
    three_cmds["cards"]["c_wilson"] = base_card(
        "c_wilson",
        "p1",
        OID_WILSON,
        "Wilson, Refined Grizzly",
        true,
        Some(json!({"oracle_id": OID_WILSON, "printed": ["G"]})),
        None,
    );
    assert_eq!(
        read_reg(&verified_from_value(&three_cmds), None)
            .expect_err("three commanders must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_initial_identity_strict_validation_and_partial_snapshot_rejection() {
    // Reject forged `chosen` key.
    let mut forged_chosen = base_duel_state();
    forged_chosen["cards"]["c1"]["initial_identity"] =
        json!({"oracle_id": OID_ELMAR, "printed": ["R", "G"], "chosen": ["U"]});
    assert_eq!(
        read_reg(&verified_from_value(&forged_chosen), None)
            .expect_err("forged chosen must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Reject unsorted printed colors ["G", "B"].
    let mut unsorted = base_duel_state();
    unsorted["cards"]["c1"]["initial_identity"] =
        json!({"oracle_id": OID_ELMAR, "printed": ["G", "B"]});
    assert_eq!(
        read_reg(&verified_from_value(&unsorted), None)
            .expect_err("unsorted colors must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Reject duplicate colors ["W", "W"].
    let mut dup_colors = base_duel_state();
    dup_colors["cards"]["c3"]["initial_identity"] =
        json!({"oracle_id": OID_GREYMOND, "printed": ["W", "W"]});
    assert_eq!(
        read_reg(&verified_from_value(&dup_colors), None)
            .expect_err("duplicate colors must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Reject mismatched oracle_id.
    let mut wrong_oid = base_duel_state();
    wrong_oid["cards"]["c1"]["initial_identity"] =
        json!({"oracle_id": OID_FOREST, "printed": ["R", "G"]});
    assert_eq!(
        read_reg(&verified_from_value(&wrong_oid), None)
            .expect_err("mismatched oracle_id must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Reject explicit null.
    let mut null_id = base_duel_state();
    null_id["cards"]["c1"]["initial_identity"] = Value::Null;
    assert_eq!(
        read_reg(&verified_from_value(&null_id), None)
            .expect_err("null initial_identity must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Partial snapshot: historical None version, non-commander has initial_identity,
    // commander lacks initial_identity -> must reject as frozen registration mismatch.
    let mut partial = base_duel_state();
    partial.as_object_mut().unwrap().remove("registered_identity_version");
    partial["cards"]["c1"].as_object_mut().unwrap().remove("initial_identity");
    partial["cards"]["c3"].as_object_mut().unwrap().remove("initial_identity");
    partial["cards"]["c2"]["initial_identity"] =
        json!({"oracle_id": OID_FOREST, "printed": ["G"]});
    assert_eq!(
        read_reg(&verified_from_value(&partial), None)
            .expect_err("partial initial_identity snapshot must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    let _ = IdentitySnapshot {
        oracle_id: OID_ELMAR.to_owned(),
        printed: vec!['R', 'G'],
    };
}

#[test]
fn reg_printing_rejects_null_empty_malformed_oversized_marks_and_unknown_fields() {
    let oversized = "x".repeat(257);
    let bad_printings = [
        Value::Null,
        json!({}),
        json!({ "scryfall_id": "not-a-uuid" }),
        json!({ "set_code": oversized }),
        json!({ "marks": { "rarity": "" } }),
        json!({ "marks": { "credit": "a\nb" } }),
        json!({ "marks": { "legal": "x".repeat(257) } }),
        json!({ "set_code": "slx", "unknown_field": true }),
    ];

    for bad in bad_printings {
        let mut state = base_duel_state();
        state["cards"]["c1"]["printing"] = bad;
        assert_eq!(
            read_reg(&verified_from_value(&state), None)
                .expect_err("invalid printing must fail closed")
                .kind(),
            ErrorKind::InvalidData
        );
    }
}

#[test]
fn reg_config_deck_names_duplicate_key_and_rollback_invariants() {
    // Wrong format_name -> Unsupported.
    let mut bad_format = base_duel_state();
    bad_format["config"]["format_name"] = json!("standard");
    assert_eq!(
        read_reg(&verified_from_value(&bad_format), None)
            .expect_err("unsupported format_name")
            .kind(),
        ErrorKind::Unsupported
    );

    // Wrong review_profile -> Unsupported.
    let mut bad_review = base_duel_state();
    bad_review["config"]["review_profile"] = json!("legacy_unreviewed");
    assert_eq!(
        read_reg(&verified_from_value(&bad_review), None)
            .expect_err("unsupported review_profile")
            .kind(),
        ErrorKind::Unsupported
    );

    // Mismatched duel/multiplayer profile -> InvalidData.
    let mut duel_as_mp = base_duel_state();
    duel_as_mp["config"]["profile"] = json!("commander_multiplayer");
    assert_eq!(
        read_reg(&verified_from_value(&duel_as_mp), None)
            .expect_err("2-seat multiplayer profile must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // max_players < seats -> InvalidData.
    let mut too_few_max = base_four_seat_state();
    too_few_max["config"]["max_players"] = json!(3);
    assert_eq!(
        read_reg(&verified_from_value(&too_few_max), None)
            .expect_err("max_players < seats must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // max_players > 6 -> Unsupported.
    let mut too_many_max = base_four_seat_state();
    too_many_max["config"]["max_players"] = json!(7);
    assert_eq!(
        read_reg(&verified_from_value(&too_many_max), None)
            .expect_err("max_players > 6 must be Unsupported")
            .kind(),
        ErrorKind::Unsupported
    );

    // deck_names seat mismatch -> InvalidData.
    let mut bad_decks = base_duel_state();
    bad_decks["deck_names"].as_object_mut().unwrap().remove("p2");
    assert_eq!(
        read_reg(&verified_from_value(&bad_decks), None)
            .expect_err("missing deck_names seat must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Duplicate JSON key in deck_names -> InvalidData (and state_hash unchanged).
    let raw_dup = format!(
        "{{\"game_id\":\"{GAME_ID}\",\"revision\":1,\"events\":[],\"capabilities\":{{}},\
\"registered_identity_version\":1,\
\"config\":{{\"format_name\":\"commander\",\"review_profile\":\"commander_review\",\"profile\":\"commander_duel\",\"max_players\":2}},\
\"deck_names\":{{\"p1\":\"A\",\"p1\":\"B\",\"p2\":\"C\"}},\
\"commander_oracle_ids\":{{\"p1\":[\"{OID_ELMAR}\"],\"p2\":[\"{OID_GREYMOND}\"]}},\
\"players\":{{\"p1\":{{\"seat\":\"p1\",\"name\":\"Alice\"}},\"p2\":{{\"seat\":\"p2\",\"name\":\"Bob\"}}}},\
\"cards\":{{\"c1\":{{\"object_id\":\"c1\",\"owner\":\"p1\",\"controller\":\"p1\",\"oracle_id\":\"{OID_ELMAR}\",\"printed_name\":\"Elmar, Ulvenwald Informant\",\"is_commander\":true,\"commander_designation_id\":\"cmd:p1:c1\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_ELMAR}\",\"printed\":[\"R\",\"G\"]}}}},\
\"c2\":{{\"object_id\":\"c2\",\"owner\":\"p2\",\"controller\":\"p2\",\"oracle_id\":\"{OID_GREYMOND}\",\"printed_name\":\"Greymond, Avacyn's Stalwart\",\"is_commander\":true,\"commander_designation_id\":\"cmd:p2:c2\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_GREYMOND}\",\"printed\":[\"W\"]}}}}}}}}"
    );
    let dup_verified = test_verified_from_json(&raw_dup);
    let before_hash = dup_verified.state_hash().to_owned();
    assert_eq!(
        read_reg(&dup_verified, None)
            .expect_err("duplicate JSON key must reject")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(dup_verified.state_hash(), before_hash);
}

#[test]
fn reg_apply_to_draft_restores_dropped_and_mutated_fields_and_populates_config_out() {
    let state = base_duel_state();
    let manifest = manifest_format_map(json!({ "registered_identity_version": 1 }));
    let verified = verified_from_value(&state);
    let projection = from_verified(read_reg(&verified, Some(&manifest)).expect("valid registration"));

    // Case 1: drop marker and deck_names, mutate commander_oracle_ids, poison config_out.
    let mut draft = verified.draft();
    draft
        .remove("registered_identity_version")
        .expect("drop registered_identity_version");
    draft.remove("deck_names").expect("drop deck_names");
    draft
        .set(
            "commander_oracle_ids",
            &json!({ "p1": [OID_FOREST], "p2": [OID_ISLAND] }),
        )
        .expect("mutate commander_oracle_ids");

    let mut config_out = BTreeMap::new();
    config_out.insert("format_name".to_owned(), json!("standard"));
    config_out.insert("max_players".to_owned(), json!(99));

    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply_to_draft restores dropped and mutated fields");

    assert_eq!(config_out.get("format_name"), Some(&json!("commander")));
    assert_eq!(
        config_out.get("review_profile"),
        Some(&json!("commander_review"))
    );
    assert_eq!(config_out.get("profile"), Some(&json!("commander_duel")));
    assert_eq!(config_out.get("max_players"), Some(&json!(2)));

    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen restored draft");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("verify_round_trip succeeds after restore");

    // Case 2: replace marker and deck_names with bogus values and verify overwrite.
    let mut draft_replaced = verified.draft();
    draft_replaced
        .set("registered_identity_version", &99u64)
        .expect("replace registered_identity_version");
    draft_replaced
        .set("deck_names", &json!({ "p1": "Tampered", "p2": "Other" }))
        .expect("replace deck_names");
    let mut config_out_2 = BTreeMap::new();
    apply_to_draft(&projection, &mut draft_replaced, &mut config_out_2)
        .expect("apply_to_draft overwrites mutated draft fields");
    assert_eq!(config_out_2.len(), 4);
    let encoded_2 = draft_replaced.encode().expect("encode overwritten draft");
    let reopened_2 = test_reopen_encoded(&encoded_2, GAME_ID).expect("cold reopen overwritten");
    verify_round_trip(&projection, &reopened_2, Some(&manifest))
        .expect("verify_round_trip succeeds after overwrite");
}

#[test]
fn reg_verify_immutable_registration_refuses_disagreement() {
    let state = base_duel_state();
    let manifest = manifest_format_map(json!({ "registered_identity_version": 1 }));
    let verified = verified_from_value(&state);
    let projection = from_verified(read_reg(&verified, Some(&manifest)).expect("valid registration"));

    // Exact match passes.
    verify_immutable_registration_against_state(&projection, &verified, Some(&manifest), None)
        .expect("matching checkpoint passes immutable check");

    // Mutated initial_identity.printed (still structurally valid) must be refused.
    let mut bad_identity = base_duel_state();
    bad_identity["cards"]["c1"]["initial_identity"] =
        json!({"oracle_id": OID_ELMAR, "printed": ["B", "G"]});
    assert_eq!(
        verify_immutable_registration_against_state(
            &projection,
            &verified_from_value(&bad_identity),
            Some(&manifest),
            None,
        )
        .expect_err("mismatched initial_identity must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Mutated printing metadata must be refused.
    let mut bad_printing = base_duel_state();
    bad_printing["cards"]["c1"]["printing"]["set_code"] = json!("ltr");
    assert_eq!(
        verify_immutable_registration_against_state(
            &projection,
            &verified_from_value(&bad_printing),
            Some(&manifest),
            None,
        )
        .expect_err("mismatched printing must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Dropped printing metadata must be refused.
    let mut dropped_printing = base_duel_state();
    dropped_printing["cards"]["c1"]
        .as_object_mut()
        .unwrap()
        .remove("printing");
    assert_eq!(
        verify_immutable_registration_against_state(
            &projection,
            &verified_from_value(&dropped_printing),
            Some(&manifest),
            None,
        )
        .expect_err("dropped printing must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Mismatched commander_oracle_ids (with matching physical card) must be refused.
    let mut bad_cmd = base_duel_state();
    bad_cmd["commander_oracle_ids"]["p1"] = json!([OID_HARGILDE]);
    bad_cmd["cards"]["c1"]["oracle_id"] = json!(OID_HARGILDE);
    bad_cmd["cards"]["c1"]["initial_identity"] =
        json!({"oracle_id": OID_HARGILDE, "printed": ["U", "W"]});
    assert_eq!(
        verify_immutable_registration_against_state(
            &projection,
            &verified_from_value(&bad_cmd),
            Some(&manifest),
            None,
        )
        .expect_err("mismatched commander_oracle_ids must reject")
        .kind(),
        ErrorKind::InvalidData
    );

    // Mismatched deck_names must be refused.
    let mut bad_deck = base_duel_state();
    bad_deck["deck_names"]["p1"] = json!("Different Deck");
    assert_eq!(
        verify_immutable_registration_against_state(
            &projection,
            &verified_from_value(&bad_deck),
            Some(&manifest),
            None,
        )
        .expect_err("mismatched deck_names must reject")
        .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_reversed_cards_key_order_passes() {
    let raw_reversed = format!(
        "{{\"game_id\":\"{GAME_ID}\",\"revision\":3,\"turn_order\":[\"p1\",\"p2\",\"p3\",\"p4\"],\"events\":[],\"capabilities\":{{}},\
\"registered_identity_version\":1,\
\"config\":{{\"format_name\":\"commander\",\"review_profile\":\"commander_review\",\"profile\":\"commander_multiplayer\",\"max_players\":6}},\
\"deck_names\":{{\"p1\":\"Thrasios Tymna\",\"p2\":\"Elmar Solo\",\"p3\":\"Hargilde Solo\",\"p4\":\"Greymond Mono-White\"}},\
\"commander_oracle_ids\":{{\"p1\":[\"{OID_THRASIOS}\",\"{OID_TYMNA}\"],\"p2\":[\"{OID_ELMAR}\"],\"p3\":[\"{OID_HARGILDE}\"],\"p4\":[\"{OID_GREYMOND}\"]}},\
\"players\":{{\"p1\":{{\"seat\":\"p1\",\"name\":\"Seat 1\",\"commander_pairing\":\"partner\"}},\"p2\":{{\"seat\":\"p2\",\"name\":\"Seat 2\"}},\"p3\":{{\"seat\":\"p3\",\"name\":\"Seat 3\"}},\"p4\":{{\"seat\":\"p4\",\"name\":\"Seat 4\"}}}},\
\"cards\":{{\
\"c5\":{{\"object_id\":\"c5\",\"owner\":\"p4\",\"controller\":\"p4\",\"oracle_id\":\"{OID_GREYMOND}\",\"printed_name\":\"Greymond, Avacyn's Stalwart\",\"is_commander\":true,\"commander_designation_id\":\"commander:p4:1\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_GREYMOND}\",\"printed\":[\"W\"]}}}},\
\"c4\":{{\"object_id\":\"c4\",\"owner\":\"p3\",\"controller\":\"p3\",\"oracle_id\":\"{OID_HARGILDE}\",\"printed_name\":\"Hargilde, Kindly Runechanter\",\"is_commander\":true,\"commander_designation_id\":\"commander:p3:1\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_HARGILDE}\",\"printed\":[\"U\",\"W\"]}}}},\
\"c3\":{{\"object_id\":\"c3\",\"owner\":\"p2\",\"controller\":\"p2\",\"oracle_id\":\"{OID_ELMAR}\",\"printed_name\":\"Elmar, Ulvenwald Informant\",\"is_commander\":true,\"commander_designation_id\":\"commander:p2:1\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_ELMAR}\",\"printed\":[\"G\",\"R\"]}}}},\
\"c2\":{{\"object_id\":\"c2\",\"owner\":\"p1\",\"controller\":\"p1\",\"oracle_id\":\"{OID_TYMNA}\",\"printed_name\":\"Tymna the Weaver\",\"is_commander\":true,\"commander_designation_id\":\"commander:p1:2\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_TYMNA}\",\"printed\":[\"B\",\"W\"]}}}},\
\"c1\":{{\"object_id\":\"c1\",\"owner\":\"p1\",\"controller\":\"p1\",\"oracle_id\":\"{OID_THRASIOS}\",\"printed_name\":\"Thrasios, Triton Hero\",\"is_commander\":true,\"commander_designation_id\":\"commander:p1:1\",\"is_token\":false,\"zone\":\"command\",\"initial_identity\":{{\"oracle_id\":\"{OID_THRASIOS}\",\"printed\":[\"G\",\"U\"]}}}}\
}}}}"
    );
    let verified = test_verified_from_json(&raw_reversed);
    let manifest = manifest_format_map(json!({ "registered_identity_version": 1 }));
    let (_, projection) = round_trip_and_verify(&verified, Some(&manifest));
    assert_eq!(projection.cards["c1"].owner, "p1");
    assert_eq!(
        projection.cards["c1"].commander_designation_id.as_deref(),
        Some("commander:p1:1")
    );
    assert_eq!(
        projection.cards["c2"].commander_designation_id.as_deref(),
        Some("commander:p1:2")
    );
    assert_eq!(projection.cards["c1"].zone, "command");
    assert!(!projection.cards["c1"].face_down);
}

#[test]
fn reg_swapped_commanders_and_mismatched_designation_seat_rejected() {
    // Swapped commander_oracle_ids declarations across p1 and p2.
    let mut swapped = base_duel_state();
    swapped["commander_oracle_ids"]["p1"] = json!([OID_GREYMOND]);
    swapped["commander_oracle_ids"]["p2"] = json!([OID_ELMAR]);
    assert_eq!(
        read_reg(&verified_from_value(&swapped), None)
            .expect_err("swapped commander declarations across seats must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // commander_designation_id referencing another seat (cmd:p2:c1 on p1-owned card).
    let mut wrong_seat_cmd = base_duel_state();
    wrong_seat_cmd["cards"]["c1"]["commander_designation_id"] = json!("cmd:p2:c1");
    assert_eq!(
        read_reg(&verified_from_value(&wrong_seat_cmd), None)
            .expect_err("designation referencing different seat must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Prefix collision: cmd:p10:c1 on p1-owned card must reject.
    let mut prefix_collision = base_duel_state();
    prefix_collision["cards"]["c1"]["commander_designation_id"] = json!("cmd:p10:c1");
    assert_eq!(
        read_reg(&verified_from_value(&prefix_collision), None)
            .expect_err("prefix-colliding designation seat must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_missing_physical_commander_rejected() {
    // Declared commander without a corresponding physical card.
    let mut missing_card = base_duel_state();
    missing_card["cards"].as_object_mut().unwrap().remove("c1");
    assert_eq!(
        read_reg(&verified_from_value(&missing_card), None)
            .expect_err("missing physical commander card must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Empty commander declaration and no physical commander in Commander format.
    let mut empty_seat = base_duel_state();
    empty_seat["commander_oracle_ids"]["p1"] = json!([]);
    empty_seat["cards"].as_object_mut().unwrap().remove("c1");
    assert_eq!(
        read_reg(&verified_from_value(&empty_seat), None)
            .expect_err("empty commander list in Commander format must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_duplicate_commander_designation_rejected() {
    // Duplicate non-null commander_designation_id across two seats.
    let mut dup_cross_seat = base_duel_state();
    dup_cross_seat["cards"]["c3"]["commander_designation_id"] = json!("cmd:p1:c1");
    assert_eq!(
        read_reg(&verified_from_value(&dup_cross_seat), None)
            .expect_err("duplicate commander_designation_id across cards must reject")
            .kind(),
        ErrorKind::InvalidData
    );

    // Duplicate non-null commander_designation_id on the same seat.
    let mut dup_same_seat = base_four_seat_state();
    dup_same_seat["cards"]["c2"]["commander_designation_id"] = json!("cmd:p1:c1");
    assert_eq!(
        read_reg(&verified_from_value(&dup_same_seat), None)
            .expect_err("duplicate commander_designation_id on same seat must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_two_commanders_without_pairing_rejected() {
    let mut missing_pairing = base_four_seat_state();
    missing_pairing["players"]["p1"]
        .as_object_mut()
        .unwrap()
        .remove("commander_pairing");
    assert_eq!(
        read_reg(&verified_from_value(&missing_pairing), None)
            .expect_err("two commanders without commander_pairing must reject")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn reg_commander_gate_excludes_non_commander_formats() {
    assert!(requires_commander_registration(GameFormat::Commander));
    assert!(!requires_commander_registration(GameFormat::Traditional));
    assert!(!requires_commander_registration(GameFormat::Constructed));
}

#[test]
fn reg_visibility_facts_conceal_face_down_battlefield_and_stack() {
    let face_down_public_non_owner = RegistrationVisibilityFacts {
        is_public_zone: true,
        viewer_is_owner: false,
        is_face_down: true,
        viewer_can_view_face_down: false,
        is_explicitly_revealed_to_viewer: false,
        is_designated_commander_oracle_id: false,
    };
    // Face-down battlefield or stack card denies printing/initial_identity for non-owner.
    assert!(!registration_metadata_visible(face_down_public_non_owner));
    assert!(!commander_oracle_id_visible(face_down_public_non_owner));

    // Face-down card still denies without face-down view capability even if viewer is owner.
    let face_down_owner_no_cap = RegistrationVisibilityFacts {
        viewer_is_owner: true,
        ..face_down_public_non_owner
    };
    assert!(!registration_metadata_visible(face_down_owner_no_cap));

    // Explicit face-down view capability or explicit reveal grants visibility.
    assert!(registration_metadata_visible(RegistrationVisibilityFacts {
        viewer_can_view_face_down: true,
        ..face_down_public_non_owner
    }));
    assert!(registration_metadata_visible(RegistrationVisibilityFacts {
        is_explicitly_revealed_to_viewer: true,
        ..face_down_public_non_owner
    }));

    // Designated commander oracle_id stays visible while face-down card metadata remains hidden.
    let face_down_designated_cmd = RegistrationVisibilityFacts {
        is_designated_commander_oracle_id: true,
        ..face_down_public_non_owner
    };
    assert!(!registration_metadata_visible(face_down_designated_cmd));
    assert!(commander_oracle_id_visible(face_down_designated_cmd));

    // Face-up public zone exposes registration; hidden zone requires owner or explicit reveal.
    let face_up_public = RegistrationVisibilityFacts {
        is_public_zone: true,
        viewer_is_owner: false,
        is_face_down: false,
        viewer_can_view_face_down: false,
        is_explicitly_revealed_to_viewer: false,
        is_designated_commander_oracle_id: false,
    };
    assert!(registration_metadata_visible(face_up_public));

    let face_up_hidden = RegistrationVisibilityFacts {
        is_public_zone: false,
        ..face_up_public
    };
    assert!(!registration_metadata_visible(face_up_hidden));
    assert!(registration_metadata_visible(RegistrationVisibilityFacts {
        viewer_is_owner: true,
        ..face_up_hidden
    }));
    assert!(registration_metadata_visible(RegistrationVisibilityFacts {
        is_explicitly_revealed_to_viewer: true,
        ..face_up_hidden
    }));
}
