use std::io::ErrorKind;

use _np_rules_native::game::artifacts::{CounterKind, ManaColor};
use _np_rules_native::game::state::{FaceDownForm, SiegeMode};
use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_cohort1::characteristics::read::read_characteristics;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::*;
use super::read::*;

const GAME_ID: &str = "game-battlefield-test-001";
const HOST_ID: &str = "10000000-0000-5000-8000-000000000001";
const EQUIP_ID: &str = "10000000-0000-5000-8000-000000000002";
const HIDDEN_ID: &str = "10000000-0000-5000-8000-000000000003";
const CMDR_ID: &str = "10000000-0000-5000-8000-000000000004";
const AURA_ID: &str = "10000000-0000-5000-8000-000000000005";
const EXILE_ID: &str = "10000000-0000-5000-8000-000000000006";
const SB_B_ID: &str = "10000000-0000-5000-8000-000000000007";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn base_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 3,
        "turn_sequence": 5,
        "timestamp_sequence": 12,
        "game_over": false,
        "events": [],
        "capabilities": {},
        "players": {
            "p1": {
                "seat": "p1",
                "life": 40,
                "attachments": []
            },
            "p2": {
                "seat": "p2",
                "life": 40,
                "attachments": []
            }
        },
        "cards": {
            (HOST_ID): {
                "object_id": HOST_ID,
                "owner": "p1",
                "controller": "p1",
                "zone": "battlefield",
                "printed_name": "Host Creature",
                "face_down": false,
                "phased_out": false,
                "attached_to": null,
                "attachments": [EQUIP_ID],
                "acquired_control_turn_count": 3,
                "revealed_to": [],
                "known_to": []
            },
            (EQUIP_ID): {
                "object_id": EQUIP_ID,
                "owner": "p1",
                "controller": "p1",
                "zone": "battlefield",
                "printed_name": "Test Equipment",
                "face_down": false,
                "phased_out": false,
                "attached_to": HOST_ID,
                "attachment_timestamp": 9,
                "attachments": [],
                "acquired_control_turn_count": 2,
                "revealed_to": [],
                "known_to": []
            },
            (HIDDEN_ID): {
                "object_id": HIDDEN_ID,
                "owner": "p2",
                "controller": "p2",
                "zone": "battlefield",
                "printed_name": "Secret Morph",
                "face_down": true,
                "phased_out": false,
                "attached_to": null,
                "attachments": [],
                "acquired_control_turn_count": 4,
                "revealed_to": ["p1"],
                "known_to": ["p2"]
            },
            (CMDR_ID): {
                "object_id": CMDR_ID,
                "owner": "p1",
                "controller": "p1",
                "zone": "graveyard",
                "printed_name": "Test Commander",
                "face_down": false,
                "phased_out": false,
                "commander_zone_choice_logical_id": "10000000-0000-5000-8000-000000000004@1",
                "attached_to": null,
                "attachments": [],
                "acquired_control_turn_count": 0,
                "revealed_to": [],
                "known_to": []
            }
        }
    })
}

#[test]
fn battlefield_round_trips_links_privacy_control_and_commander_choice() {
    let verified = verified_from_value(&base_state());
    let chars = read_characteristics(&verified, None).expect("read characteristics");
    let admitted = read_battlefield(&verified, &chars).expect("read battlefield");

    assert_eq!(admitted.attachment_links.len(), 1);
    assert_eq!(admitted.attachment_links[0].source, EQUIP_ID);
    assert_eq!(admitted.attachment_links[0].target, HOST_ID);
    assert_eq!(admitted.attachment_links[0].timestamp, Some(9));
    assert_eq!(admitted.incoming_attachments(HOST_ID), vec![EQUIP_ID]);
    assert!(admitted.outgoing_attachment(EQUIP_ID).is_some());

    assert_eq!(admitted.control_since.get(HOST_ID).copied(), Some(3));
    assert_eq!(admitted.control_since.get(EQUIP_ID).copied(), Some(2));
    assert_eq!(admitted.control_since.get(HIDDEN_ID).copied(), Some(4));
    assert_eq!(
        admitted
            .commander_zone_pending
            .get(CMDR_ID)
            .map(String::as_str),
        Some("10000000-0000-5000-8000-000000000004@1")
    );

    assert!(admitted.is_face_down_concealed(HIDDEN_ID));
    assert!(!admitted.allows_public_face_projection(HIDDEN_ID));
    assert!(admitted.allows_public_face_projection(HOST_ID));
    assert!(admitted.is_visible_to(HIDDEN_ID, "p1"));
    assert!(admitted.is_visible_to(HIDDEN_ID, "p2"));
    assert!(!admitted.is_visible_to(HOST_ID, "p2"));

    let mut draft = verified.draft();
    apply_to_draft(&admitted, &mut draft).expect("apply to draft");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen");
    verify_round_trip(&admitted, &reopened, None).expect("round-trip parity");
}

