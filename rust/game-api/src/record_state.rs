//! Verify and reconstruct the authoritative state of a Game Record v3 checkpoint.

mod history;

use crate::checkpoint_io::invalid;
use crate::{decision::CheckpointCapability, record_layout::RECORD_SCHEMA_VERSION};
use history::{
    OPPORTUNITIES, OpportunityHistory, OpportunityInput, OpportunityPrefix, authoritative_hash,
    read_opportunities,
};
use ring::digest::{Context, Digest};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use serde_json::value::to_raw_value;
use std::collections::BTreeMap;
use std::io::{self, BufRead, Cursor};
use std::sync::OnceLock;

type StateMembers = BTreeMap<String, Box<RawValue>>;

#[derive(Deserialize)]
struct Checkpoint {
    schema_version: u32,
    kind: String,
    state_hash: String,
    #[serde(default, deserialize_with = "read_row_count")]
    opportunity_journal_rows: Option<usize>,
    state: StateMembers,
}

// Omitting the extension flag is valid, while a declared null is malformed.
fn read_row_count<'de, D: serde::Deserializer<'de>>(input: D) -> Result<Option<usize>, D::Error> {
    usize::deserialize(input).map(Some)
}

pub struct VerifiedCheckpoint {
    revision: u64,
    state_hash: String,
    members: StateMembers,
    opportunities: Option<OpportunityHistory>,
}

pub(crate) struct ResidentCheckpointUpdate {
    checkpoint: Checkpoint,
    revision: u64,
    added: Vec<Box<RawValue>>,
    prefix: OpportunityPrefix,
    journal_digest: Context,
}

impl ResidentCheckpointUpdate {
    pub(crate) fn expected_journal_digest(&self) -> Digest {
        self.journal_digest.clone().finish()
    }
}

impl VerifiedCheckpoint {
    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub fn state_hash(&self) -> &str {
        &self.state_hash
    }

    /// Names present in the verified state, including an external opportunity journal.
    pub fn state_member_names(&self) -> impl Iterator<Item = &str> {
        self.members.keys().map(String::as_str).chain(
            self.opportunities
                .as_ref()
                .filter(|_| !self.members.contains_key(OPPORTUNITIES))
                .map(|_| OPPORTUNITIES),
        )
    }

    pub fn state_member(&self, name: &str) -> Option<&RawValue> {
        if name == OPPORTUNITIES
            && let Some(history) = &self.opportunities
        {
            return Some(history.materialized.get_or_init(|| {
                to_raw_value(&history.rows).expect("verified journal rows are JSON")
            }));
        }
        self.members.get(name).map(Box::as_ref)
    }

    pub(crate) fn use_matching_opportunity_journal<R: BufRead>(
        &mut self,
        open_journal: impl FnOnce() -> io::Result<Option<R>>,
    ) -> io::Result<()> {
        let Some(inline) = self.members.get(OPPORTUNITIES) else {
            return Ok(());
        };
        let Ok(rows) = serde_json::from_str::<Vec<&RawValue>>(inline.get()) else {
            return Ok(());
        };
        let mut members = member_refs(&self.members);
        members.remove(OPPORTUNITIES);
        match load_opportunity_history(members, open_journal()?, rows.len(), &self.state_hash) {
            Ok(history) if history.file.line_boundary => {
                self.members.remove(OPPORTUNITIES);
                self.opportunities = Some(history);
            }
            Ok(_) => {}
            // Historical inline records can have an absent or different journal.
            // Keep their verified inline representation in that case.
            Err(error) if error.kind() == io::ErrorKind::InvalidData => {}
            Err(error) => return Err(error),
        }
        Ok(())
    }

    pub(crate) fn prepare_resident_update(
        &self,
        staged: &EncodedCheckpoint,
        game_id: &str,
        opportunity_suffix: &[u8],
    ) -> io::Result<Option<ResidentCheckpointUpdate>> {
        let Some(history) = self
            .opportunities
            .as_ref()
            .filter(|history| history.file.line_boundary)
        else {
            return Ok(None);
        };
        let (checkpoint, revision) = parse_checkpoint(&staged.bytes, game_id, &staged.state_hash)?;
        let expected = checkpoint
            .opportunity_journal_rows
            .and_then(|count| count.checked_sub(history.rows.len()))
            .ok_or_else(|| invalid("Opportunity journal does not extend its verified prefix"))?;
        let (added, _) = read_opportunities(Some(Cursor::new(opportunity_suffix)), expected)?;
        let members = member_refs(&checkpoint.state);
        let (hash, prefix) = authoritative_hash(
            &members,
            Some(OpportunityInput {
                prior: &history.rows,
                added: &added,
                cached: Some(&history.prefix),
            }),
        )?;
        check_state_hash(&checkpoint.state_hash, &hash)?;
        let mut journal_digest = history.file.digest.clone();
        journal_digest.update(opportunity_suffix);
        Ok(Some(ResidentCheckpointUpdate {
            checkpoint,
            revision,
            added,
            prefix: prefix.expect("external opportunities produce a digest prefix"),
            journal_digest,
        }))
    }

