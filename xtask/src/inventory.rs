//! Rust source inventory using conservative lexical estimates of physical lines.
//!
//! Test-only items are bounded independently; production following an inline test
//! stays production. Strings and comments cannot introduce test attributes or braces.

use std::collections::BTreeMap;
use std::fs;
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::{Value, json};

use crate::{expect_value, set_once, write_json_report};

const HELP: &str = "Usage: xtask inventory --root PATH [--output PATH]";
const EXCLUDED_DIRECTORIES: &[&str] = &[".git", "node_modules", ".venv", "__pycache__"];

#[derive(Debug)]
struct InventoryOptions {
    root: PathBuf,
    output: Option<PathBuf>,
}

#[derive(Debug, Default)]
struct FileMetrics {
    relative_path: String,
    classification: &'static str,
    physical_lines: usize,
    production_lines: usize,
    test_lines: usize,
    generated_lines: usize,
    example_lines: usize,
    test_attr_count: usize,
    derive_count: usize,
    pub_struct_count: usize,
    pub_fn_count: usize,
    is_legacy_w_file: bool,
    is_legacy_bulk_file: bool,
    warnings: Vec<String>,
}

impl FileMetrics {
    fn to_json(&self) -> Value {
        json!({
            "path": self.relative_path,
            "classification": self.classification,
            "physical_lines": self.physical_lines,
            "production_lines": self.production_lines,
            "test_lines": self.test_lines,
            "generated_lines": self.generated_lines,
            "example_lines": self.example_lines,
            "test_attr_count": self.test_attr_count,
            "derive_count": self.derive_count,
            "pub_struct_count": self.pub_struct_count,
            "pub_fn_count": self.pub_fn_count,
            "is_legacy_w_file": self.is_legacy_w_file,
            "is_legacy_bulk_file": self.is_legacy_bulk_file,
            "warnings": self.warnings,
        })
    }
}

#[derive(Default)]
struct Totals {
    files: usize,
    physical: usize,
    production: usize,
    tests: usize,
    generated: usize,
    examples: usize,
}

impl Totals {
    fn add(&mut self, file: &FileMetrics) {
        self.files += 1;
        self.physical += file.physical_lines;
        self.production += file.production_lines;
        self.tests += file.test_lines;
        self.generated += file.generated_lines;
        self.examples += file.example_lines;
    }

    fn to_json(&self) -> Value {
        json!({
            "rust_files": self.files, "physical_lines": self.physical,
            "production_lines": self.production, "test_lines": self.tests,
            "generated_lines": self.generated, "example_lines": self.examples,
        })
    }
}

struct PackageRoot {
    name: String,
    path: PathBuf,
}

pub(crate) fn run(args: impl Iterator<Item = String>) -> Result<i32, String> {
    let Some(options) = parse_args(args)? else {
        println!("{HELP}");
        return Ok(0);
    };
    let report = scan_root(&options.root)?;
    write_json_report(options.output.as_deref(), &report)?;
    Ok(0)
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Option<InventoryOptions>, String> {
    let mut root = None;
    let mut output = None;
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "-h" | "--help" => return Ok(None),
            "--root" => set_once(&mut root, &flag, expect_value(&mut args, &flag)?)?,
            "--output" => set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?,
            other => return Err(format!("unknown argument '{other}' for inventory\n{HELP}")),
        }
    }
    Ok(Some(InventoryOptions {
        root: PathBuf::from(root.ok_or_else(|| format!("--root is required\n{HELP}"))?),
        output: output.map(PathBuf::from),
    }))
}

/// Inventory all source files, retaining unassigned files and the complete totals.
/// Counts are physical lines and lexical estimates, not Rust AST or macro expansion sizes.
pub(crate) fn scan_root(root: &Path) -> Result<Value, String> {
    let root = canonical_inventory_root(root)?;
    match workspace_metadata(&root)? {
        Some(metadata) => scan_root_with_metadata(&root, &metadata),
        None => scan_with_packages(&root, &[], &[]),
    }
}

/// Reuse the exact workspace membership already selected by another command.
pub(crate) fn scan_root_with_metadata(root: &Path, metadata: &Value) -> Result<Value, String> {
    let root = canonical_inventory_root(root)?;
    let packages = package_roots(metadata)?;
    let build_directories = workspace_build_directories(&root, metadata);
    scan_with_packages(&root, &packages, &build_directories)
}

fn canonical_inventory_root(root: &Path) -> Result<PathBuf, String> {
    if !root.is_dir() {
        return Err(format!(
            "inventory root '{}' is not a directory",
            root.display()
        ));
    }
    root.canonicalize()
        .map_err(|error| format!("cannot resolve inventory root: {error}"))
}

