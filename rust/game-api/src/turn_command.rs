//! Complete a final pass through a represented step and its first decision.

use crate::browser_view::ObservationEvent;
use crate::checkpoint_io::{
    invalid, read_draft_field, read_draft_optional as optional, unsupported,
};
use crate::priority_authority::TurnControls;
use crate::priority_handoff::{TraceConfig, append_jsonl, encode_trace_events};
use crate::priority_journal::shuffle_counts;
use crate::{
    CheckpointDraft, GameEvent, PreparedPriorityPass, PriorityContinuation, PriorityDecisions,
    PriorityReadCursor, PriorityWindowRead, ScheduledStepEntry, StagedPriorityHandoff,
    StepEntryPreparation, StepSkipSource, TraceLevel, VerifiedCheckpoint, WindowOutcome,
    plan_priority_window, prepare_step_entry, step_entry_target,
};
use serde::de::DeserializeOwned;
use serde_json::Value;
use std::{collections::BTreeMap, io};

/// The Rust rules implementation supplies effects that require live
/// battlefield reads and certifies that it reached a stable priority window.
/// It returns Unsupported for unrepresented effects or decisions.
pub trait NativeStepRules {
    fn retained_mana(
        &mut self,
        prior: &VerifiedCheckpoint,
    ) -> io::Result<BTreeMap<String, Vec<String>>>;
    fn static_skips(
        &mut self,
        state: &CheckpointDraft<'_>,
        step: &str,
    ) -> io::Result<Vec<StepSkipSource>>;

