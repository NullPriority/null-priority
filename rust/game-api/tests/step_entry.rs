use null_priority_game_api::{
    GameRecordDirectory, StepEntryPreparation, StepSkipSource, prepare_step_entry,
    step_entry_target,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs};

#[derive(Deserialize)]
struct Witness {
    name: String,
    input: Value,
    state_hash: String,
    static_skips: BTreeMap<String, Vec<StepSkipSource>>,
    selected: Option<String>,
    forecast: bool,
    expected: Value,
    events: Vec<Value>,
    choice: Option<Value>,
}

#[test]
fn native_step_entry_matches_pinned_skip_choices_events_and_state() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_STEP_ENTRY_FIXTURES") else {
        return;
    };
    let cases: Vec<Witness> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert!(!cases.is_empty());
    let root = tempfile::tempdir().unwrap();
    for (index, case) in cases.into_iter().enumerate() {
        let records = root.path().join(index.to_string());
        let game = case.input["game_id"].as_str().unwrap();
        let directory = records.join(game);
        fs::create_dir_all(&directory).unwrap();
        fs::write(
            directory.join("manifest.json"),
            json!({
                "schema_version":3,"game_id":game,"final_state_hash":case.state_hash
            })
            .to_string(),
        )
        .unwrap();
        fs::write(directory.join("checkpoint.json"), json!({
            "schema_version":3,"kind":"authoritative-checkpoint","state_hash":case.state_hash,"state":case.input
        }).to_string()).unwrap();
        let records = GameRecordDirectory::open(&records, game).unwrap();
        let before = records.read_verified_checkpoint().unwrap();
        let mut draft = before.draft();
        let mut events = Vec::new();
        let mut selected = case.selected.as_deref();
        assert!(!case.name.is_empty());
        let choice = loop {
            let (_, step) = step_entry_target(&draft).unwrap();
            let sources = case
                .static_skips
                .get(step)
                .map(Vec::as_slice)
                .unwrap_or_default();
            let proposed = prepare_step_entry(&before, &mut draft, sources, None)
                .unwrap_or_else(|error| panic!("{}: {error}", case.name));
            let prepared = match selected.take() {
                Some(selection) => proposed
                    .resume_skip(&before, &mut draft, sources, selection)
                    .unwrap_or_else(|error| panic!("{}: {error}", case.name)),
                None => proposed,
            };
            match prepared {
                StepEntryPreparation::ChooseSkip {
                    chooser,
                    event_id,
                    options,
                } => {
                    break Some(json!({"chooser":chooser,"event_id":event_id,"options":options}));
                }
                StepEntryPreparation::Skipped { events: skipped } => {
                    events.extend(
                        skipped
                            .iter()
                            .map(|event| serde_json::to_value(event).unwrap()),
                    );
                }
                StepEntryPreparation::Enter(prepared) => {
                    let entered = prepared.apply(&mut draft).unwrap();
                    if case.forecast {
                        let state: Value =
                            serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
                        let previous = state["state"]["event_sequence"].as_u64().unwrap();
                        draft.set("event_sequence", &(previous + 1)).unwrap();
                    }
                    events.push(serde_json::to_value(entered.finish(&mut draft).unwrap()).unwrap());
                    break None;
                }
                StepEntryPreparation::ResumeTurnEnd => {
                    panic!("{}: unexpected pending turn end", case.name)
                }
            }
        };
        let current: Value = serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
        let body = &current["state"];
        assert_eq!(events, case.events, "{}: events", case.name);
        assert_eq!(choice, case.choice, "{}: choice", case.name);
        for (key, expected) in case.expected.as_object().unwrap() {
            let default = match key.as_str() {
                "inserted_main_phase_count" => json!(0),
                "scheduled_turn_skips" => json!([]),
                _ => Value::Null,
            };
            assert_eq!(
                body.get(key).unwrap_or(&default),
                expected,
                "{}: {key}",
                case.name
            );
        }
        assert_eq!(
            records.read_verified_checkpoint().unwrap().state_hash(),
            case.state_hash
        );
    }
}

// Independent CR 614.10 witnesses also run without the Python parity bundle.
fn skip_state(index: usize, boundary: &str) -> Value {
    json!({
        "game_id":"skip-checkpoint","revision":7,"turn_sequence":12,"event_sequence":40,
        "phase":"beginning","step":"upkeep","phase_index":index,"active_player":"A",
        "turn_order":["A","B"],"players":{"A":{"in_game":true},"B":{"in_game":true}},
        "combat":{},"events":[],"capabilities":{},"stack":[],"annotations":[],
        "scheduled_turn_skips":[{"grant_id":"grant","player":"A","turn_sequence":12,
            "spec":{"boundary":boundary,"scope":"all_of_this_turn","count":1}}]
    })
}

fn skip_checkpoint(state: &Value) -> null_priority_game_api::VerifiedCheckpoint {
    let root = tempfile::tempdir().unwrap();
    let game = state["game_id"].as_str().unwrap();
    let directory = root.path().join(game);
    fs::create_dir_all(&directory).unwrap();
    let hash: String =
        ring::digest::digest(&ring::digest::SHA256, &serde_json::to_vec(state).unwrap())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
    fs::write(
        directory.join("manifest.json"),
        json!({
            "schema_version":3,"game_id":game,"final_state_hash":hash
        })
        .to_string(),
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
    GameRecordDirectory::open(root.path(), game)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
}

fn current(draft: &null_priority_game_api::CheckpointDraft<'_>) -> Value {
    let checkpoint: Value = serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
    checkpoint["state"].clone()
}

#[test]
fn repeating_skips_match_only_the_selected_boundaries_and_retain_the_grant() {
    for (index, boundary, next) in [
        (2, "draw", 3),
        (3, "main", 4),
        (9, "main", 10),
        (4, "combat", 9),
    ] {
        let state = skip_state(index, boundary);
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        let StepEntryPreparation::Skipped { events } =
            prepare_step_entry(&before, &mut draft, &[], None).unwrap()
        else {
            panic!("expected skip")
        };
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].code, "turn.skip.applied");
        assert_eq!(events[0].details["boundary"], boundary);
        assert_eq!(events[0].details["effect"], "grant");
        let after = current(&draft);
        assert_eq!(after["phase_index"], next);
        assert_eq!(after["step"], "upkeep");
        assert_eq!(after["scheduled_turn_skips"], state["scheduled_turn_skips"]);
        assert!(matches!(
            prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
            StepEntryPreparation::Enter(_)
        ));
    }
}