fn scan_with_packages(
    root: &Path,
    packages: &[PackageRoot],
    build_directories: &[PathBuf],
) -> Result<Value, String> {
    let mut paths = Vec::new();
    collect_rs_files(root, &mut paths, build_directories)?;
    paths.sort();
    let mut totals = Totals::default();
    let mut crates: BTreeMap<Option<(String, String)>, Totals> = BTreeMap::new();
    let mut files = Vec::with_capacity(paths.len());
    let mut legacy_w_files = Vec::new();
    let mut legacy_bulk_files = Vec::new();
    let (mut test_attrs, mut derives, mut pub_structs, mut pub_fns) = (0, 0, 0, 0);
    let mut warnings = Vec::new();
    for path in paths {
        let relative = path
            .strip_prefix(root)
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        let content = fs::read_to_string(&path)
            .map_err(|error| format!("failed to read '{}': {error}", path.display()))?;
        let name = path
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or("");
        let package = nearest_package(packages, &path);
        let classification_path = package
            .and_then(|package| path.strip_prefix(&package.path).ok())
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        let mut metrics = analyze_source(&classification_path, name, &content);
        metrics.relative_path = relative.clone();
        let owner = package.map(|package| {
            (
                package.name.clone(),
                package
                    .path
                    .strip_prefix(root)
                    .unwrap_or(&package.path)
                    .to_string_lossy()
                    .replace('\\', "/"),
            )
        });
        crates.entry(owner.clone()).or_default().add(&metrics);
        totals.add(&metrics);
        test_attrs += metrics.test_attr_count;
        derives += metrics.derive_count;
        pub_structs += metrics.pub_struct_count;
        pub_fns += metrics.pub_fn_count;
        if metrics.is_legacy_w_file {
            legacy_w_files.push(relative.clone());
        }
        if metrics.is_legacy_bulk_file {
            legacy_bulk_files.push(relative.clone());
        }
        warnings.extend(
            metrics
                .warnings
                .iter()
                .map(|warning| format!("{relative}: {warning}")),
        );
        let mut file = metrics.to_json();
        file["crate"] = owner.as_ref().map_or(Value::Null, |(name, _)| json!(name));
        files.push(file);
    }
    let crate_rows: Vec<Value> = crates
        .into_iter()
        .map(|(owner, totals)| {
            let mut row = totals.to_json();
            row["name"] = owner.as_ref().map_or(Value::Null, |(name, _)| json!(name));
            row["path"] = owner.as_ref().map_or(Value::Null, |(_, path)| json!(path));
            row
        })
        .collect();
    let mut report = totals.to_json();
    report["schema_version"] = json!(2);
    report["root"] = json!(root.to_string_lossy());
    report["method"] =
        json!("physical lines; conservative lexical estimate, not expanded Rust AST");
    report["classification_policy"] = json!(
        "Generated markers/paths and dedicated test/example paths are classified separately. Otherwise only bounded test-only items are excluded; mixed production/test lines remain production. Complex conditional attributes that cannot be proven test-only remain production."
    );
    report["limitations"] = json!([
        "External #[cfg(test)] module reachability is not resolved; external source without a dedicated test path remains a conservative production estimate.",
        "Rust macro expansion and conditional compilation beyond exact test-only attributes are not evaluated.",
    ]);
    report["excluded_directory_names"] = json!(EXCLUDED_DIRECTORIES);
    report["excluded_build_directories"] = json!(build_directories);
    report["test_attr_count"] = json!(test_attrs);
    report["derive_count"] = json!(derives);
    report["pub_struct_count"] = json!(pub_structs);
    report["pub_fn_count"] = json!(pub_fns);
    report["legacy_w_file_count"] = json!(legacy_w_files.len());
    report["legacy_w_files"] = json!(legacy_w_files);
    report["legacy_bulk_file_count"] = json!(legacy_bulk_files.len());
    report["legacy_bulk_files"] = json!(legacy_bulk_files);
    report["warnings"] = json!(warnings);
    report["crates"] = json!(crate_rows);
    report["files"] = json!(files);
    Ok(report)
}

fn nearest_package<'a>(packages: &'a [PackageRoot], path: &Path) -> Option<&'a PackageRoot> {
    packages
        .iter()
        .filter(|package| path.starts_with(&package.path))
        .max_by_key(|package| package.path.components().count())
}

