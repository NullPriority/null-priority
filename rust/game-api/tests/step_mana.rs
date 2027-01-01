use null_priority_game_api::{
    CommandEnvelope, GameRecordDirectory, JournalUpdate, PreparedPriorityPass, PriorityControl,
    PriorityDecisions, PriorityIssue, RecordUpdate, ScheduledStepEntry, StepManaBoundary,
    prepare_step_mana,
};
use null_priority_game_api::{StepEntryPreparation, prepare_step_entry};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs};

#[derive(Deserialize)]
struct Fixture {
    name: String,
    boundary: StepManaBoundary,
    players: Vec<(String, Value)>,
    retained_colors: BTreeMap<String, Vec<String>>,
    expected: Option<Value>,
}

#[test]
fn native_mana_expiration_matches_the_pinned_pools_and_trace() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_STEP_MANA_FIXTURES") else {
        return;
    };
    let fixtures: Vec<Fixture> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert!(!fixtures.is_empty());
    for fixture in fixtures {
        let unchanged = fixture.players.clone();
        let result = prepare_step_mana(
            &fixture.boundary,
            &fixture.players,
            &fixture.retained_colors,
        );
        match fixture.expected {
            Some(expected) => assert_eq!(
                serde_json::to_value(
                    result.unwrap_or_else(|err| panic!("{}: {err}", fixture.name))
                )
                .unwrap(),
                expected,
                "{}",
                fixture.name
            ),
            None => assert!(result.is_err(), "{}", fixture.name),
        }
        assert_eq!(
            fixture.players, unchanged,
            "A staged mana boundary modified its input"
        );
    }
}

#[test]
fn the_final_pass_prepares_mana_loss_before_step_entry() {
    assert_pass_sequence(
        "precombat_main",
        "main",
        3,
        ("combat", "beginning_combat"),
        false,
    );
    assert_pass_sequence(
        "combat",
        "end_combat",
        8,
        ("postcombat_main", "main"),
        false,
    );
    assert_pass_sequence("combat", "end_combat", 8, ("postcombat_main", "main"), true);
}

