#![cfg(feature = "native-game")]

use std::collections::BTreeMap;
use std::io::ErrorKind;

use _np_rules_native::game::state::Zone;
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::{
    CastFaceOffersVersion, CastingAdmissionInput, CastingDialect, CastingPresence, FlagVersion,
    StackFrameCheck, StackFrameKind, StackResolutionAuthorityVersion, TargetCategory,
    TargetRoleCheck, read_casting, sort_ward_discard_refs, validate_target_order_and_source,
};
use super::write::{
    apply_to_draft, card_play_physical_fact, cast_event_type_line, from_verified, verify_round_trip,
};

const GAME_ID: &str = "game-casting-test-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn full_current_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "declare_attack_cast_version": 1,
        "cast_face_offers_version": 2,
        "legendary_sorcery_rule_version": 1,
        "cast_source_placement_version": 1,
        "target_announcement_timing_version": 1,
        "ward_mana_offer_version": 1,
        "cast_event_type_snapshot_version": 1,
        "card_play_event_fact_version": 1,
        "stack_resolution_authority_version": 2,
        "ward_discard_order_version": 1,
        "config": {
            "strict_timing": true
        }
    })
}

fn full_current_manifest() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "declare_attack_cast_version": 1,
        "cast_source_placement_version": 1,
        "target_announcement_timing_version": 1,
        "cast_event_type_snapshot_version": 1,
        "stack_resolution_authority_version": 2,
        "ward_discard_order_version": 1
    }))
}

fn read_from_verified(
    verified: &VerifiedCheckpoint,
    manifest: Option<&BTreeMap<String, Box<RawValue>>>,
) -> std::io::Result<CastingAdmissionInput> {
    read_casting(verified, verified.state_member("config"), manifest)
}

fn current_presence() -> CastingPresence {
    CastingPresence {
        declare_attack_cast: MarkerPresence::Version(1),
        cast_face_offers: MarkerPresence::Version(2),
        legendary_sorcery_rule: MarkerPresence::Version(1),
        cast_source_placement: MarkerPresence::Version(1),
        target_announcement_timing: MarkerPresence::Version(1),
        ward_mana_offer: MarkerPresence::Version(1),
        cast_event_type_snapshot: MarkerPresence::Version(1),
        card_play_event_fact: MarkerPresence::Version(1),
        stack_resolution_authority: MarkerPresence::Version(2),
        ward_discard_order: MarkerPresence::Version(1),
        strict_timing_present: true,
    }
}

fn base_stack_frame() -> StackFrameCheck {
    StackFrameCheck {
        kind: StackFrameKind::Spell,
        card_object_id: "obj-spell-1".to_owned(),
        card_live_zone: Some(Zone::Stack),
        card_controller: Some("p1".to_owned()),
        frame_controller: "p1".to_owned(),
        source_object_id: None,
        source_exists: false,
        chosen_face: None,
        omen_face: None,
        has_adventure_resolution: false,
        has_copy_permanent_spell: false,
        cast_origin: Zone::Hand,
        default_destination: Zone::Graveyard,
        target_order: vec!["obj-target-1".to_owned(), "obj-target-2".to_owned()],
        target_groups: vec![
            ("target_0".to_owned(), vec!["obj-target-1".to_owned()]),
            ("target_1".to_owned(), vec!["obj-target-2".to_owned()]),
        ],
        targets_chosen_at_creation: true,
        targets_revalidated: false,
        target_roles: vec![],
    }
}

// 1. Full 11-field current round-trip -> apply_to_draft -> encode -> test_reopen_encoded -> verify_round_trip
#[test]
fn casting_full_11_field_current_round_trip_verifies_after_cold_reopen() {
    let state = full_current_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let input = read_from_verified(&verified, Some(&manifest))
        .expect("current 11-field casting dialect should read cleanly");
    let dialect = input.dialect;

    assert_eq!(dialect.declare_attack_cast, FlagVersion::V1);
    assert_eq!(dialect.cast_face_offers, CastFaceOffersVersion::V2);
    assert_eq!(dialect.legendary_sorcery_rule, FlagVersion::V1);
    assert_eq!(dialect.cast_source_placement, FlagVersion::V1);
    assert_eq!(dialect.target_announcement_timing, FlagVersion::V1);
    assert_eq!(dialect.ward_mana_offer, FlagVersion::V1);
    assert_eq!(dialect.cast_event_type_snapshot, FlagVersion::V1);
    assert_eq!(dialect.card_play_event_fact, FlagVersion::V1);
    assert_eq!(
        dialect.stack_resolution_authority,
        StackResolutionAuthorityVersion::V2
    );
    assert_eq!(dialect.ward_discard_order, FlagVersion::V1);
    assert!(dialect.strict_timing);

    let projection = from_verified(input);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply casting projection to draft");

    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen checkpoint");

    verify_round_trip(
        &projection,
        &reopened,
        reopened.state_member("config"),
        Some(&manifest),
    )
    .expect("verify casting round-trip on cold reopen");

    assert_eq!(
        reopened.state_member("cast_face_offers_version").unwrap().get(),
        "2"
    );
    assert_eq!(
        reopened
            .state_member("stack_resolution_authority_version")
            .unwrap()
            .get(),
        "2"
    );
    assert_eq!(config_out.get("strict_timing"), Some(&Value::Bool(true)));
}

