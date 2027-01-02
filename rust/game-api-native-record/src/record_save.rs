//! A Game Record v3 save transaction compatible with the Python recovery directory.
//!
//! The serialized game owner prepares the record bytes and is the sole writer
//! for its directory. Returning successfully marks the save committed.

use crate::checkpoint_io::{
    atomic_replace_file, atomic_write_file, invalid, is_alias, is_lowercase_hex_sha256,
    regular_file, retain_file, sha256_reader, sync_parent_dir, write_new_synced,
};
use crate::record_layout::{
    GAME_ID_LENGTH, IN_PLACE_RECORD_FILES, JOURNAL_PREFIX_SIZES, RECORD_JOURNALS,
    RECORD_SCHEMA_VERSION, RECOVERY_DIRECTORY, REPLACED_RECORD_FILES,
};
use ring::digest::Digest;
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufReader, Write};
use std::path::{Path, PathBuf};
use tempfile::Builder;

/// Minimal read-only view of a staged priority handoff required by
/// [`GameRecordDirectory::commit_priority_handoff`] and
/// [`GameRecordDirectory::commit_resident_priority_handoff`].
pub trait PriorityHandoffCommit {
    fn checkpoint(&self) -> &crate::EncodedCheckpoint;
    fn event_suffix(&self) -> &[u8];
    fn opportunity_suffix(&self) -> &[u8];
}

/// Minimal read-only view of staged priority journal suffixes required by
/// [`GameRecordDirectory::commit_priority_handoff`] and
/// [`GameRecordDirectory::commit_resident_priority_handoff`].
pub trait PriorityJournalsCommit {
    fn prior_state_hash(&self) -> &str;
    fn next_state_hash(&self) -> &str;
    fn command_suffix(&self) -> &[u8];
    fn decision_suffix(&self) -> &[u8];
}

pub enum JournalUpdate<'a> {
    Unchanged,
    Replace(&'a [u8]),
    Append {
        previous_bytes: u64,
        suffix: &'a [u8],
    },
}

/// Prepared bytes from one authoritative game update. Journal positions use
/// the generated Game Record ordering.
pub struct RecordUpdate<'a> {
    pub previous_state_hash: &'a str,
    pub manifest: &'a [u8],
    pub checkpoint: &'a [u8],
    pub journals: [JournalUpdate<'a>; RECORD_JOURNALS.len()],
}

pub struct GameRecordDirectory {
    directory: PathBuf,
    game_id: String,
}

#[derive(Deserialize)]
struct Manifest<'a> {
    game_id: &'a str,
    schema_version: u32,
    final_state_hash: &'a str,
}

#[derive(Deserialize)]
struct Checkpoint<'a> {
    schema_version: u32,
    state_hash: &'a str,
    #[serde(borrow)]
    state: CheckpointIdentity<'a>,
}

#[derive(Deserialize)]
struct CheckpointIdentity<'a> {
    game_id: &'a str,
}

impl GameRecordDirectory {
    /// Open an existing save inside the server-owned record root.
    pub fn open(root: &Path, game_id: &str) -> io::Result<Self> {
        if !game_id_is_valid(game_id) {
            return Err(invalid("Invalid game id"));
        }
        let root = root.canonicalize()?;
        let directory = root.join(game_id);
        let metadata = fs::symlink_metadata(&directory)?;
        if !metadata.is_dir() || is_alias(&metadata) || directory.canonicalize()? != directory {
            return Err(invalid("Game path escaped the persistence root"));
        }
        Ok(Self {
            directory,
            game_id: game_id.into(),
        })
    }

    pub fn read_manifest(&self) -> io::Result<serde_json::Value> {
        let path = self.directory.join("manifest.json");
        regular_file(&path)?;
        let bytes = fs::read(path)?;
        self.check_manifest(&bytes, "Game Record manifest belongs to a different game")?;
        serde_json::from_slice(&bytes).map_err(io::Error::other)
    }

    /// Read the saved program bundle for admission to a native rules owner.
    pub fn read_semantics(&self) -> io::Result<Vec<u8>> {
        let path = self.directory.join("semantics.json");
        regular_file(&path)?;
        fs::read(path)
    }