fn workspace_metadata(root: &Path) -> Result<Option<Value>, String> {
    let Some(manifest) = root
        .ancestors()
        .map(|path| path.join("Cargo.toml"))
        .find(|path| path.is_file())
    else {
        return Ok(None);
    };
    let output = Command::new(std::env::var_os("CARGO").unwrap_or_else(|| "cargo".into()))
        .args([
            "metadata",
            "--offline",
            "--locked",
            "--no-deps",
            "--format-version",
            "1",
            "--manifest-path",
        ])
        .arg(&manifest)
        .output()
        .map_err(|error| format!("cannot inspect workspace membership: {error}"))?;
    if !output.status.success() {
        return Err(format!(
            "cannot inspect workspace membership for '{}': {}",
            manifest.display(),
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    let metadata: Value = serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("invalid Cargo metadata: {error}"))?;
    Ok(Some(metadata))
}

fn package_roots(metadata: &Value) -> Result<Vec<PackageRoot>, String> {
    let members = metadata["workspace_members"]
        .as_array()
        .ok_or("Cargo metadata omitted workspace_members")?;
    let packages = metadata["packages"]
        .as_array()
        .ok_or("Cargo metadata omitted packages")?;
    let mut roots = Vec::new();
    for package in packages
        .iter()
        .filter(|package| members.contains(&package["id"]))
    {
        let name = package["name"]
            .as_str()
            .ok_or("workspace package has no name")?;
        let manifest = package["manifest_path"]
            .as_str()
            .ok_or("workspace package has no manifest path")?;
        let path = Path::new(manifest)
            .parent()
            .ok_or("workspace package has no directory")?
            .canonicalize()
            .map_err(|error| format!("cannot resolve package '{name}': {error}"))?;
        roots.push(PackageRoot {
            name: name.to_owned(),
            path,
        });
    }
    // Nested workspace members own their source before the enclosing package.
    roots.sort_by(|left, right| {
        right
            .path
            .components()
            .count()
            .cmp(&left.path.components().count())
            .then_with(|| left.name.cmp(&right.name))
    });
    Ok(roots)
}

fn workspace_build_directories(root: &Path, metadata: &Value) -> Vec<PathBuf> {
    let mut directories = Vec::new();
    if let Some(target) = metadata["target_directory"].as_str() {
        directories.push(PathBuf::from(target));
    }
    if let Some(workspace) = metadata["workspace_root"].as_str() {
        // Cargo may be configured to build elsewhere while a previous default
        // build cache remains at the workspace root. Nested src/target is code.
        directories.push(Path::new(workspace).join("target"));
    }
    let mut resolved = Vec::new();
    for directory in directories {
        let directory = if directory.is_relative() {
            root.join(directory)
        } else {
            directory
        };
        if let Ok(canonical) = directory.canonicalize() {
            resolved.push(canonical);
        }
        resolved.push(directory);
    }
    resolved.sort();
    resolved.dedup();
    resolved
}

fn collect_rs_files(
    dir: &Path,
    out: &mut Vec<PathBuf>,
    build_directories: &[PathBuf],
) -> Result<(), String> {
    let mut paths = fs::read_dir(dir)
        .map_err(|error| format!("failed to list '{}': {error}", dir.display()))?
        .map(|entry| entry.map(|entry| entry.path()))
        .collect::<Result<Vec<_>, _>>()
        .map_err(|error| format!("failed to read '{}': {error}", dir.display()))?;
    paths.sort();
    for path in paths {
        if path.is_dir() {
            let name = path
                .file_name()
                .and_then(|name| name.to_str())
                .unwrap_or("");
            if !EXCLUDED_DIRECTORIES.contains(&name) && !build_directories.contains(&path) {
                collect_rs_files(&path, out, build_directories)?;
            }
        } else if path.extension().and_then(|extension| extension.to_str()) == Some("rs") {
            out.push(path);
        }
    }
    Ok(())
}

fn classification(path: &str, name: &str, content: &str) -> &'static str {
    let lower = name.to_ascii_lowercase();
    let parts: Vec<&str> = path.split('/').collect();
    let generated_header = content
        .lines()
        .take(12)
        .take_while(|line| line.trim().is_empty() || line.trim_start().starts_with("//"))
        .any(|line| {
            let Some(comment) = line.trim_start().strip_prefix("//") else {
                return false;
            };
            let comment = comment
                .trim_start_matches(['/', '!'])
                .trim_start()
                .to_ascii_lowercase();
            [
                "@generated",
                "generated by",
                "generated from",
                "generated file",
                "automatically generated",
                "this file is generated",
                "this file is automatically generated",
            ]
            .iter()
            .any(|prefix| comment.starts_with(prefix))
        });
    if parts.contains(&"generated")
        || lower == "generated.rs"
        || lower.starts_with("generated_")
        || lower.ends_with("_generated.rs")
        || generated_header
    {
        "generated"
    } else if parts.contains(&"tests")
        || lower == "tests.rs"
        || lower.starts_with("test_")
        || lower.ends_with("_tests.rs")
    {
        "dedicated_test"
    } else if parts.contains(&"examples") || parts.contains(&"benches") {
        "example_or_benchmark"
    } else {
        "authored"
    }
}

fn analyze_source(relative_path: &str, file_name: &str, content: &str) -> FileMetrics {
    let (masked, mut warnings) = mask_non_code(content);
    let ranges = test_item_ranges(&masked, &mut warnings);
    let physical_lines = content.lines().count();
    let class = classification(relative_path, file_name, content);
    let mut metrics = FileMetrics {
        relative_path: relative_path.to_owned(),
        classification: class,
        physical_lines,
        is_legacy_w_file: has_legacy_wave_pattern(file_name),
        is_legacy_bulk_file: file_name.to_ascii_lowercase().contains("bulk"),
        warnings,
        ..FileMetrics::default()
    };
    match class {
        "generated" => metrics.generated_lines = physical_lines,
        "dedicated_test" => metrics.test_lines = physical_lines,
        "example_or_benchmark" => metrics.example_lines = physical_lines,
        _ => {
            let mut covered = vec![false; masked.len()];
            for range in ranges {
                covered[range].fill(true);
            }
            let mut start = 0;
            for line in content.split_inclusive('\n') {
                let end = start + line.len();
                let is_test = covered[start..end].iter().any(|covered| *covered)
                    && (start..end)
                        .all(|index| covered[index] || masked[index].is_ascii_whitespace());
                if is_test {
                    metrics.test_lines += 1;
                } else {
                    metrics.production_lines += 1;
                }
                start = end;
            }
        }
    }
    let lexical = String::from_utf8_lossy(&masked);
    for line in lexical.lines() {
        let trimmed = line.trim_start();
        metrics.test_attr_count += trimmed.matches("#[test]").count();
        metrics.derive_count += trimmed.matches("derive(").count();
        metrics.pub_struct_count += usize::from(is_pub_struct_decl(trimmed));
        metrics.pub_fn_count += usize::from(is_pub_fn_decl(trimmed));
    }
    metrics
}

fn blank(bytes: &mut [u8], start: usize, end: usize) {
    for byte in &mut bytes[start..end] {
        if *byte != b'\n' && *byte != b'\r' {
            *byte = b' ';
        }
    }
}

fn mask_non_code(content: &str) -> (Vec<u8>, Vec<String>) {
    let source = content.as_bytes();
    let mut out = source.to_vec();
    let mut warnings = Vec::new();
    let mut index = 0;
    while index < source.len() {
        let start = index;
        if source[index..].starts_with(b"//") {
            while index < source.len() && source[index] != b'\n' {
                index += 1;
            }
            blank(&mut out, start, index);
        } else if source[index..].starts_with(b"/*") {
            let mut depth = 1;
            index += 2;
            while index < source.len() && depth > 0 {
                if source[index..].starts_with(b"/*") {
                    depth += 1;
                    index += 2;
                } else if source[index..].starts_with(b"*/") {
                    depth -= 1;
                    index += 2;
                } else {
                    index += 1;
                }
            }
            if depth > 0 {
                warnings.push(format!("unterminated block comment at byte {start}"));
            }
            blank(&mut out, start, index);
        } else if let Some((opening, hashes)) = raw_string_open(source, index) {
            index = opening + 1;
            let mut closed = false;
            while index < source.len() {
                if source[index] == b'"'
                    && source
                        .get(index + 1..index + 1 + hashes)
                        .is_some_and(|tail| tail.iter().all(|byte| *byte == b'#'))
                {
                    index += 1 + hashes;
                    closed = true;
                    break;
                }
                index += 1;
            }
            if !closed {
                warnings.push(format!("unterminated raw string at byte {start}"));
            }
            blank(&mut out, start, index);
        } else if source[index] == b'"' {
            index += 1;
            let mut closed = false;
            while index < source.len() {
                if source[index] == b'\\' {
                    index = (index + 2).min(source.len());
                } else if source[index] == b'"' {
                    index += 1;
                    closed = true;
                    break;
                } else {
                    index += 1;
                }
            }
            if !closed {
                warnings.push(format!("unterminated string at byte {start}"));
            }
            blank(&mut out, start, index);
        } else if source[index] == b'\''
            && let Some(end) = char_literal_end(source, index)
        {
            index = end;
            blank(&mut out, start, index);
        } else {
            index += 1;
        }
    }
    (out, warnings)
}

fn raw_string_open(source: &[u8], start: usize) -> Option<(usize, usize)> {
    if start > 0 && (source[start - 1].is_ascii_alphanumeric() || source[start - 1] == b'_') {
        return None;
    }
    let mut index = start;
    if matches!(source.get(index), Some(b'b' | b'c')) {
        index += 1;
    }
    if source.get(index) != Some(&b'r') {
        return None;
    }
    index += 1;
    let hashes_start = index;
    while source.get(index) == Some(&b'#') {
        index += 1;
    }
    (source.get(index) == Some(&b'"')).then_some((index, index - hashes_start))
}

fn char_literal_end(source: &[u8], start: usize) -> Option<usize> {
    let mut index = start + 1;
    if source.get(index) == Some(&b'\\') {
        index += 1;
        match source.get(index)? {
            b'u' => {
                index += 1;
                if source.get(index) != Some(&b'{') {
                    return None;
                }
                while source
                    .get(index)
                    .is_some_and(|byte| *byte != b'}' && *byte != b'\n')
                {
                    index += 1;
                }
                if source.get(index) != Some(&b'}') {
                    return None;
                }
                index += 1;
            }
            b'x' => index += 3,
            _ => index += 1,
        }
    } else {
        let first = *source.get(index)?;
        if first == b'\n' || first == b'\'' {
            return None;
        }
        index += if first < 0x80 {
            1
        } else if first < 0xe0 {
            2
        } else if first < 0xf0 {
            3
        } else {
            4
        };
    }
    (source.get(index) == Some(&b'\'')).then_some(index + 1)
}

fn skip_space(bytes: &[u8], mut index: usize) -> usize {
    while bytes.get(index).is_some_and(u8::is_ascii_whitespace) {
        index += 1;
    }
    index
}

fn balanced_end(bytes: &[u8], start: usize, open: u8, close: u8) -> Option<usize> {
    let mut depth = 0;
    for (offset, byte) in bytes[start..].iter().enumerate() {
        if *byte == open {
            depth += 1;
        } else if *byte == close {
            depth -= 1;
            if depth == 0 {
                return Some(start + offset + 1);
            }
        }
    }
    None
}

fn test_item_ranges(bytes: &[u8], warnings: &mut Vec<String>) -> Vec<Range<usize>> {
    let mut ranges = Vec::new();
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index] != b'#' {
            index += 1;
            continue;
        }
        let start = index;
        let mut cursor = index;
        let mut test_only = false;
        loop {
            if bytes.get(cursor) != Some(&b'#') {
                break;
            }
            let inner = bytes.get(cursor + 1) == Some(&b'!');
            let opening = cursor + if inner { 2 } else { 1 };
            if bytes.get(opening) != Some(&b'[') {
                break;
            }
            let Some(end) = balanced_end(bytes, opening, b'[', b']') else {
                warnings.push(format!(
                    "unclosed attribute at byte {cursor}; retained as production"
                ));
                return ranges;
            };
            let compact: Vec<u8> = bytes[opening + 1..end - 1]
                .iter()
                .copied()
                .filter(|byte| !byte.is_ascii_whitespace())
                .collect();
            let marks_test = compact == b"test" || compact == b"cfg(test)";
            if inner && marks_test {
                let depth = bytes[..cursor]
                    .iter()
                    .fold(0isize, |depth, byte| match byte {
                        b'{' => depth + 1,
                        b'}' => depth - 1,
                        _ => depth,
                    });
                if depth == 0 {
                    return vec![0..bytes.len()];
                }
            }
            test_only |= !inner && marks_test;
            cursor = skip_space(bytes, end);
        }
        if test_only {
            if let Some(end) = item_end(bytes, cursor) {
                ranges.push(start..end);
            } else {
                warnings.push(format!(
                    "cannot bound test-only item at byte {start}; retained as production"
                ));
            }
        }
        index = cursor.max(index + 1);
    }
    ranges
}

