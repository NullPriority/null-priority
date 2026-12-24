from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quorune.util import stable_json
from scripts.compact_ci_report import (
    COMPACT_CI_REPORT_MARKDOWN_PATH,
    COMPACT_CI_REPORT_PATH,
    build_dependency_report,
    dependency_report_bytes,
    report_markdown,
)


JSON_OUTPUT = ROOT / COMPACT_CI_REPORT_PATH
MARKDOWN_OUTPUT = ROOT / COMPACT_CI_REPORT_MARKDOWN_PATH


def render() -> tuple[bytes, str]:
    report = build_dependency_report(root=ROOT)
    if not report["closed"]:
        raise ValueError(
            "Compact CI card/deck dependency coverage is open; run "
            "scripts/build_test_database.py validate-ci-dependencies for details"
        )
    return dependency_report_bytes(report), report_markdown(report)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify compact-CI card dependency closure"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--write-and-verify", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--verify-metadata", action="store_true")
    args = parser.parse_args()
    if args.verify_metadata:
        from scripts.compact_ci_report import load_dependency_report
        from scripts.source_tree_fingerprint import (
            SOURCE_TREE_FINGERPRINT_ALGORITHM,
            tracked_worktree_source_fingerprint,
        )

        if not JSON_OUTPUT.is_file() or not MARKDOWN_OUTPUT.is_file():
            print("Missing compact-CI dependency outputs", file=sys.stderr)
            return 1
        report = load_dependency_report(JSON_OUTPUT)
        if (
            report.get("closed") is not True
            or report.get("source_tree_fingerprint_algorithm") != SOURCE_TREE_FINGERPRINT_ALGORITHM
            or report.get("source_tree_fingerprint") != tracked_worktree_source_fingerprint(ROOT)
            or MARKDOWN_OUTPUT.read_text(encoding="utf-8") != report_markdown(report)
        ):
            print("Compact-CI dependency metadata verification failed", file=sys.stderr)
            return 1
        print(stable_json({"closed": True, "verified": "metadata"}))
        return 0
    compressed, markdown = render()
    stale = []
    if not JSON_OUTPUT.is_file() or JSON_OUTPUT.read_bytes() != compressed:
        stale.append(JSON_OUTPUT.relative_to(ROOT).as_posix())
    if not MARKDOWN_OUTPUT.is_file() or MARKDOWN_OUTPUT.read_text(encoding="utf-8") != markdown:
        stale.append(MARKDOWN_OUTPUT.relative_to(ROOT).as_posix())
    if args.check:
        if stale:
            print("Stale compact-CI dependency outputs: " + ", ".join(stale))
            return 1
        print(stable_json({"closed": True, "stale": []}))
        return 0
    JSON_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUTPUT.write_bytes(compressed)
    MARKDOWN_OUTPUT.write_text(markdown, encoding="utf-8", newline="\n")
    if args.write_and_verify:
        if (
            JSON_OUTPUT.read_bytes() != compressed
            or MARKDOWN_OUTPUT.read_text(encoding="utf-8") != markdown
        ):
            print("Compact-CI dependency write verification failed", file=sys.stderr)
            return 1
    print(stable_json({"closed": True, "outputs": sorted(stale)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
