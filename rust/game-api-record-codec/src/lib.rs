//! Standalone Game Record v3 wire codec, checkpoint verification, priority decision
//! capabilities, marker dialect table, and strict admission parsing primitives
//! (`null-priority-record-codec`).
//!
//! - **Owns**: Game Record v3 layout constants, `GameEvent` visibility/trace projection,
//!   canonical JSON and SHA-256 checkpoint I/O helpers, `VerifiedCheckpoint` /
//!   `CheckpointDraft` / `EncodedCheckpoint` with opportunity journal hashing,
//!   `PriorityDecisions` capability issuance and domain validators, and (`native-game`)
//!   `native_record::dialect::LegacyDialect` plus strict `native_record::admission`
//!   primitives.
//! - **Consumers**: `null-priority-game-api` and future split record-admission crates.
//! - **Permitted dependencies**: `np-rules-native`, `base64`, `ring`, `serde`,
//!   `serde_json`, `subtle`, `tempfile`.
//! - **Public entry points**: `malformed`, `unsupported`, `checkpoint_io`, `decision`,
//!   `record_event`, `record_layout`, `record_state`, and (`native-game`)
//!   `native_record::{admission, dialect}`.
//! - **Invariants**: Fail-closed marker/hash/JSON validation, no `pyo3` or
//!   `null-priority-game-api` dependency, exact preservation of v3 wire hashes and
//!   error kinds (`InvalidData` vs `Unsupported`).
//! - **Exact focused tests**:
//!   `cargo +1.101.0 test -p null-priority-record-codec --features test-support`
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101;
//!   `native-game` enables `np-rules-native/native-game`; `test-support` enables
//!   `native-game` and exposes `test_verified_from_json` / `test_reopen_encoded`.

pub mod checkpoint_io;
pub mod decision;
#[cfg(feature = "native-game")]
pub mod native_record;
pub mod record_event;
pub mod record_layout;
pub mod record_state;

pub use decision::{
    CheckpointCapability, DecisionError, PriorityControl, PriorityDecision, PriorityDecisions,
    PriorityGrant, PriorityIssue, PriorityJournalDecision, is_concede_action,
};
pub use record_event::{GameEvent, TraceLevel};
pub use record_layout::{
    CHECKPOINT_SHA256, GAME_ID_LENGTH, IN_PLACE_RECORD_FILES, JOURNAL_PREFIX_SIZES,
    PERSISTENCE_SHA256, RECORD_JOURNALS, RECORD_SCHEMA_VERSION, RECOVERY_DIRECTORY,
    REPLACED_RECORD_FILES,
};
pub use record_state::{
    CheckpointDraft, EncodedCheckpoint, ResidentCheckpointUpdate, VerifiedCheckpoint,
    decode_verified,
};

use std::io;

pub fn malformed(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        format!("invalid legacy checkpoint field {path}"),
    )
}

pub fn unsupported(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        format!("legacy gameplay field {path} has no compatible native boundary"),
    )
}
