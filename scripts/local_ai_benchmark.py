"""Paired four-seat evaluation. Each block holds the deal, roster and first player fixed."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import time

from scripts.local_ai_eval import DECKS, ROOT, Trial, distribution, run, source_fingerprints, table
from scripts.tooling_io import read_json, write_json


def schedule(pool, number, seed, db, limit):
    roster = table(pool, 4, number)
    yield "control", Trial(seed + number, "cheap", roster, db, limit)
    for seat in roster:
        policy = "-vs-".join("enhanced" if s == seat else "cheap" for s in roster)
        yield seat, Trial(seed + number, policy, roster, db, limit)


def compare(blocks):
    """A complete block has five terminal games. Never impute missing outcomes."""
    report = {"blocks": len(blocks), "complete_blocks": 0, "promoted": 0, "lost": 0,
              "challenger_wins": 0, "control_wins": 0, "paired_seats": 0}
    report["outcomes"] = dict(Counter(r["outcome"] for block in blocks for r in block.values()))
    report["invalid"] = sum(r.get("invalid", 0) for block in blocks for r in block.values())
    report["blocked"] = sum(r.get("blocked", 0) for block in blocks for r in block.values())
    metrics = {p: Counter() for p in ("enhanced", "cheap")}
    timings = {p: [] for p in metrics}
    pairs = []
    for block in blocks:
        if set(block) != {"control", "A", "B", "C", "D"} or any(
            row["outcome"] not in {"win", "draw"} for row in block.values()
        ):
            continue
        report["complete_blocks"] += 1
        control = block["control"]
        for seat in "ABCD":
            trial = block[seat]
            if trial["seed"] != control["seed"] or trial["seats"] != control["seats"]:
                raise ValueError("A paired comparison needs the same seed and seat order")
            before = control.get("winner") == seat
            after = trial.get("winner") == seat
            report["paired_seats"] += 1
            report["promoted"] += int(after and not before)
            report["lost"] += int(before and not after)
            report["challenger_wins"] += int(after)
            report["control_wins"] += int(before)
            pairs.append(dict(seed=trial["seed"], seat=seat, deck=trial["seats"][seat],
                              baseline=control.get("winner"), challenger_game=trial.get("winner")))
            for policy, result in (("cheap", control), ("enhanced", trial)):
                metrics[policy].update(result["seat_actions"].get(seat, {}))
                metrics[policy].update(result.get("tactics", {}).get(seat, {}))
                timings[policy].extend(result["seat_latency_ms"].get(seat, ()))
    report["paired_outcomes"] = pairs
    report["actions"] = metrics
    report["decision_ms"] = {p: distribution(samples) for p, samples in timings.items()}
    for key in ("challenger", "control"):
        report[key + "_rate"] = report[key + "_wins"] / len(pairs) if pairs else None
    return report


def scorecard(report):
    """Present wins separately from operational metrics and tactical proxies."""
    n = report["paired_seats"]
    lines = [
        "# Four-player Commander comparison", "",
        f"**{report['complete_blocks']} of {report['blocks']} complete deals** · "
        f"{n} paired seats · {report['invalid']} rejected submissions · {report['blocked']} blocked calls", "",
    ]
    if report.get("source_changed"):
        lines.extend(["**Source changed during this run. Repeat before drawing a comparison.**", ""])
    lines.append("The control has four cheap pilots. Each replay changes one pilot while keeping the deal, "
                 "deck assignments and starting seat fixed. A win earns one point. Draws earn zero for each seat. "
                 "Incomplete deals stay in the outcome totals and have no paired score.")
    lines.extend(["", " · ".join(f"{k} {v}" for k, v in sorted(report["outcomes"].items())), ""])
    if not n:
        return "\n".join(lines)
    lines.extend([
        "| Metric | Enhanced | Cheap |", "| --- | ---: | ---: |",
        f"| Wins | {report['challenger_wins']}/{n} | {report['control_wins']}/{n} |",
        f"| Win share | {report['challenger_rate']:.1%} | {report['control_rate']:.1%} |",
    ])
    policies = ("enhanced", "cheap")
    for quantile in ("p50", "p95", "max"):
        values = [f"{data[quantile]:.3f}" if data else "n/a" for data in (report["decision_ms"][p] for p in policies)]
        lines.append(f"| Decision {quantile} (ms) | " + " | ".join(values) + " |")
    for caption, key, total in (
        ("Casts", "cast", None), ("Nonempty attacks", "attack", None), ("Nonempty blocks", "block", None),
        ("Responses to opposing stack", "responses", "opposing_stack_windows"),
        ("Favorable blocks by visible combat stats", "favorable_by_stats", "blocks_with_stats"),
        ("Highest-power targets", "highest_power_targeted", "opposing_creatures_targeted"),
    ):
        values = [str(a.get(key, 0)) + (f"/{a.get(total, 0)}" if total else "")
                  for a in (report["actions"][p] for p in policies)]
        lines.append(f"| {caption} | " + " | ".join(values) + " |")
    lines.extend([
        "", f"The enhanced pilot gained {report['promoted']} wins and lost {report['lost']} wins "
        "relative to those same seats under the control.", "",
        "Decision time measures the CPU pilot call. The companion trial files also include projection, submission "
        "and engine timings. Action counts vary with game length. Block comparisons use power and toughness only. "
        "Target counts ignore whether larger objects were legal alternatives. These are behavior descriptions, "
        "not a causal explanation of victory.", "",
        "| Seed | Seat | Deck | Control winner | Winner with one enhanced pilot |", "| --- | --- | --- | --- | --- |",
    ])
    for pair in report["paired_outcomes"]:
        lines.append(f"| {pair['seed']} | {pair['seat']} | {pair['deck']} | "
                     f"{pair['baseline'] or 'Draw'} | {pair['challenger_game'] or 'Draw'} |")
    lines.extend(["", "With equal strength and no draws, one seat's reference share is 25%. "
                  "Replays of the same deal are correlated. Use more independent deals and held-out lists "
                  "before making a general strength claim.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--out", type=Path, default=ROOT / "local/ai-benchmark")
    parser.add_argument("--seed", type=int, default=29501)
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if not args.db.is_file() or args.blocks < 1 or args.start_index < 0 or args.timeout < 1:
        parser.error("Choose an installed database, positive limits and a nonnegative start index")
    out = args.out / str(time.time_ns())
    out.mkdir(parents=True)
    print(out, flush=True)
    pool = [row for path in DECKS for row in read_json(path)]
    sources = source_fingerprints()
    blocks = []
    with ThreadPoolExecutor(args.workers) as workers:
        for i in range(args.start_index, args.start_index + args.blocks):
            jobs = {label: workers.submit(run, trial, out / f"{trial.seed}-{label}.json", args.timeout)
                    for label, trial in schedule(pool, 2 * i, args.seed, args.db, 4000)}
            block = {label: job.result() for label, job in jobs.items()}
            blocks.append(block)
            summary = compare(blocks)
            summary["source_changed"] = any(row.get("sources") != sources for b in blocks for row in b.values())
            write_json(out / "summary.json", summary, atomic=True)
            (out / "scorecard.md").write_text(scorecard(summary), encoding="utf-8")
            print(i, summary["outcomes"], summary["challenger_wins"], summary["paired_seats"], flush=True)
    return int(bool(summary["source_changed"] or summary["blocked"] or summary["invalid"] or
                    summary["complete_blocks"] != args.blocks))


if __name__ == "__main__":
    raise SystemExit(main())
