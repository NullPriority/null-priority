//! Standalone CPython-free CLI for the Rust V6 lowering, strict projection, and gap-ranking pipeline.

#[cfg(feature = "python")]
compile_error!("Build np_project with --no-default-features --features native-game");

use std::collections::BTreeMap;
use std::env;
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use _quorune_rules_native::game::{
    artifacts::CapabilityProfile,
    lowering::{
        CardProgram, CardRecord,
        project::{
            ProjectionInput, ProjectionOptions, ProjectionSummary, load_capture_jsonl,
            project_cards_parallel,
        },
        rank::{
            BehaviorRankEntry, CapabilityDemandEntry, GapRankingReport, RefusalRankEntry,
            rank_projection, verify_checked_groups,
        },
    },
};
use serde::Serialize;
use serde_json::Value;

const HELP: &str = "np_project --input PATH [--input PATH ...] --output DIR [--schema-version 1..=6] [--profile commander_review|commander_duel|traditional] [--threads N] [--check-groups]
  --input PATH            Input .json/.jsonl file or directory of *.jsonl block files (repeatable)
  --output DIR            Directory to write summary.json, demand.json, and refusal-reasons.json atomically
  --schema-version 1..=6  Target card pack schema version (default: 6)
  --profile NAME          Capability profile: commander_review|commander_duel|traditional (default: commander_review)
  --threads N             Worker thread count (default: available parallelism)
  --check-groups          Run rank::verify_checked_groups and exit nonzero on invariant violation";

struct Options {
    inputs: Vec<PathBuf>,
    output: PathBuf,
    schema_version: u16,
    profile: CapabilityProfile,
    threads: usize,
    check_groups: bool,
}

#[derive(Serialize)]
struct DemandArtifact<'a> {
    cards_checked: usize,
    commander_legal_checked: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    capabilities: &'a [CapabilityDemandEntry],
    behaviors: &'a [BehaviorRankEntry],
    solo_behaviors: &'a [BehaviorRankEntry],
    report_sha256: &'a str,
}

#[derive(Serialize)]
struct RefusalReasonsArtifact<'a> {
    cards_checked: usize,
    commander_legal_checked: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    single_rejected_ability_cards: usize,
    multi_rejected_ability_cards: usize,
    card_level_only_blocks: usize,
    all_reasons: &'a [RefusalRankEntry],
    solo_reasons: &'a [RefusalRankEntry],
    only_card_level: &'a [RefusalRankEntry],
    report_sha256: &'a str,
}

#[derive(Serialize)]
struct Receipt<'a> {
    cards_total: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    strict_validation_failed: usize,
    single_gap_cards: usize,
    multi_gap_cards: usize,
    card_level_only: usize,
    elapsed_ms: f64,
    threads: usize,
    report_sha256: &'a str,
}

