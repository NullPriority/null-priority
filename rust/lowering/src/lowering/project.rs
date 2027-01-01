//! Parallel strict single-card lowering projection and JSONL capture loader.

mod token_sources;
mod cast_prices;

use self::token_sources::{exact_triggered_derivative_sibling, modal_sacrifice_mana_source, role_derivative_sources, sacrifice_mana_child_span};
use self::cast_prices::{ravenous_printed_x_entry, verified_authored_spell_price, verified_keyword_cast_price};

use super::context::keyword_from_name;
use super::input::{CardProgram, CardRecord};
use super::{AbilityFinding, CardProjection, CardStatus, lower_card_record};
use _np_rules_native::game::artifacts::sticker_sheet::StickerSheet;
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

mod siege;

/// Sidecar metadata captured from raw `CardProgram` JSON without changing `CardProgram`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ProgramMetadata {
    /// Derived independently from the physical front's printed cost before
    /// receipt emission. Never infer X multiplicity from the lowered spell.
    pub printed_front_x: Option<(String, artifacts::ManaCost, u16)>,
    printed_special_prices: Vec<super::printed_mana::PrintedSpecialPrice>,
    printed_siege: Option<siege::PrintedSiege>,
    multikicker_price: Option<(String, u32, artifacts::ManaCost)>,
    keyword_cast_price: Option<(String, u32, projection::KeywordCastPrice, artifacts::CostSpec)>,
    authored_spell_price: Option<(String, u32, artifacts::CostSpec)>,
    bargain_reduction: Option<(String, u32, u16)>,
    nonlegendary_partner: Option<(String, u32, String)>,
    pub compiler_version: Option<String>,
    pub schema_version: Option<u16>,
    pub capability_profile: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub stock_preflight_program_fingerprint: Option<String>,
    pub token_trigger: Option<TokenTriggerSource>,
    pub derivative_abilities: Vec<DerivativeAbilitySource>,
    station_keyword_lines: BTreeMap<u32, (u32, BTreeSet<Keyword>)>,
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
    /// Separate outside-game metadata. The row retains its deck-admission refusal.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sticker_sheet: Option<StickerSheet>,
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
        printed_special_prices: vec![],
        printed_siege: None,
        multikicker_price: None,
        keyword_cast_price: None,
        authored_spell_price: None,
        bargain_reduction: None,
        nonlegendary_partner: None,
        token_trigger: None,
        derivative_abilities: Vec::new(),
            station_keyword_lines: BTreeMap::new(),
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
    use DerivativeAbilityKind::{EquipmentAttack, EquipmentEquip, EquipmentEquipAfterAttack,
        EquipmentStatic, SacrificeMana, Triggered};
    if token.subtypes == ["aura", "role"] {
        return role_derivative_sources(input, card, ctx, token);
    }
    let mut parents = input.program.abilities.iter().filter(|ab| ab.key == token.parent_ability);
    let parent = parents.next()?;
    let face = parent.resolved_face_id()?;
    let parent_line = parent.source_line()?;
    if parents.next().is_some() || token.parent_card != card.id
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
    if creator.has_mode_shape()
        && let Some((mode, root)) = DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id)
    {
        return modal_sacrifice_mana_source(
            input, ctx, creator, parent, token, mode, root,
        ).map(|proof| vec![proof]);
    }
    let nested = Triggered.graveyard_exile_creator_path(creator, &token.id);
    if token.instruction_path != nested {
        return None;
    }
    let root = Triggered.creator_root(creator, &token.id)
        .or_else(|| SacrificeMana.creator_root(creator, &token.id))
        .or_else(|| EquipmentStatic.creator_root(creator, &token.id))?;
    let creator_ctx = ctx.for_ability(parent).ok()?;
    if matches!(creator.kind, artifacts::AbilityKind::Triggered {
        event: artifacts::TriggerEvent::SelfRoomUnlocked { .. },
    }) && super::layouts_extra::lower_room_unlock_trigger(&creator_ctx, parent)
        .ok().flatten().as_ref() != Some(&creator.kind)
    {
        return None;
    }
    let authored = parent.effects.get(root)?;
    let creation = if nested.is_some() {
        if authored["op"] != "exile_public_graveyard_card_for_token"
            || authored["result"]["predicate"] != "committed_creature_card"
            || authored["result"]["schema_version"].as_u64() != Some(1)
        { return None; }
        authored.pointer("/result/token_effect")?
    } else {
        authored
    };
    let fragments = creation.pointer("/characteristics/ability_fragments")?.as_array()?;
    let bindings: Vec<(DerivativeAbilityKind, &Value)> = match fragments.as_slice() {
        [fragment] if fragment["kind"] == "granted_triggered" => vec![(Triggered, fragment)],
        [fragment] if fragment["kind"] == "granted_activated" => vec![(SacrificeMana, fragment)],
        [component, equip] if component["kind"] == "static_component"
            && equip["kind"] == "granted_activated" => vec![(EquipmentStatic, component), (EquipmentEquip, equip)],
        [component, attack, duplicate, equip] if component["kind"] == "static_component"
            && attack["kind"] == "granted_triggered" && duplicate["kind"] == "static_component"
            && duplicate["value"]["semantic_key"] == attack["value"]["semantic_key"]
            && equip["kind"] == "granted_activated" =>
                vec![(EquipmentStatic, component), (EquipmentAttack, attack), (EquipmentEquipAfterAttack, equip)],
        _ => return None,
    };
    if parent.effects.len() != creator.instructions.len()
        || creation["op"] != "create_token" || creation["controller"] != "$controller"
        || !bindings.iter().all(|(role, _)| role.creator_root(creator, &token.id) == Some(root))
    {
        return None;
    }
    let parent_span = &parent.provenance["source_span"];
    let mut sources = Vec::new();
    let sacrifice_mana = matches!(bindings.as_slice(), [(SacrificeMana, _)]);
    for (child, fragment) in bindings {
        let value = &fragment["value"];
        let key = value["semantic_key"].as_str()?;
        let mut siblings = input.program.abilities.iter().filter(|ab| ab.key == key);
        let sibling = siblings.next()?;
        let line = sibling.source_line()?;
        let span = &sibling.provenance["source_span"];
        let expected_event = match child {
            Triggered | EquipmentAttack => value["event"].as_str()?,
            EquipmentStatic => "characteristics.evaluate",
            EquipmentEquip | EquipmentEquipAfterAttack | SacrificeMana => "activate",
            DerivativeAbilityKind::RoleModifier | DerivativeAbilityKind::RoleDeparture => return None,
        };
        if siblings.next().is_some()
            || !child.parent_line_matches(creator, parent_line, line)
            || sibling.resolved_face_id() != Some(face) || sibling.active_zone != "battlefield"
            || sibling.event != expected_event || sibling.provenance["granted_only"] != true
            || sibling.trust_level != "trusted" || sibling.requires_arbiter
            || sibling.ability_id != child.source_ability_id(face, line)
            || key != format!("{}:{}", card.id, sibling.ability_id)
            || (if child == SacrificeMana {
                !sacrifice_mana_child_span(&creator_ctx, parent, sibling)
            } else {
                span["start"].as_u64()? < parent_span["start"].as_u64()?
                    || span["end"].as_u64()? != parent_span["end"].as_u64()?
                    || (line == parent_line && span != parent_span)
            })
            || (child != EquipmentStatic && value["ability_id"].as_str()? != sibling.ability_id)
        {
            return None;
        }
        let index = child.child_index(token, key)?;
        let native = &token.abilities[index];
        if child == SacrificeMana
            && super::activations::lower_activation(&ctx.for_ability(sibling).ok()?, sibling)
                .ok().flatten().as_ref() != Some(&native.kind)
        {
            return None;
        }
        if child == Triggered && native.id == format!("{}:triggered:0", token.id)
            && !exact_triggered_derivative_sibling(sibling, native)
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
    let mut derivatives = Vec::new();
    let expected = super::instructions::lower_instruction_with_groups(
        &creator_ctx.for_instruction(root), authored, &creator.targets, &creator.target_groups,
        &mut derivatives,
    ).ok()?;
    if sacrifice_mana {
        for (index, (raw, native)) in parent.effects.iter().zip(&creator.instructions).enumerate() {
            if index == root { continue; }
            let mut auxiliaries = Vec::new();
            let companion = super::instructions::lower_instruction_with_groups(
                &creator_ctx.for_instruction(index), raw, &creator.targets, &creator.target_groups,
                &mut auxiliaries,
            ).ok()?;
            if companion != *native || !auxiliaries.is_empty() { return None; }
        }
    }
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
    let units = super::printed_mana::face_x_units(version, &symbols).ok()?;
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

/// Check the physical single face against the pinned capture before describing
/// an outside-game insert. Never feed the ticket lines into ability lowering.
fn project_sticker_sheet(input: &ProjectionInput, version: u16) -> Result<Option<StickerSheet>, String> {
    let record = &input.record;
    if version < 6 || !record.type_line.trim().eq_ignore_ascii_case("stickers") {
        return Ok(None);
    }
    let program = &input.program;
    let [front] = program.faces.as_slice() else {
        return Err("sticker sheet requires exactly one source face".into());
    };
    if program.oracle_id != record.oracle_id
        || record.oracle_id.trim().is_empty()
        || record.name.trim().is_empty()
        || record.layout != "normal"
        || !record.faces.is_empty()
        || record.mana_cost.as_ref().is_some_and(|cost| !cost.is_empty())
        || !program.abilities.is_empty()
        || front.face_id != "front"
        || front.name != record.name
        || front.type_line != record.type_line
        || front.oracle_text != record.oracle_text
        || front.oracle_text_hash.as_deref() != Some(program.oracle_source_hash.as_str())
    {
        return Err("sticker sheet requires its exact outside-game printed source".into());
    }
    StickerSheet::from_printed(&record.oracle_text, &program.oracle_source_hash)
        .map(Some)
        .map_err(|error| error.to_string())
}

/// Read the printed threshold and keyword list independently of the native
/// modifier. The two receipts must agree before the child slot is emitted.
fn printed_station_keyword_lines(input: &ProjectionInput, version: u16)
    -> BTreeMap<u32, (u32, BTreeSet<Keyword>)>
{
    if version != 6 || !input.record.faces.is_empty() {
        return BTreeMap::new();
    }
    input.record.oracle_text.lines().enumerate().filter_map(|(index, line)| {
        let (at, text) = line.trim().split_once(" | ")?;
        let minimum = at.strip_suffix('+')?.parse::<u32>().ok().filter(|n| *n > 0)?;
        let mut keywords = BTreeSet::new();
        for word in text.split(',') {
            if !keywords.insert(keyword_from_name(word.trim())?) { return None; }
        }
        let line = u32::try_from(index).ok()?.checked_add(1)?;
        Some((line, (minimum, keywords)))
    }).collect()
}

fn project_one_full(
    input: &ProjectionInput,
    metadata: ProgramMetadata,
    options: &ProjectionOptions,
) -> ProjectedPackCard {
    let mut projection: CardProjection =
        lower_card_record(&input.record, &input.program, options.schema_version);
    let mut metadata = metadata;
    metadata.printed_front_x = printed_front_x(input, options.schema_version);
    if projection.card.is_some() {
        match super::printed_mana::verified_physical_special_prices(
            &input.record, &input.program, options.schema_version,
        ) {
            Ok(prices) => metadata.printed_special_prices = prices,
            Err(error) => {
                projection.card = None;
                projection.derivatives.clear();
                projection.status = CardStatus::BlockedNative;
                projection.card_issue = Some(error.message);
            }
        }
    }
    metadata.printed_siege = siege::printed_source(input, options.schema_version);
    metadata.multikicker_price = verified_multikicker_price(input, options.schema_version);
    metadata.keyword_cast_price = verified_keyword_cast_price(input, options.schema_version);
    metadata.authored_spell_price = verified_authored_spell_price(input, options.schema_version);
    metadata.bargain_reduction = (|| {
        let (front, source, line) = front_static_source(input, "linked-declared-cost-generic-reduction-v1", options.schema_version)?;
        let context = super::LoweringContext::new(&input.record, &input.program, options.schema_version).with_face(front);
        let (_, amount) = super::costs::bargain_generic_reduction(&context, source).ok()?;
        Some((source.key.clone(), line, amount))
    })();
    metadata.nonlegendary_partner = verified_partner_source(input, options.schema_version);
    metadata.token_trigger = token_trigger_source(input, &projection, options.schema_version);
    metadata.derivative_abilities = derivative_ability_sources(input, &projection, options.schema_version);
    metadata.station_keyword_lines = printed_station_keyword_lines(input, options.schema_version);
    let mut status = projection.status;
    let mut card_issue = projection.card_issue;
    let sticker_sheet = match project_sticker_sheet(input, options.schema_version) {
        Ok(sheet) => sheet,
        Err(issue) => {
            card_issue = Some(issue);
            None
        }
    };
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
        sticker_sheet,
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
    face_id: &str,
    secondary: Option<&artifacts::CardFaceDefinition>,
) -> Result<Option<&'a str>, String> {
    let (abilities, types, subtypes) = secondary.map_or(
        (&card.abilities, &card.card_types, &card.subtypes),
        |face| (&face.abilities, &face.card_types, &face.subtypes),
    );
    let mut ordinary = abilities.iter().filter(|ab| projection::is_ordinary_equip_ability(ab));
    let Some(ability) = ordinary.next() else { return Ok(None) };
    let invalid = || format!("{}: ordinary Equip lacks its unique printed line and catalog activation", card.id);
    if ordinary.next().is_some()
        || !types.contains(&CardType::Artifact)
        || !subtypes.iter().any(|ty| ty.eq_ignore_ascii_case("equipment"))
        || (secondary.is_some() && face_id == "back")
        || ability.costs.is_some() || !ability.target_groups.is_empty() || ability.has_mode_shape()
    {
        return Err(invalid());
    }
    let mut printed = findings.iter().filter(|row| {
        row.face_id.as_deref() == Some(face_id)
            && row.template_id.as_deref() == Some("printed-keyword-list-v1")
            && row.capabilities == ["attachment.equip.fixed_mana"]
    });
    let source = printed.next().ok_or_else(invalid)?;
    let line = source.line.filter(|line| *line > 0).ok_or_else(invalid)?;
    let local = format!("static:{face_id}:n{line}");
    if printed.next().is_some()
        || source.ability_id != local || source.key != format!("{}:{local}", card.id)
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
        || ability.id != format!("{}:catalog:{face_id}:ability:ab{line}", card.id)
        || catalog.ability_id != format!("ability:catalog:{face_id}:ab{line}")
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
        "controller-turn-player-and-source-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection",
            ControllerTurnPlayerAndSourceHexproof,
            &["ability.static.controller-turn-player-hexproof.v1", "continuous.characteristics.fixed-public-state.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "continuous.characteristics.fixed_public_state",
              "target.player.static_hexproof_shroud", "target.protection.hexproof_permanent"]),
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
        "fixed-mana-evoke-v2" => (
            "cast.cost", "stack", "cast_permission", EvokeManaEntry,
            &["casting.evoke.fixed-mana.v1"], &["casting.evoke.fixed_mana"]),
        "fixed-hand-exile-evoke-v1" => (
            "cast.cost", "stack", "cast_permission", EvokeHandExileEntry,
            &["casting.evoke.fixed-hand-exile.v1"],
            &["casting.additional_cost.zone_change.fixed_exile",
              "casting.evoke.fixed_hand_exile", "casting.evoke.fixed_mana"]),
        _ => return None,
    };
    let native_ops: &[&str] = match composition {
        EvokeManaEntry | EvokeHandExileEntry => &["sacrifice_source_by_current_controller"],
        _ => &[],
    };
    (finding.event == event && finding.active_zone == zone
        && finding.native_kind.as_deref() == Some(native)
        && finding.handler_ids.iter().map(String::as_str).eq(handlers.iter().copied())
        && finding.capabilities.iter().map(String::as_str).eq(caps.iter().copied())
        && finding.effect_ops.is_empty()
        && finding.native_ops.iter().map(String::as_str).eq(native_ops.iter().copied())
        && finding.keywords.is_empty()
        && finding.qualified_keyword_tags.is_empty() && finding.nonfunctional_ability_word.is_none()
        && finding.reason.is_none())
        .then_some(composition)
}

fn printed_combat_keyword(finding: &AbilityFinding) -> Option<projection::PrintedCombatKeyword> {
    use projection::PrintedCombatKeyword::{Bushido, Dethrone, DynamicBushido, Melee, Mentor, Training};
    let [tag] = finding.qualified_keyword_tags.as_slice() else { return None; };
    let (keyword, handler, capability, operation) = match tag.as_str() {
        "bushido" if finding.template_id.as_deref() == Some("attacking-creature-count-bushido-v1") =>
            (DynamicBushido, "ability.trigger.bushido.v1", "combat.trigger.bushido", "modify_source_dynamic"),
        "bushido" => (Bushido, "ability.trigger.bushido.v1", "combat.trigger.bushido", "modify_source"),
        "dethrone" => (Dethrone, "ability.trigger.dethrone.v1", "counter.producer.dethrone", "add_source_counters"),
        "melee" => (Melee, "ability.trigger.melee.v1", "combat.trigger.melee", "modify_source_per_distinct_defending_player"),
        "mentor" => (Mentor, "ability.trigger.mentor.v1", "counter.producer.mentor", "add_counters"),
        "training" => (Training, "ability.trigger.training.v1", "counter.producer.training", "add_source_counters"),
        _ => return None,
    };
    ((keyword == DynamicBushido || finding.template_id.as_deref() == Some("printed-keyword-list-v1"))
        && finding.native_kind.as_deref() == Some("triggered")
        && finding.event == "continuous" && finding.active_zone == "battlefield"
        && finding.handler_ids == [handler] && finding.capabilities == [capability]
        && finding.native_ops == [operation] && finding.effect_ops.is_empty()
        && finding.keywords.is_empty()).then_some(keyword)
}

fn leveler_slot_owner<'a>(card: &'a CardDefinition, key: &str)
    -> Option<(&'a artifacts::AbilityDefinition, u8, &'a [Keyword])>
{
    let mut matches = card.abilities.iter().flat_map(|owner| {
        let bands = match &owner.kind {
            artifacts::AbilityKind::QualifiedContinuous { modifier } => modifier.leveler_bands.as_ref(),
            _ => None,
        };
        bands.into_iter().flat_map(move |bands| bands.bands.iter().enumerate()
            .map(move |(band, data)| (owner, band, data)))
    }).filter(|(_, _, band)| !band.keywords.is_empty()
        && band.semantic_keys.iter().any(|child| child == key));
    let (owner, band, data) = matches.next()?;
    matches.next().is_none().then_some((owner, band as u8, data.keywords.as_slice()))
}

