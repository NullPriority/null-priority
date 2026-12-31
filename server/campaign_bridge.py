"""Optional Siege loadout built from the active mono deck and the recruited kit."""

from __future__ import annotations

from copy import deepcopy


def unavailable(slot: str, reason: str) -> dict:
    return {"origin_slot": slot, "available": False, "reason": reason, "lands": 0, "spells": 0, "swaps": []}


def _basic(content: dict, library: dict, color: str) -> str | None:
    candidates = [
        card for card in content["basics"] if card in library and content["cards"][card]["basic"]
        and set(content["cards"][card]["colors"]) == {color}
    ]
    return min(candidates, key=lambda card: (-library[card], card), default=None)


def _spells(content: dict, source: dict, original: dict, kit: dict, owned: dict, color: str) -> list[dict]:
    cards = content["cards"]
    library = source["deck"]["cards"]
    # Keep custom additions, flexible marks, nonbasic mana and deliberate multi-copy packages.
    cuts = [
        card for card, count in library.items() if count == 1 and card in original["cards"]
        and card not in source["flex"] and cards[card]["role"] not in ("land", "commander")
    ]
    pairs = []
    for new in kit["cards"]:
        row = cards[new]
        if (new in library or new in (kit["commander"], original["commander"]) or owned.get(new, 0) < 1
                or color not in row["colors"] or row["basic"] or row["role"] in ("land", "commander")):
            continue
        # A modest splash favors a single printed symbol of the added color.
        if row["mana_cost"].count("{" + color + "}") != 1:
            continue
        for old in cuts:
            previous = cards[old]
            if previous["role"] != row["role"]:
                continue
            difference = abs(previous["mv"] - row["mv"])
            if difference <= 1:
                match = bool(set(previous["focus"]).intersection(row["focus"]))
                pairs.append((difference, not match, row["mv"], new, old))
    # Stable ID tie breaks make the preview independent of save serialization order.
    pairs.sort()
    used, roles, swaps = set(), set(), []
    for diversify in (True, False):
        for _, _, _, new, old in pairs:
            role = cards[new]["role"]
            if old in used or new in used or (diversify and role in roles):
                continue
            swaps.append({"out": old, "in": new, "count": 1})
            used.update((old, new))
            roles.add(role)
            if len(swaps) == 4:
                return swaps
    return swaps


def prepare(state: dict, content: dict, ally: str, owned: dict) -> tuple[dict | None, dict]:
    """Prepare a detached proposal. The state and match owners still validate the result."""
    slot = state["selected"]
    source = state["loadouts"][slot]
    original = content["starters"][state["starter"]]["deck"]
    kit = content["starters"][ally]["deck"]
    cards = content["cards"]
    deck = deepcopy(source["deck"])
    library = deck["cards"]
    if kit["commander"] in library:
        return None, unavailable(slot, "Your active library already contains the new commander.")
    initial = set(cards[original["commander"]]["colors"])
    destination = set(cards[kit["commander"]]["colors"])
    if (deck["commander"] != original["commander"] or len(initial) != 1
            or len(destination) != 2 or not initial < destination):
        return None, unavailable(slot, "Lead with a one-color commander who shares a color with this ally.")
    color = next(iter(destination - initial))
    outgoing = _basic(content, library, next(iter(initial)))
    incoming = _basic(content, kit["cards"], color)
    lands = sum(n for card, n in library.items() if cards[card]["role"] == "land")
    if (not outgoing or not incoming or library[outgoing] < 24 or not 28 <= lands <= 50):
        return None, unavailable(slot, "Your land mix needs a manual adjustment. The full ally deck is ready.")
    count = min(10, library[outgoing] // 3)
    spells = _spells(content, source, original, kit, owned, color)
    if not spells:
        return None, unavailable(slot, "No close spell swaps preserve your edits and flexible cards.")
    swaps = [{"out": outgoing, "in": incoming, "count": count}, *spells]
    for change in swaps:
        old, new, copies = change["out"], change["in"], change["count"]
        library[old] -= copies
        if not library[old]:
            del library[old]
        library[new] = library.get(new, 0) + copies
    deck["commander"] = kit["commander"]
    deck["name"] = deck["name"][:92].rstrip() + " · Siege"
    proposed = {"deck": deck, "flex": [card for card in source["flex"] if card in library]}
    details = {"origin_slot": slot, "available": True, "reason": None, "lands": count,
               "spells": len(spells), "swaps": swaps}
    return proposed, details
