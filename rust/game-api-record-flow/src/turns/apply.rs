//! Write-side restoration, explicit core-gap gating, and cold-reopen
//! round-trip verification for the 21 saved-game v3 `turns` continuation fields.
//!
//! Validates all cross-field invariants before mutating `draft` or `state`
//! (rollback-on-error). Returns `io::ErrorKind::Unsupported` explicitly for
//! fields lacking a `rules-runtime` core owner (`next_player_untap_restrictions`,
//! step/phase-level `ScheduledTurnSkip`, `TurnEntry.skip_steps`,
//! `upkeep_completed: true`, and inserted phase/step queues outside the draft layer).
//! Note: `layers::expire_on_turn_advance` and `layers::expire_on_upkeep` are
//! already owned in `rules-runtime/src/game/layers/modifiers.rs` (called from
//! `scheduler/execution.rs`); live `State` agenda setters remain an external
//! glue seam for `apply_turns`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::state::State;
use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::native_record::admission::{
    read_unique_raw_map, set_or_remove_json, validate_trimmed_id,
};
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AdditionalBeginningPhases, AdditionalEndStepsSchedule, KNOWN_STEP_NAMES, LegacyTurnEntry,
    MAX_REVERSAL_COUNT, MainPhaseCombatPlan, NextPlayerUntapRestriction, ScheduledTurnSkip,
    SkipBoundary, SkipScope, TurnsAdmissionInput, read_turns, wire_step,
};

/// Validate all cross-field invariants without mutating any state.
fn validate_before_apply(input: &TurnsAdmissionInput) -> io::Result<()> {
    if input.turn_order.is_empty() {
        return Err(malformed("state.turn_order"));
    }
    let mut known = BTreeSet::new();
    for seat in &input.turn_order {
        validate_trimmed_id(seat, "state.turn_order")?;
        if !known.insert(seat.as_str()) {
            return Err(malformed("state.turn_order"));
        }
    }
    if !known.contains(input.active_player.as_str()) {
        return Err(malformed("state.active_player"));
    }
    if wire_step(&input.phase, &input.step_name) != Some(input.step) {
        return Err(malformed("state.step"));
    }
    if input.turn_reversal_count > MAX_REVERSAL_COUNT {
        return Err(malformed("state.turn_direction"));
    }
    if let Some(ref cur) = input.current_turn {
        validate_trimmed_id(&cur.turn_id, "state.current_turn")?;
        if cur.player != input.active_player {
            return Err(malformed("state.current_turn.player"));
        }
        if input.turn_sequence > 0 && cur.created_sequence >= input.turn_sequence {
            return Err(malformed("state.current_turn.created_sequence"));
        }
        validate_skip_steps(&cur.skip_steps, "state.current_turn.skip_steps")?;
    }
    if let Some(ref last) = input.last_normal_turn_player
        && !known.contains(last.as_str())
    {
        return Err(malformed("state.last_normal_turn_player"));
    }
    let mut ids = BTreeSet::new();
    if let Some(ref cur) = input.current_turn {
        ids.insert(cur.turn_id.as_str());
    }
    for extra in &input.extra_turns {
        validate_trimmed_id(&extra.turn_id, "state.extra_turns")?;
        if !ids.insert(extra.turn_id.as_str())
            || !known.contains(extra.player.as_str())
            || extra.source.is_none()
            || extra.extra == Some(false)
            || extra.created_sequence > input.turn_sequence
        {
            return Err(malformed("state.extra_turns"));
        }
        validate_skip_steps(&extra.skip_steps, "state.extra_turns.skip_steps")?;
    }
    let mut grant_ids = BTreeSet::new();
    let mut whole_turn_seats = BTreeSet::new();
    for skip in &input.scheduled_turn_skips {
        validate_trimmed_id(&skip.grant_id, "state.scheduled_turn_skips")?;
        if !grant_ids.insert(skip.grant_id.as_str())
            || !known.contains(skip.player.as_str())
            || skip.spec.count == 0
            || (skip.spec.boundary != SkipBoundary::Turn && skip.spec.count != 1)
        {
            return Err(malformed("state.scheduled_turn_skips"));
        }
        let scope_ok = match skip.spec.scope {
            SkipScope::Next => {
                skip.spec.boundary != SkipBoundary::Main && skip.turn_sequence.is_none()
            }
            SkipScope::ThisTurn => {
                skip.spec.boundary == SkipBoundary::Combat && skip.turn_sequence.is_some()
            }
            SkipScope::AllOfNextTurn => skip.spec.boundary == SkipBoundary::Combat,
            SkipScope::AllOfThisTurn => {
                skip.turn_sequence.is_some()
                    && matches!(
                        skip.spec.boundary,
                        SkipBoundary::Draw | SkipBoundary::Main | SkipBoundary::Combat
                    )
            }
        };
        if !scope_ok {
            return Err(malformed("state.scheduled_turn_skips"));
        }
        if let Some(bound) = skip.turn_sequence
            && (bound != input.turn_sequence || skip.player != input.active_player)
        {
            return Err(malformed("state.scheduled_turn_skips"));
        }
        if skip.spec.boundary == SkipBoundary::Turn
            && !whole_turn_seats.insert(skip.player.as_str())
        {
            return Err(malformed("state.scheduled_turn_skips"));
        }
    }
    let mut prev_untap_player: Option<&str> = None;
    for item in &input.next_player_untap_restrictions {
        if item.schema_version != 1 || !known.contains(item.player.as_str()) {
            return Err(malformed("state.next_player_untap_restrictions"));
        }
        if let Some(prev) = prev_untap_player
            && item.player.as_str() <= prev
        {
            return Err(malformed("state.next_player_untap_restrictions"));
        }
        prev_untap_player = Some(item.player.as_str());
    }
    if let Some(ref history) = input.turn_history
        && (history.schema_version != 1 || history.turn_sequence > input.turn_sequence)
    {
        return Err(malformed("state.turn_history"));
    }
    for seat in input.player_last_upkeep_timestamp.keys() {
        if !known.contains(seat.as_str()) {
            return Err(malformed("state.players"));
        }
    }
    Ok(())
}