/// Source-specific proof for the two target-free triggered schedules that
/// synthesize a sole boundary instruction on their printed source line.
fn exact_triggered_delayed_pair(
    parent: &artifacts::AbilityDefinition,
    child: &artifacts::AbilityDefinition,
    equipped_return: bool,
) -> bool {
    use artifacts::{AbilityKind, Operation};
    use artifacts::instruction::{
        DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, NextCastSpellScope,
        StackCopySource, StackCopyTargetMode,
    };
    use _np_rules_native::game::events::{
        Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
        death_observers::{DiesObserverFilter, DiesSubjectFilter},
    };
    if parent.has_mode_shape() || parent.costs.is_some() || !parent.targets.is_empty()
        || !parent.target_groups.is_empty() || child.has_mode_shape() || child.costs.is_some()
        || !child.targets.is_empty() || !child.target_groups.is_empty()
    {
        return false;
    }
    let [Operation::ScheduleDelayedTrigger {
        timing, ability_id, bind_source: false, object_binding,
    }] = parent.instructions.as_slice() else { return false; };
    if ability_id != &child.id {
        return false;
    }
    if equipped_return {
        let expected = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };
        return *timing == DelayedScheduleTiming::NextEndStep
            && *object_binding == Some(DelayedObjectBinding::EquippedCreatureDeathArrival)
            && matches!(&parent.kind, AbilityKind::Triggered {
                event: artifacts::TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Battlefield, filter, intervening: None,
                },
            } if *filter == expected)
            && matches!(child.instructions.as_slice(), [Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
            }]);
    }
    *timing == (DelayedScheduleTiming::SameTurnNextSpellCast {
        scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
    }) && object_binding.is_none()
        && matches!(&parent.kind, AbilityKind::Triggered {
            event: artifacts::TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                },
            }),
        })
        && matches!(child.instructions.as_slice(), [Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
        }])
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
    let mut equip_sources = BTreeSet::new();
    if let Some(source) = printed_equip_source(card, findings, primary_face, None)? {
        equip_sources.insert(source);
    }
    if let Some(face) = secondary
        && let Some(source) = printed_equip_source(card, findings, &face.face_id, Some(face))?
    {
        equip_sources.insert(source);
    }
    let mut equip_emitted = BTreeSet::new();
    let mut emitted_keywords = BTreeSet::new();
    let goad_findings = attached_goad_slots(card, findings, schema_version)?;
    let findings = goad_findings.as_ref();
    let mut slots = Vec::with_capacity(findings.len() + metadata.printed_special_prices.len());
    let mut printed_special_spells = BTreeSet::new();
    for price in &metadata.printed_special_prices {
        let (mana, abilities) = if price.face_id == primary_face {
            (card.mana_cost, card.abilities.as_slice())
        } else if let Some(face) = secondary.filter(|face| face.face_id == price.face_id) {
            (face.mana_cost, face.abilities.as_slice())
        } else {
            return Err(format!("{}: printed mana names a foreign face", card.id));
        };
        let mut ordinary_spells = abilities.iter().filter(|ability| ability.kind == artifacts::AbilityKind::Spell);
        let spell = ordinary_spells.next().ok_or_else(|| format!("{}: printed mana has no ordinary spell", card.id))?;
        if ordinary_spells.next().is_some() || mana != Some(price.ordinary)
            || !spell.costs.as_ref().is_some_and(|native| native.x_units == price.x_units
                && native.extended_mana.as_ref() == Some(&price.extended))
            || !printed_special_spells.insert(spell.id.as_str())
        {
            return Err(format!("{}: executable face price differs from the printed mana", card.id));
        }
        let wire = serde_json::to_value(spell).map_err(|error| error.to_string())?;
        let spell_wire_sha256 = projection::canonical_json_sha256(&wire, "")
            .map_err(|error| error.to_string())?;
        slots.push(ProjectionSourceSlot {
            key: format!("{}:printed-mana:{}", card.id, price.face_id),
            face_id: price.face_id.clone(),
            source_line: None,
            representation: ProjectionSlotRepresentation::PrintedSpecialMana {
                spell: spell.id.clone(),
                ordinary: price.ordinary,
                x_units: price.x_units,
                extended: price.extended.clone(),
                spell_wire_sha256,
            },
        });
    }
    let declared_price = |spell: &artifacts::AbilityDefinition| {
        let mut cost = spell.costs.clone();
        if printed_special_spells.contains(spell.id.as_str())
            && let Some(price) = &mut cost
        {
            price.extended_mana = None;
            if *price == artifacts::CostSpec::default() {
                return None;
            }
        }
        cost
    };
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
        if finding.line == Some(0) {
            return Err(format!(
                "{}: finding {} has invalid zero source_line",
                card.id, finding.key
            ));
        }

        if schema_version == 6 && let Some([left, right]) = card.printed_room_faces()
            && finding.template_id.as_deref() == Some("shared_type_split_permanent")
        {
            let invalid = || format!("{}: Room marker differs from its checked source", card.id);
            if face_id != left || finding.line != Some(1) || finding.event != "intrinsic_ability"
                || finding.active_zone != "all" || finding.native_kind.is_some()
                || !finding.native_ops.is_empty() || !finding.effect_ops.is_empty()
                || !finding.keywords.is_empty() || !finding.handler_ids.is_empty()
                || finding.capabilities != ["permanent.shared_type_doors.lifecycle"]
                || finding.ability_id != format!("static:{left}:shared-type-doors")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(invalid());
            }
            let mut spell_wire_sha256 = [String::new(), String::new()];
            for ((face, programs), digest) in [left, right].into_iter()
                .zip([&ability_by_id, &secondary_by_id]).zip(&mut spell_wire_sha256)
            {
                let key = format!("{}:spell:{face}", card.id);
                let program = programs.get(key.as_str()).ok_or_else(invalid)?;
                if !represented_ids.insert(program.id.as_str()) {
                    return Err(invalid());
                }
                let raw = serde_json::to_value(program).map_err(|_| invalid())?;
                *digest = projection::canonical_json_sha256(&raw, "").map_err(|_| invalid())?;
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: left.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SharedRoomDoors { spell_wire_sha256 },
            });
            continue;
        }
        let on_secondary = secondary.is_some_and(|face| face_id == face.face_id);
        if !on_secondary && face_id != primary_face {
            return Err(format!("{}: finding {} names a foreign face", card.id, finding.key));
        }
        if finding.event == super::miracle::REVEAL {
            slots.push(super::miracle::reveal_source_slot(card, finding, findings, schema_version)?);
            continue;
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
            && let Some((key, line, amount)) = &metadata.bargain_reduction
            && finding.key == *key && finding.line == Some(*line)
            && finding.ability_id == format!("static:front:n{line}")
            && finding.event == "cast.cost.modify" && finding.active_zone == "all"
            && finding.template_id.as_deref() == Some("linked-declared-cost-generic-reduction-v1")
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.effect_ops.is_empty()
            && finding.handler_ids == ["modification.cast-cost.declared-instance.v1"]
            && finding.capabilities == ["casting.additional_cost.bargain",
                "casting.additional_cost.declared_instance", "casting.cost.self_public_reduction"]
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
            && spell.costs.as_ref().and_then(|price| price.bargain.as_ref())
                .is_some_and(|price| price.generic_reduction == *amount)
        {
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.into(), source_line: Some(*line),
                representation: ProjectionSlotRepresentation::BargainPriceReduction {
                    spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, price)) = &metadata.authored_spell_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_ops.is_empty() && finding.effect_ops.is_empty() && finding.keywords.is_empty()
            && if price.kicker_object.is_some() {
                finding.native_kind.is_none()
                    && finding.template_id.as_deref() == Some("single-fixed-nonmana-kicker-v1")
                    && finding.handler_ids == ["casting.kicker.fixed-nonmana.v1"]
            } else if price.kicker.is_some() {
                finding.native_kind.is_none()
                    && finding.template_id.as_deref() == Some("single-fixed-mana-kicker-v1")
                    && finding.handler_ids == ["casting.kicker.fixed-mana.v1"]
                    && finding.capabilities == ["casting.kicker.fixed_mana"]
            } else if price.bargain.is_some() {
                finding.native_kind.as_deref() == Some("bargain")
                    && finding.template_id.as_deref() == Some("printed-bargain-declaration-v1")
                    && finding.handler_ids == ["casting.bargain.optional-sacrifice.v1"]
                    && finding.capabilities == ["casting.additional_cost.bargain"]
            } else {
                finding.native_kind.is_none()
            }
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
            && declared_price(spell).as_ref() == Some(price)
        {
            if price.kicker.is_some() {
                let mut result = card.abilities.iter().filter(|ability|
                    projection::is_kicked_targeted_entry_result(ability));
                if let Some(result_ability) = result.next()
                    && (result.next().is_some()
                        || !findings.iter().any(|source| {
                            let Some(result_line) = source.line else { return false; };
                            source.key == result_ability.id && result_line > *line
                                && source.ability_id == format!("trigger:front:n{result_line}")
                                && source.face_id.as_deref() == Some(face_id)
                                && source.active_zone == "battlefield"
                                && source.event == "permanent.enter.self"
                                && source.template_id.as_deref() == Some("fixed-kicked-entry-trigger-v1")
                                && source.native_kind.as_deref() == Some("triggered")
                                && source.handler_ids.is_empty()
                                && source.capabilities.iter().any(|cap|
                                    cap == "trigger.entry.fixed_kicked_result")
                                && match result_ability.instructions.as_slice() {
                                    [artifacts::Operation::SetTargetBasicLandType { .. }] =>
                                        source.effect_ops == ["apply_source_characteristics_until_end_of_turn"]
                                            && source.native_ops == ["set_target_basic_land_type"],
                                    [artifacts::Operation::ReanimateWithFollowup { .. }] =>
                                        source.effect_ops == ["reanimate"]
                                            && source.native_ops == ["reanimate_with_followup"],
                                    _ => false,
                                }
                        }))
                {
                    return Err(format!("{}: targeted kicked entry lacks its audited result source", card.id));
                }
            }
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuthoredSpellPrice {
                    ability: spell.id.clone(), price: price.clone(), spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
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
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, keyword, price)) = &metadata.keyword_cast_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.effect_ops.is_empty() && finding.keywords.is_empty()
        {
            use projection::KeywordCastPrice;
            let invalid = || format!("{}: keyword cast price differs from the lowered source", card.id);
            let spell = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(invalid)?;
            let [addon] = price.addons.as_slice() else { return Err(invalid()); };
            let (handler, caps): (&str, &[&str]) = match keyword {
                KeywordCastPrice::Replicate => ("casting.replicate.fixed-mana.v1",
                    &["casting.additional_cost.replicate_fixed_mana"]),
                KeywordCastPrice::Offspring => ("casting.additional.paid-entry-copy.v1",
                    &["casting.additional.paid_entry_copy"]),
                KeywordCastPrice::Squad => ("casting.additional.paid-entry-copy.v1",
                    &["casting.additional.paid_entry_copy", "casting.additional.squad_fixed_mana"]),
            };
            if declared_price(spell).as_ref() != Some(price) || finding.handler_ids != [handler]
                || finding.capabilities.iter().map(String::as_str).ne(caps.iter().copied())
            {
                return Err(invalid());
            }
            let entry_wire_sha256 = if *keyword == KeywordCastPrice::Replicate {
                None
            } else {
                let trigger = format!("{}:trigger:front:n{line}", card.id);
                Some(digest(ability_by_id.get(trigger.as_str()).ok_or_else(invalid)?)?)
            };
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::KeywordCastPrice {
                    keyword: *keyword, price: addon.mana, spell_wire_sha256: digest(spell)?, entry_wire_sha256,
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

        if schema_version == 6 && card.layout == artifacts::CardLayout::Single && !card.token
            && face_id == "front" && let Some(line) = finding.line
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            if finding.template_id.as_deref() == Some("ordinary-conspire-v1")
                && finding.event == "cast.cost" && finding.active_zone == "all"
                && finding.native_kind.as_deref() == Some("conspire_cost")
                && finding.handler_ids == ["casting.conspire.fixed-tap.v1"]
                && finding.capabilities == ["casting.additional_cost.conspire_fixed_tap"]
                && finding.native_ops.is_empty() && finding.effect_ops.is_empty()
                && finding.ability_id == format!("static:front:n{line}")
                && projection::conspire_instance_matches(spell, line)
            {
                slots.push(ProjectionSourceSlot {
                    key: finding.key.clone(), face_id: face_id.into(), source_line: Some(line),
                    representation: ProjectionSlotRepresentation::ConspireCost {
                        spell_wire_sha256: digest(spell)?,
                    },
                });
                continue;
            }
            if finding.template_id.as_deref() == Some("gift-permanent-etb-conditional-v1")
                && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
                && finding.native_kind.as_deref() == Some("triggered")
                && finding.handler_ids.is_empty()
                && finding.capabilities == ["casting.additional_cost.gift_card_spell", "token.creation.fixed_definition"]
                && finding.native_ops == ["create_promised_token"] && finding.effect_ops == ["create_token"]
                && finding.ability_id == format!("trigger:front:n{line}")
                && let Some(entry) = ability_by_id.get(finding.key.as_str())
                && projection::permanent_gift_pair(entry, spell)
                && represented_ids.insert(entry.id.as_str())
            {
                slots.push(ProjectionSourceSlot {
                    key: finding.key.clone(), face_id: face_id.into(), source_line: Some(line),
                    representation: ProjectionSlotRepresentation::PermanentGiftPrice {
                        wire_sha256: digest(entry)?, spell_wire_sha256: digest(spell)?,
                    },
                });
                continue;
            }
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
                        || finding.capabilities == ["casting.payment.mana_unit_counts", "counter.producer.dynamic_self_entry"]
                        || ravenous_printed_x_entry(card, finding)))
                    || (finding.template_id.as_deref() == Some("sunburst-cast-entry-counter-v1")
                        && finding.handler_ids == ["replacement.zone.sunburst.v1"]
                        && finding.capabilities == ["counter.producer.sunburst"])))
                || (finding.native_kind.as_deref() == Some("triggered")
                    && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
                    && finding.handler_ids.is_empty() && finding.keywords.is_empty()
                    && finding.capabilities.iter().any(|cap| cap == "quantity_expression.source_entry_x")
                    && ((finding.effect_ops == ["damage"] && finding.native_ops == ["damage_amount"])
                        || (finding.effect_ops == ["place_counters"]
                            && finding.native_ops == ["counter_enchanted_permanent_by_entry_x"])
                        || (finding.effect_ops == ["draw"] && finding.native_ops == ["draw_amount"])
                        || (finding.effect_ops == ["create_token"]
                            && (finding.native_ops == ["create_token_amount"]
                                || finding.native_ops == ["create_token_dynamic_p_t"]))
                        || (finding.effect_ops == ["create_token_batch"]
                            && finding.native_ops == ["entry_x_token_cohort"]
                            && finding.template_id.as_deref() == Some("entry-x-token-definition-batch-v1")
                            && ["quantity_expression.declared_effect_amount", "token.creation.fixed_definition",
                                "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
                                .into_iter().all(|required| finding.capabilities.iter().any(|cap| cap == required)))
                        || (finding.effect_ops == ["fixed_impulse_access"] && finding.native_ops == ["library"])
                        || (finding.effect_ops == ["modify_all_matching_permanents_until_end_of_turn"]
                            && finding.native_ops == ["modify_selection_dynamic"]))))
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
                DerivativeAbilityKind::SacrificeMana => "token_granted_activated",
                DerivativeAbilityKind::EquipmentStatic | DerivativeAbilityKind::EquipmentEquip
                    | DerivativeAbilityKind::EquipmentAttack | DerivativeAbilityKind::EquipmentEquipAfterAttack =>
                    "equipment_token_child",
                DerivativeAbilityKind::RoleModifier | DerivativeAbilityKind::RoleDeparture =>
                    "role_token_modifier",
            })
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::DerivativeAbility {
                    parent: proof.parent.clone(), token: proof.token.clone(), child: proof.child,
                    wire_sha256: proof.wire_sha256.clone(),
                },
            });
        } else if finding.native_kind.as_deref() == Some("granted_equipment_static_component") {
            let failure = || format!("{}: no exact Aura Equipment grant for {}", card.id, finding.key);
            let line = finding.line.ok_or_else(failure)?;
            let child_id = format!("static:granted:{face_id}:n{line}");
            let parent_id = format!("static:{face_id}:n{line}");
            let parent_key = format!("{}:{parent_id}", card.id);
            let parent = owned.get(parent_key.as_str()).ok_or_else(failure)?;
            let modifier = projection::enchanted_equipment_static_modifier(
                card, parent, face_id, line, schema_version,
            ).ok_or_else(failure)?;
            if finding.ability_id != child_id || finding.key != format!("{}:{child_id}", card.id)
                || finding.event != "characteristics.evaluate" || finding.active_zone != "battlefield"
                || finding.template_id.as_deref() != Some("continuous-attached-fixed-characteristics-v1")
                || finding.handler_ids != ["continuous.attached.fixed-characteristics.v1"]
                || !finding.effect_ops.is_empty() || !finding.native_ops.is_empty()
                || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
                || !["continuous.ability.static_characteristic_grant", "continuous.attached.fixed_characteristics"]
                    .iter().all(|required| finding.capabilities.iter().any(|cap| cap == *required))
                || !findings.iter().any(|source| {
                    source.key == parent_key && source.ability_id == parent_id
                        && source.face_id == finding.face_id && source.line == finding.line
                        && source.native_kind.as_deref() == Some(parent.kind.kind_name())
                        && source.template_id.as_deref() == Some("continuous-public-conditional-typed-grant-v1")
                        && source.event == "characteristics.evaluate" && source.active_zone == "battlefield"
                        && source.handler_ids == ["continuous.characteristics.fixed-public-state.v2"]
                        && source.effect_ops.is_empty()
                        && ["continuous.ability.fixed_public_state_grant", "continuous.ability.static_characteristic_grant",
                            "continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state"]
                            .iter().all(|required| source.capabilities.iter().any(|cap| cap == *required))
                })
            {
                return Err(failure());
            }
            let raw = serde_json::to_value(modifier).map_err(|_| failure())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::EnchantedEquipmentStatic {
                    parent: parent_key,
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| failure())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_bounce_activation") {
            let fail = || format!("{}: no exact temporary bounce grant for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let child = artifacts::temporary_activation::bound_bounce(parent).ok_or_else(fail)?;
            let line = finding.line.ok_or_else(fail)?;
            let local = format!("ability:granted:front:n{line}");
            if schema_version != 6 || card.layout != artifacts::CardLayout::Single || face_id != "front"
                || finding.ability_id != local || finding.key != child.id
                || finding.key != format!("{}:{local}", card.id)
                || finding.event != "activate" || finding.active_zone != "battlefield"
                || finding.capabilities != ["permanent.return.owner_hand",
                    "target.permanent.characteristic_predicate", "target.revalidate_resolution"]
                || !finding.handler_ids.is_empty() || finding.effect_ops != ["bounce"]
                || !finding.keywords.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == Some(line))
            { return Err(fail()); }
            let wire = serde_json::to_value(&parent.instructions[0]).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::SpellGrantedBounceActivation {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&wire, "").map_err(|_| fail())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_land_mana") {
            let fail = || format!("{}: no exact temporary land mana grant for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let line = finding.line.ok_or_else(fail)?;
            let local = format!("ability:granted:front:n{line}");
            let [operation @ artifacts::Operation::GrantTemporaryLandMana { .. }] = parent.instructions.as_slice()
                else { return Err(fail()); };
            if schema_version != 6 || card.layout != artifacts::CardLayout::Single || face_id != "front"
                || finding.ability_id != local || finding.key != format!("{}:{local}", card.id)
                || finding.event != "activate" || finding.active_zone != "battlefield"
                || finding.capabilities != ["mana.activated.fixed_output", "mana.activated.restricted_fixed_output"]
                || finding.handler_ids != ["ability.activated.mana.fixed-output.v1", "activation.catalog.pinned.v1"]
                || !finding.effect_ops.is_empty() || !finding.keywords.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == finding.line)
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(operation).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SpellGrantedLandMana {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_triggered") {
            let fail = || format!("{}: no exact embedded spell trigger for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let Some((index, grant @ artifacts::GrantedAbility::Triggered {
                ability_id, event, body: Some(body), ..
            })) = projection::granted_spell_trigger(parent) else { return Err(fail()) };
            let line = finding.line.ok_or_else(fail)?;
            if schema_version != 6 || face_id != primary_face || (index == 0 && face_id != "front")
                || *ability_id != format!("trigger:{face_id}:n{line}:granted")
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
        } else if on_secondary && schema_version == 6
            && secondary.and_then(|face| face.aura_enchant.as_ref())
                .is_some_and(|aura| aura.ability == finding.key)
            && projection::secondary_permanent_spell(card).is_some()
            && finding.line.is_some_and(|line| finding.ability_id == format!("static:{face_id}:n{line}"))
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.event == "continuous" && finding.active_zone == "battlefield"
            && finding.native_kind.is_none() && finding.native_ops.is_empty() && finding.effect_ops.is_empty()
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.handler_ids == ["ability.static.enchant.v1"]
            && finding.capabilities == ["attachment.aura.simple_object"]
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuraEnchant,
            });
        } else if !on_secondary && card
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
        } else if equip_sources.contains(finding.key.as_str()) {
            if !equip_emitted.insert(finding.key.as_str()) {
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
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.native_kind.is_none() && finding.keywords.is_empty()
            && finding.effect_ops.is_empty() && finding.handler_ids.is_empty()
            && let Some((owner, band, keywords)) = leveler_slot_owner(card, &finding.key)
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::LevelerBandKeywords {
                    owner: owner.id.clone(), band, keywords: keywords.to_vec(), wire_sha256: digest(owner)?,
                },
            });
        } else if schema_version == 6 && !card.token && face_id == "front"
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.event == "continuous" && finding.active_zone == "battlefield"
            && finding.native_kind.is_none() && finding.keywords.is_empty()
            && finding.qualified_keyword_tags.is_empty() && finding.native_ops.is_empty()
            && finding.effect_ops.is_empty() && finding.handler_ids.is_empty()
            && finding.capabilities.iter().any(|capability|
                capability == "continuous.characteristics.station_symbols")
        {
            let fail = || format!("{}: inconsistent Station keyword source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(fail)?;
            let (owner, owner_line, activation, activation_line, symbol) =
                projection::station_keyword_members(card, &finding.key, face_id, line, schema_version)
                    .ok_or_else(fail)?;
            let parent = findings.iter().any(|source|
                source.key == owner.id && source.face_id == finding.face_id
                    && source.line == Some(owner_line) && source.active_zone == "battlefield"
                    && source.event == "characteristics.evaluate"
                    && source.template_id.as_deref() == Some("station-symbol-scopes-v1")
                    && source.native_kind.as_deref() == Some("qualified_continuous")
                    && source.effect_ops.is_empty() && source.native_ops.is_empty()
                    && source.capabilities == ["continuous.characteristics.station_symbols"]
                    && source.handler_ids == ["continuous.characteristics.station-symbols.v1",
                        "ability.static.component-scope.v1"]);
            let producer = findings.iter().any(|source|
                source.key == activation.id && source.face_id == finding.face_id
                    && source.line == Some(activation_line) && source.active_zone == "battlefield"
                    && source.event == "activate"
                    && source.template_id.as_deref() == Some("ordinary-station-activation-v1")
                    && source.native_kind.as_deref() == Some("activated")
                    && source.effect_ops == ["station"] && source.native_ops == ["station"]
                    && source.capabilities == ["counter.producer.station"]
                    && source.handler_ids == ["ability.activated.station.v1", "activation.catalog.pinned.v1"]);
            let printed = metadata.station_keyword_lines.get(&line).is_some_and(|(threshold, keywords)|
                *threshold == symbol.minimum && keywords.len() == symbol.keywords.len()
                    && symbol.keywords.iter().all(|keyword| keywords.contains(keyword)));
            if finding.ability_id != format!("static:front:n{line}") || !parent || !producer || !printed {
                return Err(fail());
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::StationSymbolKeywords {
                    owner: owner.id.clone(), minimum: symbol.minimum,
                    keywords: symbol.keywords.clone(), wire_sha256: digest(owner)?,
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
            && finding.active_zone == "all"
            && finding.keywords.is_empty() && finding.effect_ops.is_empty() && finding.native_ops.is_empty()
            && (matches!(finding.template_id.as_deref(),
                Some("continuous-query-power-toughness-definition-v1"
                    | "continuous-query-life-power-toughness-definition-v1"))
                || (face_id == "front" && matches!(finding.template_id.as_deref(),
                    Some("intrinsic-tapped-entry-color-composition-v1"
                        | "fixed-self-tapped-counter-entry-v2"
                        | "continuous-linked-opponent-characteristic-definition-v1"
                        | "continuous-opponent-chosen-color-definition-v1"))))
        {
            use artifacts::entry::EntryRule;
            let bad = || format!("{}: inconsistent derived static source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(bad)?;
            if finding.ability_id != format!("static:{face_id}:n{line}")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(bad());
            }
            let definitions = if on_secondary { &secondary_by_id } else { &ability_by_id };
            let child = |suffix: &str| {
                definitions.get(format!("{}:{suffix}", finding.key).as_str()).copied()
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
                Some("fixed-self-tapped-counter-entry-v2")
                    if finding.event == "zone.change" && finding.native_kind.as_deref() == Some("entry")
                        && finding.capabilities == ["counter.placement.quantity_replacement",
                            "counter.producer.fixed_self_entry", "zone.entry.tapped_state"]
                        && finding.handler_ids == ["replacement.zone.self-tapped-counter-entry.v2"] =>
                {
                    let mana_line = line.checked_add(1).ok_or_else(bad)?;
                    let mana_ability = format!("ability:ab{mana_line}");
                    let mana_key = format!("{}:{mana_ability}", card.id);
                    if child("counters").is_some_and(|ability| matches!(ability.kind,
                        artifacts::AbilityKind::Entry { rule: EntryRule::Counters {
                            counter: artifacts::CounterKind::Time, amount: 1,
                        }}))
                    {
                        if card.layout != artifacts::CardLayout::Single || card.card_types != [CardType::Artifact]
                            || !child("tapped").is_some_and(|ability| matches!(ability.kind,
                                artifacts::AbilityKind::Entry { rule: EntryRule::Tapped }))
                            || !definitions.get(mana_key.as_str())
                                .is_some_and(|ability| projection::time_counter_mana(ability, schema_version))
                            || !findings.iter().any(|source| source.key == mana_key
                                && source.ability_id == mana_ability && source.face_id == finding.face_id
                                && source.line == Some(mana_line) && source.event == "activate"
                                && source.active_zone == "battlefield" && source.status == CardStatus::Lowered
                                && source.native_kind.as_deref() == Some("activated")
                                && source.template_id.as_deref() == Some("activated-mana-public-quantity-v1")
                                && source.handler_ids == ["ability.activated.mana.public-quantity.v1", "activation.catalog.pinned.v1"]
                                && source.capabilities == ["mana.production.public_quantity"]
                                && source.effect_ops.is_empty() && source.native_ops.is_empty())
                        {
                            return Err(bad());
                        }
                        ProjectionSlotRepresentation::TappedTimeEntry {
                            tapped_sha256: claim("tapped")?, counters_sha256: claim("counters")?,
                        }
                    } else {
                    if !findings.iter().any(|source| source.key == mana_key
                        && source.ability_id == mana_ability && source.face_id == finding.face_id
                        && source.line == Some(mana_line) && source.event == "activate"
                        && source.active_zone == "battlefield" && source.status == CardStatus::Lowered
                        && source.native_kind.as_deref() == Some("activated")
                        && source.template_id.as_deref() == Some("activated-mana-fixed-result-v2")
                        && source.handler_ids == ["ability.activated.mana.fixed-result.v2", "activation.catalog.pinned.v1"]
                        && source.capabilities == ["activation.source_counter_removal.fixed",
                            "mana.activated.counter_depletion_result", "mana.activated.fixed_output",
                            "mana.activated.fixed_result", "mana.activated.restricted_fixed_output"])
                    {
                        return Err(bad());
                    }
                    ProjectionSlotRepresentation::TappedDepletionEntry {
                        tapped_sha256: claim("tapped")?, counters_sha256: claim("counters")?,
                    }
                    }
                }
                Some("continuous-opponent-chosen-color-definition-v1")
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities == ["continuous.characteristics.query_power_toughness_definition",
                            "quantity_expression.opponent_chosen_color_permanents", "zone.entry.public_designation"] =>
                {
                    use artifacts::quantity::OpponentCharacteristicMetric::PermanentsOfSourceChosenColor;
                    let prior = line.checked_sub(1).filter(|line| *line != 0).ok_or_else(bad)?;
                    let entry_id = format!("static:front:n{prior}");
                    let entry_key = format!("{}:{entry_id}", card.id);
                    if !definitions.get(entry_key.as_str()).is_some_and(|ability| matches!(ability.kind,
                            artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColor }))
                        || !findings.iter().any(|source| source.key == entry_key && source.ability_id == entry_id
                            && source.face_id == finding.face_id && source.line == Some(prior)
                            && source.status == CardStatus::Lowered
                            && source.event == "zone.change" && source.active_zone == "all"
                            && source.native_kind.as_deref() == Some("entry")
                            && source.template_id.as_deref() == Some("intrinsic-entry-designation-v1")
                            && source.capabilities == ["zone.entry.public_designation"]
                            && source.handler_ids == ["replacement.zone.entry-designation.v1"]
                            && source.effect_ops.is_empty() && source.native_ops.is_empty())
                    {
                        return Err(bad());
                    }
                    for (suffix, axis) in [("power", artifacts::EffectiveStat::Power),
                        ("toughness", artifacts::EffectiveStat::Toughness)]
                    {
                        if !child(suffix).is_some_and(|ability|
                            projection::is_opponent_stat_definition(ability, axis, PermanentsOfSourceChosenColor))
                        {
                            return Err(bad());
                        }
                    }
                    ProjectionSlotRepresentation::OpponentDerivedStat {
                        metric: PermanentsOfSourceChosenColor,
                        power_sha256: claim("power")?, toughness_sha256: claim("toughness")?,
                    }
                }
                Some("continuous-query-life-power-toughness-definition-v1")
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities == ["continuous.characteristics.query_power_toughness_definition",
                            "quantity_expression.current_player_value"] =>
                {
                    use artifacts::quantity::OpponentCharacteristicMetric::HalfHighestLifeRoundedUp;
                    let axes = [("power", artifacts::EffectiveStat::Power),
                        ("toughness", artifacts::EffectiveStat::Toughness)];
                    if axes.iter().all(|(suffix, axis)| child(suffix).is_some_and(|ability|
                        projection::is_opponent_stat_definition(ability, *axis, HalfHighestLifeRoundedUp)))
                    {
                        ProjectionSlotRepresentation::OpponentDerivedStat {
                            metric: HalfHighestLifeRoundedUp,
                            power_sha256: claim("power")?, toughness_sha256: claim("toughness")?,
                        }
                    } else if axes.iter().all(|(suffix, axis)| child(suffix).is_some_and(|ability|
                        projection::is_life_total_stat_definition(ability, *axis)))
                    {
                        ProjectionSlotRepresentation::DerivedStat {
                            power_sha256: Some(claim("power")?), toughness_sha256: Some(claim("toughness")?),
                        }
                    } else {
                        return Err(bad());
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

    if equip_sources != equip_emitted {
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
            if child.is_created_group_sacrifice()
                && !matches!(source.event.as_str(), "creature.attacks" | "step.begin")
            {
                return Err(fail());
            }
            let linked_return = ability_by_id.get(parent_key).is_some_and(|parent| {
                let body = parent.instructions.as_slice();
                let body = if matches!(body, [artifacts::Operation::CreatePromisedToken { .. }, ..])
                    && parent.costs.as_ref().and_then(|cost| cost.gift)
                        .is_some_and(|gift| gift.kind == artifacts::cost::GiftKind::Fish)
                    && source.capabilities.iter().any(|cap| cap == "casting.additional_cost.gift_fish_counter_return")
                { &body[1..] } else { body };
                matches!(body, [
                    artifacts::Operation::LinkedExileSetup { subject: artifacts::instruction::LinkedExileSubject::DelayedBlinkSet { .. }, .. },
                    artifacts::Operation::ScheduleDelayedTrigger {
                        timing: artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextEndStep
                            | artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextCombat,
                        ability_id, bind_source: true, object_binding: None,
                    }
                ] if *ability_id == child.id)
                && matches!(child.instructions.as_slice(), [artifacts::Operation::ReturnDelayedLinkedCohort { .. }])
            }) && source.capabilities.iter().any(|capability| capability == "zone.linked_exile_return.fixed");
            let (zone, kind, expected_source) = match (source.event.as_str(), index, source.effect_ops.as_slice()) {
                ("resolve", "0", [op]) if op == "extra_turn"
                    && ["game.loss.effect","turn.extra.fixed_after_current","trigger.placement.apnap"]
                        .iter().all(|capability| source.capabilities.iter().any(|authored| authored == *capability))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [
                            artifacts::Operation::ExtraTurnWithEndStepLoss { ability_id },
                        ] if ability_id == &child.id)
                            && child.instructions == [artifacts::Operation::LoseControllerAtGrantedEndStep]) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "1", [exile, returned]) if linked_return
                    && exile == "linked_exile_return" && returned == exile =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("activate", "1", [exile, returned]) if linked_return
                    && exile == "linked_exile_return" && returned == exile
                    && source.capabilities.iter().any(|capability| capability == "activation.source_zone_change.fixed") =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
                ("step.begin", "0", [op]) if op == "populate"
                    && child.is_created_group_sacrifice()
                    && ability_by_id.get(parent_key).is_some_and(|parent| parent.is_combat_populate_cleanup()
                        && parent.created_group_sacrifice_companion().as_deref() == Some(child.id.as_str()))
                    && ["token.creation.fixed_copy", "continuous.resolution.fixed_keyword_zone_object",
                        "trigger.delayed.fixed_object_action"].into_iter().all(|required|
                            source.capabilities.iter().any(|cap| cap == required)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("creature.attacks", "0", [op]) if op == "choose_attacking_token_destinations"
                    && child.is_created_group_sacrifice()
                    && source.template_id.as_deref() == Some("fixed-keyword-mobilize-event-effect-v1")
                    && source.capabilities.iter().any(|cap| cap == "trigger.keyword.mobilize.fixed") =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("resolve", "0", [schedule]) if schedule == "delayed_trigger"
                    && source.capabilities.iter().any(|capability|
                        capability == "trigger.delayed.same_turn_creature_enchantment_draw")
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                            timing: artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries,
                            ability_id, bind_source: false, object_binding: None,
                        }] if ability_id == &child.id)) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "0", [schedule]) if schedule == "delayed_trigger"
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                            timing: artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureCasts,
                            ability_id, bind_source: false, object_binding: None,
                        }] if ability_id == &child.id)) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "1", [_, schedule]) if schedule == "delayed_trigger" =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("activate", "0", [schedule]) if schedule == "delayed_trigger"
                    && source.template_id.as_deref() == Some("fixed-next-cast-spell-copy-v1")
                    && source.handler_ids == ["activation.catalog.pinned.v1"]
                    && source.capabilities == ["activation.source_counter_removal.fixed",
                        "trigger.delayed.next_cast_spell_copy", "trigger.placement.apnap"]
                    && source.native_ops == ["schedule_delayed_trigger", "copy_stack_item"]
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        artifacts::cast_watch::charge_next_cast_copy_pair(parent, child)) =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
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
                ("permanent.graveyard", "0", [schedule]) if schedule == "schedule_fixed_object_action"
                    && ["trigger.delayed.fixed_object_action", "trigger.delayed.source_death_owner_hand",
                        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
                        "trigger.event.qualified_zone_change", "trigger.placement.apnap"]
                        .into_iter().all(|proof| source.capabilities.iter().any(|cap| cap == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent| {
                        use artifacts::instruction::{DelayedFixedObjectAction as Action,
                            DelayedObjectBinding as Binding, DelayedScheduleTiming as Timing};
                        matches!(&parent.kind, artifacts::AbilityKind::Triggered { event }
                            if event.is_observed_death_owner_hand())
                            && matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                                timing: Timing::NextEndStep, ability_id, bind_source: false,
                                object_binding: Some(Binding::ObservedCreatureDeathArrival),
                            }] if ability_id == &child.id)
                            && matches!(child.instructions.as_slice(), [artifacts::Operation::ApplyDelayedReferredObject {
                                action: Action::ReturnDeathArrivalToOwnerHand,
                            }])
                    }) => ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("damage.dealt.self", "0", [op]) if op == "delayed_trigger"
                    && source.template_id.as_deref() == Some("fixed-typed-effect-source-combat-damage-player-trigger-v1")
                    && ["trigger.delayed.next_cast_spell_copy", "trigger.effect.fixed_event",
                        "trigger.event.normalized_damage", "trigger.placement.apnap"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        exact_triggered_delayed_pair(parent, child, false)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("creature.dies", "0", [op]) if op == "reanimate"
                    && card.has_type(CardType::Artifact)
                    && card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
                    && source.template_id.as_deref() == Some("fixed-typed-effect-public-zone-trigger-v1")
                    && ["attachment.reference.current_or_lki", "trigger.delayed.fixed_object_action",
                        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                        "zone.change.destination_replacement", "zone.composition.destination_result",
                        "zone.return.equipped_death_owner_next_end_step"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        exact_triggered_delayed_pair(parent, child, true)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                (event, "0", [schedule]) if schedule == "delayed_trigger"
                    && source.native_ops == ["schedule_delayed_trigger", "copy_stack_item"]
                    && ["counter.producer.saga_lore", "trigger.delayed.next_cast_spell_copy", "trigger.placement.apnap"]
                        .into_iter().all(|required| source.capabilities.iter().any(|cap| cap == required))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        artifacts::cast_watch::saga_next_cast_copy_pair(parent, child)
                            .is_some_and(|chapter| event == format!("saga.chapter.{chapter}")
                                && source.template_id.as_deref() == Some(format!("ordinary-saga-chapter-{chapter}-v1").as_str()))) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                (event, "0", [schedule]) if event.starts_with("saga.chapter.") && schedule == "delayed_trigger"
                    && ability_by_id.get(parent_key).is_some_and(|parent| {
                        use artifacts::instruction::DelayedScheduleTiming;
                        let [
                            artifacts::Operation::ScheduleDelayedTrigger { timing: DelayedScheduleTiming::SagaCastRider { rider }, .. }
                        ] = parent.instructions.as_slice() else { return false; };
                        let Ok(chapter) = event["saga.chapter.".len()..].parse::<u8>() else { return false; };
                        rider.matches_pair(parent, child) && rider.valid_chapter(chapter)
                            && source.template_id.as_deref() == Some(format!("ordinary-saga-chapter-{chapter}-v1").as_str())
                            && source.capabilities.iter().any(|capability| capability == rider.capability())
                    }) => {
                        let chapter = &event["saga.chapter.".len()..];
                        let base = format!("trigger:front:n{line}");
                        let exact = if source.ability_id == format!("{base}:chapter:{chapter}") {
                            source.ability_id.clone()
                        } else { base };
                        ("battlefield", "triggered", exact)
                    }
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
        if let Some((spell, companion)) = projection::prepared_next_cast_pair(card) {
            let fail = || format!("{}: Prepared delayed companion lacks its audited inset spell", card.id);
            let source = findings.iter().find(|finding| finding.key == spell.id).ok_or_else(fail)?;
            let line = source.line.ok_or_else(fail)?;
            if schema_version != 6 || source.face_id.as_deref() != Some(face.face_id.as_str())
                || source.ability_id != format!("spell:{}", face.face_id)
                || source.event != "resolve" || source.active_zone != "stack"
                || source.native_kind.as_deref() != Some("spell")
                || source.effect_ops != ["delayed_trigger"]
                || source.native_ops != ["schedule_delayed_trigger", "copy_stack_item"]
                || !["trigger.delayed.next_cast_spell_copy","trigger.placement.apnap"].into_iter()
                    .all(|capability| source.capabilities.iter().any(|have| have == capability))
                || !represented_ids.contains(spell.id.as_str())
                || !represented_ids.insert(companion.id.as_str())
            {
                return Err(fail());
            }
            let wire_sha256 = projection::canonical_json_sha256(companion, "").map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: companion.id.clone(), face_id: face.face_id.clone(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false, wire_sha256,
                },
            });
        }
        if let Some((defense, trigger, spell, amount)) =
            projection::intrinsic_siege_source_members(card, primary_face, schema_version)
        {
            let fail = || format!("{}: intrinsic Siege differs from its printed faces or defense source", card.id);
            let printed = metadata.printed_siege.as_ref().ok_or_else(fail)?;
            if printed.front != primary_face || printed.reverse != face.face_id || printed.defense != amount
                || !findings.iter().any(|source| source.key == defense.id
                    && source.face_id.as_deref() == Some(primary_face) && source.line.is_some()
                    && source.event == "intrinsic_entry" && source.active_zone == "all"
                    && source.template_id.as_deref() == Some("intrinsic_entry_counter")
                    && source.native_kind.as_deref() == Some("entry")
                    && source.effect_ops.is_empty() && source.handler_ids.is_empty()
                    && source.capabilities == ["counter.producer.intrinsic_entry"])
                || !represented_ids.contains(defense.id.as_str())
                || findings.iter().any(|finding| finding.key == trigger.id || finding.key == spell.id)
                || !represented_ids.insert(trigger.id.as_str()) || !represented_ids.insert(spell.id.as_str())
            {
                return Err(fail());
            }
            let digest = |ability| projection::canonical_json_sha256(ability, "").map_err(|_| fail());
            slots.push(ProjectionSourceSlot {
                key: trigger.id.clone(), face_id: primary_face.into(), source_line: None,
                representation: ProjectionSlotRepresentation::IntrinsicSiegeDefeat {
                    defense_entry: defense.id.clone(), printed_defense: amount, reverse_spell: spell.id.clone(),
                    trigger_wire_sha256: digest(trigger)?, spell_wire_sha256: digest(spell)?,
                },
            });
        }
        if schema_version == 6 && let Some(spell) = projection::secondary_permanent_spell(card)
            && !represented_ids.contains(spell.id.as_str())
        {
            if findings.iter().any(|finding| finding.key == spell.id) {
                return Err(format!("{}: synthesized secondary spell carries an authored source", card.id));
            }
            let raw = serde_json::to_value(spell).map_err(|error| error.to_string())?;
            let wire_sha256 = projection::canonical_json_sha256(&raw, "").map_err(|error| error.to_string())?;
            represented_ids.insert(spell.id.as_str());
            slots.push(ProjectionSourceSlot {
                key: spell.id.clone(), face_id: face.face_id.clone(), source_line: None,
                representation: ProjectionSlotRepresentation::SecondaryPermanentSpell { wire_sha256 },
            });
        }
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

    #[test]
    fn captured_fixed_kicker_land_spell_issues_both_cast_results() {
        let raw = include_str!("project/kicked_self_cast_land_search.json");
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(raw).unwrap(),
            std::path::Path::new("kicked_self_cast_land_search.json"), 1,
        ).unwrap();
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let projected = project_one_full(&input, metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered,
            "{:?} {:?}", projected.row.card_issue, projected.row.strict_issues);
        let card = projected.card.as_ref().unwrap();
        assert!(card.abilities.iter().any(|ability| matches!(ability.kind,
            AbilityKind::Triggered { event: artifacts::TriggerEvent::SelfSpellCast })
            && matches!(ability.instructions.as_slice(), [Operation::Library { .. }])));
        assert!(card.abilities.iter().any(|ability| matches!(ability.kind,
            AbilityKind::Triggered { event: artifacts::TriggerEvent::SelfKickedSpellCast })
            && ability.instructions == [Operation::Exile { target: 0 }]));
        let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

        let mut changed = input;
        let cast = changed.program.abilities.iter_mut().find(|ability| {
            crate::lowering::triggers::self_kicked_cast_land_exile(ability)
        }).unwrap();
        cast.target_schema.as_mut().unwrap()["types_any"] = json!(["creature"]);
        assert!(lower_card_record(&changed.record, &changed.program, 6).card.is_none());
    }

    #[test]
    fn captured_bargain_prices_issue_only_when_the_declaration_and_reduction_agree() {
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let captures = include_str!("project/bargain_price_cases.jsonl");
        let mut entries = Vec::new();
        for (index, line) in captures.lines().enumerate() {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(line).unwrap(),
                std::path::Path::new("bargain_price_cases.jsonl"), index + 1,
            ).unwrap();
            let entry = project_one_full(&input, metadata, &options);
            assert_eq!(entry.row.status, CardStatus::Lowered,
                "{}: {:?} {:?}", entry.row.name, entry.row.card_issue, entry.row.strict_issues);
            let mut forged = input.clone();
            let reduction = forged.program.abilities.iter_mut().find(|ability|
                ability.template_id() == Some("linked-declared-cost-generic-reduction-v1")).unwrap();
            reduction.handlers[0]["reduction"]["condition"]["instance_id"] = json!("front:bargain:2");
            assert!(lower_card_record(&forged.record, &forged.program, 6).card.is_none());
            entries.push(entry);
        }
        assert_eq!(entries.len(), 3);
        let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    }

    #[test]
    fn captured_cast_results_issue_with_exact_operand_and_reject_mutations() {
        let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
        let captures = include_str!("project/committed_cast_result_cases.jsonl");
        let mut entries = Vec::new();
        for (index, line) in captures.lines().enumerate() {
            let (mut input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(line).unwrap(),
                std::path::Path::new("committed_cast_result_cases.jsonl"), index + 1,
            ).unwrap();
            let proof = project_one_full(&input, metadata, &options);
            assert_eq!(proof.row.status, CardStatus::Lowered,
                "{}: {:?} {:?}", proof.row.name, proof.row.card_issue, proof.row.strict_issues);
            entries.push(proof);
            let ability = &mut input.program.abilities[0];
            let effect = &mut ability.effects[0];
            match effect["op"].as_str().unwrap() {
                "apply_if_public_condition" => effect["named_cast_win"]["name"] = json!("Unrelated name"),
                "p2_b5_58_sahagin_trigger" => effect["player"] = json!("$opponent"),
                "p2_b6_38_tiller_of_flesh" => effect["amount"] = json!(3),
                _ => unreachable!(),
            }
            assert!(lower_card_record(&input.record, &input.program, 6).card.is_none());
        }
        assert_eq!(entries.len(), 3);
        let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    }

    #[test]
    fn captured_convoke_grants_preserve_the_exact_printed_face_and_origin() {
        let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
        let captures = include_str!("project/static_colored_convoke.jsonl");
        let mut entries = Vec::new();
        for (index, line) in captures.lines().enumerate() {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(line).unwrap(),
                std::path::Path::new("static_colored_convoke.jsonl"), index + 1,
            ).unwrap();
            let entry = project_one_full(&input, metadata, &options);
            assert_eq!(entry.row.status, CardStatus::Lowered, "{}: {:?} {:?}",
                entry.row.name, entry.row.card_issue, entry.row.strict_issues);
            entries.push(entry);
            let mut mutated = input;
            let grant = mutated.program.abilities.iter_mut()
                .find(|ability| ability.event == "cast.payment.grant").unwrap();
            grant.handlers[0]["grant"]["predicate"]["types_all"] = json!(["land"]);
            assert!(lower_card_record(&mutated.record, &mutated.program, 6).card.is_none());
        }
        assert_eq!(entries.len(), 3);
        let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    }

    #[test]
    fn captured_protection_animation_issues_with_all_characteristics() {
        let raw = include_str!("project/persistent_source_protection.json");
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(raw).unwrap(),
            std::path::Path::new("persistent_source_protection.json"), 1,
        ).unwrap();
        let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
        let entry = project_one_full(&input, metadata, &options);
        assert_eq!(entry.row.status, CardStatus::Lowered, "{:?} {:?}", entry.row.card_issue, entry.row.strict_issues);
        let card = entry.card.as_ref().unwrap();
        assert!(card.abilities.iter().any(|ability| matches!(ability.instructions.as_slice(),
            [Operation::ModifySourceCharacteristics { persistent: true, protection_color: Some(ManaColor::Red), .. }])));
        let (bytes, _) = emit_verified_pack(vec![entry], &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

        let mut mutated = input;
        mutated.program.abilities[0].effects[0]["characteristics"]["protection_color"] = json!("C");
        assert!(lower_card_record(&mutated.record, &mutated.program, 6).card.is_none());
    }

    #[test]
    fn captured_grant_repairs_issue_complete_packs_and_reject_changed_authority() {
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let cases = include_str!("project/verified_grants_cast_results.jsonl");
        let mut entries = Vec::new();
        for (index, line) in cases.lines().enumerate() {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(line).unwrap(),
                std::path::Path::new("verified_grants_cast_results.jsonl"), index + 1,
            ).unwrap();
            let projected = project_one_full(&input, metadata, &options);
            assert_eq!(projected.row.status, CardStatus::Lowered,
                "{}: {:?} {:?}", projected.row.name, projected.row.card_issue, projected.row.strict_issues);
            let card_name = projected.row.name.clone();
            let (bytes, _) = emit_verified_pack(vec![projected.clone()], &sample_config())
                .unwrap_or_else(|error| panic!("{card_name}: {error}"));
            Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
            entries.push(projected);

            let mut wrong = input;
            let parser = &mut wrong.program.abilities;
            let template = match index {
                0 => "fixed-typed-effect-public-attack-trigger-v1",
                2 => "fixed-typed-effect-source-attacks-trigger-v1",
                3 => "fixed-typed-effect-direct-player-attack-v1",
                4 => "p2-b6-38-tiller-of-flesh-v1",
                5 => "attacking-creature-count-bushido-v1",
                6 => "fixed-public-cast-lifecycle-v1",
                _ => "",
            };
            let source = if index == 1 {
                parser.iter_mut().find(|ability| ability.has_capability("library.discover.controller"))
            } else {
                parser.iter_mut().find(|ability| ability.template_id() == Some(template))
            }.unwrap();
            match index {
                0 => source.event_condition.as_mut().unwrap()["value"] = json!("$source.ref"),
                1 => source.effects[0]["effects"][0]["amount"]["characteristic"] = json!("power"),
                2 => source.event_condition.as_mut().unwrap()["value"] = json!("$context.defender"),
                3 => source.effects[0]["set"]["query"]["subtypes_any"] = json!(["forest"]),
                4 => source.effects[0]["amount"] = json!(3),
                5 => source.handlers[0]["fragment"]["value"]["amount"] = json!(2),
                6 => source.handlers[0]["lifecycle"]["mana_cost"] = json!({"GENERIC":1}),
                _ => unreachable!(),
            }
            assert!(lower_card_record(&wrong.record, &wrong.program, 6).card.is_none(),
                "{card_name} authorized a changed operand");
        }
        assert_eq!(entries.len(), 7);
        let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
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
            printed_special_prices: vec![],
            printed_siege: None,
            multikicker_price: None,
            keyword_cast_price: None,
            authored_spell_price: None,
        bargain_reduction: None,
            nonlegendary_partner: None,
            token_trigger: None,
            derivative_abilities: Vec::new(),
            station_keyword_lines: BTreeMap::new(),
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
    fn captured_self_entry_role_and_optional_spell_prove_derivative_slots() {
        use _np_rules_native::game::artifacts::projection::DerivativeAbilityKind;

        const COURTIER: &str = r#"{"record":{"color_identity":["W"],"colors":["W"],"defense":null,"faces":[],"keywords":["Lifelink","Role token"],"layout":"normal","loyalty":null,"mana_cost":"{2}{W}","mana_value":3.0,"power":"3","produced_mana":[],"toughness":"3","type_line":"Creature — Human Noble","oracle_id":"17916cf9-1e6c-41bd-96ce-2b050d828838","name":"Cursed Courtier","oracle_text":"Lifelink\nWhen this creature enters, create a Cursed Role token attached to it. (Enchanted creature is 1/1.)","commander_legal":true},"program":{"oracle_id":"17916cf9-1e6c-41bd-96ce-2b050d828838","compiler_version":"oracle-ir-v1301","faces":[{"face_id":"front","name":"Cursed Courtier","oracle_text_hash":"46e5308c53f8b700ab2883cbfa38f1c4b0598d8884a808113dd413a4b295e0c3","type_line":"Creature — Human Noble"}],"residuals":[],"oracle_source_hash":"46e5308c53f8b700ab2883cbfa38f1c4b0598d8884a808113dd413a4b295e0c3","rulings_source_hash":"75dc8c7592da33a4039606c4bade73e9fbeff8824d9069c066fe6f27cca9155e","fingerprint":"6dcc170657ec0e55e2935c04a1e96495697f772e50fc8f1d15e619e2b2fe063e","trust_level":"trusted","abilities":[{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n1","ability_id":"static:front:n1","face_id":"front","event":"continuous","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","activated_ability","lifelink"],"provenance":{"face_id":"front","source_span":{"end":8,"line":1,"start":0},"template_id":"printed-keyword-list-v1"},"capability_dependencies":["damage.result.lifelink"]},{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n2:role:1","ability_id":"static:front:n2:role:1","face_id":"front","event":"characteristics.evaluate","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","runtime_static_handler"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":107,"line":2,"start":9},"template_id":"continuous-attached-fixed-characteristics-v1"},"capability_dependencies":["continuous.attached.fixed_characteristics"],"handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],"base_power":1,"base_toughness":1,"color_operations":[],"power":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":0,"type_operations":[]},"schema_version":1}]},{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:trigger:front:n2","ability_id":"trigger:front:n2","face_id":"front","event":"permanent.enter.self","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","triggered_ability","current_ability_fragment_required","cr-603-handling-triggered-abilities","trigger-event-normalized-zone-change","predefined-role-token","cr-111-tokens"],"provenance":{"face_id":"front","source_span":{"end":107,"line":2,"start":9},"template_id":"create-predefined-role-v1"},"capability_dependencies":["attachment.aura.simple_object","continuous.attached.fixed_characteristics","state_based.role_attachment.uniqueness","token.creation.fixed_definition","token.creation.predefined_role","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"aura_target_ref":"$source.zone_object","characteristics":{"ability_fragments":[{"kind":"enchant","value":{"controller_relation":"any","object_kind":"creature","schema_version":1}},{"kind":"static_component","value":{"schema_version":1,"semantic_key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n2:role:1"}}],"colors":[],"type_line":"Token Enchantment — Aura Role"},"controller":"$controller","name":"Cursed","op":"create_role_token","quantity":1}]}]}}"#;
        const MARK: &str = r#"{"record":{"color_identity":["R"],"colors":["R"],"defense":null,"faces":[],"keywords":["Role token"],"layout":"normal","loyalty":null,"mana_cost":"{1}{R}","mana_value":2.0,"power":null,"produced_mana":[],"toughness":null,"type_line":"Sorcery","oracle_id":"00807825-88e5-4b88-8527-a49f553a91be","name":"Witch's Mark","oracle_text":"You may discard a card. If you do, draw two cards.\nCreate a Wicked Role token attached to up to one target creature you control. (If you control another Role on it, put that one into the graveyard. Enchanted creature gets +1/+1. When this token is put into a graveyard, each opponent loses 1 life.)","commander_legal":true},"program":{"oracle_id":"00807825-88e5-4b88-8527-a49f553a91be","compiler_version":"oracle-ir-v1301","faces":[{"face_id":"front","name":"Witch's Mark","oracle_text_hash":"a9216571cfc9f7b5e3f3c4e5a53b0f5368ce3fb9a7961ae5a00abf082f61bcbe","type_line":"Sorcery"}],"residuals":[],"oracle_source_hash":"a9216571cfc9f7b5e3f3c4e5a53b0f5368ce3fb9a7961ae5a00abf082f61bcbe","rulings_source_hash":"5b4cca15d9ac570246d1891d23057a3b8febb302709139104fe5df4ea71eea56","fingerprint":"05e7078fe9a3deaa2ab07274188a2817efd9ee53114ca388fb126ffe5f04e4e8","trust_level":"trusted","abilities":[{"key":"00807825-88e5-4b88-8527-a49f553a91be:spell:front","ability_id":"spell:front","face_id":"front","event":"resolve","active_zone":"stack","trust_level":"trusted","coverage":["generated_oracle_ir","spell_resolution","fixed-optional-mana-payment","cr-121-drawing-a-card","predefined-role-token","cr-111-tokens","cr-115-targets"],"provenance":{"face_id":"front","source_span":{"end":298,"line":1,"start":0},"template_id":"composed-spell-effect-sequence-v1"},"capability_dependencies":["choice.affected_player.fixed_discard","effect.choice.optional_fixed_mana_payment","zone.change.destination_replacement","zone.draw.library_to_hand","attachment.aura.simple_object","continuous.attached.fixed_characteristics","life.change.effect","state_based.role_attachment.uniqueness","target.revalidate_resolution","token.creation.fixed_definition","token.creation.predefined_role","trigger.effect.fixed_event","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"effects":[{"count":2,"op":"draw","player":"$controller","private":true}],"op":"offer_optional_mana_payment","payment":{"amount":1,"kind":"discard","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$controller","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"requirements":null,"schema_version":2},"player":"$controller","schema_version":2},{"aura_target_ref":"$target.0","characteristics":{"ability_fragments":[{"kind":"enchant","value":{"controller_relation":"any","object_kind":"creature","schema_version":1}},{"kind":"static_component","value":{"schema_version":1,"semantic_key":"00807825-88e5-4b88-8527-a49f553a91be:static:front:n2:role:1"}},{"kind":"granted_triggered","value":{"ability_id":"trigger:front:n2:granted:token:2","event":"permanent.graveyard.self","label":"When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.","schema_version":1,"semantic_key":"00807825-88e5-4b88-8527-a49f553a91be:trigger:front:n2:granted:token:2"}}],"colors":[],"type_line":"Token Enchantment — Aura Role"},"controller":"$controller","name":"Wicked","op":"create_role_token","quantity":1}],"target_schema":{"categories":["permanent"],"controller_relation":"you","max":1,"min":0,"types_any":["creature"],"zones":["battlefield"]},"destination":"graveyard"},{"key":"00807825-88e5-4b88-8527-a49f553a91be:static:front:n2:role:1","ability_id":"static:front:n2:role:1","face_id":"front","event":"characteristics.evaluate","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","runtime_static_handler"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":298,"line":2,"start":51},"template_id":"continuous-attached-fixed-characteristics-v1"},"capability_dependencies":["continuous.attached.fixed_characteristics"],"handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],"base_power":null,"base_toughness":null,"color_operations":[],"power":1,"quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":1,"type_operations":[]},"schema_version":1}]},{"key":"00807825-88e5-4b88-8527-a49f553a91be:trigger:front:n2:granted:token:2","ability_id":"trigger:front:n2:granted:token:2","face_id":"front","event":"permanent.graveyard.self","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","granted_triggered_ability","cr-603-handling-triggered-abilities","fixed-typed-event-effect-trigger","trigger-event-normalized-zone-change","cr-119-life","cr-101-the-magic-golden-rules"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":298,"line":2,"start":51},"template_id":"fixed-typed-effect-source-graveyard-trigger-v1"},"capability_dependencies":["life.change.effect","trigger.effect.fixed_event","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"amount":1,"op":"lose_life_each_opponent"}]}]}}"#;
        for (fixture, root, children) in [(COURTIER, 0, 1), (MARK, 1, 2)] {
            let input: ProjectionInput = serde_json::from_str(fixture).unwrap();
            let projected = super::super::lower_card_record(&input.record, &input.program, 6);
            let card = projected.card.as_ref().unwrap_or_else(|| panic!("{:?}", projected.card_issue));
            let [token] = projected.derivatives.as_slice() else { panic!("expected exactly one Role"); };
            let creator = card.abilities.iter().find(|ability| ability.id == token.parent_ability).unwrap();
            assert_eq!(DerivativeAbilityKind::role_creator_address(creator, &token.id), Some((None, root)));
            let context = super::super::context::LoweringContext::new(&input.record, &input.program, 6);
            let proofs = role_derivative_sources(&input, card, &context, token).unwrap();
            assert_eq!(proofs.len(), children);
            assert!(proofs.iter().all(|proof| proof.line == 2 && proof.parent == creator.id));
            assert!(matches!(&creator.instructions[root],
                Operation::CreateRoleOnSource { .. } if root == 0) || matches!(&creator.instructions[root],
                Operation::CreateAttachedRoleToken { target: 0, .. } if root == 1));

            if root == 1 {
                let mut wrong_destination = input.clone();
                let authored = wrong_destination.program.abilities.iter_mut()
                    .find(|ability| ability.key == token.parent_ability).unwrap();
                assert_eq!(authored.destination.as_deref(), Some("graveyard"));
                authored.destination = Some("exile".into());
                assert!(!super::super::tokens::roles::has_optional_wicked_role(authored));
                assert!(super::super::lower_card_record(
                    &wrong_destination.record, &wrong_destination.program, 6,
                ).card.is_none());
            }

            let mut wrong = input.clone();
            let creator = wrong.program.abilities.iter_mut().find(|ability| ability.key == token.parent_ability).unwrap();
            if root == 0 {
                creator.effects[0]["aura_target_ref"] = json!("$event.entry_object");
            } else {
                creator.effects[0]["effects"][0]["count"] = json!(3);
            }
            assert!(super::super::lower_card_record(&wrong.record, &wrong.program, 6).card.is_none());
        }
    }

    #[test]
    fn captured_static_source_cases_issue_verified_receipts_and_reject_changed_bindings() {
        use artifacts::quantity::{OpponentCharacteristicMetric, QueryDomain};
        use artifacts::{CounterKind, EntryRule};

        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let captures = include_str!("project/static_source_cases.jsonl");
        let mut entries = Vec::new();
        for (index, line) in captures.lines().enumerate() {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(line).unwrap(),
                std::path::Path::new("static_source_cases.jsonl"), index + 1,
            ).unwrap();
            let entry = project_one_full(&input, metadata, &options);
            assert_eq!(entry.row.status, CardStatus::Lowered,
                "{}: {:?} {:?}", entry.row.name, entry.row.card_issue, entry.row.strict_issues);
            let card = entry.card.as_ref().unwrap();
            let issue = |card: &CardDefinition, rows: &[AbilityFinding]| {
                build_card_slots_for_projection(card, rows, &entry.metadata, 6)
            };
            let rows = &entry.row.findings;
            assert!(issue(card, rows).is_ok(), "{}", card.name);

            let mut wrong = card.clone();
            let mut forged = rows.clone();
            let row = match index {
                0 => {
                    let trigger = wrong.abilities.iter_mut().find(|ability|
                        matches!(ability.instructions.as_slice(), [Operation::CreatePromisedToken { .. }])).unwrap();
                    trigger.instructions.clear();
                    forged.iter_mut().find(|row| row.template_id.as_deref() == Some("gift-permanent-etb-conditional-v1"))
                }
                1 => {
                    wrong.abilities.iter_mut().find_map(|ability| ability.costs.as_mut())
                        .unwrap().conspire[0].instance_id = "front:conspire:line:3".into();
                    forged.iter_mut().find(|row| row.native_kind.as_deref() == Some("conspire_cost"))
                }
                2 => {
                    let ability = wrong.abilities.iter_mut().find(|ability|
                        matches!(ability.kind, AbilityKind::Entry { rule: EntryRule::ChooseColor })).unwrap();
                    ability.kind = AbilityKind::Entry { rule: EntryRule::Tapped };
                    forged.iter_mut().find(|row| row.template_id.as_deref() == Some("continuous-opponent-chosen-color-definition-v1"))
                }
                4 => {
                    let ability = wrong.abilities.iter_mut().find(|ability| matches!(ability.kind,
                        AbilityKind::Entry { rule: EntryRule::Counters { counter: CounterKind::Time, .. } })).unwrap();
                    ability.kind = AbilityKind::Entry { rule: EntryRule::Counters { counter: CounterKind::Time, amount: 2 } };
                    forged.iter_mut().find(|row| row.template_id.as_deref() == Some("fixed-self-tapped-counter-entry-v2"))
                }
                3 => {
                    let ability = wrong.abilities.iter_mut().find(|ability|
                        matches!(ability.kind, AbilityKind::StatDefinition { .. })).unwrap();
                    let AbilityKind::StatDefinition { definition } = &mut ability.kind else { unreachable!() };
                    definition.quantity.domain = QueryDomain::OpponentCharacteristicValue(OpponentCharacteristicMetric::LargestHand);
                    forged.iter_mut().find(|row| row.template_id.as_deref() == Some("continuous-query-life-power-toughness-definition-v1"))
                }
                5 => {
                    wrong.secondary_face.as_mut().unwrap().abilities.iter_mut().find(|ability|
                        matches!(ability.kind, AbilityKind::Spell)).unwrap().targets.clear();
                    forged.iter_mut().find(|row| row.handler_ids == ["ability.static.enchant.v1"])
                }
                _ => unreachable!(),
            }.unwrap();
            row.line = row.line.map(|line| line + 20);
            assert!(issue(&wrong, rows).is_err(), "altered native authority: {}", card.name);
            assert!(issue(card, &forged).is_err(), "altered source authority: {}", card.name);
            entries.push(entry);
        }
        assert_eq!(entries.len(), 6);
        let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    }

    #[test]
    fn station_projection_binds_checked_keyword_to_its_exact_symbol() {
        let mut input = ProjectionInput { record: CardRecord::default(), program: CardProgram::default() };
        input.record.oracle_text = "Station (Tap another creature.)
4+ | Other creatures have vigilance.
8+ | Flying, lifelink".into();
        let lines = printed_station_keyword_lines(&input, 6);
        assert_eq!(lines, BTreeMap::from([(3, (8, BTreeSet::from([Keyword::Flying, Keyword::Lifelink])))]));
        assert!(printed_station_keyword_lines(&input, 5).is_empty());
        input.record.oracle_text = "Station (Tap another creature.)
8+ | Flying, flying
0+ | Lifelink".into();
        assert!(printed_station_keyword_lines(&input, 6).is_empty());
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
    fn selected_copy_batch_cards_preserve_their_exact_declarations_in_the_verified_pack() {
        use _np_rules_native::game::artifacts::instruction::TokenCopyBatchSubjects;
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
        use serde_json::json;

        let id = "42000000-0000-0000-0000-000000000026";
        for (subjects, kind, version, price, x_units, schema, extra_caps) in [
            (TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies, "bounded_opposing_copies", 9,
                "{3}{R}", 0, json!({"categories":["permanent"],"controller_relation":"opponent",
                    "types_any":["creature"],"up_to":2,"zones":["battlefield"]}),
                &["activation.tap_untap_cost.haste","combat.attack.haste",
                    "continuous.resolution.fixed_keyword_zone_object","trigger.delayed.fixed_object_action",
                    "zone.move.fixed_public_set"][..]),
            (TokenCopyBatchSubjects::AnnouncedPermanentMulticopies, "announced_permanent_multicopies", 8,
                "{X}{X}{X}{G}{U}", 3, json!({"categories":["permanent"],"zones":["battlefield"],
                    "count_parameter":{"parameter":"x","schema_version":1,"selection":"exact"}}),
                &["target.cardinality.mana_announced_x","token.creation.announced_permanent_multicopy"][..]),
        ] {
            let record = CardRecord {
                oracle_id:id.into(), name:"Copy batch fixture".into(), layout:"normal".into(),
                colors: if x_units == 0 { vec!["R".into()] } else { vec!["G".into(), "U".into()] },
                color_identity: if x_units == 0 { vec!["R".into()] } else { vec!["G".into(), "U".into()] },
                type_line:"Sorcery".into(), mana_cost:Some(price.into()), commander_legal:true,
                ..Default::default()
            };
            let spell = AbilityIR {
                key:format!("{id}:spell:front"), ability_id:"spell:front".into(),
                face_id:Some("front".into()), event:"resolve".into(), active_zone:"stack".into(),
                destination:Some("graveyard".into()), trust_level:"trusted".into(),
                coverage:vec!["generated_oracle_ir".into(),"spell_resolution".into()],
                capability_dependencies:["target.revalidate_resolution",
                    "token.creation.current_battlefield_copy_batch","token.creation.fixed_copy"]
                    .into_iter().chain(extra_caps.iter().copied()).map(str::to_owned).collect(),
                effects:vec![json!({"op":"create_token_batch","controller":"$controller",
                    "copy_batch":{"kind":kind,"schema_version":version}})],
                target_schema:Some(schema.clone()), provenance:json!({"source_span":{"line":1}}),
                ..Default::default()
            };
            let mut program = CardProgram {
                oracle_id:id.into(), trust_level:"trusted".into(),
                faces:vec![FaceIR {
                    face_id:"front".into(), name:record.name.clone(), type_line:record.type_line.clone(),
                    mana_cost:record.mana_cost.clone(), ..Default::default()
                }],
                oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
                fingerprint:HEX64_A.into(), abilities:vec![spell], ..Default::default()
            };
            let lowered = lower_card_record(&record, &program, 6);
            assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
            let card = lowered.card.unwrap();
            let spell = card.spell_ability().unwrap();
            assert!(spell.targets.is_empty());
            assert_eq!(spell.target_groups, [subjects.announced_group().unwrap()]);
            assert_eq!(spell.costs.as_ref().map_or(0, |cost| cost.x_units), x_units);
            assert_eq!(spell.instructions, [artifacts::Operation::CreateTokenCopyBatch { subjects }]);
            let (bytes, _) = emit_verified_pack(
                vec![make_entry(card, lowered.findings, lowered.derivatives)], &sample_config(),
            ).unwrap();
            Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

            program.abilities[0].target_schema.as_mut().unwrap()["controller_relation"] = json!("you");
            assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
            program.abilities[0].target_schema = Some(schema);
            program.abilities[0].capability_dependencies.retain(|cap| cap != "target.revalidate_resolution");
            assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
        }
    }

    #[test]
    fn discover_treasure_difference_uses_the_committed_hit_before_and_after_restore() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer};
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let id = "42000000-0000-0000-0000-000000000020";
        let mut record = CardRecord {
            oracle_id:id.into(), name:"Discover fixture".into(), layout:"normal".into(),
            type_line:"Sorcery".into(), mana_cost:Some("{0}".into()),
            oracle_text:"Discover 10. If the discovered card's mana value is less than 10, create a number of tapped Treasure tokens equal to the difference.".into(),
            commander_legal:true, ..Default::default()
        };
        record.keywords = vec!["Discover".into()];
        let spell = AbilityIR {
            key:format!("{id}:spell:front"), ability_id:"spell:front".into(),
            face_id:Some("front".into()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:vec!["generated_oracle_ir".into(),"spell_resolution".into()],
            capability_dependencies:vec!["library.discover.controller".into(),"library.discover.tapped_treasure_difference".into()],
            effects:vec![serde_json::json!({"op":"discover","schema_version":2,"player":"$controller","amount":10})],
            provenance:serde_json::json!({"source_span":{"line":1}}),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id:id.into(), trust_level:"trusted".into(),
            faces:vec![FaceIR {
                face_id:"front".into(), name:record.name.clone(), type_line:record.type_line.clone(),
                mana_cost:record.mana_cost.clone(), oracle_text:record.oracle_text.clone(), ..Default::default()
            }],
            oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
            fingerprint:HEX64_A.into(), abilities:vec![spell], ..Default::default()
        };
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        assert_eq!(lowered.derivatives.len(), 1);
        let treasure = lowered.derivatives[0].id.clone();
        let hit_id = "42000000-0000-0000-0000-000000000021";
        let hit_spell = sample_implicit_spell(hit_id, "front");
        let mut hit = sample_card(hit_id, "Found creature fixture", vec![CardType::Creature],
            false, false, vec![hit_spell], vec![]);
        hit.mana_cost = Some(ManaCost {generic:2,colored:[1,0,0,0,0,0]});
        let (bytes, _) = emit_verified_pack(vec![
            make_entry(card.clone(), lowered.findings, lowered.derivatives),
            make_entry(hit.clone(), vec![], vec![]),
        ], &sample_config()).unwrap();
        let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());

        for has_hit in [false,true] {
            let (actor,opponent) = (SeatId(0),SeatId(1));
            let fc = |definition: &CardDefinition, zone| FixtureCard {
                definition:definition.id.clone(), owner:actor, controller:actor, zone, tapped:false, commander:false,
            };
            let mut cards = vec![fc(&card,Zone::Hand)];
            if has_hit { cards.push(fc(&hit,Zone::Library)); }
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id:format!("discover-difference-{has_hit}"), seed:4, first_player:actor, config:GameConfig::default(),
                players:[actor,opponent].into_iter().map(|seat| FixturePlayer {
                    label:format!("Seat {}",seat.0), life:40,
                }).collect(),
                cards,
            }).unwrap();
            let submit = |game: &mut Game, seat, filter:&dyn Fn(&Action)->bool, selection| {
                let decision=game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
                let offer=decision.offers.iter().find(|offer| filter(&offer.action)).unwrap();
                game.submit(&Command {
                    pilot:seat, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
                    selection,
                }).unwrap();
            };
            submit(&mut game, actor, &|action| matches!(action,Action::Cast{..}), Selection::default());
            submit(&mut game, actor, &|action| *action==Action::Pass, Selection::default());
            submit(&mut game, opponent, &|action| *action==Action::Pass, Selection::default());
            if has_hit {
                game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
                submit(&mut game, actor, &|action| *action==Action::Choose, Selection {
                    choices:vec![ChoiceInput {
                        slot:"discover_cast".into(),values:vec![ChoiceValue::Option{id:"hand".into()}],
                    }],
                });
            }
            let made:Vec<_>=game.trusted_state().battlefield().filter(|token| token.definition==treasure).collect();
            assert_eq!(made.len(), if has_hit {7} else {0});
            assert!(made.iter().all(|token| token.tapped && token.controller==actor));
            assert_eq!(game.trusted_state().objects_in(actor,Zone::Hand).len(), usize::from(has_hit));
            Game::restore(catalog.clone(),game.snapshot()).unwrap();
        }

        program.abilities[0].capability_dependencies.retain(|cap| cap != "library.discover.tapped_treasure_difference");
        let invalid = lower_card_record(&record, &program, 6);
        assert_eq!(invalid.status, CardStatus::BlockedNative);
        assert!(invalid.card.is_none());
    }

    #[test]
    fn source_preparation_emits_a_stock_pack_and_casts_the_paid_named_inset() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, Command, Selection, Viewer};

        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let id = "42000000-0000-0000-0000-000000000010";
        let front = FaceIR {
            face_id:"Landfall Scholar".into(), name:"Landfall Scholar".into(),
            oracle_text:"Whenever a land you control enters, this creature becomes prepared.".into(),
            type_line:"Creature — Human".into(), mana_cost:Some("{1}{G}".into()),
            colors:vec!["G".into()], power:Some("2".into()), toughness:Some("2".into()),
            ..Default::default()
        };
        let back = FaceIR {
            face_id:"Study".into(), name:"Study".into(),
            oracle_text:"You draw a card and gain 1 life.".into(),
            type_line:"Sorcery".into(), mana_cost:Some("{G}{U}".into()),
            colors:vec!["G".into(),"U".into()], ..Default::default()
        };
        let record = CardRecord {
            oracle_id:id.into(),
            name:format!("{} // {}", front.name, back.name),
            layout:"prepare".into(),
            color_identity:vec!["G".into(),"U".into()],
            keywords:vec!["Prepared".into()],
            faces:vec![front.clone(), back.clone()],
            commander_legal:true,
            ..Default::default()
        };
        let trigger = AbilityIR {
            key:format!("{id}:trigger:{}:n1", front.face_id),
            ability_id:format!("trigger:{}:n1", front.face_id),
            face_id:Some(front.face_id.clone()),
            event:"land.enter".into(),
            active_zone:"battlefield".into(),
            trust_level:"trusted".into(),
            coverage:["generated_oracle_ir","triggered_ability","current_ability_fragment_required",
                "fixed-typed-event-effect-trigger","trigger-event-normalized-zone-change","fixed-source-preparation"]
                .into_iter().map(str::to_owned).collect(),
            capability_dependencies:["card.preparation.source_result","trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change","trigger.placement.apnap"]
                .into_iter().map(str::to_owned).collect(),
            provenance:serde_json::json!({"source_span":{"line":1},"template_id":"fixed-typed-effect-controlled-land-entry-trigger-v1"}),
            event_condition:Some(serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"})),
            effects:vec![serde_json::json!({
                "op":"prepare_source","schema_version":1,
                "spell":{"colors":["G","U"],"face_id":"Study","mana_cost":"{G}{U}","mana_value":2.0,
                    "oracle_id":id,"schema_version":1,"type_line":"Sorcery"}
            })],
            ..Default::default()
        };
        let spell = AbilityIR {
            key:format!("{id}:spell:Study"), ability_id:"spell:Study".into(),
            face_id:Some(back.face_id.clone()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:["generated_oracle_ir","spell_resolution","fixed-controller-effect-sequence"]
                .into_iter().map(str::to_owned).collect(),
            capability_dependencies:["life.change.effect","resolution.effect_sequence.fixed_controller","zone.draw.library_to_hand"]
                .into_iter().map(str::to_owned).collect(),
            provenance:serde_json::json!({"source_span":{"line":1},"template_id":"fixed-controller-draw-effect-sequence-v1"}),
            effects:vec![
                serde_json::json!({"op":"draw","count":1,"player":"$controller","private":true}),
                serde_json::json!({"op":"life","delta":1,"player":"$controller"}),
            ],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id:id.into(), trust_level:"trusted".into(), faces:vec![front,back],
            oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
            fingerprint:HEX64_A.into(), abilities:vec![spell,trigger], ..Default::default()
        };
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let land = |id: &str, name: &str, color: ManaColor| {
            let mut ability = sample_tap_mana_ability(&format!("{id}:ability:ab1"));
            let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
            let mut bundle = [0; 6];
            bundle[color.index()] = 1;
            activation.result = ActivationResult::Mana(ManaOutput::FixedBundle(bundle));
            let finding = sample_finding(&ability.id, "front", Some(1), Some("activated"), vec![]);
            let mut land = sample_card(id, name, vec![CardType::Land], false, false, vec![ability], vec![]);
            land.color_identity = vec![color];
            (land, finding)
        };
        let (blue, blue_finding) = land("42000000-0000-0000-0000-000000000011", "Blue land fixture", ManaColor::Blue);
        let (green, green_finding) = land("42000000-0000-0000-0000-000000000012", "Green land fixture", ManaColor::Green);
        let prepared = make_entry(card.clone(), lowered.findings, lowered.derivatives);
        let (bytes, _) = emit_verified_pack(vec![
            prepared,
            make_entry(blue.clone(), vec![blue_finding], vec![]),
            make_entry(green.clone(), vec![green_finding], vec![]),
        ], &sample_config()).unwrap();
        let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());
        let (actor, opponent) = (SeatId(0), SeatId(1));
        let fixture_card = |def: &CardDefinition, zone| FixtureCard {
            definition: def.id.clone(), owner: actor, controller: actor, zone, tapped: false, commander: false,
        };
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "verified-prepare-source".into(), seed: 9, first_player: actor, config: GameConfig::default(),
            players: [actor, opponent].into_iter().map(|seat| FixturePlayer {
                label: format!("Seat {}", seat.0), life: 40,
            }).collect(),
            cards: vec![
                fixture_card(&card, Zone::Battlefield), fixture_card(&blue, Zone::Battlefield),
                fixture_card(&green, Zone::Hand), fixture_card(&blue, Zone::Library),
            ],
        }).unwrap();
        let carrier = game.trusted_state().battlefield().find(|obj| obj.definition == card.id).unwrap().reference();
        let inset = card.secondary_face.as_ref().unwrap().abilities[0].id.clone();
        let is_inset = |action: &Action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset);
        let issue = |game: &Game, seat: SeatId, filter: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| filter(&offer.action))?;
            Some(Command {
                pilot: seat, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection::default(),
            })
        };
        assert!(issue(&game, actor, &is_inset).is_none());
        let land = issue(&game, actor, &|action| matches!(action, Action::PlayLand { .. })).unwrap();
        game.submit(&land).unwrap();
        let pass_round = |game: &mut Game| {
            for _ in [actor, opponent] {
                let seat = game.decision_owner().unwrap();
                let command = issue(game, seat, &|action| *action == Action::Pass).unwrap();
                game.submit(&command).unwrap();
            }
        };
        pass_round(&mut game);
        assert!(game.trusted_state().object(carrier).unwrap().is_prepared());
        let cast = issue(&game, actor, &is_inset).unwrap();
        game.submit(&cast).unwrap();
        assert!(!game.trusted_state().object(carrier).unwrap().is_prepared());
        assert_eq!(game.trusted_state().battlefield().filter(|obj| obj.tapped).count(), 2);
        let mut reopened = Game::restore(catalog, game.snapshot()).unwrap();
        pass_round(&mut reopened);
        assert_eq!(reopened.trusted_state().player(actor).unwrap().life, 41);
        assert_eq!(reopened.trusted_state().objects_in(actor, Zone::Hand).len(), 1);
        assert_eq!(reopened.trusted_state().object(carrier).unwrap().zone, Zone::Battlefield);
        assert!(issue(&reopened, actor, &is_inset).is_none());

        let mut wrong = program;
        let source = wrong.abilities.iter_mut().find(|ability|
            ability.has_capability("card.preparation.source_result")).unwrap();
        source.effects[0]["spell"]["face_id"] = serde_json::json!("Foreign inset");
        let rejected = lower_card_record(&record, &wrong, 6);
        assert_eq!(rejected.status, CardStatus::BlockedNative);
        assert!(rejected.card.is_none());
    }

    #[test]
    fn verified_evoke_pack_binds_both_prices_and_replays_the_entry_trigger() {
        use std::sync::Arc;
        use _np_rules_native::game::Game;
        use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
        use _np_rules_native::game::artifacts::{CastPermission, TriggerEvent, cast_permissions::evoke_entry_subscription};
        use _np_rules_native::game::scheduler::StackKind;
        use _np_rules_native::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};
        use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer};

        let id = "5365cf1d-a256-43fd-a141-02585cd96133";
        let key = format!("{id}:static:front:n2");
        let zero = ManaCost { generic: 0, colored: [0; 6] };
        for hand_exile in [false, true] {
            let mut finding = sample_finding(&key, "front", Some(2), Some("cast_permission"), vec![]);
            finding.ability_id = "static:front:n2".into();
            finding.event = "cast.cost".into();
            finding.active_zone = "stack".into();
            finding.native_ops = vec!["sacrifice_source_by_current_controller".into()];
            finding.capabilities = vec!["casting.evoke.fixed_mana".into()];
            let (permission, composition) = if hand_exile {
                finding.template_id = Some("fixed-hand-exile-evoke-v1".into());
                finding.handler_ids = vec!["casting.evoke.fixed-hand-exile.v1".into()];
                finding.capabilities.splice(0..0, [
                    "casting.additional_cost.zone_change.fixed_exile".into(),
                    "casting.evoke.fixed_hand_exile".into(),
                ]);
                (CastPermission::EvokeHandExile { mana: zero, exile_hand_color: ManaColor::White },
                    "evoke_hand_exile_entry")
            } else {
                finding.template_id = Some("fixed-mana-evoke-v2".into());
                finding.handler_ids = vec!["casting.evoke.fixed-mana.v1".into()];
                (CastPermission::Evoke { mana: zero, extended_mana: None }, "evoke_mana_entry")
            };
            let spell = sample_implicit_spell(id, "front");
            let parent = AbilityDefinition {
                id: key.clone(), kind: AbilityKind::CastPermission { permission }, ..spell.clone()
            };
            let entry = AbilityDefinition {
                id: format!("{key}:evoke-entry"),
                kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(evoke_entry_subscription()) },
                instructions: vec![Operation::SacrificeSourceByCurrentController], ..spell.clone()
            };
            let card = sample_card(id, "Evoke witness", vec![CardType::Creature], false, false,
                vec![spell, parent, entry], vec![]);
            let emit = |finding| emit_verified_pack(
                vec![make_entry(card.clone(), vec![finding], vec![])], &sample_config(),
            );
            let (bytes, _) = emit(finding.clone()).unwrap();
            let wire: Value = serde_json::from_slice(&bytes).unwrap();
            let source = &wire["source_slots"]["cards"][0];
            assert_eq!(source["implicit_permanent_spell"], true);
            assert_eq!(source["slots"].as_array().unwrap().len(), 1);
            assert_eq!(source["slots"][0]["representation"]["composition"], composition);
            let mut forged = finding;
            forged.handler_ids = vec!["casting.cost.offering.v1".into()];
            assert!(emit(forged).is_err());

            let catalog = Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());
            let alice = SeatId(0);
            let bob = SeatId(1);
            let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
                game_id: format!("verified-evoke-{hand_exile}"), seed: 42, first_player: alice,
                config: GameConfig::default(),
                players: [alice, bob].into_iter().map(|seat| FixturePlayer {
                    label: format!("Seat {}", seat.0), life: 40,
                }).collect(),
                cards: (0..if hand_exile { 2 } else { 1 }).map(|_| FixtureCard {
                    definition: id.into(), owner: alice, controller: alice, zone: Zone::Hand,
                    tapped: false, commander: false,
                }).collect(),
            }).unwrap();
            let decision = game.observe(Viewer::Seat(alice)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer|
                offered_cast_route(offer) == Some(OfferedCastRoute::Evoke)).unwrap();
            let Action::Cast { source, .. } = &offer.action else { panic!("missing Evoke source") };
            let mut selection = Selection::default();
            if hand_exile {
                let slot = offer.choices.iter().find(|slot|
                    matches!(slot.options.as_slice(), [ChoiceValue::CostObject { .. }])).unwrap();
                selection.choices.push(ChoiceInput { slot: slot.id.clone(), values: slot.options.clone() });
            }
            game.submit(&Command {
                pilot: alice, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection,
            }).unwrap();
            let pass = |game: &mut Game, seat| {
                let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
                let offer = decision.offers.iter().find(|offer| offer.action == Action::Pass).unwrap();
                game.submit(&Command {
                    pilot: seat, expected_revision: decision.revision, decision_id: decision.id,
                    offer_id: offer.id, selection: Selection::default(),
                }).unwrap();
            };
            pass(&mut game, alice);
            pass(&mut game, bob);
            let state = game.trusted_state();
            let [trigger] = _np_rules_native::game::scheduler::stack(state) else {
                panic!("Evoke must leave its own stack trigger");
            };
            assert_eq!(trigger.object.kind, StackKind::TriggeredAbility);
            assert_eq!(state.card(source.id).unwrap().zone, Zone::Battlefield);
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            pass(&mut restored, alice);
            pass(&mut restored, bob);
            assert_eq!(restored.trusted_state().card(source.id).unwrap().zone, Zone::Graveyard);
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
    fn projection_binds_tapped_depletion_entry_and_its_paid_mana_sibling() {
        use artifacts::activation_requirements::{ManaAftermath, SourceCounterCost};
        use artifacts::entry::EntryRule;
        use artifacts::CounterKind;
        let id = "b596738f-b4a2-4fe3-a7be-f83e8ec931d4";
        let key = format!("{id}:static:front:n1");
        let mana_key = format!("{id}:ability:ab2");
        let mut entry = sample_finding(&key, "front", Some(1), Some("entry"), vec![]);
        entry.ability_id = "static:front:n1".into();
        entry.event = "zone.change".into();
        entry.active_zone = "all".into();
        entry.template_id = Some("fixed-self-tapped-counter-entry-v2".into());
        entry.capabilities = ["counter.placement.quantity_replacement",
            "counter.producer.fixed_self_entry", "zone.entry.tapped_state"]
            .into_iter().map(str::to_owned).collect();
        entry.handler_ids = vec!["replacement.zone.self-tapped-counter-entry.v2".into()];
        let mut mana = sample_finding(&mana_key, "front", Some(2), Some("activated"), vec![]);
        mana.ability_id = "ability:ab2".into();
        mana.event = "activate".into();
        mana.template_id = Some("activated-mana-fixed-result-v2".into());
        mana.handler_ids = vec!["ability.activated.mana.fixed-result.v2".into(), "activation.catalog.pinned.v1".into()];
        mana.capabilities = ["activation.source_counter_removal.fixed",
            "mana.activated.counter_depletion_result", "mana.activated.fixed_output",
            "mana.activated.fixed_result", "mana.activated.restricted_fixed_output"]
            .into_iter().map(str::to_owned).collect();
        let child = |suffix, rule| {
            let mut ability = sample_implicit_spell(id, "front");
            ability.id = format!("{key}:{suffix}");
            ability.kind = AbilityKind::Entry { rule };
            ability
        };
        let mut activated = sample_tap_mana_ability(&mana_key);
        let AbilityKind::Activated { activation } = &mut activated.kind else { unreachable!() };
        activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 2, 0]));
        activation.requirements.source_counter = Some(SourceCounterCost {
            counter: CounterKind::Depletion, amount: 1, any_kind: false,
        });
        activation.requirements.mana_aftermath =
            Some(ManaAftermath::SacrificeWhenCounterEmpty(CounterKind::Depletion));
        let card = sample_card(id, "Depletion fixture", vec![CardType::Land], false, false,
            vec![child("tapped", EntryRule::Tapped), child("counters", EntryRule::Counters {
                counter: CounterKind::Depletion, amount: 2,
            }), activated], vec![]);
        let rows = vec![mana, entry];
        let check = |card: &CardDefinition, findings: &[AbilityFinding]| {
            build_card_slots_for_projection(card, findings, &sample_metadata(), 6)
        };
        for color in &ManaColor::ALL[..5] {
            let mut colored = card.clone();
            let AbilityKind::Activated { activation } = &mut colored.abilities[2].kind
                else { unreachable!() };
            let mut bundle = [0; 6];
            bundle[color.index()] = 2;
            activation.result = ActivationResult::Mana(ManaOutput::FixedBundle(bundle));
            assert!(check(&colored, &rows).is_ok());
        }
        assert!(check(&card, &rows[1..]).is_err());
        let mut wrong = rows.clone();
        wrong[0].line = Some(3);
        assert!(check(&card, &wrong).is_err());
        let mut wrong = card.clone();
        wrong.abilities[1].kind = AbilityKind::Entry { rule: EntryRule::Counters {
            counter: CounterKind::Depletion, amount: 3,
        }};
        assert!(check(&wrong, &rows).is_err());
        let mut wrong = card.clone();
        wrong.abilities[2] = sample_tap_mana_ability(&mana_key);
        assert!(check(&wrong, &rows).is_err());
        let mut wrong = card;
        wrong.abilities[0].id = format!("{key}:elsewhere:tapped");
        assert!(check(&wrong, &rows).is_err());
    }

    #[test]
    fn projection_life_total_definition_requires_both_axes_of_one_printed_line() {
        use artifacts::{DefinedStat, EffectiveStat};
        use artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        let id = "b596738f-b4a2-4fe3-a7be-f83e8ec931d5";
        let key = format!("{id}:static:front:n1");
        let mut finding = sample_finding(&key, "front", Some(1), Some("stat_definition"), vec![]);
        finding.ability_id = "static:front:n1".into();
        finding.event = "continuous".into();
        finding.active_zone = "all".into();
        finding.template_id = Some("continuous-query-life-power-toughness-definition-v1".into());
        finding.capabilities = ["continuous.characteristics.query_power_toughness_definition",
            "quantity_expression.current_player_value"].into_iter().map(str::to_owned).collect();
        finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];
        let axis = |suffix, characteristic| {
            let mut ability = sample_implicit_spell(id, "front");
            ability.id = format!("{key}:{suffix}");
            ability.kind = AbilityKind::StatDefinition { definition: DefinedStat {
                characteristic,
                quantity: QueryQuantity { domain: QueryDomain::ControllerLifeTotal,
                    predicate: Default::default(), reduction: QueryReduction::Count },
                offset: 0,
            }};
            ability
        };
        let mut card = sample_card(id, "Life statistic fixture", vec![CardType::Creature], false, false,
            vec![axis("power", EffectiveStat::Power), axis("toughness", EffectiveStat::Toughness)], vec![]);
        card.power = None;
        card.toughness = None;
        let check = |card: &CardDefinition, finding: &AbilityFinding| {
            build_card_slots_for_projection(card, std::slice::from_ref(finding), &sample_metadata(), 6)
        };
        assert!(check(&card, &finding).is_ok());
        let mut wrong = finding.clone();
        wrong.capabilities.pop();
        assert!(check(&card, &wrong).is_err());
        let mut wrong = card.clone();
        let AbilityKind::StatDefinition { definition } = &mut wrong.abilities[1].kind else { unreachable!() };
        definition.quantity.domain = QueryDomain::ControllerHandCount;
        assert!(check(&wrong, &finding).is_err());
        let mut wrong = card.clone();
        let AbilityKind::StatDefinition { definition } = &mut wrong.abilities[0].kind else { unreachable!() };
        definition.characteristic = EffectiveStat::Toughness;
        assert!(check(&wrong, &finding).is_err());
        card.abilities.pop();
        assert!(check(&card, &finding).is_err());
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
            sticker_sheet: None,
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
            sticker_sheet: None,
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
    fn sticker_sheet_projection_preserves_printed_prices_but_never_creates_pack_card() {
        let text = "{TK}{TK} — Flying\n{TK}{TK}{TK} — When this enters, you get {TK}.\n{TK}{TK} — 1/4\n{TK}{TK}{TK}{TK} — 6/5";
        let input = sticker_projection_input(text);
        let options = ProjectionOptions {
            schema_version: 6,
            profile: CapabilityProfile::CommanderReview,
            threads: 1,
        };
        let projection = project_one_full(&input, ProgramMetadata::default(), &options);
        assert_eq!(projection.row.status, CardStatus::BlockedNative);
        assert_eq!(projection.row.oracle_id, input.record.oracle_id);
        assert!(projection.row.definition_sha256.is_none());
        assert!(projection.card.is_none());
        assert!(projection.derivatives.is_empty());

        let sheet = projection.row.sticker_sheet.as_ref().unwrap();
        assert_eq!(sheet.ability_slots[0].tickets.get(), 2);
        assert_eq!(sheet.ability_slots[1].tickets.get(), 3);
        assert_eq!(sheet.ability_slots[1].rules_text, "When this enters, you get {TK}.");
        assert_eq!(sheet.power_toughness_slots[1].tickets.get(), 4);
        assert_eq!(sheet.power_toughness_slots[1].power, 6);
        assert_eq!(sheet.power_toughness_slots[1].toughness, 5);

        assert_eq!(project_sticker_sheet(&input, 5).unwrap(), None);
        let wire = serde_json::to_vec(&projection.row).unwrap();
        assert_eq!(serde_json::from_slice::<ProjectedCardRow>(&wire).unwrap(), projection.row);
    }

    #[test]
    fn sticker_sheet_projection_rejects_malformed_or_unbound_printed_sources() {
        let text = "{TK} — Flying\n{TK} — Haste\n{TK} — 1/4\n{TK} — 6/5";
        for invalid in [
            text.replace("{TK}", "{T}"),
            text.replace(" — ", " - "),
            text.replace("Flying", "3/3"),
            text.replace("Flying", "65536/3"),
            text.replace("1/4", "Reach"),
            text.replace("6/5", "65536/5"),
            format!("{text}\n{{TK}} — 8/8"),
        ] {
            assert!(project_sticker_sheet(&sticker_projection_input(&invalid), 6).is_err());
        }
        let mut input = sticker_projection_input(text);
        input.program.faces[0].oracle_text.push(' ');
        assert!(project_sticker_sheet(&input, 6).is_err());

        let mut input = sticker_projection_input(text);
        input.program.faces[0].oracle_text_hash = Some("0".repeat(64));
        input.program.oracle_source_hash = "0".repeat(64);
        assert!(project_sticker_sheet(&input, 6).is_err());

        let mut input = sticker_projection_input(text);
        input.program.abilities.push(super::super::input::AbilityIR::default());
        assert!(project_sticker_sheet(&input, 6).is_err());

        let mut input = sticker_projection_input(text);
        input.record.type_line = "Artifact — Stickers".into();
        assert_eq!(project_sticker_sheet(&input, 6).unwrap(), None);
    }

    fn sticker_projection_input(text: &str) -> ProjectionInput {
        let oracle_text_hash = digest(&SHA256, text.as_bytes()).as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".into(),
            name: "Sample Sticker Sheet".into(),
            type_line: "Stickers".into(),
            layout: "normal".into(),
            oracle_text: text.into(),
            commander_legal: true,
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![super::super::input::FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                type_line: record.type_line.clone(),
                oracle_text: record.oracle_text.clone(),
                oracle_text_hash: Some(oracle_text_hash.clone()),
                ..super::super::input::FaceIR::default()
            }],
            oracle_source_hash: oracle_text_hash,
            trust_level: "trusted".into(),
            ..CardProgram::default()
        };
        ProjectionInput { record, program }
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

    #[test]
    fn equip_projection_emits_independent_printed_and_native_slots_on_named_faces() {
        use _np_rules_native::game::artifacts::{
            CardFaceDefinition, CardLayout, ControllerRelation, ObjectPredicate, TargetRequirement,
        };
        use _np_rules_native::game::state::Zone;
        let id = "00000000-0000-0000-0000-000000000041";
        let front = "A Fixture: Equipment";
        let back = "A Distinct Equipment";
        let equip = |face: &str, line| {
            let key = format!("{id}:catalog:{face}:ability:ab{line}");
            let mut ability = sample_tap_mana_ability(&key);
            let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
            activation.cost.tap_source = false;
            activation.cost.mana.generic = line;
            activation.timing = ActivationTiming::Sorcery;
            activation.result = ActivationResult::Stack;
            ability.targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature], ..Default::default()
            }}];
            ability.instructions = vec![Operation::AttachSource { target: 0 }];
            let mut catalog = sample_finding(&key, face, None, Some("activated"), vec![]);
            catalog.ability_id = format!("ability:catalog:{face}:ab{line}");
            catalog.event = "activate".into();
            catalog.template_id = Some("activated-ability-catalog-v1".into());
            catalog.native_ops.push("attach_source".into());
            catalog.handler_ids.push("activation.catalog.pinned.v1".into());
            let source_id = format!("static:{face}:n{line}");
            let mut printed = sample_finding(&format!("{id}:{source_id}"), face, Some(u32::from(line)), None, vec![]);
            printed.ability_id = source_id;
            printed.event = "continuous".into();
            printed.template_id = Some("printed-keyword-list-v1".into());
            printed.capabilities.push("attachment.equip.fixed_mana".into());
            (ability, catalog, printed)
        };
        let (front_equip, front_catalog, front_line) = equip(front, 2);
        let (back_equip, back_catalog, back_line) = equip(back, 3);
        let mut card = sample_card(id, &format!("{front} // {back}"), vec![CardType::Artifact], false, false,
            vec![sample_implicit_spell(id, front), front_equip], vec![]);
        card.layout = CardLayout::Transform;
        card.subtypes.push("equipment".into());
        card.secondary_face = Some(CardFaceDefinition {
            face_id: back.into(), name: back.into(), card_types: vec![CardType::Artifact],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec!["equipment".into()],
            power: None, toughness: None, loyalty: None, defense: None, keywords: vec![], colors: vec![],
            mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![back_equip],
        });
        let emit = |findings| emit_verified_pack(vec![make_entry(card.clone(), findings, vec![])], &sample_config());
        let findings = vec![back_line, front_catalog, back_catalog, front_line];
        let (bytes, _) = emit(findings.clone()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let raw: Value = serde_json::from_slice(&bytes).unwrap();
        let slots = raw["source_slots"]["cards"][0]["slots"].as_array().unwrap();
        for face in [front, back] {
            let own: Vec<_> = slots.iter().filter(|slot| slot["face_id"] == face).collect();
            assert_eq!(own.len(), 2);
            assert_eq!(own.iter().filter(|slot| slot["representation"]["equip"] == true).count(), 1);
        }
        let mut misplaced = findings.clone();
        misplaced[0].face_id = Some(front.into());
        assert!(emit(misplaced).is_err());
        let mut wrong_line = findings.clone();
        wrong_line[0].line = Some(2);
        assert!(emit(wrong_line).is_err());
        assert!(emit(findings[1..].to_vec()).is_err());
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
    fn siege_pack_binds_defense_and_reverse_spell_to_the_intrinsic_trigger() {
        use artifacts::{CardFaceDefinition, CardLayout, CardType, CounterKind, EntryRule, ObjectPredicate, TriggerEvent};
        use artifacts::entry::IntrinsicCounterType;
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
        use _np_rules_native::game::state::Zone;
        use serde_json::json;

        let id = "00000000-0000-4000-8000-000000000181";
        let (front, reverse) = ("Rampart", "Lookout");
        let defense_id = format!("{id}:static:{front}:intrinsic-entry-defense");
        let trigger_id = format!("{id}:trigger:{front}:intrinsic-siege-defeat");
        let reverse_spell_id = format!("{id}:spell:{reverse}");
        let mut defense = sample_implicit_spell(id, front);
        defense.id = defense_id.clone();
        defense.kind = AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            amount: 3, counter: CounterKind::Defense, required_type: Some(IntrinsicCounterType::Battle),
        }};
        let mut defeat = sample_implicit_spell(id, front);
        defeat.id = trigger_id.clone();
        defeat.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::CounterRemoved {
                owner_only: false,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                counter: Some("defense".into()), last_only: true, exile_source: false,
            },
        })};
        defeat.instructions = vec![Operation::SiegeDefeatCast];
        let mut card = sample_card(id, "Rampart // Lookout", vec![CardType::Battle], false, false,
            vec![sample_implicit_spell(id, front), defense, defeat], vec![]);
        card.layout = CardLayout::Transform;
        card.subtypes = vec!["siege".into()];
        card.secondary_face = Some(CardFaceDefinition {
            face_id: reverse.into(), name: reverse.into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec!["soldier".into()],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None, keywords: vec![],
            colors: vec![artifacts::ManaColor::White], mana_cost: None, aura_enchant: None,
            saga_final_chapter: None, abilities: vec![sample_implicit_spell(id, reverse)],
        });
        let mut source = sample_finding(&defense_id, front, Some(1), Some("entry"), vec![]);
        source.ability_id = format!("static:{front}:intrinsic-entry-defense");
        source.event = "intrinsic_entry".into();
        source.active_zone = "all".into();
        source.template_id = Some("intrinsic_entry_counter".into());
        source.capabilities = vec!["counter.producer.intrinsic_entry".into()];
        let input: ProjectionInput = serde_json::from_value(json!({
            "record":{"oracle_id":id,"name":"Rampart // Lookout","layout":"transform","faces":[
                {"name":front,"type_line":"Battle — Siege","defense":"3","mana_cost":"{1}{W}"},
                {"name":reverse,"type_line":"Creature — Soldier","mana_cost":""}
            ]},
            "program":{"oracle_id":id,"faces":[
                {"face_id":reverse,"name":reverse,"type_line":"Creature — Soldier"},
                {"face_id":front,"name":front,"type_line":"Battle — Siege"}
            ]}
        })).unwrap();
        let proof = siege::printed_source(&input, 6).unwrap();
        let emit = |card, proof| {
            let mut entry = make_entry(card, vec![source.clone()], vec![]);
            entry.metadata.printed_siege = proof;
            emit_verified_pack(vec![entry], &sample_config())
        };
        let (bytes, _) = emit(card.clone(), Some(proof.clone())).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        let index = raw["source_slots"]["cards"][0]["slots"].as_array().unwrap().iter()
            .position(|slot| slot["key"] == trigger_id).unwrap();
        let slot = &raw["source_slots"]["cards"][0]["slots"][index];
        assert_eq!(slot["face_id"], front);
        assert!(slot["source_line"].is_null());
        assert_eq!(slot["representation"]["kind"], "intrinsic_siege_defeat");
        assert_eq!(slot["representation"]["defense_entry"], defense_id);
        assert_eq!(slot["representation"]["reverse_spell"], reverse_spell_id);
        for (field, replacement) in [
            ("printed_defense", json!(4)),
            ("reverse_spell", json!(format!("{id}:spell:{front}"))),
            ("defense_entry", json!(trigger_id)),
        ] {
            let mut wire = raw.clone();
            wire["source_slots"]["cards"][0]["slots"][index]["representation"][field] = replacement;
            let checksum = projection::canonical_json_sha256(&wire["source_slots"], "receipt_sha256").unwrap();
            wire["source_slots"]["receipt_sha256"] = json!(checksum);
            // Keep the envelope intact so the mutated proof reaches the slot verifier.
            wire["fingerprint"] = json!(projection::canonical_json_sha256(&wire, "fingerprint").unwrap());
            let bytes = serde_json::to_vec(&wire).unwrap();
            let rejected = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
                .err().expect("malformed Siege proof must be denied");
            assert!(rejected.to_string().contains("Siege defeat differs"), "{rejected}");
        }
        assert!(emit(card.clone(), None).is_err());
        let mut changed_defense = card.clone();
        let AbilityKind::Entry { rule: EntryRule::IntrinsicCounter { amount, .. } }
            = &mut changed_defense.abilities[1].kind else { panic!("missing defense rule"); };
        *amount = 4;
        assert!(emit(changed_defense, Some(proof.clone())).is_err());
        let mut swapped = proof.clone();
        std::mem::swap(&mut swapped.front, &mut swapped.reverse);
        assert!(emit(card.clone(), Some(swapped)).is_err());
        let mut priced = card.clone();
        priced.secondary_face.as_mut().unwrap().mana_cost = card.mana_cost;
        assert!(emit(priced, Some(proof.clone())).is_err());
        card.secondary_face.as_mut().unwrap().abilities[0].instructions.push(Operation::Draw { amount: 1 });
        assert!(emit(card, Some(proof)).is_err());
    }

    #[test]
    fn modal_permanent_back_spell_emits_an_exact_synthetic_slot() {
        use artifacts::{CardFaceDefinition, CardLayout};
        let id = "00000000-0000-0000-0000-000000000061";
        let (front, back) = ("Craft", "Tool");
        let mut card = sample_card(
            id, "Craft // Tool", vec![CardType::Artifact], false, false,
            vec![sample_implicit_spell(id, front)], vec![],
        );
        card.layout = CardLayout::ModalDfc;
        card.secondary_face = Some(CardFaceDefinition {
            face_id: back.into(), name: back.into(), card_types: vec![CardType::Artifact],
            legendary: false, basic: false, snow: false, world: false,
            subtypes: vec![], power: None, toughness: None, loyalty: None, defense: None,
            keywords: vec![], colors: vec![], mana_cost: card.mana_cost, aura_enchant: None,
            saga_final_chapter: None, abilities: vec![sample_implicit_spell(id, back)],
        });
        let emit = |card| emit_verified_pack(vec![make_entry(card, vec![], vec![])], &sample_config());
        let (bytes, _) = emit(card.clone()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        let slot = &raw["source_slots"]["cards"][0]["slots"][0];
        assert_eq!(slot["face_id"], back);
        assert_eq!(slot["key"], format!("{id}:spell:{back}"));
        assert_eq!(slot["representation"]["kind"], "secondary_permanent_spell");
        assert!(slot["source_line"].is_null());

        let mut alias = card.clone();
        alias.secondary_face.as_mut().unwrap().abilities[0].id = format!("{id}:spell:Foreign");
        assert!(emit(alias).is_err());
        let mut extra = card.clone();
        extra.secondary_face.as_mut().unwrap().abilities[0].instructions.push(Operation::Draw { amount: 1 });
        assert!(emit(extra).is_err());
        card.layout = CardLayout::Transform;
        assert!(emit(card).is_err());
    }

    #[test]
    fn modal_primary_spell_grant_binds_its_exact_life_and_owner_return() {
        use artifacts::{CardFaceDefinition, CardLayout, GrantedAbility, ObjectPredicate, TargetRequirement, TriggerEvent};
        use artifacts::quantity::AmountExpr;
        use artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use _np_rules_native::game::layers::Modifier;
        use _np_rules_native::game::state::Zone;

        let id = "00000000-0000-0000-0000-000000000062";
        let (front, back) = ("Return", "Shore");
        let local = "trigger:Return:n1:granted";
        let event = "permanent.graveyard.self";
        let mut parent = sample_implicit_spell(id, front);
        let body = AbilityDefinition {
            id: local.into(),
            kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) },
            instructions: vec![Operation::ReturnDeathArrivalTappedToOwner],
            ..parent.clone()
        };
        parent.targets.push(TargetRequirement::Creature);
        parent.instructions = vec![
            Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Fixed(2), losers: RecipientRef::Controller, gain: CompanionGain::None,
            }},
            Operation::ModifyTarget {
                target: 0, condition: None,
                modifier: Modifier {
                    granted_abilities: vec![GrantedAbility::Triggered {
                        ability_id: local.into(), event: event.into(),
                        label: "Return when this creature dies".into(), body: Some(Box::new(body)),
                    }],
                    ..Default::default()
                },
            },
        ];
        let mut parent_slot = sample_finding(&parent.id, front, Some(1), Some("spell"), vec![]);
        parent_slot.event = "resolve".into();
        parent_slot.active_zone = "stack".into();
        parent_slot.ability_id = format!("spell:{front}");
        let mut grant = sample_finding(&format!("{id}:{local}"), front, Some(1), Some("spell_granted_triggered"), vec![]);
        grant.event = event.into();
        grant.ability_id = local.into();
        let mana = sample_tap_mana_ability(&format!("{id}:ability:ab1"));
        let mut land_slot = sample_finding(&mana.id, back, Some(1), Some("activated"), vec![]);
        land_slot.ability_id = "ability:ab1".into();
        land_slot.event = "activate".into();

        let mut card = sample_card(
            id, "Return // Shore", vec![CardType::Instant], false, false, vec![parent], vec![],
        );
        card.layout = CardLayout::ModalDfc;
        card.secondary_face = Some(CardFaceDefinition {
            face_id: back.into(), name: back.into(), card_types: vec![CardType::Land],
            legendary: false, basic: false, snow: false, world: false,
            subtypes: vec![], power: None, toughness: None, loyalty: None, defense: None,
            keywords: vec![], colors: vec![], mana_cost: None, aura_enchant: None,
            saga_final_chapter: None, abilities: vec![mana],
        });
        let rows = vec![parent_slot, grant, land_slot];
        let verify = |card: &CardDefinition, rows: &[AbilityFinding]| {
            build_card_slots_for_projection(card, rows, &sample_metadata(), 6)
        };
        assert!(verify(&card, &rows).is_ok());
        let mut foreign = rows.clone();
        foreign[1].face_id = Some(back.into());
        assert!(verify(&card, &foreign).is_err());
        let mut line = rows.clone();
        line[1].line = Some(2);
        assert!(verify(&card, &line).is_err());
        assert!(verify(&card, &[rows[0].clone(), rows[2].clone()]).is_err());
        card.abilities[0].instructions.swap(0, 1);
        assert!(verify(&card, &rows).is_err());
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
    fn miracle_projector_emits_reveal_and_paid_trigger_as_distinct_bound_slots() {
        use super::super::miracle::{CAST, REVEAL};
        use _np_rules_native::game::artifacts::{AbilityKind, CastPermission, ManaCost};
        let id = "3db95f82-fa08-4c98-91c0-e97c9399f84b";
        let spell = sample_implicit_spell(id, "front");
        let mut trigger = spell.clone();
        trigger.id = format!("{id}:trigger:front:n2");
        trigger.kind = AbilityKind::CastPermission { permission: CastPermission::Miracle {
            mana: ManaCost { generic: 0, colored: [1, 0, 0, 0, 0, 0] }, x_units: 0,
        } };
        let card = sample_card(id, "Miracle proof fixture", vec![CardType::Sorcery], false, false,
            vec![spell.clone(), trigger.clone()], vec![]);
        let mut reveal = sample_finding(&format!("{id}:static:front:n2"), "front", Some(2), None, vec![]);
        reveal.ability_id = "static:front:n2".into();
        reveal.template_id = Some("miracle-fixed-mana-reveal-v1".into());
        reveal.event = REVEAL.into();
        reveal.active_zone = "all".into();
        reveal.handler_ids = vec!["action.draw.miracle-reveal.v1".into()];
        reveal.capabilities = [
            "casting.miracle.fixed_mana", "trigger.placement.apnap",
            "zone.draw.library_to_hand", "zone.draw.reveal_as_drawn",
        ].into_iter().map(str::to_owned).collect();
        let mut cast = sample_finding(&trigger.id, "front", Some(2), Some("cast_permission"), vec![]);
        cast.ability_id = "trigger:front:n2".into();
        cast.template_id = Some("miracle-linked-cast-trigger-v1".into());
        cast.event = CAST.into();
        cast.active_zone = "hand".into();
        cast.handler_ids = vec!["casting.miracle.trigger.v1".into()];
        cast.effect_ops = vec!["miracle_cast_choice".into()];
        cast.capabilities = reveal.capabilities.clone();
        let ordinary = sample_finding(&spell.id, "front", Some(1), Some("spell"), vec![]);
        let check = |reveal: AbilityFinding, cast: AbilityFinding| build_card_slots_for_projection(
            &card, &[ordinary.clone(), reveal, cast], &sample_metadata(), 6,
        );
        check(reveal.clone(), cast.clone()).unwrap();
        let projected = super::super::miracle::reveal_source_slot(
            &card, &reveal, &[ordinary.clone(), reveal.clone(), cast.clone()], 6,
        ).unwrap();
        assert_eq!(projected.key, reveal.key);
        assert!(matches!(projected.representation,
            ProjectionSlotRepresentation::MiracleAsDrawnReveal { trigger: linked, .. }
                if linked == trigger.id));
        let mut bad_cast = cast.clone();
        bad_cast.active_zone = "stack".into();
        assert!(check(reveal.clone(), bad_cast).is_err());
        let mut bad_cast = cast.clone();
        bad_cast.effect_ops.clear();
        assert!(check(reveal.clone(), bad_cast).is_err());
        let mut bad_reveal = reveal;
        bad_reveal.template_id = Some("miracle-announced-x-reveal-v1".into());
        assert!(check(bad_reveal, cast).is_err());
    }

    #[test]
    fn triggered_delayed_source_slots_bind_printed_owner_and_exact_child() {
        use artifacts::instruction::{
            DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, NextCastSpellScope,
            StackCopySource, StackCopyTargetMode,
        };
        use _np_rules_native::game::events::{
            Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
            death_observers::{DiesObserverFilter, DiesSubjectFilter},
        };
        let id = "40000000-0000-0000-0000-000000000026";
        let parent_key = format!("{id}:trigger:front:n2");
        let child_key = format!("{parent_key}:delayed:0");
        for equipped in [false, true] {
            let (event, source_event, effect, template, caps, timing, binding, instruction) =
                if equipped {
                    (artifacts::TriggerEvent::DiesObserverFiltered {
                        source: SourceRoster::Battlefield,
                        filter: DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource,
                            ..DiesObserverFilter::default() },
                        intervening: None,
                    }, "creature.dies", "reanimate", "fixed-typed-effect-public-zone-trigger-v1",
                    vec!["attachment.reference.current_or_lki", "trigger.delayed.fixed_object_action",
                        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                        "zone.change.destination_replacement", "zone.composition.destination_result",
                        "zone.return.equipped_death_owner_next_end_step"],
                    DelayedScheduleTiming::NextEndStep, Some(DelayedObjectBinding::EquippedCreatureDeathArrival),
                    Operation::ApplyDelayedReferredObject {
                        action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
                    })
                } else {
                    (artifacts::TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::SelfCombatDamage {
                            recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                        },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    }), "damage.dealt.self", "delayed_trigger", "fixed-typed-effect-source-combat-damage-player-trigger-v1",
                    vec!["trigger.delayed.next_cast_spell_copy", "trigger.effect.fixed_event",
                        "trigger.event.normalized_damage", "trigger.placement.apnap"],
                    DelayedScheduleTiming::SameTurnNextSpellCast {
                        scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
                    }, None,
                    Operation::CopyStackItem {
                        source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
                    })
                };
            let base = sample_implicit_spell(id, "front");
            let parent = AbilityDefinition {
                id: parent_key.clone(), kind: AbilityKind::Triggered { event },
                instructions: vec![Operation::ScheduleDelayedTrigger {
                    timing, ability_id: child_key.clone(), bind_source: false, object_binding: binding,
                }],
                ..base.clone()
            };
            let child = AbilityDefinition {
                id: child_key.clone(), kind: AbilityKind::Triggered { event: artifacts::TriggerEvent::DelayedBoundary },
                instructions: vec![instruction], ..base.clone()
            };
            let mut card = sample_card(id, "Fixture", vec![if equipped { CardType::Artifact } else { CardType::Creature }],
                false, false, vec![base, parent, child], vec![]);
            if equipped { card.subtypes = vec!["equipment".into()]; }
            let mut finding = sample_finding(&parent_key, "front", Some(2), Some("triggered"), vec![]);
            finding.ability_id = "trigger:front:n2".into();
            finding.event = source_event.into();
            finding.active_zone = "battlefield".into();
            finding.effect_ops = vec![effect.into()];
            finding.template_id = Some(template.into());
            finding.capabilities = caps.into_iter().map(str::to_owned).collect();
            let verify = |card, source: &AbilityFinding| build_card_slots_for_projection(
                card, std::slice::from_ref(source), &sample_metadata(), 6,
            );
            assert!(verify(&card, &finding).is_ok());
            let mut wrongly_bound = card.clone();
            let Operation::ScheduleDelayedTrigger { bind_source, .. } =
                &mut wrongly_bound.abilities[1].instructions[0] else { panic!("missing schedule"); };
            *bind_source = true;
            assert!(verify(&wrongly_bound, &finding).is_err());
            let mut wrong_child = card.clone();
            wrong_child.abilities[2].instructions.push(Operation::Draw { amount: 1 });
            assert!(verify(&wrong_child, &finding).is_err());
            let mut wrong_proof = finding.clone();
            wrong_proof.capabilities.remove(0);
            assert!(verify(&card, &wrong_proof).is_err());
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
    fn pinned_eldrazi_confluence_issues_one_source_and_resolves_three_repeated_creations() {
        use _np_rules_native::game::{
            Game,
            state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
            wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer},
        };

        // Pinned Commander capture block-00000.jsonl, row 168.
        let (input, captured_metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(include_str!("project/fixtures/eldrazi_confluence_capture.json")).unwrap(),
            Path::new("block-00000.jsonl"), 168,
        ).unwrap();
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let projected = project_one_full(&input, captured_metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let card = projected.card.as_ref().unwrap();
        let creator = card.spell_ability().unwrap();
        assert_eq!(creator.effective_mode_bounds(), Some((3, 3)));
        assert!(creator.allow_repeat_modes);
        let [token] = projected.derivatives.as_slice() else {
            panic!("the repeatable mode owns one derivative definition");
        };
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id), Some((2, 0)));
        let [proof] = projected.metadata.derivative_abilities.as_slice() else {
            panic!("the repeatable mode must issue exactly one mana-child source");
        };
        assert_eq!(proof.line, 4);
        assert_eq!(proof.parent, creator.id);
        assert_eq!(proof.token, token.id);
        build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6).unwrap();

        // Changing the authored quantity cannot re-use the known compiled token.
        let original = lower_card_record(&input.record, &input.program, 6);
        let mut altered = input.clone();
        let parent = altered.program.abilities.iter_mut()
            .find(|ability| ability.key == proof.parent).unwrap();
        parent.target_schema.as_mut().unwrap()["modes"]["mode_3"]["effects"][0]["quantity"] = json!(2);
        assert!(derivative_ability_sources(&altered, &original, 6).is_empty());

        let mut wrong_bounds = creator.clone();
        wrong_bounds.mode_count = Some(2);
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&wrong_bounds, &token.id), None);
        let mut missing_permission = creator.clone();
        missing_permission.costs = None;
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&missing_permission, &token.id), None);
        let mut wrong_inventory = creator.clone();
        let price = wrong_inventory.costs.as_mut().unwrap();
        price.repeatable_modes.as_mut().unwrap().mode_ids.swap(0, 1);
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&wrong_inventory, &token.id), None);
        let mut other_payment = creator.clone();
        other_payment.costs.as_mut().unwrap().x_units = 1;
        assert_eq!(DerivativeAbilityKind::modal_sacrifice_mana_address(&other_payment, &token.id), None);
        let token_id = token.id.clone();

        const LAND: &str = "00000000-0000-0000-0000-000000000007";
        let mana_id = format!("{LAND}:mana:front");
        let mut mana_ability = sample_tap_mana_ability(&mana_id);
        let AbilityKind::Activated { activation } = &mut mana_ability.kind else { panic!() };
        activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]));
        let mut land_card = sample_card(
            LAND, "Colorless land fixture", vec![CardType::Land], false, false, vec![mana_ability], vec![],
        );
        land_card.color_identity.clear();
        let mut land = make_entry(
            land_card,
            vec![sample_finding(&mana_id, "front", Some(1), Some("activated"), vec![])],
            vec![],
        );
        land.metadata.capability_registry_fingerprint = projected.metadata.capability_registry_fingerprint.clone();
        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected, land], &config).unwrap();
        assert_eq!(receipt.tokens_included, 1);
        let catalog = std::sync::Arc::new(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap());

        let actor = SeatId(0);
        let opponent = SeatId(1);
        let cards = std::iter::once(FixtureCard {
            definition: input.record.oracle_id.clone(), owner: actor, controller: actor,
            zone: Zone::Hand, tapped: false, commander: false,
        }).chain((0..4).map(|_| FixtureCard {
            definition: LAND.into(), owner: actor, controller: actor,
            zone: Zone::Battlefield, tapped: false, commander: false,
        })).collect();
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "repeatable-token-source".into(), seed: 23, first_player: actor,
            config: GameConfig::default(),
            players: [actor, opponent].into_iter().map(|seat| FixturePlayer {
                label: format!("Seat {}", seat.0), life: 40,
            }).collect(),
            cards,
        }).unwrap();
        fn command(
            game: &Game, pilot: SeatId, pick: impl Fn(&Action) -> bool, choices: Vec<ChoiceInput>,
        ) -> Command {
            let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| pick(&offer.action)).unwrap();
            Command {
                pilot, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices },
            }
        }

        let lands: Vec<_> = game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == LAND)
            .map(|permanent| permanent.reference()).collect();
        for land in lands {
            let activate = command(&game, actor,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                vec![]);
            game.submit(&activate).unwrap();
        }

        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let third = ChoiceValue::Option { id: "mode_2".into() };
        let selected = |count| vec![ChoiceInput { slot: "mode".into(), values: vec![third.clone(); count] }];
        let rejected = command(&game, actor, cast, selected(2));
        let before = serde_json::to_value(game.snapshot()).unwrap();
        assert!(game.submit(&rejected).is_err());
        assert_eq!(serde_json::to_value(game.snapshot()).unwrap(), before);

        let accepted = command(&game, actor, cast, selected(3));
        game.submit(&accepted).unwrap();
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        for seat in [actor, opponent] {
            let pass = command(&game, seat, |action| *action == Action::Pass, vec![]);
            game.submit(&pass).unwrap();
        }
        let tokens: Vec<_> = game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == token_id)
            .map(|permanent| permanent.reference()).collect();
        assert_eq!(tokens.len(), 3);
        let sacrifice = command(&game, actor,
            |action| matches!(action, Action::Activate { source, .. } if *source == tokens[0]),
            vec![]);
        let produced = game.submit(&sacrifice).unwrap();
        assert!(produced.events.iter().any(|event| matches!(&event.kind,
            _np_rules_native::game::events::EventKind::ManaProduced { source, seat, bundle, .. }
                if *source == tokens[0] && *seat == actor && *bundle == [0, 0, 0, 0, 0, 1])));
        assert_eq!(game.trusted_state().battlefield()
            .filter(|permanent| permanent.definition == token_id).count(), 2);
    }

    #[test]
    fn pinned_top_library_land_and_mayhem_bind_their_strict_source_slots() {
        use _np_rules_native::game::effects::static_permissions::StaticActionPermission;
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        for (raw, block, row, permission) in [
            (include_str!("project/fixtures/radha_top_lands_capture.json"), "block-00043.jsonl", 437,
                StaticActionPermission::LookAndPlayOwnLibraryTopLands),
            (include_str!("project/fixtures/oscorp_mayhem_land_capture.json"), "block-00073.jsonl", 205,
                StaticActionPermission::MayhemOwnLand),
        ] {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(raw).unwrap(), Path::new(block), row,
            ).unwrap();
            let projected = project_one_full(&input, metadata, &options);
            assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
            let card = projected.card.as_ref().unwrap();
            assert!(card.abilities.iter().any(|ability|
                ability.kind == AbilityKind::StaticActionPermission { permission }));
            build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6).unwrap();

            if permission == StaticActionPermission::LookAndPlayOwnLibraryTopLands {
                let mut altered = input.clone();
                let source = altered.program.abilities.iter_mut()
                    .find(|ability| ability.event == "action.permission").unwrap();
                source.handlers.iter_mut().find(|handler|
                    handler["handler_id"] == "permission.action.library-top-visibility.v1")
                    .unwrap()["visibility"] = json!("public");
                assert_eq!(lower_card_record(&altered.record,&altered.program,6).status,
                    CardStatus::BlockedNative);
            }

            let mut config = sample_config();
            config.provenance.capability_registry_fingerprint =
                projected.metadata.capability_registry_fingerprint.clone();
            let (bytes, receipt) = emit_verified_pack(vec![projected], &config).unwrap();
            assert_eq!(receipt.cards_included, 1);
            assert!(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).is_ok());
        }
    }

    #[test]
    fn pinned_charge_activation_issues_only_its_exact_delayed_copy() {
        // Pinned Commander capture block-00058.jsonl, row 232.
        let (input, captured_metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(include_str!("project/fixtures/rimefire_torque_capture.json")).unwrap(),
            Path::new("block-00058.jsonl"), 232,
        ).unwrap();
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let projected = project_one_full(&input, captured_metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
        assert_eq!(receipt.cards_included, 1);
        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let source_id = format!("{}:ability:ab3", input.record.oracle_id);
        let child_id = format!("{source_id}:delayed:0");
        assert!(artifacts::cast_watch::charge_next_cast_copy_pair(
            catalog.ability(&source_id).unwrap(), catalog.ability(&child_id).unwrap(),
        ));

        let mut wrong_line = projected.clone();
        wrong_line.row.findings.iter_mut().find(|row| row.key == source_id).unwrap().line = Some(2);
        assert!(emit_verified_pack(vec![wrong_line], &config).is_err());

        let mut wrong_price = projected.clone();
        let parent = wrong_price.card.as_mut().unwrap().abilities.iter_mut()
            .find(|ability| ability.id == source_id).unwrap();
        let AbilityKind::Activated { activation } = &mut parent.kind else { panic!("missing activated parent"); };
        activation.requirements.source_counter.as_mut().unwrap().amount = 2;
        assert!(emit_verified_pack(vec![wrong_price], &config).is_err());

        let mut wrong_child = projected.clone();
        let child = wrong_child.card.as_mut().unwrap().abilities.iter_mut()
            .find(|ability| ability.id == child_id).unwrap();
        child.instructions.push(child.instructions[0].clone());
        assert!(emit_verified_pack(vec![wrong_child], &config).is_err());
    }

    #[test]
    fn pinned_targeted_kicked_arrivals_bind_price_to_their_exact_result() {
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        for (raw, shard, row, trigger_line) in [
            (include_str!("project/fixtures/tide_shaper_capture.json"), "block-00062.jsonl", 58, 2),
            (include_str!("project/fixtures/balduvian_atrocity_capture.json"), "block-00004.jsonl", 75, 3),
        ] {
            let (input, metadata) = decode_capture_value_with_metadata(
                serde_json::from_str(raw).unwrap(), Path::new(shard), row,
            ).unwrap();
            let projected = project_one_full(&input, metadata, &options);
            assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
            let mut config = sample_config();
            config.provenance.capability_registry_fingerprint =
                projected.metadata.capability_registry_fingerprint.clone();
            let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
            assert_eq!(receipt.cards_included, 1);
            let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
            let result_id = format!("{}:trigger:front:n{trigger_line}", input.record.oracle_id);
            assert!(projection::is_kicked_targeted_entry_result(catalog.ability(&result_id).unwrap()));
            let price = catalog.ability(&format!("{}:spell:front", input.record.oracle_id))
                .unwrap().costs.as_ref().unwrap();
            assert_eq!(Some(price), projected.metadata.authored_spell_price.as_ref().map(|proof| &proof.2));

            let mut wrong_line = projected.clone();
            wrong_line.row.findings.iter_mut().find(|row| row.key == result_id).unwrap().line = Some(1);
            assert!(emit_verified_pack(vec![wrong_line], &config).is_err());

            // Neighboring runtime-legal target shapes still cannot support this exact receipt.
            let mut wrong_target = projected.clone();
            let result = wrong_target.card.as_mut().unwrap().abilities.iter_mut()
                .find(|ability| ability.id == result_id).unwrap();
            match &mut result.targets[0] {
                artifacts::TargetRequirement::OwnGraveyard { maximum_mana_value, .. } =>
                    *maximum_mana_value = Some(4),
                artifacts::TargetRequirement::Object { predicate } =>
                    predicate.controller = artifacts::ControllerRelation::ContextController,
                _ => panic!("unexpected kicked trigger target"),
            }
            assert!(!projection::is_kicked_targeted_entry_result(result));
            assert!(emit_verified_pack(vec![wrong_target], &config).is_err());
        }
    }

    #[test]
    fn pinned_warping_wail_issues_its_modal_sacrifice_mana_source() {
        use artifacts::ActivationResult;
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        // Pinned Commander capture block-00060.jsonl, row 56.
        let (input, captured_metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(include_str!("project/fixtures/warping_wail_capture.json")).unwrap(),
            Path::new("block-00060.jsonl"), 56,
        ).unwrap();

        let projected = project_one_full(&input, captured_metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let card = projected.card.as_ref().unwrap();
        let creator = card.spell_ability().unwrap();
        assert_eq!(creator.mode_count, None);
        assert_eq!(creator.effective_mode_bounds(), Some((1, 1)));

        let [token] = projected.derivatives.as_slice() else {
            panic!("expected the one authored modal derivative");
        };
        assert_eq!(
            DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id),
            Some((2, 0)),
        );
        let [proof] = projected.metadata.derivative_abilities.as_slice() else {
            panic!("the exact modal derivative must receive its source proof");
        };
        assert_eq!(proof.line, 5);
        assert_eq!(proof.parent, creator.id);
        assert_eq!(proof.token, token.id);
        assert_eq!(proof.child, DerivativeAbilityKind::SacrificeMana);
        build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6)
            .unwrap();

        // A shifted span cannot borrow the successfully lowered token as proof.
        let mut altered = input.clone();
        altered.program.abilities.iter_mut().find(|ability| ability.key == proof.key)
            .unwrap().provenance["source_span"]["start"] = serde_json::json!(138);
        let original_lowering = lower_card_record(&input.record, &input.program, 6);
        assert!(derivative_ability_sources(&altered, &original_lowering, 6).is_empty());

        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
        assert_eq!((receipt.cards_included, receipt.tokens_included), (1, 1));
        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let [child] = catalog.token(&token.id).unwrap().abilities.as_slice() else {
            panic!("the emitted token must keep its lone mana activation");
        };
        assert!(matches!(&child.kind, AbilityKind::Activated { activation }
            if activation.cost.sacrifice_source && !activation.cost.tap_source
                && activation.result == ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))));

        let mut missing_proof = projected.metadata.clone();
        missing_proof.derivative_abilities.clear();
        assert!(build_card_slots_for_projection(card, &projected.row.findings, &missing_proof, 6)
            .is_err());
    }

    #[test]
    fn temporary_bounce_receipt_requires_printed_child_and_exact_tap_cost() {
        use crate::lowering::input::AbilityIR;
        use crate::lowering::tests::{base_program, base_record};
        use serde_json::json;

        let mut record = base_record("Temporary Bounce Fixture", "Instant", Some("{U}"));
        let effect = "Return target nonland permanent to its owner's hand.";
        record.oracle_text = format!("Until end of turn, target creature gains \"{{T}}: {effect}\"");
        let mut program = base_program();
        program.faces[0].oracle_text = record.oracle_text.clone();
        program.faces[0].type_line = record.type_line.clone();
        program.faces[0].mana_cost = record.mana_cost.clone();
        let local = "ability:granted:front:n1";
        let key = format!("{}:{local}", record.oracle_id);
        let caps = ["permanent.return.owner_hand", "target.permanent.characteristic_predicate",
            "target.revalidate_resolution"];
        program.abilities = vec![
            AbilityIR {
                key: key.clone(), ability_id: local.into(), face_id: Some("front".into()),
                event: "activate".into(), active_zone: "battlefield".into(),
                trust_level: "trusted".into(), coverage: vec!["granted_activated_ability".into()],
                provenance: json!({"granted_only":true,"source_span":{"line":1}}),
                target_schema: Some(json!({"categories":["permanent"],"count":1,
                    "types_none":["land"],"zones":["battlefield"]})),
                cost_schema: Some(json!({"mana":{"GENERIC":0,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0},
                    "tap_source":true,"sacrifice_source":false,"text":"{T}"})),
                capability_dependencies: caps.into_iter().map(str::to_owned).collect(),
                effects: vec![json!({"op":"bounce","card":"$target.0"})],
                ..AbilityIR::default()
            },
            AbilityIR {
                key: format!("{}:spell:front", record.oracle_id), ability_id: "spell:front".into(),
                face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
                trust_level: "trusted".into(), destination: Some("graveyard".into()),
                provenance: json!({"source_span":{"line":1}}),
                target_schema: Some(json!({"categories":["permanent"],"count":1,
                    "types_any":["creature"],"zones":["battlefield"]})),
                capability_dependencies: std::iter::once("continuous.ability.temporary_quoted_grant")
                    .chain(caps).map(str::to_owned).collect(),
                effects: vec![json!({
                    "op":"apply_source_characteristics_until_end_of_turn","schema_version":7,
                    "card":"$target.0","exclude_source":false,"keywords":[],"printed_only":false,
                    "ability_fragments":[{"kind":"granted_activated","value":{
                        "ability_id":local,"semantic_key":key,"schema_version":1,"cost_text":"{T}",
                        "effect_text":effect,"mana":{},"fixed_mana_outputs":[],"mana_ability":false,
                        "sorcery_speed":false,"tap_source":true
                    }}],
                })],
                ..AbilityIR::default()
            },
        ];
        let projection = lower_card_record(&record, &program, 6);
        assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
        let card = projection.card.unwrap();
        let verify = |rows: &[AbilityFinding]| build_card_slots_for_projection(
            &card, rows, &sample_metadata(), 6,
        );
        let mut findings = projection.findings;
        assert!(verify(&findings).is_ok());
        findings.retain(|finding| finding.key != key);
        assert!(verify(&findings).is_err());

        program.abilities[0].cost_schema.as_mut().unwrap()["tap_source"] = json!(false);
        assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
    }

    #[test]
    fn temporary_land_mana_receipt_binds_the_pinned_spell_and_child() {
        use crate::lowering::activations::temporary_mana::tests::temporary_land_mana_cases;

        for (input, _) in temporary_land_mana_cases() {
            let projection = lower_card_record(&input.record, &input.program, 6);
            let card = projection.card.unwrap();
            let mut findings = projection.findings;
            let check = |rows: &[AbilityFinding]| build_card_slots_for_projection(
                &card, rows, &sample_metadata(), 6,
            );
            check(&findings).unwrap();
            let child = findings.iter_mut().find(|row|
                row.native_kind.as_deref() == Some("spell_granted_land_mana")
            ).unwrap();
            child.line = Some(2);
            assert!(check(&findings).is_err());
            findings.retain(|row| row.native_kind.as_deref() != Some("spell_granted_land_mana"));
            assert!(check(&findings).is_err());
        }
    }

    #[test]
    fn enchanted_equipment_projection_binds_each_static_payload_to_its_quoted_source() {
        use artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use artifacts::{AuraEnchant, ObjectPredicate};
        use _np_rules_native::game::layers::Modifier;
        use _np_rules_native::game::state::Zone;

        let id = "40000000-0000-0000-0000-000000000045";
        let enchant = AuraEnchant {
            ability: format!("{id}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], exclude_source: true, ..Default::default()
            }),
            player: None,
        };
        let mut spell = sample_implicit_spell(id, "front");
        spell.targets = vec![enchant.target_requirement()];
        let mut owner = sample_implicit_spell(id, "front");
        owner.id = format!("{id}:static:front:n4");
        let mut base = sample_finding(&owner.id, "front", Some(4), Some("continuous"), vec![]);
        base.ability_id = "static:front:n4".into();
        base.event = "characteristics.evaluate".into();
        base.template_id = Some("continuous-public-conditional-typed-grant-v1".into());
        base.handler_ids = vec!["continuous.characteristics.fixed-public-state.v2".into()];
        base.capabilities = [
            "continuous.ability.fixed_public_state_grant", "continuous.ability.static_characteristic_grant",
            "continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state",
        ].into_iter().map(str::to_owned).collect();
        let mut child = sample_finding(&format!("{id}:static:granted:front:n4"), "front", Some(4),
            Some("granted_equipment_static_component"), vec![]);
        child.ability_id = "static:granted:front:n4".into();
        child.event = "characteristics.evaluate".into();
        child.template_id = Some("continuous-attached-fixed-characteristics-v1".into());
        child.handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into()];
        child.capabilities = [
            "continuous.ability.static_characteristic_grant", "continuous.attached.fixed_characteristics",
        ].into_iter().map(str::to_owned).collect();
        let mut enchant_row = sample_finding(&enchant.ability, "front", Some(1), Some("aura_enchant"), vec![]);
        enchant_row.ability_id = "static:front:n1".into();

        for (keyword, power, toughness) in [
            (Keyword::Flying, 0, 0), (Keyword::Haste, 1, 0), (Keyword::Lifelink, 0, 0),
            (Keyword::Deathtouch, 0, 0), (Keyword::Trample, 1, 1),
        ] {
            owner.kind = AbilityKind::Continuous { modifier: ContinuousModifier {
                recipients: RecipientBinding::EnchantedEquipmentBearer { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }},
                modifier: Modifier { power, toughness, keywords: vec![keyword], ..Default::default() },
            }};
            let mut card = sample_card(id, "Equipment Aura", vec![CardType::Enchantment],
                false, false, vec![spell.clone(), owner.clone()], vec![]);
            card.subtypes = vec!["aura".into()];
            card.aura_enchant = Some(enchant.clone());
            let verify = |rows: &[AbilityFinding]| build_card_slots_for_projection(
                &card, rows, &sample_metadata(), 6,
            );
            let rows = [enchant_row.clone(), base.clone(), child.clone()];
            assert!(verify(&rows).is_ok());
            assert!(verify(&rows[..2]).is_err());
            let mut unrelated = rows.clone();
            unrelated[1].handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into()];
            assert!(verify(&unrelated).is_err());
            let mut wrong_face = rows.clone();
            wrong_face[2].face_id = Some("back".into());
            assert!(verify(&wrong_face).is_err());
            let mut wrong_line = rows.clone();
            wrong_line[2].line = Some(3);
            assert!(verify(&wrong_line).is_err());
        }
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
    fn keyword_cast_price_requires_exact_replicate_spell_and_same_line_paid_entry_copy() {
        use artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword,
            RepeatableAddon, ReplicateCostSpec};
        use artifacts::instruction::{CopySpecOrigin, TokenCopyException};
        use artifacts::quantity::{AmountExpr, BoundAmountRef};
        use artifacts::{AbilityKind, CostSpec, ManaCost, Operation, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        use projection::KeywordCastPrice;

        let id = "00000000-0000-0000-0000-000000000097";
        let slot = CostSlotId(0);
        let line = 2;
        let static_key = format!("{id}:static:front:n{line}");
        let cast_id = format!("{id}:spell:front");
        let trigger_key = format!("{id}:trigger:front:n{line}");
        let mana = ManaCost { generic: 2, colored: [0; 6] };
        let addon = RepeatableAddon { slot, mana };
        let verify = |card: &CardDefinition, rows: &[AbilityFinding], metadata: &ProgramMetadata| {
            build_card_slots_for_projection(card, rows, metadata, 6)
        };
        let mut carrier = sample_finding(&static_key, "front", Some(line), None, vec![]);
        carrier.ability_id = format!("static:front:n{line}");
        carrier.event = "cast.cost".into();
        carrier.active_zone = "all".into();
        let mut spell = sample_implicit_spell(id, "front");
        spell.instructions = vec![Operation::Draw { amount: 1 }];
        let replicate = CostSpec {
            addons: vec![addon.clone()],
            replicate: Some(ReplicateCostSpec { instance_id: format!("front:replicate:line:{line}"), slot }),
            ..Default::default()
        };
        spell.costs = Some(replicate.clone());
        let mut metadata = sample_metadata();
        metadata.keyword_cast_price = Some((static_key.clone(), line, KeywordCastPrice::Replicate, replicate));
        carrier.capabilities = vec!["casting.additional_cost.replicate_fixed_mana".into()];
        carrier.handler_ids = vec!["casting.replicate.fixed-mana.v1".into()];
        let spell_row = sample_finding(&cast_id, "front", None, Some("spell"), vec![]);
        let instant = sample_card(id, "Replicate Fixture", vec![CardType::Instant], false, false,
            vec![spell.clone()], vec![]);
        let rows = [carrier.clone(), spell_row];
        assert!(verify(&instant, &rows, &metadata).is_ok());
        assert!(verify(&instant, &rows[1..], &metadata).is_err());
        let mut altered = instant.clone();
        altered.abilities[0].costs.as_mut().unwrap().replicate.as_mut().unwrap().instance_id =
            "front:replicate:line:3".into();
        let mut fabricated = metadata.clone();
        fabricated.keyword_cast_price.as_mut().unwrap().3 = altered.abilities[0].costs.clone().unwrap();
        assert!(verify(&altered, &rows, &fabricated).is_err());

        carrier.handler_ids = vec!["casting.additional.paid-entry-copy.v1".into()];
        let mut trigger_row = sample_finding(&trigger_key, "front", Some(line), Some("triggered"), vec![]);
        trigger_row.ability_id = format!("trigger:front:n{line}");
        trigger_row.event = "permanent.enter.self".into();
        trigger_row.active_zone = "battlefield".into();
        trigger_row.native_ops = vec!["create_token_copy".into()];
        for (keyword, paid_keyword, amount, exception) in [
            (KeywordCastPrice::Squad, PaidEntryCopyKeyword::Squad,
                AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount), None),
            (KeywordCastPrice::Offspring, PaidEntryCopyKeyword::Offspring,
                AmountExpr::Fixed(1), Some(TokenCopyException {
                    power: Some(1), toughness: Some(1), ..Default::default()
                })),
        ] {
            carrier.capabilities = vec!["casting.additional.paid_entry_copy".into()];
            if keyword == KeywordCastPrice::Squad {
                carrier.capabilities.push("casting.additional.squad_fixed_mana".into());
            }
            let instance_id = format!("front:n{line}");
            let price = CostSpec {
                addons: vec![addon.clone()],
                paid_entry_copy: Some(PaidEntryCopyCostSpec { instance_id: instance_id.clone(), keyword: paid_keyword, slot }),
                ..Default::default()
            };
            metadata.keyword_cast_price = Some((static_key.clone(), line, keyword, price.clone()));
            let mut spell = sample_implicit_spell(id, "front");
            spell.costs = Some(price);
            let mut entry = sample_implicit_spell(id, "front");
            entry.id = trigger_key.clone();
            entry.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                limit: None, intervening: None, timing: Timing::PaidEntryCopyEntry { instance_id },
            }) };
            entry.instructions = vec![Operation::CreateTokenCopy {
                target: 0, amount, recipient: None, tapped: false, attacking: false,
                cleanup: None, origin: CopySpecOrigin::Source, copy_exception: exception,
                temporary_keywords: vec![], keyword_duration: None,
            }];
            let card = sample_card(id, "Paid Entry Copy Fixture", vec![CardType::Creature], false, false,
                vec![spell, entry], vec![]);
            let rows = [carrier.clone(), trigger_row.clone()];
            assert!(verify(&card, &rows, &metadata).is_ok());
            let mut wrong_line = rows.clone();
            wrong_line[1].line = Some(line + 1);
            assert!(verify(&card, &wrong_line, &metadata).is_err());
            let mut wrong_effect = card.clone();
            let Operation::CreateTokenCopy { amount, .. } = &mut wrong_effect.abilities[1].instructions[0]
                else { panic!("fixture copy effect changed"); };
            *amount = AmountExpr::Fixed(2);
            assert!(verify(&wrong_effect, &rows, &metadata).is_err());
            assert!(verify(&card, &rows[..1], &metadata).is_err());
        }
    }

    #[test]
    fn fixed_mana_kicked_bounce_draw_emits_and_reopens_its_two_exact_source_slots() {
        use artifacts::instruction_path::EffectCondition;
        use super::super::input::{AbilityIR, FaceIR};

        let id = "c2898bbd-82a4-4d26-b6ee-169b0ebe71b4";
        let kicker = "Kicker {1}{U} (You may pay an additional {1}{U} as you cast this spell.)";
        let effect = "Return target nonland permanent to its owner's hand. If this spell was kicked, draw a card.";
        let oracle = format!("{kicker}\n{effect}");
        let price_id = format!("{id}:static:front:n1");
        let spell_id = format!("{id}:spell:front");
        let input = ProjectionInput {
            record: CardRecord {
                oracle_id: id.into(), name: "Into the Roil".into(), layout: "normal".into(),
                type_line: "Instant".into(), mana_cost: Some("{1}{U}".into()),
                commander_legal: true, colors: vec!["U".into()], color_identity: vec!["U".into()],
                keywords: vec!["Kicker".into()], oracle_text: oracle.clone(), ..Default::default()
            },
            program: CardProgram {
                oracle_id: id.into(), compiler_version: "oracle-ir-v1301".into(),
                trust_level: "trusted".into(), oracle_source_hash: HEX64_B.into(),
                rulings_source_hash: HEX64_C.into(), fingerprint: HEX64_A.into(),
                faces: vec![FaceIR {
                    face_id: "front".into(), name: "Into the Roil".into(), type_line: "Instant".into(),
                    oracle_text: oracle, ..Default::default()
                }],
                abilities: vec![
                    AbilityIR {
                        key: spell_id.clone(), ability_id: "spell:front".into(), face_id: Some("front".into()),
                        event: "resolve".into(), active_zone: "stack".into(), destination: Some("graveyard".into()),
                        trust_level: "trusted".into(), provenance: json!({
                            "template_id":"fixed-kicked-spell-condition-v1", "source_span":{"line":2}
                        }),
                        target_schema: Some(json!({
                            "categories":["permanent"],"count":1,"types_none":["land"],"zones":["battlefield"]
                        })),
                        capability_dependencies: [
                            "permanent.return.owner_hand", "resolution.effect.fixed_cast_fact",
                            "resolution.effect.public_condition", "target.permanent.characteristic_predicate",
                            "target.revalidate_resolution", "zone.draw.library_to_hand",
                        ].into_iter().map(str::to_owned).collect(),
                        effects: vec![
                            json!({"card":"$target.0","op":"bounce"}),
                            json!({"cast_fact":"$context.kicked","condition":{"kind":"kicked_cast","schema_version":1},
                                "effects":[{"count":1,"op":"draw","player":"$controller","private":true}],
                                "mechanic_ids":["cr-121-drawing-a-card"],"op":"apply_if_public_condition",
                                "player":"$controller","prefix_mechanic_ids":["return-to-owner-hand","cr-115-targets"],
                                "schema_version":2}),
                        ],
                        ..Default::default()
                    },
                    AbilityIR {
                        key: price_id.clone(), ability_id: "static:front:n1".into(), face_id: Some("front".into()),
                        event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                        provenance: json!({"template_id":"single-fixed-mana-kicker-v1","source_span":{"line":1}}),
                        capability_dependencies: vec!["casting.kicker.fixed_mana".into()],
                        handlers: vec![json!({
                            "event":"cast.cost","handler_id":"casting.kicker.fixed-mana.v1",
                            "requires_complete_card_program":true,"schema_version":1,
                            "kicker":{"ability_id":"ab1","cost_text":"{1}{U}","line_index":0,
                                "mana_cost":{"B":0,"C":0,"G":0,"GENERIC":1,"R":0,"U":1,"W":0},
                                "oracle_line":kicker,"schema_version":1}
                        })],
                        ..Default::default()
                    },
                ],
                ..Default::default()
            },
        };
        assert!(verified_authored_spell_price(&input, 5).is_none());
        let options = ProjectionOptions {
            schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
        };
        let projected = project_one_full(&input, sample_metadata(), &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row.card_issue);
        let card = projected.card.as_ref().unwrap();
        let verify = |card: &CardDefinition, findings: &[AbilityFinding], metadata: &ProgramMetadata| {
            build_card_slots_for_projection(card, findings, metadata, 6)
        };
        verify(card, &projected.row.findings, &projected.metadata).unwrap();
        let mut compatible = input.clone();
        let compatible_id = "51acd176-e84d-42c2-acb2-cceeb28a9fec";
        compatible.record.oracle_id = compatible_id.into();
        compatible.record.name = "Blink of an Eye".into();
        compatible.program.oracle_id = compatible_id.into();
        compatible.program.faces[0].name = compatible.record.name.clone();
        compatible.program.fingerprint = HEX64_E.into();
        for ability in &mut compatible.program.abilities {
            ability.key = format!("{compatible_id}:{}", ability.ability_id);
        }
        let compatible = project_one_full(&compatible, sample_metadata(), &options);
        assert_eq!(compatible.row.status, CardStatus::Lowered, "{:?}", compatible.row.card_issue);
        let (bytes, receipt) = emit_verified_pack(vec![projected.clone(), compatible], &sample_config()).unwrap();
        let reopened = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        assert_eq!(reopened.fingerprint(), receipt.fingerprint);
        assert_eq!(receipt.cards_included, 2);
        assert!(reopened.ability(&spell_id).unwrap().costs.as_ref().unwrap().kicker.is_some());
        assert!(reopened.ability(&format!("{compatible_id}:spell:front")).unwrap().costs.as_ref().unwrap().kicker.is_some());

        let mut wrong_price = projected.metadata.clone();
        wrong_price.authored_spell_price.as_mut().unwrap().2.kicker.as_mut().unwrap().generic += 1;
        assert!(verify(card, &projected.row.findings, &wrong_price).is_err());
        let mut wrong_face = projected.row.findings.clone();
        wrong_face.iter_mut().find(|row| row.key == price_id).unwrap().face_id = Some("back".into());
        assert!(verify(card, &wrong_face, &projected.metadata).is_err());
        let mut wrong_line = projected.row.findings.clone();
        wrong_line.iter_mut().find(|row| row.key == spell_id).unwrap().line = Some(1);
        assert!(verify(card, &wrong_line, &projected.metadata).is_err());
        let mut wrong_guard = card.clone();
        let Operation::Conditional { condition, .. } = &mut wrong_guard.abilities[0].instructions[1] else {
            panic!("expected conditional draw")
        };
        *condition = EffectCondition::AnnouncedXAtLeast { minimum: 1 };
        assert!(verify(&wrong_guard, &projected.row.findings, &projected.metadata).is_err());
        let mut wrong_target = card.clone();
        wrong_target.abilities[0].targets = vec![artifacts::TargetRequirement::Creature];
        assert!(verify(&wrong_target, &projected.row.findings, &projected.metadata).is_err());
    }

    #[test]
    fn selected_kicker_source_receipt_rejects_forged_cost_and_printed_line() {
        let id = "00000000-0000-0000-0000-000000000097";
        let key = format!("{id}:static:front:n1");
        let printed = "Kicker—Sacrifice a creature.";
        let mut input = ProjectionInput {
            record: CardRecord { oracle_id: id.into(), layout: "normal".into(), oracle_text: printed.into(), ..Default::default() },
            program: CardProgram {
                oracle_id: id.into(), faces: vec![super::super::input::FaceIR {
                    face_id: "front".into(), oracle_text: printed.into(), ..Default::default()
                }],
                abilities: vec![super::super::input::AbilityIR {
                    key: key.clone(), ability_id: "static:front:n1".into(), face_id: Some("front".into()),
                    event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                    capability_dependencies: vec!["casting.additional_cost.fixed_sacrifice".into(), "casting.kicker.fixed_nonmana".into()],
                    provenance: json!({"template_id":"single-fixed-nonmana-kicker-v1","source_span":{"line":1}}),
                    handlers: vec![json!({"handler_id":"casting.kicker.fixed-nonmana.v1","event":"cast.cost",
                        "requires_complete_card_program":true,"schema_version":1,
                        "kicker":{"schema_version":1,"ability_id":"ab1","line_index":0,"oracle_line":printed,
                            "cost_text":"Sacrifice a creature","mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},
                            "additional_costs":[{"schema_version":1,"kind":"zone_change","operation":"sacrifice_one","choice_field":"sacrifice_cards","count":1,
                                "predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],
                                "include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],
                                "supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}}]}})],
                    ..Default::default()
                }],
                ..Default::default()
            },
        };
        let (actual_key, line, price) = verified_authored_spell_price(&input, 6).unwrap();
        assert_eq!((actual_key, line), (key, 1));
        assert!(price.kicker_object.is_some() && price.objects.is_empty());
        let mut wrong_printed = input.clone();
        wrong_printed.record.oracle_text = "Kicker—Sacrifice a land.".into();
        assert!(verified_authored_spell_price(&wrong_printed, 6).is_none());
        input.program.abilities[0].handlers[0]["kicker"]["additional_costs"][0]["count"] = json!(2);
        assert!(verified_authored_spell_price(&input, 6).is_none());
    }

    #[test]
    fn permanent_kicker_and_bargain_slots_require_the_exact_price_and_entry_witness() {
        use artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
        use artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement, TriggerEvent};
        use _np_rules_native::game::events::{
            Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
        };
        use _np_rules_native::game::state::Zone;

        let id = "00000000-0000-0000-0000-000000000097";
        let source_id = "static:front:n1";
        let entry_id = "trigger:front:n2";
        let instance = "front:bargain:1";
        let price_key = format!("{id}:{source_id}");
        let entry_key = format!("{id}:{entry_id}");
        let kicker_line = "Kicker {W}{W} (You may pay an additional {W}{W} as you cast this spell.)";
        let bargain_line = "Bargain (You may sacrifice an artifact, enchantment, or token as you cast this spell.)";
        for (printed, land, is_bargain) in [
            (kicker_line, true, false), (kicker_line, false, false), (bargain_line, false, true),
        ] {
            let (template, capability, handler, descriptor) = if is_bargain {
                ("printed-bargain-declaration-v1", "casting.additional_cost.bargain",
                    "casting.bargain.optional-sacrifice.v1", json!({"bargain":{"instance_id":instance,"schema_version":1}}))
            } else {
                ("single-fixed-mana-kicker-v1", "casting.kicker.fixed_mana",
                    "casting.kicker.fixed-mana.v1", json!({"kicker":{
                        "ability_id":"ab1","line_index":0,"oracle_line":kicker_line,"cost_text":"{W}{W}",
                        "mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":2},"schema_version":1
                    }}))
            };
            let mut raw = json!({
                "handler_id":handler,"event":"cast.cost","requires_complete_card_program":true,"schema_version":1
            });
            raw.as_object_mut().unwrap().extend(descriptor.as_object().unwrap().clone());
            let input = ProjectionInput {
                record: CardRecord {
                    oracle_id: id.into(), layout: "normal".into(), oracle_text: printed.into(), ..Default::default()
                },
                program: CardProgram {
                    oracle_id: id.into(), faces: vec![super::super::input::FaceIR {
                        face_id: "front".into(), oracle_text: printed.into(), ..Default::default()
                    }],
                    abilities: vec![super::super::input::AbilityIR {
                        key: price_key.clone(), ability_id: source_id.into(), face_id: Some("front".into()),
                        event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                        handlers: vec![raw], capability_dependencies: vec![capability.into()],
                        provenance: json!({"template_id":template,"source_span":{"line":1}}),
                        ..Default::default()
                    }],
                    ..Default::default()
                },
            };
            let mut metadata = sample_metadata();
            metadata.authored_spell_price = verified_authored_spell_price(&input, 6);
            let price = &metadata.authored_spell_price.as_ref().unwrap().2;
            assert_eq!(price.kicker, (!is_bargain).then_some(ManaCost { generic: 0, colored: [2,0,0,0,0,0] }));
            assert_eq!(price.bargain.as_ref().map(|cost| cost.instance_id.as_str()), is_bargain.then_some(instance));
            let mut wrong_source = input.clone();
            wrong_source.record.oracle_text = "Flying".into();
            assert!(verified_authored_spell_price(&wrong_source, 6).is_none());
            let mut wrong_face = input.clone();
            wrong_face.program.abilities[0].face_id = Some("back".into());
            assert!(verified_authored_spell_price(&wrong_face, 6).is_none());
            let mut wrong_price = input;
            if is_bargain {
                wrong_price.program.abilities[0].handlers[0]["bargain"]["instance_id"] = json!("front:bargain:2");
            } else {
                wrong_price.program.abilities[0].handlers[0]["kicker"]["mana_cost"]["W"] = json!(1);
            }
            assert!(verified_authored_spell_price(&wrong_price, 6).is_none());

            let mut spell = sample_implicit_spell(id, "front");
            spell.costs = Some(price.clone());
            let mut entry = sample_implicit_spell(id, "front");
            entry.id = entry_key.clone();
            if is_bargain {
                entry.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
                    intervening: Some(InterveningCondition::SourceEntryDeclaredCastCost { instance_ids: vec![instance.into()] }),
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate: ObjectPredicate::default(), token: None, mana_value_at_most: None, equipped: None,
                    },
                }) };
                entry.targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                    types_any: vec![CardType::Creature], ..Default::default()
                } }];
                entry.instructions = vec![Operation::CreateAttachedRoleToken { token: format!("{entry_key}:token:1"), target: 0 }];
            } else {
                entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
                entry.instructions = vec![Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldExpandIfKicked { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        types_all: vec![if land { CardType::Land } else { CardType::Creature }],
                        exclude_source: !land, ..Default::default()
                    }},
                    regeneration: RegenerationPolicy::Allowed,
                }}];
            }
            let mut price_row = sample_finding(&price_key, "front", Some(1), is_bargain.then_some("bargain"), vec![]);
            price_row.ability_id = source_id.into();
            price_row.template_id = Some(template.into());
            price_row.event = "cast.cost".into();
            price_row.active_zone = "all".into();
            price_row.capabilities = vec![capability.into()];
            price_row.handler_ids = vec![handler.into()];
            let mut entry_row = sample_finding(&entry_key, "front", Some(2), Some("triggered"), vec![]);
            entry_row.ability_id = entry_id.into();
            entry_row.event = "permanent.enter.self".into();
            let card = sample_card(id, "Priced permanent", vec![CardType::Creature], false, false, vec![spell,entry], vec![]);
            let rows = [price_row, entry_row];
            assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
            let mut bad_price = card.clone();
            bad_price.abilities[0].costs = None;
            assert!(build_card_slots_for_projection(&bad_price, &rows, &metadata, 6).is_err());
            let mut bad_entry = card;
            bad_entry.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
            if !is_bargain {
                let [Operation::DestructionBatch { batch }] = bad_entry.abilities[1].instructions.as_mut_slice() else { unreachable!() };
                let RecipientRef::BattlefieldExpandIfKicked { predicate } = &mut batch.recipients else { unreachable!() };
                predicate.exclude_source = land;
            }
            assert!(build_card_slots_for_projection(&bad_entry, &rows, &metadata, 6).is_err());
        }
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
    fn synthesized_special_mana_price_reopens_with_exact_printed_receipt() {
        use artifacts::cost::SpecialManaSymbol;
        use super::super::input::FaceIR;
        let id = "00000000-0000-0000-0000-000000000095";
        let input = ProjectionInput {
            record: CardRecord {
                oracle_id: id.into(), name: "Printed Hybrid Bear".into(), layout: "normal".into(),
                type_line: "Creature — Bear".into(), mana_cost: Some("{1}{B/G}{B/G}".into()),
                colors: vec!["B".into(), "G".into()], color_identity: vec!["B".into(), "G".into()],
                power: Some("2".into()), toughness: Some("2".into()), commander_legal: true,
                ..Default::default()
            },
            program: CardProgram {
                oracle_id: id.into(), trust_level: "trusted".into(), fingerprint: HEX64_A.into(),
                oracle_source_hash: HEX64_B.into(), rulings_source_hash: HEX64_C.into(),
                faces: vec![FaceIR {
                    face_id: "front".into(), name: "Printed Hybrid Bear".into(),
                    type_line: "Creature — Bear".into(), ..Default::default()
                }],
                ..Default::default()
            },
        };
        let projected = lower_card_record(&input.record, &input.program, 6);
        let card = projected.card.expect("checked synthesized permanent");
        let spell = card.spell_ability().unwrap();
        let price = spell.costs.as_ref().unwrap();
        let hybrid = SpecialManaSymbol::Hybrid { left: ManaColor::Black, right: ManaColor::Green };
        assert_eq!(price.extended_mana.as_ref().unwrap().symbols, [hybrid, hybrid]);
        assert_eq!(card.mana_cost.unwrap().generic, 1);
        assert_eq!(price.x_units, 0);
        let mut packed = make_entry(card.clone(), projected.findings, vec![]);
        packed.metadata.printed_special_prices =
            super::super::printed_mana::verified_physical_special_prices(&input.record, &input.program, 6).unwrap();
        let (bytes, _) = emit_verified_pack(vec![packed.clone()], &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let mut wire: Value = serde_json::from_slice(&bytes).unwrap();
        let slots = wire["source_slots"]["cards"][0]["slots"].as_array_mut().unwrap();
        let index = slots.iter().position(|slot| slot["representation"]["kind"] == "printed_special_mana").unwrap();
        slots[index]["representation"]["x_units"] = json!(1);
        let checksum = projection::canonical_json_sha256(&wire["source_slots"], "receipt_sha256").unwrap();
        wire["source_slots"]["receipt_sha256"] = json!(checksum);
        wire["fingerprint"] = json!(projection::canonical_json_sha256(&wire, "fingerprint").unwrap());
        let rejected = Catalog::from_json_for(&serde_json::to_vec(&wire).unwrap(), CapabilityProfile::CommanderReview)
            .err().expect("a rehashed changed price must still be denied");
        assert!(rejected.to_string().contains("printed mana differs"), "{rejected}");

        let mut dropped = card.clone();
        dropped.abilities[0].costs = None;
        assert!(build_card_slots_for_projection(&dropped, &packed.row.findings, &packed.metadata, 6).is_err());
        assert!(build_card_slots_for_projection(&card, &[], &sample_metadata(), 6).is_err());
        let mut corrupted = packed.metadata;
        corrupted.printed_special_prices[0].extended.symbols.pop();
        assert!(build_card_slots_for_projection(&card, &[], &corrupted, 6).is_err());
        let mut changed_face = input.program;
        changed_face.faces[0].mana_cost = Some("{1}{B/G}".into());
        assert!(lower_card_record(&input.record, &changed_face, 6).card.is_none());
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
    fn printed_x_entry_receipt_accepts_only_exact_draw_token_impulse_and_stat_consumers() {
        use artifacts::LibraryInstruction;
        use artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
        use artifacts::{CostSpec, ManaCost, ObjectPredicate, Operation, RecipientRef, TargetRequirement, TriggerEvent};
        use _np_rules_native::game::state::Zone;

        let id = "00000000-0000-0000-0000-000000000197";
        let trigger_id = format!("{id}:trigger:front:n1");
        let mana = ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] };
        let x = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
        let token = sample_token(id, &trigger_id);
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
        };
        let cases = [
            ("draw", "draw_amount",
                Operation::DrawAmount { amount: x.clone() },
                Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) }),
            ("create_token", "create_token_amount",
                Operation::CreateTokenAmount { token: token.id.clone(), amount: x.clone(),
                    recipient: None, tapped: false, attacking: false, cleanup: None },
                Operation::CreateTokenAmount { token: token.id.clone(), amount: x.clone(),
                    recipient: Some(RecipientRef::Opponents), tapped: false, attacking: false, cleanup: None }),
            ("create_token", "create_token_dynamic_p_t",
                Operation::CreateTokenDynamicPT { token: token.id.clone(), amount: AmountExpr::Fixed(1),
                    power_expr: Some(x.clone()), toughness_expr: Some(x.clone()), recipient: None,
                    tapped: false, attacking: false, cleanup: None },
                Operation::CreateTokenDynamicPT { token: token.id.clone(), amount: AmountExpr::Fixed(1),
                    power_expr: Some(x.clone()), toughness_expr: Some(AmountExpr::Fixed(1)), recipient: None,
                    tapped: false, attacking: false, cleanup: None }),
            ("fixed_impulse_access", "library",
                Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit { amount: x.clone() } },
                Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) } }),
            ("modify_all_matching_permanents_until_end_of_turn", "modify_selection_dynamic",
                Operation::ModifySelectionDynamic { predicate: predicate.clone(), keywords: vec![],
                    amount: AmountExpr::Adjusted { expr: Box::new(x.clone()), arithmetic: AmountArithmetic {
                        multiplier: -1, ..Default::default()
                    } }},
                Operation::ModifySelectionDynamic { predicate: predicate.clone(), keywords: vec![],
                    amount: AmountExpr::Adjusted { expr: Box::new(x), arithmetic: AmountArithmetic {
                        multiplier: -2, ..Default::default()
                    } }}),
        ];
        let mut metadata = sample_metadata();
        metadata.printed_front_x = Some((id.into(), mana, 1));
        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(CostSpec { x_units: 1, ..Default::default() });
        for (source_op, native_op, operation, near_miss) in cases {
            let mut trigger = sample_implicit_spell(id, "front");
            trigger.id = trigger_id.clone();
            trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
            assert_eq!(serde_json::to_value(&operation).unwrap()["op"], native_op);
            trigger.instructions = vec![operation];
            let mut row = sample_finding(&trigger.id, "front", Some(1), Some("triggered"), vec![]);
            row.ability_id = "trigger:front:n1".into();
            row.event = "permanent.enter.self".into();
            row.effect_ops = vec![source_op.into()];
            row.native_ops = vec![native_op.into()];
            row.capabilities = vec!["quantity_expression.source_entry_x".into()];
            let mut card = sample_card(id, "Printed X entry consumer", vec![CardType::Enchantment],
                false, false, vec![spell.clone(), trigger], vec![]);
            card.mana_cost = Some(mana);
            let verify = |candidate: &CardDefinition, finding: &AbilityFinding| {
                build_card_slots_for_projection(candidate, std::slice::from_ref(finding), &metadata, 6)
            };
            assert!(verify(&card, &row).is_ok(), "{source_op} / {native_op}");
            if source_op != "create_token" {
                let mut projected = make_entry(card.clone(), vec![row.clone()], vec![]);
                projected.metadata = metadata.clone();
                let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
                Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
            }
            let mut invalid = card.clone();
            invalid.abilities[1].targets = vec![TargetRequirement::Player];
            assert!(verify(&invalid, &row).is_err());
            card.abilities[1].instructions = vec![near_miss];
            assert!(verify(&card, &row).is_err(), "rewritten receipt digest does not authorize {native_op}");
        }
    }

    #[test]
    fn printed_x_cohort_price_requires_both_exact_nested_token_derivatives() {
        use artifacts::quantity::AmountExpr;
        use artifacts::{CostSpec, Operation, TriggerEvent};
        use super::super::input::{AbilityIR, FaceIR};

        let id = "00000000-0000-0000-0000-000000000198";
        let trigger_id = format!("{id}:trigger:front:n1");
        let printed = "{X}{G}{W}";
        let x = json!({"kind":"source_entry_x_amount","schema_version":1,"coefficient":1});
        let effect = json!({"op":"create_token_batch","controller":"$controller","tokens":[
            {"name":"Halfling Token","quantity":x.clone(),"characteristics":{
                "type_line":"Token Creature — Halfling","colors":["W"],"power":"1","toughness":"1",
                "literal_token_name_version":1}},
            {"name":"Food Token","quantity":x,"characteristics":{
                "type_line":"Token Artifact — Food","literal_token_name_version":1,
                "activated_ability_profile":"two_tap_sac_gain_three_life_v1",
                "display_text":"{2}, {T}, Sacrifice this token: You gain 3 life."}}
        ]});
        let source = AbilityIR {
            key: trigger_id.clone(),
            ability_id: "trigger:front:n1".into(),
            face_id: Some("front".into()),
            event: "permanent.enter.self".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"face_id":"front","template_id":"entry-x-token-definition-batch-v1","source_span":{"line":1}}),
            capability_dependencies: [
                "life.change.effect", "quantity_expression.declared_effect_amount",
                "quantity_expression.source_entry_x", "token.creation.fixed_definition",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            ].map(str::to_owned).to_vec(),
            effects: vec![effect.clone()],
            ..AbilityIR::default()
        };
        let input = ProjectionInput {
            record: CardRecord {
                oracle_id: id.into(), name: "Entry-X cohort".into(), layout: "normal".into(),
                type_line: "Creature".into(), mana_cost: Some(printed.into()), ..Default::default()
            },
            program: CardProgram {
                oracle_id: id.into(), trust_level: "trusted".into(),
                faces: vec![FaceIR { face_id: "front".into(), type_line: "Creature".into(),
                    mana_cost: Some(printed.into()), ..Default::default() }],
                abilities: vec![source.clone()], ..Default::default()
            },
        };
        let ctx = super::super::LoweringContext::new(&input.record, &input.program, 6)
            .with_face(&input.program.faces[0])
            .for_ability(&input.program.abilities[0]).unwrap().for_instruction(0);
        let mut derivatives = Vec::new();
        let cohort = super::super::instructions::counters_tokens::token_batch::lower_create_token_batch(
            &ctx, effect.as_object().unwrap(), &[], &mut derivatives,
        ).unwrap();
        assert!(matches!(&cohort, Operation::EntryXTokenCohort { body } if body.len() == 2));
        assert_eq!(derivatives.len(), 2);
        assert_eq!(serde_json::to_value(&cohort).unwrap()["op"], "entry_x_token_cohort");
        let mut spell = sample_implicit_spell(id, "front");
        let mut entry = spell.clone();
        entry.id = trigger_id.clone();
        entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        entry.instructions = vec![cohort];
        let mut metadata = sample_metadata();
        let price = printed_front_x(&input, 6).unwrap();
        spell.costs = Some(CostSpec { x_units: price.2, ..Default::default() });
        let mut card = sample_card(id, "Entry-X cohort", vec![CardType::Creature],
            false, false, vec![spell, entry], vec![]);
        card.mana_cost = Some(price.1);
        card.colors = vec![ManaColor::White, ManaColor::Green];
        card.color_identity = card.colors.clone();
        metadata.printed_front_x = Some(price);

        let mut row = sample_finding(&trigger_id, "front", Some(1), Some("triggered"), vec![]);
        row.ability_id = source.ability_id.clone();
        row.event = source.event.clone();
        row.template_id = source.template_id().map(str::to_owned);
        row.effect_ops = source.effect_ops();
        row.native_ops = vec!["entry_x_token_cohort".into()];
        row.capabilities = source.capability_dependencies;

        let emit = |card: CardDefinition, row: AbilityFinding, derivatives: Vec<TokenDefinition>| {
            let mut projected = make_entry(card, vec![row], derivatives);
            projected.metadata = metadata.clone();
            emit_verified_pack(vec![projected], &sample_config())
        };
        let (bytes, _) = emit(card.clone(), row.clone(), derivatives.clone()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

        let mut wrongly_ordered = card.clone();
        let Operation::EntryXTokenCohort { body } = &mut wrongly_ordered.abilities[1].instructions[0]
            else { panic!("missing token cohort"); };
        body.swap(0, 1);
        assert!(build_card_slots_for_projection(&wrongly_ordered, std::slice::from_ref(&row), &metadata, 6).is_err());

        let mut wrongly_priced = card.clone();
        let Operation::EntryXTokenCohort { body } = &mut wrongly_priced.abilities[1].instructions[0]
            else { panic!("missing token cohort"); };
        let Operation::CreateTokenAmount { amount, .. } = &mut body[0] else { panic!("missing token amount"); };
        *amount = AmountExpr::Fixed(1);
        assert!(build_card_slots_for_projection(&wrongly_priced, std::slice::from_ref(&row), &metadata, 6).is_err());

        let mut missing_source = row.clone();
        missing_source.capabilities.retain(|cap| cap != "token.creation.fixed_definition");
        assert!(build_card_slots_for_projection(&card, &[missing_source], &metadata, 6).is_err());
        assert!(emit(card, row, derivatives[..1].to_vec()).is_err());
    }

    #[test]
    fn ravenous_printed_x_receipt_requires_its_linked_draw_and_plus_counters() {
        use artifacts::quantity::{AmountExpr, BoundAmountRef};
        use artifacts::{CostSpec, CounterKind, EntryRule, ManaCost, ObjectPredicate, Operation, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use _np_rules_native::game::state::Zone;
        let id = "00000000-0000-0000-0000-000000000198";
        let mana = ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] };
        let mut metadata = sample_metadata();
        metadata.printed_front_x = Some((id.into(), mana, 1));
        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(CostSpec { x_units: 1, ..Default::default() });
        let mut entry = sample_implicit_spell(id, "front");
        entry.id = format!("{id}:static:front:n1");
        entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            coefficient: 1, offset: 0,
        }};
        let mut entry_row = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
        entry_row.ability_id = "static:front:n1".into();
        entry_row.event = "zone.change".into();
        entry_row.active_zone = "all".into();
        entry_row.template_id = Some("dynamic-self-entry-counter-v1".into());
        entry_row.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
        entry_row.capabilities = ["counter.producer.dynamic_self_entry", "keyword.ravenous.entry_x_and_draw"]
            .into_iter().map(str::to_owned).collect();

        let mut draw = sample_implicit_spell(id, "front");
        draw.id = format!("{id}:trigger:front:n1");
        draw.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None,
            intervening: Some(InterveningCondition::RavenousEntry),
        })};
        draw.instructions = vec![Operation::Draw { amount: 1 }];
        let mut draw_row = sample_finding(&draw.id, "front", Some(1), Some("triggered"), vec![]);
        draw_row.ability_id = "trigger:front:n1".into();
        draw_row.event = "permanent.enter.self".into();
        draw_row.capabilities = vec!["keyword.ravenous.entry_x_and_draw".into()];
        draw_row.effect_ops = vec!["draw".into()];
        draw_row.native_ops = vec!["draw".into()];

        let mut card = sample_card(id, "Ravenous entry", vec![CardType::Creature], false, false,
            vec![spell, entry, draw], vec![]);
        card.mana_cost = Some(mana);
        let rows = [entry_row, draw_row];
        let build = |candidate: &CardDefinition| build_card_slots_for_projection(candidate, &rows, &metadata, 6);
        assert!(build(&card).is_ok());
        let mut projected = make_entry(card.clone(), rows.to_vec(), vec![]);
        projected.metadata = metadata.clone();
        let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let mut wrong_counter = card.clone();
        let AbilityKind::Entry { rule: EntryRule::DynamicCounters { counter, .. } } =
            &mut wrong_counter.abilities[1].kind else { panic!("missing counter entry") };
        *counter = CounterKind::Charge;
        assert!(build(&wrong_counter).is_err());
        card.abilities[2].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        assert!(build(&card).is_err());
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
    fn token_grant_source_checks_its_shorter_clause_and_exact_trigger_siblings() {
        use super::super::input::{AbilityIR, FaceIR};
        use artifacts::{AbilityKind, Operation, TargetRequirement, TriggerEvent};
        let opening = "Devoid (This card has no color.)";
        let creation = "Target opponent exiles a card from their graveyard. You create a 1/1 colorless Eldrazi Scion creature token. It has \"Sacrifice this token: Add {C}.\"";
        let oracle_text = format!("{opening}\n{creation}\nDraw a card.");
        let start = opening.chars().count() + 1;
        let end = start + creation.chars().count();
        let record = CardRecord { oracle_text: oracle_text.clone(), ..Default::default() };
        let program = CardProgram { faces: vec![FaceIR { face_id: "front".into(), oracle_text: oracle_text.clone(),
            ..Default::default() }], ..Default::default() };
        let ctx = super::super::context::LoweringContext::new(&record, &program, 6);
        let parent = AbilityIR { provenance: json!({"source_span":{
            "line":2,"start":start,"end":oracle_text.chars().count()
        }}), ..Default::default() };
        let mut sibling = AbilityIR { provenance: json!({"source_span":{
            "line":2,"start":start,"end":end
        }}), ..Default::default() };
        assert!(sacrifice_mana_child_span(&ctx, &parent, &sibling));
        sibling.provenance["source_span"]["end"] = json!(end - 1);
        assert!(!sacrifice_mana_child_span(&ctx, &parent, &sibling));

        let mut native = sample_implicit_spell("test", "front");
        native.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        native.instructions = vec![Operation::GainLife { amount: 1 }];
        sibling.event = "creature.attacks".into();
        sibling.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        sibling.effects = vec![json!({"op":"life","delta":1,"player":"$controller"})];
        assert!(exact_triggered_derivative_sibling(&sibling, &native));
        sibling.event_condition = None;
        assert!(!exact_triggered_derivative_sibling(&sibling, &native));

        native.targets = vec![TargetRequirement::AnyTarget];
        native.instructions = vec![Operation::Damage { amount: 1, target: 0 }];
        sibling.event = "creature.dies.self".into();
        sibling.target_schema = Some(json!({"categories":["player","permanent"],"count":1,
            "predicate":"damageable","zones":["player","battlefield"]}));
        sibling.effects = vec![json!({"op":"damage","amount":1,"source":"$source","target":"$target.0"})];
        assert!(exact_triggered_derivative_sibling(&sibling, &native));
        sibling.effects[0]["source"] = json!("$context.card");
        assert!(!exact_triggered_derivative_sibling(&sibling, &native));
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
