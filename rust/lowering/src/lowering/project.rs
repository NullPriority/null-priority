//! Parallel strict single-card lowering projection and JSONL capture loader.

use super::context::keyword_from_name;
use super::input::{CardProgram, CardRecord};
use super::{AbilityFinding, CardProjection, CardStatus, lower_card_record};
use _np_rules_native::game::artifacts::projection::{
    self, DerivativeAbilityKind, ProjectionCardSlots, ProjectionSlotRepresentation, ProjectionSourceSlot,
    ProjectionSourceSlotReceipt,
};
use _np_rules_native::game::artifacts::{
    self, CapabilityProfile, CardDefinition, CardType, DeckDefinition, DeckEntry, Keyword,
    PackProvenance, TokenDefinition,
};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;

/// One card record paired with its captured CardProgram V2 payload.
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct ProjectionInput {
    pub record: CardRecord,
    pub program: CardProgram,
}

/// Execution parameters for parallel strict card projection.
#[derive(Clone, Copy, Debug)]
pub struct ProjectionOptions {
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub threads: usize,
}

/// Sidecar metadata captured from raw `CardProgram` JSON without changing `CardProgram`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ProgramMetadata {
    /// Derived independently from the physical front's printed cost before
    /// receipt emission. Never infer X multiplicity from the lowered spell.
    pub printed_front_x: Option<(String, artifacts::ManaCost, u16)>,
    multikicker_price: Option<(String, u32, artifacts::ManaCost)>,
    nonlegendary_partner: Option<(String, u32, String)>,
    pub compiler_version: Option<String>,
    pub schema_version: Option<u16>,
    pub capability_profile: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub stock_preflight_program_fingerprint: Option<String>,
    pub token_trigger: Option<TokenTriggerSource>,
    pub derivative_abilities: Vec<DerivativeAbilitySource>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenTriggerSource {
    key: String,
    parent: String,
    token: String,
    amount: i32,
    wire_sha256: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DerivativeAbilitySource {
    key: String,
    face: String,
    line: u32,
    parent: String,
    token: String,
    child: DerivativeAbilityKind,
    wire_sha256: String,
}

/// Full lowered card payload retained only when emitting a verified `pack.json`.
#[derive(Clone, Debug)]
pub struct ProjectedPackCard {
    pub row: ProjectedCardRow,
    pub card: Option<CardDefinition>,
    pub derivatives: Vec<TokenDefinition>,
    pub metadata: ProgramMetadata,
}

/// Card inclusion scope for `emit_verified_pack`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum PackScope {
    #[default]
    Lowered,
    DecksOnly,
}

/// Caller-supplied provenance inputs for `emit_verified_pack` (fail-closed; no zero stubs).
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PackProvenanceInput {
    pub source_revision: Option<String>,
    pub compiler_version: Option<String>,
    pub card_program_schema_version: Option<u16>,
    pub profile: Option<String>,
    pub rules_source_sha256: Option<String>,
    pub oracle_source_sha256: Option<String>,
    pub rulings_source_sha256: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub capability_evidence_fingerprint: Option<String>,
    pub authoring_inputs_sha256: Option<String>,
    pub producer_extension_sha256: Option<String>,
}

/// One deck list entry referencing a card by exact `oracle_id` or unique case-folded name.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeckEntryInput {
    pub card: String,
    pub quantity: u16,
}

/// Input deck definition resolved into `artifacts::DeckDefinition` during pack emission.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeckConfigInput {
    pub name: String,
    pub commander: String,
    pub main: Vec<DeckEntryInput>,
}

/// Configuration for `emit_verified_pack`.
pub struct PackEmitConfig {
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub scope: PackScope,
    pub allow_partial: bool,
    pub provenance: PackProvenanceInput,
    pub decks: Vec<DeckConfigInput>,
}

/// Summary receipt returned alongside verified `pack.json` bytes.
#[derive(Clone, Debug, Serialize)]
pub struct PackEmitReceipt {
    pub fingerprint: String,
    pub schema_version: u16,
    pub profile: String,
    pub cards_included: usize,
    pub tokens_included: usize,
    pub decks_included: usize,
    pub cards_skipped: usize,
    pub included_oracle_ids: Vec<String>,
    pub skipped_oracle_ids: Vec<(String, String)>,
}

fn is_zero_usize(value: &usize) -> bool {
    *value == 0
}

/// Deterministic per-card blocker classification shared by `project.rs` and `rank.rs`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockerClass {
    #[default]
    None,
    SoloNative,
    SharedNative,
    CardLevelNative,
    SoloUpstream,
    SharedUpstream,
    MixedNativeUpstream,
    CardLevelUpstream,
}

impl BlockerClass {
    pub const fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

/// Classify a projected card row's blocker bucket without silently dropping mixed cards.
pub fn classify_blocker(
    status: CardStatus,
    rejected_native_count: usize,
    rejected_upstream_count: usize,
) -> (bool, BlockerClass) {
    match status {
        CardStatus::Lowered => (false, BlockerClass::None),
        CardStatus::BlockedNative => {
            if rejected_upstream_count > 0 {
                (false, BlockerClass::MixedNativeUpstream)
            } else if rejected_native_count == 0 {
                (true, BlockerClass::CardLevelNative)
            } else if rejected_native_count == 1 {
                (false, BlockerClass::SoloNative)
            } else {
                (false, BlockerClass::SharedNative)
            }
        }
        CardStatus::BlockedUpstream => {
            if rejected_native_count > 0 {
                (false, BlockerClass::MixedNativeUpstream)
            } else if rejected_upstream_count == 0 {
                (true, BlockerClass::CardLevelUpstream)
            } else if rejected_upstream_count == 1 {
                (false, BlockerClass::SoloUpstream)
            } else {
                (false, BlockerClass::SharedUpstream)
            }
        }
    }
}

/// Projected outcome for a single Oracle card after optional strict validation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectedCardRow {
    pub oracle_id: String,
    pub name: String,
    pub commander_legal: bool,
    pub status: CardStatus,
    pub card_issue: Option<String>,
    pub findings: Vec<AbilityFinding>,
    pub strict_issues: Vec<String>,
    pub definition_sha256: Option<String>,
    pub derivative_count: usize,
    #[serde(default, skip_serializing_if = "is_zero_usize")]
    pub rejected_native_count: usize,
    #[serde(default, skip_serializing_if = "is_zero_usize")]
    pub rejected_upstream_count: usize,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub card_level_only: bool,
    #[serde(default, skip_serializing_if = "BlockerClass::is_none")]
    pub blocker_class: BlockerClass,
}

/// Canonical, deterministically ordered summary of a projection run.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectionSummary {
    pub schema_version: u16,
    pub profile: String,
    pub cards_total: usize,
    pub lowered: usize,
    pub blocked_native: usize,
    pub blocked_upstream: usize,
    pub strict_validation_failed: usize,
    pub sha256: String,
    pub cards: Vec<ProjectedCardRow>,
}

/// Lower all cards in parallel using `std::thread::scope`, validate every
/// `CardStatus::Lowered` result via `artifacts::projection::visit_card_issues`,
/// sort rows deterministically by `oracle_id`, and attach a canonical SHA-256.
pub fn project_cards_parallel(
    inputs: &[ProjectionInput],
    options: &ProjectionOptions,
) -> ProjectionSummary {
    let cards = project_batch_parallel(inputs, options);
    finalize_summary(cards, options)
}

/// Explicit stack size for projection worker threads so recursive card lowering
/// never overflows small caller-thread stacks (such as Windows debug builds),
/// including single-row batches, tails, and `--threads 1` runs.
const PROJECTION_WORKER_STACK_BYTES: usize = 16 * 1024 * 1024;

fn run_scoped_chunks<T, R, F>(inputs: &[T], requested_threads: usize, map_item: F) -> Vec<R>
where
    T: Sync,
    R: Send,
    F: Fn(&T) -> R + Copy + Send,
{
    if inputs.is_empty() {
        return Vec::new();
    }
    let worker_count = requested_threads.max(1).min(inputs.len());
    let chunk_size = inputs.len().div_ceil(worker_count);
    std::thread::scope(|scope| {
        let handles: Vec<_> = inputs
            .chunks(chunk_size)
            .enumerate()
            .map(|(chunk_index, chunk)| {
                std::thread::Builder::new()
                    .name(format!("np-project-{chunk_index}"))
                    .stack_size(PROJECTION_WORKER_STACK_BYTES)
                    .spawn_scoped(scope, move || chunk.iter().map(map_item).collect::<Vec<_>>())
                    .expect("failed to spawn projection worker thread")
            })
            .collect();
        let mut out = Vec::with_capacity(inputs.len());
        for handle in handles {
            let part = handle.join().expect("projection worker thread panicked");
            out.extend(part);
        }
        out
    })
}

/// Lower a bounded batch of `ProjectionInput` items in parallel using `std::thread::scope`.
///
/// Even single-worker batches (including 1-row inputs, tails, and `--threads 1`) execute on
/// a scoped worker thread with an explicit bounded stack size so lowering never runs on a
/// small caller-thread stack.
///
/// Designed for streaming 39k-card JSONL runs where callers discard each batch's heavy
/// `CardProgram` trees immediately after lowering into compact `ProjectedCardRow` values.
pub fn project_batch_parallel(
    inputs: &[ProjectionInput],
    options: &ProjectionOptions,
) -> Vec<ProjectedCardRow> {
    run_scoped_chunks(inputs, options.threads, |input| project_one(input, options))
}

/// Lower a bounded batch of `(ProjectionInput, ProgramMetadata)` items in parallel,
/// retaining lowered `CardDefinition` and `TokenDefinition` payloads for pack emission.
///
/// Even single-worker batches (including 1-row inputs, tails, and `--threads 1`) execute on
/// a scoped worker thread with an explicit bounded stack size so lowering never runs on a
/// small caller-thread stack.
pub fn project_batch_for_pack_parallel(
    inputs: &[(ProjectionInput, ProgramMetadata)],
    options: &ProjectionOptions,
) -> Vec<ProjectedPackCard> {
    run_scoped_chunks(inputs, options.threads, |(input, metadata)| {
        project_one_full(input, metadata.clone(), options)
    })
}

/// Sort projected rows deterministically by `oracle_id`, compute aggregate counts,
/// and attach the canonical summary SHA-256.
pub fn finalize_summary(
    mut cards: Vec<ProjectedCardRow>,
    options: &ProjectionOptions,
) -> ProjectionSummary {
    cards.sort_by(|left, right| left.oracle_id.cmp(&right.oracle_id));

    let mut lowered = 0usize;
    let mut blocked_native = 0usize;
    let mut blocked_upstream = 0usize;
    let mut strict_validation_failed = 0usize;

    for row in &cards {
        if !row.strict_issues.is_empty() {
            strict_validation_failed += 1;
        }
        match row.status {
            CardStatus::Lowered => lowered += 1,
            CardStatus::BlockedNative => blocked_native += 1,
            CardStatus::BlockedUpstream => blocked_upstream += 1,
        }
    }

    let mut summary = ProjectionSummary {
        schema_version: options.schema_version,
        profile: options.profile.name().to_owned(),
        cards_total: cards.len(),
        lowered,
        blocked_native,
        blocked_upstream,
        strict_validation_failed,
        sha256: String::new(),
        cards,
    };
    summary.sha256 = compute_summary_sha256(&summary);
    summary
}

/// Load a baseline `summary.json` (or JSONL `results.jsonl` + sibling metadata) for regression diffs.
pub fn load_baseline_summary(path: &Path) -> Result<ProjectionSummary, String> {
    if path.is_dir() {
        let meta_path = path.join("summary.json");
        if meta_path.is_file() {
            return load_baseline_summary(&meta_path);
        }
        let jsonl_path = path.join("results.jsonl");
        if jsonl_path.is_file() {
            return load_baseline_jsonl(&jsonl_path, 6, "commander_review");
        }
        return Err(format!(
            "baseline directory {} contains neither summary.json nor results.jsonl",
            path.display()
        ));
    }

    if path
        .extension()
        .and_then(|ext| ext.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("jsonl"))
    {
        return load_baseline_jsonl(path, 6, "commander_review");
    }

    let bytes = std::fs::read(path)
        .map_err(|error| format!("failed to read baseline {}: {error}", path.display()))?;
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid baseline JSON in {}: {error}", path.display()))?;

    if value.get("cards").is_some() {
        let summary: ProjectionSummary = serde_json::from_value(value).map_err(|error| {
            format!(
                "invalid baseline ProjectionSummary in {}: {error}",
                path.display()
            )
        })?;
        return Ok(summary);
    }

    if let Some(results_file) = value.get("results_file").and_then(Value::as_str) {
        let parent = path.parent().unwrap_or_else(|| Path::new("."));
        let results_path = parent.join(results_file);
        let schema_version = value
            .get("schema_version")
            .and_then(Value::as_u64)
            .and_then(|v| u16::try_from(v).ok())
            .unwrap_or(6);
        let profile = value
            .get("profile")
            .and_then(Value::as_str)
            .unwrap_or("commander_review");
        let summary = load_baseline_jsonl(&results_path, schema_version, profile)?;
        if let Some(expected_sha) = value.get("sha256").and_then(Value::as_str) {
            if !expected_sha.is_empty() && summary.sha256 != expected_sha {
                return Err(format!(
                    "baseline {} sha256 mismatch against {}: expected {expected_sha}, got {}",
                    path.display(),
                    results_path.display(),
                    summary.sha256
                ));
            }
        }
        return Ok(summary);
    }

    Err(format!(
        "baseline {} is missing both `cards` array and `results_file` reference",
        path.display()
    ))
}

fn load_baseline_jsonl(
    path: &Path,
    schema_version: u16,
    profile: &str,
) -> Result<ProjectionSummary, String> {
    let file = File::open(path)
        .map_err(|error| format!("failed to open baseline JSONL {}: {error}", path.display()))?;
    let reader = BufReader::new(file);
    let mut cards = Vec::new();
    for (index, line_result) in reader.lines().enumerate() {
        let line_number = index + 1;
        let line = line_result.map_err(|error| {
            format!(
                "failed to read line {line_number} of {}: {error}",
                path.display()
            )
        })?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let row: ProjectedCardRow = serde_json::from_str(trimmed).map_err(|error| {
            format!(
                "invalid ProjectedCardRow on line {line_number} of {}: {error}",
                path.display()
            )
        })?;
        cards.push(row);
    }
    let parsed_profile = match profile {
        "traditional" => CapabilityProfile::Traditional,
        "commander_duel" => CapabilityProfile::CommanderDuel,
        "commander_review" => CapabilityProfile::CommanderReview,
        other => return Err(format!("unknown baseline profile {other:?}")),
    };
    let options = ProjectionOptions {
        schema_version,
        profile: parsed_profile,
        threads: 1,
    };
    Ok(finalize_summary(cards, &options))
}

/// Stream a JSONL capture file line-by-line into `ProjectionInput` items.
///
/// Accepts either direct `{"record": ..., "program": ...}` lines or captured
/// corpus lines that carry top-level `CardRecord` fields alongside `program`.
pub fn load_capture_jsonl(path: &Path) -> Result<Vec<ProjectionInput>, String> {
    let mut inputs = Vec::new();
    for_each_capture_jsonl(path, |input| {
        inputs.push(input);
        Ok(())
    })?;
    Ok(inputs)
}

/// Stream a JSONL capture file line-by-line, invoking `on_input` without retaining
/// all decoded `CardProgram` trees in memory.
pub fn for_each_capture_jsonl(
    path: &Path,
    mut on_input: impl FnMut(ProjectionInput) -> Result<(), String>,
) -> Result<(), String> {
    for_each_capture_jsonl_with_metadata(path, |input, _| on_input(input))
}

/// Stream a JSONL capture file line-by-line, also passing sidecar `ProgramMetadata`.
pub fn for_each_capture_jsonl_with_metadata(
    path: &Path,
    mut on_input: impl FnMut(ProjectionInput, ProgramMetadata) -> Result<(), String>,
) -> Result<(), String> {
    let file = File::open(path)
        .map_err(|error| format!("failed to open capture JSONL {}: {error}", path.display()))?;
    let reader = BufReader::new(file);

    for (index, line_result) in reader.lines().enumerate() {
        let line_number = index + 1;
        let line = line_result.map_err(|error| {
            format!(
                "failed to read line {line_number} of {}: {error}",
                path.display()
            )
        })?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let value: Value = serde_json::from_str(trimmed).map_err(|error| {
            format!(
                "invalid JSON on line {line_number} of {}: {error}",
                path.display()
            )
        })?;
        let (input, metadata) = decode_capture_value_with_metadata(value, path, line_number)?;
        on_input(input, metadata)?;
    }

    Ok(())
}

/// Decode one captured JSON object as either `{record, program}` or flattened `CardRecord + program`.
pub fn decode_capture_value(
    value: Value,
    path: &Path,
    line_number: usize,
) -> Result<ProjectionInput, String> {
    decode_capture_value_with_metadata(value, path, line_number).map(|(input, _)| input)
}

/// Decode one captured JSON object and extract sidecar `ProgramMetadata`.
pub fn decode_capture_value_with_metadata(
    value: Value,
    path: &Path,
    line_number: usize,
) -> Result<(ProjectionInput, ProgramMetadata), String> {
    let Some(object) = value.as_object() else {
        return Err(format!(
            "line {line_number} of {} must be a JSON object",
            path.display()
        ));
    };

    if object.contains_key("record") && object.contains_key("program") {
        let metadata = object
            .get("program")
            .map(extract_program_metadata)
            .unwrap_or_default();
        let input = serde_json::from_value(value).map_err(|error| {
            format!(
                "invalid ProjectionInput on line {line_number} of {}: {error}",
                path.display()
            )
        })?;
        return Ok((input, metadata));
    }

    let Some(program_value) = object.get("program").cloned() else {
        let oracle_id = object
            .get("oracle_id")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(format!(
            "line {line_number} of {} (oracle_id={oracle_id}) is missing a `program` object",
            path.display()
        ));
    };

    let metadata = extract_program_metadata(&program_value);
    let mut program_value = program_value;
    normalize_corpus_program_abilities(&mut program_value);
    // Propagate exact oracle_text from uniquely name-matched printed.faces[] (or top-level
    // oracle_text for single-face records) into program.faces[] when absent or empty, without
    // overwriting any existing non-empty program.faces[i].oracle_text.
    let printed_face_oracle_texts: std::collections::BTreeMap<String, String> = {
        let mut counts: std::collections::BTreeMap<String, usize> =
            std::collections::BTreeMap::new();
        let mut texts: std::collections::BTreeMap<String, String> =
            std::collections::BTreeMap::new();
        if let Some(faces) = object
            .get("printed")
            .and_then(|printed| printed.get("faces"))
            .and_then(Value::as_array)
        {
            for face in faces {
                if let Some(name) = face.get("name").and_then(Value::as_str).map(str::trim)
                    && !name.is_empty()
                {
                    *counts.entry(name.to_owned()).or_insert(0) += 1;
                    if let Some(oracle_text) = face.get("oracle_text").and_then(Value::as_str)
                        && !oracle_text.trim().is_empty()
                    {
                        texts.insert(name.to_owned(), oracle_text.to_owned());
                    }
                }
            }
        }
        texts
            .into_iter()
            .filter(|(name, _)| counts.get(name) == Some(&1))
            .collect()
    };
    let record_oracle_text = object
        .get("oracle_text")
        .and_then(Value::as_str)
        .filter(|text| !text.trim().is_empty());
    if let Some(faces) = program_value.get_mut("faces").and_then(Value::as_array_mut) {
        let face_count = faces.len();
        for face in faces {
            let Some(obj) = face.as_object_mut() else {
                continue;
            };
            let missing_oracle_text = obj
                .get("oracle_text")
                .and_then(Value::as_str)
                .is_none_or(|s| s.trim().is_empty());
            if !missing_oracle_text {
                continue;
            }
            if let Some(text) = obj
                .get("name")
                .and_then(Value::as_str)
                .map(str::trim)
                .and_then(|name| printed_face_oracle_texts.get(name))
            {
                obj.insert("oracle_text".to_owned(), Value::String(text.clone()));
            } else if face_count == 1
                && let Some(text) = record_oracle_text
            {
                obj.insert("oracle_text".to_owned(), Value::String(text.to_owned()));
            }
        }
    }
    // Extract unique name -> face_id mappings from program.faces before consuming it.
    let program_face_ids: std::collections::BTreeMap<String, String> = {
        let mut counts: std::collections::BTreeMap<String, usize> =
            std::collections::BTreeMap::new();
        let mut ids: std::collections::BTreeMap<String, String> = std::collections::BTreeMap::new();
        if let Some(faces) = program_value.get("faces").and_then(Value::as_array) {
            for face in faces {
                if let (Some(name), Some(fid)) = (
                    face.get("name").and_then(Value::as_str).map(str::trim),
                    face.get("face_id").and_then(Value::as_str).map(str::trim),
                ) && !name.is_empty()
                    && !fid.is_empty()
                {
                    *counts.entry(name.to_owned()).or_insert(0) += 1;
                    ids.insert(name.to_owned(), fid.to_owned());
                }
            }
        }
        ids.into_iter()
            .filter(|(name, _)| counts.get(name) == Some(&1))
            .collect()
    };
    let mut program: CardProgram = serde_json::from_value(program_value).map_err(|error| {
        format!(
            "invalid CardProgram on line {line_number} of {}: {error}",
            path.display()
        )
    })?;
    let mut record_map = object.clone();
    record_map.remove("program");
    // corpus/full/block-*.json.gz nests printed metadata (`type_line`, `mana_cost`,
    // `colors`, `keywords`, `power`, `toughness`, `faces`, ...) under `printed`.
    // Some multi-face rows omit `face_id` inside `printed.faces` while carrying the
    // exact face identifier in `program.faces` keyed uniquely by `name`.
    if let Some(Value::Object(printed)) = record_map.remove("printed") {
        for (key, mut val) in printed {
            if key == "faces"
                && let Value::Array(ref mut faces) = val
            {
                for face in faces {
                    if let Value::Object(obj) = face {
                        let missing_fid = obj
                            .get("face_id")
                            .and_then(Value::as_str)
                            .is_none_or(|s| s.trim().is_empty());
                        if missing_fid
                            && let Some(fid) = obj
                                .get("name")
                                .and_then(Value::as_str)
                                .map(str::trim)
                                .and_then(|name| program_face_ids.get(name))
                        {
                            obj.insert("face_id".to_owned(), Value::String(fid.clone()));
                        }
                    }
                }
            }
            record_map.entry(key).or_insert(val);
        }
    }
    let record: CardRecord =
        serde_json::from_value(Value::Object(record_map)).map_err(|error| {
            format!(
                "invalid CardRecord on line {line_number} of {}: {error}",
                path.display()
            )
        })?;

    if record.faces.is_empty()
        && program.faces.len() == 1
        && program.faces[0].mana_cost.is_none()
        && record.mana_cost.is_some()
    {
        program.faces[0].mana_cost = record.mana_cost.clone();
    }

    Ok((ProjectionInput { record, program }, metadata))
}

