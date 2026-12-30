//! Native Commander execution through the shared authoritative game.

#[cfg(feature = "python")]
compile_error!("Build np_native with --no-default-features --features native-game");

use std::collections::BTreeMap;
use std::env;
use std::fs::{self, OpenOptions};
use std::io::{self, BufRead, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use _quorune_rules_native::game::{
    Game, Observation, Transition,
    artifacts::{ArtifactAdmissionReport, ArtifactError, CapabilityProfile, CardType, Catalog},
    policy::{DecisionCounts, PilotError, Policy, PolicyVersion},
    state::{
        DeckSetup, GameConfig, GameFormat, GameResult, PlayerSetup, RegisteredMatchSetup,
        RegisteredSeatSetup, SeatId, Snapshot,
    },
    view::browser,
    wire::{Command, Error, ErrorCode, Viewer},
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Clone, Copy, Eq, PartialEq)]
enum Mode {
    Play,
    Session,
    Checkpoint,
    Proof,
}

#[derive(Clone, Copy, Serialize)]
#[serde(rename_all = "snake_case")]
enum Format {
    Duel,
    Pod,
    Constructed,
}

impl Format {
    fn seats(self) -> usize {
        match self {
            Self::Duel | Self::Constructed => 2,
            Self::Pod => 4,
        }
    }
}

enum Source {
    Fresh {
        format: Format,
        decks: Vec<String>,
        registrations: Vec<String>,
        labels: Vec<String>,
        seed: u64,
        first: SeatId,
        life: i32,
        review_profile: CapabilityProfile,
    },
    Resume(PathBuf),
}

struct Options {
    mode: Mode,
    artifact: PathBuf,
    source: Source,
    policy_version: PolicyVersion,
    policy_seed: Option<u64>,
    commands: Option<PathBuf>,
    principal: Option<Viewer>,
    output: Option<PathBuf>,
    games: usize,
    jobs: usize,
    max_decisions: usize,
    max_time: Duration,
    profile_out: Option<PathBuf>,
    fixed_repetitions: Option<usize>,
    attempt_index: usize,
}

const HELP: &str = "np_native play|session|checkpoint|proof --artifact PATH [--format duel|pod --deck NAME ... --seed N --first N --life 20|40 [--review-profile commander_review|commander_duel] | --resume PATH]
  registered match: --format duel|pod|constructed --registration ID ... [--label LABEL ... --seed N --first N --life 20|40]
  constructed registration requires 20 life. Commander registration uses its ordinary format rules.
  play: [--policy bounded-aggro-v1|bounded-aggro-v1.1|bounded-tactics-v2|bounded-tactics-v3|bounded-context-v4|bounded-continuations-v5|bounded-combinations-v6] [--policy-seed N] [--games N] [--jobs N] [--max-decisions N] [--max-ms N] [--commands PATH] [--repeat-fixed N] [--profile-out PATH]
  session: --principal SEAT|spectator
  checkpoint: --output PATH [--commands PATH]
  proof: --output PRIVATE_PATH [--attempt-index N] [--policy NAME] [--policy-seed N] [--max-decisions N] [--max-ms N]
Repeat --deck in seat order. --commands reads a JSON array of authoritative commands.";

