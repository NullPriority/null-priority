//! Projection baseline vs candidate JSONL drift and regression verifier.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::{expect_value, set_once, write_json_report};

const HELP: &str = "\
Usage: xtask project --baseline PATH --candidate PATH [--frozen-46 PATH] [--output PATH]";

#[derive(Debug)]
struct ProjectOptions {
    baseline: PathBuf,
    candidate: PathBuf,
    frozen_46: Option<PathBuf>,
    output: Option<PathBuf>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct ProjectionRow {
    oracle_id: String,
    commander_legal: bool,
    status: String,
    strict_issues: Vec<String>,
    definition_sha256: Option<String>,
    blocker_class: String,
}

#[derive(Clone, Debug)]
struct FrozenRow {
    expected_status: Option<String>,
    expected_definition_sha256: Option<String>,
}

pub(crate) fn run(args: impl Iterator<Item = String>) -> Result<i32, String> {
    let Some(options) = parse_args(args)? else {
        println!("{HELP}");
        return Ok(0);
    };

    let baseline = load_projection_jsonl(&options.baseline, "baseline")?;
    let candidate = load_projection_jsonl(&options.candidate, "candidate")?;
    let frozen = match &options.frozen_46 {
        Some(path) => Some(load_frozen_jsonl(path)?),
        None => None,
    };

    let report = compare_projections(&baseline, &candidate, frozen.as_ref());
    let passed = report["status"].as_str() == Some("ok");
    write_json_report(options.output.as_deref(), &report)?;
    Ok(if passed { 0 } else { 1 })
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Option<ProjectOptions>, String> {
    let mut baseline = None;
    let mut candidate = None;
    let mut frozen_46 = None;
    let mut output = None;

    while let Some(flag) = args.next() {
        match flag.as_str() {
            "-h" | "--help" => return Ok(None),
            "--baseline" => {
                set_once(&mut baseline, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--candidate" => {
                set_once(&mut candidate, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--frozen-46" => {
                set_once(&mut frozen_46, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--output" => {
                set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?;
            }
            other => return Err(format!("unknown argument '{other}' for project\n{HELP}")),
        }
    }

    let baseline = baseline.ok_or_else(|| format!("--baseline is required\n{HELP}"))?;
    let candidate = candidate.ok_or_else(|| format!("--candidate is required\n{HELP}"))?;

    Ok(Some(ProjectOptions {
        baseline: PathBuf::from(baseline),
        candidate: PathBuf::from(candidate),
        frozen_46: frozen_46.map(PathBuf::from),
        output: output.map(PathBuf::from),
    }))
}

fn load_projection_jsonl(
    path: &Path,
    label: &str,
) -> Result<BTreeMap<String, ProjectionRow>, String> {
    let file = File::open(path)
        .map_err(|err| format!("failed to open {label} JSONL '{}': {err}", path.display()))?;
    let reader = BufReader::new(file);
    let mut rows = BTreeMap::new();

    for (index, line_result) in reader.lines().enumerate() {
        let line_no = index + 1;
        let line = line_result.map_err(|err| {
            format!(
                "failed to read {label} JSONL '{}' line {line_no}: {err}",
                path.display()
            )
        })?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let value: Value = serde_json::from_str(trimmed).map_err(|err| {
            format!(
                "invalid JSON in {label} '{}' line {line_no}: {err}",
                path.display()
            )
        })?;
        let row = parse_projection_row(&value, label, line_no)?;
        if rows.contains_key(&row.oracle_id) {
            return Err(format!(
                "duplicate oracle_id '{}' in {label} '{}' line {line_no}",
                row.oracle_id,
                path.display()
            ));
        }
        rows.insert(row.oracle_id.clone(), row);
    }

    Ok(rows)
}

fn parse_projection_row(
    value: &Value,
    label: &str,
    line_no: usize,
) -> Result<ProjectionRow, String> {
    let obj = value
        .as_object()
        .ok_or_else(|| format!("{label} line {line_no} must be a JSON object"))?;

    let oracle_id = obj
        .get("oracle_id")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|id| !id.is_empty())
        .ok_or_else(|| format!("{label} line {line_no} missing non-empty string 'oracle_id'"))?
        .to_owned();

    let commander_legal = obj
        .get("commander_legal")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            format!("{label} line {line_no} ('{oracle_id}') missing boolean 'commander_legal'")
        })?;

    let status = obj
        .get("status")
        .and_then(Value::as_str)
        .ok_or_else(|| format!("{label} line {line_no} ('{oracle_id}') missing string 'status'"))?;
    if !matches!(status, "lowered" | "blocked_native" | "blocked_upstream") {
        return Err(format!(
            "{label} line {line_no} ('{oracle_id}') has unknown status '{status}'"
        ));
    }

    let mut strict_issues = Vec::new();
    if let Some(issues_val) = obj.get("strict_issues") {
        let arr = issues_val.as_array().ok_or_else(|| {
            format!("{label} line {line_no} ('{oracle_id}') field 'strict_issues' must be an array")
        })?;
        for item in arr {
            let issue = item.as_str().ok_or_else(|| {
                format!(
                    "{label} line {line_no} ('{oracle_id}') strict_issues entries must be strings"
                )
            })?;
            strict_issues.push(issue.to_owned());
        }
    }

    let definition_sha256 = match obj.get("definition_sha256") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.clone()),
        Some(_) => {
            return Err(format!(
                "{label} line {line_no} ('{oracle_id}') field 'definition_sha256' must be a string or null"
            ));
        }
    };

