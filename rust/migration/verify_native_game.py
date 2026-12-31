"""Inspect and smoke-test an existing no-CPython native game executable.

The verifier does not build Rust. It verifies a frozen source and binary build
receipt, inspects the selected Cargo graph and imports, then invokes the
public runner interface with reduced process environment. A sanitized process
environment does not imply an operating system without CPython installed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


SCHEMA_VERSION = 1
MANIFEST = "rust/rules-runtime/Cargo.toml"
LOCKFILE = "Cargo.lock"
PACKAGE = "np-rules-native"
EXTENSION_MANIFEST = "rust/python/Cargo.toml"
EXTENSION_PACKAGE = "np-python"
LOWERING_MANIFEST = "rust/lowering/Cargo.toml"
LOWERING_PACKAGE = "np-lowering"
BINARY = "np_native"
PROJECT_BINARY = "np_project"
STANDALONE_BINARIES = (BINARY, PROJECT_BINARY)
BINARY_SPECS = {
    BINARY: (PACKAGE, MANIFEST),
    PROJECT_BINARY: (LOWERING_PACKAGE, LOWERING_MANIFEST),
}
PROFILE_FEATURE = "native-game"
GIT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
PYTHON_PACKAGE = re.compile(r"^(?:pyo3|cpython|rustpython|pythonize)(?:$|-)|^python3-dll-a$")
PYTHON_LIBRARY = re.compile(r"(?i)^(?:lib)?(?:python(?:\d|[.-])|pypy(?:\d|[.-]))")
PE_LIBRARY = re.compile(r"(?im)^\s*([A-Z0-9_+.-]+\.dll)\s*$")
ELF_LIBRARY = re.compile(r"(?m)\(NEEDED\).*?\[([^]]+)\]")
COFF_LIBRARY = re.compile(r"(?im)^\s*Name:\s*([A-Z0-9_+.-]+\.dll)\s*$")
FALLBACK_BOOL_KEYS = frozenset({
    "python_fallback",
    "fallback_to_python",
    "used_python_callback",
    "python_callback_invoked",
    "python_runtime_used",
    "fallback_invoked",
})
FALLBACK_COUNT_KEYS = frozenset({
    "fallback_callbacks",
    "attempted_rules_fallbacks",
    "required_fallbacks",
    "python_fallback_count",
})


def assert_no_python_fallback(payload, context: str) -> None:
    """Fail closed if any CLI payload reports a Python runtime fallback."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            lowered = str(key).lower()
            if lowered in FALLBACK_BOOL_KEYS and value:
                raise ValueError(f"Python fallback detected in {context}: {key}={value!r}")
            if lowered in FALLBACK_COUNT_KEYS and isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                raise ValueError(f"Python fallback count detected in {context}: {key}={value!r}")
            assert_no_python_fallback(value, f"{context}.{key}")
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            assert_no_python_fallback(item, f"{context}[{index}]")


def metric_buckets(
    *,
    reference: dict | None = None,
    translation: dict | None = None,
    admission: dict | None = None,
    live_play: dict | None = None,
) -> dict[str, dict | None]:
    """Keep reference, translation, admission, and live-play axes strictly separated."""
    return {
        "reference": reference,
        "translation": translation,
        "admission": admission,
        "live_play": live_play,
    }


def run(args, *, cwd: Path, env=None, input_text: str | None = None, codes=(0,), timeout: int = 55):
    result = subprocess.run(
        [str(arg) for arg in args],
        cwd=cwd,
        env=env,
        input=input_text,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if result.returncode not in codes:
        detail = result.stderr.strip().splitlines()[:5]
        raise ValueError(f"{Path(args[0]).name} exited {result.returncode}: {' | '.join(detail)}")
    return result


def git_text(repo: Path, *args: str) -> str:
    return run(["git", *args], cwd=repo).stdout.strip()


def frozen_source(repo: Path, expected_commit: str) -> dict[str, str]:
    current = git_text(repo, "rev-parse", "HEAD")
    if (
        GIT_ID.fullmatch(expected_commit) is None
        or current != expected_commit
        or git_text(repo, "status", "--porcelain")
    ):
        raise ValueError("Verification requires a clean checkout at the full candidate commit")
    return {"commit": current, "tree": git_text(repo, "rev-parse", "HEAD^{tree}")}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_bytes())


def git_source_hash(repo: Path, source: dict, path: str) -> str:
    data = subprocess.check_output(
        ["git", "show", f"{source['commit']}:{path}"], cwd=repo, timeout=30,
    )
    return sha256_bytes(data)


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def selected_graph(repo: Path, target: str, binary_name: str = BINARY) -> dict:
    if binary_name not in STANDALONE_BINARIES:
        raise ValueError(f"Unsupported standalone binary target: {binary_name!r}")
    package_name, manifest = BINARY_SPECS[binary_name]
    base = ["--offline", "--locked", "--manifest-path", manifest]
    graph = run(
        [
            "cargo", "tree", *base, "--target", target, "--no-default-features",
            "--features", PROFILE_FEATURE, "-e", "normal,build", "--prefix", "none",
            "--format", "{p} [{f}]",
        ],
        cwd=repo,
    ).stdout
    roots = [
        line for line in graph.splitlines() if line.startswith(f"{package_name} ")
    ]
    if roots == []:
        raise ValueError("The native Cargo graph did not contain the expected root package")
    feature_fields = {line.rsplit("[", 1)[-1].split("]", 1)[0] for line in roots}
    if len(feature_fields) != 1:
        raise ValueError("The native Cargo graph resolved conflicting root feature sets")
    features = sorted(set(next(iter(feature_fields)).split(",")) - {""})
    packages = sorted({line.split()[0] for line in graph.splitlines() if line.strip()})
    python_packages = [package for package in packages if PYTHON_PACKAGE.search(package)]
    if features != [PROFILE_FEATURE] or python_packages:
        raise ValueError(
            f"The strict executable requires only the native-game root feature and no Python package"
            f" (features {features!r}, Python packages {python_packages!r})"
        )
    metadata = json.loads(run(
        ["cargo", "metadata", *base, "--no-deps", "--format-version", "1"], cwd=repo,
    ).stdout)
    targets = [
        target_row
        for package in metadata["packages"] if package["name"] == package_name
        for target_row in package["targets"]
        if target_row["name"] == binary_name and target_row["kind"] == ["bin"]
    ]
    if len(targets) != 1 or targets[0].get("required-features") != [PROFILE_FEATURE]:
        raise ValueError(f"The standalone binary {binary_name} must be gated by native-game in Cargo metadata")
    return {
        "target_triple": target,
        "binary_target": binary_name,
        "cargo_version": run(["cargo", "--version"], cwd=repo).stdout.strip(),
        "root_features": features,
        "default_features": False,
        "package_names": packages,
        "python_packages": python_packages,
        "tree_sha256": sha256_bytes(graph.encode("utf-8")),
    }


