"""Versioned Commander practice positions built exclusively through legal actions."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from quorune.deck import DeckDefinition, DeckEntry

from .store import StoreConflict

TOPICS = {
    "types": "Permanent types",
    "keywords": "Flying and vigilance",
    "strike": "First strike and deathtouch",
    "counters": "Mana and counters",
    "attachments": "Equipment and Auras",
    "copy": "Survive the next attack",
    "response": "Let them commit first",
}
RECIPES = {f"academy-{key}-v1": key for key in TOPICS}
_COMMANDER = "Kenrith, the Returned King"


@lru_cache(maxsize=1)
def _positions():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def position(topic: str):
    plan = _positions()[topic]
    decks = tuple(DeckDefinition(
        "Five colours · " + seat,
        [DeckEntry(_COMMANDER, 1, "commander"), *(DeckEntry(name, 1) for name in plan[seat])],
        [_COMMANDER],
    ) for seat in "AB")
    return plan["seed"], plan["first"], decks


_LANDS = {"F": "Forest", "M": "Mountain", "I": "Island", "P": "Plains",
          "S": "Swamp", "C": "Command Tower"}
_COPY_PAYMENT = {"C": {"mana_output": {"B": 1}}, "F": {}, "S": {}}
_LAND_PLAYS = {
    "types": ("FPIIPPF", "IIIIIII"),
    "keywords": ("FIFPPMF", "IIFFFFI"),
    "strike": ("FMPP", "SSS"),
    "counters": ("FFFFFFF", "IIIIIII"),
    "attachments": ("FPFP", "IIIIIII"),
    "copy": ("CFSSMMM", "PFFMMMM"),
    "response": ("PFFISM", "PSSMSI"),
}
_RACE = {1: ("Savannah Lions",), 2: ("Runeclaw Bear",), 3: ("Centaur Courser",)}
_PLAYS = {
    "types": ({1: ("Sol Ring", "Bonesplitter"), 2: ("Runeclaw Bear",),
                4: ("Jace Beleren",), 5: ("Holy Strength",)}, {}),
    "keywords": ({2: ("Runeclaw Bear",), 4: ("Giant Spider",), 5: ("Serra Angel",),
                  6: ("Loxodon Warhammer",), 7: ("equip",)}, {3: ("Wind Drake",), 4: ("Runeclaw Bear",)}),
    "strike": ({2: ("Zhur-Taa Druid",), 3: ("Fencing Ace",),
                4: ("Knight of Meadowgrain",)}, {1: ("Typhoid Rats",)}),
    "counters": ({}, {}),
    "attachments": ({1: ("Bonesplitter",), 2: ("Runeclaw Bear",)}, {}),
    "copy": ({**_RACE, 8: ("Ritual of Soot",)}, _RACE),
    "response": ({1: ("Sol Ring",), 6: ("Colossal Dreadmaw",)}, {1: ("Savannah Lions",)}),
}


def reached(topic, state, seat):
    if seat != "A":
        return False
    if topic in ("keywords", "response"):
        return state.players["B"].turns_begun == 7 and state.pending_decision.kind == "combat.blockers"
    if topic == "copy":
        return (state.players["B"].turns_begun == 8 and state.active_player == "B"
                and state.phase == "combat" and state.step == "beginning_combat")
    return (state.active_player == "A" and state.players["A"].turns_begun == 8
            and state.phase == "precombat_main" and state.pending_decision.kind == "priority")


def _setup_action(topic, state, seat, played):
    turn = state.players[seat].turns_begun
    decision = state.pending_decision
    context = decision.payload_by_actor[seat]
    index = "AB".index(seat)
    cards = {c.ref: c for c in state.cards.values() if c.owner == seat}

    def ref(name):
        return next(c.ref for c in cards.values() if c.printed_name == name and c.zone == "battlefield")

    if decision.kind == "mulligan.declare":
        return {"action_id": "keep"}
    if decision.kind == "combat.attackers":
        attackers = []
        if topic == "copy" and turn <= 7:
            attackers = [ref(_RACE[i][0]) for i in range(1, min(4, turn))]
        if topic == "response" and seat == "B":
            attackers = [ref("Savannah Lions")] if turn >= 2 else []
            if turn == 7:
                attackers.append(ref("Goblin Piker"))
        if topic == "keywords" and seat == "B" and turn == 7:
            attackers = [ref("Wind Drake")]
        return {"action_id": "attack", "attackers": {key: "BA"[index] for key in attackers}}
    if decision.kind == "combat.blockers":
        return {"action_id": "block", "blocks": {}}
    if decision.kind == "cleanup.discard":
        basic = [c.ref for c in cards.values() if c.zone == "hand" and c.printed_name in _LANDS.values()]
        return {"action_id": "discard", "cards": basic[:context["count"]]}
    if decision.kind != "priority":
        raise StoreConflict(f"Practice prelude encountered an unexpected {decision.kind} choice.")
    if seat != state.active_player or state.stack:
        return {"action_id": "pass"}
    plan = []
    if state.phase == "precombat_main":
        lands = _LAND_PLAYS[topic][index]
        if 1 <= turn <= len(lands):
            plan.append(_LANDS[lands[turn - 1]])
        if topic == "copy" and seat == "A" and turn == 8:
            # Pay for Ritual of Soot without consuming the Mountains needed for the puzzle.
            # The opening four land drops in this position are C, F, S, S.
            # Leave the final three drops available for the response puzzle.
            payment = {_LANDS[code]: choices for code, choices in _COPY_PAYMENT.items()}
            for offer in context["legal"]["actions"]:
                source = cards.get(offer.get("source"))
                if offer["action"] != "activate" or not source or source.tapped:
                    continue
                choices = payment.get(source.printed_name)
                if choices is not None:
                    return {"action_id": offer["id"], **choices}
        plan.extend(_PLAYS[topic][index].get(turn, ()))
    elif state.phase == "postcombat_main":
        if topic == "copy" and turn == 7:
            plan.append(("Colossal Dreadmaw", "Hellkite Punisher")[index])
        if topic == "response" and turn == 6 and seat == "B":
            plan.append("Goblin Piker")
    for name in plan:
        key = (seat, turn, name)
        if key in played:
            continue
        played.add(key)
        action = "activate" if name == "equip" else "play_land" if name in _LANDS.values() else "cast"
        for offer in context["legal"]["actions"]:
            if offer["action"] != action:
                continue
            card = cards.get(offer.get("card") or offer.get("source"))
            if not card or card.printed_name != ("Loxodon Warhammer" if name == "equip" else name):
                continue
            if name == "equip" and "equip" not in offer["label"].lower():
                continue
            payload = {"action_id": offer["id"]}
            if action != "play_land":
                payload["pay"] = "auto"
            if name in ("Holy Strength", "equip"):
                payload["targets"] = [ref("Runeclaw Bear")]
            return payload
        raise StoreConflict(f"Practice prelude cannot play {name} on {seat}{turn}.")
    return {"action_id": "pass"}


def play_to_start(session, topic, trace=None):
    played = set()
    for _ in range(640):
        if not session.pending_principals():
            raise StoreConflict("Practice prelude stopped unexpectedly.")
        principal = session.pending_principals()[0]
        seat = principal.split(":")[-1]
        if reached(topic, session.state, seat):
            return
        action = _setup_action(topic, session.state, seat, played)
        if trace:
            trace(session, seat, action)
        result = session.act(principal, action)
        if not result.ok:
            raise StoreConflict(f"Practice prelude rejected {action['action_id']}.")
    raise StoreConflict("Practice prelude did not reach the expected position.")


def suggest_trample(decision):
    """Keep the editable split on the student’s projected damage form only."""
    sources = decision["ctx"].get("combat", {}).get("damage_sources", {})
    split = []
    for ref, source in sources.items():
        targets, power = source["targets"], source.get("power")
        if power == 5 and len(targets) == 2 and "B" in targets:
            blocker = next(target for target in targets if target != "B")
            split.extend([{"source": ref, "target": blocker, "amount": 2},
                          {"source": ref, "target": "B", "amount": 3}])
        elif power in (1, 4) and targets == ["B"]:
            split.append({"source": ref, "target": "B", "amount": power})
        else:
            return decision
    if len(split) != 4:
        return decision
    offers = [
        {**offer, "form": {**offer["form"], "fields": [
            {**field, "default": split, "fixed_damage": True} if field["control"] == "damage_assignments" else field
            for field in offer["form"]["fields"]
        ]}} if offer["action"] == "assign_damage" else offer for offer in decision["legal_actions"]
    ]
    return {**decision, "legal_actions": offers}