fn item_end(bytes: &[u8], start: usize) -> Option<usize> {
    let mut cursor = start;
    let kind = loop {
        cursor = skip_space(bytes, cursor);
        let begin = cursor;
        while bytes
            .get(cursor)
            .is_some_and(|byte| byte.is_ascii_alphanumeric() || *byte == b'_')
        {
            cursor += 1;
        }
        if cursor == begin {
            return None;
        }
        let token = &bytes[begin..cursor];
        if token == b"pub" {
            cursor = skip_space(bytes, cursor);
            if bytes.get(cursor) == Some(&b'(') {
                cursor = balanced_end(bytes, cursor, b'(', b')')?;
            }
        } else if matches!(token, b"async" | b"unsafe" | b"extern" | b"default") {
            continue;
        } else if token == b"const" {
            let next = skip_space(bytes, cursor);
            let end = bytes[next..]
                .iter()
                .position(|byte| !byte.is_ascii_alphanumeric() && *byte != b'_')
                .map_or(bytes.len(), |offset| next + offset);
            if matches!(&bytes[next..end], b"fn" | b"unsafe" | b"extern") {
                continue;
            }
            break token;
        } else {
            break token;
        }
    };
    let semicolon_item = matches!(kind, b"use" | b"type" | b"const" | b"static");
    if !semicolon_item
        && !matches!(
            kind,
            b"fn" | b"mod" | b"struct" | b"enum" | b"union" | b"impl" | b"trait" | b"macro_rules"
        )
    {
        return None;
    }
    let (mut parens, mut brackets, mut angles) = (0usize, 0usize, 0usize);
    while cursor < bytes.len() {
        match bytes[cursor] {
            b'(' => parens += 1,
            b')' => parens = parens.saturating_sub(1),
            b'[' => brackets += 1,
            b']' => brackets = brackets.saturating_sub(1),
            b'<' if parens == 0 && brackets == 0 => angles += 1,
            b'>' if cursor == 0 || bytes[cursor - 1] != b'-' => angles = angles.saturating_sub(1),
            b'{' if parens == 0 && brackets == 0 => {
                let end = balanced_end(bytes, cursor, b'{', b'}')?;
                if !semicolon_item && angles == 0 {
                    return Some(end);
                }
                cursor = end;
                continue;
            }
            b';' if parens == 0 && brackets == 0 => return Some(cursor + 1),
            _ => {}
        }
        cursor += 1;
    }
    None
}

