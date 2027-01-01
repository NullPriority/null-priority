"""Read a complete np-sim trial. Structural checks cannot independently replay it."""

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path


ACTIONS = {
    "Keep", "Mulligan", "PlayLand", "Cast", "Pass", "Activate", "UndoMana",
    "Choose", "Concede", "DeclareAttackers", "DeclareBlockers",
    "AssignCombatDamage", "CommanderZone", "ChooseTriggerTargets",
}
POLICIES = {
    "bounded-aggro-v1", "bounded-aggro-v1.1", "bounded-tactics-v2",
    "bounded-tactics-v3", "bounded-context-v4", "bounded-continuations-v5",
    "bounded-combinations-v6", "bounded-combat-v7", "bounded-strategy-v8", "bounded-pressure-v9", "bounded-initiative-v10", "bounded-tempo-v11", "bounded-defense-v12", "bounded-adaptive-v13", "bounded-threat-v14", "bounded-curve-v15", "bounded-development-v16", "bounded-resources-v17", "bounded-commanders-v18", "bounded-match-v19", "bounded-colors-v20", "bounded-curve-colors-v21", "bounded-equipment-v22",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def integer(n, low=0, high=2**64 - 1):
    return type(n) is int and low <= n <= high


def label(s):
    return isinstance(s, str) and s.isprintable() and bool(s.strip())


def vector(items, count):
    return isinstance(items, list) and len(items) == count


def scores(items, count, bound=3.41e38):
    return vector(items, count) and all(
        type(x) in (int, float) and abs(x) <= bound for x in items
    )


def unique_fields(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "duplicate JSON field")
    return row


def reject_number(_):
    raise ValueError("invalid JSON number")


def validate_header(h):
    require(h["type"] == "trial" and integer(h["format"], 1, 2), "unsupported trial")
    policies = h["policies"]
    require(isinstance(policies, list) and 2 <= len(policies) <= 6, "seat count")
    n = len(policies)
    require(all(p in POLICIES for p in policies), "unknown policy")
    require(vector(h["decks"], n) and all(map(label, h["decks"])), "deck roster")
    require(integer(h["first"], 0, n - 1) and integer(h["seed"]), "seat or seed")
    require(integer(h["budget"], 1, 100_000), "budget")
    require(label(h["catalog"]) and integer(h["schema"], 1), "catalog")
    require(all(integer(h[k], h["format"], h["format"]) for k in ("observation", "actions")),
            "unsupported input versions")
    if h["format"] == 2:
        require(h["evaluation"] == "actor-coach-v1" and h["evaluation_role"] == "shadow"
                and h["privacy"] == "private_actor_commands", "unsupported coach or privacy")
    else:
        require(h["evaluation"] == "cpu-reference-v1 (shadow only)", "legacy evaluator")


def validate_policy(trace, chosen, count):
    require(integer(trace["version"], 1, 1) and integer(trace["quote_calls"]),
            "policy trace metadata")
    offers = trace["offers"]
    require(vector(offers, count) and integer(trace["chosen_index"], chosen, chosen),
            "policy and command differ")
    ranked = []
    for i, row in enumerate(offers):
        require(integer(row["index"], i, i) and label(row["reason"]), "policy offer")
        if row["status"] == "excluded":
            require(row["rank"] is None and row["score"] is None and row["tie_break"] is None,
                    "excluded offer ranked")
            continue
        require(integer(row["score"], -(2**31), 2**31 - 1) and integer(row["tie_break"])
                and integer(row["rank"], 0, count - 1), "policy score or rank")
        if (terms := row.get("priority")) is not None:
            costs = ("mana_penalty", "objects_penalty", "source_penalty")
            require(all(integer(terms[k], -(2**31), 2**31 - 1)
                        for k in ("base", "benefit", "total", *costs)), "policy terms")
            price = min(sum(terms[k] for k in costs), 2**31 - 1)
            require(terms["total"] == row["score"] == terms["base"] + terms["benefit"] - price
                    and terms["reason"] == row["reason"], "policy total mismatch")
        ranked.append(i)
    ranked.sort(key=lambda i: (offers[i]["score"], offers[i]["tie_break"]), reverse=True)
    require(chosen in ranked, "excluded offer selected")
    position = ranked.index(chosen)
    for rank, i in enumerate(ranked):
        expected = "unselectable" if rank < position else "chosen" if i == chosen else "untried"
        require(offers[i]["rank"] == rank and offers[i]["status"] == expected,
                "inconsistent policy rank or selection")
    require(isinstance(trace["details"], list), "policy details")
    for d in trace["details"]:
        require(label(d["stage"]) and label(d["reason"]) and integer(d["candidate"])
                and integer(d["score"], -(2**63), 2**63 - 1) and type(d["selected"]) is bool
                and (d.get("slot") is None or integer(d["slot"])), "subdecision")


def total(row):
    terms = row["terms"]
    require(isinstance(terms, list) and all(
        label(t["reason"]) and integer(t["points"], -(2**31), 2**31 - 1) for t in terms
    ), "coach terms")
    return sum(t["points"] for t in terms)


def validate_shadow(shadow, logits, values):
    require(shadow["version"] == "actor-coach-v1"
            and scores(shadow["logits"], len(logits)) and shadow["logits"] == logits
            and scores(shadow["seat_values"], len(values), 1) and shadow["seat_values"] == values,
            "inconsistent coach scores")
    require(vector(shadow["offers"], len(logits)) and vector(shadow["seats"], len(values)),
            "coach dimensions")
    for i, offer in enumerate(shadow["offers"]):
        require(integer(offer["index"], i, i) and type(offer["logit"]) in (int, float)
                and offer["logit"] == logits[i] == total(offer), "coach offer mismatch")
    for i, seat in enumerate(shadow["seats"]):
        points = total(seat)
        require(integer(seat["relative_index"], i, i) and type(seat["eliminated"]) is bool
                and type(seat["points"]) is int and points == seat["points"]
                and type(seat["value"]) in (int, float) and seat["value"] == values[i],
                "coach seat mismatch")
        expected = -1.0 if seat["eliminated"] else points / (100 + abs(points))
        require(math.isclose(expected, values[i], rel_tol=1e-6), "coach value mismatch")


def validate_context(r, n, choices):
    context = r["review"]
    seats = context["seats_actor_first"]
    require(vector(seats, n) and all(integer(s, 0, n - 1) for s in seats)
            and seats[0] == r["actor"] and len(set(seats)) == n, "relative seats")
    require(vector(context["players"], n)
            and sorted(p["seat"] for p in context["players"]) == list(range(n)), "players")
    require(vector(context["offers"], len(r["offer_ids"])), "review dimensions")
    selections = {c["slot"]: c["values"] for c in choices}
    require(len(selections) == len(choices), "duplicate choice slot")
    for i, offer in enumerate(context["offers"]):
        require(integer(offer["id"]) and offer["id"] == r["offer_ids"][i]
                and offer["action"]["kind"].replace("_", "") == r["offer_kinds"][i].lower(),
                "review offer mismatch")
        for slot in offer["slots"]:
            expected = selections.get(slot["id"], []) if i == r["chosen_index"] else []
            require([v["value"] for v in slot["selected"]] == expected, "review slot mismatch")
    slots = context["offers"][r["chosen_index"]]["slots"]
    slot_ids = {s["id"] for s in slots}
    require(len(slot_ids) == len(slots) and selections.keys() <= slot_ids, "unissued selection")
    seen = set()
    for detail in r["policy_trace"]["details"]:
        i, j = detail.get("slot"), detail["candidate"]
        require(integer(i, 0, len(slots) - 1), "unissued scored slot")
        slot = slots[i]
        require(integer(j, 0, len(slot["options"]) - 1), "unissued scored option")
        key = (detail["stage"], i, j)
        require(key not in seen, "duplicate scored option")
        seen.add(key)
        selected = slot["options"][j]["value"] in selections.get(slot["id"], [])
        require(detail["selected"] == selected, "scored choice disagrees with command")


def validate_decision(h, r, index, revision):
    n = len(h["policies"])
    require(r["type"] == "decision" and integer(r["index"], index, index), "decision sequence")
    require(integer(r["actor"], 0, n - 1) and integer(r["decision_id"]), "actor or decision")
    require(integer(r["revision"], revision, revision)
            and integer(r["after"], revision + 1, revision + 1), "revision sequence")
    require(integer(r["events"]) and integer(r["turn"]) and label(r["step"]), "event metadata")
    kinds = r["offer_kinds"]
    require(isinstance(kinds, list) and kinds and all(k in ACTIONS for k in kinds), "offers")
    count = len(kinds)
    chosen = r["chosen_index"]
    require(integer(chosen, 0, count - 1), "chosen offer")
    c = r["command"]
    for key, field in (("pilot", "actor"), ("expected_revision", "revision"),
                       ("decision_id", "decision_id")):
        require(integer(c[key]) and c[key] == r[field], "command linkage")
    require(integer(c["offer_id"], 0, 2**32 - 1), "command offer")
    choices = c["selection"]["choices"]
    require(isinstance(choices, list) and all(
        label(slot["slot"]) and isinstance(slot["values"], list) for slot in choices
    ), "selection")
    logits, values = r["shadow_logits"], r["shadow_values_actor_first"]
    require(scores(logits, count) and scores(values, n, 1), "invalid shadow evaluation")
    if h["format"] == 2:
        ids = r["offer_ids"]
        require(vector(ids, count) and all(integer(i, 0, 2**32 - 1) for i in ids)
                and len(set(ids)) == count and ids[chosen] == c["offer_id"], "issued offers")
        require(r["policy"] == h["policies"][r["actor"]] and r["replay_verified"] is True,
                "policy or replay")
        validate_policy(r["policy_trace"], chosen, count)
        validate_shadow(r["shadow"], logits, values)
        if "review" in r:
            validate_context(r, n, choices)
    # v1 omits offer_ids. An offer ID need not equal its positional index.


def validate_result(h, row, count):
    require(row["type"] == "result" and integer(row["decisions"], count, count)
            and row["replay_verified"] is True, "missing decisions or replay")
    out = row["outcome"]
    if row["stop"] == "budget":
        require(count == h["budget"] and out is None, "invalid budget stop")
    else:
        valid = out == "draw" or (
            isinstance(out, dict) and set(out) == {"winner"}
            and integer(out["winner"], 0, len(h["policies"]) - 1)
        )
        require(row["stop"] == "terminal" and valid, "invalid terminal outcome")


@dataclass
class Trial:
    digest: str
    header: dict
    rows: list[dict]
    result: dict
    inspection: dict | None


def read_trial(path: Path, project, inspect=None) -> Trial:
    """Do not expose any projection until the complete trial is validated."""
    header = result = inspection = None
    rows = []
    seen = set()
    revision = 0
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for line, raw in enumerate(stream, 1):
            digest.update(raw)
            try:
                row = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_number)
                require(isinstance(row, dict) and result is None, "unexpected record after result")
                if header is None:
                    validate_header(row)
                    header = row
                elif row["type"] == "result":
                    validate_result(header, row, len(rows))
                    result = row
                else:
                    require(len(rows) < header["budget"], "decision budget exceeded")
                    validate_decision(header, row, len(rows), revision)
                    require(row["decision_id"] not in seen, "reused decision")
                    seen.add(row["decision_id"])
                    revision = row["after"]
                    if inspect == len(rows):
                        inspection = row
                    rows.append(project(header, row))
            except (KeyError, TypeError, IndexError, OverflowError,
                    AttributeError, RecursionError) as exc:
                raise ValueError(f"line {line} has a malformed record") from exc
            except ValueError as exc:
                raise ValueError(f"line {line} failed validation ({exc})") from exc
    require(header is not None and result is not None, "incomplete trace")
    require(inspect is None or inspection is not None, "unknown decision index")
    return Trial(digest.hexdigest(), header, rows, result, inspection)