#[test]
fn extended_battlefield_covers_face_down_forms_exile_attachments_soulbond_counters_and_designations() {
    // Verify all 5 FaceDownForm variants.
    let forms = [
        ("morph", WireFaceDownForm::Morph, Some(FaceDownForm::Morph), false, true),
        ("disguise", WireFaceDownForm::Disguise, Some(FaceDownForm::Disguise), true, true),
        ("cloak", WireFaceDownForm::Cloak, Some(FaceDownForm::Cloak), true, false),
        ("manifest", WireFaceDownForm::Manifest, Some(FaceDownForm::Manifest), false, false),
        ("generic", WireFaceDownForm::Generic, None, false, false),
    ];
    for (wire, expected, native, ward_two, allows_cost) in forms {
        let parsed = WireFaceDownForm::parse_exact(wire, "form").expect("valid form");
        assert_eq!(parsed, expected);
        assert_eq!(parsed.to_native_form(), native);
        assert_eq!(parsed.grants_ward_two(), ward_two);
        assert_eq!(parsed.allows_keyword_turn_face_up_cost(), allows_cost);
    }

    let mut s = base_state();
    s["cards"][HIDDEN_ID]["face_down_form"] = json!("disguise");
    s["cards"][HIDDEN_ID]["turn_face_up_cost"] = json!("2U");
    s["cards"][EQUIP_ID]["attachment_kind"] = json!("reconfigure");
    s["cards"][EQUIP_ID]["attachment_effect"] = json!("remove_creature_type");
    s["cards"][HOST_ID]["counters"] = json!({
        "shield": 1,
        "finality": 1,
        "stun": 2,
        "loyalty": 3,
        "defense": 4,
        "lore": 2,
        "flying": 1
    });
    s["cards"][HOST_ID]["world_supertype_timestamp"] = json!(5);
    s["cards"][HOST_ID]["chosen_color"] = json!("blue");
    s["cards"][HOST_ID]["chosen_creature_type"] = json!("Wizard");
    s["cards"][HOST_ID]["chosen_siege_mode"] = json!("dragons");
    s["players"]["p2"]["attachments"] = json!([AURA_ID]);
    s["cards"][AURA_ID] = json!({
        "object_id": AURA_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "battlefield",
        "face_down": false,
        "phased_out": false,
        "attached_to": "p2",
        "attachment_kind": "aura",
        "attachments": [],
        "acquired_control_turn_count": 1,
        "revealed_to": [],
        "known_to": []
    });
    s["cards"][EXILE_ID] = json!({
        "object_id": EXILE_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "exile",
        "face_down": true,
        "phased_out": false,
        "exile_designation": {
            "actor": "p1",
            "kind": "foretell",
            "issued_own_turn": 2,
            "issued_turn": 4
        },
        "attached_to": null,
        "attachments": [],
        "acquired_control_turn_count": 0,
        "revealed_to": [],
        "known_to": ["p1"]
    });
    s["cards"][SB_B_ID] = json!({
        "object_id": SB_B_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "battlefield",
        "face_down": false,
        "phased_out": false,
        "attached_to": null,
        "attachments": [],
        "acquired_control_turn_count": 2,
        "revealed_to": [],
        "known_to": []
    });
    s["soulbond_pairs"] = json!([
        {
            "id": 7,
            "controller": "p1",
            "first": { "object_id": HOST_ID, "control_epoch": 1, "untap_epoch": 0, "phase_epoch": 0 },
            "second": { "object_id": SB_B_ID, "control_epoch": 1, "untap_epoch": 0, "phase_epoch": 0 }
        }
    ]);

    let verified = verified_from_value(&s);
    let chars = read_characteristics(&verified, None).expect("chars");
    let ext = read_battlefield_extended(&verified, &chars).expect("extended battlefield");

    assert_eq!(ext.face_down_records[HIDDEN_ID].form, WireFaceDownForm::Disguise);
    assert!(ext.face_down_records[HIDDEN_ID].has_turn_face_up_cost);
    assert_eq!(ext.attachment_metadata[EQUIP_ID].kind, AttachmentKindWire::Reconfigure);
    assert!(ext.attachment_metadata[EQUIP_ID].remove_creature_type);
    assert_eq!(ext.player_attachments.get(AURA_ID).map(String::as_str), Some("p2"));
    assert_eq!(ext.exile_designations[EXILE_ID].kind, ExileDesignationKindWire::Foretell);
    assert_eq!(ext.soulbond_pairs.len(), 1);
    assert_eq!(
        ext.world_supertype_timestamps.get(HOST_ID).copied(),
        Some(5)
    );
    assert_eq!(ext.designations[HOST_ID].chosen_color, Some(ManaColor::Blue));
    assert_eq!(
        ext.designations[HOST_ID].chosen_creature_type.as_deref(),
        Some("Wizard")
    );
    assert_eq!(ext.designations[HOST_ID].chosen_siege_mode, Some(SiegeMode::Dragons));
    assert_eq!(classify_card_counter("shield"), Some(CounterKind::Shield));
    assert_eq!(classify_card_counter("finality"), Some(CounterKind::Finality));
    assert_eq!(classify_card_counter("stun"), Some(CounterKind::Stun));
    assert_eq!(classify_card_counter("loyalty"), Some(CounterKind::Loyalty));
    assert_eq!(classify_card_counter("defense"), Some(CounterKind::Defense));
    assert_eq!(classify_card_counter("lore"), Some(CounterKind::Lore));
    assert!(matches!(classify_card_counter("flying"), Some(CounterKind::Keyword(_))));
    assert_eq!(ext.classified_counters(HOST_ID).len(), 7);

    let mut draft = verified.draft();
    apply_extended_to_draft(&ext, &mut draft).expect("apply extended");
    let encoded = draft.encode().expect("encode extended");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen extended");
    verify_extended_round_trip(&ext, &reopened, None).expect("extended round-trip");
}