fn parse(mut arguments: impl Iterator<Item = String>) -> Result<Options, String> {
    let mut fields = BTreeMap::new();
    let mut inputs = Vec::new();
    let mut check_groups = false;

    while let Some(flag) = arguments.next() {
        match flag.as_str() {
            "--check-groups" => {
                if check_groups {
                    return Err("--check-groups may be supplied only once".to_owned());
                }
                check_groups = true;
            }
            "--input" => {
                let value = arguments
                    .next()
                    .ok_or_else(|| "--input requires a value".to_owned())?;
                if value.trim().is_empty() {
                    return Err("--input requires a nonempty path".to_owned());
                }
                inputs.push(PathBuf::from(value));
            }
            "--output" | "--schema-version" | "--profile" | "--threads" => {
                let value = arguments
                    .next()
                    .ok_or_else(|| format!("{flag} requires a value"))?;
                if fields.insert(flag.clone(), value).is_some() {
                    return Err(format!("{flag} may be supplied only once"));
                }
            }
            _ => return Err(format!("unknown argument {flag}")),
        }
    }

    if inputs.is_empty() {
        return Err("at least one --input is required".to_owned());
    }

    let output_value = fields
        .remove("--output")
        .ok_or_else(|| "--output is required".to_owned())?;
    if output_value.trim().is_empty() {
        return Err("--output requires a nonempty directory path".to_owned());
    }
    let output = PathBuf::from(output_value);

    let schema_version = match fields.remove("--schema-version") {
        Some(raw) => {
            let parsed: u16 = raw
                .parse()
                .map_err(|_| "--schema-version requires an integer in 1..=6".to_owned())?;
            if !(1..=6).contains(&parsed) {
                return Err(format!(
                    "--schema-version must be in 1..=6, got {parsed}"
                ));
            }
            parsed
        }
        None => 6,
    };

    let profile = match fields.remove("--profile") {
        Some(raw) => parse_profile(&raw)?,
        None => CapabilityProfile::CommanderReview,
    };

    let threads = match fields.remove("--threads") {
        Some(raw) => {
            let parsed: usize = raw
                .parse()
                .map_err(|_| "--threads requires a positive integer".to_owned())?;
            if parsed == 0 {
                return Err("--threads must be at least 1".to_owned());
            }
            parsed
        }
        None => thread::available_parallelism()
            .map(|count| count.get())
            .unwrap_or(1),
    };

    if let Some((flag, _)) = fields.first_key_value() {
        return Err(format!("{flag} is unavailable for this invocation"));
    }

    Ok(Options {
        inputs,
        output,
        schema_version,
        profile,
        threads,
        check_groups,
    })
}

fn parse_profile(name: &str) -> Result<CapabilityProfile, String> {
    match name {
        "commander_review" => Ok(CapabilityProfile::CommanderReview),
        "commander_duel" => Ok(CapabilityProfile::CommanderDuel),
        "traditional" => Ok(CapabilityProfile::Traditional),
        _ => Err(
            "--profile must be commander_review, commander_duel or traditional".to_owned(),
        ),
    }
}

fn load_inputs(paths: &[PathBuf]) -> Result<Vec<ProjectionInput>, String> {
    let mut all_inputs = Vec::new();
    for path in paths {
        if !path.exists() {
            return Err(format!("input path does not exist: {}", path.display()));
        }
        if path.is_dir() {
            let mut files = Vec::new();
            let entries = fs::read_dir(path).map_err(|error| {
                format!("failed to read input directory {}: {error}", path.display())
            })?;
            for entry in entries {
                let entry = entry.map_err(|error| {
                    format!("failed to read entry in {}: {error}", path.display())
                })?;
                let entry_path = entry.path();
                if entry_path.is_file()
                    && entry_path
                        .extension()
                        .and_then(|ext| ext.to_str())
                        .is_some_and(|ext| ext.eq_ignore_ascii_case("jsonl"))
                {
                    files.push(entry_path);
                }
            }
            files.sort();
            if files.is_empty() {
                return Err(format!(
                    "input directory {} contains no *.jsonl files",
                    path.display()
                ));
            }
            for file in files {
                all_inputs.extend(load_capture_jsonl(&file)?);
            }
        } else if path.is_file() {
            let ext = path
                .extension()
                .and_then(|ext| ext.to_str())
                .map(str::to_ascii_lowercase);
            match ext.as_deref() {
                Some("jsonl") => all_inputs.extend(load_capture_jsonl(path)?),
                Some("json") => all_inputs.extend(load_capture_json(path)?),
                _ => {
                    return Err(format!(
                        "unsupported input file extension for {} (expected .json, .jsonl, or directory)",
                        path.display()
                    ));
                }
            }
        } else {
            return Err(format!(
                "input path is neither a regular file nor a directory: {}",
                path.display()
            ));
        }
    }
    Ok(all_inputs)
}

fn load_capture_json(path: &Path) -> Result<Vec<ProjectionInput>, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("failed to read input JSON {}: {error}", path.display()))?;
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid JSON in {}: {error}", path.display()))?;
    match value {
        Value::Array(items) => {
            let mut inputs = Vec::with_capacity(items.len());
            for (index, item) in items.into_iter().enumerate() {
                inputs.push(decode_capture_value(item, path, index + 1)?);
            }
            Ok(inputs)
        }
        Value::Object(_) => Ok(vec![decode_capture_value(value, path, 1)?]),
        _ => Err(format!(
            "{} must contain a JSON object or array of objects",
            path.display()
        )),
    }
}

