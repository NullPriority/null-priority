"""Add passing application verification to the pinned Rust execution inventory."""
import argparse
import json
from pathlib import Path

from pack_application_routes import file_sha, read_json
from verify_application_routes import execution_summary


def merge(previous, reports):
    coverage = read_json(previous)
    weights = coverage["reached_weights"]
    if sum(weights.values()) != coverage["normal_application_exercised_baseline_lines"]:
        raise ValueError("The previous coverage total does not match its named routes")
    accepted = coverage.setdefault("normal_route_test_receipts", {})
    before = sum(weights.values())
    for path in reports:
        receipt = read_json(path)
        if not receipt["tests_passed"] or receipt["test_exit_code"] != 0:
            raise ValueError(f"The test group did not pass: {path}")
        log = path.with_name("tests.log")
        trace = path.with_name("rust-execution.json")
        if file_sha(log) != receipt["log_sha256"] or file_sha(trace) != receipt["trace_sha256"]:
            raise ValueError(f"The verification files changed: {path}")
        observed = execution_summary(Path(receipt["manifest"]), trace)
        if observed["source_commit"] != coverage["source_commit"] or any(
            observed[key] != receipt[key] for key in ("source_commit", "manifest_sha256", "reached_weights")
        ):
            raise ValueError(f"The verification does not match its baseline and trace: {path}")
        for identity, weight in observed["reached_weights"].items():
            if identity in weights and weights[identity] != weight:
                raise ValueError(f"Conflicting baseline weights for {identity}")
            weights[identity] = weight
        accepted[str(path)] = {"sha256": file_sha(path), "manifest_sha256": observed["manifest_sha256"],
                               "executed_baseline_lines": observed["executed_baseline_lines"]}
    total = sum(weights.values())
    baseline = coverage["baseline_weight"]
    if not 0 <= total <= baseline:
        raise ValueError("The verified weight exceeds the pinned baseline")
    coverage["normal_application_functions_exercised"] = len(weights)
    coverage["normal_application_exercised_baseline_lines"] = total
    coverage["normal_application_exercised_percent"] = 100 * total / baseline
    coverage["remaining_normal_application_lines_to_halfway"] = max(0, coverage["halfway_minimum_weight"] - total)
    coverage["previous_coverage"] = {"path": str(previous), "sha256": file_sha(previous), "added_lines": total - before}
    return coverage


def completed_batches(index_paths):
    receipts = []
    for index_path in index_paths:
        index = read_json(index_path)
        for group in index["batches"]:
            path = Path(group["receipt"])
            if file_sha(path) != group["sha256"]:
                raise ValueError(f"An indexed verification receipt changed: {path}")
            if group["passed"]:
                report = read_json(path)
                if index["manifest_sha256"] != report["manifest_sha256"]:
                    raise ValueError(f"An indexed verification receipt used a different pack: {path}")
                receipts.append(path)
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--receipt", action="append", default=[], type=Path)
    parser.add_argument("--batch-index", action="append", default=[], type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    previous, output = args.previous.resolve(), args.output.resolve()
    if previous == output:
        parser.error("write each coverage update to a new receipt")
    reports = [path.resolve() for path in args.receipt] + completed_batches(args.batch_index)
    if not reports:
        parser.error("provide at least one passing test receipt")
    receipt = merge(previous, reports)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {receipt['normal_application_exercised_baseline_lines']} baseline lines "
          f"({receipt['normal_application_exercised_percent']:.2f}%). Receipt: {output}")