def inspector(binary: Path, executable: Path | None):
    with binary.open("rb") as stream:
        header = stream.read(4)
    if header[:2] == b"MZ":
        candidates = ("llvm-readobj", "dumpbin")
    elif header == b"\x7fELF":
        candidates = ("readelf", "llvm-readelf")
    elif header in {b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}:
        candidates = ("otool",)
    else:
        raise ValueError("Expected a platform-native PE, ELF, or Mach-O executable")
    if executable:
        executable = executable.resolve(strict=True)
        if executable.stem.casefold() not in candidates:
            raise ValueError(f"Executable inspector must be one of {', '.join(candidates)}")
        return executable, executable.stem.casefold()
    for name in candidates:
        found = shutil.which(name)
        if found:
            return Path(found), name
    raise ValueError(
        f"Expose a binary import inspector ({', '.join(candidates)}) or supply --link-tool"
    )


def linkage(binary: Path, executable: Path | None, cwd: Path) -> dict:
    tool, name = inspector(binary, executable)
    if name == "llvm-readobj":
        output = run([tool, "--coff-imports", binary], cwd=cwd).stdout
        if "Format: COFF" not in output:
            raise ValueError("COFF inspector did not identify a valid PE image")
        libraries = COFF_LIBRARY.findall(output)
    elif name == "dumpbin":
        output = run([tool, "/nologo", "/dependents", binary], cwd=cwd).stdout
        if "File Type: EXECUTABLE IMAGE" not in output:
            raise ValueError("Dumpbin did not identify a valid executable image")
        libraries = PE_LIBRARY.findall(output)
    elif name in {"readelf", "llvm-readelf"}:
        output = run([tool, "--dynamic", binary], cwd=cwd).stdout
        if "Dynamic section" not in output and "There is no dynamic section" not in output:
            raise ValueError("ELF inspector did not identify a valid dynamic section")
        libraries = ELF_LIBRARY.findall(output)
    else:
        output = run([tool, "-L", binary], cwd=cwd).stdout
        if ":" not in output.partition("\n")[0]:
            raise ValueError("Mach-O inspector did not identify a valid load command")
        libraries = [line.strip().split(" (", 1)[0] for line in output.splitlines()[1:] if line.strip()]
    libraries = sorted(set(libraries), key=str.casefold)
    python_libraries = [library for library in libraries if PYTHON_LIBRARY.search(re.split(r"[/\\]", library)[-1])]
    if python_libraries:
        raise ValueError(f"The executable imports Python runtime libraries: {python_libraries!r}")
    return {
        "inspector": name,
        "direct_imports": libraries,
        "python_libraries": python_libraries,
        "scope": "direct executable imports",
        "inspector_output_sha256": sha256_bytes(output.encode("utf-8")),
    }


def verify_build(repo: Path, source: dict, target: str, binary: Path, receipt_path: Path, binary_name: str = BINARY) -> dict:
    package_name, manifest = BINARY_SPECS[binary_name]
    raw = receipt_path.read_bytes()
    build = json.loads(raw)
    expected = {
        "schema_version": SCHEMA_VERSION,
        "kind": "native-game-build",
        "source": source,
        "package": package_name,
        "target": binary_name,
        "target_triple": target,
        "features": [PROFILE_FEATURE],
        "default_features": False,
        "manifest_sha256": git_source_hash(repo, source, manifest),
        "lock_sha256": git_source_hash(repo, source, LOCKFILE),
        "binary_sha256": file_hash(binary),
    }
    different = [key for key, value in expected.items() if key not in build or build[key] != value]
    if different:
        raise ValueError(f"Build receipt does not match the source, features, and executable: {different!r}")
    return {"receipt_sha256": sha256_bytes(raw), "binary_sha256": expected["binary_sha256"]}


def isolated_environment(scratch: Path) -> dict[str, str]:
    environment = {
        "HOME": str(scratch),
        "USERPROFILE": str(scratch),
        "TEMP": str(scratch),
        "TMP": str(scratch),
        "TMPDIR": str(scratch),
        "PATH": "",
    }
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot")
        if not system_root:
            raise ValueError("Windows system runtime requires SystemRoot")
        environment["SystemRoot"] = system_root
        environment["PATH"] = str(Path(system_root) / "System32")
    return environment


def case_setup(pack: Path, format_name: str, decks: list[str], seed: int):
    seats = {"duel": 2, "pod": 4}
    if format_name not in seats or len(decks) != seats[format_name]:
        raise ValueError("Use exactly two named decks for duel or four for pod")
    setup = ["--artifact", pack, "--format", format_name, "--seed", str(seed), "--first", "0"]
    for deck in decks:
        setup.extend(["--deck", deck])
    return setup


def session(binary: Path, setup: list, principal: str, requests: list[dict], scratch: Path) -> list[dict]:
    arguments = [binary, "session", *setup, "--principal", principal]
    data = "".join(json.dumps(request, separators=(",", ":")) + "\n" for request in requests)
    result = run(arguments, cwd=scratch, env=isolated_environment(scratch), input_text=data)
    replies = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if len(replies) != len(requests) or replies[-1] != {"status": "bye"}:
        raise ValueError("Unexpected strict-session JSONL response cardinality or close")
    return replies


