//! Parallel strict single-card lowering projection and JSONL capture loader.

use super::context::keyword_from_name;
use super::input::{CardProgram, CardRecord};
use super::{AbilityFinding, CardProjection, CardStatus, lower_card_record};
use _np_rules_native::game::artifacts::projection::{
    self, ProjectionCardSlots, ProjectionSlotRepresentation, ProjectionSourceSlot,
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
    pub compiler_version: Option<String>,
    pub schema_version: Option<u16>,
    pub capability_profile: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub stock_preflight_program_fingerprint: Option<String>,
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

fn project_one_full(
    input: &ProjectionInput,
    metadata: ProgramMetadata,
    options: &ProjectionOptions,
) -> ProjectedPackCard {
    let projection: CardProjection =
        lower_card_record(&input.record, &input.program, options.schema_version);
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
    let implicit_spell_id = format!("{}:spell:front", card.id);
    let mut represented_ids = BTreeSet::new();
    let mut emitted_keywords = BTreeSet::new();
    let mut slots = Vec::with_capacity(findings.len());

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

        let mut slot_keywords_set = BTreeSet::new();
        for kw_name in &finding.keywords {
            if let Some(keyword) = keyword_from_name(kw_name) {
                slot_keywords_set.insert(keyword);
            }
        }
        let slot_keywords: Vec<Keyword> = slot_keywords_set.into_iter().collect();

        if let Some(ability) = ability_by_id.get(finding.key.as_str()) {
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

    if let Some(equip_ability) = card
        .abilities
        .iter()
        .find(|ability| projection::is_ordinary_equip_ability(ability))
    {
        return Err(format!(
            "{}: ordinary Equip ability {} lacks a source-slot equip flag (requires lowering/mod.rs follow-up)",
            card.id, equip_ability.id
        ));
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
            if !same_sha || !same_status || !same_card {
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
