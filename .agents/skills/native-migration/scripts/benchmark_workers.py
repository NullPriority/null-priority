"""Measure scheduling on the frozen V2 and V4 pod cohorts, separate from latency."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from time import perf_counter

JOBS = (1, 2, 4, 8, 12)
GAMES, LIFE, FIRST = 24, 40, 0
MAX_DECISIONS, MAX_MS = 12_000, 30_000
MIN_GAIN = 0.05
TERMINAL = {"win", "draw"}
KEYS = ("policy_seed", "outcome", "turn", "events", "accepted", "submitted", "revision")
CASES = {
    "development_v2": {
        "policy": "bounded-tactics-v2",
        "seed": 6_241_002,
        "decks": ["Cinder line", "Spring tide", "Wing guard", "Armory"],
    },
    "interaction_v4": {
        "policy": "bounded-context-v4",
        "seed": 6_623_001,
        "decks": ["Jedit Board Control", "Tatyova Protection and Search",
                  "Torbran Damage and X Costs", "Yargle Sacrifice and Recovery"],
    },
}


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def available_physical_memory():
    """Query free physical memory without sampling any other process."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (field, ctypes.c_ulonglong)
            for field in ("total", "available", "page_total", "page_available",
                          "virtual_total", "virtual_available", "extended_virtual")
        ]

    query = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(MemoryStatus)]
    query.restype = wintypes.BOOL
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    return status.available if query(ctypes.byref(status)) else None


def child_sampler(process, done, samples):
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("page_faults", wintypes.DWORD)] + [
            (field, ctypes.c_size_t)
            for field in ("peak_working_set", "working_set", "peak_paged_pool", "paged_pool",
                          "peak_nonpaged_pool", "nonpaged_pool", "pagefile", "peak_pagefile")
        ]

    handle = getattr(process, "_handle", None)
    if handle is None:
        return
    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    sample = Counters()
    sample.cb = ctypes.sizeof(sample)
    while True:
        if query(int(handle), ctypes.byref(sample), sample.cb) and sample.peak_working_set:
            samples.append(sample.peak_working_set)
        if done.wait(0.05):
            if query(int(handle), ctypes.byref(sample), sample.cb) and sample.peak_working_set:
                samples.append(sample.peak_working_set)
            return


def run(command, timeout):
    """Use only the child handle for separate diagnostic peak-working-set samples."""
    if os.name != "nt":
        from measure_native import invoke

        return invoke(command, timeout)
    start = perf_counter()
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        done = threading.Event()
        memory = []
        sampler = threading.Thread(target=child_sampler, args=(child, done, memory))
        sampler.start()
        timed_out = False
        try:
            stdout, stderr = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            child.kill()
            stdout, stderr = child.communicate()
        finally:
            wall = perf_counter() - start
            done.set()
            sampler.join()
        code = child.returncode
    receipt = {
        "status": "outer_timeout" if timed_out else "runner_receipt",
        "wall_s": wall,
        "exit_code": code,
        "observed_child_peak_working_set_bytes": max(memory, default=None),
        "working_set_samples": len(memory),
    }
    try:
        receipt["report"] = json.loads(stdout)
    except (UnicodeError, json.JSONDecodeError):
        if not timed_out:
            receipt["status"] = "invalid_receipt"
        receipt["stdout_bytes"] = len(stdout)
        receipt["stderr"] = stderr.decode("utf-8", errors="replace")[:4096]
    return receipt, code


def attempt_matrix(receipt, case, fingerprint, workers):
    report = receipt["report"]
    setup = report["setup"]
    expected = {
        "format": "pod", "decks": case["decks"], "seed": case["seed"],
        "first": FIRST, "starting_life": LIFE,
    }
    if (receipt["status"] != "runner_receipt" or receipt["exit_code"] != 0
            or report["catalog_fingerprint"] != fingerprint
            or report["profile"] != "optimized" or report["instrumented"]
            or report["timing_feature_compiled"] or report["workers"] != workers
            or report["policy"] != case["policy"] or report["max_decisions"] != MAX_DECISIONS
            or report["max_ms"] != MAX_MS
            or report["completed"] != GAMES or len(report["attempts"]) != GAMES
            or any(setup.get(key) != value for key, value in expected.items())):
        raise ValueError("runner metadata or terminal completion differs from the frozen workload")
    rows = {}
    for row in report["attempts"]:
        index = row["index"]
        if (type(index) is not int or not 0 <= index < GAMES or index in rows
                or row["seed"] != case["seed"] + index or row["outcome"]["status"] not in TERMINAL):
            raise ValueError("an attempt is missing, nonterminal, duplicated, or outside the seed schedule")
        rows[index] = {key: row[key] for key in KEYS}
        if "policy_choices" in row:
            rows[index]["policy_choices"] = row["policy_choices"]
    return rows