fn parse(mut arguments: impl Iterator<Item = String>) -> Result<Options, String> {
    let mode = match arguments.next().as_deref() {
        Some("play") => Mode::Play,
        Some("session") => Mode::Session,
        Some("checkpoint") => Mode::Checkpoint,
        Some("proof") => Mode::Proof,
        _ => return Err("expected play, session, checkpoint or proof".to_owned()),
    };
    let ParsedFields {
        options: mut fields,
        decks,
        registrations,
        labels,
    } = parse_fields(arguments)?;
    let artifact = take_required(&mut fields, "--artifact")?.into();
    let source = if let Some(path) = fields.remove("--resume") {
        if !decks.is_empty()
            || !registrations.is_empty()
            || !labels.is_empty()
            || [
                "--format",
                "--seed",
                "--first",
                "--life",
                "--review-profile",
            ]
            .iter()
            .any(|field| fields.contains_key(*field))
        {
            return Err("resume and fresh setup arguments cannot be combined".to_owned());
        }
        Source::Resume(path.into())
    } else {
        let format = match take_required(&mut fields, "--format")?.as_str() {
            "duel" => Format::Duel,
            "pod" => Format::Pod,
            "constructed" => Format::Constructed,
            _ => return Err("--format must be duel, pod or constructed".to_owned()),
        };
        if !labels.is_empty() {
            if registrations.len() != format.seats() || labels.len() != format.seats() {
                return Err("--label needs one value per explicitly registered seat".into());
            }
            let mut unique = std::collections::BTreeSet::new();
            if labels
                .iter()
                .any(|label| label.trim().is_empty() || !unique.insert(label))
            {
                return Err("--label values must be nonempty and distinct".into());
            }
        }
        if !decks.is_empty() && !registrations.is_empty() {
            return Err("--deck and --registration cannot be combined".into());
        }
        if matches!(format, Format::Constructed) && !decks.is_empty() {
            return Err("constructed requires exactly 2 --registration IDs in seat order".into());
        }
        if matches!(format, Format::Constructed) || !registrations.is_empty() {
            if registrations.len() != format.seats() {
                return Err(format!(
                    "supply exactly {} --registration IDs in seat order",
                    format.seats()
                ));
            }
        } else if decks.len() != format.seats() {
            return Err(format!(
                "supply exactly {} --deck names in seat order",
                format.seats()
            ));
        }
        let seed = number(&mut fields, "--seed")?.unwrap_or(1);
        let first = SeatId(number(&mut fields, "--first")?.unwrap_or(0));
        if usize::from(first.0) >= format.seats() {
            return Err("--first is outside this format".to_owned());
        }
        let default_life = if matches!(format, Format::Constructed) {
            20
        } else {
            40
        };
        let life = i32::from(number::<u8>(&mut fields, "--life")?.unwrap_or(default_life));
        match format {
            Format::Constructed if life != 20 => return Err("constructed starts at 20 life".into()),
            Format::Duel if !matches!(life, 20 | 40) => {
                return Err("duels permit 20 or 40 starting life".into());
            }
            Format::Pod if life != 40 => return Err("pods use 40 starting life".into()),
            _ => {}
        }
        let review_profile = fields
            .remove("--review-profile")
            .map(|name| {
                serde_json::from_value::<CapabilityProfile>(Value::String(name))
                    .map_err(|_| "--review-profile is not a known capability profile".to_owned())
            })
            .transpose()?
            .unwrap_or_default();
        Source::Fresh {
            format,
            decks,
            registrations,
            labels,
            seed,
            first,
            life,
            review_profile,
        }
    };
    let principal = if mode == Mode::Session {
        let value = take_required(&mut fields, "--principal")?;
        Some(if value == "spectator" {
            Viewer::Spectator
        } else {
            Viewer::Seat(SeatId(value.parse().map_err(|_| {
                "--principal must be a zero-based seat or spectator".to_owned()
            })?))
        })
    } else {
        None
    };
    let output = matches!(mode, Mode::Checkpoint | Mode::Proof)
        .then(|| take_required(&mut fields, "--output").map(PathBuf::from))
        .transpose()?;
    let commands = if matches!(mode, Mode::Play | Mode::Checkpoint) {
        fields.remove("--commands").map(PathBuf::from)
    } else {
        None
    };
    let policy_version = if matches!(mode, Mode::Play | Mode::Proof) && commands.is_none() {
        fields
            .remove("--policy")
            .map(|id| {
                PolicyVersion::from_id(&id).ok_or_else(|| format!("unknown native policy {id:?}"))
            })
            .transpose()?
            .unwrap_or_default()
    } else {
        PolicyVersion::default()
    };
    let profile_out = if mode == Mode::Play {
        fields.remove("--profile-out").map(PathBuf::from)
    } else {
        None
    };
    if profile_out.is_some() && !cfg!(feature = "native-profile") {
        return Err("--profile-out requires an opt-in native-profile build".to_owned());
    }
    let fixed_repetitions = if mode == Mode::Play {
        number::<usize>(&mut fields, "--repeat-fixed")?
    } else {
        None
    };
    let attempt_index = if mode == Mode::Proof {
        number(&mut fields, "--attempt-index")?.unwrap_or(0)
    } else {
        0
    };
    let (policy_seed, games, jobs, max_decisions, max_time) = if matches!(
        mode,
        Mode::Play | Mode::Proof
    ) {
        let (games, jobs) = if mode == Mode::Play {
            let requested_games = number(&mut fields, "--games")?;
            let jobs = number(&mut fields, "--jobs")?.unwrap_or(1);
            if let Some(repetitions) = fixed_repetitions {
                if repetitions == 0
                    || requested_games.is_some()
                    || jobs != 1
                    || commands.is_none()
                    || !matches!(source, Source::Resume(_))
                {
                    return Err("--repeat-fixed requires --resume and --commands, one worker and no --games".to_owned());
                }
            }
            (fixed_repetitions.or(requested_games).unwrap_or(1), jobs)
        } else {
            (1, 1)
        };
        let max_decisions = number(&mut fields, "--max-decisions")?.unwrap_or(20_000);
        let max_ms = number(&mut fields, "--max-ms")?.unwrap_or(120_000);
        if games == 0 || jobs == 0 || jobs > games || max_decisions == 0 || max_ms == 0 {
            return Err(
                "games, jobs, command and time caps must be positive; jobs cannot exceed games"
                    .to_owned(),
            );
        }
        if fixed_repetitions.is_none()
            && ((games > 1 && commands.is_some())
                || ((games > 1 || attempt_index > 0) && matches!(source, Source::Resume(_))))
        {
            return Err("fixed command runs and resumed runs take one game".to_owned());
        }
        if let Source::Fresh { seed, .. } = &source {
            let offset = (games - 1).max(attempt_index);
            let offset =
                u64::try_from(offset).map_err(|_| "attempt index exceeds u64".to_owned())?;
            if seed.checked_add(offset).is_none() {
                return Err("seed schedule exceeds u64".to_owned());
            }
        }
        (
            number(&mut fields, "--policy-seed")?,
            games,
            jobs,
            max_decisions,
            Duration::from_millis(max_ms),
        )
    } else {
        (None, 1, 1, 0, Duration::ZERO)
    };
    if let Some((flag, _)) = fields.first_key_value() {
        return Err(format!("{flag} is unavailable for this invocation"));
    }
    Ok(Options {
        mode,
        artifact,
        source,
        policy_version,
        policy_seed,
        commands,
        principal,
        output,
        games,
        jobs,
        max_decisions,
        max_time,
        profile_out,
        fixed_repetitions,
        attempt_index,
    })
}

#[derive(Default)]
struct ParsedFields {
    options: BTreeMap<String, String>,
    decks: Vec<String>,
    registrations: Vec<String>,
    labels: Vec<String>,
}

fn parse_fields(mut arguments: impl Iterator<Item = String>) -> Result<ParsedFields, String> {
    let mut fields = ParsedFields::default();
    while let Some(flag) = arguments.next() {
        let value = arguments
            .next()
            .ok_or_else(|| format!("{flag} requires a value"))?;
        match flag.as_str() {
            "--deck" => fields.decks.push(value),
            "--registration" => fields.registrations.push(value),
            "--label" => fields.labels.push(value),
            _ => {
                if fields.options.insert(flag.clone(), value).is_some() {
                    return Err(format!("{flag} may be supplied only once"));
                }
            }
        }
    }
    Ok(fields)
}

