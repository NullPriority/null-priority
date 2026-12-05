"""Run paired, synchronized priority handoff benchmarks on retained state."""

import argparse
from contextlib import ExitStack
from hashlib import file_digest
import json
from math import ceil
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import monotonic, sleep


def checksum(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def launch_arm(args, root, arm, workers, repeats, revision):
    root.mkdir(parents=True, exist_ok=True)
    common = [args.submissions, args.windows]
    start = root / "start"
    processes = []
    with ExitStack() as cleanup:
        try:
            for worker in range(workers):
                ready = root / f"ready-{worker}"
                result = root / f"worker-{worker}.json"
                log = cleanup.enter_context((root / f"worker-{worker}.log").open("wb"))
                if arm == "batched_pyo3":
                    command = [sys.executable, "-B", Path(__file__).with_name("benchmark_priority_handoff_bridge.py"),
                               "--extension", args.pyo3, "--submissions", common[0], "--windows", common[1],
                               "--output", result, "--repeats", str(repeats)]
                    if revision is not None:
                        command.extend(("--sample-revision", str(revision), "--ready", ready, "--start", start))
                    stdout = log
                elif arm != "rust":
                    command = [sys.executable, "-B", Path(__file__).with_name("benchmark_priority_handoff.py"),
                               "--repo", args.repo, "--revision", args.baseline, "--harness", args.harness,
                               "--archive", args.archive, "--provider", args.provider, "--entropy", args.entropy,
                               "--submissions", common[0], "--windows", common[1], "--output", result,
                               "--repeats", str(repeats)]
                    if arm == "python":
                        command.append("--pure-python")
                    if revision is not None:
                        command.extend(("--sample-revision", str(revision), "--ready", ready, "--start", start))
                    stdout = log
                else:
                    command = [args.rust, *common, str(repeats)]
                    if revision is not None:
                        command.extend((str(revision), ready, start))
                    stdout = cleanup.enter_context(result.open("wb"))
                process = subprocess.Popen(command, stdout=stdout, stderr=log, cwd=args.repo)
                processes.append((process, ready, result))
            if revision is not None:
                deadline = monotonic() + 150
                while not all(ready.exists() for _, ready, _ in processes):
                    if any(process.poll() is not None for process, _, _ in processes):
                        raise ValueError(f"A worker ended before synchronization in {root}")
                    if monotonic() >= deadline:
                        raise TimeoutError(f"Workers did not finish preparing their snapshots in {root}")
                    sleep(0.01)
                start.touch()
            receipts = []
            for process, _, path in processes:
                if process.wait(timeout=210) != 0:
                    raise ValueError(f"{arm} failed. See {root}")
                receipts.append(json.loads(path.read_bytes()))
            return receipts
        finally:
            for process, _, _ in processes:
                if process.poll() is None:
                    process.kill()
                    process.wait()


def stats(nanoseconds):
    data = sorted(nanoseconds)
    return {"samples": len(data), "median_ms": median(data) / 1e6, "p95_ms": data[ceil(.95 * len(data)) - 1] / 1e6}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "rust", "harness", "archive", "provider", "entropy", "windows", "submissions", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pairs", type=int, default=2)
    parser.add_argument("--load-revision", type=int, default=1633)
    parser.add_argument("--python-control", choices=("python", "python_with_kernels"), default="python")
    parser.add_argument("--pyo3", type=Path, help="Include the one-call resident Rust extension")
    args = parser.parse_args()
    if min(args.repeats, args.workers, args.pairs) < 1:
        parser.error("Repeat, worker and pair counts must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    results = []
    for workers, revision in ((1, None), (args.workers, args.load_revision)):
        workload = "serial" if revision is None else "concurrent"
        arms = [args.python_control, "rust"]
        if args.pyo3:
            arms.append("batched_pyo3")
        numbers = {arm: [] for arm in arms}
        pair_statistics = []
        for pair in range(args.pairs):
            order = arms if pair % 2 == 0 else list(reversed(arms))
            outcome = {}
            for arm in order:
                print(f"{workload} pair {pair + 1} {arm}, {workers} workers", flush=True)
                directory = args.output / workload / f"pair-{pair + 1}" / arm
                receipts = launch_arm(args, directory, arm, workers, args.repeats, revision)
                values = [time for receipt in receipts for case in receipt["samples"] for time in case["samples_ns"]]
                numbers[arm].extend(values)
                outcome[arm] = stats(values)
            pair_statistics.append(outcome)
        results.append({"workload": workload, "workers": workers, "sample_revision": revision,
                        "results": {arm: stats(values) for arm, values in numbers.items()},
                        "paired_batches": pair_statistics})
    receipt = {
        "source_commit": args.baseline, "python_version": sys.version, "rust_executable_sha256": checksum(args.rust),
        "submissions_sha256": checksum(args.submissions), "windows_sha256": checksum(args.windows),
        "scope": "Request decode through command validation, rule transition, Game Record staging and journal serialization",
        "excluded": ["HTTP", "database authentication", "legal-offer computation",
                     "disk commit and fsync", "restore between repetitions"],
        "workloads": results,
    }
    if args.pyo3:
        receipt["pyo3_extension_sha256"] = checksum(args.pyo3)
        receipt["pyo3_boundary"] = "One detached call per command, with resident input state and a Python bytes receipt"
    path = args.output / "benchmark-receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