/// Apply all 21 `turns` fields onto a transient `CheckpointDraft`, restoring
/// dropped or mutated fields while enforcing canonical wire omission for empty
/// or zero defaults.
///
/// Validates all invariants before mutating `draft` (rollback-on-error).
pub fn apply_to_draft(
    input: &TurnsAdmissionInput,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_before_apply(input)?;

    // Build all serialized payloads before issuing any mutation to `draft`.
    let current_turn_val = input.current_turn.as_ref().map(encode_turn_entry);
    let extra_turns_val: Vec<Value> = input.extra_turns.iter().map(encode_turn_entry).collect();
    let beginning_val = input
        .additional_beginning_phases
        .as_ref()
        .map(encode_additional_beginning);
    let end_steps_val = input
        .additional_end_steps
        .as_ref()
        .map(encode_additional_end_steps);
    let legacy_combats_val = input
        .main_phase_extra_combats
        .as_ref()
        .map(encode_combat_plan);
    let combat_schedule_val = input
        .main_phase_combat_schedule
        .as_ref()
        .map(encode_combat_plan);
    let skips_val: Vec<Value> = input
        .scheduled_turn_skips
        .iter()
        .map(encode_scheduled_skip)
        .collect();
    let untap_val: Vec<Value> = input
        .next_player_untap_restrictions
        .iter()
        .map(encode_untap_restriction)
        .collect();
    let history_raw: Option<Box<RawValue>> = input
        .turn_history
        .as_ref()
        .map(|h| RawValue::from_string(h.raw_json.clone()).map_err(|_| malformed("state.turn_history")))
        .transpose()?;
    let updated_players = build_updated_players(draft, &input.player_last_upkeep_timestamp)?;

    // Commit onto `draft` only after all payloads are constructed.
    draft.set("active_player", &input.active_player)?;
    draft.set("turn_sequence", &input.turn_sequence)?;
    draft.set("phase", &input.phase)?;
    draft.set("step", &input.step_name)?;
    draft.set("phase_index", &input.phase_index)?;

    set_or_remove_json(draft, "current_turn", current_turn_val.as_ref())?;
    set_or_remove_json(
        draft,
        "last_normal_turn_player",
        input.last_normal_turn_player.as_ref(),
    )?;
    if extra_turns_val.is_empty() {
        draft.remove("extra_turns")?;
    } else {
        draft.set("extra_turns", &extra_turns_val)?;
    }

    if input.extra_combat_phases == 0 {
        draft.remove("extra_combat_phases")?;
    } else {
        draft.set("extra_combat_phases", &input.extra_combat_phases)?;
    }
    if input.inserted_main_phase_count == 0 {
        draft.remove("inserted_main_phase_count")?;
    } else {
        draft.set("inserted_main_phase_count", &input.inserted_main_phase_count)?;
    }
    set_or_remove_json(draft, "additional_beginning_phases", beginning_val.as_ref())?;
    set_or_remove_json(draft, "additional_end_steps", end_steps_val.as_ref())?;
    set_or_remove_json(
        draft,
        "main_phase_extra_combats",
        legacy_combats_val.as_ref(),
    )?;
    set_or_remove_json(
        draft,
        "main_phase_combat_schedule",
        combat_schedule_val.as_ref(),
    )?;
    if skips_val.is_empty() {
        draft.remove("scheduled_turn_skips")?;
    } else {
        draft.set("scheduled_turn_skips", &skips_val)?;
    }
    if untap_val.is_empty() {
        draft.remove("next_player_untap_restrictions")?;
    } else {
        draft.set("next_player_untap_restrictions", &untap_val)?;
    }
    match history_raw {
        Some(ref raw) => draft.set("turn_history", raw)?,
        None => draft.remove("turn_history")?,
    }
    set_or_remove_json(draft, "upkeep_completed", input.upkeep_completed.as_ref())?;
    if input.turn_reversal_count == 0 {
        draft.remove("turn_direction")?;
    } else {
        let dir = json!({
            "version": 1u64,
            "reversals": input.turn_reversal_count,
        });
        draft.set("turn_direction", &dir)?;
    }
    if let Some(players_raw) = updated_players {
        draft.set("players", &players_raw)?;
    }
    Ok(())
}

