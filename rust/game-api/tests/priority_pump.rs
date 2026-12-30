use null_priority_game_api::{
    PriorityControl, PriorityDecisions, PriorityFrame, WindowOutcome, plan_priority_window,
};
use serde::Deserialize;
use serde_json::{Value, json, value::RawValue};
use std::{collections::BTreeMap, fs, path::PathBuf};

const LIVE: PriorityControl<'static> = PriorityControl {
    actor_in_game: true,
    controller: None,
};

#[derive(Deserialize)]
struct RetainedWindow {
    frame: PriorityFrame,
    offers: Box<RawValue>,
    controller: Option<String>,
    decision_counter: u64,
    opportunity: Value,
    optimization: BTreeMap<String, u64>,
    yield_policy: Value,
    decision: Value,
}

#[test]
fn native_priority_windows_match_retained_decisions_and_opportunities() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_WINDOW_FIXTURES") else {
        return;
    };
    let fixtures: Vec<RetainedWindow> =
        serde_json::from_slice(&fs::read(PathBuf::from(path)).unwrap()).unwrap();
    assert!(!fixtures.is_empty());
    for (index, fixture) in fixtures.into_iter().enumerate() {
        let current = PriorityDecisions::new(fixture.decision_counter);
        let plan = plan_priority_window(
            &fixture.frame,
            &fixture.offers,
            PriorityControl {
                controller: fixture.controller.as_deref(),
                ..LIVE
            },
            &current,
        )
        .unwrap_or_else(|error| panic!("retained window {index}: {error:?}"));
        assert_eq!(plan.opportunity, fixture.opportunity, "opportunity {index}");
        assert_eq!(plan.optimization, fixture.optimization, "telemetry {index}");
        assert_eq!(
            serde_json::from_str::<Value>(plan.yield_policy.get()).unwrap(),
            fixture.yield_policy
        );
        assert_eq!(
            serde_json::to_value(plan.decisions.pending()).unwrap(),
            fixture.decision
        );
        assert!(current.pending().is_none());
        if plan.outcome == WindowOutcome::PilotTaskIssued {
            let active_pilot = format!(
                "pilot:{}",
                fixture.controller.as_deref().unwrap_or(&fixture.frame.seat)
            );
            let control = PriorityControl {
                controller: fixture.controller.as_deref(),
                ..LIVE
            };
            assert!(plan.decisions.grant_for(&active_pilot, control).is_some());
            assert!(plan.decisions.grant_for("spectator", control).is_none());
        }
    }
}

#[test]
fn holds_and_invalidation_preserve_meaningful_priority() {
    let state = json!({
        "seat":"B","revision":9,"event_sequence":19,"opportunity_sequence":4,"turn_sequence":5,
        "step_occurrence":3,
        "priority_epoch":7,"active_player":"A","phase":"precombat_main","step":"main",
        "held":false,"auto_pass_empty":true,"manual_main":true,"special_actions":true,"shared_rooms":false,
        "land_plays_remaining":1,"epochs":{"stack":0,"draw":0,"action":0,"public":0},
        "stack":[],"yield_policy":{"mode":"none"},"optimization":{},
    });
    let mut frame: PriorityFrame = serde_json::from_value(state).unwrap();
    let pass =
        RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
    let current = PriorityDecisions::new(30);
    let empty = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    assert_eq!(empty.outcome, WindowOutcome::PassOnlyAutoPass);
    assert!(empty.opportunity.get("decision_id").is_none());
    assert_eq!(empty.optimization["pass_only_windows_skipped"], 1);

    frame.held = true;
    let held = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    assert_eq!(held.outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(held.opportunity["decision_id"], "D31");
    frame.held = false;
    frame.active_player = Some("B".into());
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::PilotTaskIssued
    );
    frame.active_player = Some("A".into());
    frame.auto_pass_empty = false;

    let empty_stack_hash: String = ring::digest::digest(&ring::digest::SHA256, b"[]")
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    frame.yield_policy = serde_json::value::to_raw_value(&json!({
        "mode":"until_public_change","stack_signature":empty_stack_hash,
        "action_signature":empty.opportunity["action_signature"],
        "created_land_plays_remaining":1,
    }))
    .unwrap();
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::SafeYield
    );
    frame.held = true;
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::PilotTaskIssued
    );
    frame.held = false;
    for (kind, epochs) in [
        ("stack", (1, 0, 0, 0)),
        ("draw", (0, 1, 0, 0)),
        ("action_change", (0, 0, 1, 0)),
        ("public_change", (0, 0, 0, 1)),
    ] {
        (
            frame.epochs.stack,
            frame.epochs.draw,
            frame.epochs.action,
            frame.epochs.public,
        ) = epochs;
        let invalidated = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
        assert_eq!(invalidated.outcome, WindowOutcome::PilotTaskIssued);
        assert_eq!(invalidated.yield_invalidation, Some(kind));
        assert_eq!(
            invalidated.optimization[&format!("yields_invalidated_by_{kind}")],
            1
        );
        assert_eq!(
            serde_json::from_str::<Value>(invalidated.yield_policy.get()).unwrap()["mode"],
            "none"
        );
    }
}

