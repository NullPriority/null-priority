//! Unit tests for the 8 saved-game v3 `entry` and library-knowledge version
//! markers handled by `native_record::admission::entry`.
//!
//! All tests use real `record_state::decode_verified` admission/reopen via
//! `test_verified_from_json` and `test_reopen_encoded` with zero `#[ignore]`
//! stubs.

use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;

use _np_rules_native::game::state::SeatId;
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{
    AbsentPolicy, MarkerSpec, NullPolicy, read_checkpoint_marker, test_reopen_encoded,
    test_verified_from_json, validate_manifest_marker_parity,
};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::*;
use super::write::*;

const TEST_GAME_ID: &str = "entry-test-game-001";

const ALL_ENTRY_MARKERS: [&str; 8] = [
    "fetch_entry_placement_version",
    "committed_library_search_version",
    "explore_action_version",
    "evolve_entrant_lki_version",
    "entry_timestamp_version",
    "library_selection_knowledge_version",
    "land_entry_affordability_version",
    "battlefield_entry_player_version",
];

/// The 4 markers whose committed Python `GameState.from_dict` readers reject
/// explicit JSON `null` via `"key" not in data` checks.
const STATE_NULL_REJECTED_MARKERS: [&str; 4] = [
    "fetch_entry_placement_version",
    "committed_library_search_version",
    "entry_timestamp_version",
    "battlefield_entry_player_version",
];

/// The 4 markers whose state reader accepts explicit `null` as `None`.
const STATE_NULL_ALLOWED_MARKERS: [&str; 4] = [
    "explore_action_version",
    "evolve_entrant_lki_version",
    "library_selection_knowledge_version",
    "land_entry_affordability_version",
];

/// Markers that accept `null` in `state` yet reject explicit `null` in
/// checkpoint manifest `format` provenance checks.
const MANIFEST_NULL_REJECTED_STATE_LENIENT_MARKERS: [&str; 3] = [
    "explore_action_version",
    "evolve_entrant_lki_version",
    "library_selection_knowledge_version",
];

const V1_ONLY_MARKERS: [&str; 7] = [
    "fetch_entry_placement_version",
    "committed_library_search_version",
    "explore_action_version",
    "evolve_entrant_lki_version",
    "entry_timestamp_version",
    "library_selection_knowledge_version",
    "land_entry_affordability_version",
];

fn spec_for(wire_name: &str) -> MarkerSpec {
    match wire_name {
        "fetch_entry_placement_version" => MarkerSpec::new(
            "fetch_entry_placement_version",
            "fetch_entry_placement_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1],
        ),
        "committed_library_search_version" => MarkerSpec::new(
            "committed_library_search_version",
            "committed_library_search_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1],
        ),
        "explore_action_version" => MarkerSpec::new(
            "explore_action_version",
            "explore_action_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1],
        ),
        "evolve_entrant_lki_version" => MarkerSpec::new(
            "evolve_entrant_lki_version",
            "evolve_entrant_lki_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1],
        ),
        "entry_timestamp_version" => MarkerSpec::new(
            "entry_timestamp_version",
            "entry_timestamp_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1],
        ),
        "library_selection_knowledge_version" => MarkerSpec::new(
            "library_selection_knowledge_version",
            "library_selection_knowledge_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1],
        ),
        "land_entry_affordability_version" => MarkerSpec::new(
            "land_entry_affordability_version",
            "land_entry_affordability_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::AcceptAsNone,
            &[1],
        ),
        "battlefield_entry_player_version" => MarkerSpec::new(
            "battlefield_entry_player_version",
            "battlefield_entry_player_version",
            AbsentPolicy::AcceptAsNone,
            NullPolicy::RejectMalformed,
            &[1, 2],
        ),
        other => panic!("unexpected entry marker: {other}"),
    }
}

fn current_entry_dialect() -> EntryDialect {
    EntryDialect {
        fetch_entry_placement: BinaryVersion::V1,
        committed_library_search: BinaryVersion::V1,
        explore_action: BinaryVersion::V1,
        evolve_entrant_lki: BinaryVersion::V1,
        entry_timestamp: BinaryVersion::V1,
        library_selection_knowledge: BinaryVersion::V1,
        land_entry_affordability: BinaryVersion::V1,
        battlefield_entry_player: BattlefieldEntryPlayerVersion::V2ControllerAndEvents,
    }
}

