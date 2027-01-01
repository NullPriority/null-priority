//! Native Commander execution through the shared authoritative game.

use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fmt::Write as _;
use std::fs::{self, OpenOptions};
use std::io::{self, BufRead, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use _np_rules_native::game::{
    Game, Observation, Transition,
    artifacts::{
        AbilityKind, ArtifactAdmissionReport, ArtifactError, CapabilityProfile, CardDefinition,
        CardType, Catalog, CommanderPairingKind, CommanderPermission, ConstructionGrant, DeckEntry,
        Keyword, ManaColor, RecipientBinding, RegisteredDeckEntry, RegistrationRole,
        RegistrationScope,
    },
    layers::printed_mana_value,
    state::{
        DeckSetup, GameConfig, GameFormat, GameResult, ObjectKind, PlayerSetup,
        RegisteredMatchSetup, RegisteredSeatSetup, SeatId, Snapshot, State, Zone,
    },
    view::browser,
    wire::{Command, Error, ErrorCode, Viewer},
};
use np_ai::policy::{DecisionCounts, PilotError, Policy, PolicyVersion};
use ring::digest::{Context as DigestContext, SHA256, digest};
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

const HELP: &str = "np_native play|session|checkpoint|proof|check-pack|admit-deck|replay|duel|inspect-save ...
  play|session|checkpoint|proof --artifact PATH [--format duel|pod --deck NAME ... --seed N --first N --life 20|40 [--review-profile commander_review|commander_duel] | --resume PATH]
  registered match: --format duel|pod|constructed --registration ID ... [--label LABEL ... --seed N --first N --life 20|40]
  constructed registration requires 20 life. Commander registration uses its ordinary format rules.
  play: [--policy bounded-aggro-v1|bounded-aggro-v1.1|bounded-tactics-v2|bounded-tactics-v3|bounded-context-v4|bounded-continuations-v5|bounded-combinations-v6|bounded-combat-v7|bounded-strategy-v8|bounded-pressure-v9|bounded-initiative-v10|bounded-tempo-v11|bounded-defense-v12|bounded-adaptive-v13|bounded-threat-v14|bounded-curve-v15|bounded-development-v16|bounded-resources-v17|bounded-commanders-v18|bounded-match-v19|bounded-colors-v20|bounded-curve-colors-v21|bounded-equipment-v22] [--policy-seed N] [--games N] [--jobs N] [--max-decisions N] [--max-ms N] [--commands PATH] [--repeat-fixed N] [--profile-out PATH]
  session: --principal SEAT|spectator
  checkpoint: --output PATH [--commands PATH]
  proof: --output PRIVATE_PATH [--attempt-index N] [--policy NAME] [--policy-seed N] [--max-decisions N] [--max-ms N]
  check-pack: --artifact PATH --review-profile commander_review|commander_duel|traditional
  admit-deck: --artifact PATH [--review-profile NAME] [--format commander|duel|pod|constructed|traditional] [--deck NAME ... | --registration ID ... | --decklist PATH ...]
  replay: --artifact PATH --commands PATH [--format duel|pod|constructed --deck NAME ... | --registration ID ... | --resume PATH] [--verify-save] [--verify-visibility] [--roundtrip-every N] [--expected-hash SHA256] [--expected-events N] [--expected-revision N] [--max-ms N]
  duel: --artifact PATH [--format duel|pod|constructed] [--deck NAME ... | --registration ID ...] [--label LABEL ...] [--seed N] [--first N] [--life N] [--review-profile NAME] [--policy NAME] [--policy-seed N] [--max-steps N] [--max-ms N] [--verify-save]
  inspect-save: --save PATH [--artifact PATH]
Repeat --deck in seat order. --commands reads a JSON array of authoritative commands (or a replay envelope with `commands`).";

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
    let _profile = _np_rules_native::game::profile::scope("runner.attempt");
    let begin = Instant::now();
    let cpu_begin = (options.jobs == 1).then(process_cpu).flatten();
    let seed = prepared.seed(index);
    let policy_seed = commands
        .is_none()
        .then(|| options.policy_seed.or(seed).unwrap_or(0));
    let game = {
        #[cfg(feature = "native-profile")]
        let _profile = _np_rules_native::game::profile::scope("runner.setup");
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
    let _profile = _np_rules_native::game::profile::scope("runner.execute");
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
    profile: Option<_np_rules_native::game::profile::Profile>,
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
            let _profile = _np_rules_native::game::profile::scope("runner.worker");
            (worker..options.games)
                .step_by(options.jobs)
                .map(|index| attempt(options, prepared, catalog, commands, index))
                .collect::<Vec<_>>()
        };
        #[cfg(feature = "native-profile")]
        if options.profile_out.is_some() {
            let (attempts, profile) =
                _np_rules_native::game::profile::capture(run).map_err(|error| error.to_string())?;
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
        let timing = _np_rules_native::game::profile::Profile::merge(profiles);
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
        Some("--help" | "-h") => {
            println!("{HELP}");
            return ExitCode::SUCCESS;
        }
        Some("check-pack") => check_pack(arguments.skip(1)),
        Some("admit-deck") => admit_deck(arguments.skip(1)),
        Some("replay") => replay(arguments.skip(1)),
        Some("duel") => duel(arguments.skip(1)),
        Some("inspect-save") => inspect_save(arguments.skip(1)),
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
#[allow(unsafe_code)]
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
    // SAFETY: The process pseudo-handle and writable FILETIME buffers are live for the call.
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
#[allow(unsafe_code)]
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
    // SAFETY: The output is a live writable Linux timespec for the native process clock.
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

// ---------------------------------------------------------------------------
// Extended standalone CLI helpers & subcommands:
// admit-deck, replay, duel, inspect-save
// ---------------------------------------------------------------------------

fn parse_profile_name(raw: &str) -> Result<CapabilityProfile, String> {
    match raw {
        "commander_review" => Ok(CapabilityProfile::CommanderReview),
        "commander_duel" => Ok(CapabilityProfile::CommanderDuel),
        "traditional" => Ok(CapabilityProfile::Traditional),
        _ => Err(
            "--review-profile must be commander_review, commander_duel or traditional".to_owned(),
        ),
    }
}

fn is_lower_hex(value: &str, width: usize) -> bool {
    value.len() == width
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing hex into a String succeeds");
    }
    hex
}

fn context_sha256_hex(context: DigestContext) -> String {
    let mut hex = String::with_capacity(64);
    for byte in context.finish().as_ref() {
        write!(hex, "{byte:02x}").expect("writing hex into a String succeeds");
    }
    hex
}

fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, entry)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                write_canonical_json(entry, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(items) => {
            bytes.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(item, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

fn canonical_sha256_hex(value: &Value) -> String {
    let mut canonical = Vec::new();
    write_canonical_json(value, &mut canonical)
        .expect("canonical JSON serialization into Vec<u8> succeeds");
    sha256_hex(&canonical)
}

fn hash_serializable(value: &impl Serialize) -> Result<String, String> {
    let json_value = serde_json::to_value(value).map_err(|error| error.to_string())?;
    Ok(canonical_sha256_hex(&json_value))
}

#[derive(Default)]
struct ParsedSubcommandArgs {
    singles: BTreeMap<String, String>,
    flags: BTreeSet<String>,
    decks: Vec<String>,
    registrations: Vec<String>,
    labels: Vec<String>,
    decklists: Vec<PathBuf>,
}

fn parse_subcommand_args(
    mut arguments: impl Iterator<Item = String>,
    bool_flags: &[&str],
) -> Result<ParsedSubcommandArgs, String> {
    let mut parsed = ParsedSubcommandArgs::default();
    while let Some(flag) = arguments.next() {
        if bool_flags.contains(&flag.as_str()) {
            if !parsed.flags.insert(flag.clone()) {
                return Err(format!("{flag} may be supplied only once"));
            }
            continue;
        }
        let value = arguments
            .next()
            .ok_or_else(|| format!("{flag} requires a value"))?;
        match flag.as_str() {
            "--deck" => parsed.decks.push(value),
            "--registration" => parsed.registrations.push(value),
            "--label" => parsed.labels.push(value),
            "--decklist" => {
                if value.trim().is_empty() {
                    return Err("--decklist requires a nonempty path".to_owned());
                }
                parsed.decklists.push(PathBuf::from(value));
            }
            _ => {
                if parsed.singles.insert(flag.clone(), value).is_some() {
                    return Err(format!("{flag} may be supplied only once"));
                }
            }
        }
    }
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// Schema-v6 feature & special-state accounting (Copy, Kindred, 40 Keywords,
// World, Saga, Battle, and entry designations)
// ---------------------------------------------------------------------------

const ALL_V6_S01_KEYWORDS: [Keyword; 40] = [
    Keyword::Annihilator,
    Keyword::BattleCry,
    Keyword::Cascade,
    Keyword::Changeling,
    Keyword::Convoke,
    Keyword::Decayed,
    Keyword::Delve,
    Keyword::Dethrone,
    Keyword::Devoid,
    Keyword::Exalted,
    Keyword::Extort,
    Keyword::Fear,
    Keyword::Flanking,
    Keyword::Flash,
    Keyword::Forestwalk,
    Keyword::Horsemanship,
    Keyword::Infect,
    Keyword::Intimidate,
    Keyword::Islandwalk,
    Keyword::Melee,
    Keyword::Modular,
    Keyword::Mountainwalk,
    Keyword::Myriad,
    Keyword::Persist,
    Keyword::Plainswalk,
    Keyword::Protection,
    Keyword::Prowess,
    Keyword::Rebound,
    Keyword::Riot,
    Keyword::Shadow,
    Keyword::Skulk,
    Keyword::SplitSecond,
    Keyword::Storm,
    Keyword::Sunburst,
    Keyword::Swampwalk,
    Keyword::Toxic,
    Keyword::Training,
    Keyword::Undying,
    Keyword::Ward,
    Keyword::Wither,
];

fn keyword_wire_name(keyword: Keyword) -> &'static str {
    match keyword {
        Keyword::Flying => "flying",
        Keyword::Reach => "reach",
        Keyword::Vigilance => "vigilance",
        Keyword::Haste => "haste",
        Keyword::Defender => "defender",
        Keyword::FirstStrike => "first_strike",
        Keyword::DoubleStrike => "double_strike",
        Keyword::Trample => "trample",
        Keyword::Deathtouch => "deathtouch",
        Keyword::Lifelink => "lifelink",
        Keyword::Menace => "menace",
        Keyword::Hexproof => "hexproof",
        Keyword::Shroud => "shroud",
        Keyword::Indestructible => "indestructible",
        Keyword::Phasing => "phasing",
        Keyword::Banding => "banding",
        Keyword::Annihilator => "annihilator",
        Keyword::BattleCry => "battle_cry",
        Keyword::Cascade => "cascade",
        Keyword::Changeling => "changeling",
        Keyword::Convoke => "convoke",
        Keyword::Decayed => "decayed",
        Keyword::Delve => "delve",
        Keyword::Dethrone => "dethrone",
        Keyword::Devoid => "devoid",
        Keyword::Exalted => "exalted",
        Keyword::Extort => "extort",
        Keyword::Fear => "fear",
        Keyword::Flanking => "flanking",
        Keyword::Flash => "flash",
        Keyword::Forestwalk => "forestwalk",
        Keyword::Horsemanship => "horsemanship",
        Keyword::Infect => "infect",
        Keyword::Intimidate => "intimidate",
        Keyword::Islandwalk => "islandwalk",
        Keyword::ArtifactLandwalk => "artifact_landwalk",
        Keyword::LegendaryLandwalk => "legendary_landwalk",
        Keyword::Desertwalk => "desertwalk",
        Keyword::NonbasicLandwalk => "nonbasic_landwalk",
        Keyword::SnowForestwalk => "snow_forestwalk",
        Keyword::SnowLandwalk => "snow_landwalk",
        Keyword::SnowSwampwalk => "snow_swampwalk",
        Keyword::Melee => "melee",
        Keyword::Modular => "modular",
        Keyword::Mountainwalk => "mountainwalk",
        Keyword::Myriad => "myriad",
        Keyword::Persist => "persist",
        Keyword::Plainswalk => "plainswalk",
        Keyword::Protection => "protection",
        Keyword::Prowess => "prowess",
        Keyword::Rebound => "rebound",
        Keyword::Riot => "riot",
        Keyword::Shadow => "shadow",
        Keyword::Skulk => "skulk",
        Keyword::SplitSecond => "split_second",
        Keyword::Storm => "storm",
        Keyword::Sunburst => "sunburst",
        Keyword::Swampwalk => "swampwalk",
        Keyword::Toxic => "toxic",
        Keyword::Training => "training",
        Keyword::Undying => "undying",
        Keyword::Ward => "ward",
        Keyword::Wither => "wither",
    }
}

fn is_s01_keyword(keyword: Keyword) -> bool {
    ALL_V6_S01_KEYWORDS.contains(&keyword)
}

fn is_saga_definition(card: &CardDefinition) -> bool {
    card.subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

fn card_type_wire_name(card_type: CardType) -> &'static str {
    match card_type {
        CardType::Land => "land",
        CardType::Creature => "creature",
        CardType::Artifact => "artifact",
        CardType::Enchantment => "enchantment",
        CardType::Instant => "instant",
        CardType::Sorcery => "sorcery",
        CardType::Planeswalker => "planeswalker",
        CardType::Battle => "battle",
        CardType::Kindred => "kindred",
        CardType::Dungeon => "dungeon",
    }
}

fn object_kind_wire_name(kind: ObjectKind) -> &'static str {
    match kind {
        ObjectKind::Card => "card",
        ObjectKind::Token => "token",
        ObjectKind::Copy => "copy",
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize)]
struct SchemaV6CoverageSummary {
    kindred_cards: usize,
    battle_cards: usize,
    planeswalker_cards: usize,
    world_cards: usize,
    saga_cards: usize,
    snow_cards: usize,
    keywords_total_occurrences: usize,
    v6_keywords_distinct: usize,
    s01_keywords_distinct: usize,
    s01_keywords_covered_of_40: usize,
    card_type_counts: BTreeMap<String, usize>,
    keyword_counts: BTreeMap<String, usize>,
    s01_keyword_counts: BTreeMap<String, usize>,
}

impl SchemaV6CoverageSummary {
    fn record_card(&mut self, card: &CardDefinition, quantity: usize) {
        if quantity == 0 {
            return;
        }
        if card.has_type(CardType::Kindred) {
            self.kindred_cards += quantity;
        }
        if card.has_type(CardType::Battle) {
            self.battle_cards += quantity;
        }
        if card.has_type(CardType::Planeswalker) {
            self.planeswalker_cards += quantity;
        }
        if card.world {
            self.world_cards += quantity;
        }
        if is_saga_definition(card) {
            self.saga_cards += quantity;
        }
        if card.snow {
            self.snow_cards += quantity;
        }
        for &card_type in &card.card_types {
            *self
                .card_type_counts
                .entry(card_type_wire_name(card_type).to_owned())
                .or_default() += quantity;
        }
        for &keyword in &card.keywords {
            let key = keyword_wire_name(keyword).to_owned();
            self.keywords_total_occurrences += quantity;
            *self.keyword_counts.entry(key.clone()).or_default() += quantity;
            if is_s01_keyword(keyword) {
                *self.s01_keyword_counts.entry(key).or_default() += quantity;
            }
        }
        self.refresh_distinct_counts();
    }

    fn merge(&mut self, other: &Self) {
        self.kindred_cards += other.kindred_cards;
        self.battle_cards += other.battle_cards;
        self.planeswalker_cards += other.planeswalker_cards;
        self.world_cards += other.world_cards;
        self.saga_cards += other.saga_cards;
        self.snow_cards += other.snow_cards;
        self.keywords_total_occurrences += other.keywords_total_occurrences;
        for (k, v) in &other.card_type_counts {
            *self.card_type_counts.entry(k.clone()).or_default() += *v;
        }
        for (k, v) in &other.keyword_counts {
            *self.keyword_counts.entry(k.clone()).or_default() += *v;
        }
        for (k, v) in &other.s01_keyword_counts {
            *self.s01_keyword_counts.entry(k.clone()).or_default() += *v;
        }
        self.refresh_distinct_counts();
    }

    fn refresh_distinct_counts(&mut self) {
        let mut v6_distinct = 0usize;
        for keyword_name in self.keyword_counts.keys() {
            let is_pre_v6 = matches!(
                keyword_name.as_str(),
                "flying"
                    | "reach"
                    | "vigilance"
                    | "haste"
                    | "defender"
                    | "first_strike"
                    | "double_strike"
                    | "trample"
                    | "deathtouch"
                    | "lifelink"
                    | "menace"
                    | "hexproof"
                    | "shroud"
                    | "indestructible"
            );
            if !is_pre_v6 {
                v6_distinct += 1;
            }
        }
        self.v6_keywords_distinct = v6_distinct;
        self.s01_keywords_distinct = self.s01_keyword_counts.len();
        self.s01_keywords_covered_of_40 = self.s01_keyword_counts.len();
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize)]
struct SnapshotSpecialState {
    object_kind_counts: BTreeMap<String, usize>,
    copied_objects: usize,
    copied_token_forms: usize,
    registered_copies: usize,
    sba_pending_synthetic_objects: usize,
    world_objects: usize,
    active_world_permanents: usize,
    battle_protector_objects: usize,
    defense_counter_objects: usize,
    total_defense_counters: u64,
    siege_mode_objects: usize,
    saga_final_chapter_objects: usize,
    lore_counter_objects: usize,
    total_lore_counters: u64,
    transformed_objects: usize,
    chosen_color_objects: usize,
    chosen_creature_type_objects: usize,
    chosen_player_objects: usize,
    chosen_opponent_objects: usize,
    phased_out_objects: usize,
}

fn collect_snapshot_special_state(
    state: &State,
    catalog: Option<&Catalog>,
) -> (
    SnapshotSpecialState,
    Option<SchemaV6CoverageSummary>,
    Vec<String>,
    Vec<String>,
) {
    let players_len = state.players().len();
    let mut special = SnapshotSpecialState::default();
    let mut coverage = catalog.map(|_| SchemaV6CoverageSummary::default());
    let mut ref_violations = Vec::new();
    let mut missing_defs = Vec::new();
    let mut missing_def_set = BTreeSet::new();

    for card in state.cards() {
        let obj_ref = card.reference();
        *special
            .object_kind_counts
            .entry(object_kind_wire_name(card.kind).to_owned())
            .or_default() += 1;

        match card.kind {
            ObjectKind::Card => {
                if card.physical.is_none() {
                    ref_violations.push(format!(
                        "ObjectKind::Card {} missing physical card identity",
                        card.public_ref
                    ));
                }
            }
            ObjectKind::Token | ObjectKind::Copy => {
                if card.physical.is_some() {
                    ref_violations.push(format!(
                        "synthetic object {} ({}) unexpectedly carries physical identity",
                        card.public_ref,
                        object_kind_wire_name(card.kind)
                    ));
                }
                if card.kind.is_copy() {
                    special.copied_objects += 1;
                }
                if card.kind.ceases_in_zone(card.zone) {
                    special.sba_pending_synthetic_objects += 1;
                }
            }
        }

        if state.copied_token_form(obj_ref).is_some() {
            special.copied_token_forms += 1;
        }
        if state.registered_copy(obj_ref).ok().flatten().is_some() {
            special.registered_copies += 1;
        }
        if card.phased_out {
            special.phased_out_objects += 1;
        }
        if card.transformed_timestamp().is_some() {
            special.transformed_objects += 1;
        }

        let def_opt = catalog.and_then(|cat| {
            let def = cat.card(&card.definition);
            if def.is_none() && missing_def_set.insert(card.definition.clone()) {
                missing_defs.push(card.definition.clone());
            }
            def
        });
        if let (Some(cov), Some(def)) = (coverage.as_mut(), def_opt) {
            cov.record_card(def, 1);
        }

        let has_world_stamp = card.world_supertype_timestamp().is_some();
        let is_world = has_world_stamp || def_opt.is_some_and(|def| def.world);
        if has_world_stamp {
            special.world_objects += 1;
        }
        if is_world && card.zone == Zone::Battlefield && !card.phased_out {
            special.active_world_permanents += 1;
        }

        if let Some(protector) = card.battle_protector {
            special.battle_protector_objects += 1;
            if usize::from(protector.0) >= players_len {
                ref_violations.push(format!(
                    "object {} battle_protector seat {} out of range ({players_len})",
                    card.public_ref, protector.0
                ));
            }
        }
        if let Some(defense) = card.counters.get("defense").copied().filter(|&n| n > 0) {
            special.defense_counter_objects += 1;
            special.total_defense_counters = special
                .total_defense_counters
                .saturating_add(u64::from(defense));
        }
        if state.chosen_siege_mode(obj_ref).is_some() {
            special.siege_mode_objects += 1;
        }

        if let Some(final_chapter) = card.saga_final_chapter() {
            special.saga_final_chapter_objects += 1;
            if final_chapter == 0 {
                ref_violations.push(format!(
                    "object {} has invalid saga_final_chapter=0",
                    card.public_ref
                ));
            }
        }
        if let Some(lore) = card.counters.get("lore").copied().filter(|&n| n > 0) {
            special.lore_counter_objects += 1;
            special.total_lore_counters =
                special.total_lore_counters.saturating_add(u64::from(lore));
        }

        if state.chosen_color(obj_ref).is_some() {
            special.chosen_color_objects += 1;
        }
        if state.chosen_creature_type(obj_ref).is_some() {
            special.chosen_creature_type_objects += 1;
        }
        if let Some(chosen_player) = state.chosen_player(obj_ref) {
            special.chosen_player_objects += 1;
            if usize::from(chosen_player.0) >= players_len {
                ref_violations.push(format!(
                    "object {} chosen_player seat {} out of range ({players_len})",
                    card.public_ref, chosen_player.0
                ));
            }
        }
        if let Some(chosen_opponent) = state.chosen_opponent(obj_ref) {
            special.chosen_opponent_objects += 1;
            if usize::from(chosen_opponent.0) >= players_len {
                ref_violations.push(format!(
                    "object {} chosen_opponent seat {} out of range ({players_len})",
                    card.public_ref, chosen_opponent.0
                ));
            }
        }
    }

    (special, coverage, ref_violations, missing_defs)
}

const KNOWN_PROMPT_KINDS: &[&str] = &[
    "priority",
    "mulligan.declare",
    "mulligan.bottom",
    "trigger.order",
    "semantic.choice",
    "semantic.search",
    "native.choice",
];

const FORBIDDEN_RAW_CAPTURE_KEYS: &[&str] = &[
    "incarnation",
    "physical",
    "manifest_arrival",
    "source_continuity",
    "phasing_record",
    "world_supertype_timestamp",
    "transformed_timestamp",
    "saga_final_chapter",
    "copied_token_form",
    "registered_copy",
];

// ---------------------------------------------------------------------------
// Privacy audit & save/reopen round-trip helpers
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
struct PrivacyAudit {
    ok: bool,
    viewers_checked: usize,
    violations: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
struct SaveRoundtripReport {
    ok: bool,
    before_sha256: String,
    after_sha256: String,
    revision_match: bool,
    turn_match: bool,
    result_match: bool,
    spectator_view_match: bool,
    privacy_audit: PrivacyAudit,
    violations: Vec<String>,
}

fn has_leaked_key(value: &Value, key_name: &str, path: &str, out: &mut Vec<String>) {
    match value {
        Value::Object(map) => {
            if map.contains_key(key_name) {
                out.push(format!("leaked raw field {key_name:?} at {path}"));
            }
            for (k, v) in map {
                let child = format!("{path}.{k}");
                has_leaked_key(v, key_name, &child, out);
            }
        }
        Value::Array(items) => {
            for (i, v) in items.iter().enumerate() {
                let child = format!("{path}[{i}]");
                has_leaked_key(v, key_name, &child, out);
            }
        }
        _ => {}
    }
}

fn audit_observation_capture(
    capture: &Value,
    viewer: Viewer,
    expected_owner: Option<SeatId>,
    seat_labels: &[String],
) -> Vec<String> {
    let mut violations = Vec::new();
    let viewer_name = match viewer {
        Viewer::Spectator => "spectator".to_owned(),
        Viewer::Seat(seat) => format!("seat:{}", seat.0),
    };

    for leaked_key in FORBIDDEN_RAW_CAPTURE_KEYS {
        has_leaked_key(capture, leaked_key, &viewer_name, &mut violations);
    }

    let own_label = match viewer {
        Viewer::Seat(seat) => seat_labels.get(usize::from(seat.0)).map(String::as_str),
        Viewer::Spectator => None,
    };

    let decision_val = capture
        .get("decision")
        .filter(|decision| !decision.is_null());
    let has_decision = decision_val.is_some();
    match viewer {
        Viewer::Spectator if has_decision => {
            violations.push("spectator observation exposed a non-null decision".to_owned());
        }
        Viewer::Seat(seat) if has_decision && expected_owner != Some(seat) => {
            violations.push(format!(
                "seat {} received a decision owned by {expected_owner:?}",
                seat.0
            ));
        }
        _ => {}
    }

    if let Some(decision) = decision_val {
        match decision.as_object() {
            None => violations.push(format!("{viewer_name}: decision must be an object")),
            Some(map) => {
                if let Some(kind_val) = map.get("kind") {
                    match kind_val.as_str() {
                        Some(kind) if KNOWN_PROMPT_KINDS.contains(&kind) => {}
                        Some(other) => violations.push(format!(
                            "{viewer_name}: unrecognized prompt family kind {other:?}"
                        )),
                        None => violations
                            .push(format!("{viewer_name}: decision.kind must be a string")),
                    }
                }
                if let Some(actor_val) = map.get("actor") {
                    if let Some(expected_label) = own_label {
                        if actor_val.as_str() != Some(expected_label) {
                            violations.push(format!(
                                "{viewer_name}: decision.actor {actor_val} != owner {expected_label:?}"
                            ));
                        }
                    }
                }
                if let Some(allow_val) = map.get("allow") {
                    match allow_val.as_array() {
                        Some(items)
                            if items
                                .iter()
                                .all(|item| item.as_str().is_some_and(|s| !s.is_empty())) => {}
                        _ => violations.push(format!(
                            "{viewer_name}: decision.allow must be an array of nonempty strings"
                        )),
                    }
                }
                if let Some(actions_val) = map.get("legal_actions") {
                    match actions_val.as_array() {
                        Some(actions) => {
                            for (idx, action) in actions.iter().enumerate() {
                                let Some(action_obj) = action.as_object() else {
                                    violations.push(format!(
                                        "{viewer_name}: legal_actions[{idx}] must be an object"
                                    ));
                                    continue;
                                };
                                if action_obj.get("id").and_then(Value::as_str).is_none()
                                    || action_obj.get("action").and_then(Value::as_str).is_none()
                                {
                                    violations.push(format!(
                                        "{viewer_name}: legal_actions[{idx}] missing string id/action"
                                    ));
                                }
                                if let Some(form) = action_obj.get("form") {
                                    if !form.get("fields").is_some_and(Value::is_array) {
                                        violations.push(format!(
                                            "{viewer_name}: legal_actions[{idx}].form missing fields array"
                                        ));
                                    }
                                }
                            }
                        }
                        None => violations.push(format!(
                            "{viewer_name}: decision.legal_actions must be an array"
                        )),
                    }
                }
                if let Some(ctx_val) = map.get("ctx") {
                    if !ctx_val.is_object() {
                        violations.push(format!("{viewer_name}: decision.ctx must be an object"));
                    }
                }
            }
        }
    }

    let Some(players) = capture
        .get("state")
        .and_then(|state| state.get("players"))
        .and_then(Value::as_object)
    else {
        violations.push(format!("{viewer_name}: missing state.players object"));
        return violations;
    };

    let known_labels: BTreeSet<&str> = seat_labels.iter().map(String::as_str).collect();
    let check_card_zone = |zone_name: &str,
                           player_label: &str,
                           cards: Option<&Vec<Value>>,
                           out: &mut Vec<String>| {
        let Some(cards) = cards else {
            return;
        };
        for (idx, card) in cards.iter().enumerate() {
            if let Some(protector) = card.get("protect") {
                match protector.as_str() {
                    Some(seat_label) if known_labels.contains(seat_label) => {}
                    _ => out.push(format!(
                        "{viewer_name}: {player_label}.{zone_name}[{idx}] has invalid battle protector {protector}"
                    )),
                }
            }
        }
    };

    for (label, player) in players {
        let hand_n = player.get("hand_n").and_then(Value::as_u64).unwrap_or(0) as usize;
        let lib_n = player.get("lib_n").and_then(Value::as_u64).unwrap_or(0) as usize;

        if own_label == Some(label.as_str()) {
            let eliminated = player.get("in").and_then(Value::as_u64) == Some(0);
            if eliminated {
                if player.get("hand").is_some() {
                    violations.push(format!(
                        "{viewer_name}: eliminated seat {label} leaked private hand"
                    ));
                }
            } else {
                match player.get("hand").and_then(Value::as_array) {
                    Some(hand) if hand.len() != hand_n => {
                        violations.push(format!(
                            "{viewer_name}: own hand length ({}) != hand_n ({hand_n})",
                            hand.len()
                        ));
                    }
                    None => {
                        violations.push(format!(
                            "{viewer_name}: own observation missing hand array for {label}"
                        ));
                    }
                    _ => {}
                }
            }
        } else if player.get("hand").is_some() {
            violations.push(format!(
                "{viewer_name}: private hand leaked for seat {label}"
            ));
        }

        if let Some(known_hand) = player.get("known_hand").and_then(Value::as_array) {
            if known_hand.len() > hand_n {
                violations.push(format!(
                    "{viewer_name}: known_hand ({}) exceeds hand_n ({hand_n}) for {label}",
                    known_hand.len()
                ));
            }
        }

        if let Some(known_top) = player.get("known_top").and_then(Value::as_array) {
            if known_top.len() > lib_n {
                violations.push(format!(
                    "{viewer_name}: known_top ({}) exceeds lib_n ({lib_n}) for {label}",
                    known_top.len()
                ));
            }
        }

        for zone_name in ["bf", "gy", "ex", "cmd", "hand", "known_hand", "known_top"] {
            check_card_zone(
                zone_name,
                label,
                player.get(zone_name).and_then(Value::as_array),
                &mut violations,
            );
        }
    }

    if let Some(stack) = capture
        .get("state")
        .and_then(|state| state.get("stack"))
        .and_then(Value::as_array)
    {
        for (idx, item) in stack.iter().enumerate() {
            let Some(item_obj) = item.as_object() else {
                violations.push(format!(
                    "{viewer_name}: state.stack[{idx}] must be an object"
                ));
                continue;
            };
            if item_obj.get("id").and_then(Value::as_str).is_none()
                || item_obj.get("kind").and_then(Value::as_str).is_none()
            {
                violations.push(format!(
                    "{viewer_name}: state.stack[{idx}] missing string id/kind"
                ));
            }
            if let Some(ctl) = item_obj.get("ctl").and_then(Value::as_str) {
                if !known_labels.contains(ctl) {
                    violations.push(format!(
                        "{viewer_name}: state.stack[{idx}] has unknown controller {ctl:?}"
                    ));
                }
            }
        }
    }

    violations
}

fn audit_game_privacy(game: &Game) -> PrivacyAudit {
    let mut violations = Vec::new();
    let mut viewers_checked = 0usize;
    let owner = game.decision_owner();

    let (seat_labels, spectator_capture) = match observe_browser(game, Viewer::Spectator) {
        Ok((view, capture)) => {
            viewers_checked += 1;
            let mut ordered: Vec<(u16, String)> = view
                .players
                .iter()
                .map(|p| (p.seat.0, p.label.clone()))
                .collect();
            ordered.sort_by_key(|(seat, _)| *seat);
            let labels = ordered
                .into_iter()
                .map(|(_, label)| label)
                .collect::<Vec<_>>();
            (labels, capture)
        }
        Err(error) => {
            violations.push(format!("spectator observe failed: {error}"));
            return PrivacyAudit {
                ok: false,
                viewers_checked,
                violations,
            };
        }
    };

    violations.extend(audit_observation_capture(
        &spectator_capture,
        Viewer::Spectator,
        owner,
        &seat_labels,
    ));

    for index in 0..seat_labels.len() {
        let viewer = Viewer::Seat(SeatId(index as u16));
        match observe_browser(game, viewer) {
            Ok((_, capture)) => {
                viewers_checked += 1;
                violations.extend(audit_observation_capture(
                    &capture,
                    viewer,
                    owner,
                    &seat_labels,
                ));
            }
            Err(error) => violations.push(format!("seat {index} observe failed: {error}")),
        }
    }

    match game.event_page(Viewer::Spectator, 0, 50, false, None) {
        Ok(page) => match serde_json::to_value(&page) {
            Ok(val) => {
                if let Some(events) = val.get("events").and_then(Value::as_array) {
                    for event in events {
                        if event.get("private").and_then(Value::as_bool) == Some(true) {
                            violations
                                .push("spectator event_page leaked a private event".to_owned());
                        }
                    }
                }
            }
            Err(error) => {
                violations.push(format!("spectator event_page serialize failed: {error}"))
            }
        },
        Err(error) => violations.push(format!("spectator event_page failed: {error}")),
    }

    PrivacyAudit {
        ok: violations.is_empty(),
        viewers_checked,
        violations,
    }
}

fn verify_save_roundtrip(
    game: &Game,
    catalog: &Arc<Catalog>,
) -> Result<SaveRoundtripReport, String> {
    let before_snap = game.snapshot();
    let before_anchor = before_snap.timeline_anchor();
    let before_bytes = serde_json::to_vec(&before_snap).map_err(|error| error.to_string())?;
    let before_sha256 = hash_serializable(&before_snap)?;
    let (_, before_spectator) =
        observe_browser(game, Viewer::Spectator).map_err(|error| error.to_string())?;

    let reopened: Snapshot = serde_json::from_slice(&before_bytes)
        .map_err(|error| format!("snapshot decode failed: {error}"))?;
    let restored = restore_game(catalog, reopened)
        .map_err(|error| format!("snapshot restore failed: {error}"))?;

    let after_snap = restored.snapshot();
    let after_anchor = after_snap.timeline_anchor();
    let after_sha256 = hash_serializable(&after_snap)?;
    let (_, after_spectator) =
        observe_browser(&restored, Viewer::Spectator).map_err(|error| error.to_string())?;
    let privacy_audit = audit_game_privacy(&restored);

    let mut violations = Vec::new();
    if before_sha256 != after_sha256 {
        violations.push(format!(
            "snapshot hash changed across save/reopen: {before_sha256} != {after_sha256}"
        ));
    }
    let revision_match = before_anchor.revision == after_anchor.revision;
    if !revision_match {
        violations.push(format!(
            "revision changed across save/reopen: {} != {}",
            before_anchor.revision, after_anchor.revision
        ));
    }
    let turn_match = before_anchor.turn == after_anchor.turn;
    if !turn_match {
        violations.push("turn state changed across save/reopen".to_owned());
    }
    let result_match = before_anchor.result == after_anchor.result;
    if !result_match {
        violations.push("game result changed across save/reopen".to_owned());
    }
    let spectator_view_match = before_spectator == after_spectator;
    if !spectator_view_match {
        violations.push("spectator view changed across save/reopen".to_owned());
    }
    if !privacy_audit.ok {
        violations.push("restored game failed privacy audit".to_owned());
    }

    Ok(SaveRoundtripReport {
        ok: violations.is_empty(),
        before_sha256,
        after_sha256,
        revision_match,
        turn_match,
        result_match,
        spectator_view_match,
        privacy_audit,
        violations,
    })
}

// ---------------------------------------------------------------------------
// Subcommand: admit-deck
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
enum AdmitFormat {
    Commander,
    Duel,
    Pod,
    Constructed,
    Traditional,
}

impl AdmitFormat {
    fn parse(raw: &str) -> Result<Self, String> {
        match raw {
            "commander" => Ok(Self::Commander),
            "duel" => Ok(Self::Duel),
            "pod" => Ok(Self::Pod),
            "constructed" => Ok(Self::Constructed),
            "traditional" => Ok(Self::Traditional),
            _ => {
                Err("--format must be commander, duel, pod, constructed or traditional".to_owned())
            }
        }
    }

    fn is_commander_family(self) -> bool {
        matches!(self, Self::Commander | Self::Duel | Self::Pod)
    }

    fn expected_seats(self) -> Option<usize> {
        match self {
            Self::Pod => Some(4),
            _ => None,
        }
    }
}

struct AdmitDeckOptions {
    artifact: PathBuf,
    review_profile: CapabilityProfile,
    format: Option<AdmitFormat>,
    decks: Vec<String>,
    registrations: Vec<String>,
    decklists: Vec<PathBuf>,
}

fn parse_admit_deck(arguments: impl Iterator<Item = String>) -> Result<AdmitDeckOptions, String> {
    let mut parsed = parse_subcommand_args(arguments, &[])?;
    let artifact = PathBuf::from(take_required(&mut parsed.singles, "--artifact")?);
    let review_profile = parsed
        .singles
        .remove("--review-profile")
        .map(|raw| parse_profile_name(&raw))
        .transpose()?
        .unwrap_or_default();
    let format = parsed
        .singles
        .remove("--format")
        .map(|raw| AdmitFormat::parse(&raw))
        .transpose()?;
    if !parsed.labels.is_empty() {
        return Err("--label is unavailable for admit-deck".to_owned());
    }
    if let Some((flag, _)) = parsed.singles.first_key_value() {
        return Err(format!("{flag} is unavailable for admit-deck"));
    }
    if parsed.decks.is_empty() && parsed.registrations.is_empty() && parsed.decklists.is_empty() {
        return Err(
            "admit-deck requires at least one --deck, --registration, or --decklist".to_owned(),
        );
    }
    Ok(AdmitDeckOptions {
        artifact,
        review_profile,
        format,
        decks: parsed.decks,
        registrations: parsed.registrations,
        decklists: parsed.decklists,
    })
}

#[derive(Clone, Debug, Serialize)]
struct DeckCardIssue {
    card: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    quantity: usize,
    reason: String,
}

#[derive(Clone, Debug, Serialize)]
struct DuplicateViolation {
    card_name: String,
    count: usize,
    limit: usize,
}

#[derive(Clone, Debug, Serialize)]
struct DeckAdmissionRow {
    name: String,
    mode: &'static str,
    admitted: bool,
    total_cards: usize,
    expected_cards: &'static str,
    commander_count: usize,
    missing_count: usize,
    blocked_count: usize,
    missing_cards: Vec<DeckCardIssue>,
    blocked_cards: Vec<DeckCardIssue>,
    off_color_cards: Vec<DeckCardIssue>,
    duplicate_violations: Vec<DuplicateViolation>,
    commander_issues: Vec<String>,
    issues: Vec<String>,
    v6_coverage: SchemaV6CoverageSummary,
}

struct DeckSpec {
    name: String,
    commander_mode: bool,
    commanders: Vec<String>,
    pairing: Option<CommanderPairingKind>,
    main: Vec<(String, usize)>,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum DecklistFile {
    List(Vec<DecklistObject>),
    Bundle {
        #[serde(alias = "players")]
        decks: Vec<DecklistObject>,
    },
    Single(DecklistObject),
}

#[derive(Deserialize)]
struct DecklistObject {
    #[serde(default)]
    name: Option<String>,
    #[serde(default)]
    scope: Option<String>,
    #[serde(default)]
    commander: Option<String>,
    #[serde(default)]
    commanders: Vec<String>,
    #[serde(default)]
    commander_pairing: Option<CommanderPairingKind>,
    #[serde(default)]
    main: Vec<DeckEntry>,
    #[serde(default)]
    entries: Vec<RegisteredDeckEntry>,
}

fn load_decklist_file(path: &Path, default_commander: bool) -> Result<Vec<DeckSpec>, String> {
    let parsed: DecklistFile = read_json(path)?;
    let objects = match parsed {
        DecklistFile::List(items) => items,
        DecklistFile::Bundle { decks } => decks,
        DecklistFile::Single(item) => vec![item],
    };
    if objects.is_empty() {
        return Err(format!("decklist {} contains no decks", path.display()));
    }
    let fallback_name = path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("deck")
        .to_owned();
    let mut specs = Vec::with_capacity(objects.len());
    for (idx, obj) in objects.into_iter().enumerate() {
        let name = obj
            .name
            .filter(|s| !s.trim().is_empty())
            .unwrap_or_else(|| format!("{fallback_name}-{idx}"));
        let commander_mode = match obj.scope.as_deref() {
            Some("commander") => true,
            Some("traditional" | "constructed" | "constructed_private") => false,
            Some(other) => {
                return Err(format!(
                    "unknown decklist scope {other:?} in {}",
                    path.display()
                ));
            }
            None => {
                if obj.commander.is_some() || !obj.commanders.is_empty() {
                    true
                } else {
                    default_commander
                }
            }
        };
        let mut commanders = obj.commanders;
        if let Some(c) = obj.commander {
            commanders.insert(0, c);
        }
        let mut main = Vec::new();
        if !obj.entries.is_empty() {
            for entry in obj.entries {
                match entry.role {
                    RegistrationRole::Commander { .. } => {
                        commanders.push(entry.card);
                    }
                    RegistrationRole::Main => {
                        main.push((entry.card, usize::from(entry.quantity)));
                    }
                }
            }
        } else {
            for entry in obj.main {
                main.push((entry.card, usize::from(entry.quantity)));
            }
        }
        specs.push(DeckSpec {
            name,
            commander_mode,
            commanders,
            pairing: obj.commander_pairing,
            main,
        });
    }
    Ok(specs)
}

fn card_commander_permissions(card: &CardDefinition) -> impl Iterator<Item = &CommanderPermission> {
    card.abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CommanderPermission { permission } => Some(permission),
            _ => None,
        })
}

fn check_commander_pair_admit(
    first: &CardDefinition,
    second: &CardDefinition,
    declared: Option<CommanderPairingKind>,
) -> Result<(), String> {
    use CommanderPairingKind as Kind;

    let legendary_creature =
        |card: &CardDefinition| card.legendary && card.has_type(CardType::Creature);
    let mut matches = Vec::new();
    for (speaker, receiver) in [(first, second), (second, first)] {
        for permission in card_commander_permissions(speaker) {
            let CommanderPermission::Pairing { pairing, .. } = permission else {
                continue;
            };
            let allows = match pairing {
                Kind::ChooseABackground => {
                    receiver.has_type(CardType::Enchantment)
                        && receiver.subtypes.iter().any(|name| name == "background")
                }
                Kind::DoctorsCompanion => {
                    legendary_creature(speaker)
                        && legendary_creature(receiver)
                        && receiver.subtypes.len() == 2
                        && receiver.subtypes.iter().any(|name| name == "doctor")
                        && receiver.subtypes.iter().any(|name| name == "time lord")
                }
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    for left in card_commander_permissions(first) {
        let CommanderPermission::Pairing {
            pairing,
            partner_name,
        } = left
        else {
            continue;
        };
        for right in card_commander_permissions(second) {
            let CommanderPermission::Pairing {
                pairing: matching,
                partner_name: reciprocal,
            } = right
            else {
                continue;
            };
            if pairing != matching {
                continue;
            }
            let allows = match pairing {
                Kind::Partner => legendary_creature(first) && legendary_creature(second),
                Kind::PartnerWith => {
                    legendary_creature(first)
                        && legendary_creature(second)
                        && partner_name
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&second.name))
                        && reciprocal
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&first.name))
                }
                Kind::CharacterSelect
                | Kind::FatherAndSon
                | Kind::FriendsForever
                | Kind::Survivors => true,
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    let count = matches
        .into_iter()
        .filter(|candidate| declared.is_none_or(|kind| kind == *candidate))
        .count();
    if count != 1 {
        return Err("commander pair lacks a unique authenticated setup permission".to_owned());
    }
    Ok(())
}

fn validate_card_schema_features(
    catalog: &Catalog,
    card: &CardDefinition,
    quantity: usize,
    blocked_count: &mut usize,
    blocked_cards: &mut Vec<DeckCardIssue>,
) {
    let schema_version = catalog.schema_version();
    let mut reason: Option<String> = None;
    if card.snow && schema_version < 5 {
        reason = Some(format!(
            "Snow card requires schema >= 5 (pack schema {schema_version})"
        ));
    } else if card.world && (schema_version < 6 || card.card_types != [CardType::Enchantment]) {
        reason = Some(format!(
            "World card requires schema-v6 Enchantment (pack schema {schema_version})"
        ));
    } else if card.has_type(CardType::Kindred) && schema_version < 6 {
        reason = Some(format!(
            "Kindred card requires schema-v6 (pack schema {schema_version})"
        ));
    } else if (card.has_type(CardType::Battle) || card.has_type(CardType::Planeswalker))
        && schema_version < 6
    {
        reason = Some(format!(
            "Battle/Planeswalker card requires schema-v6 (pack schema {schema_version})"
        ));
    } else if is_saga_definition(card)
        && (schema_version < 6 || !card.has_type(CardType::Enchantment))
    {
        reason = Some(format!(
            "Saga card requires schema-v6 Enchantment (pack schema {schema_version})"
        ));
    } else if schema_version < 6 && card.keywords.iter().copied().any(Keyword::requires_v6) {
        let v6_kw: Vec<&str> = card
            .keywords
            .iter()
            .copied()
            .filter(|kw| kw.requires_v6())
            .map(keyword_wire_name)
            .collect();
        reason = Some(format!(
            "schema-v6 keyword(s) {} require pack schema >= 6 (got {schema_version})",
            v6_kw.join(", ")
        ));
    }
    if let Some(reason) = reason {
        *blocked_count += quantity;
        blocked_cards.push(DeckCardIssue {
            card: card.id.clone(),
            name: Some(card.name.clone()),
            quantity,
            reason,
        });
    }
}

fn card_has_changeling(card: &CardDefinition) -> bool {
    card.keywords.contains(&Keyword::Changeling)
        || card.abilities.iter().any(|ability| match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                modifier.all_creature_types
                    && matches!(
                        modifier.base.recipients,
                        RecipientBinding::SourceAllZones { .. }
                    )
            }
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().any(|modifier| {
                    modifier.all_creature_types
                        && matches!(
                            modifier.base.recipients,
                            RecipientBinding::SourceAllZones { .. }
                        )
                })
            }
            _ => false,
        })
}

fn validate_admitted_deck(catalog: &Catalog, spec: &DeckSpec) -> DeckAdmissionRow {
    let mut missing_cards = Vec::new();
    let mut blocked_cards = Vec::new();
    let mut off_color_cards = Vec::new();
    let mut duplicate_violations = Vec::new();
    let mut commander_issues = Vec::new();
    let mut issues = Vec::new();
    let mut v6_coverage = SchemaV6CoverageSummary::default();

    let mut missing_count = 0usize;
    let mut blocked_count = 0usize;
    let mut total_cards = 0usize;

    let mut allowed_colors: BTreeSet<ManaColor> = BTreeSet::new();
    let mut resolved_commanders: Vec<&CardDefinition> = Vec::new();

    if spec.commander_mode {
        if spec.commanders.is_empty() || spec.commanders.len() > 2 {
            commander_issues.push(format!(
                "expected 1 or 2 commanders, got {}",
                spec.commanders.len()
            ));
        }
        for id in &spec.commanders {
            total_cards += 1;
            match catalog.card(id) {
                None => {
                    missing_count += 1;
                    missing_cards.push(DeckCardIssue {
                        card: id.clone(),
                        name: None,
                        quantity: 1,
                        reason: "commander absent from compiled pack".to_owned(),
                    });
                }
                Some(card) => {
                    v6_coverage.record_card(card, 1);
                    if card.token || !card.source.commander_legal {
                        blocked_count += 1;
                        blocked_cards.push(DeckCardIssue {
                            card: id.clone(),
                            name: Some(card.name.clone()),
                            quantity: 1,
                            reason: if card.token {
                                "token cannot be used as commander".to_owned()
                            } else {
                                "commander is not marked commander_legal".to_owned()
                            },
                        });
                    } else if !card.legendary {
                        commander_issues.push(format!("commander {} is not legendary", card.name));
                    }
                    validate_card_schema_features(
                        catalog,
                        card,
                        1,
                        &mut blocked_count,
                        &mut blocked_cards,
                    );
                    for color in &card.color_identity {
                        allowed_colors.insert(*color);
                    }
                    resolved_commanders.push(card);
                }
            }
        }
        match resolved_commanders.as_slice() {
            [commander] => {
                if spec.pairing.is_some() {
                    commander_issues
                        .push("single commander cannot specify commander_pairing".to_owned());
                }
                let eligible = commander.has_type(CardType::Creature)
                    || card_commander_permissions(commander)
                        .any(|p| *p == CommanderPermission::MayBeCommander);
                if !eligible {
                    commander_issues.push(format!(
                        "{} is not a creature and lacks MayBeCommander permission",
                        commander.name
                    ));
                }
            }
            [first, second] => {
                if first.id == second.id {
                    commander_issues.push("duplicate commander card".to_owned());
                } else if let Err(error) = check_commander_pair_admit(first, second, spec.pairing) {
                    commander_issues.push(error);
                }
            }
            _ => {}
        }
    } else if !spec.commanders.is_empty() {
        commander_issues
            .push("traditional/constructed deck cannot designate commanders".to_owned());
    }

    let designated_grants: Vec<ConstructionGrant> =
        if spec.commander_mode && resolved_commanders.len() == 1 {
            resolved_commanders[0]
                .designated_construction_grants()
                .collect()
        } else {
            Vec::new()
        };
    let unbounded_maximum = designated_grants.contains(&ConstructionGrant::UnboundedMaximum);
    let allows_shared_spell_color =
        designated_grants.contains(&ConstructionGrant::SharedSpellColor);
    let mut shared_spell_extra_colors: BTreeSet<ManaColor> = BTreeSet::new();
    let mut shared_spell_off_color_cards: Vec<DeckCardIssue> = Vec::new();

    let mut copy_counts = BTreeMap::new();
    let default_copy_limit = if spec.commander_mode { 1 } else { 4 };
    if spec.commander_mode {
        for commander in &resolved_commanders {
            commander.record_deck_copies(&mut copy_counts, 1, 1);
        }
    }

    for (card_id, qty) in &spec.main {
        if *qty == 0 {
            issues.push(format!("card {card_id} has quantity 0"));
            continue;
        }
        total_cards += *qty;
        match catalog.card(card_id) {
            None => {
                missing_count += *qty;
                missing_cards.push(DeckCardIssue {
                    card: card_id.clone(),
                    name: None,
                    quantity: *qty,
                    reason: "card absent from compiled pack".to_owned(),
                });
            }
            Some(card) => {
                v6_coverage.record_card(card, *qty);
                if card.token {
                    blocked_count += *qty;
                    blocked_cards.push(DeckCardIssue {
                        card: card_id.clone(),
                        name: Some(card.name.clone()),
                        quantity: *qty,
                        reason: "token definition cannot appear in a deck".to_owned(),
                    });
                    continue;
                }
                validate_card_schema_features(
                    catalog,
                    card,
                    *qty,
                    &mut blocked_count,
                    &mut blocked_cards,
                );
                if spec.commander_mode && !card.source.commander_legal {
                    blocked_count += *qty;
                    blocked_cards.push(DeckCardIssue {
                        card: card_id.clone(),
                        name: Some(card.name.clone()),
                        quantity: *qty,
                        reason: "card is not commander_legal in this pack".to_owned(),
                    });
                }
                if spec.commander_mode && !resolved_commanders.is_empty() {
                    let extra_colors: Vec<ManaColor> = card
                        .color_identity
                        .iter()
                        .copied()
                        .filter(|color| !allowed_colors.contains(color))
                        .collect();
                    if !extra_colors.is_empty() {
                        let mv = printed_mana_value(card);
                        let permitted_by_grant = designated_grants.iter().copied().any(|grant| {
                            grant.permits_off_color(card, mv)
                                || (grant.allows_changeling_off_color()
                                    && card_has_changeling(card))
                        });
                        if permitted_by_grant {
                            // Authorized by designated commander's construction rule (CR 903.5e).
                        } else if allows_shared_spell_color
                            && (card.has_type(CardType::Instant)
                                || card.has_type(CardType::Sorcery))
                        {
                            shared_spell_extra_colors.extend(extra_colors);
                            shared_spell_off_color_cards.push(DeckCardIssue {
                                card: card_id.clone(),
                                name: Some(card.name.clone()),
                                quantity: *qty,
                                reason:
                                    "instant/sorcery color identity uses more than one extra color"
                                        .to_owned(),
                            });
                        } else {
                            off_color_cards.push(DeckCardIssue {
                                card: card_id.clone(),
                                name: Some(card.name.clone()),
                                quantity: *qty,
                                reason: "card color identity exceeds commander color identity"
                                    .to_owned(),
                            });
                        }
                    }
                }
                card.record_deck_copies(&mut copy_counts, *qty, default_copy_limit);
            }
        }
    }

    if shared_spell_extra_colors.len() > 1 {
        off_color_cards.extend(shared_spell_off_color_cards);
    }

    for (name, (count, limit)) in copy_counts {
        if count > limit {
            duplicate_violations.push(DuplicateViolation {
                card_name: name,
                count,
                limit,
            });
        }
    }

    if spec.commander_mode {
        if unbounded_maximum {
            if total_cards < 100 {
                issues.push(format!(
                    "Commander deck must contain at least 100 cards, got {total_cards}"
                ));
            }
        } else if total_cards != 100 {
            issues.push(format!(
                "Commander deck must contain exactly 100 cards, got {total_cards}"
            ));
        }
    } else if total_cards < 60 {
        issues.push(format!(
            "traditional/constructed deck must contain at least 60 cards, got {total_cards}"
        ));
    }

    let admitted = missing_cards.is_empty()
        && blocked_cards.is_empty()
        && off_color_cards.is_empty()
        && duplicate_violations.is_empty()
        && commander_issues.is_empty()
        && issues.is_empty();

    DeckAdmissionRow {
        name: spec.name.clone(),
        mode: if spec.commander_mode {
            "commander"
        } else {
            "traditional"
        },
        admitted,
        total_cards,
        expected_cards: if spec.commander_mode {
            if unbounded_maximum { ">=100" } else { "100" }
        } else {
            ">=60"
        },
        commander_count: spec.commanders.len(),
        missing_count,
        blocked_count,
        missing_cards,
        blocked_cards,
        off_color_cards,
        duplicate_violations,
        commander_issues,
        issues,
        v6_coverage,
    }
}

fn admit_deck(arguments: impl Iterator<Item = String>) -> Result<ExitCode, String> {
    let options = parse_admit_deck(arguments)?;
    let default_commander = options
        .format
        .map(AdmitFormat::is_commander_family)
        .unwrap_or(true);

    let bytes = fs::read(&options.artifact)
        .map_err(|error| format!("{}: {error}", options.artifact.display()))?;
    let mut stdout = io::stdout().lock();

    let catalog = match load_catalog_for_profile(&bytes, options.review_profile) {
        Ok(catalog) => catalog,
        Err(error) => {
            let diag = diagnose_pack_for_profile(&bytes, options.review_profile).ok();
            write_line(
                &mut stdout,
                &json!({
                    "status": "pack_rejected",
                    "profile": options.review_profile,
                    "detail": error.to_string(),
                    "diagnosis": diag,
                }),
            )?;
            return Ok(ExitCode::from(3));
        }
    };

    let mut specs = Vec::new();
    let mut lookup_errors = Vec::new();

    for name in &options.decks {
        match catalog.decks().iter().find(|deck| deck.name == *name) {
            Some(deck) => specs.push(DeckSpec {
                name: deck.name.clone(),
                commander_mode: true,
                commanders: vec![deck.commander.clone()],
                pairing: None,
                main: deck
                    .main
                    .iter()
                    .map(|e| (e.card.clone(), usize::from(e.quantity)))
                    .collect(),
            }),
            None => lookup_errors.push(format!("compiled pack has no deck named {name:?}")),
        }
    }

    for id in &options.registrations {
        match catalog.registered_deck(id) {
            Some(deck) => {
                let mut commanders = Vec::new();
                let mut main = Vec::new();
                for entry in &deck.entries {
                    match entry.role {
                        RegistrationRole::Commander { .. } => commanders.push(entry.card.clone()),
                        RegistrationRole::Main => {
                            main.push((entry.card.clone(), usize::from(entry.quantity)))
                        }
                    }
                }
                specs.push(DeckSpec {
                    name: deck.name.clone(),
                    commander_mode: deck.scope == RegistrationScope::Commander,
                    commanders,
                    pairing: deck.commander_pairing,
                    main,
                });
            }
            None => lookup_errors.push(format!("compiled pack has no registration {id:?}")),
        }
    }

    for path in &options.decklists {
        specs.extend(load_decklist_file(path, default_commander)?);
    }

    let mut seat_errors = lookup_errors;
    if let Some(expected_seats) = options.format.and_then(AdmitFormat::expected_seats) {
        if specs.len() != expected_seats {
            seat_errors.push(format!(
                "format {:?} requires exactly {expected_seats} seats, got {}",
                options.format.unwrap(),
                specs.len()
            ));
        }
    }

    let seats: Vec<DeckAdmissionRow> = specs
        .iter()
        .map(|spec| validate_admitted_deck(&catalog, spec))
        .collect();
    let mut aggregate_v6_coverage = SchemaV6CoverageSummary::default();
    for seat in &seats {
        aggregate_v6_coverage.merge(&seat.v6_coverage);
    }
    let seats_admitted = seats.iter().filter(|row| row.admitted).count();
    let seats_rejected = seats.len() - seats_admitted;
    let missing_total: usize = seats.iter().map(|row| row.missing_count).sum();
    let blocked_total: usize = seats.iter().map(|row| row.blocked_count).sum();
    let all_ok = seat_errors.is_empty() && seats_rejected == 0 && !seats.is_empty();

    write_line(
        &mut stdout,
        &json!({
            "status": if all_ok { "decks_admitted" } else { "decks_rejected" },
            "catalog_fingerprint": catalog.fingerprint(),
            "schema_version": catalog.schema_version(),
            "profile": options.review_profile,
            "total_seats": seats.len(),
            "seats_admitted": seats_admitted,
            "seats_rejected": seats_rejected,
            "missing_total": missing_total,
            "blocked_total": blocked_total,
            "v6_coverage": aggregate_v6_coverage,
            "errors": seat_errors,
            "seats": seats,
        }),
    )?;
    Ok(if all_ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(3)
    })
}

