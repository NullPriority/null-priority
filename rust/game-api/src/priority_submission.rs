//! The authoritative portion of a manual pass through the next rule boundary.

use crate::checkpoint_io::{read_member, read_optional_member};
use crate::decision::PriorityJournalDecision;
use crate::{
    CommandEnvelope, CommandReceipt, DecisionError, GameEvent, PriorityControl, PriorityDecision,
    PriorityDecisions, PriorityWindow, RequestFingerprint, VerifiedCheckpoint,
};
use _quorune_rules_native::priority::{PriorityFollowup, PriorityPassError, PriorityPassEvent};
use serde::de::DeserializeOwned;
use serde_json::{Value, value::RawValue};
use std::collections::{BTreeMap, BTreeSet};

use crate::priority_submission_contract as contract;

pub type PlayerFields = BTreeMap<String, Box<RawValue>>;

#[derive(Debug)]
pub enum PrioritySubmissionError {
    Checkpoint(&'static str),
    UnsupportedAction,
    Decision(DecisionError),
    InvalidChoices(Vec<String>),
    StaleTurn,
    InvalidActivationStops,
    StaleActivationStop,
    InvalidYield,
    InvalidFingerprint,
    YieldContinuation,
    Pass(PriorityPassError),
}

pub struct PreparedPriorityPass {
    pub revision: u64,
    pub actor: String,
    pub actor_state: PlayerFields,
    pub completed_decision: PriorityDecision,
    pub decisions: PriorityDecisions,
    pub followup: PriorityFollowup,
    pub remaining_passes: Vec<String>,
    pub events: [GameEvent; 2],
    pub(crate) round: PriorityWindow,
    starting_event_id: u64,
    game_id: String,
    pub(crate) command_id: String,
    pub(crate) base_state_hash: String,
    pub(crate) journal_decision: PriorityJournalDecision,
    pub(crate) principal: String,
    pub(crate) action_id: String,
    pub(crate) fingerprint: crate::RequestFingerprint,
    decision_id: String,
}

impl PreparedPriorityPass {
    /// Prepare the accepted prefix after command-gate admission. The caller
    /// finishes the returned rule continuation before committing the draft.
    pub fn prepare(
        checkpoint: &VerifiedCheckpoint,
        decisions: &PriorityDecisions,
        principal: &str,
        envelope: &CommandEnvelope,
        control: PriorityControl<'_>,
    ) -> Result<Self, PrioritySubmissionError> {
        Self::prepare_with_fingerprint(checkpoint, decisions, principal, envelope, control, None)
    }

