use std::io::ErrorKind;

use serde_json::{Value, json};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::characteristics::read::read_characteristics;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::*;
use super::read::*;

const GAME_ID: &str = "game-battlefield-test-001";
const HOST_ID: &str = "10000000-0000-5000-8000-000000000001";
const EQUIP_ID: &str = "10000000-0000-5000-8000-000000000002";
const HIDDEN_ID: &str = "10000000-0000-5000-8000-000000000003";
const CMDR_ID: &str = "10000000-0000-5000-8000-000000000004";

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
        admitted.commander_zone_pending.get(CMDR_ID).map(String::as_str),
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
