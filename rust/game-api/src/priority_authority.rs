//! The serialized Rust command owner for an ordinary priority handoff.

mod lifecycle;

pub use lifecycle::AdministrativeTransition;

use crate::browser_view::ObservationEvent;
use crate::{
    BrowserCommandIdentity, CheckpointDraft, CommandAdmission, CommandEnvelope, CommandGate,
    CommandReceipt, CommandView, DecisionObservation, GameCommandAuthority, GameLifecycle,
    GameRecordDirectory, HttpFailure, NativeStepRules, PreparedPriorityPass, PriorityControl,
    PriorityDecisions, PriorityGrant, PriorityHoldSnapshot, PriorityJournalContext,
    PriorityReadCursor, PrioritySubmissionError, PriorityWindowRead, VerifiedCheckpoint,
};
use _quorune_rules_native::priority::PriorityFollowup;
use chrono::{DateTime, SecondsFormat, Utc};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, HashMap},
    fs::File,
    io::{self, BufRead, BufReader},
    path::Path,
    time::SystemTime,
};

/// Supply current native legal offers and the match's pinned rules identity.
/// Controls are checked against the authoritative checkpoint by the owner.
pub trait NativePriorityRules {
    fn semantics_fingerprint(&self) -> &str;

    fn admit_checkpoint(&self, _checkpoint: &VerifiedCheckpoint) -> io::Result<()> {
        Ok(())
    }

    fn read_window(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        submitted: &PreparedPriorityPass,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead>;

    fn command_context(&self, _principal: &str) -> PriorityCommandContext {
        PriorityCommandContext::default()
    }

    fn step_owner(&mut self) -> Option<&mut dyn NativeStepRules> {
        None
    }
}

impl<R: NativePriorityRules + ?Sized> NativePriorityRules for Box<R> {
    fn semantics_fingerprint(&self) -> &str {
        (**self).semantics_fingerprint()
    }

    fn admit_checkpoint(&self, checkpoint: &VerifiedCheckpoint) -> io::Result<()> {
        (**self).admit_checkpoint(checkpoint)
    }

    fn read_window(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        submitted: &PreparedPriorityPass,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        (**self).read_window(checkpoint, submitted, cursor)
    }

    fn command_context(&self, principal: &str) -> PriorityCommandContext {
        (**self).command_context(principal)
    }

    fn step_owner(&mut self) -> Option<&mut dyn NativeStepRules> {
        (**self).step_owner()
    }
}

#[derive(Default)]
pub struct PriorityCommandContext {
    pub observation: DecisionObservation,
    pub holds: BTreeMap<String, PriorityHoldSnapshot>,
}

/// One instance is the sole serialized writer for its record directory.
/// A production frontend can assign one owner to each loaded game.
pub struct NativePriorityGame<R> {
    game_id: String,
    record: GameRecordDirectory,
    checkpoint: VerifiedCheckpoint,
    manifest: Value,
    gate: CommandGate,
    decisions: PriorityDecisions,
    controls: TurnControls,
    journal: JournalPosition,
    opened_event_sequence: u64,
    live_events: Vec<ObservationEvent>,
    rules: R,
    _writer: File,
}

pub struct NativePriorityAdmission {
    principal: String,
    seat: String,
}

impl<R: NativePriorityRules> NativePriorityGame<R> {
    pub fn open(root: &Path, game_id: &str, rules: R) -> io::Result<Self> {
        Self::open_with(root, game_id, |_| Ok(rules))
    }

