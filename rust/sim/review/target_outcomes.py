"""Private target alternatives for the same accepted command.

An outcome is conditional on this exact subsequent play. Do not label an
action as correct solely from a win under one shuffle.
"""
from collections import Counter
import argparse
import csv
import json
from pathlib import Path

from trial import require


def title(option):
    v = option["value"]["target"]
    if v["kind"] == "player":
        return f'seat {v["seat"]}'
    return option.get("name") or v["kind"]


def outcome(record, branch, winner):
    stop = branch["stop"]
    require(stop in ("rejected", "fault", "budget", "terminal"), "bad stop")
    after = branch.get("outcome")
    if stop == "terminal":
        require(after is not None, "missing outcome")
        if after == winner:
            result = "same_winner"
        elif after == {"winner": record["actor"]}:
            result = "gained_win"
        elif winner == {"winner": record["actor"]}:
            result = "lost_win"
        else:
            result = "other_winner"
    else:
        result = stop
    return result


def attacks(record, probe, game, winner, offer):
    """Rebuild all single-attacker alternatives from the actual actor decision."""
    require(record["offer_kinds"][record["chosen_index"]] == "DeclareAttackers",
            "not an attack declaration")
    submitted = record["command"]["selection"]["choices"]
    slots = {s["id"]: s for s in offer["slots"]}
    require(len(slots) == len(offer["slots"]), "duplicate attacker")
    expected = []
    chosen = []
    for key, slot in slots.items():
        options = [v["value"] for v in slot["options"]]
        require(slot["max"] == 1 and slot["min"] in (0, 1)
                and options and all(o["kind"] == "target" and o["target"]["kind"] == "player"
                                    for o in options), "unexpected attack slot")
        if not slot["min"]:
            options.append(None)
        original = None
        if slot["selected"]:
            one, = slot["selected"]
            original = one["value"]
            chosen.append(dict(slot=key, values=[original]))
        require(original in options, "unissued declaration")
        for value in options:
            if value != original:
                expected.append({"slot": key, "from": original, "to": value})
    require(submitted == chosen and probe["changes"] == expected, "attack changes do not match command")
    require([b["candidate"] for b in probe["branches"]] == list(range(len(expected))),
            "missing or repeated attack branch")
    players = record["review"].get("position", {}).get("players", [])
    units = {str(c["object"]["id"]) + ":" + str(c["object"]["incarnation"]): c
             for p in players if p["seat"] == record["actor"] for c in p["battlefield"]}
    for i, (change, branch) in enumerate(zip(expected, probe["branches"])):
        source = units.get(change["slot"], {})
        old, new = change["from"], change["to"]
        kind = "hold" if new is None else "join" if old is None else "redirect"
        yield dict(game=game, index=probe["index"], actor=record["actor"], step=record["step"],
                   card=source.get("name") or change["slot"], original=title({"value": old}) if old else "hold",
                   option=i, alternative=title({"value": new}) if new else "hold", kind=kind,
                   controller=record["actor"], power=source.get("power"), toughness=source.get("toughness"),
                   result=outcome(record, branch, winner), decisions=branch.get("decisions"),
                   reason=branch.get("reason"))


def align(record, probe, game, winner):
    require(probe["actor"] == record["actor"] and probe["index"] == record["index"]
            and probe["offer_id"] == record["command"]["offer_id"], "wrong decision")
    offer = record["review"]["offers"][record["chosen_index"]]
    if probe.get("kind") == "one_attacker":
        yield from attacks(record, probe, game, winner, offer)
        return
    slot, = [s for s in offer["slots"] if s["id"] == probe["slot"]]
    opts = slot["options"]
    original = probe["original"]
    require(probe["size"] == len(opts) and 0 <= original < len(opts), "wrong domain size")
    chosen, = slot["selected"]
    require(chosen["value"] == opts[original]["value"], "wrong original")
    require([r["candidate"] for r in probe["branches"]] == [i for i in range(len(opts)) if i != original],
            "missing or repeated branch")
    for branch in probe["branches"]:
        i = branch["candidate"]
        option = opts[i]
        target = option["value"]["target"]
        result = outcome(record, branch, winner)
        yield dict(game=game, index=probe["index"], actor=record["actor"],
                   step=record["step"], card=offer["source_name"], original=title(chosen),
                   option=i, alternative=title(option), kind=target["kind"],
                   controller=option.get("controller", target.get("seat")),
                   power=option.get("power"), toughness=option.get("toughness"),
                   result=result, decisions=branch.get("decisions"), reason=branch.get("reason"))


def collect(traces, probes, out):
    changes = []
    seen = set()
    for p in sorted(probes.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf8"))
        if data.get("type") != "target_comparisons":
            continue
        pending = {d["index"]: d for d in data["decisions"]}
        require(len(pending) == len(data["decisions"]), "duplicate probe")
        with (traces / (p.stem + ".jsonl")).open("rb") as f:
            h = json.loads(next(f))
            require(h["catalog"] == data["catalog"], "wrong pack")
            for index, line in enumerate(f):
                if index not in pending:
                    continue
                seen.add((p.stem, index))
                changes.extend(align(json.loads(line), pending.pop(index), p.stem, data["original_outcome"]))
            end = json.loads(line)
            require(not pending and end["type"] == "result" and end["replay_verified"]
                    and end["outcome"] == data["original_outcome"]
                    and end["decisions"] == data["original_decisions"] == index, "invalid source")
    require(changes, "empty probe set")
    with out.open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(changes[0]))
        w.writeheader()
        w.writerows(changes)
    wins = [r for r in changes if r["result"] == "gained_win"]
    return dict(played=len(seen), alternatives=len(changes), outcomes=Counter(r["result"] for r in changes),
                changed_to_win=len({(r["game"], r["index"]) for r in wins}),
                games_with_win=len({r["game"] for r in wins}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("traces", "probes", "out"):
        p.add_argument(key, type=Path)
    print(json.dumps(collect(**vars(p.parse_args()))))
