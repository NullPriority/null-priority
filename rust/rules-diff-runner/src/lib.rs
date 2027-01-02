#![cfg(feature = "native-game")]

//! Parallel, data-driven E2E and differential scenario runner.
//!
//! Validates compact serde JSON/JSONL scenario vectors directly against the
//! authoritative [`Game`] API using zero extra dependencies:
//! 1. Setup (`deck`, `fixture`, `registered`, `ordered`, schema/profile checks)
//! 2. Command tape with expected state/event/choice deltas
//! 3. Adjacent rejected/stale/forged attempts leaving authoritative state unchanged
//! 4. Hidden-info privacy sentinels across all seat and spectator projections
//! 5. Cold save/reopen and uncommitted transaction rollback hash equivalence
//! 6. Deterministic RNG and replay equivalence

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::{self, Display, Formatter};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;

use ring::digest::{Context as DigestContext, SHA256};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::Game;
use _np_rules_native::game::artifacts::{CardId, Catalog};
use _np_rules_native::game::events::{Event, EventKind};
use _np_rules_native::game::rules_profile::RulesEdition;
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::{
    Card, DeckSetup, Fixture, GameResult, OrderedMatchSetup, RegisteredMatchSetup, SeatId,
    Snapshot, State, Zone,
};
use _np_rules_native::game::view::{self, CardView, Observation};
use _np_rules_native::game::wire::{
    Action, Command, DecisionId, DecisionKind, Error, ErrorCode, OfferId, Selection, Transition,
    Viewer,
};
use np_game_catalog::canonical_hash::{digest_to_hex, write_canonical_json};
pub use np_game_catalog::canonical_value_sha256;
use np_rules_events_core as events;
use np_rules_state::{StateExt as _, StateLibraryDisclosureExt as _, StateLibraryExt as _, StateTransactionExt as _, StatePureExt as _, StateLibraryPureExt as _, StateLibraryDisclosurePureExt as _ };

/// Top-level JSON/JSONL scenario vector.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScenarioVector {
    pub id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    /// Optional catalog schema version assertion (`catalog.schema_version()`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub schema_version: Option<u16>,
    /// Optional rules edition assertion (`state.rules_profile().edition()`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rules_edition: Option<RulesEdition>,
    pub setup: ScenarioSetup,
    #[serde(default)]
    pub commands: Vec<CommandStep>,
    /// Rejected/stale/forged attempts checked after the command tape completes.
    #[serde(default)]
    pub rejected_attempts: Vec<RejectedAttempt>,
    /// Explicit hidden-info sentinels checked at each observation checkpoint.
    #[serde(default)]
    pub privacy_sentinels: Vec<PrivacySentinel>,
    /// Enforce structural privacy audit after every command and at completion.
    #[serde(default = "default_true")]
    pub verify_privacy: bool,
    /// Enforce cold save/reopen and uncommitted transaction rollback equivalence.
    #[serde(default = "default_true")]
    pub verify_roundtrip: bool,
    /// Enforce deterministic fresh-setup replay equivalence on accepted commands.
    #[serde(default = "default_true")]
    pub verify_replay: bool,
    /// Optional expected canonical snapshot SHA-256 hex digest at completion.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expected_final_hash: Option<String>,
    /// Optional expected canonical events-stream SHA-256 hex digest at completion.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expected_events_hash: Option<String>,
    /// Optional expected terminal game result at completion.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expected_result: Option<GameResult>,
    /// If true, assert the game has no terminal result at completion.
    #[serde(default)]
    pub expect_non_terminal: bool,
}

fn default_true() -> bool {
    true
}

/// Supported authoritative match setups.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum ScenarioSetup {
    Deck(DeckSetup),
    Fixture(Fixture),
    Registered(RegisteredMatchSetup),
    Ordered(OrderedMatchSetup),
}

impl ScenarioSetup {
    pub fn game_id(&self) -> &str {
        match self {
            Self::Deck(setup) => &setup.game_id,
            Self::Fixture(setup) => &setup.game_id,
            Self::Registered(setup) => &setup.game_id,
            Self::Ordered(setup) => &setup.game_id,
        }
    }

    pub fn seed(&self) -> u64 {
        match self {
            Self::Deck(setup) => setup.seed,
            Self::Fixture(setup) => setup.seed,
            Self::Registered(setup) => setup.seed,
            Self::Ordered(setup) => setup.seed,
        }
    }

    pub fn create_game(&self, catalog: Arc<Catalog>) -> Result<Game, Error> {
        match self {
            Self::Deck(setup) => Game::create(catalog, setup.clone()),
            Self::Fixture(setup) => Game::from_checked_fixture(catalog, setup.clone()),
            Self::Registered(setup) => Game::create_registered(catalog, setup.clone()),
            Self::Ordered(setup) => Game::create_ordered(catalog, setup.clone()),
        }
    }
}

/// One legal command step plus optional expectations and adjacent rejected probes.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommandStep {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    pub command: CommandSpec,
    #[serde(default)]
    pub expect: StepExpectation,
    /// Adjacent rejected/stale/forged attempts run immediately after this step.
    #[serde(default)]
    pub rejected_after: Vec<RejectedAttempt>,
    /// Optional mid-tape cold save/reopen + rollback equivalence check.
    #[serde(default)]
    pub check_roundtrip: bool,
}

/// Either an exact wire [`Command`] or a live offer selector.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum CommandSpec {
    Exact {
        command: Command,
    },
    SelectOffer {
        pilot: SeatId,
        action: Action,
        #[serde(default)]
        selection: Selection,
    },
}

/// Optional state, event, choice, and hash delta assertions for a command step.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct StepExpectation {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub revision_delta: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub min_events: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub max_events: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub exact_events: Option<usize>,
    /// Required serde tag names (`EventKind`) present in this transition's events.
    pub event_kinds_contain: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub turn_number: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub step: Option<Step>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub active_player: Option<SeatId>,
    pub life: BTreeMap<u16, i32>,
    pub life_delta: BTreeMap<u16, i32>,
    pub hand_count: BTreeMap<u16, usize>,
    pub library_count: BTreeMap<u16, usize>,
    pub battlefield_count: BTreeMap<u16, usize>,
    pub graveyard_count: BTreeMap<u16, usize>,
    pub exile_count: BTreeMap<u16, usize>,
    pub command_count: BTreeMap<u16, usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub next_decision_owner: Option<SeatId>,
    pub expect_no_decision: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub next_decision_kind: Option<DecisionKind>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<GameResult>,
    pub expect_no_result: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state_sha256: Option<String>,
}

/// An illegal, stale, or forged command that must fail without mutating state.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RejectedAttempt {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    pub command: CommandAttempt,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expected_code: Option<ErrorCode>,
    #[serde(default)]
    pub expected_codes: Vec<ErrorCode>,
}

/// Construction of a rejected/stale/forged attempt.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum CommandAttempt {
    Exact {
        command: Command,
    },
    /// Mutates the most recent accepted command (or live decision if none accepted).
    MutateLast {
        mutation: CommandMutation,
    },
    /// Mutates a freshly issued command for the current live decision owner.
    MutateCurrent {
        mutation: CommandMutation,
    },
}

/// Structural forgery/staleness mutations applied to a base [`Command`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum CommandMutation {
    StaleRevision { delta: u64 },
    StaleDecision { delta: u64 },
    ForeignPilot { pilot: SeatId },
    UnknownOffer { offer_id: OfferId },
    ReplaceSelection { selection: Selection },
    ClearSelection,
}

/// Explicit hidden-information sentinel that forbidden viewers must never observe.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrivacySentinel {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub card_definition: Option<CardId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub secret_token: Option<String>,
    /// If empty, checks spectator plus every seat except `owner` (when specified).
    #[serde(default)]
    pub forbidden_viewers: Vec<Viewer>,
    #[serde(default = "default_true")]
    pub require_hidden_in_observation: bool,
}

