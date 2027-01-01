"""Compare complete np-sim bench JSONL schedules. No third-party packages.

Use either a single changed input policy or a two-against-two crossover with
all four policies exchanged. Counts describe observed deck outcomes. They
do not assign move quality or make confidence claims. The 16 games for a
seed share the original deck ordering, pilots and seed, so keep them grouped.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, low=0, high=2**64 - 1):
    return type(value) is int and low <= value <= high


def label(value):
    return isinstance(value, str) and bool(value.strip())


def same(value, expected):
    """Compare JSON with strict scalar types, including True versus 1."""
    return json.dumps(value, sort_keys=True, allow_nan=False) == json.dumps(
        expected, sort_keys=True, allow_nan=False
    )


def unique_fields(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate JSON key")
    return obj


def nonfinite(token):
    raise ValueError(f"non-finite number {token}")


def read_row(stream):
    line = stream.readline()
    require(line, f"truncated stream {getattr(stream, 'name', 'benchmark')}")
    row = json.loads(line, object_pairs_hook=unique_fields, parse_constant=nonfinite)
    require(isinstance(row, dict), "invalid row")
    return row


def header(stream):
    h = read_row(stream)
    require(h["type"] == "benchmark" and integer(h["format"], 1, 1)
            and h["schedule"] == "cyclic_seats_cross_first_v1", "unknown schedule")
    require(h["profile"] == "commander_review" and integer(h["schema"], 1)
            and label(h["catalog"]) and label(h["sim_version"])
            and isinstance(h["provenance"], dict) and h["provenance"]
            and type(h["debug_assertions"]) is bool, "missing build or catalog identity")
    require(h["starting_life"] == 40 and h["replay_verified"] is False
            and h["scoring_trace"] is False, "unexpected simulation mode")
    require(integer(h["start_seed"]) and integer(h["seed_count"], 1, 10_000)
            and h["start_seed"] + h["seed_count"] <= 2**64
            and integer(h["games"]) and h["games"] == 16 * h["seed_count"]
            and integer(h["budget"], 1, 100_000), "invalid schedule bounds")
    for key in ("manifest", "policies", "decks"):
        require(isinstance(h[key], list) and len(h[key]) == 4, f"bad {key}")
    require(all(map(label, h["policies"] + h["decks"])), "empty policy or deck")
    for name, deck in zip(h["decks"], h["manifest"]):
        require(deck["name"] == name and label(deck["commander"])
                and isinstance(deck["main"], list) and deck["main"]
                and all(label(entry["card"]) and integer(entry["quantity"], 1, 99)
                        for entry in deck["main"])
                and sum(entry["quantity"] for entry in deck["main"]) == 99,
                "invalid deck manifest")
    return h


def pairing(left, right, candidate):
    def settings(h):
        return {k: v for k, v in h.items() if k not in ("load_ms", "policies")}

    require(same(settings(left), settings(right)), "different catalogs, inputs or schedule")
    a, b = left["policies"], right["policies"]
    slots = [i for i in range(4) if a[i] != b[i]]
    if len(slots) == 1:
        i = slots[0]
        require(candidate is None or candidate == b[i], "expected candidate on right")
        return "single_change", slots, b[i], a[i]
    candidate = candidate or "bounded-combat-v7"
    require(len(slots) == 4 and len(set(a)) == 2 and a.count(candidate) == 2
            and Counter(a) == Counter(b), "expected one replacement or full 2v2 crossover")
    return "two_vs_two", slots, candidate, next(p for p in a if p != candidate)


def game(stream, h, index, counts):
    row, winner = read_game(stream, h, index, counts)
    return row["stop"], winner


def read_game(stream, h, index, counts):
    row = read_row(stream)
    slots = [(seat + index // 4) % 4 for seat in range(4)]
    for field, expected in {
        "type": "benchmark_game", "index": index, "seed": h["start_seed"] + index // 16,
        "first": index % 4, "budget": h["budget"], "input_slots": slots,
        "decks": [h["decks"][i] for i in slots],
        "policies": [h["policies"][i] for i in slots],
    }.items():
        require(same(row[field], expected), f"game {index} invalid {field}")
    require(integer(row["decisions"], 0, h["budget"]) and integer(row["turns"]),
            f"game {index} invalid length")
    stop, outcome, error = row["stop"], row["outcome"], row["error"]
    winner = None
    if stop == "terminal":
        require(error is None, "terminal game with error")
        if outcome == "draw":
            counts["draws"] += 1
        else:
            require(isinstance(outcome, dict) and set(outcome) == {"winner"}
                    and integer(outcome["winner"], 0, 3), "invalid winner")
            winner = slots[outcome["winner"]]
            counts[winner] += 1
    elif stop == "budget":
        require(error is None and outcome is None and row["decisions"] == h["budget"],
                "bad budget stop")
    else:
        require(stop == "fault" and label(error), "invalid fault")
    counts[stop] += 1
    counts["all_decisions"] += row["decisions"]
    return row, winner


def check_summary(stream, h, counts):
    row = read_row(stream)
    expected = {
        "type": "benchmark_summary", "format": 1, "attempts": h["games"],
        "terminal": counts["terminal"], "budget": counts["budget"],
        "faults": counts["fault"], "draws": counts["draws"],
        "all_decisions": counts["all_decisions"], "complete": counts["terminal"] == h["games"],
        "wins_by_input_slot": [counts[s] for s in range(4)],
    }
    for field, value in expected.items():
        require(same(row[field], value), f"invalid summary {field}")
    require(not stream.read().strip(), "trailing records")


def compare(control, variant, candidate=None):
    left, right = header(control), header(variant)
    mode, changed, candidate, baseline = pairing(left, right, candidate)
    left_counts, right_counts = Counter(), Counter()
    incomplete = Counter()
    swing_examples, incomplete_examples, clusters = [], [], []
    decks = [dict(slot=i, deck=name, left_policy=left["policies"][i],
                  right_policy=right["policies"][i], left_wins=0, right_wins=0)
             for i, name in enumerate(left["decks"])]
    for i in changed:
        decks[i].update(candidate_wins=0, baseline_wins=0, gained=0, lost=0, won_both=0)
    for index in range(left["games"]):
        a, win_a = game(control, left, index, left_counts)
        b, win_b = game(variant, right, index, right_counts)
        if index % 16 == 0:
            clusters.append(dict(seed=left["start_seed"] + index // 16, terminal_pairs=0,
                                 incomplete_pairs=0, changed_winner=0, gained=0, lost=0))
        cluster = clusters[-1]
        ref = dict(index=index, seed=cluster["seed"], first=index % 4,
                   input_slots=[(s + index // 4) % 4 for s in range(4)])
        if a != "terminal" or b != "terminal":
            cluster["incomplete_pairs"] += 1
            incomplete[a + "/" + b] += 1
            if len(incomplete_examples) < 12:
                incomplete_examples.append(dict(ref, left_stop=a, right_stop=b))
            continue
        cluster["terminal_pairs"] += 1
        if win_a != win_b:
            cluster["changed_winner"] += 1
            if len(swing_examples) < 12:
                swing_examples.append(dict(ref, left_winner=win_a, right_winner=win_b))
        if win_a is not None:
            decks[win_a]["left_wins"] += 1
        if win_b is not None:
            decks[win_b]["right_wins"] += 1
        for i in changed:
            row = decks[i]
            won, old = win_b == i, win_a == i
            if row["left_policy"] == candidate:
                won, old = old, won
            row["candidate_wins"] += won
            row["baseline_wins"] += old
            row["won_both"] += won and old
            for key, flag in (("gained", won and not old), ("lost", old and not won)):
                row[key] += flag
                cluster[key] += flag

    check_summary(control, left, left_counts)
    check_summary(variant, right, right_counts)
    complete = left["games"] - incomplete.total()
    return dict(
        format=1, mode=mode, catalog=left["catalog"], budget=left["budget"],
        candidate=candidate, baseline=baseline, changed_slots=changed,
        scheduled_pairs=left["games"], terminal_pairs=complete,
        incomplete_pairs=incomplete.total(), incomplete_by_left_right_stop=dict(incomplete),
        changed_winner_pairs=sum(c["changed_winner"] for c in clusters),
        changed_slot_comparisons=complete * len(changed),
        gained=sum(c["gained"] for c in clusters), lost=sum(c["lost"] for c in clusters),
        by_input_slot=decks, seed_clusters=clusters, swing_examples=swing_examples,
        incomplete_examples=incomplete_examples,
        interpretation=(
            "Only pairs reaching both terminals contribute wins. Winner indices refer to input "
            "slots and null denotes a draw. Gains and losses compare the same changed slot under "
            "each policy. Crossover also changes its opponents. Seed rotations are correlated. "
            "These observations provide no confidence or causal estimate."
        ),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("control", type=Path)
    p.add_argument("variant", type=Path)
    p.add_argument("--candidate", help="candidate policy in crossover, default bounded-combat-v7")
    args = p.parse_args()
    try:
        with (args.control.open(encoding="utf-8-sig") as left,
              args.variant.open(encoding="utf-8-sig") as right):
            report = compare(left, right, args.candidate)
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
        p.error(str(exc))
    json.dump(report, sys.stdout, indent=2, allow_nan=False)
    print()
    return 2 if report["incomplete_pairs"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
