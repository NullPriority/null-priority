//! Rust source tree inventory scanner for line, test, derive, visibility, and legacy-file metrics.

use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::{expect_value, set_once, write_json_report};

const HELP: &str = "\
Usage: xtask inventory --root PATH [--output PATH]";

#[derive(Debug)]
struct InventoryOptions {
    root: PathBuf,
    output: Option<PathBuf>,
}

#[derive(Debug, Default)]
struct FileMetrics {
    relative_path: String,
    physical_lines: usize,
    production_lines: usize,
    test_lines: usize,
    test_attr_count: usize,
    derive_count: usize,
    pub_struct_count: usize,
    pub_fn_count: usize,
    is_legacy_w_file: bool,
    is_legacy_bulk_file: bool,
}

impl FileMetrics {
    fn to_json(&self) -> Value {
        json!({
            "path": self.relative_path,
            "physical_lines": self.physical_lines,
            "production_lines": self.production_lines,
            "test_lines": self.test_lines,
            "test_attr_count": self.test_attr_count,
            "derive_count": self.derive_count,
            "pub_struct_count": self.pub_struct_count,
            "pub_fn_count": self.pub_fn_count,
            "is_legacy_w_file": self.is_legacy_w_file,
            "is_legacy_bulk_file": self.is_legacy_bulk_file,
        })
    }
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
            "--root" => {
                set_once(&mut root, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--output" => {
                set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?;
            }
            other => return Err(format!("unknown argument '{other}' for inventory\n{HELP}")),
        }
    }

    let root = root.ok_or_else(|| format!("--root is required\n{HELP}"))?;
    Ok(Some(InventoryOptions {
        root: PathBuf::from(root),
        output: output.map(PathBuf::from),
    }))
}

fn scan_root(root: &Path) -> Result<Value, String> {
    if !root.is_dir() {
        return Err(format!(
            "inventory root '{}' is not a directory",
            root.display()
        ));
    }

    let mut rs_files = Vec::new();
    collect_rs_files(root, &mut rs_files)?;
    rs_files.sort();

    let mut per_file = Vec::with_capacity(rs_files.len());
    let mut legacy_w_files = Vec::new();
    let mut legacy_bulk_files = Vec::new();

    let mut physical_lines_total = 0usize;
    let mut production_lines_total = 0usize;
    let mut test_lines_total = 0usize;
    let mut test_attr_total = 0usize;
    let mut derive_total = 0usize;
    let mut pub_struct_total = 0usize;
    let mut pub_fn_total = 0usize;

    for path in rs_files {
        let rel = path
            .strip_prefix(root)
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        let text = fs::read_to_string(&path)
            .map_err(|err| format!("failed to read '{}': {err}", path.display()))?;
        let file_name = path
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or("");
        let metrics = analyze_source(&rel, file_name, &text);

        physical_lines_total += metrics.physical_lines;
        production_lines_total += metrics.production_lines;
        test_lines_total += metrics.test_lines;
        test_attr_total += metrics.test_attr_count;
        derive_total += metrics.derive_count;
        pub_struct_total += metrics.pub_struct_count;
        pub_fn_total += metrics.pub_fn_count;
        if metrics.is_legacy_w_file {
            legacy_w_files.push(metrics.relative_path.clone());
        }
        if metrics.is_legacy_bulk_file {
            legacy_bulk_files.push(metrics.relative_path.clone());
        }

        per_file.push(metrics.to_json());
    }

    Ok(json!({
        "root": root.to_string_lossy(),
        "rust_files": per_file.len(),
        "physical_lines": physical_lines_total,
        "production_lines": production_lines_total,
        "test_lines": test_lines_total,
        "test_attr_count": test_attr_total,
        "derive_count": derive_total,
        "pub_struct_count": pub_struct_total,
        "pub_fn_count": pub_fn_total,
        "legacy_w_file_count": legacy_w_files.len(),
        "legacy_w_files": legacy_w_files,
        "legacy_bulk_file_count": legacy_bulk_files.len(),
        "legacy_bulk_files": legacy_bulk_files,
        "files": per_file,
    }))
}