#[test]
fn extended_rejects_invalid_face_down_exile_soulbond_attachments_and_designations() {
    // 1. Cloak cannot carry a keyword turn_face_up_cost.
    let mut bad_cloak = base_state();
    bad_cloak["cards"][HIDDEN_ID]["face_down_form"] = json!("cloak");
    bad_cloak["cards"][HIDDEN_ID]["turn_face_up_cost"] = json!("1U");
    let v = verified_from_value(&bad_cloak);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("cloak cost").kind(),
        ErrorKind::InvalidData
    );

    // 2. Foretell in exile must be face down.
    let mut bad_foretell = base_state();
    bad_foretell["cards"][EXILE_ID] = json!({
        "object_id": EXILE_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "exile",
        "face_down": false,
        "exile_designation": { "actor": "p1", "kind": "foretell", "issued_own_turn": 1, "issued_turn": 2 }
    });
    let v = verified_from_value(&bad_foretell);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("foretell face up").kind(),
        ErrorKind::InvalidData
    );

    // 3. Reconfigure remove_creature_type rejected on non-Reconfigure Aura.
    let mut bad_effect = base_state();
    bad_effect["cards"][EQUIP_ID]["attachment_kind"] = json!("aura");
    bad_effect["cards"][EQUIP_ID]["attachment_effect"] = json!("remove_creature_type");
    let v = verified_from_value(&bad_effect);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("bad effect").kind(),
        ErrorKind::InvalidData
    );

    // 4. Equipment cannot attach to a player.
    let mut equip_player = base_state();
    equip_player["players"]["p2"]["attachments"] = json!([AURA_ID]);
    equip_player["cards"][AURA_ID] = json!({
        "object_id": AURA_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "battlefield",
        "attached_to": "p2",
        "attachment_kind": "equipment"
    });
    let v = verified_from_value(&equip_player);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("equip on player").kind(),
        ErrorKind::InvalidData
    );

    // 5. One-way player attachment rejected (card.attached_to without player.attachments).
    let mut one_way_player = base_state();
    one_way_player["cards"][AURA_ID] = json!({
        "object_id": AURA_ID,
        "owner": "p1",
        "controller": "p1",
        "zone": "battlefield",
        "attached_to": "p2",
        "attachment_kind": "aura"
    });
    let v = verified_from_value(&one_way_player);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("one-way player attach").kind(),
        ErrorKind::InvalidData
    );

    // 6. Phased-out creature cannot remain in a soulbond pair (CR 702.26b).
    let mut phased_sb = base_state();
    phased_sb["cards"][HOST_ID]["phased_out"] = json!(true);
    phased_sb["cards"][SB_B_ID] = json!({
        "object_id": SB_B_ID, "owner": "p1", "controller": "p1", "zone": "battlefield"
    });
    phased_sb["soulbond_pairs"] = json!([
        {
            "id": 5, "controller": "p1",
            "first": { "object_id": HOST_ID, "control_epoch": 0, "untap_epoch": 0, "phase_epoch": 0 },
            "second": { "object_id": SB_B_ID, "control_epoch": 0, "untap_epoch": 0, "phase_epoch": 0 }
        }
    ]);
    let v = verified_from_value(&phased_sb);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("phased soulbond").kind(),
        ErrorKind::InvalidData
    );

    // 7. Colorless rejected as chosen_color, and designations rejected on face-down permanents.
    let mut bad_color = base_state();
    bad_color["cards"][HOST_ID]["chosen_color"] = json!("colorless");
    let v = verified_from_value(&bad_color);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("colorless choice").kind(),
        ErrorKind::InvalidData
    );

    let mut fd_desig = base_state();
    fd_desig["cards"][HIDDEN_ID]["chosen_color"] = json!("red");
    let v = verified_from_value(&fd_desig);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("face-down designation").kind(),
        ErrorKind::InvalidData
    );

    // 8. Living Weapon and Job Select token_id rejected on plain Equipment.
    let mut bad_token = base_state();
    bad_token["cards"][EQUIP_ID]["attachment_kind"] = json!("equipment");
    bad_token["cards"][EQUIP_ID]["attached_token_id"] = json!(HOST_ID);
    let v = verified_from_value(&bad_token);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars).expect_err("token on plain equipment").kind(),
        ErrorKind::InvalidData
    );

    // 9. World supertype timestamp must be positive, <= timestamp_sequence, and on battlefield.
    for (label, card_id, stamp) in [
        ("world zero", HOST_ID, 0_u64),
        ("world future", HOST_ID, 99_u64),
        ("world off battlefield", CMDR_ID, 5_u64),
    ] {
        let mut bad_world = base_state();
        bad_world["cards"][card_id]["world_supertype_timestamp"] = json!(stamp);
        let v = verified_from_value(&bad_world);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars).expect_err(label).kind(),
            ErrorKind::InvalidData
        );
    }
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields() {
    let original = verified_from_value(&base_state());
    let chars = read_characteristics(&original, None).expect("read characteristics");
    let admitted = read_battlefield(&original, &chars).expect("read battlefield");

    let mut mutated_state = base_state();
    let host = mutated_state["cards"][HOST_ID].as_object_mut().expect("host");
    host.insert("attachments".to_owned(), json!([]));
    host.insert("acquired_control_turn_count".to_owned(), json!(0));
    let equip = mutated_state["cards"][EQUIP_ID].as_object_mut().expect("equip");
    equip.insert("attached_to".to_owned(), Value::Null);
    equip.remove("attachment_timestamp");
    let hidden = mutated_state["cards"][HIDDEN_ID].as_object_mut().expect("hidden");
    hidden.insert("face_down".to_owned(), json!(false));
    hidden.insert("revealed_to".to_owned(), json!([]));
    hidden.insert("known_to".to_owned(), json!([]));
    let cmdr = mutated_state["cards"][CMDR_ID].as_object_mut().expect("cmdr");
    cmdr.remove("commander_zone_choice_logical_id");

    let transient = verified_from_value(&mutated_state);
    let mut draft = transient.draft();
    apply_to_draft(&admitted, &mut draft).expect("restore onto transient draft");
    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen restored");
    verify_round_trip(&admitted, &reopened, None).expect("restored round-trip parity");
}