fn is_pub_struct_decl(trimmed: &str) -> bool {
    let Some(rest) = trimmed.strip_prefix("pub ") else {
        return false;
    };
    rest.trim_start()
        .strip_prefix("struct")
        .is_some_and(|after| {
            after.starts_with(|character: char| character.is_ascii_whitespace() || character == '<')
        })
}

fn is_pub_fn_decl(trimmed: &str) -> bool {
    let Some(mut rest) = trimmed.strip_prefix("pub ") else {
        return false;
    };
    loop {
        rest = rest.trim_start();
        if let Some(after) = rest
            .strip_prefix("const ")
            .or_else(|| rest.strip_prefix("async "))
            .or_else(|| rest.strip_prefix("unsafe "))
        {
            rest = after;
        } else {
            break;
        }
    }
    rest.strip_prefix("fn").is_some_and(|after| {
        after.starts_with(|character: char| character.is_ascii_whitespace() || character == '<')
    })
}

fn has_legacy_wave_pattern(file_name: &str) -> bool {
    let lower = file_name.to_ascii_lowercase();
    let bytes = lower.as_bytes();
    for i in 0..bytes.len() {
        if bytes[i] == b'w' && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric()) {
            let mut j = i + 1;
            while j < bytes.len() && bytes[j].is_ascii_digit() {
                j += 1;
            }
            if j > i + 1 && j < bytes.len() && bytes[j] == b'_' {
                return true;
            }
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::unique_temp_dir;

    fn assert_partition(file: &FileMetrics) {
        assert_eq!(
            file.physical_lines,
            file.production_lines + file.test_lines + file.generated_lines + file.example_lines
        );
    }

    #[test]
    fn scans_metrics_and_legacy_filenames() {
        let dir = unique_temp_dir("inventory-scan");
        let sub = dir.join("lowering");
        fs::create_dir_all(&sub).expect("create subdir");
        fs::write(sub.join("w8_bulk_01.rs"), concat!(
            "#[derive(Clone, Debug)]\npub struct Foo {\n    x: u32,\n}\n",
            "pub fn bar() {}\npub const fn baz() -> u32 { 1 }\npub(crate) fn hidden() {}\n",
            "// pub fn commented_out() {}\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn works() {}\n}\n",
        )).expect("write legacy file");
        fs::write(sub.join("clean.rs"), "pub struct Clean;\n").expect("write clean file");
        let report = scan_root(&dir).expect("scan root");
        let _ = fs::remove_dir_all(&dir);
        assert_eq!(report["rust_files"], 2);
        assert_eq!(report["physical_lines"], 14);
        assert_eq!(report["production_lines"], 9);
        assert_eq!(report["test_lines"], 5);
        assert_eq!(report["test_attr_count"], 1);
        assert_eq!(report["derive_count"], 1);
        assert_eq!(report["pub_struct_count"], 2);
        assert_eq!(report["pub_fn_count"], 2);
        assert_eq!(report["legacy_w_files"][0], "lowering/w8_bulk_01.rs");
        assert_eq!(report["legacy_bulk_file_count"], 1);
        assert!(report["crates"][0]["name"].is_null());
    }

    #[test]
    fn interleaved_tests_do_not_hide_later_production() {
        let file = analyze_source(
            "src/lib.rs",
            "lib.rs",
            concat!(
                "pub fn before() {}\n",
                "#[cfg(test)]\nmod checks {\n #[test] fn works() {}\n}\n",
                "pub fn between() {}\n",
                "#[test]\nfn standalone() {}\n",
                "pub fn after() {}\n",
            ),
        );
        assert_eq!(
            (file.physical_lines, file.production_lines, file.test_lines),
            (9, 3, 6)
        );
        assert!(file.warnings.is_empty());
        assert_partition(&file);
        let mixed = analyze_source(
            "lib.rs",
            "lib.rs",
            "#[test] fn check() {} pub fn live() {}\n",
        );
        assert_eq!((mixed.production_lines, mixed.test_lines), (1, 0));
    }

    #[test]
    fn literals_and_nested_comments_cannot_change_test_boundaries() {
        let text = concat!(
            "const TEXT: &str = r###\"#[cfg(test)] { \\\" }\"###;\n",
            "/* #[test] /* nested } */ { */\n",
            "#[cfg(test)]\nmod checks {\n",
            " const TEXT: &str = br##\"} #[cfg(test)] {\n} #\"##;\n",
            " fn helper<'a>(value: &'a str) { let _ = ('}', '\\u{007b}', value); }\n",
            "}\n",
            "pub fn still_production() {}\n",
        );
        let file = analyze_source("lib.rs", "lib.rs", text);
        assert_eq!(
            (file.physical_lines, file.production_lines, file.test_lines),
            (9, 3, 6)
        );
        assert_eq!(file.test_attr_count, 0);
        assert!(file.warnings.is_empty(), "{:?}", file.warnings);
        assert_partition(&file);
    }

    #[test]
    fn dedicated_generated_and_example_files_retain_all_lines() {
        for (path, kind) in [
            ("tests/native.rs", "dedicated_test"),
            ("src/query_tests.rs", "dedicated_test"),
            ("src/generated/types.rs", "generated"),
            ("src/generated.rs", "generated"),
            ("examples/demo.rs", "example_or_benchmark"),
            ("benches/search.rs", "example_or_benchmark"),
        ] {
            let name = path.rsplit('/').next().expect("filename");
            let file = analyze_source(path, name, "// fixture\npub fn run() {}\n");
            assert_eq!(file.classification, kind);
            assert_eq!(file.production_lines, 0);
            assert_partition(&file);
        }
        let file = analyze_source(
            "src/data.rs",
            "data.rs",
            "// @generated by generator\npub const VALUE: usize = 1;\n",
        );
        assert_eq!(file.generated_lines, 2);
        assert_partition(&file);
        let documentation_header = analyze_source(
            "src/wire.rs",
            "wire.rs",
            "//! Generated by schema.rs.\npub struct Message;\n",
        );
        assert_eq!(documentation_header.generated_lines, 2);
        assert_partition(&documentation_header);
        let source_header = analyze_source(
            "src/contract.rs",
            "contract.rs",
            "// Generated from canonical_schema.json.\npub struct Contract;\n",
        );
        assert_eq!(source_header.generated_lines, 2);
        assert_partition(&source_header);
        let literal = analyze_source(
            "src/example_text.rs",
            "example_text.rs",
            "const TEXT: &str = r#\"example\n// @generated by generator\n\"#;\n",
        );
        assert_eq!(literal.production_lines, 3);
        assert_partition(&literal);
    }

    #[test]
    fn scanning_a_test_directory_keeps_its_path_classification() {
        let directory = unique_temp_dir("inventory-test-root");
        let tests = directory.join("tests");
        fs::create_dir_all(&tests).expect("create tests directory");
        fs::write(tests.join("helper.rs"), "pub fn fixture() {}\n").expect("write helper");
        let report = scan_root(&tests).expect("scan dedicated tests");
        let _ = fs::remove_dir_all(&directory);
        assert_eq!(report["physical_lines"], 1);
        assert_eq!(report["test_lines"], 1);
        assert_eq!(report["production_lines"], 0);
        assert_eq!(report["files"][0]["path"], "helper.rs");
    }

    #[test]
    fn unknown_and_conditional_test_shapes_stay_conservative() {
        let file = analyze_source(
            "lib.rs",
            "lib.rs",
            concat!(
                "#[cfg(any(test, feature = \"public-fixtures\"))]\npub fn shared() {}\n",
                "#[cfg(test)]\ninclude!(\"fixtures.rs\");\n",
            ),
        );
        assert_eq!(file.production_lines, 4);
        assert_eq!(file.warnings.len(), 1);
        let unclosed = analyze_source("lib.rs", "lib.rs", "#[cfg(test)]\nmod broken {\n");
        assert_eq!(unclosed.production_lines, 2);
        assert_eq!(unclosed.warnings.len(), 1);
        assert_partition(&unclosed);
    }

    #[test]
    fn test_imports_are_bounded_at_their_semicolon() {
        let file = analyze_source(
            "lib.rs",
            "lib.rs",
            "#[cfg(test)]\nuse std::{fmt, io};\npub fn after() {}\n",
        );
        assert_eq!((file.production_lines, file.test_lines), (1, 2));
        assert_partition(&file);
    }

    #[test]
    fn const_function_qualifiers_and_line_breaks_preserve_the_item_boundary() {
        let file = analyze_source(
            "lib.rs",
            "lib.rs",
            "#[cfg(test)]\npub const unsafe fn\nfixture() {}\npub fn after() {}\n",
        );
        assert_eq!((file.production_lines, file.test_lines), (1, 3));
        assert!(file.warnings.is_empty());
        assert_partition(&file);
    }

    #[test]
    fn nearest_workspace_member_owns_nested_sources() {
        let packages = [
            PackageRoot {
                name: "parent".into(),
                path: PathBuf::from("workspace"),
            },
            PackageRoot {
                name: "nested".into(),
                path: PathBuf::from("workspace/child"),
            },
        ];
        assert_eq!(
            nearest_package(&packages, Path::new("workspace/child/src/lib.rs"))
                .map(|package| package.name.as_str()),
            Some("nested")
        );
        assert_eq!(
            nearest_package(&packages, Path::new("workspace/childish/src/lib.rs"))
                .map(|package| package.name.as_str()),
            Some("parent")
        );
        assert!(nearest_package(&packages, Path::new("unassigned/lib.rs")).is_none());
    }

    #[test]
    fn supplied_metadata_controls_membership_without_invoking_cargo() {
        let directory = unique_temp_dir("inventory-supplied-metadata");
        let member = directory.join("member");
        fs::create_dir_all(member.join("src")).expect("create member source directory");
        // The supplied metadata must be sufficient even when a new Cargo query
        // would fail. No scanner should silently substitute another workspace.
        fs::write(
            directory.join("Cargo.toml"),
            "intentionally invalid Cargo manifest",
        )
        .expect("write invalid root manifest");
        fs::write(member.join("src/lib.rs"), "pub fn production() {}\n")
            .expect("write member source");
        fs::write(directory.join("unassigned.rs"), "pub fn retained() {}\n")
            .expect("write unassigned source");
        let metadata = json!({
            "workspace_members": ["member-id"],
            "packages": [{
                "id": "member-id", "name": "supplied-member",
                "manifest_path": member.join("Cargo.toml"),
            }],
        });
        let report = scan_root_with_metadata(&directory, &metadata)
            .expect("scan with the supplied workspace membership");
        let _ = fs::remove_dir_all(&directory);
        assert_eq!(report["physical_lines"], 2);
        let crates = report["crates"].as_array().expect("crate totals");
        let owned = crates
            .iter()
            .find(|item| item["name"] == "supplied-member")
            .expect("supplied member is retained");
        assert_eq!(owned["production_lines"], 1);
        assert_eq!(owned["path"], "member");
        let unassigned = crates
            .iter()
            .find(|item| item["name"].is_null())
            .expect("unassigned sources are retained");
        assert_eq!(unassigned["production_lines"], 1);
    }

    #[test]
    fn cargo_build_directories_do_not_hide_target_source_modules() {
        let directory = unique_temp_dir("inventory-target-directories");
        for relative in ["src/target", "target", "custom-build"] {
            fs::create_dir_all(directory.join(relative)).expect("create fixture directory");
        }
        for relative in [
            "src/target/domain.rs",
            "target/stale_cache.rs",
            "custom-build/current_cache.rs",
        ] {
            fs::write(directory.join(relative), "pub fn retained_if_source() {}\n")
                .expect("write source or cache fixture");
        }
        let metadata = json!({
            "workspace_root": directory,
            "target_directory": directory.join("custom-build"),
            "workspace_members": ["root-id"],
            "packages": [{
                "id": "root-id", "name": "root-member",
                "manifest_path": directory.join("Cargo.toml"),
            }],
        });
        let report = scan_root_with_metadata(&directory, &metadata).expect("scan target paths");
        let _ = fs::remove_dir_all(&directory);
        assert_eq!(report["rust_files"], 1);
        assert_eq!(report["production_lines"], 1);
        assert_eq!(report["files"][0]["path"], "src/target/domain.rs");
        assert_eq!(
            report["excluded_build_directories"]
                .as_array()
                .unwrap()
                .len(),
            2
        );
    }

    #[test]
    fn rejects_wave_false_positives() {
        assert!(has_legacy_wave_pattern("w7_inst_life.rs"));
        assert!(has_legacy_wave_pattern("prefix_w12_rules.rs"));
        assert!(!has_legacy_wave_pattern("draw_2_cards.rs"));
        assert!(!has_legacy_wave_pattern("window_state.rs"));
    }
}