    /// Prepare Compiled Rules from the same committed record the owner loads.
    pub fn open_with(
        root: &Path,
        game_id: &str,
        load_rules: impl FnOnce(&GameRecordDirectory) -> io::Result<R>,
    ) -> io::Result<Self> {
        let mut record = GameRecordDirectory::open(root, game_id)?;
        let writer = record.acquire_native_writer()?;
        record.recover_interrupted_save()?;
        let rules = load_rules(&record)?;
        let manifest = record.read_manifest()?;
        let mut checkpoint = record.read_verified_checkpoint()?;
        checkpoint
            .use_matching_opportunity_journal(|| record.open_journal("opportunities.jsonl"))?;
        if manifest["final_state_hash"].as_str() != Some(checkpoint.state_hash())
            || manifest["status"].as_str().is_none()
            || manifest["semantics_fingerprint"].as_str() != Some(rules.semantics_fingerprint())
            || crate::RequestFingerprint::from_hex(rules.semantics_fingerprint()).is_none()
        {
            return Err(invalid("The record and native rules build do not agree"));
        }
        rules.admit_checkpoint(&checkpoint)?;
        let controls = TurnControls::read(&checkpoint)?;
        let seat: Option<String> = member(&checkpoint, "priority_player")?.flatten();
        let control = controls.for_actor(seat.as_deref())?;
        let decisions = PriorityDecisions::from_checkpoint(&checkpoint, control)
            .map_err(|_| invalid("The game is outside the native priority owner"))?;
        if let Some(decision) = decisions.pending()
            && decision.actor() != seat.as_deref().unwrap_or_default()
        {
            return Err(invalid("Pending decision and priority seat disagree"));
        }
        let gate = match record.open_journal("commands.jsonl")? {
            Some(file) => CommandGate::from_verified_journal(game_id.into(), file)
                .map_err(io::Error::other)?,
            None => CommandGate::new(game_id.into()),
        };
        if gate
            .committed_receipts()
            .any(|(_, _, _, row)| row.state_revision > checkpoint.revision())
        {
            return Err(invalid("The command journal is ahead of its checkpoint"));
        }
        let journal = JournalPosition::read(&record)?;
        let opened_event_sequence = member(&checkpoint, "event_sequence")?.unwrap_or_default();
        Ok(Self {
            game_id: game_id.into(),
            record,
            checkpoint,
            manifest,
            gate,
            decisions,
            controls,
            journal,
            opened_event_sequence,
            live_events: Vec::new(),
            rules,
            _writer: writer,
        })
    }

    pub fn revision(&self) -> u64 {
        self.checkpoint.revision()
    }

    pub fn is_active(&self) -> bool {
        matches!(
            self.lifecycle(),
            GameLifecycle::Created | GameLifecycle::InProgress
        )
    }

    /// Read-only access for the in-process projector under the game owner.
    pub fn projection_checkpoint(&self) -> &VerifiedCheckpoint {
        &self.checkpoint
    }

    pub fn projection_events(&self) -> io::Result<Option<BufReader<File>>> {
        self.record.open_journal("events.jsonl")
    }

    pub(crate) fn projection_event_history(&self) -> (u64, &[ObservationEvent]) {
        (self.opened_event_sequence, &self.live_events)
    }

    pub fn journal_counts(&self) -> (u64, u64) {
        (self.journal.commands, self.journal.decisions)
    }

    /// Used by the principal-scoped observation route after authentication.
    pub fn priority_grant(&self, principal: &str) -> Option<PriorityGrant<'_>> {
        if !matches!(
            self.lifecycle(),
            GameLifecycle::Created | GameLifecycle::InProgress
        ) {
            return None;
        }
        let control = self
            .controls
            .for_actor(self.decisions.pending().map(|decision| decision.actor()))
            .ok()?;
        self.decisions.grant_for(principal, control)
    }

