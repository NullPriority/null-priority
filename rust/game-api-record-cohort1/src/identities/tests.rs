use std::collections::BTreeMap;
use std::io::{self, ErrorKind};

use _np_rules_native::game::state::{ObjectId, ObjectKind, ObjectRef, Zone};
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::{
    ControlHistoryDialect, ObjectKindPresence, PermanentEntryDialect, StockObjectKind,
    ToggleVersion, read_identities,
};
use super::write::{
    IdentityProjection, advance_ref_counters, apply_to_draft, from_verified,
    permanent_entry_counter, transition_object_zone_on_draft, verify_event_or_alias_binding,
    verify_round_trip,
};

const GAME_ID: &str = "game-identities-test-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn make_card(
    object_id: &str,
    public_ref: &str,
    owner: &str,
    controller: &str,
    zone: &str,
    object_kind: Option<Value>,
    is_token: bool,
    is_commander: bool,
) -> Value {
    let mut card = json!({
        "object_id": object_id,
        "ref": public_ref,
        "owner": owner,
        "controller": controller,
        "zone": zone,
        "zone_change_counter": 0,
        "is_token": is_token,
        "is_commander": is_commander,
    });
    if let Some(kind) = object_kind {
        card.as_object_mut()
            .expect("card object")
            .insert("object_kind".to_owned(), kind);
    }
    card
}

fn base_current_state() -> Value {
    let mut cards = serde_json::Map::new();
    cards.insert(
        "10000000-0000-5000-8000-000000000001".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000001",
            "C1",
            "p1",
            "p1",
            "battlefield",
            Some(json!("card")),
            false,
            false,
        ),
    );
    cards.insert(
        "10000000-0000-5000-8000-000000000002".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000002",
            "T2",
            "p1",
            "p1",
            "battlefield",
            Some(json!("token")),
            true,
            false,
        ),
    );
    cards.insert(
        "10000000-0000-5000-8000-000000000003".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000003",
            "E3",
            "p1",
            "p1",
            "command",
            Some(json!("emblem")),
            false,
            false,
        ),
    );
    cards.insert(
        "10000000-0000-5000-8000-000000000004".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000004",
            "D4",
            "p1",
            "p1",
            "command",
            Some(json!("dungeon")),
            false,
            false,
        ),
    );
    cards.insert(
        "10000000-0000-5000-8000-000000000005".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000005",
            "O5",
            "p1",
            "p1",
            "stack",
            Some(json!("spell_copy")),
            false,
            false,
        ),
    );
    cards.insert(
        "10000000-0000-5000-8000-000000000006".to_owned(),
        make_card(
            "10000000-0000-5000-8000-000000000006",
            "S6",
            "p1",
            "p1",
            "stack",
            Some(json!("card_copy")),
            false,
            false,
        ),
    );

    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "state_version": 3,
        "control_history_version": 2,
        "permanent_entry_identity_version": 1,
        "token_copy_value_version": 1,
        "predefined_token_name_version": 1,
        "ref_counters": {
            "C": 1,
            "T": 2,
            "E": 3,
            "D": 4,
            "O": 5,
            "S": 6,
            "CD": 2,
            "decision": 7,
            "yield_change:stack": 4,
            "yield_change:public": 9
        },
        "cards": Value::Object(cards),
    })
}

fn current_manifest_format() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "control_history_version": 2,
        "permanent_entry_identity_version": 1,
        "token_copy_value_version": 1,
        "predefined_token_name_version": 1,
    }))
}

fn assert_invalid_data<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(context);
    assert_eq!(err.kind(), ErrorKind::InvalidData, "{context}: {err}");
}

fn assert_unsupported<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(context);
    assert_eq!(err.kind(), ErrorKind::Unsupported, "{context}: {err}");
}

#[test]
fn current_full_round_trip_preserves_markers_counters_and_all_six_object_kinds() {
    let verified = verified_from_value(&base_current_state());
    let manifest = current_manifest_format();

    let validated = read_identities(&verified, Some(&manifest))
        .expect("current state with all six object kinds should validate");
    assert_eq!(validated.game_id, GAME_ID);
    assert_eq!(validated.state_version, 3);
    assert_eq!(validated.control_history, ControlHistoryDialect::V2LayerCustody);
    assert_eq!(
        validated.permanent_entry_identity,
        PermanentEntryDialect::V1Successor
    );
    assert_eq!(validated.token_copy_value, ToggleVersion::V1);
    assert_eq!(validated.predefined_token_name, ToggleVersion::V1);
    assert_eq!(validated.objects.len(), 6);
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000001"].kind,
        StockObjectKind::Card
    );
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000002"].kind,
        StockObjectKind::Token
    );
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000003"].kind,
        StockObjectKind::Emblem
    );
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000004"].kind,
        StockObjectKind::Dungeon
    );
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000005"].kind,
        StockObjectKind::SpellCopy
    );
    assert_eq!(
        validated.objects["10000000-0000-5000-8000-000000000006"].kind,
        StockObjectKind::CardCopy
    );

    let projection: IdentityProjection = from_verified(validated);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply projection to draft");
    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen encoded checkpoint");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("round-trip verification must succeed");
}