fn non_empty_string_field(value: Option<&Value>, key: &str) -> Option<String> {
    value?
        .get(key)
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_owned)
}

fn extract_program_metadata(program: &Value) -> ProgramMetadata {
    let provenance = program.get("provenance");
    ProgramMetadata {
        compiler_version: non_empty_string_field(Some(program), "compiler_version"),
        printed_front_x: None,
        multikicker_price: None,
        nonlegendary_partner: None,
        token_trigger: None,
        derivative_abilities: Vec::new(),
        schema_version: program
            .get("schema_version")
            .and_then(Value::as_u64)
            .and_then(|v| u16::try_from(v).ok()),
        capability_profile: non_empty_string_field(provenance, "capability_profile"),
        capability_registry_fingerprint: non_empty_string_field(
            provenance,
            "capability_registry_fingerprint",
        ),
        stock_preflight_program_fingerprint: non_empty_string_field(
            provenance,
            "stock_preflight_program_fingerprint",
        ),
    }
}

/// Losslessly adapt `corpus/full` schema-v2 `CardProgram.abilities[]` envelopes
/// (which nest `runtime.*`, `timing_permissions.event`, `effect_nodes`,
/// `active_zones`, `semantic_key`, `targets`, `costs`) into flat `AbilityIR`
/// fields only when the flat field is absent. Does not invent semantics.
fn normalize_corpus_program_abilities(program: &mut Value) {
    let Some(abilities) = program.get_mut("abilities").and_then(Value::as_array_mut) else {
        return;
    };
    for ability in abilities {
        let Some(map) = ability.as_object_mut() else {
            continue;
        };
        if !map.contains_key("key")
            && let Some(val) = map.get("semantic_key").cloned()
        {
            map.insert("key".to_owned(), val);
        }
        if !map.contains_key("active_zone")
            && let Some(first) = map
                .get("active_zones")
                .and_then(Value::as_array)
                .and_then(|arr| arr.first())
                .cloned()
        {
            map.insert("active_zone".to_owned(), first);
        }
        if !map.contains_key("effects")
            && let Some(val) = map.get("effect_nodes").cloned()
        {
            map.insert("effects".to_owned(), val);
        }
        if !map.contains_key("target_schema")
            && let Some(val) = map.get("targets").cloned()
        {
            map.insert("target_schema".to_owned(), val);
        }
        if !map.contains_key("cost_schema")
            && let Some(val) = map.get("costs").cloned()
        {
            map.insert("cost_schema".to_owned(), val);
        }
        if !map.contains_key("event") {
            let ev = map
                .get("timing_permissions")
                .and_then(|tp| tp.get("event"))
                .cloned()
                .or_else(|| {
                    map.get("triggers")
                        .and_then(Value::as_array)
                        .and_then(|arr| arr.first())
                        .and_then(|tr| tr.get("event"))
                        .cloned()
                });
            if let Some(ev) = ev {
                map.insert("event".to_owned(), ev);
            }
        }
        if let Some(runtime) = map.get("runtime").cloned().and_then(|v| match v {
            Value::Object(obj) => Some(obj),
            _ => None,
        }) {
            for field in [
                "destination",
                "trust_level",
                "requires_arbiter",
                "coverage",
                "handlers",
                "event_condition",
                "trigger_limit",
                "provenance",
            ] {
                if !map.contains_key(field)
                    && let Some(val) = runtime.get(field).cloned()
                {
                    map.insert(field.to_owned(), val);
                }
            }
        }
        if !map.contains_key("event_condition")
            && let Some(cond) = map
                .get("triggers")
                .and_then(Value::as_array)
                .and_then(|arr| arr.first())
                .and_then(|tr| tr.get("condition"))
                .cloned()
        {
            map.insert("event_condition".to_owned(), cond);
        }
        if let Some(top_span) = map.get("source_span").cloned() {
            match map.get_mut("provenance") {
                Some(Value::Object(prov)) => {
                    prov.entry("source_span".to_owned()).or_insert(top_span);
                }
                None => {
                    let mut prov = serde_json::Map::new();
                    prov.insert("source_span".to_owned(), top_span);
                    map.insert("provenance".to_owned(), Value::Object(prov));
                }
                _ => {}
            }
        }
    }
}

fn project_one(input: &ProjectionInput, options: &ProjectionOptions) -> ProjectedCardRow {
    project_one_full(input, ProgramMetadata::default(), options).row
}

/// Only the exact granted fragment on the owning face may represent the
/// trigger. Another creature with identical rules text is not evidence.
fn token_trigger_source(input: &ProjectionInput, projected: &CardProjection, version: u16) -> Option<TokenTriggerSource> {
    let card = projected.card.as_ref()?;
    let face = &card.secondary_face.as_ref()?.face_id;
    if version != 6 || card.id != input.program.oracle_id || card.id != input.record.oracle_id || card.token { return None; }
    let mut sources = input.program.abilities.iter().filter(|a|
        a.resolved_face_id() == Some(face.as_str()) && a.template_id() == Some("fixed-keyword-firebending-event-effect-v1")
        && a.provenance["granted_only"] == true);
    let source = sources.next()?;
    let line = source.source_line()?;
    if sources.next().is_some() || line == 0 || source.event != "creature.attacks"
        || source.active_zone != "battlefield"
        || source.ability_id != format!("trigger:{face}:n{line}:granted:token:1")
        || source.key != format!("{}:{}",card.id,source.ability_id)
    { return None; }
    let [op] = source.effects.as_slice() else { return None };
    let amount = i32::try_from(op["amount"].as_i64()?).ok()?;
    if !matches!(amount, 1 | 2 | 4) || *op != serde_json::json!({
        "op":"mana", "amount":amount, "color":"R", "player":"$controller",
        "retain_until":"end_of_combat", "source":"$source"
    }) { return None; }
    let mut creators = input.program.abilities.iter().filter(|a|
        a.resolved_face_id() == Some(face.as_str()) && a.event == "activate"
        && a.template_id() == Some("create-fixed-creature-token-v2")
        && a.source_line() == Some(line) && a.provenance["source_span"] == source.provenance["source_span"]);
    let parent = creators.next()?;
    if creators.next().is_some() || parent.active_zone != "battlefield" { return None; }
    let [create] = parent.effects.as_slice() else { return None };
    let [fragment] = create["characteristics"]["ability_fragments"].as_array()?.as_slice() else { return None };
    let value = &fragment["value"];
    if create["op"] != "create_token" || fragment["kind"] != "granted_triggered"
        || value["ability_id"].as_str() != Some(source.ability_id.as_str())
        || value["semantic_key"].as_str() != Some(source.key.as_str())
        || value["event"].as_str() != Some(source.event.as_str())
        || value["label"] != format!("firebending {amount}")
    { return None; }
    let mut tokens = projected.derivatives.iter().filter(|t| t.parent_card == card.id && t.parent_ability == parent.key);
    let token = tokens.next()?;
    if tokens.next().is_some() { return None; }
    let [ability] = token.abilities.as_slice() else { return None };
    let expected = super::tokens::ability_fragments::lower_token_granted_triggered(
        version, &token.id, 0, value).ok()?;
    let raw = serde_json::to_value(ability).ok()?;
    if raw != serde_json::to_value(expected).ok()? { return None; }
    Some(TokenTriggerSource {
        key: source.key.clone(), parent: parent.key.clone(), token: token.id.clone(), amount,
        wire_sha256: projection::canonical_json_sha256(&raw, "").ok()?,
    })
}

fn derivative_ability_sources(
    input: &ProjectionInput,
    projected: &CardProjection,
    version: u16,
) -> Vec<DerivativeAbilitySource> {
    let Some(card) = projected.card.as_ref() else { return vec![] };
    if version != 6 || card.token || card.id != input.record.oracle_id
        || card.id != input.program.oracle_id
    {
        return vec![];
    }
    let ctx = super::context::LoweringContext::new(&input.record, &input.program, version);
    projected.derivatives.iter().flat_map(|token| {
        derivative_creator_sources(input, card, &ctx, token).unwrap_or_default()
    }).collect()
}

fn derivative_creator_sources(
    input: &ProjectionInput,
    card: &CardDefinition,
    ctx: &super::context::LoweringContext<'_>,
    token: &TokenDefinition,
) -> Option<Vec<DerivativeAbilitySource>> {
    use DerivativeAbilityKind::{EquipmentEquip, EquipmentStatic, Triggered};
    let mut parents = input.program.abilities.iter().filter(|ab| ab.key == token.parent_ability);
    let parent = parents.next()?;
    let face = parent.resolved_face_id()?;
    let parent_line = parent.source_line()?;
    if parents.next().is_some() || token.parent_card != card.id || token.instruction_path.is_some()
        || parent.key != format!("{}:{}", card.id, parent.ability_id)
    {
        return None;
    }
    let abilities = match &card.secondary_face {
        Some(secondary) if secondary.face_id == face => &secondary.abilities,
        _ if projection::primary_slot_face(card, ctx.schema_version).ok()? == face => &card.abilities,
        _ => return None,
    };
    let creator = abilities.iter().find(|ability| ability.id == parent.key)?;
    let root = Triggered.creator_root(creator, &token.id)
        .or_else(|| EquipmentStatic.creator_root(creator, &token.id))?;
    let creation = parent.effects.get(root)?;
    let fragments = creation.pointer("/characteristics/ability_fragments")?.as_array()?;
    let roles: &[DerivativeAbilityKind] = match fragments.as_slice() {
        [fragment] if fragment["kind"] == "granted_triggered" => &[Triggered],
        [component, equip] if component["kind"] == "static_component"
            && equip["kind"] == "granted_activated" => &[EquipmentStatic, EquipmentEquip],
        _ => return None,
    };
    if parent.effects.len() != creator.instructions.len()
        || creation["op"] != "create_token" || creation["controller"] != "$controller"
        || !roles.iter().all(|role| role.creator_root(creator, &token.id) == Some(root))
    {
        return None;
    }
    let parent_span = &parent.provenance["source_span"];
    let mut sources = Vec::new();
    for (&child, fragment) in roles.iter().zip(fragments) {
        let value = &fragment["value"];
        let key = value["semantic_key"].as_str()?;
        let mut siblings = input.program.abilities.iter().filter(|ab| ab.key == key);
        let sibling = siblings.next()?;
        let line = sibling.source_line()?;
        let span = &sibling.provenance["source_span"];
        let expected_event = match child {
            Triggered => value["event"].as_str()?,
            EquipmentStatic => "characteristics.evaluate",
            EquipmentEquip => "activate",
        };
        if siblings.next().is_some()
            || !child.parent_line_matches(creator, parent_line, line)
            || sibling.resolved_face_id() != Some(face) || sibling.active_zone != "battlefield"
            || sibling.event != expected_event || sibling.provenance["granted_only"] != true
            || sibling.trust_level != "trusted" || sibling.requires_arbiter
            || sibling.ability_id != child.source_ability_id(face, line)
            || key != format!("{}:{}", card.id, sibling.ability_id)
            || span["start"].as_u64()? < parent_span["start"].as_u64()?
            || span["end"].as_u64()? != parent_span["end"].as_u64()?
            || (line == parent_line && span != parent_span)
            || (child != EquipmentStatic && value["ability_id"].as_str()? != sibling.ability_id)
        {
            return None;
        }
        let index = child.child_index(token, key)?;
        if token.abilities[index].id == format!("{}:triggered:0", token.id)
            && (sibling.effects != [serde_json::json!({"op":"life","delta":1,"player":"$controller"})]
                || sibling.target_schema.is_some() || sibling.event_condition.is_some()
                || sibling.trigger_limit.is_some() || sibling.cost_schema.is_some()
                || !sibling.handlers.is_empty() || !sibling.modes.is_empty())
        {
            return None;
        }
        sources.push(DerivativeAbilitySource {
            key: key.into(), face: face.into(), line, parent: parent.key.clone(),
            token: token.id.clone(), child,
            wire_sha256: projection::canonical_json_sha256(&token.abilities[index], "").ok()?,
        });
    }
    // Re-enter the same instruction lowering used by the creator, with its
    // original operand and declared target roles. Both emitted wire bodies
    // must match the retained projection.
    let creator_ctx = ctx.for_ability(parent).ok()?.for_instruction(root);
    let mut derivatives = Vec::new();
    let expected = super::instructions::lower_instruction_with_groups(
        &creator_ctx, creation, &creator.targets, &creator.target_groups, &mut derivatives,
    ).ok()?;
    if expected != creator.instructions[root] || derivatives.as_slice() != std::slice::from_ref(token) {
        return None;
    }
    Some(sources)
}

fn printed_front_x(input: &ProjectionInput, version: u16) -> Option<(String, artifacts::ManaCost, u16)> {
    let [front] = input.program.faces.as_slice() else { return None };
    let printed = input.record.mana_cost.as_deref()?;
    if version < 6 || input.record.layout != "normal" || !input.record.faces.is_empty()
        || input.program.oracle_id != input.record.oracle_id || front.face_id != "front"
        || front.mana_cost.as_deref().is_some_and(|other| other != printed)
        || !printed.contains("{X}")
    {
        return None;
    }
    let (ordinary, symbols) = super::input::parse_printed_mana_cost(Some(printed)).ok()?;
    let units = super::costs::permanent_printed_x_units(version, &symbols).ok()?;
    (units > 0).then(|| (input.record.oracle_id.clone(), ordinary, units))
}

fn front_static_source<'a>(input: &'a ProjectionInput, template: &str, version: u16)
    -> Option<(&'a super::input::FaceIR, &'a super::input::AbilityIR, u32)>
{
    let [front] = input.program.faces.as_slice() else { return None };
    if version != 6 || input.record.layout != "normal" || !input.record.faces.is_empty()
        || input.program.oracle_id != input.record.oracle_id || front.face_id != "front"
    {
        return None;
    }
    let mut sources = input.program.abilities.iter().filter(|ability| ability.template_id() == Some(template));
    let source = sources.next()?;
    let line = source.source_line().filter(|line| *line != 0)?;
    (sources.next().is_none() && source.resolved_face_id() == Some("front")
        && source.ability_id == format!("static:front:n{line}")
        && source.key == format!("{}:{}", input.record.oracle_id, source.ability_id))
        .then_some((front, source, line))
}

fn verified_multikicker_price(input: &ProjectionInput, version: u16)
    -> Option<(String, u32, artifacts::ManaCost)>
{
    let (front, source, line) = front_static_source(input, "fixed-mana-multikicker-v1", version)?;
    let ctx = super::LoweringContext::new(&input.record, &input.program, version).with_face(front);
    let addon = super::costs::repeatable_addon(&ctx, source).ok()??;
    Some((source.key.clone(), line, addon.mana))
}

fn verified_partner_source(input: &ProjectionInput, version: u16) -> Option<(String, u32, String)> {
    let (_, source, line) = front_static_source(input, "commander-pairing-eligibility-v1", version)?;
    if source.event != "game.setup" || source.active_zone != "all"
        || source.capability_dependencies != ["format.commander.pairing.partner_with"]
    {
        return None;
    }
    let name = super::parse_partner_with_handler(source, &input.record.name).ok()?;
    Some((source.key.clone(), line, name))
}

fn project_one_full(
    input: &ProjectionInput,
    metadata: ProgramMetadata,
    options: &ProjectionOptions,
) -> ProjectedPackCard {
    let projection: CardProjection =
        lower_card_record(&input.record, &input.program, options.schema_version);
    let mut metadata = metadata;
    metadata.printed_front_x = printed_front_x(input, options.schema_version);
    metadata.multikicker_price = verified_multikicker_price(input, options.schema_version);
    metadata.nonlegendary_partner = verified_partner_source(input, options.schema_version);
    metadata.token_trigger = token_trigger_source(input, &projection, options.schema_version);
    metadata.derivative_abilities = derivative_ability_sources(input, &projection, options.schema_version);
    let mut status = projection.status;
    let mut card_issue = projection.card_issue;
    let mut strict_issues = Vec::new();
    let mut definition_sha256 = None;
    let derivative_count = projection.derivatives.len();
    let mut retained_card = None;
    let mut retained_derivatives = Vec::new();

    if status == CardStatus::Lowered {
        match projection.card {
            Some(card) => {
                let issues = validate_lowered_card(&card, &projection.derivatives, options);
                if issues.is_empty() {
                    definition_sha256 = compute_definition_sha256(&card);
                    if definition_sha256.is_none() {
                        strict_issues.push(
                            "failed to serialize lowered CardDefinition for canonical SHA-256"
                                .to_owned(),
                        );
                    } else {
                        retained_card = Some(card);
                        retained_derivatives = projection.derivatives;
                    }
                } else {
                    strict_issues = issues;
                }
            }
            None => {
                strict_issues
                    .push("lowered card projection is missing its CardDefinition".to_owned());
            }
        }

        if !strict_issues.is_empty() {
            status = CardStatus::BlockedNative;
            retained_card = None;
            retained_derivatives.clear();
            if card_issue.is_none() {
                card_issue = strict_issues.first().cloned();
            }
        }
    }

    let rejected_native_count = projection
        .findings
        .iter()
        .filter(|finding| finding.status == CardStatus::BlockedNative)
        .count();
    let rejected_upstream_count = projection
        .findings
        .iter()
        .filter(|finding| finding.status == CardStatus::BlockedUpstream)
        .count();
    let (card_level_only, blocker_class) =
        classify_blocker(status, rejected_native_count, rejected_upstream_count);

    let row = ProjectedCardRow {
        oracle_id: input.record.oracle_id.clone(),
        name: input.record.name.clone(),
        commander_legal: input.record.commander_legal,
        status,
        card_issue,
        findings: projection.findings,
        strict_issues,
        definition_sha256,
        derivative_count,
        rejected_native_count,
        rejected_upstream_count,
        card_level_only,
        blocker_class,
    };

    ProjectedPackCard {
        row,
        card: retained_card,
        derivatives: retained_derivatives,
        metadata,
    }
}

