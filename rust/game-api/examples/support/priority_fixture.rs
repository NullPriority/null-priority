//! Shared command workload for the direct and PyO3 benchmark runners.

use null_priority_game_api::{
    CommandAdmission, CommandEnvelope, CommandGate, CommandView, GameLifecycle,
    GameRecordDirectory, PreparedPriorityPass, PriorityControl, PriorityDecisions,
    PriorityJournalContext, PriorityWindowRead, VerifiedCheckpoint,
};
use serde::Deserialize;
use serde_json::{Value, json, value::RawValue};
use std::{collections::BTreeMap, fs, hint::black_box, io, path::Path};

#[derive(Deserialize)]
struct SavedPass {
    checkpoint: Value,
    state_hash: String,
    after_state_hash: String,
    principal: String,
    controller: Option<String>,
    actor_in_game: bool,
    request: Value,
    journal_context: PriorityJournalContext,
}

#[derive(Deserialize)]
struct SavedWindow {
    frame: Value,
    offers: Box<RawValue>,
    controller: Option<String>,
}

struct ResidentCommand {
    checkpoint: VerifiedCheckpoint,
    after_state_hash: String,
    principal: String,
    controller: Option<String>,
    actor_in_game: bool,
    wire: Vec<u8>,
    gate: CommandGate,
    decisions: PriorityDecisions,
    window: SavedWindow,
    journal_context: PriorityJournalContext,
}

pub struct PriorityWorkload {
    commands: BTreeMap<u64, ResidentCommand>,
}

impl PriorityWorkload {
    pub fn load(
        submissions: &Path,
        windows: &Path,
        only_revision: Option<u64>,
    ) -> io::Result<Self> {
        let cases: Vec<SavedPass> = read(submissions)?;
        let mut windows: Vec<SavedWindow> = read(windows)?;
        let root = tempfile::tempdir()?;
        let mut commands = BTreeMap::new();
        for (index, case) in cases.into_iter().enumerate() {
            let before = number(&case.checkpoint, "revision")?;
            let revision = before
                .checked_add(1)
                .ok_or_else(|| invalid("Fixture revision overflow"))?;
            if only_revision.is_some_and(|selected| revision != selected) {
                continue;
            }
            let game = text(&case.checkpoint, "game_id")?.to_owned();
            let case_root = root.path().join(index.to_string());
            let directory = case_root.join(&game);
            fs::create_dir_all(&directory)?;
            let mut state = case.checkpoint;
            let opportunities = state
                .as_object_mut()
                .and_then(|members| members.remove("action_opportunities"))
                .ok_or_else(|| invalid("Fixture is missing opportunities"))?;
            let rows = opportunities
                .as_array()
                .ok_or_else(|| invalid("Fixture opportunities must be an array"))?;
            let mut journal = Vec::new();
            for row in rows {
                serde_json::to_writer(&mut journal, row).map_err(io::Error::other)?;
                journal.push(b'\n');
            }
            fs::write(directory.join("opportunities.jsonl"), journal)?;
            write(
                &directory.join("manifest.json"),
                &json!({
                    "schema_version":3,"game_id":game,"final_state_hash":case.state_hash
                }),
            )?;
            write(
                &directory.join("checkpoint.json"),
                &json!({
                    "schema_version":3,"kind":"authoritative-checkpoint","state_hash":case.state_hash,
                    "opportunity_journal_rows":rows.len(),"state":state
                }),
            )?;
            let checkpoint =
                GameRecordDirectory::open(&case_root, &game)?.read_verified_checkpoint()?;
            let position = windows
                .iter()
                .position(|row| row.frame["revision"] == revision)
                .ok_or_else(|| invalid("Missing retained priority window"))?;
            let window = windows.remove(position);
            let control = PriorityControl {
                actor_in_game: case.actor_in_game,
                controller: case.controller.as_deref(),
            };
            let decisions =
                PriorityDecisions::from_checkpoint(&checkpoint, control).map_err(|error| {
                    io::Error::other(format!("Invalid fixture decision: {error:?}"))
                })?;
            let mut request = case.request;
            let grant = decisions
                .grant_for(&case.principal, control)
                .ok_or_else(|| invalid("Missing fixture grant"))?;
            request["capability"] = json!(grant.token);
            let wire = serde_json::to_vec(&request).map_err(io::Error::other)?;
            let command = ResidentCommand {
                checkpoint,
                after_state_hash: case.after_state_hash,
                principal: case.principal,
                controller: case.controller,
                actor_in_game: case.actor_in_game,
                wire,
                gate: CommandGate::new(game),
                decisions,
                window,
                journal_context: case.journal_context,
            };
            if commands.insert(revision, command).is_some() {
                return Err(invalid("Duplicate fixture revision"));
            }
        }
        if commands.is_empty() {
            return Err(invalid("No retained revision selected"));
        }
        Ok(Self { commands })
    }

