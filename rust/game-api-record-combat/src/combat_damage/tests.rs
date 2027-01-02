//! Focused unit tests for the 12 `combat_damage` continuation fields plus
//! CR 510 damage assignment across creatures/PW/Battle/players,
//! first-strike/double-strike, trample+deathtouch+indestructible, lifelink,
//! infect, wither, toxic, commander damage tracking, and face-down privacy.

use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;

use _np_rules_native::game::combat::compute_damage_outcome_for_recipient;
use _np_rules_native::game::events::DamageTarget;
use _np_rules_native::game::state::{
    CommanderDesignationId, ObjectId, ObjectRef, PhysicalCardId, SeatId,
};
use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_cohort1::combat::read::{ParticipantIncarnation, VerifiedBand};
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_to_draft, apply_validated_damage_to_draft, check_runtime_support,
    verify_combat_damage_round_trip,
};
use super::read::{
    BlockerLethalState, CombatDamageContinuationInput, ContinuousObjectIdentityWire,
    DamageRecipientFlags, DamageSourceTraitsWire, RawDamageAssignmentRow,
    VerifiedBlockingRequirement, compute_damage_outcome, parse_damage_assignment_row,
    read_combat_damage_continuation, redact_face_down_damage_row, remaining_creature_lethal,
    source_deals_damage_in_step, validate_cr510_assignment_batch, validate_damage_privacy,
    validate_trample_assignment,
};

const GAME_ID: &str = "game-combat-damage-test-001";