/// Categorized invariant violation reported for a scenario.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InvariantFailure {
    pub check: String,
    pub detail: String,
}

/// Result of running a single scenario vector.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScenarioReport {
    pub id: String,
    pub ok: bool,
    pub commands_accepted: usize,
    pub commands_total: usize,
    pub rejected_checked: usize,
    pub privacy_checks: usize,
    pub roundtrip_checks: usize,
    pub replay_verified: bool,
    pub final_revision: u64,
    pub total_events: usize,
    pub final_state_sha256: String,
    pub events_sha256: String,
    pub failures: Vec<InvariantFailure>,
}

/// Aggregate result for a parallel scenario suite.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SuiteReport {
    pub ok: bool,
    pub total: usize,
    pub passed: usize,
    pub failed: usize,
    pub workers: usize,
    pub scenarios: Vec<ScenarioReport>,
}

/// Errors encountered while loading or streaming scenario vectors.
#[derive(Debug)]
pub enum RunnerError {
    Io(std::io::Error),
    Parse { line: usize, detail: String },
}

impl Display for RunnerError {
    fn fmt(&self, formatter: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(error) => write!(formatter, "scenario I/O error: {error}"),
            Self::Parse { line, detail } => {
                write!(formatter, "scenario parse error at line {line}: {detail}")
            }
        }
    }
}

impl std::error::Error for RunnerError {}

impl From<std::io::Error> for RunnerError {
    fn from(error: std::io::Error) -> Self {
        Self::Io(error)
    }
}

/// Returns the default worker count based on available CPU parallelism.
pub fn default_worker_count() -> usize {
    thread::available_parallelism()
        .map(usize::from)
        .unwrap_or(1)
}

/// Parses a single JSON [`ScenarioVector`].
pub fn parse_scenario_json(input: &str) -> Result<ScenarioVector, RunnerError> {
    serde_json::from_str(input).map_err(|error| RunnerError::Parse {
        line: 1,
        detail: error.to_string(),
    })
}

/// Streams newline-delimited JSON scenario vectors, ignoring blank and `#` comment lines.
pub fn parse_jsonl_reader<R: BufRead>(reader: R) -> Result<Vec<ScenarioVector>, RunnerError> {
    let mut vectors = Vec::new();
    for (index, line_result) in reader.lines().enumerate() {
        let line_no = index + 1;
        let line = line_result?;
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let vector: ScenarioVector =
            serde_json::from_str(trimmed).map_err(|error| RunnerError::Parse {
                line: line_no,
                detail: error.to_string(),
            })?;
        vectors.push(vector);
    }
    Ok(vectors)
}

/// Runs a slice of scenario vectors in parallel via `std::thread::scope`, preserving input order.
pub fn run_scenarios_parallel(
    catalog: &Arc<Catalog>,
    scenarios: &[ScenarioVector],
    workers: Option<usize>,
) -> SuiteReport {
    let total = scenarios.len();
    let worker_count = workers
        .unwrap_or_else(default_worker_count)
        .max(1)
        .min(total.max(1));

    let mut ordered: Vec<(usize, ScenarioReport)> = if worker_count <= 1 || total <= 1 {
        scenarios
            .iter()
            .enumerate()
            .map(|(idx, vector)| (idx, run_scenario(catalog, vector)))
            .collect()
    } else {
        let next = AtomicUsize::new(0);
        let chunks = thread::scope(|scope| {
            let mut handles = Vec::with_capacity(worker_count);
            for _ in 0..worker_count {
                let next_ref = &next;
                handles.push(scope.spawn(move || {
                    let mut local = Vec::new();
                    loop {
                        let idx = next_ref.fetch_add(1, Ordering::Relaxed);
                        if idx >= total {
                            break;
                        }
                        local.push((idx, run_scenario(catalog, &scenarios[idx])));
                    }
                    local
                }));
            }
            handles
                .into_iter()
                .map(|handle| handle.join().expect("scenario worker panicked"))
                .collect::<Vec<_>>()
        });
        let mut flat = Vec::with_capacity(total);
        for chunk in chunks {
            flat.extend(chunk);
        }
        flat
    };

    ordered.sort_by_key(|(idx, _)| *idx);
    let reports: Vec<ScenarioReport> = ordered.into_iter().map(|(_, report)| report).collect();
    let passed = reports.iter().filter(|report| report.ok).count();
    let failed = total.saturating_sub(passed);
    SuiteReport {
        ok: failed == 0,
        total,
        passed,
        failed,
        workers: worker_count,
        scenarios: reports,
    }
}

/// Parses a JSONL stream and runs all scenario vectors in parallel.
pub fn stream_jsonl_parallel<R: BufRead>(
    catalog: &Arc<Catalog>,
    reader: R,
    workers: Option<usize>,
) -> Result<SuiteReport, RunnerError> {
    let scenarios = parse_jsonl_reader(reader)?;
    Ok(run_scenarios_parallel(catalog, &scenarios, workers))
}

/// Opens a JSONL file and executes all scenario vectors in parallel.
pub fn run_jsonl_path(
    catalog: &Arc<Catalog>,
    path: &Path,
    workers: Option<usize>,
) -> Result<SuiteReport, RunnerError> {
    let file = File::open(path)?;
    stream_jsonl_parallel(catalog, BufReader::new(file), workers)
}