// Host-operation helpers mirroring `src/python_game.rs`.
// Keep signatures and core `Catalog`/`Game`/`browser` calls aligned until
// `src/game/mod.rs` exposes a shared `game::host` module across both the
// `python` cdylib and the CPython-free `np_native` binary.
fn diagnose_pack_for_profile(
    bytes: &[u8],
    expected: CapabilityProfile,
) -> Result<ArtifactAdmissionReport, ArtifactError> {
    Catalog::diagnose_json_for(bytes, expected)
}

fn load_catalog_for_profile(
    bytes: &[u8],
    expected: CapabilityProfile,
) -> Result<Arc<Catalog>, ArtifactError> {
    Catalog::from_json_for(bytes, expected).map(Arc::new)
}

fn create_game(catalog: &Arc<Catalog>, setup: DeckSetup) -> Result<Game, Error> {
    Game::create(Arc::clone(catalog), setup)
}

fn create_registered_game(
    catalog: &Arc<Catalog>,
    setup: RegisteredMatchSetup,
) -> Result<Game, Error> {
    Game::create_registered(Arc::clone(catalog), setup)
}

fn restore_game(catalog: &Arc<Catalog>, snapshot: Snapshot) -> Result<Game, Error> {
    Game::restore(Arc::clone(catalog), snapshot)
}

fn read_resume_snapshot(path: &Path) -> Result<(CapabilityProfile, Snapshot), String> {
    let snapshot: Snapshot = read_json(path)?;
    let profile = snapshot.state().config().review_profile;
    Ok((profile, snapshot))
}

fn observe_browser(game: &Game, viewer: Viewer) -> Result<(Observation, Value), Error> {
    let view = game.observe(viewer)?;
    let capture = browser::capture(&view)?;
    Ok((view, capture))
}

fn submit_command(game: &mut Game, command: &Command) -> Result<Transition, Error> {
    game.submit(command)
}

fn check_pack(arguments: impl Iterator<Item = String>) -> Result<ExitCode, String> {
    let ParsedFields {
        options: mut fields,
        decks,
        registrations,
        labels,
    } = parse_fields(arguments)?;
    let artifact = PathBuf::from(take_required(&mut fields, "--artifact")?);
    let profile = match take_required(&mut fields, "--review-profile")?.as_str() {
        "commander_review" => CapabilityProfile::CommanderReview,
        "commander_duel" => CapabilityProfile::CommanderDuel,
        "traditional" => CapabilityProfile::Traditional,
        _ => {
            return Err(
                "--review-profile must be commander_review, commander_duel or traditional".into(),
            );
        }
    };
    if !decks.is_empty() {
        return Err("--deck is unavailable for check-pack".into());
    }
    if !registrations.is_empty() || !labels.is_empty() {
        return Err("--registration and --label are unavailable for check-pack".into());
    }
    if let Some((flag, _)) = fields.first_key_value() {
        return Err(format!("{flag} is unavailable for check-pack"));
    }

    let bytes = fs::read(&artifact).map_err(|error| format!("{}: {error}", artifact.display()))?;
    let mut stdout = io::stdout().lock();
    let report = match diagnose_pack_for_profile(&bytes, profile) {
        Ok(report) => report,
        Err(error) => {
            write_line(
                &mut stdout,
                &json!({
                    "status": "pack_envelope_rejected",
                    "profile": profile,
                    "stage": "envelope",
                    "detail": error.to_string()
                }),
            )?;
            return Ok(ExitCode::from(4));
        }
    };

    #[derive(Serialize)]
    struct Reply {
        status: &'static str,
        profile: CapabilityProfile,
        #[serde(flatten)]
        report: ArtifactAdmissionReport,
    }

    let (status, code) = if report.issues.is_empty() {
        ("pack_admitted", ExitCode::SUCCESS)
    } else {
        ("pack_issues", ExitCode::from(3))
    };
    write_line(
        &mut stdout,
        &Reply {
            status,
            profile,
            report,
        },
    )?;
    Ok(code)
}

fn take_required(fields: &mut BTreeMap<String, String>, name: &str) -> Result<String, String> {
    fields
        .remove(name)
        .ok_or_else(|| format!("{name} is required"))
}

fn number<T: std::str::FromStr>(
    fields: &mut BTreeMap<String, String>,
    name: &str,
) -> Result<Option<T>, String> {
    fields
        .remove(name)
        .map(|value| {
            value
                .parse()
                .map_err(|_| format!("{name} requires an integer"))
        })
        .transpose()
}

enum StartingPosition {
    Fresh {
        players: Vec<PlayerSetup>,
        land_counts: Vec<usize>,
        seed: u64,
        first: SeatId,
        life: i32,
        review_profile: CapabilityProfile,
    },
    Registered {
        players: Vec<RegisteredSeatSetup>,
        seed: u64,
        first: SeatId,
        config: GameConfig,
    },
    Resume(Snapshot),
}