#[test]
fn yield_expires_on_monotonic_step_occurrence_epochs_stops_and_authority() {
    use _quorune_rules_native::priority::yield_policy::{
        ChangeEpochs, ControlScope, OpenGrant, Phase, Step, TurnClock, WindowTime, YieldConsent,
        YieldError, YieldInvalidation, YieldMode, YieldStop, YieldStopStep, YieldWindow,
    };

    let scope = ControlScope {
        seat: "B",
        actor: "B",
        timeline_generation: 1,
        occupant_generation: 1,
        control_generation: 1,
    };
    let issued_at = WindowTime {
        revision: 4,
        event_sequence: 10,
        opportunity_sequence: 2,
        turn: TurnClock {
            turn_sequence: 3,
            step_occurrence: 2,
            step: Step::Upkeep,
        },
        priority_epoch: 1,
    };
    let installed_at = WindowTime {
        revision: 5,
        event_sequence: 11,
        ..issued_at
    };
    let grant = OpenGrant {
        scope,
        decision: 7_u64,
        active_player: Some("A"),
        issued_at,
    };
    const ACT_1: u32 = 1;
    const ACT_2: u32 = 2;
    const STK_0: u32 = 0;
    const STK_1: u32 = 1;
    let base_window = |time: WindowTime,
                       epochs: ChangeEpochs,
                       active: Option<&'static str>,
                       land_plays: usize,
                       action_sig: &'static u32,
                       stack_sig: &'static u32| YieldWindow {
        scope,
        time,
        active_player: active,
        holder_on_active_turn: active == Some(scope.seat),
        epochs,
        land_plays_remaining: land_plays,
        action_signature: action_sig,
        stack_signature: stack_sig,
    };
    let installed = base_window(
        installed_at,
        ChangeEpochs::default(),
        Some("A"),
        1,
        &ACT_1,
        &STK_0,
    );
    let consent = YieldConsent::issue(
        grant,
        &installed,
        YieldMode::UntilPublicChange,
        Some(YieldStop {
            phase: Phase::Combat,
            step: Some(YieldStopStep::Exact(Step::DeclareAttackers)),
        }),
        "hold attackers".into(),
    )
    .unwrap();

    // Monotonic step_occurrence within the same turn remains valid; regression fails closed.
    let later_occ = WindowTime {
        turn: TurnClock {
            turn_sequence: 3,
            step_occurrence: 5,
            step: Step::Draw,
        },
        ..installed_at
    };
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs::default(),
                Some("A"),
                1,
                &ACT_1,
                &STK_0
            ),
            false,
        ),
        None
    );
    let regressed_occ = WindowTime {
        turn: TurnClock {
            turn_sequence: 3,
            step_occurrence: 1,
            step: Step::Upkeep,
        },
        ..installed_at
    };
    assert_eq!(
        consent
            .validate_restored(&base_window(
                regressed_occ,
                ChangeEpochs::default(),
                Some("A"),
                1,
                &ACT_1,
                &STK_0
            ))
            .unwrap_err(),
        YieldError::StaleClock
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                regressed_occ,
                ChangeEpochs::default(),
                Some("A"),
                1,
                &ACT_1,
                &STK_0
            ),
            false,
        ),
        Some(YieldInvalidation::Authority)
    );

    // Epoch and signature invalidations with exact precedence:
    // Phase > Stack > Draw > ActionChange > PublicChange.
    let attackers_time = WindowTime {
        turn: TurnClock {
            turn_sequence: 3,
            step_occurrence: 6,
            step: Step::DeclareAttackers,
        },
        ..installed_at
    };
    assert_eq!(
        consent.invalidation(
            &base_window(
                attackers_time,
                ChangeEpochs {
                    stack: 1,
                    draw: 1,
                    action: 1,
                    public: 1,
                },
                Some("A"),
                0,
                &ACT_2,
                &STK_1,
            ),
            true,
        ),
        Some(YieldInvalidation::Phase)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs {
                    stack: 1,
                    draw: 1,
                    action: 1,
                    public: 1,
                },
                Some("A"),
                1,
                &ACT_1,
                &STK_0,
            ),
            false,
        ),
        Some(YieldInvalidation::Stack)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs::default(),
                Some("A"),
                1,
                &ACT_1,
                &STK_1,
            ),
            false,
        ),
        Some(YieldInvalidation::Stack)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs {
                    stack: 0,
                    draw: 1,
                    action: 1,
                    public: 1,
                },
                Some("A"),
                1,
                &ACT_1,
                &STK_0,
            ),
            false,
        ),
        Some(YieldInvalidation::Draw)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs {
                    stack: 0,
                    draw: 0,
                    action: 1,
                    public: 1,
                },
                Some("A"),
                1,
                &ACT_1,
                &STK_0,
            ),
            false,
        ),
        Some(YieldInvalidation::ActionChange)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(
                later_occ,
                ChangeEpochs {
                    stack: 0,
                    draw: 0,
                    action: 0,
                    public: 1,
                },
                Some("A"),
                1,
                &ACT_1,
                &STK_0,
            ),
            false,
        ),
        Some(YieldInvalidation::PublicChange)
    );
    // Land plays remaining or action signature drift triggers ActionChange.
    assert_eq!(
        consent.invalidation(
            &base_window(later_occ, ChangeEpochs::default(), Some("A"), 0, &ACT_1, &STK_0),
            false,
        ),
        Some(YieldInvalidation::ActionChange)
    );
    assert_eq!(
        consent.invalidation(
            &base_window(later_occ, ChangeEpochs::default(), Some("A"), 1, &ACT_2, &STK_0),
            false,
        ),
        Some(YieldInvalidation::ActionChange)
    );

    // WrongScope and InactivePolicy fail closed.
    let wrong_scope_window = YieldWindow {
        scope: ControlScope {
            control_generation: 2,
            ..scope
        },
        ..installed
    };
    assert_eq!(
        consent.validate_restored(&wrong_scope_window).unwrap_err(),
        YieldError::WrongScope
    );
    assert_eq!(
        YieldConsent::issue(grant, &installed, YieldMode::None, None, String::new()).unwrap_err(),
        YieldError::InactivePolicy
    );

    // AutoIfNoResponse yields when uncontested and breaks on meaningful action.
    let auto_consent =
        YieldConsent::issue(grant, &installed, YieldMode::AutoIfNoResponse, None, String::new())
            .unwrap();
    assert_eq!(auto_consent.invalidation(&installed, false), None);
    assert_eq!(
        auto_consent.invalidation(&installed, true),
        Some(YieldInvalidation::ActionChange)
    );

    // Repeated Upkeep at higher occurrence triggers exact upkeep stop.
    let upkeep_stop = YieldConsent::issue(
        grant,
        &installed,
        YieldMode::UntilPublicChange,
        Some(YieldStop {
            phase: Phase::Beginning,
            step: Some(YieldStopStep::Exact(Step::Upkeep)),
        }),
        String::new(),
    )
    .unwrap();
    let repeated_upkeep = WindowTime {
        turn: TurnClock {
            turn_sequence: 3,
            step_occurrence: 9,
            step: Step::Upkeep,
        },
        ..installed_at
    };
    assert_eq!(
        upkeep_stop.invalidation(
            &base_window(
                repeated_upkeep,
                ChangeEpochs::default(),
                Some("A"),
                1,
                &ACT_1,
                &STK_0,
            ),
            false,
        ),
        Some(YieldInvalidation::Phase)
    );

    // plan_priority_window honors special_actions, shared_rooms, and phase-stop reset.
    let special_offers = RawValue::from_string(
        r#"{"actions":[{"id":"pass","action":"pass"},{"id":"suspend:c1","action":"suspend","kind":"special"}],"special_actions":[{"s":"c1"}]}"#.into(),
    )
    .unwrap();
    let mut frame: PriorityFrame = serde_json::from_value(json!({
        "seat": "B", "revision": 9, "event_sequence": 19, "opportunity_sequence": 4,
        "turn_sequence": 5, "step_occurrence": 3, "priority_epoch": 7, "active_player": "A",
        "phase": "combat", "step": "declare_attackers",
        "held": false, "auto_pass_empty": true, "manual_main": false,
        "special_actions": true, "shared_rooms": true,
        "land_plays_remaining": 0, "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
        "stack": [], "yield_policy": {"mode": "none"}, "optimization": {},
    }))
    .unwrap();
    let current = PriorityDecisions::new(0);
    let special_plan = plan_priority_window(&frame, &special_offers, LIVE, &current).unwrap();
    assert_eq!(special_plan.outcome, WindowOutcome::PilotTaskIssued);
    let issued_json = serde_json::to_value(special_plan.decisions.pending().unwrap()).unwrap();
    assert!(
        issued_json["allowed_actions"]
            .as_array()
            .unwrap()
            .iter()
            .any(|action| action == "unlock_room")
    );

    // Phase-stop invalidation resets yield_policy back to mode: "none".
    let empty_stack_hash: String = ring::digest::digest(&ring::digest::SHA256, b"[]")
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let pass_only =
        RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
    frame.special_actions = false;
    frame.yield_policy = serde_json::value::to_raw_value(&json!({
        "mode": "until_public_change",
        "stop_phase": "combat",
        "stop_step": "declare_attackers",
        "stack_signature": empty_stack_hash,
        "action_signature": special_plan.opportunity["action_signature"],
        "created_land_plays_remaining": 0,
    }))
    .unwrap();
    let phase_reset = plan_priority_window(&frame, &pass_only, LIVE, &current).unwrap();
    assert_eq!(phase_reset.outcome, WindowOutcome::PassOnlyAutoPass);
    assert_eq!(phase_reset.yield_invalidation, Some("phase"));
    assert_eq!(phase_reset.optimization["yields_invalidated_by_phase"], 1);
    assert_eq!(
        serde_json::from_str::<Value>(phase_reset.yield_policy.get()).unwrap()["mode"],
        "none"
    );
}
