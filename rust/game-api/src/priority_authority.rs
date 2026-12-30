//! The serialized Rust command owner for an ordinary priority handoff.

mod lifecycle;

pub use lifecycle::AdministrativeTransition;

use crate::browser_view::ObservationEvent;
use crate::checkpoint_io::{
    active, invalid, read_draft_optional as draft_member, read_optional_member as member,
};
use crate::{
    BrowserCommandIdentity, CheckpointDraft, CommandAdmission, CommandEnvelope, CommandGate,
    CommandReceipt, CommandView, DecisionObservation, GameCommandAuthority, GameLifecycle,
    GameRecordDirectory, HttpFailure, NativeStepRules, PreparedPriorityPass, PriorityControl,
    PriorityDecisions, PriorityGrant, PriorityHoldSnapshot, PriorityJournalContext,
    PriorityReadCursor, PrioritySubmissionError, PriorityWindowRead, VerifiedCheckpoint,
};
use _quorune_rules_native::priority::PriorityFollowup;
use chrono::{DateTime, SecondsFormat, Utc};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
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
        if !self.is_active() {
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
        // Count serialized JSONL rows so in-memory totals match cold reopen
        // when trace_level suppresses pass events from events.jsonl.
        self.journal.events += staged.event_suffix.iter().filter(|byte| **byte == b'\n').count();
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
                .contains_key(&admission.seat)
                .then(|| self.controls.is_live(&admission.seat)),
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

pub(super) fn utc_timestamp() -> String {
    DateTime::<Utc>::from(SystemTime::now()).to_rfc3339_opts(SecondsFormat::Micros, false)
}

fn next_manifest(before: &Value, hash: &str) -> Value {
    let mut manifest = before.clone();
    manifest["final_state_hash"] = json!(hash);
    manifest["status"] = json!("in_progress");
    manifest["updated_at"] = json!(utc_timestamp());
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
        position.events = usize::try_from(count_nonempty_lines(
            record.open_journal("events.jsonl")?,
        )?)
        .map_err(|_| invalid("Event journal line count overflow"))?;
        position.commands = count_nonempty_lines(record.open_journal("commands.jsonl")?)?;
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

fn count_nonempty_lines(file: Option<BufReader<File>>) -> io::Result<u64> {
    let mut count = 0_u64;
    if let Some(file) = file {
        for line in file.lines() {
            if !line?.trim().is_empty() {
                count += 1;
            }
        }
    }
    Ok(count)
}

/// Verify a checkpoint revision advances strictly by one from `before`.
pub(crate) fn is_next_revision(before: u64, after: u64) -> bool {
    before.checked_add(1) == Some(after)
}

/// Normalize an optional seat/controller identifier, discarding empty strings.
pub(crate) fn non_empty_seat(seat: Option<&str>) -> Option<&str> {
    seat.filter(|value| !value.is_empty())
}

/// Check whether a seat is both `in_game` and absent from `eliminated_players`.
pub(crate) fn player_is_live(seat: &str, in_game: bool, eliminated: &BTreeSet<String>) -> bool {
    in_game && !eliminated.contains(seat)
}

/// Read the optional `eliminated_players` set from a verified checkpoint.
pub(crate) fn read_eliminated_players(checkpoint: &VerifiedCheckpoint) -> io::Result<BTreeSet<String>> {
    Ok(member::<BTreeSet<String>>(checkpoint, "eliminated_players")?.unwrap_or_default())
}

/// Read a player object's `in_game` flag (defaults to `true` when absent).
pub(crate) fn raw_player_in_game(player: &serde_json::value::RawValue) -> io::Result<bool> {
    #[derive(Deserialize)]
    struct PlayerInGame {
        #[serde(default = "active")]
        in_game: bool,
    }
    let parsed: PlayerInGame = serde_json::from_str(player.get()).map_err(io::Error::other)?;
    Ok(parsed.in_game)
}

/// Read the four yield-change epochs for `seat` from a checkpoint's `ref_counters`.
pub(crate) fn read_priority_epochs(
    counters: &BTreeMap<String, u64>,
    seat: &str,
) -> crate::PriorityEpochs {
    let epoch = |key: &str| counters.get(key).copied().unwrap_or_default();
    crate::PriorityEpochs {
        stack: epoch("yield_change:stack"),
        draw: epoch(&format!("yield_change:draw:{seat}")),
        action: epoch(&format!("yield_change:action:{seat}")),
        public: epoch("yield_change:public"),
    }
}

/// Validate that a `CommandEnvelope` matches the issued grant, game identity,
/// and exact checkpoint revision.
pub(crate) fn grant_matches_envelope(
    grant: &PriorityGrant<'_>,
    envelope: &CommandEnvelope,
    game_id: &str,
    checkpoint_revision: u64,
) -> bool {
    grant.decision_id == envelope.decision_id
        && envelope.expected_view_revision.as_u64() == Some(checkpoint_revision)
        && game_id == envelope.game_id
}

/// Validate that a `PriorityFrame` matches the exact cursor and round context.
#[allow(clippy::too_many_arguments)]
pub(crate) fn frame_matches_cursor(
    frame: &crate::PriorityFrame,
    seat: &str,
    revision: u64,
    event_sequence: u64,
    opportunity_sequence: u64,
    turn_sequence: u64,
    step_occurrence: Option<u64>,
    phase: &str,
    step: &str,
    active_player: Option<&str>,
    priority_epoch: Option<u64>,
    stack_waiting: bool,
) -> bool {
    frame.seat == seat
        && frame.revision == revision
        && frame.event_sequence == event_sequence
        && frame.opportunity_sequence == opportunity_sequence
        && frame.turn_sequence == turn_sequence
        && step_occurrence.is_none_or(|occ| frame.step_occurrence == occ)
        && frame.phase == phase
        && frame.step == step
        && frame.active_player.as_deref() == active_player
        && priority_epoch.is_none_or(|epoch| frame.priority_epoch == epoch)
        && frame.stack.is_empty() != stack_waiting
}

pub(crate) struct TurnControls {
    players: BTreeMap<String, ControlPlayer>,
    eliminated: BTreeSet<String>,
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
        self.players
            .get(seat)
            .is_some_and(|player| player_is_live(seat, player.in_game, &self.eliminated))
    }

    fn read(checkpoint: &VerifiedCheckpoint) -> io::Result<Self> {
        Ok(Self {
            players: member(checkpoint, "players")?
                .ok_or_else(|| invalid("Missing checkpoint players"))?,
            eliminated: read_eliminated_players(checkpoint)?,
            game_over: member(checkpoint, "game_over")?.unwrap_or_default(),
            active_player: member(checkpoint, "active_player")?.flatten(),
            current_turn: member(checkpoint, "current_turn")?.flatten(),
        })
    }

    pub(crate) fn read_draft(draft: &CheckpointDraft<'_>) -> io::Result<Self> {
        Ok(Self {
            players: draft_member(draft, "players")?
                .ok_or_else(|| invalid("Missing checkpoint players"))?,
            eliminated: draft_member(draft, "eliminated_players")?.unwrap_or_default(),
            game_over: draft_member(draft, "game_over")?.unwrap_or_default(),
            active_player: draft_member(draft, "active_player")?.flatten(),
            current_turn: draft_member(draft, "current_turn")?.flatten(),
        })
    }

    pub(crate) fn for_actor(&self, actor: Option<&str>) -> io::Result<PriorityControl<'_>> {
        let Some((actor, player)) = actor
            .and_then(|seat| self.players.get_key_value(seat))
            .filter(|(seat, player)| player_is_live(seat, player.in_game, &self.eliminated))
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
                            || !self.players.contains_key(&grant.controller)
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
                        .filter(|(seat, player)| {
                            player_is_live(seat, player.in_game, &self.eliminated)
                        })
                        .map(|(seat, _)| seat.as_str())
                })
            }
        } else {
            player
                .stats
                .get("turn_controlled_by")
                .and_then(Value::as_str)
                .filter(|controller| self.is_live(controller))
        };
        Ok(PriorityControl {
            actor_in_game: true,
            controller: non_empty_seat(current.filter(|controller| *controller != actor.as_str())),
        })
    }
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::PriorityIssue;
    use crate::checkpoint_io::sha256_hex;
    use std::fs;

    const FINGERPRINT: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const LIVE: PriorityControl<'static> = PriorityControl {
        actor_in_game: true,
        controller: None,
    };

    fn write_game(
        root: &Path,
        game_id: &str,
        priority: &str,
        players: Value,
        eliminated: Vec<&str>,
        trace_level: &str,
    ) {
        let dir = root.join(game_id);
        fs::create_dir_all(&dir).unwrap();
        let mut decisions = PriorityDecisions::new(0);
        decisions
            .issue(PriorityIssue {
                actor: priority,
                revision: 0,
                allowed_actions: vec!["pass".into(), "concede".into()],
                payload: serde_json::value::to_raw_value(&json!({
                    "stack": [],
                    "legal": {"actions": [{"id": "pass", "action": "pass"}]},
                    "yield_modes": ["none"],
                }))
                .unwrap(),
                control: LIVE,
            })
            .unwrap();
        let state = json!({
            "game_id": game_id,
            "revision": 0,
            "priority_player": priority,
            "priority_passes": [],
            "turn_order": ["A", "B", "C", "D"],
            "eliminated_players": eliminated,
            "players": players,
            "event_sequence": 0,
            "turn_sequence": 1,
            "active_player": "A",
            "current_turn": {"player": "A"},
            "phase": "precombat_main",
            "step": "main",
            "phase_index": 3,
            "priority_epoch": 1,
            "config": {"trace_level": trace_level, "auto_pass_empty_priority": true, "manual_active_main_phase": false},
            "stack": [],
            "events": [],
            "capabilities": {},
            "pending_decision": decisions.pending(),
            "ref_counters": {"decision": decisions.counter()},
            "opportunity_sequence": 0,
            "action_opportunities": [],
        });
        let hash = sha256_hex(&serde_json::to_vec(&state).unwrap());
        let manifest = json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": hash,
            "status": "created",
            "semantics_fingerprint": FINGERPRINT,
        });
        let checkpoint = json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": state,
        });
        fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
        fs::write(dir.join("checkpoint.json"), serde_json::to_vec(&checkpoint).unwrap()).unwrap();
    }

    struct TestRules;

    impl NativePriorityRules for TestRules {
        fn semantics_fingerprint(&self) -> &str {
            FINGERPRINT
        }

        fn read_window(
            &mut self,
            checkpoint: &VerifiedCheckpoint,
            _submitted: &PreparedPriorityPass,
            cursor: PriorityReadCursor<'_>,
        ) -> io::Result<PriorityWindowRead> {
            let players: Value =
                serde_json::from_str(checkpoint.state_member("players").unwrap().get()).unwrap();
            let player = &players[cursor.seat];
            let frame = serde_json::from_value(json!({
                "seat": cursor.seat,
                "revision": cursor.revision,
                "event_sequence": cursor.event_sequence,
                "opportunity_sequence": cursor.opportunity_sequence,
                "turn_sequence": 1,
                "step_occurrence": 3,
                "priority_epoch": 1,
                "active_player": "A",
                "phase": "precombat_main",
                "step": "main",
                "held": cursor.seat != "C",
                "auto_pass_empty": false,
                "manual_main": false,
                "special_actions": false,
                "shared_rooms": false,
                "land_plays_remaining": 0,
                "epochs": {"stack": 0, "draw": 0, "action": 0, "public": 0},
                "stack": [],
                "yield_policy": player.get("yield_policy").cloned().unwrap_or(json!({"mode": "none"})),
                "optimization": {},
            }))
            .unwrap();
            Ok(PriorityWindowRead {
                frame,
                offers: serde_json::value::to_raw_value(&json!({
                    "actions": [{"id": "pass", "action": "pass", "label": "Pass"}]
                }))
                .unwrap(),
                controller: None,
            })
        }
    }

    fn pass_envelope(game_id: &str, cmd: &str, decision: &str, token: &str, rev: u64) -> CommandEnvelope {
        CommandEnvelope::decode(
            &serde_json::to_vec(&json!({
                "protocol_version": "3.0",
                "game_id": game_id,
                "command_id": cmd,
                "decision_id": decision,
                "action_id": "pass",
                "capability": token,
                "expected_view_revision": rev,
                "choices": {},
            }))
            .unwrap(),
        )
        .unwrap()
    }

    fn submit(
        game: &mut NativePriorityGame<TestRules>,
        seat: &str,
        envelope: CommandEnvelope,
    ) -> CommandReceipt {
        match game.submit_durable(
            NativePriorityAdmission {
                principal: format!("pilot:{seat}"),
                seat: seat.into(),
            },
            envelope,
        ) {
            Ok(receipt) => receipt,
            Err(err) => panic!("submit_durable failed ({}): {}", err.status, err.detail),
        }
    }

    fn lifecycle_events(game: &NativePriorityGame<TestRules>) -> u64 {
        match game.lifecycle_summary() {
            Ok(summary) => summary["events"].as_u64().unwrap(),
            Err(err) => panic!("lifecycle_summary failed ({}): {}", err.status, err.detail),
        }
    }

    fn read_jsonl(path: &Path) -> Vec<Value> {
        fs::read_to_string(path)
            .unwrap()
            .lines()
            .filter(|line| !line.trim().is_empty())
            .map(|line| serde_json::from_str(line).unwrap())
            .collect()
    }

    #[test]
    fn save_reopen_handoff_yield_consent_and_journal_ordering() {
        let temp = tempfile::tempdir().unwrap();
        let game_id = "handoff-4p";
        let empty_stack_hash = sha256_hex(b"[]");
        let empty_actions_hash =
            sha256_hex(br#"{"actions":[],"algorithm":"meaningful-action-signature/v1"}"#);
        let players = json!({
            "A": {"in_game": true, "yield_policy": {"mode": "none"}},
            "B": {"in_game": true, "yield_policy": {"mode": "none"}},
            "C": {
                "in_game": true,
                "yield_policy": {
                    "mode": "until_public_change",
                    "stack_signature": empty_stack_hash,
                    "action_signature": empty_actions_hash,
                    "created_land_plays_remaining": 0,
                }
            },
            "D": {"in_game": true, "yield_policy": {"mode": "none"}},
        });
        write_game(temp.path(), game_id, "A", players, Vec::new(), "debug");

        let mut game = NativePriorityGame::open(temp.path(), game_id, TestRules).unwrap();
        let a_grant = game.priority_grant("pilot:A").unwrap();
        let a_dec = a_grant.decision_id.to_owned();
        let a_tok = a_grant.token.to_owned();
        let r1 = submit(&mut game, "A", pass_envelope(game_id, "cmd-a", &a_dec, &a_tok, 0));
        assert!(r1.ok);
        assert_eq!(r1.state_revision, 1);
        assert_eq!(r1.event_ids, vec![1, 2]);
        assert!(!r1.replayed);

        // Replay returns cached receipt without advancing journals.
        let replay_a = submit(&mut game, "A", pass_envelope(game_id, "cmd-a", &a_dec, &a_tok, 0));
        assert!(replay_a.replayed);
        assert_eq!(replay_a.state_revision, 1);
        assert_eq!(game.journal_counts(), (1, 1));

        // Stale submission with a new command_id reusing A's old decision fails.
        let stale_a = submit(
            &mut game,
            "A",
            pass_envelope(game_id, "cmd-a-stale", &a_dec, &a_tok, 0),
        );
        assert!(!stale_a.ok);
        assert_eq!(stale_a.code, "stale_decision");

        // B passes; C has valid yield consent so C auto-yields straight to D.
        let b_grant = game.priority_grant("pilot:B").unwrap();
        let env_b = pass_envelope(game_id, "cmd-b", b_grant.decision_id, b_grant.token, 1);
        let r2 = submit(&mut game, "B", env_b);
        assert!(r2.ok);
        assert_eq!(r2.state_revision, 2);
        assert_eq!(game.journal_counts(), (2, 2));
        assert!(game.priority_grant("pilot:C").is_none());
        assert!(game.priority_grant("pilot:D").is_some());
        let before_reopen_events = lifecycle_events(&game);
        drop(game);

        // Reopen from disk and verify durability, fresh grant, replay, and journal order.
        let mut reopened = NativePriorityGame::open(temp.path(), game_id, TestRules).unwrap();
        assert_eq!(reopened.revision(), 2);
        assert_eq!(reopened.journal_counts(), (2, 2));
        assert!(reopened.priority_grant("pilot:A").is_none());
        assert!(reopened.priority_grant("pilot:B").is_none());
        assert!(reopened.priority_grant("pilot:C").is_none());
        assert!(reopened.priority_grant("pilot:D").is_some());
        assert_eq!(lifecycle_events(&reopened), before_reopen_events);

        let replayed_after_reopen = submit(
            &mut reopened,
            "A",
            pass_envelope(game_id, "cmd-a", &a_dec, &a_tok, 0),
        );
        assert!(replayed_after_reopen.replayed);
        assert_eq!(replayed_after_reopen.state_revision, 1);

        let dir = temp.path().join(game_id);
        let commands = read_jsonl(&dir.join("commands.jsonl"));
        assert_eq!(commands.len(), 2);
        assert_eq!(commands[0]["sequence"], 1);
        assert_eq!(commands[1]["sequence"], 2);
        assert_eq!(commands[0]["after_state_hash"], commands[1]["before_state_hash"]);

        let decisions = read_jsonl(&dir.join("decisions.jsonl"));
        assert_eq!(decisions.len(), 2);
        assert_eq!(decisions[0]["sequence"], 1);
        assert_eq!(decisions[1]["sequence"], 2);
        assert_eq!(decisions[0]["after_state_hash"], decisions[1]["before_state_hash"]);

        let opps = read_jsonl(&dir.join("opportunities.jsonl"));
        assert_eq!(opps.len(), 3);
        assert_eq!(opps[0]["sequence"], 1);
        assert_eq!(opps[0]["seat"], "B");
        assert_eq!(opps[1]["sequence"], 2);
        assert_eq!(opps[1]["seat"], "C");
        assert_eq!(opps[1]["safe_yield_covered"], true);
        assert!(opps[1].get("decision_id").is_none());
        assert_eq!(opps[2]["sequence"], 3);
        assert_eq!(opps[2]["seat"], "D");
        assert_eq!(opps[2]["pilot_task_issued"], true);
    }

    #[test]
    fn standard_trace_event_count_matches_reopen() {
        let temp = tempfile::tempdir().unwrap();
        let game_id = "std-trace";
        let players = json!({
            "A": {"in_game": true}, "B": {"in_game": true},
            "C": {"in_game": true}, "D": {"in_game": true},
        });
        write_game(temp.path(), game_id, "A", players, Vec::new(), "standard");
        let mut game = NativePriorityGame::open(temp.path(), game_id, TestRules).unwrap();
        let grant = game.priority_grant("pilot:A").unwrap();
        let env = pass_envelope(game_id, "c1", grant.decision_id, grant.token, 0);
        let receipt = submit(&mut game, "A", env);
        assert!(receipt.ok);
        let live_events = lifecycle_events(&game);
        assert_eq!(live_events, 0);
        drop(game);
        let reopened = NativePriorityGame::open(temp.path(), game_id, TestRules).unwrap();
        assert_eq!(lifecycle_events(&reopened), live_events);
    }

    #[test]
    fn turn_controls_excludes_eliminated_actor_and_eliminated_controller() {
        let temp = tempfile::tempdir().unwrap();
        let game_id = "ctrl-elim";
        let players = json!({
            "A": {
                "in_game": true,
                "stats": {
                    "current_turn_control_grants": [
                        {"schema_version": 1, "controller": "C", "compensation_source": null},
                        {"schema_version": 1, "controller": "B", "compensation_source": null},
                    ]
                }
            },
            "B": {"in_game": true},
            "C": {"in_game": true},
            "D": {"in_game": true, "stats": {"turn_controlled_by": "B"}},
        });
        write_game(temp.path(), game_id, "A", players, vec!["B"], "debug");
        let mut game = NativePriorityGame::open(temp.path(), game_id, TestRules).unwrap();
        let controls = &game.controls;
        assert!(!controls.is_live("B"));
        assert!(!controls.for_actor(Some("B")).unwrap().actor_in_game);

        // Top grant names eliminated B, so control falls back to live C.
        let a_ctrl = controls.for_actor(Some("A")).unwrap();
        assert!(a_ctrl.actor_in_game);
        assert_eq!(a_ctrl.controller, Some("C"));

        // Legacy turn_controlled_by naming eliminated B falls back to self (None).
        let d_ctrl = controls.for_actor(Some("D")).unwrap();
        assert!(d_ctrl.actor_in_game);
        assert_eq!(d_ctrl.controller, None);

        // Eliminated seat B is rejected even when submitting directly.
        let err = submit(&mut game, "B", pass_envelope(game_id, "b-pass", "D1", "fake", 0));
        assert!(!err.ok);
        assert_eq!(err.code, "player_not_active");
    }
}
