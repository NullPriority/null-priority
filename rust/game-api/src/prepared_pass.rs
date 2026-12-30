//! Retained preparation for the native same-step priority owner.

use crate::checkpoint_io::{active, invalid, read_member, read_optional_member};
use crate::priority_authority::{
    is_next_revision, player_is_live, read_eliminated_players, read_priority_epochs,
};
use crate::{
    CommandReceipt, GameRecordDirectory, NativePriorityRules, PreparedCardPrograms,
    PreparedPriorityPass, PriorityCommandContext, PriorityFrame, PriorityHoldSnapshot,
    PriorityReadCursor, PriorityWindowRead, RequestFingerprint, VerifiedCheckpoint,
};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, value::RawValue};
use std::{
    collections::BTreeMap,
    io::{self, BufRead},
};

pub struct PreparedPassRules {
    plan: Preparation,
    successor: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Preparation {
    version: u32,
    game_id: String,
    before_hash: String,
    before_revision: u64,
    semantics_fingerprint: String,
    runtime_trust: Value,
    holds: BTreeMap<String, PriorityHoldSnapshot>,
    windows: BTreeMap<String, Window>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Window {
    offers: Box<RawValue>,
    controller: Option<String>,
    held: bool,
    lands: usize,
    optimization: BTreeMap<String, u64>,
}

#[derive(Deserialize)]
struct CompletedPass {
    action: String,
    before_state_hash: String,
    after_state_hash: String,
    client_receipt: CommandReceipt,
}

impl PreparedPassRules {
    pub fn load(record: &GameRecordDirectory, prepared: &[u8]) -> io::Result<Self> {
        let plan: Preparation = serde_json::from_slice(prepared).map_err(io::Error::other)?;
        let manifest = record.read_manifest()?;
        if plan.version != 1
            || manifest["game_id"].as_str() != Some(&plan.game_id)
            || manifest["semantics_fingerprint"].as_str() != Some(&plan.semantics_fingerprint)
            || manifest["runtime_trust"] != plan.runtime_trust
            || plan.runtime_trust.is_null()
            || RequestFingerprint::from_hex(&plan.before_hash).is_none()
            || plan.windows.is_empty()
        {
            return Err(invalid(
                "Prepared priority rules do not match the retained record",
            ));
        }
        let catalog = PreparedCardPrograms::open(record)?;
        if catalog.fingerprint() != plan.semantics_fingerprint {
            return Err(invalid(
                "Prepared priority rules no longer match the card catalog",
            ));
        }
        let hash = manifest["final_state_hash"]
            .as_str()
            .expect("record manifest verifies its hash field");
        let successor = if hash == plan.before_hash {
            None
        } else {
            Some(plan.check_successor(record, hash)?)
        };
        Ok(Self { plan, successor })
    }
}

impl Preparation {
    fn check_successor(&self, record: &GameRecordDirectory, hash: &str) -> io::Result<String> {
        let journal = record
            .open_journal("commands.jsonl")?
            .ok_or_else(|| invalid("Prepared priority checkpoint changed before opening"))?;
        let mut final_row = None;
        for line in journal.lines() {
            let line = line?;
            if !line.trim().is_empty() {
                final_row = Some(line);
            }
        }
        let last: CompletedPass = serde_json::from_str(
            &final_row.ok_or_else(|| invalid("The prepared priority successor has no command"))?,
        )
        .map_err(io::Error::other)?;
        // A reopened owner may serve its accepted receipt. Any new pass still
        // requires a plan for the exact checkpoint it would change.
        if last.action != "pass"
            || last.before_state_hash != self.before_hash
            || last.after_state_hash != hash
            || !last.client_receipt.ok
            || !last.client_receipt.state_changed
            || last.client_receipt.game_id != self.game_id
            || !is_next_revision(self.before_revision, last.client_receipt.state_revision)
        {
            return Err(invalid(
                "Prepared priority checkpoint changed before opening",
            ));
        }
        Ok(last.after_state_hash)
    }
}

impl NativePriorityRules for PreparedPassRules {
    fn semantics_fingerprint(&self) -> &str {
        &self.plan.semantics_fingerprint
    }

    fn admit_checkpoint(&self, checkpoint: &VerifiedCheckpoint) -> io::Result<()> {
        let hash = checkpoint.state_hash();
        if (hash == self.plan.before_hash && checkpoint.revision() == self.plan.before_revision)
            || (self.successor.as_deref() == Some(hash)
                && is_next_revision(self.plan.before_revision, checkpoint.revision()))
        {
            Ok(())
        } else {
            Err(invalid("The priority preparation is stale"))
        }
    }

    fn read_window(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        _submitted: &PreparedPriorityPass,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        if checkpoint.state_hash() != self.plan.before_hash
            || !is_next_revision(self.plan.before_revision, cursor.revision)
        {
            return Err(invalid("The priority preparation is stale"));
        }
        let window = self
            .plan
            .windows
            .get(cursor.seat)
            .ok_or_else(|| invalid("The priority preparation did not cover this seat"))?;
        let config: Configuration = read(checkpoint, "config")?;
        let counters: BTreeMap<String, u64> = read(checkpoint, "ref_counters")?;
        let players: BTreeMap<String, Player> = read(checkpoint, "players")?;
        let eliminated = read_eliminated_players(checkpoint)?;
        let player = players
            .get(cursor.seat)
            .ok_or_else(|| invalid("The priority seat is missing"))?;
        if !player_is_live(cursor.seat, player.in_game, &eliminated) {
            return Err(invalid("The priority seat is not active"));
        }
        if let Some(controller) = window.controller.as_deref() {
            let controller_state = players
                .get(controller)
                .ok_or_else(|| invalid("The priority controller is missing"))?;
            if controller.is_empty()
                || !player_is_live(controller, controller_state.in_game, &eliminated)
            {
                return Err(invalid("The priority controller is not active"));
            }
        }
        let rooms: Option<u64> =
            read_optional_member::<Option<u64>>(checkpoint, "split_permanent_face_values_version")?
                .flatten();
        let frame = PriorityFrame {
            seat: cursor.seat.into(),
            revision: cursor.revision,
            event_sequence: cursor.event_sequence,
            opportunity_sequence: cursor.opportunity_sequence,
            turn_sequence: read(checkpoint, "turn_sequence")?,
            step_occurrence: read(checkpoint, "phase_index")?,
            priority_epoch: read(checkpoint, "priority_epoch")?,
            active_player: read(checkpoint, "active_player")?,
            phase: read(checkpoint, "phase")?,
            step: read(checkpoint, "step")?,
            held: window.held,
            auto_pass_empty: config.auto_pass_empty_priority,
            manual_main: config.manual_active_main_phase,
            special_actions: config.priority_special_actions_version == Some(1),
            shared_rooms: rooms == Some(2),
            land_plays_remaining: window.lands,
            epochs: read_priority_epochs(&counters, cursor.seat),
            stack: read(checkpoint, "stack")?,
            yield_policy: player.yield_policy.clone(),
            optimization: window.optimization.clone(),
        };
        Ok(PriorityWindowRead {
            frame,
            offers: window.offers.clone(),
            controller: window.controller.clone(),
        })
    }

    fn command_context(&self, _principal: &str) -> PriorityCommandContext {
        PriorityCommandContext {
            holds: self.plan.holds.clone(),
            ..PriorityCommandContext::default()
        }
    }
}

#[derive(Deserialize)]
struct Configuration {
    auto_pass_empty_priority: bool,
    manual_active_main_phase: bool,
    priority_special_actions_version: Option<u64>,
}

#[derive(Deserialize)]
struct Player {
    #[serde(default = "active")]
    in_game: bool,
    yield_policy: Box<RawValue>,
}

fn read<T: DeserializeOwned>(checkpoint: &VerifiedCheckpoint, name: &str) -> io::Result<T> {
    read_member(
        checkpoint,
        name,
        "Prepared priority checkpoint is missing a rule field",
    )
}