fn assert_pass_sequence(
    phase: &str,
    step: &str,
    phase_index: u64,
    expected_step: (&str, &str),
    skip_extra_combat: bool,
) {
    let root = tempfile::tempdir().unwrap();
    let game_id = "game-boundary";
    let directory = root.path().join(game_id);
    fs::create_dir(&directory).unwrap();
    let control = PriorityControl {
        actor_in_game: true,
        controller: None,
    };
    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "B",
            revision: 7,
            allowed_actions: vec!["pass".into()],
            payload: serde_json::value::to_raw_value(
                &json!({"legal":{"actions":[{"id":"pass","action":"pass"}]}}),
            )
            .unwrap(),
            control,
        })
        .unwrap();
    let mut state = json!({
        "game_id":game_id,"revision":7,"event_sequence":9,"turn_sequence":3,"active_player":"A","phase_index":phase_index,
        "phase":phase,"step":step,"turn_order":["A","B"],"priority_player":"B","priority_passes":["A"],
        "players":{"A":{"in_game":true,"mana_pool":{"R":2,"U":1},"stats":{"retain_red_through_turn":3}},
                   "B":{"in_game":true,"mana_pool":{"G":1},"stats":{"reversible_mana_activations":[{}]}}},
        "cards":{"c1":{"object_id":"c1","ref":"p1","attacking":"B","blocking":null}},
        "combat":{"attackers":{"c1":"B"},"blockers":{},"defending_players":["B"]},
        "stack":[],"events":[],"capabilities":{},"pending_decision":decisions.pending(),"ref_counters":{"decision":1},
    });
    if skip_extra_combat {
        state["combat"]["damage_step_index"] = json!(1);
        state["extra_combat_phases"] = json!(1);
        state["scheduled_turn_skips"] = json!([{"grant_id":"skip-combat","player":"A",
            "spec":{"boundary":"combat","scope":"next","count":1},"turn_sequence":null}]);
    }
    let hash: String =
        ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(&state).unwrap())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
    fs::write(
        directory.join("manifest.json"),
        json!({"schema_version":3,"game_id":game_id,"final_state_hash":hash}).to_string(),
    )
    .unwrap();
    fs::write(
        directory.join("checkpoint.json"),
        json!({
            "schema_version":3,"kind":"authoritative-checkpoint","state_hash":hash,"state":state
        })
        .to_string(),
    )
    .unwrap();
    let store = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let before = store.read_verified_checkpoint().unwrap();
    let token = decisions.grant_for("pilot:B", control).unwrap().token;
    let request = CommandEnvelope::decode(
        json!({"protocol_version":"3.0","game_id":game_id,
        "command_id":"last-pass","decision_id":"D1","expected_view_revision":7,"capability":token,
        "action_id":"pass","choices":{}})
        .to_string()
        .as_bytes(),
    )
    .unwrap();
    let passed =
        PreparedPriorityPass::prepare(&before, &decisions, "pilot:B", &request, control).unwrap();
    let continued = passed
        .continue_round(0, |_| panic!("the round has ended"))
        .unwrap();
    let draft = passed
        .prepare_step_boundary(&before, &continued, &BTreeMap::new())
        .unwrap();
    assert!(matches!(
        draft.turn.entry,
        ScheduledStepEntry::Enter {
            phase: next_phase,
            step: next_step,
            carry_held_triggers: true
        } if (next_phase, next_step) == if skip_extra_combat { ("combat", "beginning_combat") } else { expected_step }
    ));
    assert_eq!(
        draft
            .mana
            .events
            .iter()
            .map(|event| event.id)
            .collect::<Vec<_>>(),
        [12, 13]
    );
    assert_eq!(draft.mana.events[0].details["lost"], json!({"U":1}));
    assert_eq!(draft.mana.events[1].details["lost"], json!({"G":1}));
    assert_eq!(draft.mana.players[0].1["mana_pool"]["R"], 2);
    assert!(
        draft.mana.players[1].1["stats"]
            .get("reversible_mana_activations")
            .is_none()
    );
    if step == "end_combat" {
        let combat = draft.combat_end.as_ref().unwrap();
        assert_eq!(combat.event.id, 14);
        assert_eq!(combat.event.code, "combat.end");
        assert_eq!(combat.event.changed_objects, ["c1"]);
    } else {
        assert!(draft.combat_end.is_none());
    }
    let mut checkpoint = before.draft();
    draft.apply(&before, &mut checkpoint).unwrap();
    let staged: Value = serde_json::from_slice(&checkpoint.encode().unwrap().bytes).unwrap();
    let state = &staged["state"];
    assert_eq!(state["revision"], 8);
    assert_eq!(state["phase"], phase);
    assert_eq!(state["step"], step);
    assert_eq!(
        state["phase_index"],
        if skip_extra_combat {
            4
        } else {
            phase_index + 1
        }
    );
    assert_eq!(state["priority_player"], Value::Null);
    assert_eq!(state["priority_passes"], json!([]));
    assert_eq!(state["pending_decision"], Value::Null);
    assert_eq!(state["players"]["A"]["mana_pool"]["R"], 2);
    if step == "end_combat" {
        assert_eq!(state["cards"]["c1"]["attacking"], Value::Null);
        assert_eq!(state["event_sequence"], 14);
    } else {
        assert_eq!(state["event_sequence"], 13);
    }
    if skip_extra_combat {
        let StepEntryPreparation::Skipped { events } =
            prepare_step_entry(&before, &mut checkpoint, &[], None).unwrap()
        else {
            panic!("the next combat is skipped")
        };
        assert_eq!(events[0].id, 15);
        assert_eq!(events[0].code, "turn.skip.applied");
        let advanced: Value = serde_json::from_slice(&checkpoint.encode().unwrap().bytes).unwrap();
        assert_eq!(advanced["state"]["combat"]["attackers"], json!({}));
        assert_eq!(advanced["state"]["combat"]["damage_step_index"], 0);
    }
    let StepEntryPreparation::Enter(prepared) =
        prepare_step_entry(&before, &mut checkpoint, &[], None).unwrap()
    else {
        panic!("the selected step has no replacement effects");
    };
    let entered = prepared.apply(&mut checkpoint).unwrap();
    let event = entered.finish(&mut checkpoint).unwrap();
    assert_eq!(event.code, "step.begin");
    assert_eq!((event.phase.as_str(), event.step.as_str()), expected_step);
    assert_eq!(
        event.id,
        if skip_extra_combat {
            16
        } else if step == "end_combat" {
            15
        } else {
            14
        }
    );
    assert_eq!(store.read_verified_checkpoint().unwrap().revision(), 7);
}

fn boundary(phase: &str, step: &str, turn_sequence: u64, seats: &[&str]) -> StepManaBoundary {
    StepManaBoundary {
        phase: phase.into(),
        step: step.into(),
        turn_sequence,
        revision: 1,
        event_sequence: 10,
        active_player: Some(seats[0].into()),
        turn_order: seats.iter().map(|s| (*s).into()).collect(),
        reason: "step or phase ended".into(),
    }
}

