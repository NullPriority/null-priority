//! Parity receipt manifest verifier failing honestly on missing files, mismatches, duplicates, or skipped required checks.

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::{expect_value, read_json_file, set_once, write_json_report};

const HELP: &str = "\
Usage: xtask parity --manifest PATH [--base-dir DIR] [--output PATH]";

#[derive(Debug)]
struct ParityOptions {
    manifest: PathBuf,
    base_dir: Option<PathBuf>,
    output: Option<PathBuf>,
}

pub(crate) fn run(args: impl Iterator<Item = String>) -> Result<i32, String> {
    let Some(options) = parse_args(args)? else {
        println!("{HELP}");
        return Ok(0);
    };

    let manifest = read_json_file(&options.manifest)?;
    let base_dir = options
        .base_dir
        .clone()
        .or_else(|| options.manifest.parent().map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."));

    let report = verify_manifest(&manifest, &base_dir);
    let passed = report["status"].as_str() == Some("ok");
    write_json_report(options.output.as_deref(), &report)?;
    Ok(if passed { 0 } else { 1 })
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Option<ParityOptions>, String> {
    let mut manifest = None;
    let mut base_dir = None;
    let mut output = None;

    while let Some(flag) = args.next() {
        match flag.as_str() {
            "-h" | "--help" => return Ok(None),
            "--manifest" => {
                set_once(&mut manifest, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--base-dir" => {
                set_once(&mut base_dir, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--output" => {
                set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?;
            }
            other => return Err(format!("unknown argument '{other}' for parity\n{HELP}")),
        }
    }

    let manifest = manifest.ok_or_else(|| format!("--manifest is required\n{HELP}"))?;
    Ok(Some(ParityOptions {
        manifest: PathBuf::from(manifest),
        base_dir: base_dir.map(PathBuf::from),
        output: output.map(PathBuf::from),
    }))
}

fn verify_manifest(manifest: &Value, base_dir: &Path) -> Value {
    let mut errors = Vec::new();
    let mut files_verified = 0usize;
    let mut checks_passed = 0usize;
    let mut checks_failed = 0usize;
    let mut checks_skipped = 0usize;
    let mut checks_total = 0usize;

    let Some(obj) = manifest.as_object() else {
        errors.push("parity manifest must be a JSON object".to_owned());
        return build_report(0, 0, 0, 0, 0, errors);
    };

    if let Some(sv) = obj.get("schema_version")
        && sv.as_u64().is_none_or(|n| n < 1)
    {
        errors.push("schema_version must be an integer >= 1".to_owned());
    }

    let mut required_check_ids = BTreeSet::new();
    if let Some(req_val) = obj.get("required_checks") {
        match req_val.as_array() {
            Some(items) => {
                for item in items {
                    match item.as_str().map(str::trim).filter(|s| !s.is_empty()) {
                        Some(id) => {
                            if !required_check_ids.insert(id.to_owned()) {
                                errors.push(format!("duplicate required_checks id '{id}'"));
                            }
                        }
                        None => errors
                            .push("required_checks entries must be non-empty strings".to_owned()),
                    }
                }
            }
            None => errors.push("required_checks must be an array of strings".to_owned()),
        }
    }

    // Verify top-level expected/actual and zero-error counts.
    check_expected_actual(obj, "manifest", &mut errors);
    for key in [
        "mismatches",
        "mismatch_count",
        "failures",
        "failure_count",
        "errors",
        "error_count",
    ] {
        if let Some(val) = obj.get(key)
            && let Some(count) = val.as_u64()
            && count > 0
        {
            errors.push(format!("manifest reports non-zero {key}: {count}"));
        }
    }

    // Verify top-level artifact/file references.
    for key in ["artifacts", "files"] {
        if let Some(arr_val) = obj.get(key) {
            match arr_val.as_array() {
                Some(items) => {
                    for (idx, item) in items.iter().enumerate() {
                        verify_file_entry(
                            item,
                            base_dir,
                            &format!("{key}[{idx}]"),
                            &mut files_verified,
                            &mut errors,
                        );
                    }
                }
                None => errors.push(format!("manifest '{key}' must be an array")),
            }
        }
    }

    // Verify unique IDs in optional top-level `cases` / `records` arrays.
    for key in ["cases", "records"] {
        if let Some(arr_val) = obj.get(key) {
            verify_unique_record_ids(arr_val, key, &mut errors);
        }
    }

    // Verify required `checks` array.
    let mut seen_check_ids = BTreeSet::new();
    let mut passed_check_ids = BTreeSet::new();

    match obj.get("checks").and_then(Value::as_array) {
        None => errors.push("manifest missing required array 'checks'".to_owned()),
        Some(checks) if checks.is_empty() => {
            errors.push("manifest contains no checks".to_owned());
        }
        Some(checks) => {
            checks_total = checks.len();
            for (idx, check) in checks.iter().enumerate() {
                let Some(cobj) = check.as_object() else {
                    errors.push(format!("checks[{idx}] must be a JSON object"));
                    continue;
                };
                let id = match cobj
                    .get("id")
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                {
                    Some(id) => id.to_owned(),
                    None => {
                        errors.push(format!("checks[{idx}] missing non-empty string 'id'"));
                        continue;
                    }
                };
                if !seen_check_ids.insert(id.clone()) {
                    errors.push(format!("duplicate check id '{id}'"));
                    continue;
                }

                let required = cobj
                    .get("required")
                    .and_then(Value::as_bool)
                    .unwrap_or_else(|| required_check_ids.contains(&id));

                let status = cobj.get("status").and_then(Value::as_str).unwrap_or("");
                match status {
                    "passed" => {
                        checks_passed += 1;
                        passed_check_ids.insert(id.clone());
                    }
                    "failed" => {
                        checks_failed += 1;
                        errors.push(format!("check '{id}' failed"));
                    }
                    "skipped" => {
                        checks_skipped += 1;
                        if required {
                            errors.push(format!("required check '{id}' was skipped"));
                        }
                    }
                    other => errors.push(format!(
                        "check '{id}' has invalid status '{other}' (expected passed|failed|skipped)"
                    )),
                }

                check_expected_actual(cobj, &format!("check '{id}'"), &mut errors);

                for key in ["mismatch_count", "failure_count", "error_count"] {
                    if let Some(count) = cobj.get(key).and_then(Value::as_u64)
                        && count > 0
                    {
                        errors.push(format!("check '{id}' reports non-zero {key}: {count}"));
                    }
                }
                if required
                    && let Some(skipped) = cobj.get("skipped_count").and_then(Value::as_u64)
                    && skipped > 0
                {
                    errors.push(format!(
                        "required check '{id}' reports non-zero skipped_count: {skipped}"
                    ));
                }

                if let Some(ids_val) = cobj.get("ids") {
                    verify_unique_string_ids(ids_val, &format!("check '{id}'.ids"), &mut errors);
                }

                for path_key in ["artifact_path", "path"] {
                    if let Some(path_val) = cobj.get(path_key) {
                        match path_val.as_str().map(str::trim).filter(|s| !s.is_empty()) {
                            Some(rel) => {
                                let resolved = resolve_path(base_dir, rel);
                                if resolved.is_file() {
                                    files_verified += 1;
                                } else {
                                    errors.push(format!(
                                        "check '{id}' references missing file '{}'",
                                        resolved.display()
                                    ));
                                }
                            }
                            None => errors.push(format!(
                                "check '{id}' field '{path_key}' must be a non-empty string"
                            )),
                        }
                    }
                }
            }
        }
    }

    for req_id in &required_check_ids {
        if !seen_check_ids.contains(req_id) {
            errors.push(format!("required check '{req_id}' is missing from checks"));
        } else if !passed_check_ids.contains(req_id) {
            errors.push(format!("required check '{req_id}' did not pass"));
        }
    }

    check_summary_count(obj, "total_checks", checks_total, &mut errors);
    check_summary_count(obj, "passed_checks", checks_passed, &mut errors);
    check_summary_count(obj, "failed_checks", checks_failed, &mut errors);
    check_summary_count(obj, "skipped_checks", checks_skipped, &mut errors);

    build_report(
        checks_total,
        checks_passed,
        checks_failed,
        checks_skipped,
        files_verified,
        errors,
    )
}

fn check_expected_actual(
    obj: &serde_json::Map<String, Value>,
    scope: &str,
    errors: &mut Vec<String>,
) {
    match (obj.get("expected_count"), obj.get("actual_count")) {
        (None, None) => {}
        (Some(exp_val), Some(act_val)) => {
            let exp = exp_val.as_u64();
            let act = act_val.as_u64();
            match (exp, act) {
                (Some(e), Some(a)) if e != a => {
                    errors.push(format!("{scope} count mismatch: expected {e}, actual {a}"));
                }
                (Some(_), Some(_)) => {}
                _ => errors.push(format!(
                    "{scope} expected_count and actual_count must be non-negative integers"
                )),
            }
        }
        _ => errors.push(format!(
            "{scope} must specify both expected_count and actual_count together"
        )),
    }
}

fn check_summary_count(
    obj: &serde_json::Map<String, Value>,
    key: &str,
    actual: usize,
    errors: &mut Vec<String>,
) {
    if let Some(val) = obj.get(key) {
        match val.as_u64() {
            Some(declared) if declared != u64::try_from(actual).unwrap_or(u64::MAX) => {
                errors.push(format!(
                    "manifest {key} mismatch: declared {declared}, computed {actual}"
                ));
            }
            Some(_) => {}
            None => errors.push(format!("manifest {key} must be a non-negative integer")),
        }
    }
}

fn verify_file_entry(
    entry: &Value,
    base_dir: &Path,
    scope: &str,
    files_verified: &mut usize,
    errors: &mut Vec<String>,
) {
    let (raw_path, required) = match entry {
        Value::String(s) => (s.trim(), true),
        Value::Object(map) => {
            let path = map
                .get("path")
                .and_then(Value::as_str)
                .map(str::trim)
                .unwrap_or("");
            let required = map.get("required").and_then(Value::as_bool).unwrap_or(true);
            (path, required)
        }
        _ => {
            errors.push(format!("{scope} must be a path string or object"));
            return;
        }
    };

    if raw_path.is_empty() {
        errors.push(format!("{scope} has empty file path"));
        return;
    }

    let resolved = resolve_path(base_dir, raw_path);
    if resolved.is_file() {
        *files_verified += 1;
    } else if required {
        errors.push(format!(
            "{scope} references missing file '{}'",
            resolved.display()
        ));
    }
}

fn verify_unique_record_ids(value: &Value, scope: &str, errors: &mut Vec<String>) {
    let Some(items) = value.as_array() else {
        errors.push(format!("{scope} must be an array"));
        return;
    };
    let mut seen = BTreeSet::new();
    for (idx, item) in items.iter().enumerate() {
        let Some(obj) = item.as_object() else {
            errors.push(format!("{scope}[{idx}] must be an object"));
            continue;
        };
        let id = obj
            .get("id")
            .or_else(|| obj.get("oracle_id"))
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty());
        match id {
            Some(id) => {
                if !seen.insert(id.to_owned()) {
                    errors.push(format!("duplicate id '{id}' in {scope}"));
                }
            }
            None => errors.push(format!("{scope}[{idx}] missing non-empty id/oracle_id")),
        }
    }
}

fn verify_unique_string_ids(value: &Value, scope: &str, errors: &mut Vec<String>) {
    let Some(items) = value.as_array() else {
        errors.push(format!("{scope} must be an array of strings"));
        return;
    };
    let mut seen = BTreeSet::new();
    for (idx, item) in items.iter().enumerate() {
        match item.as_str().map(str::trim).filter(|s| !s.is_empty()) {
            Some(id) => {
                if !seen.insert(id.to_owned()) {
                    errors.push(format!("duplicate id '{id}' in {scope}"));
                }
            }
            None => errors.push(format!("{scope}[{idx}] must be a non-empty string")),
        }
    }
}

fn resolve_path(base_dir: &Path, raw: &str) -> PathBuf {
    let path = Path::new(raw);
    if path.is_absolute() {
        path.to_path_buf()
    } else {
        base_dir.join(path)
    }
}

fn build_report(
    checks_total: usize,
    checks_passed: usize,
    checks_failed: usize,
    checks_skipped: usize,
    files_verified: usize,
    errors: Vec<String>,
) -> Value {
    let status = if errors.is_empty() { "ok" } else { "failed" };
    json!({
        "status": status,
        "checks_total": checks_total,
        "checks_passed": checks_passed,
        "checks_failed": checks_failed,
        "checks_skipped": checks_skipped,
        "files_verified": files_verified,
        "error_count": errors.len(),
        "errors": errors,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::unique_temp_dir;
    use std::fs;

    #[test]
    fn valid_manifest_passes() {
        let dir = unique_temp_dir("parity-ok");
        fs::write(dir.join("receipt.json"), "{}").expect("write artifact");
        let manifest = json!({
            "schema_version": 1,
            "required_checks": ["replay", "hash"],
            "expected_count": 2,
            "actual_count": 2,
            "mismatch_count": 0,
            "total_checks": 2,
            "passed_checks": 2,
            "failed_checks": 0,
            "skipped_checks": 0,
            "artifacts": ["receipt.json"],
            "checks": [
                {
                    "id": "replay",
                    "status": "passed",
                    "expected_count": 10,
                    "actual_count": 10,
                    "ids": ["c1", "c2"],
                    "artifact_path": "receipt.json"
                },
                {
                    "id": "hash",
                    "status": "passed",
                    "mismatch_count": 0
                }
            ]
        });

        let report = verify_manifest(&manifest, &dir);
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "ok", "unexpected report: {report}");
        assert_eq!(report["files_verified"], 2);
    }

    #[test]
    fn fails_on_missing_files_mismatches_duplicates_and_skipped_required() {
        let dir = unique_temp_dir("parity-fail");
        let manifest = json!({
            "schema_version": 1,
            "required_checks": ["req_skip", "req_missing"],
            "mismatch_count": 3,
            "artifacts": ["missing.json"],
            "cases": [{"id": "dup"}, {"id": "dup"}],
            "checks": [
                {"id": "req_skip", "status": "skipped", "required": true},
                {"id": "bad_cnt", "status": "passed", "expected_count": 5, "actual_count": 4},
                {"id": "dup_chk", "status": "passed"},
                {"id": "dup_chk", "status": "passed"}
            ]
        });

        let report = verify_manifest(&manifest, &dir);
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "failed");
        let joined = report["errors"]
            .as_array()
            .expect("errors array")
            .iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join("\n");
        assert!(joined.contains("missing file"));
        assert!(joined.contains("mismatch_count: 3"));
        assert!(joined.contains("duplicate id 'dup'"));
        assert!(joined.contains("required check 'req_skip' was skipped"));
        assert!(joined.contains("required check 'req_missing' is missing"));
        assert!(joined.contains("count mismatch: expected 5, actual 4"));
        assert!(joined.contains("duplicate check id 'dup_chk'"));
    }
}