#[test]
fn historical_markers_are_preserved_and_never_silently_upgraded() {
    // control_history_version: 1, permanent_entry_identity_version absent,
    // token_copy_value_version absent, predefined_token_name_version explicit null.
    let mut state = base_current_state();
    let obj = state.as_object_mut().expect("state object");
    obj.insert("control_history_version".to_owned(), json!(1));
    obj.remove("permanent_entry_identity_version");
    obj.remove("token_copy_value_version");
    obj.insert("predefined_token_name_version".to_owned(), Value::Null);

    let manifest = manifest_format_map(json!({
        "control_history_version": 1,
    }));

    let verified = verified_from_value(&state);
    let validated = read_identities(&verified, Some(&manifest))
        .expect("historical marker combination must validate");
    assert_eq!(validated.control_history, ControlHistoryDialect::V1Timestamps);
    assert_eq!(
        validated.permanent_entry_identity,
        PermanentEntryDialect::LegacyAbsent
    );
    assert_eq!(validated.token_copy_value, ToggleVersion::Absent);
    assert_eq!(validated.predefined_token_name, ToggleVersion::Null);

    let projection = from_verified(validated);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply historical projection");
    let encoded = draft.encode().expect("encode historical draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen historical draft");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("historical round-trip must preserve exact wire presence");

    assert_eq!(
        reopened.state_member("control_history_version").map(RawValue::get),
        Some("1")
    );
    assert!(reopened.state_member("permanent_entry_identity_version").is_none());
    assert!(reopened.state_member("token_copy_value_version").is_none());
    assert_eq!(
        reopened
            .state_member("predefined_token_name_version")
            .map(RawValue::get),
        Some("null")
    );
}

#[test]
fn absent_control_history_and_absent_object_kind_stay_absent() {
    let mut state = base_current_state();
    let obj = state.as_object_mut().expect("state object");
    obj.remove("control_history_version");
    obj.insert("token_copy_value_version".to_owned(), Value::Null);
    obj.remove("predefined_token_name_version");
    obj.insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000001": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "library",
                None,
                false,
                false,
            )
        }),
    );

    let verified = verified_from_value(&state);
    let validated = read_identities(&verified, None).expect("absent control_history_version ok");
    assert_eq!(validated.control_history, ControlHistoryDialect::LegacyAbsent);
    assert_eq!(validated.token_copy_value, ToggleVersion::Null);
    assert_eq!(validated.predefined_token_name, ToggleVersion::Absent);
    let card = &validated.objects["10000000-0000-5000-8000-000000000001"];
    assert_eq!(card.kind, StockObjectKind::Card);
    assert!(matches!(
        card.kind_presence,
        ObjectKindPresence::AbsentDefaultCard
    ));

    let projection = from_verified(validated);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply projection");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen draft");
    verify_round_trip(&projection, &reopened, None).expect("round-trip preserves Absent");
    assert!(reopened.state_member("control_history_version").is_none());
    assert!(reopened.state_member("predefined_token_name_version").is_none());
}

#[test]
fn permanent_entry_counter_respects_dialect_and_overflow() {
    assert_eq!(
        permanent_entry_counter(4, PermanentEntryDialect::V1Successor).expect("v1 adds 1"),
        5
    );
    assert_eq!(
        permanent_entry_counter(4, PermanentEntryDialect::LegacyAbsent).expect("absent keeps"),
        4
    );
    assert_invalid_data(
        permanent_entry_counter(u64::MAX, PermanentEntryDialect::V1Successor),
        "V1Successor overflow must fail closed",
    );
}

