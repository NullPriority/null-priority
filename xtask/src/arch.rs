//! Workspace dependency, adapter, lint-inheritance, and production source budget verifier.

use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::{Value, json};

use crate::{expect_value, read_json_file, set_once, write_json_report};

const HELP: &str = "\
Usage: xtask arch [--metadata-file PATH] [--arch-file PATH] [--manifest-path PATH] [--output PATH] [--offline]";

#[derive(Debug)]
struct ArchOptions {
    metadata_file: Option<PathBuf>,
    arch_file: Option<PathBuf>,
    manifest_path: Option<PathBuf>,
    output: Option<PathBuf>,
    offline: bool,
}

#[derive(Debug)]
struct ForbiddenEdge {
    from: String,
    to: String,
    reason: String,
}

#[derive(Debug)]
struct SourceDebt {
    reason: String,
    max_production_lines: u64,
}

#[derive(Debug)]
struct ArchPolicy {
    tiers: BTreeMap<String, u64>,
    allowed_edges: BTreeMap<String, BTreeSet<String>>,
    adapter_cdylib_crates: BTreeSet<String>,
    external_dep_allowlist: BTreeMap<String, BTreeSet<String>>,
    forbidden_edges: Vec<ForbiddenEdge>,
    require_workspace_lints: bool,
    production_line_limit: Option<u64>,
    legacy_source_debt: BTreeMap<String, SourceDebt>,
}

#[derive(Debug)]
struct Violation {
    code: &'static str,
    crate_name: String,
    detail: String,
}

impl Violation {
    fn to_json(&self) -> Value {
        json!({
            "code": self.code,
            "crate": self.crate_name,
            "detail": self.detail,
        })
    }
}

#[derive(Debug)]
struct MemberDep {
    name: String,
    kind: String,
}

#[derive(Debug)]
struct WorkspaceMember {
    name: String,
    manifest_path: PathBuf,
    has_cdylib: bool,
    dependencies: Vec<MemberDep>,
}

pub(crate) fn run(args: impl Iterator<Item = String>) -> Result<i32, String> {
    let Some(options) = parse_args(args)? else {
        println!("{HELP}");
        return Ok(0);
    };

    let metadata = match &options.metadata_file {
        Some(path) => read_json_file(path)?,
        None => run_cargo_metadata(options.manifest_path.as_deref(), options.offline)?,
    };

    let arch_path = resolve_arch_path(&options, &metadata);
    let policy_json = read_json_file(&arch_path)?;
    let policy = parse_policy(&policy_json)?;

    let mut report = check_metadata(&metadata, &policy)?;
    if let Some(root) = metadata["workspace_root"].as_str() {
        let root_path = Path::new(root);
        if let Some(limit) = policy.production_line_limit {
            let inventory = crate::inventory::scan_root_with_metadata(root_path, &metadata)?;
            apply_source_budget(&mut report, &inventory, limit, &policy.legacy_source_debt)?;
        }
        let mut extra_violations = Vec::new();
        check_manifest_in_coverage(root_path, &metadata, &mut extra_violations)?;
        check_referenced_rust_paths(root_path, &mut extra_violations)?;
        append_violations(&mut report, extra_violations)?;
    } else if policy.production_line_limit.is_some() {
        return Err("source budgets require workspace_root in Cargo metadata".to_owned());
    }
    let passed = report["status"].as_str() == Some("ok");
    write_json_report(options.output.as_deref(), &report)?;
    Ok(if passed { 0 } else { 1 })
}

fn append_violations(report: &mut Value, extra: Vec<Violation>) -> Result<(), String> {
    if extra.is_empty() {
        return Ok(());
    }
    let mut violations = report["violations"]
        .as_array()
        .ok_or("architecture report lacks violations")?
        .clone();
    violations.extend(extra.iter().map(Violation::to_json));
    report["status"] = json!("failed");
    report["violation_count"] = json!(violations.len());
    report["violations"] = json!(violations);
    Ok(())
}

fn manifest_in_references_dir(manifest_text: &str, rel_dir: &str) -> bool {
    for raw_line in manifest_text.lines() {
        let line = raw_line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        for token in line.split_whitespace() {
            let normalized = token.replace('\\', "/");
            if normalized == rel_dir
                || normalized
                    .strip_prefix(rel_dir)
                    .is_some_and(|rest| rest.starts_with('/'))
            {
                return true;
            }
        }
    }
    false
}

fn check_manifest_in_coverage(
    workspace_root: &Path,
    metadata: &Value,
    violations: &mut Vec<Violation>,
) -> Result<(), String> {
    let manifest_path = workspace_root.join("MANIFEST.in");
    let manifest_text = match fs::read_to_string(&manifest_path) {
        Ok(text) => text,
        Err(err) => {
            violations.push(Violation {
                code: "missing_manifest_in",
                crate_name: "MANIFEST.in".to_owned(),
                detail: format!(
                    "cannot read '{}' to verify workspace member coverage: {err}",
                    manifest_path.display()
                ),
            });
            return Ok(());
        }
    };
    let members = extract_workspace_members(metadata)?;
    for member in members {
        let Some(member_dir) = member.manifest_path.parent() else {
            continue;
        };
        let Ok(rel) = member_dir.strip_prefix(workspace_root) else {
            continue;
        };
        let rel_str = rel
            .components()
            .filter_map(|c| c.as_os_str().to_str())
            .collect::<Vec<_>>()
            .join("/");
        if rel_str.is_empty() || rel_str == "." {
            continue;
        }
        if !manifest_in_references_dir(&manifest_text, &rel_str) {
            violations.push(Violation {
                code: "missing_from_manifest_in",
                crate_name: member.name,
                detail: format!(
                    "workspace member directory '{rel_str}' is not referenced in MANIFEST.in"
                ),
            });
        }
    }
    Ok(())
}