def run_ladder(args, prepared, output, label):
    case, artifact, fingerprint = prepared
    baseline = None
    previous = None
    results = []
    for workers in JOBS:
        command = [
            str(args.binary), "play", "--artifact", str(artifact), "--format", "pod",
            "--life", str(LIFE), "--first", str(FIRST), "--games", str(GAMES),
            "--jobs", str(workers), "--seed", str(case["seed"]), "--policy", case["policy"],
            "--max-decisions", str(MAX_DECISIONS), "--max-ms", str(MAX_MS),
        ]
        for deck in case["decks"]:
            command.extend(("--deck", deck))
        started = datetime.now(timezone.utc).isoformat()
        reserve = args.min_available_gib
        available_before = available_physical_memory() if reserve is not None else None
        if reserve is not None and (available_before is None or available_before <= reserve * 1024**3):
            results.append({
                "workers": workers,
                "status": "stopped_memory_reserve",
                "available_bytes_before": available_before,
            })
            return results
        receipt, _ = run(command, args.timeout)
        receipt["started_at_utc"] = started
        receipt["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
        if reserve is not None:
            receipt["available_bytes_before"] = available_before
            receipt["available_bytes_after"] = available_physical_memory()
        raw = f"{label}-jobs-{workers}.json"
        save(output / raw, receipt)
        check = {"workers": workers, "raw": raw, "outer_wall_s": receipt["wall_s"]}
        results.append(check)
        try:
            matrix = attempt_matrix(receipt, case, fingerprint, workers)
        except (KeyError, TypeError, ValueError) as error:
            check.update(status="stopped_invalid_or_nonterminal", detail=str(error))
            return results
        if baseline is None:
            baseline = matrix
        mismatches = [index for index, row in matrix.items() if baseline[index] != row]
        if mismatches:
            check.update(status="stopped_attempt_drift", indexes=mismatches)
            return results
        current = GAMES / receipt["wall_s"]
        gain = current / previous - 1 if previous is not None else None
        check.update(
            status="matched", relative_gain=gain,
            completed_per_outer_wall_second=current,
            process_cpu_ms=receipt["report"]["process_cpu_ms"],
            observed_child_peak_working_set_bytes=receipt.get("observed_child_peak_working_set_bytes"),
        )
        if reserve is not None:
            after = receipt["available_bytes_after"]
            sampled_peak = receipt.get("observed_child_peak_working_set_bytes") or 0
            if after is None or min(after, available_before - 2 * sampled_peak) < reserve * 1024**3:
                check["status"] = "stopped_memory_reserve"
                return results
        if gain is not None and gain < MIN_GAIN:
            check["status"] = "stopped_diminished_gain"
            return results
        previous = current
    return results


def preflight_v4(args, binary, v4, fingerprint):
    if not args.v4_terminal_receipt or not v4 or not fingerprint or not args.v4_sha256:
        return "missing fully terminal original V4 execution gate"
    summary = load(args.v4_terminal_receipt)
    if (summary.get("policy") != CASES["interaction_v4"]["policy"]
            or (summary.get("binary") or {}).get("sha256") != binary["sha256"]
            or (summary.get("artifact") or {}).get("sha256") != v4["sha256"]
            or summary.get("artifact_fingerprint") != fingerprint):
        return "V4 gate uses another binary, artifact, fingerprint or policy"
    outcomes = summary.get("direct_game_outcomes") or {}
    if Counter(outcomes).total() != 24 or set(outcomes) - TERMINAL:
        return "the original V4 deck suite did not complete all planned starts"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--v2", type=Path, required=True)
    parser.add_argument("--v2-sha256", required=True)
    parser.add_argument("--v2-fingerprint", required=True)
    parser.add_argument("--v4", type=Path)
    parser.add_argument("--v4-sha256")
    parser.add_argument("--v4-fingerprint")
    parser.add_argument("--v4-terminal-receipt", type=Path)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--min-available-gib", type=float,
                        help="Optional measured Windows free physical-memory reserve")
    args = parser.parse_args()
    if args.min_available_gib is not None and args.min_available_gib <= 0:
        parser.error("--min-available-gib must be positive")
    sys.path.insert(0, str(args.repo.resolve() / ".agents/skills/native-migration/scripts"))
    from measure_native import inputs

    args.binary = args.binary.resolve(strict=True)
    binary, v2, v4 = inputs(args.binary), inputs(args.v2), inputs(args.v4) if args.v4 else None
    if (args.timeout <= 0 or binary["sha256"] != args.binary_sha256.lower()
            or v2["sha256"] != args.v2_sha256.lower()
            or (args.v4 and (not args.v4_sha256 or v4["sha256"] != args.v4_sha256.lower()))):
        parser.error("exact binary/pack digests and a positive timeout are required")
    if load(args.v2)["fingerprint"] != args.v2_fingerprint:
        parser.error("V2 catalog fingerprint does not match")
    if args.v4 and load(args.v4)["fingerprint"] != args.v4_fingerprint:
        parser.error("V4 catalog fingerprint does not match")
    output = args.output.resolve()
    output.mkdir(parents=True)
    profile = {
        "version": 1, "started_at_utc": datetime.now(timezone.utc).isoformat(), "scopes": "worker scaling separate from single-worker latency",
        "binary": binary, "v2": v2, "v4": v4, "worker_plan": JOBS,
        "conditions": {"min_gain": MIN_GAIN, "games": GAMES, "life": LIFE, "first": FIRST,
                       "max_decisions": MAX_DECISIONS, "max_ms": MAX_MS, "timeout_s": args.timeout,
                       "min_available_gib": args.min_available_gib},
        "case_plan": CASES,
    }
    profile["development_v2"] = run_ladder(
        args, (CASES["development_v2"], args.v2.resolve(), args.v2_fingerprint),
        output, "development-v2",
    )
    v4_obstacle = preflight_v4(args, binary, v4, args.v4_fingerprint)
    profile["interaction_v4"] = (
        {"status": "not_attempted", "detail": v4_obstacle} if v4_obstacle else run_ladder(
            args, (CASES["interaction_v4"], args.v4.resolve(), args.v4_fingerprint),
            output, "interaction-v4",
        )
    )
    profile["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
    save(output / "summary.json", profile)
    ladders = (profile["development_v2"], profile["interaction_v4"])
    return 3 if any(isinstance(chain, list) and chain[-1]["status"] in {
        "stopped_invalid_or_nonterminal", "stopped_attempt_drift", "stopped_memory_reserve",
    } for chain in ladders) else 0


if __name__ == "__main__":
    raise SystemExit(main())