#[test]
fn state_version_strictly_rejects_malformed_and_unsupported_values() {
    // Absent
    let mut absent = base_current_state();
    absent.as_object_mut().expect("obj").remove("state_version");
    assert_invalid_data(
        read_identities(&verified_from_value(&absent), None),
        "absent state_version",
    );

    // Malformed scalars
    for bad in [json!(null), json!(true), json!(3.0), json!("3"), json!(-3)] {
        let mut state = base_current_state();
        state
            .as_object_mut()
            .expect("obj")
            .insert("state_version".to_owned(), bad.clone());
        assert_invalid_data(
            read_identities(&verified_from_value(&state), None),
            &format!("malformed state_version {bad}"),
        );
    }

    // Unsupported integer versions
    for version in [2, 4] {
        let mut state = base_current_state();
        state
            .as_object_mut()
            .expect("obj")
            .insert("state_version".to_owned(), json!(version));
        assert_unsupported(
            read_identities(&verified_from_value(&state), None),
            &format!("unsupported state_version {version}"),
        );
    }
}

#[test]
fn permanent_entry_identity_version_rejects_explicit_null_and_bad_values() {
    // Explicit null in state -> InvalidData
    let mut null_state = base_current_state();
    null_state
        .as_object_mut()
        .expect("obj")
        .insert("permanent_entry_identity_version".to_owned(), Value::Null);
    assert_invalid_data(
        read_identities(&verified_from_value(&null_state), None),
        "explicit null permanent_entry_identity_version in state",
    );

    // Explicit null in manifest -> InvalidData
    let valid_state = verified_from_value(&base_current_state());
    let null_manifest = manifest_format_map(json!({
        "permanent_entry_identity_version": null,
    }));
    assert_invalid_data(
        read_identities(&valid_state, Some(&null_manifest)),
        "explicit null permanent_entry_identity_version in manifest",
    );

    // Unsupported integer versions
    for bad_ver in [0, 2] {
        let mut state = base_current_state();
        state
            .as_object_mut()
            .expect("obj")
            .insert("permanent_entry_identity_version".to_owned(), json!(bad_ver));
        assert_unsupported(
            read_identities(&verified_from_value(&state), None),
            &format!("unsupported permanent_entry_identity_version {bad_ver}"),
        );
    }

    // Non-integer bool -> InvalidData
    let mut bool_state = base_current_state();
    bool_state
        .as_object_mut()
        .expect("obj")
        .insert("permanent_entry_identity_version".to_owned(), json!(true));
    assert_invalid_data(
        read_identities(&verified_from_value(&bool_state), None),
        "bool permanent_entry_identity_version",
    );
}

#[test]
fn control_history_token_copy_and_predefined_name_reject_bad_values_and_manifest_mismatch() {
    // control_history_version
    for bad_ver in [0, 3] {
        let mut state = base_current_state();
        state
            .as_object_mut()
            .expect("obj")
            .insert("control_history_version".to_owned(), json!(bad_ver));
        assert_unsupported(
            read_identities(&verified_from_value(&state), None),
            &format!("unsupported control_history_version {bad_ver}"),
        );
    }
    for bad_lit in [json!(false), json!(2.0), json!("2")] {
        let mut state = base_current_state();
        state
            .as_object_mut()
            .expect("obj")
            .insert("control_history_version".to_owned(), bad_lit.clone());
        assert_invalid_data(
            read_identities(&verified_from_value(&state), None),
            &format!("malformed control_history_version {bad_lit}"),
        );
    }
    let ch_mismatch = manifest_format_map(json!({ "control_history_version": 1 }));
    assert_invalid_data(
        read_identities(&verified_from_value(&base_current_state()), Some(&ch_mismatch)),
        "control_history_version manifest parity mismatch",
    );

    // token_copy_value_version & predefined_token_name_version
    for marker in ["token_copy_value_version", "predefined_token_name_version"] {
        for bad_ver in [0, 2] {
            let mut state = base_current_state();
            state
                .as_object_mut()
                .expect("obj")
                .insert(marker.to_owned(), json!(bad_ver));
            assert_unsupported(
                read_identities(&verified_from_value(&state), None),
                &format!("unsupported {marker} {bad_ver}"),
            );
        }
        let mut bool_state = base_current_state();
        bool_state
            .as_object_mut()
            .expect("obj")
            .insert(marker.to_owned(), json!(true));
        assert_invalid_data(
            read_identities(&verified_from_value(&bool_state), None),
            &format!("bool {marker}"),
        );

        let mismatch_manifest = manifest_format_map(json!({ marker: null }));
        assert_invalid_data(
            read_identities(
                &verified_from_value(&base_current_state()),
                Some(&mismatch_manifest),
            ),
            &format!("{marker} manifest parity mismatch"),
        );
    }
}

