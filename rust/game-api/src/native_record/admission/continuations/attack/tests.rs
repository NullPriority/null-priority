#![cfg(feature = "native-game")]

//! Independent unit tests for the 15 `attack` continuation fields.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use _quorune_rules_native::game::combat::{
    AttackAssignment, AttackDeclaration, AttackRecipient, AttackedObject, AttackedPermanent,
    AttackedPermanentKind, CombatEvent, DeclaredAttack,
};
use _quorune_rules_native::game::layers::CharacteristicFacts;
use _quorune_rules_native::game::state::{ObjectId, ObjectRef, SeatId, Zone};
use serde_json::{Value, json};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_to_draft, validate_attack_apply_support, verify_attack_declaration_receipt,
    verify_attack_round_trip,
};
use super::read::{AttackContinuationInput, AttackTargetKind, read_attack_continuation};

const GAME_ID: &str = "game-attack-test-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn valid_combat_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 10,
        "turn_order": ["p1", "p2"],
        "players": {
            "p1": { "in_game": true, "life": 40 },
            "p2": { "in_game": true, "life": 40 }
        },
        "cards": {
            "atk-1": { "object_id": "atk-1", "attacking": "p2" },
            "blk-1": { "object_id": "blk-1", "blocking": "atk-1" }
        },
        "combat": {
            "attackers_declared": true,
            "blockers_declared": true,
            "had_attacking_creature": true,
            "defending_players": ["p2"],
            "blocker_cursor": 1,
            "attackers": { "atk-1": "p2" },
            "attack_target_context": {
                "atk-1": {
                    "target": "p2",
                    "kind": "player",
                    "defending_player": "p2",
                    "logical_object_id": "log-atk-1"
                }
            },
            "blockers": { "atk-1": ["blk-1"] }
        }
    })
}

fn multiplayer_combat_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 12,
        "turn_order": ["p1", "p2", "p3", "p4"],
        "players": {
            "p1": { "in_game": true, "life": 40 },
            "p2": { "in_game": true, "life": 38 },
            "p3": { "in_game": false, "life": 0 },
            "p4": { "in_game": true, "life": 40 }
        },
        "cards": {
            "atk-a": { "object_id": "atk-a", "attacking": "p2" },
            "atk-b": { "object_id": "atk-b", "attacking": "p4" }
        },
        "combat": {
            "attackers_declared": true,
            "blockers_declared": false,
            "had_attacking_creature": true,
            "defending_players": ["p2", "p3", "p4"],
            "blocker_cursor": 1,
            "attackers": { "atk-a": "p2", "atk-b": "p4" },
            "attack_target_context": {
                "atk-a": { "target": "p2", "kind": "player", "defending_player": "p2" },
                "atk-b": { "target": "p4", "kind": "player", "defending_player": "p4" }
            },
            "blockers": {}
        }
    })
}

#[test]
fn valid_combat_declaration_round_trips_and_restores_dropped_fields() {
    let source = verified_from_value(&valid_combat_state());
    let input = read_attack_continuation(&source).expect("valid combat declaration reads");
    assert!(input.had_attacking_creature);
    assert_eq!(input.blocker_cursor, 1);
    assert_eq!(
        input.attack_target_context["atk-1"].kind,
        AttackTargetKind::Player
    );

    // Drop/mutate combat and card mirror fields on a fresh draft, then restore.
    let mut mutated = valid_combat_state();
    mutated.as_object_mut().unwrap().remove("combat");
    mutated["cards"]["atk-1"]
        .as_object_mut()
        .unwrap()
        .remove("attacking");
    mutated["cards"]["blk-1"]
        .as_object_mut()
        .unwrap()
        .remove("blocking");

    let target = verified_from_value(&mutated);
    let mut draft = target.draft();
    apply_to_draft(&input, &mut draft).expect("apply_to_draft restores dropped fields");
    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen succeeds");
    verify_attack_round_trip(&input, &reopened).expect("round-trip matches input");
}

#[test]
fn departed_and_eliminated_defenders_preserve_declaration_context() {
    let mut state = multiplayer_combat_state();
    // All attackers departed after declaration, while had_attacking_creature stays true.
    state["combat"]["attackers"] = json!({});
    state["cards"] = json!({});
    state["combat"]["attack_target_context"]["atk-gone"] = json!({
        "target": "p3",
        "kind": "player",
        "defending_player": "p3",
        "logical_object_id": "log-gone"
    });

    let verified = verified_from_value(&state);
    let input = read_attack_continuation(&verified).expect("departed attacker context reads");
    assert!(input.had_attacking_creature);
    assert_eq!(
        input.participation.as_ref().unwrap().defending_players,
        vec!["p2", "p3", "p4"]
    );
    assert_eq!(
        input.attack_target_context["atk-gone"].defending_player,
        "p3"
    );
}