    #[cfg(feature = "native-game")]
    pub fn read_initial_checkpoint(&self) -> io::Result<Vec<u8>> {
        let path = self.directory.join("initial-checkpoint.json.gz");
        let metadata = regular_file(&path)?.ok_or_else(|| invalid("Missing initial checkpoint"))?;
        if metadata.len() > 32 * 1024 * 1024 {
            return Err(invalid(
                "Initial checkpoint archive exceeds the fork admission bound",
            ));
        }
        fs::read(path)
    }

    pub fn open_journal(&self, name: &str) -> io::Result<Option<BufReader<File>>> {
        if !RECORD_JOURNALS.contains(&name) {
            return Err(invalid("Unknown Game Record journal"));
        }
        let path = self.directory.join(name);
        if regular_file(&path)?.is_none() {
            return Ok(None);
        }
        Ok(Some(BufReader::new(File::open(path)?)))
    }

    /// Serialize Python and native match owners. The lease ends when
    /// its file handle closes, including at process exit.
    pub fn acquire_native_writer(&self) -> io::Result<File> {
        let root = self.directory.parent().expect("record path has a root");
        let locks = root.join(".writer-locks");
        fs::create_dir_all(&locks)?;
        let metadata = fs::symlink_metadata(&locks)?;
        if !metadata.is_dir() || is_alias(&metadata) || locks.canonicalize()? != locks {
            return Err(invalid(
                "Game writer lease path escaped the persistence root",
            ));
        }
        let path = locks.join(format!("{}.lock", self.game_id));
        regular_file(&path)?;
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(path)?;
        file.try_lock().map_err(io::Error::from)?;
        let dir_meta = fs::symlink_metadata(&self.directory)?;
        if !dir_meta.is_dir()
            || is_alias(&dir_meta)
            || self.directory.canonicalize()? != self.directory
        {
            return Err(invalid(
                "Game path changed before the writer lease was acquired",
            ));
        }
        Ok(file)
    }

    /// Restore the previous committed bytes when a save stopped before commit.
    pub fn recover_interrupted_save(&mut self) -> io::Result<()> {
        let pending = self.directory.join(RECOVERY_DIRECTORY);
        let metadata = match fs::symlink_metadata(&pending) {
            Ok(metadata) => metadata,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
            Err(error) => return Err(error),
        };
        if !metadata.is_dir() || is_alias(&metadata) {
            return Err(invalid("Interrupted record backup is not a directory"));
        }
        if regular_file(&pending.join("checkpoint.json"))?.is_none()
            || regular_file(&pending.join("manifest.json"))?.is_none()
        {
            return Err(invalid("Interrupted record backup is incomplete"));
        }
        let manifest_bytes = fs::read(pending.join("manifest.json"))?;
        self.check_manifest(
            &manifest_bytes,
            "Interrupted record backup belongs to a different game",
        )?;

        let prefix_file = pending.join(JOURNAL_PREFIX_SIZES);
        let sizes: BTreeMap<String, u64> = if regular_file(&prefix_file)?.is_some() {
            serde_json::from_slice(&fs::read(&prefix_file)?)
                .map_err(|_| invalid("Interrupted journal backup has invalid prefix lengths"))?
        } else {
            BTreeMap::new()
        };
        for (name, length) in &sizes {
            if !RECORD_JOURNALS.contains(&name.as_str()) {
                return Err(invalid(
                    "Interrupted journal backup has invalid prefix lengths",
                ));
            }
            if regular_file(&pending.join(name))?.is_none_or(|file| file.len() < *length) {
                return Err(invalid(
                    "Interrupted journal backup is missing committed bytes",
                ));
            }
        }
        for name in saved_files() {
            regular_file(&self.directory.join(name))?;
            regular_file(&pending.join(name))?;
        }
        for (name, length) in sizes {
            let journal = OpenOptions::new().write(true).open(pending.join(name))?;
            if journal.metadata()?.len() > length {
                journal.set_len(length)?;
                journal.sync_all()?;
            }
        }

        let scratch = Builder::new()
            .prefix(".record-restore-")
            .tempdir_in(&self.directory)?;
        for name in saved_files() {
            let backup = pending.join(name);
            let current = self.directory.join(name);
            let current_exists = regular_file(&current)?.is_some();
            if regular_file(&backup)?.is_some() {
                let staged = scratch.path().join(name);
                retain_file(&backup, &staged, false)?;
                fs::rename(staged, current)?;
            } else if current_exists {
                fs::remove_file(current)?;
            }
        }
        fs::rename(pending, scratch.path().join("restored"))?;
        sync_parent_dir(&self.directory)
    }