#[test]
fn ref_counters_reject_regression_duplicate_key_and_malformed_entries() {
    // Regression below live C, T, E, D, O, S suffixes
    for (prefix, regressed) in [("C", 0), ("T", 1), ("E", 2), ("D", 3), ("O", 4), ("S", 5)] {
        let mut state = base_current_state();
        state
            .get_mut("ref_counters")
            .and_then(Value::as_object_mut)
            .expect("ref_counters")
            .insert(prefix.to_owned(), json!(regressed));
        assert_invalid_data(
            read_identities(&verified_from_value(&state), None),
            &format!("ref_counters regression on {prefix}"),
        );
    }

    // Malformed values & empty key
    for (key, value) in [
        ("C", json!(-1)),
        ("C", json!(true)),
        ("C", json!("10")),
        ("C", Value::Null),
        ("", json!(1)),
    ] {
        let mut state = base_current_state();
        state
            .get_mut("ref_counters")
            .and_then(Value::as_object_mut)
            .expect("ref_counters")
            .insert(key.to_owned(), value.clone());
        assert_invalid_data(
            read_identities(&verified_from_value(&state), None),
            &format!("malformed ref_counters[{key:?}] = {value}"),
        );
    }

    // Duplicate JSON key inside ref_counters
    let dup_raw = r#"{"game_id":"game-identities-test-001","revision":1,"events":[],"capabilities":{},"state_version":3,"control_history_version":2,"permanent_entry_identity_version":1,"token_copy_value_version":1,"predefined_token_name_version":1,"ref_counters":{"C":1,"C":2},"cards":{}}"#;
    assert_invalid_data(
        read_identities(&test_verified_from_json(dup_raw), None),
        "duplicate ref_counters key must be rejected",
    );
}

#[test]
fn advance_ref_counters_preserves_untouched_keys_and_rejects_overflow() {
    let mut counters = BTreeMap::from([
        ("C".to_owned(), 3u64),
        ("yield_change:public".to_owned(), 9u64),
    ]);
    assert_eq!(advance_ref_counters(&mut counters, "C", 2).expect("advance C"), 5);
    assert_eq!(counters.get("C"), Some(&5));
    assert_eq!(counters.get("yield_change:public"), Some(&9));

    assert_eq!(
        advance_ref_counters(&mut counters, "T", 1).expect("init T"),
        1
    );
    assert_eq!(counters.get("T"), Some(&1));

    assert_invalid_data(
        advance_ref_counters(&mut counters, "", 1),
        "empty prefix rejected",
    );
    assert_invalid_data(
        advance_ref_counters(&mut counters, "C 1", 1),
        "whitespace prefix rejected",
    );

    counters.insert("S".to_owned(), u64::MAX);
    assert_invalid_data(
        advance_ref_counters(&mut counters, "S", 1),
        "u64::MAX overflow rejected",
    );
    assert_eq!(counters.get("S"), Some(&u64::MAX));
    assert_eq!(counters.get("yield_change:public"), Some(&9));
}

#[test]
fn object_id_ref_and_object_kind_invariants_fail_closed() {
    // Map-key mismatch
    let mut mismatch = base_current_state();
    mismatch.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000099": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "library",
                Some(json!("card")),
                false,
                false,
            )
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&mismatch), None),
        "object_id mismatch with cards map key",
    );

    // Duplicate / case-collided ref
    let mut dup_ref = base_current_state();
    dup_ref.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000001": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "library",
                Some(json!("card")),
                false,
                false,
            ),
            "10000000-0000-5000-8000-000000000002": make_card(
                "10000000-0000-5000-8000-000000000002",
                "c1",
                "p1",
                "p1",
                "library",
                Some(json!("card")),
                false,
                false,
            ),
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&dup_ref), None),
        "case-collided live card ref",
    );

    // Explicit null object_kind -> InvalidData
    let mut null_kind = base_current_state();
    null_kind.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000001": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "library",
                Some(Value::Null),
                false,
                false,
            )
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&null_kind), None),
        "explicit null object_kind",
    );

    // Unknown object_kind
    let mut unknown_kind = base_current_state();
    unknown_kind.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000001": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "library",
                Some(json!("scheme")),
                false,
                false,
            )
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&unknown_kind), None),
        "unknown object_kind",
    );

    // is_token contradictions
    let mut token_false = base_current_state();
    token_false.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000002": make_card(
                "10000000-0000-5000-8000-000000000002",
                "T2",
                "p1",
                "p1",
                "battlefield",
                Some(json!("token")),
                false,
                false,
            )
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&token_false), None),
        "token with is_token=false",
    );

    let mut card_true = base_current_state();
    card_true.as_object_mut().expect("obj").insert(
        "cards".to_owned(),
        json!({
            "10000000-0000-5000-8000-000000000001": make_card(
                "10000000-0000-5000-8000-000000000001",
                "C1",
                "p1",
                "p1",
                "battlefield",
                Some(json!("card")),
                true,
                false,
            )
        }),
    );
    assert_invalid_data(
        read_identities(&verified_from_value(&card_true), None),
        "card with is_token=true",
    );

    // Dungeon invariants: outside command, owner != controller, is_commander=true
    for (zone, owner, controller, is_commander, label) in [
        ("battlefield", "p1", "p1", false, "dungeon outside command"),
        ("command", "p1", "p2", false, "dungeon owner != controller"),
        ("command", "p1", "p1", true, "dungeon marked as commander"),
    ] {
        let mut bad_dungeon = base_current_state();
        bad_dungeon.as_object_mut().expect("obj").insert(
            "cards".to_owned(),
            json!({
                "10000000-0000-5000-8000-000000000004": make_card(
                    "10000000-0000-5000-8000-000000000004",
                    "D4",
                    owner,
                    controller,
                    zone,
                    Some(json!("dungeon")),
                    false,
                    is_commander,
                )
            }),
        );
        assert_invalid_data(read_identities(&verified_from_value(&bad_dungeon), None), label);
    }
}

