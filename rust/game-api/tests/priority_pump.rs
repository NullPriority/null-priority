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