    /// Read a committed checkpoint and verify its state hash before use.
    pub fn read_verified_checkpoint(&self) -> io::Result<crate::VerifiedCheckpoint> {
        match fs::symlink_metadata(self.directory.join(RECOVERY_DIRECTORY)) {
            Ok(_) => {
                return Err(invalid(
                    "The interrupted Game Record must be recovered before loading",
                ));
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
        let manifest_path = self.directory.join("manifest.json");
        let checkpoint_path = self.directory.join("checkpoint.json");
        regular_file(&manifest_path)?;
        regular_file(&checkpoint_path)?;
        let manifest_bytes = fs::read(manifest_path)?;
        let committed = self.check_manifest(
            &manifest_bytes,
            "Game Record manifest belongs to a different game",
        )?;
        self.verify_payload(&fs::read(checkpoint_path)?, committed.final_state_hash)
    }

    pub fn verify_payload(
        &self,
        bytes: &[u8],
        state_hash: &str,
    ) -> io::Result<crate::VerifiedCheckpoint> {
        crate::record_state::decode_verified(bytes, &self.game_id, state_hash, || {
            let path = self.directory.join("opportunities.jsonl");
            if regular_file(&path)?.is_none() {
                return Ok(None);
            }
            Ok(Some(BufReader::new(File::open(path)?)))
        })
    }

    /// Publish one staged priority command across all four journals and the
    /// authoritative checkpoint using the Game Record commit marker.
    pub fn commit_priority_handoff(
        &mut self,
        handoff: &impl PriorityHandoffCommit,
        journals: &impl PriorityJournalsCommit,
        manifest: &[u8],
    ) -> io::Result<crate::VerifiedCheckpoint> {
        self.commit_priority_checked(
            journals.prior_state_hash(),
            journals.next_state_hash(),
            &handoff.checkpoint().bytes,
            &handoff.checkpoint().state_hash,
            journals.command_suffix(),
            handoff.event_suffix(),
            journals.decision_suffix(),
            handoff.opportunity_suffix(),
            manifest,
            Self::verify_payload,
        )
    }

    pub fn commit_resident_priority_handoff(
        &mut self,
        current: &mut crate::VerifiedCheckpoint,
        handoff: &impl PriorityHandoffCommit,
        journals: &impl PriorityJournalsCommit,
        manifest: &[u8],
    ) -> io::Result<()> {
        if current.state_hash() != journals.prior_state_hash() {
            return Err(invalid(
                "The resident state changed after staging the command",
            ));
        }
        let Some(next) = current.prepare_resident_update(
            handoff.checkpoint(),
            &self.game_id,
            handoff.opportunity_suffix(),
        )?
        else {
            *current = self.commit_priority_handoff(handoff, journals, manifest)?;
            return Ok(());
        };
        let expected = next.expected_journal_digest();
        // Check the persisted bytes against the verified prefix and exact new
        // rows before publishing. Reopening still performs full state verification.
        self.commit_priority_checked(
            journals.prior_state_hash(),
            journals.next_state_hash(),
            &handoff.checkpoint().bytes,
            &handoff.checkpoint().state_hash,
            journals.command_suffix(),
            handoff.event_suffix(),
            journals.decision_suffix(),
            handoff.opportunity_suffix(),
            manifest,
            |record, _, _| record.verify_opportunity_digest(expected),
        )?;
        current.apply_resident_update(next);
        Ok(())
    }

    pub fn verify_opportunity_digest(&self, expected: Digest) -> io::Result<()> {
        let path = self.directory.join("opportunities.jsonl");
        if regular_file(&path)?.is_none() {
            return Err(invalid("The saved opportunity journal is missing"));
        }
        let mut reader = BufReader::with_capacity(64 * 1024, File::open(path)?);
        let actual = sha256_reader(&mut reader)?;
        if actual.as_ref() != expected.as_ref() {
            return Err(invalid(
                "The opportunity journal differs from its verified prefix and suffix",
            ));
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    pub fn commit_priority_checked<T>(
        &mut self,
        prior_state_hash: &str,
        next_state_hash: &str,
        checkpoint_bytes: &[u8],
        checkpoint_state_hash: &str,
        command_suffix: &[u8],
        event_suffix: &[u8],
        decision_suffix: &[u8],
        opportunity_suffix: &[u8],
        manifest: &[u8],
        verify: impl FnOnce(&Self, &[u8], &str) -> io::Result<T>,
    ) -> io::Result<T> {
        if next_state_hash != checkpoint_state_hash
            || command_suffix.is_empty()
            || decision_suffix.is_empty()
            || opportunity_suffix.is_empty()
        {
            return Err(invalid(
                "The staged priority journals do not match the checkpoint",
            ));
        }
        self.recover_interrupted_save()?;
        let suffixes = [
            command_suffix,
            event_suffix,
            decision_suffix,
            opportunity_suffix,
        ];
        let mut updates = std::array::from_fn(|_| JournalUpdate::Unchanged);
        for ((name, suffix), update) in RECORD_JOURNALS.into_iter().zip(suffixes).zip(&mut updates)
        {
            if suffix.is_empty() {
                continue;
            }
            if !suffix.ends_with(b"\n") {
                return Err(invalid("Invalid staged priority journal suffix"));
            }
            *update = match regular_file(&self.directory.join(name))? {
                Some(file) => JournalUpdate::Append {
                    previous_bytes: file.len(),
                    suffix,
                },
                None => JournalUpdate::Replace(suffix),
            };
        }
        self.commit_checked(
            RecordUpdate {
                previous_state_hash: prior_state_hash,
                manifest,
                checkpoint: checkpoint_bytes,
                journals: updates,
            },
            verify,
        )
    }

    /// Replace lifecycle metadata under the game writer lease. The replayable
    /// record is byte-for-byte the same on either side of this commit point.
    pub fn commit_lifecycle_manifest(
        &mut self, before: &serde_json::Value, next: &serde_json::Value,
    ) -> io::Result<()> {
        self.recover_interrupted_save()?;
        if self.read_manifest()? != *before || before["final_state_hash"] != next["final_state_hash"] {
            return Err(invalid("The game changed before committing its lifecycle"));
        }
        let bytes = serde_json::to_vec(next).map_err(io::Error::other)?;
        self.check_manifest(&bytes, "Game Record manifest belongs to a different game")?;
        atomic_write_file(&self.directory.join("manifest.json"), &bytes)
    }

    /// Save checkpoint, journals and manifest under the same commit point as
    /// the existing directory writer. This operates on an already saved game.
    pub fn commit(&mut self, update: RecordUpdate<'_>) -> io::Result<()> {
        self.commit_checked(update, Self::verify_payload).map(drop)
    }

    fn commit_checked<T>(
        &mut self,
        update: RecordUpdate<'_>,
        verify: impl FnOnce(&Self, &[u8], &str) -> io::Result<T>,
    ) -> io::Result<T> {
        self.recover_interrupted_save()?;
        let state_hash = self.validate_update(&update)?;
        let checkpoint = update.checkpoint;

        let scratch = Builder::new()
            .prefix(".record-save-")
            .tempdir_in(&self.directory)?;
        let before = scratch.path().join("before");
        fs::create_dir(&before)?;
        for name in saved_files() {
            let current = self.directory.join(name);
            if regular_file(&current)?.is_some() {
                retain_file(
                    &current,
                    &before.join(name),
                    IN_PLACE_RECORD_FILES.contains(&name),
                )?;
            }
        }
        let mut sizes = BTreeMap::new();
        for name in RECORD_JOURNALS {
            if let Some(file) = regular_file(&before.join(name))? {
                sizes.insert(name, file.len());
            }
        }
        write_new_synced(
            &before.join(JOURNAL_PREFIX_SIZES),
            &serde_json::to_vec(&sizes).map_err(io::Error::other)?,
        )?;
        let pending = self.directory.join(RECOVERY_DIRECTORY);
        fs::rename(&before, &pending)?;
        let saved = (|| {
            self.write_update(scratch.path(), update)?;
            let verified = verify(self, checkpoint, state_hash)?;
            fs::rename(&pending, &before)?;
            sync_parent_dir(&self.directory)?;
            Ok::<_, io::Error>(verified)
        })();
        match saved {
            Ok(checkpoint) => Ok(checkpoint),
            Err(cause) => match self.recover_interrupted_save() {
                Ok(()) => Err(cause),
                Err(rollback) => Err(io::Error::new(
                    cause.kind(),
                    format!("{cause}; record rollback deferred: {rollback}"),
                )),
            },
        }
    }

    fn validate_update<'a>(&self, update: &RecordUpdate<'a>) -> io::Result<&'a str> {
        let path = self.directory.join("manifest.json");
        if regular_file(&path)?.is_none()
            || regular_file(&self.directory.join("checkpoint.json"))?.is_none()
        {
            return Err(invalid(
                "A command update requires an existing game manifest and checkpoint",
            ));
        }
        let committed = fs::read(path)?;
        let committed =
            self.check_manifest(&committed, "The game changed after the command was prepared")?;
        if committed.final_state_hash != update.previous_state_hash {
            return Err(invalid("The game changed after the command was prepared"));
        }
        let proposed = manifest(update.manifest)?;
        let checkpoint: Checkpoint<'_> = serde_json::from_slice(update.checkpoint)
            .map_err(|_| invalid("Invalid Game Record checkpoint"))?;
        if proposed.game_id != self.game_id
            || checkpoint.state.game_id != self.game_id
            || checkpoint.schema_version != RECORD_SCHEMA_VERSION
            || checkpoint.state_hash != proposed.final_state_hash
        {
            return Err(invalid(
                "Checkpoint and manifest do not identify the same game state",
            ));
        }
        Ok(proposed.final_state_hash)
    }

    fn write_update(&self, scratch: &Path, update: RecordUpdate<'_>) -> io::Result<()> {
        atomic_replace_file(
            scratch,
            &self.directory,
            "checkpoint.json",
            update.checkpoint,
        )?;
        for (name, journal) in RECORD_JOURNALS.into_iter().zip(update.journals) {
            match journal {
                JournalUpdate::Unchanged => {}
                JournalUpdate::Replace(bytes) => {
                    atomic_replace_file(scratch, &self.directory, name, bytes)?
                }
                JournalUpdate::Append {
                    previous_bytes,
                    suffix,
                } => {
                    let current = self.directory.join(name);
                    if regular_file(&current)?.is_none() || !suffix.ends_with(b"\n") {
                        return Err(invalid("Invalid Game Record journal append"));
                    }
                    let mut journal = OpenOptions::new().append(true).open(current)?;
                    if journal.metadata()?.len() != previous_bytes {
                        return Err(invalid(
                            "The journal prefix changed after the command was prepared",
                        ));
                    }
                    journal.write_all(suffix)?;
                    journal.sync_all()?;
                }
            }
        }
        atomic_replace_file(scratch, &self.directory, "manifest.json", update.manifest)
    }

    fn check_manifest<'a>(
        &self,
        bytes: &'a [u8],
        different_game: &'static str,
    ) -> io::Result<Manifest<'a>> {
        let record = manifest(bytes)?;
        if record.game_id != self.game_id {
            return Err(invalid(different_game));
        }
        Ok(record)
    }
}