    pub(crate) fn prepare_with_fingerprint(
        checkpoint: &VerifiedCheckpoint,
        decisions: &PriorityDecisions,
        principal: &str,
        envelope: &CommandEnvelope,
        control: PriorityControl<'_>,
        admitted_fingerprint: Option<RequestFingerprint>,
    ) -> Result<Self, PrioritySubmissionError> {
        let (action, metadata) = decisions
            .offer(principal, &envelope.action_id, control)
            .ok_or(PrioritySubmissionError::Decision(
                DecisionError::Unauthorized,
            ))?;
        if action != "pass" {
            return Err(PrioritySubmissionError::UnsupportedAction);
        }
        let grant =
            decisions
                .grant_for(principal, control)
                .ok_or(PrioritySubmissionError::Decision(
                    DecisionError::Unauthorized,
                ))?;
        let game_id: String = field(checkpoint, "game_id")?;
        if grant.decision_id != envelope.decision_id
            || envelope.expected_view_revision.as_u64() != Some(checkpoint.revision())
            || game_id != envelope.game_id
        {
            return Err(PrioritySubmissionError::Decision(
                DecisionError::Unauthorized,
            ));
        }
        let turn = field(checkpoint, "turn_sequence")?;
        let choices: BTreeMap<String, Value> = serde_json::from_str(envelope.choices.get())
            .map_err(|_| PrioritySubmissionError::InvalidChoices(Vec::new()))?;
        let unknown: Vec<_> = choices
            .keys()
            .filter(|name| !contract::PASS_FIELDS.contains(&name.as_str()))
            .cloned()
            .collect();
        if !unknown.is_empty() {
            return Err(PrioritySubmissionError::InvalidChoices(unknown));
        }
        let mut response = metadata.clone();
        response.remove("search_cards");
        response.extend(choices);
        validate_intent(decisions, turn, &response)?;
        let response = raw(&response)?;
        let journal_decision = decisions
            .journal_context(principal, control)
            .map_err(PrioritySubmissionError::Decision)?;
        let fingerprint = match admitted_fingerprint {
            Some(fingerprint) => fingerprint,
            None => envelope
                .request_fingerprint()
                .map_err(|_| PrioritySubmissionError::InvalidFingerprint)?,
        };
        let mut updated_decisions = decisions.clone();
        let completed_decision = updated_decisions
            .respond_and_close(
                principal,
                &envelope.capability,
                &envelope.action_id,
                &response,
                control,
            )
            .map_err(PrioritySubmissionError::Decision)?;

        let actor = grant.actor.to_owned();
        let revision = advance(checkpoint.revision(), 1, "revision")?;
        let starting_event_id = field(checkpoint, "event_sequence")?;
        let active_player: Option<String> = field(checkpoint, "active_player")?;
        let phase: String = field(checkpoint, "phase")?;
        let step: String = field(checkpoint, "step")?;
        let events = EventContext {
            revision,
            turn,
            active_player,
            phase,
            step,
            actor: &actor,
        };
        let response_event = GameEvent {
            details: serde_json::Map::from_iter([
                (
                    "decision".into(),
                    Value::String(completed_decision.id().into()),
                ),
                ("action".into(), Value::String("pass".into())),
            ]),
            visibility: vec![actor.clone(), "analyst".into()],
            changed_players: vec![actor.clone()],
            ..events.base(
                advance(starting_event_id, 1, "event_sequence")?,
                "decision.response",
                format!("{principal} submitted pass for priority."),
            )
        };
        let mut round = PriorityWindow::from_checkpoint(checkpoint)
            .map_err(|_| PrioritySubmissionError::Checkpoint("priority window"))?;
        let transition = round
            .pass(&actor, false)
            .map_err(PrioritySubmissionError::Pass)?;
        let pass = transition.event.expect("a manual pass always has an event");
        let mut visibility: Vec<String> = field(checkpoint, "turn_order")?;
        visibility.extend(["arbiter".into(), "analyst".into(), "spectator".into()]);
        let pass_event = public_pass_event(
            &response_event, advance(starting_event_id, 2, "event_sequence")?, visibility, pass,
        );

        let players: BTreeMap<String, Box<RawValue>> = field(checkpoint, "players")?;
        let eliminated: BTreeSet<String> = read_optional_member(checkpoint, "eliminated_players")
            .map_err(|_| PrioritySubmissionError::Checkpoint("eliminated_players"))?
            .unwrap_or_default();
        if eliminated.contains(&actor) {
            return Err(PrioritySubmissionError::Decision(
                DecisionError::Unauthorized,
            ));
        }
        let mut actor_state: PlayerFields = players
            .get(&actor)
            .and_then(|value| serde_json::from_str(value.get()).ok())
            .ok_or(PrioritySubmissionError::Checkpoint("active player state"))?;
        if let Some(raw_in_game) = actor_state.get("in_game") {
            let in_game: bool = serde_json::from_str(raw_in_game.get())
                .map_err(|_| PrioritySubmissionError::Checkpoint("active player in_game"))?;
            if !in_game {
                return Err(PrioritySubmissionError::Decision(
                    DecisionError::Unauthorized,
                ));
            }
        }
        let mut stats: PlayerFields = actor_state
            .get("stats")
            .map(|value| serde_json::from_str(value.get()))
            .transpose()
            .map_err(|_| PrioritySubmissionError::Checkpoint("player stats"))?
            .unwrap_or_default();
        stats.remove(contract::MANA_UNDO_KEY);
        actor_state.insert("stats".into(), raw(&stats)?);
        actor_state.insert(
            "yield_policy".into(),
            RawValue::from_string(contract::DEFAULT_YIELD.into())
                .map_err(|_| PrioritySubmissionError::Checkpoint("yield policy"))?,
        );

        Ok(Self {
            revision,
            actor,
            actor_state,
            completed_decision,
            decisions: updated_decisions,
            followup: transition.followup,
            remaining_passes: round.round().passes().to_vec(),
            events: [response_event, pass_event],
            round,
            starting_event_id,
            game_id,
            command_id: envelope.command_id.clone(),
            base_state_hash: checkpoint.state_hash().into(),
            journal_decision,
            principal: principal.into(),
            action_id: envelope.action_id.clone(),
            fingerprint,
            decision_id: envelope.decision_id.clone(),
        })
    }

