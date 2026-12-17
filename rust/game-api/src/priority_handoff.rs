//! Stage the complete state of a priority handoff for a Game Record v3 commit.

use crate::browser_view::ObservationEvent;
use crate::fingerprint::write_value;
use crate::{
    CommandReceipt, EncodedCheckpoint, PreparedPriorityPass, PriorityContinuation, TraceLevel,
    VerifiedCheckpoint,
};
use _quorune_rules_native::priority::PriorityFollowup;
use serde::Deserialize;
use serde_json::value::{RawValue, to_raw_value};
use std::collections::BTreeMap;
use std::io;

pub struct StagedPriorityHandoff {
    pub checkpoint: EncodedCheckpoint,
    pub receipt: CommandReceipt,
    pub event_suffix: Vec<u8>,
    pub opportunity_suffix: Vec<u8>,
    pub(crate) live_events: Vec<ObservationEvent>,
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
        if last.seat != *next || last.opportunity["decision_id"].as_str() != Some(pending.id()) {
            return Err(invalid("Priority decision disagrees with the final window"));
        }
        let previous_sequence: u64 =
            optional_member(before, "opportunity_sequence")?.unwrap_or_default();
        if previous_sequence != continued.starting_opportunity_sequence {
            return Err(invalid(
                "Opportunity journal changed before staging the priority handoff",
            ));
        }

        let mut draft = before.draft();
        let mut players: BTreeMap<String, &RawValue> = before
            .state_member("players")
            .ok_or_else(|| invalid("Checkpoint has no players"))
            .and_then(|raw| serde_json::from_str(raw.get()).map_err(io::Error::other))?;
        let updated = self.player_updates(&players, continued)?;
        let mut opportunity_suffix = Vec::new();
        for window in &continued.windows {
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
        counters.insert(
            "decision".into(),
            to_raw_value(&continued.decisions.counter()).map_err(io::Error::other)?,
        );
        draft.set("ref_counters", &counters)?;

        #[derive(Deserialize)]
        struct Configuration {
            trace_level: Option<TraceLevel>,
        }
        let trace = optional_member::<Configuration>(before, "config")?
            .and_then(|config| config.trace_level)
            .unwrap_or(TraceLevel::Standard);
        let mut event_suffix = Vec::new();
        for event in self.round_events(continued) {
            if let Some(row) = event.trace_row(trace) {
                append_jsonl(&mut event_suffix, &row)?;
            }
        }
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

fn optional_member<T: serde::de::DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &str,
) -> io::Result<Option<T>> {
    checkpoint
        .state_member(name)
        .map(|raw| serde_json::from_str(raw.get()))
        .transpose()
        .map_err(io::Error::other)
}

pub(crate) fn append_jsonl(output: &mut Vec<u8>, row: &impl serde::Serialize) -> io::Result<()> {
    let raw = to_raw_value(row).map_err(io::Error::other)?;
    let mut buffer = String::new();
    write_value(&mut buffer, &raw).map_err(|_| invalid("Invalid canonical journal row"))?;
    output.extend_from_slice(buffer.as_bytes());
    output.push(b'\n');
    Ok(())
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}