    let blocker_class = match obj.get("blocker_class").and_then(Value::as_str) {
        Some(raw) if !raw.is_empty() => raw.to_owned(),
        _ => derive_blocker_class(obj, status),
    };

    Ok(ProjectionRow {
        oracle_id,
        commander_legal,
        status: status.to_owned(),
        strict_issues,
        definition_sha256,
        blocker_class,
    })
}

fn derive_blocker_class(obj: &serde_json::Map<String, Value>, status: &str) -> String {
    let rejected_native = obj
        .get("rejected_native_count")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    let rejected_upstream = obj
        .get("rejected_upstream_count")
        .and_then(Value::as_u64)
        .unwrap_or(0);

    match status {
        "lowered" => "none",
        "blocked_native" => {
            if rejected_upstream > 0 {
                "mixed_native_upstream"
            } else if rejected_native == 0 {
                "card_level_native"
            } else if rejected_native == 1 {
                "solo_native"
            } else {
                "shared_native"
            }
        }
        "blocked_upstream" => {
            if rejected_native > 0 {
                "mixed_native_upstream"
            } else if rejected_upstream == 0 {
                "card_level_upstream"
            } else if rejected_upstream == 1 {
                "solo_upstream"
            } else {
                "shared_upstream"
            }
        }
        _ => "unknown",
    }
    .to_owned()
}

fn load_frozen_jsonl(path: &Path) -> Result<BTreeMap<String, FrozenRow>, String> {
    let file = File::open(path)
        .map_err(|err| format!("failed to open frozen-46 JSONL '{}': {err}", path.display()))?;
    let reader = BufReader::new(file);
    let mut rows = BTreeMap::new();

    for (index, line_result) in reader.lines().enumerate() {
        let line_no = index + 1;
        let line = line_result.map_err(|err| {
            format!(
                "failed to read frozen-46 JSONL '{}' line {line_no}: {err}",
                path.display()
            )
        })?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let value: Value = serde_json::from_str(trimmed).map_err(|err| {
            format!(
                "invalid JSON in frozen-46 '{}' line {line_no}: {err}",
                path.display()
            )
        })?;
        let obj = value
            .as_object()
            .ok_or_else(|| format!("frozen-46 line {line_no} must be a JSON object"))?;
        let oracle_id = obj
            .get("oracle_id")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|id| !id.is_empty())
            .ok_or_else(|| format!("frozen-46 line {line_no} missing non-empty 'oracle_id'"))?
            .to_owned();
        if rows.contains_key(&oracle_id) {
            return Err(format!(
                "duplicate oracle_id '{oracle_id}' in frozen-46 '{}' line {line_no}",
                path.display()
            ));
        }

        let expected_status = match obj.get("status") {
            None | Some(Value::Null) => None,
            Some(Value::String(s)) => Some(s.clone()),
            Some(_) => {
                return Err(format!(
                    "frozen-46 line {line_no} ('{oracle_id}') 'status' must be a string or null"
                ));
            }
        };
        let expected_definition_sha256 = match obj.get("definition_sha256") {
            None | Some(Value::Null) => None,
            Some(Value::String(s)) => Some(s.clone()),
            Some(_) => {
                return Err(format!(
                    "frozen-46 line {line_no} ('{oracle_id}') 'definition_sha256' must be a string or null"
                ));
            }
        };

        rows.insert(
            oracle_id,
            FrozenRow {
                expected_status,
                expected_definition_sha256,
            },
        );
    }

    Ok(rows)
}