fn extract_rust_rs_paths(text: &str) -> BTreeSet<String> {
    let mut found = BTreeSet::new();
    let bytes = text.as_bytes();
    let prefix = b"rust/";
    let mut idx = 0usize;
    while let Some(offset) = bytes[idx..]
        .windows(prefix.len())
        .position(|w| w == prefix)
    {
        let start = idx + offset;
        let mut end = start + prefix.len();
        while end < bytes.len() {
            let b = bytes[end];
            if b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'/' | b'-') {
                end += 1;
            } else {
                break;
            }
        }
        if let Ok(candidate) = std::str::from_utf8(&bytes[start..end])
            && candidate.ends_with(".rs")
        {
            found.insert(candidate.to_owned());
        }
        idx = end.max(start + 1);
    }
    found
}

fn check_referenced_rust_paths(
    workspace_root: &Path,
    violations: &mut Vec<Violation>,
) -> Result<(), String> {
    let mut targets: Vec<PathBuf> = Vec::new();
    let platform_dir = workspace_root.join("platform");
    if platform_dir.is_dir() {
        let mut json_files: Vec<PathBuf> = fs::read_dir(&platform_dir)
            .map_err(|err| format!("failed to read '{}': {err}", platform_dir.display()))?
            .filter_map(|entry| entry.ok().map(|e| e.path()))
            .filter(|path| path.extension().and_then(|e| e.to_str()) == Some("json"))
            .collect();
        json_files.sort();
        targets.extend(json_files);
    }
    for rel in [
        "scripts/quick_gate.py",
        "scripts/native_pack/entry_extensions.py",
    ] {
        let path = workspace_root.join(rel);
        if path.is_file() {
            targets.push(path);
        }
    }

    for target in targets {
        let rel_label = target
            .strip_prefix(workspace_root)
            .ok()
            .map(|p| p.to_string_lossy().replace('\\', "/"))
            .unwrap_or_else(|| target.display().to_string());
        let text = fs::read_to_string(&target)
            .map_err(|err| format!("failed to read '{rel_label}': {err}"))?;
        for rust_path in extract_rust_rs_paths(&text) {
            if !workspace_root.join(&rust_path).is_file() {
                violations.push(Violation {
                    code: "stale_rust_path_reference",
                    crate_name: rel_label.clone(),
                    detail: format!("referenced Rust path '{rust_path}' does not exist on disk"),
                });
            }
        }
    }
    Ok(())
}