    pub(crate) fn apply_resident_update(&mut self, update: ResidentCheckpointUpdate) {
        let history = self
            .opportunities
            .as_mut()
            .expect("validated resident journal update");
        history.rows.extend(update.added);
        history.materialized.take();
        history.prefix = update.prefix;
        history.file.digest = update.journal_digest;
        self.revision = update.revision;
        self.state_hash = update.checkpoint.state_hash;
        self.members = update.checkpoint.state;
    }

    /// Start a draft from the verified authoritative state. Unknown
    /// compatibility fields carry through without interpretation.
    pub fn draft(&self) -> CheckpointDraft<'_> {
        CheckpointDraft {
            previous: self,
            edits: BTreeMap::new(),
            additions: Vec::new(),
            last_step_skip: None,
        }
    }
}

pub struct CheckpointDraft<'a> {
    previous: &'a VerifiedCheckpoint,
    edits: BTreeMap<String, Option<Box<RawValue>>>,
    additions: Vec<Box<RawValue>>,
    // The event journal is external to checkpoint state. Keep the cursor for
    // consecutive proposals in this draft only, never as a new v3 wire field.
    pub(crate) last_step_skip: Option<(u64, u64)>,
}

pub struct EncodedCheckpoint {
    pub state_hash: String,
    pub bytes: Vec<u8>,
}

impl CheckpointDraft<'_> {
    pub(crate) fn base_state_hash(&self) -> &str {
        self.previous.state_hash()
    }

    pub fn state_member(&self, name: &str) -> Option<&RawValue> {
        self.edits
            .get(name)
            .map_or_else(|| self.previous.state_member(name), |edit| edit.as_deref())
    }

    pub fn set(&mut self, name: &str, value: &impl Serialize) -> io::Result<()> {
        self.update(name, Some(to_raw_value(value).map_err(io::Error::other)?))
    }

    pub fn remove(&mut self, name: &str) -> io::Result<()> {
        self.update(name, None)
    }

    fn update(&mut self, name: &str, value: Option<Box<RawValue>>) -> io::Result<()> {
        if matches!(name, "game_id" | "events" | "capabilities" | OPPORTUNITIES)
            || (name == "revision" && value.is_none())
        {
            return Err(invalid("The checkpoint owner manages this field"));
        }
        self.edits.insert(name.into(), value);
        Ok(())
    }

    pub fn append_opportunity(&mut self, row: &impl Serialize) -> io::Result<()> {
        let raw = to_raw_value(row).map_err(io::Error::other)?;
        if !raw.get().starts_with('{') {
            return Err(invalid("An opportunity journal row must be an object"));
        }
        self.additions.push(raw);
        Ok(())
    }

    /// Retain an existing journal-backed layout. Its new rows must be
    /// committed atomically with this draft before the checkpoint can load.
    pub fn encode(&self) -> io::Result<EncodedCheckpoint> {
        self.encode_with_capabilities(&[])
    }

    pub(crate) fn encode_with_capabilities(
        &self,
        active_capabilities: &[CheckpointCapability<'_>],
    ) -> io::Result<EncodedCheckpoint> {
        let mut members = member_refs(&self.previous.members);
        for (name, value) in &self.edits {
            match value {
                Some(value) => {
                    members.insert(name.as_str(), value.as_ref());
                }
                None => {
                    members.remove(name.as_str());
                }
            }
        }
        let revision: u64 = members
            .get("revision")
            .and_then(|value| serde_json::from_str(value.get()).ok())
            .ok_or_else(|| invalid("Checkpoint revision must be a nonnegative integer"))?;
        if revision < self.previous.revision {
            return Err(invalid("Checkpoint revision cannot go backwards"));
        }
        members.insert("events", serde_json::from_str("[]").expect("valid JSON"));
        members.insert(
            "capabilities",
            serde_json::from_str("{}").expect("valid JSON"),
        );
        let inline;
        let external = self.previous.opportunities.as_ref();
        if external.is_none() && !self.additions.is_empty() {
            let mut rows: Vec<&RawValue> = members
                .get(OPPORTUNITIES)
                .map(|value| serde_json::from_str(value.get()))
                .transpose()
                .map_err(|_| invalid("Invalid opportunity array in the prior checkpoint"))?
                .unwrap_or_default();
            rows.extend(self.additions.iter().map(Box::as_ref));
            inline = to_raw_value(&rows).map_err(io::Error::other)?;
            members.insert(OPPORTUNITIES, inline.as_ref());
        }
        let (state_hash, prefix) = authoritative_hash(
            &members,
            external.map(|history| OpportunityInput {
                prior: &history.rows,
                added: &self.additions,
                cached: Some(&history.prefix),
            }),
        )?;
        let external_rows = prefix.map(|prefix| prefix.count);
        #[derive(Serialize)]
        struct Envelope<'a> {
            schema_version: u32,
            kind: &'static str,
            state_hash: &'a str,
            active_capabilities: &'a [CheckpointCapability<'a>],
            #[serde(skip_serializing_if = "Option::is_none")]
            opportunity_journal_rows: Option<usize>,
            state: BTreeMap<&'a str, &'a RawValue>,
        }
        let bytes = serde_json::to_vec(&Envelope {
            schema_version: RECORD_SCHEMA_VERSION,
            kind: "authoritative-checkpoint",
            state_hash: &state_hash,
            active_capabilities,
            opportunity_journal_rows: external_rows,
            state: members,
        })
        .map_err(io::Error::other)?;
        Ok(EncodedCheckpoint { state_hash, bytes })
    }
}