#[test]
fn extra_combats_skip_without_allocating_an_inserted_main_early() {
    for legacy in [false, true] {
        let mut state = skip_state(4, "combat");
        state["extra_combat_phases"] = json!(1);
        state["turn_history"] = json!({"turn_sequence":12,"combat_phase_history_version":1,
                                      "combat_phases_begun":0,"first_combat_progress":"pending"});
        if legacy {
            state["main_phase_extra_combats"] = json!({"schema_version":1,"after_phase":"precombat_main",
                "turn_sequence":12,"pending":[{"kind":"main","grant":null}],"engaged":true,"combat_grant":"pair"});
        } else {
            state["main_phase_combat_schedule"] = json!({"main_phase":"precombat_main",
                "pending":["postcombat_main"],"active_phase":"combat"});
        }
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        for next in [4, 9] {
            assert!(matches!(
                prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
                StepEntryPreparation::Skipped { .. }
            ));
            let after = current(&draft);
            assert_eq!(after["phase_index"], next);
            assert_eq!(after["turn_history"]["first_combat_progress"], "skipped");
            assert_eq!(after["turn_history"]["combat_phases_begun"], 0);
            assert!(after.get("inserted_main_phase_count").is_none());
        }
        let StepEntryPreparation::Enter(main) =
            prepare_step_entry(&before, &mut draft, &[], None).unwrap()
        else {
            panic!("expected inserted main")
        };
        let mut skipped_main = current(&draft);
        main.apply(&mut draft).unwrap();
        assert_eq!(current(&draft)["inserted_main_phase_count"], 1);
        skipped_main["scheduled_turn_skips"][0]["spec"]["boundary"] = json!("main");
        let before = skip_checkpoint(&skipped_main);
        let mut draft = before.draft();
        assert!(matches!(
            prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
            StepEntryPreparation::Skipped { .. }
        ));
        let after = current(&draft);
        assert_eq!(after["phase_index"], 4);
        assert!(after.get("inserted_main_phase_count").is_none());
    }
}

#[test]
fn repeated_draw_uses_a_new_lineage_even_with_identical_offers() {
    let mut state = skip_state(2, "draw");
    state["annotations"] = json!([{"kind":"turn.insert_steps","turn":12,"anchor":"upkeep",
        "entered":true,"pending":[]}]);
    let source = [StepSkipSource {
        logical_object_id: "p1.0".into(),
        reference: "p1".into(),
        program_key: "static_draw".into(),
        handler_index: 0,
    }];
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    let first = prepare_step_entry(&before, &mut draft, &source, None).unwrap();
    let StepEntryPreparation::ChooseSkip {
        event_id, options, ..
    } = &first
    else {
        panic!("expected choice")
    };
    assert_eq!(event_id, "turn-boundary:12:2:after:0");
    assert_eq!(options.len(), 2);
    assert!(prepare_step_entry(&before, &mut draft, &source, Some("grant")).is_err());
    assert!(
        first
            .resume_skip(&before, &mut draft, &source, "missing")
            .is_err()
    );
    assert!(
        first
            .resume_skip(&before, &mut draft, &[], "grant")
            .is_err()
    );
    assert_eq!(current(&draft), state);
    first
        .resume_skip(
            &before,
            &mut draft,
            &source,
            "static-skip:p1.0:static_draw:0",
        )
        .unwrap();
    let second = prepare_step_entry(&before, &mut draft, &source, None).unwrap();
    let StepEntryPreparation::ChooseSkip { event_id, .. } = &second else {
        panic!("expected second choice")
    };
    assert_eq!(event_id, "turn-boundary:12:2:after:41");
    let held = current(&draft);
    assert_eq!(held["annotations"], json!([]));
    assert!(
        first
            .resume_skip(&before, &mut draft, &source, "grant")
            .is_err()
    );
    assert_eq!(held, current(&draft));
    second
        .resume_skip(&before, &mut draft, &source, "grant")
        .unwrap();
    let after = current(&draft);
    assert_eq!(after["phase_index"], 3);
    assert_eq!(after["event_sequence"], 42);
    assert_eq!(after["scheduled_turn_skips"], state["scheduled_turn_skips"]);
}

#[test]
fn finite_and_repeating_grants_keep_independent_lifetimes() {
    let mut state = skip_state(2, "draw");
    state["scheduled_turn_skips"]
        .as_array_mut()
        .unwrap()
        .push(json!({
            "grant_id":"once","player":"A","turn_sequence":null,
            "spec":{"boundary":"draw","scope":"next","count":1}
        }));
    let before = skip_checkpoint(&state);
    for (choice, length) in [("once", 1), ("grant", 2)] {
        let mut draft = before.draft();
        let offer = prepare_step_entry(&before, &mut draft, &[], None).unwrap();
        offer.resume_skip(&before, &mut draft, &[], choice).unwrap();
        let after = current(&draft);
        assert_eq!(
            after["scheduled_turn_skips"].as_array().unwrap().len(),
            length
        );
        assert_eq!(after["scheduled_turn_skips"][0]["grant_id"], "grant");
    }
}

#[test]
fn malformed_or_stale_repeating_skip_never_mutates_a_draft() {
    for (field, wrong) in [
        ("turn_sequence", json!(null)),
        ("turn_sequence", json!(11)),
        ("turn_sequence", json!(true)),
        ("player", json!("B")),
        ("spec/count", json!(2)),
        ("spec/count", json!(true)),
        ("spec/boundary", json!("turn")),
        ("spec/boundary", json!("upkeep")),
        ("spec/boundary", json!("untap")),
        ("spec/scope", json!("this_turn")),
        ("spec/scope", json!("all_of_next_turn")),
        ("spec/scope", json!("next")),
    ] {
        let mut state = skip_state(3, "main");
        *state
            .pointer_mut(&format!("/scheduled_turn_skips/0/{field}"))
            .unwrap() = wrong;
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        assert!(
            prepare_step_entry(&before, &mut draft, &[], None).is_err(),
            "{field}"
        );
        assert_eq!(current(&draft), state);
    }
}