// ---------------------------------------------------------------------------
// Subcommand: replay
// ---------------------------------------------------------------------------

#[derive(Deserialize)]
struct ReplayEnvelope {
    commands: Vec<Command>,
    #[serde(default)]
    initial_snapshot_json: Option<String>,
    #[serde(default)]
    expected_revision: Option<u64>,
    #[serde(default)]
    expected_events: Option<usize>,
    #[serde(default)]
    expected_state_sha256: Option<String>,
    #[serde(default)]
    expected_result: Option<GameResult>,
    #[serde(default)]
    catalog_fingerprint: Option<String>,
}

struct ReplayInput {
    commands: Vec<Command>,
    initial_snapshot: Option<Snapshot>,
    expected_revision: Option<u64>,
    expected_events: Option<usize>,
    expected_hash: Option<String>,
    expected_result: Option<GameResult>,
    expected_fingerprint: Option<String>,
}

fn load_replay_input(path: &Path) -> Result<ReplayInput, String> {
    let raw: Value = read_json(path)?;
    if raw.is_array() {
        let commands: Vec<Command> =
            serde_json::from_value(raw).map_err(|error| format!("{}: {error}", path.display()))?;
        return Ok(ReplayInput {
            commands,
            initial_snapshot: None,
            expected_revision: None,
            expected_events: None,
            expected_hash: None,
            expected_result: None,
            expected_fingerprint: None,
        });
    }
    let env: ReplayEnvelope =
        serde_json::from_value(raw).map_err(|error| format!("{}: {error}", path.display()))?;
    let initial_snapshot = env
        .initial_snapshot_json
        .map(|s| serde_json::from_str::<Snapshot>(&s))
        .transpose()
        .map_err(|error| format!("{}: invalid initial_snapshot_json: {error}", path.display()))?;
    Ok(ReplayInput {
        commands: env.commands,
        initial_snapshot,
        expected_revision: env.expected_revision,
        expected_events: env.expected_events,
        expected_hash: env.expected_state_sha256,
        expected_result: env.expected_result,
        expected_fingerprint: env.catalog_fingerprint,
    })
}