/// Strict single-card validation using `_np_rules_native::game::artifacts::projection::visit_card_issues`
/// as the sole source of truth (zero duplicated mirror validators or leaked `Catalog`).
fn validate_lowered_card(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    options: &ProjectionOptions,
) -> Vec<String> {
    projection::visit_card_issues(card, derivatives, options.schema_version, options.profile)
        .into_iter()
        .map(|issue| issue.detail().to_owned())
        .collect()
}

fn compute_definition_sha256(card: &CardDefinition) -> Option<String> {
    serde_json::to_value(card)
        .ok()
        .map(|value| canonical_sha256_hex(&value))
}

pub(crate) fn compute_summary_sha256(summary: &ProjectionSummary) -> String {
    let mut payload =
        serde_json::to_value(summary).expect("ProjectionSummary serializes cleanly to JSON");
    if let Some(object) = payload.as_object_mut() {
        object.remove("sha256");
    }
    canonical_sha256_hex(&payload)
}

pub(crate) fn canonical_sha256_hex(value: &Value) -> String {
    let mut canonical = Vec::new();
    write_canonical_json(value, &mut canonical)
        .expect("writing canonical JSON into a Vec<u8> succeeds");
    sha256_hex(&canonical)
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

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing hex bytes into a String succeeds");
    }
    hex
}

fn is_lower_hex(value: &str, expected_len: usize) -> bool {
    value.len() == expected_len
        && value
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

fn require_hex_field(
    value: Option<&str>,
    field_name: &str,
    expected_len: usize,
) -> Result<String, String> {
    let Some(raw) = value.map(str::trim).filter(|s| !s.is_empty()) else {
        return Err(format!("missing required provenance field `{field_name}`"));
    };
    if !is_lower_hex(raw, expected_len) {
        return Err(format!(
            "provenance field `{field_name}` must be {expected_len} lowercase hex characters, got {raw:?}"
        ));
    }
    Ok(raw.to_owned())
}

fn uniform_metadata_value(
    entries: &[&ProjectedPackCard],
    field_name: &str,
    extract: impl Fn(&ProgramMetadata) -> Option<&str>,
) -> Result<Option<String>, String> {
    let mut seen: Option<String> = None;
    for entry in entries {
        if let Some(value) = extract(&entry.metadata)
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            match &seen {
                None => seen = Some(value.to_owned()),
                Some(existing) if existing == value => {}
                Some(existing) => {
                    return Err(format!(
                        "inconsistent `{field_name}` across emitted cards: {existing:?} vs {value:?} (oracle_id={})",
                        entry.row.oracle_id
                    ));
                }
            }
        }
    }
    Ok(seen)
}

fn resolve_pack_provenance(
    config: &PackEmitConfig,
    included: &[&ProjectedPackCard],
) -> Result<PackProvenance, String> {
    let input = &config.provenance;
    let source_revision =
        require_hex_field(input.source_revision.as_deref(), "source_revision", 40)?;

    let corpus_compiler = uniform_metadata_value(included, "program.compiler_version", |m| {
        m.compiler_version.as_deref()
    })?;
    let compiler_version = input
        .compiler_version
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_owned)
        .or(corpus_compiler)
        .ok_or_else(|| "missing required provenance field `compiler_version`".to_owned())?;
    if !compiler_version.starts_with("oracle-ir-v") {
        return Err(format!(
            "provenance field `compiler_version` must start with \"oracle-ir-v\", got {compiler_version:?}"
        ));
    }

    let card_program_schema_version = input.card_program_schema_version.unwrap_or(2);
    if card_program_schema_version != 2 {
        return Err(format!(
            "provenance field `card_program_schema_version` must be 2, got {card_program_schema_version}"
        ));
    }
    for entry in included {
        if let Some(version) = entry.metadata.schema_version
            && version != 2
        {
            return Err(format!(
                "oracle_id={} has program.schema_version={version}, expected 2",
                entry.row.oracle_id
            ));
        }
    }

    let profile_name = config.profile.name().to_owned();
    if config.schema_version < 3 && config.profile != CapabilityProfile::CommanderReview {
        return Err(format!(
            "schema_version {} only supports profile \"commander_review\", got {profile_name:?}",
            config.schema_version
        ));
    }
    if let Some(explicit_profile) = input
        .profile
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        && explicit_profile != profile_name
    {
        return Err(format!(
            "provenance field `profile` ({explicit_profile:?}) does not match requested profile ({profile_name:?})"
        ));
    }
    for entry in included {
        if let Some(meta_profile) = entry
            .metadata
            .capability_profile
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            && meta_profile != profile_name
        {
            return Err(format!(
                "oracle_id={} has program.provenance.capability_profile={meta_profile:?}, expected {profile_name:?}",
                entry.row.oracle_id
            ));
        }
    }

    let rules_source_sha256 = require_hex_field(
        input.rules_source_sha256.as_deref(),
        "rules_source_sha256",
        64,
    )?;
    let oracle_source_sha256 = require_hex_field(
        input.oracle_source_sha256.as_deref(),
        "oracle_source_sha256",
        64,
    )?;
    let rulings_source_sha256 = require_hex_field(
        input.rulings_source_sha256.as_deref(),
        "rulings_source_sha256",
        64,
    )?;

    let corpus_registry = uniform_metadata_value(
        included,
        "program.provenance.capability_registry_fingerprint",
        |m| m.capability_registry_fingerprint.as_deref(),
    )?;
    let capability_registry_fingerprint = require_hex_field(
        input
            .capability_registry_fingerprint
            .as_deref()
            .or(corpus_registry.as_deref()),
        "capability_registry_fingerprint",
        64,
    )?;

    let capability_evidence_fingerprint = require_hex_field(
        input.capability_evidence_fingerprint.as_deref(),
        "capability_evidence_fingerprint",
        64,
    )?;

    let (authoring_inputs_sha256, producer_extension_sha256) = if config.schema_version >= 2 {
        (
            Some(require_hex_field(
                input.authoring_inputs_sha256.as_deref(),
                "authoring_inputs_sha256",
                64,
            )?),
            Some(require_hex_field(
                input.producer_extension_sha256.as_deref(),
                "producer_extension_sha256",
                64,
            )?),
        )
    } else {
        (
            input
                .authoring_inputs_sha256
                .as_deref()
                .map(|v| require_hex_field(Some(v), "authoring_inputs_sha256", 64))
                .transpose()?,
            input
                .producer_extension_sha256
                .as_deref()
                .map(|v| require_hex_field(Some(v), "producer_extension_sha256", 64))
                .transpose()?,
        )
    };

    Ok(PackProvenance {
        source_revision,
        compiler_version,
        card_program_schema_version,
        profile: profile_name,
        rules_source_sha256,
        oracle_source_sha256,
        rulings_source_sha256,
        capability_registry_fingerprint,
        capability_evidence_fingerprint,
        authoring_inputs_sha256,
        producer_extension_sha256,
        profile_receipt: None,
    })
}

fn resolve_decks(
    deck_inputs: &[DeckConfigInput],
    profile: CapabilityProfile,
    lowered_by_id: &BTreeMap<String, &ProjectedPackCard>,
) -> Result<(Vec<DeckDefinition>, BTreeSet<String>), String> {
    if !deck_inputs.is_empty() && profile != CapabilityProfile::CommanderReview {
        return Err(format!(
            "decks are only permitted for profile \"commander_review\", got {:?}",
            profile.name()
        ));
    }

    let mut by_name_folded: BTreeMap<String, Vec<&str>> = BTreeMap::new();
    for (oracle_id, entry) in lowered_by_id {
        let folded = entry.row.name.trim().to_ascii_lowercase();
        by_name_folded
            .entry(folded)
            .or_default()
            .push(oracle_id.as_str());
    }

    let resolve_ref = |raw: &str, deck_name: &str, role: &str| -> Result<String, String> {
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            return Err(format!("deck {deck_name:?} has empty {role} reference"));
        }
        if let Some(entry) = lowered_by_id.get(trimmed) {
            return Ok(entry.row.oracle_id.clone());
        }
        let folded = trimmed.to_ascii_lowercase();
        match by_name_folded.get(&folded).map(Vec::as_slice) {
            Some([single]) => Ok((*single).to_owned()),
            Some(many) => Err(format!(
                "deck {deck_name:?} {role} reference {trimmed:?} is ambiguous across oracle_ids {many:?}"
            )),
            None => Err(format!(
                "deck {deck_name:?} {role} reference {trimmed:?} does not match any lowered card"
            )),
        }
    };

    let mut seen_deck_names = BTreeSet::new();
    let mut resolved_decks = Vec::with_capacity(deck_inputs.len());
    let mut referenced_ids = BTreeSet::new();

    for deck in deck_inputs {
        let name = deck.name.trim();
        if name.is_empty() {
            return Err("deck name must not be empty".to_owned());
        }
        if !seen_deck_names.insert(name.to_owned()) {
            return Err(format!("duplicate deck name {name:?}"));
        }
        if deck.main.is_empty() {
            return Err(format!("deck {name:?} has empty `main` list"));
        }

        let commander = resolve_ref(&deck.commander, name, "commander")?;
        referenced_ids.insert(commander.clone());

        let mut seen_main = BTreeSet::new();
        let mut main_entries = Vec::with_capacity(deck.main.len());
        let mut total_main: u32 = 0;

        for entry in &deck.main {
            if !(1..=99).contains(&entry.quantity) {
                return Err(format!(
                    "deck {name:?} entry {:?} has quantity {} outside 1..=99",
                    entry.card, entry.quantity
                ));
            }
            let card_id = resolve_ref(&entry.card, name, "main")?;
            if card_id == commander {
                return Err(format!(
                    "deck {name:?} lists commander {card_id} inside `main`"
                ));
            }
            if !seen_main.insert(card_id.clone()) {
                return Err(format!(
                    "deck {name:?} repeats card {card_id} in `main` (combine quantities into one entry)"
                ));
            }
            total_main += u32::from(entry.quantity);
            referenced_ids.insert(card_id.clone());
            main_entries.push(DeckEntry {
                card: card_id,
                quantity: entry.quantity,
            });
        }

        if total_main != 99 {
            return Err(format!(
                "deck {name:?} `main` must total 99 cards, got {total_main}"
            ));
        }

        resolved_decks.push(DeckDefinition {
            name: name.to_owned(),
            commander,
            main: main_entries,
        });
    }

    Ok((resolved_decks, referenced_ids))
}

/// One checked line can emit a static modifier followed by an attached-goad
/// static. Retain the source coordinates and hash each actual ability separately.
/// This expansion is private to issuance and never changes the stock findings.
fn attached_goad_slots<'a>(
    card: &CardDefinition,
    findings: &'a [AbilityFinding],
    version: u16,
) -> Result<std::borrow::Cow<'a, [AbilityFinding]>, String> {
    use super::continuous::{
        HANDLER_ATTACHED, HANDLER_BOUND_DECLARATION_RULES, HANDLER_FIXED_SETTING_V1,
        attachment::goad::{CAP_ATTACHED_GOAD, HANDLER_ATTACHED_GOAD_V1},
    };
    let mut expanded = std::borrow::Cow::Borrowed(findings);
    for finding in findings {
        let invalid = || format!("{}: invalid attached goad provenance for {}", card.id, finding.key);
        if finding.key.ends_with(":attached-goad") {
            return Err(invalid());
        }
        let Some((last, primary)) = finding.handler_ids.split_last() else { continue };
        if last != HANDLER_ATTACHED_GOAD_V1 || primary.is_empty() {
            continue;
        }
        let expected = match primary {
            [fixed] if fixed == HANDLER_ATTACHED => "continuous",
            [setting] if setting == HANDLER_FIXED_SETTING_V1 => "qualified_continuous",
            [fixed, rule] if fixed == HANDLER_ATTACHED && rule == HANDLER_BOUND_DECLARATION_RULES =>
                "qualified_continuous_group",
            _ => return Err(invalid()),
        };
        let Some(line @ 1..) = finding.line else { return Err(invalid()) };
        let Some(index) = card.abilities.iter().position(|a| a.id == finding.key) else {
            return Err(invalid());
        };
        let sibling = card.abilities.get(index + 1).ok_or_else(invalid)?;
        if version != 6 || finding.face_id.as_deref() != Some("front")
            || finding.ability_id != format!("static:front:n{line}")
            || finding.key != format!("{}:{}", card.id, finding.ability_id)
            || finding.template_id.as_deref() != Some("static-attached-goad-composition-v1")
            || finding.event != "characteristics.evaluate" || finding.active_zone != "battlefield"
            || finding.native_kind.as_deref() != Some(expected)
            || card.abilities[index].kind.kind_name() != expected
            || !finding.capabilities.iter().any(|cap| cap == CAP_ATTACHED_GOAD)
            || !finding.effect_ops.is_empty() || !finding.native_ops.is_empty()
            || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
            || finding.nonfunctional_ability_word.is_some()
            || sibling.id != format!("{}:attached-goad", finding.key)
            || !matches!(sibling.kind, artifacts::AbilityKind::AttachedGoad { .. })
        {
            return Err(invalid());
        }
        let mut derived = finding.clone();
        derived.key.clone_from(&sibling.id);
        derived.native_kind = Some(sibling.kind.kind_name().to_owned());
        expanded.to_mut().push(derived);
    }
    Ok(expanded)
}

/// Ordinary Equip has two independently audited sources. The static line
/// supplies the keyword, and the pinned catalog entry supplies its activation.
/// Keep the native ability's own wire hash and never invent a keyword enum.
fn printed_equip_source<'a>(
    card: &CardDefinition,
    findings: &'a [AbilityFinding],
) -> Result<Option<&'a str>, String> {
    let mut ordinary = card.abilities.iter().filter(|ab| projection::is_ordinary_equip_ability(ab));
    let Some(ability) = ordinary.next() else { return Ok(None) };
    let invalid = || format!("{}: ordinary Equip lacks its unique printed line and catalog activation", card.id);
    if ordinary.next().is_some()
        || !card.has_type(CardType::Artifact)
        || !card.subtypes.iter().any(|ty| ty.eq_ignore_ascii_case("equipment"))
        || ability.costs.is_some() || !ability.target_groups.is_empty() || ability.has_mode_shape()
    {
        return Err(invalid());
    }
    let mut printed = findings.iter().filter(|row| {
        row.template_id.as_deref() == Some("printed-keyword-list-v1")
            && row.capabilities == ["attachment.equip.fixed_mana"]
    });
    let source = printed.next().ok_or_else(invalid)?;
    let line = source.line.filter(|line| *line > 0).ok_or_else(invalid)?;
    let local = format!("static:front:n{line}");
    if printed.next().is_some()
        || source.ability_id != local || source.key != format!("{}:{local}", card.id)
        || source.face_id.as_deref() != Some("front")
        || source.event != "continuous" || source.active_zone != "battlefield"
        || source.status != CardStatus::Lowered || source.native_kind.is_some()
        || !source.native_ops.is_empty() || !source.effect_ops.is_empty()
        || !source.handler_ids.is_empty() || !source.keywords.is_empty()
        || !source.qualified_keyword_tags.is_empty() || source.reason.is_some()
    {
        return Err(invalid());
    }
    let mut catalogs = findings.iter().filter(|row| row.key == ability.id);
    let catalog = catalogs.next().ok_or_else(invalid)?;
    if catalogs.next().is_some()
        || ability.id != format!("{}:catalog:front:ability:ab{line}", card.id)
        || catalog.ability_id != format!("ability:catalog:front:ab{line}")
        || catalog.face_id != source.face_id || catalog.line.is_some()
        || catalog.template_id.as_deref() != Some("activated-ability-catalog-v1")
        || catalog.event != "activate" || catalog.active_zone != "battlefield"
        || catalog.status != CardStatus::Lowered || catalog.native_kind.as_deref() != Some("activated")
        || catalog.native_ops != ["attach_source"] || catalog.handler_ids != ["activation.catalog.pinned.v1"]
        || !catalog.effect_ops.is_empty() || !catalog.keywords.is_empty()
        || !catalog.capabilities.is_empty() || !catalog.qualified_keyword_tags.is_empty()
        || catalog.reason.is_some()
    {
        return Err(invalid());
    }
    Ok(Some(&source.key))
}

fn is_pseudo_or_action_keyword_tag(tag: &str) -> bool {
    let normalized = tag.trim().to_ascii_lowercase().replace(['-', ' '], "_");
    matches!(
        normalized.as_str(),
        "scry"
            | "mill"
            | "surveil"
            | "landwalk"
            | "explore"
            | "treasure"
            | "food"
            | "investigate"
            | "ability_word"
    )
}

/// Only the catalog carrier verified by lower_single_ability's cycling shadow
/// check is eligible. Its native activation is covered by its own ordinary slot.
fn cycling_companion<'a>(
    card: &CardDefinition,
    shell: &AbilityFinding,
    findings: &'a [AbilityFinding],
) -> Option<&'a str> {
    let index = shell.ability_id.strip_prefix("ability:catalog:front:ab")?.parse::<u32>().ok()?;
    if index == 0 || shell.ability_id != format!("ability:catalog:front:ab{index}")
        || shell.key != format!("{}:catalog:front:ability:ab{index}", card.id)
        || shell.face_id.as_deref() != Some("front") || shell.line.is_some()
        || shell.template_id.as_deref() != Some("activated-ability-catalog-v1")
        || shell.event != "activate" || shell.active_zone != "hand"
        || shell.handler_ids != ["activation.catalog.pinned.v1"]
        || shell.native_kind.is_some() || !shell.effect_ops.is_empty()
        || !shell.native_ops.is_empty() || !shell.capabilities.is_empty() || !shell.keywords.is_empty()
    {
        return None;
    }
    let key = format!("{}:ability:ab{index}", card.id);
    let mut hosts = findings.iter().filter(|candidate| candidate.key == key);
    let host = hosts.next()?;
    (hosts.next().is_none() && host.status == CardStatus::Lowered
        && host.ability_id == format!("ability:ab{index}")
        && host.face_id == shell.face_id && host.line == Some(index)
        && host.event == "activate" && host.active_zone == "hand"
        && host.template_id.as_deref() == Some("ordinary-cycling-activation-v1")
        && host.native_kind.as_deref() == Some("activated")
        && host.effect_ops == ["draw"] && host.native_ops == ["draw"]
        && host.handler_ids == ["ability.activated.cycling.v1", "activation.catalog.pinned.v1"]
        && host.capabilities == ["activation.cycling.hand", "zone.draw.library_to_hand"])
        .then_some(host.key.as_str())
}

/// Stock checked these source lines once. Bind each known production to its
/// full native composition without fabricating additional finding rows.
fn checked_static_composition(finding: &AbilityFinding) -> Option<projection::StaticComposition> {
    use projection::StaticComposition::*;
    let (event, zone, native, composition, handlers, caps):
        (&str, &str, &str, _, &[&str], &[&str]) = match finding.template_id.as_deref()? {
        "attached-object-untap-activation-prohibition-v1" => (
            "activation.permission", "battlefield", "attached_activation_rule", AttachedActivationAndUntap,
            &["restriction.activation.fixed-public.v1"],
            &["activation.restriction.fixed_public_query", "untap.step.static_participation"]),
        "attached-static-untap-restraint-v1" if finding.native_kind.as_deref() == Some("continuous") => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedStatsAndUntap,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.attached-untap-restraint.v1"],
            &["continuous.attached.fixed_characteristics", "untap.permission.attached_static_restraint",
              "untap.step.static_participation"]),
        "attached-static-untap-restraint-v1" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", AttachedAbilityRemovalAndUntap,
            &["continuous.characteristics.fixed-public-setting.v1", "ability.static.attached-untap-restraint.v1"],
            &["continuous.characteristics.fixed_public_setting", "untap.permission.attached_static_restraint",
              "untap.step.static_participation"]),
        "static-fixed-target-prohibition-v1" => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedStatsAndSpellProhibition,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.target-prohibition.v1"],
            &["continuous.attached.fixed_characteristics", "target.prohibition.fixed_source_quality"]),
        "static-attached-restraint-rules-v2" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", AttachedCombatAndActivation,
            &["ability.static.declaration-restriction-component.v1", "ability.static.attached-activation-rule.v1"],
            &["activation.restriction.attached_static_rule", "combat.declaration.typed_components"]),
        "static-toughness-assignment-composition-v1" if finding.native_kind.as_deref() == Some("continuous") => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedToughnessAssignment,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.toughness-assignment.v1"],
            &["combat.damage.assignment.toughness", "continuous.attached.fixed_characteristics"]),
        "static-toughness-assignment-composition-v1" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", DefenderToughnessAssignment,
            &["continuous.ability.fixed-query-grant.v1", "ability.static.toughness-assignment.v1"],
            &["combat.attack.defender_permission", "combat.damage.assignment.toughness",
              "continuous.ability.fixed_query_grant"]),
        "controller-player-human-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection", PlayerAndHumanHexproof,
            &["ability.static.controller-player-target-protection.v1", "continuous.ability.fixed-query-keyword-grant.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "target.player.static_hexproof_shroud",
              "target.protection.hexproof_permanent"]),
        "controller-player-planeswalker-creature-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection",
            PlayerAndPlaneswalkerCreatureHexproof,
            &["ability.static.controller-player-target-protection.v1", "continuous.ability.fixed-query-keyword-grant.v1",
              "continuous.ability.fixed-query-keyword-grant.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "target.player.static_hexproof_shroud",
              "target.protection.hexproof_permanent"]),
        "read-ahead-saga-entry-choice-v1" => (
            "zone.change", "all", "entry", ReadAheadLore, &["replacement.entry.read-ahead.v1"],
            &["counter.producer.saga_lore", "state_based.saga_final_chapter"]),
        _ => return None,
    };
    (finding.event == event && finding.active_zone == zone
        && finding.native_kind.as_deref() == Some(native)
        && finding.handler_ids.iter().map(String::as_str).eq(handlers.iter().copied())
        && finding.capabilities.iter().map(String::as_str).eq(caps.iter().copied())
        && finding.effect_ops.is_empty() && finding.native_ops.is_empty() && finding.keywords.is_empty()
        && finding.qualified_keyword_tags.is_empty() && finding.nonfunctional_ability_word.is_none()
        && finding.reason.is_none())
        .then_some(composition)
}