// 2. Historical cast_face_offers_version: 1 and stack_resolution_authority_version: 1
//    must be preserved without silent upgrade to 2.
#[test]
fn casting_historical_v1_markers_are_preserved_without_upgrade_to_v2() {
    let mut state = full_current_state();
    state["cast_face_offers_version"] = json!(1);
    state["stack_resolution_authority_version"] = json!(1);

    let mut manifest = full_current_manifest();
    manifest.insert(
        "stack_resolution_authority_version".to_owned(),
        RawValue::from_string("1".to_owned()).expect("raw 1"),
    );

    let verified = verified_from_value(&state);
    let input = read_from_verified(&verified, Some(&manifest))
        .expect("historical v1 markers must be accepted");
    let dialect = input.dialect;

    assert_eq!(dialect.cast_face_offers, CastFaceOffersVersion::V1);
    assert_eq!(
        dialect.stack_resolution_authority,
        StackResolutionAuthorityVersion::V1
    );

    let projection = from_verified(input);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply historical v1 casting projection");

    let encoded = draft.encode().expect("encode historical v1 draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen historical v1");

    verify_round_trip(
        &projection,
        &reopened,
        reopened.state_member("config"),
        Some(&manifest),
    )
    .expect("historical v1 markers must round-trip without upgrade");

    assert_eq!(
        reopened
            .state_member("cast_face_offers_version")
            .expect("cast_face_offers_version present")
            .get(),
        "1"
    );
    assert_eq!(
        reopened
            .state_member("stack_resolution_authority_version")
            .expect("stack_resolution_authority_version present")
            .get(),
        "1"
    );
}