#[derive(Serialize)]
struct VerificationCheck {
    name: &'static str,
    ok: bool,
    detail: String,
}

fn build_fresh_source(
    parsed: &mut ParsedSubcommandArgs,
    default_format: Option<Format>,
) -> Result<Source, String> {
    let format = match parsed.singles.remove("--format") {
        Some(raw) => match raw.as_str() {
            "duel" => Format::Duel,
            "pod" => Format::Pod,
            "constructed" => Format::Constructed,
            _ => return Err("--format must be duel, pod or constructed".to_owned()),
        },
        None => default_format.ok_or_else(|| "--format is required".to_owned())?,
    };
    let seat_count = if !parsed.registrations.is_empty() {
        parsed.registrations.len()
    } else {
        parsed.decks.len()
    };
    if !parsed.decks.is_empty() && !parsed.registrations.is_empty() {
        return Err("--deck and --registration cannot be combined".to_owned());
    }
    if seat_count < 2 || seat_count > 6 {
        return Err(
            "supply between 2 and 6 --deck or --registration entries in seat order".to_owned(),
        );
    }
    if matches!(format, Format::Constructed) && (!parsed.decks.is_empty() || seat_count != 2) {
        return Err("constructed requires exactly 2 --registration IDs in seat order".to_owned());
    }
    if !parsed.labels.is_empty() {
        if parsed.labels.len() != seat_count {
            return Err("--label count must match seat count".to_owned());
        }
        let mut unique = BTreeSet::new();
        if parsed
            .labels
            .iter()
            .any(|label| label.trim().is_empty() || !unique.insert(label))
        {
            return Err("--label values must be nonempty and distinct".to_owned());
        }
    }
    let seed = number(&mut parsed.singles, "--seed")?.unwrap_or(1);
    let first = SeatId(number(&mut parsed.singles, "--first")?.unwrap_or(0));
    if usize::from(first.0) >= seat_count {
        return Err("--first is outside this seat count".to_owned());
    }
    let default_life = if matches!(format, Format::Constructed) {
        20
    } else {
        40
    };
    let life = i32::from(number::<u8>(&mut parsed.singles, "--life")?.unwrap_or(default_life));
    match format {
        Format::Constructed if life != 20 => return Err("constructed starts at 20 life".into()),
        Format::Duel if seat_count == 2 && !matches!(life, 20 | 40) => {
            return Err("duels permit 20 or 40 starting life".into());
        }
        _ if seat_count > 2 && life != 40 => {
            return Err("multiplayer games use 40 starting life".into());
        }
        _ => {}
    }
    let review_profile = parsed
        .singles
        .remove("--review-profile")
        .map(|raw| parse_profile_name(&raw))
        .transpose()?
        .unwrap_or_default();
    Ok(Source::Fresh {
        format,
        decks: std::mem::take(&mut parsed.decks),
        registrations: std::mem::take(&mut parsed.registrations),
        labels: std::mem::take(&mut parsed.labels),
        seed,
        first,
        life,
        review_profile,
    })
}

