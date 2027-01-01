"""Balanced four-player trials across eight previously verified decks.

Run the real-card fixture checks separately before using this runner. Each
player faces each other list three times per schedule before rotation. The
original roster names are reserved for replay inputs and private receipts.
"""
from collections import Counter
from argparse import ArgumentParser, Namespace
from pathlib import Path
import json
import subprocess

from challenge import digest, timing, trial
import pairs
from review.aliases import deck_aliases


def pods(decks):
    if len(decks) != 8 or len(set(decks)) != 8:
        raise ValueError("expected eight distinct registered lists")
    # The 14 affine planes on three-bit indices give four players per pod.
    for mask in (4, 1, 2, 3, 5, 6, 7):
        for parity in (0, 1):
            yield [name for i, name in enumerate(decks) if (i & mask).bit_count() % 2 == parity]


def checked_pod(stream):
    header = pairs.header(stream)
    counts = Counter()
    games = [pairs.read_game(stream, header, i, counts)[0] for i in range(header["games"])]
    pairs.check_summary(stream, header, counts)
    return header, games


def run(args):
    boards = list(pods(args.decks))
    settings = dict(binary=digest(args.sim), pack=digest(args.pack), decks=args.decks,
                    policy=args.policy, first_seed=args.first_seed, count=args.seed_count,
                    budget=args.budget, schedule=boards)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "run.json"
    if not path.exists() and not any(args.out.iterdir()):
        path.write_text(json.dumps(settings, indent=2), encoding="utf8")
    if json.loads(path.read_text(encoding="utf8")) != settings:
        raise ValueError("run inputs changed")
    aliases = deck_aliases(args.decks)
    wins, appearances, completed = Counter(), Counter(), Counter()
    combined, per_pod, incomplete = [], [], []
    for index, names in enumerate(boards):
        leg = Namespace(**{**vars(args), "decks": names})
        target, _ = trial(leg, [args.policy]*4, f"pod-{index:02}", settings)
        with target.open(encoding="utf8") as stream:
            header, rows = checked_pod(stream)
        if header["decks"] != names:
            raise ValueError("registered names or order differ")
        won = Counter()
        for row in rows:
            appearances.update(row["decks"])
            if row["stop"] != "terminal":
                incomplete.append({k: row[k] for k in ("index", "seed", "stop", "error", "decisions")}
                                  | {"pod": index})
                continue
            completed.update(row["decks"])
            if row["outcome"] != "draw":
                won[row["decks"][row["outcome"]["winner"]]] += 1
        wins.update(won)
        combined.extend(rows)
        per_pod.append(dict(index=index, decks=[aliases[n] for n in names],
                            wins=[won[n] for n in names], time=timing(rows, 1000)))
        print(index, len(rows), per_pod[-1]["time"]["above_or_at_limit"], flush=True)
    expected = 7 * args.seed_count * 16
    if any(appearances[name] != expected for name in args.decks):
        raise ValueError("unbalanced exposure")
    result = dict(policy=args.policy, seeds=args.seed_count, time=timing(combined, 1000),
                  draws=len(combined)-len(incomplete)-wins.total(), pods=per_pod,
                  incomplete=incomplete,
                  decks=[dict(deck=aliases[name], wins=wins[name], games=completed[name],
                              attempts=appearances[name])
                         for name in args.decks])
    (args.out / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    if incomplete:
        return 2
    return 3 if result["time"]["above_or_at_limit"] else 0


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for field in ("sim", "pack", "out"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--decks", nargs=8, required=True)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seed-count", type=int, required=True)
    parser.add_argument("--budget", type=int, default=12000)
    parser.add_argument("--policy", required=True)
    options = parser.parse_args()
    if not 1 <= options.seed_count <= 10000 or not 0 <= options.first_seed <= 2**64-options.seed_count:
        parser.error("invalid seed bounds")
    try:
        raise SystemExit(run(options))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
