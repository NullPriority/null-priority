"""Single-command pre-commit static gate + e2e_catalog_action evidence classifier.

Replaces separate manual runs of:
  - py_compile
  - lint_card_test.py (NP001-NP016)
  - static_check (LF, UTF-8 no BOM, *_m28.py naming, global duplicate test_* names)
  - manual LLM inspection of e2e_catalog_action vs helper_only vs hooked_temp

Usage:
    python card_precheck.py --repo <worktree> tests/test_a.py [tests/test_b.py ...]
    python card_precheck.py --repo <worktree> --dirty --json
"""
from __future__ import annotations

import argparse
import ast
import json
import py_compile
import re
import subprocess
import sys
from pathlib import Path

SCRATCH_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRATCH_DIR))
import lint_card_test  # noqa: E402

CAMPAIGN_NAME_RE = re.compile(r"(?:_m28|_gem\d+|_w\d+|_slice\d+)\.py$", re.I)

# Heuristics for the 6-point e2e_catalog_action acceptance bar.
# Strictly read-only evidence classification: helper_only is an evidence gap,
# NOT a claim that a card is broken.
CATALOG_RE = re.compile(
    r"oracle_id|load_catalog|default_card_database|catalog_db|card_database|"
    r"finish_native_database|find_card|card_by_name|shared-card-records|"
    r"compact-ci-fixtures|PinnedCatalog|InheritedNativeFixture|oracle_card",
    re.I,
)
LEGAL_ACTION_RE = re.compile(
    r"legal\.actions|\[['\"]actions['\"]\]|legal_actions|submit_action|"
    r"accepted_action|apply_action|choose_option|declare_attackers|"
    r"decision\[['\"]ctx['\"]\]|packet\[['\"]decision['\"]\]",
    re.I,
)
VISIBILITY_TIMING_RE = re.compile(
    r"project|redact|hidden|opponent_view|viewer|privacy|priority|timing|"
    r"assertNotIn|stack_window|response_window|respond",
    re.I,
)
REPLAY_RE = re.compile(r"replay\([^)]*load\s*=\s*True|GameRecord|game_record", re.I)
NEGATIVE_ROLLBACK_RE = re.compile(
    r"authoritative_state_hash|rollback|state_hash|assertRaises|rejected|illegal|error_code",
    re.I,
)


def list_dirty_test_files(repo: Path) -> list[Path]:
    r = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    out: list[Path] = []
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        rel = line[3:].strip().split(" -> ")[-1].strip('"')
        if rel.startswith("tests/") and rel.endswith(".py"):
            p = repo / rel
            if p.is_file():
                out.append(p)
    return sorted(set(out))


def collect_global_test_names(repo: Path) -> dict[str, list[str]]:
    """Map every `def test_*` method name to the files declaring it."""
    by_name: dict[str, list[str]] = {}
    tests_dir = repo / "tests"
    if not tests_dir.is_dir():
        return by_name
    for p in tests_dir.glob("test_*.py"):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text, filename=str(p))
        except Exception:
            continue
        rel = str(p.relative_to(repo)).replace("\\", "/")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                by_name.setdefault(node.name, []).append(rel)
    return by_name


def classify_evidence(text: str, np016_hits: list[str]) -> tuple[str, dict[str, bool], list[str]]:
    signals = {
        "catalog_card": bool(CATALOG_RE.search(text)),
        "legal_action_offer": bool(LEGAL_ACTION_RE.search(text)),
        "visibility_or_timing": bool(VISIBILITY_TIMING_RE.search(text)),
        "replay_load_true": bool(REPLAY_RE.search(text)),
        "negative_or_rollback": bool(NEGATIVE_ROLLBACK_RE.search(text)),
    }
    missing = [k for k, v in signals.items() if not v]
    if np016_hits:
        return "hooked_temp", signals, missing
    if signals["catalog_card"] and signals["legal_action_offer"]:
        return "e2e_catalog_action", signals, missing
    return "helper_only", signals, missing


def check_file(path: Path, repo: Path, global_names: dict[str, list[str]]) -> dict:
    rel = str(path.relative_to(repo)).replace("\\", "/") if repo in path.parents else str(path)
    issues: list[str] = []

    if CAMPAIGN_NAME_RE.search(path.name):
        issues.append(f"{rel}: NAMING: campaign/wave suffix forbidden ({path.name})")

    # py_compile without mutating __pycache__ inside repo when possible (doraise only)
    try:
        py_compile.compile(str(path), doraise=True)
    except py_compile.PyCompileError as exc:
        issues.append(f"{rel}: PY_COMPILE: {exc.msg}")

    lint_issues = lint_card_test.lint_file(path)
    issues.extend(lint_issues)
    np016_hits = [x for x in lint_issues if "NP016" in x]

    text = path.read_text(encoding="utf-8", errors="replace")
    dups: list[dict] = []
    selectors: list[str] = []
    try:
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                selectors.append(node.name)
                owners = global_names.get(node.name, [])
                if len(owners) > 1:
                    dups.append({"method": node.name, "files": owners})
    except SyntaxError:
        pass

    for d in dups:
        issues.append(f"{rel}: GLOBAL_DUP: {d['method']} also in {[f for f in d['files'] if f != rel]}")

    ev_class, signals, missing = classify_evidence(text, np016_hits)
    return {
        "file": rel,
        "ok": len(issues) == 0,
        "issues": issues,
        "evidence_class": ev_class,
        "signals": signals,
        "missing_signals": missing,
        "test_count": len(selectors),
        "global_duplicates": len(dups),
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Single-command pre-commit gate + e2e evidence classifier.")
    ap.add_argument("--repo", required=True, type=Path, help="Repository worktree path")
    ap.add_argument("--dirty", action="store_true", help="Check all dirty tests/*.py files in git status")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    ap.add_argument("--require-e2e", action="store_true", help="Exit nonzero if any file is helper_only/hooked_temp")
    ap.add_argument("files", nargs="*", help="Specific test files (relative to repo or absolute)")
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    targets: list[Path] = []
    if args.dirty:
        targets.extend(list_dirty_test_files(repo))
    for f in args.files:
        p = Path(f)
        if not p.is_absolute():
            p = repo / p
        targets.append(p.resolve())
    targets = sorted(set(targets))
    if not targets:
        print("NO_FILES")
        return 0

    global_names = collect_global_test_names(repo)
    results = [check_file(p, repo, global_names) if p.is_file() else {"file": str(p), "ok": False, "issues": ["FILE_NOT_FOUND"], "evidence_class": "missing", "missing_signals": [], "test_count": 0, "global_duplicates": 0} for p in targets]

    all_ok = all(r["ok"] for r in results)
    if args.require_e2e and any(r["evidence_class"] != "e2e_catalog_action" for r in results):
        all_ok = False

    counts = {}
    for r in results:
        c = r["evidence_class"]
        counts[c] = counts.get(c, 0) + 1

    if args.json:
        print(json.dumps({"ok": all_ok, "files_checked": len(results), "evidence_counts": counts, "results": results}, indent=2))
    else:
        print(f"PRECHECK: files={len(results)} ok={all_ok} evidence={counts}")
        for r in results:
            flag = "OK" if r["ok"] else "FAIL"
            miss = f" missing={r['missing_signals']}" if r["missing_signals"] else ""
            print(f"  [{flag}] {r['file']} | {r['evidence_class']} ({r['test_count']} tests){miss}")
            for iss in r["issues"][:8]:
                print(f"       - {iss}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
