"""Rescore every incumbent command from exactly its own pre-decision position.

Reads authenticated local v2 replays. A different proposal runs one real
intervention with the original strategy resuming on the next decision. Never
use later outcomes to choose a proposal or as a seat-visible training input.
"""
import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from interventions import grade
from trial import read_trial


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def command_fields(_header, row):
    return {k: row[k] for k in ["index", "actor", "command", "offer_ids", "offer_kinds", "policy"]}


def validate(trial, result, incumbent, challenger):
    if (result["candidate"] != challenger or result["incumbent"] != incumbent
            or result["catalog"] != trial.header["catalog"]
            or result["original_outcome"] != trial.result["outcome"]
            or result["original_decisions"] != len(trial.rows)):
        raise ValueError("replay identity mismatch")
    original = {r["index"]: r for r in trial.rows if r["policy"] == incumbent}
    indexes = [r["index"] for r in result["ratings"]]
    if indexes != list(original):
        raise ValueError("missing or out-of-order assessments")
    changes = {r["index"]: r for r in result["probes"]}
    if (len(changes) != len(result["probes"])
            or set(changes) != {r["index"] for r in result["ratings"] if r["changed"]}):
        raise ValueError("missing or duplicated intervention")
    for r in result["ratings"]:
        i = r["index"]
        old = original[i]
        action = old["command"]["offer_id"]
        if (r["actor"] != old["actor"] or old["offer_ids"].index(action) != r["incumbent_offer"]
                or type(r["candidate_offer"]) is not int
                or not 0 <= r["candidate_offer"] < len(old["offer_ids"])):
            raise ValueError("actor or choice index mismatch")
        if i not in changes:
            if r["incumbent_offer"] != r["candidate_offer"] or r["incumbent_score"] != r["candidate_score"]:
                raise ValueError("different ranking for identical pick")
            continue
        branch = changes[i]
        cmd = branch["command"]
        if (cmd["offer_id"] != old["offer_ids"][r["candidate_offer"]]
                or any(cmd[k] != old["command"][k] for k in ("pilot", "expected_revision", "decision_id"))
                or not branch["changed"]):
            raise ValueError("changed command does not match issued decision")
    return changes


def build(binary, pack, folder, ledger, out, incumbent, challenger):
    out.mkdir(parents=True, exist_ok=True)
    identity = dict(binary=sha(binary), pack=sha(pack), ledger=sha(ledger),
                    incumbent=incumbent, challenger=challenger)
    path = out / "identity.json"
    if path.exists() and json.loads(path.read_text()) != identity:
        raise ValueError("changed experiment inputs")
    if not path.exists():
        if any(out.iterdir()):
            raise ValueError("use an empty output folder")
        path.write_text(json.dumps(identity, indent=2))

    selected = defaultdict(dict)
    with ledger.open(encoding="utf-8-sig") as src:
        for r in csv.DictReader(src):
            if r["policy"] != incumbent or r["lost"] != "True":
                continue
            game = r["game"]
            if not (len(game) >= 3 and game[0] in "ab" and game[1:].isdigit()):
                raise ValueError("invalid game name")
            index = int(r["index"])
            if index in selected[game]:
                raise ValueError("duplicate command in ledger")
            selected[game][index] = r
    if not selected:
        raise ValueError("empty decision cohort")
    combined = []
    order = sorted(selected, key=lambda g: (
        next(iter(selected[g].values()))["candidate_loss"] != "True", g))
    for game in order:
        source = folder / (game + ".jsonl")
        trial = read_trial(source, command_fields)
        cache = out / (game + ".json")
        if cache.exists():
            saved = json.loads(cache.read_text())
            if saved["trace"] != trial.digest:
                raise ValueError("source trace changed")
            result = saved["result"]
        else:
            cmd = [str(binary.resolve()), "probe", str(pack), str(source),
                   challenger, "--against", incumbent]
            run = subprocess.run(cmd, capture_output=True)
            if run.returncode:
                raise ValueError(f"{game} failed: {run.stderr.decode(errors='replace')[:200]}")
            result = json.loads(run.stdout)
        changes = validate(trial, result, incumbent, challenger)
        if not cache.exists():
            if sha(binary) != identity["binary"] or sha(pack) != identity["pack"]:
                raise ValueError("binary or catalog changed")
            temp = cache.with_suffix(".partial")
            temp.write_text(json.dumps(dict(trace=trial.digest, result=result)), encoding="utf8")
            temp.replace(cache)
        rows = selected[game]
        expected = {r["index"] for r in trial.rows if r["policy"] == incumbent
                    and trial.result["outcome"] != {"winner": r["actor"]}}
        if rows.keys() != expected:
            raise ValueError("lost seat cohort does not match the game result")
        for rating in result["ratings"]:
            i = rating["index"]
            if i not in rows:
                continue
            r = rows[i]
            actual = trial.rows[i]
            chosen = actual["offer_kinds"][rating["incumbent_offer"]]
            if (chosen != r["selected"] or int(r["actor"]) != actual["actor"]
                    or int(r["decision_id"]) != actual["command"]["decision_id"]):
                raise ValueError("ledger command mismatch")
            value = "unchanged"
            if i in changes:
                value = grade(actual, changes[i], trial.result["outcome"], len(trial.rows))
            combined.append(dict(game=game, index=i, seat=rating["actor"],
                                 category=r["reason"], evaluation=value,
                                 reason=rating["reason"], original=chosen,
                                 alternative=actual["offer_kinds"][rating["candidate_offer"]],
                                 candidate_loss=r["candidate_loss"], slot=int(r["input_slot"]),
                                 incumbent_offer_under_challenger=rating["incumbent_score"],
                                 challenger_points=rating["candidate_score"], local_grade=r["score"],
                                 handoff="single-decision intervention" if i in changes
                                 else "identical command"))
        print(game, len(rows), len(changes), flush=True)
    with (out / "decisions.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(combined[0]))
        w.writeheader()
        w.writerows(combined)

    def summarize(group):
        recovered = [r for r in group if r["evaluation"] == "gained_win"]
        return dict(games=len({r["game"] for r in group}), commands=len(group),
                    compared=Counter(r["evaluation"] for r in group),
                    recovered_seats=len({(r["game"], r["seat"]) for r in recovered}),
                    recovered_games=len({r["game"] for r in recovered}),
                    interventions_by_action=Counter(r["original"] for r in group
                                                    if r["evaluation"] != "unchanged"),
                    recovered_by_action=Counter(r["original"] for r in recovered))

    summary = dict(all_losing_seats=summarize(combined),
                   games_lost=summarize([r for r in combined if r["candidate_loss"] == "True"]),
                   by_input_slot={k: summarize([r for r in combined if r["slot"] == k]) for k in range(4)})
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["binary", "pack", "folder", "ledger", "out"]:
        parser.add_argument(name, type=Path)
    parser.add_argument("--incumbent", default="bounded-combat-v7")
    parser.add_argument("--challenger", default="bounded-strategy-v8")
    print(json.dumps(build(**vars(parser.parse_args()))))
