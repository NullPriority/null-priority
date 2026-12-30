mod common;

use null_priority_game_api::{
    CommandEnvelope, GameRecordDirectory, PreparedPriorityPass, PriorityContinuationError,
    PriorityControl, PriorityDecisions, PriorityFrame, PriorityIssue, PriorityJournalContext,
    PriorityWindowPlanError, PriorityWindowRead, WindowOutcome, plan_priority_window,
};
use serde::Deserialize;
use serde_json::{
    Value, json,
    value::{RawValue, to_raw_value},
};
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
    use _np_rules_native::priority::yield_policy::{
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

fn synthetic_frame(seat: &str, step_occurrence: u64) -> PriorityFrame {
    serde_json::from_value(json!({
        "seat": seat,
        "revision": 9,
        "event_sequence": 19,
        "opportunity_sequence": 4,
        "turn_sequence": 5,
        "step_occurrence": step_occurrence,
        "priority_epoch": 7,
        "active_player": "A",
        "phase": "precombat_main",
        "step": "main",
        "held": false,
        "auto_pass_empty": false,
        "manual_main": true,
        "special_actions": true,
        "shared_rooms": false,
        "land_plays_remaining": 1,
        "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
        "stack": [],
        "yield_policy": {"mode": "none"},
        "optimization": {},
    }))
    .unwrap()
}

fn window_read(
    seat: &str,
    revision: u64,
    event_sequence: u64,
    opportunity_sequence: u64,
    step_occurrence: u64,
    held: bool,
    yield_policy: Value,
) -> PriorityWindowRead {
    let frame: PriorityFrame = serde_json::from_value(json!({
        "seat": seat,
        "revision": revision,
        "event_sequence": event_sequence,
        "opportunity_sequence": opportunity_sequence,
        "turn_sequence": 1,
        "step_occurrence": step_occurrence,
        "priority_epoch": 1,
        "active_player": "A",
        "phase": "precombat_main",
        "step": "main",
        "held": held,
        "auto_pass_empty": false,
        "manual_main": false,
        "special_actions": false,
        "shared_rooms": false,
        "land_plays_remaining": 0,
        "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
        "stack": [],
        "yield_policy": yield_policy,
        "optimization": {},
    }))
    .unwrap();
    PriorityWindowRead {
        frame,
        offers: to_raw_value(&json!({"actions": [{"id": "pass", "action": "pass"}]})).unwrap(),
        controller: None,
    }
}

#[test]
fn active_yield_terms_and_ordinary_mana_drive_priority_pump() {
    let pass =
        RawValue::from_string(r#"{"actions":[{"id":"pass","action":"pass"}]}"#.into()).unwrap();
    let current = PriorityDecisions::new(10);
    let mut frame = synthetic_frame("B", 7);
    let initial = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    let action_sig = initial.opportunity["action_signature"].clone();
    let empty_stack_hash = common::sha256(b"[]");

    // Active until_public_change preserves policy terms verbatim and breaks on stack change.
    let active_policy = json!({
        "mode": "until_public_change",
        "stack_signature": empty_stack_hash,
        "action_signature": action_sig,
        "created_land_plays_remaining": 1,
    });
    frame.yield_policy = to_raw_value(&active_policy).unwrap();
    let safe = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    assert_eq!(safe.outcome, WindowOutcome::SafeYield);
    assert_eq!(safe.yield_invalidation, None);
    assert_eq!(safe.optimization["priority_windows_considered"], 1);
    assert_eq!(safe.optimization["yield_covered_windows"], 1);
    assert_eq!(
        serde_json::from_str::<Value>(safe.yield_policy.get()).unwrap(),
        active_policy
    );

    frame.stack = serde_json::from_value(json!([{
        "ref": "S1", "kind": "spell", "controller": "A", "label": "Bolt",
        "source_object_id": null, "card_object_id": null, "semantic_key": null,
        "targets": [], "modes": [], "x_value": null,
    }]))
    .unwrap();
    let stack_break = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    assert_eq!(stack_break.outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(stack_break.yield_invalidation, Some("stack"));
    assert_eq!(stack_break.optimization["yields_invalidated_by_stack"], 1);
    assert_eq!(
        serde_json::from_str::<Value>(stack_break.yield_policy.get()).unwrap()["mode"],
        "none"
    );
    frame.stack.clear();

    // Ordinary mana does not alter action_signature or break auto_if_no_response.
    let mana_offers = RawValue::from_string(
        r#"{"actions":[{"id":"pass","action":"pass"},{"id":"activate:L1:tap_mana","action":"activate","kind":"mana","source":"L1","ability":"tap_mana"}],"mana_abilities":[{"s":"L1","a":"tap_mana"}]}"#.into(),
    )
    .unwrap();
    frame.yield_policy = to_raw_value(&json!({"mode": "none"})).unwrap();
    frame.auto_pass_empty = true;
    let mana_auto = plan_priority_window(&frame, &mana_offers, LIVE, &current).unwrap();
    assert_eq!(mana_auto.outcome, WindowOutcome::PassOnlyAutoPass);
    assert_eq!(mana_auto.opportunity["action_signature"], action_sig);
    assert_eq!(mana_auto.opportunity["meaningful_action_count"], 0);

    frame.auto_pass_empty = false;
    frame.yield_policy = to_raw_value(&json!({
        "mode": "auto_if_no_response",
        "stack_signature": empty_stack_hash,
        "action_signature": action_sig,
        "created_land_plays_remaining": 1,
    }))
    .unwrap();
    let auto_yield = plan_priority_window(&frame, &mana_offers, LIVE, &current).unwrap();
    assert_eq!(auto_yield.outcome, WindowOutcome::SafeYield);
    assert_eq!(auto_yield.yield_invalidation, None);

    let meaningful = RawValue::from_string(
        r#"{"actions":[{"id":"pass","action":"pass"},{"id":"cast:C1","action":"cast","kind":"cast"}],"cast":["C1"]}"#.into(),
    )
    .unwrap();
    let wake = plan_priority_window(&frame, &meaningful, LIVE, &current).unwrap();
    assert_eq!(wake.outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(wake.yield_invalidation, Some("action_change"));
    assert_eq!(wake.optimization["yields_invalidated_by_action_change"], 1);
    assert_eq!(
        serde_json::from_str::<Value>(wake.yield_policy.get()).unwrap()["mode"],
        "none"
    );

    // until_my_turn stays active on opponent turns and expires on holder's turn.
    frame.yield_policy = to_raw_value(&json!({
        "mode": "until_my_turn",
        "stack_signature": empty_stack_hash,
        "action_signature": action_sig,
        "created_land_plays_remaining": 1,
    }))
    .unwrap();
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::SafeYield
    );
    frame.active_player = Some("B".into());
    let turn_break = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
    assert_eq!(turn_break.outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(turn_break.yield_invalidation, Some("phase"));
    assert_eq!(
        serde_json::from_str::<Value>(turn_break.yield_policy.get()).unwrap()["mode"],
        "none"
    );
    frame.active_player = Some("A".into());

    // combat_damage stop matches both first_strike_damage and combat_damage.
    frame.yield_policy = to_raw_value(&json!({
        "mode": "until_public_change",
        "stop_phase": "combat",
        "stop_step": "combat_damage",
        "stack_signature": empty_stack_hash,
        "action_signature": action_sig,
        "created_land_plays_remaining": 1,
    }))
    .unwrap();
    frame.phase = "combat".into();
    frame.step = "declare_blockers".into();
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::SafeYield
    );
    for stop_step in ["first_strike_damage", "combat_damage"] {
        frame.step = stop_step.into();
        let stop_break = plan_priority_window(&frame, &pass, LIVE, &current).unwrap();
        assert_eq!(stop_break.outcome, WindowOutcome::PilotTaskIssued);
        assert_eq!(stop_break.yield_invalidation, Some("phase"));
        assert_eq!(
            serde_json::from_str::<Value>(stop_break.yield_policy.get()).unwrap()["mode"],
            "none"
        );
    }

    // Reaching expires_turn_sequence fails closed with InvalidPolicy.
    frame.phase = "precombat_main".into();
    frame.step = "main".into();
    frame.yield_policy = to_raw_value(&json!({
        "mode": "until_public_change",
        "stack_signature": empty_stack_hash,
        "action_signature": action_sig,
        "created_land_plays_remaining": 1,
        "expires_turn_sequence": 6,
    }))
    .unwrap();
    assert_eq!(
        plan_priority_window(&frame, &pass, LIVE, &current)
            .unwrap()
            .outcome,
        WindowOutcome::SafeYield
    );
    frame.turn_sequence = 6;
    assert!(matches!(
        plan_priority_window(&frame, &pass, LIVE, &current),
        Err(PriorityWindowPlanError::InvalidPolicy)
    ));
}

#[test]
fn step_occurrence_continuity_and_mismatch_rejection_across_save_reopen() {
    const GAME: &str = "pump-occ-4p-001";
    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const OCC: u64 = 7;

    let temp = tempfile::tempdir().unwrap();
    let dir = temp.path().join(GAME);
    fs::create_dir(&dir).unwrap();
    let empty_stack_hash = common::sha256(b"[]");
    let empty_actions_hash =
        common::sha256(br#"{"actions":[],"algorithm":"meaningful-action-signature/v1"}"#);
    let seat_c_yield = json!({
        "mode": "until_public_change",
        "stack_signature": empty_stack_hash,
        "action_signature": empty_actions_hash,
        "created_land_plays_remaining": 0,
    });

    let mut decisions = PriorityDecisions::new(0);
    decisions
        .issue(PriorityIssue {
            actor: "A",
            revision: 0,
            allowed_actions: vec!["pass".into()],
            payload: to_raw_value(&json!({
                "stack": [],
                "legal": {"actions": [{"id": "pass", "action": "pass"}]},
                "yield_modes": ["none"],
            }))
            .unwrap(),
            control: LIVE,
        })
        .unwrap();
    let state = json!({
        "game_id": GAME, "revision": 0, "priority_player": "A", "priority_passes": [],
        "turn_order": ["A", "B", "C", "D"],
        "players": {
            "A": {"in_game": true, "yield_policy": {"mode": "none"}},
            "B": {"in_game": true, "yield_policy": {"mode": "none"}},
            "C": {"in_game": true, "yield_policy": seat_c_yield},
            "D": {"in_game": true, "yield_policy": {"mode": "none"}},
        },
        "event_sequence": 0, "turn_sequence": 1, "active_player": "A",
        "phase": "precombat_main", "step": "main", "phase_index": OCC, "priority_epoch": 1,
        "combat": {}, "stack": [], "events": [], "capabilities": {},
        "pending_decision": decisions.pending(), "ref_counters": {"decision": decisions.counter()},
        "opportunity_sequence": 0, "action_opportunities": [],
    });
    let hash = common::sha256(&serde_json::to_vec(&state).unwrap());
    let manifest = json!({
        "schema_version": 3, "game_id": GAME, "final_state_hash": hash,
        "status": "created", "semantics_fingerprint": FINGERPRINT,
    });
    let checkpoint = json!({
        "schema_version": 3, "kind": "authoritative-checkpoint",
        "state_hash": hash, "state": state,
    });
    fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&checkpoint).unwrap(),
    )
    .unwrap();
    for journal in [
        "commands.jsonl",
        "events.jsonl",
        "decisions.jsonl",
        "opportunities.jsonl",
    ] {
        fs::write(dir.join(journal), b"").unwrap();
    }

    let mut record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let before = record.read_verified_checkpoint().unwrap();
    assert_eq!(
        serde_json::from_str::<u64>(before.state_member("phase_index").unwrap().get()).unwrap(),
        OCC
    );
    let token_a = decisions.grant_for("pilot:A", LIVE).unwrap().token.to_owned();
    let env_a = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-occ-a",
            "decision_id": "D1", "action_id": "pass", "capability": token_a,
            "expected_view_revision": 0, "choices": {},
        }))
        .unwrap(),
    )
    .unwrap();
    let prepared_a =
        PreparedPriorityPass::prepare(&before, &decisions, "pilot:A", &env_a, LIVE).unwrap();

    // Reject silent reset to 0 and any regressed or advanced step_occurrence.
    for bad_occ in [0_u64, OCC - 1, OCC + 1] {
        assert!(matches!(
            prepared_a.continue_round(0, |cursor| {
                Ok(window_read(
                    cursor.seat,
                    cursor.revision,
                    cursor.event_sequence,
                    cursor.opportunity_sequence,
                    bad_occ,
                    true,
                    json!({"mode": "none"}),
                ))
            }),
            Err(PriorityContinuationError::StaleWindow)
        ));
    }

    let cont_a = prepared_a
        .continue_round(0, |cursor| {
            Ok(window_read(
                cursor.seat,
                cursor.revision,
                cursor.event_sequence,
                cursor.opportunity_sequence,
                OCC,
                true,
                json!({"mode": "none"}),
            ))
        })
        .unwrap();
    assert_eq!(cont_a.windows.len(), 1);
    assert_eq!(cont_a.windows[0].seat, "B");
    assert_eq!(cont_a.windows[0].outcome, WindowOutcome::PilotTaskIssued);
    let stage_a = prepared_a.stage_priority_handoff(&before, &cont_a).unwrap();
    let journals_a = prepared_a
        .stage_priority_journals(
            &before,
            &stage_a,
            &PriorityJournalContext {
                prior_commands: 0,
                prior_decisions: 0,
                semantics_fingerprint: FINGERPRINT.into(),
                priority_window_holds: BTreeMap::new(),
                rejected_attempts: 0,
                observation: Default::default(),
            },
        )
        .unwrap();
    let manifest_a = serde_json::to_vec(&json!({
        "schema_version": 3, "game_id": GAME,
        "final_state_hash": stage_a.checkpoint.state_hash,
        "status": "in_progress", "semantics_fingerprint": FINGERPRINT,
    }))
    .unwrap();
    record
        .commit_priority_handoff(&stage_a, &journals_a, &manifest_a)
        .unwrap();
    drop(record);

    // Reopen from disk: step_occurrence (phase_index) stays 7, never reset to 0.
    let mut reopened_record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let reopened = reopened_record.read_verified_checkpoint().unwrap();
    assert_eq!(reopened.revision(), 1);
    assert_eq!(
        serde_json::from_str::<u64>(reopened.state_member("phase_index").unwrap().get()).unwrap(),
        OCC
    );
    let reopened_decisions = PriorityDecisions::from_checkpoint(&reopened, LIVE).unwrap();
    let grant_b = reopened_decisions.grant_for("pilot:B", LIVE).unwrap();
    assert_eq!(grant_b.decision_id, "D2");
    let env_b = CommandEnvelope::decode(
        &serde_json::to_vec(&json!({
            "protocol_version": "3.0", "game_id": GAME, "command_id": "cmd-occ-b",
            "decision_id": grant_b.decision_id, "action_id": "pass", "capability": grant_b.token,
            "expected_view_revision": 1, "choices": {},
        }))
        .unwrap(),
    )
    .unwrap();
    let prepared_b =
        PreparedPriorityPass::prepare(&reopened, &reopened_decisions, "pilot:B", &env_b, LIVE)
            .unwrap();

    for bad_occ in [0_u64, OCC - 1, OCC + 1] {
        assert!(matches!(
            prepared_b.continue_round(1, |cursor| {
                Ok(window_read(
                    cursor.seat,
                    cursor.revision,
                    cursor.event_sequence,
                    cursor.opportunity_sequence,
                    bad_occ,
                    true,
                    json!({"mode": "none"}),
                ))
            }),
            Err(PriorityContinuationError::StaleWindow)
        ));
    }

    // Active yield on C is honored at preserved step_occurrence=7, handing off to D.
    let cont_b = prepared_b
        .continue_round(1, |cursor| {
            let (held, policy) = if cursor.seat == "C" {
                (false, seat_c_yield.clone())
            } else {
                (true, json!({"mode": "none"}))
            };
            Ok(window_read(
                cursor.seat,
                cursor.revision,
                cursor.event_sequence,
                cursor.opportunity_sequence,
                OCC,
                held,
                policy,
            ))
        })
        .unwrap();
    assert_eq!(cont_b.windows.len(), 2);
    assert_eq!(cont_b.windows[0].seat, "C");
    assert_eq!(cont_b.windows[0].outcome, WindowOutcome::SafeYield);
    assert_eq!(
        serde_json::from_str::<Value>(cont_b.windows[0].yield_policy.get()).unwrap(),
        seat_c_yield
    );
    assert_eq!(cont_b.windows[1].seat, "D");
    assert_eq!(cont_b.windows[1].outcome, WindowOutcome::PilotTaskIssued);
    assert_eq!(cont_b.decisions.pending().unwrap().actor(), "D");
    assert_eq!(cont_b.decisions.pending().unwrap().id(), "D3");

    let stage_b = prepared_b.stage_priority_handoff(&reopened, &cont_b).unwrap();
    let journals_b = prepared_b
        .stage_priority_journals(
            &reopened,
            &stage_b,
            &PriorityJournalContext {
                prior_commands: 1,
                prior_decisions: 1,
                semantics_fingerprint: FINGERPRINT.into(),
                priority_window_holds: BTreeMap::new(),
                rejected_attempts: 0,
                observation: Default::default(),
            },
        )
        .unwrap();
    let manifest_b = serde_json::to_vec(&json!({
        "schema_version": 3, "game_id": GAME,
        "final_state_hash": stage_b.checkpoint.state_hash,
        "status": "in_progress", "semantics_fingerprint": FINGERPRINT,
    }))
    .unwrap();
    reopened_record
        .commit_priority_handoff(&stage_b, &journals_b, &manifest_b)
        .unwrap();
    drop(reopened_record);

    let final_record = GameRecordDirectory::open(temp.path(), GAME).unwrap();
    let final_cp = final_record.read_verified_checkpoint().unwrap();
    assert_eq!(final_cp.revision(), 2);
    assert_eq!(
        serde_json::from_str::<u64>(final_cp.state_member("phase_index").unwrap().get()).unwrap(),
        OCC
    );
    assert_eq!(
        serde_json::from_str::<String>(final_cp.state_member("priority_player").unwrap().get())
            .unwrap(),
        "D"
    );
    assert_eq!(
        serde_json::from_str::<u64>(
            final_cp
                .state_member("opportunity_sequence")
                .unwrap()
                .get()
        )
        .unwrap(),
        3
    );
    let final_players: Value =
        serde_json::from_str(final_cp.state_member("players").unwrap().get()).unwrap();
    assert_eq!(final_players["C"]["yield_policy"], seat_c_yield);
}