fn compare_projections(
    baseline: &BTreeMap<String, ProjectionRow>,
    candidate: &BTreeMap<String, ProjectionRow>,
    frozen: Option<&BTreeMap<String, FrozenRow>>,
) -> Value {
    let base_keys: BTreeSet<&str> = baseline.keys().map(String::as_str).collect();
    let cand_keys: BTreeSet<&str> = candidate.keys().map(String::as_str).collect();

    let missing_in_candidate: Vec<String> = base_keys
        .difference(&cand_keys)
        .map(|s| (*s).to_owned())
        .collect();
    let extra_in_candidate: Vec<String> = cand_keys
        .difference(&base_keys)
        .map(|s| (*s).to_owned())
        .collect();

    let mut commander_flag_mismatches = Vec::new();
    let mut regressed_from_lowered = Vec::new();
    let mut newly_lowered = Vec::new();
    let mut new_strict_ids = Vec::new();
    let mut resolved_strict_ids = Vec::new();
    let mut new_upstream_ids = Vec::new();
    let mut definition_hash_changes = Vec::new();

    for (id, base_row) in baseline {
        let Some(cand_row) = candidate.get(id) else {
            continue;
        };

        if base_row.commander_legal != cand_row.commander_legal {
            commander_flag_mismatches.push(json!({
                "oracle_id": id,
                "baseline_commander_legal": base_row.commander_legal,
                "candidate_commander_legal": cand_row.commander_legal,
            }));
        }

        match (base_row.status.as_str(), cand_row.status.as_str()) {
            ("lowered", other) if other != "lowered" => regressed_from_lowered.push(id.clone()),
            (other, "lowered") if other != "lowered" => newly_lowered.push(id.clone()),
            _ => {}
        }

        let base_strict = !base_row.strict_issues.is_empty();
        let cand_strict = !cand_row.strict_issues.is_empty();
        if cand_strict && !base_strict {
            new_strict_ids.push(id.clone());
        } else if base_strict && !cand_strict {
            resolved_strict_ids.push(id.clone());
        }

        if cand_row.status == "blocked_upstream" && base_row.status != "blocked_upstream" {
            new_upstream_ids.push(id.clone());
        }

        if base_row.definition_sha256 != cand_row.definition_sha256 {
            definition_hash_changes.push(json!({
                "oracle_id": id,
                "baseline_sha256": base_row.definition_sha256,
                "candidate_sha256": cand_row.definition_sha256,
                "baseline_status": base_row.status,
                "candidate_status": cand_row.status,
            }));
        }
    }

    let mut frozen_violations = Vec::new();
    let mut frozen_hash_changes = Vec::new();
    let frozen_checked = frozen.map_or(0, BTreeMap::len);

    if let Some(frozen_map) = frozen {
        for (id, spec) in frozen_map {
            let Some(cand_row) = candidate.get(id) else {
                frozen_violations.push(json!({
                    "oracle_id": id,
                    "reason": "missing_in_candidate",
                }));
                continue;
            };
            if !baseline.contains_key(id) {
                frozen_violations.push(json!({
                    "oracle_id": id,
                    "reason": "missing_in_baseline",
                }));
            }
            if let Some(expected_status) = &spec.expected_status
                && cand_row.status != *expected_status
            {
                frozen_violations.push(json!({
                    "oracle_id": id,
                    "reason": "status_mismatch",
                    "expected_status": expected_status,
                    "candidate_status": cand_row.status,
                }));
            }
            if let Some(expected_sha) = &spec.expected_definition_sha256
                && cand_row.definition_sha256.as_deref() != Some(expected_sha.as_str())
            {
                frozen_hash_changes.push(json!({
                    "oracle_id": id,
                    "expected_sha256": expected_sha,
                    "candidate_sha256": cand_row.definition_sha256,
                }));
            }
        }
    }

    let baseline_buckets = count_refusal_buckets(baseline);
    let candidate_buckets = count_refusal_buckets(candidate);
    let mut all_bucket_names: BTreeSet<String> = baseline_buckets.keys().cloned().collect();
    all_bucket_names.extend(candidate_buckets.keys().cloned());
    let mut refusal_buckets = serde_json::Map::new();
    for bucket in all_bucket_names {
        let base_count = *baseline_buckets.get(&bucket).unwrap_or(&0);
        let cand_count = *candidate_buckets.get(&bucket).unwrap_or(&0);
        let delta = i64::try_from(cand_count).unwrap_or(i64::MAX)
            - i64::try_from(base_count).unwrap_or(i64::MAX);
        refusal_buckets.insert(
            bucket,
            json!({
                "baseline": base_count,
                "candidate": cand_count,
                "delta": delta,
            }),
        );
    }

    let mut errors = Vec::new();
    if !missing_in_candidate.is_empty() {
        errors.push(format!(
            "{} baseline oracle_id(s) missing in candidate",
            missing_in_candidate.len()
        ));
    }
    if !extra_in_candidate.is_empty() {
        errors.push(format!(
            "{} unexpected extra oracle_id(s) in candidate",
            extra_in_candidate.len()
        ));
    }
    if !commander_flag_mismatches.is_empty() {
        errors.push(format!(
            "{} commander_legal flag mismatch(es)",
            commander_flag_mismatches.len()
        ));
    }
    if !regressed_from_lowered.is_empty() {
        errors.push(format!(
            "{} card(s) regressed from lowered",
            regressed_from_lowered.len()
        ));
    }
    if !new_strict_ids.is_empty() {
        errors.push(format!(
            "{} new strict_issues failure(s)",
            new_strict_ids.len()
        ));
    }
    if !new_upstream_ids.is_empty() {
        errors.push(format!(
            "{} new blocked_upstream card(s)",
            new_upstream_ids.len()
        ));
    }
    if !frozen_violations.is_empty() {
        errors.push(format!(
            "{} frozen-46 violation(s)",
            frozen_violations.len()
        ));
    }

    let status = if errors.is_empty() { "ok" } else { "failed" };

    json!({
        "status": status,
        "baseline_total": baseline.len(),
        "candidate_total": candidate.len(),
        "missing_in_candidate": missing_in_candidate,
        "extra_in_candidate": extra_in_candidate,
        "commander_flag_mismatches": commander_flag_mismatches,
        "regressed_from_lowered": regressed_from_lowered,
        "newly_lowered_count": newly_lowered.len(),
        "newly_lowered": newly_lowered,
        "new_strict_ids": new_strict_ids,
        "resolved_strict_ids": resolved_strict_ids,
        "new_upstream_ids": new_upstream_ids,
        "definition_hash_change_count": definition_hash_changes.len(),
        "definition_hash_changes": definition_hash_changes,
        "refusal_buckets": refusal_buckets,
        "frozen_46_checked": frozen_checked,
        "frozen_46_violations": frozen_violations,
        "frozen_46_hash_changes": frozen_hash_changes,
        "errors": errors,
    })
}