fn replay(arguments: impl Iterator<Item = String>) -> Result<ExitCode, String> {
    let started = Instant::now();
    let mut parsed = parse_subcommand_args(arguments, &["--verify-save", "--verify-visibility"])?;
    let artifact = PathBuf::from(take_required(&mut parsed.singles, "--artifact")?);
    let commands_path = PathBuf::from(take_required(&mut parsed.singles, "--commands")?);
    let verify_save = parsed.flags.contains("--verify-save");
    let verify_visibility = parsed.flags.contains("--verify-visibility");
    let roundtrip_every = number::<usize>(&mut parsed.singles, "--roundtrip-every")?;
    let expected_hash = parsed.singles.remove("--expected-hash");
    let expected_events = number::<usize>(&mut parsed.singles, "--expected-events")?;
    let expected_revision = number::<u64>(&mut parsed.singles, "--expected-revision")?;
    let max_ms = number::<u64>(&mut parsed.singles, "--max-ms")?.unwrap_or(120_000);
    if max_ms == 0 || roundtrip_every == Some(0) {
        return Err("--max-ms and --roundtrip-every must be positive".to_owned());
    }
    if !parsed.decklists.is_empty() {
        return Err("--decklist is unavailable for replay".to_owned());
    }

    let input = load_replay_input(&commands_path)?;
    let resume_path = parsed.singles.remove("--resume").map(PathBuf::from);
    let (review_profile, source_opt, resume_snap) = if let Some(path) = resume_path {
        let (profile, snap) = read_resume_snapshot(&path)?;
        (profile, None, Some(snap))
    } else if parsed.decks.is_empty()
        && parsed.registrations.is_empty()
        && !parsed.singles.contains_key("--format")
        && input.initial_snapshot.is_some()
    {
        let snap = input.initial_snapshot.clone().expect("checked Some");
        let profile = snap.state().config().review_profile;
        (profile, None, Some(snap))
    } else {
        let default_fmt = match parsed.decks.len().max(parsed.registrations.len()) {
            4 => Some(Format::Pod),
            2 => Some(Format::Duel),
            _ => None,
        };
        let src = build_fresh_source(&mut parsed, default_fmt)?;
        let profile = match &src {
            Source::Fresh { review_profile, .. } => *review_profile,
            Source::Resume(_) => unreachable!(),
        };
        (profile, Some(src), None)
    };
    if let Some((flag, _)) = parsed.singles.first_key_value() {
        return Err(format!("{flag} is unavailable for replay"));
    }

    let bytes = fs::read(&artifact).map_err(|error| format!("{}: {error}", artifact.display()))?;
    let catalog = load_catalog_for_profile(&bytes, review_profile)
        .map_err(|error| format!("artifact rejected: {error}"))?;

    let mut checks = Vec::new();
    if let Some(expected_fp) = &input.expected_fingerprint {
        let ok = catalog.fingerprint() == expected_fp;
        checks.push(VerificationCheck {
            name: "catalog_fingerprint",
            ok,
            detail: format!("expected {expected_fp}, got {}", catalog.fingerprint()),
        });
    }

    let mut game = match (resume_snap, source_opt) {
        (Some(snap), _) => restore_game(&catalog, snap).map_err(|error| error.to_string())?,
        (None, Some(src)) => StartingPosition::read_fresh(&catalog, &src)?
            .start(Arc::clone(&catalog), 0)
            .map_err(|error| error.to_string())?,
        _ => {
            return Err(
                "replay requires --resume, fresh setup flags, or initial_snapshot_json".to_owned(),
            );
        }
    };

    let max_time = Duration::from_millis(max_ms);
    let mut accepted = 0usize;
    let mut total_events = 0usize;
    let mut events_hasher = DigestContext::new(&SHA256);
    let mut mid_roundtrips = 0usize;
    let mut mid_roundtrip_failed: Option<String> = None;
    let mut failure: Option<String> = None;
    let mut unused_commands = 0usize;

    for (index, command) in input.commands.iter().enumerate() {
        if started.elapsed() >= max_time {
            failure = Some(format!("timeout after {accepted} commands"));
            break;
        }
        if game.is_over() {
            unused_commands = input.commands.len() - index;
            break;
        }
        match submit_command(&mut game, command) {
            Ok(transition) => {
                accepted += 1;
                total_events += transition.events.len();
                let ev_json =
                    serde_json::to_value(&transition.events).map_err(|error| error.to_string())?;
                let mut canonical = Vec::new();
                write_canonical_json(&ev_json, &mut canonical)
                    .map_err(|error| error.to_string())?;
                events_hasher.update(&canonical);
                events_hasher.update(b"\n");

                if let Some(interval) = roundtrip_every {
                    if accepted % interval == 0 {
                        mid_roundtrips += 1;
                        match verify_save_roundtrip(&game, &catalog) {
                            Ok(report) if report.ok => {}
                            Ok(report) => {
                                mid_roundtrip_failed = Some(format!(
                                    "mid-replay roundtrip failed at command {accepted}: {:?}",
                                    report.violations
                                ));
                                break;
                            }
                            Err(error) => {
                                mid_roundtrip_failed = Some(format!(
                                    "mid-replay roundtrip error at command {accepted}: {error}"
                                ));
                                break;
                            }
                        }
                    }
                }
            }
            Err(error) => {
                failure = Some(format!("command {index} rejected: {error}"));
                break;
            }
        }
    }

    let events_sha256 = context_sha256_hex(events_hasher);
    let final_snap = game.snapshot();
    let final_anchor = final_snap.timeline_anchor();
    let snapshot_sha256 = hash_serializable(&final_snap)?;
    let (special_state, v6_coverage, ref_violations, missing_defs) =
        collect_snapshot_special_state(final_snap.state(), Some(&catalog));

    checks.push(VerificationCheck {
        name: "special_state_integrity",
        ok: ref_violations.is_empty() && missing_defs.is_empty(),
        detail: if ref_violations.is_empty() && missing_defs.is_empty() {
            "all object kinds, Copy/World/Saga/Battle references and definitions valid".to_owned()
        } else {
            format!("ref_violations={ref_violations:?}, missing_defs={missing_defs:?}")
        },
    });

    checks.push(VerificationCheck {
        name: "commands_accepted",
        ok: failure.is_none() && unused_commands == 0 && accepted == input.commands.len(),
        detail: if let Some(msg) = &failure {
            msg.clone()
        } else if unused_commands > 0 {
            format!("{unused_commands} unused commands after terminal state")
        } else {
            format!("{accepted}/{} accepted", input.commands.len())
        },
    });

    if let Some(err) = mid_roundtrip_failed {
        checks.push(VerificationCheck {
            name: "mid_replay_roundtrips",
            ok: false,
            detail: err,
        });
    } else if roundtrip_every.is_some() {
        checks.push(VerificationCheck {
            name: "mid_replay_roundtrips",
            ok: true,
            detail: format!("{mid_roundtrips} roundtrip(s) verified"),
        });
    }

    let want_hash = expected_hash.as_deref().or(input.expected_hash.as_deref());
    if let Some(expected) = want_hash {
        checks.push(VerificationCheck {
            name: "snapshot_sha256",
            ok: snapshot_sha256 == expected,
            detail: format!("expected {expected}, got {snapshot_sha256}"),
        });
    }
    let want_events = expected_events.or(input.expected_events);
    if let Some(expected) = want_events {
        checks.push(VerificationCheck {
            name: "events_count",
            ok: total_events == expected,
            detail: format!("expected {expected}, got {total_events}"),
        });
    }
    let want_revision = expected_revision.or(input.expected_revision);
    if let Some(expected) = want_revision {
        checks.push(VerificationCheck {
            name: "revision",
            ok: final_anchor.revision == expected,
            detail: format!("expected {expected}, got {}", final_anchor.revision),
        });
    }
    if let Some(expected_res) = input.expected_result {
        checks.push(VerificationCheck {
            name: "result",
            ok: final_anchor.result == Some(expected_res),
            detail: format!("expected {expected_res:?}, got {:?}", final_anchor.result),
        });
    }

    let save_roundtrip = if verify_save {
        let report = verify_save_roundtrip(&game, &catalog)?;
        checks.push(VerificationCheck {
            name: "save_roundtrip",
            ok: report.ok,
            detail: if report.ok {
                "final save/reopen matched byte-hash and spectator view".to_owned()
            } else {
                report.violations.join("; ")
            },
        });
        Some(report)
    } else {
        None
    };

    let visibility_audit = if verify_visibility {
        let audit = audit_game_privacy(&game);
        checks.push(VerificationCheck {
            name: "visibility_audit",
            ok: audit.ok,
            detail: if audit.ok {
                format!("{} viewer(s) audited clean", audit.viewers_checked)
            } else {
                audit.violations.join("; ")
            },
        });
        Some(audit)
    } else {
        None
    };

    let all_ok = checks.iter().all(|c| c.ok);
    write_line(
        &mut io::stdout().lock(),
        &json!({
            "status": if all_ok { "replay_verified" } else { "replay_failed" },
            "commands_total": input.commands.len(),
            "commands_accepted": accepted,
            "unused_commands": unused_commands,
            "events": total_events,
            "events_sha256": events_sha256,
            "revision": final_anchor.revision,
            "turn": final_anchor.turn.number,
            "result": final_anchor.result,
            "snapshot_sha256": snapshot_sha256,
            "special_state": special_state,
            "v6_coverage": v6_coverage,
            "save_roundtrip": save_roundtrip,
            "visibility_audit": visibility_audit,
            "checks": checks,
            "elapsed_ms": millis(started.elapsed()),
        }),
    )?;
    Ok(if all_ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(3)
    })
}