#[test]
fn rejected_decode_and_apply_leave_verified_checkpoint_unchanged() {
    let valid = verified_from_value(&base_current_state());
    let before_hash = valid.state_hash().to_owned();
    let before_refs = valid
        .state_member("ref_counters")
        .map(|raw| raw.get().to_owned());

    // Rejected apply_to_draft leaves prior VerifiedCheckpoint untouched
    let validated = read_identities(&valid, None).expect("baseline valid");
    let mut bad_projection = from_verified(validated);
    bad_projection.state_version = MarkerPresence::Version(2);
    let mut draft = valid.draft();
    assert_unsupported(
        apply_to_draft(&bad_projection, &mut draft),
        "apply_to_draft rejects unsupported state_version=2",
    );
    drop(draft);

    assert_eq!(valid.state_hash(), before_hash);
    assert_eq!(
        valid.state_member("ref_counters").map(|raw| raw.get().to_owned()),
        before_refs
    );

    // Rejected read on tampered checkpoint leaves its hash and raw bytes intact
    let mut regressed = base_current_state();
    regressed
        .get_mut("ref_counters")
        .and_then(Value::as_object_mut)
        .expect("ref_counters")
        .insert("C".to_owned(), json!(0));
    let regressed_verified = verified_from_value(&regressed);
    let regressed_hash = regressed_verified.state_hash().to_owned();
    let regressed_refs = regressed_verified
        .state_member("ref_counters")
        .map(|raw| raw.get().to_owned());
    assert_invalid_data(
        read_identities(&regressed_verified, None),
        "regressed ref_counters fails closed",
    );
    assert_eq!(regressed_verified.state_hash(), regressed_hash);
    assert_eq!(
        regressed_verified
            .state_member("ref_counters")
            .map(|raw| raw.get().to_owned()),
        regressed_refs
    );
}

#[test]
fn native_object_ref_incarnation_and_zone_kind_semantics() {
    let first_entry = ObjectRef {
        id: ObjectId(1),
        incarnation: 1,
    };
    let reentered = ObjectRef {
        id: ObjectId(1),
        incarnation: 2,
    };
    assert_eq!(first_entry.id, reentered.id);
    assert_ne!(first_entry, reentered);
    assert_ne!(Zone::Command, Zone::Battlefield);
    assert_ne!(ObjectKind::Card, ObjectKind::Token);
}

fn state_with_commander() -> Value {
    let mut state = base_current_state();
    let mut commander = make_card(
        "10000000-0000-5000-8000-000000000007",
        "C7",
        "p1",
        "p1",
        "command",
        Some(json!("card")),
        false,
        true,
    );
    commander
        .as_object_mut()
        .expect("commander object")
        .insert("commander_designation_id".to_owned(), json!("cmd:p1:c7"));
    state
        .get_mut("cards")
        .and_then(Value::as_object_mut)
        .expect("cards map")
        .insert("10000000-0000-5000-8000-000000000007".to_owned(), commander);
    state
        .get_mut("ref_counters")
        .and_then(Value::as_object_mut)
        .expect("ref_counters")
        .insert("C".to_owned(), json!(7));
    state
}

fn assert_invalid_data_containing<T: std::fmt::Debug>(
    result: io::Result<T>,
    expected_substring: &str,
    context: &str,
) {
    let err = result.expect_err(context);
    assert_eq!(err.kind(), ErrorKind::InvalidData, "{context}: {err}");
    assert!(
        err.to_string().contains(expected_substring),
        "{context}: expected error containing {expected_substring:?}, got {err}"
    );
}

