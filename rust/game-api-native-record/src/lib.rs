//! Standalone Game Record v3 envelope, fingerprinting, save directory,
//! priority window planner, prepared rules catalog, and (`native-game`)
//! `native_record` bridge (`null-priority-native-record`).
//!
//! - **Owns**: Command envelope decoding, idempotency request fingerprinting,
//!   Game Record v3 directory transactions (`GameRecordDirectory`), priority
//!   window planning (`plan_priority_window`), pinned CardProgram indexing
//!   (`PreparedCardPrograms`), priority submission wire constants, and
//!   (`native-game`) `native_record` admission/projection/forking.
//! - **Consumers**: `null-priority-game-api`.
//! - **Permitted dependencies**: `np-rules-native`,
//!   `null-priority-record-codec`, `null-priority-record-cohort1`,
//!   `null-priority-record-combat`, `null-priority-record-flow`, `base64`,
//!   `ring`, `serde`, `serde_json`, `tempfile`.
//! - **Invariants**: No `pyo3` or `null-priority-game-api` dependency; exact
//!   preservation of v3 wire hashes, error kinds, messages, and serde contracts.
//! - **Exact focused tests**:
//!   `cargo +1.101.0 test -p null-priority-native-record --features test-support`
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101;
//!   `native-game` enables `np-rules-native/native-game` and all record crates'
//!   `native-game` features; `test-support` enables `native-game` and
//!   `null-priority-record-codec/test-support`.

pub(crate) use null_priority_record_codec::{checkpoint_io, record_layout, record_state};
pub(crate) use null_priority_record_codec::{
    DecisionError, EncodedCheckpoint, PriorityControl, PriorityDecisions, PriorityIssue,
    VerifiedCheckpoint,
};
#[cfg(feature = "native-game")]
pub(crate) use null_priority_record_codec::{CheckpointDraft, PriorityDecision};

pub mod envelope;
pub mod fingerprint;
#[cfg(feature = "native-game")]
pub mod native_record;
#[cfg(feature = "native-game")]
mod native_record_state;
pub mod prepared_rules;
pub mod priority_pump;
pub mod priority_submission_contract;
pub mod record_save;

pub use envelope::{CommandEnvelope, EnvelopeError};
pub use fingerprint::{FingerprintError, RequestFingerprint, write_value};
pub use prepared_rules::{
    FixedManaProduction, PreparedAbility, PreparedCardPrograms, PreparedEffect,
};
pub use priority_pump::{
    PriorityEpochs, PriorityFrame, PriorityStackItem, PriorityWindowPlan, PriorityWindowPlanError,
    WindowOutcome, plan_priority_window,
};
pub use record_save::{
    GameRecordDirectory, JournalUpdate, PriorityHandoffCommit, PriorityJournalsCommit,
    RecordUpdate,
};