/// Executes a single scenario vector and verifies all configured invariants.
pub fn run_scenario(catalog: &Arc<Catalog>, vector: &ScenarioVector) -> ScenarioReport {
    let mut failures = Vec::new();
    let mut commands_accepted = 0usize;
    let mut rejected_checked = 0usize;
    let mut privacy_checks = 0usize;
    let mut roundtrip_checks = 0usize;
    let mut replay_verified = false;
    let mut total_events = 0usize;
    let mut events_hasher = DigestContext::new(&SHA256);
    let mut accepted_commands = Vec::with_capacity(vector.commands.len());
    let mut last_command: Option<Command> = None;

    if let Some(expected_schema) = vector.schema_version
        && catalog.schema_version() != expected_schema
    {
        failures.push(InvariantFailure {
            check: "setup.schema_version".into(),
            detail: format!(
                "expected catalog schema {expected_schema}, got {}",
                catalog.schema_version()
            ),
        });
    }

    let mut game = match vector.setup.create_game(Arc::clone(catalog)) {
        Ok(game) => game,
        Err(error) => {
            failures.push(InvariantFailure {
                check: "setup.create_game".into(),
                detail: error.to_string(),
            });
            return ScenarioReport {
                id: vector.id.clone(),
                ok: false,
                commands_accepted: 0,
                commands_total: vector.commands.len(),
                rejected_checked: 0,
                privacy_checks: 0,
                roundtrip_checks: 0,
                replay_verified: false,
                final_revision: 0,
                total_events: 0,
                final_state_sha256: String::new(),
                events_sha256: String::new(),
                failures,
            };
        }
    };

    if let Some(expected_edition) = vector.rules_edition {
        let actual_edition = game.trusted_state().rules_profile().edition();
        if actual_edition != expected_edition {
            failures.push(InvariantFailure {
                check: "setup.rules_edition".into(),
                detail: format!(
                    "expected rules edition {expected_edition:?}, got {actual_edition:?}"
                ),
            });
        }
    }

    if vector.verify_privacy {
        privacy_checks += 1;
        failures.extend(check_privacy_invariants(&game, &vector.privacy_sentinels));
    }

    for (index, step) in vector.commands.iter().enumerate() {
        let step_tag = step
            .label
            .as_deref()
            .map_or_else(|| format!("step[{index}]"), str::to_owned);
        let command = match resolve_command(&game, &step.command) {
            Ok(command) => command,
            Err(detail) => {
                failures.push(InvariantFailure {
                    check: format!("{step_tag}.resolve"),
                    detail,
                });
                break;
            }
        };

        let before = capture_state_metrics(game.trusted_state());
        let transition = match game.submit(&command) {
            Ok(transition) => transition,
            Err(error) => {
                failures.push(InvariantFailure {
                    check: format!("{step_tag}.submit"),
                    detail: format!("legal command rejected: {error}"),
                });
                break;
            }
        };

        commands_accepted += 1;
        total_events += transition.events.len();
        update_events_hasher(&mut events_hasher, &transition.events);
        accepted_commands.push(command.clone());
        last_command = Some(command);

        failures.extend(check_step_expectation(
            &step_tag,
            &game,
            &before,
            &transition,
            &step.expect,
        ));

        for (rej_idx, attempt) in step.rejected_after.iter().enumerate() {
            rejected_checked += 1;
            let rej_tag = attempt
                .label
                .as_deref()
                .map_or_else(|| format!("{step_tag}.rejected[{rej_idx}]"), str::to_owned);
            failures.extend(check_rejected_attempt(
                &rej_tag,
                &mut game,
                attempt,
                last_command.as_ref(),
            ));
        }

        if vector.verify_privacy {
            privacy_checks += 1;
            failures.extend(check_privacy_invariants(&game, &vector.privacy_sentinels));
        }

        if step.check_roundtrip {
            roundtrip_checks += 1;
            failures.extend(check_save_reopen_and_rollback(&game, catalog));
        }
    }

    for (rej_idx, attempt) in vector.rejected_attempts.iter().enumerate() {
        rejected_checked += 1;
        let rej_tag = attempt
            .label
            .as_deref()
            .map_or_else(|| format!("rejected[{rej_idx}]"), str::to_owned);
        failures.extend(check_rejected_attempt(
            &rej_tag,
            &mut game,
            attempt,
            last_command.as_ref(),
        ));
    }

    if vector.verify_privacy && vector.commands.is_empty() && !vector.rejected_attempts.is_empty() {
        privacy_checks += 1;
        failures.extend(check_privacy_invariants(&game, &vector.privacy_sentinels));
    }

    let final_revision = game.trusted_state().revision();
    let final_result = game.trusted_state().result();
    let final_state_sha256 = canonical_snapshot_sha256(&game);
    let events_sha256 = digest_to_hex(events_hasher.finish().as_ref());

    if let Some(expected_hash) = &vector.expected_final_hash
        && &final_state_sha256 != expected_hash
    {
        failures.push(InvariantFailure {
            check: "final.state_sha256".into(),
            detail: format!("expected {expected_hash}, got {final_state_sha256}"),
        });
    }
    if let Some(expected_events_hash) = &vector.expected_events_hash
        && &events_sha256 != expected_events_hash
    {
        failures.push(InvariantFailure {
            check: "final.events_sha256".into(),
            detail: format!("expected {expected_events_hash}, got {events_sha256}"),
        });
    }
    if let Some(expected_result) = vector.expected_result
        && final_result != Some(expected_result)
    {
        failures.push(InvariantFailure {
            check: "final.result".into(),
            detail: format!("expected {expected_result:?}, got {final_result:?}"),
        });
    }
    if vector.expect_non_terminal && final_result.is_some() {
        failures.push(InvariantFailure {
            check: "final.non_terminal".into(),
            detail: format!("expected non-terminal game, got {final_result:?}"),
        });
    }

    if vector.verify_roundtrip {
        roundtrip_checks += 1;
        failures.extend(check_save_reopen_and_rollback(&game, catalog));
    }

    if vector.verify_replay && failures.is_empty() {
        let replay_failures = check_replay_equivalence(
            vector,
            catalog,
            &accepted_commands,
            &final_state_sha256,
            &events_sha256,
            final_revision,
            final_result,
        );
        replay_verified = replay_failures.is_empty();
        failures.extend(replay_failures);
    }

    ScenarioReport {
        id: vector.id.clone(),
        ok: failures.is_empty(),
        commands_accepted,
        commands_total: vector.commands.len(),
        rejected_checked,
        privacy_checks,
        roundtrip_checks,
        replay_verified,
        final_revision,
        total_events,
        final_state_sha256,
        events_sha256,
        failures,
    }
}

/// Checks that a rejected/stale/forged command fails with the expected code and
/// leaves the authoritative state hash, revision, and journal tail unchanged.
pub fn check_rejected_attempt(
    tag: &str,
    game: &mut Game,
    attempt: &RejectedAttempt,
    last_command: Option<&Command>,
) -> Vec<InvariantFailure> {
    let mut failures = Vec::new();
    let command = match resolve_attempt(game, &attempt.command, last_command) {
        Ok(command) => command,
        Err(detail) => {
            failures.push(InvariantFailure {
                check: format!("{tag}.resolve"),
                detail,
            });
            return failures;
        }
    };

    let before_hash = canonical_snapshot_sha256(game);
    let before_revision = game.trusted_state().revision();
    let before_tail = events::tail(game.trusted_state());

    match game.submit(&command) {
        Ok(transition) => {
            failures.push(InvariantFailure {
                check: format!("{tag}.must_reject"),
                detail: format!(
                    "expected rejection, but command succeeded at revision {}",
                    transition.revision
                ),
            });
        }
        Err(error) => {
            if let Some(expected) = attempt.expected_code
                && error.code != expected
            {
                failures.push(InvariantFailure {
                    check: format!("{tag}.error_code"),
                    detail: format!("expected {expected:?}, got {:?} ({})", error.code, error.detail),
                });
            }
            if !attempt.expected_codes.is_empty() && !attempt.expected_codes.contains(&error.code) {
                failures.push(InvariantFailure {
                    check: format!("{tag}.error_code"),
                    detail: format!(
                        "expected one of {:?}, got {:?} ({})",
                        attempt.expected_codes, error.code, error.detail
                    ),
                });
            }
        }
    }

    let after_hash = canonical_snapshot_sha256(game);
    let after_revision = game.trusted_state().revision();
    let after_tail = events::tail(game.trusted_state());

    if before_hash != after_hash {
        failures.push(InvariantFailure {
            check: format!("{tag}.state_hash_unchanged"),
            detail: format!("authoritative state mutated: {before_hash} != {after_hash}"),
        });
    }
    if before_revision != after_revision {
        failures.push(InvariantFailure {
            check: format!("{tag}.revision_unchanged"),
            detail: format!("revision mutated: {before_revision} != {after_revision}"),
        });
    }
    if before_tail != after_tail {
        failures.push(InvariantFailure {
            check: format!("{tag}.event_tail_unchanged"),
            detail: format!("event tail mutated: {} != {}", before_tail.0, after_tail.0),
        });
    }

    failures
}

