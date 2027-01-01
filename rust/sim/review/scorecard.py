"""Build a private, offline scorecard from a validated local decision audit."""
import argparse
import csv
import json
import re
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def key(row):
    if not re.fullmatch(r"[ab]\d{2,8}", row["game"]):
        raise ValueError("invalid trial key")
    return row["game"], int(row["index"])


def bundle(ledger, comparisons, policy, focus, challenger="alternative"):
    interventions = {}
    for row in read(comparisons):
        k = key(row)
        if k in interventions:
            raise ValueError("duplicate intervention")
        interventions[k] = row
    identities, seen, cases = {}, set(), []
    for row in read(ledger):
        if row["policy"] != policy or row["lost"] != "True":
            continue
        loss = row["candidate_loss"] == "True"
        slot = int(row["input_slot"])
        if not loss and slot != focus:
            continue
        k = key(row)
        if k in seen:
            raise ValueError("duplicated command")
        seen.add(k)
        if identities.setdefault(slot, row["seat_alias"]) != row["seat_alias"]:
            raise ValueError("deck alias changed within a schedule")
        intervention = interventions.get(k)
        if intervention and (intervention["seat"] != row["actor"]
                             or intervention["original"] != row["selected"]):
            raise ValueError("different decision and intervention")
        cases.append([k[0], k[1], slot, int(row["actor"]), loss, int(row["turn"]), row["step"],
                      row["selected"], row["source"], row["score"], row["reason"], row["evidence"],
                      row["flags"], row["policy_reason"], int(row["policy_score"]),
                      intervention["evaluation"] if intervention else "",
                      intervention["alternative"] if intervention else "",
                      intervention["reason"] if intervention else "",
                      intervention.get("incumbent_offer_under_challenger", "") if intervention else "",
                      intervention.get("challenger_points", "") if intervention else "",
                      intervention.get("original_targets", "") if intervention else "",
                      intervention.get("alternative_name", "") if intervention else "",
                      intervention.get("alternate_targets", "") if intervention else ""])
    if not cases or focus not in identities:
        raise ValueError("no records for this cohort")
    return dict(focus=focus, aliases=identities, rows=cases, policy=policy, challenger=challenger)


def render(data):
    # Never interpolate untrusted card names as markup or executable script.
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    return Path(__file__).with_name("scorecard.html").read_text(encoding="utf8").replace(
        "__PRIVATE_DATA__", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("comparisons", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--focus", type=int, default=2)
    parser.add_argument("--policy", default="bounded-combat-v7")
    parser.add_argument("--challenger", default="alternative")
    args = parser.parse_args()
    page = render(bundle(args.ledger, args.comparisons, args.policy, args.focus, args.challenger))
    with args.output.open("x", encoding="utf8") as dst:
        dst.write(page)