#[test]
fn rejects_non_reciprocal_attachment_and_cycle_and_bad_timestamp() {
    // One-way attached_to without reciprocal attachments
    let mut one_way = base_state();
    one_way["cards"][HOST_ID]["attachments"] = json!([]);
    let v = verified_from_value(&one_way);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("must reject").kind(),
        ErrorKind::InvalidData
    );

    // Attachment cycle between HOST_ID and EQUIP_ID
    let mut cycle = base_state();
    cycle["cards"][HOST_ID]["attached_to"] = json!(EQUIP_ID);
    cycle["cards"][EQUIP_ID]["attachments"] = json!([HOST_ID]);
    let v = verified_from_value(&cycle);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("must reject cycle").kind(),
        ErrorKind::InvalidData
    );

    // Attachment timestamp out of range
    let mut bad_stamp = base_state();
    bad_stamp["cards"][EQUIP_ID]["attachment_timestamp"] = json!(99);
    let v = verified_from_value(&bad_stamp);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("must reject stamp").kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn rejects_duplicate_and_unknown_observer_seats_and_bad_commander_zone() {
    let mut dup_seat = base_state();
    dup_seat["cards"][HIDDEN_ID]["revealed_to"] = json!(["p1", "p1"]);
    let v = verified_from_value(&dup_seat);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("dup seat").kind(),
        ErrorKind::InvalidData
    );

    let mut unknown_seat = base_state();
    unknown_seat["cards"][HIDDEN_ID]["known_to"] = json!(["p9"]);
    let v = verified_from_value(&unknown_seat);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("unknown seat").kind(),
        ErrorKind::InvalidData
    );

    let mut bad_zone = base_state();
    bad_zone["cards"][CMDR_ID]["zone"] = json!("battlefield");
    let v = verified_from_value(&bad_zone);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("wrong cmdr zone").kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn rejects_unsupported_core_gaps_explicitly() {
    // 1. soulbond_pairs
    let mut s = base_state();
    s["soulbond_pairs"] = json!([{"schema_version": 1}]);
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("soulbond").kind(),
        ErrorKind::Unsupported
    );

    // 2. continuous_effects (non-empty journal)
    let mut s = base_state();
    s["continuous_effects"] = json!([{"kind": "layer"}]);
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("continuous_effects").kind(),
        ErrorKind::Unsupported
    );

    // 3. influence_snapshot
    let mut s = base_state();
    s["influence_snapshot"] = json!({"seats": ["p1"], "radii": [1]});
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("influence").kind(),
        ErrorKind::Unsupported
    );

    // 4. world_supertype_timestamp
    let mut s = base_state();
    s["cards"][HOST_ID]["world_supertype_timestamp"] = json!(5);
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("world").kind(),
        ErrorKind::Unsupported
    );

    // 5. active_face
    let mut s = base_state();
    s["cards"][HOST_ID]["active_face"] = json!("back");
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("active_face").kind(),
        ErrorKind::Unsupported
    );

    // 6. shared_type_doors
    let mut s = base_state();
    s["cards"][HOST_ID]["shared_type_doors"] = json!({
        "schema_version": 1,
        "faces": ["Left", "Right"],
        "unlocked": ["Left"],
        "printed": true
    });
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("shared_type_doors").kind(),
        ErrorKind::Unsupported
    );

    // 7. transform_count
    let mut s = base_state();
    s["cards"][HOST_ID]["transform_count"] = json!(1);
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("transform_count").kind(),
        ErrorKind::Unsupported
    );

    // 8. phasing_record
    let mut s = base_state();
    s["cards"][HOST_ID]["phased_out"] = json!(true);
    s["cards"][HOST_ID]["phasing_record"] = json!({
        "return_seat": "p1",
        "attached_object": null,
        "attached_player": null,
        "indirect": false,
        "departed_ready": false
    });
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("phasing_record").kind(),
        ErrorKind::Unsupported
    );

    // 9. source_continuity
    let mut s = base_state();
    s["cards"][HOST_ID]["source_continuity"] = json!({
        "control_epoch": 0,
        "untap_epoch": 0,
        "phase_epoch": 0,
        "last_control_timestamp": 0,
        "last_tap_timestamp": 0,
        "last_phase_in_timestamp": 0
    });
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("source_continuity").kind(),
        ErrorKind::Unsupported
    );

    // 10. permanent_composition
    let mut s = base_state();
    s["cards"][HOST_ID]["permanent_composition"] = json!({"schema_version": 1});
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("permanent_composition").kind(),
        ErrorKind::Unsupported
    );

    // 11. Player attachment via card.attached_to
    let mut s = base_state();
    s["cards"][EQUIP_ID]["attached_to"] = json!("p2");
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("player attach").kind(),
        ErrorKind::Unsupported
    );

    // 12. Player.attachments non-empty
    let mut s = base_state();
    s["players"]["p2"]["attachments"] = json!([EQUIP_ID]);
    let v = verified_from_value(&s);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield(&v, &chars).expect_err("player attachments").kind(),
        ErrorKind::Unsupported
    );
}