/// Checks hidden-information privacy invariants across spectator and all seat
/// projections, plus any explicit [`PrivacySentinel`] rules.
pub fn check_privacy_invariants(
    game: &Game,
    sentinels: &[PrivacySentinel],
) -> Vec<InvariantFailure> {
    let mut failures = Vec::new();
    let state = game.trusted_state();
    let seat_ids: Vec<SeatId> = state.players().iter().map(|player| player.id).collect();
    let viewers: Vec<Viewer> = std::iter::once(Viewer::Spectator)
        .chain(seat_ids.iter().copied().map(Viewer::Seat))
        .collect();

    let mut observations: Vec<(Viewer, Observation, Value, String)> =
        Vec::with_capacity(viewers.len());
    for viewer in viewers {
        let obs = match game.observe(viewer) {
            Ok(obs) => obs,
            Err(error) => {
                failures.push(InvariantFailure {
                    check: "privacy.observe".into(),
                    detail: format!("observe({viewer:?}) failed: {error}"),
                });
                continue;
            }
        };
        let capture = match view::browser::capture(&obs) {
            Ok(capture) => capture,
            Err(error) => {
                failures.push(InvariantFailure {
                    check: "privacy.browser_capture".into(),
                    detail: format!("browser::capture({viewer:?}) failed: {error}"),
                });
                continue;
            }
        };
        let serialized = serde_json::to_string(&capture).unwrap_or_default();
        observations.push((viewer, obs, capture, serialized));
    }

    for (viewer, obs, capture, _) in &observations {
        let viewer_seat = match *viewer {
            Viewer::Seat(seat) => Some(seat),
            Viewer::Spectator => None,
        };

        // 1. Structural zone & card redaction checks grounded in authoritative State.
        for player_view in &obs.players {
            if viewer_seat != Some(player_view.seat) {
                for card_view in &player_view.hand {
                    if let Some(card) = state.card(card_view.reference.id)
                        && !card_is_visible_to(state, card, viewer_seat)
                        && (card_view.definition.is_some() || card_view.name.is_some())
                    {
                        failures.push(InvariantFailure {
                            check: "privacy.hidden_hand".into(),
                            detail: format!(
                                "{viewer:?} saw identity of hidden hand card {} owned by seat {}",
                                card_view.public_ref, player_view.seat.0
                            ),
                        });
                    }
                }
            }

            for card_view in &player_view.known_library_top {
                if let Some(card) = state.card(card_view.reference.id)
                    && !card_is_visible_to(state, card, viewer_seat)
                {
                    failures.push(InvariantFailure {
                        check: "privacy.private_library".into(),
                        detail: format!(
                            "{viewer:?} saw unauthorized library card {} owned by seat {}",
                            card_view.public_ref, player_view.seat.0
                        ),
                    });
                }
            }

            for card_view in player_view
                .hand
                .iter()
                .chain(&player_view.known_library_top)
                .chain(&player_view.battlefield)
                .chain(&player_view.graveyard)
                .chain(&player_view.exile)
                .chain(&player_view.command)
            {
                if card_view.face_down
                    && let Some(card) = state.card(card_view.reference.id)
                    && !card_is_visible_to(state, card, viewer_seat)
                {
                    if card_view.definition.is_some() || card_view.name.is_some() {
                        failures.push(InvariantFailure {
                            check: "privacy.face_down".into(),
                            detail: format!(
                                "{viewer:?} saw identity of face-down card {}",
                                card_view.public_ref
                            ),
                        });
                    }
                    if capture_leaks_card_identity(capture, &card_view.public_ref) {
                        failures.push(InvariantFailure {
                            check: "privacy.face_down_browser".into(),
                            detail: format!(
                                "{viewer:?} browser capture leaked n/cid for face-down card {}",
                                card_view.public_ref
                            ),
                        });
                    }
                }
            }
        }

        // 2. Ensure private library cards never leak their exact ObjectRef or public_ref.
        for card in state.cards() {
            if card.zone == Zone::Library && !card_is_visible_to(state, card, viewer_seat) {
                let leaked_in_obs = obs
                    .visible_card(card.reference())
                    .is_some_and(|view| view.definition.is_some() || view.name.is_some());
                if leaked_in_obs {
                    failures.push(InvariantFailure {
                        check: "privacy.private_library_ref".into(),
                        detail: format!(
                            "{viewer:?} observation exposed private library card {}",
                            card.public_ref
                        ),
                    });
                }
                if capture_leaks_card_identity(capture, &card.public_ref) {
                    failures.push(InvariantFailure {
                        check: "privacy.private_library_browser".into(),
                        detail: format!(
                            "{viewer:?} browser capture leaked n/cid for private library card {}",
                            card.public_ref
                        ),
                    });
                }
            }
        }
    }

    // 3. Spectator event page must never emit private events.
    match game.event_page(Viewer::Spectator, 0, 200, false, None) {
        Ok(page) => match serde_json::to_value(&page) {
            Ok(value) => {
                if let Some(items) = value.get("events").and_then(Value::as_array) {
                    for item in items {
                        if item.get("private").and_then(Value::as_bool) == Some(true) {
                            failures.push(InvariantFailure {
                                check: "privacy.spectator_events".into(),
                                detail: "spectator event_page leaked a private event".into(),
                            });
                        }
                    }
                }
            }
            Err(error) => failures.push(InvariantFailure {
                check: "privacy.spectator_events".into(),
                detail: format!("failed to serialize spectator event_page: {error}"),
            }),
        },
        Err(error) => failures.push(InvariantFailure {
            check: "privacy.spectator_events".into(),
            detail: format!("spectator event_page failed: {error}"),
        }),
    }

    // 4. Explicit scenario privacy sentinels.
    for (idx, sentinel) in sentinels.iter().enumerate() {
        let tag = sentinel
            .label
            .as_deref()
            .map_or_else(|| format!("privacy.sentinel[{idx}]"), str::to_owned);
        let forbidden: Vec<Viewer> = if sentinel.forbidden_viewers.is_empty() {
            std::iter::once(Viewer::Spectator)
                .chain(
                    seat_ids
                        .iter()
                        .copied()
                        .filter(|seat| sentinel.owner != Some(*seat))
                        .map(Viewer::Seat),
                )
                .collect()
        } else {
            sentinel.forbidden_viewers.clone()
        };

        for (viewer, obs, _, serialized) in &observations {
            if !forbidden.contains(viewer) {
                continue;
            }
            if let Some(token) = &sentinel.secret_token
                && !token.is_empty()
                && serialized.contains(token.as_str())
            {
                failures.push(InvariantFailure {
                    check: format!("{tag}.secret_token"),
                    detail: format!("{viewer:?} browser capture leaked sentinel token {token:?}"),
                });
            }
            if sentinel.require_hidden_in_observation
                && let Some(def) = &sentinel.card_definition
                && observation_exposes_definition(obs, def)
            {
                failures.push(InvariantFailure {
                    check: format!("{tag}.card_definition"),
                    detail: format!(
                        "{viewer:?} observation exposed forbidden card definition {def}"
                    ),
                });
            }
        }
    }

    failures
}

