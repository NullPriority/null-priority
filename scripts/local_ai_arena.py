"""Plan or score paired local-vs-Astra duels, offline. No deck contents or model calls."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random

from scripts.local_ai_codex_match import EFFORT, MODEL
from scripts.local_ai_eval import ROOT, distribution
from scripts.tooling_io import read_json, write_json


LIMITS = {"turns": 120, "calls": 250, "seconds": 1800, "schema_resumes": 2, "decisions": 4000}
_DEVELOPMENT = ((0, 1), (10, 11), (12, 6), (2, 13))


def schedule(split):
    """Each game has one opponent seat. Change only controllers on the second game of a deal."""
    if split not in ("development", "final"):
        raise ValueError("Choose development or final")
    primary = split == "final"
    for deal in range(32 if primary else len(_DEVELOPMENT)):
        seed = (49101 if primary else 29001) + deal
        pair = [deal % 8, (deal + 1 + deal // 8) % 8] if primary else list(_DEVELOPMENT[deal])
        for game in range(2):
            side = (deal + game) % 2
            yield dict(index=2 * deal + game, deal=deal, seed=seed, pair=pair, side="AB"[side],
                       local=pair[side], matchup="-".join(map(str, sorted(pair))))


def _counts(games):
    counts = Counter(g["grade"] for g in games)
    completed = counts["win"] + counts["loss"] + counts["draw"]
    return dict(terminal=completed, won=counts["win"], lost=counts["loss"], draw=counts["draw"],
                incomplete=counts["incomplete"], margin=counts["win"] - counts["loss"],
                win_rate=round(counts["win"] / completed, 5) if completed else None)


def _group(games, key):
    groups = defaultdict(list)
    for game in games:
        groups[game[key]].append(game)
    return {k: _counts(v) for k, v in sorted(groups.items())}


def uncertainty(paired, key, *, repeats=20000):
    """Percentile interval and directional sign test. Deck reuse limits independence."""
    groups = list(_group(paired, key).values())
    positive = sum(g["margin"] > 0 for g in groups)
    negative = sum(g["margin"] < 0 for g in groups)
    n = positive + negative
    p = sum(math.comb(n, k) for k in range(positive, n + 1)) / 2**n
    stats = dict(clusters=len(groups), positive=positive, tied=len(groups) - n, negative=negative,
                 one_sided_sign_p=round(p, 6))
    if len(groups) < 2:
        return stats
    rng = random.Random(20261229)
    rates = []
    for _ in range(repeats):
        sample = rng.choices(groups, k=len(groups))
        rates.append(sum(g["won"] for g in sample) / sum(g["terminal"] for g in sample))
    rates.sort()
    stats["bootstrap95"] = [round(rates[math.ceil(repeats * q) - 1], 5) for q in (.025, .975)]
    return stats


def _grade(spec, row, split):
    expected = {s: "next" if s == spec["side"] else "codex" for s in "AB"}
    if (row["seed"] != spec["seed"] or row["indices"] != spec["pair"] or row["first_player"] != "A"
            or row["controllers"] != expected or row["limits"] != LIMITS or row["pool"] != split
            or row["model"] != MODEL or row["effort"] != EFFORT):
        raise ValueError("Unmatched roster, starting seat, seed, opponent or limits")
    if row["outcome"] not in {"win", "draw"} or row.get("combat_integrity", {}).get("violations"):
        return "incomplete"
    winner = row.get("winner")
    if row["outcome"] == "draw" and winner is None:
        return "draw"
    if row["outcome"] != "win" or winner not in ("A", "B"):
        raise ValueError("Inconsistent terminal result")
    return "win" if winner == spec["side"] else "loss"


def score(split, receipts):
    """Report every attempt. Only two completed games constitute a matched deal."""
    plan = list(schedule(split))
    expected = {spec["index"]: spec for spec in plan}
    if not receipts.keys() <= expected.keys():
        raise ValueError("Unexpected comparison index")
    rows, times, catalogs, rosters = [], [], set(), {}
    sources = None
    totals, tokens = Counter(), Counter()
    for index, data in sorted(receipts.items()):
        spec = expected[index]
        grade = _grade(spec, data, split)
        sources = sources or data["sources"]
        if not sources or data["sources"] != sources:
            raise ValueError("Source fingerprints differ")
        for seat, deck in zip("AB", spec["pair"], strict=True):
            if rosters.setdefault(deck, data["decks"][seat]) != data["decks"][seat]:
                raise ValueError("Deck assignments changed")
        if data.get("catalog_metadata"):
            catalogs.add(data["catalog_metadata"])
        remote, local = data.get("codex", {}), data.get("local", {})
        opponent = "B" if spec["side"] == "A" else "A"
        timing = local.get("timings_ms", {})
        attempts = remote.get("attempts", 0)
        if (set(timing) - {"pilot:" + spec["side"]} or set(remote.get("attempts_by_seat", {})) - {opponent}
                or remote.get("attempts_by_seat", {}).get(opponent, 0) != attempts or attempts > LIMITS["calls"]):
            raise ValueError("Cross-seat accounting or exceeded provider bound")
        samples = timing.get("pilot:" + spec["side"], ())
        times.extend(samples)
        if grade != "incomplete" and (
                not data.get("catalog_verified") or not data.get("catalog_metadata") or not attempts
                or not samples or len(samples) != local.get("calls")):
            raise ValueError("Missing terminal measurement")
        integrity = data.get("combat_integrity")
        if integrity is not None:
            if any(type(integrity.get(k)) is not int or integrity[k] < 0 for k in ("violations", "steps")):
                raise ValueError("Invalid combat integrity receipt")
            totals.update(audited_games=1, combat_violations=integrity["violations"], combat_steps=integrity["steps"])
        totals.update(accepted=sum(data.get("accepted", {}).values()), rejected=sum(data.get("rejected", {}).values()),
                      local_overruns=local.get("over_budget", 0), local_exhaustion=local.get("exhausted", 0),
                      local_fallback=local.get("fallback", 0), low_calls=attempts,
                      usage_reports=remote.get("usage_reports", 0), reply_retries=sum(remote.get("retry_prompts", {}).values()),
                      schema_rejections=sum(remote.get("schema_rejections", {}).values()),
                      resumptions=remote.get("schema_resumptions", 0), provider_errors=sum(remote.get("provider_errors", {}).values()),
                      provider_s=remote.get("provider_time_s", 0), summed_wall_s=data.get("wall_s", 0))
        tokens.update(remote.get("reported_tokens") or {})
        rows.append({**spec, "grade": grade, "status": data["outcome"], "turn": data.get("turn"), "calls": attempts})

    if len(catalogs) > 1:
        raise ValueError("Mixed database snapshots")
    completed = Counter(r["deal"] for r in rows if r["grade"] != "incomplete")
    paired = [r for r in rows if completed[r["deal"]] == 2]
    decks, sides = _group(paired, "local"), _group(paired, "side")
    leave_out = {d: _counts(r for r in paired if d not in r["pair"]) for d in sorted(rosters)}
    by_matchup = uncertainty(paired, "matchup")
    overall = _counts(paired)
    latency = distribution(times)
    primary = split == "final" and len(paired) == len(plan)
    checks = dict(
        full_primary=primary, clean=not totals["rejected"] and not totals["provider_errors"],
        combat_integrity=bool(rows) and totals["audited_games"] == len(rows) and not totals["combat_violations"],
        usage_accounted=totals["low_calls"] == totals["usage_reports"],
        fast=bool(latency and latency["p95"] < 20 and not totals["local_overruns"] and not totals["local_exhaustion"]),
        wins=overall["won"] >= 39, initiative=len(sides) == 2 and all(g["won"] > 16 for g in sides.values()),
        breadth=sum(g["won"] > 4 for g in decks.values()) >= 5,
        leave_out=len(leave_out) == 8 and all(g["margin"] > 0 for g in leave_out.values()),
    )
    return dict(split=split, planned=len(plan), attempted=len(rows), unstarted=len(plan) - len(rows),
                all_receipts=_counts(rows), complete_pairs=overall, paired_by_deal=_group(paired, "deal"),
                paired_by_matchup=_group(paired, "matchup"), paired_by_seat=sides, paired_by_deck=decks,
                leave_one_deck_out=leave_out, matchup_uncertainty=by_matchup, deal_uncertainty=uncertainty(paired, "deal"),
                checks=checks, meets_engineering_target=all(checks.values()),
                matchup_interval_above_half=primary and checks["combat_integrity"] and by_matchup.get("bootstrap95", [0])[0] > .5,
                totals={k: round(v, 3) for k, v in totals.items()}, tokens=dict(tokens),
                uncached_including_output=tokens["totalTokens"] - tokens["cachedInputTokens"], policy_ms=latency,
                games=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", choices=("development", "final"), required=True)
    parser.add_argument("--score", type=Path, help="Read next-00.json, next-01.json, etc. Otherwise print the schedule.")
    parser.add_argument("--out", type=Path, help="New JSON under local/. Defaults to standard output.")
    args = parser.parse_args(argv)
    if args.score is None:
        report = {"pool": args.pool, "limits": LIMITS, "games": list(schedule(args.pool))}
    else:
        files = sorted(args.score.glob("next-*.json"))
        if not files or any(len(p.stem) != 7 or not p.stem[5:].isdecimal() for p in files):
            parser.error("Use a comparison receipt folder with two-digit next-*.json indices")
        report = score(args.pool, {int(p.stem[5:]): read_json(p) for p in files})
    if not args.out:
        print(json.dumps(report, sort_keys=True, indent=2))
    elif not args.out.resolve().is_relative_to(ROOT / "local") or args.out.suffix != ".json" or args.out.exists():
        parser.error("Supply an unused local/*.json file")
    else:
        write_json(args.out, report, atomic=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
