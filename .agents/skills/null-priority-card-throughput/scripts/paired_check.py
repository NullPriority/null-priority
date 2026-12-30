"""Batched compact-first -> pinned unittest runner with distilled summary.

Offloads repetitive CLI assembly, UTF-16 log parsing, and pass/fail/skip
summarization from LLM inference turns. Encourages batching 3-4 suites per
invocation to avoid ~15-20s Python startup overhead per suite.

Usage:
    python paired_check.py --repo <worktree> --log-dir <dir> [--label wave8c] \\
        tests.test_suite_a tests.test_suite_b tests.test_suite_c
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RAN_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s")
STATUS_RE = re.compile(r"^(OK|FAILED)(?:\s*\(([^)]+)\))?$", re.M)
SKIP_RE = re.compile(r"skipped=(\d+)")
ERR_RE = re.compile(r"errors=(\d+)")
FAIL_RE = re.compile(r"failures=(\d+)")
HEADER_RE = re.compile(r"^(FAIL|ERROR):\s+(.+)$", re.M)


def find_compact_db(repo: Path) -> Path | None:
    for cand in [
        repo / "local/test-data/ci.sqlite3",
        repo / "tests/fixtures/compact-ci.sqlite",
        repo / "tests/fixtures/compact_ci.sqlite",
        repo / "data/compact-ci.sqlite",
    ]:
        if cand.is_file():
            return cand
    return None


def catalog_paths(repo, args, env):
    """Select distinct real catalogs before launching either test process."""
    pin = env.get("QUORUNE_PINNED_CARD_DB")
    digest = env.get("QUORUNE_PINNED_ORACLE_SHA256")
    if pin is not None or digest is not None:
        if not pin or not Path(pin).is_absolute() or not digest:
            raise ValueError("A configured pinned catalog requires its absolute path and Oracle SHA-256")
    pinned = Path(args.pinned_db or pin or env.get("MTG_CARD_DB") or repo / "data/scryfall-current.sqlite3").resolve()
    if not pinned.is_file():
        raise ValueError("Supply --pinned-db or set MTG_CARD_DB to the pinned database")
    if pin and not pinned.samefile(pin):
        raise ValueError("The requested database differs from the configured Oracle pin")
    if args.pinned_only:
        return None, pinned

    compact = args.compact_db or env.get("NP_TEST_DATABASE") or env.get("QUORUNE_TEST_DB") or find_compact_db(repo)
    if not compact or not Path(compact).is_file():
        raise ValueError("Supply --compact-db or build local/test-data/ci.sqlite3 with build_test_database.py build-ci")
    compact = Path(compact).resolve()
    if compact.samefile(pinned):
        raise ValueError("The compact and pinned databases must be distinct files")
    return compact, pinned


def lane_environment(repo, env, profile, database):
    values = dict(env)
    if profile == "compact":
        # tests.common resolves this pair ahead of MTG_CARD_DB. Keep it only
        # in the pinned process, where its original digest must be checked.
        values.pop("QUORUNE_PINNED_CARD_DB", None)
        values.pop("QUORUNE_PINNED_ORACLE_SHA256", None)
    paths = [str(repo), str(repo / "tests")]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    values.update(
        MTG_CARD_DB=str(database), QUORUNE_TEST_DB=str(database), NP_TEST_DATABASE=str(database),
        QUORUNE_TEST_PROFILE=profile, NP_TEST_PROFILE=profile, PYTHONPATH=os.pathsep.join(paths),
    )
    return values


def lane_passed(result):
    return bool(
        result and result["returncode"] == 0 and result["status"] == "OK"
        and result["ran"] > result["skipped"] and not result["failures"] and not result["errors"]
    )


def parse_unittest_output(text: str) -> dict:
    ran_m = RAN_RE.search(text)
    status_ms = list(STATUS_RE.finditer(text))
    status_m = status_ms[-1] if status_ms else None
    detail = status_m.group(2) if (status_m and status_m.group(2)) else ""
    skip_m = SKIP_RE.search(detail)
    err_m = ERR_RE.search(detail)
    fail_m = FAIL_RE.search(detail)
    headers = [f"{m.group(1)}: {m.group(2)}" for m in HEADER_RE.finditer(text)]
    assert_lines = [l.strip() for l in text.splitlines() if l.strip().startswith(("AssertionError:", "KeyError:", "AttributeError:", "TypeError:", "ValueError:", "RuntimeError:"))]
    return {
        "ran": int(ran_m.group(1)) if ran_m else 0,
        "seconds": float(ran_m.group(2)) if ran_m else 0.0,
        "status": status_m.group(1) if status_m else "UNKNOWN",
        "skipped": int(skip_m.group(1)) if skip_m else 0,
        "errors": int(err_m.group(1)) if err_m else 0,
        "failures": int(fail_m.group(1)) if fail_m else 0,
        "failed_cases": headers[:10],
        "first_exception": assert_lines[0][:200] if assert_lines else "",
    }


def run_lane(python_exe: str, repo: Path, modules: list[str], env: dict[str, str], log_path: Path, timeout: int) -> dict:
    t0 = time.monotonic()
    cmd = [python_exe, "-m", "unittest", "-v", *modules]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(
            cmd,
            cwd=str(repo),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        out = (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")
        rc = r.returncode
    except subprocess.TimeoutExpired as exc:
        out = f"TIMEOUT after {timeout}s\n{(exc.stdout or '')}\n{(exc.stderr or '')}"
        rc = 124
    log_path.write_text(out, encoding="utf-8", newline="\n")
    parsed = parse_unittest_output(out)
    parsed["returncode"] = rc
    parsed["wall_s"] = round(time.monotonic() - t0, 2)
    parsed["log"] = str(log_path)
    parsed["database"] = env["MTG_CARD_DB"]
    return parsed


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Run batched compact-first -> pinned unittest lanes.")
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--log-dir", required=True, type=Path)
    ap.add_argument("--label", default="batch")
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--compact-db", type=Path, default=None, help="Override compact DB env NP_TEST_DATABASE/QUORUNE_TEST_DB")
    ap.add_argument("--pinned-db", type=Path, help="Pinned catalog, defaulting to the configured database")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--always-pinned", action="store_true", help="Run pinned even if compact fails")
    ap.add_argument("--pinned-only", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("modules", nargs="+", help="Dotted unittest modules (e.g. tests.test_foo)")
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    log_dir = args.log_dir.resolve()
    try:
        compact_db, pinned_db = catalog_paths(repo, args, os.environ)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))

    base_env = os.environ.copy()
    base_env["PYTHONUTF8"] = "1"
    base_env["PYTHONUNBUFFERED"] = "1"

    result: dict = {"label": args.label, "modules": args.modules, "compact": None, "pinned": None}
    if not args.pinned_only:
        c_env = lane_environment(repo, base_env, "compact", compact_db)
        c_log = log_dir / f"compact-{args.label}.log"
        result["compact"] = run_lane(args.python, repo, args.modules, c_env, c_log, args.timeout)

    if args.pinned_only or args.always_pinned or lane_passed(result["compact"]):
        p_env = lane_environment(repo, base_env, "pinned", pinned_db)
        p_log = log_dir / f"pinned-{args.label}.log"
        result["pinned"] = run_lane(args.python, repo, args.modules, p_env, p_log, args.timeout)

    ok = (args.pinned_only or lane_passed(result["compact"])) and lane_passed(result["pinned"])
    result["ok"] = ok

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"PAIRED[{args.label}]: ok={ok} suites={len(args.modules)}")
        for lane in ("compact", "pinned"):
            d = result[lane]
            if not d:
                print(f"  {lane}: SKIPPED")
                continue
            print(f"  {lane}: {d['status']} ran={d['ran']} skip={d['skipped']} err={d['errors']} fail={d['failures']} wall={d['wall_s']}s log={d['log']}")
            for hc in d["failed_cases"][:5]:
                print(f"    - {hc}")
            if d["first_exception"]:
                print(f"    ! {d['first_exception']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