/// Checks cold save/reopen JSON roundtrip and uncommitted transaction rollback hash equivalence.
pub fn check_save_reopen_and_rollback(
    game: &Game,
    catalog: &Arc<Catalog>,
) -> Vec<InvariantFailure> {
    let mut failures = Vec::new();
    let before_snap = game.snapshot();
    let before_anchor = before_snap.timeline_anchor();
    let before_hash = canonical_value_sha256(&before_snap);
    let bytes = match serde_json::to_vec(&before_snap) {
        Ok(bytes) => bytes,
        Err(error) => {
            failures.push(InvariantFailure {
                check: "roundtrip.serialize".into(),
                detail: error.to_string(),
            });
            return failures;
        }
    };

    let reopened: Snapshot = match serde_json::from_slice(&bytes) {
        Ok(snapshot) => snapshot,
        Err(error) => {
            failures.push(InvariantFailure {
                check: "roundtrip.deserialize".into(),
                detail: error.to_string(),
            });
            return failures;
        }
    };

    let restored = match Game::restore(Arc::clone(catalog), reopened) {
        Ok(restored) => restored,
        Err(error) => {
            failures.push(InvariantFailure {
                check: "roundtrip.restore".into(),
                detail: error.to_string(),
            });
            return failures;
        }
    };

    let after_snap = restored.snapshot();
    let after_anchor = after_snap.timeline_anchor();
    let after_hash = canonical_value_sha256(&after_snap);

    if before_hash != after_hash {
        failures.push(InvariantFailure {
            check: "roundtrip.snapshot_hash".into(),
            detail: format!("snapshot hash changed across save/reopen: {before_hash} != {after_hash}"),
        });
    }
    if before_anchor != after_anchor {
        failures.push(InvariantFailure {
            check: "roundtrip.timeline_anchor".into(),
            detail: format!(
                "timeline anchor changed across save/reopen: {before_anchor:?} != {after_anchor:?}"
            ),
        });
    }

    let viewers: Vec<Viewer> = std::iter::once(Viewer::Spectator)
        .chain(
            game.trusted_state()
                .players()
                .iter()
                .map(|player| Viewer::Seat(player.id)),
        )
        .collect();
    for viewer in viewers {
        let before_view = game.observe(viewer).and_then(|obs| view::browser::capture(&obs));
        let after_view = restored
            .observe(viewer)
            .and_then(|obs| view::browser::capture(&obs));
        match (before_view, after_view) {
            (Ok(b), Ok(a)) if b == a => {}
            (Ok(_), Ok(_)) => failures.push(InvariantFailure {
                check: "roundtrip.projection".into(),
                detail: format!("{viewer:?} browser projection differed after save/reopen"),
            }),
            (b, a) => failures.push(InvariantFailure {
                check: "roundtrip.projection".into(),
                detail: format!(
                    "{viewer:?} projection failed across save/reopen: before={b:?}, after={a:?}"
                ),
            }),
        }
    }

    // Uncommitted StateTransaction rollback check on an isolated clone.
    let mut scratch = game.trusted_state().clone();
    let rollback_before_hash = canonical_value_sha256(&scratch);
    let rollback_before_len = events::journal(&scratch).len();
    let first_seat = scratch.players().first().map(|player| player.id);
    {
        let mut tx = scratch.stage_transaction();
        let staged = tx.state_mut();
        if staged.revision() < u64::MAX
            && let Err(error) = staged.advance_revision()
        {
            failures.push(InvariantFailure {
                check: "rollback.stage_mutation".into(),
                detail: format!("failed to stage revision mutation: {error}"),
            });
        }
        if let Some(seat) = first_seat
            && let Err(error) = events::emit(staged, EventKind::CardDrawn { seat, facts: None })
        {
            failures.push(InvariantFailure {
                check: "rollback.stage_event".into(),
                detail: format!("failed to stage event mutation: {error}"),
            });
        }
        // Drop transaction without committing.
    }
    let rollback_after_hash = canonical_value_sha256(&scratch);
    let rollback_after_len = events::journal(&scratch).len();
    if rollback_before_hash != rollback_after_hash {
        failures.push(InvariantFailure {
            check: "rollback.state_hash".into(),
            detail: format!(
                "state hash changed after transaction rollback: {rollback_before_hash} != {rollback_after_hash}"
            ),
        });
    }
    if rollback_before_len != rollback_after_len {
        failures.push(InvariantFailure {
            check: "rollback.journal_len".into(),
            detail: format!(
                "event journal length changed after transaction rollback: {rollback_before_len} != {rollback_after_len}"
            ),
        });
    }

    failures
}

/// Re-runs the accepted command tape from a fresh setup with the same seed and
/// verifies deterministic snapshot, event stream, revision, and result equivalence.
pub fn check_replay_equivalence(
    vector: &ScenarioVector,
    catalog: &Arc<Catalog>,
    accepted_commands: &[Command],
    baseline_state_sha256: &str,
    baseline_events_sha256: &str,
    baseline_revision: u64,
    baseline_result: Option<GameResult>,
) -> Vec<InvariantFailure> {
    let mut failures = Vec::new();
    let mut replay_game = match vector.setup.create_game(Arc::clone(catalog)) {
        Ok(game) => game,
        Err(error) => {
            failures.push(InvariantFailure {
                check: "replay.create_game".into(),
                detail: error.to_string(),
            });
            return failures;
        }
    };

    let mut events_hasher = DigestContext::new(&SHA256);
    for (index, command) in accepted_commands.iter().enumerate() {
        match replay_game.submit(command) {
            Ok(transition) => update_events_hasher(&mut events_hasher, &transition.events),
            Err(error) => {
                failures.push(InvariantFailure {
                    check: "replay.submit".into(),
                    detail: format!("replay command[{index}] rejected: {error}"),
                });
                return failures;
            }
        }
    }

    let replay_state_sha256 = canonical_snapshot_sha256(&replay_game);
    let replay_events_sha256 = digest_to_hex(events_hasher.finish().as_ref());
    let replay_revision = replay_game.trusted_state().revision();
    let replay_result = replay_game.trusted_state().result();

    if replay_state_sha256 != baseline_state_sha256 {
        failures.push(InvariantFailure {
            check: "replay.state_sha256".into(),
            detail: format!(
                "non-deterministic replay state hash: baseline={baseline_state_sha256}, replay={replay_state_sha256}"
            ),
        });
    }
    if replay_events_sha256 != baseline_events_sha256 {
        failures.push(InvariantFailure {
            check: "replay.events_sha256".into(),
            detail: format!(
                "non-deterministic replay events hash: baseline={baseline_events_sha256}, replay={replay_events_sha256}"
            ),
        });
    }
    if replay_revision != baseline_revision {
        failures.push(InvariantFailure {
            check: "replay.revision".into(),
            detail: format!("baseline={baseline_revision}, replay={replay_revision}"),
        });
    }
    if replay_result != baseline_result {
        failures.push(InvariantFailure {
            check: "replay.result".into(),
            detail: format!("baseline={baseline_result:?}, replay={replay_result:?}"),
        });
    }

    failures
}

/// Computes the canonical SHA-256 hex digest of a game's current [`Snapshot`].
pub fn canonical_snapshot_sha256(game: &Game) -> String {
    canonical_value_sha256(&game.snapshot())
}

struct StateMetrics {
    revision: u64,
    life: BTreeMap<u16, i32>,
}

fn capture_state_metrics(state: &State) -> StateMetrics {
    let life = state
        .players()
        .iter()
        .map(|player| (player.id.0, player.life))
        .collect();
    StateMetrics {
        revision: state.revision(),
        life,
    }
}

fn resolve_command(game: &Game, spec: &CommandSpec) -> Result<Command, String> {
    match spec {
        CommandSpec::Exact { command } => Ok(command.clone()),
        CommandSpec::SelectOffer {
            pilot,
            action,
            selection,
        } => {
            let obs = game
                .observe(Viewer::Seat(*pilot))
                .map_err(|error| error.to_string())?;
            let decision = obs
                .decision
                .as_ref()
                .ok_or_else(|| format!("seat {} has no pending decision", pilot.0))?;
            let offer = decision
                .offers
                .iter()
                .find(|offer| &offer.action == action)
                .ok_or_else(|| {
                    format!(
                        "seat {} decision {:?} offers no action {action:?}",
                        pilot.0, decision.id
                    )
                })?;
            Ok(Command {
                pilot: *pilot,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                selection: selection.clone(),
            })
        }
    }
}

fn resolve_attempt(
    game: &Game,
    attempt: &CommandAttempt,
    last_command: Option<&Command>,
) -> Result<Command, String> {
    match attempt {
        CommandAttempt::Exact { command } => Ok(command.clone()),
        CommandAttempt::MutateLast { mutation } => {
            let base = last_command
                .cloned()
                .or_else(|| live_base_command(game).ok())
                .ok_or_else(|| "no previous or live command available to mutate".to_owned())?;
            Ok(apply_mutation(base, mutation))
        }
        CommandAttempt::MutateCurrent { mutation } => {
            let base = live_base_command(game)?;
            Ok(apply_mutation(base, mutation))
        }
    }
}

fn live_base_command(game: &Game) -> Result<Command, String> {
    let owner = game
        .decision_owner()
        .ok_or_else(|| "no live decision owner".to_owned())?;
    let obs = game
        .observe(Viewer::Seat(owner))
        .map_err(|error| error.to_string())?;
    let decision = obs
        .decision
        .as_ref()
        .ok_or_else(|| format!("seat {} has no live decision", owner.0))?;
    let offer = decision
        .offers
        .first()
        .ok_or_else(|| format!("seat {} live decision has no offers", owner.0))?;
    Ok(Command {
        pilot: owner,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    })
}