    fn lifecycle(&self) -> GameLifecycle<'_> {
        match self.manifest["status"]
            .as_str()
            .expect("validated manifest status")
        {
            "created" => GameLifecycle::Created,
            "in_progress" => GameLifecycle::InProgress,
            "paused" => GameLifecycle::Paused {
                administrative_stop: self.manifest["pause_reason"]["kind"] == "administrative_stop",
            },
            status => GameLifecycle::Inactive(status),
        }
    }

    fn apply_pass(
        &mut self,
        principal: &str,
        prepared: &PreparedPriorityPass,
    ) -> Result<CommandReceipt, HttpFailure> {
        let previous_sequence = member::<u64>(&self.checkpoint, "opportunity_sequence")
            .map_err(|_| unavailable())?
            .unwrap_or_default();
        let continuation = prepared
            .continue_round(previous_sequence, |cursor| {
                let actual = self.controls.for_actor(Some(cursor.seat))?;
                let window = self.rules.read_window(&self.checkpoint, prepared, cursor)?;
                if !actual.actor_in_game || window.controller.as_deref() != actual.controller {
                    return Err(invalid(
                        "Legal offers were computed for a different controller",
                    ));
                }
                Ok(window)
            })
            .map_err(|_| unavailable())?;
        let (staged, decisions, controls) = match continuation.stop {
            PriorityFollowup::GivePriority(_) => (
                prepared
                    .stage_priority_handoff(&self.checkpoint, &continuation)
                    .map_err(|_| unavailable())?,
                continuation.decisions,
                None,
            ),
            PriorityFollowup::AdvanceStep => {
                let owner = self.rules.step_owner().ok_or_else(unsupported)?;
                let completion = crate::turn_command::stage_turn_command(
                    &self.checkpoint,
                    prepared,
                    &continuation,
                    owner,
                )
                .map_err(|error| {
                    if error.kind() == io::ErrorKind::Unsupported {
                        unsupported()
                    } else {
                        unavailable()
                    }
                })?;
                (
                    completion.staged,
                    completion.decisions,
                    Some(completion.controls),
                )
            }
            PriorityFollowup::ResolveStack => return Err(unsupported()),
        };
        if self.manifest["semantics_fingerprint"].as_str()
            != Some(self.rules.semantics_fingerprint())
        {
            return Err(unavailable());
        }
        let context = self.rules.command_context(principal);
        let journal_context = PriorityJournalContext {
            prior_commands: self.journal.commands,
            prior_decisions: self.journal.decisions,
            semantics_fingerprint: self.rules.semantics_fingerprint().into(),
            priority_window_holds: context.holds,
            rejected_attempts: self
                .journal
                .rejected(principal, prepared.completed_decision.id()),
            observation: context.observation,
        };
        let journals = prepared
            .stage_priority_journals(&self.checkpoint, &staged, &journal_context)
            .map_err(|_| unavailable())?;
        let manifest = next_manifest(&self.manifest, &staged.checkpoint.state_hash);
        let wire = serde_json::to_vec(&manifest).map_err(|_| unavailable())?;
        self.record
            .commit_resident_priority_handoff(&mut self.checkpoint, &staged, &journals, &wire)
            .map_err(|_| unavailable())?;
        self.live_events.extend(staged.live_events);
        self.manifest = manifest;
        self.decisions = decisions;
        if let Some(controls) = controls {
            self.controls = controls;
        }
        self.journal.commands += 1;
        self.journal.decisions += 1;
        self.journal.events += staged.receipt.event_ids.len();
        Ok(staged.receipt)
    }
}

impl<R: NativePriorityRules> GameCommandAuthority for NativePriorityGame<R> {
    type AuthenticatedRequest = BrowserCommandIdentity;
    type Admission = NativePriorityAdmission;

    fn admit(
        &mut self,
        game_id: &str,
        identity: &BrowserCommandIdentity,
    ) -> Result<Self::Admission, HttpFailure> {
        if game_id != self.game_id {
            return Err(HttpFailure {
                status: 404,
                detail: "Game not found".into(),
            });
        }
        Ok(NativePriorityAdmission {
            principal: identity.principal().into(),
            seat: identity.seat().into(),
        })
    }

    fn submit_durable(
        &mut self,
        admission: Self::Admission,
        envelope: CommandEnvelope,
    ) -> Result<CommandReceipt, HttpFailure> {
        let control = self
            .controls
            .for_actor(self.decisions.pending().map(|decision| decision.actor()))
            .map_err(|_| unavailable())?;
        let grant = self.decisions.grant_for(&admission.principal, control);
        let view = CommandView {
            revision: self.checkpoint.revision(),
            lifecycle: self.lifecycle(),
            player_in_game: self
                .controls
                .players
                .get(&admission.seat)
                .map(|player| player.in_game),
            pending_decision_id: self.decisions.pending().map(|decision| decision.id()),
            capability: grant.as_ref().map(|grant| grant.token),
            legal_action_ids: grant
                .as_ref()
                .map(|grant| grant.legal_action_ids.as_slice())
                .unwrap_or_default(),
        };
        let fingerprint = match self.gate.admit(&admission.principal, &envelope, &view) {
            CommandAdmission::Replay(receipt) | CommandAdmission::Reject { receipt, .. } => {
                return Ok(receipt);
            }
            CommandAdmission::Execute { fingerprint, .. } => fingerprint,
        };
        let prepared = match PreparedPriorityPass::prepare_with_fingerprint(
            &self.checkpoint,
            &self.decisions,
            &admission.principal,
            &envelope,
            control,
            Some(fingerprint),
        ) {
            Ok(prepared) => prepared,
            Err(error) => {
                return rejected_pass(error, &self.game_id, &envelope, self.checkpoint.revision());
            }
        };
        let receipt = self.apply_pass(&admission.principal, &prepared)?;
        self.gate
            .remember(&admission.principal, fingerprint, receipt.clone())
            .map_err(|_| unavailable())?;
        Ok(receipt)
    }
}