pub(crate) fn decode_verified<R: BufRead>(
    bytes: &[u8],
    game_id: &str,
    manifest_hash: &str,
    open_opportunities: impl FnOnce() -> io::Result<Option<R>>,
) -> io::Result<VerifiedCheckpoint> {
    let (checkpoint, revision) = parse_checkpoint(bytes, game_id, manifest_hash)?;
    let members = member_refs(&checkpoint.state);
    let opportunities = if let Some(count) = checkpoint.opportunity_journal_rows {
        Some(load_opportunity_history(
            members,
            open_opportunities()?,
            count,
            &checkpoint.state_hash,
        )?)
    } else {
        let (hash, _) = authoritative_hash(&members, None)?;
        check_state_hash(&checkpoint.state_hash, &hash)?;
        None
    };
    Ok(VerifiedCheckpoint {
        revision,
        state_hash: checkpoint.state_hash,
        members: checkpoint.state,
        opportunities,
    })
}

fn load_opportunity_history<R: BufRead>(
    members: BTreeMap<&str, &RawValue>,
    journal: Option<R>,
    count: usize,
    expected_hash: &str,
) -> io::Result<OpportunityHistory> {
    let (rows, file) = read_opportunities(journal, count)?;
    let (hash, prefix) = authoritative_hash(
        &members,
        Some(OpportunityInput {
            prior: &rows,
            added: &[],
            cached: None,
        }),
    )?;
    check_state_hash(expected_hash, &hash)?;
    Ok(OpportunityHistory {
        rows,
        materialized: OnceLock::new(),
        prefix: prefix.expect("external opportunities produce a digest prefix"),
        file,
    })
}

fn parse_checkpoint(
    bytes: &[u8],
    game_id: &str,
    manifest_hash: &str,
) -> io::Result<(Checkpoint, u64)> {
    let checkpoint: Checkpoint =
        serde_json::from_slice(bytes).map_err(|_| invalid("Invalid Game Record checkpoint"))?;
    if checkpoint.schema_version != RECORD_SCHEMA_VERSION
        || checkpoint.kind != "authoritative-checkpoint"
        || checkpoint.state_hash != manifest_hash
    {
        return Err(invalid(
            "Checkpoint metadata differs from its committed manifest",
        ));
    }
    let saved_game: String = state_member(&checkpoint.state, "game_id")?;
    if saved_game != game_id {
        return Err(invalid("Checkpoint belongs to a different game"));
    }
    let revision = state_member(&checkpoint.state, "revision")?;
    if checkpoint.opportunity_journal_rows.is_some() && checkpoint.state.contains_key(OPPORTUNITIES)
    {
        return Err(invalid(
            "Checkpoint stores opportunities inline and in a journal",
        ));
    }
    Ok((checkpoint, revision))
}

fn check_state_hash(expected: &str, hash: &str) -> io::Result<()> {
    if hash != expected {
        return Err(invalid(
            "Checkpoint state hash does not match its committed payload",
        ));
    }
    Ok(())
}

fn member_refs(members: &StateMembers) -> BTreeMap<&str, &RawValue> {
    members
        .iter()
        .map(|(key, value)| (key.as_str(), value.as_ref()))
        .collect()
}

fn state_member<T: serde::de::DeserializeOwned>(
    members: &StateMembers,
    name: &str,
) -> io::Result<T> {
    members
        .get(name)
        .and_then(|value| serde_json::from_str(value.get()).ok())
        .ok_or_else(|| invalid("Checkpoint is missing a typed state identity"))
}