def strict_replay(binary: Path, pack: Path, setup: list, commands: Path, scratch: Path, resume: Path | None):
    replay_setup = ["--artifact", pack, "--resume", resume] if resume else setup
    expected = read_json(commands)
    if not isinstance(expected, list) or not expected:
        raise ValueError("Replay witness requires a nonempty array of typed native commands")
    expected_revision = expected[-1]["expected_revision"] + 1
    environment = isolated_environment(scratch)
    replay = run(
        [binary, "play", *replay_setup, "--commands", commands],
        cwd=scratch,
        env=environment,
        codes=(0, 3),
    )
    report = json.loads(replay.stdout)
    (attempt,) = report["attempts"]
    if (
        attempt["accepted"] != len(expected)
        or attempt["revision"] != expected_revision
        or attempt["events"] <= 0
    ):
        raise ValueError("The supplied witness did not commit every command with game events")
    outcome = attempt["outcome"]["status"]
    exit_by_outcome = {"win": 0, "draw": 0, "input_exhausted": 3}
    if exit_by_outcome.get(outcome) != replay.returncode:
        raise ValueError(f"Unexpected strict replay outcome: {outcome}")

    checkpoint = scratch / "receipt-checkpoint.json"
    saved = run(
        [binary, "checkpoint", *replay_setup, "--commands", commands, "--output", checkpoint],
        cwd=scratch,
        env=environment,
    )
    status = json.loads(saved.stdout)
    if status != {"status": "saved", "accepted": len(expected), "revision": expected_revision}:
        raise ValueError("Checkpoint did not commit the same native witness")
    restored = session(
        binary, ["--artifact", pack, "--resume", checkpoint],
        "spectator", [{"op": "observe"}, {"op": "quit"}], scratch,
    )[0]
    if (
        restored["status"] != "observation"
        or restored["observation"]["state"]["rev"] != expected_revision
        or restored["observation"].get("decision") is not None
    ):
        raise ValueError("Reopened checkpoint did not preserve revision and spectator scope")

    corrupt = scratch / "corrupt-checkpoint.json"
    changed = read_json(checkpoint)
    changed["catalog_fingerprint"] = "0" * 64
    corrupt.write_text(json.dumps(changed), encoding="utf-8")
    denied = run(
        [binary, "session", "--artifact", pack, "--resume", corrupt, "--principal", "spectator"],
        cwd=scratch,
        env=environment,
        input_text='{"op":"observe"}\n{"op":"quit"}\n',
        codes=(2, 3),
    )
    if any(
        json.loads(line).get("status") == "observation"
        for line in denied.stdout.splitlines()
        if line.startswith("{")
    ):
        raise ValueError("Runner projected a game with a corrupt restore fingerprint")

    return {
        "commands_sha256": file_hash(commands),
        "starting_checkpoint_sha256": file_hash(resume) if resume else None,
        "accepted": attempt["accepted"],
        "events": attempt["events"],
        "revision": attempt["revision"],
        "outcome": outcome,
        "checkpoint_reopened": True,
        "corrupt_checkpoint_rejected": True,
    }


def strict_probe(
    binary: Path, pack: Path, format_name: str, decks: list[str], seed: int,
    scratch: Path, commands: Path | None, resume: Path | None,
):
    setup = case_setup(pack, format_name, decks, seed)
    observe = {"op": "observe"}
    quit_request = {"op": "quit"}
    initial = session(binary, setup, "0", [observe, quit_request], scratch)[0]
    observer = session(binary, setup, "spectator", [observe, quit_request], scratch)[0]
    if initial["status"] != "observation" or observer["status"] != "observation":
        raise ValueError("Strict runner did not return scoped opening observations")
    player_view = initial["observation"]
    spectator_view = observer["observation"]
    decision = player_view["decision"]
    if not decision or spectator_view.get("decision") is not None or player_view == spectator_view:
        raise ValueError("Opening decision is missing or escapes the player-only observation")
    private_hand = player_view["state"]["players"][decision["actor"]]["hand"]
    observer_players = spectator_view["state"]["players"]
    if not private_hand or any("hand" in row or "known_hand" in row for row in observer_players.values()):
        raise ValueError("Fresh opening hand visibility is not principal-scoped")
    (keep,) = [offer for offer in decision["legal_actions"] if offer["action"] == "keep"]
    revision = player_view["state"]["rev"]
    command = {
        "expected_revision": revision,
        "decision_id": int(decision["id"]),
        "offer_id": int(keep["id"]),
        "choices": {},
    }
    stale = {**command, "expected_revision": revision + 1}
    requests = [
        observe,
        {"op": "submit", "pilot": 1, "command": command},
        {"op": "submit", "pilot": 0, "command": stale},
        observe,
        {"op": "submit", "pilot": 0, "command": command},
        observe,
        quit_request,
    ]
    replies = session(binary, setup, "0", requests, scratch)
    if (
        replies[0] != initial or replies[3] != initial
        or replies[1] != {"status": "error", "code": "foreign_pilot"}
        or replies[2] != {"status": "error", "code": "stale_revision"}
        or replies[4] != {"status": "accepted", "revision": revision + 1}
        or replies[5]["status"] != "observation"
        or replies[5]["observation"]["state"]["rev"] != revision + 1
    ):
        raise ValueError("Strict runner failed a principal, revision, or valid opening action check")
    return {
        "result": "passed",
        "environment": "sanitized inherited environment",
        "format": format_name,
        "seed": seed,
        "pack_sha256": file_hash(pack),
        "opening_decision_scoped": True,
        "stale_command_rejected_without_view_change": True,
        "foreign_command_rejected_without_view_change": True,
        "accepted_opening_keep": True,
        "explicit_replay": strict_replay(binary, pack, setup, commands, scratch, resume)
        if commands else None,
    }


