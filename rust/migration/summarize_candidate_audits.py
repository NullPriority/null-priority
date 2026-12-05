"""Combine test-only native execution receipts without granting application credit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


def parsed(path):
    raw = path.read_bytes()
    return json.loads(raw), sha256(raw).hexdigest()


def summarize(reachability, audits, sweeps, earlier):
    trace, trace_hash = parsed(reachability)
    if not trace.get("tests_passed"):
        raise ValueError("The reachability control did not pass")
    revision = trace["source_commit"]
    weights = {row["function"]: row["baseline_lines"] for row in trace["witnesses"]}
    inputs = {path.resolve(): None for path in audits}
    for path in sweeps:
        sweep, _ = parsed(path)
        if sweep["source_commit"] != revision or not sweep.get("sweep_completed"):
            raise ValueError(f"The sweep is incomplete or uses a different source: {path}")
        for row in sweep["batches"]:
            if not row.get("receipt"):
                raise ValueError(f"A sweep batch produced no application test receipt: {path}")
            inputs.setdefault(Path(row["receipt"]).resolve(), None)
    for path in earlier:
        summary, _ = parsed(path)
        if summary["source_commit"] != revision:
            raise ValueError(f"The earlier summary uses a different source: {path}")
        for entry in summary["receipts"]:
            source = Path(entry["file"]).resolve()
            expected = inputs.get(source)
            if expected is not None and expected != entry["sha256"]:
                raise ValueError(f"Earlier summaries disagree on the receipt digest: {source}")
            inputs[source] = entry["sha256"]
    if not inputs:
        raise ValueError("At least one execution receipt is required")

    reached = set()
    requested = set()
    calls = 0
    receipts = []
    for path, expected in inputs.items():
        outcome, actual = parsed(path)
        if expected is not None and expected != actual:
            raise ValueError(f"Execution receipt changed after its earlier summary: {path}")
        if outcome["source_commit"] != revision or outcome.get("mode") != "execute" or not outcome["tests_passed"]:
            raise ValueError(f"Expected passing native execution on the observed source: {path}")
        for function, counts in outcome["readers"].items():
            if function not in weights:
                raise ValueError(f"Native execution referenced an unobserved source region: {function}")
            requested.add(function)
            count = counts["executed"]
            if type(count) is not int or count < 0:
                raise ValueError(f"Invalid native execution count: {function}")
            if count:
                reached.add(function)
                calls += count
        receipts.append({"file": str(path), "sha256": actual})
    return {
        "source_commit": revision,
        "test_only": True,
        "reachability_sha256": trace_hash,
        "functions": len(reached),
        "baseline_lines": sum(weights[function] for function in reached),
        "active_native_test_calls": calls,
        "unreached": sorted(requested - reached),
        "receipts": receipts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reachability", type=Path, required=True)
    parser.add_argument("--audit", type=Path, action="append", default=[])
    parser.add_argument("--sweep", type=Path, action="append", default=[])
    parser.add_argument("--earlier", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = summarize(args.reachability, args.audit, args.sweep, args.earlier)
    args.output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({key: summary[key] for key in (
        "functions", "baseline_lines", "active_native_test_calls", "unreached",
    )}))
