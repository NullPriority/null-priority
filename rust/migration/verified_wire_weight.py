"""Measure baseline source covered by verified generated serializer entry points."""
import argparse
import ast
import json
from pathlib import Path
import subprocess


def measure(repo, revision, entry_points):
    weights = []
    samples = json.loads(entry_points.read_bytes())["public_calls_verified"]
    commit = subprocess.check_output(("git", "-C", str(repo), "rev-parse", revision + "^{commit}")).decode().strip()
    for identity, count in sorted(samples.items()):
        if type(count) is not int or count < 1:
            continue
        path, name = identity.rsplit(":", 1)
        raw = subprocess.check_output(("git", "-C", str(repo), "show", commit + ":" + path)).decode("utf-8")
        owner, = (node for node in ast.parse(raw).body if isinstance(node, ast.ClassDef) and node.name == name)
        method, = (node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict")
        lines = raw.splitlines()[method.lineno - 1:method.end_lineno]
        weights.append({"path": path, "type": name, "entry_point": method.name, "begin": method.lineno,
                        "end": method.end_lineno, "verified_calls": count,
                        "covered_baseline_lines": sum(bool(line.strip()) for line in lines)})
    return {"source_commit": commit, "regions": weights,
            "serializer_baseline_lines": sum(row["covered_baseline_lines"] for row in weights)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--entry-points", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = measure(args.repo, args.revision, args.entry_points)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f'{len(result["regions"])} serializers cover {result["serializer_baseline_lines"]} baseline lines')
