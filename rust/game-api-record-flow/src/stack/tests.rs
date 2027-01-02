//! Focused unit tests for the `stack` continuation cell.

use std::io::ErrorKind;

use _np_rules_native::game::artifacts::CastMethod;
use _np_rules_native::game::scheduler::StackKind;
use _np_rules_native::game::state::Zone;
use serde_json::value::RawValue;

use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    TargetBinding, TargetResolutionOutcome, apply_stack_continuation,
    check_grouped_target_revalidation, check_target_revalidation_boundary,
    classify_unsupported_stack_features, from_stack_entry_kind, validate_damage_allocations_sum,
    verify_stack_roundtrip,
};
use super::read::{
    LedgerPresence, StackFrameKind, classify_cast_method, read_stack_continuation,
    redact_stack_frame_for_viewer, validate_mana_colors_spent, validate_mana_spent_counts,
    validate_modes, validate_referred_object_ids, validate_spell_resolution_name_ledger,
    validate_xy,
};

fn seats() -> Vec<String> {
    vec!["p1".to_owned(), "p2".to_owned()]
}

fn ordinary_spell_item_json(extra_fields: &str) -> String {
    format!(
        r#"{{
            "stack_id": "11111111-1111-5111-8111-111111111111",
            "ref": "S1",
            "kind": "spell",
            "controller": "p1",
            "label": "Lightning Bolt",
            "card_object_id": "obj_1",
            "targets": ["p2"],
            "modes": [],
            "x_value": null,
            "y_value": null,
            "chosen_face": null,
            "notes": "",
            "default_destination": "graveyard",
            "visibility": ["p1", "p2"],
            "context": {{
                "mana_spent_total": 1,
                "target_groups": {{"target_0": ["p2"]}},
                "target_snapshots": {{
                    "p2": {{
                        "ref": "p2",
                        "category": "player",
                        "controller": "p2",
                        "owner": "p2",
                        "colors": [],
                        "mana_value": 0,
                        "type_line": "Player"
                    }}
                }},
                "cost_option": "normal",
                "kicked": false
            }},
            "mana_colors_spent": ["R"],
            "referred_object_ids": [],
            "mana_spent_counts": {{
                "schema_version": 1,
                "object_id": "obj_1",
                "logical_object_id": "obj_1@1",
                "amounts": {{"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}}
            }}{extra_fields}
        }}"#
    )
}

fn ledger_v2_json() -> &'static str {
    r#"{
        "schema_version": 2,
        "history": {
            "schema_version": 1,
            "names_by_controller": {
                "p1": ["Lightning Bolt", "Opt"]
            }
        },
        "pending": [],
        "cast_history": {
            "schema_version": 1,
            "counts_by_caster": {
                "p1": {"Lightning Bolt": 1}
            }
        }
    }"#
}

fn ledger_v1_json() -> &'static str {
    r#"{
        "schema_version": 1,
        "history": {
            "schema_version": 1,
            "names_by_controller": {
                "p1": ["Lightning Bolt"]
            }
        },
        "pending": []
    }"#
}

fn checkpoint_json(stack_json: &str, ledger_fragment: &str) -> String {
    format!(
        r#"{{"game_id":"g1","revision":1,"events":[],"capabilities":{{}},"stack":{stack_json}{ledger_fragment}}}"#
    )
}

#[test]
fn ordinary_hand_cast_roundtrip_and_cold_reopen() {
    let s = seats();
    let item = ordinary_spell_item_json("");
    let src_json = checkpoint_json(
        &format!("[{item}]"),
        &format!(r#","spell_resolution_name_ledger":{}"#, ledger_v2_json()),
    );
    let source = test_verified_from_json(&src_json);
    let input = read_stack_continuation(&source, &s).expect("valid ordinary spell");
    assert_eq!(input.entries.len(), 1);
    assert_eq!(input.entries[0].kind, from_stack_entry_kind(StackKind::Spell));
    assert_eq!(input.entries[0].mana_colors_spent, vec!['R']);
    assert!(matches!(
        input.spell_resolution_name_ledger,
        LedgerPresence::Present(ref l) if l.schema_version == 2
    ));

    // Drop stack and ledger on a transient draft, then restore via apply_stack_continuation.
    let base_json = checkpoint_json("[]", "");
    let base = test_verified_from_json(&base_json);
    let mut draft = base.draft();
    draft.remove("stack").expect("drop stack");
    draft
        .remove("spell_resolution_name_ledger")
        .expect("drop ledger");
    apply_stack_continuation(&mut draft, &input, &s).expect("apply ordinary stack");

    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, "g1").expect("cold reopen");
    verify_stack_roundtrip(&input, &reopened, &s).expect("round-trip matches verbatim");
}