impl StartingPosition {
    fn read_fresh(catalog: &Catalog, source: &Source) -> Result<Self, String> {
        match source {
            Source::Fresh {
                format,
                registrations,
                labels,
                seed,
                first,
                life,
                review_profile,
                ..
            } if !registrations.is_empty() => Ok(Self::Registered {
                players: registrations
                    .iter()
                    .enumerate()
                    .map(|(seat, registration_id)| RegisteredSeatSetup {
                        label: labels
                            .get(seat)
                            .cloned()
                            .unwrap_or_else(|| format!("seat-{seat}")),
                        registration_id: registration_id.clone(),
                    })
                    .collect(),
                seed: *seed,
                first: *first,
                config: GameConfig {
                    format: if matches!(format, Format::Constructed) {
                        GameFormat::Constructed
                    } else {
                        GameFormat::Commander
                    },
                    starting_life: *life,
                    review_profile: *review_profile,
                    ..GameConfig::default()
                },
            }),
            Source::Fresh {
                decks,
                seed,
                first,
                life,
                review_profile,
                ..
            } => {
                let mut players = Vec::with_capacity(decks.len());
                let mut land_counts = Vec::with_capacity(decks.len());
                for (seat, name) in decks.iter().enumerate() {
                    let deck = catalog
                        .decks()
                        .iter()
                        .find(|deck| deck.name == *name)
                        .ok_or_else(|| format!("compiled artifact has no deck named {name:?}"))?;
                    let library = deck
                        .main
                        .iter()
                        .flat_map(|entry| {
                            std::iter::repeat_n(entry.card.clone(), usize::from(entry.quantity))
                        })
                        .collect();
                    land_counts.push(
                        deck.main
                            .iter()
                            .filter(|entry| {
                                catalog
                                    .card(&entry.card)
                                    .is_some_and(|card| card.has_type(CardType::Land))
                            })
                            .map(|entry| usize::from(entry.quantity))
                            .sum(),
                    );
                    players.push(PlayerSetup {
                        label: format!("seat-{seat}"),
                        library,
                        commanders: vec![deck.commander.clone()],
                    });
                }
                Ok(Self::Fresh {
                    players,
                    land_counts,
                    seed: *seed,
                    first: *first,
                    life: *life,
                    review_profile: *review_profile,
                })
            }
            Source::Resume(_) => Err("expected freshly configured native setup".to_owned()),
        }
    }

    fn seed(&self, index: usize) -> Option<u64> {
        match self {
            Self::Fresh { seed, .. } | Self::Registered { seed, .. } => Some(seed + index as u64),
            Self::Resume(_) => None,
        }
    }

    fn start(&self, catalog: Arc<Catalog>, index: usize) -> Result<Game, Error> {
        match self {
            Self::Fresh {
                players,
                first,
                seed,
                life,
                review_profile,
                ..
            } => create_game(
                &catalog,
                DeckSetup {
                    game_id: format!("native-{}-{}", seed + index as u64, index),
                    players: players.clone(),
                    seed: seed + index as u64,
                    first_player: *first,
                    config: GameConfig {
                        starting_life: *life,
                        review_profile: *review_profile,
                        ..GameConfig::default()
                    },
                },
            ),
            Self::Registered {
                players,
                first,
                seed,
                config,
            } => create_registered_game(
                &catalog,
                RegisteredMatchSetup {
                    game_id: format!("native-{}-{}", seed + index as u64, index),
                    players: players.clone(),
                    seed: seed + index as u64,
                    first_player: *first,
                    config: config.clone(),
                },
            ),
            Self::Resume(snapshot) => restore_game(&catalog, snapshot.clone()),
        }
    }
}

fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, String> {
    let bytes = fs::read(path).map_err(|error| format!("{}: {error}", path.display()))?;
    serde_json::from_slice(&bytes).map_err(|error| format!("{}: {error}", path.display()))
}

#[derive(Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
enum Outcome {
    Win { winner: SeatId },
    Draw,
    Unsupported { error: Error },
    AdmissionRejected { error: Error },
    Rejected { error: Error },
    EngineError { error: Error },
    PolicyStop { detail: String },
    DecisionCap,
    Timeout,
    Stalled,
    InputExhausted,
    UnusedCommands { count: usize },
}

impl Outcome {
    fn from_terminal(result: GameResult) -> Self {
        match result {
            GameResult::Winner(winner) => Self::Win { winner },
            GameResult::Draw => Self::Draw,
        }
    }

    fn completed(&self) -> bool {
        matches!(self, Self::Win { .. } | Self::Draw)
    }
}

#[derive(Default, Serialize)]
struct Metrics {
    submitted: usize,
    accepted: usize,
    events: usize,
    revision: Option<u64>,
    turn: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    policy_choices: Option<DecisionCounts>,
}

#[derive(Serialize)]
struct Attempt {
    index: usize,
    seed: Option<u64>,
    policy_seed: Option<u64>,
    setup_ms: f64,
    execute_ms: f64,
    total_ms: f64,
    process_cpu_ms: Option<f64>,
    #[serde(flatten)]
    metrics: Metrics,
    outcome: Outcome,
}

fn attempt(
    options: &Options,
    prepared: &StartingPosition,
    catalog: &Arc<Catalog>,
    commands: Option<&[Command]>,
    index: usize,
) -> Attempt {
    #[cfg(feature = "native-profile")]
    let _profile = _quorune_rules_native::game::profile::scope("runner.attempt");
    let begin = Instant::now();
    let cpu_begin = (options.jobs == 1).then(process_cpu).flatten();
    let seed = prepared.seed(index);
    let policy_seed = commands
        .is_none()
        .then(|| options.policy_seed.or(seed).unwrap_or(0));
    let game = {
        #[cfg(feature = "native-profile")]
        let _profile = _quorune_rules_native::game::profile::scope("runner.setup");
        prepared.start(Arc::clone(catalog), index)
    };
    let setup = begin.elapsed();
    let mut metrics = Metrics::default();
    let outcome = match game {
        Ok(mut game) => execute(
            &mut game,
            commands,
            options,
            policy_seed.unwrap_or(0),
            &mut metrics,
            drop::<Command>,
        ),
        Err(error) if error.code == ErrorCode::UnsupportedCapability => {
            Outcome::Unsupported { error }
        }
        Err(error) => Outcome::AdmissionRejected { error },
    };
    let total = begin.elapsed();
    Attempt {
        index,
        seed,
        policy_seed,
        setup_ms: millis(setup),
        execute_ms: millis(total.saturating_sub(setup)),
        total_ms: millis(total),
        process_cpu_ms: cpu_begin
            .and_then(|start| process_cpu()?.checked_sub(start))
            .map(millis),
        metrics,
        outcome,
    }
}