#[test]
fn apply_to_draft_rolls_back_on_missing_card_id() {
    let original = verified_from_value(&base_state());
    let chars = read_characteristics(&original, None).expect("chars");
    let admitted = read_battlefield(&original, &chars).expect("battlefield");

    let mut shorter = base_state();
    shorter["cards"].as_object_mut().expect("cards").remove(EQUIP_ID);
    let target = verified_from_value(&shorter);
    let before = target.state_member("cards").expect("cards").get().to_owned();

    let mut draft = target.draft();
    let err = apply_to_draft(&admitted, &mut draft).expect_err("missing card must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(
        draft.state_member("cards").expect("cards").get(),
        before.as_str()
    );
}

#[test]
fn extended_battlefield_covers_megamorph_exile_kinds_and_player_designations() {
    let megamorph = WireFaceDownForm::parse_exact("megamorph", "form").expect("valid megamorph");
    assert_eq!(megamorph, WireFaceDownForm::Megamorph);
    assert_eq!(megamorph.as_str(), "megamorph");
    assert_eq!(megamorph.to_native_form(), Some(FaceDownForm::Megamorph));
    assert!(!megamorph.grants_ward_two());
    assert!(!megamorph.uses_printed_mana_cost());
    assert!(megamorph.allows_keyword_turn_face_up_cost());

    for (wire, expected) in [
        ("suspend", ExileDesignationKindWire::Suspend),
        ("warp", ExileDesignationKindWire::Warp),
        ("rebound", ExileDesignationKindWire::Rebound),
        ("adventure", ExileDesignationKindWire::Adventure),
    ] {
        let parsed = ExileDesignationKindWire::parse_exact(wire, "kind").expect("valid kind");
        assert_eq!(parsed, expected);
        assert_eq!(parsed.as_str(), wire);
        assert!(!parsed.expects_face_down());

        let mut s = base_state();
        s["cards"][HIDDEN_ID]["face_down_form"] = json!("megamorph");
        s["cards"][HIDDEN_ID]["turn_face_up_cost"] = json!("2G");
        s["cards"][HOST_ID]["chosen_player"] = json!("p1");
        s["cards"][HOST_ID]["chosen_opponent"] = json!("p2");
        s["cards"][EXILE_ID] = json!({
            "object_id": EXILE_ID,
            "owner": "p1",
            "controller": "p1",
            "zone": "exile",
            "face_down": false,
            "phased_out": false,
            "exile_designation": {
                "actor": "p1",
                "kind": wire,
                "issued_own_turn": 2,
                "issued_turn": 4
            },
            "attached_to": null,
            "attachments": [],
            "acquired_control_turn_count": 0,
            "revealed_to": [],
            "known_to": []
        });

        let verified = verified_from_value(&s);
        let chars = read_characteristics(&verified, None).expect("chars");
        let ext = read_battlefield_extended(&verified, &chars).expect("extended battlefield");

        assert_eq!(ext.face_down_records[HIDDEN_ID].form, WireFaceDownForm::Megamorph);
        assert!(ext.face_down_records[HIDDEN_ID].has_turn_face_up_cost);
        assert_eq!(ext.exile_designations[EXILE_ID].kind, expected);
        assert_eq!(ext.designations[HOST_ID].chosen_player.as_deref(), Some("p1"));
        assert_eq!(ext.designations[HOST_ID].chosen_opponent.as_deref(), Some("p2"));

        let mut draft = verified.draft();
        apply_extended_to_draft(&ext, &mut draft).expect("apply extended");
        let encoded = draft.encode().expect("encode extended");
        let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen extended");
        verify_extended_round_trip(&ext, &reopened, None).expect("extended round-trip");

        if expected == ExileDesignationKindWire::Suspend {
            // Verify dropped chosen_player / chosen_opponent are restored onto draft.
            let mut cleared = s.clone();
            let host = cleared["cards"][HOST_ID].as_object_mut().expect("host");
            host.remove("chosen_player");
            host.remove("chosen_opponent");
            let transient = verified_from_value(&cleared);
            let mut restored_draft = transient.draft();
            apply_extended_to_draft(&ext, &mut restored_draft).expect("restore designations");
            let restored_encoded = restored_draft.encode().expect("encode restored");
            let restored_reopened =
                test_reopen_encoded(&restored_encoded, GAME_ID).expect("cold reopen restored");
            verify_extended_round_trip(&ext, &restored_reopened, None)
                .expect("restored designations round-trip");
        }
    }

    // Annotations-only chosen_player / chosen_opponent round-trips cleanly.
    let mut annotated = base_state();
    annotated["cards"][HOST_ID]["annotations"] = json!({
        "chosen_player": "p1",
        "chosen_opponent": "p2"
    });
    let v = verified_from_value(&annotated);
    let chars = read_characteristics(&v, None).expect("chars");
    let ext = read_battlefield_extended(&v, &chars).expect("annotated designations");
    assert_eq!(ext.designations[HOST_ID].chosen_player.as_deref(), Some("p1"));
    assert_eq!(ext.designations[HOST_ID].chosen_opponent.as_deref(), Some("p2"));
    let mut draft = v.draft();
    apply_extended_to_draft(&ext, &mut draft).expect("apply annotated");
    let encoded = draft.encode().expect("encode annotated");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen annotated");
    verify_extended_round_trip(&ext, &reopened, None).expect("annotated round-trip");
}