    fn before_entry(
        &mut self,
        state: &mut CheckpointDraft<'_>,
        step: &StepRuleContext,
    ) -> io::Result<Vec<GameEvent>>;
    fn after_entry(
        &mut self,
        state: &mut CheckpointDraft<'_>,
        step: &StepRuleContext,
    ) -> io::Result<Vec<GameEvent>>;
    fn read_priority(
        &mut self,
        state: &CheckpointDraft<'_>,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead>;
}

pub struct StepRuleContext {
    pub phase: &'static str,
    pub step: &'static str,
    pub active_player: String,
    pub carry_held_triggers: bool,
}

pub(crate) struct CompletedTurnCommand {
    pub staged: StagedPriorityHandoff,
    pub decisions: PriorityDecisions,
    pub controls: TurnControls,
}

pub(crate) fn stage_turn_command(
    before: &VerifiedCheckpoint,
    pass: &PreparedPriorityPass,
    round: &PriorityContinuation,
    owner: &mut dyn NativeStepRules,
) -> io::Result<CompletedTurnCommand> {
    let retained = owner.retained_mana(before)?;
    let boundary = pass.prepare_step_boundary(before, round, &retained)?;
    let mut draft = before.draft();
    let ScheduledStepEntry::Enter {
        carry_held_triggers,
        ..
    } = boundary.turn.entry
    else {
        return Err(unsupported("Cleanup has no native continuation"));
    };
    boundary.apply(before, &mut draft)?;
    let mut events = boundary.mana.events;
    if let Some(combat) = boundary.combat_end {
        events.push(combat.event);
    }
    let identity = {
        let mut cycles = 0;
        loop {
            cycles += 1;
            if cycles > 1000 {
                return Err(invalid("Too many automatic step transitions"));
            }
            let (_, step) = step_entry_target(&draft)?;
            let static_skips = owner.static_skips(&draft, step)?;
            match prepare_step_entry(before, &mut draft, &static_skips, None)? {
                StepEntryPreparation::Enter(identity) => break identity,
                StepEntryPreparation::Skipped { events: skipped } => events.extend(skipped),
                _ => {
                    return Err(unsupported(
                        "The upcoming step needs a different decision owner",
                    ));
                }
            }
        }
    };
    let step = StepRuleContext {
        phase: identity.phase,
        step: identity.step,
        active_player: identity.active_player.clone(),
        carry_held_triggers,
    };
    let entered = identity.apply(&mut draft)?;
    let first = current_sequence(&draft)?;
    let preceding = owner.before_entry(&mut draft, &step)?;
    append_events(&draft, first, &mut events, preceding)?;
    let begin = entered.finish(&mut draft)?;
    let began = begin.id;
    events.push(begin);
    let entry_events = owner.after_entry(&mut draft, &step)?;
    append_events(&draft, began, &mut events, entry_events)?;
    if optional::<Value>(&draft, "pending_decision")?.is_some_and(|decision| !decision.is_null())
        || optional::<Option<String>>(&draft, "priority_player")?
            .flatten()
            .is_some()
        || optional::<bool>(&draft, "game_over")?.unwrap_or_default()
        || optional::<String>(&draft, "active_player")?.as_deref() != Some(&step.active_player)
        || field::<String>(&draft, "phase")? != step.phase
        || field::<String>(&draft, "step")? != step.step
        || field::<u64>(&draft, "revision")? != pass.revision
        || shuffle_counts(before)? != shuffle_counts_from(&draft)?
        || events.iter().any(|event| event.code == "stack.resolve")
    {
        return Err(unsupported("Step effects require a different replay owner"));
    }
    // CR 117.3a and 800.4j grant the first live seat from the active player's
    // established position in the current direction after the step settles.
    let controls = TurnControls::read_draft(&draft)?;
    let seats = crate::priority_execution::scheduler_order(
        field(&draft, "turn_order")?,
        draft.state_member("turn_direction"),
    )?;
    let seat = first_live_seat(&seats, &step.active_player, |candidate| {
        controls.is_live(candidate)
    })?;
    let control = controls.for_actor(Some(seat))?;
    let epoch: u64 = optional(&draft, "priority_epoch")?.unwrap_or_default();
    let epoch = crate::combat_end::next_event_id(epoch, "Priority epoch overflow")?;
    draft.set("priority_epoch", &epoch)?;
    draft.set("priority_player", &seat)?;
    draft.set("priority_passes", &Vec::<String>::new())?;
    draft.remove("post_resolution_priority_seat")?;
    let sequence = current_sequence(&draft)?;
    let opportunity: u64 = field(&draft, "opportunity_sequence")?;
    let window = owner.read_priority(
        &draft,
        PriorityReadCursor {
            seat,
            revision: pass.revision,
            event_sequence: sequence,
            opportunity_sequence: opportunity,
            passes: &[],
        },
    )?;
    if window.controller.as_deref() != control.controller
        || window.frame.seat != *seat
        || window.frame.phase != step.phase
        || window.frame.step != step.step
        || window.frame.revision != pass.revision
        || window.frame.event_sequence != sequence
        || window.frame.opportunity_sequence != opportunity
        || window.frame.priority_epoch != epoch
        || window.frame.active_player.as_deref() != Some(&step.active_player)
        || optional::<u64>(&draft, "turn_sequence")? != Some(window.frame.turn_sequence)
        || window.frame.stack
            != field::<Vec<crate::priority_pump::PriorityStackItem>>(&draft, "stack")?
    {
        return Err(invalid("The settled step and its priority read disagree"));
    }
    let plan = plan_priority_window(&window.frame, &window.offers, control, &round.decisions)
        .map_err(|_| invalid("The settled step has an invalid priority catalog"))?;
    if plan.outcome != WindowOutcome::PilotTaskIssued {
        return Err(unsupported(
            "The entered step requires another automatic priority round",
        ));
    }
    let pending = plan
        .decisions
        .pending()
        .ok_or_else(|| invalid("No decision after step entry"))?;
    let mut players: BTreeMap<String, Value> = field(&draft, "players")?;
    let player = players
        .get_mut(seat)
        .and_then(Value::as_object_mut)
        .ok_or_else(|| invalid("Missing priority player"))?;
    let stats = player
        .entry("stats")
        .or_insert_with(|| Value::Object(Default::default()))
        .as_object_mut()
        .ok_or_else(|| invalid("Invalid priority player statistics"))?;
    stats.insert(
        "decision_optimization".into(),
        serde_json::to_value(&plan.optimization).map_err(io::Error::other)?,
    );
    player.insert(
        "yield_policy".into(),
        serde_json::from_str(plan.yield_policy.get()).map_err(io::Error::other)?,
    );
    draft.set("players", &players)?;
    draft.set("pending_decision", pending)?;
    let mut counters: BTreeMap<String, u64> = optional(&draft, "ref_counters")?.unwrap_or_default();
    counters.insert("decision".into(), plan.decisions.counter());
    draft.set("ref_counters", &counters)?;
    draft.set("opportunity_sequence", &plan.opportunity["sequence"])?;
    draft.append_opportunity(&plan.opportunity)?;

    let trace = optional::<TraceConfig>(&draft, "config")?
        .and_then(|config| config.trace_level)
        .unwrap_or(TraceLevel::Standard);
    let event_suffix = encode_trace_events(pass.round_events(round).chain(&events), trace)?;
    let mut opportunity_suffix = Vec::new();
    for row in round
        .windows
        .iter()
        .map(|window| &window.opportunity)
        .chain(std::iter::once(&plan.opportunity))
    {
        append_jsonl(&mut opportunity_suffix, row)?;
    }
    let checkpoint = draft.encode_with_capabilities(&plan.decisions.checkpoint_capabilities())?;
    let receipt = pass
        .receipt(pass.revision, sequence)
        .map_err(|_| invalid("The step receipt has an invalid event range"))?;
    Ok(CompletedTurnCommand {
        staged: StagedPriorityHandoff {
            checkpoint,
            receipt,
            event_suffix,
            opportunity_suffix,
            live_events: pass
                .round_events(round)
                .chain(&events)
                .map(ObservationEvent::from)
                .collect(),
        },
        decisions: plan.decisions,
        controls,
    })
}

fn first_live_seat<'a>(
    seats: &'a [String],
    active_player: &str,
    is_live: impl Fn(&str) -> bool,
) -> io::Result<&'a str> {
    let anchor = seats
        .iter()
        .position(|seat| seat == active_player)
        .ok_or_else(|| invalid("The active player has no physical seat"))?;
    seats[anchor..]
        .iter()
        .chain(&seats[..anchor])
        .map(String::as_str)
        .find(|seat| is_live(seat))
        .ok_or_else(|| invalid("No active seat can take priority"))
}

