"""Join one-move comparisons to the exact pre-move, actor-visible board.

Only show known card names. Never infer unknowns from printed decklists,
the replay's eventual outcome or the identity of a later zone incarnation.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path
from trial import require


def address(value):
    return str(value["id"]) + ":" + str(value["incarnation"])


def choices(record, command):
    context = record["review"]
    who = record["actor"]
    offer = next(o for o in context["offers"] if o["id"] == command["offer_id"])
    require(command["pilot"] == who and command["decision_id"] == record["decision_id"]
            and command["expected_revision"] == record["revision"], "wrong review decision")
    position = context["position"]
    cards = {}
    for player in position["players"]:
        require(player["seat"] == who or not player["hand"], "unexpected foreign hand")
        for zone in ("hand", "command", "battlefield", "graveyard", "exile", "known_library_top"):
            for card in player[zone]:
                if card["name"] and not card.get("face_down"):
                    cards[address(card["object"])] = card["name"]
    stack = {item["id"]:item["name"] for item in position["stack"]}
    seen = set()
    for slot in command["selection"]["choices"]:
        require(slot["slot"] not in seen, "duplicated slot")
        seen.add(slot["slot"])
    by_slot = {s["slot"]:s["values"] for s in command["selection"]["choices"]}
    lines = []
    for s in offer["slots"]:
        for value in by_slot.get(s["id"], ()):
            if value["kind"] != "target":
                continue
            target = value["target"]
            if target["kind"] == "object":
                text = cards.get(address(target["object"]), "unknown object")
            elif target["kind"] == "player":
                text = "seat " + str(target["seat"])
            elif target["kind"] == "stack":
                text = stack.get(target["stack"]) or "stack object"
            else:
                continue
            require(any(v["value"] == value for v in s["options"]), "unissued target")
            lines.append(cards.get(s["id"], offer["source_name"] or s["id"]) + " → " + text)
    if not lines and offer["action"]["kind"] in ("declare_attackers", "declare_blockers"):
        lines.append("no assignments")
    return dict(source=offer["source_name"] or "", targets=lines)


def enrich(positions: Path, cache: Path, output: Path):
    with (cache / "decisions.csv").open(encoding="utf8", newline="") as src:
        rows = list(csv.DictReader(src))
    active = defaultdict(dict)
    for row in rows:
        row.update(issued_name="", original_targets="", alternate_targets="", alternative_name="")
        key = row["game"]
        require(key[0] in "ab" and key[1:].isdigit(), "bad game key")
        if row["evaluation"] != "unchanged":
            active[key][int(row["index"])] = row
    for game, pending in active.items():
        result = json.loads((cache / f"{game}.json").read_text(encoding="utf8"))["result"]
        probes = {r["index"]:r for r in result["probes"]}
        with (positions / f"{game}.jsonl").open("rb") as src:
            head = json.loads(next(src))
            require(head["catalog"] == result["catalog"], "different catalog")
            for index, raw in enumerate(src):
                if index not in pending:
                    continue
                r = json.loads(raw)
                row = pending.pop(index)
                require(r["index"] == index and r["actor"] == int(row["seat"]), "wrong actor or index")
                original = choices(r, r["command"])
                alternative = choices(r, probes[index]["command"])
                row.update(issued_name=original["source"], original_targets=" · ".join(original["targets"]),
                           alternate_targets=" · ".join(alternative["targets"]),
                           alternative_name=alternative["source"])
        require(not pending, "missing actor context")
    with output.open("x", encoding="utf8", newline="") as dst:
        w = csv.DictWriter(dst, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(output, len(rows))


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("positions", "cache", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    enrich(**vars(args))