fn collect_rs_files(dir: &Path, out: &mut Vec<PathBuf>) -> Result<(), String> {
    let mut entries: Vec<PathBuf> = fs::read_dir(dir)
        .map_err(|err| format!("failed to list directory '{}': {err}", dir.display()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| {
            format!(
                "failed to read directory entry in '{}': {err}",
                dir.display()
            )
        })?
        .into_iter()
        .map(|entry| entry.path())
        .collect();
    entries.sort();

    for path in entries {
        if path.is_dir() {
            let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
            if matches!(
                name,
                "target" | ".git" | "node_modules" | ".venv" | "__pycache__"
            ) {
                continue;
            }
            collect_rs_files(&path, out)?;
        } else if path.extension().and_then(|e| e.to_str()) == Some("rs") {
            out.push(path);
        }
    }
    Ok(())
}

fn analyze_source(relative_path: &str, file_name: &str, content: &str) -> FileMetrics {
    let lines: Vec<&str> = content.lines().collect();
    let physical_lines = lines.len();
    let first_cfg_test = lines
        .iter()
        .position(|line| line.starts_with("#[cfg(test)]"));
    let production_lines = first_cfg_test.unwrap_or(physical_lines);
    let test_lines = physical_lines.saturating_sub(production_lines);

    let mut test_attr_count = 0usize;
    let mut derive_count = 0usize;
    let mut pub_struct_count = 0usize;
    let mut pub_fn_count = 0usize;

    for line in &lines {
        let trimmed = line.trim_start();
        if trimmed.starts_with("//") {
            continue;
        }
        test_attr_count += count_token_occurrences(trimmed, "#[test]");
        derive_count += count_token_occurrences(trimmed, "derive(");
        if is_pub_struct_decl(trimmed) {
            pub_struct_count += 1;
        }
        if is_pub_fn_decl(trimmed) {
            pub_fn_count += 1;
        }
    }

    FileMetrics {
        relative_path: relative_path.to_owned(),
        physical_lines,
        production_lines,
        test_lines,
        test_attr_count,
        derive_count,
        pub_struct_count,
        pub_fn_count,
        is_legacy_w_file: has_legacy_wave_pattern(file_name),
        is_legacy_bulk_file: file_name.to_ascii_lowercase().contains("bulk"),
    }
}

fn count_token_occurrences(haystack: &str, needle: &str) -> usize {
    haystack.matches(needle).count()
}

fn is_pub_struct_decl(trimmed: &str) -> bool {
    let Some(rest) = trimmed.strip_prefix("pub ") else {
        return false;
    };
    let rest = rest.trim_start();
    rest.strip_prefix("struct")
        .is_some_and(|after| after.starts_with(|c: char| c.is_ascii_whitespace() || c == '<'))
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
    rest.strip_prefix("fn")
        .is_some_and(|after| after.starts_with(|c: char| c.is_ascii_whitespace() || c == '<'))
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

    #[test]
    fn scans_metrics_and_legacy_filenames() {
        let dir = unique_temp_dir("inventory-scan");
        let sub = dir.join("lowering");
        fs::create_dir_all(&sub).expect("create subdir");

        fs::write(
            sub.join("w8_bulk_01.rs"),
            concat!(
                "#[derive(Clone, Debug)]\n",
                "pub struct Foo {\n",
                "    x: u32,\n",
                "}\n",
                "pub fn bar() {}\n",
                "pub const fn baz() -> u32 { 1 }\n",
                "pub(crate) fn hidden() {}\n",
                "// pub fn commented_out() {}\n",
                "#[cfg(test)]\n",
                "mod tests {\n",
                "    #[test]\n",
                "    fn works() {}\n",
                "}\n",
            ),
        )
        .expect("write legacy file");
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
        assert_eq!(report["legacy_w_file_count"], 1);
        assert_eq!(report["legacy_bulk_file_count"], 1);
        assert_eq!(report["legacy_w_files"][0], "lowering/w8_bulk_01.rs");
    }

    #[test]
    fn rejects_wave_false_positives() {
        assert!(has_legacy_wave_pattern("w7_inst_life.rs"));
        assert!(has_legacy_wave_pattern("prefix_w12_rules.rs"));
        assert!(!has_legacy_wave_pattern("draw_2_cards.rs"));
        assert!(!has_legacy_wave_pattern("window_state.rs"));
    }
}