#[test]
fn snow_provenance_treasure_and_retention_drain_on_step_transitions() {
    // Ordinary snow lot drains completely at step transition.
    let players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"G": 1, "C": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"G": 1, "C": 1}, "snow": true, "restriction": null}
                ]
            }
        }),
    )];
    let drained = prepare_step_mana(&boundary("precombat_main", "main", 2, &["A"]), &players, &BTreeMap::new())
        .unwrap();
    assert_eq!(drained.players[0].1["mana_pool"], json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0}));
    assert!(drained.players[0].1["stats"].get("mana_provenance_v1").is_none());
    assert_eq!(drained.events.len(), 1);
    assert_eq!(drained.events[0].details["lost"], json!({"C": 1, "G": 1}));

    // End-of-combat snow retention survives combat steps, drains at end_combat.
    let combat_players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"R": 2, "U": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"R": 2}, "snow": true, "restriction": null, "retention": "end_of_combat"}
                ]
            }
        }),
    )];
    let mid_combat = prepare_step_mana(
        &boundary("combat", "declare_attackers", 2, &["A"]),
        &combat_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(mid_combat.players[0].1["mana_pool"]["R"], 2);
    assert_eq!(mid_combat.players[0].1["mana_pool"]["U"], 0);
    assert_eq!(mid_combat.events[0].details["lost"], json!({"U": 1}));
    let end_combat = prepare_step_mana(
        &boundary("combat", "end_combat", 2, &["A"]),
        &combat_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(end_combat.players[0].1["mana_pool"]["R"], 0);
    assert!(end_combat.players[0].1["stats"].get("mana_provenance_v1").is_none());

    // End-of-turn retention survives non-cleanup steps and drains at cleanup.
    let eot_players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"G": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"G": 1}, "snow": true, "restriction": null, "retention": "end_of_turn"}
                ]
            }
        }),
    )];
    let kept = prepare_step_mana(
        &boundary("ending", "end_step", 2, &["A"]),
        &eot_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(kept.players[0].1["mana_pool"]["G"], 1);
    assert!(kept.events.is_empty());
    let cleanup = prepare_step_mana(
        &boundary("ending", "cleanup", 2, &["A"]),
        &eot_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(cleanup.players[0].1["mana_pool"]["G"], 0);
    assert_eq!(cleanup.events[0].details["lost"], json!({"G": 1}));

    // Treasure and bound restricted lots clear restricted_mana unless color is retained.
    let restriction = "mana-spend-rule-v2|chosen_creature|dragon";
    let restricted_players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"R": 1, "G": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"R": 1}, "snow": false, "restriction": restriction, "treasure": true}
                ],
                "restricted_mana": {
                    "mana-spend-rule-v2|chosen_creature|dragon": {"R": 1}
                }
            }
        }),
    )];
    let cleared = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &restricted_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(cleared.players[0].1["mana_pool"]["R"], 0);
    assert!(cleared.players[0].1["stats"].get("restricted_mana").is_none());
    let retained = BTreeMap::from([("A".to_owned(), vec!["R".to_owned()])]);
    let preserved = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &restricted_players,
        &retained,
    )
    .unwrap();
    assert_eq!(preserved.players[0].1["mana_pool"]["R"], 1);
    assert_eq!(preserved.players[0].1["mana_pool"]["G"], 0);
    assert_eq!(
        preserved.players[0].1["stats"]["restricted_mana"],
        json!({"mana-spend-rule-v2|chosen_creature|dragon": {"R": 1}})
    );

    // retain_red_through_turn expires on wrong turn or cleanup; legacy key lasts until cleanup.
    let red_players = vec![
        (
            "A".into(),
            json!({"mana_pool": {"R": 2}, "stats": {"retain_red_through_turn": 2}}),
        ),
        (
            "B".into(),
            json!({"mana_pool": {"R": 1}, "stats": {"retain_red_mana_until_cleanup": 1}}),
        ),
    ];
    let wrong_turn = prepare_step_mana(
        &boundary("precombat_main", "main", 3, &["A", "B"]),
        &red_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(wrong_turn.players[0].1["mana_pool"]["R"], 0);
    assert!(wrong_turn.players[0].1["stats"].get("retain_red_through_turn").is_none());
    assert_eq!(wrong_turn.players[1].1["mana_pool"]["R"], 1);
    let at_cleanup = prepare_step_mana(
        &boundary("ending", "cleanup", 2, &["A", "B"]),
        &red_players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(at_cleanup.players[0].1["mana_pool"]["R"], 0);
    assert_eq!(at_cleanup.players[1].1["mana_pool"]["R"], 0);
}

#[test]
fn step_mana_rejects_invalid_provenance_and_preserves_inputs() {
    let valid_b = boundary("precombat_main", "main", 1, &["A", "B"]);
    let bad_cases = vec![
        (
            vec![
                ("A".into(), json!({"mana_pool": {"G": 1}})),
                ("A".into(), json!({"mana_pool": {"G": 1}})),
            ],
            BTreeMap::new(),
        ),
        (
            vec![("A".into(), json!({"mana_pool": {"G": 1}}))],
            BTreeMap::from([("Z".to_owned(), vec!["G".to_owned()])]),
        ),
        (
            vec![("A".into(), json!({"mana_pool": {"Q": 1}}))],
            BTreeMap::new(),
        ),
        (
            vec![("A".into(), json!({"mana_pool": {"G": -1}}))],
            BTreeMap::new(),
        ),
        (
            vec![(
                "A".into(),
                json!({
                    "mana_pool": {"G": 1},
                    "stats": {
                        "mana_provenance_v1": [
                            {"bundle": {"G": 1}, "snow": false, "restriction": null}
                        ]
                    }
                }),
            )],
            BTreeMap::new(),
        ),
        (
            vec![(
                "A".into(),
                json!({
                    "mana_pool": {"G": 1},
                    "stats": {
                        "mana_provenance_v1": [
                            {"bundle": {"G": 2}, "snow": true, "restriction": null}
                        ]
                    }
                }),
            )],
            BTreeMap::new(),
        ),
        (
            vec![(
                "A".into(),
                json!({
                    "mana_pool": {"R": 1},
                    "stats": {
                        "mana_provenance_v1": [
                            {"bundle": {"R": 1}, "snow": false, "restriction": "mana-spend-rule-v2|chosen_creature|not_a_subtype"}
                        ],
                        "restricted_mana": {
                            "mana-spend-rule-v2|chosen_creature|not_a_subtype": {"R": 1}
                        }
                    }
                }),
            )],
            BTreeMap::new(),
        ),
        (
            vec![(
                "A".into(),
                json!({
                    "mana_pool": {"R": 1},
                    "stats": {
                        "mana_provenance_v1": [
                            {"bundle": {"R": 1}, "snow": false, "restriction": "mana-spend-rule-v2|chosen_creature|dragon"}
                        ]
                    }
                }),
            )],
            BTreeMap::new(),
        ),
    ];
    for (players, retained) in bad_cases {
        let before = players.clone();
        assert!(prepare_step_mana(&valid_b, &players, &retained).is_err());
        assert_eq!(players, before);
    }
}

#[test]
fn step_mana_four_player_drain_orders_events_and_clears_undo_for_empty_pools() {
    let players = vec![
        ("A".into(), json!({"mana_pool": {"W": 2}})),
        ("B".into(), json!({"mana_pool": {}, "stats": {"reversible_mana_activations": [{}]}})),
        ("C".into(), json!({"mana_pool": {"B": 1, "C": 3}})),
        ("D".into(), json!({"mana_pool": {}})),
    ];
    let change = prepare_step_mana(
        &boundary("precombat_main", "main", 4, &["A", "B", "C", "D"]),
        &players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(change.event_sequence, 12);
    assert_eq!(change.events.len(), 2);
    assert_eq!(change.events[0].actor.as_deref(), Some("A"));
    assert_eq!(change.events[0].id, 11);
    assert_eq!(change.events[1].actor.as_deref(), Some("C"));
    assert_eq!(change.events[1].id, 12);
    assert_eq!(
        change.events[0].visibility,
        ["A", "B", "C", "D", "arbiter", "analyst", "spectator"]
    );
    assert!(
        change.players[1].1["stats"]
            .get("reversible_mana_activations")
            .is_none()
    );
}

#[cfg(feature = "native-game")]
#[test]
fn native_attached_land_riders_and_mana_self_damage_validation() {
    use _np_rules_native::game::artifacts::{
        ActivationRequirements,
        activation_requirements::AttachmentActivation,
        mana_rider::{ImmediateManaRider, ManaRiderSubject},
    };

    assert!(
        ImmediateManaRider::AttachedLand {
            fixed_bundle: [0, 0, 0, 0, 1, 0],
            snow_amount: 0,
            subject: ManaRiderSubject::Land,
            basic_only: false,
        }
        .validate()
        .is_ok()
    );
    assert!(
        ImmediateManaRider::AttachedLand {
            fixed_bundle: [0; 6],
            snow_amount: 0,
            subject: ManaRiderSubject::Land,
            basic_only: false,
        }
        .validate()
        .is_err()
    );
    assert!(
        ImmediateManaRider::AttachedChosenColor {
            subject: ManaRiderSubject::Land,
            amount: 1,
            include_colorless: false,
            snow_amount: 0,
            basic_only: false,
        }
        .validate()
        .is_ok()
    );
    assert!(
        ImmediateManaRider::AttachedChosenColor {
            subject: ManaRiderSubject::Forest,
            amount: 0,
            include_colorless: false,
            snow_amount: 0,
            basic_only: false,
        }
        .validate()
        .is_err()
    );

    let pain_mana = ActivationRequirements {
        class_level_equals: None,
        mana_self_damage: Some(1),
        ..ActivationRequirements::default()
    };
    assert!(pain_mana.requires_v6());
    assert!(pain_mana.validate().is_ok());

    let zero_damage = ActivationRequirements {
        class_level_equals: None,
        mana_self_damage: Some(0),
        ..ActivationRequirements::default()
    };
    assert!(zero_damage.validate().is_err());

    let attach_with_damage = ActivationRequirements {
        class_level_equals: None,
        attachment: Some(AttachmentActivation::Equip),
        mana_self_damage: Some(1),
        ..ActivationRequirements::default()
    };
    assert!(attach_with_damage.validate().is_err());
}

fn sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn unchanged_journals<'a>() -> [JournalUpdate<'a>; 4] {
    [
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
        JournalUpdate::Unchanged,
    ]
}

#[test]
fn restricted_mana_spending_retention_legacy_and_rejections() {
    let scry_rule = r#"mana-cast-commander-scry-v1|["A","B","C"]"#;
    let counter_rule = r#"mana-cast-commander-entry-counters-v1|["A","B","C"]"#;
    let monocolor_rule = "mana-spend-rule-v2|chosen_monocolored_spell|R";
    let dragon_rule = "mana-spend-rule-v2|chosen_creature|dragon";
    let fixed_rule = "mana-spend-rule-v2|creature_entry_counter";

    // Bound rules, fixed rules, and commander source bindings drain cleanly
    // when unretained and keep matching compatibility summaries when retained.
    let players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"R": 2, "G": 1, "U": 1, "W": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"R": 1}, "snow": false, "restriction": monocolor_rule},
                    {"bundle": {"R": 1}, "snow": false, "restriction": dragon_rule},
                    {"bundle": {"G": 1}, "snow": false, "restriction": fixed_rule},
                    {"bundle": {"U": 1}, "snow": false, "restriction": scry_rule},
                    {"bundle": {"W": 1}, "snow": false, "restriction": counter_rule}
                ],
                "restricted_mana": {
                    monocolor_rule: {"R": 1},
                    dragon_rule: {"R": 1},
                    fixed_rule: {"G": 1},
                    scry_rule: {"U": 1},
                    counter_rule: {"W": 1}
                }
            }
        }),
    )];
    let drained = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &players,
        &BTreeMap::new(),
    )
    .unwrap();
    assert_eq!(
        drained.players[0].1["mana_pool"],
        json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0})
    );
    assert!(drained.players[0].1["stats"].get("mana_provenance_v1").is_none());
    assert!(drained.players[0].1["stats"].get("restricted_mana").is_none());

    let retain_r_u = BTreeMap::from([("A".to_owned(), vec!["R".to_owned(), "U".to_owned()])]);
    let retained = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &players,
        &retain_r_u,
    )
    .unwrap();
    assert_eq!(
        retained.players[0].1["mana_pool"],
        json!({"W":0,"U":1,"B":0,"R":2,"G":0,"C":0})
    );
    assert_eq!(
        retained.players[0].1["stats"]["restricted_mana"],
        json!({
            dragon_rule: {"R": 1},
            monocolor_rule: {"R": 1},
            scry_rule: {"U": 1}
        })
    );
    assert_eq!(
        retained.players[0].1["stats"]["mana_provenance_v1"]
            .as_array()
            .unwrap()
            .len(),
        3
    );

    // Legacy restricted_mana without mana_provenance_v1 drains when unretained
    // and synthesizes provenance when retained.
    let legacy = vec![(
        "A".into(),
        json!({
            "mana_pool": {"R": 1, "B": 1},
            "stats": {
                "restricted_mana": {
                    dragon_rule: {"R": 1}
                }
            }
        }),
    )];
    let legacy_drained = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &legacy,
        &BTreeMap::new(),
    )
    .unwrap();
    assert!(legacy_drained.players[0].1["stats"].get("restricted_mana").is_none());
    assert!(legacy_drained.players[0].1["stats"].get("mana_provenance_v1").is_none());
    let legacy_kept = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &legacy,
        &BTreeMap::from([("A".to_owned(), vec!["R".to_owned()])]),
    )
    .unwrap();
    assert_eq!(
        legacy_kept.players[0].1["mana_pool"],
        json!({"W":0,"U":0,"B":0,"R":1,"G":0,"C":0})
    );
    assert_eq!(
        legacy_kept.players[0].1["stats"]["restricted_mana"],
        json!({dragon_rule: {"R": 1}})
    );
    assert_eq!(
        legacy_kept.players[0].1["stats"]["mana_provenance_v1"],
        json!([{"bundle": {"R": 1}, "snow": false, "restriction": dragon_rule}])
    );

    // Reject stale summaries, malformed restrictions, and overspent pools without mutation.
    let valid_b = boundary("precombat_main", "main", 2, &["A"]);
    let invalid_cases = vec![
        // Stale restricted_mana compatibility summary.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"R": 2},
                "stats": {
                    "mana_provenance_v1": [
                        {"bundle": {"R": 1}, "snow": false, "restriction": dragon_rule}
                    ],
                    "restricted_mana": {dragon_rule: {"R": 2}}
                }
            }),
        )],
        // Bound rule missing choice.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"R": 1},
                "stats": {"restricted_mana": {"mana-spend-rule-v2|chosen_creature": {"R": 1}}}
            }),
        )],
        // Fixed rule carrying an unexpected choice.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"R": 1},
                "stats": {"restricted_mana": {"mana-spend-rule-v2|dragon_cast_life_gain|dragon": {"R": 1}}}
            }),
        )],
        // Colorless is invalid for chosen_monocolored_spell.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"C": 1},
                "stats": {"restricted_mana": {"mana-spend-rule-v2|chosen_monocolored_spell|C": {"C": 1}}}
            }),
        )],
        // Non-canonical JSON whitespace in commander source binding.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"U": 1},
                "stats": {"restricted_mana": {r#"mana-cast-commander-scry-v1|["A", "B", "C"]"#: {"U": 1}}}
            }),
        )],
        // Empty field in commander source binding.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"U": 1},
                "stats": {"restricted_mana": {r#"mana-cast-commander-scry-v1|["","B","C"]"#: {"U": 1}}}
            }),
        )],
        // Leading whitespace in commander source binding.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"U": 1},
                "stats": {"restricted_mana": {r#"mana-cast-commander-scry-v1|[" A","B","C"]"#: {"U": 1}}}
            }),
        )],
        // Restricted mana exceeds authoritative pool.
        vec![(
            "A".into(),
            json!({
                "mana_pool": {"R": 1},
                "stats": {"restricted_mana": {dragon_rule: {"R": 2}}}
            }),
        )],
    ];
    for case in invalid_cases {
        let before = case.clone();
        assert!(prepare_step_mana(&valid_b, &case, &BTreeMap::new()).is_err());
        assert_eq!(case, before);
    }
}