#[test]
fn absent_and_null_ledger_preserve_presence_without_synthesis() {
    let s = seats();
    let absent = test_verified_from_json(&checkpoint_json("[]", ""));
    let absent_input = read_stack_continuation(&absent, &s).expect("absent ledger");
    assert_eq!(
        absent_input.spell_resolution_name_ledger,
        LedgerPresence::Absent
    );
    let mut draft = absent.draft();
    apply_stack_continuation(&mut draft, &absent_input, &s).expect("apply absent");
    let encoded = draft.encode().expect("encode");
    let reopened = test_reopen_encoded(&encoded, "g1").expect("reopen");
    assert!(reopened.state_member("spell_resolution_name_ledger").is_none());

    let null_cp = test_verified_from_json(&checkpoint_json(
        "[]",
        r#","spell_resolution_name_ledger":null"#,
    ));
    let null_input = read_stack_continuation(&null_cp, &s).expect("null ledger");
    assert_eq!(null_input.spell_resolution_name_ledger, LedgerPresence::Null);
    let mut null_draft = null_cp.draft();
    apply_stack_continuation(&mut null_draft, &null_input, &s).expect("apply null");
    let encoded_null = null_draft.encode().expect("encode null");
    let reopened_null = test_reopen_encoded(&encoded_null, "g1").expect("reopen null");
    verify_stack_roundtrip(&null_input, &reopened_null, &s).expect("null preserved");
}