fn append_events(
    draft: &CheckpointDraft<'_>,
    start: u64,
    events: &mut Vec<GameEvent>,
    next: Vec<GameEvent>,
) -> io::Result<()> {
    let revision: u64 = field(draft, "revision")?;
    let mut sequence = start;
    for event in &next {
        sequence = crate::combat_end::next_event_id(sequence, "Step event sequence overflow")?;
        if event.id != sequence || event.revision != revision {
            return Err(invalid("Step rule event breaks the command sequence"));
        }
    }
    if current_sequence(draft)? != sequence {
        return Err(invalid("Step events and checkpoint cursor disagree"));
    }
    events.extend(next);
    Ok(())
}

fn current_sequence(draft: &CheckpointDraft<'_>) -> io::Result<u64> {
    field(draft, "event_sequence")
}

fn shuffle_counts_from(draft: &CheckpointDraft<'_>) -> io::Result<BTreeMap<String, u64>> {
    let raw = draft
        .state_member("players")
        .ok_or_else(|| invalid("Missing step players"))?;
    crate::priority_journal::player_shuffle_counts(raw)
}

fn field<T: DeserializeOwned>(draft: &CheckpointDraft<'_>, key: &str) -> io::Result<T> {
    read_draft_field(draft, key, "Missing step command checkpoint field")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::priority_execution::scheduler_order;
    use serde_json::value::to_raw_value;

    #[test]
    fn first_live_seat_respects_turn_reversal_and_skips_eliminated_seats() {
        let roster = vec!["A".into(), "B".into(), "C".into(), "D".into()];
        let reversed_raw = to_raw_value(&serde_json::json!({ "version": 1, "reversals": 1 })).unwrap();
        let reversed = scheduler_order(roster.clone(), Some(&reversed_raw)).unwrap();
        assert_eq!(reversed, vec!["A", "D", "C", "B"]);

        // Active player A is eliminated -> reversed order hands priority to D (not B).
        assert_eq!(
            first_live_seat(&reversed, "A", |seat| matches!(seat, "B" | "D")).unwrap(),
            "D"
        );
        // Forward order hands priority to B.
        assert_eq!(
            first_live_seat(&roster, "A", |seat| matches!(seat, "B" | "D")).unwrap(),
            "B"
        );
        // Wrap-around works when active player is near the end.
        assert_eq!(
            first_live_seat(&reversed, "B", |seat| seat == "A").unwrap(),
            "A"
        );
        assert!(first_live_seat(&roster, "Z", |_| true).is_err());
        assert!(first_live_seat(&roster, "A", |_| false).is_err());
    }
}
