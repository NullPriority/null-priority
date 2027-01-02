//! Parallel projection orchestration, capture/baseline JSONL loading, and program normalization.

use super::*;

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

pub(super) fn run_scoped_chunks<T, R, F>(inputs: &[T], requested_threads: usize, map_item: F) -> Vec<R>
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

pub(super) fn load_baseline_jsonl(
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

pub(super) fn extract_program_metadata(program: &Value) -> ProgramMetadata {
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
pub(super) fn normalize_corpus_program_abilities(program: &mut Value) {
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

