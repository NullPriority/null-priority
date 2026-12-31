"""Keep the same deals while rotating local pilot difficulties through each seat."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import time

from scripts.local_ai_eval import DECKS, ROOT, LEVELS, SELECTABLE, Trial, distribution, run, source_fingerprints, table
from scripts.tooling_io import read_json, sha256_file, write_json


def rotation(pool, levels, index, seed, db, limit):
    """A block keeps deck-to-seat assignment, starting player and seed constant."""
    lineup = table(pool, len(levels), 2 * index)
    for offset in range(len(levels)):
        policies = levels[offset:] + levels[:offset]
        yield Trial(seed + index, "-vs-".join(policies), lineup, db, limit)


def summarize(blocks, levels):
    rows = [row for block in blocks for row in block]
    scores = {level: Counter() for level in levels}
    durations = {level: [] for level in levels}
    outcomes = []
    invalid = sum(row.get("invalid", 0) for row in rows)
    blocked = sum(row.get("blocked", 0) for row in rows)
    errors = Counter(row["outcome"] for row in rows)
    for block in blocks:
        if len(block) != len(levels) or any(r["outcome"] not in {"win", "draw"} for r in block):
            continue
        seats = block[0]["seats"]
        if any(r["seats"] != seats or r["seed"] != block[0]["seed"] for r in block):
            raise ValueError("Cannot compare unmatched deals")
        for seat in seats:
            if {r["seat_policies"][seat] for r in block} != set(levels):
                raise ValueError("Incomplete difficulty rotation")
        for r in block:
            winner = r.get("winner")
            outcomes.append({"seed": r["seed"], "winner": winner, "deck": seats.get(winner),
                             "level": r["seat_policies"].get(winner)})
            for seat, level in r["seat_policies"].items():
                scores[level]["games"] += 1
                scores[level]["wins"] += int(seat == winner)
                scores[level]["draws"] += int(r["outcome"] == "draw")
                scores[level].update(r["seat_actions"].get(seat, {}))
                scores[level].update(r["tactics"].get(seat, {}))
                durations[level].extend(r["seat_latency_ms"].get(seat, ()))
    for level, data in scores.items():
        data["win_rate"] = data["wins"] / data["games"] if data["games"] else None
        data["decision_ms"] = distribution(durations[level])
    return dict(blocks=len(blocks), complete_blocks=len(outcomes) // len(levels),
                games=len(rows), outcomes=dict(errors), results=outcomes, levels=scores,
                invalid=invalid, blocked=blocked, tripwires=sum("blocked" in r for r in rows),
                attempts=sum(r.get("attempts", 0) for r in rows),
                deadlines=sum(r.get("over_budget", 0) for r in rows),
                fallback=sum(r.get("fallback", 0) for r in rows),
                wall_s=distribution(r["wall_s"] for r in rows))


def render(result):
    lines = [
        "# Local AI difficulty comparison", "",
        f"{result['complete_blocks']} of {result['blocks']} complete rotations. "
        f"{result['games']} games with {result['invalid']} rejected submissions in {result['attempts']} attempts. "
        f"{result['fallback']} fallbacks and {result['deadlines']} policy time overruns.", "",
        "Each difficulty plays each seat once per deal. Only complete rotations enter the table. "
        "A draw gives no seat a win. Games on one deal are correlated, so treat this as a calibration sample.", "",
        "| Level | Wins / games | Decision p50 / p95 | Casts | Attacks | Blocks |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for level, row in result["levels"].items():
        timing = row["decision_ms"]
        interval = f"{timing['p50']} / {timing['p95']} ms" if timing else "n/a"
        lines.append(f"| {level.title()} | {row.get('wins', 0)} / {row.get('games', 0)} | {interval} "
                     f"| {row.get('cast', 0)} | {row.get('attack', 0)} | {row.get('block', 0)} |")
    lines.extend(["", "Timings cover policy decisions only. The game files also record projection, "
                  "command processing, warmup and peak worker memory.", "",
                  "| Seed | Winning seat | Deck | Level |", "| --- | --- | --- | --- |"])
    for row in result["results"]:
        lines.append(f"| {row['seed']} | {row['winner'] or 'Draw'} | {row['deck'] or '—'} | {row['level'] or '—'} |")
    if result.get("source_changed"):
        lines.append("\nSource fingerprints changed. Re-run on a fixed version before interpreting the results.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--out", type=Path, default=ROOT / "local/ai-ladder")
    parser.add_argument("--manifest", action="append", type=Path)
    parser.add_argument("--levels", nargs="+", choices=SELECTABLE, default=LEVELS)
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--seed", type=int, default=29601)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if not args.db.is_file() or min(args.blocks, args.timeout) < 1 or args.start_index < 0:
        parser.error("Choose an installed database, positive limits and a nonnegative start index")
    if len(args.levels) not in (2, 4) or len(set(args.levels)) != len(args.levels):
        parser.error("Pick two distinct levels for a duel or four for a pod")
    paths = args.manifest or DECKS
    pool = [deck for path in paths for deck in read_json(path)]
    if len(pool) < len(args.levels):
        parser.error("Provide at least one list per seat")
    out = args.out / str(time.time_ns())
    out.mkdir(parents=True)
    sources = source_fingerprints()
    print(out, flush=True)
    blocks = []
    with ThreadPoolExecutor(args.workers) as pool_workers:
        for index in range(args.start_index, args.start_index + args.blocks):
            trials = rotation(pool, args.levels, index, args.seed, args.db, 4000)
            tasks = [pool_workers.submit(run, t, out / f"{t.seed}-{i}.json", args.timeout)
                     for i, t in enumerate(trials)]
            blocks.append([job.result() for job in tasks])
            result = summarize(blocks, args.levels)
            result.update(source_changed=any(r.get("sources") != sources for b in blocks for r in b),
                          sources=sources, manifests={p.name: sha256_file(p) for p in paths})
            write_json(out / "summary.json", result, atomic=True)
            (out / "scorecard.md").write_text(render(result), encoding="utf-8")
            print(index, result["outcomes"], {k: v["wins"] for k, v in result["levels"].items()}, flush=True)
    return int(bool(result["source_changed"] or result["invalid"] or result["blocked"]
                    or result["tripwires"] != result["games"] or result["complete_blocks"] != args.blocks))


if __name__ == "__main__":
    raise SystemExit(main())
