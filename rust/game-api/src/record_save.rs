//! A Game Record v3 save transaction compatible with the Python recovery directory.
//!
//! The serialized game owner prepares the record bytes and is the sole writer
//! for its directory. Returning successfully marks the save committed.

use crate::checkpoint_io::{invalid, is_lowercase_hex_sha256};
use crate::record_layout::{
    GAME_ID_LENGTH, IN_PLACE_RECORD_FILES, JOURNAL_PREFIX_SIZES, RECORD_JOURNALS,
    RECORD_SCHEMA_VERSION, RECOVERY_DIRECTORY, REPLACED_RECORD_FILES,
};
use ring::digest::{Context, Digest, SHA256};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fs::{self, File, Metadata, OpenOptions};
use std::io::{self, BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use tempfile::Builder;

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

    pub(crate) fn read_manifest(&self) -> io::Result<serde_json::Value> {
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
    pub(crate) fn read_initial_checkpoint(&self) -> io::Result<Vec<u8>> {
        let path = self.directory.join("initial-checkpoint.json.gz");
        let metadata = regular_file(&path)?.ok_or_else(|| invalid("Missing initial checkpoint"))?;
        if metadata.len() > 32 * 1024 * 1024 {
            return Err(invalid(
                "Initial checkpoint archive exceeds the fork admission bound",
            ));
        }
        fs::read(path)
    }

    pub(crate) fn open_journal(&self, name: &str) -> io::Result<Option<BufReader<File>>> {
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
    pub(crate) fn acquire_native_writer(&self) -> io::Result<File> {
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
        if !fs::symlink_metadata(&self.directory)?.is_dir()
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
                retain(&backup, &staged, false)?;
                fs::rename(staged, current)?;
            } else if current_exists {
                fs::remove_file(current)?;
            }
        }
        fs::rename(pending, scratch.path().join("restored"))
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

    fn verify_payload(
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
        handoff: &crate::StagedPriorityHandoff,
        journals: &crate::StagedPriorityJournals,
        manifest: &[u8],
    ) -> io::Result<crate::VerifiedCheckpoint> {
        self.commit_priority_checked(handoff, journals, manifest, Self::verify_payload)
    }

    pub(crate) fn commit_resident_priority_handoff(
        &mut self,
        current: &mut crate::VerifiedCheckpoint,
        handoff: &crate::StagedPriorityHandoff,
        journals: &crate::StagedPriorityJournals,
        manifest: &[u8],
    ) -> io::Result<()> {
        if current.state_hash() != journals.prior_state_hash {
            return Err(invalid(
                "The resident state changed after staging the command",
            ));
        }
        let Some(next) = current.prepare_resident_update(
            &handoff.checkpoint,
            &self.game_id,
            &handoff.opportunity_suffix,
        )?
        else {
            *current = self.commit_priority_handoff(handoff, journals, manifest)?;
            return Ok(());
        };
        let expected = next.expected_journal_digest();
        // Check the persisted bytes against the verified prefix and exact new
        // rows before publishing. Reopening still performs full state verification.
        self.commit_priority_checked(handoff, journals, manifest, |record, _, _| {
            record.verify_opportunity_digest(expected)
        })?;
        current.apply_resident_update(next);
        Ok(())
    }

    fn verify_opportunity_digest(&self, expected: Digest) -> io::Result<()> {
        let path = self.directory.join("opportunities.jsonl");
        if regular_file(&path)?.is_none() {
            return Err(invalid("The saved opportunity journal is missing"));
        }
        let mut reader = BufReader::with_capacity(64 * 1024, File::open(path)?);
        let mut digest = Context::new(&SHA256);
        loop {
            let bytes = reader.fill_buf()?;
            if bytes.is_empty() {
                break;
            }
            digest.update(bytes);
            let consumed = bytes.len();
            reader.consume(consumed);
        }
        if digest.finish().as_ref() != expected.as_ref() {
            return Err(invalid(
                "The opportunity journal differs from its verified prefix and suffix",
            ));
        }
        Ok(())
    }

    fn commit_priority_checked<T>(
        &mut self,
        handoff: &crate::StagedPriorityHandoff,
        journals: &crate::StagedPriorityJournals,
        manifest: &[u8],
        verify: impl FnOnce(&Self, &[u8], &str) -> io::Result<T>,
    ) -> io::Result<T> {
        if journals.next_state_hash != handoff.checkpoint.state_hash
            || journals.command_suffix.is_empty()
            || journals.decision_suffix.is_empty()
            || handoff.opportunity_suffix.is_empty()
        {
            return Err(invalid(
                "The staged priority journals do not match the checkpoint",
            ));
        }
        self.recover_interrupted_save()?;
        let suffixes = [
            journals.command_suffix.as_slice(),
            handoff.event_suffix.as_slice(),
            journals.decision_suffix.as_slice(),
            handoff.opportunity_suffix.as_slice(),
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
                previous_state_hash: &journals.prior_state_hash,
                manifest,
                checkpoint: &handoff.checkpoint.bytes,
                journals: updates,
            },
            verify,
        )
    }

    /// Replace lifecycle metadata under the game writer lease. The replayable
    /// record is byte-for-byte the same on either side of this commit point.
    pub(crate) fn commit_lifecycle_manifest(
        &mut self, before: &serde_json::Value, next: &serde_json::Value,
    ) -> io::Result<()> {
        self.recover_interrupted_save()?;
        if self.read_manifest()? != *before || before["final_state_hash"] != next["final_state_hash"] {
            return Err(invalid("The game changed before committing its lifecycle"));
        }
        let bytes = serde_json::to_vec(next).map_err(io::Error::other)?;
        self.check_manifest(&bytes, "Game Record manifest belongs to a different game")?;
        let staged = Builder::new().prefix(".record-lifecycle-").tempdir_in(&self.directory)?;
        replace(staged.path(), &self.directory, "manifest.json", &bytes)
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
                retain(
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
        write_new(
            &before.join(JOURNAL_PREFIX_SIZES),
            &serde_json::to_vec(&sizes).map_err(io::Error::other)?,
        )?;
        let pending = self.directory.join(RECOVERY_DIRECTORY);
        fs::rename(&before, &pending)?;
        let saved = (|| {
            self.write_update(scratch.path(), update)?;
            let verified = verify(self, checkpoint, state_hash)?;
            fs::rename(&pending, &before)?;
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
        replace(
            scratch,
            &self.directory,
            "checkpoint.json",
            update.checkpoint,
        )?;
        for (name, journal) in RECORD_JOURNALS.into_iter().zip(update.journals) {
            match journal {
                JournalUpdate::Unchanged => {}
                JournalUpdate::Replace(bytes) => replace(scratch, &self.directory, name, bytes)?,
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
        replace(scratch, &self.directory, "manifest.json", update.manifest)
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

fn regular_file(path: &Path) -> io::Result<Option<Metadata>> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if metadata.is_file() && !is_alias(&metadata) => Ok(Some(metadata)),
        Ok(_) => Err(invalid("A Game Record component is not a regular file")),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

#[cfg(windows)]
fn is_alias(metadata: &Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
    metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
}

#[cfg(not(windows))]
fn is_alias(metadata: &Metadata) -> bool {
    metadata.file_type().is_symlink()
}

fn retain(source: &Path, destination: &Path, copy: bool) -> io::Result<()> {
    if !copy && fs::hard_link(source, destination).is_ok() {
        return Ok(());
    }
    let mut target = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(destination)?;
    io::copy(&mut File::open(source)?, &mut target)?;
    target.sync_all()
}

fn write_new(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut file = OpenOptions::new().create_new(true).write(true).open(path)?;
    file.write_all(bytes)?;
    file.sync_all()
}

fn replace(scratch: &Path, directory: &Path, name: &str, bytes: &[u8]) -> io::Result<()> {
    let staged = scratch.join(name);
    let current = directory.join(name);
    regular_file(&current)?;
    write_new(&staged, bytes)?;
    fs::rename(staged, current)
}
