"""Repeatable local four-seat crossover or single-pilot challenge.

Use already qualified rosters only. Keep outputs private. The objective
is strength and completion at a fixed latency, never wins alone.
"""
import argparse
import hashlib
import json
import math
import statistics
import subprocess
from pathlib import Path

import pairs
from review.aliases import deck_aliases


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def schedule(*, baseline, candidate, focus):
    if candidate == baseline:
        raise ValueError("expected distinct pilots")
    if focus is None:
        return [candidate, baseline] * 2, [baseline, candidate] * 2
    return [baseline] * 4, [candidate if i == focus else baseline for i in range(4)]


def timing(records, limit):
    rows = [r for r in records if r["stop"] == "terminal"]
    times = sorted(r["game_ms"] for r in rows)
    if any(not math.isfinite(ms) or ms <= 0 for ms in times):
        raise ValueError("invalid duration")
    return dict(
        attempts=len(records), terminal=len(rows), above_or_at_limit=sum(t >= limit for t in times),
        median_ms=statistics.median(times) if times else None,
        p95_ms=times[math.ceil(.95 * len(times))-1] if times else None,
        max_ms=max(times, default=None),
        decisions_per_second=(1000 * sum(r["decisions"] for r in rows)
                              / sum(r["execution_ms"] for r in rows)) if times else None,
    )


def trial(args, pilots, leg, stamp):
    dest = args.out / f"{leg}.jsonl"
    command = [str(args.sim.resolve()), "bench", str(args.pack.resolve()),
               str(args.first_seed), str(args.seed_count), str(args.budget),
               ",".join(pilots), *args.decks]
    meta = dest.with_suffix(".receipt.json")
    if digest(args.sim) != stamp["binary"] or digest(args.pack) != stamp["pack"]:
        raise ValueError("simulator or pack changed")
    if not meta.exists():
        part = dest.with_suffix(".part")
        if dest.exists():
            raise ValueError("no run receipt, inspect interrupted results before resuming")
        with part.open("wb") as f:
            process = subprocess.run(command, stdout=f, stderr=subprocess.PIPE)
        if process.returncode not in (0, 1, 2):
            raise ValueError(f"trial failed: {process.stderr.decode(errors='replace')[:240]}")
        lines = part.read_text(encoding="utf8").splitlines()
        if not lines or json.loads(lines[-1]).get("type") != "benchmark_summary":
            raise ValueError(f"incomplete output in {part}")
        if digest(args.sim) != stamp["binary"] or digest(args.pack) != stamp["pack"]:
            raise ValueError("inputs changed while trial ran")
        part.rename(dest)
        meta.write_text(json.dumps(dict(command=command, binary=stamp["binary"],
                                        output=digest(dest), exit=process.returncode), indent=2))
    receipt = json.loads(meta.read_text())
    if (receipt["output"] != digest(dest) or receipt["command"] != command
            or receipt["binary"] != stamp["binary"]):
        raise ValueError("cached run changed")
    lines = dest.read_text(encoding="utf8").splitlines()
    header = json.loads(lines[0])
    if (header["debug_assertions"] or header["policies"] != pilots or header["decks"] != args.decks
            or header["start_seed"] != args.first_seed or header["seed_count"] != args.seed_count
            or header["budget"] != args.budget):
        raise ValueError("release or schedule identity mismatch")
    return dest, list(map(json.loads, lines[1:-1]))


def run(args):
    a, b = schedule(baseline=args.baseline, candidate=args.candidate, focus=args.focus)
    settings = dict(binary=digest(args.sim), pack=digest(args.pack), pilots=[a, b],
                    deck_order=args.decks, first_seed=args.first_seed, seed_count=args.seed_count,
                    decision_budget=args.budget, limit_ms=args.limit_ms)
    args.out.mkdir(parents=True, exist_ok=True)
    identity = args.out / "run.json"
    if identity.exists():
        if json.loads(identity.read_text()) != settings:
            raise ValueError("use a fresh directory for a new challenge")
    elif any(args.out.iterdir()):
        raise ValueError("unbound output directory")
    else:
        identity.write_text(json.dumps(settings, indent=2))
    left, x = trial(args, a, "left", settings)
    right, y = trial(args, b, "right", settings)
    with left.open(encoding="utf8") as l, right.open(encoding="utf8") as r:
        paired = pairs.compare(l, r, args.candidate)
    names = deck_aliases(args.decks)
    for row in paired["by_input_slot"]:
        row["deck"] = names[row["deck"]]
    paired["time"] = timing(x + y, args.limit_ms)
    paired["limit_ms"] = args.limit_ms
    paired["all_within_limit"] = (not paired["incomplete_pairs"]
                                  and not paired["time"]["above_or_at_limit"])
    (args.out / "report.json").write_text(json.dumps(paired, indent=2))
    print(json.dumps(dict(pairs=paired["terminal_pairs"], policy=args.candidate,
                          wins=[(r["deck"], r.get("candidate_wins"), r.get("baseline_wins"))
                                for r in paired["by_input_slot"] if r["slot"] in paired["changed_slots"]],
                          timing=paired["time"], all_within_limit=paired["all_within_limit"])))
    return 2 if paired["incomplete_pairs"] else (0 if paired["all_within_limit"] else 3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("sim", "pack", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--decks", nargs=4, required=True)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seed-count", type=int, required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--focus", type=int, choices=range(4))
    parser.add_argument("--budget", type=int, default=4000)
    parser.add_argument("--limit-ms", type=int, default=1000)
    args = parser.parse_args()
    if args.limit_ms < 1 or not 1 <= args.seed_count <= 10_000:
        parser.error("expected a positive time limit and 1 to 10000 seeds")
    try:
        raise SystemExit(run(args))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
