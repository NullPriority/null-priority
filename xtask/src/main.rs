#![forbid(unsafe_code)]
//! Workspace maintenance and architecture-enforcement CLI for Null Priority.
//!
//! - **Owns**: Workspace dependency boundary checking (`arch`), projection
//!   baseline/candidate drift verification (`project`), Rust source inventory
//!   reporting (`inventory`), honest subprocess build timing (`bench-build`),
//!   and parity receipt manifest validation (`parity`).
//! - **Consumers**: Developers, CI pipelines, and migration verification scripts.
//! - **Permitted dependencies**: `std` and `serde_json` only (no workspace
//!   engine, compiler, server, or PyO3 crates).
//! - **Public entry points**: `cargo run -p xtask -- <arch|project|inventory|bench-build|parity> ...`.
//! - **Invariants**: `#![forbid(unsafe_code)]`; deterministic sorted outputs;
//!   atomic report writes; never fakes metrics or silently passes missing files,
//!   duplicate IDs, skipped required checks, or boundary violations.
//! - **Exact focused tests**: `cargo test -p xtask`.
//! - **Compatibility contracts**: Pure Rust 2024 edition targeting MSRV 1.101.

mod arch;
mod bench_build;
mod inventory;
mod parity;
mod project;

use std::env;
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;
use std::process::ExitCode;
use std::sync::atomic::{AtomicU64, Ordering};

use serde_json::Value;

const USAGE: &str = "\
Usage: xtask <command> [options]

Commands:
  arch         Verify workspace tiers, allowed edges, cycles, cdylibs, and lints inheritance
  project      Compare baseline/candidate projection JSONL files against drift and regressions
  inventory    Scan a Rust source tree for line, test, derive, visibility, and legacy-file metrics
  bench-build  Run a subprocess and record wall time, exit code, and honest peak memory status
  parity       Verify a parity receipt manifest JSON for missing files, duplicates, and mismatches
";

static TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

fn main() -> ExitCode {
    let mut args = env::args().skip(1);
    let Some(command) = args.next() else {
        let _ = writeln!(io::stderr(), "{USAGE}");
        return ExitCode::from(2);
    };

    let result = match command.as_str() {
        "arch" => arch::run(args),
        "project" => project::run(args),
        "inventory" => inventory::run(args),
        "bench-build" => bench_build::run(args),
        "parity" => parity::run(args),
        "-h" | "--help" | "help" => {
            let _ = write!(io::stdout(), "{USAGE}");
            Ok(0)
        }
        other => {
            let _ = writeln!(io::stderr(), "error: unknown command '{other}'\n\n{USAGE}");
            return ExitCode::from(2);
        }
    };

    match result {
        Ok(0) => ExitCode::SUCCESS,
        Ok(code) => {
            let byte = u8::try_from(code.clamp(1, 255)).unwrap_or(1);
            ExitCode::from(byte)
        }
        Err(message) => {
            let _ = writeln!(io::stderr(), "error: {message}");
            ExitCode::from(1)
        }
    }
}

pub(crate) fn expect_value(
    args: &mut impl Iterator<Item = String>,
    flag: &str,
) -> Result<String, String> {
    let value = args
        .next()
        .ok_or_else(|| format!("{flag} requires a value"))?;
    if value.trim().is_empty() {
        return Err(format!("{flag} requires a non-empty value"));
    }
    Ok(value)
}

pub(crate) fn set_once(slot: &mut Option<String>, flag: &str, value: String) -> Result<(), String> {
    if slot.is_some() {
        return Err(format!("{flag} may be supplied only once"));
    }
    *slot = Some(value);
    Ok(())
}

pub(crate) fn read_json_file(path: &Path) -> Result<Value, String> {
    let text = fs::read_to_string(path)
        .map_err(|err| format!("failed to read '{}': {err}", path.display()))?;
    serde_json::from_str(&text)
        .map_err(|err| format!("failed to parse JSON '{}': {err}", path.display()))
}

pub(crate) fn write_atomic(path: &Path, bytes: &[u8]) -> Result<(), String> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent).map_err(|err| {
            format!(
                "failed to create parent directory '{}': {err}",
                parent.display()
            )
        })?;
    }

    let file_name = path
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or_else(|| format!("output path '{}' has no valid file name", path.display()))?;
    let seq = TEMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let pid = std::process::id();
    let tmp_name = format!(".{file_name}.tmp-{pid}-{seq}");
    let tmp_path = path.with_file_name(tmp_name);

    let write_result = (|| -> io::Result<()> {
        let mut file = File::create(&tmp_path)?;
        file.write_all(bytes)?;
        file.sync_all()?;
        Ok(())
    })();

    if let Err(err) = write_result {
        let _ = fs::remove_file(&tmp_path);
        return Err(format!(
            "failed to write temporary file '{}': {err}",
            tmp_path.display()
        ));
    }

    if let Err(err) = fs::rename(&tmp_path, path) {
        let _ = fs::remove_file(&tmp_path);
        return Err(format!(
            "failed to atomically rename '{}' to '{}': {err}",
            tmp_path.display(),
            path.display()
        ));
    }
    Ok(())
}

pub(crate) fn write_json_report(output: Option<&Path>, value: &Value) -> Result<(), String> {
    let mut rendered = serde_json::to_string_pretty(value)
        .map_err(|err| format!("failed to serialize JSON report: {err}"))?;
    rendered.push('\n');

    match output {
        Some(path) => write_atomic(path, rendered.as_bytes()),
        None => io::stdout()
            .write_all(rendered.as_bytes())
            .map_err(|err| format!("failed to write report to stdout: {err}")),
    }
}

#[cfg(test)]
pub(crate) fn unique_temp_dir(label: &str) -> std::path::PathBuf {
    let seq = TEMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let pid = std::process::id();
    let dir = env::temp_dir().join(format!("np-xtask-{label}-{pid}-{seq}"));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp test directory");
    dir
}
