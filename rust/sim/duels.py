"""Matched two-seat opening trials. Use only prequalified decks.

Both pilots play both decks on the same deal. Cross the starting player
and physical seat order separately. Keep one receipt per seed, without
writing private hands. Times include live policy choices, excluding replay.
"""
import argparse
import hashlib
from itertools import combinations
import json
import math
import os
from pathlib import Path
import statistics
import subprocess

from challenge import digest
from review.aliases import deck_aliases


def schedule(size):
    for a, b in combinations(range(size), 2):
        for left, right in [(a, b), (b, a)]:
            for first in [0, 1]:
                for challenger in [0, 1]:
                    yield left, right, first, challenger


def play(args, seed, left, right, first, challenger):
    decks = [args.decks[left], args.decks[right]]
    pilots = [args.baseline, args.baseline]
    pilots[challenger] = args.candidate
    env = dict(os.environ, NP_SIM_TIMING="1")
    env.pop("NP_SIM_REVIEW_POSITION", None)
    run = subprocess.run([str(args.sim.resolve()), str(args.pack.resolve()), str(seed),
                          str(first), str(args.budget), ",".join(pilots), *decks],
                         env=env, capture_output=True, timeout=60, check=True)
    rows = run.stdout.splitlines()
    start, result = json.loads(rows[0]), json.loads(rows[-1])
    timer, verified = map(json.loads, run.stderr.splitlines())
    if (start["type"] != "trial" or start["format"] != 2 or start["policies"] != pilots
            or start["seed"] != seed or start["first"] != first or start["decks"] != decks
            or start["budget"] != args.budget or result["type"] != "result"
            or result["replay_verified"] is not True or result["stop"] != "terminal"
            or timer["type"] != "play_finished" or timer["terminal"] is not True
            or timer["decisions"] != result["decisions"] or result["decisions"] != len(rows)-2
            or verified["type"] != "verification_finished"):
        raise ValueError("mismatched or incomplete duel")
    outcome = result["outcome"]
    if outcome not in ("draw", {"winner": 0}, {"winner": 1}):
        raise ValueError("unrecognized outcome")
    actions = []
    for row in map(json.loads, rows[1:-1]):
        if "Mulligan" not in row["offer_kinds"]:
            break
        actions.append([row["actor"], row["offer_kinds"][row["chosen_index"]]])
    if not actions:
        raise ValueError("missing opening decisions")
    return dict(seed=seed, slots=[left, right], first=first, challenger=challenger,
                winner=None if outcome == "draw" else outcome["winner"],
                decisions=result["decisions"], opening=actions, game_ms=timer["game_ms"],
                sha256=hashlib.sha256(run.stdout).hexdigest())


def summarize(games):
    if not games or len(games) % 2:
        raise ValueError("expected complete pairs")
    changed = gained = lost = 0
    for a, b in zip(games[::2], games[1::2]):
        if ([a["challenger"], b["challenger"]] != [0, 1]
                or any(a[k] != b[k] for k in ("slots", "first", "seed"))):
            raise ValueError("inconsistent swap")
        changed += a["opening"] != b["opening"]
        gained += a["winner"] == 0 and b["winner"] == 1
        lost += a["winner"] == 1 and b["winner"] == 0
    times = sorted(g["game_ms"] for g in games)
    if not all(math.isfinite(t) and t > 0 for t in times):
        raise ValueError("invalid timing")
    wins = [g for g in games if g["winner"] == g["challenger"]]
    return dict(games=len(games), candidate=len(wins),
                baseline=sum(g["winner"] == 1-g["challenger"] for g in games),
                draws=sum(g["winner"] is None for g in games),
                wins_on_play=sum(g["first"] == g["challenger"] for g in wins),
                wins_on_draw=sum(g["first"] != g["challenger"] for g in wins),
                changed_opening_pairs=changed, won_both=gained, lost_both=lost,
                median_ms=statistics.median(times), p95_ms=times[math.ceil(.95*len(times))-1],
                maximum_ms=max(times), over_or_at_second=sum(t >= 1000 for t in times))


def run(args):
    if args.candidate == args.baseline or not 2 <= len(args.decks) <= 8:
        raise ValueError("provide two distinct policies and two to eight deck slots")
    if not 1 <= args.seed_count <= 10000 or not 0 <= args.first_seed <= 2**64-args.seed_count:
        raise ValueError("invalid seed bounds")
    args.out.mkdir(parents=True, exist_ok=True)
    settings = dict(sim=digest(args.sim), pack=digest(args.pack), decks=args.decks,
                    candidate=args.candidate, baseline=args.baseline, budget=args.budget,
                    first_seed=args.first_seed, seed_count=args.seed_count)
    identity = args.out / "inputs.json"
    if not identity.exists() and not any(args.out.iterdir()):
        identity.write_text(json.dumps(settings, indent=2))
    if json.loads(identity.read_text()) != settings:
        raise ValueError("choose a fresh output path for changed inputs")
    games, clusters = [], []
    plan = list(schedule(len(args.decks)))
    for seed in range(args.first_seed, args.first_seed + args.seed_count):
        path = args.out / f"{seed}.json"
        if not path.exists():
            rows = [play(args, seed, *item) for item in plan]
            if digest(args.sim) != settings["sim"] or digest(args.pack) != settings["pack"]:
                raise ValueError("inputs changed during execution")
            temp = path.with_suffix(".part")
            temp.write_text(json.dumps(rows))
            temp.replace(path)
        rows = json.loads(path.read_text())
        if (any(g["seed"] != seed for g in rows)
                or [(*g["slots"], g["first"], g["challenger"]) for g in rows] != plan):
            raise ValueError("incomplete seed schedule")
        games.extend(rows)
        clusters.append(dict(seed=seed, **summarize(rows)))
    aliases = deck_aliases(args.decks)
    by_slot = []
    for i, name in enumerate(args.decks):
        ours = [g for g in games if g["slots"][g["challenger"]] == i]
        theirs = [g for g in games if g["slots"][1-g["challenger"]] == i]
        by_slot.append(dict(slot=i, deck=aliases[name], attempts=len(ours),
                            candidate=sum(g["winner"] == g["challenger"] for g in ours),
                            baseline=sum(g["winner"] == 1-g["challenger"] for g in theirs)))
    result = dict(summary=summarize(games), by_slot=by_slot, clusters=clusters)
    (args.out/"report.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result["summary"]))
    return 3 if result["summary"]["over_or_at_second"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("sim", "pack", "out"):
        parser.add_argument(field, type=Path)
    for field in ("baseline", "candidate"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--decks", nargs="+", required=True)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seed-count", type=int, required=True)
    parser.add_argument("--budget", type=int, default=12000)
    try:
        raise SystemExit(run(parser.parse_args()))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