fn manifest(bytes: &[u8]) -> io::Result<Manifest<'_>> {
    let metadata: Manifest<'_> =
        serde_json::from_slice(bytes).map_err(|_| invalid("Invalid Game Record manifest"))?;
    if metadata.schema_version != RECORD_SCHEMA_VERSION
        || !is_lowercase_hex_sha256(metadata.final_state_hash)
    {
        return Err(invalid(
            "Invalid Game Record manifest version or state hash",
        ));
    }
    Ok(metadata)
}

fn game_id_is_valid(game_id: &str) -> bool {
    let (minimum, maximum) = GAME_ID_LENGTH;
    (minimum..=maximum).contains(&game_id.len())
        && game_id.as_bytes()[0].is_ascii_alphanumeric()
        && game_id
            .bytes()
            .all(|value| value.is_ascii_alphanumeric() || matches!(value, b'_' | b'-'))
}

fn saved_files() -> impl Iterator<Item = &'static str> {
    REPLACED_RECORD_FILES
        .into_iter()
        .chain(IN_PLACE_RECORD_FILES)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::checkpoint_io::{sha256_hex, write_canonical_json};
    use serde_json::{Value, json, value::RawValue};

    fn encode_manifest_and_checkpoint(game_id: &str, state: &Value) -> (String, Vec<u8>, Vec<u8>) {
        let raw_state = serde_json::to_string(state).expect("state json");
        let raw_val: &RawValue = serde_json::from_str(&raw_state).expect("raw state");
        let mut canonical = String::new();
        write_canonical_json(&mut canonical, raw_val).expect("canonical state");
        let state_hash = sha256_hex(canonical.as_bytes());
        let manifest = serde_json::to_vec(&json!({
            "game_id": game_id,
            "schema_version": RECORD_SCHEMA_VERSION,
            "final_state_hash": state_hash,
        }))
        .expect("manifest json");
        let checkpoint = serde_json::to_vec(&json!({
            "schema_version": RECORD_SCHEMA_VERSION,
            "kind": "authoritative-checkpoint",
            "state_hash": state_hash,
            "active_capabilities": [],
            "state": state,
        }))
        .expect("checkpoint json");
        (state_hash, manifest, checkpoint)
    }

    fn seed_directory(game_id: &str, state: &Value) -> (tempfile::TempDir, GameRecordDirectory, String) {
        let root = tempfile::tempdir().expect("tempdir");
        let dir = root.path().join(game_id);
        fs::create_dir(&dir).expect("create game dir");
        let (hash, manifest, checkpoint) = encode_manifest_and_checkpoint(game_id, state);
        atomic_write_file(&dir.join("manifest.json"), &manifest).expect("write manifest");
        atomic_write_file(&dir.join("checkpoint.json"), &checkpoint).expect("write checkpoint");
        atomic_write_file(&dir.join("commands.jsonl"), b"{\"seq\":1}\n").expect("write commands");
        let opened = GameRecordDirectory::open(root.path(), game_id).expect("open record");
        (root, opened, hash)
    }

    #[test]
    fn atomic_commit_and_reload_preserve_eliminated_players() {
        let game_id = "record-save-01";
        let initial = json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
            "eliminated_players": [],
        });
        let (_root, mut record, hash1) = seed_directory(game_id, &initial);
        let next = json!({
            "game_id": game_id,
            "revision": 2,
            "events": [],
            "capabilities": {},
            "eliminated_players": ["p2"],
            "departed_life": {"p2": -2},
        });
        let (hash2, manifest2, checkpoint2) = encode_manifest_and_checkpoint(game_id, &next);
        let mut journals = std::array::from_fn(|_| JournalUpdate::Unchanged);
        journals[0] = JournalUpdate::Append {
            previous_bytes: b"{\"seq\":1}\n".len() as u64,
            suffix: b"{\"seq\":2}\n",
        };
        record
            .commit(RecordUpdate {
                previous_state_hash: &hash1,
                manifest: &manifest2,
                checkpoint: &checkpoint2,
                journals,
            })
            .expect("commit rev 2");

        let reloaded = record.read_verified_checkpoint().expect("reload rev 2");
        assert_eq!(reloaded.revision(), 2);
        assert_eq!(reloaded.state_hash(), hash2);
        assert_eq!(
            serde_json::from_str::<Value>(reloaded.state_member("eliminated_players").unwrap().get()).unwrap(),
            json!(["p2"])
        );
        assert_eq!(
            serde_json::from_str::<Value>(reloaded.state_member("departed_life").unwrap().get()).unwrap(),
            json!({"p2": -2})
        );
        assert_eq!(
            fs::read(record.directory.join("commands.jsonl")).expect("read journal"),
            b"{\"seq\":1}\n{\"seq\":2}\n"
        );
    }

    #[test]
    fn tamper_and_hash_mismatch_fail_closed_and_rollback() {
        let game_id = "record-tamper-01";
        let initial = json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
        });
        let (_root, mut record, hash1) = seed_directory(game_id, &initial);
        let bogus_hash = "0".repeat(64);
        let bad_manifest = serde_json::to_vec(&json!({
            "game_id": game_id,
            "schema_version": RECORD_SCHEMA_VERSION,
            "final_state_hash": bogus_hash,
        }))
        .expect("bad manifest");
        let bad_checkpoint = serde_json::to_vec(&json!({
            "schema_version": RECORD_SCHEMA_VERSION,
            "kind": "authoritative-checkpoint",
            "state_hash": bogus_hash,
            "active_capabilities": [],
            "state": {
                "game_id": game_id,
                "revision": 2,
                "events": [],
                "capabilities": {},
            },
        }))
        .expect("bad checkpoint");
        let err = record
            .commit(RecordUpdate {
                previous_state_hash: &hash1,
                manifest: &bad_manifest,
                checkpoint: &bad_checkpoint,
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);

        let after_rollback = record
            .read_verified_checkpoint()
            .expect("prior committed rev 1 preserved");
        assert_eq!(after_rollback.revision(), 1);
        assert_eq!(after_rollback.state_hash(), hash1);

        let tampered = fs::read_to_string(record.directory.join("checkpoint.json"))
            .expect("read checkpoint")
            .replace("\"revision\":1", "\"revision\":9");
        atomic_write_file(&record.directory.join("checkpoint.json"), tampered.as_bytes())
            .expect("write tampered");
        assert_eq!(
            record.read_verified_checkpoint().unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
    }

    #[test]
    fn recover_interrupted_save_restores_backup_and_truncates_journal() {
        let game_id = "record-recover-01";
        let initial = json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
        });
        let (_root, mut record, hash1) = seed_directory(game_id, &initial);
        let pending = record.directory.join(RECOVERY_DIRECTORY);
        fs::create_dir(&pending).expect("pending dir");
        fs::copy(
            record.directory.join("manifest.json"),
            pending.join("manifest.json"),
        )
        .expect("backup manifest");
        fs::copy(
            record.directory.join("checkpoint.json"),
            pending.join("checkpoint.json"),
        )
        .expect("backup checkpoint");
        fs::write(
            pending.join("commands.jsonl"),
            b"{\"seq\":1}\n{\"seq\":partial",
        )
        .expect("backup oversized journal");
        fs::write(
            pending.join(JOURNAL_PREFIX_SIZES),
            br#"{"commands.jsonl":10}"#,
        )
        .expect("prefix sizes");
        fs::write(record.directory.join("checkpoint.json"), b"corrupted").expect("corrupt live");

        assert!(record.read_verified_checkpoint().is_err());
        record.recover_interrupted_save().expect("recover");

        let restored = record.read_verified_checkpoint().expect("reload restored");
        assert_eq!(restored.state_hash(), hash1);
        assert_eq!(
            fs::read(record.directory.join("commands.jsonl")).expect("read truncated journal"),
            b"{\"seq\":1}\n"
        );
    }

    #[test]
    fn rejects_invalid_game_ids_and_stale_base_hash() {
        let root = tempfile::tempdir().expect("tempdir");
        for bad in ["short", "../escape12", "bad id 1234", "-leadingdash"] {
            assert_eq!(
                GameRecordDirectory::open(root.path(), bad)
                    .err()
                    .expect("invalid game id rejected")
                    .kind(),
                io::ErrorKind::InvalidData
            );
        }
        let game_id = "record-stale-01";
        let initial = json!({
            "game_id": game_id,
            "revision": 1,
            "events": [],
            "capabilities": {},
        });
        let (_dir, mut record, _hash1) = seed_directory(game_id, &initial);
        let stale = "a".repeat(64);
        let (_, manifest, checkpoint) = encode_manifest_and_checkpoint(game_id, &initial);
        let err = record
            .commit(RecordUpdate {
                previous_state_hash: &stale,
                manifest: &manifest,
                checkpoint: &checkpoint,
                journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
            })
            .unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    }
}