fn rejected_pass(
    error: PrioritySubmissionError,
    game_id: &str,
    envelope: &CommandEnvelope,
    revision: u64,
) -> Result<CommandReceipt, HttpFailure> {
    let (code, summary) = match error {
        PrioritySubmissionError::UnsupportedAction | PrioritySubmissionError::YieldContinuation => {
            return Err(unsupported());
        }
        PrioritySubmissionError::InvalidChoices(keys) => (
            "invalid_choices",
            format!(
                "Choices contain field(s) not delegated by this action: {}",
                keys.join(", ")
            ),
        ),
        PrioritySubmissionError::StaleTurn => (
            "action_rejected",
            "The current turn ended. Arm Pass turn again if needed.".into(),
        ),
        PrioritySubmissionError::InvalidActivationStops => (
            "action_rejected",
            "Choose distinct activation stops to ignore.".into(),
        ),
        PrioritySubmissionError::StaleActivationStop => (
            "action_rejected",
            "An ignored activation is no longer available.".into(),
        ),
        PrioritySubmissionError::InvalidYield => (
            "action_rejected",
            "The requested yield mode is invalid.".into(),
        ),
        _ => return Err(unavailable()),
    };
    Ok(CommandReceipt {
        ok: false,
        code: code.into(),
        summary,
        game_id: game_id.into(),
        command_id: envelope.command_id.clone(),
        decision_id: Some(envelope.decision_id.clone()),
        state_revision: revision,
        state_changed: false,
        event_ids: Vec::new(),
        replayed: false,
    })
}

fn next_manifest(before: &Value, hash: &str) -> Value {
    let mut manifest = before.clone();
    manifest["final_state_hash"] = json!(hash);
    manifest["status"] = json!("in_progress");
    manifest["updated_at"] = json!(
        DateTime::<Utc>::from(SystemTime::now()).to_rfc3339_opts(SecondsFormat::Micros, false)
    );
    if let Some(replay) = manifest["replay"].as_object_mut() {
        replay.insert("verification".into(), json!("not_run"));
        for name in [
            "scope",
            "verification_strategy",
            "verified_commands",
            "verified_from_command",
            "base_state_hash",
        ] {
            replay.remove(name);
        }
    }
    manifest
}

#[derive(Default)]
struct JournalPosition {
    commands: u64,
    decisions: u64,
    events: usize,
    rejections: HashMap<(String, String), u64>,
}

impl JournalPosition {
    fn read(record: &GameRecordDirectory) -> io::Result<Self> {
        let mut position = Self::default();
        if let Some(file) = record.open_journal("events.jsonl")? {
            for line in file.lines() {
                if !line?.trim().is_empty() {
                    position.events += 1;
                }
            }
        }
        if let Some(file) = record.open_journal("commands.jsonl")? {
            for line in file.lines() {
                if !line?.trim().is_empty() {
                    position.commands += 1;
                }
            }
        }
        if let Some(file) = record.open_journal("decisions.jsonl")? {
            #[derive(Deserialize)]
            struct Decision {
                decision_id: Option<String>,
                principal: Option<String>,
                accepted: Option<bool>,
            }
            for line in file.lines() {
                let line = line?;
                if line.trim().is_empty() {
                    continue;
                }
                let row: Decision = serde_json::from_str(&line).map_err(io::Error::other)?;
                position.decisions += 1;
                if row.accepted != Some(true)
                    && let (Some(principal), Some(decision)) = (row.principal, row.decision_id)
                {
                    *position
                        .rejections
                        .entry((principal, decision))
                        .or_default() += 1;
                }
            }
        }
        Ok(position)
    }

    fn rejected(&self, principal: &str, decision: &str) -> u64 {
        self.rejections
            .get(&(principal.into(), decision.into()))
            .copied()
            .unwrap_or_default()
    }
}

pub(crate) struct TurnControls {
    players: BTreeMap<String, ControlPlayer>,
    game_over: bool,
    active_player: Option<String>,
    current_turn: Option<CurrentTurn>,
}

