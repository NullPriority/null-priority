//! Stage the complete state of a priority handoff for a Game Record v3 commit.

use crate::browser_view::ObservationEvent;
use crate::checkpoint_io::{invalid, read_optional_member as optional_member};
use crate::fingerprint::write_value;
use crate::priority_authority::{
    is_next_revision, player_is_live, raw_player_in_game, read_eliminated_players,
};
use crate::{
    CommandReceipt, EncodedCheckpoint, PreparedPriorityPass, PriorityContinuation, TraceLevel,
    VerifiedCheckpoint,
};
use _np_rules_native::priority::PriorityFollowup;
use serde::Deserialize;
use serde_json::value::{RawValue, to_raw_value};
use std::collections::{BTreeMap, BTreeSet};
use std::io;

pub struct StagedPriorityHandoff {
    pub checkpoint: EncodedCheckpoint,
    pub receipt: CommandReceipt,
    pub event_suffix: Vec<u8>,
    pub opportunity_suffix: Vec<u8>,
    pub(crate) live_events: Vec<ObservationEvent>,
}

impl null_priority_native_record::PriorityHandoffCommit for StagedPriorityHandoff {
    fn checkpoint(&self) -> &EncodedCheckpoint {
        &self.checkpoint
    }
    fn event_suffix(&self) -> &[u8] {
        &self.event_suffix
    }
    fn opportunity_suffix(&self) -> &[u8] {
        &self.opportunity_suffix
    }
}

type Fields = BTreeMap<String, Box<RawValue>>;

impl PreparedPriorityPass {
    /// Stage all durable state changes through a newly issued priority
    /// decision. The caller commits the record and only then returns the
    /// receipt. Stack resolution and step advancement use their own owners.
    pub fn stage_priority_handoff(
        &self,
        before: &VerifiedCheckpoint,
        continued: &PriorityContinuation,
    ) -> io::Result<StagedPriorityHandoff> {
        if before.state_hash() != self.base_state_hash
            || continued.base_state_hash != self.base_state_hash
            || continued.command_id != self.command_id
            || !is_next_revision(before.revision(), self.revision)
        {
            return Err(invalid(
                "Priority transaction belongs to another command or checkpoint",
            ));
        }
        let PriorityFollowup::GivePriority(next) = &continued.stop else {
            return Err(invalid(
                "Priority round requires stack or turn continuation",
            ));
        };
        let pending = continued
            .decisions
            .pending()
            .ok_or_else(|| invalid("Priority continuation has no pending decision"))?;
        let last = continued
            .windows
            .last()
            .ok_or_else(|| invalid("Priority continuation has no new window"))?;
        if last.seat != *next
            || pending.actor() != next.as_str()
            || last.opportunity["decision_id"].as_str() != Some(pending.id())
        {
            return Err(invalid("Priority decision disagrees with the final window"));
        }
        let previous_sequence: u64 =
            optional_member(before, "opportunity_sequence")?.unwrap_or_default();
        if previous_sequence != continued.starting_opportunity_sequence {
            return Err(invalid(
                "Opportunity journal changed before staging the priority handoff",
            ));
        }

        let expected_opportunity = continued
            .starting_opportunity_sequence
            .checked_add(continued.windows.len() as u64)
            .ok_or_else(|| invalid("Opportunity sequence overflow"))?;
        if continued.opportunity_sequence != expected_opportunity {
            return Err(invalid(
                "Opportunity sequence disagrees with the staged priority windows",
            ));
        }

        let mut draft = before.draft();
        let mut players: BTreeMap<String, &RawValue> = before
            .state_member("players")
            .ok_or_else(|| invalid("Checkpoint has no players"))
            .and_then(|raw| serde_json::from_str(raw.get()).map_err(io::Error::other))?;
        let eliminated = read_eliminated_players(before)?;
        for window in &continued.windows {
            let raw_player = players
                .get(&window.seat)
                .copied()
                .ok_or_else(|| invalid("New priority window names an unknown player"))?;
            if !player_is_live(&window.seat, raw_player_in_game(raw_player)?, &eliminated) {
                return Err(invalid("Cannot grant priority to an inactive seat"));
            }
        }
        let mut seen_passes = BTreeSet::new();
        for passed in &continued.passes {
            if !seen_passes.insert(passed.as_str()) || passed == next {
                return Err(invalid(
                    "Priority pass prefix contains a duplicate or active seat",
                ));
            }
            let raw_player = players
                .get(passed)
                .copied()
                .ok_or_else(|| invalid("Priority pass prefix names an unknown player"))?;
            if !player_is_live(passed, raw_player_in_game(raw_player)?, &eliminated) {
                return Err(invalid("Priority pass prefix contains an inactive seat"));
            }
        }
        let updated = self.player_updates(&players, continued)?;
        let mut opportunity_suffix = Vec::new();
        for (index, window) in continued.windows.iter().enumerate() {
            let expected_seq = continued
                .starting_opportunity_sequence
                .checked_add(index as u64 + 1)
                .ok_or_else(|| invalid("Opportunity sequence overflow"))?;
            if window.opportunity["sequence"].as_u64() != Some(expected_seq) {
                return Err(invalid(
                    "Opportunity window rows are out of sequence order",
                ));
            }
            if index + 1 < continued.windows.len()
                && window.opportunity.get("decision_id").is_some()
            {
                return Err(invalid(
                    "Intermediate priority window unexpectedly issued a decision",
                ));
            }
            draft.append_opportunity(&window.opportunity)?;
            append_jsonl(&mut opportunity_suffix, &window.opportunity)?;
        }
        for (seat, player) in &updated {
            players.insert(seat.clone(), player.as_ref());
        }
        draft.set("players", &players)?;
        draft.set("revision", &self.revision)?;
        let event_sequence = self.last_pass_event(continued).id;
        draft.set("event_sequence", &event_sequence)?;
        draft.set("priority_player", next)?;
        draft.set("priority_passes", &continued.passes)?;
        draft.set("pending_decision", pending)?;
        draft.set("opportunity_sequence", &continued.opportunity_sequence)?;
        let mut counters: Fields = optional_member(before, "ref_counters")?.unwrap_or_default();
        let prior_decision_counter = counters
            .get("decision")
            .map(|value| serde_json::from_str::<u64>(value.get()))
            .transpose()
            .map_err(|_| invalid("Invalid decision counter"))?
            .unwrap_or_default();
        if continued.decisions.counter() <= prior_decision_counter {
            return Err(invalid("Decision counter did not advance for handoff"));
        }
        counters.insert(
            "decision".into(),
            to_raw_value(&continued.decisions.counter()).map_err(io::Error::other)?,
        );
        draft.set("ref_counters", &counters)?;

        let trace = optional_member::<TraceConfig>(before, "config")?
            .and_then(|config| config.trace_level)
            .unwrap_or(TraceLevel::Standard);
        let event_suffix = encode_trace_events(self.round_events(continued), trace)?;
        let checkpoint =
            draft.encode_with_capabilities(&continued.decisions.checkpoint_capabilities())?;
        let receipt = self
            .receipt(self.revision, event_sequence)
            .map_err(|_| invalid("Priority handoff receipt disagrees with the event range"))?;
        Ok(StagedPriorityHandoff {
            checkpoint,
            receipt,
            event_suffix,
            opportunity_suffix,
            live_events: self.round_events(continued).map(ObservationEvent::from).collect(),
        })
    }