fn absent_entry_dialect() -> EntryDialect {
    EntryDialect {
        fetch_entry_placement: BinaryVersion::Absent,
        committed_library_search: BinaryVersion::Absent,
        explore_action: BinaryVersion::Absent,
        evolve_entrant_lki: BinaryVersion::Absent,
        entry_timestamp: BinaryVersion::Absent,
        library_selection_knowledge: BinaryVersion::Absent,
        land_entry_affordability: BinaryVersion::Absent,
        battlefield_entry_player: BattlefieldEntryPlayerVersion::Absent,
    }
}

fn current_entry_state() -> Value {
    json!({
        "game_id": TEST_GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "fetch_entry_placement_version": 1,
        "committed_library_search_version": 1,
        "explore_action_version": 1,
        "evolve_entrant_lki_version": 1,
        "entry_timestamp_version": 1,
        "library_selection_knowledge_version": 1,
        "land_entry_affordability_version": 1,
        "battlefield_entry_player_version": 2,
    })
}

fn current_manifest_format() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "fetch_entry_placement_version": 1,
        "committed_library_search_version": 1,
        "explore_action_version": 1,
        "evolve_entrant_lki_version": 1,
        "entry_timestamp_version": 1,
        "library_selection_knowledge_version": 1,
        "land_entry_affordability_version": 1,
        "battlefield_entry_player_version": 2,
    }))
}

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn encode_with_projection(
    base: &VerifiedCheckpoint,
    projection: &EntryProjection,
) -> (null_priority_record_codec::EncodedCheckpoint, VerifiedCheckpoint) {
    let mut draft = base.draft();
    apply_to_draft(projection, &mut draft).expect("apply entry projection to draft");
    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("cold reopen checkpoint");
    (encoded, reopened)
}

