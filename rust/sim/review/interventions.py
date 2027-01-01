"""Offline comparison of a single decision and the resulting continuation.

Only the requested decision uses the challenger. The original preset resumes
immediately afterwards. Never train from these outcomes as if they were
available to the actor. Same seed is not a randomized experiment and separate
interventions in a single game are correlated. Use only local private trials.
"""
import argparse
import csv
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


def group(reader):
    groups = defaultdict(dict)
    for r in reader:
        key = r["game"]
        if not re.fullmatch(r"[ab]\d{2,8}", key):
            raise ValueError("expected paired trial ID")
        index = int(r["index"])
        seat = int(r["actor"])
        if index < 0 or seat not in range(4) or index in groups[key]:
            raise ValueError("invalid seat, duplicate or negative decision")
        groups[key][index] = (seat, r["category"])
    if not groups:
        raise ValueError("empty probe plan")
    return groups


def grade(row, probe, outcome, decisions):
    if row["index"] != probe["index"] or row["actor"] != probe["actor"]:
        raise ValueError("incorrect fork point")
    changed = row["command"] != probe["command"]
    if changed != probe["changed"]:
        raise ValueError("inconsistent intervention status")
    if not changed:
        if probe["outcome"] != outcome or probe["decisions"] != decisions:
            raise ValueError("unmodified play diverged")
        return "unchanged"
    if probe["stop"] != "terminal":
        return "incomplete"
    own = {"winner": row["actor"]}
    if outcome == probe["outcome"]:
        return "same_outcome"
    if outcome == own:
        return "lost_win"
    return "gained_win" if probe["outcome"] == own else "other_outcome_changed"


def run(binary, pack, root, candidate, groups, output):
    output.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(binary.read_bytes()).hexdigest()
    results = []
    for game, wanted in sorted(groups.items()):
        source = root / (game + ".jsonl")
        with source.open("rb") as f:
            relevant = {}
            for line in f:
                row = json.loads(line)
                if row.get("index") in wanted:
                    relevant[row["index"]] = row
        if row["type"] != "result" or row["stop"] != "terminal" or not row["replay_verified"]:
            raise ValueError("incomplete baseline")
        for offset in range(0, len(wanted), 256):
            indices = sorted(wanted)[offset:offset + 256]
            command = [str(binary.resolve()), "probe", str(pack), str(source), candidate,
                       *map(str, indices)]
            cache = output / f"{game}-{offset}.json"
            receipt = dict(binary=fingerprint,
                           pack=hashlib.sha256(pack.read_bytes()).hexdigest(),
                           source=hashlib.sha256(source.read_bytes()).hexdigest(),
                           indices=indices, candidate=candidate)
            if cache.exists():
                saved = json.loads(cache.read_text(encoding="utf8"))
                if receipt != saved["receipt"]:
                    raise ValueError("stale comparison cache, use a fresh output")
                data = saved["data"]
            else:
                p = subprocess.run(command, capture_output=True)
                if p.returncode:
                    raise ValueError(f"{game}: {p.stderr.decode(errors='replace')[:280]}")
                data = json.loads(p.stdout)
                tmp = cache.with_suffix(".part")
                tmp.write_text(json.dumps(dict(receipt=receipt, data=data)), encoding="utf8")
                tmp.replace(cache)
            if (data["original_outcome"] != row["outcome"] or data["original_decisions"] != row["decisions"]
                    or data["candidate"] != candidate or [b["index"] for b in data["probes"]] != indices):
                raise ValueError("wrong probe input or response")
            for fork in data["probes"]:
                index = fork["index"]
                original = relevant[index]
                seat, category = wanted[index]
                if seat != original["actor"]:
                    raise ValueError("wrong actor in probe plan")
                trace = fork["trace"]
                pick = trace["offers"][trace["chosen_index"]]
                if pick["status"] != "chosen" or (original["offer_ids"][trace["chosen_index"]]
                                                  != fork["command"]["offer_id"]):
                    raise ValueError("unissued alternative")
                results.append(dict(game=game, index=index, seat=seat, category=category,
                                    evaluation=grade(original, fork, row["outcome"], row["decisions"]),
                                    reason=pick["reason"], original=original["offer_kinds"][original["chosen_index"]],
                                    alternative=original["offer_kinds"][trace["chosen_index"]],
                                    length_change=fork["decisions"] - row["decisions"]))
    if not results:
        raise ValueError("no results")
    with (output / "decisions.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    categories = defaultdict(Counter)
    for r in results:
        categories[r["category"]][r["evaluation"]] += 1
    report = dict(games=len(groups), interventions=len(results), by_category=categories,
                  distinct_wins_recovered=len({(r["game"], r["seat"]) for r in results
                                               if r["evaluation"] == "gained_win"}),
                  warning="Different probes in one game are correlated. No additive win-rate claim.")
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("binary", "pack", "traces", "plan", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--candidate", default="bounded-strategy-v8")
    args = parser.parse_args()
    with args.plan.open(encoding="utf-8-sig", newline="") as stream:
        jobs = group(csv.DictReader(stream))
    print(json.dumps(run(args.binary, args.pack, args.traces, args.candidate, jobs, args.output)))
