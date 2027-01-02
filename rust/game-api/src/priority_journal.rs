//! The browser's accepted manual pass journal rows in Game Record v3.

use crate::checkpoint_io::invalid;
use crate::priority_authority::is_next_revision;
use crate::priority_handoff::append_jsonl;
use crate::{PreparedPriorityPass, RequestFingerprint, StagedPriorityHandoff, VerifiedCheckpoint};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json, value::RawValue};
use std::{collections::BTreeMap, io};

#[derive(Default, Deserialize, Serialize)]
pub struct DecisionObservation {
    pub projected_state_hash: Option<String>,
    pub observation_revision: Option<u64>,
    pub observation_base_hash: Option<String>,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct PriorityHoldSnapshot {
    pub steps: Vec<String>,
    pub preserve_empty: bool,
}

/// Sequence and observation information from the record owner. These values
/// describe the committed journal prefix and the exact command environment.
#[derive(Deserialize)]
pub struct PriorityJournalContext {
    pub prior_commands: u64,
    pub prior_decisions: u64,
    pub semantics_fingerprint: String,
    #[serde(default)]
    pub priority_window_holds: BTreeMap<String, PriorityHoldSnapshot>,
    #[serde(default)]
    pub rejected_attempts: u64,
    #[serde(default)]
    pub observation: DecisionObservation,
}

pub struct StagedPriorityJournals {
    pub command_suffix: Vec<u8>,
    pub decision_suffix: Vec<u8>,
    pub(crate) prior_state_hash: String,
    pub(crate) next_state_hash: String,
}

impl null_priority_native_record::PriorityJournalsCommit for StagedPriorityJournals {
    fn prior_state_hash(&self) -> &str {
        &self.prior_state_hash
    }
    fn next_state_hash(&self) -> &str {
        &self.next_state_hash
    }
    fn command_suffix(&self) -> &[u8] {
        &self.command_suffix
    }
    fn decision_suffix(&self) -> &[u8] {
        &self.decision_suffix
    }
}

impl PreparedPriorityPass {
    /// Build the command that replays this handoff and the corresponding
    /// pilot decision audit. The completed handoff owner has verified that
    /// this command leaves program executions and shuffle counts unchanged.
    pub fn stage_priority_journals(
        &self,
        before: &VerifiedCheckpoint,
        staged: &StagedPriorityHandoff,
        context: &PriorityJournalContext,
    ) -> io::Result<StagedPriorityJournals> {
        if before.state_hash() != self.base_state_hash
            || !staged.receipt.ok
            || !staged.receipt.state_changed
            || staged.receipt.game_id != self.game_id
            || staged.receipt.command_id != self.command_id
            || staged.receipt.decision_id.as_deref() != Some(self.completed_decision.id())
            || staged.receipt.state_revision != self.revision
            || !is_next_revision(before.revision(), staged.receipt.state_revision)
            || staged.checkpoint.state_hash == before.state_hash()
            || RequestFingerprint::from_hex(&context.semantics_fingerprint).is_none()
        {
            return Err(invalid(
                "Replay provenance disagrees with the staged priority command",
            ));
        }
        let response = self
            .completed_decision
            .response()
            .ok_or_else(|| invalid("The staged decision has no pass response"))?;
        let mut payload: Map<String, Value> =
            serde_json::from_str(response.get()).map_err(io::Error::other)?;
        if payload.remove("action").as_ref().and_then(Value::as_str) != Some("pass") {
            return Err(invalid("The staged response is not a manual pass"));
        }
        let sequence = context
            .prior_commands
            .checked_add(1)
            .ok_or_else(|| invalid("Command journal sequence overflowed"))?;
        let decision_sequence = context
            .prior_decisions
            .checked_add(1)
            .ok_or_else(|| invalid("Decision journal sequence overflowed"))?;
        let shuffles = shuffle_counts(before)?;
        let audit = &self.journal_decision;
        let selected_costs: BTreeMap<_, _> = [
            "cost_cards",
            "payment",
            "mana",
            "pay_life",
            "entry_pay_life",
        ]
        .into_iter()
        .filter_map(|name| payload.get(name).map(|value| (name, value)))
        .collect();
        let mut command = json!({
            "sequence":sequence, "command_id":format!("C{sequence}"), "client_command_id":self.command_id,
            "decision_id":self.completed_decision.id(), "principal":self.principal, "actor":self.actor,
            "execution":"external_decision", "action_template_id":self.action_id, "capability_id":audit.capability_id,
            "action":"pass", "payload":payload, "normalized_payload":payload,
            "selected_object_refs":selected_references(&payload)?, "targets":array_field(&payload,"targets")?,
            "modes":array_field(&payload,"modes")?, "x":payload.get("x"),
            "selected_costs":selected_costs,
            "before_state_hash":before.state_hash(), "after_state_hash":staged.checkpoint.state_hash,
            "rng":{"shuffle_counts_before":shuffles,"shuffle_counts_after":shuffles,"consumed":false,"results":{}},
            "semantics_fingerprint":context.semantics_fingerprint,
            "semantics":{"registry_schema_version":1,"registry_hash":context.semantics_fingerprint,"programs_used":[],
                         "card_program_schema_version":2,"card_programs_used":{}},
            "continuation":null,
            "client_request_fingerprint":self.fingerprint.to_string(), "client_receipt":staged.receipt,
        });
        if !context.priority_window_holds.is_empty() {
            command["priority_window_holds"] = json!(context.priority_window_holds);
        }
        let mut decision = json!({
            "sequence":decision_sequence, "decision_id":self.completed_decision.id(),
            "kind":"priority", "role":"pilot", "principal":self.principal, "actor":self.actor, "seat":self.actor,
            "capability_id":audit.capability_id, "action":"pass","action_id":self.action_id,"payload":payload,
            "legal_alternatives":audit.alternatives,"decision_context":audit.context,
            "metrics":{},"automatic":false, "retry_count":context.rejected_attempts, "accepted":true,
            "provider_invoked":false,"provider_identity_verified":false,"model_identity_verified":false,
            "before_state_hash":before.state_hash(),"after_state_hash":staged.checkpoint.state_hash,
            "turn":self.events[0].turn,"phase":self.events[0].phase,"step":self.events[0].step,
        });
        let fields = decision.as_object_mut().expect("decision is an object");
        for name in [
            "reason",
            "plan",
            "plan_category",
            "confidence",
            "provider",
            "model",
            "invocation_id",
            "reasoning_effort",
            "thread_id",
            "thread_handle",
            "thread_label",
            "parent_session_id",
            "invoked_at",
            "model_configured",
            "reasoning_effort_configured",
            "fallback",
            "rejection",
        ] {
            fields.insert(name.into(), Value::Null);
        }
        fields.extend(
            serde_json::from_value::<Map<String, Value>>(json!(context.observation))
                .map_err(io::Error::other)?,
        );
        let mut command_suffix = Vec::new();
        let mut decision_suffix = Vec::new();
        append_jsonl(&mut command_suffix, &command)?;
        append_jsonl(&mut decision_suffix, &decision)?;
        Ok(StagedPriorityJournals {
            command_suffix,
            decision_suffix,
            prior_state_hash: before.state_hash().into(),
            next_state_hash: staged.checkpoint.state_hash.clone(),
        })
    }
}

pub(crate) fn shuffle_counts(before: &VerifiedCheckpoint) -> io::Result<BTreeMap<String, u64>> {
    let raw = before
        .state_member("players")
        .ok_or_else(|| invalid("Checkpoint has no players"))?;
    player_shuffle_counts(raw)
}

pub(crate) fn player_shuffle_counts(raw: &RawValue) -> io::Result<BTreeMap<String, u64>> {
    #[derive(Deserialize, Default)]
    struct Stats {
        #[serde(default)]
        shuffle_count: u64,
    }
    #[derive(Deserialize)]
    struct Player {
        #[serde(default)]
        stats: Stats,
    }
    let players: BTreeMap<String, Player> =
        serde_json::from_str(raw.get()).map_err(io::Error::other)?;
    Ok(players
        .into_iter()
        .map(|(seat, player)| (seat, player.stats.shuffle_count))
        .collect())
}

fn array_field<'a>(payload: &'a Map<String, Value>, name: &str) -> io::Result<&'a [Value]> {
    match payload.get(name) {
        None | Some(Value::Null) => Ok(&[]),
        Some(Value::Array(items)) => Ok(items),
        _ => Err(invalid("Replay payload reference collection is malformed")),
    }
}

fn selected_references(payload: &Map<String, Value>) -> io::Result<Vec<&str>> {
    let mut selected = Vec::new();
    let direct = ["card", "source", "search_card"]
        .into_iter()
        .filter_map(|name| payload.get(name).filter(|value| !value.is_null()));
    let lists = ["cards", "cost_cards", "targets"]
        .into_iter()
        .map(|name| array_field(payload, name))
        .collect::<io::Result<Vec<_>>>()?;
    for value in direct.chain(lists.into_iter().flatten()) {
        let reference = value
            .as_str()
            .ok_or_else(|| invalid("Selected reference is not a string"))?;
        if !selected.contains(&reference) {
            selected.push(reference);
        }
    }
    Ok(selected)
}
