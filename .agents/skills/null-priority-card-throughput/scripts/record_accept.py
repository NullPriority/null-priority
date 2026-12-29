"""Validated, deduplicated appender for m28-ledger.jsonl.

Offloads manual JSON row construction, log verification, selector checking,
git HEAD/tree lookup, and duplicate Oracle ID prevention from inference.

Usage:
    python record_accept.py \\
        --ledger <m28-ledger.jsonl> \\
        --repo <worktree> \\
        --compact-log <compact.log> \\
        --paired-log <pinned.log> \\
        --reviewer <agent-id> \\
        --entries entries.json \\
        [--apply]

entries.json format (list of objects):
    [{"oracle_id": "...", "name": "...", "test_file": "tests/test_x.py",
      "selector": "test_e2e_catalog_action_...", "evidence_class": "e2e_catalog_action",
      "category": "residual_retired"}]
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRATCH_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRATCH_DIR))
import lint_card_test  # noqa: E402

STATUS_OK_RE = re.compile(r"^OK(?:\s*\([^)]*\))?$", re.M)


def read_text_auto(p: Path) -> str:
    b = p.read_bytes()
    return b.decode("utf-16" if b.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", errors="replace")


def verify_log_ok(path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"LOG_NOT_FOUND: {path}"
    txt = read_text_auto(path)
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    tail = lines[-1] if lines else ""
    if STATUS_OK_RE.match(tail):
        return True, tail
    return False, f"LOG_NOT_OK ({path.name}): tail={tail!r}"


def git_rev(repo: Path, ref: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", ref], capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        raise RuntimeError(f"git rev-parse {ref} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def selector_exists(test_path: Path, selector: str) -> bool:
    if not test_path.is_file():
        return False
    try:
        tree = ast.parse(test_path.read_text(encoding="utf-8", errors="replace"), filename=str(test_path))
    except SyntaxError:
        return False
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == selector for n in ast.walk(tree))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Validate & append accepted cards to m28-ledger.jsonl.")
    ap.add_argument("--ledger", required=True, type=Path)
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--compact-log", required=True, type=Path)
    ap.add_argument("--paired-log", required=True, type=Path)
    ap.add_argument("--reviewer", required=True)
    ap.add_argument("--entries", required=True, type=Path)
    ap.add_argument("--apply", action="store_true", help="Actually append (default is dry-run validation)")
    args = ap.parse_args(argv)

    errors: list[str] = []
    for label, lp in (("compact_log", args.compact_log), ("paired_log", args.paired_log)):
        ok, msg = verify_log_ok(lp)
        if not ok:
            errors.append(f"{label}: {msg}")

    repo = args.repo.resolve()
    commit = git_rev(repo, "HEAD")
    tree = git_rev(repo, "HEAD^{tree}")

    existing_oids: set[str] = set()
    if args.ledger.is_file():
        for line in read_text_auto(args.ledger).splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if row.get("oracle_id"):
                    existing_oids.add(row["oracle_id"])
            except Exception:
                pass

    entries = json.loads(args.entries.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise SystemExit("entries.json must be a JSON list")

    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    to_append: list[dict] = []
    skipped_dups: list[str] = []
    lint_cache: dict[Path, list[str]] = {}

    for e in entries:
        oid = str(e.get("oracle_id") or "").strip()
        name = str(e.get("name") or "").strip()
        test_file = str(e.get("test_file") or "").strip().replace("\\", "/")
        selector = str(e.get("selector") or "").strip()
        ev_class = str(e.get("evidence_class") or "").strip()
        category = str(e.get("category") or "residual_retired").strip()

        if not oid or not name or not test_file or not selector:
            errors.append(f"MISSING_FIELDS: {e}")
            continue
        if ev_class != "e2e_catalog_action":
            errors.append(f"INVALID_EVIDENCE_CLASS ({name}): {ev_class!r} (only 'e2e_catalog_action' accepted)")
            continue
        if oid in existing_oids:
            skipped_dups.append(f"{name} ({oid})")
            continue
        tp = repo / test_file
        if not selector_exists(tp, selector):
            errors.append(f"SELECTOR_MISSING ({name}): {selector} not in {test_file}")
            continue
        if tp not in lint_cache:
            lint_cache[tp] = lint_card_test.lint_file(tp)
        np016 = [x for x in lint_cache[tp] if "NP016" in x]
        if np016:
            errors.append(f"NP016_BLOCKED ({name}): {np016[0]}")
            continue

        to_append.append({
            "oracle_id": oid,
            "name": name,
            "category": category,
            "commit": commit,
            "tree": tree,
            "reviewer": args.reviewer,
            "verdict": "ACCEPT",
            "evidence_class": ev_class,
            "selector": selector,
            "test_file": test_file,
            "compact_log": str(args.compact_log),
            "paired_log": str(args.paired_log),
            "accepted_at": now_iso,
        })
        existing_oids.add(oid)

    if errors:
        print("RECORD_ACCEPT: FAILED")
        for err in errors:
            print(f"  - {err}")
        return 1

    if args.apply and to_append:
        with args.ledger.open("a", encoding="utf-8", newline="\n") as fh:
            for row in to_append:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    mode = "APPLIED" if args.apply else "DRY_RUN"
    print(f"RECORD_ACCEPT[{mode}]: commit={commit[:9]} append={len(to_append)} skipped_dups={len(skipped_dups)}")
    for row in to_append:
        print(f"  + {row['name']} ({row['selector']})")
    for dup in skipped_dups:
        print(f"  = DUP {dup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
