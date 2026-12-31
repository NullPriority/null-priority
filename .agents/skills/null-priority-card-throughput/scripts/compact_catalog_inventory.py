"""Compare test literals with a compact database and the pinned catalog, offline.

This is triage evidence. Tokens, subtype words and deliberately absent values
can all match card names. Check the source locations before exporting cards.
Run the repository's compact lookups, database build and focused tests separately.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3


def selected_modules(path):
    text = path.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("{"):
        report = json.loads(text)
        rows = [
            row["path"] for row in report["changes"]
            if row["status"] != "D" and re.fullmatch(r"tests/test_\w+\.py", row["path"])
        ]
    else:
        rows = text.splitlines()
    modules = set()
    for row in rows:
        value = row.strip()
        if not value:
            continue
        if value.startswith("tests/") and value.endswith(".py"):
            value = value[6:-3]
        value = value.removeprefix("tests.")
        if not re.fullmatch(r"test_\w+", value):
            raise ValueError(f"invalid unittest module {value!r}")
        modules.add(value)
    if not modules:
        raise ValueError("the selection has no active test modules")
    return sorted(modules)


def read_catalog(path):
    resolved = path.resolve(strict=True)
    with closing(sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)) as db:
        by_id = dict(db.execute("SELECT oracle_id, name FROM cards"))
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
    by_name = defaultdict(list)
    for oid, name in by_id.items():
        by_name[name].append(oid)
    return by_id, by_name, {
        "path": str(resolved), "cards": len(by_id),
        "oracle_source_sha256": metadata.get("oracle_source_sha256"),
        "rulings_source_sha256": metadata.get("rulings_source_sha256"),
    }


def compare(repo, modules, compact_path, pinned_path):
    if compact_path.samefile(pinned_path):
        raise ValueError("the compact and pinned databases must be separate")
    compact, names, compact_source = read_catalog(compact_path)
    pinned, candidates, pinned_source = read_catalog(pinned_path)
    if not pinned or not compact:
        raise ValueError("both catalogs must contain cards")
    references = defaultdict(list)
    source_hashes = {}
    for module in modules:
        source = f"tests/{module}.py"
        data = (repo / source).read_bytes()
        source_hashes[source] = hashlib.sha256(data).hexdigest()
        for node in ast.walk(ast.parse(data, filename=source)):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            value = node.value
            if value in pinned and value not in compact:
                references["oracle_id", value].append([source, node.lineno])
            if value in candidates and value not in names:
                references["name", value].append([source, node.lineno])
    missing = []
    for (kind, value), locations in sorted(references.items()):
        ids = [value] if kind == "oracle_id" else sorted(candidates[value])
        missing.append({
            "kind": kind,
            "name": pinned[ids[0]],
            "oracle_ids": ids,
            "locations": sorted(locations),
        })
    return {
        "compact": compact_source,
        "pinned": pinned_source,
        "modules": modules,
        "source_sha256": source_hashes,
        "missing_literals": missing,
        "scope": "Review literal matches at their source sites. This inventory does not certify coverage.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--modules-file", type=Path, required=True,
                        help="One test module per line or the JSON from review_committed_range.py")
    parser.add_argument("--compact-db", type=Path, required=True)
    parser.add_argument("--pinned-db", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = compare(
            args.repo, selected_modules(args.modules_file), args.compact_db, args.pinned_db,
        )
    except (OSError, SyntaxError, KeyError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