// ---------------------------------------------------------------------------
// Subcommand: duel
// ---------------------------------------------------------------------------

fn duel(arguments: impl Iterator<Item = String>) -> Result<ExitCode, String> {
    let started = Instant::now();
    let mut parsed = parse_subcommand_args(arguments, &["--verify-save"])?;
    let artifact = PathBuf::from(take_required(&mut parsed.singles, "--artifact")?);
    let verify_save = parsed.flags.contains("--verify-save");
    let seat_count = parsed.decks.len().max(parsed.registrations.len());
    let default_fmt = match seat_count {
        4 => Some(Format::Pod),
        2..=6 => Some(Format::Duel),
        _ => None,
    };
    if !parsed.decklists.is_empty() {
        return Err("--decklist is unavailable for duel".to_owned());
    }
    let policy_version = parsed
        .singles
        .remove("--policy")
        .map(|id| {
            PolicyVersion::from_id(&id).ok_or_else(|| format!("unknown native policy {id:?}"))
        })
        .transpose()?
        .unwrap_or_default();
    let policy_seed_override = number::<u64>(&mut parsed.singles, "--policy-seed")?;
    let max_steps = number::<usize>(&mut parsed.singles, "--max-steps")?.unwrap_or(20_000);
    let max_ms = number::<u64>(&mut parsed.singles, "--max-ms")?.unwrap_or(120_000);
    if max_steps == 0 || max_ms == 0 {
        return Err("--max-steps and --max-ms must be positive".to_owned());
    }
    let source = build_fresh_source(&mut parsed, default_fmt)?;
    if let Some((flag, _)) = parsed.singles.first_key_value() {
        return Err(format!("{flag} is unavailable for duel"));
    }

    let (review_profile, seed) = match &source {
        Source::Fresh {
            review_profile,
            seed,
            ..
        } => (*review_profile, *seed),
        Source::Resume(_) => unreachable!(),
    };
    let policy_seed = policy_seed_override.unwrap_or(seed);

    let bytes = fs::read(&artifact).map_err(|error| format!("{}: {error}", artifact.display()))?;
    let catalog = load_catalog_for_profile(&bytes, review_profile)
        .map_err(|error| format!("artifact rejected: {error}"))?;
    let prepared = StartingPosition::read_fresh(&catalog, &source)?;
    let mut game = prepared
        .start(Arc::clone(&catalog), 0)
        .map_err(|error| format!("admission rejected: {error}"))?;

    let max_time = Duration::from_millis(max_ms);
    let mut policies = BTreeMap::new();
    let mut steps = 0usize;
    let mut total_events = 0usize;
    let mut events_hasher = DigestContext::new(&SHA256);

    let outcome = loop {
        if started.elapsed() >= max_time {
            break Outcome::Timeout;
        }
        let Some(seat) = game.decision_owner() else {
            break match game.observe(Viewer::Spectator).ok().and_then(|v| v.result) {
                Some(result) => Outcome::from_terminal(result),
                None => Outcome::Stalled,
            };
        };
        if steps == max_steps {
            break Outcome::DecisionCap;
        }
        let policy = policies
            .entry(seat)
            .or_insert_with(|| Policy::with_version(seat, policy_seed, policy_version));
        match game.submit_pilot_with_command(seat, policy) {
            Ok(Some((_, transition))) => {
                steps += 1;
                total_events += transition.events.len();
                let ev_json =
                    serde_json::to_value(&transition.events).map_err(|error| error.to_string())?;
                let mut canonical = Vec::new();
                write_canonical_json(&ev_json, &mut canonical)
                    .map_err(|error| error.to_string())?;
                events_hasher.update(&canonical);
                events_hasher.update(b"\n");
            }
            Ok(None) => {
                break match game.observe(Viewer::Spectator).ok().and_then(|v| v.result) {
                    Some(result) => Outcome::from_terminal(result),
                    None => Outcome::Stalled,
                };
            }
            Err(PilotError::Observation(error)) => break engine_outcome(error),
            Err(PilotError::Policy(error)) => {
                break Outcome::PolicyStop {
                    detail: error.to_string(),
                };
            }
            Err(PilotError::Authority(error)) => {
                break if error.code == ErrorCode::UnsupportedCapability {
                    Outcome::Unsupported { error }
                } else {
                    Outcome::Rejected { error }
                };
            }
        }
    };

    let policy_choices = policy_version.tracks_decision_counts().then(|| {
        let mut counts = DecisionCounts::default();
        for individual in policies.values().filter_map(Policy::decision_counts) {
            counts.add(individual);
        }
        counts
    });

    let events_sha256 = context_sha256_hex(events_hasher);
    let final_snap = game.snapshot();
    let final_anchor = final_snap.timeline_anchor();
    let snapshot_sha256 = hash_serializable(&final_snap)?;
    let (special_state, v6_coverage, ref_violations, missing_defs) =
        collect_snapshot_special_state(final_snap.state(), Some(&catalog));
    let special_state_ok = ref_violations.is_empty() && missing_defs.is_empty();
    let privacy_audit = audit_game_privacy(&game);
    let save_roundtrip = if verify_save {
        Some(verify_save_roundtrip(&game, &catalog)?)
    } else {
        None
    };

    let ok = outcome.completed()
        && special_state_ok
        && privacy_audit.ok
        && save_roundtrip.as_ref().is_none_or(|r| r.ok);

    write_line(
        &mut io::stdout().lock(),
        &json!({
            "status": if ok { "duel_completed" } else { "duel_incomplete" },
            "catalog_fingerprint": catalog.fingerprint(),
            "seats": final_snap.state().players().len(),
            "seed": seed,
            "policy": policy_version.id(),
            "policy_seed": policy_seed,
            "max_steps": max_steps,
            "steps": steps,
            "events": total_events,
            "events_sha256": events_sha256,
            "revision": final_anchor.revision,
            "turn": final_anchor.turn.number,
            "outcome": outcome,
            "snapshot_sha256": snapshot_sha256,
            "special_state": special_state,
            "v6_coverage": v6_coverage,
            "special_state_violations": ref_violations,
            "missing_definitions": missing_defs,
            "privacy_audit": privacy_audit,
            "save_roundtrip": save_roundtrip,
            "policy_choices": policy_choices,
            "elapsed_ms": millis(started.elapsed()),
        }),
    )?;
    Ok(if ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(3)
    })
}

