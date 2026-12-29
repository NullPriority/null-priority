"""Static wiring, dead-handler, and size-guard checker for a mechanic owner.

Replaces repetitive manual checks before handoff:
  - Confirms which of the 8 shared registration hubs reference `<slug>`
  - Finds public functions defined in `quorune/rules/<slug>.py` with 0 callers
    outside the owner module (dead handlers!)
  - Flags module line count & top function sizes approaching
    validate_architecture.py oversized thresholds (prevents 1,000-line commits!)

Usage:
    python check_wiring.py --repo <worktree> --slug <mechanic_slug> [--json]
"""
from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

HUBS = (
    "platform/test-shards.json",
    "quorune/rules/capability_coverage.py",
    "quorune/rules/special_node_shapes.py",
    "quorune/rules/event_subscriptions.py",
    "quorune/compiler/resolution_effect_templates.py",
    "quorune/compiler/program_generation.py",
    "quorune/semantic_runtime/effect_handlers.py",
    "quorune/semantic_runtime/extended_resolution_choices.py",
)

MODULE_WARN_LINES = 800
FUNC_WARN_LINES = 120


def git_grep_count(repo: Path, needle: str, exclude_rel: str) -> int:
    r = subprocess.run(
        ["git", "-C", str(repo), "grep", "-l", "-F", needle, "--", "quorune/", "tests/"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if r.returncode != 0:
        return 0
    hits = [l.strip().replace("\\", "/") for l in r.stdout.splitlines() if l.strip()]
    return sum(1 for h in hits if h != exclude_rel)


def inspect_module(repo: Path, rel: str) -> dict:
    p = repo / rel
    if not p.is_file():
        return {"path": rel, "exists": False}
    text = p.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    big_funcs: list[dict] = []
    dead_public: list[str] = []
    try:
        tree = ast.parse(text, filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                span = (getattr(node, "end_lineno", node.lineno) or node.lineno) - node.lineno + 1
                if span >= FUNC_WARN_LINES:
                    big_funcs.append({"name": node.name, "lines": span})
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                if git_grep_count(repo, node.name, rel) == 0:
                    dead_public.append(node.name)
    except SyntaxError as exc:
        return {"path": rel, "exists": True, "syntax_error": str(exc)}
    return {
        "path": rel,
        "exists": True,
        "lines": len(lines),
        "oversized_warning": len(lines) >= MODULE_WARN_LINES,
        "big_funcs": sorted(big_funcs, key=lambda x: -x["lines"]),
        "dead_public_funcs": dead_public,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Static wiring, dead-handler, and size check for a mechanic.")
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    slug = args.slug.strip()

    modules = [
        inspect_module(repo, f"quorune/rules/{slug}.py"),
        inspect_module(repo, f"quorune/compiler/{slug}_templates.py"),
        inspect_module(repo, f"tests/test_{slug}.py"),
    ]

    hub_hits: dict[str, bool] = {}
    for hub in HUBS:
        hp = repo / hub
        hub_hits[hub] = bool(hp.is_file() and slug in hp.read_text(encoding="utf-8", errors="replace"))

    warnings = []
    for m in modules:
        if m.get("oversized_warning"):
            warnings.append(f"BIG_MODULE: {m['path']} ({m['lines']}L >= {MODULE_WARN_LINES}L)")
        for bf in m.get("big_funcs", []):
            warnings.append(f"BIG_FUNC: {m['path']}::{bf['name']} ({bf['lines']}L >= {FUNC_WARN_LINES}L)")
        if m["path"].startswith("quorune/"):
            for df in m.get("dead_public_funcs", []):
                warnings.append(f"DEAD_HANDLER: {m['path']}::{df} (0 external refs)")

    data = {"slug": slug, "modules": modules, "hubs_referencing_slug": hub_hits, "warnings": warnings}
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        wired = [h for h, v in hub_hits.items() if v]
        print(f"WIRING[{slug}]: hubs={len(wired)}/{len(HUBS)} warnings={len(warnings)}")
        for m in modules:
            if m["exists"]:
                print(f"  FILE {m['path']}: {m.get('lines','?')}L dead={len(m.get('dead_public_funcs',[]))} big_fn={len(m.get('big_funcs',[]))}")
            else:
                print(f"  MISS {m['path']}")
        print(f"  WIRED_HUBS: {wired}")
        for w in warnings:
            print(f"  WARN {w}")
    return 0 if not warnings else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