fn apply_source_budget(
    report: &mut Value,
    inventory: &Value,
    limit: u64,
    legacy: &BTreeMap<String, SourceDebt>,
) -> Result<(), String> {
    let crates = inventory["crates"]
        .as_array()
        .ok_or("inventory lacks crate totals")?;
    let mut violations = report["violations"]
        .as_array()
        .ok_or("architecture report lacks violations")?
        .clone();
    let mut rows = Vec::new();
    let mut oversized = 0usize;
    let mut counted = BTreeSet::new();
    for item in crates {
        let Some(name) = item["name"].as_str() else {
            continue;
        };
        let production = item["production_lines"]
            .as_u64()
            .ok_or("inventory lacks production line count")?;
        let over = production > limit;
        counted.insert(name.to_owned());
        oversized += usize::from(over);
        let debt = legacy.get(name);
        let grew = debt.is_some_and(|debt| production > debt.max_production_lines);
        let mut row = item.clone();
        row["production_line_limit"] = json!(limit);
        row["over_budget_by"] = json!(production.saturating_sub(limit));
        row["status"] = json!(if !over {
            "within_budget"
        } else if grew {
            "legacy_growth"
        } else if debt.is_some() {
            "legacy_debt"
        } else {
            "over_budget"
        });
        if let Some(debt) = debt {
            row["legacy_reason"] = json!(debt.reason);
            row["legacy_max_production_lines"] = json!(debt.max_production_lines);
            if grew {
                violations.push(Violation {
                    code: "production_source_debt_growth",
                    crate_name: name.to_owned(),
                    detail: format!("{production} authored production physical lines exceed the recorded legacy ceiling {}; reduce this owner before adding more code", debt.max_production_lines),
                }.to_json());
            }
        }
        if over && debt.is_none() {
            violations.push(Violation { code: "production_source_budget", crate_name: name.to_owned(),
                detail: format!("{production} authored production physical lines exceed {limit}; split a coherent owner"),
            }.to_json());
        }
        if !over && debt.is_some() {
            violations.push(
                Violation {
                    code: "obsolete_source_debt",
                    crate_name: name.to_owned(),
                    detail: "package now meets the source budget; remove its legacy debt entry"
                        .to_owned(),
                }
                .to_json(),
            );
        }
        rows.push(row);
    }
    let mut complete = true;
    if let Some(members) = report["workspace_member_names"].as_array() {
        for name in members.iter().filter_map(Value::as_str) {
            if !counted.contains(name) {
                complete = false;
                violations.push(Violation {
                    code: "source_inventory_incomplete",
                    crate_name: name.to_owned(),
                    detail: "workspace member has no source inventory; its budget cannot be verified".to_owned(),
                }.to_json());
            }
        }
    }
    for name in legacy.keys().filter(|name| !counted.contains(*name)) {
        complete = false;
        violations.push(
            Violation {
                code: "missing_source_debt_owner",
                crate_name: name.clone(),
                detail:
                    "legacy source debt has no inventoried owner; remove or correct the stale entry"
                        .to_owned(),
            }
            .to_json(),
        );
    }
    report["source_budget"] = json!({ "maximum_production_lines": limit,
        "all_crates_within_budget": complete && oversized == 0,
        "inventory_complete": complete, "oversized_crates": oversized,
        "method": inventory["method"], "limitations": inventory["limitations"],
        "warnings": inventory["warnings"], "crates": rows });
    report["status"] = json!(if violations.is_empty() {
        "ok"
    } else {
        "failed"
    });
    report["violation_count"] = json!(violations.len());
    report["violations"] = json!(violations);
    Ok(())
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Option<ArchOptions>, String> {
    let mut metadata_file = None;
    let mut arch_file = None;
    let mut manifest_path = None;
    let mut output = None;
    let mut offline = false;

    while let Some(flag) = args.next() {
        match flag.as_str() {
            "-h" | "--help" => return Ok(None),
            "--metadata-file" => {
                set_once(&mut metadata_file, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--arch-file" => {
                set_once(&mut arch_file, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--manifest-path" => {
                set_once(&mut manifest_path, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--output" => {
                set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--offline" if !offline => offline = true,
            "--offline" => return Err("--offline may be supplied only once".to_owned()),
            other => return Err(format!("unknown argument '{other}' for arch\n{HELP}")),
        }
    }

    Ok(Some(ArchOptions {
        metadata_file: metadata_file.map(PathBuf::from),
        arch_file: arch_file.map(PathBuf::from),
        manifest_path: manifest_path.map(PathBuf::from),
        output: output.map(PathBuf::from),
        offline,
    }))
}

fn resolve_arch_path(options: &ArchOptions, metadata: &Value) -> PathBuf {
    if let Some(path) = &options.arch_file {
        return path.clone();
    }
    if let Some(root) = metadata.get("workspace_root").and_then(Value::as_str) {
        let candidate = Path::new(root).join("xtask").join("architecture.json");
        if candidate.is_file() {
            return candidate;
        }
    }
    PathBuf::from("xtask/architecture.json")
}

fn cargo_metadata_command(manifest_path: Option<&Path>, offline: bool) -> Command {
    let mut cmd = Command::new("cargo");
    cmd.args([
        "metadata",
        "--format-version",
        "1",
        "--locked",
        "--all-features",
    ]);
    // Cold workspaces may not have optional dependencies cached. By default,
    // inherit Cargo's network configuration while still checking the full graph.
    if offline {
        cmd.arg("--offline");
    }
    if let Some(path) = manifest_path {
        cmd.arg("--manifest-path").arg(path);
    }
    cmd
}

fn run_cargo_metadata(manifest_path: Option<&Path>, offline: bool) -> Result<Value, String> {
    let output = cargo_metadata_command(manifest_path, offline)
        .output()
        .map_err(|err| format!("failed to execute cargo metadata: {err}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "cargo metadata failed with {}: {}",
            output.status,
            stderr.trim()
        ));
    }

    serde_json::from_slice(&output.stdout)
        .map_err(|err| format!("failed to parse cargo metadata JSON: {err}"))
}

fn parse_policy(value: &Value) -> Result<ArchPolicy, String> {
    let obj = value
        .as_object()
        .ok_or_else(|| "architecture policy must be a JSON object".to_owned())?;

    let tiers_obj = obj
        .get("tiers")
        .and_then(Value::as_object)
        .ok_or_else(|| "architecture policy missing object 'tiers'".to_owned())?;
    let mut tiers = BTreeMap::new();
    for (name, tier_val) in tiers_obj {
        let tier = tier_val
            .as_u64()
            .ok_or_else(|| format!("tier for crate '{name}' must be a non-negative integer"))?;
        tiers.insert(name.clone(), tier);
    }

    let allowed_obj = obj
        .get("allowed_edges")
        .and_then(Value::as_object)
        .ok_or_else(|| "architecture policy missing object 'allowed_edges'".to_owned())?;
    let mut allowed_edges = BTreeMap::new();
    for (from, targets_val) in allowed_obj {
        let targets_arr = targets_val
            .as_array()
            .ok_or_else(|| format!("allowed_edges['{from}'] must be an array of strings"))?;
        let mut set = BTreeSet::new();
        for target in targets_arr {
            let name = target
                .as_str()
                .ok_or_else(|| format!("allowed_edges['{from}'] entry must be a string"))?;
            set.insert(name.to_owned());
        }
        allowed_edges.insert(from.clone(), set);
    }

    let mut adapter_cdylib_crates = BTreeSet::new();
    if let Some(arr) = obj.get("adapter_cdylib_crates") {
        let items = arr
            .as_array()
            .ok_or_else(|| "adapter_cdylib_crates must be an array of strings".to_owned())?;
        for item in items {
            let name = item
                .as_str()
                .ok_or_else(|| "adapter_cdylib_crates entry must be a string".to_owned())?;
            adapter_cdylib_crates.insert(name.to_owned());
        }
    }

    let mut external_dep_allowlist = BTreeMap::new();
    if let Some(map_val) = obj.get("external_dep_allowlist") {
        let map = map_val
            .as_object()
            .ok_or_else(|| "external_dep_allowlist must be an object".to_owned())?;
        for (dep, crates_val) in map {
            let arr = crates_val.as_array().ok_or_else(|| {
                format!("external_dep_allowlist['{dep}'] must be an array of strings")
            })?;
            let mut allow = BTreeSet::new();
            for item in arr {
                let name = item.as_str().ok_or_else(|| {
                    format!("external_dep_allowlist['{dep}'] entry must be a string")
                })?;
                allow.insert(name.to_owned());
            }
            external_dep_allowlist.insert(dep.clone(), allow);
        }
    }

    let mut forbidden_edges = Vec::new();
    if let Some(arr_val) = obj.get("forbidden_edges") {
        let arr = arr_val
            .as_array()
            .ok_or_else(|| "forbidden_edges must be an array".to_owned())?;
        for entry in arr {
            let entry_obj = entry
                .as_object()
                .ok_or_else(|| "forbidden_edges entry must be an object".to_owned())?;
            let from = entry_obj
                .get("from")
                .and_then(Value::as_str)
                .ok_or_else(|| "forbidden_edges entry missing string 'from'".to_owned())?;
            let to = entry_obj
                .get("to")
                .and_then(Value::as_str)
                .ok_or_else(|| "forbidden_edges entry missing string 'to'".to_owned())?;
            let reason = entry_obj
                .get("reason")
                .and_then(Value::as_str)
                .unwrap_or("explicitly forbidden by architecture policy");
            forbidden_edges.push(ForbiddenEdge {
                from: from.to_owned(),
                to: to.to_owned(),
                reason: reason.to_owned(),
            });
        }
    }

    let require_workspace_lints = obj
        .get("require_workspace_lints")
        .and_then(Value::as_bool)
        .unwrap_or(true);

    let production_line_limit = obj
        .get("production_line_limit")
        .map(|value| {
            value
                .as_u64()
                .filter(|limit| *limit > 0)
                .ok_or("production_line_limit must be a positive integer")
        })
        .transpose()?;
    let mut legacy_source_debt = BTreeMap::new();
    if let Some(value) = obj.get("legacy_source_debt") {
        let entries = value
            .as_object()
            .ok_or("legacy_source_debt must be an object")?;
        for (name, value) in entries {
            let reason = value["reason"]
                .as_str()
                .filter(|reason| !reason.trim().is_empty())
                .ok_or("each legacy source debt entry requires a nonempty reason")?;
            let max_production_lines = value["max_production_lines"]
                .as_u64()
                .ok_or("each legacy source debt entry requires max_production_lines")?;
            let limit =
                production_line_limit.ok_or("legacy source debt requires production_line_limit")?;
            if max_production_lines <= limit {
                return Err(format!(
                    "legacy source debt ceiling for '{name}' must exceed the production limit"
                ));
            }
            if !tiers.contains_key(name) {
                return Err(format!("legacy source debt names unknown package '{name}'"));
            }
            legacy_source_debt.insert(
                name.clone(),
                SourceDebt {
                    reason: reason.to_owned(),
                    max_production_lines,
                },
            );
        }
    }

    Ok(ArchPolicy {
        tiers,
        allowed_edges,
        adapter_cdylib_crates,
        external_dep_allowlist,
        forbidden_edges,
        require_workspace_lints,
        production_line_limit,
        legacy_source_debt,
    })
}

fn check_metadata(metadata: &Value, policy: &ArchPolicy) -> Result<Value, String> {
    let members = extract_workspace_members(metadata)?;
    let member_names: BTreeSet<String> = members.iter().map(|m| m.name.clone()).collect();
    let mut violations = Vec::new();

    // 1. Validate policy consistency: allowed_edges must not introduce reverse edges or cycles.
    validate_policy_graph(policy, &mut violations);

    // 2. Build runtime (normal + build) dependency graph over workspace members for cycle detection.
    let mut graph: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    for member in &members {
        graph.entry(member.name.clone()).or_default();

        if !policy.tiers.contains_key(&member.name) {
            violations.push(Violation {
                code: "unknown_member_tier",
                crate_name: member.name.clone(),
                detail: format!(
                    "workspace member '{}' is missing from architecture.json tiers",
                    member.name
                ),
            });
        }

        if !policy.allowed_edges.contains_key(&member.name) {
            violations.push(Violation {
                code: "unknown_member_edges",
                crate_name: member.name.clone(),
                detail: format!(
                    "workspace member '{}' is missing from architecture.json allowed_edges",
                    member.name
                ),
            });
        }

        if member.has_cdylib && !policy.adapter_cdylib_crates.contains(&member.name) {
            violations.push(Violation {
                code: "non_adapter_cdylib",
                crate_name: member.name.clone(),
                detail: format!(
                    "crate '{}' builds a cdylib target but is not listed in adapter_cdylib_crates",
                    member.name
                ),
            });
        }

        if policy.require_workspace_lints {
            check_manifest_lints(&member.name, &member.manifest_path, &mut violations);
        }

        for dep in &member.dependencies {
            let is_runtime_dep = dep.kind == "normal" || dep.kind == "build";

            // Explicit forbidden edges apply to all dependency kinds (normal, build, dev).
            for rule in &policy.forbidden_edges {
                if rule.from == member.name && rule.to == dep.name {
                    violations.push(Violation {
                        code: "forbidden_edge",
                        crate_name: member.name.clone(),
                        detail: format!(
                            "{} -> {} ({}): {}",
                            member.name, dep.name, dep.kind, rule.reason
                        ),
                    });
                }
            }

            // External dependency allowlist (e.g., pyo3 restricted to adapter crates).
            if let Some(allowed_crates) = policy.external_dep_allowlist.get(&dep.name)
                && !allowed_crates.contains(&member.name)
            {
                violations.push(Violation {
                    code: "forbidden_external_dep",
                    crate_name: member.name.clone(),
                    detail: format!(
                        "crate '{}' depends on '{}' ({}), which is only allowed in {:?}",
                        member.name, dep.name, dep.kind, allowed_crates
                    ),
                });
            }

            // Internal workspace member edges.
            if member_names.contains(&dep.name) || policy.tiers.contains_key(&dep.name) {
                if is_runtime_dep {
                    graph
                        .entry(member.name.clone())
                        .or_default()
                        .insert(dep.name.clone());
                }

                if let (Some(&from_tier), Some(&to_tier)) =
                    (policy.tiers.get(&member.name), policy.tiers.get(&dep.name))
                    && from_tier < to_tier
                {
                    violations.push(Violation {
                        code: "reverse_tier_edge",
                        crate_name: member.name.clone(),
                        detail: format!(
                            "reverse tier dependency {} (T{from_tier}) -> {} (T{to_tier}) ({})",
                            member.name, dep.name, dep.kind
                        ),
                    });
                }

                if is_runtime_dep
                    && let Some(allowed) = policy.allowed_edges.get(&member.name)
                    && !allowed.contains(&dep.name)
                {
                    violations.push(Violation {
                        code: "disallowed_edge",
                        crate_name: member.name.clone(),
                        detail: format!(
                            "dependency {} -> {} ({}) is not in allowed_edges",
                            member.name, dep.name, dep.kind
                        ),
                    });
                }
            }
        }
    }

    // 3. Also inspect `resolve.nodes` if present to catch resolved/renamed workspace deps.
    check_resolved_edges(metadata, &member_names, policy, &mut graph, &mut violations);

    // 4. Topological cycle detection (Kahn's algorithm) over normal + build workspace graph.
    let cycle_nodes = detect_cycle_nodes(&graph);
    if !cycle_nodes.is_empty() {
        violations.push(Violation {
            code: "dependency_cycle",
            crate_name: cycle_nodes.join(", "),
            detail: format!(
                "workspace dependency cycle detected involving crates: {}",
                cycle_nodes.join(", ")
            ),
        });
    }

    let status = if violations.is_empty() {
        "ok"
    } else {
        "failed"
    };
    let violation_values: Vec<Value> = violations.iter().map(Violation::to_json).collect();

    Ok(json!({
        "status": status,
        "workspace_members_checked": members.len(),
        "workspace_member_names": member_names,
        "violation_count": violation_values.len(),
        "cycle_nodes": cycle_nodes,
        "violations": violation_values,
    }))
}

fn validate_policy_graph(policy: &ArchPolicy, violations: &mut Vec<Violation>) {
    for (from, targets) in &policy.allowed_edges {
        for to in targets {
            if let (Some(&from_tier), Some(&to_tier)) =
                (policy.tiers.get(from), policy.tiers.get(to))
                && from_tier < to_tier
            {
                violations.push(Violation {
                    code: "policy_reverse_tier_edge",
                    crate_name: from.clone(),
                    detail: format!(
                        "architecture.json allowed_edges permits reverse edge {from} (T{from_tier}) -> {to} (T{to_tier})"
                    ),
                });
            }
        }
    }
    let policy_cycles = detect_cycle_nodes(&policy.allowed_edges);
    if !policy_cycles.is_empty() {
        violations.push(Violation {
            code: "policy_cycle",
            crate_name: policy_cycles.join(", "),
            detail: format!(
                "architecture.json allowed_edges contains a cycle involving: {}",
                policy_cycles.join(", ")
            ),
        });
    }
}

fn extract_workspace_members(metadata: &Value) -> Result<Vec<WorkspaceMember>, String> {
    let member_ids: BTreeSet<&str> = metadata
        .get("workspace_members")
        .and_then(Value::as_array)
        .ok_or_else(|| "cargo metadata missing array 'workspace_members'".to_owned())?
        .iter()
        .filter_map(Value::as_str)
        .collect();

    let packages = metadata
        .get("packages")
        .and_then(Value::as_array)
        .ok_or_else(|| "cargo metadata missing array 'packages'".to_owned())?;

    let mut members = Vec::new();
    for pkg in packages {
        let Some(pkg_id) = pkg.get("id").and_then(Value::as_str) else {
            continue;
        };
        if !member_ids.contains(pkg_id) {
            continue;
        }
        let name = pkg
            .get("name")
            .and_then(Value::as_str)
            .ok_or_else(|| format!("package '{pkg_id}' missing string 'name'"))?
            .to_owned();
        let manifest_path = pkg
            .get("manifest_path")
            .and_then(Value::as_str)
            .ok_or_else(|| format!("package '{name}' missing string 'manifest_path'"))?;

        let has_cdylib = pkg
            .get("targets")
            .and_then(Value::as_array)
            .is_some_and(|targets| {
                targets.iter().any(|target| {
                    target
                        .get("kind")
                        .and_then(Value::as_array)
                        .is_some_and(|kinds| kinds.iter().any(|k| k.as_str() == Some("cdylib")))
                })
            });

        let mut dependencies = Vec::new();
        if let Some(deps) = pkg.get("dependencies").and_then(Value::as_array) {
            for dep in deps {
                let dep_name = dep
                    .get("name")
                    .and_then(Value::as_str)
                    .ok_or_else(|| format!("package '{name}' has dependency missing 'name'"))?;
                let kind = dep.get("kind").and_then(Value::as_str).unwrap_or("normal");
                dependencies.push(MemberDep {
                    name: dep_name.to_owned(),
                    kind: kind.to_owned(),
                });
            }
        }

        members.push(WorkspaceMember {
            name,
            manifest_path: PathBuf::from(manifest_path),
            has_cdylib,
            dependencies,
        });
    }

    members.sort_by(|left, right| left.name.cmp(&right.name));
    Ok(members)
}

fn check_resolved_edges(
    metadata: &Value,
    member_names: &BTreeSet<String>,
    policy: &ArchPolicy,
    graph: &mut BTreeMap<String, BTreeSet<String>>,
    violations: &mut Vec<Violation>,
) {
    let Some(resolve_nodes) = metadata
        .get("resolve")
        .and_then(|r| r.get("nodes"))
        .and_then(Value::as_array)
    else {
        return;
    };
    let Some(packages) = metadata.get("packages").and_then(Value::as_array) else {
        return;
    };

    let id_to_name: BTreeMap<&str, &str> = packages
        .iter()
        .filter_map(|pkg| {
            let id = pkg.get("id")?.as_str()?;
            let name = pkg.get("name")?.as_str()?;
            Some((id, name))
        })
        .collect();

    let mut seen_disallowed = BTreeSet::new();

    for node in resolve_nodes {
        let Some(from_id) = node.get("id").and_then(Value::as_str) else {
            continue;
        };
        let Some(&from_name) = id_to_name.get(from_id) else {
            continue;
        };
        if !member_names.contains(from_name) {
            continue;
        }
        let Some(deps) = node.get("deps").and_then(Value::as_array) else {
            continue;
        };
        for dep in deps {
            let Some(to_id) = dep.get("pkg").and_then(Value::as_str) else {
                continue;
            };
            let Some(&to_name) = id_to_name.get(to_id) else {
                continue;
            };

            let is_non_dev = dep
                .get("dep_kinds")
                .and_then(Value::as_array)
                .is_none_or(|kinds| {
                    kinds.is_empty()
                        || kinds
                            .iter()
                            .any(|k| k.get("kind").and_then(Value::as_str) != Some("dev"))
                });

            if is_non_dev && (member_names.contains(to_name) || policy.tiers.contains_key(to_name))
            {
                let inserted = graph
                    .entry(from_name.to_owned())
                    .or_default()
                    .insert(to_name.to_owned());
                if inserted
                    && let Some(allowed) = policy.allowed_edges.get(from_name)
                    && !allowed.contains(to_name)
                    && seen_disallowed.insert((from_name.to_owned(), to_name.to_owned()))
                {
                    violations.push(Violation {
                        code: "resolved_disallowed_edge",
                        crate_name: from_name.to_owned(),
                        detail: format!(
                            "resolved dependency {from_name} -> {to_name} is not in allowed_edges"
                        ),
                    });
                }
            }
        }
    }
}

fn check_manifest_lints(crate_name: &str, manifest_path: &Path, violations: &mut Vec<Violation>) {
    let contents = match fs::read_to_string(manifest_path) {
        Ok(text) => text,
        Err(err) => {
            violations.push(Violation {
                code: "missing_manifest",
                crate_name: crate_name.to_owned(),
                detail: format!(
                    "cannot read manifest '{}' for lints check: {err}",
                    manifest_path.display()
                ),
            });
            return;
        }
    };

    if !manifest_inherits_workspace_lints(&contents) {
        violations.push(Violation {
            code: "missing_workspace_lints",
            crate_name: crate_name.to_owned(),
            detail: format!(
                "manifest '{}' must declare '[lints]' with 'workspace = true'",
                manifest_path.display()
            ),
        });
    }
}

fn manifest_inherits_workspace_lints(toml_text: &str) -> bool {
    let mut in_lints_section = false;
    for raw_line in toml_text.lines() {
        let line = strip_toml_comment(raw_line).trim();
        if line.is_empty() {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            let header = line[1..line.len() - 1].trim();
            in_lints_section = header == "lints";
            continue;
        }
        if in_lints_section
            && let Some((key, val)) = line.split_once('=')
            && key.trim() == "workspace"
            && val.trim() == "true"
        {
            return true;
        }
        if !in_lints_section
            && let Some((key, val)) = line.split_once('=')
            && key.trim() == "lints.workspace"
            && val.trim() == "true"
        {
            return true;
        }
    }
    false
}

fn strip_toml_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    for (idx, ch) in line.char_indices() {
        if escaped {
            escaped = false;
            continue;
        }
        match ch {
            '\\' if in_double => escaped = true,
            '"' if !in_single => in_double = !in_double,
            '\'' if !in_double => in_single = !in_single,
            '#' if !in_single && !in_double => return &line[..idx],
            _ => {}
        }
    }
    line
}

fn detect_cycle_nodes(graph: &BTreeMap<String, BTreeSet<String>>) -> Vec<String> {
    let mut all_nodes = BTreeSet::new();
    for (from, targets) in graph {
        all_nodes.insert(from.clone());
        for to in targets {
            all_nodes.insert(to.clone());
        }
    }

    let mut indegree: BTreeMap<String, usize> =
        all_nodes.iter().map(|n| (n.clone(), 0usize)).collect();
    for targets in graph.values() {
        for to in targets {
            if let Some(deg) = indegree.get_mut(to) {
                *deg += 1;
            }
        }
    }

    let mut queue: VecDeque<String> = indegree
        .iter()
        .filter_map(|(node, &deg)| (deg == 0).then(|| node.clone()))
        .collect();
    let mut visited = 0usize;

    while let Some(node) = queue.pop_front() {
        visited += 1;
        if let Some(targets) = graph.get(&node) {
            for target in targets {
                if let Some(deg) = indegree.get_mut(target) {
                    *deg -= 1;
                    if *deg == 0 {
                        queue.push_back(target.clone());
                    }
                }
            }
        }
    }

    if visited == all_nodes.len() {
        return Vec::new();
    }

    indegree
        .into_iter()
        .filter_map(|(node, deg)| (deg > 0).then_some(node))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn source_budget_counts_production_and_reports_legacy_debt() {
        let data = json!({"crates":[{"name":"owner", "production_lines":15001,
            "physical_lines":40000, "test_lines":24999}]});
        let mut report = json!({"violations":[]});
        apply_source_budget(&mut report, &data, 15000, &BTreeMap::new()).unwrap();
        assert_eq!(report["violations"][0]["code"], "production_source_budget");
        let debt = BTreeMap::from([(
            "owner".into(),
            SourceDebt {
                reason: "recursive contract".into(),
                max_production_lines: 15001,
            },
        )]);
        report = json!({"violations":[]});
        apply_source_budget(&mut report, &data, 15000, &debt).unwrap();
        assert_eq!(report["status"], "ok");
        assert_eq!(report["source_budget"]["all_crates_within_budget"], false);
    }

    #[test]
    fn source_budget_excludes_tests_and_retires_obsolete_debt() {
        let data = json!({"crates":[{"name":"owner", "production_lines":15000,
            "physical_lines":40000, "test_lines":25000}]});
        let mut report = json!({"violations":[]});
        apply_source_budget(&mut report, &data, 15000, &BTreeMap::new()).unwrap();
        assert_eq!(report["source_budget"]["all_crates_within_budget"], true);
        let debt = BTreeMap::from([(
            "owner".into(),
            SourceDebt {
                reason: "previously oversized".into(),
                max_production_lines: 15001,
            },
        )]);
        apply_source_budget(&mut report, &data, 15000, &debt).unwrap();
        assert_eq!(report["violations"][0]["code"], "obsolete_source_debt");
    }

    #[test]
    fn source_budget_rejects_growth_of_existing_debt() {
        let data = json!({"crates":[{"name":"owner", "production_lines":18001}]});
        let mut report = json!({"violations":[]});
        let debt = BTreeMap::from([(
            "owner".into(),
            SourceDebt {
                reason: "existing coupling".into(),
                max_production_lines: 18000,
            },
        )]);
        apply_source_budget(&mut report, &data, 15000, &debt).unwrap();
        assert_eq!(report["status"], "failed");
        assert_eq!(
            report["violations"][0]["code"],
            "production_source_debt_growth"
        );
        assert_eq!(
            report["source_budget"]["crates"][0]["status"],
            "legacy_growth"
        );
    }

    #[test]
    fn source_budget_rejects_missing_workspace_inventory() {
        let data = json!({"crates":[{"name":"present", "production_lines":12}]});
        let mut report = json!({"violations":[], "workspace_member_names":["present", "missing"]});
        apply_source_budget(&mut report, &data, 15000, &BTreeMap::new()).unwrap();
        assert_eq!(report["status"], "failed");
        assert_eq!(
            report["violations"][0]["code"],
            "source_inventory_incomplete"
        );
        assert_eq!(report["source_budget"]["all_crates_within_budget"], false);
    }
    use crate::unique_temp_dir;

    #[test]
    fn offline_metadata_is_an_explicit_option() {
        let defaults = parse_args(std::iter::empty())
            .expect("parse defaults")
            .expect("options");
        assert!(!defaults.offline);
        let offline = parse_args(["--offline".to_owned()].into_iter())
            .expect("parse offline option")
            .expect("options");
        assert!(offline.offline);
        assert!(parse_args(["--offline", "--offline"].map(str::to_owned).into_iter()).is_err());
    }

    #[test]
    fn metadata_command_keeps_locked_full_graph_in_both_network_modes() {
        for offline in [false, true] {
            let command = cargo_metadata_command(None, offline);
            let arguments: Vec<_> = command.get_args().collect();
            for required in [
                "metadata",
                "--format-version",
                "1",
                "--locked",
                "--all-features",
            ] {
                assert!(arguments.iter().any(|argument| *argument == required));
            }
            assert!(!arguments.iter().any(|argument| *argument == "--no-deps"));
            assert_eq!(
                arguments.iter().any(|argument| *argument == "--offline"),
                offline
            );
        }
    }

    #[test]
    fn manifest_path_remains_one_metadata_argument() {
        let manifest = Path::new("workspace with spaces/Cargo.toml");
        let options = parse_args(
            [
                "--manifest-path",
                "workspace with spaces/Cargo.toml",
                "--offline",
            ]
            .map(str::to_owned)
            .into_iter(),
        )
        .expect("parse manifest and offline option")
        .expect("options");
        let command = cargo_metadata_command(options.manifest_path.as_deref(), options.offline);
        let arguments: Vec<_> = command.get_args().collect();
        let index = arguments
            .iter()
            .position(|argument| *argument == "--manifest-path")
            .expect("manifest path flag");
        assert_eq!(arguments[index + 1], manifest.as_os_str());
    }

    fn sample_policy() -> ArchPolicy {
        let value = json!({
            "schema_version": 1,
            "tiers": {
                "np-rules-native": 0,
                "xtask": 0,
                "np-lowering": 1,
                "null-priority-game-api": 1,
                "np-browser-rules": 1,
                "np-python": 1,
                "null-priority-python-host": 2,
                "null-priority-pyo3-poc": 2
            },
            "allowed_edges": {
                "np-rules-native": [],
                "xtask": [],
                "np-lowering": ["np-rules-native"],
                "null-priority-game-api": ["np-rules-native"],
                "np-browser-rules": ["np-rules-native"],
                "np-python": ["np-rules-native", "np-lowering"],
                "null-priority-python-host": ["null-priority-game-api"],
                "null-priority-pyo3-poc": ["null-priority-game-api"]
            },
            "adapter_cdylib_crates": [
                "np-python",
                "np-browser-rules",
                "null-priority-python-host",
                "null-priority-pyo3-poc"
            ],
            "external_dep_allowlist": {
                "pyo3": ["np-python", "null-priority-python-host", "null-priority-pyo3-poc"]
            },
            "forbidden_edges": [
                {"from": "np-rules-native", "to": "np-lowering", "reason": "no engine->compiler"},
                {"from": "np-rules-native", "to": "pyo3", "reason": "no engine->pyo3"}
            ],
            "require_workspace_lints": true
        });
        parse_policy(&value).expect("parse sample policy")
    }

    fn write_manifest(dir: &Path, name: &str, with_lints: bool) -> String {
        let crate_dir = dir.join(name);
        fs::create_dir_all(&crate_dir).expect("create crate dir");
        let manifest = crate_dir.join("Cargo.toml");
        let body = if with_lints {
            format!("[package]\nname = \"{name}\"\n\n[lints]\nworkspace = true # inherit\n")
        } else {
            format!("[package]\nname = \"{name}\"\n")
        };
        fs::write(&manifest, body).expect("write manifest");
        manifest.to_string_lossy().into_owned()
    }

    fn violation_codes(report: &Value) -> BTreeSet<String> {
        report["violations"]
            .as_array()
            .expect("violations array")
            .iter()
            .filter_map(|v| v["code"].as_str().map(str::to_owned))
            .collect()
    }

    #[test]
    fn valid_graph_passes() {
        let dir = unique_temp_dir("arch-valid");
        let m_rules = write_manifest(&dir, "np-rules-native", true);
        let m_lower = write_manifest(&dir, "np-lowering", true);
        let m_py = write_manifest(&dir, "np-python", true);
        let metadata = json!({
            "workspace_members": ["id-rules", "id-lower", "id-py"],
            "packages": [
                {
                    "id": "id-rules",
                    "name": "np-rules-native",
                    "manifest_path": m_rules,
                    "targets": [{"kind": ["rlib"]}],
                    "dependencies": [{"name": "serde", "kind": null}]
                },
                {
                    "id": "id-lower",
                    "name": "np-lowering",
                    "manifest_path": m_lower,
                    "targets": [{"kind": ["rlib"]}],
                    "dependencies": [{"name": "np-rules-native", "kind": null}]
                },
                {
                    "id": "id-py",
                    "name": "np-python",
                    "manifest_path": m_py,
                    "targets": [{"kind": ["cdylib"]}],
                    "dependencies": [
                        {"name": "np-rules-native", "kind": null},
                        {"name": "np-lowering", "kind": null},
                        {"name": "pyo3", "kind": null}
                    ]
                }
            ]
        });

        let report = check_metadata(&metadata, &sample_policy()).expect("check metadata");
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "ok", "unexpected report: {report}");
        assert_eq!(report["violation_count"], 0);
    }

    #[test]
    fn detects_forged_tier_and_forbidden_edge() {
        let dir = unique_temp_dir("arch-forged");
        let m_rules = write_manifest(&dir, "np-rules-native", true);
        let m_rogue = write_manifest(&dir, "rogue-crate", true);
        let metadata = json!({
            "workspace_members": ["id-rules", "id-rogue"],
            "packages": [
                {
                    "id": "id-rules",
                    "name": "np-rules-native",
                    "manifest_path": m_rules,
                    "targets": [{"kind": ["cdylib"]}],
                    "dependencies": [
                        {"name": "np-lowering", "kind": null},
                        {"name": "pyo3", "kind": "dev"}
                    ]
                },
                {
                    "id": "id-rogue",
                    "name": "rogue-crate",
                    "manifest_path": m_rogue,
                    "targets": [{"kind": ["rlib"]}],
                    "dependencies": []
                }
            ]
        });

        let report = check_metadata(&metadata, &sample_policy()).expect("check metadata");
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "failed");
        let codes = violation_codes(&report);
        assert!(codes.contains("forbidden_edge"));
        assert!(codes.contains("forbidden_external_dep"));
        assert!(codes.contains("reverse_tier_edge"));
        assert!(codes.contains("non_adapter_cdylib"));
        assert!(codes.contains("unknown_member_tier"));
        assert!(codes.contains("unknown_member_edges"));
    }

    #[test]
    fn detects_dependency_cycle() {
        let dir = unique_temp_dir("arch-cycle");
        let m_a = write_manifest(&dir, "np-lowering", true);
        let m_b = write_manifest(&dir, "np-python", true);
        let metadata = json!({
            "workspace_members": ["id-lower", "id-py"],
            "packages": [
                {
                    "id": "id-lower",
                    "name": "np-lowering",
                    "manifest_path": m_a,
                    "targets": [{"kind": ["rlib"]}],
                    "dependencies": [{"name": "np-python", "kind": null}]
                },
                {
                    "id": "id-py",
                    "name": "np-python",
                    "manifest_path": m_b,
                    "targets": [{"kind": ["cdylib"]}],
                    "dependencies": [{"name": "np-lowering", "kind": null}]
                }
            ]
        });

        let report = check_metadata(&metadata, &sample_policy()).expect("check metadata");
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "failed");
        let codes = violation_codes(&report);
        assert!(codes.contains("dependency_cycle"));
        assert!(codes.contains("disallowed_edge"));
    }

    #[test]
    fn detects_missing_workspace_lints() {
        let dir = unique_temp_dir("arch-lints");
        let m_rules = write_manifest(&dir, "np-rules-native", false);
        let metadata = json!({
            "workspace_members": ["id-rules"],
            "packages": [
                {
                    "id": "id-rules",
                    "name": "np-rules-native",
                    "manifest_path": m_rules,
                    "targets": [{"kind": ["rlib"]}],
                    "dependencies": []
                }
            ]
        });

        let report = check_metadata(&metadata, &sample_policy()).expect("check metadata");
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["status"], "failed");
        assert!(violation_codes(&report).contains("missing_workspace_lints"));
    }

    #[test]
    fn current_policy_keeps_program_and_compiler_independent_of_execution() {
        let policy: Value = serde_json::from_str(include_str!("../architecture.json"))
            .expect("read the actual workspace policy");
        let policy = parse_policy(&policy).expect("parse workspace policy");
        let dir = unique_temp_dir("arch-execution-boundary");
        let runtime = write_manifest(&dir, "np-rules-native", true);
        for name in ["np-card-program", "np-lowering"] {
            let manifest = write_manifest(&dir, name, true);
            for kind in [Value::Null, json!("build"), json!("dev")] {
                let metadata = json!({
                    "workspace_members": ["consumer", "runtime"],
                    "packages": [
                        {
                            "id": "consumer", "name": name, "manifest_path": manifest,
                            "targets": [{"kind": ["rlib"]}],
                            "dependencies": [{"name": "np-rules-native", "kind": kind}]
                        },
                        {
                            "id": "runtime", "name": "np-rules-native", "manifest_path": runtime,
                            "targets": [{"kind": ["rlib"]}], "dependencies": []
                        }
                    ]
                });
                let report = check_metadata(&metadata, &policy).expect("check execution edge");
                assert!(
                    violation_codes(&report).contains("forbidden_edge"),
                    "execution dependency escaped policy: {name} {kind}: {report}"
                );
            }
        }
        fs::remove_dir_all(dir).expect("remove fixture manifests");
    }
}
