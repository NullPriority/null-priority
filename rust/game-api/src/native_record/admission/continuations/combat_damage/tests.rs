//! Focused unit tests for the 12 `combat_damage` continuation fields.

use std::collections::BTreeMap;
use std::io::ErrorKind;

use serde_json::{Value, json};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::combat::read::{ParticipantIncarnation, VerifiedBand};
use crate::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{apply_to_draft, check_runtime_support, verify_combat_damage_round_trip};
use super::read::{
    CombatDamageContinuationInput, ContinuousObjectIdentityWire, RawDamageAssignmentRow,
    VerifiedBlockingRequirement, read_combat_damage_continuation,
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