def verify_project_outputs(output_dir: Path, *, expect_diff: bool = False) -> dict:
    summary_path = output_dir / "summary.json"
    demand_path = output_dir / "demand.json"
    refusal_path = output_dir / "refusal-reasons.json"
    for path in (summary_path, demand_path, refusal_path):
        if not path.is_file():
            raise ValueError(f"Missing required np_project artifact: {path}")
    summary = read_json(summary_path)
    demand = read_json(demand_path)
    refusals = read_json(refusal_path)
    for label, payload in (("summary.json", summary), ("demand.json", demand), ("refusal-reasons.json", refusals)):
        assert_no_python_fallback(payload, label)
    if summary.get("format") == "jsonl":
        results_path = output_dir / summary.get("results_file", "results.jsonl")
        if not results_path.is_file():
            raise ValueError(f"Missing JSONL results file referenced by summary.json: {results_path}")
    total = int(demand["cards_checked"])
    lowered = int(demand["lowered"])
    blocked_native = int(demand["blocked_native"])
    blocked_upstream = int(demand["blocked_upstream"])
    if lowered + blocked_native + blocked_upstream != total:
        raise ValueError("np_project partition invariant violated in demand.json")
    if (
        int(refusals["single_rejected_ability_cards"])
        + int(refusals["multi_rejected_ability_cards"])
        + int(refusals["card_level_only_blocks"])
        != blocked_native
    ):
        raise ValueError("np_project blocked_native partition invariant violated in refusal-reasons.json")
    if not SHA256_RE.fullmatch(str(demand.get("report_sha256", ""))):
        raise ValueError("np_project demand.json missing valid report_sha256")
    if demand["report_sha256"] != refusals.get("report_sha256"):
        raise ValueError("np_project report_sha256 mismatch between demand.json and refusal-reasons.json")
    diff_summary = None
    diff_path = output_dir / "diff.json"
    if expect_diff or diff_path.is_file():
        if not diff_path.is_file():
            raise ValueError(f"Expected diff.json from --diff-baseline but missing: {diff_path}")
        diff = read_json(diff_path)
        assert_no_python_fallback(diff, "diff.json")
        diff_summary = {
            "baseline_cards": diff["baseline_cards"],
            "current_cards": diff["current_cards"],
            "baseline_lowered": diff["baseline_lowered"],
            "current_lowered": diff["current_lowered"],
            "net_delta": diff["net_delta"],
            "newly_lowered_count": diff["newly_lowered_count"],
            "regressed_count": diff["regressed_count"],
            "still_blocked_count": diff["still_blocked_count"],
            "added_cards_count": diff["added_cards_count"],
            "removed_cards_count": diff["removed_cards_count"],
            "diff_sha256": file_hash(diff_path),
        }
    return {
        "cards_total": int(summary["cards_total"]),
        "lowered": lowered,
        "blocked_native": blocked_native,
        "blocked_upstream": blocked_upstream,
        "strict_validation_failed": int(summary.get("strict_validation_failed", 0)),
        "commander_legal_checked": int(demand.get("commander_legal_checked", 0)),
        "single_gap_cards": int(refusals["single_rejected_ability_cards"]),
        "multi_gap_cards": int(refusals["multi_rejected_ability_cards"]),
        "card_level_only": int(refusals["card_level_only_blocks"]),
        "solo_templates": len(demand.get("solo_templates", [])),
        "report_sha256": demand["report_sha256"],
        "summary_sha256": file_hash(summary_path),
        "diff": diff_summary,
    }


def _parse_last_json(stdout: str, context: str) -> dict:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"{context} produced no JSON output")
    payload = json.loads(lines[-1])
    if not isinstance(payload, dict):
        raise ValueError(f"{context} did not return a JSON object")
    assert_no_python_fallback(payload, context)
    return payload


def run_np_project(
    binary: Path,
    inputs: list[Path],
    output_dir: Path,
    *,
    schema_version: int = 6,
    profile: str = "commander_review",
    threads: int | None = None,
    output_format: str = "json",
    diff_baseline: Path | None = None,
    check_groups: bool = True,
    scratch: Path,
    timeout: int = 600,
) -> dict:
    if not inputs:
        raise ValueError("np_project requires at least one --input path")
    cmd = [binary]
    for path in inputs:
        cmd.extend(["--input", path])
    cmd.extend([
        "--output", output_dir,
        "--schema-version", str(schema_version),
        "--profile", profile,
        "--format", output_format,
    ])
    if threads is not None:
        cmd.extend(["--threads", str(threads)])
    if diff_baseline is not None:
        cmd.extend(["--diff-baseline", diff_baseline])
    if check_groups:
        cmd.append("--check-groups")
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), timeout=timeout)
    receipt = _parse_last_json(result.stdout, "np_project")
    verified = verify_project_outputs(output_dir, expect_diff=diff_baseline is not None)
    if receipt.get("report_sha256") != verified["report_sha256"]:
        raise ValueError("np_project stdout receipt report_sha256 differs from written artifacts")
    return {
        "binary_sha256": file_hash(binary),
        "check_groups_passed": bool(check_groups),
        "stdout_receipt": receipt,
        **verified,
    }


def _assert_np_native_binary(binary: Path) -> None:
    """Refuse invoking np_project or non-standalone executables from np_native runners."""
    if binary.stem.casefold() == PROJECT_BINARY.casefold():
        raise ValueError(
            f"np_native acceptance runner refuses to invoke {PROJECT_BINARY}: {binary}"
        )


def timing_breakdown(payload: dict, *, wall_ms: float) -> dict[str, float | None]:
    """Return separate timing breakdown fields without fabricating missing sub-timers."""
    def _num(*keys: str) -> float | None:
        for key in keys:
            value = payload.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return round(float(value), 3)
        return None

    execution = _num("execution_ms", "execute_ms", "elapsed_ms")
    return {
        "startup_ms": _num("startup_ms", "setup_ms"),
        "policy_ms": _num("policy_ms"),
        "recording_ms": _num("recording_ms"),
        "execution_ms": execution if execution is not None else round(float(wall_ms), 3),
        "wall_ms": round(float(wall_ms), 3),
    }


