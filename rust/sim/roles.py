"""Compare each pilot in isolation with the same baseline pod and seat order.

Each policy change uses the same control leg. Only paired terminal games
count. Never treat repeated controls or seat rotations as independent samples.
"""
import argparse
import json
from pathlib import Path
from challenge import digest, schedule, timing, trial
from pairs import compare
from review.aliases import deck_aliases


def run(args):
    if (not args.candidates or args.baseline in args.candidates or
            len(set(args.candidates)) != len(args.candidates)):
        raise ValueError("expected distinct challengers, different from the baseline")
    settings = dict(binary=digest(args.sim), pack=digest(args.pack), decks=args.decks,
                    baseline=args.baseline, candidates=args.candidates, first_seed=args.first_seed,
                    seed_count=args.seed_count, budget=args.budget, limit_ms=args.limit_ms)
    args.out.mkdir(parents=True, exist_ok=True)
    identity = args.out / "run.json"
    if not identity.exists():
        if any(args.out.iterdir()):
            raise ValueError("choose a fresh directory")
        identity.write_text(json.dumps(settings, indent=2))
    if json.loads(identity.read_text()) != settings:
        raise ValueError("refusing to mix inputs")
    names = deck_aliases(args.decks)
    control, original = trial(args, [args.baseline] * 4, "control", settings)
    all_rows = list(original)
    cases = []
    for index, candidate in enumerate(args.candidates):
        for slot, name in enumerate(args.decks):
            tag = f"challenger-{index}-slot-{slot}"
            _, pilots = schedule(baseline=args.baseline, candidate=candidate, focus=slot)
            path, rows = trial(args, pilots, tag, settings)
            all_rows.extend(rows)
            with control.open(encoding="utf8") as a, path.open(encoding="utf8") as b:
                match = compare(a, b, candidate)
            for r in match["by_input_slot"]:
                r["deck"] = names[r["deck"]]
            outcome = match["by_input_slot"][slot]
            summary = dict(slot=slot, deck=names[name], pilot=candidate,
                           pairs=match["terminal_pairs"], incomplete=match["incomplete_pairs"],
                           baseline_wins=outcome["baseline_wins"], candidate_wins=outcome["candidate_wins"],
                           gained=outcome["gained"], lost=outcome["lost"],
                           both=outcome["won_both"], time=timing(rows, args.limit_ms),
                           seed_changes=[c["gained"]-c["lost"] for c in match["seed_clusters"]])
            (args.out / (tag + ".paired.json")).write_text(json.dumps(match, indent=2))
            cases.append(summary)
            print(names[name], candidate, summary["candidate_wins"], "vs",
                  summary["baseline_wins"], "in", summary["pairs"], "pairs", flush=True)
    report = dict(experiment="one pilot changed, common controls counted once",
                  baseline=args.baseline, first_seed=args.first_seed, seed_count=args.seed_count,
                  baseline_time=timing(original, args.limit_ms), limits_ms=args.limit_ms,
                  cases=cases, all_time=timing(all_rows, args.limit_ms))
    (args.out / "report.json").write_text(json.dumps(report, indent=2))
    if any(case["incomplete"] for case in cases):
        return 2
    return 3 if report["all_time"]["above_or_at_limit"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["sim", "pack", "out"]:
        parser.add_argument(name, type=Path)
    parser.add_argument("--decks", nargs=4, required=True)
    parser.add_argument("--first-seed", type=int, required=True)
    parser.add_argument("--seed-count", type=int, required=True)
    parser.add_argument("--budget", type=int, default=12000)
    parser.add_argument("--limit-ms", type=int, default=1000)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidates", nargs="+", required=True)
    options = parser.parse_args()
    if options.limit_ms <= 0 or not 1 <= options.seed_count <= 10000:
        parser.error("invalid timing or seed count")
    try:
        raise SystemExit(run(options))
    except (KeyError, OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))
