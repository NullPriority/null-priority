use null_priority_game_api::{
    CommandEnvelope, GameRecordDirectory, PreparedPriorityPass, PriorityControl, PriorityDecisions,
    PriorityIssue, ScheduledStepEntry, StepManaBoundary, prepare_step_mana,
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