fn execute(
    game: &mut Game,
    commands: Option<&[Command]>,
    options: &Options,
    policy_seed: u64,
    metrics: &mut Metrics,
    mut on_command: impl FnMut(Command),
) -> Outcome {
    #[cfg(feature = "native-profile")]
    let _profile = _quorune_rules_native::game::profile::scope("runner.execute");
    let start = Instant::now();
    let mut policies = BTreeMap::new();
    let mut outcome = loop {
        if start.elapsed() >= options.max_time {
            break Outcome::Timeout;
        }
        let Some(seat) = game.decision_owner() else {
            break Outcome::Stalled;
        };
        if metrics.accepted == options.max_decisions {
            break Outcome::DecisionCap;
        }
        let transaction = if let Some(commands) = commands {
            let Some(command) = commands.get(metrics.accepted) else {
                break Outcome::InputExhausted;
            };
            submit_command(game, command)
                .map(Some)
                .map_err(PilotError::Authority)
        } else {
            let policy = policies
                .entry(seat)
                .or_insert_with(|| Policy::with_version(seat, policy_seed, options.policy_version));
            game.submit_pilot_with_command(seat, policy).map(|result| {
                result.map(|(command, transition)| {
                    on_command(command);
                    transition
                })
            })
        };
        match transaction {
            Ok(Some(transition)) => {
                metrics.submitted += 1;
                metrics.accepted += 1;
                metrics.events += transition.events.len();
                metrics.revision = Some(transition.revision);
            }
            Ok(None) => break Outcome::Stalled,
            Err(PilotError::Observation(error)) => break engine_outcome(error),
            Err(PilotError::Policy(error)) => {
                break Outcome::PolicyStop {
                    detail: error.to_string(),
                };
            }
            Err(PilotError::Authority(error)) => {
                metrics.submitted += 1;
                break if error.code == ErrorCode::UnsupportedCapability {
                    Outcome::Unsupported { error }
                } else {
                    Outcome::Rejected { error }
                };
            }
        }
    };
    if options.policy_version.tracks_decision_counts() && commands.is_none() {
        let mut counts = DecisionCounts::default();
        for individual in policies.values().filter_map(Policy::decision_counts) {
            counts.add(individual);
        }
        metrics.policy_choices = Some(counts);
    }
    match game.observe(Viewer::Spectator) {
        Ok(view) => {
            metrics.revision = Some(view.revision);
            metrics.turn = Some(view.turn.number);
            if matches!(outcome, Outcome::Stalled) {
                if let Some(result) = view.result {
                    outcome = match commands {
                        Some(commands) if commands.len() > metrics.accepted => {
                            Outcome::UnusedCommands {
                                count: commands.len() - metrics.accepted,
                            }
                        }
                        _ => Outcome::from_terminal(result),
                    };
                }
            }
        }
        Err(error) if matches!(outcome, Outcome::Stalled) => outcome = engine_outcome(error),
        Err(_) => {}
    }
    outcome
}

fn engine_outcome(error: Error) -> Outcome {
    if error.code == ErrorCode::UnsupportedCapability {
        Outcome::Unsupported { error }
    } else {
        Outcome::EngineError { error }
    }
}

struct Partition {
    attempts: Vec<Attempt>,
    #[cfg(feature = "native-profile")]
    profile: Option<_quorune_rules_native::game::profile::Profile>,
}