fn printed_combat_keyword(finding: &AbilityFinding) -> Option<projection::PrintedCombatKeyword> {
    use projection::PrintedCombatKeyword::{Bushido, Dethrone, Melee, Mentor, Training};
    let [tag] = finding.qualified_keyword_tags.as_slice() else { return None; };
    let (keyword, handler, capability, operation) = match tag.as_str() {
        "bushido" => (Bushido, "ability.trigger.bushido.v1", "combat.trigger.bushido", "modify_source"),
        "dethrone" => (Dethrone, "ability.trigger.dethrone.v1", "counter.producer.dethrone", "add_source_counters"),
        "melee" => (Melee, "ability.trigger.melee.v1", "combat.trigger.melee", "modify_source_per_distinct_defending_player"),
        "mentor" => (Mentor, "ability.trigger.mentor.v1", "counter.producer.mentor", "add_counters"),
        "training" => (Training, "ability.trigger.training.v1", "counter.producer.training", "add_source_counters"),
        _ => return None,
    };
    (finding.template_id.as_deref() == Some("printed-keyword-list-v1")
        && finding.native_kind.as_deref() == Some("triggered")
        && finding.event == "continuous" && finding.active_zone == "battlefield"
        && finding.handler_ids == [handler] && finding.capabilities == [capability]
        && finding.native_ops == [operation] && finding.effect_ops.is_empty()
        && finding.keywords.is_empty()).then_some(keyword)
}

fn build_card_slots_for_projection(
    card: &CardDefinition,
    findings: &[AbilityFinding],
    metadata: &ProgramMetadata,
    schema_version: u16,
) -> Result<ProjectionCardSlots, String> {
    let ability_by_id: BTreeMap<&str, _> = card
        .abilities
        .iter()
        .map(|ability| (ability.id.as_str(), ability))
        .collect();
    let primary_face = projection::primary_slot_face(card, schema_version)
        .map_err(|error| error.to_string())?;
    let implicit_spell_id = projection::implicit_spell_id(card, schema_version)
        .map_err(|error| error.to_string())?;
    let secondary = card.secondary_face.as_ref();
    let secondary_by_id: BTreeMap<&str, _> = secondary.into_iter()
        .flat_map(|face| &face.abilities)
        .map(|ability| (ability.id.as_str(), ability)).collect();
    if ability_by_id.len() != card.abilities.len()
        || secondary_by_id.len() != secondary.map_or(0, |face| face.abilities.len())
        || secondary_by_id.keys().any(|id| ability_by_id.contains_key(id))
    {
        return Err(format!("{}: duplicate native ability id across card faces", card.id));
    }
    let mut secondary_keywords = BTreeSet::new();
    let mut represented_ids = BTreeSet::new();
    let equip_source = printed_equip_source(card, findings)?;
    let mut equip_emitted = false;
    let mut emitted_keywords = BTreeSet::new();
    let goad_findings = attached_goad_slots(card, findings, schema_version)?;
    let findings = goad_findings.as_ref();
    let mut slots = Vec::with_capacity(findings.len());
    let mut printed_x_claimed = false;

    for finding in findings {
        if finding.status != CardStatus::Lowered {
            return Err(format!(
                "{}: finding {} is not lowered ({:?})",
                card.id, finding.key, finding.status
            ));
        }
        let face_id = finding
            .face_id
            .as_deref()
            .ok_or_else(|| format!("{}: finding {} is missing face_id", card.id, finding.key))?;
        if !projection::is_admitted_slot_face(face_id, schema_version) {
            return Err(format!(
                "{}: finding {} has unadmitted face_id {face_id:?} for schema_version {schema_version}",
                card.id, finding.key
            ));
        }
        if finding.line == Some(0) {
            return Err(format!(
                "{}: finding {} has invalid zero source_line",
                card.id, finding.key
            ));
        }

        let on_secondary = secondary.is_some_and(|face| face_id == face.face_id);
        if !on_secondary && face_id != primary_face {
            return Err(format!("{}: finding {} names a foreign face", card.id, finding.key));
        }
        let emitted_keywords = if on_secondary {
            &mut secondary_keywords
        } else {
            &mut emitted_keywords
        };
        let mut slot_keywords_set = BTreeSet::new();
        for kw_name in &finding.keywords {
            if let Some(keyword) = keyword_from_name(kw_name) {
                slot_keywords_set.insert(keyword);
            }
        }
        let slot_keywords: Vec<Keyword> = slot_keywords_set.into_iter().collect();

        let digest = |ability: &artifacts::AbilityDefinition| -> Result<String, String> {
            let raw = serde_json::to_value(ability).map_err(|error| error.to_string())?;
            projection::canonical_json_sha256(&raw, "").map_err(|error| error.to_string())
        };
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, price)) = &metadata.multikicker_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.keywords.is_empty() && finding.effect_ops.is_empty()
            && finding.capabilities == ["casting.multikicker.fixed_mana"]
            && finding.handler_ids == ["casting.multikicker.fixed-mana.v1"]
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::RepeatableCastPrice {
                    ability: spell.id.clone(), price: *price, spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front" && !card.legendary
            && let Some((key, line, partner)) = &metadata.nonlegendary_partner
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "game.setup" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.effect_ops.is_empty()
            && finding.handler_ids == ["ability.static.partner-with.v1"]
        {
            let companion = format!("{}:trigger:front:n{line}", card.id);
            let trigger = ability_by_id.get(companion.as_str()).ok_or_else(||
                format!("{}: partner-with has no matching entry search", card.id))?;
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::NonlegendaryPartnerWith {
                    companion, partner: partner.clone(), wire_sha256: digest(trigger)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front" && finding.line.is_some()
            && finding.native_kind.as_deref() == Some("triggered")
            && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
            && finding.capabilities.iter().any(|cap| cap == "keyword.squad.fixed_mana_and_discard")
            && finding.handler_ids.is_empty() && finding.native_ops == ["create_token_copy"]
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && let Some(entry) = ability_by_id.get(finding.key.as_str())
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::DiscardSquadPrice {
                    wire_sha256: digest(entry)?, spell_wire_sha256: digest(spell)?,
                },
            });
            represented_ids.insert(entry.id.as_str());
            continue;
        }

        if let Some(composition) = checked_static_composition(finding)
            && (composition != projection::StaticComposition::ReadAheadLore
                || ability_by_id.contains_key(format!("{}:intrinsic-lore", finding.key).as_str()))
        {
            let invalid = || format!("{}: static composition differs from checked source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(invalid)?;
            if finding.ability_id != format!("static:front:n{line}") {
                return Err(invalid());
            }
            let members = projection::static_composition_members(
                card, &finding.key, face_id, line, composition, schema_version,
            ).ok_or_else(invalid)?;
            let wire_sha256 = members.iter().copied().map(digest)
                .collect::<Result<Vec<_>, _>>()?;
            if members.into_iter().any(|ability| !represented_ids.insert(ability.id.as_str())) {
                return Err(invalid());
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::StaticComposition { composition, wire_sha256 },
            });
            continue;
        }

        // One exact entry source binds the implicit spell's printed X. Further
        // X consumers retain their own ordinary ability slots and wire digests.
        if !printed_x_claimed
            && let Some((oracle_id, printed_mana, x_units)) = &metadata.printed_front_x
            && oracle_id == &card.id && face_id == "front"
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && ((finding.native_kind.as_deref() == Some("entry")
                && finding.event == "zone.change" && finding.active_zone == "all"
                && finding.keywords.is_empty() && finding.effect_ops.is_empty()
                && ((finding.template_id.as_deref() == Some("dynamic-self-entry-counter-v1")
                    && finding.handler_ids == ["replacement.zone.dynamic-self-entry-counter.v1"]
                    && (finding.capabilities == ["counter.producer.dynamic_self_entry"]
                        || finding.capabilities == ["casting.payment.mana_unit_counts", "counter.producer.dynamic_self_entry"]))
                    || (finding.template_id.as_deref() == Some("sunburst-cast-entry-counter-v1")
                        && finding.handler_ids == ["replacement.zone.sunburst.v1"]
                        && finding.capabilities == ["counter.producer.sunburst"])))
                || (finding.native_kind.as_deref() == Some("triggered")
                    && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
                    && finding.handler_ids.is_empty() && finding.keywords.is_empty()
                    && finding.capabilities.iter().any(|cap| cap == "quantity_expression.source_entry_x")
                    && ((finding.effect_ops == ["damage"] && finding.native_ops == ["damage_amount"])
                        || (finding.effect_ops == ["place_counters"]
                            && finding.native_ops == ["counter_enchanted_permanent_by_entry_x"]))))
            && let Some(entry) = ability_by_id.get(finding.key.as_str())
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedXEntry {
                    printed_mana: *printed_mana,
                    x_units: *x_units,
                    wire_sha256: digest(entry)?,
                    spell_wire_sha256: digest(spell)?,
                },
            });
            represented_ids.insert(entry.id.as_str());
            printed_x_claimed = true;
            continue;
        }
        let key = finding.key.as_str();
        if secondary.is_some() && (if on_secondary {
            ability_by_id.contains_key(key)
        } else {
            secondary_by_id.contains_key(key)
        }) {
            return Err(format!("{}: finding {key} crosses its native face", card.id));
        }
        let owned = if on_secondary { &secondary_by_id } else { &ability_by_id };
        if let Some(ability) = owned.get(key) {
            if finding.native_kind.as_deref() != Some(ability.kind.kind_name()) {
                return Err(format!("{}: finding {key} has a different native kind", card.id));
            }
            let raw_ability = serde_json::to_value(ability).map_err(|error| {
                format!(
                    "{}: failed to serialize ability {}: {error}",
                    card.id, ability.id
                )
            })?;
            let wire_sha256 = projection::canonical_json_sha256(&raw_ability, "")
                .map_err(|error| format!("{}: {error}", card.id))?;
            let cycling = projection::is_cycling_ability(ability);
            let has_scry = projection::ability_has_scry(ability)
                .map_err(|error| format!("{}: {error}", card.id))?;
            let scry = has_scry
                && finding
                    .keywords
                    .iter()
                    .any(|kw| kw.trim().eq_ignore_ascii_case("scry"));
            represented_ids.insert(ability.id.as_str());
            emitted_keywords.extend(slot_keywords.iter().copied());
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: slot_keywords,
                    equip: false,
                    scry,
                    cycling,
                    wire_sha256,
                },
            });
        } else if let Some(proof) = metadata.token_trigger.as_ref()
            && finding.key == proof.key && on_secondary
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.native_kind.as_deref() == Some("triggered")
            && finding.template_id.as_deref() == Some("fixed-keyword-firebending-event-effect-v1")
            && finding.event == "creature.attacks" && finding.active_zone == "battlefield"
            && finding.native_ops == ["add_mana"] && finding.effect_ops == ["mana"]
            && finding.keywords.is_empty()
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::TokenGrantedTrigger {
                    parent: proof.parent.clone(), token: proof.token.clone(),
                    amount: proof.amount, wire_sha256: proof.wire_sha256.clone(),
                },
            });
        } else if let Some(proof) = metadata.derivative_abilities.iter().find(|proof|
            proof.key == finding.key && proof.face == face_id && Some(proof.line) == finding.line)
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.native_kind.as_deref() == Some(match proof.child {
                DerivativeAbilityKind::Triggered => "triggered",
                DerivativeAbilityKind::EquipmentStatic | DerivativeAbilityKind::EquipmentEquip =>
                    "equipment_token_child",
            })
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::DerivativeAbility {
                    parent: proof.parent.clone(), token: proof.token.clone(), child: proof.child,
                    wire_sha256: proof.wire_sha256.clone(),
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_triggered") {
            let fail = || format!("{}: no exact embedded spell trigger for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let [artifacts::Operation::ModifyTarget { modifier, target: 0, condition: None }] =
                parent.instructions.as_slice() else { return Err(fail()) };
            let [grant @ artifacts::GrantedAbility::Triggered {
                ability_id, event, body: Some(body), ..
            }] = modifier.granted_abilities.as_slice() else { return Err(fail()) };
            if schema_version != 6 || face_id != "front" || finding.line.is_none()
                || finding.key != format!("{}:{ability_id}", card.id)
                || finding.ability_id != *ability_id || body.id != *ability_id
                || finding.event != *event || finding.active_zone != "battlefield"
                || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == finding.line)
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(grant).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SpellGrantedTrigger {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        } else if card
            .aura_enchant
            .as_ref()
            .is_some_and(|aura| aura.ability == finding.key)
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuraEnchant,
            });
        } else if equip_source == Some(finding.key.as_str()) {
            if std::mem::replace(&mut equip_emitted, true) {
                return Err(format!("{}: duplicate printed Equip source", card.id));
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedKeywords {
                    keywords: Vec::new(),
                    equip: true,
                },
            });
        } else if !slot_keywords.is_empty() {
            emitted_keywords.extend(slot_keywords.iter().copied());
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedKeywords {
                    keywords: slot_keywords,
                    equip: false,
                },
            });
        } else if schema_version == 6 && !card.token && face_id == "front"
            && let Some(keyword) = printed_combat_keyword(finding)
        {
            let bad = || format!("{}: inconsistent printed combat keyword source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(bad)?;
            if finding.ability_id != format!("static:front:n{line}")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(bad());
            }
            let child_id = format!("{}:{}", finding.key, keyword.suffix());
            let child = ability_by_id.get(child_id.as_str()).ok_or_else(bad)?;
            if !represented_ids.insert(child.id.as_str()) {
                return Err(bad());
            }
            let raw = serde_json::to_value(child).map_err(|_| bad())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedCombatTrigger {
                    keyword, wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| bad())?,
                },
            });
        } else if schema_version == 6 && !card.token
            && face_id == "front" && finding.active_zone == "all"
            && finding.keywords.is_empty() && finding.effect_ops.is_empty() && finding.native_ops.is_empty()
            && matches!(finding.template_id.as_deref(), Some("intrinsic-tapped-entry-color-composition-v1"
                | "continuous-query-power-toughness-definition-v1"
                | "continuous-linked-opponent-characteristic-definition-v1"))
        {
            use artifacts::entry::EntryRule;
            let bad = || format!("{}: inconsistent derived static source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(bad)?;
            if finding.ability_id != format!("static:front:n{line}")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(bad());
            }
            let child = |suffix: &str| {
                ability_by_id.get(format!("{}:{suffix}", finding.key).as_str()).copied()
            };
            let mut claim = |suffix: &str| -> Result<String, String> {
                let ab = child(suffix).ok_or_else(bad)?;
                if !represented_ids.insert(ab.id.as_str()) { return Err(bad()); }
                let raw = serde_json::to_value(ab).map_err(|_| bad())?;
                projection::canonical_json_sha256(&raw, "").map_err(|_| bad())
            };
            let representation = match finding.template_id.as_deref() {
                Some("intrinsic-tapped-entry-color-composition-v1")
                    if finding.event == "zone.change" && finding.native_kind.as_deref() == Some("entry")
                        && finding.capabilities == ["zone.entry.color_designation_composition",
                            "zone.entry.public_designation", "zone.entry.tapped_state"] =>
                {
                    let excluded = match &child("entry").ok_or_else(bad)?.kind {
                        artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColor }
                            if finding.handler_ids == ["replacement.zone.entry-state.v1",
                                "replacement.zone.entry-designation.v1"] => None,
                        artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColorExcluding { excluded } }
                            if finding.handler_ids == ["replacement.zone.entry-state.v1",
                                "replacement.zone.entry-color-exclusion.v2"] => Some(*excluded),
                        _ => return Err(bad()),
                    };
                    ProjectionSlotRepresentation::TappedColorEntry {
                        tapped_sha256: claim("tapped")?, color_sha256: claim("entry")?, excluded,
                    }
                }
                Some(template @ ("continuous-query-power-toughness-definition-v1"
                    | "continuous-linked-opponent-characteristic-definition-v1"))
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities.iter().any(|c| c == "continuous.characteristics.query_power_toughness_definition") =>
                {
                    if template == "continuous-linked-opponent-characteristic-definition-v1" {
                        let prior = line.checked_sub(1).filter(|line| *line != 0).ok_or_else(bad)?;
                        let entry_key = format!("{}:static:front:n{prior}", card.id);
                        if finding.capabilities != ["continuous.characteristics.query_power_toughness_definition",
                            "zone.entry.public_designation"]
                            || !child("power").is_some_and(|ability| matches!(&ability.kind,
                                artifacts::AbilityKind::StatDefinition { definition }
                                    if matches!(definition.quantity.domain, artifacts::quantity::QueryDomain::LinkedOpponentDefinition(_))))
                            || !findings.iter().any(|source| source.key == entry_key
                                && source.ability_id == format!("static:front:n{prior}")
                                && source.template_id.as_deref() == Some("linked-entry-opponent-v1")
                                && source.face_id == finding.face_id && source.line == Some(prior)
                                && source.event == "zone.change" && source.active_zone == "all"
                                && source.native_kind.as_deref() == Some("entry")
                                && source.capabilities == ["zone.entry.public_designation"]
                                && source.handler_ids == ["replacement.zone.linked-entry-opponent.v1"])
                        {
                            return Err(bad());
                        }
                    }
                    ProjectionSlotRepresentation::DerivedStat {
                        power_sha256: child("power").map(|_| claim("power")).transpose()?,
                        toughness_sha256: child("toughness").map(|_| claim("toughness")).transpose()?,
                    }
                }
                _ => return Err(bad()),
            };
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line, representation,
            });
        } else if schema_version == 6 && !card.token
            && let Some(host) = cycling_companion(card, finding, findings)
            && ability_by_id.get(host).is_some_and(|ab| projection::is_cycling_ability(ab))
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::CyclingCatalog { ability: host.to_owned() },
            });
        } else if card.abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|cost| cost.kicker.is_some())
        }) {
            return Err(format!(
                "{}: kicker/CastCost source-slot synthesis requires lowering/mod.rs follow-up (finding {})",
                card.id, finding.key
            ));
        } else if finding.native_kind.as_deref() == Some("printed_keywords")
            && !finding.keywords.is_empty()
            && finding
                .keywords
                .iter()
                .all(|tag| is_pseudo_or_action_keyword_tag(tag))
        {
            // Pseudo-keyword or action tags (e.g. scry, mill, surveil) do not map to `Keyword`
            // enum variants and `source_slots` rejects empty `PrintedKeywords`.
            continue;
        } else {
            return Err(format!(
                "{}: unmapped lowered finding {} (native_kind={:?}, keywords={:?})",
                card.id, finding.key, finding.native_kind, finding.keywords
            ));
        }
    }

    if equip_source.is_some() != equip_emitted {
        return Err(format!("{}: ordinary Equip lacks its printed source slot", card.id));
    }

    // Delayed companions borrow the audited printed line, with independent wire digests.
    if schema_version == 6 {
        for child in &card.abilities {
            if !matches!(child.kind, artifacts::AbilityKind::Triggered {
                event: artifacts::TriggerEvent::DelayedBoundary,
            }) {
                continue;
            }
            let fail = || format!("{}: invalid delayed companion {}", card.id, child.id);
            let (parent_key, index) = child.id.rsplit_once(":delayed:").ok_or_else(fail)?;
            let source = findings.iter().find(|finding| finding.key == parent_key).ok_or_else(fail)?;
            let line = source.line.ok_or_else(fail)?;
            let source_bound_death = ability_by_id.get(parent_key).is_some_and(|parent|
                matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                    object_binding: Some(artifacts::instruction::DelayedObjectBinding::SmallOwnedDeathArrival), ..
                }]));
            if source_bound_death && source.event != "permanent.graveyard" {
                return Err(fail());
            }
            let (zone, kind, expected_source) = match (source.event.as_str(), index, source.effect_ops.as_slice()) {
                ("resolve", "1", [_, schedule]) if schedule == "delayed_trigger" =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("activate", "0", [schedule]) if schedule == "schedule_fixed_object_action" =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
                ("permanent.graveyard.self", "0", [schedule]) if schedule == "schedule_fixed_object_action" =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("permanent.graveyard", "0", [schedule]) if source_bound_death
                    && schedule == "schedule_fixed_object_action" && source.native_ops == ["schedule_delayed_trigger", "optional_controlled"]
                    && ["effect.choice.optional_fixed", "trigger.delayed.fixed_object_action",
                        "trigger.delayed.source_bound_graveyard_return"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("permanent.enter.self", "0", [schedule]) if schedule == "delayed_trigger" =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("card.discarded.opponent_effect.self", "1", [life, schedule])
                    if life == "life" && schedule == "schedule_fixed_object_action" =>
                    ("public_discard_destination", "triggered", format!("trigger:front:n{line}")),
                _ => return Err(fail()),
            };
            if source.face_id.as_deref() != Some("front") || source.active_zone != zone || source.native_kind.as_deref() != Some(kind)
                || source.ability_id != expected_source || parent_key != format!("{}:{expected_source}", card.id)
                || !represented_ids.contains(parent_key) || !represented_ids.insert(child.id.as_str())
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(child).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: child.id.clone(), face_id: "front".to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: Vec::new(), equip: false, scry: false, cycling: false,
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        }
    }

    if let Some(face) = secondary {
        if let Some(id) = secondary_by_id.keys().find(|id| !represented_ids.contains(**id)) {
            return Err(format!("{}: unrepresented secondary ability {id}", card.id));
        }
        if secondary_keywords != face.keywords.iter().copied().collect() {
            return Err(format!("{}: source keywords differ on face {}", card.id, face.face_id));
        }
    }

    let unrepresented: Vec<&str> = card
        .abilities
        .iter()
        .map(|ability| ability.id.as_str())
        .filter(|id| !represented_ids.contains(id))
        .collect();
    let implicit_permanent_spell = if unrepresented.is_empty() {
        false
    } else if unrepresented == [implicit_spell_id.as_str()]
        && ![CardType::Instant, CardType::Sorcery, CardType::Land]
            .into_iter()
            .any(|form| card.has_type(form))
    {
        true
    } else {
        return Err(format!(
            "{}: unrepresented native ability id(s) {unrepresented:?} (expected empty or [{implicit_spell_id:?}] for non-instant/sorcery/land)",
            card.id
        ));
    };

    let card_keywords: BTreeSet<Keyword> = card.keywords.iter().copied().collect();
    if emitted_keywords != card_keywords {
        return Err(format!(
            "{}: emitted source-slot keywords {emitted_keywords:?} do not match card.keywords {card_keywords:?}",
            card.id
        ));
    }

    let stock_preflight_program_fingerprint = metadata
        .stock_preflight_program_fingerprint
        .clone()
        .unwrap_or_else(|| card.source.card_program_fingerprint.clone());

    projection::build_card_source_slots(
        card,
        stock_preflight_program_fingerprint,
        implicit_permanent_spell,
        slots,
        schema_version,
    )
    .map_err(|error| error.to_string())
}