fn apply_mutation(mut command: Command, mutation: &CommandMutation) -> Command {
    match mutation {
        CommandMutation::StaleRevision { delta } => {
            command.expected_revision = command.expected_revision.wrapping_add(*delta);
        }
        CommandMutation::StaleDecision { delta } => {
            command.decision_id = DecisionId(command.decision_id.0.wrapping_add(*delta));
        }
        CommandMutation::ForeignPilot { pilot } => {
            command.pilot = *pilot;
        }
        CommandMutation::UnknownOffer { offer_id } => {
            command.offer_id = *offer_id;
        }
        CommandMutation::ReplaceSelection { selection } => {
            command.selection = selection.clone();
        }
        CommandMutation::ClearSelection => {
            command.selection = Selection::default();
        }
    }
    command
}

fn check_step_expectation(
    tag: &str,
    game: &Game,
    before: &StateMetrics,
    transition: &Transition,
    expect: &StepExpectation,
) -> Vec<InvariantFailure> {
    let mut failures = Vec::new();
    let state = game.trusted_state();

    if let Some(delta) = expect.revision_delta {
        let actual = state.revision().saturating_sub(before.revision);
        if actual != delta {
            failures.push(InvariantFailure {
                check: format!("{tag}.revision_delta"),
                detail: format!("expected +{delta}, got +{actual}"),
            });
        }
    }

    let event_count = transition.events.len();
    if let Some(min) = expect.min_events
        && event_count < min
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.min_events"),
            detail: format!("expected at least {min} events, got {event_count}"),
        });
    }
    if let Some(max) = expect.max_events
        && event_count > max
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.max_events"),
            detail: format!("expected at most {max} events, got {event_count}"),
        });
    }
    if let Some(exact) = expect.exact_events
        && event_count != exact
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.exact_events"),
            detail: format!("expected {exact} events, got {event_count}"),
        });
    }
    if !expect.event_kinds_contain.is_empty() {
        let observed: BTreeSet<String> = transition
            .events
            .iter()
            .filter_map(|event| {
                serde_json::to_value(event)
                    .ok()?
                    .get("kind")?
                    .get("kind")?
                    .as_str()
                    .map(str::to_owned)
            })
            .collect();
        for required in &expect.event_kinds_contain {
            if !observed.contains(required) {
                failures.push(InvariantFailure {
                    check: format!("{tag}.event_kinds_contain"),
                    detail: format!("missing event kind {required:?}; saw {observed:?}"),
                });
            }
        }
    }

    if let Some(expected_turn) = expect.turn_number
        && state.turn_sequence() != expected_turn
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.turn_number"),
            detail: format!("expected {expected_turn}, got {}", state.turn_sequence()),
        });
    }
    if let Some(expected_step) = expect.step {
        let actual_step = state.scheduler().turn.step;
        if actual_step != expected_step {
            failures.push(InvariantFailure {
                check: format!("{tag}.step"),
                detail: format!("expected {expected_step:?}, got {actual_step:?}"),
            });
        }
    }
    if let Some(expected_active) = expect.active_player
        && state.active_player() != expected_active
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.active_player"),
            detail: format!(
                "expected seat {}, got seat {}",
                expected_active.0,
                state.active_player().0
            ),
        });
    }

    for (&seat_num, &expected_life) in &expect.life {
        match state.player(SeatId(seat_num)) {
            Ok(player) if player.life == expected_life => {}
            Ok(player) => failures.push(InvariantFailure {
                check: format!("{tag}.life[{seat_num}]"),
                detail: format!("expected {expected_life}, got {}", player.life),
            }),
            Err(error) => failures.push(InvariantFailure {
                check: format!("{tag}.life[{seat_num}]"),
                detail: error.to_string(),
            }),
        }
    }
    for (&seat_num, &expected_delta) in &expect.life_delta {
        let prev = before.life.get(&seat_num).copied();
        match (prev, state.player(SeatId(seat_num))) {
            (Some(old), Ok(player)) if player.life.saturating_sub(old) == expected_delta => {}
            (Some(old), Ok(player)) => failures.push(InvariantFailure {
                check: format!("{tag}.life_delta[{seat_num}]"),
                detail: format!(
                    "expected {expected_delta:+}, got {:+}",
                    player.life.saturating_sub(old)
                ),
            }),
            _ => failures.push(InvariantFailure {
                check: format!("{tag}.life_delta[{seat_num}]"),
                detail: format!("unknown seat {seat_num}"),
            }),
        }
    }

    check_zone_counts(tag, "hand_count", state, Zone::Hand, &expect.hand_count, &mut failures);
    check_zone_counts(
        tag,
        "library_count",
        state,
        Zone::Library,
        &expect.library_count,
        &mut failures,
    );
    check_zone_counts(
        tag,
        "battlefield_count",
        state,
        Zone::Battlefield,
        &expect.battlefield_count,
        &mut failures,
    );
    check_zone_counts(
        tag,
        "graveyard_count",
        state,
        Zone::Graveyard,
        &expect.graveyard_count,
        &mut failures,
    );
    check_zone_counts(
        tag,
        "exile_count",
        state,
        Zone::Exile,
        &expect.exile_count,
        &mut failures,
    );
    check_zone_counts(
        tag,
        "command_count",
        state,
        Zone::Command,
        &expect.command_count,
        &mut failures,
    );

    let owner = game.decision_owner();
    if expect.expect_no_decision && owner.is_some() {
        failures.push(InvariantFailure {
            check: format!("{tag}.expect_no_decision"),
            detail: format!("expected no pending decision, got owner {owner:?}"),
        });
    }
    if let Some(expected_owner) = expect.next_decision_owner
        && owner != Some(expected_owner)
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.next_decision_owner"),
            detail: format!("expected owner {expected_owner:?}, got {owner:?}"),
        });
    }
    if let Some(expected_kind) = expect.next_decision_kind {
        match owner {
            Some(seat) => match game.observe(Viewer::Seat(seat)) {
                Ok(obs) => match obs.decision {
                    Some(decision) if decision.kind == expected_kind => {}
                    Some(decision) => failures.push(InvariantFailure {
                        check: format!("{tag}.next_decision_kind"),
                        detail: format!("expected {expected_kind:?}, got {:?}", decision.kind),
                    }),
                    None => failures.push(InvariantFailure {
                        check: format!("{tag}.next_decision_kind"),
                        detail: format!("expected {expected_kind:?}, got no decision"),
                    }),
                },
                Err(error) => failures.push(InvariantFailure {
                    check: format!("{tag}.next_decision_kind"),
                    detail: error.to_string(),
                }),
            },
            None => failures.push(InvariantFailure {
                check: format!("{tag}.next_decision_kind"),
                detail: format!("expected {expected_kind:?}, got no decision owner"),
            }),
        }
    }

    if expect.expect_no_result && state.result().is_some() {
        failures.push(InvariantFailure {
            check: format!("{tag}.expect_no_result"),
            detail: format!("expected no result, got {:?}", state.result()),
        });
    }
    if let Some(expected_result) = expect.result
        && state.result() != Some(expected_result)
    {
        failures.push(InvariantFailure {
            check: format!("{tag}.result"),
            detail: format!("expected {expected_result:?}, got {:?}", state.result()),
        });
    }
    if let Some(expected_hash) = &expect.state_sha256 {
        let actual_hash = canonical_snapshot_sha256(game);
        if &actual_hash != expected_hash {
            failures.push(InvariantFailure {
                check: format!("{tag}.state_sha256"),
                detail: format!("expected {expected_hash}, got {actual_hash}"),
            });
        }
    }

    failures
}

fn check_zone_counts(
    tag: &str,
    label: &str,
    state: &State,
    zone: Zone,
    expected: &BTreeMap<u16, usize>,
    failures: &mut Vec<InvariantFailure>,
) {
    for (&seat_num, &want) in expected {
        let got = state.objects_in(SeatId(seat_num), zone).len();
        if got != want {
            failures.push(InvariantFailure {
                check: format!("{tag}.{label}[{seat_num}]"),
                detail: format!("expected {want}, got {got}"),
            });
        }
    }
}

