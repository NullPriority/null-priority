"""Repeat a prefix of a completed benchmark schedule with background recording.

Outputs only timing, identity and verification summaries. Private JSONL is
held in a temporary directory, then discarded. Run after building the same
simulator version that produced the matching bench input.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

import pairs
from review.trial import read_trial


def timings(values):
    ordered = sorted(values)
    return dict(median=statistics.median(ordered), p95=ordered[math.ceil(.95 * len(ordered)) - 1],
                maximum=max(ordered))


def checked_schedule(stream):
    header = pairs.header(stream)
    counts = Counter()
    games = [pairs.read_game(stream, header, i, counts)[0] for i in range(header["games"])]
    pairs.check_summary(stream, header, counts)
    if counts["terminal"] != len(games):
        raise ValueError("incomplete reference schedule")
    return header, games


def verify_record(reference, header, trial, markers):
    start, end = markers
    if (start["type"] != "play_finished" or end["type"] != "verification_finished"
            or not start["terminal"] or not 0 < start["game_ms"] <= end["total_ms"]
            or not math.isfinite(end["total_ms"])):
        raise ValueError("inconsistent timer data")
    for key in ("policies", "seed", "first", "decks", "budget"):
        if trial.header[key] != reference[key]:
            raise ValueError(f"schedule drift: {key}")
    if (trial.header["catalog"] != header["catalog"]
            or trial.result["stop"] != "terminal"
            or trial.result["outcome"] != reference["outcome"]
            or not trial.result["replay_verified"]
            or any(n != reference["decisions"] for n in
                   (start["decisions"], end["decisions"], len(trial.rows)))):
        raise ValueError("recorded game disagrees with the benchmark")
    return dict(index=reference["index"], seed=reference["seed"], trace_sha256=trial.digest,
                decisions=reference["decisions"], reference_ms=reference["game_ms"],
                play_ms=start["game_ms"], verified_ms=end["total_ms"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("pack", type=Path)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("--limit", type=int, help="first N games, default all")
    args = parser.parse_args()
    with args.benchmark.open(encoding="utf-8-sig") as stream:
        h, schedule = checked_schedule(stream)
    if args.limit is not None and not 1 <= args.limit <= len(schedule):
        parser.error("--limit must be a positive prefix of the supplied schedule")
    samples = []
    with tempfile.TemporaryDirectory(dir=args.benchmark.resolve().parent) as folder:
        path = Path(folder) / "actor.jsonl"
        for row in schedule[:args.limit]:
            command = [str(args.binary.resolve()), str(args.pack), str(row["seed"]),
                       str(row["first"]), str(row["budget"]), ",".join(row["policies"]),
                       *row["decks"]]
            start = time.perf_counter()
            with path.open("wb") as f:
                result = subprocess.run(command, env={**os.environ, "NP_SIM_TIMING": "1"},
                                        stdout=f, stderr=subprocess.PIPE, check=True)
            wall_ms = 1000 * (time.perf_counter() - start)
            trial = read_trial(path, lambda _header, _row: None)
            samples.append(dict(verify_record(row, h, trial, list(map(json.loads, result.stderr.splitlines()))),
                                process_ms=wall_ms))
    print(json.dumps(dict(
        binary_sha256=hashlib.sha256(args.binary.read_bytes()).hexdigest(),
        pack=h["catalog"], terminal_verified=len(samples), games_in_schedule=len(schedule),
        timing={key: timings(s[key] for s in samples)
                for key in ("reference_ms", "play_ms", "verified_ms", "process_ms")},
        samples=samples,
    ), indent=2))


if __name__ == "__main__":
    main()