#[test]
fn commander_designation_id_validation_and_round_trip() {
    let manifest = current_manifest_format();
    let commander_id = "10000000-0000-5000-8000-000000000007";
    let verified = verified_from_value(&state_with_commander());
    let validated = read_identities(&verified, Some(&manifest))
        .expect("state with valid commander_designation_id should validate");
    assert_eq!(
        validated.objects[commander_id].commander_designation_id.as_deref(),
        Some("cmd:p1:c7")
    );
    assert!(validated.objects[commander_id].is_commander);

    let projection = from_verified(validated);
    let mut draft = verified.draft();
    apply_to_draft(&projection, &mut draft).expect("apply projection");
    let encoded = draft.encode().expect("encode checkpoint");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("commander_designation_id must survive round-trip");

    // Empty string, whitespace-padded string, non-string, and non-commander carrying designation fail closed.
    for (bad_val, is_commander, label) in [
        (json!(""), true, "empty commander_designation_id"),
        (
            json!(" cmd:p1:c7 "),
            true,
            "whitespace-padded commander_designation_id",
        ),
        (json!(42), true, "integer commander_designation_id"),
        (json!(true), true, "bool commander_designation_id"),
        (
            json!("cmd:p1:c7"),
            false,
            "non-commander carrying commander_designation_id",
        ),
    ] {
        let mut tampered = state_with_commander();
        let card = tampered
            .get_mut("cards")
            .and_then(|c| c.get_mut(commander_id))
            .and_then(Value::as_object_mut)
            .expect("commander card");
        card.insert("is_commander".to_owned(), json!(is_commander));
        card.insert("commander_designation_id".to_owned(), bad_val);
        assert_invalid_data_containing(
            read_identities(&verified_from_value(&tampered), Some(&manifest)),
            "commander_designation_id",
            label,
        );
    }
}

#[test]
fn verify_round_trip_rejects_tampered_incarnation_zone_owner_controller_and_commander_fields() {
    let manifest = current_manifest_format();
    let card_id = "10000000-0000-5000-8000-000000000001";
    let commander_id = "10000000-0000-5000-8000-000000000007";
    let base_state = state_with_commander();
    let verified = verified_from_value(&base_state);
    let baseline_hash = verified.state_hash().to_owned();
    let projection = from_verified(
        read_identities(&verified, Some(&manifest)).expect("baseline state valid"),
    );

    let cases: [(&str, &str, Value, &str, &str); 8] = [
        (
            card_id,
            "zone_change_counter",
            json!(1),
            "cards.zone_change_counter",
            "tampered zone_change_counter",
        ),
        (
            card_id,
            "zone",
            json!("graveyard"),
            "cards.zone",
            "tampered zone",
        ),
        (
            card_id,
            "owner",
            json!("p2"),
            "cards.owner",
            "tampered owner",
        ),
        (
            card_id,
            "controller",
            json!("p2"),
            "cards.controller",
            "tampered controller",
        ),
        (
            card_id,
            "is_commander",
            json!(true),
            "cards.is_commander",
            "tampered is_commander on non-commander",
        ),
        (
            commander_id,
            "commander_designation_id",
            json!("cmd:p1:other"),
            "cards.commander_designation_id",
            "tampered commander_designation_id value",
        ),
        (
            commander_id,
            "commander_designation_id",
            Value::Null,
            "cards.commander_designation_id",
            "tampered commander_designation_id to null",
        ),
        (
            commander_id,
            "commander_designation_id",
            Value::Null,
            "cards.commander_designation_id",
            "removed commander_designation_id key",
        ),
    ];

    for (idx, (target_id, field, value, expected_path, label)) in cases.into_iter().enumerate() {
        let mut tampered_state = base_state.clone();
        let card = tampered_state
            .get_mut("cards")
            .and_then(|c| c.get_mut(target_id))
            .and_then(Value::as_object_mut)
            .expect("target card");
        if idx == 7 {
            card.remove(field);
        } else {
            card.insert(field.to_owned(), value);
        }
        let tampered_verified = verified_from_value(&tampered_state);
        let tampered_draft = tampered_verified.draft();
        let encoded = tampered_draft.encode().expect("encode tampered checkpoint");
        let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen tampered");

        // Ensure read_identities accepts the tampered checkpoint on its own so we
        // prove verify_round_trip itself binds the tampered field.
        read_identities(&reopened, Some(&manifest))
            .expect("tampered checkpoint must remain structurally admissible");
        assert_invalid_data_containing(
            verify_round_trip(&projection, &reopened, Some(&manifest)),
            expected_path,
            label,
        );
    }

    assert_eq!(verified.state_hash(), baseline_hash);
}