fn count_refusal_buckets(rows: &BTreeMap<String, ProjectionRow>) -> BTreeMap<String, usize> {
    let mut counts = BTreeMap::new();
    for row in rows.values() {
        *counts.entry(row.blocker_class.clone()).or_insert(0) += 1;
    }
    counts
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::unique_temp_dir;
    use std::fs;

    #[test]
    fn rejects_duplicate_oracle_ids() {
        let dir = unique_temp_dir("project-dup");
        let path = dir.join("base.jsonl");
        let body = concat!(
            r#"{"oracle_id":"a","commander_legal":true,"status":"lowered","strict_issues":[]}"#,
            "\n",
            r#"{"oracle_id":"a","commander_legal":true,"status":"lowered","strict_issues":[]}"#,
            "\n"
        );
        fs::write(&path, body).expect("write jsonl");
        let err = load_projection_jsonl(&path, "baseline").expect_err("must reject duplicate");
        let _ = fs::remove_dir_all(&dir);
        assert!(err.contains("duplicate oracle_id"));
    }

    #[test]
    fn passes_monotonic_improvement_and_reports_hash_changes() {
        let dir = unique_temp_dir("project-ok");
        let base_path = dir.join("base.jsonl");
        let cand_path = dir.join("cand.jsonl");
        let frozen_path = dir.join("frozen.jsonl");

        fs::write(
            &base_path,
            concat!(
                r#"{"oracle_id":"c1","commander_legal":true,"status":"lowered","strict_issues":[],"definition_sha256":"aaa"}"#,
                "\n",
                r#"{"oracle_id":"c2","commander_legal":false,"status":"blocked_native","strict_issues":["old"],"definition_sha256":null,"rejected_native_count":1}"#,
                "\n"
            ),
        )
        .expect("write base");
        fs::write(
            &cand_path,
            concat!(
                r#"{"oracle_id":"c1","commander_legal":true,"status":"lowered","strict_issues":[],"definition_sha256":"bbb"}"#,
                "\n",
                r#"{"oracle_id":"c2","commander_legal":false,"status":"lowered","strict_issues":[],"definition_sha256":"ccc"}"#,
                "\n"
            ),
        )
        .expect("write cand");
        fs::write(
            &frozen_path,
            r#"{"oracle_id":"c1","status":"lowered","definition_sha256":"aaa"}"#,
        )
        .expect("write frozen");

        let base = load_projection_jsonl(&base_path, "baseline").expect("load base");
        let cand = load_projection_jsonl(&cand_path, "candidate").expect("load cand");
        let frozen = load_frozen_jsonl(&frozen_path).expect("load frozen");
        let report = compare_projections(&base, &cand, Some(&frozen));
        let _ = fs::remove_dir_all(&dir);

        assert_eq!(report["status"], "ok");
        assert_eq!(report["newly_lowered_count"], 1);
        assert_eq!(report["definition_hash_change_count"], 2);
        assert_eq!(report["refusal_buckets"]["solo_native"]["baseline"], 1);
        assert_eq!(report["refusal_buckets"]["solo_native"]["candidate"], 0);
        assert_eq!(report["refusal_buckets"]["solo_native"]["delta"], -1);
    }

    #[test]
    fn fails_on_regression_strict_upstream_and_commander_drift() {
        let dir = unique_temp_dir("project-fail");
        let base_path = dir.join("base.jsonl");
        let cand_path = dir.join("cand.jsonl");

        fs::write(
            &base_path,
            concat!(
                r#"{"oracle_id":"c1","commander_legal":true,"status":"lowered","strict_issues":[]}"#,
                "\n",
                r#"{"oracle_id":"c2","commander_legal":true,"status":"blocked_native","strict_issues":[]}"#,
                "\n"
            ),
        )
        .expect("write base");
        fs::write(
            &cand_path,
            concat!(
                r#"{"oracle_id":"c1","commander_legal":false,"status":"blocked_upstream","strict_issues":["new"]}"#,
                "\n",
                r#"{"oracle_id":"c3","commander_legal":true,"status":"lowered","strict_issues":[]}"#,
                "\n"
            ),
        )
        .expect("write cand");

        let base = load_projection_jsonl(&base_path, "baseline").expect("load base");
        let cand = load_projection_jsonl(&cand_path, "candidate").expect("load cand");
        let report = compare_projections(&base, &cand, None);
        let _ = fs::remove_dir_all(&dir);

        assert_eq!(report["status"], "failed");
        assert_eq!(report["missing_in_candidate"][0], "c2");
        assert_eq!(report["extra_in_candidate"][0], "c3");
        assert_eq!(report["regressed_from_lowered"][0], "c1");
        assert_eq!(report["new_strict_ids"][0], "c1");
        assert_eq!(report["new_upstream_ids"][0], "c1");
        assert_eq!(
            report["commander_flag_mismatches"].as_array().map(Vec::len),
            Some(1)
        );
    }
}