#[test]
fn inserted_draws_resume_at_the_main_anchor_without_beginning_a_phase() {
    let mut state = skip_state(2, "draw");
    state["phase"] = json!("precombat_main");
    state["step"] = json!("main");
    state["annotations"] = json!([{"kind":"unrelated"},{"kind":"turn.insert_steps","turn":12,
        "anchor":"precombat_main","entered":true,"pending":["draw"]}]);
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    for next in [2, 4] {
        assert!(matches!(
            prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
            StepEntryPreparation::Skipped { .. }
        ));
        assert_eq!(current(&draft)["phase_index"], next);
    }
    assert_eq!(
        current(&draft)["annotations"],
        json!([{"kind":"unrelated"}])
    );
    assert!(current(&draft).get("ref_counters").is_none());
    state["annotations"][1]["turn"] = json!(11);
    let stale = skip_checkpoint(&state);
    let mut draft = stale.draft();
    assert!(prepare_step_entry(&stale, &mut draft, &[], None).is_err());
    assert_eq!(current(&draft), state);
}

#[test]
fn duplicate_current_turn_choices_are_distinct_but_neither_is_consumed() {
    let mut state = skip_state(3, "main");
    let mut other = state["scheduled_turn_skips"][0].clone();
    other["grant_id"] = json!("second");
    state["scheduled_turn_skips"]
        .as_array_mut()
        .unwrap()
        .push(other);
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    let offer = prepare_step_entry(&before, &mut draft, &[], None).unwrap();
    let StepEntryPreparation::Skipped { events } = offer
        .resume_skip(&before, &mut draft, &[], "second")
        .unwrap()
    else {
        panic!("expected scheduled skip")
    };
    assert_eq!(events[0].details["effect"], "second");
    assert_eq!(
        current(&draft)["scheduled_turn_skips"],
        state["scheduled_turn_skips"]
    );
    state["scheduled_turn_skips"][1]["grant_id"] = json!("grant");
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    assert!(prepare_step_entry(&before, &mut draft, &[], None).is_err());
    assert_eq!(current(&draft), state);
}

#[test]
fn legacy_combat_scopes_keep_their_original_consumption_rules() {
    for (scope, retained) in [("this_turn", false), ("all_of_next_turn", true)] {
        let mut state = skip_state(4, "combat");
        state["scheduled_turn_skips"][0]["spec"]["scope"] = json!(scope);
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        assert!(matches!(
            prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
            StepEntryPreparation::Skipped { .. }
        ));
        assert_eq!(
            current(&draft).get("scheduled_turn_skips").is_some(),
            retained
        );
    }
}

#[test]
fn delayed_riders_and_stale_combat_history_do_not_partially_apply() {
    let mut state = skip_state(4, "combat");
    state["scheduled_turn_skips"]
        .as_array_mut()
        .unwrap()
        .push(json!({
            "grant_id":"finite","player":"A","turn_sequence":null,
            "spec":{"boundary":"combat","scope":"next","count":1}
        }));
    state["annotations"] = json!([{"kind":"turn.skip.then_lose_life","schema_version":1,
        "grant_id":"finite","player":"A","amount":2,"due_turn":null}]);
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    let Err(error) = prepare_step_entry(&before, &mut draft, &[], None) else {
        panic!("expected external rider owner")
    };
    assert_eq!(error.kind(), std::io::ErrorKind::Unsupported);
    assert_eq!(current(&draft), state);
    state["annotations"] = json!([]);
    state["scheduled_turn_skips"].as_array_mut().unwrap().pop();
    state["turn_history"] = json!({"turn_sequence":11,"combat_phase_history_version":1,
        "combat_phases_begun":0,"first_combat_progress":"pending"});
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    assert!(prepare_step_entry(&before, &mut draft, &[], None).is_err());
    assert_eq!(current(&draft), state);
}

#[test]
fn step_entry_static_skips_cover_untap_upkeep_draw_and_reject_invalid_sources() {
    let source = [StepSkipSource {
        logical_object_id: "perm.0".into(),
        reference: "p1".into(),
        program_key: "static_skip".into(),
        handler_index: 0,
    }];
    // Untap (0), Upkeep (1), Draw (2) advance cleanly on static-only skips.
    for (index, next) in [(0, 1), (1, 2), (2, 3)] {
        let mut state = skip_state(index, "draw");
        state["scheduled_turn_skips"] = json!([]);
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        let StepEntryPreparation::Skipped { events } =
            prepare_step_entry(&before, &mut draft, &source, None).unwrap()
        else {
            panic!("expected static skip at phase_index {index}");
        };
        assert!(events.is_empty());
        assert_eq!(current(&draft)["phase_index"], next);
    }

    // Static skips outside beginning steps are rejected without mutation.
    for index in [3, 4, 10, 11] {
        let mut state = skip_state(index, "draw");
        state["scheduled_turn_skips"] = json!([]);
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        assert!(prepare_step_entry(&before, &mut draft, &source, None).is_err());
        assert_eq!(current(&draft), state);
    }

    // Empty source identity and duplicate static skip IDs fail when combined with a grant.
    let state = skip_state(2, "draw");
    let before = skip_checkpoint(&state);
    let bad_empty = [StepSkipSource {
        logical_object_id: "".into(),
        reference: "p1".into(),
        program_key: "static_skip".into(),
        handler_index: 0,
    }];
    let mut draft = before.draft();
    assert!(prepare_step_entry(&before, &mut draft, &bad_empty, None).is_err());
    assert_eq!(current(&draft), state);

    let duplicate = [
        StepSkipSource {
            logical_object_id: "perm.0".into(),
            reference: "p1".into(),
            program_key: "static_skip".into(),
            handler_index: 0,
        },
        StepSkipSource {
            logical_object_id: "perm.0".into(),
            reference: "p1".into(),
            program_key: "static_skip".into(),
            handler_index: 0,
        },
    ];
    let mut draft = before.draft();
    assert!(prepare_step_entry(&before, &mut draft, &duplicate, None).is_err());
    assert_eq!(current(&draft), state);
}