/// Check whether all fields in `input` have a `rules-runtime` core owner.
///
/// Explicitly returns `io::ErrorKind::Unsupported` for any missing core feature:
/// - `next_player_untap_restrictions`
/// - step/phase-level `ScheduledTurnSkip`
/// - `TurnEntry.skip_steps`
/// - `upkeep_completed: true` (`false` is accepted for real baseline checkpoints)
/// - inserted phase/step queues outside the draft layer
pub fn check_core_support(input: &TurnsAdmissionInput) -> io::Result<()> {
    if !input.next_player_untap_restrictions.is_empty() {
        return Err(unsupported("state.next_player_untap_restrictions"));
    }
    if input.has_step_level_skips() {
        return Err(unsupported("state.scheduled_turn_skips"));
    }
    if input.has_entry_skip_steps() {
        return Err(unsupported("state.current_turn.skip_steps"));
    }
    if input.upkeep_completed == Some(true) {
        return Err(unsupported("state.upkeep_completed"));
    }
    if input.has_inserted_queues() {
        return Err(unsupported("state.inserted_turn_queues"));
    }
    Ok(())
}

/// Apply validated `turns` input against both the `rules-runtime` `State` and
/// a transient `CheckpointDraft`.
///
/// Validates all invariants and core-feature support before mutating either
/// target (rollback-on-error).
pub fn apply_turns(
    input: &TurnsAdmissionInput,
    _state: &mut State,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_before_apply(input)?;
    check_core_support(input)?;
    apply_to_draft(input, draft)
}

/// Re-read a cold-reopened checkpoint and verify it matches the expected
/// validated `TurnsAdmissionInput`.
pub fn verify_round_trip(
    expected: &TurnsAdmissionInput,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_turns(reopened)?;
    if &actual != expected {
        return Err(malformed("state.turns_round_trip_mismatch"));
    }
    Ok(())
}

