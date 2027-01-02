//! Command intake, admission, journaling, and HTTP contract (`null-priority-game-api`).
//!
//! - **Owns**: Standalone game command envelope, idempotent receipt journal, checkpoint I/O,
//!   browser auth/view projection, priority/turn/step orchestration, and `native_record` bridge.
//! - **Consumers**: `null-priority-python-host`, `null-priority-pyo3-poc`, standalone game
//!   server binaries/examples, and paired verification scripts.
//! - **Permitted dependencies**: `np-rules-native`, `base64`, `chrono`, `percent-encoding`,
//!   `ring`, `rusqlite` (bundled), `serde`, `serde_json`, `subtle`, `tempfile`, `tiny_http`.
//! - **Public entry points**: `GAME_COMMAND_PATH`, `CommandGate`, `CommandEnvelope`,
//!   `NativePriorityGame`, `ResidentBrowserView`, `serve_command_request`,
//!   `serve_browser_command_request`, and `native_record` (`native-game` feature).
//! - **Invariants**: Fail-closed membership/auth checks, idempotent receipt fingerprinting,
//!   exact durable journal replay, and no hidden-information leakage in browser views.
//! - **Exact focused tests**: `cargo test -p null-priority-game-api --features native-game`
//!   (and targeted `--test <app_http_e2e|native_record|record_save|step_mana|turn_schedule>`).
//! - **Compatibility contracts**: Rust 2024 edition targeting MSRV 1.101; HTTP command envelope
//!   schema `schemas/command-envelope.schema.json`; `native-game` enables `np-rules-native/native-game`.

mod activation_sources;
mod browser_auth;
mod browser_view;
pub(crate) use null_priority_record_codec::{
    checkpoint_io, decision, record_event, record_layout, record_state,
};
mod combat_end;
mod combat_end_contract;
mod command_gate;
mod command_journal;
mod envelope;
mod fingerprint;
mod http;
#[cfg(feature = "native-game")]
pub mod native_record;
#[cfg(feature = "native-game")]
mod native_record_state;
mod prepared_pass;
mod prepared_rules;
mod priority_authority;
mod priority_execution;
mod priority_handoff;
mod priority_journal;
mod priority_pump;
mod priority_round;
mod priority_submission;
mod priority_submission_contract;
mod record_save;
mod step_entry;
mod step_mana;
mod step_mana_contract;
mod turn_command;
mod turn_schedule;
mod turn_step_contract;

pub use _np_rules_native::command::GAME_COMMAND_PATH;
pub use activation_sources::{ActivationSourceIndex, ActivationSources};
pub use browser_auth::{BrowserCommandAuth, BrowserCommandIdentity, serve_browser_command_request};
pub use browser_view::ResidentBrowserView;
pub use combat_end::{PreparedCombatEnd, prepare_combat_end};
pub use command_gate::{
    CommandAdmission, CommandGate, CommandView, GameLifecycle, ReceiptConflict,
};
pub use command_journal::{JournalReceiptError, JournalReceiptFailure};
pub use decision::{
    DecisionError, PriorityControl, PriorityDecision, PriorityDecisions, PriorityGrant,
    PriorityIssue,
};
pub use envelope::{CommandEnvelope, EnvelopeError};
pub use fingerprint::{FingerprintError, RequestFingerprint};
pub use http::serve_command_request;
pub use prepared_pass::PreparedPassRules;
pub use prepared_rules::{
    FixedManaProduction, PreparedAbility, PreparedCardPrograms, PreparedEffect,
};
pub use priority_authority::{AdministrativeTransition, NativePriorityGame, NativePriorityRules, PriorityCommandContext};
pub use priority_execution::PriorityWindow;
pub use priority_handoff::StagedPriorityHandoff;
pub use priority_journal::{
    DecisionObservation, PriorityHoldSnapshot, PriorityJournalContext, StagedPriorityJournals,
};
pub use priority_pump::{
    PriorityEpochs, PriorityFrame, PriorityWindowPlan, PriorityWindowPlanError, WindowOutcome,
    plan_priority_window,
};
pub use priority_round::{
    PriorityContinuation, PriorityContinuationError, PriorityReadCursor, PriorityWindowRead,
    RecordedPriorityWindow,
};
pub use priority_submission::{PreparedPriorityPass, PrioritySubmissionError};
pub use record_event::{GameEvent, TraceLevel};
pub use record_layout::{CHECKPOINT_SHA256, PERSISTENCE_SHA256, RECORD_JOURNALS};
pub use record_save::{GameRecordDirectory, JournalUpdate, RecordUpdate};
pub use record_state::{CheckpointDraft, EncodedCheckpoint, VerifiedCheckpoint};
use serde::Serialize;
pub use step_entry::{
    EnteredStep, StepEntryPreparation, StepIdentity, StepSkipChoice, StepSkipSource,
    prepare_step_entry, step_entry_target,
};
pub use step_mana::{PreparedStepBoundary, StepManaBoundary, StepManaChange, prepare_step_mana};
pub use turn_command::{NativeStepRules, StepRuleContext};
pub use turn_schedule::{ScheduledStepEntry, TurnAdvancePlan, TurnAdvanceState};

#[derive(Clone, Debug, PartialEq, Eq, Serialize, serde::Deserialize)]
pub struct CommandReceipt {
    pub ok: bool,
    pub code: String,
    pub summary: String,
    pub game_id: String,
    pub command_id: String,
    pub decision_id: Option<String>,
    pub state_revision: u64,
    pub state_changed: bool,
    #[serde(default)]
    pub event_ids: Vec<u64>,
    #[serde(default)]
    pub replayed: bool,
}

#[derive(Serialize)]
pub struct CommandResponse {
    pub receipt: CommandReceipt,
}

#[derive(Debug)]
pub struct HttpFailure {
    pub status: u16,
    pub detail: String,
}

/// The Rust game server supplies this owner with its authenticated request
/// identity. Authorization and the durable transaction remain with that owner.
pub trait GameCommandAuthority {
    type AuthenticatedRequest;
    type Admission;

    fn admit(
        &mut self,
        game_id: &str,
        request: &Self::AuthenticatedRequest,
    ) -> Result<Self::Admission, HttpFailure>;

    /// Revalidate admission in the serialized game transaction before mutation.
    /// Return the receipt only after the state and logs have committed.
    fn submit_durable(
        &mut self,
        admission: Self::Admission,
        envelope: CommandEnvelope,
    ) -> Result<CommandReceipt, HttpFailure>;
}

/// Command handler for the generated POST route. The transport owns request
/// authentication and supplies its result independently of the wire body.
pub fn submit_command<A: GameCommandAuthority>(
    owner: &mut A,
    game_id: &str,
    request: &A::AuthenticatedRequest,
    body: &[u8],
) -> Result<CommandResponse, HttpFailure> {
    submit_with_body(owner, game_id, request, || {
        CommandEnvelope::decode(body).map_err(invalid_envelope)
    })
}

fn submit_with_body<A: GameCommandAuthority>(
    owner: &mut A,
    game_id: &str,
    request: &A::AuthenticatedRequest,
    decode: impl FnOnce() -> Result<CommandEnvelope, HttpFailure>,
) -> Result<CommandResponse, HttpFailure> {
    let admission = owner.admit(game_id, request)?;
    let receipt = owner.submit_durable(admission, decode()?)?;
    Ok(CommandResponse { receipt })
}

fn invalid_envelope(error: EnvelopeError) -> HttpFailure {
    HttpFailure {
        status: 422,
        detail: error.to_string(),
    }
}