#[test]
fn step_entry_cleanup_pending_resumes_turn_end_and_supersedes_held_offer() {
    let mut state = skip_state(2, "draw");
    let source = [StepSkipSource {
        logical_object_id: "perm.0".into(),
        reference: "p1".into(),
        program_key: "static_draw".into(),
        handler_index: 0,
    }];
    let before = skip_checkpoint(&state);
    let mut draft = before.draft();
    let held = prepare_step_entry(&before, &mut draft, &source, None).unwrap();
    assert!(matches!(held, StepEntryPreparation::ChooseSkip { .. }));

    state["annotations"] = json!([{"kind": "end_turn_cleanup_pending"}]);
    let pending = skip_checkpoint(&state);
    let mut pending_draft = pending.draft();
    assert!(matches!(
        prepare_step_entry(&pending, &mut pending_draft, &source, None).unwrap(),
        StepEntryPreparation::ResumeTurnEnd
    ));
    assert!(
        held.resume_skip(&pending, &mut pending_draft, &source, "grant")
            .is_err()
    );
}

#[test]
fn step_entry_cleanup_strips_end_steps_and_beginning_combat_excludes_inactive_seats() {
    // Entering end_step records end_step_instance details.
    let mut end_state = skip_state(10, "draw");
    end_state["scheduled_turn_skips"] = json!([]);
    end_state["additional_end_steps"] = json!({
        "schema_version": 1, "turn_sequence": 12,
        "entered": [0, 1], "pending": [2]
    });
    let before_end = skip_checkpoint(&end_state);
    let mut draft_end = before_end.draft();
    let StepEntryPreparation::Enter(end_id) =
        prepare_step_entry(&before_end, &mut draft_end, &[], None).unwrap()
    else {
        panic!("expected end_step entry");
    };
    let end_event = end_id.apply(&mut draft_end).unwrap().finish(&mut draft_end).unwrap();
    assert_eq!(end_event.code, "step.begin");
    assert_eq!(
        end_event.details["end_step_instance"],
        json!({"turn_sequence": 12, "ordinal": 2, "insertion_id": 1})
    );

    // Entering cleanup removes additional_end_steps.
    let mut cleanup_state = end_state;
    cleanup_state["phase_index"] = json!(11);
    let before_cleanup = skip_checkpoint(&cleanup_state);
    let mut draft_cleanup = before_cleanup.draft();
    let StepEntryPreparation::Enter(cleanup_id) =
        prepare_step_entry(&before_cleanup, &mut draft_cleanup, &[], None).unwrap()
    else {
        panic!("expected cleanup entry");
    };
    cleanup_id.apply(&mut draft_cleanup).unwrap();
    let after_cleanup = current(&draft_cleanup);
    assert_eq!(after_cleanup["phase"], "ending");
    assert_eq!(after_cleanup["step"], "cleanup");
    assert!(after_cleanup.get("additional_end_steps").is_none());

    // Entering beginning_combat excludes active, in_game: false, and eliminated seats.
    let combat_state = json!({
        "game_id": "skip-checkpoint", "revision": 7, "turn_sequence": 12, "event_sequence": 40,
        "phase": "precombat_main", "step": "main", "phase_index": 4, "active_player": "A",
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true}, "B": {"in_game": false},
            "C": {"in_game": false}, "D": {"in_game": true}
        },
        "eliminated_players": ["C"],
        "combat": {}, "events": [], "capabilities": {}, "stack": [], "annotations": []
    });
    let before_combat = skip_checkpoint(&combat_state);
    let mut draft_combat = before_combat.draft();
    let StepEntryPreparation::Enter(combat_id) =
        prepare_step_entry(&before_combat, &mut draft_combat, &[], None).unwrap()
    else {
        panic!("expected beginning_combat entry");
    };
    let combat_event = combat_id
        .apply(&mut draft_combat)
        .unwrap()
        .finish(&mut draft_combat)
        .unwrap();
    assert_eq!(combat_event.step, "beginning_combat");
    let after_combat = current(&draft_combat);
    assert_eq!(after_combat["combat"]["damage_sequence_id"], "CD1");
    assert_eq!(after_combat["combat"]["defending_players"], json!(["D"]));

    // Active player both in_game: true and listed in eliminated_players is rejected.
    let mut bad_elim = combat_state;
    bad_elim["eliminated_players"] = json!(["A"]);
    let bad_before = skip_checkpoint(&bad_elim);
    let mut bad_draft = bad_before.draft();
    assert!(prepare_step_entry(&bad_before, &mut bad_draft, &[], None).is_err());

    // Stale StepIdentity fails when draft changes before apply.
    let valid_state = skip_state(1, "draw");
    let valid_before = skip_checkpoint(&valid_state);
    let mut valid_draft = valid_before.draft();
    let StepEntryPreparation::Enter(identity) =
        prepare_step_entry(&valid_before, &mut valid_draft, &[], None).unwrap()
    else {
        panic!("expected upkeep entry");
    };
    valid_draft.set("phase_index", &2_usize).unwrap();
    assert!(identity.apply(&mut valid_draft).is_err());
}

#[cfg(feature = "native-game")]
#[test]
fn native_step_identities_and_phasing_record_invariants() {
    use _np_rules_native::game::{
        layers::{PhaseReturn, PhasingLifecycle, PhasingRecord},
        rules_profile::MarkerPresence,
        scheduler::Step,
        state::{AttachmentTarget, ObjectId, ObjectRef, SeatId},
    };

    assert_eq!((Step::Untap.phase_index(), Step::Untap.successor()), (0, Some(Step::Upkeep)));
    assert_eq!((Step::Upkeep.phase_index(), Step::Upkeep.successor()), (1, Some(Step::Draw)));
    assert_eq!((Step::Draw.phase_index(), Step::Draw.successor()), (2, Some(Step::PrecombatMain)));
    assert_eq!((Step::Cleanup.phase_index(), Step::Cleanup.successor()), (11, None));

    assert!(!PhasingLifecycle::Original.observes_phasing());
    assert!(PhasingLifecycle::TriggerObservers.observes_phasing());
    assert!(!PhasingLifecycle::TriggerObservers.prepares_phase_ins());
    assert!(PhasingLifecycle::PreparedPhaseIn.prepares_phase_ins());
    assert_eq!(
        PhasingLifecycle::from_marker(MarkerPresence::Version(3)).unwrap(),
        Some(PhasingLifecycle::PreparedPhaseIn)
    );
    assert!(PhasingLifecycle::from_marker(MarkerPresence::Version(99)).is_err());

    let host = ObjectRef {
        id: ObjectId(1),
        incarnation: 1,
    };
    assert!(
        PhasingRecord {
            return_seat: SeatId(0),
            remembered_attachment: None,
            return_rule: PhaseReturn::Untap,
            departed_ready: false,
        }
        .validate()
        .is_ok()
    );
    assert!(
        PhasingRecord {
            return_seat: SeatId(0),
            remembered_attachment: Some(AttachmentTarget::Object(host)),
            return_rule: PhaseReturn::FollowHost,
            departed_ready: false,
        }
        .validate()
        .is_ok()
    );
    assert!(
        PhasingRecord {
            return_seat: SeatId(0),
            remembered_attachment: None,
            return_rule: PhaseReturn::FollowHost,
            departed_ready: false,
        }
        .validate()
        .is_err()
    );
    assert!(
        PhasingRecord {
            return_seat: SeatId(0),
            remembered_attachment: None,
            return_rule: PhaseReturn::UntilSourceLeaves {
                source: host,
                tapped: false,
            },
            departed_ready: true,
        }
        .validate()
        .is_err()
    );
}