fn decode_capture_value(
    value: Value,
    path: &Path,
    item_number: usize,
) -> Result<ProjectionInput, String> {
    let Some(object) = value.as_object() else {
        return Err(format!(
            "entry {item_number} of {} must be a JSON object",
            path.display()
        ));
    };

    if object.contains_key("record") && object.contains_key("program") {
        return serde_json::from_value(value).map_err(|error| {
            format!(
                "invalid ProjectionInput at entry {item_number} of {}: {error}",
                path.display()
            )
        });
    }

    let Some(program_value) = object.get("program").cloned() else {
        let oracle_id = object
            .get("oracle_id")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(format!(
            "entry {item_number} of {} (oracle_id={oracle_id}) is missing a `program` object",
            path.display()
        ));
    };

    let program: CardProgram = serde_json::from_value(program_value).map_err(|error| {
        format!(
            "invalid CardProgram at entry {item_number} of {}: {error}",
            path.display()
        )
    })?;
    let mut record_map = object.clone();
    record_map.remove("program");
    let record: CardRecord = serde_json::from_value(Value::Object(record_map)).map_err(|error| {
        format!(
            "invalid CardRecord at entry {item_number} of {}: {error}",
            path.display()
        )
    })?;

    Ok(ProjectionInput { record, program })
}

fn write_outputs(
    dir: &Path,
    summary: &ProjectionSummary,
    report: &GapRankingReport,
) -> Result<(), String> {
    fs::create_dir_all(dir)
        .map_err(|error| format!("failed to create output directory {}: {error}", dir.display()))?;

    let demand = DemandArtifact {
        cards_checked: report.cards_checked,
        commander_legal_checked: report.commander_legal_checked,
        lowered: report.lowered,
        blocked_native: report.blocked_native,
        blocked_upstream: report.blocked_upstream,
        capabilities: &report.capabilities,
        behaviors: &report.behaviors,
        solo_behaviors: &report.solo_behaviors,
        report_sha256: &report.report_sha256,
    };

    let refusal_reasons = RefusalReasonsArtifact {
        cards_checked: report.cards_checked,
        commander_legal_checked: report.commander_legal_checked,
        lowered: report.lowered,
        blocked_native: report.blocked_native,
        blocked_upstream: report.blocked_upstream,
        single_rejected_ability_cards: report.single_rejected_ability_cards,
        multi_rejected_ability_cards: report.multi_rejected_ability_cards,
        card_level_only_blocks: report.card_level_only_blocks,
        all_reasons: &report.all_reasons,
        solo_reasons: &report.solo_reasons,
        only_card_level: &report.only_card_level,
        report_sha256: &report.report_sha256,
    };

    write_json_atomic(dir, "summary.json", summary)?;
    write_json_atomic(dir, "demand.json", &demand)?;
    write_json_atomic(dir, "refusal-reasons.json", &refusal_reasons)?;
    Ok(())
}

fn write_json_atomic(dir: &Path, file_name: &str, value: &impl Serialize) -> Result<(), String> {
    let target = dir.join(file_name);
    let tmp = dir.join(format!(".{file_name}.tmp.{}", std::process::id()));
    let bytes = serde_json::to_vec_pretty(value)
        .map_err(|error| format!("failed to serialize {file_name}: {error}"))?;

    let result = (|| -> io::Result<()> {
        let mut file = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(&tmp)?;
        file.write_all(&bytes)?;
        file.write_all(b"\n")?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp, &target)?;
        Ok(())
    })();

    if let Err(error) = result {
        let _ = fs::remove_file(&tmp);
        return Err(format!("failed to write {}: {error}", target.display()));
    }
    Ok(())
}