// 3. Explicit null rejected on non-nullable state markers and strict manifest markers.
#[test]
fn casting_explicit_null_is_rejected_on_non_nullable_state_and_manifest_markers() {
    let non_nullable_state_markers = [
        "legendary_sorcery_rule_version",
        "cast_source_placement_version",
        "target_announcement_timing_version",
        "cast_event_type_snapshot_version",
        "card_play_event_fact_version",
    ];

    for key in non_nullable_state_markers {
        let mut state = full_current_state();
        state[key] = Value::Null;
        let verified = verified_from_value(&state);
        let before_hash = verified.state_hash().to_owned();

        let err = read_from_verified(&verified, None)
            .expect_err(&format!("explicit null on state.{key} must be rejected"));
        assert_eq!(err.kind(), ErrorKind::InvalidData, "state.{key}");
        assert_eq!(verified.state_hash(), before_hash, "hash unchanged for {key}");
    }

    let non_nullable_manifest_markers = [
        "declare_attack_cast_version",
        "stack_resolution_authority_version",
        "ward_discard_order_version",
    ];

    for key in non_nullable_manifest_markers {
        let state = full_current_state();
        let verified = verified_from_value(&state);
        let before_hash = verified.state_hash().to_owned();
        let mut manifest = full_current_manifest();
        manifest.insert(
            key.to_owned(),
            RawValue::from_string("null".to_owned()).expect("raw null"),
        );

        let err = read_from_verified(&verified, Some(&manifest))
            .expect_err(&format!("explicit null on manifest.{key} must be rejected"));
        assert_eq!(err.kind(), ErrorKind::InvalidData, "manifest.{key}");
        assert_eq!(
            verified.state_hash(),
            before_hash,
            "hash unchanged for manifest.{key}"
        );
    }

    // Invalid types (bool, float, string) rejected as InvalidData; unknown versions as Unsupported.
    for bad_value in [json!(true), json!(false), json!(1.0), json!("1")] {
        let mut state = full_current_state();
        state["ward_mana_offer_version"] = bad_value.clone();
        let verified = verified_from_value(&state);
        let err = read_from_verified(&verified, None)
            .expect_err(&format!("non-integer {bad_value} must be rejected"));
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }

    for unsupported_value in [json!(0), json!(2), json!(99)] {
        let mut state = full_current_state();
        state["ward_mana_offer_version"] = unsupported_value.clone();
        let verified = verified_from_value(&state);
        let err = read_from_verified(&verified, None)
            .expect_err(&format!("unsupported version {unsupported_value} must fail"));
        assert_eq!(err.kind(), ErrorKind::Unsupported);
    }

    // Absent optional markers remain MarkerPresence::Absent when omitted.
    let minimal = json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "config": { "strict_timing": true }
    });
    let verified = verified_from_value(&minimal);
    let input = read_from_verified(&verified, None).expect("minimal absent markers accepted");
    let dialect = input.dialect;
    assert_eq!(dialect.declare_attack_cast, FlagVersion::Absent);
    assert_eq!(dialect.cast_face_offers, CastFaceOffersVersion::Absent);
    assert_eq!(dialect.legendary_sorcery_rule, FlagVersion::Absent);
    assert_eq!(dialect.cast_source_placement, FlagVersion::Absent);
    assert_eq!(dialect.target_announcement_timing, FlagVersion::Absent);
    assert_eq!(dialect.ward_mana_offer, FlagVersion::Absent);
    assert_eq!(dialect.cast_event_type_snapshot, FlagVersion::Absent);
    assert_eq!(dialect.card_play_event_fact, FlagVersion::Absent);
    assert_eq!(
        dialect.stack_resolution_authority,
        StackResolutionAuthorityVersion::Absent
    );
    assert_eq!(dialect.ward_discard_order, FlagVersion::Absent);
    assert_eq!(input.presence.declare_attack_cast, MarkerPresence::Absent);
    assert_eq!(input.presence.cast_face_offers, MarkerPresence::Absent);
    assert_eq!(input.presence.ward_discard_order, MarkerPresence::Absent);
}