fn cold_reopen(
    encoded: &null_priority_game_api::EncodedCheckpoint,
    game_id: &str,
) -> null_priority_game_api::VerifiedCheckpoint {
    let root = tempfile::tempdir().unwrap();
    let directory = root.path().join(game_id);
    fs::create_dir_all(&directory).unwrap();
    fs::write(
        directory.join("manifest.json"),
        json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": encoded.state_hash
        })
        .to_string(),
    )
    .unwrap();
    fs::write(directory.join("checkpoint.json"), &encoded.bytes).unwrap();
    GameRecordDirectory::open(root.path(), game_id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap()
}

fn reopened_member_json(
    reopened: &null_priority_game_api::VerifiedCheckpoint,
    name: &str,
) -> Option<Value> {
    reopened
        .state_member(name)
        .map(|raw| serde_json::from_str(raw.get()).unwrap())
}

#[test]
fn step_entry_and_phase_insertion_survive_cold_save_reopen() {
    // Ordinary step entries across all primary phases preserve event and hash across cold reopen.
    for (index, expected_phase, expected_step) in [
        (0, "beginning", "untap"),
        (1, "beginning", "upkeep"),
        (2, "beginning", "draw"),
        (3, "precombat_main", "main"),
        (4, "combat", "beginning_combat"),
        (10, "ending", "end_step"),
        (11, "ending", "cleanup"),
    ] {
        let mut state = skip_state(index, "draw");
        state["scheduled_turn_skips"] = json!([]);
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        assert_eq!(step_entry_target(&draft).unwrap(), (expected_phase, expected_step));
        let StepEntryPreparation::Enter(identity) =
            prepare_step_entry(&before, &mut draft, &[], None).unwrap()
        else {
            panic!("expected step entry for phase_index {index}");
        };
        let event = identity.apply(&mut draft).unwrap().finish(&mut draft).unwrap();
        assert_eq!(event.code, "step.begin");
        assert_eq!(event.phase, expected_phase);
        assert_eq!(event.step, expected_step);
        assert_eq!(event.id, 41);

        let encoded = draft.encode().unwrap();
        let reopened = cold_reopen(&encoded, "skip-checkpoint");
        assert_eq!(reopened.state_hash(), encoded.state_hash);
        assert_eq!(reopened_member_json(&reopened, "phase"), Some(json!(expected_phase)));
        assert_eq!(reopened_member_json(&reopened, "step"), Some(json!(expected_step)));
        assert_eq!(reopened_member_json(&reopened, "phase_index"), Some(json!(index)));
        assert_eq!(reopened_member_json(&reopened, "event_sequence"), Some(json!(41)));
        assert_eq!(reopened_member_json(&reopened, "priority_player"), Some(Value::Null));
        assert_eq!(reopened_member_json(&reopened, "priority_passes"), Some(json!([])));
    }

    // Inserted postcombat_main after skipped combat persists across cold save/reopen.
    let mut main_state = skip_state(4, "combat");
    main_state["main_phase_combat_schedule"] = json!({
        "main_phase": "precombat_main",
        "pending": ["postcombat_main"],
        "active_phase": "combat"
    });
    let before = skip_checkpoint(&main_state);
    let mut draft = before.draft();
    assert!(matches!(
        prepare_step_entry(&before, &mut draft, &[], None).unwrap(),
        StepEntryPreparation::Skipped { .. }
    ));
    let StepEntryPreparation::Enter(inserted_main) =
        prepare_step_entry(&before, &mut draft, &[], None).unwrap()
    else {
        panic!("expected inserted postcombat_main entry");
    };
    let main_event = inserted_main.apply(&mut draft).unwrap().finish(&mut draft).unwrap();
    assert_eq!((main_event.phase.as_str(), main_event.step.as_str()), ("postcombat_main", "main"));
    let encoded_main = draft.encode().unwrap();
    let reopened_main = cold_reopen(&encoded_main, "skip-checkpoint");
    assert_eq!(reopened_main.state_hash(), encoded_main.state_hash);
    assert_eq!(reopened_member_json(&reopened_main, "inserted_main_phase_count"), Some(json!(1)));
    assert_eq!(reopened_member_json(&reopened_main, "phase"), Some(json!("postcombat_main")));
    assert_eq!(reopened_member_json(&reopened_main, "step"), Some(json!("main")));
    assert_eq!(
        reopened_member_json(&reopened_main, "main_phase_combat_schedule"),
        Some(json!({
            "main_phase": "precombat_main",
            "pending": [],
            "active_phase": "postcombat_main",
            "reached_inserted_main": true
        }))
    );

    // Inserted beginning step records P1 counter and anchor, persisting across cold reopen.
    let mut beg_state = skip_state(2, "draw");
    beg_state["scheduled_turn_skips"] = json!([]);
    beg_state["annotations"] = json!([{
        "kind": "turn.insert_steps",
        "turn": 12,
        "anchor": "precombat_main",
        "entered": true,
        "pending": []
    }]);
    let before_beg = skip_checkpoint(&beg_state);
    let mut draft_beg = before_beg.draft();
    let StepEntryPreparation::Enter(beg_id) =
        prepare_step_entry(&before_beg, &mut draft_beg, &[], None).unwrap()
    else {
        panic!("expected inserted beginning draw entry");
    };
    let beg_event = beg_id.apply(&mut draft_beg).unwrap().finish(&mut draft_beg).unwrap();
    assert_eq!(beg_event.details["inserted_beginning"], "P1");
    assert_eq!(beg_event.details["after"], "precombat_main");
    let encoded_beg = draft_beg.encode().unwrap();
    let reopened_beg = cold_reopen(&encoded_beg, "skip-checkpoint");
    assert_eq!(reopened_beg.state_hash(), encoded_beg.state_hash);
    assert_eq!(reopened_member_json(&reopened_beg, "ref_counters"), Some(json!({"P": 1})));
    assert_eq!(reopened_member_json(&reopened_beg, "phase"), Some(json!("beginning")));
    assert_eq!(reopened_member_json(&reopened_beg, "step"), Some(json!("draw")));

    // Queued additional_beginning_phases survives step entry and cold save/reopen verbatim.
    let mut queued = skip_state(9, "draw");
    queued["scheduled_turn_skips"] = json!([]);
    queued["additional_beginning_phases"] = json!({
        "pending": 1,
        "active": false,
        "draws_completed": 0
    });
    let before_queued = skip_checkpoint(&queued);
    let mut draft_queued = before_queued.draft();
    let StepEntryPreparation::Enter(q_id) =
        prepare_step_entry(&before_queued, &mut draft_queued, &[], None).unwrap()
    else {
        panic!("expected postcombat_main entry");
    };
    q_id.apply(&mut draft_queued).unwrap().finish(&mut draft_queued).unwrap();
    let encoded_queued = draft_queued.encode().unwrap();
    let reopened_queued = cold_reopen(&encoded_queued, "skip-checkpoint");
    assert_eq!(
        reopened_member_json(&reopened_queued, "additional_beginning_phases"),
        Some(json!({"pending": 1, "active": false, "draws_completed": 0}))
    );
}