// ---------------------------------------------------------------------------
// Subcommand: inspect-save
// ---------------------------------------------------------------------------

fn inspect_save(arguments: impl Iterator<Item = String>) -> Result<ExitCode, String> {
    let mut parsed = parse_subcommand_args(arguments, &[])?;
    let save_path = PathBuf::from(take_required(&mut parsed.singles, "--save")?);
    let artifact_path = parsed.singles.remove("--artifact").map(PathBuf::from);
    if !parsed.decks.is_empty()
        || !parsed.registrations.is_empty()
        || !parsed.labels.is_empty()
        || !parsed.decklists.is_empty()
    {
        return Err(
            "deck/registration/label/decklist flags are unavailable for inspect-save".to_owned(),
        );
    }
    if let Some((flag, _)) = parsed.singles.first_key_value() {
        return Err(format!("{flag} is unavailable for inspect-save"));
    }

    let raw_bytes =
        fs::read(&save_path).map_err(|error| format!("{}: {error}", save_path.display()))?;
    let mut stdout = io::stdout().lock();

    let raw_value: Value = match serde_json::from_slice(&raw_bytes) {
        Ok(val) => val,
        Err(error) => {
            write_line(
                &mut stdout,
                &json!({
                    "status": "save_invalid",
                    "detail": format!("invalid JSON: {error}"),
                }),
            )?;
            return Ok(ExitCode::from(3));
        }
    };

    let snapshot_version = raw_value.get("version").and_then(Value::as_u64);
    let catalog_fingerprint = raw_value
        .get("catalog_fingerprint")
        .and_then(Value::as_str)
        .map(str::to_owned);

    let snapshot: Snapshot = match serde_json::from_value(raw_value) {
        Ok(snap) => snap,
        Err(error) => {
            write_line(
                &mut stdout,
                &json!({
                    "status": "save_invalid",
                    "snapshot_version": snapshot_version,
                    "catalog_fingerprint": catalog_fingerprint,
                    "detail": format!("invalid Snapshot structure: {error}"),
                }),
            )?;
            return Ok(ExitCode::from(3));
        }
    };

    let snapshot_sha256 = hash_serializable(&snapshot)?;
    let anchor = snapshot.timeline_anchor();
    let state = snapshot.state();
    let config = state.config();
    let players = state.players();

    let mut integrity_checks = Vec::new();
    integrity_checks.push(VerificationCheck {
        name: "snapshot_version",
        ok: snapshot_version.is_some_and(|v| v > 0),
        detail: format!("version={snapshot_version:?}"),
    });
    integrity_checks.push(VerificationCheck {
        name: "catalog_fingerprint_format",
        ok: catalog_fingerprint
            .as_deref()
            .is_some_and(|fp| is_lower_hex(fp, 64)),
        detail: format!("fingerprint={catalog_fingerprint:?}"),
    });

    let mut labels = BTreeSet::new();
    let mut players_ok = players.len() >= 2;
    for (idx, player) in players.iter().enumerate() {
        if usize::from(player.id.0) != idx
            || player.label.trim().is_empty()
            || !labels.insert(player.label.as_str())
        {
            players_ok = false;
        }
    }
    integrity_checks.push(VerificationCheck {
        name: "players_roster",
        ok: players_ok,
        detail: format!("{} seats checked", players.len()),
    });

    let mut zone_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut seen_ids = BTreeSet::new();
    let mut seen_refs = BTreeSet::new();
    let mut cards_count = 0usize;
    let mut cards_ok = true;
    let mut dup_refs = 0usize;

    for card in state.cards() {
        cards_count += 1;
        *zone_counts
            .entry(format!("{:?}", card.zone).to_ascii_lowercase())
            .or_default() += 1;
        if !seen_ids.insert(card.id)
            || usize::from(card.owner.0) >= players.len()
            || usize::from(card.controller.0) >= players.len()
        {
            cards_ok = false;
        }
        if card.public_ref.trim().is_empty() || !seen_refs.insert(card.public_ref.as_str()) {
            dup_refs += 1;
        }
    }
    integrity_checks.push(VerificationCheck {
        name: "objects_integrity",
        ok: cards_ok,
        detail: format!("{cards_count} objects checked"),
    });
    integrity_checks.push(VerificationCheck {
        name: "public_refs_unique",
        ok: dup_refs == 0,
        detail: format!("{dup_refs} missing/duplicate public_ref(s)"),
    });
    let game_id = state.game_id().to_owned();
    let format = config.format;
    let review_profile = config.review_profile;
    let players_count = players.len();
    drop(seen_refs);

    let (mut special_state, mut v6_coverage, base_ref_violations, _) =
        collect_snapshot_special_state(state, None);
    integrity_checks.push(VerificationCheck {
        name: "special_state_references",
        ok: base_ref_violations.is_empty(),
        detail: if base_ref_violations.is_empty() {
            "object kinds, Copy/World/Saga/Battle and entry-designation references valid".to_owned()
        } else {
            base_ref_violations.join("; ")
        },
    });

    let mut catalog_verified = false;
    let mut privacy_audit: Option<PrivacyAudit> = None;

    if let Some(artifact) = artifact_path {
        let art_bytes =
            fs::read(&artifact).map_err(|error| format!("{}: {error}", artifact.display()))?;
        match load_catalog_for_profile(&art_bytes, review_profile) {
            Ok(catalog) => {
                let fp_ok = catalog_fingerprint.as_deref() == Some(catalog.fingerprint());
                integrity_checks.push(VerificationCheck {
                    name: "catalog_fingerprint_match",
                    ok: fp_ok,
                    detail: format!(
                        "save={catalog_fingerprint:?}, catalog={}",
                        catalog.fingerprint()
                    ),
                });
                let (cat_special, cat_coverage, cat_ref_violations, missing_defs) =
                    collect_snapshot_special_state(state, Some(&catalog));
                special_state = cat_special;
                v6_coverage = cat_coverage;
                integrity_checks.push(VerificationCheck {
                    name: "object_definitions_known",
                    ok: missing_defs.is_empty() && cat_ref_violations.is_empty(),
                    detail: if missing_defs.is_empty() && cat_ref_violations.is_empty() {
                        "all snapshot object definitions resolved in catalog".to_owned()
                    } else {
                        format!(
                            "missing_defs={missing_defs:?}, ref_violations={cat_ref_violations:?}"
                        )
                    },
                });
                match restore_game(&catalog, snapshot) {
                    Ok(game) => {
                        catalog_verified = fp_ok;
                        integrity_checks.push(VerificationCheck {
                            name: "catalog_restore",
                            ok: true,
                            detail: "Game::restore and scheduler::validate_restored passed"
                                .to_owned(),
                        });
                        let audit = audit_game_privacy(&game);
                        integrity_checks.push(VerificationCheck {
                            name: "privacy_audit",
                            ok: audit.ok,
                            detail: if audit.ok {
                                format!("{} viewer(s) audited clean", audit.viewers_checked)
                            } else {
                                audit.violations.join("; ")
                            },
                        });
                        privacy_audit = Some(audit);
                    }
                    Err(error) => {
                        integrity_checks.push(VerificationCheck {
                            name: "catalog_restore",
                            ok: false,
                            detail: error.to_string(),
                        });
                    }
                }
            }
            Err(error) => {
                integrity_checks.push(VerificationCheck {
                    name: "catalog_load",
                    ok: false,
                    detail: error.to_string(),
                });
            }
        }
    }

    let ok = integrity_checks.iter().all(|c| c.ok);
    write_line(
        &mut stdout,
        &json!({
            "status": if ok { "save_valid" } else { "save_invalid" },
            "snapshot_version": snapshot_version,
            "catalog_fingerprint": catalog_fingerprint,
            "catalog_verified": catalog_verified,
            "game_id": game_id,
            "format": format,
            "review_profile": review_profile,
            "revision": anchor.revision,
            "turn": anchor.turn.number,
            "active_seat": anchor.turn.active,
            "result": anchor.result,
            "players_count": players_count,
            "cards_count": cards_count,
            "zone_counts": zone_counts,
            "special_state": special_state,
            "v6_coverage": v6_coverage,
            "snapshot_sha256": snapshot_sha256,
            "integrity_checks": integrity_checks,
            "privacy_audit": privacy_audit,
        }),
    )?;
    Ok(if ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(3)
    })
}

