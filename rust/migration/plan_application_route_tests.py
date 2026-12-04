"""Select ordinary tests that reference Rust routes without a passing witness."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import json
from pathlib import Path

from pack_application_routes import file_sha, read_json


def dotted_name(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ()
    return (node.id, *reversed(parts))


def referenced_paths(tree):
    bindings = defaultdict(set)
    references = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            for alias in node.names:
                target = f"{node.module}.{alias.name}"
                bindings[(alias.asname or alias.name,)].add(target)
                references.add(target)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                path = tuple(alias.name.split("."))
                bindings[(alias.asname,) if alias.asname else path].add(alias.name)
                references.add(alias.name)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        parts = dotted_name(node)
        for depth in range(1, len(parts)):
            for prefix in bindings.get(parts[:depth], ()):
                references.add(".".join((prefix, *parts[depth:])))
    return references


def target_index(selected, witnessed):
    targets = defaultdict(set)
    unseen = {name: weight for name, weight in selected.items() if name not in witnessed}
    for identity in unseen:
        source, owner = identity.split(":", 1)
        module = source.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        qualified = f"{module}.{owner}"
        targets[qualified].add(identity)
        if "." in owner:
            targets[qualified.rsplit(".", 1)[0]].add(identity)
    return targets, unseen


def scan_tests(reader, targets, exclude):
    tests = {}
    for path in sorted((reader / "tests").glob("test_*.py")):
        if path.stem in exclude:
            continue
        source = path.read_bytes()
        if b"quorune" not in source and b"server" not in source:
            continue
        tree = ast.parse(source, filename=str(path))
        matched = set().union(*(targets[name] for name in referenced_paths(tree) if name in targets))
        if matched:
            test_count = sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
                             for node in ast.walk(tree))
            tests[path.stem] = (matched, max(1, test_count))
    return tests


def choose(tests, unseen, limit):
    chosen = []
    remaining = set(unseen)
    for _ in range(limit):
        if not tests:
            break
        scores = {name: sum(unseen[key] for key in owners & remaining) for name, (owners, _) in tests.items()}
        name = min(tests, key=lambda name: (-scores[name] / tests[name][1] ** 0.25, -scores[name], name))
        if not scores[name]:
            break
        owners, count = tests.pop(name)
        newly_referenced = owners & remaining
        chosen.append({"test": name, "test_definitions": count, "referenced_baseline_lines": scores[name],
                       "referenced_owners": sorted(newly_referenced)})
        remaining -= newly_referenced
    return chosen


def plan(reader, manifest_path, coverage_path, limit, exclusions, target_report=None):
    manifest = read_json(manifest_path)
    package = read_json(manifest_path.with_name("package-receipt.json"))
    coverage = read_json(coverage_path)
    digest = file_sha(manifest_path)
    if manifest["source_commit"] != coverage["source_commit"] or digest != package["manifest_sha256"]:
        raise ValueError("The test plan requires coverage and a verified pack at the same baseline")
    selected = package["selected"]
    report_digest = None
    if target_report is not None:
        report = read_json(target_report)
        if report["source_commit"] != manifest["source_commit"]:
            raise ValueError("Focused generated routes use a different baseline")
        requested = {row["function"] for row in report["emitted"]}
        selected = {identity: lines for identity, lines in selected.items() if identity in requested}
        report_digest = file_sha(target_report)
    targets, unseen = target_index(selected, coverage["reached_weights"])
    candidates = scan_tests(reader, targets, set(exclusions))
    candidate_count = len(candidates)
    chosen = choose(candidates, unseen, limit)
    return {"source_commit": manifest["source_commit"], "manifest_sha256": digest,
            "coverage_sha256": file_sha(coverage_path), "target_report_sha256": report_digest, "missing_routes": len(unseen),
            "candidate_tests": candidate_count, "selected": chosen}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--coverage", required=True, type=Path)
    parser.add_argument("--target-report", type=Path, help="Focus the plan on routes from a supplemental generator report")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("use a positive test module limit")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = plan(args.reader.resolve(), args.manifest.resolve(), args.coverage.resolve(), args.limit,
                  args.exclude, args.target_report.resolve() if args.target_report else None)
    (output / "plan.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    tests = [row["test"] for row in report["selected"]]
    (output / "tests.json").write_text(json.dumps(tests, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tests": tests, "statically_referenced_lines": sum(row["referenced_baseline_lines"]
                                                                         for row in report["selected"])}, indent=2))