#[test]
fn marker_absence_null_and_historical_values_survive_cold_save_reopen() {
    let run_case = |markers: &[(&str, Value)]| {
        let mut state = skip_state(1, "draw");
        state["scheduled_turn_skips"] = json!([]);
        for (name, value) in markers {
            state[*name] = value.clone();
        }
        let before = skip_checkpoint(&state);
        let mut draft = before.draft();
        let StepEntryPreparation::Enter(identity) =
            prepare_step_entry(&before, &mut draft, &[], None).unwrap()
        else {
            panic!("expected upkeep entry");
        };
        identity.apply(&mut draft).unwrap().finish(&mut draft).unwrap();
        let encoded = draft.encode().unwrap();
        cold_reopen(&encoded, "skip-checkpoint")
    };

    // Absent markers remain absent (not materialized as null, 0, or 1).
    let absent = run_case(&[]);
    for key in [
        "departed_turn_boundary_version",
        "control_history_version",
        "phasing_lifecycle_version",
        "upkeep_completion_version",
    ] {
        assert!(absent.state_member(key).is_none(), "expected {key} to stay absent");
    }
    assert_eq!(step_entry_target(&absent.draft()).unwrap(), ("beginning", "upkeep"));

    // Explicit JSON null markers remain exact JSON null verbatim.
    let explicit_null = run_case(&[
        ("departed_turn_boundary_version", Value::Null),
        ("control_history_version", Value::Null),
        ("phasing_lifecycle_version", Value::Null),
    ]);
    for key in [
        "departed_turn_boundary_version",
        "control_history_version",
        "phasing_lifecycle_version",
    ] {
        assert_eq!(
            explicit_null.state_member(key).map(|raw| raw.get()),
            Some("null"),
            "expected {key} to preserve explicit null"
        );
    }

    // Historical integer versions remain their exact numeric literals verbatim.
    let historical = run_case(&[
        ("departed_turn_boundary_version", json!(1)),
        ("control_history_version", json!(1)),
        ("phasing_lifecycle_version", json!(2)),
        ("upkeep_completion_version", json!(1)),
    ]);
    assert_eq!(historical.state_member("departed_turn_boundary_version").map(|r| r.get()), Some("1"));
    assert_eq!(historical.state_member("control_history_version").map(|r| r.get()), Some("1"));
    assert_eq!(historical.state_member("phasing_lifecycle_version").map(|r| r.get()), Some("2"));
    assert_eq!(historical.state_member("upkeep_completion_version").map(|r| r.get()), Some("1"));
}