#[cfg(test)]
mod subcommand_tests {
    use super::*;

    fn s(args: &[&str]) -> Vec<String> {
        args.iter().map(|v| (*v).to_owned()).collect()
    }

    #[test]
    fn parses_admit_deck_variants() {
        let opts = parse_admit_deck(
            s(&[
                "--artifact",
                "pack.json",
                "--format",
                "pod",
                "--decklist",
                "a.json",
                "--decklist",
                "b.json",
                "--deck",
                "c",
                "--registration",
                "reg-d",
                "--review-profile",
                "traditional",
            ])
            .into_iter(),
        )
        .unwrap();
        assert_eq!(opts.artifact, PathBuf::from("pack.json"));
        assert_eq!(opts.format, Some(AdmitFormat::Pod));
        assert_eq!(opts.review_profile, CapabilityProfile::Traditional);
        assert_eq!(opts.decklists.len(), 2);
        assert_eq!(opts.decks, vec!["c"]);
        assert_eq!(opts.registrations, vec!["reg-d"]);
    }

    #[test]
    fn rejects_invalid_admit_deck_flags() {
        assert!(parse_admit_deck(s(&["--artifact", "pack.json"]).into_iter()).is_err());
        assert!(
            parse_admit_deck(
                s(&[
                    "--artifact",
                    "pack.json",
                    "--deck",
                    "a",
                    "--format",
                    "invalid"
                ])
                .into_iter()
            )
            .is_err()
        );
        assert!(
            parse_admit_deck(
                s(&[
                    "--artifact",
                    "pack.json",
                    "--deck",
                    "a",
                    "--label",
                    "seat-0"
                ])
                .into_iter()
            )
            .is_err()
        );
    }

    #[test]
    fn parses_replay_and_duel_subcommand_flags() {
        let mut parsed = parse_subcommand_args(
            s(&[
                "--artifact",
                "pack.json",
                "--commands",
                "sram-goreclaw-169.json",
                "--deck",
                "Sram",
                "--deck",
                "Goreclaw",
                "--verify-save",
                "--verify-visibility",
                "--roundtrip-every",
                "25",
            ])
            .into_iter(),
            &["--verify-save", "--verify-visibility"],
        )
        .unwrap();
        assert!(parsed.flags.contains("--verify-save"));
        assert!(parsed.flags.contains("--verify-visibility"));
        assert_eq!(
            number::<usize>(&mut parsed.singles, "--roundtrip-every").unwrap(),
            Some(25)
        );
        assert_eq!(parsed.decks, vec!["Sram", "Goreclaw"]);

        assert!(
            parse_subcommand_args(
                s(&["--verify-save", "--verify-save"]).into_iter(),
                &["--verify-save"],
            )
            .is_err()
        );
    }

    #[test]
    fn privacy_audit_catches_leaked_opponent_hands_and_raw_object_refs() {
        let labels = vec!["seat-0".to_owned(), "seat-1".to_owned()];

        let clean_spectator = json!({
            "decision": null,
            "state": {
                "players": {
                    "seat-0": { "hand_n": 7, "lib_n": 92 },
                    "seat-1": { "hand_n": 7, "lib_n": 92 }
                }
            }
        });
        assert!(
            audit_observation_capture(
                &clean_spectator,
                Viewer::Spectator,
                Some(SeatId(0)),
                &labels
            )
            .is_empty()
        );

        let leaked_spectator = json!({
            "decision": { "id": "1" },
            "state": {
                "players": {
                    "seat-0": { "hand_n": 1, "lib_n": 98, "hand": [{ "id": "c1", "incarnation": 0 }] },
                    "seat-1": { "hand_n": 1, "lib_n": 98 }
                }
            }
        });
        let violations = audit_observation_capture(
            &leaked_spectator,
            Viewer::Spectator,
            Some(SeatId(0)),
            &labels,
        );
        assert!(violations.iter().any(|v| v.contains("non-null decision")));
        assert!(violations.iter().any(|v| v.contains("private hand leaked")));
        assert!(violations.iter().any(|v| v.contains("incarnation")));

        let own_seat_clean = json!({
            "decision": {
                "id": "1",
                "kind": "semantic.search",
                "actor": "seat-0",
                "allow": ["choose"],
                "legal_actions": [{
                    "id": "0",
                    "action": "choose",
                    "form": { "fields": [] }
                }],
                "ctx": {}
            },
            "state": {
                "players": {
                    "seat-0": { "hand_n": 1, "lib_n": 98, "hand": [{ "id": "c1" }], "bf": [{ "id": "b1", "protect": "seat-1" }] },
                    "seat-1": { "hand_n": 1, "lib_n": 98, "known_hand": [{ "id": "c2" }] }
                },
                "stack": [{ "id": "s1", "kind": "spell", "ctl": "seat-0" }]
            }
        });
        assert!(
            audit_observation_capture(
                &own_seat_clean,
                Viewer::Seat(SeatId(0)),
                Some(SeatId(0)),
                &labels
            )
            .is_empty()
        );
    }

    #[test]
    fn privacy_audit_covers_all_prompt_families_and_v6_leaks() {
        let labels = vec!["seat-0".to_owned(), "seat-1".to_owned()];
        for prompt_kind in KNOWN_PROMPT_KINDS {
            let obs = json!({
                "decision": {
                    "id": "1",
                    "kind": prompt_kind,
                    "actor": "seat-0",
                    "allow": ["choose"],
                    "legal_actions": [{ "id": "0", "action": "choose" }],
                    "ctx": {}
                },
                "state": {
                    "players": {
                        "seat-0": { "hand_n": 0, "lib_n": 60, "hand": [] },
                        "seat-1": { "hand_n": 0, "lib_n": 60 }
                    }
                }
            });
            assert!(
                audit_observation_capture(&obs, Viewer::Seat(SeatId(0)), Some(SeatId(0)), &labels)
                    .is_empty(),
                "expected prompt family {prompt_kind} to pass audit"
            );
        }

        let bad_obs = json!({
            "decision": {
                "id": "1",
                "kind": "unknown.prompt",
                "actor": "seat-1",
                "allow": ["choose"],
                "legal_actions": [{ "id": "0", "action": "choose" }],
                "ctx": {}
            },
            "state": {
                "players": {
                    "seat-0": {
                        "hand_n": 0,
                        "lib_n": 60,
                        "hand": [],
                        "bf": [{ "id": "b1", "protect": "ghost-seat", "world_supertype_timestamp": 4, "saga_final_chapter": 3 }]
                    },
                    "seat-1": { "hand_n": 0, "lib_n": 60 }
                }
            }
        });
        let violations =
            audit_observation_capture(&bad_obs, Viewer::Seat(SeatId(0)), Some(SeatId(0)), &labels);
        assert!(
            violations
                .iter()
                .any(|v| v.contains("unrecognized prompt family"))
        );
        assert!(violations.iter().any(|v| v.contains("decision.actor")));
        assert!(
            violations
                .iter()
                .any(|v| v.contains("invalid battle protector"))
        );
        assert!(
            violations
                .iter()
                .any(|v| v.contains("world_supertype_timestamp"))
        );
        assert!(violations.iter().any(|v| v.contains("saga_final_chapter")));
    }

    #[test]
    fn privacy_audit_scopes_eliminated_seat_to_spectator_hand_rule() {
        let labels = vec!["seat-0".to_owned(), "seat-1".to_owned()];
        let eliminated_ok = json!({
            "state": {
                "players": {
                    "seat-0": { "in": 0, "hand_n": 2, "lib_n": 40 },
                    "seat-1": { "in": 1, "hand_n": 3, "lib_n": 40 }
                }
            }
        });
        assert!(
            audit_observation_capture(&eliminated_ok, Viewer::Seat(SeatId(0)), None, &labels)
                .is_empty()
        );
        let eliminated_leak = json!({
            "state": {
                "players": {
                    "seat-0": { "in": 0, "hand_n": 1, "lib_n": 40, "hand": [{}] },
                    "seat-1": { "in": 1, "hand_n": 3, "lib_n": 40 }
                }
            }
        });
        let violations =
            audit_observation_capture(&eliminated_leak, Viewer::Seat(SeatId(0)), None, &labels);
        assert!(
            violations
                .iter()
                .any(|v| v.contains("eliminated seat seat-0 leaked private hand")),
            "{violations:?}"
        );
    }

    #[test]
    fn keyword_wire_table_covers_all_40_s01_keywords() {
        assert_eq!(ALL_V6_S01_KEYWORDS.len(), 40);
        let unique: BTreeSet<&str> = ALL_V6_S01_KEYWORDS
            .iter()
            .copied()
            .map(keyword_wire_name)
            .collect();
        assert_eq!(unique.len(), 40);
        assert_eq!(object_kind_wire_name(ObjectKind::Copy), "copy");
        assert_eq!(card_type_wire_name(CardType::Kindred), "kindred");
    }

    #[test]
    fn canonical_sha256_is_key_order_independent() {
        let a = json!({ "b": 1, "a": { "d": 2, "c": 3 } });
        let b = json!({ "a": { "c": 3, "d": 2 }, "b": 1 });
        assert_eq!(canonical_sha256_hex(&a), canonical_sha256_hex(&b));
    }

    #[test]
    fn is_lower_hex_enforces_exact_width_and_case() {
        assert!(is_lower_hex(&"0123456789abcdef".repeat(4), 64));
        assert!(!is_lower_hex(&"0123456789ABCDEF".repeat(4), 64));
        assert!(!is_lower_hex(&"0".repeat(63), 64));
    }

    #[test]
    fn decklist_decoder_accepts_single_bundle_and_array_forms() {
        let single: DecklistFile = serde_json::from_value(json!({
            "name": "Sram",
            "commander": "00000000-0000-0000-0000-000000000001",
            "main": [{ "card": "00000000-0000-0000-0000-000000000002", "quantity": 99 }]
        }))
        .unwrap();
        assert!(matches!(single, DecklistFile::Single(_)));

        let bundle: DecklistFile = serde_json::from_value(json!({
            "players": [
                { "name": "A", "scope": "traditional", "main": [{ "card": "c1", "quantity": 60 }] },
                { "name": "B", "scope": "traditional", "main": [{ "card": "c2", "quantity": 60 }] }
            ]
        }))
        .unwrap();
        assert!(matches!(bundle, DecklistFile::Bundle { .. }));

        let list: DecklistFile = serde_json::from_value(json!([
            { "name": "P0", "commander": "c0", "main": [] },
            { "name": "P1", "commander": "c1", "main": [] },
            { "name": "P2", "commander": "c2", "main": [] },
            { "name": "P3", "commander": "c3", "main": [] }
        ]))
        .unwrap();
        assert!(matches!(list, DecklistFile::List(items) if items.len() == 4));
    }