fn card_is_visible_to(state: &State, card: &Card, viewer: Option<SeatId>) -> bool {
    if viewer.is_some_and(|seat| card.revealed_to.contains(&seat)) {
        return true;
    }
    let public_reveal = !state.players().is_empty()
        && state
            .players()
            .iter()
            .all(|player| card.revealed_to.contains(&player.id));
    if public_reveal {
        return true;
    }
    if card.zone == Zone::Library && state.library_top_is_revealed(card.reference()) {
        return true;
    }
    viewer.is_some_and(|seat| {
        card.known_to.contains(&seat)
            || (card.zone == Zone::Library && state.library_known_to(seat, card.reference()))
            || (!card.face_down && card.zone == Zone::Hand && card.owner == seat)
            || (card.face_down && card.zone == Zone::Battlefield && card.controller == seat)
    })
}

fn observation_exposes_definition(obs: &Observation, definition: &str) -> bool {
    obs.players.iter().any(|player| {
        player
            .hand
            .iter()
            .chain(&player.known_library_top)
            .chain(&player.battlefield)
            .chain(&player.graveyard)
            .chain(&player.exile)
            .chain(&player.command)
            .any(|card: &CardView| card.definition.as_deref() == Some(definition))
    }) || obs
        .stack
        .iter()
        .any(|item| item.definition.as_deref() == Some(definition))
}

fn capture_leaks_card_identity(value: &Value, public_ref: &str) -> bool {
    match value {
        Value::Object(map) => {
            if map.get("id").and_then(Value::as_str) == Some(public_ref)
                && (map.contains_key("n") || map.contains_key("cid"))
            {
                return true;
            }
            map.values()
                .any(|entry| capture_leaks_card_identity(entry, public_ref))
        }
        Value::Array(items) => items
            .iter()
            .any(|entry| capture_leaks_card_identity(entry, public_ref)),
        _ => false,
    }
}