def _check_privacy_and_save(
    payload: dict,
    *,
    expect_save_roundtrip: bool = False,
    expect_visibility_audit: bool = False,
    expect_privacy_audit: bool = False,
) -> tuple[bool, list[str]]:
    """Verify privacy/visibility and save-roundtrip flags reported by np_native."""
    issues: list[str] = []
    if expect_save_roundtrip:
        report = payload.get("save_roundtrip")
        if not isinstance(report, dict) or not report.get("ok"):
            issues.append("save_roundtrip_failed_or_missing")
    if expect_visibility_audit:
        audit = payload.get("visibility_audit")
        if not isinstance(audit, dict) or not audit.get("ok"):
            issues.append("visibility_audit_failed_or_missing")
    if expect_privacy_audit:
        audit = payload.get("privacy_audit")
        if not isinstance(audit, dict) or not audit.get("ok"):
            issues.append("privacy_audit_failed_or_missing")
    return (not issues), issues


def run_check_pack(
    binary: Path,
    pack: Path,
    *,
    review_profile: str = "commander_review",
    scratch: Path,
    timeout: int = 120,
) -> dict:
    """Invoke standalone `np_native check-pack` with zero Python fallback."""
    _assert_np_native_binary(binary)
    cmd = [binary, "check-pack", "--artifact", pack, "--review-profile", review_profile]
    started = time.perf_counter()
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), codes=(0, 3, 4), timeout=timeout)
    wall_ms = (time.perf_counter() - started) * 1000.0
    payload = _parse_last_json(result.stdout, "np_native check-pack")
    issues = payload.get("issues")
    admitted = (
        result.returncode == 0
        and payload.get("status") == "pack_admitted"
        and (issues is None or (isinstance(issues, list) and not issues))
    )
    return {
        "exit_code": result.returncode,
        "admitted": admitted,
        "pack_sha256": file_hash(pack),
        "binary_sha256": file_hash(binary),
        "review_profile": review_profile,
        "timing": timing_breakdown(payload, wall_ms=wall_ms),
        "response": payload,
    }


def run_admit_deck(
    binary: Path,
    pack: Path,
    decks: list[str] | None = None,
    *,
    registrations: list[str] | None = None,
    decklists: list[Path] | None = None,
    format_name: str | None = None,
    review_profile: str = "commander_review",
    scratch: Path,
    timeout: int = 120,
) -> dict:
    """Invoke standalone `np_native admit-deck` with zero Python fallback."""
    _assert_np_native_binary(binary)
    decks = list(decks or [])
    registrations = list(registrations or [])
    decklists = list(decklists or [])
    if not decks and not registrations and not decklists:
        raise ValueError("admit-deck requires at least one --deck, --registration, or --decklist")
    cmd = [binary, "admit-deck", "--artifact", pack, "--review-profile", review_profile]
    if format_name is not None:
        cmd.extend(["--format", format_name])
    for deck in decks:
        cmd.extend(["--deck", deck])
    for reg in registrations:
        cmd.extend(["--registration", reg])
    for path in decklists:
        cmd.extend(["--decklist", path])
    started = time.perf_counter()
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), codes=(0, 3), timeout=timeout)
    wall_ms = (time.perf_counter() - started) * 1000.0
    payload = _parse_last_json(result.stdout, "np_native admit-deck")
    admitted = (
        result.returncode == 0
        and payload.get("status") == "decks_admitted"
        and int(payload.get("seats_rejected", 0)) == 0
    )
    return {
        "exit_code": result.returncode,
        "admitted": admitted,
        "pack_sha256": file_hash(pack),
        "binary_sha256": file_hash(binary),
        "review_profile": review_profile,
        "format": format_name,
        "decks": decks,
        "registrations": registrations,
        "decklists": [str(path) for path in decklists],
        "timing": timing_breakdown(payload, wall_ms=wall_ms),
        "response": payload,
    }


def run_native_replay(
    binary: Path,
    pack: Path,
    commands: Path,
    *,
    resume: Path | None = None,
    format_name: str | None = None,
    decks: list[str] | None = None,
    registrations: list[str] | None = None,
    labels: list[str] | None = None,
    seed: int | None = None,
    first: int | None = None,
    life: int | None = None,
    review_profile: str | None = None,
    verify_save: bool = True,
    verify_visibility: bool = True,
    roundtrip_every: int | None = None,
    expected_hash: str | None = None,
    expected_events: int | None = None,
    expected_revision: int | None = None,
    max_ms: int | None = None,
    scratch: Path,
    timeout: int = 120,
) -> dict:
    """Invoke standalone `np_native replay` with zero Python fallback."""
    _assert_np_native_binary(binary)
    raw_commands = read_json(commands)
    if isinstance(raw_commands, list):
        command_count = len(raw_commands)
    elif isinstance(raw_commands, dict) and isinstance(raw_commands.get("commands"), list):
        command_count = len(raw_commands["commands"])
    else:
        raise ValueError("Replay requires a JSON array of commands or a replay envelope with `commands`")
    if command_count == 0:
        raise ValueError("Replay requires at least one typed native command")
    cmd = [binary, "replay", "--artifact", pack, "--commands", commands]
    if resume is not None:
        cmd.extend(["--resume", resume])
    if format_name is not None:
        cmd.extend(["--format", format_name])
    for deck in decks or []:
        cmd.extend(["--deck", deck])
    for reg in registrations or []:
        cmd.extend(["--registration", reg])
    for label in labels or []:
        cmd.extend(["--label", label])
    if seed is not None:
        cmd.extend(["--seed", str(seed)])
    if first is not None:
        cmd.extend(["--first", str(first)])
    if life is not None:
        cmd.extend(["--life", str(life)])
    if review_profile is not None:
        cmd.extend(["--review-profile", review_profile])
    if verify_save:
        cmd.append("--verify-save")
    if verify_visibility:
        cmd.append("--verify-visibility")
    if roundtrip_every is not None:
        cmd.extend(["--roundtrip-every", str(roundtrip_every)])
    if expected_hash is not None:
        cmd.extend(["--expected-hash", expected_hash])
    if expected_events is not None:
        cmd.extend(["--expected-events", str(expected_events)])
    if expected_revision is not None:
        cmd.extend(["--expected-revision", str(expected_revision)])
    if max_ms is not None:
        cmd.extend(["--max-ms", str(max_ms)])
    started = time.perf_counter()
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), codes=(0, 3), timeout=timeout)
    wall_ms = (time.perf_counter() - started) * 1000.0
    payload = _parse_last_json(result.stdout, "np_native replay")
    checks_ok, check_issues = _check_privacy_and_save(
        payload,
        expect_save_roundtrip=verify_save,
        expect_visibility_audit=verify_visibility,
    )
    verified = result.returncode == 0 and payload.get("status") == "replay_verified" and checks_ok
    return {
        "exit_code": result.returncode,
        "verified": verified,
        "verification_issues": check_issues,
        "commands_sha256": file_hash(commands),
        "starting_checkpoint_sha256": file_hash(resume) if resume else None,
        "command_count": command_count,
        "format": format_name,
        "verify_save": verify_save,
        "verify_visibility": verify_visibility,
        "roundtrip_every": roundtrip_every,
        "pack_sha256": file_hash(pack),
        "binary_sha256": file_hash(binary),
        "timing": timing_breakdown(payload, wall_ms=wall_ms),
        "response": payload,
    }