#[test]
fn snow_mana_funding_and_source_selection() {
    use _np_rules_native::mana_search::{
        Demand, Mode, Source, select_mana_sources, unrestricted_snow_payment,
    };

    // After fixed G=1, surplus is W=1, U=1, G=1, C=1; snow allocation picks C=1 then U=1.
    assert_eq!(
        unrestricted_snow_payment(
            [1, 1, 0, 0, 2, 1],
            [0, 1, 0, 0, 1, 1],
            [0, 0, 0, 0, 1, 0],
            [0; 6],
            1,
            2,
        ),
        Some([0, 1, 0, 0, 0, 1])
    );
    // Fixed cost consuming the only snowy mana leaves no valid snow payment.
    assert_eq!(
        unrestricted_snow_payment(
            [1, 0, 0, 0, 1, 0],
            [0, 0, 0, 0, 1, 0],
            [0, 0, 0, 0, 1, 0],
            [0; 6],
            0,
            1,
        ),
        None
    );
    // Reserve locking the only snowy mana leaves no valid snow payment.
    assert_eq!(
        unrestricted_snow_payment(
            [0, 0, 0, 0, 1, 1],
            [0, 0, 0, 0, 0, 1],
            [0; 6],
            [0, 0, 0, 0, 0, 1],
            0,
            1,
        ),
        None
    );
    assert_eq!(
        unrestricted_snow_payment([0, 0, 0, 0, 0, 1], [0, 0, 0, 0, 0, 1], [0; 6], [0; 6], -1, 1),
        None
    );
    assert_eq!(
        unrestricted_snow_payment([0, 0, 0, 0, 0, 1], [0, 0, 0, 0, 0, 1], [0; 6], [0; 6], 0, -1),
        None
    );

    let simple_mode = |base| Mode {
        base,
        multipliers: vec![],
        bonuses: vec![],
        base_fundable: true,
        conditional: false,
        consumed: false,
        life: 0,
    };
    let demand = Demand {
        fixed: [0; 6],
        reserve: [0; 6],
        generic: 1,
        snow: 1,
    };
    let snow_sources = [
        Source {
            index: 0,
            snow: false,
            modes: vec![simple_mode([0, 0, 0, 0, 1, 0])],
        },
        Source {
            index: 1,
            snow: true,
            modes: vec![simple_mode([0, 0, 0, 0, 0, 1])],
        },
    ];
    let (ok, choices, _) =
        select_mana_sources(&snow_sources, [0; 6], [0; 6], &demand, false).unwrap();
    assert!(ok);
    assert_eq!(choices, vec![(0, 0), (1, 0)]);

    let non_snow_sources = [
        Source {
            index: 0,
            snow: false,
            modes: vec![simple_mode([0, 0, 0, 0, 1, 0])],
        },
        Source {
            index: 1,
            snow: false,
            modes: vec![simple_mode([0, 0, 0, 0, 0, 1])],
        },
    ];
    let (ok_non_snow, choices_non_snow, _) =
        select_mana_sources(&non_snow_sources, [0; 6], [0; 6], &demand, false).unwrap();
    assert!(!ok_non_snow);
    assert!(choices_non_snow.is_empty());

    // Snow provenance survives only for retained colors across step boundaries.
    let players = vec![(
        "A".into(),
        json!({
            "mana_pool": {"U": 2, "G": 1},
            "stats": {
                "mana_provenance_v1": [
                    {"bundle": {"U": 1}, "snow": true, "restriction": null}
                ]
            }
        }),
    )];
    let retained_u = prepare_step_mana(
        &boundary("precombat_main", "main", 2, &["A"]),
        &players,
        &BTreeMap::from([("A".to_owned(), vec!["U".to_owned()])]),
    )
    .unwrap();
    assert_eq!(
        retained_u.players[0].1["mana_pool"],
        json!({"W":0,"U":2,"B":0,"R":0,"G":0,"C":0})
    );
    assert_eq!(
        retained_u.players[0].1["stats"]["mana_provenance_v1"],
        json!([{"bundle": {"U": 1}, "snow": true, "restriction": null}])
    );
}

