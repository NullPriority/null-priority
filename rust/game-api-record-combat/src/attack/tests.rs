#![cfg(feature = "native-game")]

//! Independent unit tests for the `attack` continuation fields, including:
//! - Dual-role `Planeswalker` / `Battle` targets and canonical option IDs
//! - `AttackTax` obligations
//! - `Goad` designations and CR 701.38b obligation rules
//! - `Exalted` (alone-attacker) and required-attacker obligations
//! - Attack bands (CR 702.22c)
//! - Eliminated defending players (CR 800.4a)
//! - Inverse receipt verification with `CharacteristicFacts` (`mana_value: None`)
//! - Negative, stale incarnation, rollback-on-error, and cold-reopen round-trips

use std::collections::BTreeMap;
use std::io::ErrorKind;

use _np_rules_native::game::combat::restrictions::AttackTaxScope;
use _np_rules_native::game::combat::{
    AttackAssignment, AttackDeclaration, AttackRecipient, AttackedObject, AttackedPermanent,
    AttackedPermanentKind, CombatEvent, DeclaredAttack,
};
use _np_rules_native::game::layers::CharacteristicFacts;
use _np_rules_native::game::state::{ObjectId, ObjectRef, SeatId, Zone};
use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_to_draft, validate_attack_apply_support, verify_attack_declaration_receipt,
    verify_attack_round_trip,
};
use super::read::{
    AttackContinuationInput, AttackTargetKind, AttackTaxScopeWire,
    decode_attack_target_option_id, encode_attack_target_option_id, evaluate_attack_obligations,
    goad_obligation_satisfied, read_attack_continuation,
};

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
    assert!(input.is_alone_attacker("atk-1"));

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
    assert!(input.is_player_eliminated("p3"));
    assert_eq!(input.eliminated_defending_players(), vec!["p3"]);
    assert!(!input.has_eliminated_live_target());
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
fn live_attacker_targeting_eliminated_defender_is_filtered_and_rejected_on_apply() {
    let mut state = multiplayer_combat_state();
    state["cards"]["atk-c"] = json!({ "object_id": "atk-c", "attacking": "p3" });
    state["combat"]["attackers"]["atk-c"] = json!("p3");
    state["combat"]["attack_target_context"]["atk-c"] = json!({
        "target": "p3",
        "kind": "player",
        "defending_player": "p3"
    });

    let input = read_attack_continuation(&verified_from_value(&state))
        .expect("mid-combat elimination reads strictly");
    assert!(input.has_eliminated_live_target());
    assert_eq!(
        input.live_active_attackers(),
        vec![("atk-a", "p2"), ("atk-b", "p4")]
    );
    assert_eq!(
        validate_attack_apply_support(&input)
            .expect_err("eliminated live defender must fail apply")
            .kind(),
        ErrorKind::Unsupported
    );
}

