"""Time one Python call into the resident Rust priority-handoff command."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from statistics import median
from time import monotonic, perf_counter_ns, sleep


def load_extension(path):
    spec = spec_from_file_location("_priority_handoff_poc", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load the benchmark extension at {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args):
    module = load_extension(args.extension)
    if args.probe:
        rounds = 100_000
        call = module.probe
        assert call() == bytes([42]) * 250
        batches = []
        for _ in range(5):
            start = perf_counter_ns()
            for _ in range(rounds):
                call()
            batches.append((perf_counter_ns() - start) / rounds)
        return {"runtime": "batched_pyo3", "scope": "One detached call returning 250 fixed bytes",
                "samples_per_batch": rounds, "batch_mean_ns": batches, "median_ns": median(batches)}

    workload = module.ResidentHandoffs(args.submissions, args.windows, args.sample_revision)
    execute = workload.execute
    samples = []
    for revision in workload.revisions():
        warm = execute(revision)
        expected = json.loads(warm)
        if expected["state_revision"] != revision or not expected["ok"]:
            raise ValueError("The resident command did not reach its expected state")
        if args.ready:
            args.ready.touch()
            deadline = monotonic() + 120
            while not args.start.exists():
                if monotonic() >= deadline:
                    raise TimeoutError("The synchronized workload did not start")
                sleep(.002)
        durations = []
        for _ in range(args.repeats):
            start = perf_counter_ns()
            actual = execute(revision)
            durations.append(perf_counter_ns() - start)
            if actual != warm:
                raise ValueError("The resident command receipt changed under repetition")
        samples.append({"revision": revision, "samples_ns": durations})
    return {"runtime": "batched_pyo3", "samples": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("extension", "submissions", "windows", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--sample-revision", type=int)
    parser.add_argument("--ready", type=Path)
    parser.add_argument("--start", type=Path)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1 or bool(args.ready) != bool(args.start) or (args.ready and args.sample_revision is None):
        parser.error("Invalid repeat count or synchronization paths")
    result = run(args)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