#[test]
fn mana_provenance_and_counts_validation() {
    assert_eq!(
        validate_mana_colors_spent(&['W', 'U', 'R'], StackFrameKind::Core(StackKind::Spell))
            .expect("canonical WUBRG"),
        vec!['W', 'U', 'R']
    );
    assert_eq!(
        validate_mana_colors_spent(&['C'], StackFrameKind::Core(StackKind::Spell))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        validate_mana_colors_spent(&['R', 'R'], StackFrameKind::Core(StackKind::Spell))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        validate_mana_colors_spent(&['R', 'W'], StackFrameKind::Core(StackKind::Spell))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        validate_mana_colors_spent(&['W'], StackFrameKind::SpellCopy)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let generic_raw = RawValue::from_string(
        r#"{"schema_version":1,"object_id":"obj_1","logical_object_id":"obj_1@1","amounts":{"W":0,"U":0,"B":0,"R":1,"G":0,"C":0,"GENERIC":0}}"#.to_owned(),
    )
    .expect("raw");
    assert_eq!(
        validate_mana_spent_counts(
            Some(&generic_raw),
            StackFrameKind::Core(StackKind::Spell),
            Some("obj_1"),
            Some(1),
            &['R'],
            Some(1),
        )
        .unwrap_err()
        .kind(),
        ErrorKind::InvalidData
    );

    let bad_inc_raw = RawValue::from_string(
        r#"{"schema_version":1,"object_id":"obj_1","logical_object_id":"obj_1@01","amounts":{"W":0,"U":0,"B":0,"R":1,"G":0,"C":0}}"#.to_owned(),
    )
    .expect("raw");
    assert_eq!(
        validate_mana_spent_counts(
            Some(&bad_inc_raw),
            StackFrameKind::Core(StackKind::Spell),
            Some("obj_1"),
            None,
            &['R'],
            Some(1),
        )
        .unwrap_err()
        .kind(),
        ErrorKind::InvalidData
    );

    let mismatch_total_raw = RawValue::from_string(
        r#"{"schema_version":1,"object_id":"obj_1","logical_object_id":"obj_1@1","amounts":{"W":0,"U":0,"B":0,"R":1,"G":0,"C":0}}"#.to_owned(),
    )
    .expect("raw");
    assert_eq!(
        validate_mana_spent_counts(
            Some(&mismatch_total_raw),
            StackFrameKind::Core(StackKind::Spell),
            Some("obj_1"),
            Some(1),
            &['R'],
            Some(2),
        )
        .unwrap_err()
        .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn privacy_boundary_hides_notes_and_restricted_entries() {
    let s = seats();
    let item = r#"{
        "stack_id": "22222222-2222-5222-8222-222222222222",
        "ref": "S2",
        "kind": "spell",
        "controller": "p1",
        "label": "Secret Note Spell",
        "card_object_id": "obj_2",
        "targets": [],
        "modes": [],
        "notes": "private-to-p1",
        "default_destination": "graveyard",
        "visibility": ["p1"],
        "mana_colors_spent": [],
        "referred_object_ids": []
    }"#;
    let cp = test_verified_from_json(&checkpoint_json(&format!("[{item}]"), ""));
    let input = read_stack_continuation(&cp, &s).expect("parses for privacy check");
    assert!(redact_stack_frame_for_viewer(&input.entries[0], "p2").is_none());
    let p1_view = redact_stack_frame_for_viewer(&input.entries[0], "p1").expect("p1 permitted");
    assert_eq!(p1_view.notes.as_deref(), Some("private-to-p1"));

    let mut draft = cp.draft();
    let err = apply_stack_continuation(&mut draft, &input, &s).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::Unsupported);
}

#[test]
fn explicit_unsupported_rejections_and_rollback_on_error() {
    let s = seats();
    let cases = [
        (
            "spell_copy",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell_copy","controller":"p1","label":"Copy","targets":[],"modes":[],"notes":"","default_destination":"graveyard","visibility":["p1","p2"],"mana_colors_spent":[],"referred_object_ids":[]}]"#,
        ),
        (
            "multi_mode",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"Command","targets":[],"modes":["m1","m2"],"notes":"","default_destination":"graveyard","visibility":["p1","p2"],"mana_colors_spent":[],"referred_object_ids":[]}]"#,
        ),
        (
            "y_value",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"XY Spell","targets":[],"modes":[],"x_value":2,"y_value":1,"notes":"","default_destination":"graveyard","visibility":["p1","p2"],"mana_colors_spent":[],"referred_object_ids":[]}]"#,
        ),
        (
            "non_graveyard_destination",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"Adventure","targets":[],"modes":[],"notes":"","default_destination":"exile","visibility":["p1","p2"],"mana_colors_spent":[],"referred_object_ids":[]}]"#,
        ),
        (
            "referred_object_ids",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"Choice","targets":[],"modes":[],"notes":"","default_destination":"graveyard","visibility":["p1","p2"],"mana_colors_spent":[],"referred_object_ids":["obj_9"]}]"#,
        ),
        (
            "ward_or_kicked",
            r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"Kicked Spell","targets":[],"modes":[],"notes":"","default_destination":"graveyard","visibility":["p1","p2"],"context":{"kicked":true,"cost_option":"kicker"},"mana_colors_spent":[],"referred_object_ids":[]}]"#,
        ),
    ];

    let baseline = test_verified_from_json(&checkpoint_json("[]", ""));
    let baseline_hash = baseline.encode_baseline_hash_for_test();
    for (name, stack_json) in cases {
        let cp = test_verified_from_json(&checkpoint_json(stack_json, ""));
        let input = read_stack_continuation(&cp, &s)
            .unwrap_or_else(|e| panic!("{name} should parse before apply gate: {e}"));
        let mut draft = baseline.draft();
        let err = apply_stack_continuation(&mut draft, &input, &s).unwrap_err();
        assert_eq!(err.kind(), ErrorKind::Unsupported, "case {name}");
        assert_eq!(
            draft.encode().expect("encode unchanged draft").state_hash,
            baseline_hash,
            "draft state_hash must stay byte-identical on error for {name}"
        );
    }
}