#[test]
fn full_eight_field_current_round_trip() {
    let verified = verified_from_value(&current_entry_state());
    let manifest = current_manifest_format();

    let projection = from_verified(current_entry_dialect());
    assert_eq!(
        projection.fetch_entry_placement_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        projection.committed_library_search_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(projection.explore_action_version, MarkerPresence::Version(1));
    assert_eq!(
        projection.evolve_entrant_lki_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        projection.entry_timestamp_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        projection.library_selection_knowledge_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        projection.land_entry_affordability_version,
        MarkerPresence::Version(1)
    );
    assert_eq!(
        projection.battlefield_entry_player_version,
        MarkerPresence::Version(2)
    );
    assert!(entry_controller_uses_putting_player(projection.dialect));

    let (_encoded, reopened) = encode_with_projection(&verified, &projection);
    verify_round_trip(&projection, &reopened, Some(&manifest))
        .expect("current 8-field round-trip must verify cleanly");

    for marker in ALL_ENTRY_MARKERS {
        let actual = read_checkpoint_marker(&reopened, spec_for(marker))
            .expect("reopened checkpoint marker must decode");
        let expected = if marker == "battlefield_entry_player_version" {
            MarkerPresence::Version(2)
        } else {
            MarkerPresence::Version(1)
        };
        assert_eq!(actual, expected, "marker mismatch for {marker}");
    }
}

#[test]
fn absent_markers_round_trip_and_omit_keys_on_write() {
    let base = verified_from_value(&current_entry_state());
    let projection = from_verified(absent_entry_dialect());
    assert!(!entry_controller_uses_putting_player(projection.dialect));

    let mut draft = base.draft();
    apply_to_draft(&projection, &mut draft).expect("apply absent projection");
    for marker in ALL_ENTRY_MARKERS {
        assert!(
            draft.state_member(marker).is_none(),
            "absent marker {marker} must be omitted rather than serialized as null"
        );
    }
    let encoded = draft.encode().expect("encode absent checkpoint");
    let reopened = test_reopen_encoded(&encoded, TEST_GAME_ID).expect("reopen absent checkpoint");
    let empty_manifest = manifest_format_map(json!({}));
    verify_round_trip(&projection, &reopened, Some(&empty_manifest))
        .expect("absent 8-field round-trip must verify cleanly");
    for marker in ALL_ENTRY_MARKERS {
        assert_eq!(
            read_checkpoint_marker(&reopened, spec_for(marker)).expect("read absent marker"),
            MarkerPresence::Absent,
            "reopened absent marker {marker} must stay Absent"
        );
    }
}

#[test]
fn battlefield_entry_player_v1_preserved_without_upgrading_to_v2() {
    let mut state = current_entry_state();
    state["battlefield_entry_player_version"] = json!(1);
    let verified = verified_from_value(&state);

    let mut manifest = current_manifest_format();
    manifest.insert(
        "battlefield_entry_player_version".to_owned(),
        RawValue::from_string("1".to_owned()).expect("raw 1"),
    );

    let mut v1_dialect = current_entry_dialect();
    v1_dialect.battlefield_entry_player = BattlefieldEntryPlayerVersion::V1EventsOnly;
    let v1_projection = from_verified(v1_dialect);

    assert_eq!(
        v1_projection.battlefield_entry_player_version,
        MarkerPresence::Version(1)
    );
    assert!(
        !entry_controller_uses_putting_player(v1_dialect),
        "historical v1 must keep controller as owner/explicit, not putting_player"
    );
    assert!(
        entry_controller_uses_putting_player(current_entry_dialect()),
        "current v2 must enable CR 110.2a putting_player controller defaulting"
    );

    let (_encoded, reopened) = encode_with_projection(&verified, &v1_projection);
    verify_round_trip(&v1_projection, &reopened, Some(&manifest))
        .expect("historical battlefield_entry_player_version=1 must round-trip cleanly");
    assert_eq!(
        read_checkpoint_marker(&reopened, spec_for("battlefield_entry_player_version"))
            .expect("read v1 battlefield_entry_player_version"),
        MarkerPresence::Version(1),
        "historical v1 must not be silently upgraded to v2"
    );
}

#[test]
fn rejects_explicit_null_on_four_state_strict_markers() {
    for marker in STATE_NULL_REJECTED_MARKERS {
        let mut state = current_entry_state();
        state[marker] = Value::Null;
        let verified = verified_from_value(&state);

        let err = read_checkpoint_marker(&verified, spec_for(marker))
            .expect_err("explicit null must be rejected on state-strict marker");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "marker {marker} must reject explicit null as InvalidData"
        );

        let mut projection = from_verified(current_entry_dialect());
        match marker {
            "fetch_entry_placement_version" => {
                projection.fetch_entry_placement_version = MarkerPresence::Null;
            }
            "committed_library_search_version" => {
                projection.committed_library_search_version = MarkerPresence::Null;
            }
            "entry_timestamp_version" => {
                projection.entry_timestamp_version = MarkerPresence::Null;
            }
            "battlefield_entry_player_version" => {
                projection.battlefield_entry_player_version = MarkerPresence::Null;
            }
            other => panic!("unexpected state-strict marker {other}"),
        }

        let clean = verified_from_value(&current_entry_state());
        let mut draft = clean.draft();
        let write_err = apply_to_draft(&projection, &mut draft)
            .expect_err("apply_to_draft must reject explicit null on state-strict marker");
        assert_eq!(write_err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn accepts_state_null_on_four_lenient_markers_and_rejects_manifest_null_on_three() {
    for marker in STATE_NULL_ALLOWED_MARKERS {
        let mut state = current_entry_state();
        state[marker] = Value::Null;
        let verified = verified_from_value(&state);

        assert_eq!(
            read_checkpoint_marker(&verified, spec_for(marker))
                .expect("lenient state marker must accept explicit null"),
            MarkerPresence::Null,
            "state null must preserve MarkerPresence::Null for {marker}"
        );
    }

    let clean = verified_from_value(&current_entry_state());
    for marker in MANIFEST_NULL_REJECTED_STATE_LENIENT_MARKERS {
        let mut projection = from_verified(current_entry_dialect());
        match marker {
            "explore_action_version" => {
                projection.explore_action_version = MarkerPresence::Null;
            }
            "evolve_entrant_lki_version" => {
                projection.evolve_entrant_lki_version = MarkerPresence::Null;
            }
            "library_selection_knowledge_version" => {
                projection.library_selection_knowledge_version = MarkerPresence::Null;
            }
            other => panic!("unexpected manifest-null-rejected marker {other}"),
        }

        let (_encoded, reopened) = encode_with_projection(&clean, &projection);
        let mut manifest = current_manifest_format();
        manifest.insert(
            marker.to_owned(),
            RawValue::from_string("null".to_owned()).expect("raw null"),
        );

        let err = verify_round_trip(&projection, &reopened, Some(&manifest))
            .expect_err("manifest format null must be rejected");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "manifest format null must fail closed for {marker}"
        );
    }

    // `land_entry_affordability_version` is the sole entry marker whose
    // manifest `format` accepts explicit `null` when state is also `null`.
    let mut afford_projection = from_verified(current_entry_dialect());
    afford_projection.land_entry_affordability_version = MarkerPresence::Null;
    let (_encoded, reopened) = encode_with_projection(&clean, &afford_projection);
    let mut afford_manifest = current_manifest_format();
    afford_manifest.insert(
        "land_entry_affordability_version".to_owned(),
        RawValue::from_string("null".to_owned()).expect("raw null"),
    );
    verify_round_trip(&afford_projection, &reopened, Some(&afford_manifest))
        .expect("land_entry_affordability_version allows matching null in state and format");
}

#[test]
fn rejects_manifest_state_provenance_mismatch_for_all_eight() {
    let verified = verified_from_value(&current_entry_state());
    let projection = from_verified(current_entry_dialect());

    for marker in ALL_ENTRY_MARKERS {
        let mut mismatched_manifest = current_manifest_format();
        mismatched_manifest.remove(marker);
        let err = verify_round_trip(&projection, &verified, Some(&mismatched_manifest))
            .expect_err("absent manifest marker must mismatch present state marker");
        assert_eq!(
            err.kind(),
            ErrorKind::InvalidData,
            "provenance mismatch must return InvalidData for {marker}"
        );
    }

    // Also verify `battlefield_entry_player_version` rejects historical(1) vs modern(2).
    let mut v1_manifest = current_manifest_format();
    v1_manifest.insert(
        "battlefield_entry_player_version".to_owned(),
        RawValue::from_string("1".to_owned()).expect("raw 1"),
    );
    let err = validate_manifest_marker_parity(
        Some(&v1_manifest),
        "battlefield_entry_player_version",
        "battlefield_entry_player_version",
        MarkerPresence::Version(2),
        false,
        None,
        &[1, 2],
    )
    .expect_err("manifest v1 vs state v2 must fail provenance parity");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn remainder_knowledge_viewers_random_multi_card_clears_all_including_owner() {
    let owner = SeatId(0);
    let v1 = current_entry_dialect();

    // v1 + random + count > 1 clears ALL viewers including owner, even when
    // the looked cards were public.
    let cleared_public = remainder_knowledge_viewers(v1, owner, true, true, 2);
    assert_eq!(
        cleared_public,
        Some(BTreeSet::new()),
        "v1 random reorder of >1 cards must clear all viewers including owner (public)"
    );
    let cleared_private = remainder_knowledge_viewers(v1, owner, false, true, 3);
    assert_eq!(
        cleared_private,
        Some(BTreeSet::new()),
        "v1 random reorder of >1 cards must clear all viewers including owner (private)"
    );

    // v1 + chosen order attributes knowledge solely to the acting player.
    let mut expected_owner = BTreeSet::new();
    expected_owner.insert(owner);
    assert_eq!(
        remainder_knowledge_viewers(v1, owner, true, false, 2),
        Some(expected_owner.clone())
    );
    assert_eq!(
        remainder_knowledge_viewers(v1, owner, false, false, 2),
        Some(expected_owner.clone())
    );

    // Single-card random reorder does not trigger the multi-card clearing rule.
    assert_eq!(
        remainder_knowledge_viewers(v1, owner, false, true, 1),
        Some(expected_owner.clone())
    );

    // Absent marker retains prior knowledge when looked cards are public.
    let absent = absent_entry_dialect();
    assert_eq!(remainder_knowledge_viewers(absent, owner, true, true, 2), None);
    assert_eq!(
        remainder_knowledge_viewers(absent, owner, false, true, 2),
        Some(expected_owner)
    );
}

#[test]
fn validate_evolve_observation_accepts_matching_and_rejects_stale_zcc() {
    let v1 = current_entry_dialect();
    let valid = VerifiedEvolveObservation {
        reference: "obj-entrant-1".to_owned(),
        zone_change_counter: 4,
        last_known: Some(EvolveEntrantCharacteristics {
            is_creature: true,
            power: 3,
            toughness: 2,
        }),
    };
    validate_evolve_observation(v1, "obj-entrant-1", 4, &valid)
        .expect("matching reference and zone_change_counter must succeed");

    // Stale zone_change_counter after blink/reincarnation must fail closed.
    let stale_zcc = validate_evolve_observation(v1, "obj-entrant-1", 5, &valid)
        .expect_err("stale zone_change_counter must be rejected");
    assert_eq!(stale_zcc.kind(), ErrorKind::InvalidData);

    // Wrong reference binding must fail closed.
    let wrong_ref = validate_evolve_observation(v1, "obj-entrant-2", 4, &valid)
        .expect_err("mismatched reference must be rejected");
    assert_eq!(wrong_ref.kind(), ErrorKind::InvalidData);

    // Absent evolve_entrant_lki_version rejects LKI observation binding.
    let absent = absent_entry_dialect();
    let absent_err = validate_evolve_observation(absent, "obj-entrant-1", 4, &valid)
        .expect_err("absent evolve_entrant_lki_version must reject LKI observation");
    assert_eq!(absent_err.kind(), ErrorKind::InvalidData);
}

#[test]
fn validate_entry_orders_checks_apnap_duplicates_and_missing_refs() {
    let v1 = current_entry_dialect();
    let seat_a = SeatId(0);
    let seat_b = SeatId(1);
    let apnap = [seat_b, seat_a];
    let expected = [
        (seat_a, vec!["rA1".to_owned(), "rA2".to_owned()]),
        (seat_b, vec!["rB1".to_owned(), "rB2".to_owned()]),
    ];

    let valid_orders = [
        VerifiedEntryOrder {
            controller: seat_b,
            ordered_refs: vec!["rB2".to_owned(), "rB1".to_owned()],
        },
        VerifiedEntryOrder {
            controller: seat_a,
            ordered_refs: vec!["rA1".to_owned(), "rA2".to_owned()],
        },
    ];
    let validated = validate_entry_orders(v1, &apnap, &expected, Some(&valid_orders))
        .expect("valid APNAP batch entry permutation must succeed");
    assert_eq!(validated.len(), 2);
    assert_eq!(validated[0].controller, seat_b);
    assert_eq!(validated[1].controller, seat_a);

    // Wrong seat order (not APNAP).
    let wrong_apnap = [valid_orders[1].clone(), valid_orders[0].clone()];
    let err = validate_entry_orders(v1, &apnap, &expected, Some(&wrong_apnap))
        .expect_err("out-of-order APNAP seats must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Duplicate ref inside a controller's order.
    let duplicate_ref = [
        VerifiedEntryOrder {
            controller: seat_b,
            ordered_refs: vec!["rB2".to_owned(), "rB2".to_owned()],
        },
        valid_orders[1].clone(),
    ];
    let err = validate_entry_orders(v1, &apnap, &expected, Some(&duplicate_ref))
        .expect_err("duplicate entrant ref must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Missing ref inside a controller's order.
    let missing_ref = [
        VerifiedEntryOrder {
            controller: seat_b,
            ordered_refs: vec!["rB1".to_owned()],
        },
        valid_orders[1].clone(),
    ];
    let err = validate_entry_orders(v1, &apnap, &expected, Some(&missing_ref))
        .expect_err("missing entrant ref must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Missing seat entry in orders slice.
    let missing_seat = [valid_orders[0].clone()];
    let err = validate_entry_orders(v1, &apnap, &expected, Some(&missing_seat))
        .expect_err("missing APNAP seat must be rejected");
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    // Absent entry_timestamp_version skips APNAP batch ordering requirement.
    let absent = absent_entry_dialect();
    let legacy = validate_entry_orders(absent, &apnap, &expected, None)
        .expect("absent entry_timestamp_version must accept missing batch orders");
    assert!(legacy.is_empty());
}

#[test]
fn rejects_wrong_types_and_future_versions_for_all_eight() {
    let bad_types = [json!(true), json!(false), json!("1"), json!(1.0), json!(-1), json!({})];

    for marker in ALL_ENTRY_MARKERS {
        let spec = spec_for(marker);
        for bad in &bad_types {
            let mut state = current_entry_state();
            state[marker] = bad.clone();
            let verified = verified_from_value(&state);
            let err = read_checkpoint_marker(&verified, spec)
                .expect_err("wrong JSON type must fail closed");
            assert_eq!(
                err.kind(),
                ErrorKind::InvalidData,
                "wrong type {bad} on {marker} must return InvalidData"
            );
        }

        // Version 0 is unsupported for all 8 markers.
        let mut zero_state = current_entry_state();
        zero_state[marker] = json!(0);
        let verified_zero = verified_from_value(&zero_state);
        let zero_err = read_checkpoint_marker(&verified_zero, spec)
            .expect_err("version 0 must be rejected as unsupported");
        assert_eq!(zero_err.kind(), ErrorKind::Unsupported);
    }

    // Future versions: `2` for v1-only markers, `3` for `battlefield_entry_player_version`.
    for marker in V1_ONLY_MARKERS {
        let mut future_state = current_entry_state();
        future_state[marker] = json!(2);
        let verified = verified_from_value(&future_state);
        let err = read_checkpoint_marker(&verified, spec_for(marker))
            .expect_err("future version 2 must be rejected for v1-only marker");
        assert_eq!(err.kind(), ErrorKind::Unsupported);
    }

    let mut future_bep = current_entry_state();
    future_bep["battlefield_entry_player_version"] = json!(3);
    let verified_bep = verified_from_value(&future_bep);
    let bep_err = read_checkpoint_marker(
        &verified_bep,
        spec_for("battlefield_entry_player_version"),
    )
    .expect_err("future version 3 must be rejected for battlefield_entry_player_version");
    assert_eq!(bep_err.kind(), ErrorKind::Unsupported);
}

#[test]
fn rejected_write_rolls_back_without_mutating_state_hash_or_markers() {
    let base = verified_from_value(&current_entry_state());
    let before_hash = base.state_hash().to_owned();
    let before_markers: BTreeMap<&str, MarkerPresence> = ALL_ENTRY_MARKERS
        .iter()
        .map(|&name| {
            let presence = read_checkpoint_marker(&base, spec_for(name))
                .expect("baseline marker must decode");
            (name, presence)
        })
        .collect();

    // Attempt to write a projection with a forbidden explicit null on
    // `battlefield_entry_player_version` and an unsupported version on
    // `fetch_entry_placement_version`.
    let mut bad_projection = from_verified(current_entry_dialect());
    bad_projection.fetch_entry_placement_version = MarkerPresence::Version(2);
    bad_projection.battlefield_entry_player_version = MarkerPresence::Null;

    let mut draft = base.draft();
    let err = apply_to_draft(&bad_projection, &mut draft)
        .expect_err("invalid projection must fail before encoding");
    assert!(
        err.kind() == ErrorKind::InvalidData || err.kind() == ErrorKind::Unsupported,
        "unexpected error kind: {:?}",
        err.kind()
    );
    drop(draft);

    // Original verified checkpoint remains byte-identical.
    assert_eq!(base.state_hash(), before_hash);
    for marker in ALL_ENTRY_MARKERS {
        let after = read_checkpoint_marker(&base, spec_for(marker))
            .expect("marker after rejected write must decode");
        assert_eq!(
            after, before_markers[marker],
            "marker {marker} changed after rejected write"
        );
    }
}