    pub(crate) fn player_updates(
        &self,
        players: &BTreeMap<String, &RawValue>,
        continued: &PriorityContinuation,
    ) -> io::Result<Fields> {
        let mut updated = Fields::from([(
            self.actor.clone(),
            to_raw_value(&self.actor_state).map_err(io::Error::other)?,
        )]);
        for window in &continued.windows {
            let player = updated
                .get(&window.seat)
                .map(Box::as_ref)
                .or_else(|| players.get(&window.seat).copied())
                .ok_or_else(|| invalid("New priority window names an unknown player"))?;
            let mut fields: Fields =
                serde_json::from_str(player.get()).map_err(io::Error::other)?;
            let mut stats: Fields = fields
                .get("stats")
                .map(|value| serde_json::from_str(value.get()))
                .transpose()
                .map_err(io::Error::other)?
                .unwrap_or_default();
            stats.insert(
                "decision_optimization".into(),
                to_raw_value(&window.optimization).map_err(io::Error::other)?,
            );
            fields.insert(
                "stats".into(),
                to_raw_value(&stats).map_err(io::Error::other)?,
            );
            fields.insert("yield_policy".into(), window.yield_policy.clone());
            updated.insert(
                window.seat.clone(),
                to_raw_value(&fields).map_err(io::Error::other)?,
            );
        }
        Ok(updated)
    }
}

#[derive(Deserialize)]
pub(crate) struct TraceConfig {
    pub(crate) trace_level: Option<TraceLevel>,
}

pub(crate) fn encode_trace_events<'a>(
    events: impl IntoIterator<Item = &'a crate::GameEvent>,
    trace: TraceLevel,
) -> io::Result<Vec<u8>> {
    let mut event_suffix = Vec::new();
    for event in events {
        if let Some(row) = event.trace_row(trace) {
            append_jsonl(&mut event_suffix, &row)?;
        }
    }
    Ok(event_suffix)
}

pub(crate) fn append_jsonl(output: &mut Vec<u8>, row: &impl serde::Serialize) -> io::Result<()> {
    let raw = to_raw_value(row).map_err(io::Error::other)?;
    let mut buffer = String::new();
    write_value(&mut buffer, &raw).map_err(|_| invalid("Invalid canonical journal row"))?;
    output.extend_from_slice(buffer.as_bytes());
    output.push(b'\n');
    Ok(())
}