#[test]
fn zone_change_transition_advances_incarnation_and_rejects_stale_events_and_aliases() {
    let manifest = current_manifest_format();
    let stack_card_id = "10000000-0000-5000-8000-000000000005";
    let verified = verified_from_value(&base_current_state());
    let original_hash = verified.state_hash().to_owned();
    let pre_projection = from_verified(
        read_identities(&verified, Some(&manifest)).expect("baseline valid"),
    );
    let pre_identity = pre_projection.objects[stack_card_id].clone();
    assert_eq!(pre_identity.zone, "stack");
    assert_eq!(pre_identity.zone_change_counter, 0);
    assert_eq!(
        pre_identity.logical_object_id(),
        format!("{stack_card_id}@0")
    );

    // Genuine stack -> battlefield transition with controller change on a draft.
    let mut draft = verified.draft();
    let post_identity = transition_object_zone_on_draft(
        &pre_projection,
        &mut draft,
        stack_card_id,
        "battlefield",
        Some("p2"),
    )
    .expect("stack -> battlefield transition should succeed");
    assert_eq!(post_identity.zone, "battlefield");
    assert_eq!(post_identity.controller, "p2");
    assert_eq!(post_identity.owner, "p1");
    assert_eq!(post_identity.zone_change_counter, 1);
    assert_eq!(
        post_identity.logical_object_id(),
        format!("{stack_card_id}@1")
    );
    apply_to_draft(&pre_projection, &mut draft).expect("apply identity markers");

    let encoded = draft.encode().expect("encode transitioned checkpoint");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen transitioned");
    let reopened_identities = read_identities(&reopened, Some(&manifest))
        .expect("cold-reopened transitioned checkpoint must validate");
    let reopened_card = &reopened_identities.objects[stack_card_id];
    assert_eq!(reopened_card, &post_identity);

    // Pre-transition projection must fail round-trip against the post-transition checkpoint.
    assert_invalid_data_containing(
        verify_round_trip(&pre_projection, &reopened, Some(&manifest)),
        "cards.zone_change_counter",
        "pre-transition projection must reject post-transition checkpoint",
    );

    // Updated projection must pass round-trip against the post-transition checkpoint.
    let mut post_projection = pre_projection.clone();
    post_projection
        .objects
        .insert(stack_card_id.to_owned(), post_identity.clone());
    verify_round_trip(&post_projection, &reopened, Some(&manifest))
        .expect("post-transition projection must verify against cold-reopened checkpoint");

    // New incarnation passes event/alias binding.
    verify_event_or_alias_binding(
        reopened_card,
        stack_card_id,
        &format!("{stack_card_id}@1"),
        "O5",
    )
    .expect("new incarnation binding must succeed");

    // Stale pre-change incarnation and wrong/stale aliases fail closed.
    assert_invalid_data_containing(
        verify_event_or_alias_binding(
            reopened_card,
            stack_card_id,
            &format!("{stack_card_id}@0"),
            "O5",
        ),
        "cards.logical_object_id",
        "stale incarnation obj@0 must be rejected",
    );
    assert_invalid_data_containing(
        verify_event_or_alias_binding(
            reopened_card,
            stack_card_id,
            &format!("{stack_card_id}@2"),
            "O5",
        ),
        "cards.logical_object_id",
        "future incarnation obj@2 must be rejected",
    );
    assert_invalid_data_containing(
        verify_event_or_alias_binding(
            reopened_card,
            stack_card_id,
            &format!("{stack_card_id}@1"),
            "o5",
        ),
        "cards.ref",
        "case-mismatched ref alias must be rejected",
    );
    assert_invalid_data_containing(
        verify_event_or_alias_binding(
            reopened_card,
            stack_card_id,
            &format!("{stack_card_id}@1"),
            "C1",
        ),
        "cards.ref",
        "wrong object ref alias must be rejected",
    );
    assert_invalid_data_containing(
        verify_event_or_alias_binding(
            reopened_card,
            "10000000-0000-5000-8000-000000000001",
            &format!("{stack_card_id}@1"),
            "O5",
        ),
        "cards.object_id",
        "mismatched object_id must be rejected",
    );
    assert_invalid_data(
        verify_event_or_alias_binding(reopened_card, "", &format!("{stack_card_id}@1"), "O5"),
        "empty claimed_object_id must be rejected",
    );

    // Original VerifiedCheckpoint must be completely unchanged.
    assert_eq!(verified.state_hash(), original_hash);
}