fn update_events_hasher(hasher: &mut DigestContext, events: &[Event]) {
    let value = serde_json::to_value(events).expect("events serialize to JSON");
    let mut canonical = Vec::new();
    write_canonical_json(&value, &mut canonical)
        .expect("canonical event JSON serialization succeeds");
    hasher.update(&canonical);
    hasher.update(b"\n");
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::activation::ActivationSpec;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
    };
    use _np_rules_native::game::state::{FixtureCard, FixturePlayer, GameConfig};
    use np_card_program::artifacts::InspectionCatalog;
    use std::io::Cursor;

    fn fixture_catalog(cards: Vec<CardDefinition>) -> Catalog {
        let model = InspectionCatalog::from_legacy_definitions(cards, Vec::new())
            .expect("valid fixture catalog");
        Catalog::from_inspection_registry(model.into_registry())
    }

    fn fixture_land_definition(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            world: false,
            basic: true,
            snow: false,
            token: false,
            subtypes: vec!["Mountain".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::Red],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:fixture:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Red),
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    const SECRET_A: &str = "70000000-0000-4000-8000-000000000001";
    const SECRET_B: &str = "70000000-0000-4000-8000-000000000002";
    const SECRET_LIB: &str = "70000000-0000-4000-8000-000000000003";

    fn test_catalog() -> Arc<Catalog> {
        Arc::new(fixture_catalog(vec![
            fixture_land_definition(SECRET_A, "DiffRunner Secret Alpha"),
            fixture_land_definition(SECRET_B, "DiffRunner Secret Beta"),
            fixture_land_definition(SECRET_LIB, "DiffRunner Secret Library"),
        ]))
    }

    fn base_fixture(id: &str, seed: u64) -> Fixture {
        Fixture {
            game_id: id.into(),
            seed,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: ["Alice", "Bob"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: vec![
                FixtureCard {
                    definition: SECRET_A.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: SECRET_B.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: SECRET_LIB.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        }
    }

    fn pass_scenario(id: &str, seed: u64) -> ScenarioVector {
        ScenarioVector {
            id: id.into(),
            description: Some("basic pass with invariants".into()),
            schema_version: Some(3),
            rules_edition: Some(RulesEdition::Established),
            setup: ScenarioSetup::Fixture(base_fixture(id, seed)),
            commands: vec![CommandStep {
                label: Some("alice-pass".into()),
                command: CommandSpec::SelectOffer {
                    pilot: SeatId(0),
                    action: Action::Pass,
                    selection: Selection::default(),
                },
                expect: StepExpectation {
                    revision_delta: Some(1),
                    min_events: Some(1),
                    hand_count: BTreeMap::from([(0, 1), (1, 1)]),
                    library_count: BTreeMap::from([(0, 1), (1, 0)]),
                    life: BTreeMap::from([(0, 40), (1, 40)]),
                    next_decision_owner: Some(SeatId(1)),
                    next_decision_kind: Some(DecisionKind::Priority),
                    expect_no_result: true,
                    ..StepExpectation::default()
                },
                rejected_after: vec![
                    RejectedAttempt {
                        label: Some("stale-revision".into()),
                        command: CommandAttempt::MutateLast {
                            mutation: CommandMutation::StaleRevision { delta: 1 },
                        },
                        // MutateLast + delta: 1 matches the post-step revision (+1), so
                        // scheduler::authorize_header rejects the old decision_id first.
                        expected_code: Some(ErrorCode::StaleDecision),
                        expected_codes: Vec::new(),
                    },
                    RejectedAttempt {
                        label: Some("foreign-pilot".into()),
                        command: CommandAttempt::MutateCurrent {
                            mutation: CommandMutation::ForeignPilot { pilot: SeatId(0) },
                        },
                        expected_code: Some(ErrorCode::ForeignPilot),
                        expected_codes: Vec::new(),
                    },
                ],
                check_roundtrip: true,
            }],
            rejected_attempts: vec![
                RejectedAttempt {
                    label: Some("stale-decision".into()),
                    command: CommandAttempt::MutateCurrent {
                        mutation: CommandMutation::StaleDecision { delta: 99 },
                    },
                    expected_code: Some(ErrorCode::StaleDecision),
                    expected_codes: Vec::new(),
                },
                RejectedAttempt {
                    label: Some("unknown-offer".into()),
                    command: CommandAttempt::MutateCurrent {
                        mutation: CommandMutation::UnknownOffer {
                            offer_id: OfferId(9999),
                        },
                        },
                    expected_code: Some(ErrorCode::UnknownOffer),
                    expected_codes: Vec::new(),
                },
            ],
            privacy_sentinels: vec![
                PrivacySentinel {
                    label: Some("alice-hand".into()),
                    owner: Some(SeatId(0)),
                    card_definition: Some(SECRET_A.into()),
                    secret_token: Some("DiffRunner Secret Alpha".into()),
                    forbidden_viewers: Vec::new(),
                    require_hidden_in_observation: true,
                },
                PrivacySentinel {
                    label: Some("bob-hand".into()),
                    owner: Some(SeatId(1)),
                    card_definition: Some(SECRET_B.into()),
                    secret_token: Some("DiffRunner Secret Beta".into()),
                    forbidden_viewers: Vec::new(),
                    require_hidden_in_observation: true,
                },
                PrivacySentinel {
                    label: Some("alice-library".into()),
                    owner: None,
                    card_definition: Some(SECRET_LIB.into()),
                    secret_token: Some("DiffRunner Secret Library".into()),
                    forbidden_viewers: Vec::new(),
                    require_hidden_in_observation: true,
                },
            ],
            verify_privacy: true,
            verify_roundtrip: true,
            verify_replay: true,
            expected_final_hash: None,
            expected_events_hash: None,
            expected_result: None,
            expect_non_terminal: true,
        }
    }

    #[test]
    fn schema_json_roundtrip_and_unknown_field_rejection() {
        let scenario = pass_scenario("schema-roundtrip", 11);
        let encoded = serde_json::to_string(&scenario).unwrap();
        let decoded = parse_scenario_json(&encoded).unwrap();
        assert_eq!(scenario, decoded);

        let mut raw: Value = serde_json::from_str(&encoded).unwrap();
        raw["unexpected_authority_flag"] = Value::Bool(true);
        let invalid = serde_json::to_string(&raw).unwrap();
        assert!(parse_scenario_json(&invalid).is_err());
    }

    #[test]
    fn jsonl_streaming_skips_comments_and_reports_bad_line() {
        let s1 = serde_json::to_string(&pass_scenario("stream-1", 1)).unwrap();
        let s2 = serde_json::to_string(&pass_scenario("stream-2", 2)).unwrap();
        let jsonl = format!("# header comment\n\n{s1}\n  # indented comment\n{s2}\n");
        let parsed = parse_jsonl_reader(Cursor::new(jsonl.as_bytes())).unwrap();
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].id, "stream-1");
        assert_eq!(parsed[1].id, "stream-2");

        let bad = format!("{s1}\n{{not valid json}}\n");
        match parse_jsonl_reader(Cursor::new(bad.as_bytes())) {
            Err(RunnerError::Parse { line, .. }) => assert_eq!(line, 2),
            other => panic!("expected parse error on line 2, got {other:?}"),
        }
    }

    #[test]
    fn parallel_execution_matches_single_thread_and_passes_all_five_invariants() {
        let catalog = test_catalog();
        let scenarios: Vec<ScenarioVector> = (0..6)
            .map(|idx| pass_scenario(&format!("par-{idx}"), 100 + idx))
            .collect();

        let single = run_scenarios_parallel(&catalog, &scenarios, Some(1));
        let parallel = run_scenarios_parallel(&catalog, &scenarios, Some(4));

        assert!(single.ok, "single failures: {:?}", single.scenarios);
        assert!(parallel.ok, "parallel failures: {:?}", parallel.scenarios);
        assert_eq!(single.total, 6);
        assert_eq!(parallel.passed, 6);
        for (a, b) in single.scenarios.iter().zip(&parallel.scenarios) {
            assert_eq!(a.id, b.id);
            assert_eq!(a.final_state_sha256, b.final_state_sha256);
            assert_eq!(a.events_sha256, b.events_sha256);
            assert!(a.replay_verified);
            assert!(b.replay_verified);
            assert_eq!(a.rejected_checked, 4);
            assert!(a.roundtrip_checks >= 2);
            assert!(a.privacy_checks >= 2);
        }
    }

    #[test]
    fn command_tape_delta_mismatch_is_caught() {
        let catalog = test_catalog();
        let mut scenario = pass_scenario("bad-delta", 7);
        scenario.commands[0].expect.revision_delta = Some(99);
        scenario.commands[0].expect.life.insert(0, 12);
        let report = run_scenario(&catalog, &scenario);
        assert!(!report.ok);
        assert!(
            report
                .failures
                .iter()
                .any(|f| f.check.ends_with(".revision_delta"))
        );
        assert!(
            report
                .failures
                .iter()
                .any(|f| f.check.ends_with(".life[0]"))
        );
    }

    #[test]
    fn rejected_attempt_checker_catches_unexpectedly_accepted_command() {
        let catalog = test_catalog();
        let mut game = Game::from_checked_fixture(catalog, base_fixture("reject-check", 9)).unwrap();
        let before_hash = canonical_snapshot_sha256(&game);
        let legal_pass = resolve_command(
            &game,
            &CommandSpec::SelectOffer {
                pilot: SeatId(0),
                action: Action::Pass,
                selection: Selection::default(),
            },
        )
        .unwrap();

        let bad_attempt = RejectedAttempt {
            label: Some("accidentally-legal".into()),
            command: CommandAttempt::Exact {
                command: legal_pass,
            },
            expected_code: Some(ErrorCode::IllegalAction),
            expected_codes: Vec::new(),
        };
        let failures = check_rejected_attempt("test", &mut game, &bad_attempt, None);
        assert!(failures.iter().any(|f| f.check.ends_with(".must_reject")));
        assert!(
            failures
                .iter()
                .any(|f| f.check.ends_with(".state_hash_unchanged"))
        );
        assert_ne!(before_hash, canonical_snapshot_sha256(&game));
    }

    #[test]
    fn privacy_checker_catches_sentinel_leak_and_redacts_face_down_cards() {
        let model = InspectionCatalog::from_definitions(
            vec![
                fixture_land_definition(SECRET_A, "DiffRunner Secret Alpha"),
                fixture_land_definition(SECRET_B, "DiffRunner Secret Beta"),
                fixture_land_definition(SECRET_LIB, "DiffRunner Secret Library"),
            ],
            Vec::new(),
            np_card_program::artifacts::PACK_SCHEMA_VERSION,
            _np_rules_native::game::artifacts::CapabilityProfile::CommanderReview,
        )
        .expect("valid v6 fixture catalog");
        let catalog = Arc::new(Catalog::from_inspection_registry(model.into_registry()));
        let mut fixture = base_fixture("privacy-check", 13);
        fixture.cards.push(FixtureCard {
            definition: SECRET_A.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let game = Game::from_checked_fixture(Arc::clone(&catalog), fixture).unwrap();
        let battlefield_id = game.trusted_state().objects_in(SeatId(0), Zone::Battlefield)[0];
        let mut snap_val = serde_json::to_value(game.snapshot()).unwrap();
        let mut patched = false;
        if let Some(objects) = snap_val["state"]["cards"].as_object_mut()
            && let Some(obj) = objects.get_mut(&battlefield_id.0.to_string())
        {
            obj["face_down"] = Value::Bool(true);
            obj["face_down_form"] = Value::String("cloak".into());
            obj["known_to"] = serde_json::json!([0]);
            obj["revealed_to"] = serde_json::json!([]);
            patched = true;
        }
        assert!(patched, "failed to locate battlefield card in snapshot JSON");
        let snap: Snapshot = serde_json::from_value(snap_val).unwrap();
        let game = Game::restore(catalog, snap).unwrap();
        assert!(check_privacy_invariants(&game, &[]).is_empty());

        let leak_sentinel = PrivacySentinel {
            label: Some("alice-label-leak".into()),
            owner: Some(SeatId(0)),
            card_definition: None,
            secret_token: Some("Alice".into()),
            forbidden_viewers: vec![Viewer::Spectator],
            require_hidden_in_observation: false,
        };
        let failures = check_privacy_invariants(&game, &[leak_sentinel]);
        assert!(failures.iter().any(|f| f.check.ends_with(".secret_token")));
    }

    #[test]
    fn roundtrip_rollback_and_replay_checkers_validate_determinism() {
        let catalog = test_catalog();
        let scenario = pass_scenario("replay-determinism", 42);
        let report = run_scenario(&catalog, &scenario);
        assert!(report.ok, "unexpected failures: {:?}", report.failures);
        assert!(report.replay_verified);

        let mismatch = check_replay_equivalence(
            &scenario,
            &catalog,
            &[],
            &report.final_state_sha256,
            &report.events_sha256,
            report.final_revision,
            None,
        );
        assert!(mismatch.iter().any(|f| f.check == "replay.state_sha256"));
    }

    #[test]
    fn stream_jsonl_parallel_runs_end_to_end() {
        let catalog = test_catalog();
        let lines = format!(
            "{}\n{}\n",
            serde_json::to_string(&pass_scenario("jsonl-a", 21)).unwrap(),
            serde_json::to_string(&pass_scenario("jsonl-b", 22)).unwrap()
        );
        let report = stream_jsonl_parallel(&catalog, Cursor::new(lines.as_bytes()), Some(2)).unwrap();
        assert!(report.ok, "suite failures: {:?}", report.scenarios);
        assert_eq!(report.passed, 2);
        assert_eq!(report.workers, 2);
    }
}