    /// Include the entire event range once the caller has applied the followup.
    /// The durable owner acknowledges this receipt only after the commit.
    pub fn receipt(
        &self,
        final_revision: u64,
        final_event_id: u64,
    ) -> Result<CommandReceipt, PrioritySubmissionError> {
        if final_revision < self.revision || final_event_id < self.events[1].id {
            return Err(PrioritySubmissionError::Checkpoint(
                "incomplete priority continuation",
            ));
        }
        Ok(CommandReceipt {
            ok: true,
            code: "accepted".into(),
            summary: "Accepted pass".into(),
            game_id: self.game_id.clone(),
            command_id: self.command_id.clone(),
            decision_id: Some(self.decision_id.clone()),
            state_revision: final_revision,
            state_changed: true,
            event_ids: (self.starting_event_id + 1..=final_event_id).collect(),
            replayed: false,
        })
    }
}

pub(crate) fn public_pass_event(
    context: &GameEvent,
    id: u64,
    visibility: Vec<String>,
    pass: PriorityPassEvent,
) -> GameEvent {
    let events = EventContext {
        revision: context.revision,
        turn: context.turn,
        active_player: context.active_player.clone(),
        phase: context.phase.clone(),
        step: context.step.clone(),
        actor: &pass.seat,
    };
    GameEvent {
        visibility,
        importance: i64::from(pass.importance()),
        ..events.base(id, PriorityPassEvent::CODE, pass.summary())
    }
}

struct EventContext<'a> {
    revision: u64,
    turn: u64,
    active_player: Option<String>,
    phase: String,
    step: String,
    actor: &'a str,
}

impl EventContext<'_> {
    fn base(&self, id: u64, code: &str, summary: String) -> GameEvent {
        GameEvent {
            id,
            revision: self.revision,
            turn: self.turn,
            active_player: self.active_player.clone(),
            phase: self.phase.clone(),
            step: self.step.clone(),
            actor: Some(self.actor.into()),
            code: code.into(),
            details: Default::default(),
            visibility: Vec::new(),
            importance: 0,
            changed_objects: Vec::new(),
            changed_players: Vec::new(),
            summary,
        }
    }
}

fn validate_intent(
    decisions: &PriorityDecisions,
    turn: u64,
    choices: &BTreeMap<String, Value>,
) -> Result<(), PrioritySubmissionError> {
    if choices.contains_key("pass_turn_sequence") || choices.contains_key("ignored_activation_ids")
    {
        if choices.get("pass_turn_sequence").and_then(Value::as_u64) != Some(turn) {
            return Err(PrioritySubmissionError::StaleTurn);
        }
        if let Some(ignored) = choices.get("ignored_activation_ids") {
            let ignored = ignored
                .as_array()
                .ok_or(PrioritySubmissionError::InvalidActivationStops)?;
            let mut seen = BTreeSet::new();
            for stop in ignored {
                let stop = stop
                    .as_str()
                    .ok_or(PrioritySubmissionError::InvalidActivationStops)?;
                if !seen.insert(stop) {
                    return Err(PrioritySubmissionError::InvalidActivationStops);
                }
            }
            if !seen.iter().all(|stop| decisions.has_activation_stop(stop)) {
                return Err(PrioritySubmissionError::StaleActivationStop);
            }
        }
    }
    if let Some(value) = choices.get("yield") {
        match value {
            Value::String(mode) if mode.is_empty() || mode == "none" => {}
            Value::String(mode) if contract::YIELD_MODES.contains(&mode.as_str()) => {
                return Err(PrioritySubmissionError::YieldContinuation);
            }
            Value::Null | Value::Bool(false) => {}
            Value::Number(number) if number.as_f64() == Some(0.0) => {}
            Value::Array(values) if values.is_empty() => {}
            Value::Object(values) if values.is_empty() => {}
            _ => return Err(PrioritySubmissionError::InvalidYield),
        }
    }
    Ok(())
}

fn field<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &'static str,
) -> Result<T, PrioritySubmissionError> {
    read_member(checkpoint, name, name).map_err(|_| PrioritySubmissionError::Checkpoint(name))
}

fn advance(value: u64, offset: u64, name: &'static str) -> Result<u64, PrioritySubmissionError> {
    value
        .checked_add(offset)
        .ok_or(PrioritySubmissionError::Checkpoint(name))
}

fn raw(value: &impl serde::Serialize) -> Result<Box<RawValue>, PrioritySubmissionError> {
    serde_json::value::to_raw_value(value)
        .map_err(|_| PrioritySubmissionError::Checkpoint("pass state"))
}
