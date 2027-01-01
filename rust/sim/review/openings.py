"""Seat-only land-drop sensitivity for standard np-sim opening records.

The analytical scenarios represent assumed land counts. They never inspect
the actual deck, future draws or outcome. One land per turn and natural draw
steps only, without mulligan selection effects on later draws or color tests.
A probability of missing a land is not a policy score or a recommendation.
"""
import argparse
import csv
from fractions import Fraction
from math import comb
from pathlib import Path

from trial import read_trial, require


def hit_probability(remaining, lands_remaining, in_hand, turn, skips_first):
    """Chance of making the land drop by turn, spending all prior drops."""
    require(0 <= lands_remaining <= remaining and 0 <= in_hand <= 7, "invalid land count")
    require(1 <= turn <= min(7, remaining), "invalid horizon")
    draws = turn - int(skips_first)
    missing = max(turn - in_hand, 0)
    ways = sum(comb(lands_remaining, hits) * comb(remaining - lands_remaining, draws - hits)
               for hits in range(missing, draws + 1))
    return Fraction(ways, comb(remaining, draws))


def project(header, record):
    if "Mulligan" not in record["offer_kinds"]:
        return None
    actor = record["actor"]
    chosen = record["offer_kinds"][record["chosen_index"]]
    require(chosen in ("Keep", "Mulligan"), "unrecognized opening action")
    review = record["review"]
    require("position" in review, "requires NP_SIM_REVIEW_POSITION=1")
    players = review["position"]["players"]
    require(all(not p["hand"] for p in players if p["seat"] != actor), "foreign hand")
    me, = [p for p in players if p["seat"] == actor]
    counts, = [p for p in review["players"] if p["seat"] == actor]
    require(len(me["hand"]) == counts["hand"] == 7 and 7 <= counts["library"] <= 92,
            "expected full standard opener")
    require(all(c["types"] and not c["face_down"] for c in me["hand"]), "unknown card type")
    lands = sum("land" in c["types"] for c in me["hand"])
    seats = len(header["policies"])
    require(len(players) == seats and len(review["players"]) == seats, "seat count mismatch")
    return dict(index=record["index"], actor=actor, seats=seats, action=chosen,
                first=header["first"] == actor, lands=lands, remaining=counts["library"])


def evaluate(positions, counts, *, free=None, first_draws=None):
    """Price a keep before the choice, using the hand with no bottoming yet.

    For paid redraws, keep the land estimate conditional on retaining those
    lands. If the hand cannot retain every land, use the maximum retainable.
    """
    taken = {}
    for p in positions:
        if p is None:
            continue
        actor = p["actor"]
        redraws = taken.get(actor, 0)
        require(redraws is not None, "decision after keep")
        multiplayer = p["seats"] > 2
        allowance = int(multiplayer) if free is None else free
        require(allowance >= 0, "invalid free redraw count")
        skip = p["first"] and not (multiplayer or first_draws)
        bottom = max(redraws - allowance, 0)
        require(bottom <= 7, "too many redraws")
        keep_lands = min(p["lands"], 7 - bottom)
        for count in counts:
            measures = {}
            for turn in (2, 3, 4):
                chance = hit_probability(p["remaining"], count - p["lands"], keep_lands, turn, skip)
                measures["land_by_turn_" + str(turn)] = round(float(chance), 6)
            yield dict(**p, redraws_taken=redraws, next_redraw_free=redraws < allowance,
                       bottom_if_kept=bottom, skips_first_draw=bool(skip), assumed_lands=count,
                       **measures)
        taken[actor] = redraws + 1 if p["action"] == "Mulligan" else None


def audit(folder, output, counts):
    rows = []
    for path in sorted(folder.glob("*.jsonl")):
        trial = read_trial(path, project)
        for row in evaluate(trial.rows, counts):
            rows.append(dict(trace=path.stem, **row))
    require(rows, "no opening choices")
    with output.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--assumed-lands", type=int, nargs="+", default=[32, 36, 40])
    args = parser.parse_args()
    print(audit(args.folder, args.output, args.assumed_lands), "opening scenarios")