#[derive(Deserialize)]
struct ControlPlayer {
    #[serde(default = "active")]
    in_game: bool,
    #[serde(default)]
    stats: BTreeMap<String, Value>,
}

#[derive(Deserialize)]
struct CurrentTurn {
    player: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ControlGrant {
    schema_version: u64,
    controller: String,
    #[serde(deserialize_with = "recorded_source")]
    compensation_source: Option<String>,
}

fn recorded_source<'de, D: serde::Deserializer<'de>>(input: D) -> Result<Option<String>, D::Error> {
    Option::<String>::deserialize(input)
}

impl TurnControls {
    pub(crate) fn is_live(&self, seat: &str) -> bool {
        self.players.get(seat).is_some_and(|player| player.in_game)
    }

    fn read(checkpoint: &VerifiedCheckpoint) -> io::Result<Self> {
        Ok(Self {
            players: member(checkpoint, "players")?
                .ok_or_else(|| invalid("Missing checkpoint players"))?,
            game_over: member(checkpoint, "game_over")?.unwrap_or_default(),
            active_player: member(checkpoint, "active_player")?.flatten(),
            current_turn: member(checkpoint, "current_turn")?.flatten(),
        })
    }

    pub(crate) fn read_draft(draft: &CheckpointDraft<'_>) -> io::Result<Self> {
        Ok(Self {
            players: draft_member(draft, "players")?
                .ok_or_else(|| invalid("Missing checkpoint players"))?,
            game_over: draft_member(draft, "game_over")?.unwrap_or_default(),
            active_player: draft_member(draft, "active_player")?.flatten(),
            current_turn: draft_member(draft, "current_turn")?.flatten(),
        })
    }

    pub(crate) fn for_actor(&self, actor: Option<&str>) -> io::Result<PriorityControl<'_>> {
        let Some((actor, player)) = actor
            .and_then(|seat| self.players.get_key_value(seat))
            .filter(|(_, player)| player.in_game)
        else {
            return Ok(PriorityControl {
                actor_in_game: false,
                controller: None,
            });
        };
        let current = if let Some(raw) = player.stats.get("current_turn_control_grants") {
            if self.game_over
                || self.active_player.as_ref() != Some(actor)
                || self.current_turn.as_ref().map(|turn| &turn.player) != Some(actor)
            {
                None
            } else {
                let grants: Vec<ControlGrant> =
                    serde_json::from_value(raw.clone()).map_err(io::Error::other)?;
                if grants.is_empty()
                    || grants.iter().any(|grant| {
                        grant.schema_version != 1
                            || grant.controller.is_empty()
                            || !grant
                                .compensation_source
                                .as_ref()
                                .is_none_or(|source| !source.is_empty() && !source.starts_with('$'))
                    })
                {
                    return Err(invalid("Invalid current turn-control grant"));
                }
                grants.iter().rev().find_map(|grant| {
                    self.players
                        .get_key_value(&grant.controller)
                        .filter(|(_, player)| player.in_game)
                        .map(|(seat, _)| seat.as_str())
                })
            }
        } else {
            player
                .stats
                .get("turn_controlled_by")
                .and_then(Value::as_str)
                .filter(|controller| {
                    self.players
                        .get(*controller)
                        .is_some_and(|player| player.in_game)
                })
        };
        Ok(PriorityControl {
            actor_in_game: true,
            controller: current.filter(|controller| *controller != actor),
        })
    }
}

fn draft_member<T: DeserializeOwned>(
    draft: &CheckpointDraft<'_>,
    key: &str,
) -> io::Result<Option<T>> {
    draft
        .state_member(key)
        .map(|raw| serde_json::from_str(raw.get()))
        .transpose()
        .map_err(io::Error::other)
}

fn active() -> bool {
    true
}

fn member<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    key: &str,
) -> io::Result<Option<T>> {
    checkpoint
        .state_member(key)
        .map(|raw| serde_json::from_str(raw.get()))
        .transpose()
        .map_err(io::Error::other)
}

fn invalid(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, detail)
}

fn unavailable() -> HttpFailure {
    HttpFailure {
        status: 503,
        detail: "Game record is unavailable".into(),
    }
}

fn unsupported() -> HttpFailure {
    HttpFailure {
        status: 501,
        detail: "This command requires a rules continuation outside the native priority handoff"
            .into(),
    }
}
