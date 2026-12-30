//! Standalone CPython-free CLI for the Rust V6 lowering, strict projection, and gap-ranking pipeline.

#[cfg(feature = "python")]
compile_error!("Build np_project with --no-default-features --features native-game");

use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fmt::Write as _;
use std::fs::{self, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use _np_rules_native::game::{
    artifacts::{CapabilityProfile, Keyword},
    lowering::{
        CardStatus,
        context::{is_kindred_type_name, keyword_from_name},
        project::{
            DeckConfigInput, PackEmitConfig, PackProvenanceInput, PackScope, ProgramMetadata,
            ProjectedCardRow, ProjectedPackCard, ProjectionInput, ProjectionOptions,
            ProjectionSummary, decode_capture_value, decode_capture_value_with_metadata,
            emit_verified_pack, finalize_summary, for_each_capture_jsonl,
            for_each_capture_jsonl_with_metadata, load_baseline_summary,
            project_batch_for_pack_parallel, project_batch_parallel,
        },
        rank::{
            BehaviorRankEntry, CapabilityDemandEntry, GapRankingReport, GroupBreakdown,
            ProjectionDiff, RefusalRankEntry, TemplateRankEntry, diff_summaries, rank_projection,
            verify_checked_groups,
        },
    },
};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::Value;

const HELP: &str = "np_project --input PATH [--input PATH ...] --output DIR [--schema-version 1..=6] [--profile commander_review|commander_duel|traditional] [--threads N] [--format json|jsonl] [--diff-baseline PATH] [--check-groups] [--emit-pack PATH ...]
  --input PATH            Input .json/.jsonl file or directory of *.jsonl block files (repeatable)
  --output DIR            Directory to write summary.json (or results.jsonl + summary.json), demand.json, refusal-reasons.json, and optional diff.json atomically
  --schema-version 1..=6  Target card pack schema version (default: 6)
  --profile NAME          Capability profile: commander_review|commander_duel|traditional (default: commander_review)
  --threads N             Worker thread count (default: available parallelism)
  --format json|jsonl     Output format: monolithic summary.json (default) or streaming results.jsonl + compact summary.json
  --diff-baseline PATH    Compare against a prior summary.json, results.jsonl, or output directory and emit diff.json
  --check-groups          Run rank::verify_checked_groups and exit nonzero on invariant violation
  --emit-pack PATH        Emit a self-verified playable pack.json atomically to PATH
  --provenance PATH       JSON file with PackProvenanceInput fields (requires --emit-pack)
  --rules-manifest PATH   rules/manifest.json fallback for rules/oracle/rulings SHA-256 (requires --emit-pack)
  --source-revision HEX40 40-char lowercase hex source revision override (requires --emit-pack)
  --capability-evidence-sha256 HEX64  64-char lowercase hex capability evidence fallback (requires --emit-pack)
  --self-producer-hash    SHA-256 the current executable for producer_extension_sha256 when unset (requires --emit-pack)
  --decks PATH            JSON file { \"decks\": [...] } or [...] of deck definitions (requires --emit-pack)
  --pack-scope SCOPE      Pack card scope: lowered|decks-only (default: lowered; requires --emit-pack)
  --allow-partial-pack    Emit pack with lowered cards even if some inputs are blocked (requires --emit-pack)
  --pack-receipt PATH     Optional JSON path to write PackEmitReceipt atomically (requires --emit-pack)";

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum OutputFormat {
    Json,
    Jsonl,
}

impl OutputFormat {
    fn parse(raw: &str) -> Result<Self, String> {
        match raw {
            "json" => Ok(Self::Json),
            "jsonl" => Ok(Self::Jsonl),
            _ => Err("--format must be json or jsonl".to_owned()),
        }
    }
}

struct Options {
    inputs: Vec<PathBuf>,
    output: PathBuf,
    schema_version: u16,
    profile: CapabilityProfile,
    threads: usize,
    format: OutputFormat,
    diff_baseline: Option<PathBuf>,
    check_groups: bool,
    emit_pack: Option<PathBuf>,
    provenance: Option<PathBuf>,
    rules_manifest: Option<PathBuf>,
    source_revision: Option<String>,
    capability_evidence_sha256: Option<String>,
    self_producer_hash: bool,
    decks: Option<PathBuf>,
    pack_scope: PackScope,
    allow_partial_pack: bool,
    pack_receipt: Option<PathBuf>,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
struct StatusBreakdown {
    cards_total: usize,
    strict_passed: usize,
    lowered: usize,
    strict_failed: usize,
    blocked_native: usize,
    blocked_native_pre_strict: usize,
    blocked_upstream: usize,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
struct CoverageBucket {
    total: usize,
    strict_passed: usize,
    lowered: usize,
    strict_failed: usize,
    blocked_native: usize,
    blocked_upstream: usize,
}

impl CoverageBucket {
    fn record(&mut self, status: CardStatus, strict_failed: bool) {
        self.total += 1;
        if strict_failed {
            self.strict_failed += 1;
        }
        match status {
            CardStatus::Lowered => {
                self.lowered += 1;
                if !strict_failed {
                    self.strict_passed += 1;
                }
            }
            CardStatus::BlockedNative => self.blocked_native += 1,
            CardStatus::BlockedUpstream => self.blocked_upstream += 1,
        }
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
struct CoverageReport {
    kindred: CoverageBucket,
    world: CoverageBucket,
    saga: CoverageBucket,
    battle: CoverageBucket,
    planeswalker: CoverageBucket,
    s01_any_keyword: CoverageBucket,
    s01_keywords_seen_of_40: usize,
    s01_keywords_with_lowered_of_40: usize,
    s01_keywords: BTreeMap<String, CoverageBucket>,
    coverage_sha256: String,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize)]
struct StatusDeltas {
    strict_passed: isize,
    lowered: isize,
    strict_failed: isize,
    blocked_native: isize,
    blocked_native_pre_strict: isize,
    blocked_upstream: isize,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
struct CoverageBucketDelta {
    total: isize,
    lowered: isize,
    strict_failed: isize,
    blocked_native: isize,
    blocked_upstream: isize,
}

impl CoverageBucketDelta {
    fn between(base: &CoverageBucket, curr: &CoverageBucket) -> Self {
        Self {
            total: curr.total as isize - base.total as isize,
            lowered: curr.lowered as isize - base.lowered as isize,
            strict_failed: curr.strict_failed as isize - base.strict_failed as isize,
            blocked_native: curr.blocked_native as isize - base.blocked_native as isize,
            blocked_upstream: curr.blocked_upstream as isize - base.blocked_upstream as isize,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
struct CoverageDeltas {
    kindred: CoverageBucketDelta,
    world: CoverageBucketDelta,
    saga: CoverageBucketDelta,
    battle: CoverageBucketDelta,
    planeswalker: CoverageBucketDelta,
    s01_any_keyword: CoverageBucketDelta,
    s01_keywords_seen_delta: isize,
    s01_keywords_with_lowered_delta: isize,
}

#[derive(Clone, Debug, Default)]
struct CardFeatureFlags {
    is_kindred: bool,
    is_world: bool,
    is_saga: bool,
    is_battle: bool,
    is_planeswalker: bool,
    s01_keywords: BTreeSet<String>,
}

const ALL_S01_KEYWORDS: [(&str, Keyword); 40] = [
    ("annihilator", Keyword::Annihilator),
    ("battle_cry", Keyword::BattleCry),
    ("cascade", Keyword::Cascade),
    ("changeling", Keyword::Changeling),
    ("convoke", Keyword::Convoke),
    ("decayed", Keyword::Decayed),
    ("delve", Keyword::Delve),
    ("dethrone", Keyword::Dethrone),
    ("devoid", Keyword::Devoid),
    ("exalted", Keyword::Exalted),
    ("extort", Keyword::Extort),
    ("fear", Keyword::Fear),
    ("flanking", Keyword::Flanking),
    ("flash", Keyword::Flash),
    ("forestwalk", Keyword::Forestwalk),
    ("horsemanship", Keyword::Horsemanship),
    ("infect", Keyword::Infect),
    ("intimidate", Keyword::Intimidate),
    ("islandwalk", Keyword::Islandwalk),
    ("melee", Keyword::Melee),
    ("modular", Keyword::Modular),
    ("mountainwalk", Keyword::Mountainwalk),
    ("myriad", Keyword::Myriad),
    ("persist", Keyword::Persist),
    ("plainswalk", Keyword::Plainswalk),
    ("protection", Keyword::Protection),
    ("prowess", Keyword::Prowess),
    ("rebound", Keyword::Rebound),
    ("riot", Keyword::Riot),
    ("shadow", Keyword::Shadow),
    ("skulk", Keyword::Skulk),
    ("split_second", Keyword::SplitSecond),
    ("storm", Keyword::Storm),
    ("sunburst", Keyword::Sunburst),
    ("swampwalk", Keyword::Swampwalk),
    ("toxic", Keyword::Toxic),
    ("training", Keyword::Training),
    ("undying", Keyword::Undying),
    ("ward", Keyword::Ward),
    ("wither", Keyword::Wither),
];

fn s01_keyword_canonical_name(raw: &str) -> Option<&'static str> {
    let keyword = keyword_from_name(raw)?;
    ALL_S01_KEYWORDS
        .iter()
        .find(|(_, candidate)| *candidate == keyword)
        .map(|(name, _)| *name)
}

fn scan_type_line(type_line: &str, flags: &mut CardFeatureFlags) {
    for raw_token in type_line.split(|c: char| !c.is_ascii_alphabetic() && c != '-') {
        if raw_token.is_empty() {
            continue;
        }
        if is_kindred_type_name(raw_token) {
            flags.is_kindred = true;
        } else if raw_token.eq_ignore_ascii_case("world") {
            flags.is_world = true;
        } else if raw_token.eq_ignore_ascii_case("saga") {
            flags.is_saga = true;
        } else if raw_token.eq_ignore_ascii_case("battle") {
            flags.is_battle = true;
        } else if raw_token.eq_ignore_ascii_case("planeswalker") {
            flags.is_planeswalker = true;
        }
    }
}

fn extract_input_features(input: &ProjectionInput) -> CardFeatureFlags {
    let mut flags = CardFeatureFlags::default();
    scan_type_line(&input.record.type_line, &mut flags);
    for kw in &input.record.keywords {
        if let Some(name) = s01_keyword_canonical_name(kw) {
            flags.s01_keywords.insert(name.to_owned());
        }
    }
    for face in input.record.faces.iter().chain(&input.program.faces) {
        scan_type_line(&face.type_line, &mut flags);
        for kw in &face.keywords {
            if let Some(name) = s01_keyword_canonical_name(kw) {
                flags.s01_keywords.insert(name.to_owned());
            }
        }
    }
    flags
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing hex bytes into a String succeeds");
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

fn compute_coverage_sha256(coverage: &CoverageReport) -> String {
    let mut payload =
        serde_json::to_value(coverage).expect("CoverageReport serializes cleanly to JSON");
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("coverage_sha256");
    }
    canonical_sha256_hex(&payload)
}

fn compute_combined_report_sha256(
    summary_sha256: &str,
    report_sha256: &str,
    coverage_sha256: &str,
    diff_sha256: Option<&str>,
) -> String {
    let mut payload = serde_json::Map::new();
    payload.insert("summary_sha256".to_owned(), Value::String(summary_sha256.to_owned()));
    payload.insert("report_sha256".to_owned(), Value::String(report_sha256.to_owned()));
    payload.insert("coverage_sha256".to_owned(), Value::String(coverage_sha256.to_owned()));
    if let Some(diff_sha) = diff_sha256 {
        payload.insert("diff_sha256".to_owned(), Value::String(diff_sha.to_owned()));
    }
    canonical_sha256_hex(&Value::Object(payload))
}

fn compute_status_breakdown(summary: &ProjectionSummary) -> StatusBreakdown {
    let blocked_native_pre_strict = summary
        .blocked_native
        .saturating_sub(summary.strict_validation_failed);
    StatusBreakdown {
        cards_total: summary.cards_total,
        strict_passed: summary.lowered,
        lowered: summary.lowered,
        strict_failed: summary.strict_validation_failed,
        blocked_native: summary.blocked_native,
        blocked_native_pre_strict,
        blocked_upstream: summary.blocked_upstream,
    }
}

fn build_coverage_report(
    summary: &ProjectionSummary,
    feature_map: &mut BTreeMap<String, CardFeatureFlags>,
) -> CoverageReport {
    let s01_keywords: BTreeMap<String, CoverageBucket> = ALL_S01_KEYWORDS
        .iter()
        .map(|(name, _)| ((*name).to_owned(), CoverageBucket::default()))
        .collect();
    let mut report = CoverageReport {
        s01_keywords,
        ..CoverageReport::default()
    };
    let mut seen = BTreeSet::new();

    for row in &summary.cards {
        if !seen.insert(row.oracle_id.as_str()) {
            continue;
        }
        let flags = feature_map.entry(row.oracle_id.clone()).or_default();
        for finding in &row.findings {
            for kw in &finding.keywords {
                if let Some(name) = s01_keyword_canonical_name(kw) {
                    flags.s01_keywords.insert(name.to_owned());
                }
            }
        }
        let strict_failed = !row.strict_issues.is_empty();
        if flags.is_kindred {
            report.kindred.record(row.status, strict_failed);
        }
        if flags.is_world {
            report.world.record(row.status, strict_failed);
        }
        if flags.is_saga {
            report.saga.record(row.status, strict_failed);
        }
        if flags.is_battle {
            report.battle.record(row.status, strict_failed);
        }
        if flags.is_planeswalker {
            report.planeswalker.record(row.status, strict_failed);
        }
        if !flags.s01_keywords.is_empty() {
            report.s01_any_keyword.record(row.status, strict_failed);
            for kw_name in &flags.s01_keywords {
                if let Some(bucket) = report.s01_keywords.get_mut(kw_name) {
                    bucket.record(row.status, strict_failed);
                }
            }
        }
    }

    report.s01_keywords_seen_of_40 = report
        .s01_keywords
        .values()
        .filter(|bucket| bucket.total > 0)
        .count();
    report.s01_keywords_with_lowered_of_40 = report
        .s01_keywords
        .values()
        .filter(|bucket| bucket.lowered > 0)
        .count();
    report.coverage_sha256 = compute_coverage_sha256(&report);
    report
}

fn verify_coverage_invariants(
    summary: &ProjectionSummary,
    status_breakdown: &StatusBreakdown,
    coverage: &CoverageReport,
) -> Result<(), String> {
    if status_breakdown.strict_passed
        + status_breakdown.strict_failed
        + status_breakdown.blocked_native_pre_strict
        + status_breakdown.blocked_upstream
        != status_breakdown.cards_total
    {
        return Err(format!(
            "status breakdown partition failed: {} + {} + {} + {} != {}",
            status_breakdown.strict_passed,
            status_breakdown.strict_failed,
            status_breakdown.blocked_native_pre_strict,
            status_breakdown.blocked_upstream,
            status_breakdown.cards_total
        ));
    }
    if status_breakdown.strict_passed != summary.lowered
        || status_breakdown.strict_failed != summary.strict_validation_failed
        || status_breakdown.strict_failed + status_breakdown.blocked_native_pre_strict
            != summary.blocked_native
        || status_breakdown.blocked_upstream != summary.blocked_upstream
    {
        return Err("status breakdown disagrees with ProjectionSummary counts".to_owned());
    }
    if coverage.s01_keywords.len() != 40 {
        return Err(format!(
            "expected exactly 40 S01 keyword buckets, got {}",
            coverage.s01_keywords.len()
        ));
    }
    let check_bucket = |label: &str, bucket: &CoverageBucket| -> Result<(), String> {
        if bucket.lowered + bucket.blocked_native + bucket.blocked_upstream != bucket.total {
            return Err(format!(
                "coverage bucket {label} partition failed: {} + {} + {} != {}",
                bucket.lowered, bucket.blocked_native, bucket.blocked_upstream, bucket.total
            ));
        }
        if bucket.strict_failed > bucket.blocked_native {
            return Err(format!(
                "coverage bucket {label} strict_failed ({}) > blocked_native ({})",
                bucket.strict_failed, bucket.blocked_native
            ));
        }
        if bucket.strict_passed != bucket.lowered {
            return Err(format!(
                "coverage bucket {label} strict_passed ({}) != lowered ({})",
                bucket.strict_passed, bucket.lowered
            ));
        }
        if bucket.total > summary.cards_total {
            return Err(format!(
                "coverage bucket {label} total ({}) > cards_total ({})",
                bucket.total, summary.cards_total
            ));
        }
        Ok(())
    };
    check_bucket("kindred", &coverage.kindred)?;
    check_bucket("world", &coverage.world)?;
    check_bucket("saga", &coverage.saga)?;
    check_bucket("battle", &coverage.battle)?;
    check_bucket("planeswalker", &coverage.planeswalker)?;
    check_bucket("s01_any_keyword", &coverage.s01_any_keyword)?;
    for (kw_name, bucket) in &coverage.s01_keywords {
        check_bucket(kw_name, bucket)?;
    }
    let expected_sha = compute_coverage_sha256(coverage);
    if coverage.coverage_sha256 != expected_sha {
        return Err(format!(
            "coverage sha256 mismatch: expected {expected_sha}, got {}",
            coverage.coverage_sha256
        ));
    }
    Ok(())
}

fn load_baseline_coverage(path: &Path) -> Option<CoverageReport> {
    let summary_path = if path.is_dir() {
        path.join("summary.json")
    } else if path
        .extension()
        .and_then(|ext| ext.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("jsonl"))
    {
        path.parent().unwrap_or_else(|| Path::new(".")).join("summary.json")
    } else {
        path.to_path_buf()
    };
    let bytes = fs::read(summary_path).ok()?;
    let value: Value = serde_json::from_slice(&bytes).ok()?;
    let cov = value.get("coverage")?.clone();
    serde_json::from_value(cov).ok()
}

#[derive(Serialize)]
struct EnrichedSummaryArtifact<'a> {
    #[serde(flatten)]
    summary: &'a ProjectionSummary,
    status_breakdown: &'a StatusBreakdown,
    coverage: &'a CoverageReport,
    coverage_sha256: &'a str,
    report_sha256: &'a str,
    combined_report_sha256: &'a str,
}

#[derive(Serialize)]
struct JsonlSummaryMetadata<'a> {
    format: &'static str,
    results_file: &'static str,
    schema_version: u16,
    profile: &'a str,
    cards_total: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    strict_validation_failed: usize,
    status_breakdown: &'a StatusBreakdown,
    coverage: &'a CoverageReport,
    sha256: &'a str,
    coverage_sha256: &'a str,
    report_sha256: &'a str,
    combined_report_sha256: &'a str,
}

#[derive(Serialize)]
struct DemandArtifact<'a> {
    cards_checked: usize,
    commander_legal_checked: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    strict_validation_failed: usize,
    status_breakdown: &'a StatusBreakdown,
    coverage: &'a CoverageReport,
    all_cards: &'a GroupBreakdown,
    commander_legal: &'a GroupBreakdown,
    capabilities: &'a [CapabilityDemandEntry],
    behaviors: &'a [BehaviorRankEntry],
    solo_behaviors: &'a [BehaviorRankEntry],
    solo_templates: &'a [TemplateRankEntry],
    coverage_sha256: &'a str,
    report_sha256: &'a str,
    combined_report_sha256: &'a str,
}

#[derive(Serialize)]
struct RefusalReasonsArtifact<'a> {
    cards_checked: usize,
    commander_legal_checked: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    strict_validation_failed: usize,
    status_breakdown: &'a StatusBreakdown,
    coverage: &'a CoverageReport,
    single_rejected_ability_cards: usize,
    multi_rejected_ability_cards: usize,
    card_level_only_blocks: usize,
    all_cards: &'a GroupBreakdown,
    commander_legal: &'a GroupBreakdown,
    all_reasons: &'a [RefusalRankEntry],
    solo_reasons: &'a [RefusalRankEntry],
    solo_templates: &'a [TemplateRankEntry],
    only_card_level: &'a [RefusalRankEntry],
    coverage_sha256: &'a str,
    report_sha256: &'a str,
    combined_report_sha256: &'a str,
}

#[derive(Serialize)]
struct EnrichedDiffArtifact {
    #[serde(flatten)]
    diff: ProjectionDiff,
    status_deltas: StatusDeltas,
    #[serde(skip_serializing_if = "Option::is_none")]
    coverage_deltas: Option<CoverageDeltas>,
    diff_sha256: String,
    combined_report_sha256: String,
}

#[derive(Serialize)]
struct Receipt<'a> {
    format: OutputFormat,
    cards_total: usize,
    strict_passed: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_native_pre_strict: usize,
    blocked_upstream: usize,
    strict_validation_failed: usize,
    kindred_total: usize,
    kindred_lowered: usize,
    kindred_blocked_native: usize,
    kindred_blocked_upstream: usize,
    world_total: usize,
    saga_total: usize,
    battle_total: usize,
    s01_keywords_seen_of_40: usize,
    s01_keywords_with_lowered_of_40: usize,
    s01_keyword_card_total: usize,
    s01_keyword_card_lowered: usize,
    single_gap_cards: usize,
    multi_gap_cards: usize,
    card_level_only: usize,
    commander_legal_checked: usize,
    commander_legal_lowered: usize,
    solo_templates: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    diff_net_delta: Option<isize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    diff_newly_lowered: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    diff_regressed: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    diff_still_blocked: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    diff_sha256: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pack_fingerprint: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pack_cards: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pack_tokens: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pack_decks: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pack_skipped_cards: Option<usize>,
    elapsed_ms: f64,
    threads: usize,
    summary_sha256: &'a str,
    coverage_sha256: &'a str,
    report_sha256: &'a str,
    combined_report_sha256: &'a str,
}

fn parse_pack_scope(raw: &str) -> Result<PackScope, String> {
    match raw {
        "lowered" => Ok(PackScope::Lowered),
        "decks-only" => Ok(PackScope::DecksOnly),
        _ => Err("--pack-scope must be lowered or decks-only".to_owned()),
    }
}

fn is_lower_hex(raw: &str, expected_len: usize) -> bool {
    raw.len() == expected_len && raw.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn parse(mut arguments: impl Iterator<Item = String>) -> Result<Options, String> {
    let mut fields = BTreeMap::new();
    let mut inputs = Vec::new();
    let mut check_groups = false;
    let mut self_producer_hash = false;
    let mut allow_partial_pack = false;

    while let Some(flag) = arguments.next() {
        match flag.as_str() {
            "--check-groups" => {
                if check_groups {
                    return Err("--check-groups may be supplied only once".to_owned());
                }
                check_groups = true;
            }
            "--self-producer-hash" => {
                if self_producer_hash {
                    return Err("--self-producer-hash may be supplied only once".to_owned());
                }
                self_producer_hash = true;
            }
            "--allow-partial-pack" => {
                if allow_partial_pack {
                    return Err("--allow-partial-pack may be supplied only once".to_owned());
                }
                allow_partial_pack = true;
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
            "--output"
            | "--schema-version"
            | "--profile"
            | "--threads"
            | "--format"
            | "--diff-baseline"
            | "--emit-pack"
            | "--provenance"
            | "--rules-manifest"
            | "--source-revision"
            | "--capability-evidence-sha256"
            | "--decks"
            | "--pack-scope"
            | "--pack-receipt" => {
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

    let format = match fields.remove("--format") {
        Some(raw) => OutputFormat::parse(&raw)?,
        None => OutputFormat::Json,
    };

    let diff_baseline = match fields.remove("--diff-baseline") {
        Some(raw) => {
            if raw.trim().is_empty() {
                return Err("--diff-baseline requires a nonempty path".to_owned());
            }
            Some(PathBuf::from(raw))
        }
        None => None,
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

    let non_empty_path = |raw: String, flag: &str| -> Result<PathBuf, String> {
        if raw.trim().is_empty() {
            return Err(format!("{flag} requires a nonempty path"));
        }
        Ok(PathBuf::from(raw))
    };

    let emit_pack = match fields.remove("--emit-pack") {
        Some(raw) => {
            let path = non_empty_path(raw, "--emit-pack")?;
            if path == output {
                return Err("--emit-pack must be distinct from --output directory".to_owned());
            }
            Some(path)
        }
        None => None,
    };

    let provenance = fields
        .remove("--provenance")
        .map(|raw| non_empty_path(raw, "--provenance"))
        .transpose()?;
    let rules_manifest = fields
        .remove("--rules-manifest")
        .map(|raw| non_empty_path(raw, "--rules-manifest"))
        .transpose()?;
    let source_revision = match fields.remove("--source-revision") {
        Some(raw) => {
            if !is_lower_hex(&raw, 40) {
                return Err("--source-revision requires 40 lowercase hex characters".to_owned());
            }
            Some(raw)
        }
        None => None,
    };
    let capability_evidence_sha256 = match fields.remove("--capability-evidence-sha256") {
        Some(raw) => {
            if !is_lower_hex(&raw, 64) {
                return Err(
                    "--capability-evidence-sha256 requires 64 lowercase hex characters".to_owned(),
                );
            }
            Some(raw)
        }
        None => None,
    };
    let decks = fields
        .remove("--decks")
        .map(|raw| non_empty_path(raw, "--decks"))
        .transpose()?;
    let raw_pack_scope = fields.remove("--pack-scope");
    let pack_scope = match raw_pack_scope.as_deref() {
        Some(raw) => parse_pack_scope(raw)?,
        None => PackScope::Lowered,
    };
    let pack_receipt = fields
        .remove("--pack-receipt")
        .map(|raw| non_empty_path(raw, "--pack-receipt"))
        .transpose()?;

    if emit_pack.is_none() {
        if provenance.is_some() {
            return Err("--provenance requires --emit-pack".to_owned());
        }
        if rules_manifest.is_some() {
            return Err("--rules-manifest requires --emit-pack".to_owned());
        }
        if source_revision.is_some() {
            return Err("--source-revision requires --emit-pack".to_owned());
        }
        if capability_evidence_sha256.is_some() {
            return Err("--capability-evidence-sha256 requires --emit-pack".to_owned());
        }
        if self_producer_hash {
            return Err("--self-producer-hash requires --emit-pack".to_owned());
        }
        if decks.is_some() {
            return Err("--decks requires --emit-pack".to_owned());
        }
        if raw_pack_scope.is_some() {
            return Err("--pack-scope requires --emit-pack".to_owned());
        }
        if allow_partial_pack {
            return Err("--allow-partial-pack requires --emit-pack".to_owned());
        }
        if pack_receipt.is_some() {
            return Err("--pack-receipt requires --emit-pack".to_owned());
        }
    }

    if pack_scope == PackScope::DecksOnly && decks.is_none() {
        return Err("--pack-scope decks-only requires --decks".to_owned());
    }

    if decks.is_some() && profile != CapabilityProfile::CommanderReview {
        return Err("--decks is only supported with --profile commander_review".to_owned());
    }

    if let Some((flag, _)) = fields.first_key_value() {
        return Err(format!("{flag} is unavailable for this invocation"));
    }

    Ok(Options {
        inputs,
        output,
        schema_version,
        profile,
        threads,
        format,
        diff_baseline,
        check_groups,
        emit_pack,
        provenance,
        rules_manifest,
        source_revision,
        capability_evidence_sha256,
        self_producer_hash,
        decks,
        pack_scope,
        allow_partial_pack,
        pack_receipt,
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

/// Stream inputs in bounded batches so heavy `CardProgram` JSON trees are dropped
/// immediately after parallel lowering into compact `ProjectedCardRow` values.
fn project_inputs_bounded(
    paths: &[PathBuf],
    projection_options: &ProjectionOptions,
) -> Result<(ProjectionSummary, BTreeMap<String, CardFeatureFlags>), String> {
    let batch_limit = projection_options
        .threads
        .saturating_mul(64)
        .clamp(64, 1024);
    let mut batch: Vec<ProjectionInput> = Vec::with_capacity(batch_limit);
    let mut rows: Vec<ProjectedCardRow> = Vec::new();
    let mut features: BTreeMap<String, CardFeatureFlags> = BTreeMap::new();

    let mut flush = |batch: &mut Vec<ProjectionInput>| {
        if !batch.is_empty() {
            for input in batch.iter() {
                let extracted = extract_input_features(input);
                let entry = features.entry(input.record.oracle_id.clone()).or_default();
                entry.is_kindred |= extracted.is_kindred;
                entry.is_world |= extracted.is_world;
                entry.is_saga |= extracted.is_saga;
                entry.is_battle |= extracted.is_battle;
                entry.is_planeswalker |= extracted.is_planeswalker;
                entry.s01_keywords.extend(extracted.s01_keywords);
            }
            rows.extend(project_batch_parallel(batch, projection_options));
            batch.clear();
        }
    };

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
                for_each_capture_jsonl(&file, |input| {
                    batch.push(input);
                    if batch.len() >= batch_limit {
                        flush(&mut batch);
                    }
                    Ok(())
                })?;
            }
        } else if path.is_file() {
            let ext = path
                .extension()
                .and_then(|ext| ext.to_str())
                .map(str::to_ascii_lowercase);
            match ext.as_deref() {
                Some("jsonl") => {
                    for_each_capture_jsonl(path, |input| {
                        batch.push(input);
                        if batch.len() >= batch_limit {
                            flush(&mut batch);
                        }
                        Ok(())
                    })?;
                }
                Some("json") => {
                    for input in load_capture_json(path)? {
                        batch.push(input);
                        if batch.len() >= batch_limit {
                            flush(&mut batch);
                        }
                    }
                }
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

    flush(&mut batch);
    Ok((finalize_summary(rows, projection_options), features))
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

fn load_capture_json_with_metadata(
    path: &Path,
) -> Result<Vec<(ProjectionInput, ProgramMetadata)>, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("failed to read input JSON {}: {error}", path.display()))?;
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid JSON in {}: {error}", path.display()))?;
    match value {
        Value::Array(items) => {
            let mut inputs = Vec::with_capacity(items.len());
            for (index, item) in items.into_iter().enumerate() {
                inputs.push(decode_capture_value_with_metadata(item, path, index + 1)?);
            }
            Ok(inputs)
        }
        Value::Object(_) => Ok(vec![decode_capture_value_with_metadata(value, path, 1)?]),
        _ => Err(format!(
            "{} must contain a JSON object or array of objects",
            path.display()
        )),
    }
}

fn project_inputs_for_pack(
    paths: &[PathBuf],
    projection_options: &ProjectionOptions,
) -> Result<
    (
        ProjectionSummary,
        BTreeMap<String, CardFeatureFlags>,
        Vec<ProjectedPackCard>,
    ),
    String,
> {
    let batch_limit = projection_options
        .threads
        .saturating_mul(64)
        .clamp(64, 1024);
    let mut batch: Vec<(ProjectionInput, ProgramMetadata)> = Vec::with_capacity(batch_limit);
    let mut rows: Vec<ProjectedCardRow> = Vec::new();
    let mut pack_cards: Vec<ProjectedPackCard> = Vec::new();
    let mut features: BTreeMap<String, CardFeatureFlags> = BTreeMap::new();

    let mut flush = |batch: &mut Vec<(ProjectionInput, ProgramMetadata)>| {
        if !batch.is_empty() {
            for (input, _) in batch.iter() {
                let extracted = extract_input_features(input);
                let entry = features.entry(input.record.oracle_id.clone()).or_default();
                entry.is_kindred |= extracted.is_kindred;
                entry.is_world |= extracted.is_world;
                entry.is_saga |= extracted.is_saga;
                entry.is_battle |= extracted.is_battle;
                entry.is_planeswalker |= extracted.is_planeswalker;
                entry.s01_keywords.extend(extracted.s01_keywords);
            }
            let projected = project_batch_for_pack_parallel(batch, projection_options);
            rows.reserve(projected.len());
            pack_cards.reserve(projected.len());
            for item in projected {
                rows.push(item.row.clone());
                pack_cards.push(item);
            }
            batch.clear();
        }
    };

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
                for_each_capture_jsonl_with_metadata(&file, |input, metadata| {
                    batch.push((input, metadata));
                    if batch.len() >= batch_limit {
                        flush(&mut batch);
                    }
                    Ok(())
                })?;
            }
        } else if path.is_file() {
            let ext = path
                .extension()
                .and_then(|ext| ext.to_str())
                .map(str::to_ascii_lowercase);
            match ext.as_deref() {
                Some("jsonl") => {
                    for_each_capture_jsonl_with_metadata(path, |input, metadata| {
                        batch.push((input, metadata));
                        if batch.len() >= batch_limit {
                            flush(&mut batch);
                        }
                        Ok(())
                    })?;
                }
                Some("json") => {
                    for item in load_capture_json_with_metadata(path)? {
                        batch.push(item);
                        if batch.len() >= batch_limit {
                            flush(&mut batch);
                        }
                    }
                }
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

    flush(&mut batch);
    Ok((finalize_summary(rows, projection_options), features, pack_cards))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DecksFileWrapper {
    decks: Vec<DeckConfigInput>,
}

fn load_provenance_input(path: &Path) -> Result<PackProvenanceInput, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("failed to read provenance JSON {}: {error}", path.display()))?;
    serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid provenance JSON in {}: {error}", path.display()))
}

fn apply_rules_manifest(
    provenance: &mut PackProvenanceInput,
    manifest: &Value,
) -> Result<(), String> {
    let extract_string = |value: Option<&Value>, label: &str| -> Result<Option<String>, String> {
        match value {
            None | Some(Value::Null) => Ok(None),
            Some(Value::String(s)) => Ok(Some(s.clone())),
            Some(_) => Err(format!("rules manifest field {label} must be a string")),
        }
    };

    if provenance.rules_source_sha256.is_none() {
        provenance.rules_source_sha256 =
            extract_string(manifest.get("source_sha256"), "source_sha256")?;
    }
    let snapshot = manifest.get("card_data_snapshot");
    if provenance.oracle_source_sha256.is_none() {
        provenance.oracle_source_sha256 = extract_string(
            snapshot
                .and_then(|s| s.get("oracle_bulk"))
                .and_then(|b| b.get("sha256")),
            "card_data_snapshot.oracle_bulk.sha256",
        )?;
    }
    if provenance.rulings_source_sha256.is_none() {
        provenance.rulings_source_sha256 = extract_string(
            snapshot
                .and_then(|s| s.get("rulings_bulk"))
                .and_then(|b| b.get("sha256")),
            "card_data_snapshot.rulings_bulk.sha256",
        )?;
    }
    Ok(())
}

fn load_rules_manifest(path: &Path) -> Result<Value, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("failed to read rules manifest {}: {error}", path.display()))?;
    serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid rules manifest JSON in {}: {error}", path.display()))
}

fn load_decks_config(path: &Path) -> Result<Vec<DeckConfigInput>, String> {
    let bytes = fs::read(path)
        .map_err(|error| format!("failed to read decks JSON {}: {error}", path.display()))?;
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid decks JSON in {}: {error}", path.display()))?;
    match value {
        Value::Array(_) => serde_json::from_value::<Vec<DeckConfigInput>>(value)
            .map_err(|error| format!("invalid decks array in {}: {error}", path.display())),
        Value::Object(_) => serde_json::from_value::<DecksFileWrapper>(value)
            .map(|wrapper| wrapper.decks)
            .map_err(|error| format!("invalid decks object in {}: {error}", path.display())),
        _ => Err(format!(
            "{} must contain a JSON object {{\"decks\": [...]}} or array",
            path.display()
        )),
    }
}

fn build_pack_emit_config(options: &Options) -> Result<PackEmitConfig, String> {
    let mut provenance = match options.provenance.as_deref() {
        Some(path) => load_provenance_input(path)?,
        None => PackProvenanceInput::default(),
    };
    if let Some(manifest_path) = options.rules_manifest.as_deref() {
        let manifest = load_rules_manifest(manifest_path)?;
        apply_rules_manifest(&mut provenance, &manifest)?;
    }
    if let Some(source_revision) = options.source_revision.as_deref() {
        provenance.source_revision = Some(source_revision.to_owned());
    }
    if provenance.capability_evidence_fingerprint.is_none() {
        if let Some(evidence) = options.capability_evidence_sha256.as_deref() {
            provenance.capability_evidence_fingerprint = Some(evidence.to_owned());
        }
    }
    if options.self_producer_hash && provenance.producer_extension_sha256.is_none() {
        let exe_path = env::current_exe()
            .map_err(|error| format!("failed to resolve current executable path: {error}"))?;
        let exe_bytes = fs::read(&exe_path).map_err(|error| {
            format!(
                "failed to read current executable {} for --self-producer-hash: {error}",
                exe_path.display()
            )
        })?;
        provenance.producer_extension_sha256 = Some(sha256_hex(&exe_bytes));
    }

    let decks = match options.decks.as_deref() {
        Some(path) => load_decks_config(path)?,
        None => Vec::new(),
    };

    Ok(PackEmitConfig {
        schema_version: options.schema_version,
        profile: options.profile,
        scope: options.pack_scope,
        allow_partial: options.allow_partial_pack,
        provenance,
        decks,
    })
}

fn write_outputs(
    dir: &Path,
    format: OutputFormat,
    summary: &ProjectionSummary,
    status_breakdown: &StatusBreakdown,
    coverage: &CoverageReport,
    report: &GapRankingReport,
    combined_report_sha256: &str,
    diff: Option<&EnrichedDiffArtifact>,
) -> Result<(), String> {
    fs::create_dir_all(dir)
        .map_err(|error| format!("failed to create output directory {}: {error}", dir.display()))?;

    let demand = DemandArtifact {
        cards_checked: report.cards_checked,
        commander_legal_checked: report.commander_legal_checked,
        lowered: report.lowered,
        blocked_native: report.blocked_native,
        blocked_upstream: report.blocked_upstream,
        strict_validation_failed: summary.strict_validation_failed,
        status_breakdown,
        coverage,
        all_cards: &report.all_cards,
        commander_legal: &report.commander_legal,
        capabilities: &report.capabilities,
        behaviors: &report.behaviors,
        solo_behaviors: &report.solo_behaviors,
        solo_templates: &report.solo_templates,
        coverage_sha256: &coverage.coverage_sha256,
        report_sha256: &report.report_sha256,
        combined_report_sha256,
    };

    let refusal_reasons = RefusalReasonsArtifact {
        cards_checked: report.cards_checked,
        commander_legal_checked: report.commander_legal_checked,
        lowered: report.lowered,
        blocked_native: report.blocked_native,
        blocked_upstream: report.blocked_upstream,
        strict_validation_failed: summary.strict_validation_failed,
        status_breakdown,
        coverage,
        single_rejected_ability_cards: report.single_rejected_ability_cards,
        multi_rejected_ability_cards: report.multi_rejected_ability_cards,
        card_level_only_blocks: report.card_level_only_blocks,
        all_cards: &report.all_cards,
        commander_legal: &report.commander_legal,
        all_reasons: &report.all_reasons,
        solo_reasons: &report.solo_reasons,
        solo_templates: &report.solo_templates,
        only_card_level: &report.only_card_level,
        coverage_sha256: &coverage.coverage_sha256,
        report_sha256: &report.report_sha256,
        combined_report_sha256,
    };

    match format {
        OutputFormat::Json => {
            let enriched = EnrichedSummaryArtifact {
                summary,
                status_breakdown,
                coverage,
                coverage_sha256: &coverage.coverage_sha256,
                report_sha256: &report.report_sha256,
                combined_report_sha256,
            };
            write_json_atomic(dir, "summary.json", &enriched)?;
        }
        OutputFormat::Jsonl => {
            write_jsonl_atomic(dir, "results.jsonl", &summary.cards)?;
            let meta = JsonlSummaryMetadata {
                format: "jsonl",
                results_file: "results.jsonl",
                schema_version: summary.schema_version,
                profile: &summary.profile,
                cards_total: summary.cards_total,
                lowered: summary.lowered,
                blocked_native: summary.blocked_native,
                blocked_upstream: summary.blocked_upstream,
                strict_validation_failed: summary.strict_validation_failed,
                status_breakdown,
                coverage,
                sha256: &summary.sha256,
                coverage_sha256: &coverage.coverage_sha256,
                report_sha256: &report.report_sha256,
                combined_report_sha256,
            };
            write_json_atomic(dir, "summary.json", &meta)?;
        }
    }

    write_json_atomic(dir, "demand.json", &demand)?;
    write_json_atomic(dir, "refusal-reasons.json", &refusal_reasons)?;
    if let Some(diff) = diff {
        write_json_atomic(dir, "diff.json", diff)?;
    }
    Ok(())
}

fn write_jsonl_atomic(
    dir: &Path,
    file_name: &str,
    rows: &[ProjectedCardRow],
) -> Result<(), String> {
    let target = dir.join(file_name);
    let tmp = dir.join(format!(".{file_name}.tmp.{}", std::process::id()));

    let result = (|| -> io::Result<()> {
        let file = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(&tmp)?;
        let mut writer = BufWriter::new(file);
        for row in rows {
            serde_json::to_writer(&mut writer, row)
                .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))?;
            writer.write_all(b"\n")?;
        }
        writer.flush()?;
        let file = writer
            .into_inner()
            .map_err(|error| error.into_error())?;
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

fn write_bytes_atomic(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let file_name = path
        .file_name()
        .ok_or_else(|| format!("target path must include a file name: {}", path.display()))?;
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty());
    if let Some(dir) = parent {
        fs::create_dir_all(dir).map_err(|error| {
            format!(
                "failed to create parent directory {}: {error}",
                dir.display()
            )
        })?;
    }
    let tmp_name = format!(".{}.tmp.{}", file_name.to_string_lossy(), std::process::id());
    let tmp = match parent {
        Some(dir) => dir.join(tmp_name),
        None => PathBuf::from(tmp_name),
    };

    let result = (|| -> io::Result<()> {
        let mut file = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(&tmp)?;
        file.write_all(bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp, path)?;
        Ok(())
    })();

    if let Err(error) = result {
        let _ = fs::remove_file(&tmp);
        return Err(format!("failed to write {}: {error}", path.display()));
    }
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
    let projection_options = ProjectionOptions {
        schema_version: options.schema_version,
        profile: options.profile,
        threads: options.threads,
    };
    let (summary, mut features, pack_cards) = match options.emit_pack.as_deref() {
        Some(pack_path) => {
            if pack_path.is_dir() {
                return Err(format!(
                    "--emit-pack target must be a file path, not a directory: {}",
                    pack_path.display()
                ));
            }
            let (summary, features, pack_cards) =
                project_inputs_for_pack(&options.inputs, &projection_options)?;
            (summary, features, Some(pack_cards))
        }
        None => {
            let (summary, features) =
                project_inputs_bounded(&options.inputs, &projection_options)?;
            (summary, features, None)
        }
    };
    let status_breakdown = compute_status_breakdown(&summary);
    let coverage = build_coverage_report(&summary, &mut features);
    let report = rank_projection(&summary);

    if options.check_groups {
        verify_checked_groups(&summary, &report)
            .map_err(|error| format!("checked-groups invariant violation: {error}"))?;
        verify_coverage_invariants(&summary, &status_breakdown, &coverage)
            .map_err(|error| format!("coverage invariant violation: {error}"))?;
    }

    let emitted_pack = if let (Some(pack_path), Some(cards)) =
        (options.emit_pack.as_deref(), pack_cards)
    {
        let pack_config = build_pack_emit_config(&options)?;
        let (pack_bytes, pack_receipt) = emit_verified_pack(cards, &pack_config)?;
        write_bytes_atomic(pack_path, &pack_bytes)?;
        if let Some(receipt_path) = options.pack_receipt.as_deref() {
            let mut receipt_bytes = serde_json::to_vec_pretty(&pack_receipt)
                .map_err(|error| format!("failed to serialize pack receipt: {error}"))?;
            receipt_bytes.push(b'\n');
            write_bytes_atomic(receipt_path, &receipt_bytes)?;
        }
        Some(pack_receipt)
    } else {
        None
    };

    let mut diff_sha256_owned: Option<String> = None;
    let diff = match options.diff_baseline.as_deref() {
        Some(path) => {
            let baseline = load_baseline_summary(path)?;
            let baseline_breakdown = compute_status_breakdown(&baseline);
            let base_diff = diff_summaries(&baseline, &summary, &report)?;
            let status_deltas = StatusDeltas {
                strict_passed: status_breakdown.strict_passed as isize
                    - baseline_breakdown.strict_passed as isize,
                lowered: status_breakdown.lowered as isize - baseline_breakdown.lowered as isize,
                strict_failed: status_breakdown.strict_failed as isize
                    - baseline_breakdown.strict_failed as isize,
                blocked_native: status_breakdown.blocked_native as isize
                    - baseline_breakdown.blocked_native as isize,
                blocked_native_pre_strict: status_breakdown.blocked_native_pre_strict as isize
                    - baseline_breakdown.blocked_native_pre_strict as isize,
                blocked_upstream: status_breakdown.blocked_upstream as isize
                    - baseline_breakdown.blocked_upstream as isize,
            };
            let coverage_deltas = load_baseline_coverage(path).map(|base_cov| CoverageDeltas {
                kindred: CoverageBucketDelta::between(&base_cov.kindred, &coverage.kindred),
                world: CoverageBucketDelta::between(&base_cov.world, &coverage.world),
                saga: CoverageBucketDelta::between(&base_cov.saga, &coverage.saga),
                battle: CoverageBucketDelta::between(&base_cov.battle, &coverage.battle),
                planeswalker: CoverageBucketDelta::between(
                    &base_cov.planeswalker,
                    &coverage.planeswalker,
                ),
                s01_any_keyword: CoverageBucketDelta::between(
                    &base_cov.s01_any_keyword,
                    &coverage.s01_any_keyword,
                ),
                s01_keywords_seen_delta: coverage.s01_keywords_seen_of_40 as isize
                    - base_cov.s01_keywords_seen_of_40 as isize,
                s01_keywords_with_lowered_delta: coverage.s01_keywords_with_lowered_of_40 as isize
                    - base_cov.s01_keywords_with_lowered_of_40 as isize,
            });
            let mut artifact = EnrichedDiffArtifact {
                diff: base_diff,
                status_deltas,
                coverage_deltas,
                diff_sha256: String::new(),
                combined_report_sha256: String::new(),
            };
            let mut payload =
                serde_json::to_value(&artifact).map_err(|error| error.to_string())?;
            if let Some(obj) = payload.as_object_mut() {
                obj.remove("diff_sha256");
                obj.remove("combined_report_sha256");
            }
            let diff_sha = canonical_sha256_hex(&payload);
            let combined = compute_combined_report_sha256(
                &summary.sha256,
                &report.report_sha256,
                &coverage.coverage_sha256,
                Some(&diff_sha),
            );
            artifact.diff_sha256 = diff_sha.clone();
            artifact.combined_report_sha256 = combined;
            diff_sha256_owned = Some(diff_sha);
            Some(artifact)
        }
        None => None,
    };

    let combined_report_sha256 = diff
        .as_ref()
        .map(|d| d.combined_report_sha256.clone())
        .unwrap_or_else(|| {
            compute_combined_report_sha256(
                &summary.sha256,
                &report.report_sha256,
                &coverage.coverage_sha256,
                None,
            )
        });

    write_outputs(
        &options.output,
        options.format,
        &summary,
        &status_breakdown,
        &coverage,
        &report,
        &combined_report_sha256,
        diff.as_ref(),
    )?;

    let receipt = Receipt {
        format: options.format,
        cards_total: summary.cards_total,
        strict_passed: status_breakdown.strict_passed,
        lowered: summary.lowered,
        blocked_native: summary.blocked_native,
        blocked_native_pre_strict: status_breakdown.blocked_native_pre_strict,
        blocked_upstream: summary.blocked_upstream,
        strict_validation_failed: summary.strict_validation_failed,
        kindred_total: coverage.kindred.total,
        kindred_lowered: coverage.kindred.lowered,
        kindred_blocked_native: coverage.kindred.blocked_native,
        kindred_blocked_upstream: coverage.kindred.blocked_upstream,
        world_total: coverage.world.total,
        saga_total: coverage.saga.total,
        battle_total: coverage.battle.total,
        s01_keywords_seen_of_40: coverage.s01_keywords_seen_of_40,
        s01_keywords_with_lowered_of_40: coverage.s01_keywords_with_lowered_of_40,
        s01_keyword_card_total: coverage.s01_any_keyword.total,
        s01_keyword_card_lowered: coverage.s01_any_keyword.lowered,
        single_gap_cards: report.single_rejected_ability_cards,
        multi_gap_cards: report.multi_rejected_ability_cards,
        card_level_only: report.card_level_only_blocks,
        commander_legal_checked: report.commander_legal_checked,
        commander_legal_lowered: report.commander_legal.lowered,
        solo_templates: report.solo_templates.len(),
        diff_net_delta: diff.as_ref().map(|d| d.diff.net_delta),
        diff_newly_lowered: diff.as_ref().map(|d| d.diff.newly_lowered_count),
        diff_regressed: diff.as_ref().map(|d| d.diff.regressed_count),
        diff_still_blocked: diff.as_ref().map(|d| d.diff.still_blocked_count),
        diff_sha256: diff_sha256_owned.as_deref(),
        pack_fingerprint: emitted_pack.as_ref().map(|p| p.fingerprint.as_str()),
        pack_cards: emitted_pack.as_ref().map(|p| p.cards_included),
        pack_tokens: emitted_pack.as_ref().map(|p| p.tokens_included),
        pack_decks: emitted_pack.as_ref().map(|p| p.decks_included),
        pack_skipped_cards: emitted_pack.as_ref().map(|p| p.cards_skipped),
        elapsed_ms: millis(started.elapsed()),
        threads: options.threads,
        summary_sha256: &summary.sha256,
        coverage_sha256: &coverage.coverage_sha256,
        report_sha256: &report.report_sha256,
        combined_report_sha256: &combined_report_sha256,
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
        assert_eq!(options.format, OutputFormat::Json);
        assert!(options.diff_baseline.is_none());
        assert!(options.threads >= 1);
        assert!(options.check_groups);
    }

    #[test]
    fn parses_explicit_profile_schema_threads_format_and_diff_baseline() {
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
            "--format",
            "jsonl",
            "--diff-baseline",
            "prev/summary.json",
        ])
        .unwrap();
        assert_eq!(options.schema_version, 5);
        assert_eq!(options.profile, CapabilityProfile::CommanderDuel);
        assert_eq!(options.threads, 4);
        assert_eq!(options.format, OutputFormat::Jsonl);
        assert_eq!(
            options.diff_baseline,
            Some(PathBuf::from("prev/summary.json"))
        );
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
            &["--input", "cards.json", "--output", "out", "--format", "csv"][..],
            &["--input", "cards.json", "--output", "out", "--diff-baseline", ""][..],
            &[
                "--input",
                "cards.json",
                "--output",
                "out",
                "--diff-baseline",
                "a.json",
                "--diff-baseline",
                "b.json",
            ][..],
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

    #[test]
    fn s01_keyword_table_has_40_unique_entries_and_coverage_hashes_are_deterministic() {
        assert_eq!(ALL_S01_KEYWORDS.len(), 40);
        let unique: BTreeSet<&str> = ALL_S01_KEYWORDS
            .iter()
            .map(|(name, _)| *name)
            .collect();
        assert_eq!(unique.len(), 40);
        for (name, expected) in ALL_S01_KEYWORDS {
            assert_eq!(keyword_from_name(name), Some(expected));
        }

        let mut flags = CardFeatureFlags::default();
        scan_type_line("Kindred Enchantment — Saga", &mut flags);
        assert!(flags.is_kindred);
        assert!(flags.is_saga);
        assert!(!flags.is_world);
        assert!(!flags.is_battle);

        let mut world_flags = CardFeatureFlags::default();
        scan_type_line("World Enchantment", &mut world_flags);
        assert!(world_flags.is_world);

        let a = compute_combined_report_sha256("aaa", "bbb", "ccc", None);
        let b = compute_combined_report_sha256("aaa", "bbb", "ccc", None);
        let c = compute_combined_report_sha256("aaa", "bbb", "ccc", Some("ddd"));
        assert_eq!(a, b);
        assert_ne!(a, c);
    }

    #[test]
    fn parses_emit_pack_flags_and_defaults() {
        let minimal = parse_args(&[
            "--input",
            "cards.jsonl",
            "--output",
            "out",
            "--emit-pack",
            "out/pack.json",
        ])
        .unwrap();
        assert_eq!(minimal.emit_pack, Some(PathBuf::from("out/pack.json")));
        assert_eq!(minimal.pack_scope, PackScope::Lowered);
        assert!(!minimal.self_producer_hash);
        assert!(!minimal.allow_partial_pack);
        assert!(minimal.provenance.is_none());
        assert!(minimal.rules_manifest.is_none());
        assert!(minimal.source_revision.is_none());
        assert!(minimal.capability_evidence_sha256.is_none());
        assert!(minimal.decks.is_none());
        assert!(minimal.pack_receipt.is_none());

        let rev = "0123456789abcdef0123456789abcdef01234567";
        let ev = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        let full = parse_args(&[
            "--input",
            "cards.jsonl",
            "--output",
            "out",
            "--emit-pack",
            "out/pack.json",
            "--provenance",
            "prov.json",
            "--rules-manifest",
            "rules/manifest.json",
            "--source-revision",
            rev,
            "--capability-evidence-sha256",
            ev,
            "--self-producer-hash",
            "--decks",
            "decks.json",
            "--pack-scope",
            "decks-only",
            "--allow-partial-pack",
            "--pack-receipt",
            "out/pack.receipt.json",
        ])
        .unwrap();
        assert_eq!(full.provenance, Some(PathBuf::from("prov.json")));
        assert_eq!(full.rules_manifest, Some(PathBuf::from("rules/manifest.json")));
        assert_eq!(full.source_revision.as_deref(), Some(rev));
        assert_eq!(full.capability_evidence_sha256.as_deref(), Some(ev));
        assert!(full.self_producer_hash);
        assert_eq!(full.decks, Some(PathBuf::from("decks.json")));
        assert_eq!(full.pack_scope, PackScope::DecksOnly);
        assert!(full.allow_partial_pack);
        assert_eq!(
            full.pack_receipt,
            Some(PathBuf::from("out/pack.receipt.json"))
        );
    }

    #[test]
    fn rejects_pack_only_flags_without_emit_pack() {
        let rev = "0123456789abcdef0123456789abcdef01234567";
        let ev = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        for invalid in [
            &["--input", "c.jsonl", "--output", "out", "--provenance", "p.json"][..],
            &["--input", "c.jsonl", "--output", "out", "--rules-manifest", "m.json"][..],
            &["--input", "c.jsonl", "--output", "out", "--source-revision", rev][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--capability-evidence-sha256",
                ev,
            ][..],
            &["--input", "c.jsonl", "--output", "out", "--self-producer-hash"][..],
            &["--input", "c.jsonl", "--output", "out", "--decks", "d.json"][..],
            &["--input", "c.jsonl", "--output", "out", "--pack-scope", "lowered"][..],
            &["--input", "c.jsonl", "--output", "out", "--allow-partial-pack"][..],
            &["--input", "c.jsonl", "--output", "out", "--pack-receipt", "r.json"][..],
        ] {
            assert!(parse_args(invalid).is_err(), "expected error for {invalid:?}");
        }
    }

    #[test]
    fn rejects_invalid_pack_scope_or_decks_only_without_decks() {
        for invalid in [
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out/pack.json",
                "--pack-scope",
                "invalid",
            ][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out/pack.json",
                "--pack-scope",
                "decks-only",
            ][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out/pack.json",
                "--profile",
                "commander_duel",
                "--decks",
                "decks.json",
            ][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out",
            ][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out/pack.json",
                "--source-revision",
                "not-hex",
            ][..],
            &[
                "--input",
                "c.jsonl",
                "--output",
                "out",
                "--emit-pack",
                "out/pack.json",
                "--capability-evidence-sha256",
                "not-hex",
            ][..],
        ] {
            assert!(parse_args(invalid).is_err(), "expected error for {invalid:?}");
        }
    }

    #[test]
    fn parses_rules_manifest_fallback_without_overwriting_explicit_provenance() {
        let manifest = serde_json::json!({
            "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "card_data_snapshot": {
                "oracle_bulk": {
                    "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
                },
                "rulings_bulk": {
                    "sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
                }
            }
        });
        let mut provenance = PackProvenanceInput {
            rules_source_sha256: Some(
                "1111111111111111111111111111111111111111111111111111111111111111".to_owned(),
            ),
            ..PackProvenanceInput::default()
        };
        apply_rules_manifest(&mut provenance, &manifest).unwrap();
        assert_eq!(
            provenance.rules_source_sha256.as_deref(),
            Some("1111111111111111111111111111111111111111111111111111111111111111")
        );
        assert_eq!(
            provenance.oracle_source_sha256.as_deref(),
            Some("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
        );
        assert_eq!(
            provenance.rulings_source_sha256.as_deref(),
            Some("cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc")
        );
    }
}