#[test]
fn malformed_duplicate_keys_missing_fields_and_stale_targets() {
    let s = seats();
    assert_eq!(validate_xy(None, Some(1)).unwrap_err().kind(), ErrorKind::InvalidData);
    assert!(validate_xy(Some(2), Some(1)).is_ok());

    assert_eq!(
        validate_referred_object_ids(&["obj_1".to_owned(), "obj_1".to_owned()])
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        validate_referred_object_ids(&["".to_owned()])
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // Duplicate key inside stack item object rejected.
    let dup_key = r#"[{"stack_id":"id1","stack_id":"id2","ref":"S1","kind":"spell","controller":"p1","label":"Dup","visibility":["p1","p2"]}]"#;
    let dup_cp = test_verified_from_json(&checkpoint_json(dup_key, ""));
    assert_eq!(
        read_stack_continuation(&dup_cp, &s).unwrap_err().kind(),
        ErrorKind::InvalidData
    );

    // Missing required `ref` field rejected.
    let missing_ref = r#"[{"stack_id":"id1","kind":"spell","controller":"p1","label":"NoRef","visibility":["p1","p2"]}]"#;
    let missing_cp = test_verified_from_json(&checkpoint_json(missing_ref, ""));
    assert_eq!(
        read_stack_continuation(&missing_cp, &s).unwrap_err().kind(),
        ErrorKind::InvalidData
    );

    // Ledger v1 with cast_history rejected.
    let bad_v1 = RawValue::from_string(
        r#"{"schema_version":1,"history":{"schema_version":1,"names_by_controller":{}},"pending":[],"cast_history":{"schema_version":1,"counts_by_caster":{}}}"#.to_owned(),
    )
    .expect("raw");
    assert_eq!(
        validate_spell_resolution_name_ledger(Some(&bad_v1), &s)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // Ledger v1 valid.
    let ok_v1 = RawValue::from_string(ledger_v1_json().to_owned()).expect("raw");
    assert!(matches!(
        validate_spell_resolution_name_ledger(Some(&ok_v1), &s).expect("valid v1"),
        LedgerPresence::Present(ref l) if l.schema_version == 1
    ));

    // Stale target incarnation triggers fizzle; role flip returns InvalidData.
    let perm_item = r#"[{
        "stack_id": "33333333-3333-5333-8333-333333333333",
        "ref": "S3",
        "kind": "spell",
        "controller": "p1",
        "label": "Murder",
        "targets": ["c1"],
        "modes": [],
        "notes": "",
        "default_destination": "graveyard",
        "visibility": ["p1", "p2"],
        "context": {
            "target_groups": {"target_0": ["c1"]},
            "target_snapshots": {
                "c1": {
                    "ref": "c1",
                    "category": "permanent",
                    "object_id": "obj_c1",
                    "zone_change_counter": 2,
                    "zone": "battlefield"
                }
            }
        },
        "mana_colors_spent": [],
        "referred_object_ids": []
    }]"#;
    let perm_cp = test_verified_from_json(&checkpoint_json(perm_item, ""));
    let perm_input = read_stack_continuation(&perm_cp, &s).expect("perm target spell");
    let frame = &perm_input.entries[0];

    let live_same = [TargetBinding::Permanent {
        public_ref: "c1".to_owned(),
        object_id: "obj_c1".to_owned(),
        zone_change_counter: 2,
        zone: Zone::Battlefield,
    }];
    assert_eq!(
        check_target_revalidation_boundary(frame, &live_same).expect("legal"),
        TargetResolutionOutcome::AllLegal
    );

    let live_stale = [TargetBinding::Permanent {
        public_ref: "c1".to_owned(),
        object_id: "obj_c1".to_owned(),
        zone_change_counter: 3,
        zone: Zone::Battlefield,
    }];
    assert_eq!(
        check_target_revalidation_boundary(frame, &live_stale).expect("fizzle"),
        TargetResolutionOutcome::AllIllegalFizzle {
            stale_refs: vec!["c1".to_owned()],
        }
    );

    let live_flipped = [TargetBinding::Player {
        label: "c1".to_owned(),
    }];
    assert_eq!(
        check_target_revalidation_boundary(frame, &live_flipped)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn card_incarnation_validated_against_mana_spent_counts_from_frame_and_state_cards() {
    let s = seats();

    // Real stock cast shape: incarnation lives on state.cards[id].zone_change_counter.
    let stock_item = r#"{
        "stack_id": "44444444-4444-5444-8444-444444444444",
        "ref": "S1",
        "kind": "spell",
        "controller": "p1",
        "label": "Lightning Bolt",
        "card_object_id": "5cea29dab7894f0bbe78f16d24ada646",
        "targets": ["p2"],
        "modes": [],
        "x_value": null,
        "chosen_face": null,
        "notes": "",
        "default_destination": "graveyard",
        "visibility": ["p1", "p2"],
        "context": {
            "mana_spent_total": 1,
            "target_groups": {"target_0": ["p2"]},
            "target_snapshots": {
                "p2": {
                    "ref": "p2",
                    "category": "player",
                    "controller": "p2",
                    "owner": "p2",
                    "colors": [],
                    "mana_value": 0,
                    "type_line": "Player"
                }
            },
            "cost_option": "normal",
            "kicked": false
        },
        "mana_colors_spent": ["R"],
        "mana_spent_counts": {
            "schema_version": 1,
            "object_id": "5cea29dab7894f0bbe78f16d24ada646",
            "logical_object_id": "5cea29dab7894f0bbe78f16d24ada646@2",
            "amounts": {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}
        }
    }"#;
    let cards_ok = r#","cards":{"5cea29dab7894f0bbe78f16d24ada646":{"zone":"stack","zone_change_counter":2}}"#;
    let cp_ok = test_verified_from_json(&checkpoint_json(&format!("[{stock_item}]"), cards_ok));
    let input = read_stack_continuation(&cp_ok, &s)
        .expect("stock cast matching state.cards zone_change_counter must admit");
    assert_eq!(input.entries[0].card_incarnation, Some(2));

    // Wrong zone_change_counter on state.cards must fail logical_object_id validation.
    let cards_bad = r#","cards":{"5cea29dab7894f0bbe78f16d24ada646":{"zone":"stack","zone_change_counter":3}}"#;
    let cp_bad = test_verified_from_json(&checkpoint_json(&format!("[{stock_item}]"), cards_bad));
    assert_eq!(
        read_stack_continuation(&cp_bad, &s).unwrap_err().kind(),
        ErrorKind::InvalidData
    );

    // Explicit card_incarnation directly on frame is also passed and enforced.
    let frame_ok = ordinary_spell_item_json(r#","card_incarnation":1"#);
    let cp_frame_ok = test_verified_from_json(&checkpoint_json(&format!("[{frame_ok}]"), ""));
    let frame_input = read_stack_continuation(&cp_frame_ok, &s)
        .expect("matching frame card_incarnation must admit");
    assert_eq!(frame_input.entries[0].card_incarnation, Some(1));

    let frame_bad = ordinary_spell_item_json(r#","card_incarnation":2"#);
    let cp_frame_bad = test_verified_from_json(&checkpoint_json(&format!("[{frame_bad}]"), ""));
    assert_eq!(
        read_stack_continuation(&cp_frame_bad, &s).unwrap_err().kind(),
        ErrorKind::InvalidData
    );

    // Disagreement between frame card_incarnation and state.cards zone_change_counter fails.
    let frame_conflict = ordinary_spell_item_json(r#","card_incarnation":1"#);
    let cards_conflict = r#","cards":{"obj_1":{"zone":"stack","zone_change_counter":2}}"#;
    let cp_conflict =
        test_verified_from_json(&checkpoint_json(&format!("[{frame_conflict}]"), cards_conflict));
    assert_eq!(
        read_stack_continuation(&cp_conflict, &s).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn alternate_cast_routes_payment_keywords_multikicker_and_allocations() {
    let s = seats();
    // Every supported CastMethod wire option maps cleanly.
    for (wire, expected) in [
        ("normal", Some(CastMethod::Printed)),
        ("printed", Some(CastMethod::Printed)),
        ("overload", Some(CastMethod::Overload)),
        ("cleave", Some(CastMethod::Cleave)),
        ("flashback", Some(CastMethod::Flashback)),
        ("escape", Some(CastMethod::Escape)),
        ("evoke", Some(CastMethod::Evoke)),
        ("bestow", Some(CastMethod::Bestow)),
        ("madness", Some(CastMethod::Madness)),
        ("spectacle", Some(CastMethod::Spectacle)),
        ("foretell", Some(CastMethod::Foretell)),
        ("plot", Some(CastMethod::Plot)),
        ("warp", Some(CastMethod::Warp)),
        ("alternative_fixed_mana", Some(CastMethod::AlternativeFixedMana)),
        ("web_slinging", Some(CastMethod::WebSlinging)),
        ("graveyard_discard", Some(CastMethod::GraveyardDiscard)),
        ("without_mana_cost", Some(CastMethod::WithoutManaCost)),
        ("kicker", None),
        ("multikicker", None),
    ] {
        assert_eq!(
            classify_cast_method(Some(wire), "context.cost_option").expect(wire),
            expected
        );
    }
    assert_eq!(
        classify_cast_method(Some("bogus_route"), "context.cost_option")
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // Escape from graveyard with exiled cards parses, classifies, and gates cleanly.
    let escape_item = r#"[{
        "stack_id": "55555555-5555-5555-8555-555555555555",
        "ref": "S1",
        "kind": "spell",
        "controller": "p1",
        "label": "Escape Spell",
        "targets": [],
        "modes": [],
        "notes": "",
        "default_destination": "graveyard",
        "visibility": ["p1", "p2"],
        "context": {
            "cast_origin": "graveyard",
            "cost_option": "escape",
            "escape_exiled_ids": ["ex1", "ex2", "ex3"]
        },
        "mana_colors_spent": [],
        "referred_object_ids": []
    }]"#;
    let esc_cp = test_verified_from_json(&checkpoint_json(escape_item, ""));
    let esc_input = read_stack_continuation(&esc_cp, &s).expect("escape spell parses");
    assert_eq!(esc_input.entries[0].cast_method, Some(CastMethod::Escape));
    assert_eq!(esc_input.entries[0].cast_origin, Some(Zone::Graveyard));
    assert_eq!(esc_input.entries[0].escape_exiled_ids.len(), 3);
    let reasons = classify_unsupported_stack_features(&esc_input, &s);
    assert!(reasons.contains(&"escape"));
    assert!(reasons.contains(&"escape_exiled_ids"));
    let mut esc_draft = esc_cp.draft();
    assert_eq!(
        apply_stack_continuation(&mut esc_draft, &esc_input, &s)
            .unwrap_err()
            .kind(),
        ErrorKind::Unsupported
    );

    // Negative: escape from hand rejected, non-escape with escape_exiled_ids rejected,
    // non-zero X on alternate route rejected, multikicker without kicked rejected.
    let bad_route_cases = [
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadEscapeOrigin","visibility":["p1","p2"],"context":{"cast_origin":"hand","cost_option":"escape"}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadForetellOrigin","visibility":["p1","p2"],"context":{"cast_origin":"graveyard","cost_option":"foretell"}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadEscIds","visibility":["p1","p2"],"context":{"cost_option":"normal","escape_exiled_ids":["e1"]}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadAltX","visibility":["p1","p2"],"x_value":3,"context":{"cast_origin":"exile","cost_option":"plot"}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadMultikick","visibility":["p1","p2"],"context":{"kicked":false,"multikicker_count":2}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"DupMode","modes":["m1","m1"],"visibility":["p1","p2"]}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"ZeroAlloc","targets":["p2"],"visibility":["p1","p2"],"context":{"damage_allocations":{"p2":0}}}]"#,
        r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"ForeignAlloc","targets":["p2"],"visibility":["p1","p2"],"context":{"damage_allocations":{"c9":2}}}]"#,
    ];
    for case in bad_route_cases {
        let cp = test_verified_from_json(&checkpoint_json(case, ""));
        assert_eq!(
            read_stack_continuation(&cp, &s).unwrap_err().kind(),
            ErrorKind::InvalidData,
            "case must fail closed: {case}"
        );
    }

    // Valid payment keywords + multikicker + allocated targets + grouped revalidation.
    assert!(validate_modes(&["m1".to_owned(), "m2".to_owned()]).is_ok());
    let rich_item = r#"[{
        "stack_id": "66666666-6666-5666-8666-666666666666",
        "ref": "S1",
        "kind": "spell",
        "controller": "p1",
        "label": "Grouped Allocated Spell",
        "targets": ["p2", "c1"],
        "modes": ["m1", "m2"],
        "x_value": 4,
        "notes": "",
        "default_destination": "graveyard",
        "visibility": ["p1", "p2"],
        "context": {
            "cast_origin": "hand",
            "cost_option": "multikicker",
            "kicked": true,
            "multikicker_count": 2,
            "convoke": true,
            "delve": true,
            "improvise": true,
            "target_groups": {"g_player": ["p2"], "g_perm": ["c1"]},
            "target_snapshots": {
                "p2": {"ref": "p2", "category": "player"},
                "c1": {"ref": "c1", "category": "permanent", "object_id": "obj_c1", "zone_change_counter": 1, "zone": "battlefield"}
            },
            "damage_allocations": {"p2": 3, "c1": 1}
        },
        "mana_colors_spent": [],
        "referred_object_ids": []
    }]"#;
    let rich_cp = test_verified_from_json(&checkpoint_json(rich_item, ""));
    let rich_input = read_stack_continuation(&rich_cp, &s).expect("rich item parses");
    let rich_frame = &rich_input.entries[0];
    validate_damage_allocations_sum(rich_frame, 4).expect("sum matches 4");
    assert_eq!(
        validate_damage_allocations_sum(rich_frame, 5)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    let grouped = check_grouped_target_revalidation(
        rich_frame,
        &[
            TargetBinding::Player {
                label: "p2".to_owned(),
            },
            TargetBinding::Permanent {
                public_ref: "c1".to_owned(),
                object_id: "obj_c1".to_owned(),
                zone_change_counter: 2,
                zone: Zone::Battlefield,
            },
        ],
    )
    .expect("grouped revalidation runs");
    assert_eq!(grouped.get("g_player"), Some(&TargetResolutionOutcome::AllLegal));
    assert_eq!(
        grouped.get("g_perm"),
        Some(&TargetResolutionOutcome::AllIllegalFizzle {
            stale_refs: vec!["c1".to_owned()],
        })
    );
    let rich_reasons = classify_unsupported_stack_features(&rich_input, &s);
    assert!(rich_reasons.contains(&"multi_mode"));
    assert!(rich_reasons.contains(&"multikicker"));
    assert!(rich_reasons.contains(&"payment_keyword"));
    assert!(rich_reasons.contains(&"damage_allocations"));
}

#[test]
fn rejects_undeclared_target_group_when_targets_empty_and_malformed_ledger_pending() {
    let s = seats();
    let bad_group_item = r#"[{"stack_id":"id1","ref":"S1","kind":"spell","controller":"p1","label":"BadGroup","targets":[],"visibility":["p1","p2"],"context":{"target_groups":{"g0":["p2"]}}}]"#;
    let bad_group_cp = test_verified_from_json(&checkpoint_json(bad_group_item, ""));
    assert_eq!(
        read_stack_continuation(&bad_group_cp, &s)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let bad_pending_ledger: Box<RawValue> = RawValue::from_string(
        r#"{"schema_version":1,"history":{"schema_version":1,"names_by_controller":{}},"pending":[123]}"#.to_owned(),
    )
    .expect("raw");
    assert_eq!(
        validate_spell_resolution_name_ledger(Some(bad_pending_ledger.as_ref()), &s)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let ok_cp = test_verified_from_json(&checkpoint_json(&format!("[{}]", ordinary_spell_item_json("")), ""));
    let mut input = read_stack_continuation(&ok_cp, &s).expect("ok spell");
    input.entries[0].damage_allocations.insert("p2".to_owned(), 2);
    input.entries[0].damage_allocations.insert("ghost".to_owned(), 1);
    assert_eq!(
        validate_damage_allocations_sum(&input.entries[0], 3)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

trait BaselineHashExt {
    fn encode_baseline_hash_for_test(&self) -> String;
}

impl BaselineHashExt for null_priority_record_codec::VerifiedCheckpoint {
    fn encode_baseline_hash_for_test(&self) -> String {
        self.draft().encode().expect("encode baseline").state_hash
    }
}