    pub fn revisions(&self) -> impl Iterator<Item = u64> + '_ {
        self.commands.keys().copied()
    }

    pub fn execute(&self, revision: u64) -> io::Result<Vec<u8>> {
        let command = self
            .commands
            .get(&revision)
            .ok_or_else(|| invalid("Unknown retained revision"))?;
        let checkpoint = &command.checkpoint;
        let control = PriorityControl {
            actor_in_game: command.actor_in_game,
            controller: command.controller.as_deref(),
        };
        let envelope = CommandEnvelope::decode(black_box(&command.wire))
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error.to_string()))?;
        let grant = command
            .decisions
            .grant_for(&command.principal, control)
            .ok_or_else(|| invalid("Missing fixture grant"))?;
        let admission = command.gate.admit(
            &command.principal,
            &envelope,
            &CommandView {
                revision: checkpoint.revision(),
                lifecycle: GameLifecycle::InProgress,
                player_in_game: Some(true),
                pending_decision_id: Some(grant.decision_id),
                capability: Some(grant.token),
                legal_action_ids: &grant.legal_action_ids,
            },
        );
        if !matches!(admission, CommandAdmission::Execute { .. }) {
            return Err(invalid("Archived command was denied"));
        }
        let prepared = PreparedPriorityPass::prepare(
            checkpoint,
            &command.decisions,
            &command.principal,
            &envelope,
            control,
        )
        .map_err(|error| io::Error::other(format!("Retained pass failed: {error:?}")))?;
        let prior_sequence = number(&command.window.frame, "opportunity_sequence")?;
        let continued = prepared
            .continue_round(prior_sequence, |cursor| {
                if cursor.seat != text(&command.window.frame, "seat")? {
                    return Err(invalid("The priority handoff changed seats"));
                }
                Ok(PriorityWindowRead {
                    frame: serde_json::from_value(command.window.frame.clone())
                        .map_err(io::Error::other)?,
                    offers: command.window.offers.clone(),
                    controller: command.window.controller.clone(),
                })
            })
            .map_err(|error| {
                io::Error::other(format!("Retained priority window failed: {error:?}"))
            })?;
        let handoff = prepared.stage_priority_handoff(checkpoint, &continued)?;
        let logs =
            prepared.stage_priority_journals(checkpoint, &handoff, &command.journal_context)?;
        black_box((
            &logs.command_suffix,
            &logs.decision_suffix,
            &handoff.event_suffix,
            &handoff.opportunity_suffix,
            &handoff.checkpoint.bytes,
        ));
        if handoff.checkpoint.state_hash != command.after_state_hash {
            return Err(invalid("Retained post-command state hash changed"));
        }
        serde_json::to_vec(&handoff.receipt).map_err(io::Error::other)
    }
}

fn read<T: serde::de::DeserializeOwned>(path: &Path) -> io::Result<T> {
    serde_json::from_slice(&fs::read(path)?).map_err(io::Error::other)
}

fn write(path: &Path, value: &Value) -> io::Result<()> {
    fs::write(path, serde_json::to_vec(value).map_err(io::Error::other)?)
}

fn number(value: &Value, name: &str) -> io::Result<u64> {
    value
        .get(name)
        .and_then(Value::as_u64)
        .ok_or_else(|| invalid("Missing fixture number"))
}

fn text<'a>(value: &'a Value, name: &str) -> io::Result<&'a str> {
    value
        .get(name)
        .and_then(Value::as_str)
        .ok_or_else(|| invalid("Missing fixture text"))
}

fn invalid(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, detail)
}