/// Assemble, verify via `Catalog::from_json_for`, and serialize a playable `pack.json`.
pub fn emit_verified_pack(
    entries: Vec<ProjectedPackCard>,
    config: &PackEmitConfig,
) -> Result<(Vec<u8>, PackEmitReceipt), String> {
    if !matches!(config.schema_version, 2..=artifacts::PACK_SCHEMA_VERSION) {
        return Err(format!(
            "unsupported pack schema_version {} (expected 2..={})",
            config.schema_version,
            artifacts::PACK_SCHEMA_VERSION
        ));
    }

    let mut by_oracle_id: BTreeMap<String, ProjectedPackCard> = BTreeMap::new();
    for entry in entries {
        let oracle_id = entry.row.oracle_id.clone();
        if let Some(existing) = by_oracle_id.get(&oracle_id) {
            let same_sha = existing.row.definition_sha256 == entry.row.definition_sha256;
            let same_status = existing.row.status == entry.row.status;
            let same_card = match (&existing.card, &entry.card) {
                (Some(left), Some(right)) => {
                    serde_json::to_value(left).ok() == serde_json::to_value(right).ok()
                }
                (None, None) => true,
                _ => false,
            };
            if !same_sha || !same_status || !same_card
                || existing.row.findings != entry.row.findings
                || existing.metadata != entry.metadata
                || serde_json::to_value(&existing.derivatives).ok()
                    != serde_json::to_value(&entry.derivatives).ok()
            {
                return Err(format!(
                    "conflicting duplicate oracle_id {oracle_id} in pack emission input"
                ));
            }
            continue;
        }
        by_oracle_id.insert(oracle_id, entry);
    }

    let mut lowered_by_id: BTreeMap<String, &ProjectedPackCard> = BTreeMap::new();
    let mut blocked_entries: Vec<(String, String)> = Vec::new();
    for (oracle_id, entry) in &by_oracle_id {
        if entry.row.status == CardStatus::Lowered && entry.card.is_some() {
            lowered_by_id.insert(oracle_id.clone(), entry);
        } else {
            let reason = entry
                .row
                .card_issue
                .clone()
                .or_else(|| entry.row.strict_issues.first().cloned())
                .unwrap_or_else(|| format!("{:?}", entry.row.status));
            blocked_entries.push((oracle_id.clone(), reason));
        }
    }

    if !config.allow_partial && config.scope == PackScope::Lowered && !blocked_entries.is_empty() {
        let preview: Vec<String> = blocked_entries
            .iter()
            .take(10)
            .map(|(id, reason)| format!("{id}: {reason}"))
            .collect();
        return Err(format!(
            "pack emission blocked by {} non-lowered card(s) (pass allow_partial to skip): {}",
            blocked_entries.len(),
            preview.join("; ")
        ));
    }

    let (decks, referenced_ids) = resolve_decks(&config.decks, config.profile, &lowered_by_id)?;

    let included: Vec<&ProjectedPackCard> = match config.scope {
        PackScope::Lowered => lowered_by_id.values().copied().collect(),
        PackScope::DecksOnly => {
            if config.decks.is_empty() {
                return Err("pack scope `decks-only` requires at least one deck".to_owned());
            }
            lowered_by_id
                .iter()
                .filter(|(id, _)| referenced_ids.contains(id.as_str()))
                .map(|(_, entry)| *entry)
                .collect()
        }
    };

    if included.is_empty() {
        return Err("pack emission has zero included lowered cards".to_owned());
    }

    let provenance = resolve_pack_provenance(config, &included)?;

    let mut cards: Vec<CardDefinition> = Vec::with_capacity(included.len());
    let mut included_oracle_ids: Vec<String> = Vec::with_capacity(included.len());
    let mut tokens_by_id: BTreeMap<String, (TokenDefinition, Value)> = BTreeMap::new();
    let mut card_slots: Vec<ProjectionCardSlots> = Vec::new();

    for entry in &included {
        let card = entry.card.as_ref().ok_or_else(|| {
            format!(
                "internal error: lowered card {} missing definition",
                entry.row.oracle_id
            )
        })?;
        if card.id != entry.row.oracle_id
            || entry.row.definition_sha256.is_none()
            || entry.row.definition_sha256 != compute_definition_sha256(card)
        {
            return Err(format!("{}: native definition differs from its checked projection", entry.row.oracle_id));
        }
        included_oracle_ids.push(card.id.clone());
        cards.push(card.clone());

        for token in &entry.derivatives {
            let value = serde_json::to_value(token)
                .map_err(|error| format!("failed to serialize token {}: {error}", token.id))?;
            if let Some((_, existing_value)) = tokens_by_id.get(&token.id) {
                if existing_value != &value {
                    return Err(format!(
                        "conflicting duplicate token definition id {:?}",
                        token.id
                    ));
                }
            } else {
                tokens_by_id.insert(token.id.clone(), (token.clone(), value));
            }
        }

        if config.schema_version >= 4 {
            card_slots.push(build_card_slots_for_projection(
                card,
                &entry.row.findings,
                &entry.metadata,
                config.schema_version,
            )?);
        }
    }

    let token_definitions: Vec<TokenDefinition> =
        tokens_by_id.into_values().map(|(token, _)| token).collect();

    let source_slots: Option<ProjectionSourceSlotReceipt> = if config.schema_version >= 4 {
        Some(
            projection::build_source_slot_receipt(config.profile, card_slots)
                .map_err(|error| error.to_string())?,
        )
    } else {
        None
    };

    let (bytes, assembly) = projection::assemble_verified_pack_json(
        config.schema_version,
        config.profile,
        provenance,
        cards,
        token_definitions,
        decks,
        source_slots,
    )
    .map_err(|error| error.to_string())?;

    let mut skipped_oracle_ids = blocked_entries;
    if config.scope == PackScope::DecksOnly {
        for (oracle_id, _) in &lowered_by_id {
            if !referenced_ids.contains(oracle_id.as_str()) {
                skipped_oracle_ids
                    .push((oracle_id.clone(), "excluded by decks-only scope".to_owned()));
            }
        }
        skipped_oracle_ids.sort_by(|left, right| left.0.cmp(&right.0));
    }

    let receipt = PackEmitReceipt {
        fingerprint: assembly.fingerprint,
        schema_version: assembly.schema_version,
        profile: assembly.profile.name().to_owned(),
        cards_included: assembly.cards,
        tokens_included: assembly.token_definitions,
        decks_included: assembly.decks,
        cards_skipped: skipped_oracle_ids.len(),
        included_oracle_ids,
        skipped_oracle_ids,
    };

    Ok((bytes, receipt))
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardProvenance, CardType, Catalog, ManaColor, ManaCost,
        ManaOutput, Operation, activation_requirements::ActivationRequirements,
    };
    use serde_json::json;

    const HEX40: &str = "0123456789abcdef0123456789abcdef01234567";
    const HEX64_A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const HEX64_B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const HEX64_C: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
    const HEX64_D: &str = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd";
    const HEX64_E: &str = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee";
    const HEX64_F: &str = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";
    const HEX64_1: &str = "1111111111111111111111111111111111111111111111111111111111111111";

    fn sample_provenance_input() -> PackProvenanceInput {
        PackProvenanceInput {
            source_revision: Some(HEX40.to_owned()),
            compiler_version: Some("oracle-ir-v1301".to_owned()),
            card_program_schema_version: Some(2),
            profile: Some("commander_review".to_owned()),
            rules_source_sha256: Some(HEX64_A.to_owned()),
            oracle_source_sha256: Some(HEX64_B.to_owned()),
            rulings_source_sha256: Some(HEX64_C.to_owned()),
            capability_registry_fingerprint: Some(HEX64_D.to_owned()),
            capability_evidence_fingerprint: Some(HEX64_E.to_owned()),
            authoring_inputs_sha256: Some(HEX64_F.to_owned()),
            producer_extension_sha256: Some(HEX64_1.to_owned()),
        }
    }

    fn sample_config() -> PackEmitConfig {
        PackEmitConfig {
            schema_version: 6,
            profile: CapabilityProfile::CommanderReview,
            scope: PackScope::Lowered,
            allow_partial: false,
            provenance: sample_provenance_input(),
            decks: Vec::new(),
        }
    }

    fn sample_metadata() -> ProgramMetadata {
        ProgramMetadata {
            compiler_version: Some("oracle-ir-v1301".to_owned()),
            printed_front_x: None,
            multikicker_price: None,
            nonlegendary_partner: None,
            token_trigger: None,
            derivative_abilities: Vec::new(),
            schema_version: Some(2),
            capability_profile: Some("commander_review".to_owned()),
            capability_registry_fingerprint: Some(HEX64_D.to_owned()),
            stock_preflight_program_fingerprint: Some(HEX64_A.to_owned()),
        }
    }

    fn sample_finding(
        key: &str,
        face_id: &str,
        line: Option<u32>,
        native_kind: Option<&str>,
        keywords: Vec<&str>,
    ) -> AbilityFinding {
        AbilityFinding {
            key: key.to_owned(),
            ability_id: key.to_owned(),
            face_id: Some(face_id.to_owned()),
            line,
            event: "none".to_owned(),
            active_zone: "battlefield".to_owned(),
            template_id: None,
            capabilities: Vec::new(),
            effect_ops: Vec::new(),
            handler_ids: Vec::new(),
            status: CardStatus::Lowered,
            native_kind: native_kind.map(str::to_owned),
            native_ops: Vec::new(),
            keywords: keywords.into_iter().map(str::to_owned).collect(),
            qualified_keyword_tags: Vec::new(),
            nonfunctional_ability_word: None,
            reason: None,
        }
    }

    #[test]
    fn static_composition_requires_the_checked_template_handlers_and_capabilities() {
        let mut finding = sample_finding(
            "a:static:front:n1", "front", Some(1), Some("entry"), vec![],
        );
        finding.ability_id = "static:front:n1".into();
        finding.active_zone = "all".into();
        finding.event = "zone.change".into();
        finding.template_id = Some("read-ahead-saga-entry-choice-v1".into());
        finding.handler_ids = vec!["replacement.entry.read-ahead.v1".into()];
        finding.capabilities = vec!["counter.producer.saga_lore".into(),
            "state_based.saga_final_chapter".into()];
        assert_eq!(checked_static_composition(&finding), Some(projection::StaticComposition::ReadAheadLore));
        let mut wrong_kind = finding.clone();
        wrong_kind.native_kind = Some("continuous".into());
        assert_eq!(checked_static_composition(&wrong_kind), None);
        let mut wrong_handler = finding.clone();
        wrong_handler.handler_ids.push("replacement.entry.read-ahead.v1".into());
        assert_eq!(checked_static_composition(&wrong_handler), None);
        finding.capabilities.pop();
        assert_eq!(checked_static_composition(&finding), None);
    }

    fn sample_card(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        legendary: bool,
        basic: bool,
        abilities: Vec<AbilityDefinition>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.to_owned(),
            name: name.to_owned(),
            card_types,
            legendary,
            basic,
            snow: false,
            world: false,
            token: false,
            subtypes: if basic && is_land {
                vec!["Plains".to_owned()]
            } else if is_creature {
                vec!["Soldier".to_owned()]
            } else {
                Vec::new()
            },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords,
            colors: if is_land {
                Vec::new()
            } else {
                vec![ManaColor::White]
            },
            color_identity: vec![ManaColor::White],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: HEX64_B.to_owned(),
                rulings_source_hash: HEX64_C.to_owned(),
                card_program_fingerprint: HEX64_A.to_owned(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn sample_implicit_spell(card_id: &str, face_id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{card_id}:spell:{face_id}"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn printed_combat_keyword_binds_kind_source_line_and_digest() {
        use artifacts::{CounterKind, TriggerEvent};
        use _np_rules_native::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
        let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
        let key = format!("{id}:static:front:n2");
        let mut finding = sample_finding(&key, "front", Some(2), Some("triggered"), vec![]);
        finding.ability_id = "static:front:n2".into();
        finding.event = "continuous".into();
        finding.template_id = Some("printed-keyword-list-v1".into());
        finding.capabilities = vec!["counter.producer.training".into()];
        finding.handler_ids = vec!["ability.trigger.training.v1".into()];
        finding.qualified_keyword_tags = vec!["training".into()];
        finding.native_ops = vec!["add_source_counters".into()];

        let mut child = sample_implicit_spell(id, "front");
        child.id = format!("{key}:training");
        child.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::SourceWithStrongerCoAttacker },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }) };
        child.instructions = vec![Operation::AddSourceCounters {
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }];
        let make = |child| sample_card(id, "Printed training", vec![CardType::Creature], false, false, vec![child], vec![]);
        let card = make(child.clone());
        let issue = |card: &CardDefinition, source: &AbilityFinding| {
            build_card_slots_for_projection(card, std::slice::from_ref(source), &sample_metadata(), 6)
        };
        issue(&card, &finding).unwrap();
        let mut wrong = finding.clone();
        wrong.line = Some(3);
        assert!(issue(&card, &wrong).is_err());
        wrong = finding.clone();
        wrong.face_id = Some("back".into());
        assert!(issue(&card, &wrong).is_err());
        wrong = finding.clone();
        wrong.handler_ids = vec!["ability.trigger.dethrone.v1".into()];
        assert!(issue(&card, &wrong).is_err());

        let slot = ProjectionSourceSlot {
            key, face_id: "front".into(), source_line: Some(2),
            representation: ProjectionSlotRepresentation::PrintedCombatTrigger {
                keyword: projection::PrintedCombatKeyword::Training, wire_sha256: HEX64_A.into(),
            },
        };
        assert!(projection::build_card_source_slots(&card, HEX64_B.into(), false, vec![slot], 6).is_err());
        child.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        assert!(issue(&make(child), &finding).is_err());
    }

    #[test]
    fn linked_opponent_static_slot_requires_its_exact_entry_and_axes() {
        use artifacts::{DefinedStat, EffectiveStat, EntryRule};
        use artifacts::quantity::{LinkedOpponentMetric, QueryDomain, QueryQuantity, QueryReduction};
        let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
        let entry_key = format!("{id}:static:front:n1");
        let stat_key = format!("{id}:static:front:n2");
        let mut entry_finding = sample_finding(&entry_key, "front", Some(1), Some("entry"), vec![]);
        entry_finding.ability_id = "static:front:n1".into();
        entry_finding.event = "zone.change".into();
        entry_finding.active_zone = "all".into();
        entry_finding.template_id = Some("linked-entry-opponent-v1".into());
        entry_finding.capabilities = vec!["zone.entry.public_designation".into()];
        entry_finding.handler_ids = vec!["replacement.zone.linked-entry-opponent.v1".into()];
        let mut stat_finding = sample_finding(&stat_key, "front", Some(2), Some("stat_definition"), vec![]);
        stat_finding.ability_id = "static:front:n2".into();
        stat_finding.event = "continuous".into();
        stat_finding.active_zone = "all".into();
        stat_finding.template_id = Some("continuous-linked-opponent-characteristic-definition-v1".into());
        stat_finding.capabilities = vec!["continuous.characteristics.query_power_toughness_definition".into(),
            "zone.entry.public_designation".into()];
        stat_finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];

        let mut entry = sample_implicit_spell(id, "front");
        entry.id = entry_key;
        entry.kind = AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
            changes_entry_controller: false, counter_per_controlled_creature: None,
        } };
        let axis = |suffix, characteristic| {
            let mut child = sample_implicit_spell(id, "front");
            child.id = format!("{stat_key}:{suffix}");
            child.kind = AbilityKind::StatDefinition { definition: DefinedStat {
                characteristic, offset: 1,
                quantity: QueryQuantity {
                    domain: QueryDomain::LinkedOpponentDefinition(LinkedOpponentMetric::Creatures),
                    predicate: Default::default(), reduction: QueryReduction::Count,
                },
            } };
            child
        };
        let axes = [axis("power", EffectiveStat::Power), axis("toughness", EffectiveStat::Toughness)];
        let mut card = sample_card(id, "Chosen-opponent statistic", vec![CardType::Creature],
            false, false, vec![entry, axes[0].clone(), axes[1].clone()], vec![]);
        card.power = None;
        card.toughness = None;
        let findings = vec![entry_finding, stat_finding];
        let check = |card: &CardDefinition, findings: &[AbilityFinding]| build_card_slots_for_projection(card, findings, &sample_metadata(), 6);
        check(&card, &findings).unwrap();
        assert!(check(&card, &findings[1..]).is_err());
        card.abilities[0].kind = AbilityKind::Entry { rule: EntryRule::Tapped };
        assert!(check(&card, &findings).is_err());
        card.abilities[0].kind = AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
            changes_entry_controller: false, counter_per_controlled_creature: None,
        } };
        card.abilities.pop();
        assert!(check(&card, &findings).is_err());
    }

    #[test]
    fn projection_static_axes_require_exact_line_kind_and_child_characteristic() {
        use artifacts::{DefinedStat, EffectiveStat, ObjectPredicate};
        use artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
        let key = format!("{id}:static:front:n2");
        let mut finding = sample_finding(&key, "front", Some(2), Some("stat_definition"), vec![]);
        finding.ability_id = "static:front:n2".into();
        finding.event = "continuous".into();
        finding.active_zone = "all".into();
        finding.template_id = Some("continuous-query-power-toughness-definition-v1".into());
        finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];
        finding.capabilities = vec!["continuous.characteristics.query_power_toughness_definition".into()];
        let axis = |suffix: &str, characteristic| {
            let mut ab = sample_implicit_spell(id, "front");
            ab.id = format!("{key}:{suffix}");
            ab.kind = AbilityKind::StatDefinition { definition: DefinedStat {
                characteristic, offset: 0,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![_np_rules_native::game::state::Zone::Battlefield],
                        controller: artifacts::ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    },
                    reduction: QueryReduction::Count,
                },
            }};
            ab
        };
        let check = |children, source: &AbilityFinding| {
            let mut card = sample_card(id, "Source fixture", vec![CardType::Creature], false, false, children, vec![]);
            card.power = None;
            card.toughness = None;
            build_card_slots_for_projection(&card, std::slice::from_ref(source), &sample_metadata(), 6)
        };
        let power = axis("power", EffectiveStat::Power);
        let toughness = axis("toughness", EffectiveStat::Toughness);
        check(vec![power.clone()], &finding).unwrap();
        check(vec![power.clone(), toughness.clone()], &finding).unwrap();
        assert!(check(vec![axis("power", EffectiveStat::Toughness)], &finding).is_err());
        assert!(check(vec![], &finding).is_err());
        let mut bad = finding.clone();
        bad.line = Some(3);
        assert!(check(vec![power.clone()], &bad).is_err());
        let mut bad = finding.clone();
        bad.face_id = Some("back".into());
        assert!(check(vec![power.clone()], &bad).is_err());
        finding.native_kind = Some("entry".into());
        assert!(check(vec![power], &finding).is_err());
    }

    fn sample_token_spell(card_id: &str, token_id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{card_id}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::CreateToken {
                token: token_id.to_owned(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn sample_tap_mana_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.to_owned(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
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
        }
    }

    fn make_entry(
        card: CardDefinition,
        findings: Vec<AbilityFinding>,
        derivatives: Vec<TokenDefinition>,
    ) -> ProjectedPackCard {
        let sha = compute_definition_sha256(&card);
        let row = ProjectedCardRow {
            oracle_id: card.id.clone(),
            name: card.name.clone(),
            commander_legal: true,
            status: CardStatus::Lowered,
            card_issue: None,
            findings,
            strict_issues: Vec::new(),
            definition_sha256: sha,
            derivative_count: derivatives.len(),
            rejected_native_count: 0,
            rejected_upstream_count: 0,
            card_level_only: false,
            blocker_class: BlockerClass::None,
        };
        ProjectedPackCard {
            row,
            card: Some(card),
            derivatives,
            metadata: sample_metadata(),
        }
    }

    fn make_blocked_entry(oracle_id: &str, name: &str, reason: &str) -> ProjectedPackCard {
        let row = ProjectedCardRow {
            oracle_id: oracle_id.to_owned(),
            name: name.to_owned(),
            commander_legal: true,
            status: CardStatus::BlockedNative,
            card_issue: Some(reason.to_owned()),
            findings: Vec::new(),
            strict_issues: vec![reason.to_owned()],
            definition_sha256: None,
            derivative_count: 0,
            rejected_native_count: 0,
            rejected_upstream_count: 0,
            card_level_only: true,
            blocker_class: BlockerClass::CardLevelNative,
        };
        ProjectedPackCard {
            row,
            card: None,
            derivatives: Vec::new(),
            metadata: ProgramMetadata::default(),
        }
    }

    #[test]
    fn equip_receipt_binds_only_the_matching_static_line_to_the_catalog() {
        use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
        use _np_rules_native::game::state::Zone;
        let id = "00000000-0000-0000-0000-000000000040";
        let key = format!("{id}:catalog:front:ability:ab3");
        let mut equip = sample_tap_mana_ability(&key);
        let AbilityKind::Activated { activation } = &mut equip.kind else { unreachable!() };
        activation.cost.tap_source = false;
        activation.cost.mana.generic = 2;
        activation.timing = ActivationTiming::Sorcery;
        activation.result = ActivationResult::Stack;
        equip.targets.push(TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..Default::default()
            }
        });
        equip.instructions.push(Operation::AttachSource { target: 0 });
        let mut card = sample_card(id, "Test Equipment", vec![CardType::Artifact], false, false,
            vec![sample_implicit_spell(id, "front"), equip], vec![]);
        card.subtypes.push("equipment".into());
        let mut catalog = sample_finding(&key, "front", None, Some("activated"), vec![]);
        catalog.ability_id = "ability:catalog:front:ab3".into();
        catalog.event = "activate".into();
        catalog.template_id = Some("activated-ability-catalog-v1".into());
        catalog.native_ops.push("attach_source".into());
        catalog.handler_ids.push("activation.catalog.pinned.v1".into());
        let mut printed = sample_finding(&format!("{id}:static:front:n3"), "front", Some(3), None, vec![]);
        printed.ability_id = "static:front:n3".into();
        printed.event = "continuous".into();
        printed.template_id = Some("printed-keyword-list-v1".into());
        printed.capabilities.push("attachment.equip.fixed_mana".into());
        let check = |rows: &[AbilityFinding]| build_card_slots_for_projection(
            &card, rows, &sample_metadata(), 6,
        );
        assert!(check(&[catalog.clone(), printed.clone()]).is_ok());
        assert!(check(&[printed.clone(), catalog.clone()]).is_ok());
        assert!(check(std::slice::from_ref(&catalog)).is_err());
        assert!(check(std::slice::from_ref(&printed)).is_err());
        assert!(check(&[catalog.clone(), printed.clone(), printed.clone()]).is_err());
        for change in 0..7 {
            let mut rows = [catalog.clone(), printed.clone()];
            match change {
                0 => rows[1].line = Some(2),
                1 => rows[1].face_id = Some("back".into()),
                2 => rows[0].native_ops.clear(),
                3 => rows[1].capabilities.clear(),
                4 => rows[0].ability_id = "ability:catalog:front:ab2".into(),
                5 => rows[1].key = "another:static:front:n3".into(),
                _ => rows[1].native_kind = Some("activated".into()),
            }
            assert!(check(&rows).is_err());
        }
    }

    fn sample_token(parent_card: &str, parent_ability: &str) -> TokenDefinition {
        TokenDefinition {
            id: format!("token:{parent_ability}:0"),
            parent_card: parent_card.to_owned(),
            parent_ability: parent_ability.to_owned(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Soldier".to_owned(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["Soldier".to_owned()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        }
    }

    #[test]
    fn normalize_corpus_program_abilities_forwards_top_level_source_span() {
        let mut program = json!({
            "abilities": [
                {
                    "semantic_key": "card:a1",
                    "source_span": { "line": 3, "start": 10, "end": 20 },
                    "runtime": {
                        "provenance": { "face_id": "front" }
                    }
                },
                {
                    "semantic_key": "card:a2",
                    "source_span": { "line": 9, "start": 30, "end": 40 },
                    "runtime": {
                        "provenance": {
                            "face_id": "front",
                            "source_span": { "line": 2, "start": 0, "end": 5 }
                        }
                    }
                }
            ]
        });

        normalize_corpus_program_abilities(&mut program);

        assert_eq!(
            program["abilities"][0]["provenance"]["source_span"]["line"],
            json!(3)
        );
        assert_eq!(
            program["abilities"][1]["provenance"]["source_span"]["line"],
            json!(2)
        );
    }

    #[test]
    fn decode_capture_value_with_metadata_extracts_compiler_and_registry_pins() {
        let raw = json!({
            "record": {
                "oracle_id": "00000000-0000-0000-0000-000000000001",
                "name": "Test Card",
                "commander_legal": true,
                "layout": "normal",
                "type_line": "Creature — Soldier",
                "mana_cost": "{1}{W}",
                "colors": ["W"],
                "color_identity": ["W"],
                "power": "2",
                "toughness": "2",
                "keywords": [],
                "oracle_text": ""
            },
            "program": {
                "schema_version": 2,
                "compiler_version": "oracle-ir-v1301",
                "oracle_source_hash": HEX64_B,
                "rulings_source_hash": HEX64_C,
                "fingerprint": HEX64_A,
                "trust_level": "trusted",
                "requires_arbiter": false,
                "provenance": {
                    "capability_profile": "commander_review",
                    "capability_registry_fingerprint": HEX64_D,
                    "stock_preflight_program_fingerprint": HEX64_E
                },
                "faces": [],
                "abilities": [],
                "residuals": []
            }
        });

        let (_input, meta) = decode_capture_value_with_metadata(raw, Path::new("test.jsonl"), 1)
            .expect("decode should succeed");
        assert_eq!(meta.compiler_version.as_deref(), Some("oracle-ir-v1301"));
        assert_eq!(meta.schema_version, Some(2));
        assert_eq!(meta.capability_profile.as_deref(), Some("commander_review"));
        assert_eq!(
            meta.capability_registry_fingerprint.as_deref(),
            Some(HEX64_D)
        );
        assert_eq!(
            meta.stock_preflight_program_fingerprint.as_deref(),
            Some(HEX64_E)
        );
    }

    #[test]
    fn projection_named_transform_preserves_both_faces_and_rejects_reassignment() {
        use _np_rules_native::game::artifacts::{CardFaceDefinition, CardLayout, TriggerEvent};
        let id = "30000000-0000-0000-0000-000000000051";
        let mut card = sample_card(id, "Chronicle // Witness", vec![CardType::Enchantment],
            false, false, vec![sample_implicit_spell(id, "Chronicle")], vec![]);
        card.layout = CardLayout::Transform;
        let mut trigger = sample_implicit_spell(id, "Witness");
        trigger.id = format!("{id}:trigger:Witness:n2");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.instructions = vec![Operation::GainLife { amount: 1 }];
        let key = trigger.id.clone();
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Witness".into(), name: "Witness".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None,
            keywords: vec![Keyword::Flying], colors: vec![ManaColor::White],
            mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![trigger],
        });
        let mut findings = vec![
            sample_finding(&format!("{id}:static:Witness:n1"), "Witness", Some(1),
                Some("printed_keywords"), vec!["flying"]),
            sample_finding(&key, "Witness", Some(2), Some("triggered"), vec![]),
        ];
        let build = |rows: &[AbilityFinding]| build_card_slots_for_projection(&card, rows, &sample_metadata(), 6);
        assert!(build(&findings).is_ok());
        assert!(build(&findings[..1]).is_err());
        findings[1].native_kind = Some("activated".into());
        assert!(build(&findings).is_err());
        findings[1].native_kind = Some("triggered".into());
        findings[1].face_id = Some("Chronicle".into());
        assert!(build(&findings).is_err());
        findings[1].face_id = Some("Witness".into());
        findings[0].face_id = Some("Chronicle".into());
        assert!(build(&findings).is_err());
    }

    #[test]
    fn emit_verified_pack_round_trips_real_creature_land_and_token_card() {
        let creature_id = "00000000-0000-0000-0000-000000000001";
        let land_id = "00000000-0000-0000-0000-000000000002";
        let sorcery_id = "00000000-0000-0000-0000-000000000003";
        let land_mana_id = format!("{land_id}:mana:front");
        let sorcery_spell_id = format!("{sorcery_id}:spell:front");
        let token = sample_token(sorcery_id, &sorcery_spell_id);

        let creature = sample_card(
            creature_id,
            "Sample Soldier",
            vec![CardType::Creature],
            true,
            false,
            vec![sample_implicit_spell(creature_id, "front")],
            vec![Keyword::Flying],
        );
        let land = sample_card(
            land_id,
            "Plains",
            vec![CardType::Land],
            false,
            true,
            vec![sample_tap_mana_ability(&land_mana_id)],
            Vec::new(),
        );
        let sorcery = sample_card(
            sorcery_id,
            "Call Soldier",
            vec![CardType::Sorcery],
            false,
            false,
            vec![sample_token_spell(sorcery_id, &token.id)],
            Vec::new(),
        );

        let entries = vec![
            make_entry(
                land,
                vec![sample_finding(
                    &land_mana_id,
                    "front",
                    Some(1),
                    Some("activated"),
                    vec![],
                )],
                Vec::new(),
            ),
            make_entry(
                creature,
                vec![sample_finding(
                    &format!("{creature_id}:kw:flying"),
                    "front",
                    Some(1),
                    Some("printed_keywords"),
                    vec!["flying"],
                )],
                Vec::new(),
            ),
            make_entry(
                sorcery,
                vec![sample_finding(
                    &sorcery_spell_id,
                    "front",
                    Some(1),
                    Some("spell"),
                    vec![],
                )],
                vec![token],
            ),
        ];

        let (bytes, receipt) =
            emit_verified_pack(entries, &sample_config()).expect("pack emission should succeed");
        assert_eq!(receipt.cards_included, 3);
        assert_eq!(receipt.tokens_included, 1);
        assert_eq!(receipt.fingerprint.len(), 64);

        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
            .expect("emitted pack must pass Catalog::from_json_for");
        assert_eq!(catalog.fingerprint(), receipt.fingerprint);
    }

    #[test]
    fn emit_verified_pack_deduplicates_identical_tokens_and_rejects_conflicting_tokens() {
        let id = "00000000-0000-0000-0000-000000000010";
        let spell_id = format!("{id}:spell:front");
        let tok_a = sample_token(id, &spell_id);
        let mut tok_conflict = tok_a.clone();
        tok_conflict.power = Some(3);
        let card = sample_card(
            id,
            "Token Maker",
            vec![CardType::Sorcery],
            false,
            false,
            vec![sample_token_spell(id, &tok_a.id)],
            Vec::new(),
        );
        let findings = vec![sample_finding(
            &spell_id,
            "front",
            Some(1),
            Some("spell"),
            vec![],
        )];

        let (_, receipt) = emit_verified_pack(
            vec![make_entry(
                card.clone(),
                findings.clone(),
                vec![tok_a.clone(), tok_a.clone()],
            )],
            &sample_config(),
        )
        .expect("identical tokens should deduplicate");
        assert_eq!(receipt.tokens_included, 1);

        let err = emit_verified_pack(
            vec![make_entry(card, findings, vec![tok_a, tok_conflict])],
            &sample_config(),
        )
        .expect_err("conflicting duplicate tokens must fail closed");
        assert!(err.contains("conflicting duplicate token"));
    }

    #[test]
    fn emit_verified_pack_rejects_missing_provenance_without_zero_stubs() {
        let id = "00000000-0000-0000-0000-000000000011";
        let card = sample_card(
            id,
            "Vanilla Bear",
            vec![CardType::Creature],
            false,
            false,
            vec![sample_implicit_spell(id, "front")],
            Vec::new(),
        );
        let mut config = sample_config();
        config.provenance.capability_evidence_fingerprint = None;
        let err = emit_verified_pack(vec![make_entry(card, Vec::new(), Vec::new())], &config)
            .expect_err("missing provenance field must fail closed");
        assert!(err.contains("capability_evidence_fingerprint"));
    }

    #[test]
    fn emit_verified_pack_resolves_deck_by_name_and_oracle_id_and_rejects_off_size() {
        let cmd_id = "00000000-0000-0000-0000-000000000020";
        let land_id = "00000000-0000-0000-0000-000000000021";
        let land_mana_id = format!("{land_id}:mana:front");
        let cmd = sample_card(
            cmd_id,
            "Test Commander",
            vec![CardType::Creature],
            true,
            false,
            vec![sample_implicit_spell(cmd_id, "front")],
            Vec::new(),
        );
        let land = sample_card(
            land_id,
            "Plains",
            vec![CardType::Land],
            false,
            true,
            vec![sample_tap_mana_ability(&land_mana_id)],
            Vec::new(),
        );

        let entries = vec![
            make_entry(cmd, Vec::new(), Vec::new()),
            make_entry(
                land,
                vec![sample_finding(
                    &land_mana_id,
                    "front",
                    Some(1),
                    Some("activated"),
                    vec![],
                )],
                Vec::new(),
            ),
        ];

        let mut config = sample_config();
        config.decks = vec![DeckConfigInput {
            name: "Valid Mono W".to_owned(),
            commander: "test commander".to_owned(),
            main: vec![DeckEntryInput {
                card: land_id.to_owned(),
                quantity: 99,
            }],
        }];
        let (_, receipt) =
            emit_verified_pack(entries.clone(), &config).expect("valid 100-card deck should emit");
        assert_eq!(receipt.decks_included, 1);

        config.decks[0].main[0].quantity = 98;
        let err = emit_verified_pack(entries, &config).expect_err("off-size deck must fail closed");
        assert!(err.contains("99"));
    }

    #[test]
    fn emit_verified_pack_decks_only_scope_excludes_unrelated_lowered_cards() {
        let cmd_id = "00000000-0000-0000-0000-000000000030";
        let land_id = "00000000-0000-0000-0000-000000000031";
        let extra_id = "00000000-0000-0000-0000-000000000032";
        let land_mana_id = format!("{land_id}:mana:front");

        let entries = vec![
            make_entry(
                sample_card(
                    cmd_id,
                    "Deck Commander",
                    vec![CardType::Creature],
                    true,
                    false,
                    vec![sample_implicit_spell(cmd_id, "front")],
                    Vec::new(),
                ),
                Vec::new(),
                Vec::new(),
            ),
            make_entry(
                sample_card(
                    land_id,
                    "Plains",
                    vec![CardType::Land],
                    false,
                    true,
                    vec![sample_tap_mana_ability(&land_mana_id)],
                    Vec::new(),
                ),
                vec![sample_finding(
                    &land_mana_id,
                    "front",
                    Some(1),
                    Some("activated"),
                    vec![],
                )],
                Vec::new(),
            ),
            make_entry(
                sample_card(
                    extra_id,
                    "Unrelated Extra",
                    vec![CardType::Creature],
                    false,
                    false,
                    vec![sample_implicit_spell(extra_id, "front")],
                    Vec::new(),
                ),
                Vec::new(),
                Vec::new(),
            ),
        ];

        let mut config = sample_config();
        config.scope = PackScope::DecksOnly;
        config.decks = vec![DeckConfigInput {
            name: "Scoped Deck".to_owned(),
            commander: cmd_id.to_owned(),
            main: vec![DeckEntryInput {
                card: "Plains".to_owned(),
                quantity: 99,
            }],
        }];

        let (_, receipt) =
            emit_verified_pack(entries, &config).expect("decks-only scope should emit");
        assert_eq!(receipt.cards_included, 2);
        assert_eq!(receipt.cards_skipped, 1);
        assert!(!receipt.included_oracle_ids.iter().any(|id| id == extra_id));
    }

    #[test]
    fn emit_verified_pack_rejects_blocked_cards_unless_allow_partial() {
        let id = "00000000-0000-0000-0000-000000000040";
        let blocked_id = "00000000-0000-0000-0000-000000000041";
        let card = sample_card(
            id,
            "Allowed Bear",
            vec![CardType::Creature],
            false,
            false,
            vec![sample_implicit_spell(id, "front")],
            Vec::new(),
        );
        let entries = vec![
            make_entry(card, Vec::new(), Vec::new()),
            make_blocked_entry(blocked_id, "Blocked Card", "unsupported mechanic"),
        ];

        let err = emit_verified_pack(entries.clone(), &sample_config())
            .expect_err("blocked card must fail closed without allow_partial");
        assert!(err.contains(blocked_id));

        let mut config = sample_config();
        config.allow_partial = true;
        let (_, receipt) =
            emit_verified_pack(entries, &config).expect("allow_partial should skip blocked card");
        assert_eq!(receipt.cards_included, 1);
        assert_eq!(receipt.cards_skipped, 1);
    }

    #[test]
    fn emit_verified_pack_rejects_decks_on_non_commander_review_profile() {
        let cmd_id = "00000000-0000-0000-0000-000000000050";
        let card = sample_card(
            cmd_id,
            "Duel Commander",
            vec![CardType::Creature],
            true,
            false,
            vec![sample_implicit_spell(cmd_id, "front")],
            Vec::new(),
        );
        let mut config = sample_config();
        config.profile = CapabilityProfile::CommanderDuel;
        config.provenance.profile = Some("commander_duel".to_owned());
        config.decks = vec![DeckConfigInput {
            name: "Invalid Duel Deck".to_owned(),
            commander: cmd_id.to_owned(),
            main: vec![DeckEntryInput {
                card: cmd_id.to_owned(),
                quantity: 99,
            }],
        }];
        let mut entry = make_entry(card, Vec::new(), Vec::new());
        entry.metadata.capability_profile = Some("commander_duel".to_owned());

        let err = emit_verified_pack(vec![entry], &config)
            .expect_err("decks on commander_duel must fail closed");
        assert!(err.contains("commander_review"));
    }

    #[test]
    fn named_adventure_and_split_slots_roundtrip_and_reject_cross_face_claims() {
        use _np_rules_native::game::artifacts::{CardFaceDefinition, CardLayout};
        let id = "00000000-0000-0000-0000-000000000060";
        let front = "Copper Scout";
        let back = "Trace a Path";
        let spell_finding = |face: &str| {
            let mut finding = sample_finding(
                &format!("{id}:spell:{face}"), face, Some(1), Some("spell"), vec![],
            );
            finding.ability_id = format!("spell:{face}");
            finding.event = "resolve".into();
            finding.active_zone = "stack".into();
            finding
        };
        let mut spell = sample_implicit_spell(id, back);
        spell.instructions.push(Operation::Draw { amount: 1 });
        let mut card = sample_card(
            id, &format!("{front} // {back}"), vec![CardType::Creature], false, false,
            vec![sample_implicit_spell(id, front)], vec![],
        );
        card.layout = CardLayout::Adventure;
        card.secondary_face = Some(CardFaceDefinition {
            face_id: back.into(), name: back.into(), card_types: vec![CardType::Sorcery],
            legendary: false, basic: false, snow: false, world: false,
            subtypes: vec!["adventure".into()], power: None, toughness: None,
            loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::White],
            mana_cost: card.mana_cost, aura_enchant: None, saga_final_chapter: None,
            abilities: vec![spell],
        });
        let emit = |card: CardDefinition, findings| {
            emit_verified_pack(vec![make_entry(card, findings, vec![])], &sample_config())
        };
        assert_eq!(projection::primary_slot_face(&card, 6).unwrap(), front);
        assert!(projection::primary_slot_face(&card, 5).is_err());
        assert_eq!(projection::implicit_spell_id(&card, 6).unwrap(), card.abilities[0].id);
        let (bytes, _) = emit(card.clone(), vec![spell_finding(back)]).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        let slots = &raw["source_slots"]["cards"][0];
        assert_eq!(slots["implicit_permanent_spell"], true);
        assert_eq!(slots["slots"][0]["face_id"], back);
        let ability_wire = &raw["cards"][0]["secondary_face"]["abilities"][0];
        assert_eq!(slots["slots"][0]["representation"]["wire_sha256"],
            projection::canonical_json_sha256(ability_wire, "").unwrap());

        let mut wrong = spell_finding(back);
        wrong.face_id = Some(front.into());
        assert!(emit(card.clone(), vec![wrong]).is_err());
        let mut forged = card.clone();
        forged.abilities[0].id = format!("{id}:spell:front");
        assert!(emit(forged, vec![spell_finding(back)]).is_err());
        let mut alias = card.clone();
        alias.secondary_face.as_mut().unwrap().face_id = "foreign".into();
        assert!(projection::primary_slot_face(&alias, 6).is_err());
        alias.secondary_face.as_mut().unwrap().face_id = "back".into();
        assert_eq!(projection::primary_slot_face(&alias, 6).unwrap(), "front");
        assert!(emit(alias, vec![spell_finding(back)]).is_err());
        let mut empty = card.clone();
        empty.secondary_face.as_mut().unwrap().abilities[0].instructions.clear();
        assert!(emit(empty, vec![spell_finding(back)]).is_err());
        let mut orphan = card.clone();
        orphan.secondary_face.as_mut().unwrap().abilities[0].id = format!("{id}:spell:other");
        assert!(emit(orphan, vec![spell_finding(back)]).is_err());

        card.layout = CardLayout::Split;
        card.card_types = vec![CardType::Instant];
        card.subtypes.clear();
        card.power = None;
        card.toughness = None;
        card.abilities[0].instructions.push(Operation::GainLife { amount: 2 });
        card.secondary_face.as_mut().unwrap().subtypes.clear();
        let mut swapped = card.clone();
        std::mem::swap(
            &mut swapped.abilities[0].id,
            &mut swapped.secondary_face.as_mut().unwrap().abilities[0].id,
        );
        assert!(projection::primary_slot_face(&swapped, 6).is_err());
        // Captures need not put the left spell first.
        let (bytes, _) = emit(card.clone(), vec![spell_finding(back), spell_finding(front)]).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(raw["source_slots"]["cards"][0]["implicit_permanent_spell"], false);
        assert!(emit(card.clone(), vec![spell_finding(front)]).is_err());
        assert!(emit(card.clone(), vec![spell_finding(back)]).is_err());
        assert!(emit(card, vec![spell_finding(front), spell_finding(front)]).is_err());
    }

    #[test]
    fn delayed_spell_receipts_require_the_schedule_and_exact_child() {
        use artifacts::instruction::{
            CastPermissionGrant, DelayedScheduleTiming, NextCastSpellScope,
            StackCopySource, StackCopyTargetMode, TemporaryCastTimingScope,
        };
        use artifacts::quantity::AmountExpr;
        let id = "40000000-0000-0000-0000-000000000001";
        let parent = sample_implicit_spell(id, "front");
        let mut finding = sample_finding(&parent.id, "front", Some(2), Some("spell"), vec![]);
        finding.ability_id = "spell:front".into();
        finding.event = "resolve".into();
        finding.active_zone = "stack".into();
        let copy = Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource,
            target_mode: StackCopyTargetMode::Retarget,
        };
        for (effect, prelude, timing, body) in [
            ("modify_stats_until_end_of_turn", Operation::ModifyTargetDynamic {
                target: 0, power: AmountExpr::Fixed(2), toughness: AmountExpr::Fixed(0),
                keywords: vec![], up_to: None, condition: None,
            }, DelayedScheduleTiming::NextAnyUpkeep, vec![Operation::Draw { amount: 1 }]),
            ("resolve_fixed_object_action", Operation::BecomeBlocked { target: 0 },
                DelayedScheduleTiming::NextAnyUpkeep, vec![Operation::Draw { amount: 1 }]),
            ("counter_stack_target", Operation::CounterStackTarget {
                target: 0, destination: artifacts::instruction::CounterTargetDestination::Graveyard,
            }, DelayedScheduleTiming::NextOwnUpkeep, vec![Operation::OfferOptionalManaPayment {
                payer: artifacts::RecipientRef::Controller,
                price: artifacts::ManaCost { generic: 3, colored: [0, 2, 0, 0, 0, 0] },
                then_body: vec![], else_body: vec![Operation::LoseOnUnpaidUpkeep],
            }]),
            ("grant_cast_permission", Operation::GrantCastPermission {
                grant: CastPermissionGrant::TemporaryTiming {
                    scope: TemporaryCastTimingScope::SorcerySpells, until_controller_next_turn: false,
                },
            }, DelayedScheduleTiming::SameTurnNextSpellCast {
                scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
            }, vec![copy.clone(), copy.clone()]),
        ] {
            let mut spell = parent.clone();
            if matches!(timing, DelayedScheduleTiming::NextAnyUpkeep) {
                spell.targets.push(artifacts::TargetRequirement::Creature);
            } else if matches!(timing, DelayedScheduleTiming::NextOwnUpkeep) {
                spell.targets.push(artifacts::TargetRequirement::StackSpell {
                    exclude_self: true, predicate: None,
                });
            }
            let child = AbilityDefinition {
                id: format!("{}:delayed:1", parent.id),
                kind: AbilityKind::Triggered { event: artifacts::TriggerEvent::DelayedBoundary },
                instructions: body,
                ..parent.clone()
            };
            spell.instructions = vec![prelude, Operation::ScheduleDelayedTrigger {
                timing, ability_id: child.id.clone(), bind_source: false, object_binding: None,
            }];
            finding.effect_ops = vec![effect.into(), "delayed_trigger".into()];
            let card = sample_card(id, "Delayed spell", vec![CardType::Instant],
                false, false, vec![spell, child.clone()], vec![]);
            let verify = |card, finding, version| build_card_slots_for_projection(
                card, std::slice::from_ref(finding), &sample_metadata(), version,
            );
            assert!(verify(&card, &finding, 6).is_ok());
            assert!(verify(&card, &finding, 5).is_err());
            let mut wrong = finding.clone();
            wrong.face_id = Some("back".into());
            assert!(verify(&card, &wrong, 6).is_err());
            let mut altered = card.clone();
            altered.abilities[1].instructions.push(Operation::Draw { amount: 1 });
            assert!(verify(&altered, &finding, 6).is_err());
            let mut missing_schedule = card.clone();
            missing_schedule.abilities[0].instructions.pop();
            assert!(verify(&missing_schedule, &finding, 6).is_err());
            let mut missing = card.clone();
            missing.abilities.pop();
            assert!(verify(&missing, &finding, 6).is_err());
        }
    }

    #[test]
    fn source_bound_graveyard_delay_requires_exact_trigger_and_optional_return() {
        use artifacts::instruction::{DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming};
        use artifacts::object_predicate::{PowerBound, SeatRelation};
        use artifacts::recipient::OptionalControlled;
        use artifacts::{ObjectPredicate, RecipientRef, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use _np_rules_native::game::state::Zone;

        let id = "40000000-0000-0000-0000-000000000015";
        let spell = sample_implicit_spell(id, "front");
        let parent_key = format!("{id}:trigger:front:n1");
        let child_key = format!("{parent_key}:delayed:0");
        let make_card = |power, actor, bind_source, use_union| {
            let creature_type = vec![CardType::Creature];
            let (types_all, types_any) = if use_union { (vec![], creature_type) } else { (creature_type, vec![]) };
            let parent = AbilityDefinition {
                id: parent_key.clone(),
                kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all, types_any,
                            owner: Some(SeatRelation::ContextController), power: Some(PowerBound::AtMost(power)),
                            ..Default::default()
                        },
                        token: None, mana_value_at_most: None, equipped: None,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }) },
                instructions: vec![Operation::ScheduleDelayedTrigger {
                    timing: DelayedScheduleTiming::NextEndStep, ability_id: child_key.clone(), bind_source,
                    object_binding: Some(DelayedObjectBinding::SmallOwnedDeathArrival),
                }],
                ..spell.clone()
            };
            let child = AbilityDefinition {
                id: child_key.clone(),
                kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                instructions: vec![Operation::OptionalControlled { optional: OptionalControlled {
                    actor, body: vec![Operation::ApplyDelayedReferredObject {
                        action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                    }],
                } }],
                ..spell.clone()
            };
            sample_card(id, "Delayed return", vec![CardType::Creature], false, false,
                vec![spell.clone(), parent, child], vec![])
        };
        let mut finding = sample_finding(&parent_key, "front", Some(1), Some("triggered"), vec![]);
        finding.ability_id = "trigger:front:n1".into();
        finding.event = "permanent.graveyard".into();
        finding.active_zone = "battlefield".into();
        finding.effect_ops = vec!["schedule_fixed_object_action".into()];
        finding.native_ops = vec!["schedule_delayed_trigger".into(), "optional_controlled".into()];
        finding.capabilities = ["effect.choice.optional_fixed", "trigger.delayed.fixed_object_action",
            "trigger.delayed.source_bound_graveyard_return"].into_iter().map(str::to_owned).collect();
        let verify = |card: &CardDefinition, finding: &AbilityFinding| build_card_slots_for_projection(
            card, std::slice::from_ref(finding), &sample_metadata(), 6,
        );
        for use_union in [false, true] {
            assert!(verify(&make_card(1, RecipientRef::Controller, true, use_union), &finding).is_ok());
        }
        for card in [make_card(2, RecipientRef::Controller, true, false),
            make_card(1, RecipientRef::ContextPlayer, true, false),
            make_card(1, RecipientRef::Controller, false, false)] {
            assert!(verify(&card, &finding).is_err());
        }
        let good = make_card(1, RecipientRef::Controller, true, false);
        let mut wrong_line = finding.clone();
        wrong_line.line = Some(2);
        assert!(verify(&good, &wrong_line).is_err());
        let mut wrong_event = finding.clone();
        wrong_event.event = "permanent.graveyard.self".into();
        assert!(verify(&good, &wrong_event).is_err());
        finding.capabilities.pop();
        assert!(verify(&good, &finding).is_err());
    }

    #[test]
    fn spell_granted_trigger_receipt_binds_exact_source_face_event_and_body() {
        use artifacts::{GrantedAbility, LibraryInstruction, ObjectPredicate, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use _np_rules_native::game::layers::Modifier;
        use _np_rules_native::game::state::Zone;
        let id = "40000000-0000-0000-0000-000000000002";
        let mut parent = sample_implicit_spell(id, "front");
        let local = "trigger:front:n1:granted";
        let body = AbilityDefinition {
            id: local.into(),
            kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) },
            instructions: vec![Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    predicate_groups: vec![vec![ObjectPredicate {
                        zones: vec![Zone::Library], types_any: vec![CardType::Creature],
                        ..Default::default()
                    }]],
                    selection: artifacts::RevealUntilSelection::Matching, stop_count: 1,
                    stop_count_expr: None, selected_destination: artifacts::RevealUntilSelectedDestination::Battlefield,
                    entry_tapped: false, remainder_destination: artifacts::LibraryRestDestination::Bottom,
                    remainder_order: artifacts::RemainderOrder::Random,
                },
            }],
            ..parent.clone()
        };
        parent.targets.push(artifacts::TargetRequirement::Creature);
        parent.instructions.push(Operation::ModifyTarget {
            target: 0, condition: None,
            modifier: Modifier {
                power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![], protection: vec![],
                granted_abilities: vec![GrantedAbility::Triggered {
                    ability_id: local.into(), event: "creature.dies.self".into(),
                    label: "When this creature dies".into(), body: Some(Box::new(body)),
                }],
            },
        });
        let mut base = sample_finding(&parent.id, "front", Some(1), Some("spell"), vec![]);
        base.event = "resolve".into();
        base.active_zone = "stack".into();
        base.ability_id = "spell:front".into();
        let mut child = sample_finding(&format!("{id}:{local}"), "front", Some(1),
            Some("spell_granted_triggered"), vec![]);
        child.event = "creature.dies.self".into();
        child.ability_id = local.into();
        let card = sample_card(id, "Granted trigger", vec![CardType::Instant],
            false, false, vec![parent], vec![]);
        let verify = |card: &CardDefinition, findings: &[AbilityFinding]| {
            build_card_slots_for_projection(card, findings, &sample_metadata(), 6)
        };
        assert!(verify(&card, &[base.clone(), child.clone()]).is_ok());
        assert!(verify(&card, std::slice::from_ref(&base)).is_err());
        let mut bad = child.clone();
        bad.event = "permanent.leave.self".into();
        assert!(verify(&card, &[base.clone(), bad]).is_err());
        let mut bad = child.clone();
        bad.line = Some(2);
        assert!(verify(&card, &[base.clone(), bad]).is_err());
        let mut bad = child.clone();
        bad.key = format!("foreign:{local}");
        assert!(verify(&card, &[base.clone(), bad]).is_err());
        let mut absent = card.clone();
        let Operation::ModifyTarget { modifier, .. } = &mut absent.abilities[0].instructions[0]
            else { unreachable!() };
        let GrantedAbility::Triggered { body, .. } = &mut modifier.granted_abilities[0]
            else { unreachable!() };
        *body = None;
        assert!(verify(&absent, &[base, child]).is_err());
    }

    #[test]
    fn attached_goad_projection_binds_both_wires_to_one_checked_line() {
        use _np_rules_native::game::{artifacts::{AttachedGoadSubtype, ContinuousModifier, ObjectPredicate, RecipientBinding}, layers::Modifier, state::Zone};
        let id = "00000000-0000-0000-0000-000000000043";
        let mut primary = sample_implicit_spell(id, "front");
        primary.id = format!("{id}:static:front:n1");
        primary.kind = AbilityKind::Continuous {
            modifier: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                } },
                modifier: Modifier { power: 2, ..Default::default() },
            },
        };
        let mut sibling = primary.clone();
        sibling.id = format!("{}:attached-goad", primary.id);
        sibling.kind = AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment };
        let mut finding = sample_finding(&primary.id, "front", Some(1), Some("continuous"), vec![]);
        finding.ability_id = "static:front:n1".into();
        finding.event = "characteristics.evaluate".into();
        finding.template_id = Some("static-attached-goad-composition-v1".into());
        finding.capabilities = vec!["combat.goad.attached_creature".into(), "continuous.attached.fixed_characteristics".into()];
        finding.handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into(), "ability.static.attached-goad.v1".into()];
        let mut card = sample_card(id, "Test equipment", vec![CardType::Artifact], false, false,
            vec![sample_implicit_spell(id, "front"), primary, sibling], vec![]);
        card.subtypes.push("equipment".into());
        let check = |c: &CardDefinition, f: &AbilityFinding| {
            build_card_slots_for_projection(c, std::slice::from_ref(f), &sample_metadata(), 6)
        };
        check(&card, &finding).unwrap();
        let mut altered = finding.clone();
        altered.handler_ids.reverse();
        assert!(check(&card, &altered).is_err());
        altered = finding.clone();
        altered.line = Some(2);
        assert!(check(&card, &altered).is_err());
        altered = finding.clone();
        altered.face_id = Some("back".into());
        assert!(check(&card, &altered).is_err());
        let mut wrong = card.clone();
        wrong.abilities[2].kind = AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura };
        assert!(check(&wrong, &finding).is_err());
        let mut wrong = card.clone();
        wrong.abilities[2].id.push_str(":other");
        assert!(check(&wrong, &finding).is_err());
        let mut extra = card.abilities[2].clone();
        extra.id.push_str(":other");
        card.abilities.push(extra);
        assert!(check(&card, &finding).is_err());
        card.abilities.truncate(2);
        assert!(check(&card, &finding).is_err());
    }

    #[test]
    fn paired_source_slots_reject_foreign_partner_and_unpaid_squad() {
        use artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
        use artifacts::instruction::CopySpecOrigin;
        use artifacts::quantity::{AmountExpr, BoundAmountRef};
        use artifacts::{AbilityKind, CostSpec, ManaCost, Operation, TargetRequirement, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};

        let id = "00000000-0000-0000-0000-000000000095";
        let static_key = format!("{id}:static:front:n1");
        let trigger_key = format!("{id}:trigger:front:n1");
        let mut trigger = sample_implicit_spell(id, "front");
        trigger.id = trigger_key.clone();
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.targets = vec![TargetRequirement::Player];
        trigger.instructions = vec![Operation::SearchTargetNamedLibrary {
            slot: 0, name: "Companion Creature".into(), optional: true,
        }];
        let mut row = sample_finding(&trigger_key, "front", Some(1), Some("triggered"), vec![]);
        row.ability_id = "trigger:front:n1".into();
        row.event = "permanent.enter.self".into();
        let mut companion_row = sample_finding(&static_key, "front", Some(1), None, vec![]);
        companion_row.ability_id = "static:front:n1".into();
        companion_row.event = "game.setup".into();
        companion_row.active_zone = "all".into();
        companion_row.handler_ids = vec!["ability.static.partner-with.v1".into()];
        let mut metadata = sample_metadata();
        metadata.nonlegendary_partner = Some((static_key, 1, "Companion Creature".into()));
        let spell = sample_implicit_spell(id, "front");
        let mut card = sample_card(id, "Paired Creature", vec![CardType::Creature], false, false,
            vec![spell, trigger], vec![]);
        let rows = vec![companion_row, row.clone()];
        assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
        let mut wrong_partner = metadata.clone();
        wrong_partner.nonlegendary_partner.as_mut().unwrap().2 = "Another Creature".into();
        assert!(build_card_slots_for_projection(&card, &rows, &wrong_partner, 6).is_err());
        let mut wrong_line = rows;
        wrong_line[1].line = Some(2);
        assert!(build_card_slots_for_projection(&card, &wrong_line, &metadata, 6).is_err());

        let slot = CostSlotId(0);
        card.abilities[0].costs = Some(CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost { generic: 1, colored: [0; 6] } }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: trigger_key.clone(), keyword: PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..CostSpec::default()
        });
        let trigger = &mut card.abilities[1];
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
            intervening: None, timing: Timing::PaidEntryCopyEntry { instance_id: trigger_key },
        }) };
        trigger.targets.clear();
        trigger.instructions = vec![Operation::CreateTokenCopy {
            target: 0, amount: AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
            recipient: None, tapped: false, attacking: false, cleanup: None, origin: CopySpecOrigin::Source,
            copy_exception: None, temporary_keywords: vec![], keyword_duration: None,
        }];
        row.capabilities = vec!["keyword.squad.fixed_mana_and_discard".into()];
        row.native_ops = vec!["create_token_copy".into()];
        let rows = [row];
        assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
        card.abilities[0].costs.as_mut().unwrap().paid_entry_copy.as_mut().unwrap().keyword = PaidEntryCopyKeyword::Squad;
        assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_err());
    }

    #[test]
    fn printed_x_entry_receipt_binds_printed_units_and_reopens_the_pack() {
        use artifacts::quantity::{AmountExpr, BoundAmountRef};
        use artifacts::{CostSpec, CounterKind, EntryRule};
        let id = "00000000-0000-0000-0000-000000000094";
        for (printed, units, kind, counter) in [
            ("{X}{X}", 2, CardType::Creature, CounterKind::PlusOnePlusOne),
            ("{X}{G}", 1, CardType::Enchantment, CounterKind::Charge),
            ("{X}{U}{U}", 1, CardType::Enchantment, CounterKind::Ice),
        ] {
            let input = ProjectionInput {
                record: CardRecord {
                    oracle_id: id.into(),
                    layout: "normal".into(),
                    mana_cost: Some(printed.into()),
                    ..CardRecord::default()
                },
                program: CardProgram {
                    oracle_id: id.into(),
                    faces: vec![super::super::input::FaceIR {
                        face_id: "front".into(), mana_cost: Some(printed.into()),
                        ..Default::default()
                    }],
                    ..CardProgram::default()
                },
            };
            let price = printed_front_x(&input, 6).unwrap();
            assert_eq!(price.2, units);
            assert!(printed_front_x(&input, 5).is_none());
            let mut bad_face = input.clone();
            bad_face.program.faces[0].mana_cost = Some("{R}".into());
            assert!(printed_front_x(&bad_face, 6).is_none());

            let mut spell = sample_implicit_spell(id, "front");
            spell.costs = Some(CostSpec { x_units: units, ..CostSpec::default() });
            let mut entry = sample_implicit_spell(id, "front");
            entry.id = format!("{id}:static:front:n1");
            entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
                counter, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                coefficient: 1, offset: 0,
            }};
            let mut finding = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
            finding.ability_id = "static:front:n1".into();
            finding.event = "zone.change".into();
            finding.active_zone = "all".into();
            finding.template_id = Some("dynamic-self-entry-counter-v1".into());
            finding.capabilities = vec!["counter.producer.dynamic_self_entry".into()];
            finding.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
            let mut card = sample_card(id, "Printed X", vec![kind], false, false, vec![spell, entry], vec![]);
            card.mana_cost = Some(price.1);
            card.colors = ManaColor::ALL[..5].iter().copied()
                .filter(|color| price.1.colored[color.index()] > 0).collect();
            card.color_identity = card.colors.clone();
            let mut projected = make_entry(card.clone(), vec![finding.clone()], vec![]);
            projected.metadata.printed_front_x = Some(price.clone());
            let (bytes, _) = emit_verified_pack(vec![projected.clone()], &sample_config()).unwrap();
            Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
            let verify = |candidate: &CardDefinition, row: &AbilityFinding, metadata: &ProgramMetadata| {
                build_card_slots_for_projection(candidate, std::slice::from_ref(row), metadata, 6)
            };
            let mut wrong = projected.metadata.clone();
            wrong.printed_front_x.as_mut().unwrap().2 += 1;
            assert!(verify(&card, &finding, &wrong).is_err());
            assert!(verify(&card, &finding, &sample_metadata()).is_err());
            let mut bad = finding.clone();
            bad.face_id = Some("back".into());
            assert!(verify(&card, &bad, &projected.metadata).is_err());
            let mut bad = finding.clone();
            bad.capabilities.clear();
            assert!(verify(&card, &bad, &projected.metadata).is_err());
            let mut altered = card.clone();
            altered.abilities[0].costs.as_mut().unwrap().objects.push(artifacts::cost::ObjectCost::Discard);
            assert!(verify(&altered, &finding, &projected.metadata).is_err());
            let mut altered = card.clone();
            altered.abilities[0].costs = None;
            assert!(verify(&altered, &finding, &projected.metadata).is_err());
            let mut altered = card.clone();
            altered.abilities[1].kind = AbilityKind::Entry { rule: EntryRule::Counters { counter, amount: 1 } };
            assert!(verify(&altered, &finding, &projected.metadata).is_err());
        }
    }

    #[test]
    fn printed_x_receipt_preserves_aura_cast_target_and_multiple_entry_consumers() {
        use artifacts::quantity::{AmountExpr, BoundAmountRef};
        use artifacts::{AuraEnchant, CostSpec, CounterKind, EntryRule, ManaCost, ObjectPredicate, Operation, TargetRequirement, TriggerEvent};
        use _np_rules_native::game::state::Zone;

        let id = "00000000-0000-0000-0000-000000000096";
        let mana = ManaCost { generic: 1, colored: [0; 6] };
        let mut metadata = sample_metadata();
        metadata.printed_front_x = Some((id.into(), mana, 1));
        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
        let mut trigger = sample_implicit_spell(id, "front");
        trigger.id = format!("{id}:trigger:front:n2");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.instructions = vec![Operation::CounterEnchantedPermanentByEntryX];
        let mut trigger_row = sample_finding(&trigger.id, "front", Some(2), Some("triggered"), vec![]);
        trigger_row.ability_id = "trigger:front:n2".into();
        trigger_row.event = "permanent.enter.self".into();
        trigger_row.capabilities = vec!["quantity_expression.source_entry_x".into()];
        trigger_row.effect_ops = vec!["place_counters".into()];
        trigger_row.native_ops = vec!["counter_enchanted_permanent_by_entry_x".into()];
        let aura = AuraEnchant {
            ability: format!("{id}:static:front:n1"), player: None,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact, CardType::Creature],
                ..ObjectPredicate::default()
            }),
        };
        spell.targets = vec![aura.target_requirement()];
        let mut aura_card = sample_card(id, "Printed X Aura", vec![CardType::Enchantment], false, false,
            vec![spell.clone(), trigger.clone()], vec![]);
        aura_card.subtypes = vec!["aura".into()];
        aura_card.mana_cost = Some(mana);
        let enchant_row = sample_finding(&aura.ability, "front", Some(1), None, vec![]);
        aura_card.aura_enchant = Some(aura);
        let rows = [enchant_row, trigger_row.clone()];
        let verify = |card: &CardDefinition, rows: &[AbilityFinding]| build_card_slots_for_projection(card, rows, &metadata, 6);
        assert!(verify(&aura_card, &rows).is_ok());
        let mut missing = aura_card.clone();
        missing.abilities[0].targets.clear();
        assert!(verify(&missing, &rows).is_err());
        aura_card.abilities[0].targets = vec![TargetRequirement::Creature];
        assert!(verify(&aura_card, &rows).is_err());

        spell.targets.clear();
        trigger.targets = vec![TargetRequirement::OpponentPlayer];
        trigger.instructions = vec![Operation::DamageAmount {
            amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX), target: 0,
        }];
        trigger_row.effect_ops = vec!["damage".into()];
        trigger_row.native_ops = vec!["damage_amount".into()];
        let mut entry = sample_implicit_spell(id, "front");
        entry.id = format!("{id}:static:front:n1");
        entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            coefficient: 1, offset: 0,
        } };
        let mut entry_row = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
        entry_row.ability_id = "static:front:n1".into();
        entry_row.event = "zone.change".into();
        entry_row.active_zone = "all".into();
        entry_row.template_id = Some("dynamic-self-entry-counter-v1".into());
        entry_row.capabilities = vec!["counter.producer.dynamic_self_entry".into()];
        entry_row.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
        let mut creature_card = sample_card(id, "Printed X Creature", vec![CardType::Creature], false, false,
            vec![spell, entry, trigger], vec![]);
        creature_card.mana_cost = Some(mana);
        assert!(verify(&creature_card, &[entry_row.clone(), trigger_row.clone()]).is_ok());
        let trigger_first = [trigger_row, entry_row];
        assert!(verify(&creature_card, &trigger_first).is_ok());
        creature_card.abilities[2].targets = vec![TargetRequirement::Player];
        assert!(verify(&creature_card, &trigger_first).is_err());
    }

    #[test]
    fn derivative_source_binds_flat_token_at_the_second_spell_instruction() {
        use super::super::input::{AbilityIR, FaceIR};
        use artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
        use artifacts::recipient::RegenerationPolicy;

        let id = "00000000-0000-0000-0000-000000000093";
        let parent_key = format!("{id}:spell:front");
        let child_id = "trigger:front:n1:granted:token:1";
        let child_key = format!("{id}:{child_id}");
        let parent = AbilityIR {
            ability_id: "spell:front".into(), key: parent_key.clone(), face_id: Some("front".into()),
            event: "resolve".into(), active_zone: "stack".into(),
            capability_dependencies: [
                "quantity_expression.declared_effect_amount",
                "token.creation.fixed_definition",
                "token.creation.typed_ability_definition",
            ].into_iter().map(str::to_owned).collect(),
            effects: vec![
                json!({"op":"destroy_targets","cards":"$targets","announced_target_count":true,
                    "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}}),
                json!({"op":"create_token","name":"Fixture Creature Token","controller":"$controller",
                    "quantity":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2},
                    "characteristics":{"type_line":"Token Creature \u{2014} Pest","colors":["G"],
                        "power":"1","toughness":"1","literal_token_name_version":1,
                        "ability_fragments":[{"kind":"granted_triggered","value":{
                            "ability_id":child_id,"semantic_key":child_key,"schema_version":1,
                            "event":"creature.dies.self","label":"When this token dies, you gain 1 life."
                        }}]}}),
            ],
            provenance: json!({"source_span":{"line":1,"start":0,"end":160}}),
            ..Default::default()
        };
        let child = AbilityIR {
            ability_id: child_id.into(), key: child_key.clone(), face_id: Some("front".into()),
            event: "creature.dies.self".into(), active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"life","delta":1,"player":"$controller"})],
            provenance: json!({"granted_only":true,"source_span":{"line":1,"start":0,"end":160}}),
            ..Default::default()
        };
        let input = ProjectionInput {
            record: CardRecord { oracle_id: id.into(), mana_cost: Some("{X}{X}{G}".into()), ..Default::default() },
            program: CardProgram { oracle_id: id.into(), abilities: vec![parent,child],
                faces: vec![FaceIR { face_id: "front".into(), type_line: "Sorcery".into(),
                    ..Default::default() }], ..Default::default() },
        };
        let parent = &input.program.abilities[0];
        let ctx = super::super::context::LoweringContext::new(&input.record, &input.program, 6)
            .for_ability(parent).unwrap().for_instruction(1);
        let mut tokens = Vec::new();
        let creation = super::super::instructions::lower_instruction_with_groups(
            &ctx, &parent.effects[1], &[], &[], &mut tokens,
        ).unwrap();
        let [token] = tokens.as_slice() else { panic!("expected one derivative") };
        assert_eq!(token.id, format!("token:{parent_key}:1"));
        assert!(token.instruction_path.is_none());
        assert!(matches!(&creation, Operation::CreateTokenAmount {
            amount: AmountExpr::Adjusted {
                expr, arithmetic: AmountArithmetic { multiplier: 2, .. },
            }, ..
        } if **expr == AmountExpr::Captured(BoundAmountRef::AnnouncedX)));
        let mut ability = sample_token_spell(id, &token.id);
        ability.instructions = vec![
            Operation::DestroyTargets { targets: vec![], regeneration: RegenerationPolicy::Allowed,
                announced_target_count: true },
            creation,
        ];
        ability.costs = Some(artifacts::CostSpec { x_units: 2, ..Default::default() });
        let card = sample_card(id, "Fixture", vec![CardType::Sorcery], false, false, vec![ability], vec![]);
        let mut projected = CardProjection {
            oracle_id: id.into(), name: "Fixture".into(), status: CardStatus::Lowered,
            card: Some(card.clone()), derivatives: tokens, findings: vec![], card_issue: None,
        };
        let proof = derivative_ability_sources(&input, &projected, 6);
        let [proof] = proof.as_slice() else { panic!("expected one exact child source") };
        assert_eq!(proof.key, child_key);
        assert_eq!(proof.parent, parent_key);
        assert_eq!(proof.line, 1);
        assert_eq!(proof.face, "front");
        assert_eq!(proof.wire_sha256,
            projection::canonical_json_sha256(&projected.derivatives[0].abilities[0], "").unwrap());

        let mut bad = input.clone();
        bad.program.abilities[1].effects[0]["delta"] = json!(2);
        assert!(derivative_ability_sources(&bad, &projected, 6).is_empty());
        bad.program.abilities[1] = input.program.abilities[1].clone();
        bad.program.abilities[1].provenance["source_span"]["line"] = json!(2);
        assert!(derivative_ability_sources(&bad, &projected, 6).is_empty());
        projected.card.as_mut().unwrap().abilities[0].instructions.swap(0, 1);
        assert!(derivative_ability_sources(&input, &projected, 6).is_empty());
    }

    #[test]
    fn token_trigger_source_requires_exact_parent_fragment_body_and_face() {
        use super::super::input::AbilityIR;
        use artifacts::{CardFaceDefinition, CardLayout};
        let id = "00000000-0000-0000-0000-000000000092";
        let parent_id = format!("{id}:ability:ab2");
        let child = "trigger:Day:n2:granted:token:1";
        let source_key = format!("{id}:{child}");
        let value = json!({"schema_version":1,"ability_id":child,"semantic_key":source_key,
            "event":"creature.attacks","label":"firebending 2"});
        let parent = AbilityIR {
            key: parent_id.clone(), ability_id: "ability:ab2".into(), face_id: Some("Day".into()),
            event: "activate".into(), active_zone: "battlefield".into(),
            effects: vec![json!({"op":"create_token","characteristics":{
                "ability_fragments":[{"kind":"granted_triggered","value":value}]}})],
            provenance: json!({"template_id":"create-fixed-creature-token-v2","source_span":{"line":2}}),
            ..Default::default()
        };
        let trigger = AbilityIR {
            key: source_key.clone(), ability_id: child.into(), face_id: Some("Day".into()),
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            effects: vec![json!({"op":"mana","amount":2,"color":"R","source":"$source",
                "player":"$controller","retain_until":"end_of_combat"})],
            provenance: json!({"template_id":"fixed-keyword-firebending-event-effect-v1",
                "source_span":{"line":2},"granted_only":true}),
            ..Default::default()
        };
        let input = ProjectionInput {
            record: CardRecord { oracle_id: id.into(), ..Default::default() },
            program: CardProgram { oracle_id: id.into(), abilities: vec![trigger,parent], ..Default::default() },
        };
        let mut token = sample_token(id, &parent_id);
        token.abilities.push(super::super::tokens::ability_fragments::lower_token_granted_triggered(
            6, &token.id, 0, &value).unwrap());
        let mut card = sample_card(id, "Night // Day", vec![CardType::Creature], false, false,
            vec![sample_implicit_spell(id, "Night")], vec![]);
        card.layout = CardLayout::Transform;
        let mut activate = sample_tap_mana_ability(&parent_id);
        let AbilityKind::Activated { activation } = &mut activate.kind else { unreachable!() };
        activation.result = ActivationResult::Stack;
        activate.instructions = sample_token_spell(id, &token.id).instructions;
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Day".into(), name: "Day".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None,
            keywords: vec![], colors: vec![ManaColor::White], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None, abilities: vec![activate],
        });
        let mut finding = sample_finding(&source_key, "Day", Some(2), Some("triggered"), vec![]);
        finding.ability_id = child.into();
        finding.event = "creature.attacks".into();
        finding.template_id = Some("fixed-keyword-firebending-event-effect-v1".into());
        finding.effect_ops.push("mana".into());
        finding.native_ops.push("add_mana".into());
        let parent_finding = sample_finding(&parent_id, "Day", Some(2), Some("activated"), vec![]);
        let mut result = CardProjection {
            oracle_id: id.into(), name: card.name.clone(), status: CardStatus::Lowered,
            card: Some(card.clone()), derivatives: vec![token], findings: vec![finding, parent_finding],
            card_issue: None,
        };
        let proof = token_trigger_source(&input, &result, 6).unwrap();
        let mut metadata = sample_metadata();
        metadata.token_trigger = Some(proof);
        assert!(build_card_slots_for_projection(&card, &result.findings, &metadata, 6).is_ok());
        assert!(build_card_slots_for_projection(&card, &result.findings, &sample_metadata(), 6).is_err());
        assert!(token_trigger_source(&input, &result, 5).is_none());
        for change in 0..4 {
            let mut altered = input.clone();
            match change {
                0 => altered.program.abilities[0].face_id = Some("Night".into()),
                1 => altered.program.abilities[0].effects[0]["amount"] = json!(4),
                2 => altered.program.abilities[1].effects[0]["characteristics"]["ability_fragments"][0]
                    ["value"]["semantic_key"] = json!("foreign"),
                _ => altered.program.abilities[0].provenance["granted_only"] = json!(false),
            }
            assert!(token_trigger_source(&altered, &result, 6).is_none());
        }
        result.derivatives[0].parent_ability = format!("{id}:ability:ab1");
        assert!(token_trigger_source(&input, &result, 6).is_none());
    }

    #[test]
    fn pack_issuance_binds_the_checked_row_and_rejects_competing_findings() {
        let id = "00000000-0000-0000-0000-000000000061";
        let key = format!("{id}:ability:ab1");
        let card = sample_card(id, "Source fixture", vec![CardType::Land], false, false,
            vec![sample_tap_mana_ability(&key)], Vec::new());
        let finding = sample_finding(&key, "front", Some(1), Some("activated"), Vec::new());
        let valid = make_entry(card, vec![finding], Vec::new());
        let emit = |rows| emit_verified_pack(rows, &sample_config());
        assert!(emit(vec![valid.clone(), valid.clone()]).is_ok());
        let mut wrong_kind = valid.clone();
        wrong_kind.row.findings[0].native_kind = Some("triggered".into());
        assert!(emit(vec![wrong_kind.clone()]).is_err());
        assert!(emit(vec![valid.clone(), wrong_kind]).is_err());
        let mut wrong_face = valid.clone();
        wrong_face.row.findings[0].face_id = Some("back".into());
        assert!(emit(vec![wrong_face]).is_err());
        let mut wrong_card = valid.clone();
        wrong_card.row.oracle_id = "00000000-0000-0000-0000-000000000062".to_owned();
        assert!(emit(vec![wrong_card]).is_err());
        let mut stale = valid;
        stale.row.definition_sha256 = Some(HEX64_F.to_owned());
        assert!(emit(vec![stale]).is_err());
    }

    #[test]
    fn emit_verified_pack_fails_closed_on_zero_source_line_or_non_front_implicit_spell() {
        let id = "00000000-0000-0000-0000-000000000060";
        let card_bad_line = sample_card(
            id,
            "Bad Line",
            vec![CardType::Creature],
            false,
            false,
            vec![sample_implicit_spell(id, "front")],
            vec![Keyword::Flying],
        );
        let err_line = emit_verified_pack(
            vec![make_entry(
                card_bad_line,
                vec![sample_finding(
                    &format!("{id}:kw:flying"),
                    "front",
                    Some(0),
                    Some("printed_keywords"),
                    vec!["flying"],
                )],
                Vec::new(),
            )],
            &sample_config(),
        )
        .expect_err("zero source_line must fail closed");
        assert!(err_line.contains("zero source_line"));

        let card_non_front = sample_card(
            id,
            "Back Face Spell",
            vec![CardType::Creature],
            false,
            false,
            vec![sample_implicit_spell(id, "back")],
            Vec::new(),
        );
        let err_face = emit_verified_pack(
            vec![make_entry(card_non_front, Vec::new(), Vec::new())],
            &sample_config(),
        )
        .expect_err("non-front implicit spell must fail closed");
        assert!(err_face.contains("unrepresented native ability"));
    }
}