#[cfg(feature = "native-game")]
fn canonical_sha256_json(value: &Value) -> String {
    fn write_canonical(value: &Value, out: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                out.push(b'{');
                let mut entries: Vec<_> = map.iter().collect();
                entries.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, item)) in entries.into_iter().enumerate() {
                    if index != 0 {
                        out.push(b',');
                    }
                    serde_json::to_writer(&mut *out, key).unwrap();
                    out.push(b':');
                    write_canonical(item, out);
                }
                out.push(b'}');
            }
            Value::Array(items) => {
                out.push(b'[');
                for (index, item) in items.iter().enumerate() {
                    if index != 0 {
                        out.push(b',');
                    }
                    write_canonical(item, out);
                }
                out.push(b']');
            }
            other => serde_json::to_writer(&mut *out, other).unwrap(),
        }
    }

    let mut bytes = Vec::new();
    write_canonical(value, &mut bytes);
    ring::digest::digest(&ring::digest::SHA256, &bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

#[cfg(feature = "native-game")]
fn synthetic_v6_opening_catalog() -> (std::sync::Arc<_np_rules_native::game::Catalog>, &'static str, &'static str) {
    const COMMANDER_ID: &str = "10000000-0000-4000-8000-000000000001";
    const PLAINS_ID: &str = "10000000-0000-4000-8000-000000000002";
    let cmd_fp = "1".repeat(64);
    let plains_fp = "2".repeat(64);
    let plains_ability_id = format!("{PLAINS_ID}:mana:front");
    let plains_ability = json!({
        "id": plains_ability_id,
        "kind": {
            "kind": "activated",
            "activation": {
                "timing": "priority",
                "cost": {
                    "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                    "tap_source": true,
                    "sacrifice_source": false
                },
                "result": {
                    "kind": "mana",
                    "value": { "kind": "fixed_bundle", "value": [1, 0, 0, 0, 0, 0] }
                }
            }
        },
        "targets": [],
        "instructions": []
    });
    let plains_ability_sha = canonical_sha256_json(&plains_ability);
    let card_programs_sha = canonical_sha256_json(&json!({
        "profile": "commander_review",
        "programs": [[COMMANDER_ID, cmd_fp], [PLAINS_ID, plains_fp]]
    }));
    let mut source_slots = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": "commander_review",
        "cards": [
            {
                "oracle_id": COMMANDER_ID,
                "card_program_fingerprint": cmd_fp,
                "stock_preflight_program_fingerprint": cmd_fp,
                "implicit_permanent_spell": true,
                "slots": []
            },
            {
                "oracle_id": PLAINS_ID,
                "card_program_fingerprint": plains_fp,
                "stock_preflight_program_fingerprint": plains_fp,
                "implicit_permanent_spell": false,
                "slots": [{
                    "key": plains_ability_id,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": plains_ability_sha
                    }
                }]
            }
        ]
    });
    source_slots["receipt_sha256"] = json!(canonical_sha256_json(&source_slots));
    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-step-entry-fixture",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": "0".repeat(64),
            "oracle_source_sha256": "0".repeat(64),
            "rulings_source_sha256": "0".repeat(64),
            "capability_registry_fingerprint": "0".repeat(64),
            "capability_evidence_fingerprint": "0".repeat(64),
            "authoring_inputs_sha256": "0".repeat(64),
            "producer_extension_sha256": "0".repeat(64),
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": card_programs_sha
            }
        },
        "cards": [
            {
                "id": COMMANDER_ID,
                "name": "Synthetic Warden",
                "card_types": ["creature"],
                "legendary": true,
                "basic": false,
                "token": false,
                "subtypes": ["hound"],
                "power": 2,
                "toughness": 2,
                "keywords": [],
                "colors": ["white"],
                "color_identity": ["white"],
                "mana_cost": { "generic": 0, "colored": [1, 0, 0, 0, 0, 0] },
                "abilities": [{
                    "id": format!("{COMMANDER_ID}:spell:front"),
                    "kind": { "kind": "spell" },
                    "targets": [],
                    "instructions": []
                }],
                "source": {
                    "oracle_source_hash": "0".repeat(64),
                    "rulings_source_hash": "0".repeat(64),
                    "card_program_fingerprint": cmd_fp,
                    "commander_legal": true
                }
            },
            {
                "id": PLAINS_ID,
                "name": "Plains",
                "card_types": ["land"],
                "legendary": false,
                "basic": true,
                "token": false,
                "subtypes": ["plains"],
                "power": null,
                "toughness": null,
                "keywords": [],
                "colors": [],
                "color_identity": ["white"],
                "mana_cost": null,
                "abilities": [plains_ability],
                "source": {
                    "oracle_source_hash": "0".repeat(64),
                    "rulings_source_hash": "0".repeat(64),
                    "card_program_fingerprint": plains_fp,
                    "commander_legal": true
                }
            }
        ],
        "decks": [],
        "token_definitions": [],
        "source_slots": source_slots
    });
    pack["fingerprint"] = json!(canonical_sha256_json(&pack));
    let bytes = serde_json::to_vec(&pack).unwrap();
    let catalog = std::sync::Arc::new(_np_rules_native::game::Catalog::from_json(&bytes).unwrap());
    (catalog, COMMANDER_ID, PLAINS_ID)
}