fn play(
    options: &Options,
    prepared: &StartingPosition,
    catalog: &Arc<Catalog>,
    commands: Option<&[Command]>,
    artifact_load: Duration,
    input_setup: Duration,
) -> Result<ExitCode, String> {
    let start = Instant::now();
    let start_cpu = process_cpu();
    let run_partition = |worker: usize| {
        let run = || {
            #[cfg(feature = "native-profile")]
            let _profile = _quorune_rules_native::game::profile::scope("runner.worker");
            (worker..options.games)
                .step_by(options.jobs)
                .map(|index| attempt(options, prepared, catalog, commands, index))
                .collect::<Vec<_>>()
        };
        #[cfg(feature = "native-profile")]
        if options.profile_out.is_some() {
            let (attempts, profile) = _quorune_rules_native::game::profile::capture(run)
                .map_err(|error| error.to_string())?;
            return Ok::<_, String>(Partition {
                attempts,
                profile: Some(profile),
            });
        }
        Ok::<_, String>(Partition {
            attempts: run(),
            #[cfg(feature = "native-profile")]
            profile: None,
        })
    };
    let partitions = if options.jobs == 1 {
        vec![run_partition(0)?]
    } else {
        thread::scope(|scope| {
            let threads = (0..options.jobs)
                .map(|worker| scope.spawn(move || run_partition(worker)))
                .collect::<Vec<_>>();
            let mut results = Vec::with_capacity(options.jobs);
            for thread in threads {
                results.push(
                    thread
                        .join()
                        .map_err(|_| "native worker panicked".to_owned())??,
                );
            }
            Ok::<_, String>(results)
        })?
    };
    let cpu = start_cpu.and_then(|start| process_cpu()?.checked_sub(start));
    let wall = start.elapsed();
    #[cfg(feature = "native-profile")]
    let mut profiles = Vec::new();
    let mut attempts = Vec::with_capacity(options.games);
    for partition in partitions {
        attempts.extend(partition.attempts);
        #[cfg(feature = "native-profile")]
        profiles.extend(partition.profile);
    }
    attempts.sort_unstable_by_key(|attempt| attempt.index);
    let completed = attempts
        .iter()
        .filter(|attempt| attempt.outcome.completed())
        .count();
    let (execute_median, execute_p95) = game_percentiles(&attempts, |row| row.execute_ms);
    let (total_median, total_p95) = game_percentiles(&attempts, |row| row.total_ms);
    let setup = match (&options.source, prepared) {
        (
            Source::Fresh {
                format,
                decks,
                seed,
                first,
                life,
                review_profile,
                ..
            },
            StartingPosition::Fresh { land_counts, .. },
        ) => {
            let mut setup = json!({
                "format": format, "decks": decks, "seed": seed, "first": first, "starting_life": life,
                "land_counts_by_seat": land_counts,
            });
            if *review_profile != CapabilityProfile::CommanderReview {
                setup["review_profile"] = json!(review_profile);
            }
            setup
        }
        (
            Source::Fresh {
                format,
                registrations,
                ..
            },
            StartingPosition::Registered {
                players,
                seed,
                first,
                config,
            },
        ) => json!({
            "format": format, "registrations": registrations,
            "labels": players.iter().map(|player| &player.label).collect::<Vec<_>>(),
            "seed": seed, "first": first, "starting_life": config.starting_life,
            "review_profile": config.review_profile,
        }),
        _ => json!({ "source": "native_checkpoint" }),
    };
    let mut summary = json!({
        "version": 2,
        "profile": if cfg!(debug_assertions) { "debug_assertions" } else { "optimized" },
        "instrumented": options.profile_out.is_some(),
        "timing_feature_compiled": cfg!(feature = "native-profile"),
        "artifact_source_revision": catalog.provenance().source_revision,
        "catalog_fingerprint": catalog.fingerprint(),
        "setup": setup,
        "policy": commands.is_none().then_some(options.policy_version.id()),
        "workers": options.jobs,
        "max_decisions": options.max_decisions,
        "max_ms": millis(options.max_time),
        "artifact_load_ms": millis(artifact_load),
        "input_setup_ms": millis(input_setup),
        "elapsed_ms": millis(wall),
        "process_cpu_ms": cpu.map(millis),
        "completed": completed,
        "execute_median_ms": execute_median,
        "execute_p95_ms": execute_p95,
        "total_game_median_ms": total_median,
        "total_game_p95_ms": total_p95,
        "completed_per_wall_second": rate(completed, wall),
        "completed_per_cpu_second": cpu.and_then(|elapsed| rate(completed, elapsed)),
        "attempts": attempts,
    });
    let accepted_fixed_prefixes = options.fixed_repetitions.map(|repetitions| {
        let accepted = attempts
            .iter()
            .filter(|attempt| {
                commands.is_some_and(|commands| attempt.metrics.accepted == commands.len())
                    && (attempt.outcome.completed()
                        || matches!(attempt.outcome, Outcome::InputExhausted))
            })
            .count();
        summary["fixed_repetitions"] = json!(repetitions);
        summary["accepted_fixed_prefixes"] = json!(accepted);
        accepted
    });
    write_line(&mut io::stdout().lock(), &summary)?;
    #[cfg(feature = "native-profile")]
    if let Some(path) = &options.profile_out {
        let timing = _quorune_rules_native::game::profile::Profile::merge(profiles);
        let mut output = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)
            .map_err(|error| format!("{}: {error}", path.display()))?;
        let capture = json!({
            "version": 1,
            "policy": commands.is_none().then_some(options.policy_version.id()),
            "workers": options.jobs,
            "attempts": options.games,
            "catalog_fingerprint": catalog.fingerprint(),
            "timing": timing,
        });
        write_line(&mut output, &capture)?;
    }
    Ok(
        if completed == options.games || accepted_fixed_prefixes == Some(options.games) {
            ExitCode::SUCCESS
        } else {
            ExitCode::from(3)
        },
    )
}

fn game_percentiles(
    attempts: &[Attempt],
    time: impl Fn(&Attempt) -> f64,
) -> (Option<f64>, Option<f64>) {
    let mut times: Vec<_> = attempts
        .iter()
        .filter(|row| row.outcome.completed())
        .map(time)
        .collect();
    times.sort_unstable_by(f64::total_cmp);
    (median(&times), percentile(&times, 95))
}

fn median(sorted: &[f64]) -> Option<f64> {
    let upper = sorted.len() / 2;
    let middle = *sorted.get(upper)?;
    Some(if sorted.len().is_multiple_of(2) {
        (sorted[upper - 1] + middle) / 2.0
    } else {
        middle
    })
}

fn percentile(sorted: &[f64], percent: usize) -> Option<f64> {
    let rank = sorted.len().saturating_mul(percent).div_ceil(100);
    rank.checked_sub(1).map(|index| sorted[index])
}

fn rate(completed: usize, elapsed: Duration) -> Option<f64> {
    (!elapsed.is_zero()).then(|| completed as f64 / elapsed.as_secs_f64())
}