    #[test]
    fn validate_admitted_deck_reports_exact_missing_blocked_and_copy_violations() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let card_fp = "0".repeat(64);
        let program_fp_input = json!({
            "profile": "commander_review",
            "programs": [[card_id, card_fp]],
        });
        let card_programs_sha256 = canonical_sha256_hex(&program_fp_input);
        let mut pack = json!({
            "schema_version": 3,
            "fingerprint": "",
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v0-test-fixture",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": "0".repeat(64),
                "oracle_source_sha256": "0".repeat(64),
                "rulings_source_sha256": "0".repeat(64),
                "capability_registry_fingerprint": "0".repeat(64),
                "capability_evidence_fingerprint": "0".repeat(64),
                "authoring_inputs_sha256": "0".repeat(64),
                "producer_extension_sha256": "0".repeat(64),
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256,
                }
            },
            "cards": [{
                "id": card_id,
                "name": "Test Bear",
                "card_types": ["creature"],
                "legendary": false,
                "basic": false,
                "token": false,
                "subtypes": ["bear"],
                "power": 2,
                "toughness": 2,
                "keywords": [],
                "colors": ["green"],
                "color_identity": ["green"],
                "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 1, 0] },
                "abilities": [{
                    "id": format!("{card_id}:spell"),
                    "kind": { "kind": "spell" },
                    "targets": [],
                    "instructions": []
                }],
                "source": {
                    "oracle_source_hash": "0".repeat(64),
                    "rulings_source_hash": "0".repeat(64),
                    "card_program_fingerprint": card_fp,
                    "commander_legal": false
                }
            }],
            "decks": [],
            "token_definitions": []
        });
        let mut without_fp = pack.clone();
        without_fp.as_object_mut().unwrap().remove("fingerprint");
        pack["fingerprint"] = json!(canonical_sha256_hex(&without_fp));
        let bytes = serde_json::to_vec(&pack).unwrap();
        let catalog = Catalog::from_json(&bytes).expect("synthetic v3 pack must load");

        let cmd_spec = DeckSpec {
            name: "BadCmd".to_owned(),
            commander_mode: true,
            commanders: vec![card_id.to_owned()],
            pairing: None,
            main: vec![
                (card_id.to_owned(), 2),
                ("00000000-0000-0000-0000-000000000099".to_owned(), 3),
            ],
        };
        let row = validate_admitted_deck(&catalog, &cmd_spec);
        assert!(!row.admitted);
        assert_eq!(row.missing_count, 3);
        assert_eq!(row.blocked_count, 3);
        assert!(!row.duplicate_violations.is_empty());
        assert!(!row.issues.is_empty());

        let trad_spec = DeckSpec {
            name: "BadTrad".to_owned(),
            commander_mode: false,
            commanders: Vec::new(),
            pairing: None,
            main: vec![(card_id.to_owned(), 5)],
        };
        let trow = validate_admitted_deck(&catalog, &trad_spec);
        assert!(!trow.admitted);
        assert_eq!(trow.duplicate_violations.len(), 1);
        assert_eq!(trow.duplicate_violations[0].limit, 4);
    }

    #[test]
    fn validate_admitted_deck_enforces_deck_construction_rules() {
        use _np_rules_native::game::artifacts::projection::{
            ProjectionSlotRepresentation, ProjectionSourceSlot, assemble_verified_pack_json,
            build_card_source_slots, build_source_slot_receipt,
        };
        let fp = "0".repeat(64);
        let make_card = |id: &str,
                         name: &str,
                         types: Value,
                         subtypes: Value,
                         legendary: bool,
                         basic: bool,
                         keywords: Value,
                         colors: Value,
                         mana_cost: Value,
                         extra_abilities: Vec<Value>| {
            let mut abilities = Vec::new();
            let is_land = types
                .as_array()
                .is_some_and(|ts| ts.iter().any(|t| t == "land"));
            let is_creature = types
                .as_array()
                .is_some_and(|ts| ts.iter().any(|t| t == "creature"));
            let is_spell = types
                .as_array()
                .is_some_and(|ts| ts.iter().any(|t| t == "instant" || t == "sorcery"));
            if !is_land {
                abilities.push(json!({
                    "id": format!("{id}:spell"),
                    "kind": { "kind": "spell" },
                    "targets": [],
                    "instructions": if is_spell {
                        json!([{ "op": "draw", "amount": 1 }])
                    } else { json!([]) }
                }));
            } else {
                abilities.push(json!({
                    "id": format!("{id}:mana"),
                    "kind": {
                        "kind": "activated",
                        "activation": {
                            "timing": "priority",
                            "cost": {
                                "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                                "tap_source": true,
                                "sacrifice_source": false
                            },
                            "result": {
                                "kind": "mana",
                                "value": {
                                    "kind": "fixed_bundle",
                                    "value": [0, 0, 0, 0, 0, 1]
                                }
                            }
                        }
                    },
                    "targets": [],
                    "instructions": []
                }));
            }
            abilities.extend(extra_abilities);
            json!({
                "id": id,
                "name": name,
                "card_types": types,
                "legendary": legendary,
                "basic": basic,
                "token": false,
                "subtypes": subtypes,
                "power": if is_creature { json!(2) } else { Value::Null },
                "toughness": if is_creature { json!(2) } else { Value::Null },
                "keywords": keywords,
                "colors": colors,
                "color_identity": colors,
                "mana_cost": mana_cost,
                "abilities": abilities,
                "source": {
                    "oracle_source_hash": fp,
                    "rulings_source_hash": fp,
                    "card_program_fingerprint": fp,
                    "commander_legal": true
                }
            })
        };

        let cmd_seluma = "00000000-0000-0000-0000-000000000001";
        let cmd_whtz = "00000000-0000-0000-0000-000000000002";
        let cmd_tolabow = "00000000-0000-0000-0000-000000000003";
        let id_petitioners = "00000000-0000-0000-0000-000000000010";
        let id_dwarves = "00000000-0000-0000-0000-000000000011";
        let id_wastes = "00000000-0000-0000-0000-000000000020";
        let id_black_angel = "00000000-0000-0000-0000-000000000021";
        let id_blue_changeling = "00000000-0000-0000-0000-000000000022";
        let id_green_instant = "00000000-0000-0000-0000-000000000023";
        let id_black_sorcery = "00000000-0000-0000-0000-000000000024";
        let id_green_sorcery = "00000000-0000-0000-0000-000000000025";

        let cards = vec![
            make_card(
                cmd_seluma,
                "Seluma, Light of Aysen",
                json!(["creature"]),
                json!(["angel"]),
                true,
                false,
                json!([]),
                json!(["white"]),
                json!({ "generic": 3, "colored": [1, 0, 0, 0, 0, 0] }),
                vec![json!({
                    "id": format!("{cmd_seluma}:dc"),
                    "kind": {
                        "kind": "deck_construction_rule",
                        "rule": { "schema_version": 1, "rule": { "kind": "designated", "grant": "angel" } }
                    },
                    "targets": [],
                    "instructions": []
                })],
            ),
            make_card(
                cmd_whtz,
                "Whtz, the Bibliophile",
                json!(["creature"]),
                json!(["homunculus"]),
                true,
                false,
                json!([]),
                json!(["blue"]),
                json!({ "generic": 2, "colored": [0, 1, 0, 0, 0, 0] }),
                vec![json!({
                    "id": format!("{cmd_whtz}:dc"),
                    "kind": {
                        "kind": "deck_construction_rule",
                        "rule": { "schema_version": 1, "rule": { "kind": "designated", "grant": "unbounded_maximum" } }
                    },
                    "targets": [],
                    "instructions": []
                })],
            ),
            make_card(
                cmd_tolabow,
                "Tolabow, Loch Rascal",
                json!(["creature"]),
                json!(["otter"]),
                true,
                false,
                json!([]),
                json!(["blue", "red"]),
                json!({ "generic": 1, "colored": [0, 1, 0, 1, 0, 0] }),
                vec![json!({
                    "id": format!("{cmd_tolabow}:dc"),
                    "kind": {
                        "kind": "deck_construction_rule",
                        "rule": { "schema_version": 1, "rule": { "kind": "designated", "grant": "shared_spell_color" } }
                    },
                    "targets": [],
                    "instructions": []
                })],
            ),
            make_card(
                id_petitioners,
                "Persistent Petitioners",
                json!(["creature"]),
                json!(["advisor"]),
                false,
                false,
                json!([]),
                json!(["blue"]),
                json!({ "generic": 1, "colored": [0, 1, 0, 0, 0, 0] }),
                vec![json!({
                    "id": format!("{id_petitioners}:dc"),
                    "kind": {
                        "kind": "deck_construction_rule",
                        "rule": { "schema_version": 1, "rule": { "kind": "copy_limit", "card_name": "Persistent Petitioners" } }
                    },
                    "targets": [],
                    "instructions": []
                })],
            ),
            make_card(
                id_dwarves,
                "Seven Dwarves",
                json!(["creature"]),
                json!(["dwarf"]),
                false,
                false,
                json!([]),
                json!(["red"]),
                json!({ "generic": 1, "colored": [0, 0, 0, 1, 0, 0] }),
                vec![json!({
                    "id": format!("{id_dwarves}:dc"),
                    "kind": {
                        "kind": "deck_construction_rule",
                        "rule": { "schema_version": 1, "rule": { "kind": "copy_limit", "card_name": "Seven Dwarves", "maximum": 7 } }
                    },
                    "targets": [],
                    "instructions": []
                })],
            ),
            make_card(
                id_wastes,
                "Wastes",
                json!(["land"]),
                json!([]),
                false,
                true,
                json!([]),
                json!([]),
                Value::Null,
                vec![],
            ),
            make_card(
                id_black_angel,
                "Fallen Angel",
                json!(["creature"]),
                json!(["angel"]),
                false,
                false,
                json!([]),
                json!(["black"]),
                json!({ "generic": 3, "colored": [0, 0, 2, 0, 0, 0] }),
                vec![],
            ),
            make_card(
                id_blue_changeling,
                "Amoeboid Changeling",
                json!(["creature"]),
                json!(["shapeshifter"]),
                false,
                false,
                json!(["changeling"]),
                json!(["blue"]),
                json!({ "generic": 1, "colored": [0, 1, 0, 0, 0, 0] }),
                vec![],
            ),
            make_card(
                id_green_instant,
                "Giant Growth",
                json!(["instant"]),
                json!([]),
                false,
                false,
                json!([]),
                json!(["green"]),
                json!({ "generic": 0, "colored": [0, 0, 0, 0, 1, 0] }),
                vec![],
            ),
            make_card(
                id_black_sorcery,
                "Duress",
                json!(["sorcery"]),
                json!([]),
                false,
                false,
                json!([]),
                json!(["black"]),
                json!({ "generic": 0, "colored": [0, 0, 1, 0, 0, 0] }),
                vec![],
            ),
            make_card(
                id_green_sorcery,
                "Rampant Growth",
                json!(["sorcery"]),
                json!([]),
                false,
                false,
                json!([]),
                json!(["green"]),
                json!({ "generic": 1, "colored": [0, 0, 0, 0, 1, 0] }),
                vec![],
            ),
        ];

        let cards = cards
            .into_iter()
            .map(|card| serde_json::from_value::<CardDefinition>(card).expect("typed test card"))
            .collect::<Vec<_>>();
        let profile = CapabilityProfile::CommanderReview;
        let slots = cards
            .iter()
            .map(|card| {
                let abilities = card
                    .abilities
                    .iter()
                    .enumerate()
                    .map(|(index, ability)| ProjectionSourceSlot {
                        key: ability.id.clone(),
                        face_id: "front".into(),
                        source_line: Some((index + 1) as u32),
                        representation: ProjectionSlotRepresentation::Ability {
                            keywords: if index == 0 {
                                card.keywords.clone()
                            } else {
                                Vec::new()
                            },
                            equip: false,
                            scry: false,
                            cycling: false,
                            wire_sha256: hash_serializable(ability).unwrap(),
                        },
                    })
                    .collect();
                build_card_source_slots(card, fp.clone(), false, abilities, 6).unwrap()
            })
            .collect();
        let receipt = build_source_slot_receipt(profile, slots).unwrap();
        let provenance = serde_json::from_value(json!({
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-test-fixture",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": fp,
            "oracle_source_sha256": fp,
            "rulings_source_sha256": fp,
            "capability_registry_fingerprint": fp,
            "capability_evidence_fingerprint": fp,
            "authoring_inputs_sha256": fp,
            "producer_extension_sha256": fp,
        }))
        .unwrap();
        let (bytes, _) = assemble_verified_pack_json(
            6,
            profile,
            provenance,
            cards,
            vec![],
            vec![],
            Some(receipt),
        )
        .expect("verified v6 pack");
        let catalog = Catalog::from_json(&bytes).expect("synthetic v6 pack must load");

        // Seluma admits off-color Angel and Changeling.
        let seluma_row = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "Seluma".to_owned(),
                commander_mode: true,
                commanders: vec![cmd_seluma.to_owned()],
                pairing: None,
                main: vec![
                    (id_black_angel.to_owned(), 1),
                    (id_blue_changeling.to_owned(), 1),
                    (id_wastes.to_owned(), 97),
                ],
            },
        );
        assert!(seluma_row.admitted, "{seluma_row:?}");

        // Whtz admits >100 cards and unlimited Persistent Petitioners.
        let whtz_row = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "Whtz".to_owned(),
                commander_mode: true,
                commanders: vec![cmd_whtz.to_owned()],
                pairing: None,
                main: vec![(id_petitioners.to_owned(), 30), (id_wastes.to_owned(), 74)],
            },
        );
        assert!(whtz_row.admitted, "{whtz_row:?}");
        assert_eq!(whtz_row.expected_cards, ">=100");

        // Seven Dwarves allows 7 and rejects 8 with limit 7.
        let dwarfs_ok = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "DwarfsAtLimit".to_owned(),
                commander_mode: false,
                commanders: Vec::new(),
                pairing: None,
                main: vec![(id_dwarves.to_owned(), 7), (id_wastes.to_owned(), 53)],
            },
        );
        assert!(dwarfs_ok.admitted, "{dwarfs_ok:?}");
        let dwarfs_bad = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "DwarfsBad".to_owned(),
                commander_mode: false,
                commanders: Vec::new(),
                pairing: None,
                main: vec![(id_dwarves.to_owned(), 8), (id_wastes.to_owned(), 52)],
            },
        );
        assert!(!dwarfs_bad.admitted);
        assert_eq!(dwarfs_bad.duplicate_violations.len(), 1);
        assert_eq!(dwarfs_bad.duplicate_violations[0].limit, 7);

        // Tolabow allows multiple off-color spells sharing one extra color.
        let tolabow_ok = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "TolabowOk".to_owned(),
                commander_mode: true,
                commanders: vec![cmd_tolabow.to_owned()],
                pairing: None,
                main: vec![
                    (id_green_instant.to_owned(), 1),
                    (id_green_sorcery.to_owned(), 1),
                    (id_wastes.to_owned(), 97),
                ],
            },
        );
        assert!(tolabow_ok.admitted, "{tolabow_ok:?}");

        // Tolabow rejects off-color spells spanning two extra colors.
        let tolabow_bad = validate_admitted_deck(
            &catalog,
            &DeckSpec {
                name: "TolabowBad".to_owned(),
                commander_mode: true,
                commanders: vec![cmd_tolabow.to_owned()],
                pairing: None,
                main: vec![
                    (id_green_instant.to_owned(), 1),
                    (id_black_sorcery.to_owned(), 1),
                    (id_wastes.to_owned(), 97),
                ],
            },
        );
        assert!(!tolabow_bad.admitted);
        assert_eq!(tolabow_bad.off_color_cards.len(), 2);
    }
}