#[test]
fn multiplayer_targeting_and_blocker_cursor_round_trip() {
    let verified = verified_from_value(&multiplayer_combat_state());
    let input = read_attack_continuation(&verified).expect("multiplayer combat reads");
    assert_eq!(input.blocker_cursor, 1);
    assert_eq!(
        input.participation.as_ref().unwrap().defending_players,
        vec!["p2", "p3", "p4"]
    );

    let mut draft = verified.draft();
    apply_to_draft(&input, &mut draft).expect("apply multiplayer combat");
    let encoded = draft.encode().expect("encode multiplayer draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen multiplayer draft");
    verify_attack_round_trip(&input, &reopened).expect("multiplayer round-trip matches");

    // Cursor past defending_players length is rejected.
    let mut bad_cursor = multiplayer_combat_state();
    bad_cursor["combat"]["blocker_cursor"] = json!(4);
    assert_eq!(
        read_attack_continuation(&verified_from_value(&bad_cursor))
            .expect_err("cursor out of bounds must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

fn sample_attacker_facts(reference: ObjectRef) -> CharacteristicFacts {
    CharacteristicFacts {
        reference,
        zone: Zone::Battlefield,
        controller: SeatId(0),
        name: "Test Attacker".to_owned(),
        types: Vec::new(),
        subtypes: Vec::new(),
        legendary: false,
        snow: false,
        colors: Vec::new(),
        power: Some(2),
        toughness: Some(2),
        mana_value: None,
        keywords: Vec::new(),
        protection: Vec::new(),
        hexproof_from: Vec::new(),
        declaration_rules: Vec::new(),
        band_qualities: Vec::new(),
    }
}

#[test]
fn inverse_receipt_accepts_match_and_rejects_stale_incarnation() {
    let attacker_ref = ObjectRef {
        id: ObjectId(7),
        incarnation: 2,
    };
    let other_ref = ObjectRef {
        id: ObjectId(8),
        incarnation: 1,
    };
    let stale_ref = ObjectRef {
        id: ObjectId(7),
        incarnation: 1,
    };
    let assignment = AttackAssignment {
        attacker: attacker_ref,
        defender: SeatId(1),
        permanent: None,
    };
    let event = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![assignment],
        declaration: Some(AttackDeclaration {
            active: SeatId(0),
            members: vec![DeclaredAttack {
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Player(SeatId(1)),
                commander: None,
                token: None,
                equipment: Vec::new(),
            }],
        }),
    };

    let mut live_incarnations = BTreeMap::new();
    live_incarnations.insert(attacker_ref, SeatId(1));
    verify_attack_declaration_receipt(&event, &[assignment], &live_incarnations)
        .expect("matching incarnation receipt passes");

    // Absent declaration must fail closed.
    let missing_decl = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![assignment],
        declaration: None,
    };
    assert_eq!(
        verify_attack_declaration_receipt(&missing_decl, &[assignment], &live_incarnations)
            .expect_err("absent declaration must fail closed")
            .kind(),
        ErrorKind::InvalidData
    );

    // Mismatched member attacker identity must fail closed.
    let wrong_member = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![assignment],
        declaration: Some(AttackDeclaration {
            active: SeatId(0),
            members: vec![DeclaredAttack {
                facts: sample_attacker_facts(other_ref),
                recipient: AttackRecipient::Player(SeatId(1)),
                commander: None,
                token: None,
                equipment: Vec::new(),
            }],
        }),
    };
    assert_eq!(
        verify_attack_declaration_receipt(&wrong_member, &[assignment], &live_incarnations)
            .expect_err("mismatched declaration attacker must fail closed")
            .kind(),
        ErrorKind::InvalidData
    );

    // AttackRecipient::Object matching and mismatching permanent.
    let pw_perm = AttackedPermanent {
        object: ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        },
        kind: AttackedPermanentKind::Planeswalker,
    };
    let obj_assignment = AttackAssignment {
        attacker: attacker_ref,
        defender: SeatId(1),
        permanent: Some(pw_perm),
    };
    let obj_event = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![obj_assignment],
        declaration: Some(AttackDeclaration {
            active: SeatId(0),
            members: vec![DeclaredAttack {
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Object(AttackedObject {
                    permanent: pw_perm,
                    defending_player: SeatId(1),
                }),
                commander: None,
                token: None,
                equipment: Vec::new(),
            }],
        }),
    };
    verify_attack_declaration_receipt(&obj_event, &[obj_assignment], &live_incarnations)
        .expect("matching object recipient receipt passes");

    let mut stale_incarnations = BTreeMap::new();
    stale_incarnations.insert(stale_ref, SeatId(1));
    assert_eq!(
        verify_attack_declaration_receipt(&event, &[assignment], &stale_incarnations)
            .expect_err("stale incarnation must fail closed")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn accepts_neutral_stock_empty_detached_blocker_ids() {
    let mut neutral = valid_combat_state();
    neutral["combat"]["blocker_cursor"] = json!(0);
    neutral["combat"]["detached_blocker_ids"] = json!([]);
    let input = read_attack_continuation(&verified_from_value(&neutral))
        .expect("empty detached_blocker_ids must read");
    validate_attack_apply_support(&input)
        .expect("neutral stock empty detached_blocker_ids must be accepted");
}

#[test]
fn rejects_detached_blocker_null_unsorted_and_declared_player_attacks_malformed() {
    // Explicit null for detached_blocker_ids is rejected.
    let mut null_detached = valid_combat_state();
    null_detached["combat"]["detached_blocker_ids"] = Value::Null;
    assert_eq!(
        read_attack_continuation(&verified_from_value(&null_detached))
            .expect_err("explicit null detached_blocker_ids must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Unsorted detached_blocker_ids is rejected.
    let mut unsorted = valid_combat_state();
    unsorted["combat"]["detached_blocker_ids"] = json!(["blk-9", "blk-2"]);
    assert_eq!(
        read_attack_continuation(&verified_from_value(&unsorted))
            .expect_err("unsorted detached_blocker_ids must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Unsorted declared_player_attacks.players is rejected.
    let mut bad_fact = valid_combat_state();
    bad_fact["combat"]["declared_player_attacks"] = json!({
        "schema_version": 1,
        "players": ["p3", "p2"]
    });
    assert_eq!(
        read_attack_continuation(&verified_from_value(&bad_fact))
            .expect_err("unsorted declared_player_attacks must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Unknown schema_version for declared_player_attacks returns Unsupported.
    let mut bad_schema = valid_combat_state();
    bad_schema["combat"]["declared_player_attacks"] = json!({
        "schema_version": 2,
        "players": ["p2"]
    });
    assert_eq!(
        read_attack_continuation(&verified_from_value(&bad_schema))
            .expect_err("unsupported declared_player_attacks schema must fail")
            .kind(),
        ErrorKind::Unsupported
    );
}

#[test]
fn explicit_unsupported_rejections_for_rules_runtime_gaps() {
    let cases: Vec<(&str, Value)> = vec![
        ("battle_target", {
            let mut s = valid_combat_state();
            s["cards"]["battle-1"] = json!({ "object_id": "battle-1", "battle_protector": "p2" });
            s["combat"]["attackers"] = json!({ "atk-1": "battle-1" });
            s["combat"]["attack_target_context"]["atk-1"] = json!({
                "target": "battle-1",
                "kind": "battle",
                "defending_player": "p2"
            });
            s["cards"]["atk-1"]["attacking"] = json!("battle-1");
            s
        }),
        ("planeswalker_target", {
            let mut s = valid_combat_state();
            s["combat"]["attackers"] = json!({ "atk-1": "pw-1" });
            s["combat"]["attack_target_context"]["atk-1"] = json!({
                "target": "pw-1",
                "kind": "planeswalker",
                "defending_player": "p2"
            });
            s["cards"]["atk-1"]["attacking"] = json!("pw-1");
            s
        }),
        ("declared_player_attacks", {
            let mut s = valid_combat_state();
            s["combat"]["declared_player_attacks"] = json!({
                "schema_version": 1,
                "players": ["p2"]
            });
            s
        }),
        ("detached_blocker_ids", {
            let mut s = valid_combat_state();
            s["combat"]["detached_blocker_ids"] = json!(["blk-1"]);
            s
        }),
        ("last_attacks", {
            let mut s = valid_combat_state();
            s["combat"]["last_attacks"] = json!({
                "atk-1": {
                    "attacker": "atk-1",
                    "target": "p2",
                    "kind": "player",
                    "defending_player": "p2"
                }
            });
            s
        }),
        ("full_defending_players", multiplayer_combat_state()),
        ("nonzero_blocker_cursor", valid_combat_state()),
    ];

    for (label, value) in cases {
        let input = read_attack_continuation(&verified_from_value(&value))
            .unwrap_or_else(|e| panic!("case {label} should read strictly: {e}"));
        assert_eq!(
            validate_attack_apply_support(&input)
                .expect_err(&format!("case {label} must return Unsupported"))
                .kind(),
            ErrorKind::Unsupported,
            "case={label}"
        );
    }
}

#[test]
fn rollback_on_error_leaves_draft_unchanged() {
    let base = verified_from_value(&valid_combat_state());
    let original_hash = base.state_hash().to_owned();
    let mut input: AttackContinuationInput =
        read_attack_continuation(&base).expect("valid baseline reads");
    // Violate CR 508.8 invariant: had_attacking_creature=true with attackers_declared=false.
    input.participation.as_mut().unwrap().attackers_declared = false;

    let mut draft = base.draft();
    assert_eq!(
        apply_to_draft(&input, &mut draft)
            .expect_err("invalid invariant must fail")
            .kind(),
        ErrorKind::InvalidData
    );
    let encoded = draft.encode().expect("draft remains encodable");
    assert_eq!(encoded.state_hash, original_hash);
}