fn millis(elapsed: Duration) -> f64 {
    elapsed.as_secs_f64() * 1_000.0
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
enum SessionRequest {
    Observe,
    Submit { pilot: SeatId, command: Value },
    Quit,
}

fn session(
    mut game: Game,
    viewer: Viewer,
    input: impl BufRead,
    mut output: impl Write,
) -> Result<ExitCode, String> {
    // Check that the chosen scope exists before reading commands.
    if let Err(error) = game.observe(viewer) {
        write_line(
            &mut output,
            &json!({ "status": "error", "code": error.code }),
        )?;
        return Ok(ExitCode::from(3));
    }
    for line in input.lines() {
        let line = line.map_err(|error| error.to_string())?;
        let response = match serde_json::from_str(&line) {
            Ok(SessionRequest::Observe) => {
                match observe_browser(&game, viewer).map(|(_, observation)| observation) {
                    Ok(observation) => {
                        json!({ "status": "observation", "observation": observation })
                    }
                    Err(error) => json!({ "status": "error", "code": error.code }),
                }
            }
            Ok(SessionRequest::Submit { pilot, command }) if viewer == Viewer::Seat(pilot) => {
                let wire = serde_json::to_vec(&command).map_err(|error| error.to_string())?;
                match browser::submit(&mut game, pilot, &wire) {
                    Ok(receipt) => json!({ "status": "accepted", "revision": receipt["revision"] }),
                    Err(error) => json!({ "status": "error", "code": error.code }),
                }
            }
            Ok(SessionRequest::Submit { .. }) => {
                json!({ "status": "error", "code": ErrorCode::ForeignPilot })
            }
            Ok(SessionRequest::Quit) => {
                write_line(&mut output, &json!({ "status": "bye" }))?;
                return Ok(ExitCode::SUCCESS);
            }
            Err(_) => json!({ "status": "error", "code": "invalid_request" }),
        };
        write_line(&mut output, &response)?;
    }
    Ok(ExitCode::SUCCESS)
}

fn checkpoint(mut game: Game, commands: &[Command], path: &Path) -> Result<ExitCode, String> {
    for (index, command) in commands.iter().enumerate() {
        if let Err(error) = submit_command(&mut game, command) {
            let outcome = if error.code == ErrorCode::UnsupportedCapability {
                "unsupported"
            } else {
                "rejected"
            };
            let reply = json!({ "status": outcome, "accepted": index, "error": error });
            write_line(&mut io::stdout().lock(), &reply)?;
            return Ok(ExitCode::from(3));
        }
    }
    let revision = game
        .observe(Viewer::Spectator)
        .map_err(|error| error.to_string())?
        .revision;
    let bytes = serde_json::to_vec(&game.snapshot()).map_err(|error| error.to_string())?;
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|error| format!("{}: {error}", path.display()))?;
    output
        .write_all(&bytes)
        .and_then(|_| output.sync_all())
        .map_err(|error| error.to_string())?;
    write_line(
        &mut io::stdout().lock(),
        &json!({
            "status": "saved", "accepted": commands.len(), "revision": revision,
        }),
    )?;
    Ok(ExitCode::SUCCESS)
}

/// Trusted diagnostic only. Normal timed play does not retain command bodies or snapshots.
fn prove(
    mut game: Game,
    options: &Options,
    policy_seed: u64,
    fingerprint: &str,
    path: &Path,
) -> Result<ExitCode, String> {
    let initial_snapshot =
        serde_json::to_string(&game.snapshot()).map_err(|error| error.to_string())?;
    let mut commands = Vec::new();
    let mut metrics = Metrics::default();
    let outcome = execute(
        &mut game,
        None,
        options,
        policy_seed,
        &mut metrics,
        |command| {
            commands.push(command);
        },
    );
    let Metrics {
        accepted,
        revision,
        turn,
        events,
        ..
    } = metrics;
    let final_snapshot =
        serde_json::to_string(&game.snapshot()).map_err(|error| error.to_string())?;
    let done = outcome.completed();
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|error| format!("{}: {error}", path.display()))?;
    write_line(
        &mut output,
        &json!({
            "version": 1,
            "catalog_fingerprint": fingerprint,
            "policy": options.policy_version.id(),
            "policy_seed": policy_seed,
            "accepted": accepted,
            "revision": revision,
            "turn": turn,
            "events": events,
            "outcome": outcome,
            "commands": commands,
            "initial_snapshot_json": initial_snapshot,
            "final_snapshot_json": final_snapshot,
        }),
    )?;
    write_line(
        &mut io::stdout().lock(),
        &json!({
            "status": "proof_saved",
            "accepted": accepted,
            "revision": revision,
            "outcome": outcome,
        }),
    )?;
    Ok(if done {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(3)
    })
}

fn write_line(output: &mut impl Write, value: &impl Serialize) -> Result<(), String> {
    serde_json::to_writer(&mut *output, value).map_err(|error| error.to_string())?;
    output
        .write_all(b"\n")
        .and_then(|_| output.flush())
        .map_err(|error| error.to_string())
}

fn run(options: Options) -> Result<ExitCode, String> {
    let started = Instant::now();
    // A resume selects the exact declared review profile before decoding the
    // pack. Game::restore still verifies the checkpoint version, catalog pin,
    // format, roster, and authoritative state.
    let (review_profile, resume) = match &options.source {
        Source::Fresh { review_profile, .. } => (*review_profile, None),
        Source::Resume(path) => {
            let (profile, snapshot) = read_resume_snapshot(path)?;
            (profile, Some(snapshot))
        }
    };
    let artifact_started = Instant::now();
    let bytes = fs::read(&options.artifact)
        .map_err(|error| format!("{}: {error}", options.artifact.display()))?;
    let catalog = match load_catalog_for_profile(&bytes, review_profile) {
        Ok(catalog) => catalog,
        Err(error) => {
            let reply = json!({ "status": "artifact_rejected", "detail": error.to_string() });
            write_line(&mut io::stdout().lock(), &reply)?;
            return Ok(ExitCode::from(3));
        }
    };
    let artifact_load = artifact_started.elapsed();
    let prepared = match resume {
        Some(snapshot) => StartingPosition::Resume(snapshot),
        None => StartingPosition::read_fresh(&catalog, &options.source)?,
    };
    let commands: Option<Vec<Command>> = options.commands.as_deref().map(read_json).transpose()?;
    if options.fixed_repetitions.is_some() && commands.as_ref().is_none_or(Vec::is_empty) {
        return Err("--repeat-fixed requires a nonempty fixed command array".to_owned());
    }
    if options.mode == Mode::Play {
        return play(
            &options,
            &prepared,
            &catalog,
            commands.as_deref(),
            artifact_load,
            started.elapsed().saturating_sub(artifact_load),
        );
    }
    let game = match prepared.start(Arc::clone(&catalog), options.attempt_index) {
        Ok(game) => game,
        Err(error) => {
            let status = if error.code == ErrorCode::UnsupportedCapability {
                "unsupported"
            } else {
                "admission_rejected"
            };
            let reply = if options.mode == Mode::Session {
                json!({ "status": "error", "code": error.code })
            } else {
                json!({ "status": status, "error": error })
            };
            write_line(&mut io::stdout().lock(), &reply)?;
            return Ok(ExitCode::from(3));
        }
    };
    if let Some(viewer) = options.principal {
        return session(game, viewer, io::stdin().lock(), io::stdout().lock());
    }
    if options.mode == Mode::Proof {
        let policy_seed = options
            .policy_seed
            .or(prepared.seed(options.attempt_index))
            .unwrap_or(0);
        let output = options
            .output
            .as_deref()
            .ok_or_else(|| "--output is required".to_owned())?;
        return prove(game, &options, policy_seed, catalog.fingerprint(), output);
    }
    checkpoint(
        game,
        commands.as_deref().unwrap_or_default(),
        options
            .output
            .as_deref()
            .ok_or_else(|| "--output is required".to_owned())?,
    )
}