#[test]
fn extended_rejects_invalid_megamorph_exile_kinds_and_player_designations() {
    // 1. Megamorph rejected on a face-up card.
    let mut face_up_megamorph = base_state();
    face_up_megamorph["cards"][HOST_ID]["face_down_form"] = json!("megamorph");
    let v = verified_from_value(&face_up_megamorph);
    let chars = read_characteristics(&v, None).expect("chars");
    assert_eq!(
        read_battlefield_extended(&v, &chars)
            .expect_err("megamorph face up")
            .kind(),
        ErrorKind::InvalidData
    );

    // 2. Suspend, Warp, Rebound, and Adventure must be face up and in exile.
    for kind in ["suspend", "warp", "rebound", "adventure"] {
        let mut face_down_exile = base_state();
        face_down_exile["cards"][EXILE_ID] = json!({
            "object_id": EXILE_ID,
            "owner": "p1",
            "controller": "p1",
            "zone": "exile",
            "face_down": true,
            "exile_designation": {
                "actor": "p1",
                "kind": kind,
                "issued_own_turn": 1,
                "issued_turn": 2
            },
            "known_to": ["p1"]
        });
        let v = verified_from_value(&face_down_exile);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("exile kind face down")
                .kind(),
            ErrorKind::InvalidData
        );

        let mut wrong_zone = base_state();
        wrong_zone["cards"][EXILE_ID] = json!({
            "object_id": EXILE_ID,
            "owner": "p1",
            "controller": "p1",
            "zone": "graveyard",
            "face_down": false,
            "exile_designation": {
                "actor": "p1",
                "kind": kind,
                "issued_own_turn": 1,
                "issued_turn": 2
            }
        });
        let v = verified_from_value(&wrong_zone);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("exile kind wrong zone")
                .kind(),
            ErrorKind::InvalidData
        );
    }

    // 3. Invalid chosen_player / chosen_opponent seats, conflicts, face-down, and off-battlefield.
    for field in ["chosen_player", "chosen_opponent"] {
        let mut unknown_seat = base_state();
        unknown_seat["cards"][HOST_ID][field] = json!("p9");
        let v = verified_from_value(&unknown_seat);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("unknown designation seat")
                .kind(),
            ErrorKind::InvalidData
        );

        let mut conflict = base_state();
        conflict["cards"][HOST_ID][field] = json!("p1");
        conflict["cards"][HOST_ID]["annotations"] = json!({ (field): "p2" });
        let v = verified_from_value(&conflict);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("conflicting designation annotation")
                .kind(),
            ErrorKind::InvalidData
        );

        let mut on_face_down = base_state();
        on_face_down["cards"][HIDDEN_ID][field] = json!("p1");
        let v = verified_from_value(&on_face_down);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("designation on face-down")
                .kind(),
            ErrorKind::InvalidData
        );

        let mut off_battlefield = base_state();
        off_battlefield["cards"][CMDR_ID][field] = json!("p1");
        let v = verified_from_value(&off_battlefield);
        let chars = read_characteristics(&v, None).expect("chars");
        assert_eq!(
            read_battlefield_extended(&v, &chars)
                .expect_err("designation off battlefield")
                .kind(),
            ErrorKind::InvalidData
        );
    }
}