#[test]
fn step_mana_pool_clearing_and_rollback_across_cold_save_reopen() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "game-mana-rollback";
    let directory = root.path().join(game_id);
    fs::create_dir(&directory).unwrap();
    let state = json!({
        "game_id": game_id,
        "revision": 7,
        "event_sequence": 9,
        "turn_sequence": 3,
        "active_player": "A",
        "phase_index": 3,
        "phase": "precombat_main",
        "step": "main",
        "turn_order": ["A", "B"],
        "priority_player": "A",
        "priority_passes": [],
        "players": {
            "A": {
                "in_game": true,
                "mana_pool": {"R": 2, "U": 1, "C": 1},
                "stats": {
                    "retain_red_through_turn": 3,
                    "mana_provenance_v1": [
                        {"bundle": {"U": 1}, "snow": true, "restriction": null}
                    ],
                    "reversible_mana_activations": [{}]
                }
            },
            "B": {
                "in_game": true,
                "mana_pool": {"G": 1},
                "stats": {}
            }
        },
        "cards": {},
        "combat": {"attackers": {}, "blockers": {}, "defending_players": []},
        "stack": [],
        "events": [],
        "capabilities": {},
        "pending_decision": null,
        "ref_counters": {"decision": 0}
    });
    let initial_hash = sha256_hex(&serde_json::to_vec(&state).unwrap());
    let initial_manifest = json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": initial_hash
    })
    .to_string()
    .into_bytes();
    let initial_checkpoint = json!({
        "schema_version": 3,
        "kind": "authoritative-checkpoint",
        "state_hash": initial_hash,
        "state": state
    })
    .to_string()
    .into_bytes();
    let initial_commands = b"{\"sequence\":1}\n";
    fs::write(directory.join("manifest.json"), &initial_manifest).unwrap();
    fs::write(directory.join("checkpoint.json"), &initial_checkpoint).unwrap();
    fs::write(directory.join("commands.jsonl"), initial_commands).unwrap();
    fs::write(directory.join("opportunities.jsonl"), b"").unwrap();

    let mut owner = GameRecordDirectory::open(root.path(), game_id).unwrap();
    let before = owner.read_verified_checkpoint().unwrap();
    assert_eq!(before.revision(), 7);
    assert_eq!(before.state_hash(), initial_hash);

    let players: Vec<(String, Value)> =
        serde_json::from_str::<BTreeMap<String, Value>>(before.state_member("players").unwrap().get())
            .unwrap()
            .into_iter()
            .collect();

    // Invalid mana record fails prior to staging and leaves disk untouched.
    let mut bad_players = players.clone();
    bad_players[0].1["stats"]["restricted_mana"] =
        json!({"mana-spend-rule-v2|chosen_creature|dragon": {"R": 1}});
    let bad_snapshot = bad_players.clone();
    assert!(
        prepare_step_mana(
            &boundary("precombat_main", "main", 3, &["A", "B"]),
            &bad_players,
            &BTreeMap::new(),
        )
        .is_err()
    );
    assert_eq!(bad_players, bad_snapshot);
    assert_eq!(fs::read(directory.join("checkpoint.json")).unwrap(), initial_checkpoint);

    // Prepare and encode a valid step-mana clearing checkpoint (rev 8).
    let cleared = prepare_step_mana(
        &boundary("precombat_main", "main", 3, &["A", "B"]),
        &players,
        &BTreeMap::new(),
    )
    .unwrap();
    let players_map: BTreeMap<String, Value> = cleared.players.into_iter().collect();
    let mut draft = before.draft();
    draft.set("players", &players_map).unwrap();
    draft.set("revision", &8u64).unwrap();
    draft.set("event_sequence", &cleared.event_sequence).unwrap();
    let encoded = draft.encode().unwrap();
    let next_manifest = json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": encoded.state_hash
    })
    .to_string()
    .into_bytes();

    // Rollback 1: tampered mana pool bytes with unchanged state_hash fail verification
    // after write_update and roll back atomically.
    let mut tampered_value: Value = serde_json::from_slice(&encoded.bytes).unwrap();
    tampered_value["state"]["players"]["A"]["mana_pool"]["R"] = json!(9);
    let tampered_checkpoint = serde_json::to_vec(&tampered_value).unwrap();
    let err = owner
        .commit(RecordUpdate {
            previous_state_hash: &initial_hash,
            manifest: &next_manifest,
            checkpoint: &tampered_checkpoint,
            journals: unchanged_journals(),
        })
        .unwrap_err();
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);
    assert!(!directory.join(".record-save-pending").exists());
    assert_eq!(fs::read(directory.join("manifest.json")).unwrap(), initial_manifest);
    assert_eq!(fs::read(directory.join("checkpoint.json")).unwrap(), initial_checkpoint);
    assert_eq!(fs::read(directory.join("commands.jsonl")).unwrap(), initial_commands);
    let reopened = GameRecordDirectory::open(root.path(), game_id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(reopened.revision(), 7);
    assert_eq!(reopened.state_hash(), initial_hash);
    let reopened_players: BTreeMap<String, Value> =
        serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    assert_eq!(reopened_players["A"]["mana_pool"], json!({"R": 2, "U": 1, "C": 1}));
    assert_eq!(
        reopened_players["A"]["stats"]["mana_provenance_v1"],
        json!([{"bundle": {"U": 1}, "snow": true, "restriction": null}])
    );

    // Rollback 2: late journal prefix mismatch after writing the new checkpoint rolls back.
    let err = owner
        .commit(RecordUpdate {
            previous_state_hash: &initial_hash,
            manifest: &next_manifest,
            checkpoint: &encoded.bytes,
            journals: [
                JournalUpdate::Append {
                    previous_bytes: initial_commands.len() as u64 + 1,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap_err();
    assert_eq!(err.kind(), std::io::ErrorKind::InvalidData);
    assert!(!directory.join(".record-save-pending").exists());
    assert_eq!(fs::read(directory.join("checkpoint.json")).unwrap(), initial_checkpoint);
    assert_eq!(
        GameRecordDirectory::open(root.path(), game_id)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap()
            .state_hash(),
        initial_hash
    );

    // Valid commit persists atomically and cold-reopens with cleared pools.
    owner
        .commit(RecordUpdate {
            previous_state_hash: &initial_hash,
            manifest: &next_manifest,
            checkpoint: &encoded.bytes,
            journals: [
                JournalUpdate::Append {
                    previous_bytes: initial_commands.len() as u64,
                    suffix: b"{\"sequence\":2}\n",
                },
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
                JournalUpdate::Unchanged,
            ],
        })
        .unwrap();
    assert!(!directory.join(".record-save-pending").exists());
    let final_checkpoint = GameRecordDirectory::open(root.path(), game_id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(final_checkpoint.revision(), 8);
    assert_eq!(final_checkpoint.state_hash(), encoded.state_hash);
    let final_players: BTreeMap<String, Value> =
        serde_json::from_str(final_checkpoint.state_member("players").unwrap().get()).unwrap();
    assert_eq!(
        final_players["A"]["mana_pool"],
        json!({"W":0,"U":0,"B":0,"R":2,"G":0,"C":0})
    );
    assert_eq!(
        final_players["B"]["mana_pool"],
        json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0})
    );
    assert!(final_players["A"]["stats"].get("mana_provenance_v1").is_none());
    assert!(
        final_players["A"]["stats"]
            .get("reversible_mana_activations")
            .is_none()
    );
    assert_eq!(
        fs::read(directory.join("commands.jsonl")).unwrap(),
        b"{\"sequence\":1}\n{\"sequence\":2}\n"
    );
}

#[cfg(feature = "native-game")]
#[test]
fn native_mana_self_damage_carve_out_v6_vs_v5_and_restricted_spec() {
    use _np_rules_native::game::artifacts::{
        ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
        ActivationSpec, ActivationTiming, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
        ManaSpendRestriction,
        activation_requirements::{ActivationUseLimit, AttachmentActivation},
    };

    let base_cost = ActivationCost {
        mana: ManaCost {
            generic: 0,
            colored: [0; 6],
        },
        tap_source: true,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    };
    let green_mana = ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]);
    let v5_tap_mana = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: base_cost.clone(),
        result: ActivationResult::Mana(green_mana.clone()),
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    assert!(!v5_tap_mana.requires_v6());
    assert!(v5_tap_mana.requirements.is_empty());
    assert!(!v5_tap_mana.is_mana_self_damage());
    assert!(v5_tap_mana.validate(None).is_ok());

    let v6_pain_mana = ActivationSpec {
        requirements: ActivationRequirements {
            class_level_equals: None,
            mana_self_damage: Some(1),
            ..ActivationRequirements::default()
        },
        ..v5_tap_mana.clone()
    };
    assert!(v6_pain_mana.requires_v6());
    assert!(!v6_pain_mana.requirements.is_empty());
    assert!(v6_pain_mana.requirements.has_only_mana_self_damage());
    assert!(v6_pain_mana.is_mana_self_damage());
    assert!(v6_pain_mana.validate(None).is_ok());
    assert!(v6_pain_mana.validate_mana_result(&green_mana).is_ok());

    let five_color_domain =
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()));
    let valid_restricted = ActivationSpec {
        spend_restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
        result: ActivationResult::Mana(five_color_domain.clone()),
        ..v5_tap_mana.clone()
    };
    assert!(valid_restricted.validate(None).is_ok());

    // Ordinary restricted output and priced filtering are admitted independently
    // of the narrower self-damage contract exercised by the negative cases below.
    let ordinary_restricted_specs = [
        (
            "fixed restricted output",
            ActivationSpec {
                spend_restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
                ..v5_tap_mana.clone()
            },
        ),
        (
            "priced restricted output",
            ActivationSpec {
                spend_restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    ..base_cost.clone()
                },
                result: ActivationResult::Mana(five_color_domain.clone()),
                ..v5_tap_mana.clone()
            },
        ),
    ];
    for (label, spec) in ordinary_restricted_specs {
        assert!(!spec.requires_v6(), "{label}");
        assert!(!spec.is_mana_self_damage(), "{label}");
        assert!(spec.validate(None).is_ok(), "{label}");
        for version in [5, 6] {
            assert!(
                spec.validate_for_version(None, version).is_ok(),
                "{label} descriptor at schema-v{version}"
            );
        }
    }

    let invalid_specs = [
        ActivationSpec {
            requirements: ActivationRequirements {
                class_level_equals: None,
                mana_self_damage: Some(0),
                ..ActivationRequirements::default()
            },
            ..v5_tap_mana.clone()
        },
        ActivationSpec {
            requirements: ActivationRequirements {
                class_level_equals: None,
                mana_self_damage: Some((i32::MAX as u32) + 1),
                ..ActivationRequirements::default()
            },
            ..v5_tap_mana.clone()
        },
        ActivationSpec {
            result: ActivationResult::Stack,
            ..v6_pain_mana.clone()
        },
        ActivationSpec {
            cost: ActivationCost {
                sacrifice_source: true,
                ..base_cost.clone()
            },
            ..v6_pain_mana.clone()
        },
        ActivationSpec {
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                ..base_cost.clone()
            },
            ..v6_pain_mana.clone()
        },
        ActivationSpec {
            cost: ActivationCost {
                life_payment: 1,
                ..base_cost.clone()
            },
            ..v6_pain_mana.clone()
        },
        ActivationSpec {
            requirements: ActivationRequirements {
                class_level_equals: None,
                mana_self_damage: Some(1),
                limit: Some(ActivationUseLimit::OncePerTurn),
                ..ActivationRequirements::default()
            },
            ..v5_tap_mana.clone()
        },
        ActivationSpec {
            requirements: ActivationRequirements {
                class_level_equals: None,
                mana_self_damage: Some(1),
                attachment: Some(AttachmentActivation::Equip),
                ..ActivationRequirements::default()
            },
            ..v5_tap_mana.clone()
        },
        ActivationSpec {
            access: ActivationAccess::OwnGraveyard,
            ..v6_pain_mana.clone()
        },
        ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
            result: ActivationResult::Mana(five_color_domain.clone()),
            ..v6_pain_mana.clone()
        },
    ];
    for (index, spec) in invalid_specs.into_iter().enumerate() {
        assert!(spec.validate(None).is_err(), "invalid self-damage spec {index}");
    }
}