fn main() -> ExitCode {
    let mut arguments = env::args().skip(1).peekable();
    let result = match arguments.peek().map(String::as_str) {
        Some("--help") => {
            println!("{HELP}");
            return ExitCode::SUCCESS;
        }
        Some("check-pack") => check_pack(arguments.skip(1)),
        _ => parse(arguments).and_then(run),
    };
    match result {
        Ok(code) => code,
        Err(error) => {
            eprintln!("{error}\n{HELP}");
            ExitCode::from(2)
        }
    }
}

#[cfg(windows)]
fn process_cpu() -> Option<Duration> {
    use std::ffi::c_void;

    #[repr(C)]
    #[derive(Default)]
    struct FileTime {
        low: u32,
        high: u32,
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetCurrentProcess() -> *mut c_void;
        fn GetProcessTimes(
            process: *mut c_void,
            created: *mut FileTime,
            exited: *mut FileTime,
            kernel: *mut FileTime,
            user: *mut FileTime,
        ) -> i32;
    }

    let (mut created, mut exited, mut kernel, mut user) = Default::default();
    // The process pseudo-handle and writable FILETIME buffers are live for the call.
    let status = unsafe {
        GetProcessTimes(
            GetCurrentProcess(),
            &mut created,
            &mut exited,
            &mut kernel,
            &mut user,
        )
    };
    if status == 0 {
        return None;
    }
    fn ticks(value: FileTime) -> u64 {
        (u64::from(value.high) << 32) | u64::from(value.low)
    }
    let nanos = ticks(kernel).checked_add(ticks(user))?.checked_mul(100)?;
    Some(Duration::from_nanos(nanos))
}

#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
fn process_cpu() -> Option<Duration> {
    use std::ffi::{c_int, c_long};

    #[repr(C)]
    struct Timespec {
        seconds: c_long,
        nanos: c_long,
    }

    unsafe extern "C" {
        fn clock_gettime(clock: c_int, result: *mut Timespec) -> c_int;
    }

    const CLOCK_PROCESS_CPUTIME_ID: c_int = 2;
    let mut time = Timespec {
        seconds: 0,
        nanos: 0,
    };
    // The output is a live writable Linux timespec for the native process clock.
    if unsafe { clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &mut time) } != 0 {
        return None;
    }
    Some(Duration::new(
        time.seconds.try_into().ok()?,
        time.nanos.try_into().ok()?,
    ))
}

#[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
fn process_cpu() -> Option<Duration> {
    None
}

#[cfg(test)]
mod registered_argument_tests {
    use super::*;

    fn registered(tail: &[&str]) -> Result<Options, String> {
        parse(
            ["play", "--artifact", "source.json"]
                .into_iter()
                .chain(tail.iter().copied())
                .map(str::to_owned),
        )
    }

    #[test]
    fn preserves_every_registered_commander_pod_seat_and_explicit_label() {
        let argv = registered(&[
            "--format",
            "pod",
            "--registration",
            "ordered-Z",
            "--registration",
            "ordered-C",
            "--registration",
            "ordered-B",
            "--registration",
            "ordered-D",
            "--label",
            "A",
            "--label",
            "B",
            "--label",
            "C",
            "--label",
            "D",
            "--first",
            "0",
            "--seed",
            "6173002",
        ])
        .unwrap();
        let Source::Fresh {
            format,
            registrations,
            labels,
            life,
            first,
            seed,
            ..
        } = argv.source
        else {
            panic!("expected new registered game");
        };
        assert!(matches!(format, Format::Pod));
        assert_eq!(
            registrations,
            ["ordered-Z", "ordered-C", "ordered-B", "ordered-D"]
        );
        assert_eq!(labels, ["A", "B", "C", "D"]);
        assert_eq!(first, SeatId(0));
        assert_eq!(life, 40);
        assert_eq!(seed, 6173002);
    }

    #[test]
    fn registered_seat_labels_cannot_override_existing_or_name_based_setup() {
        let base = [
            "--format",
            "duel",
            "--registration",
            "ordered-first",
            "--registration",
            "ordered-second",
        ];
        for invalid in [
            [&base[..], &["--label", "A"]].concat(),
            [&base[..], &["--label", "A", "--label", "A"]].concat(),
            [&base[..], &["--label", "", "--label", "B"]].concat(),
            [&base[..], &["--deck", "ordinary"]].concat(),
            vec![
                "--format", "duel", "--deck", "A", "--deck", "B", "--label", "A", "--label", "B",
            ],
            vec!["--resume", "prior.json", "--label", "A"],
            vec!["--resume", "prior.json", "--registration", "ordered-first"],
        ] {
            assert!(registered(&invalid).is_err());
        }
    }
}