fn validate_skip_steps(steps: &[String], path: &str) -> io::Result<()> {
    let mut seen = BTreeSet::new();
    for step in steps {
        if !KNOWN_STEP_NAMES.contains(&step.as_str()) || !seen.insert(step.as_str()) {
            return Err(malformed(path));
        }
    }
    Ok(())
}

fn encode_turn_entry(entry: &LegacyTurnEntry) -> Value {
    let mut map = serde_json::Map::new();
    map.insert("turn_id".into(), json!(entry.turn_id));
    map.insert("player".into(), json!(entry.player));
    if let Some(ref source) = entry.source {
        map.insert("source".into(), json!(source));
    }
    if entry.created_sequence > 0 {
        map.insert("created_sequence".into(), json!(entry.created_sequence));
    }
    if !entry.skip_steps.is_empty() {
        map.insert("skip_steps".into(), json!(entry.skip_steps));
    }
    if let Some(extra) = entry.extra {
        map.insert("extra".into(), json!(extra));
    }
    Value::Object(map)
}

fn encode_additional_beginning(val: &AdditionalBeginningPhases) -> Value {
    json!({
        "pending": val.pending,
        "active": val.active,
        "draws_completed": val.draws_completed,
    })
}

fn encode_additional_end_steps(val: &AdditionalEndStepsSchedule) -> Value {
    json!({
        "schema_version": val.schema_version,
        "turn_sequence": val.turn_sequence,
        "entered": val.entered,
        "pending": val.pending,
    })
}

fn encode_combat_plan(plan: &MainPhaseCombatPlan) -> Value {
    let pending: Vec<Value> = plan
        .pending
        .iter()
        .map(|item| {
            json!({
                "kind": item.kind.wire(),
                "grant": item.grant,
            })
        })
        .collect();
    let mut map = serde_json::Map::new();
    map.insert("schema_version".into(), json!(plan.schema_version));
    map.insert("after_phase".into(), json!(plan.after_phase.wire()));
    map.insert("turn_sequence".into(), json!(plan.turn_sequence));
    map.insert("pending".into(), Value::Array(pending));
    map.insert("engaged".into(), json!(plan.engaged));
    map.insert("combat_grant".into(), json!(plan.combat_grant));
    if plan.reached_added_main {
        map.insert("reached_added_main".into(), json!(true));
    }
    Value::Object(map)
}

fn encode_scheduled_skip(skip: &ScheduledTurnSkip) -> Value {
    json!({
        "grant_id": skip.grant_id,
        "player": skip.player,
        "spec": {
            "boundary": skip.spec.boundary.wire(),
            "scope": skip.spec.scope.wire(),
            "count": skip.spec.count,
        },
        "turn_sequence": skip.turn_sequence,
    })
}

fn encode_untap_restriction(item: &NextPlayerUntapRestriction) -> Value {
    json!({
        "schema_version": item.schema_version,
        "player": item.player,
        "scope": item.scope.wire(),
    })
}

fn build_updated_players(
    draft: &CheckpointDraft<'_>,
    timestamps: &BTreeMap<String, u64>,
) -> io::Result<Option<Box<RawValue>>> {
    let Some(raw) = draft.state_member("players") else {
        return Ok(None);
    };
    let mut players = read_unique_raw_map(raw, "state.players")?;
    for (seat, &ts) in timestamps {
        let Some(praw) = players.get(seat) else {
            return Err(malformed("state.players"));
        };
        let mut pmap = read_unique_raw_map(praw, "state.players")?;
        if ts == 0 {
            pmap.remove("last_upkeep_timestamp");
        } else {
            pmap.insert(
                "last_upkeep_timestamp".into(),
                serde_json::value::to_raw_value(&ts).map_err(|_| malformed("state.players"))?,
            );
        }
        players.insert(
            seat.clone(),
            serde_json::value::to_raw_value(&pmap).map_err(|_| malformed("state.players"))?,
        );
    }
    Ok(Some(
        serde_json::value::to_raw_value(&players).map_err(|_| malformed("state.players"))?,
    ))
}