#[test]
fn transition_object_zone_fails_closed_and_rolls_back_draft() {
    let manifest = current_manifest_format();
    let stack_card_id = "10000000-0000-5000-8000-000000000005";
    let dungeon_id = "10000000-0000-5000-8000-000000000004";
    let verified = verified_from_value(&base_current_state());
    let original_hash = verified.state_hash().to_owned();
    let projection = from_verified(
        read_identities(&verified, Some(&manifest)).expect("baseline valid"),
    );

    let mut draft = verified.draft();
    let before_cards = draft.state_member("cards").map(|raw| raw.get().to_owned());

    // Unknown object, same-zone no-op, empty zone, empty controller, dungeon leaving command.
    assert_invalid_data_containing(
        transition_object_zone_on_draft(
            &projection,
            &mut draft,
            "10000000-0000-5000-8000-999999999999",
            "battlefield",
            None,
        ),
        "cards.object_id",
        "unknown object must fail",
    );
    assert_invalid_data_containing(
        transition_object_zone_on_draft(&projection, &mut draft, stack_card_id, "stack", None),
        "cards.zone",
        "same-zone no-op must fail",
    );
    assert_invalid_data_containing(
        transition_object_zone_on_draft(&projection, &mut draft, stack_card_id, "  ", None),
        "cards.zone",
        "whitespace zone must fail",
    );
    assert_invalid_data_containing(
        transition_object_zone_on_draft(
            &projection,
            &mut draft,
            stack_card_id,
            "battlefield",
            Some(""),
        ),
        "cards.controller",
        "empty controller must fail",
    );
    assert_invalid_data_containing(
        transition_object_zone_on_draft(&projection, &mut draft, dungeon_id, "battlefield", None),
        "cards.object_kind",
        "dungeon leaving command zone must fail",
    );

    assert_eq!(
        draft.state_member("cards").map(|raw| raw.get().to_owned()),
        before_cards
    );
    drop(draft);
    assert_eq!(verified.state_hash(), original_hash);

    // u32::MAX incarnation overflow under V1Successor fails closed and preserves hash.
    let mut overflow_state = base_current_state();
    overflow_state
        .get_mut("cards")
        .and_then(|c| c.get_mut(stack_card_id))
        .and_then(Value::as_object_mut)
        .expect("stack card")
        .insert("zone_change_counter".to_owned(), json!(u32::MAX));
    let overflow_verified = verified_from_value(&overflow_state);
    let overflow_hash = overflow_verified.state_hash().to_owned();
    let overflow_projection = from_verified(
        read_identities(&overflow_verified, Some(&manifest)).expect("u32::MAX counter readable"),
    );
    let mut overflow_draft = overflow_verified.draft();
    assert_invalid_data_containing(
        transition_object_zone_on_draft(
            &overflow_projection,
            &mut overflow_draft,
            stack_card_id,
            "battlefield",
            None,
        ),
        "cards.zone_change_counter",
        "u32::MAX incarnation overflow must fail closed",
    );
    drop(overflow_draft);
    assert_eq!(overflow_verified.state_hash(), overflow_hash);

    // LegacyAbsent keeps zone_change_counter unchanged on zone change.
    let mut legacy_state = base_current_state();
    legacy_state
        .as_object_mut()
        .expect("state object")
        .remove("permanent_entry_identity_version");
    let legacy_manifest = manifest_format_map(json!({
        "control_history_version": 2,
        "token_copy_value_version": 1,
        "predefined_token_name_version": 1,
    }));
    let legacy_verified = verified_from_value(&legacy_state);
    let legacy_projection = from_verified(
        read_identities(&legacy_verified, Some(&legacy_manifest)).expect("legacy state valid"),
    );
    let mut legacy_draft = legacy_verified.draft();
    let legacy_post = transition_object_zone_on_draft(
        &legacy_projection,
        &mut legacy_draft,
        stack_card_id,
        "battlefield",
        None,
    )
    .expect("legacy zone transition succeeds");
    assert_eq!(legacy_post.zone, "battlefield");
    assert_eq!(legacy_post.zone_change_counter, 0);
    assert_eq!(legacy_post.controller, "p1");
    let legacy_encoded = legacy_draft.encode().expect("encode legacy transition");
    let legacy_reopened = test_reopen_encoded(&legacy_encoded, GAME_ID).expect("reopen legacy");
    let mut expected_legacy = legacy_projection;
    expected_legacy
        .objects
        .insert(stack_card_id.to_owned(), legacy_post);
    verify_round_trip(&expected_legacy, &legacy_reopened, Some(&legacy_manifest))
        .expect("legacy transition must verify on cold reopen");
}