#[test]
fn dual_role_planeswalker_and_battle_targets_disambiguate_and_round_trip() {
    let mut state = multiplayer_combat_state();
    state["cards"]["dual-1"] = json!({ "object_id": "dual-1", "battle_protector": "p4" });
    state["cards"]["atk-a"]["attacking"] = json!("dual-1");
    state["cards"]["atk-b"]["attacking"] = json!("dual-1");
    state["combat"]["attackers"] = json!({ "atk-a": "dual-1", "atk-b": "dual-1" });
    state["combat"]["attack_target_context"] = json!({
        "atk-a": { "target": "dual-1", "kind": "planeswalker", "defending_player": "p2" },
        "atk-b": { "target": "dual-1", "kind": "battle", "defending_player": "p4" }
    });

    let verified = verified_from_value(&state);
    let input = read_attack_continuation(&verified).expect("dual-role target reads");
    assert_eq!(input.dual_role_attack_targets(), ["dual-1"].into_iter().collect());

    let mut draft = verified.draft();
    apply_to_draft(&input, &mut draft).expect("apply dual-role");
    let encoded = draft.encode().expect("encode dual-role");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen dual-role");
    verify_attack_round_trip(&input, &reopened).expect("dual-role round-trips");

    // Canonical option ID round-trip for Planeswalker and Battle on the same ObjectRef.
    let dual_ref = ObjectRef {
        id: ObjectId(42),
        incarnation: 3,
    };
    let pw_opt =
        encode_attack_target_option_id(dual_ref, AttackTargetKind::Planeswalker).expect("pw id");
    let battle_opt =
        encode_attack_target_option_id(dual_ref, AttackTargetKind::Battle).expect("battle id");
    assert_ne!(pw_opt, battle_opt);
    assert_eq!(
        decode_attack_target_option_id(&pw_opt),
        Some((dual_ref, AttackTargetKind::Planeswalker))
    );
    assert_eq!(
        decode_attack_target_option_id(&battle_opt),
        Some((dual_ref, AttackTargetKind::Battle))
    );
    assert_eq!(encode_attack_target_option_id(dual_ref, AttackTargetKind::Player), None);

    // Wrong Battle protector must fail closed.
    let mut bad_protector = state.clone();
    bad_protector["combat"]["attack_target_context"]["atk-b"]["defending_player"] = json!("p2");
    assert_eq!(
        read_attack_continuation(&verified_from_value(&bad_protector))
            .expect_err("wrong battle protector must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn attack_taxes_goad_exalted_obligations_and_bands_round_trip() {
    let mut state = multiplayer_combat_state();
    state["combat"]["blocker_cursor"] = json!(0);
    state["combat"]["attack_taxes"] = json!([
        {
            "source": "prison-1",
            "defender": "p2",
            "mana_generic": 2,
            "paid": true,
            "exempt_attacker_ids": ["atk-b"],
            "scope": "player_or_planeswalker"
        }
    ]);
    state["combat"]["exalted_count"] = json!(2);
    state["combat"]["required_attackers"] = json!(["atk-a"]);
    state["combat"]["attack_bands"] = json!([
        {
            "members": [
                { "object_id": "atk-a", "logical_object_id": "log-a" },
                { "object_id": "atk-b", "logical_object_id": "log-b" }
            ]
        }
    ]);
    state["cards"]["atk-b"]["attacking"] = json!("p2");
    state["combat"]["attackers"]["atk-b"] = json!("p2");
    state["combat"]["attack_target_context"]["atk-b"] =
        json!({ "target": "p2", "kind": "player", "defending_player": "p2" });
    state["cards"]["atk-a"]["goad_designations"] = json!([
        { "goader": "p4", "expiry": { "kind": "next_turn", "turns_begun": 3 }, "created_event": 9 }
    ]);

    let verified = verified_from_value(&state);
    let input = read_attack_continuation(&verified).expect("extended attack state reads");
    assert_eq!(input.attack_taxes.len(), 1);
    let tax_scope = input.attack_taxes[0].scope.expect("scope parsed");
    assert_eq!(tax_scope, AttackTaxScopeWire::PlayerOrPlaneswalker);
    assert_eq!(
        tax_scope.to_native_scope(),
        AttackTaxScope::PlayerOrPlaneswalker
    );
    assert_eq!(
        AttackTaxScopeWire::from_native_scope(AttackTaxScope::PlayerOnly),
        AttackTaxScopeWire::PlayerOnly
    );
    assert_eq!(
        AttackTaxScopeWire::from_native_scope(AttackTaxScope::PlayerOrPlaneswalkerOrBattle),
        AttackTaxScopeWire::PlayerOrPlaneswalkerOrBattle
    );
    assert!(tax_scope.covers_target_kind(AttackTargetKind::Player));
    assert!(tax_scope.covers_target_kind(AttackTargetKind::Planeswalker));
    assert!(!tax_scope.covers_target_kind(AttackTargetKind::Battle));
    assert_eq!(input.exalted_count, Some(2));
    assert_eq!(input.required_attackers, vec!["atk-a"]);
    assert_eq!(input.card_goads["atk-a"].len(), 1);
    assert!(!input.is_alone_attacker("atk-a"));

    // CR 701.38b: atk-a is goaded by p4 and attacking p2 (alive non-goader) -> valid!
    evaluate_attack_obligations(
        &input,
        &["atk-a".to_owned()],
        &["p2".to_owned(), "p3".to_owned(), "p4".to_owned()],
    )
    .expect("goad and required obligations satisfied");

    // Attacking a Battle does NOT satisfy goad when an ungoaded player is legal.
    assert!(!goad_obligation_satisfied(
        &["p4"],
        AttackTargetKind::Battle,
        "p2",
        &["p2", "p4"]
    ));
    assert!(goad_obligation_satisfied(
        &["p4"],
        AttackTargetKind::Player,
        "p2",
        &["p2", "p4"]
    ));

    let mut draft = verified.draft();
    apply_to_draft(&input, &mut draft).expect("apply extended attack");
    let encoded = draft.encode().expect("encode extended attack");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen extended attack");
    verify_attack_round_trip(&input, &reopened).expect("extended attack round-trips");

    // Band members targeting different players must fail closed (CR 702.22c).
    let mut split_band = state.clone();
    split_band["cards"]["atk-b"]["attacking"] = json!("p4");
    split_band["combat"]["attackers"]["atk-b"] = json!("p4");
    split_band["combat"]["attack_target_context"]["atk-b"] =
        json!({ "target": "p4", "kind": "player", "defending_player": "p4" });
    assert_eq!(
        read_attack_continuation(&verified_from_value(&split_band))
            .expect_err("band members with mismatched targets must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Unsorted goad designations must fail closed.
    let mut unsorted_goad = state.clone();
    unsorted_goad["cards"]["atk-a"]["goad_designations"] = json!([
        { "goader": "p4", "expiry": { "kind": "rest_of_game" } },
        { "goader": "p2", "expiry": { "kind": "rest_of_game" } }
    ]);
    assert_eq!(
        read_attack_continuation(&verified_from_value(&unsorted_goad))
            .expect_err("unsorted goad designations must fail")
            .kind(),
        ErrorKind::InvalidData
    );

    // Invalid attack tax scope must fail closed.
    let mut bad_scope = state.clone();
    bad_scope["combat"]["attack_taxes"][0]["scope"] = json!("battle_only");
    assert_eq!(
        read_attack_continuation(&verified_from_value(&bad_scope))
            .expect_err("invalid attack tax scope must fail")
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn planeswalker_only_attack_tax_scope_round_trips_and_covers_only_planeswalkers() {
    let mut state = multiplayer_combat_state();
    state["combat"]["blocker_cursor"] = json!(0);
    state["combat"]["attack_taxes"] = json!([
        {
            "source": "onakke-1",
            "defender": "p2",
            "mana_generic": 1,
            "scope": "planeswalker_only"
        }
    ]);

    let verified = verified_from_value(&state);
    let input = read_attack_continuation(&verified).expect("planeswalker_only attack tax reads");
    let tax_scope = input.attack_taxes[0].scope.expect("scope parsed");
    assert_eq!(tax_scope, AttackTaxScopeWire::PlaneswalkerOnly);
    assert_eq!(
        AttackTaxScopeWire::parse_exact("planeswalker_only", "scope").expect("parse_exact"),
        AttackTaxScopeWire::PlaneswalkerOnly
    );
    assert_eq!(
        tax_scope.to_native_scope(),
        AttackTaxScope::PlaneswalkerOnly
    );
    assert_eq!(
        AttackTaxScopeWire::from_native_scope(AttackTaxScope::PlaneswalkerOnly),
        AttackTaxScopeWire::PlaneswalkerOnly
    );
    assert_eq!(
        serde_json::to_value(tax_scope).expect("serialize scope"),
        json!("planeswalker_only")
    );
    assert_eq!(
        serde_json::from_value::<AttackTaxScopeWire>(json!("planeswalker_only"))
            .expect("deserialize scope"),
        AttackTaxScopeWire::PlaneswalkerOnly
    );
    assert!(tax_scope.covers_target_kind(AttackTargetKind::Planeswalker));
    assert!(!tax_scope.covers_target_kind(AttackTargetKind::Player));
    assert!(!tax_scope.covers_target_kind(AttackTargetKind::Battle));

    let mut draft = verified.draft();
    apply_to_draft(&input, &mut draft).expect("apply planeswalker_only tax");
    let encoded = draft.encode().expect("encode planeswalker_only tax");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen planeswalker_only tax");
    verify_attack_round_trip(&input, &reopened).expect("planeswalker_only tax round-trips");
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
        all_creature_types: false,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        colors: Vec::new(),
        power: Some(2),
        toughness: Some(2),
        mana_value: None,
        keywords: Vec::new(),
        protection: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        toxic_value: 0,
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
                attached_attack_sources: Vec::new(),
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Player(SeatId(1)),
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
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

    // Mismatched declaration active seat must fail closed.
    let wrong_active = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![assignment],
        declaration: Some(AttackDeclaration {
            active: SeatId(1),
            members: vec![DeclaredAttack {
                attached_attack_sources: Vec::new(),
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Player(SeatId(1)),
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            }],
        }),
    };
    assert_eq!(
        verify_attack_declaration_receipt(&wrong_active, &[assignment], &live_incarnations)
            .expect_err("mismatched active seat must fail closed")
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
                attached_attack_sources: Vec::new(),
                facts: sample_attacker_facts(other_ref),
                recipient: AttackRecipient::Player(SeatId(1)),
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            }],
        }),
    };
    assert_eq!(
        verify_attack_declaration_receipt(&wrong_member, &[assignment], &live_incarnations)
            .expect_err("mismatched declaration attacker must fail closed")
            .kind(),
        ErrorKind::InvalidData
    );

    // AttackRecipient::Object matching for both Planeswalker and Battle.
    let pw_perm = AttackedPermanent {
        object: ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        },
        kind: AttackedPermanentKind::Planeswalker,
    };
    let battle_perm = AttackedPermanent {
        object: ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        },
        kind: AttackedPermanentKind::Battle,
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
                attached_attack_sources: Vec::new(),
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Object(AttackedObject {
                    permanent: pw_perm,
                    defending_player: SeatId(1),
                }),
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            }],
        }),
    };
    verify_attack_declaration_receipt(&obj_event, &[obj_assignment], &live_incarnations)
        .expect("matching object recipient receipt passes");

    let battle_assignment = AttackAssignment {
        attacker: attacker_ref,
        defender: SeatId(2),
        permanent: Some(battle_perm),
    };
    let battle_event = CombatEvent::AttackersDeclared {
        player: SeatId(0),
        attackers: vec![battle_assignment],
        declaration: Some(AttackDeclaration {
            active: SeatId(0),
            members: vec![DeclaredAttack {
                attached_attack_sources: Vec::new(),
                facts: sample_attacker_facts(attacker_ref),
                recipient: AttackRecipient::Object(AttackedObject {
                    permanent: battle_perm,
                    defending_player: SeatId(2),
                }),
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            }],
        }),
    };
    let mut battle_incarnations = BTreeMap::new();
    battle_incarnations.insert(attacker_ref, SeatId(2));
    verify_attack_declaration_receipt(&battle_event, &[battle_assignment], &battle_incarnations)
        .expect("matching battle recipient receipt passes");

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
        ("attack_taxes", {
            let mut s = valid_combat_state();
            s["combat"]["blocker_cursor"] = json!(0);
            s["combat"]["attack_taxes"] = json!([
                { "source": "tax-1", "defender": "p2", "mana_generic": 2 }
            ]);
            s
        }),
        ("card_goads", {
            let mut s = valid_combat_state();
            s["combat"]["blocker_cursor"] = json!(0);
            s["cards"]["atk-1"]["goad_designations"] = json!([
                { "goader": "p2", "expiry": { "kind": "rest_of_game" } }
            ]);
            s
        }),
        ("exalted_count", {
            let mut s = valid_combat_state();
            s["combat"]["blocker_cursor"] = json!(0);
            s["combat"]["exalted_count"] = json!(1);
            s
        }),
        ("required_attackers", {
            let mut s = valid_combat_state();
            s["combat"]["blocker_cursor"] = json!(0);
            s["combat"]["required_attackers"] = json!(["atk-1"]);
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