#[cfg(feature = "native-game")]
#[test]
fn native_opening_decisions_london_mulligan_guard_and_keeper_choice_reopen() {
    use _np_rules_native::game::{
        Game, Viewer,
        scheduler::{
            MulliganStatus, OpeningDecisionKind, Step, mulligan_penalty, mulligan_round,
            mulligan_status, opening_decision_scope, upkeep_completed,
        },
        state::{DeckSetup, GameConfig, PlayerSetup, SeatId, Snapshot},
        wire::{Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection},
    };

    let (catalog, commander, plains) = synthetic_v6_opening_catalog();
    let [a, b] = [SeatId(0), SeatId(1)];
    let build_command = |game: &Game, predicate: fn(&Action) -> bool, choices: Vec<ChoiceInput>| {
        let actor = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap();
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    };

    for guard in [false, true] {
        let mut game = Game::create(
            catalog.clone(),
            DeckSetup {
                game_id: format!("synthetic-opening-{guard}"),
                players: [a, b]
                    .iter()
                    .map(|seat| PlayerSetup {
                        label: format!("Seat {}", seat.0),
                        library: vec![plains.into(); 99],
                        commanders: vec![commander.into()],
                    })
                    .collect(),
                seed: 903,
                first_player: a,
                config: GameConfig {
                    opening_hand_size: 3,
                    free_mulligans: Some(0),
                    first_player_draws_on_turn_one: Some(true),
                    realistic_mulligan_guard: guard,
                    ..GameConfig::default()
                },
            },
        )
        .unwrap();

        let initial_scope = opening_decision_scope(game.trusted_state(), a).unwrap().unwrap();
        assert_eq!(initial_scope.kind, OpeningDecisionKind::Declare);
        assert!(!initial_scope.simultaneous);
        assert_eq!(initial_scope.round, 1);
        assert_eq!(initial_scope.penalty, 0);
        assert!(opening_decision_scope(game.trusted_state(), b).unwrap().is_none());
        assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());
        assert!(game.observe(Viewer::Spectator).unwrap().decision.is_none());

        let missing = build_command(&game, |action| *action == Action::Mulligan, Vec::new());
        let before_guard = game.snapshot();
        if guard {
            assert_eq!(
                game.submit(&missing).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            let blank = build_command(
                &game,
                |action| *action == Action::Mulligan,
                vec![ChoiceInput {
                    slot: "override_reason".into(),
                    values: vec![ChoiceValue::Text { text: "  ".into() }],
                }],
            );
            assert_eq!(
                game.submit(&blank).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(before_guard, game.snapshot());
        }

        let reasons = if guard {
            vec![ChoiceInput {
                slot: "override_reason".into(),
                values: vec![ChoiceValue::Text {
                    text: "Exercise paid London redraw".into(),
                }],
            }]
        } else {
            Vec::new()
        };
        let mulligan = build_command(&game, |action| *action == Action::Mulligan, reasons);
        game.submit(&mulligan).unwrap();
        assert_eq!(game.decision_owner(), Some(b));
        assert_eq!(mulligan_round(game.trusted_state()), 1);
        assert_eq!(mulligan_penalty(game.trusted_state(), a).unwrap(), 0);

        let b_keep = build_command(&game, |action| *action == Action::Keep, Vec::new());
        game.submit(&b_keep).unwrap();
        assert_eq!(mulligan_round(game.trusted_state()), 2);
        assert_eq!(mulligan_penalty(game.trusted_state(), a).unwrap(), 1);
        assert_eq!(
            mulligan_status(game.trusted_state(), a).unwrap(),
            MulliganStatus::Pending
        );
        assert_eq!(
            game.observe(Viewer::Seat(a)).unwrap().player(a).unwrap().hand_count,
            3
        );

        let a_keep = build_command(&game, |action| *action == Action::Keep, Vec::new());
        game.submit(&a_keep).unwrap();
        assert_eq!(
            mulligan_status(game.trusted_state(), a).unwrap(),
            MulliganStatus::Bottoming
        );
        let bottom_scope = opening_decision_scope(game.trusted_state(), a).unwrap().unwrap();
        assert_eq!(bottom_scope.kind, OpeningDecisionKind::Bottom);
        assert!(!bottom_scope.simultaneous);
        assert_eq!(bottom_scope.round, 2);
        assert_eq!(bottom_scope.penalty, 1);
        assert!(opening_decision_scope(game.trusted_state(), b).unwrap().is_none());
        assert!(game.observe(Viewer::Seat(b)).unwrap().decision.is_none());

        let saved_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
        assert_eq!(
            game.submit(&mulligan).unwrap_err().code,
            ErrorCode::StaleRevision
        );
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), saved_bytes);

        let mut reopened = Game::restore(
            catalog.clone(),
            serde_json::from_slice::<Snapshot>(&saved_bytes).unwrap(),
        )
        .unwrap();
        assert_eq!(reopened.snapshot(), game.snapshot());

        let bottom_choice = game
            .observe(Viewer::Seat(a))
            .unwrap()
            .decision
            .unwrap()
            .offers[0]
            .choices[0]
            .options[0]
            .clone();
        let reply = build_command(
            &game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "bottom".into(),
                values: vec![bottom_choice],
            }],
        );
        assert_eq!(
            game.submit(&reply).unwrap().events,
            reopened.submit(&reply).unwrap().events
        );
        assert_eq!(game.snapshot(), reopened.snapshot());
        assert_eq!(
            mulligan_status(reopened.trusted_state(), a).unwrap(),
            MulliganStatus::Kept
        );
        assert_eq!(
            reopened.observe(Viewer::Seat(a)).unwrap().player(a).unwrap().hand_count,
            2
        );
        assert_eq!(reopened.observe(Viewer::Seat(a)).unwrap().turn.step, Step::Upkeep);
        assert_eq!(upkeep_completed(reopened.trusted_state()), Some(false));
    }
}

#[cfg(feature = "native-game")]
#[test]
fn native_marker_presence_continuity_across_scheduler_and_phasing() {
    use _np_rules_native::game::{
        layers::PhasingLifecycle,
        rules_profile::MarkerPresence,
        scheduler::{IdenticalTriggerOrder, MulliganBottomTiming, SchedulerRuleModes},
    };

    let absent = SchedulerRuleModes::verified_stock(
        MarkerPresence::Absent,
        MarkerPresence::Absent,
        MarkerPresence::Absent,
    )
    .unwrap();
    assert_eq!(absent.mulligan_bottom_timing(), MulliganBottomTiming::AfterRedraw);
    assert_eq!(absent.identical_trigger_order(), IdenticalTriggerOrder::AskController);
    assert!(!absent.tracks_upkeep_completion());

    let historical = SchedulerRuleModes::verified_stock(
        MarkerPresence::Version(1),
        MarkerPresence::Version(1),
        MarkerPresence::Version(1),
    )
    .unwrap()
    .with_verified_stock_priority_fences(MarkerPresence::Version(1), MarkerPresence::Absent)
    .unwrap();
    assert_eq!(historical.mulligan_bottom_timing(), MulliganBottomTiming::AtKeep);
    assert_eq!(historical.identical_trigger_order(), IdenticalTriggerOrder::ExactOccurrences);
    assert!(historical.tracks_upkeep_completion());

    let v2_order = SchedulerRuleModes::verified_stock(
        MarkerPresence::Version(1),
        MarkerPresence::Version(2),
        MarkerPresence::Absent,
    )
    .unwrap();
    assert_eq!(
        v2_order.identical_trigger_order(),
        IdenticalTriggerOrder::IgnoreUnusedDrawOrdinals
    );
    assert!(
        SchedulerRuleModes::verified_stock(
            MarkerPresence::Null,
            MarkerPresence::Absent,
            MarkerPresence::Absent
        )
        .is_err()
    );
    assert!(
        historical
            .with_verified_stock_priority_fences(MarkerPresence::Null, MarkerPresence::Absent)
            .is_err()
    );
    assert!(
        historical
            .with_verified_stock_priority_fences(MarkerPresence::Absent, MarkerPresence::Version(2))
            .is_err()
    );

    assert_eq!(PhasingLifecycle::from_marker(MarkerPresence::Absent).unwrap(), None);
    assert_eq!(PhasingLifecycle::from_marker(MarkerPresence::Null).unwrap(), None);
    assert_eq!(
        PhasingLifecycle::from_marker(MarkerPresence::Version(1)).unwrap(),
        Some(PhasingLifecycle::Original)
    );
    assert_eq!(
        PhasingLifecycle::from_marker(MarkerPresence::Version(2)).unwrap(),
        Some(PhasingLifecycle::TriggerObservers)
    );
    assert_eq!(
        PhasingLifecycle::from_marker(MarkerPresence::Version(3)).unwrap(),
        Some(PhasingLifecycle::PreparedPhaseIn)
    );
    assert!(PhasingLifecycle::from_marker(MarkerPresence::Version(9)).is_err());
}
