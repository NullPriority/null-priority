"""Verify a Rust pack through the application's ordinary Python test entry points."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from pack_application_routes import file_sha, read_json


def execution_summary(manifest_path, trace_path):
    manifest = read_json(manifest_path)
    package = read_json(manifest_path.with_name("package-receipt.json"))
    trace = read_json(trace_path)
    digest = file_sha(manifest_path)
    if trace["source_commit"] != manifest["source_commit"] or trace["source_commit"] != package["source_commit"]:
        raise ValueError("The execution receipts use different source revisions")
    if trace["manifest_sha256"] != digest or package["manifest_sha256"] != digest:
        raise ValueError("The execution receipts use different Rust packs")
    bound = trace["executed"]
    mode = trace.get("trace_mode", "counts")
    selected = package["selected"]
    if bound.keys() - selected.keys() or any(type(count) is not int or count < 0 for count in bound.values()):
        raise ValueError("The execution trace contains invalid route counts")
    if mode not in {"hits", "counts"} or mode == "hits" and any(count > 1 for count in bound.values()):
        raise ValueError("The execution trace does not match its declared mode")
    reached = {identity: selected[identity] for identity, count in bound.items() if count > 0}
    return {"source_commit": manifest["source_commit"], "manifest_sha256": digest,
            "selected": len(selected), "bound": len(bound), "reached": len(reached),
            "trace_mode": mode, "native_calls": sum(bound.values()) if mode == "counts" else None,
            "selected_baseline_lines": sum(selected.values()), "executed_baseline_lines": sum(reached.values()),
            "reached_weights": reached}


def run(reader, manifest, output, tests, trace_mode="hits"):
    output.mkdir(parents=True, exist_ok=True)
    trace = output / "rust-execution.json"
    log = output / "tests.log"
    trace.unlink(missing_ok=True)
    environment = {**os.environ, "QUORUNE_RUST_MIGRATION_PACK": str(manifest),
                   "QUORUNE_RUST_MIGRATION_TRACE": str(trace), "QUORUNE_RUST_MIGRATION_TRACE_MODE": trace_mode}
    test_path = str(reader / "tests")
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (test_path, environment.get("PYTHONPATH"))))
    command = [sys.executable, "-B", "-m", "unittest", *tests]
    start = perf_counter()
    with log.open("wb") as stream:
        result = subprocess.run(command, cwd=reader, env=environment, stdout=stream, stderr=subprocess.STDOUT)
    report = {"reader": str(reader), "manifest": str(manifest), "command": command,
              "elapsed_seconds": round(perf_counter() - start, 3), "test_exit_code": result.returncode,
              "tests_passed": result.returncode == 0, "log_sha256": file_sha(log)}
    if trace.is_file():
        report.update(execution_summary(manifest, trace))
        report["trace_sha256"] = file_sha(trace)
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run_batches(reader, manifest, output, tests, batch_size, trace_mode="hits", jobs=1):
    output.mkdir(parents=True, exist_ok=True)
    index_path = output / "batch-index.json"
    pending_path = index_path.with_suffix(".tmp")
    index = {"manifest": str(manifest), "manifest_sha256": file_sha(manifest), "batches": [],
             "complete": False, "jobs": jobs}

    def write_index():
        pending_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
        pending_path.replace(index_path)

    def run_group(ordinal, selected):
        directory = output / f"batch-{ordinal:03d}"
        report = run(reader, manifest, directory, selected, trace_mode)
        receipt = directory / "receipt.json"
        passed = bool(report["tests_passed"] and report.get("reached"))
        return ordinal, {"tests": selected, "passed": passed, "receipt": str(receipt), "sha256": file_sha(receipt)}

    write_index()
    start = perf_counter()
    groups = [tests[offset:offset + batch_size] for offset in range(0, len(tests), batch_size)]
    completed = {}
    with ThreadPoolExecutor(max_workers=jobs) as workers:
        futures = [workers.submit(run_group, ordinal, group) for ordinal, group in enumerate(groups, 1)]
        for future in as_completed(futures):
            ordinal, row = future.result()
            completed[ordinal] = row
            index["batches"] = [completed[key] for key in sorted(completed)]
            write_index()
            print(f"Batch {ordinal}: {'passed' if row['passed'] else 'failed'} ({row['receipt']})", flush=True)
    index["complete"] = True
    index["elapsed_seconds"] = round(perf_counter() - start, 3)
    write_index()
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--test", action="append", default=[])
    parser.add_argument("--test-file", type=Path, help="A JSON array of ordinary unittest names")
    parser.add_argument("--batch-size", type=int, help="Run at most this many test names per independent receipt")
    parser.add_argument("--jobs", type=int, default=1, help="Run independent batches in parallel")
    parser.add_argument("--trace-mode", choices=("hits", "counts"), default="hits")
    args = parser.parse_args()
    if args.test_file:
        names = read_json(args.test_file)
        if not isinstance(names, list) or any(type(name) is not str or not name for name in names):
            parser.error("--test-file must give a list of unittest names")
        args.test.extend(names)
    if not args.test:
        parser.error("provide the tests to run with --test or --test-file")
    if args.jobs < 1 or (args.jobs > 1 and args.batch_size is None):
        parser.error("--jobs must be positive and parallel verification requires --batch-size")
    paths = args.reader.resolve(), args.manifest.resolve(), args.output.resolve()
    if args.batch_size is not None:
        if args.batch_size < 1:
            parser.error("--batch-size must be positive")
        result = run_batches(*paths, args.test, args.batch_size, args.trace_mode, args.jobs)
        if not all(group["passed"] for group in result["batches"]):
            raise SystemExit("At least one independent verification batch failed")
    else:
        result = run(*paths, args.test, args.trace_mode)
        print(json.dumps({key: value for key, value in result.items() if key != "reached_weights"}, indent=2))
        if not result["tests_passed"] or not result.get("reached"):
            raise SystemExit("Normal application verification did not pass with native execution")
