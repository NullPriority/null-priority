//! Parallel strict single-card lowering projection and JSONL capture loader.

use super::input::{CardProgram, CardRecord};
use super::{AbilityFinding, CardProjection, CardStatus, lower_card_record};
use crate::game::artifacts::{CapabilityProfile, CardDefinition, Catalog, TokenDefinition};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::Value;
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
/// `CardStatus::Lowered` result via `artifacts::validation::visit_issues`,
/// sort rows deterministically by `oracle_id`, and attach a canonical SHA-256.
pub fn project_cards_parallel(
    inputs: &[ProjectionInput],
    options: &ProjectionOptions,
) -> ProjectionSummary {
    let cards = project_batch_parallel(inputs, options);
    finalize_summary(cards, options)
}

/// Lower a bounded batch of `ProjectionInput` items in parallel using `std::thread::scope`.
///
/// Designed for streaming 39k-card JSONL runs where callers discard each batch's heavy
/// `CardProgram` trees immediately after lowering into compact `ProjectedCardRow` values.
pub fn project_batch_parallel(
    inputs: &[ProjectionInput],
    options: &ProjectionOptions,
) -> Vec<ProjectedCardRow> {
    let worker_count = options.threads.max(1).min(inputs.len().max(1));
    if inputs.is_empty() {
        Vec::new()
    } else if worker_count == 1 {
        inputs
            .iter()
            .map(|input| project_one(input, options))
            .collect()
    } else {
        let chunk_size = inputs.len().div_ceil(worker_count);
        std::thread::scope(|scope| {
            let handles: Vec<_> = inputs
                .chunks(chunk_size)
                .map(|chunk| {
                    scope.spawn(move || {
                        chunk
                            .iter()
                            .map(|input| project_one(input, options))
                            .collect::<Vec<_>>()
                    })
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
            format!("invalid baseline ProjectionSummary in {}: {error}", path.display())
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
        let mut summary = load_baseline_jsonl(&results_path, schema_version, profile)?;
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
        let input = decode_capture_value(value, path, line_number)?;
        on_input(input)?;
    }

    Ok(())
}

/// Decode one captured JSON object as either `{record, program}` or flattened `CardRecord + program`.
pub fn decode_capture_value(
    value: Value,
    path: &Path,
    line_number: usize,
) -> Result<ProjectionInput, String> {
    let Some(object) = value.as_object() else {
        return Err(format!(
            "line {line_number} of {} must be a JSON object",
            path.display()
        ));
    };

    if object.contains_key("record") && object.contains_key("program") {
        return serde_json::from_value(value).map_err(|error| {
            format!(
                "invalid ProjectionInput on line {line_number} of {}: {error}",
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
            "line {line_number} of {} (oracle_id={oracle_id}) is missing a `program` object",
            path.display()
        ));
    };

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
        let mut ids: std::collections::BTreeMap<String, String> =
            std::collections::BTreeMap::new();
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
    let program: CardProgram = serde_json::from_value(program_value).map_err(|error| {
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
    let record: CardRecord = serde_json::from_value(Value::Object(record_map)).map_err(|error| {
        format!(
            "invalid CardRecord on line {line_number} of {}: {error}",
            path.display()
        )
    })?;

    Ok(ProjectionInput { record, program })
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
    }
}

fn project_one(input: &ProjectionInput, options: &ProjectionOptions) -> ProjectedCardRow {
    let projection: CardProjection =
        lower_card_record(&input.record, &input.program, options.schema_version);
    let mut status = projection.status;
    let mut card_issue = projection.card_issue;
    let mut strict_issues = Vec::new();
    let mut definition_sha256 = None;
    let derivative_count = projection.derivatives.len();

    if status == CardStatus::Lowered {
        match projection.card.as_ref() {
            Some(card) => {
                let issues =
                    validate_lowered_card(card, &projection.derivatives, options);
                if issues.is_empty() {
                    definition_sha256 = compute_definition_sha256(card);
                    if definition_sha256.is_none() {
                        strict_issues.push(
                            "failed to serialize lowered CardDefinition for canonical SHA-256"
                                .to_owned(),
                        );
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

    ProjectedCardRow {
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
    }
}

/// Strict single-card validation using `crate::game::artifacts::validation::visit_issues`
/// as the sole source of truth (zero duplicated mirror validators).
fn validate_lowered_card(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    options: &ProjectionOptions,
) -> Vec<String> {
    let mut issues = Vec::new();
    let catalog = match Catalog::from_lowered_card(
        card.clone(),
        derivatives.to_vec(),
        options.schema_version,
        options.profile,
    ) {
        Ok(catalog) => catalog,
        Err(error) => {
            issues.push(error.to_string());
            return issues;
        }
    };

    if let Err(error) = crate::game::artifacts::validation::visit_issues(
        &catalog,
        |issue| {
            issues.push(issue.detail);
            Ok(())
        },
        |_, _, _, _| {},
    ) {
        issues.push(error.to_string());
    }

    issues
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