fn verified_from_combat(combat: Value) -> VerifiedCheckpoint {
    let state = json!({
        "game_id": GAME_ID,
        "revision": 1,
        "combat": combat,
    });
    let text = serde_json::to_string(&state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

#[test]
fn first_strike_and_ordinary_second_step_round_trip() {
    // Stock ordinary-only unsplit damage step: (0, false), initialized.
    let ordinary_unsplit = verified_from_combat(json!({
        "damage_sequence_id": "CD1",
        "damage_step_index": 0,
        "damage_step_initialized": true,
        "first_strike_step": false,
        "ordinary_second_damage_combatants": [],
        "damage_assignments": []
    }));
    let parsed_unsplit =
        read_combat_damage_continuation(&ordinary_unsplit).expect("read ordinary unsplit");
    assert_eq!(parsed_unsplit.damage_sequence_id.as_deref(), Some("CD1"));
    assert_eq!(parsed_unsplit.damage_step_index, 0);
    assert!(parsed_unsplit.damage_step_initialized);
    assert!(!parsed_unsplit.first_strike_step);
    check_runtime_support(&parsed_unsplit)
        .expect("populated CD sequence id at ordinary unsplit step must be supported");

    // Step participation truth table for first-strike / double-strike / ordinary.
    assert!(source_deals_damage_in_step(false, false, false, 0, false));
    assert!(source_deals_damage_in_step(true, false, false, 0, true));
    assert!(source_deals_damage_in_step(false, true, false, 0, true));
    assert!(!source_deals_damage_in_step(false, false, true, 0, true));
    assert!(!source_deals_damage_in_step(true, false, false, 1, true));
    assert!(source_deals_damage_in_step(false, true, false, 1, true));
    assert!(source_deals_damage_in_step(false, false, true, 1, true));

    // Stock first-strike step: (0, true), initialized.
    let first_strike = verified_from_combat(json!({
        "damage_sequence_id": "CD7",
        "damage_step_index": 0,
        "damage_step_initialized": true,
        "first_strike_step": true,
        "ordinary_second_damage_combatants": ["obj-plain"],
        "damage_assignments": [
            {"source": "obj-fs", "target": "p2", "amount": 2}
        ]
    }));
    let parsed_fs = read_combat_damage_continuation(&first_strike).expect("read first strike");
    assert_eq!(parsed_fs.damage_sequence_id.as_deref(), Some("CD7"));
    assert_eq!(parsed_fs.damage_step_index, 0);
    assert!(parsed_fs.damage_step_initialized);
    assert!(parsed_fs.first_strike_step);
    assert_eq!(
        parsed_fs.ordinary_second_damage_combatants,
        vec!["obj-plain".to_owned()]
    );
    assert_eq!(parsed_fs.damage_assignments.len(), 1);

    let mut draft = first_strike.draft();
    apply_to_draft(&parsed_fs, &mut draft).expect("apply first strike");
    let encoded = draft.encode().expect("encode first strike");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen first strike");
    verify_combat_damage_round_trip(&parsed_fs, &reopened).expect("verify first strike");

    // Stock ordinary step following first strike: (1, true), initialized.
    let second_step = verified_from_combat(json!({
        "damage_sequence_id": "CD7",
        "damage_step_index": 1,
        "damage_step_initialized": true,
        "first_strike_step": true,
        "ordinary_second_damage_combatants": ["obj-plain"],
        "damage_assignments": [
            {"source": "obj-plain", "target": "p2", "amount": 3},
            {"source": "obj-ds", "target": "p2", "amount": 2}
        ]
    }));
    let parsed_second =
        read_combat_damage_continuation(&second_step).expect("read ordinary second step");
    assert_eq!(
        parsed_second.damage_sequence_id,
        parsed_fs.damage_sequence_id
    );
    assert_eq!(parsed_second.damage_step_index, 1);
    assert!(parsed_second.damage_step_initialized);
    assert!(parsed_second.first_strike_step);
    assert_eq!(parsed_second.damage_assignments.len(), 2);

    let mut draft2 = second_step.draft();
    apply_to_draft(&parsed_second, &mut draft2).expect("apply ordinary second");
    let encoded2 = draft2.encode().expect("encode ordinary second");
    let reopened2 = test_reopen_encoded(&encoded2, GAME_ID).expect("cold reopen ordinary second");
    verify_combat_damage_round_trip(&parsed_second, &reopened2).expect("verify ordinary second");
}

#[test]
fn cr510_keywords_trample_deathtouch_indestructible_and_commander_damage() {
    // Lethal thresholds: deathtouch caps at 1; marked damage subtracts cleanly.
    assert_eq!(remaining_creature_lethal(5, 0, false), 5);
    assert_eq!(remaining_creature_lethal(5, 2, false), 3);
    assert_eq!(remaining_creature_lethal(5, 0, true), 1);
    assert_eq!(remaining_creature_lethal(5, 5, true), 0);

    // Trample + deathtouch + indestructible blocker: still only 1 lethal required to trample over!
    let blockers = [BlockerLethalState {
        object_id: "blk-ind",
        toughness: 8,
        marked_damage: 0,
        indestructible: true,
        assigned_with_deathtouch: true,
    }];
    let assigned_ok = BTreeMap::from([("blk-ind".to_owned(), 1_u32)]);
    validate_trample_assignment(&blockers, 4, &assigned_ok)
        .expect("1 deathtouch damage to indestructible 8/8 allows trample spillover");
    let assigned_short = BTreeMap::from([("blk-ind".to_owned(), 0_u32)]);
    assert_eq!(
        validate_trample_assignment(&blockers, 4, &assigned_short)
            .expect_err("0 damage cannot trample over blocker")
            .kind(),
        ErrorKind::InvalidData
    );

    // Without deathtouch, 4 damage to an indestructible 8/8 is insufficient to trample.
    let no_dt_blockers = [BlockerLethalState {
        object_id: "blk-ind",
        toughness: 8,
        marked_damage: 0,
        indestructible: true,
        assigned_with_deathtouch: false,
    }];
    let assigned_4 = BTreeMap::from([("blk-ind".to_owned(), 4_u32)]);
    assert_eq!(
        validate_trample_assignment(&no_dt_blockers, 1, &assigned_4)
            .expect_err("non-deathtouch short of toughness cannot trample")
            .kind(),
        ErrorKind::InvalidData
    );

    // Player outcome with lifelink + infect + toxic + commander damage (CR 903.10a).
    let traits = DamageSourceTraitsWire {
        deathtouch: true,
        trample: true,
        lifelink: true,
        infect: true,
        wither: false,
        toxic: 2,
        commander_designation: Some("cmdr-77".to_owned()),
    };
    let to_player = compute_damage_outcome(&traits, DamageRecipientFlags::PLAYER, 3, false, true);
    assert_eq!(to_player.life_loss, 0);
    assert_eq!(to_player.poison_counters, 5);
    assert_eq!(to_player.lifelink_gain, 3);
    assert_eq!(to_player.commander_damage, Some(("cmdr-77".to_owned(), 3)));
    let cmdr_id = CommanderDesignationId(PhysicalCardId(77));
    let native_player = compute_damage_outcome_for_recipient(
        traits.to_native_traits(Some(cmdr_id)),
        DamageTarget::Player(SeatId(1)),
        DamageRecipientFlags::PLAYER.to_native_recipient_kind(),
        3,
        true,
    );
    assert!(to_player.matches_native_breakdown(&native_player));

    // Creature outcome with infect/wither applies -1/-1 counters (indestructible does NOT block).
    let to_creature =
        compute_damage_outcome(&traits, DamageRecipientFlags::CREATURE, 3, true, true);
    assert_eq!(to_creature.minus_one_counters, 3);
    assert_eq!(to_creature.marked_damage, 0);
    assert!(!to_creature.indestructible_prevents_destruction);
    assert_eq!(to_creature.lifelink_gain, 3);
    let obj_target = DamageTarget::Object(ObjectRef {
        id: ObjectId(9),
        incarnation: 1,
    });
    let native_creature = compute_damage_outcome_for_recipient(
        traits.to_native_traits(Some(cmdr_id)),
        obj_target,
        DamageRecipientFlags::CREATURE.to_native_recipient_kind(),
        3,
        true,
    );
    assert!(to_creature.matches_native_breakdown(&native_creature));

    // Ordinary deathtouch creature hit vs indestructible sets indestructible_prevents_destruction.
    let ordinary_dt = DamageSourceTraitsWire {
        deathtouch: true,
        lifelink: true,
        ..DamageSourceTraitsWire::default()
    };
    let blocked_ind =
        compute_damage_outcome(&ordinary_dt, DamageRecipientFlags::CREATURE, 2, true, true);
    assert_eq!(blocked_ind.marked_damage, 2);
    assert!(blocked_ind.deathtouch_mark);
    assert!(blocked_ind.indestructible_prevents_destruction);

    // Planeswalker & Battle outcomes remove loyalty / defense counters even with wither.
    let wither = DamageSourceTraitsWire {
        wither: true,
        ..DamageSourceTraitsWire::default()
    };
    let to_pw = compute_damage_outcome(&wither, DamageRecipientFlags::PLANESWALKER, 4, false, true);
    assert_eq!(to_pw.loyalty_counters_removed, 4);
    assert_eq!(to_pw.minus_one_counters, 0);
    let native_pw = compute_damage_outcome_for_recipient(
        wither.to_native_traits(None),
        obj_target,
        DamageRecipientFlags::PLANESWALKER.to_native_recipient_kind(),
        4,
        true,
    );
    assert!(to_pw.matches_native_breakdown(&native_pw));
    let to_battle = compute_damage_outcome(&wither, DamageRecipientFlags::BATTLE, 3, false, true);
    assert_eq!(to_battle.defense_counters_removed, 3);
    assert_eq!(to_battle.minus_one_counters, 0);
    let native_battle = compute_damage_outcome_for_recipient(
        wither.to_native_traits(None),
        obj_target,
        DamageRecipientFlags::BATTLE.to_native_recipient_kind(),
        3,
        true,
    );
    assert!(to_battle.matches_native_breakdown(&native_battle));

    // Batch validation enforces exact power assignment and unique (source, target).
    let row = RawDamageAssignmentRow {
        entries: BTreeMap::from([
            ("source".to_owned(), "\"atk-1\"".to_owned()),
            ("target".to_owned(), "\"p2\"".to_owned()),
            ("amount".to_owned(), "5".to_owned()),
            ("target_kind".to_owned(), "\"player\"".to_owned()),
            ("lifelink".to_owned(), "true".to_owned()),
            ("toxic".to_owned(), "1".to_owned()),
        ]),
    };
    let parsed = parse_damage_assignment_row(&row, "row")
        .expect("parse row")
        .expect("structured row");
    validate_cr510_assignment_batch(
        std::slice::from_ref(&parsed),
        &BTreeMap::from([("atk-1".to_owned(), 5_u32)]),
    )
    .expect("exact power assignment passes");
    assert_eq!(
        validate_cr510_assignment_batch(
            std::slice::from_ref(&parsed),
            &BTreeMap::from([("atk-1".to_owned(), 4_u32)]),
        )
        .expect_err("over-assigned power must fail")
        .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn face_down_combatants_conceal_hidden_traits_and_reject_secret_keys() {
    let input = CombatDamageContinuationInput {
        damage_step_index: 0,
        damage_step_initialized: true,
        damage_assignments: vec![RawDamageAssignmentRow {
            entries: BTreeMap::from([
                ("source".to_owned(), "\"morph-1\"".to_owned()),
                ("target".to_owned(), "\"p2\"".to_owned()),
                ("amount".to_owned(), "2".to_owned()),
                ("deathtouch".to_owned(), "true".to_owned()),
            ]),
        }],
        ..CombatDamageContinuationInput::default()
    };
    let concealed = BTreeSet::from(["morph-1".to_owned()]);
    validate_damage_privacy(&input, &concealed).expect("no secret identity keys");

    let parsed = parse_damage_assignment_row(&input.damage_assignments[0], "row")
        .expect("parse")
        .expect("row");
    let visible_to = BTreeMap::from([("morph-1".to_owned(), BTreeSet::from(["p1".to_owned()]))]);

    // Opponent (p2) must NOT see hidden traits of face-down attacker morph-1.
    let opp_view = redact_face_down_damage_row(&parsed, &concealed, Some("p2"), &visible_to);
    assert!(opp_view.source_concealed);
    assert!(opp_view.visible_traits.is_none());

    // Controller (p1) MAY see hidden traits of their own face-down attacker.
    let owner_view = redact_face_down_damage_row(&parsed, &concealed, Some("p1"), &visible_to);
    assert!(!owner_view.source_concealed);
    assert!(owner_view.visible_traits.as_ref().is_some_and(|t| t.deathtouch));

    // Secret printed_name embedded inside damage row for a face-down combatant fails closed.
    let mut leaked = input.clone();
    leaked.damage_assignments[0]
        .entries
        .insert("printed_name".to_owned(), "\"Secret Angel\"".to_owned());
    let base = verified_from_combat(json!({
        "damage_step_index": 0,
        "damage_step_initialized": false,
        "first_strike_step": false,
        "ordinary_second_damage_combatants": [],
        "damage_assignments": []
    }));
    let before = base.state_member("combat").expect("combat").get().to_owned();
    let mut draft = base.draft();
    assert_eq!(
        apply_validated_damage_to_draft(&leaked, &concealed, &mut draft)
            .expect_err("leaked secret key must fail")
            .kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(
        draft.state_member("combat").expect("combat").get(),
        before
    );
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields() {
    let source = verified_from_combat(json!({
        "damage_sequence_id": "CD12",
        "damage_step_index": 0,
        "damage_step_initialized": true,
        "first_strike_step": false,
        "ordinary_second_damage_combatants": [],
        "damage_assignments": [
            {"source": "obj-1", "target": "p2", "amount": 4}
        ],
        "no_combat_damage_attackers": ["log-a", "log-b"],
        "blocking_requirements": [
            {
                "schema_version": 1,
                "requirement_id": "req-1",
                "attacker": {"object_id": "obj-1", "logical_object_id": "log-1"},
                "blocker": {"object_id": "obj-2", "logical_object_id": "log-2"}
            },
            {
                "schema_version": 2,
                "requirement_id": "req-2",
                "attacker": {"object_id": "obj-3", "logical_object_id": "log-3"},
                "blocker": null
            }
        ],
        "attack_bands": [
            {
                "members": [
                    {"object_id": "obj-1", "logical_object_id": "log-1"},
                    {"object_id": "obj-4", "logical_object_id": "log-4"}
                ]
            }
        ],
        "attack_requirements": [
            {"object_id": "obj-1", "logical_object_id": "log-1"}
        ],
        "required_attackers": ["obj-1"],
        "required_attacker_identities": ["log-1"]
    }));
    let expected = read_combat_damage_continuation(&source).expect("read full combat_damage");

    let mutated = verified_from_combat(json!({
        "damage_step_index": 0,
        "damage_step_initialized": false,
        "first_strike_step": false,
        "ordinary_second_damage_combatants": [],
        "damage_assignments": [],
        "attackers_declared": true
    }));
    let mut draft = mutated.draft();
    apply_to_draft(&expected, &mut draft).expect("restore dropped/mutated fields");
    let encoded = draft.encode().expect("encode restored draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen restored draft");

    verify_combat_damage_round_trip(&expected, &reopened).expect("verify restored round trip");
    let combat_json: Value =
        serde_json::from_str(reopened.state_member("combat").expect("combat present").get())
            .expect("parse combat");
    assert_eq!(combat_json["attackers_declared"], json!(true));
}

#[test]
fn unsupported_core_features_fail_closed() {
    let cases: Vec<(&str, CombatDamageContinuationInput)> = vec![
        (
            "no_combat_damage_attackers",
            CombatDamageContinuationInput {
                no_combat_damage_attackers: vec!["log-1".to_owned()],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "blocking_requirements",
            CombatDamageContinuationInput {
                blocking_requirements: vec![VerifiedBlockingRequirement {
                    schema_version: 2,
                    requirement_id: "req-1".to_owned(),
                    attacker: ContinuousObjectIdentityWire {
                        object_id: "obj-1".to_owned(),
                        logical_object_id: "log-1".to_owned(),
                    },
                    blocker: None,
                }],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "attack_bands",
            CombatDamageContinuationInput {
                attack_bands: vec![VerifiedBand {
                    members: vec![ParticipantIncarnation {
                        object_id: "obj-1".to_owned(),
                        logical_object_id: "log-1".to_owned(),
                    }],
                }],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "attack_requirements",
            CombatDamageContinuationInput {
                attack_requirements: vec![ContinuousObjectIdentityWire {
                    object_id: "obj-1".to_owned(),
                    logical_object_id: "log-1".to_owned(),
                }],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "required_attackers",
            CombatDamageContinuationInput {
                required_attackers: vec!["obj-1".to_owned()],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "required_attacker_identities",
            CombatDamageContinuationInput {
                required_attacker_identities: vec!["log-1".to_owned()],
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "non_cd_damage_sequence_id",
            CombatDamageContinuationInput {
                damage_sequence_id: Some("SEQ1".to_owned()),
                ..CombatDamageContinuationInput::default()
            },
        ),
        (
            "damage_assignments",
            CombatDamageContinuationInput {
                damage_assignments: vec![RawDamageAssignmentRow {
                    entries: BTreeMap::from([("amount".to_owned(), "2".to_owned())]),
                }],
                ..CombatDamageContinuationInput::default()
            },
        ),
    ];

    for (label, input) in cases {
        let err = check_runtime_support(&input)
            .expect_err(&format!("{label} must be rejected as Unsupported"));
        assert_eq!(err.kind(), ErrorKind::Unsupported, "case={label}");
    }
}

#[test]
fn rejects_malformed_schemas_and_unsorted_lists() {
    let invalid_cases = [
        json!({
            "damage_step_index": 2,
            "damage_step_initialized": true,
            "first_strike_step": false
        }),
        json!({
            "damage_step_index": 1,
            "damage_step_initialized": true,
            "first_strike_step": false
        }),
        json!({
            "damage_step_index": 0,
            "damage_step_initialized": true,
            "first_strike_step": false,
            "ordinary_second_damage_combatants": ["obj-1"]
        }),
        json!({
            "damage_step_index": 0,
            "damage_step_initialized": false,
            "ordinary_second_damage_combatants": ["obj-1"]
        }),
        json!({
            "damage_step_index": 0,
            "damage_step_initialized": true,
            "first_strike_step": true,
            "ordinary_second_damage_combatants": ["obj-1", "obj-1"]
        }),
        json!({
            "no_combat_damage_attackers": ["log-b", "log-a"]
        }),
        json!({
            "required_attackers": ["obj-1", "obj-1"]
        }),
        json!({
            "required_attacker_identities": ["log-2", "log-1"]
        }),
        json!({
            "blocking_requirements": [
                {
                    "schema_version": 2,
                    "requirement_id": "req-1",
                    "attacker": {"object_id": "obj-1", "logical_object_id": "log-1"},
                    "blocker": {"object_id": "obj-2", "logical_object_id": "log-2"}
                }
            ]
        }),
        json!({
            "blocking_requirements": [
                {
                    "schema_version": 1,
                    "requirement_id": "req-1",
                    "attacker": {"object_id": "obj-1", "logical_object_id": "log-1"},
                    "blocker": {"object_id": "obj-1", "logical_object_id": "log-1"}
                }
            ]
        }),
        json!({
            "blocking_requirements": [
                {
                    "schema_version": 2,
                    "requirement_id": "dup",
                    "attacker": {"object_id": "obj-1", "logical_object_id": "log-1"},
                    "blocker": null
                },
                {
                    "schema_version": 2,
                    "requirement_id": "dup",
                    "attacker": {"object_id": "obj-2", "logical_object_id": "log-2"},
                    "blocker": null
                }
            ]
        }),
        json!({
            "attack_bands": [
                {
                    "members": [
                        {"object_id": "obj-2", "logical_object_id": "log-2"},
                        {"object_id": "obj-1", "logical_object_id": "log-1"}
                    ]
                }
            ]
        }),
        json!({
            "attack_bands": [
                {
                    "members": [
                        {"object_id": "obj-1", "logical_object_id": "log-1"}
                    ]
                },
                {
                    "members": [
                        {"object_id": "obj-1", "logical_object_id": "log-1"}
                    ]
                }
            ]
        }),
        json!({
            "damage_step_index": null
        }),
        json!({
            "damage_step_initialized": "true"
        }),
    ];

    for (idx, combat) in invalid_cases.into_iter().enumerate() {
        let verified = verified_from_combat(combat);
        let err = read_combat_damage_continuation(&verified)
            .expect_err(&format!("invalid case {idx} must fail"));
        assert_eq!(err.kind(), ErrorKind::InvalidData, "case={idx}");
    }
}

#[test]
fn apply_to_draft_rolls_back_on_invalid_input() {
    let base = verified_from_combat(json!({
        "damage_sequence_id": "CD3",
        "damage_step_index": 0,
        "damage_step_initialized": true,
        "first_strike_step": true,
        "ordinary_second_damage_combatants": ["obj-plain"],
        "damage_assignments": []
    }));
    let original_raw = base
        .state_member("combat")
        .expect("combat member present")
        .get()
        .to_owned();

    let invalid = CombatDamageContinuationInput {
        damage_step_index: 1,
        damage_step_initialized: true,
        first_strike_step: false,
        ..CombatDamageContinuationInput::default()
    };

    let mut draft = base.draft();
    let err = apply_to_draft(&invalid, &mut draft).expect_err("invalid input must fail");
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(
        draft
            .state_member("combat")
            .expect("combat member preserved")
            .get(),
        original_raw
    );
}