// 4. Cross-field invariant: target_announcement_timing_version: 1 with
//    cast_source_placement_version absent/null -> InvalidData.
#[test]
fn target_announcement_timing_v1_requires_cast_source_placement_v1() {
    // Case A: cast_source_placement_version absent
    let mut absent_placement = full_current_state();
    absent_placement
        .as_object_mut()
        .expect("state object")
        .remove("cast_source_placement_version");
    let verified_absent = verified_from_value(&absent_placement);
    let hash_absent = verified_absent.state_hash().to_owned();

    let err = read_from_verified(&verified_absent, None)
        .expect_err("timing v1 without placement v1 must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(verified_absent.state_hash(), hash_absent);

    // Case B: cast_source_placement_version explicit null
    let mut null_placement = full_current_state();
    null_placement["cast_source_placement_version"] = Value::Null;
    let verified_null = verified_from_value(&null_placement);
    let hash_null = verified_null.state_hash().to_owned();

    let err = read_from_verified(&verified_null, None)
        .expect_err("timing v1 with null placement must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(verified_null.state_hash(), hash_null);

    // Case C: direct write-side projection check on constructed invalid input
    let invalid = from_verified(CastingAdmissionInput {
        dialect: CastingDialect {
            declare_attack_cast: FlagVersion::V1,
            cast_face_offers: CastFaceOffersVersion::V2,
            legendary_sorcery_rule: FlagVersion::V1,
            cast_source_placement: FlagVersion::Absent,
            target_announcement_timing: FlagVersion::V1,
            ward_mana_offer: FlagVersion::V1,
            cast_event_type_snapshot: FlagVersion::V1,
            card_play_event_fact: FlagVersion::V1,
            stack_resolution_authority: StackResolutionAuthorityVersion::V2,
            ward_discard_order: FlagVersion::V1,
            strict_timing: true,
        },
        presence: CastingPresence {
            cast_source_placement: MarkerPresence::Absent,
            ..current_presence()
        },
    });
    let mut draft = verified_absent.draft();
    let mut config_out = BTreeMap::new();
    let err = apply_to_draft(&invalid, &mut draft, &mut config_out)
        .expect_err("apply_to_draft must reject timing v1 without placement v1");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

// 5. strict_timing: false -> Unsupported; non-bool -> InvalidData.
#[test]
fn strict_timing_false_is_unsupported_and_non_bool_is_invalid_data() {
    let mut relaxed = full_current_state();
    relaxed["config"]["strict_timing"] = json!(false);
    let verified = verified_from_value(&relaxed);
    let before_hash = verified.state_hash().to_owned();

    let err = read_from_verified(&verified, None)
        .expect_err("strict_timing: false must be rejected as Unsupported");
    assert_eq!(err.kind(), ErrorKind::Unsupported);
    assert_eq!(verified.state_hash(), before_hash);

    for bad_timing in [json!(null), json!(1), json!(0), json!("true"), json!([])] {
        let mut state = full_current_state();
        state["config"]["strict_timing"] = bad_timing.clone();
        let verified = verified_from_value(&state);
        let hash = verified.state_hash().to_owned();

        let err = read_from_verified(&verified, None)
            .expect_err(&format!("non-bool strict_timing {bad_timing} must fail"));
        assert_eq!(err.kind(), ErrorKind::InvalidData);
        assert_eq!(verified.state_hash(), hash);
    }
}

// 6. Target reorder / role flip / ghost source_object_id / misbound card_object_id /
//    omen with cast_face_offers_version: 1 rejected;
//    sort_ward_discard_refs ascending when v1 vs insertion order when absent;
//    cast_event_type_line and card_play_physical_fact branch checks.
#[test]
fn casting_stack_frame_invariants_and_write_branch_helpers() {
    let v2_dialect = CastingDialect {
        declare_attack_cast: FlagVersion::V1,
        cast_face_offers: CastFaceOffersVersion::V2,
        legendary_sorcery_rule: FlagVersion::V1,
        cast_source_placement: FlagVersion::V1,
        target_announcement_timing: FlagVersion::V1,
        ward_mana_offer: FlagVersion::V1,
        cast_event_type_snapshot: FlagVersion::V1,
        card_play_event_fact: FlagVersion::V1,
        stack_resolution_authority: StackResolutionAuthorityVersion::V2,
        ward_discard_order: FlagVersion::V1,
        strict_timing: true,
    };

    let v1_face_dialect = CastingDialect {
        cast_face_offers: CastFaceOffersVersion::V1,
        ..v2_dialect
    };

    let absent_dialect = CastingDialect {
        cast_event_type_snapshot: FlagVersion::Absent,
        card_play_event_fact: FlagVersion::Absent,
        ward_discard_order: FlagVersion::Absent,
        ..v2_dialect
    };

    // Valid baseline frame.
    let valid_frame = base_stack_frame();
    validate_target_order_and_source(&valid_frame, &v2_dialect)
        .expect("valid stack frame must pass");

    // Target reorder rejected.
    let reordered_frame = StackFrameCheck {
        target_order: vec!["obj-target-2".to_owned(), "obj-target-1".to_owned()],
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&reordered_frame, &v2_dialect)
            .expect_err("reordered targets must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Group slot assignment swapped against target order rejected.
    let swapped_groups_frame = StackFrameCheck {
        target_groups: vec![
            ("target_0".to_owned(), vec!["obj-target-2".to_owned()]),
            ("target_1".to_owned(), vec!["obj-target-1".to_owned()]),
        ],
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&swapped_groups_frame, &v2_dialect)
            .expect_err("swapped target groups must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Target role flip (category mismatch) rejected.
    let role_flip_frame = StackFrameCheck {
        target_roles: vec![TargetRoleCheck {
            target_ref: "obj-target-1".to_owned(),
            expected_category: TargetCategory::Permanent,
            actual_category: TargetCategory::Player,
            actual_zone: None,
            expected_controller: Some("p1".to_owned()),
            actual_controller: Some("p1".to_owned()),
        }],
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&role_flip_frame, &v2_dialect)
            .expect_err("role flip must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Ghost source_object_id rejected.
    let ghost_source_frame = StackFrameCheck {
        source_object_id: Some("ghost-source-999".to_owned()),
        source_exists: false,
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&ghost_source_frame, &v2_dialect)
            .expect_err("ghost source_object_id must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Spell not live on stack or misbound controller rejected.
    let misbound_card_frame = StackFrameCheck {
        card_live_zone: Some(Zone::Graveyard),
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&misbound_card_frame, &v2_dialect)
            .expect_err("spell card not on stack must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Omen resolution with cast_face_offers_version: 1 rejected; allowed with v2 when face matches.
    let omen_frame = StackFrameCheck {
        card_object_id: "obj-omen-1".to_owned(),
        target_order: vec![],
        target_groups: vec![],
        chosen_face: Some("Charring Bite".to_owned()),
        omen_face: Some("Charring Bite".to_owned()),
        ..base_stack_frame()
    };
    assert_eq!(
        validate_target_order_and_source(&omen_frame, &v1_face_dialect)
            .expect_err("omen with cast_face_offers_version: 1 must fail")
            .kind(),
        ErrorKind::InvalidData
    );
    validate_target_order_and_source(&omen_frame, &v2_dialect)
        .expect("omen with cast_face_offers_version: 2 and matching face must pass");

    // sort_ward_discard_refs: ascending when V1, insertion order when Absent.
    let unsorted = vec![
        "z-payment".to_owned(),
        "m-payment".to_owned(),
        "a-payment".to_owned(),
    ];
    let mut sorted_v1 = unsorted.clone();
    sort_ward_discard_refs(&mut sorted_v1, &v2_dialect);
    assert_eq!(
        sorted_v1,
        vec![
            "a-payment".to_owned(),
            "m-payment".to_owned(),
            "z-payment".to_owned()
        ]
    );
    let mut untouched_absent = unsorted.clone();
    sort_ward_discard_refs(&mut untouched_absent, &absent_dialect);
    assert_eq!(untouched_absent, unsorted);

    // cast_event_type_line: V1 requires effective type_line; Absent uses declared.
    assert_eq!(
        cast_event_type_line(
            &v2_dialect,
            "Creature — Turtle",
            Some("Creature — Turtle Wizard")
        )
        .expect("v1 uses effective type_line"),
        "Creature — Turtle Wizard"
    );
    assert_eq!(
        cast_event_type_line(&v2_dialect, "Creature — Turtle", None)
            .expect_err("v1 requires non-empty effective type_line")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        cast_event_type_line(&v2_dialect, "Creature — Turtle", Some(""))
            .expect_err("v1 rejects empty effective type_line")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        cast_event_type_line(
            &absent_dialect,
            "Creature — Turtle",
            Some("Creature — Turtle Wizard")
        )
        .expect("absent uses declared type_line"),
        "Creature — Turtle"
    );

    // card_play_physical_fact: V1 emits Some(bool); Absent omits (None).
    assert_eq!(card_play_physical_fact(&v2_dialect, true), Some(true));
    assert_eq!(card_play_physical_fact(&v2_dialect, false), Some(false));
    assert_eq!(card_play_physical_fact(&absent_dialect, true), None);
    assert_eq!(card_play_physical_fact(&absent_dialect, false), None);
}

// 7. Rollback unchanged: rejected apply_to_draft leaves draft state_hash byte-identical.
#[test]
fn casting_rejected_write_rolls_back_without_changing_state_hash() {
    let state = full_current_state();
    let verified = verified_from_value(&state);
    let before_hash = verified.state_hash().to_owned();

    let invalid_projection = from_verified(CastingAdmissionInput {
        dialect: CastingDialect {
            declare_attack_cast: FlagVersion::V1,
            cast_face_offers: CastFaceOffersVersion::V2,
            legendary_sorcery_rule: FlagVersion::V1,
            cast_source_placement: FlagVersion::Absent,
            target_announcement_timing: FlagVersion::V1,
            ward_mana_offer: FlagVersion::V1,
            cast_event_type_snapshot: FlagVersion::V1,
            card_play_event_fact: FlagVersion::V1,
            stack_resolution_authority: StackResolutionAuthorityVersion::V2,
            ward_discard_order: FlagVersion::V1,
            strict_timing: true,
        },
        presence: CastingPresence {
            cast_source_placement: MarkerPresence::Absent,
            ..current_presence()
        },
    });

    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    let err = apply_to_draft(&invalid_projection, &mut draft, &mut config_out)
        .expect_err("invalid cross-field projection must fail apply_to_draft");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert!(
        config_out.is_empty(),
        "rejected apply_to_draft must not mutate config_out"
    );

    let encoded = draft.encode().expect("encode untouched draft");
    assert_eq!(
        encoded.state_hash, before_hash,
        "state_hash must remain identical after rejected apply_to_draft"
    );
}