def run_native_duel(
    binary: Path,
    pack: Path,
    decks: list[str] | None = None,
    *,
    format_name: str = "duel",
    registrations: list[str] | None = None,
    labels: list[str] | None = None,
    seed: int = 1,
    first: int = 0,
    life: int | None = None,
    policy: str | None = None,
    policy_seed: int | None = None,
    max_steps: int | None = None,
    max_decisions: int | None = None,
    max_ms: int | None = None,
    review_profile: str = "commander_review",
    verify_save: bool = True,
    scratch: Path,
    timeout: int = 300,
) -> dict:
    """Invoke standalone `np_native duel` for 2P duels or 4P pods with zero Python fallback."""
    _assert_np_native_binary(binary)
    decks = list(decks or [])
    registrations = list(registrations or [])
    labels = list(labels or [])
    if decks and registrations:
        raise ValueError("duel cannot combine --deck and --registration")
    expected_seats = {"duel": 2, "pod": 4, "constructed": 2}
    if format_name not in expected_seats:
        raise ValueError(f"Unsupported format {format_name!r}; expected duel, pod, or constructed")
    seats = len(registrations) if registrations else len(decks)
    if seats != expected_seats[format_name]:
        raise ValueError(f"{format_name} requires exactly {expected_seats[format_name]} seats, got {seats}")
    if labels and len(labels) != seats:
        raise ValueError(f"--label count ({len(labels)}) must match seat count ({seats})")
    if life is None:
        life = 20 if format_name == "constructed" else 40
    steps = max_steps if max_steps is not None else max_decisions
    cmd = [
        binary, "duel",
        "--artifact", pack,
        "--format", format_name,
        "--seed", str(seed),
        "--first", str(first),
        "--life", str(life),
        "--review-profile", review_profile,
    ]
    for deck in decks:
        cmd.extend(["--deck", deck])
    for reg in registrations:
        cmd.extend(["--registration", reg])
    for label in labels:
        cmd.extend(["--label", label])
    if policy is not None:
        cmd.extend(["--policy", policy])
    if policy_seed is not None:
        cmd.extend(["--policy-seed", str(policy_seed)])
    if steps is not None:
        cmd.extend(["--max-steps", str(steps)])
    if max_ms is not None:
        cmd.extend(["--max-ms", str(max_ms)])
    if verify_save:
        cmd.append("--verify-save")
    started = time.perf_counter()
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), codes=(0, 3), timeout=timeout)
    wall_ms = (time.perf_counter() - started) * 1000.0
    payload = _parse_last_json(result.stdout, "np_native duel")
    checks_ok, check_issues = _check_privacy_and_save(
        payload,
        expect_save_roundtrip=verify_save,
        expect_privacy_audit=True,
    )
    completed = result.returncode == 0 and payload.get("status") == "duel_completed" and checks_ok
    return {
        "exit_code": result.returncode,
        "completed": completed,
        "verification_issues": check_issues,
        "format": format_name,
        "seats": seats,
        "seed": seed,
        "first": first,
        "life": life,
        "decks": decks,
        "registrations": registrations,
        "policy": policy,
        "verify_save": verify_save,
        "pack_sha256": file_hash(pack),
        "binary_sha256": file_hash(binary),
        "timing": timing_breakdown(payload, wall_ms=wall_ms),
        "response": payload,
    }


def run_inspect_save(
    binary: Path,
    save_path: Path,
    *,
    pack: Path | None = None,
    scratch: Path,
    timeout: int = 120,
) -> dict:
    """Invoke standalone `np_native inspect-save` with zero Python fallback."""
    _assert_np_native_binary(binary)
    cmd = [binary, "inspect-save", "--save", save_path]
    if pack is not None:
        cmd.extend(["--artifact", pack])
    started = time.perf_counter()
    result = run(cmd, cwd=scratch, env=isolated_environment(scratch), codes=(0, 3), timeout=timeout)
    wall_ms = (time.perf_counter() - started) * 1000.0
    payload = _parse_last_json(result.stdout, "np_native inspect-save")
    checks_ok, check_issues = _check_privacy_and_save(
        payload,
        expect_privacy_audit=(pack is not None),
    )
    catalog_ok = (pack is None) or bool(payload.get("catalog_verified"))
    valid = (
        result.returncode == 0
        and payload.get("status") == "save_valid"
        and catalog_ok
        and checks_ok
    )
    if pack is not None and not catalog_ok:
        check_issues.append("catalog_not_verified")
    return {
        "exit_code": result.returncode,
        "valid": valid,
        "verification_issues": check_issues,
        "save_sha256": file_hash(save_path),
        "pack_sha256": file_hash(pack) if pack is not None else None,
        "binary_sha256": file_hash(binary),
        "timing": timing_breakdown(payload, wall_ms=wall_ms),
        "response": payload,
    }


