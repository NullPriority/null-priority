//! Subprocess build benchmarker recording wall time, exit code, and honest peak memory status.

use std::fs::{self, File};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::Instant;

use serde_json::{Value, json};

use crate::{expect_value, set_once, write_json_report};

const HELP: &str = "\
Usage: xtask bench-build --cmd COMMAND [--log-dir DIR] [--output PATH] [--label NAME] [--cwd DIR] [-- <args>...]";

#[derive(Debug)]
struct BenchOptions {
    argv: Vec<String>,
    log_dir: Option<PathBuf>,
    output: Option<PathBuf>,
    label: String,
    cwd: Option<PathBuf>,
}

pub(crate) fn run(args: impl Iterator<Item = String>) -> Result<i32, String> {
    let Some(options) = parse_args(args)? else {
        println!("{HELP}");
        return Ok(0);
    };

    let (program, rest) = options
        .argv
        .split_first()
        .ok_or_else(|| "command must contain at least one token".to_owned())?;

    let mut command = Command::new(program);
    command.args(rest);
    if let Some(cwd) = &options.cwd {
        command.current_dir(cwd);
    }

    let (stdout_log, stderr_log) = match &options.log_dir {
        Some(dir) => {
            fs::create_dir_all(dir)
                .map_err(|err| format!("failed to create log-dir '{}': {err}", dir.display()))?;
            let out_path = dir.join(format!("{}.stdout.log", sanitize_label(&options.label)));
            let err_path = dir.join(format!("{}.stderr.log", sanitize_label(&options.label)));
            let out_file = File::create(&out_path)
                .map_err(|err| format!("failed to create '{}': {err}", out_path.display()))?;
            let err_file = File::create(&err_path)
                .map_err(|err| format!("failed to create '{}': {err}", err_path.display()))?;
            command.stdout(Stdio::from(out_file));
            command.stderr(Stdio::from(err_file));
            (Some(out_path), Some(err_path))
        }
        None => {
            command.stdout(Stdio::null());
            command.stderr(Stdio::null());
            (None, None)
        }
    };

    let started = Instant::now();
    let status = command
        .status()
        .map_err(|err| format!("failed to execute '{program}': {err}"))?;
    let elapsed = started.elapsed();

    let wall_time_ms = elapsed.as_secs_f64() * 1000.0;
    let wall_time_ns = u64::try_from(elapsed.as_nanos()).unwrap_or(u64::MAX);
    let exit_code = status.code();
    let success = status.success();

    let stdout_bytes = stdout_log
        .as_ref()
        .and_then(|p| fs::metadata(p).ok().map(|m| m.len()));
    let stderr_bytes = stderr_log
        .as_ref()
        .and_then(|p| fs::metadata(p).ok().map(|m| m.len()));

    // Peak memory sampling is not available via safe Rust std without platform FFI or an
    // external profiler; report null honestly rather than fabricating zero.
    let peak_memory_bytes: Option<u64> = None;

    let report: Value = json!({
        "label": options.label,
        "command": options.argv,
        "success": success,
        "exit_code": exit_code,
        "wall_time_ms": wall_time_ms,
        "wall_time_ns": wall_time_ns,
        "peak_memory_bytes": peak_memory_bytes,
        "peak_memory_source": "unsupported_safe_std",
        "peak_memory_note": "peak RSS sampling requires platform FFI or an external profiler; reported honestly as null",
        "stdout_log": stdout_log.map(|p| p.to_string_lossy().into_owned()),
        "stderr_log": stderr_log.map(|p| p.to_string_lossy().into_owned()),
        "stdout_bytes": stdout_bytes,
        "stderr_bytes": stderr_bytes,
    });

    write_json_report(options.output.as_deref(), &report)?;
    Ok(if success { 0 } else { exit_code.unwrap_or(1) })
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Option<BenchOptions>, String> {
    let mut cmd_raw = None;
    let mut log_dir = None;
    let mut output = None;
    let mut label = None;
    let mut cwd = None;
    let mut extra_args = Vec::new();

    while let Some(flag) = args.next() {
        if flag == "--" {
            extra_args.extend(args);
            break;
        }
        match flag.as_str() {
            "-h" | "--help" => return Ok(None),
            "--cmd" => {
                set_once(&mut cmd_raw, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--log-dir" => {
                set_once(&mut log_dir, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--output" => {
                set_once(&mut output, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--label" => {
                set_once(&mut label, &flag, expect_value(&mut args, &flag)?)?;
            }
            "--cwd" => {
                set_once(&mut cwd, &flag, expect_value(&mut args, &flag)?)?;
            }
            other => {
                return Err(format!(
                    "unknown argument '{other}' for bench-build\n{HELP}"
                ));
            }
        }
    }

    let cmd_raw = cmd_raw.ok_or_else(|| format!("--cmd is required\n{HELP}"))?;
    let mut argv = split_command(&cmd_raw)?;
    argv.extend(extra_args);
    if argv.is_empty() {
        return Err("--cmd must not be empty".to_owned());
    }

    Ok(Some(BenchOptions {
        argv,
        log_dir: log_dir.map(PathBuf::from),
        output: output.map(PathBuf::from),
        label: label.unwrap_or_else(|| "build".to_owned()),
        cwd: cwd.map(PathBuf::from),
    }))
}

fn split_command(input: &str) -> Result<Vec<String>, String> {
    let mut tokens = Vec::new();
    let mut current = String::new();
    let mut quote: Option<char> = None;
    let mut in_token = false;

    let mut chars = input.chars();
    while let Some(ch) = chars.next() {
        match quote {
            Some(q) if ch == q => quote = None,
            Some(_) => current.push(ch),
            None => match ch {
                '"' | '\'' => {
                    quote = Some(ch);
                    in_token = true;
                }
                '\\' if cfg!(not(windows)) => {
                    if let Some(next) = chars.next() {
                        current.push(next);
                        in_token = true;
                    } else {
                        return Err("trailing backslash in --cmd".to_owned());
                    }
                }
                c if c.is_ascii_whitespace() => {
                    if in_token {
                        tokens.push(std::mem::take(&mut current));
                        in_token = false;
                    }
                }
                other => {
                    current.push(other);
                    in_token = true;
                }
            },
        }
    }

    if quote.is_some() {
        return Err("unterminated quote in --cmd".to_owned());
    }
    if in_token {
        tokens.push(current);
    }
    Ok(tokens)
}

fn sanitize_label(raw: &str) -> String {
    let sanitized: String = raw
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '-' | '_') {
                c
            } else {
                '_'
            }
        })
        .collect();
    if sanitized.is_empty() {
        "build".to_owned()
    } else {
        sanitized
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_quoted_commands() {
        let tokens = split_command(r#"cargo check --message-format "short""#).expect("split cmd");
        assert_eq!(tokens, vec!["cargo", "check", "--message-format", "short"]);
    }

    #[test]
    fn rejects_unterminated_quote() {
        let err = split_command(r#"cargo check "oops"#).expect_err("must fail");
        assert!(err.contains("unterminated quote"));
    }

    #[test]
    fn sanitizes_log_label() {
        assert_eq!(sanitize_label("phase 3/build:dev"), "phase_3_build_dev");
        assert_eq!(sanitize_label(""), "build");
    }
}