fn write_line(output: &mut impl Write, value: &impl Serialize) -> Result<(), String> {
    serde_json::to_writer(&mut *output, value).map_err(|error| error.to_string())?;
    output
        .write_all(b"\n")
        .and_then(|_| output.flush())
        .map_err(|error| error.to_string())
}

fn millis(elapsed: Duration) -> f64 {
    elapsed.as_secs_f64() * 1_000.0
}

fn run(options: Options) -> Result<ExitCode, String> {
    let started = Instant::now();
    let inputs = load_inputs(&options.inputs)?;
    let projection_options = ProjectionOptions {
        schema_version: options.schema_version,
        profile: options.profile,
        threads: options.threads,
    };
    let summary = project_cards_parallel(&inputs, &projection_options);
    let report = rank_projection(&summary);

    if options.check_groups {
        verify_checked_groups(&summary, &report)
            .map_err(|error| format!("checked-groups invariant violation: {error}"))?;
    }

    write_outputs(&options.output, &summary, &report)?;

    let receipt = Receipt {
        cards_total: summary.cards_total,
        lowered: summary.lowered,
        blocked_native: summary.blocked_native,
        blocked_upstream: summary.blocked_upstream,
        strict_validation_failed: summary.strict_validation_failed,
        single_gap_cards: report.single_rejected_ability_cards,
        multi_gap_cards: report.multi_rejected_ability_cards,
        card_level_only: report.card_level_only_blocks,
        elapsed_ms: millis(started.elapsed()),
        threads: options.threads,
        report_sha256: &report.report_sha256,
    };
    write_line(&mut io::stdout().lock(), &receipt)?;
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    let mut arguments = env::args().skip(1).peekable();
    if matches!(
        arguments.peek().map(String::as_str),
        Some("--help" | "-h")
    ) {
        println!("{HELP}");
        return ExitCode::SUCCESS;
    }

    match parse(arguments).and_then(run) {
        Ok(code) => code,
        Err(error) => {
            eprintln!("{error}\n{HELP}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod argument_tests {
    use super::*;

    fn parse_args(args: &[&str]) -> Result<Options, String> {
        parse(args.iter().map(|s| (*s).to_owned()))
    }

    #[test]
    fn parses_defaults_and_repeatable_inputs() {
        let options = parse_args(&[
            "--input",
            "part-a.jsonl",
            "--input",
            "blocks",
            "--output",
            "out",
            "--check-groups",
        ])
        .unwrap();
        assert_eq!(
            options.inputs,
            vec![PathBuf::from("part-a.jsonl"), PathBuf::from("blocks")]
        );
        assert_eq!(options.output, PathBuf::from("out"));
        assert_eq!(options.schema_version, 6);
        assert_eq!(options.profile, CapabilityProfile::CommanderReview);
        assert!(options.threads >= 1);
        assert!(options.check_groups);
    }

    #[test]
    fn parses_explicit_profile_schema_and_threads() {
        let options = parse_args(&[
            "--input",
            "cards.json",
            "--output",
            "out",
            "--schema-version",
            "5",
            "--profile",
            "commander_duel",
            "--threads",
            "4",
        ])
        .unwrap();
        assert_eq!(options.schema_version, 5);
        assert_eq!(options.profile, CapabilityProfile::CommanderDuel);
        assert_eq!(options.threads, 4);
        assert!(!options.check_groups);
    }

    #[test]
    fn rejects_invalid_arguments() {
        for invalid in [
            &["--output", "out"][..],
            &["--input", "cards.json"][..],
            &["--input", "cards.json", "--output", "out", "--schema-version", "0"][..],
            &["--input", "cards.json", "--output", "out", "--schema-version", "7"][..],
            &["--input", "cards.json", "--output", "out", "--profile", "bogus"][..],
            &["--input", "cards.json", "--output", "out", "--threads", "0"][..],
            &["--input", "cards.json", "--output", "out", "--unknown", "1"][..],
            &[
                "--input",
                "cards.json",
                "--output",
                "out",
                "--check-groups",
                "--check-groups",
            ][..],
        ] {
            assert!(parse_args(invalid).is_err(), "expected error for {invalid:?}");
        }
    }
}