def inspect(args):
    if args.mode == "project":
        with tempfile.TemporaryDirectory(prefix="np-project-verify-", dir=args.scratch) as directory:
            translation = run_np_project(
                args.binary.resolve(strict=True),
                [path.resolve(strict=True) for path in args.input],
                args.project_output.resolve(),
                schema_version=args.schema_version,
                profile=args.profile,
                threads=args.threads,
                output_format=args.output_format,
                diff_baseline=args.diff_baseline.resolve(strict=True) if args.diff_baseline else None,
                check_groups=True,
                scratch=Path(directory),
            )
        passed = translation["strict_validation_failed"] == 0 and (
            not args.fail_on_regression
            or not translation["diff"]
            or translation["diff"]["regressed_count"] == 0
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-project",
            "result": "passed" if passed else "failed",
            "python_fallback_detected": False,
            "metrics": metric_buckets(translation=translation),
        }
    if args.mode == "check-pack":
        with tempfile.TemporaryDirectory(prefix="np-check-pack-", dir=args.scratch) as directory:
            admission = run_check_pack(
                args.binary.resolve(strict=True),
                args.pack.resolve(strict=True),
                review_profile=args.review_profile,
                scratch=Path(directory),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-check-pack",
            "result": "passed" if admission["admitted"] else "failed",
            "python_fallback_detected": False,
            "timing": admission["timing"],
            "metrics": metric_buckets(admission=admission),
        }
    if args.mode == "admit-deck":
        with tempfile.TemporaryDirectory(prefix="np-admit-deck-", dir=args.scratch) as directory:
            admission = run_admit_deck(
                args.binary.resolve(strict=True),
                args.pack.resolve(strict=True),
                args.deck,
                registrations=args.registration,
                decklists=[path.resolve(strict=True) for path in (args.decklist or [])],
                format_name=args.format,
                review_profile=args.review_profile,
                scratch=Path(directory),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-admit-deck",
            "result": "passed" if admission["admitted"] else "failed",
            "python_fallback_detected": False,
            "timing": admission["timing"],
            "metrics": metric_buckets(admission=admission),
        }
    if args.mode == "replay":
        with tempfile.TemporaryDirectory(prefix="np-replay-", dir=args.scratch) as directory:
            replay_result = run_native_replay(
                args.binary.resolve(strict=True),
                args.pack.resolve(strict=True),
                args.commands.resolve(strict=True),
                resume=args.resume.resolve(strict=True) if args.resume else None,
                format_name=args.format,
                decks=args.deck,
                registrations=args.registration,
                labels=args.label,
                seed=args.seed,
                first=args.first,
                life=args.life,
                review_profile=args.review_profile,
                verify_save=args.verify_save,
                verify_visibility=args.verify_visibility,
                roundtrip_every=args.roundtrip_every,
                expected_hash=args.expected_hash,
                expected_events=args.expected_events,
                expected_revision=args.expected_revision,
                max_ms=args.max_ms,
                scratch=Path(directory),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-replay",
            "result": "passed" if replay_result["verified"] else "failed",
            "python_fallback_detected": False,
            "timing": replay_result["timing"],
            "metrics": metric_buckets(live_play=replay_result),
        }
    if args.mode == "duel":
        with tempfile.TemporaryDirectory(prefix="np-duel-", dir=args.scratch) as directory:
            duel_result = run_native_duel(
                args.binary.resolve(strict=True),
                args.pack.resolve(strict=True),
                args.deck,
                format_name=args.format,
                registrations=args.registration,
                labels=args.label,
                seed=args.seed,
                first=args.first,
                life=args.life,
                policy=args.policy,
                policy_seed=args.policy_seed,
                max_steps=args.max_steps,
                max_ms=args.max_ms,
                review_profile=args.review_profile,
                verify_save=args.verify_save,
                scratch=Path(directory),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-duel",
            "result": "passed" if duel_result["completed"] else "failed",
            "python_fallback_detected": False,
            "timing": duel_result["timing"],
            "metrics": metric_buckets(live_play=duel_result),
        }
    if args.mode == "inspect-save":
        with tempfile.TemporaryDirectory(prefix="np-inspect-save-", dir=args.scratch) as directory:
            save_result = run_inspect_save(
                args.binary.resolve(strict=True),
                args.save.resolve(strict=True),
                pack=args.pack.resolve(strict=True) if args.pack else None,
                scratch=Path(directory),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-inspect-save",
            "result": "passed" if save_result["valid"] else "failed",
            "python_fallback_detected": False,
            "timing": save_result["timing"],
            "metrics": metric_buckets(live_play=save_result),
        }

    repo = args.repo.resolve()
    source = frozen_source(repo, args.revision)
    binary_name = getattr(args, "bin_name", BINARY)
    graph = selected_graph(repo, args.target_triple, binary_name)
    if args.mode == "graph":
        receipt = {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-graph",
            "result": "passed",
            "source": source,
            "selected_graph": graph,
        }
    else:
        binary = args.binary.resolve(strict=True)
        pack = args.pack.resolve(strict=True)
        build = verify_build(repo, source, args.target_triple, binary, args.build_receipt, binary_name)
        import_evidence = linkage(binary, args.link_tool, repo)
        with tempfile.TemporaryDirectory(prefix="np-native-boundary-", dir=args.scratch) as directory:
            execution = strict_probe(
                binary, pack, args.format, args.deck, args.seed, Path(directory),
                args.commands.resolve(strict=True) if args.commands else None,
                args.resume.resolve(strict=True) if args.resume else None,
            )
        if file_hash(binary) != build["binary_sha256"] or file_hash(pack) != execution["pack_sha256"]:
            raise ValueError("Verified runner or card pack changed during strict execution")
        receipt = {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-boundary",
            "result": "passed",
            "source": source,
            "binary_sha256": build["binary_sha256"],
            "build_receipt_sha256": build["receipt_sha256"],
            "selected_graph": graph,
            "linkage": import_evidence,
            "strict_execution": execution,
        }
    if frozen_source(repo, args.revision) != source:
        raise ValueError("Source changed during verification")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    graph = modes.add_parser("graph")
    boundary = modes.add_parser("boundary")
    for command in (graph, boundary):
        command.add_argument("--repo", type=Path, required=True)
        command.add_argument("--revision", required=True)
        command.add_argument("--target-triple", required=True)
        command.add_argument("--bin", dest="bin_name", choices=STANDALONE_BINARIES, default=BINARY)
        command.add_argument("--output", type=Path)
    boundary.add_argument("--binary", type=Path, required=True)
    boundary.add_argument("--link-tool", type=Path)
    boundary.add_argument("--build-receipt", type=Path, required=True)
    boundary.add_argument("--pack", type=Path, required=True)
    boundary.add_argument("--format", choices=["duel", "pod"], required=True)
    boundary.add_argument("--deck", action="append", required=True)
    boundary.add_argument("--seed", type=int, required=True)
    boundary.add_argument("--commands", type=Path)
    boundary.add_argument("--resume", type=Path, help="Initial trusted fixture for the scripted replay")
    boundary.add_argument("--scratch", type=Path, required=True)

    project = modes.add_parser("project")
    project.add_argument("--binary", type=Path, required=True)
    project.add_argument("--input", action="append", type=Path, required=True)
    project.add_argument("--project-output", type=Path, required=True)
    project.add_argument("--schema-version", type=int, choices=range(1, 7), default=6)
    project.add_argument("--profile", choices=["commander_review", "commander_duel", "traditional"], default="commander_review")
    project.add_argument("--threads", type=int)
    project.add_argument("--output-format", choices=["json", "jsonl"], default="json")
    project.add_argument("--diff-baseline", type=Path)
    project.add_argument("--fail-on-regression", action="store_true")
    project.add_argument("--scratch", type=Path)
    project.add_argument("--output", type=Path)

    check_pack = modes.add_parser("check-pack")
    check_pack.add_argument("--binary", type=Path, required=True)
    check_pack.add_argument("--pack", type=Path, required=True)
    check_pack.add_argument("--review-profile", choices=["commander_review", "commander_duel", "traditional"], default="commander_review")
    check_pack.add_argument("--scratch", type=Path)
    check_pack.add_argument("--output", type=Path)

    admit = modes.add_parser("admit-deck")
    admit.add_argument("--binary", type=Path, required=True)
    admit.add_argument("--pack", type=Path, required=True)
    admit.add_argument("--format", choices=["commander", "duel", "pod", "constructed", "traditional"])
    admit.add_argument("--deck", action="append", default=[])
    admit.add_argument("--registration", action="append", default=[])
    admit.add_argument("--decklist", action="append", type=Path, default=[])
    admit.add_argument("--review-profile", choices=["commander_review", "commander_duel", "traditional"], default="commander_review")
    admit.add_argument("--scratch", type=Path)
    admit.add_argument("--output", type=Path)

    replay = modes.add_parser("replay")
    replay.add_argument("--binary", type=Path, required=True)
    replay.add_argument("--pack", type=Path, required=True)
    replay.add_argument("--commands", type=Path, required=True)
    replay.add_argument("--resume", type=Path)
    replay.add_argument("--format", choices=["duel", "pod", "constructed"])
    replay.add_argument("--deck", action="append", default=[])
    replay.add_argument("--registration", action="append", default=[])
    replay.add_argument("--label", action="append", default=[])
    replay.add_argument("--seed", type=int)
    replay.add_argument("--first", type=int)
    replay.add_argument("--life", type=int, choices=[20, 40])
    replay.add_argument("--review-profile", choices=["commander_review", "commander_duel", "traditional"])
    replay.add_argument("--verify-save", action=argparse.BooleanOptionalAction, default=True)
    replay.add_argument("--verify-visibility", action=argparse.BooleanOptionalAction, default=True)
    replay.add_argument("--roundtrip-every", type=int)
    replay.add_argument("--expected-hash")
    replay.add_argument("--expected-events", type=int)
    replay.add_argument("--expected-revision", type=int)
    replay.add_argument("--max-ms", type=int)
    replay.add_argument("--scratch", type=Path)
    replay.add_argument("--output", type=Path)

    duel = modes.add_parser("duel")
    duel.add_argument("--binary", type=Path, required=True)
    duel.add_argument("--pack", type=Path, required=True)
    duel.add_argument("--format", choices=["duel", "pod", "constructed"], default="duel")
    duel.add_argument("--deck", action="append", default=[])
    duel.add_argument("--registration", action="append", default=[])
    duel.add_argument("--label", action="append", default=[])
    duel.add_argument("--seed", type=int, default=1)
    duel.add_argument("--first", type=int, default=0)
    duel.add_argument("--life", type=int, choices=[20, 40])
    duel.add_argument("--policy")
    duel.add_argument("--policy-seed", type=int)
    duel.add_argument("--max-steps", type=int)
    duel.add_argument("--max-decisions", dest="max_steps", type=int)
    duel.add_argument("--max-ms", type=int)
    duel.add_argument("--review-profile", choices=["commander_review", "commander_duel", "traditional"], default="commander_review")
    duel.add_argument("--verify-save", action=argparse.BooleanOptionalAction, default=True)
    duel.add_argument("--scratch", type=Path)
    duel.add_argument("--output", type=Path)

    inspect_save = modes.add_parser("inspect-save")
    inspect_save.add_argument("--binary", type=Path, required=True)
    inspect_save.add_argument("--save", type=Path, required=True)
    inspect_save.add_argument("--pack", type=Path)
    inspect_save.add_argument("--scratch", type=Path)
    inspect_save.add_argument("--output", type=Path)

    args = parser.parse_args()
    if args.mode == "boundary" and args.resume and not args.commands:
        boundary.error("--resume requires --commands")
    if args.mode == "admit-deck" and not (args.deck or args.registration or args.decklist):
        admit.error("admit-deck requires at least one --deck, --registration, or --decklist")
    if args.mode == "duel":
        if args.deck and args.registration:
            duel.error("duel cannot combine --deck and --registration")
        needed = 4 if args.format == "pod" else 2
        count = len(args.registration) if args.registration else len(args.deck)
        if count != needed:
            duel.error(f"{args.format} requires exactly {needed} --deck or --registration entries")
    result = inspect(args)
    data = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            out.write(data)
    else:
        print(data, end="")
    if result.get("result") != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
