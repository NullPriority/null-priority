"""The Ember March's six duel schedule and finite occupation changes."""

from __future__ import annotations

import json
from random import Random
from typing import Literal, NamedTuple


class CampaignError(ValueError):
    """An invalid campaign operation, safe to describe to its owner."""


TOWNS = ("crossroads", "archive", "foundry", "sanctuary")
FINALE = 7
Kind = Literal["defense", "liberation", "raid", "expedition", "practice", "boss"]


class Reward(NamedTuple):
    gold: int
    packs: int = 0
    choose: int = 0
    defeat_gold: int = 20


REWARDS = {
    "defense": Reward(60, packs=1),
    "liberation": Reward(40, choose=2),
    "raid": Reward(80, packs=1),
    "expedition": Reward(80, packs=1),
    "boss": Reward(120, packs=2, choose=1, defeat_gold=0),
    "practice": Reward(0, defeat_gold=0),
}


def stream(seed: int, *scope: str | int) -> Random:
    """Stable, independent streams keep practice, front selection and grants separate."""
    return Random(json.dumps([seed, *scope], separators=(",", ":")))


def initial_towns() -> dict:
    return {town: {"occupied": False, "protected_through": None} for town in TOWNS}


def phase(state: dict) -> str:
    if state["complete"]:
        return "complete"
    if state["step"] == FINALE:
        return "boss"
    return "crisis" if state["step"] % 2 else "opportunity"


def occupied(towns: dict) -> list[str]:
    return [town for town in TOWNS if towns[town]["occupied"]]


def crisis_fronts(towns: dict, seed: int, crisis: int) -> list[str]:
    eligible = [town for town in TOWNS if (towns[town]["protected_through"] or 0) < crisis]
    if len(eligible) < 2:
        raise CampaignError("The frontier does not have two eligible crisis locations.")
    stream(seed, "fronts", crisis).shuffle(eligible)
    eligible.sort(key=lambda town: towns[town]["occupied"])
    return eligible[:2]


def expeditions(towns: dict, seed: int, step: int) -> list[tuple[Kind, str | None]]:
    """Select the six scheduled operations without needing any card or room data."""
    if not 1 <= step < FINALE:
        raise CampaignError("The expedition schedule is closed.")
    if step % 2:
        fronts = crisis_fronts(towns, seed, (step + 1) // 2)
        return [("liberation" if towns[town]["occupied"] else "defense", town) for town in fronts]
    destination = stream(seed, "expedition", step).choice(TOWNS)
    rescues = [("liberation", town) for town in occupied(towns)]
    return [*rescues, ("raid", None), ("expedition", destination)]


def resolve_towns(
    towns: dict, step: int, kind: Kind, town: str | None, won: bool, fronts: list[str],
) -> list[dict]:
    """Only the announced contract decides whether this was a defense or liberation."""
    before = occupied(towns)
    crisis = (step + 1) // 2
    if step % 2:
        for location in towns.values():
            location["protected_through"] = None
        for front in fronts:
            if front != town or not won:
                towns[front]["occupied"] = True
    if won and kind in ("defense", "liberation"):
        assert town is not None
        towns[town]["occupied"] = False
        if crisis < FINALE // 2:
            towns[town]["protected_through"] = crisis + 1
    return [{"town": key, "occupied": towns[key]["occupied"]}
            for key in TOWNS if (key in before) != towns[key]["occupied"]]


def _choice(
    state: dict, content: dict, kind: Kind, title: str, enemy: str, town: str | None = None,
    *, assisted: bool = False,
) -> dict:
    active = occupied(state["towns"])
    if assisted or kind in ("liberation", "practice"):
        active = []
    elif active and kind != "boss":
        active = [enemy if enemy in active else stream(state["seed"], "doctrine", state["step"], enemy).choice(active)]
    location = content["towns"][town] if town else content["enemies"][enemy]
    choice_id = kind if kind in ("practice", "boss") else f"{state['step']}-{kind}-{town or enemy}"
    return {
        "id": choice_id, "kind": kind, "title": title, "town": town, "enemy": enemy,
        "environment": location["environment"], "doctrines": active, "assisted": assisted,
        "reward": REWARDS[kind]._asdict(),
    }


def boss(state: dict, content: dict, *, assisted: bool = False) -> dict:
    return _choice(state, content, "boss", "The final assault", "boss", assisted=assisted)


def practice(state: dict, content: dict) -> dict:
    return _choice(state, content, "practice", f"Practice at {content['refuge']}", "practice")


def announce(state: dict, content: dict) -> list[dict]:
    """Build the offers once at the step boundary, independent of the player's deck."""
    def location(kind: Kind, town: str | None) -> dict:
        if kind == "raid":
            return _choice(state, content, kind, "Raid the supply caravan", "foundry")
        if town is None:
            raise CampaignError("A town is required for this expedition.")
        site = content["towns"][town]
        if kind == "liberation":
            return _choice(state, content, kind, f"Liberate {site['name']}", "liberation", town)
        title = f"Defend {site['name']}" if kind == "defense" else f"Expedition · {site['specialty']}"
        return _choice(state, content, kind, title, town, town)

    if state["complete"]:
        return []
    step = state["step"]
    if step == FINALE:
        return [boss(state, content)]
    return [location(kind, town) for kind, town in expeditions(state["towns"], state["seed"], step)]
