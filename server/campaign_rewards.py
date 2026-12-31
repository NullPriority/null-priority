"""Canonical campaign inventory, deterministic pack allocation and finite shops."""

from __future__ import annotations

from random import Random
from typing import Iterable

from .campaign_frontier import CampaignError, TOWNS, stream


FOCUS = ("balanced", "creatures", "spells", "artifacts")
PRICES = {"utility": 40, "specialist": 100, "signature": 200}
EXCESS_GOLD = 10
UTILITY_ROLES = ("interaction", "draw", "ramp", "protection", "land", "reset")


def starting_collection(content: dict, starter: str) -> dict[str, int]:
    start = content["starters"][starter]
    deck = start["deck"]
    counts = {deck["commander"]: 1}
    for card, number in deck["cards"].items():
        if not content["cards"][card]["basic"]:
            counts[card] = counts.get(card, 0) + number
    for card in start["reserves"]:
        if not content["cards"][card]["basic"]:
            counts[card] = counts.get(card, 0) + 1
    return counts


def _available(state: dict, content: dict, card: str) -> bool:
    row = content["cards"][card]
    limit = row["limit"]
    return not row["basic"] and (limit is None or state["collection"].get(card, 0) < limit)


def _grant(state: dict, content: dict, card: str) -> dict:
    """Count actual earned copies, including printed copy exceptions, before conversion."""
    if content["cards"][card]["basic"]:
        raise CampaignError("Free basic lands cannot be exchanged for gold.")
    count = state["collection"].get(card, 0)
    converted = 0
    if _available(state, content, card):
        state["collection"][card] = count + 1
    else:
        converted = EXCESS_GOLD
        state["gold"] += converted
    return {"id": card, "new": not count, "converted": converted,
            "compatible": card in content["starters"][state["starter"]]["compatible"]}


def _pool(state: dict, content: dict) -> tuple[list[str], list[str]]:
    starter = content["starters"][state["starter"]]
    compatible = set(starter["compatible"])
    all_cards = [
        card for card in dict.fromkeys(content["rewards"])
        if card != starter["deck"]["commander"] and not content["cards"][card]["basic"]
        and content["cards"][card]["tier"] in PRICES
    ]
    return all_cards, [card for card in all_cards if card in compatible]


def _rank(
    cards: Iterable[str], state: dict, content: dict, rng: Random, focus: str, *,
    prefer: Iterable[str] = (),
) -> list[str]:
    first = set(prefer)
    order = list(cards)
    rng.shuffle(order)
    order.sort(key=lambda card: (
        card not in first,
        not _available(state, content, card),
        card in state["collection"],
        focus != "balanced" and focus not in content["cards"][card]["focus"],
    ))
    return order


def allocate_slots(slots: list[list[str]], unowned_compatible: set[str]) -> list[str]:
    """Match up to two new compatible IDs first, then maximize distinct grants.

    An augmenting path can move a matched card to another slot but never drops
    that card. Each search visits each candidate at most once. If even the full
    pool cannot provide five distinct IDs, an earned repeat fills the gap.
    """
    if len(slots) != 5 or not all(slots):
        raise CampaignError("The campaign card catalog is incomplete.")
    assigned: dict[str, int] = {}

    def match(slot: int, seen: set[str], only_new: bool) -> bool:
        for move in (False, True):
            for card in slots[slot]:
                if card in seen or (only_new and card not in unowned_compatible):
                    continue
                if (card in assigned) != move:
                    continue
                seen.add(card)
                if not move or match(assigned[card], seen, only_new):
                    assigned[card] = slot
                    return True
        return False

    for slot in range(5):
        match(slot, set(), True)
        if len(assigned) == 2:
            break
    for slot in sorted(range(5), key=lambda index: len(slots[index])):
        if slot not in assigned.values():
            match(slot, set(), False)
    result = [pool[0] for pool in slots]
    for card, slot in assigned.items():
        result[slot] = card
    return result


def _pack_slots(
    state: dict, content: dict, choice: dict, number: int, focus: str,
) -> tuple[list[list[str]], set[str]]:
    rng = stream(state["seed"], "pack", number)
    all_cards, compatible = _pool(state, content)
    cards = content["cards"]
    region = choice["town"] or (choice["enemy"] if choice["enemy"] in TOWNS else rng.choice(TOWNS))
    roles = content["towns"][region]["roles"]
    local = [c for c in all_cards if cards[c]["role"] in roles]
    useful = [c for c in compatible if cards[c]["role"] in UTILITY_ROLES]
    preferred = [c for c in compatible if focus == "balanced" or focus in cards[c]["focus"]]
    early = compatible if number <= 2 else ()

    def rank(pool, prefer=()):
        return _rank(pool, state, content, rng, focus, prefer=prefer)

    if choice["kind"] == "raid":
        fifth = rank(preferred or compatible)
    elif choice["kind"] == "expedition":
        fifth = rank([c for c in compatible if c in local] or preferred or compatible)
    else:
        fifth = rank(all_cards, early)
    slots = [
        rank(compatible), rank(compatible), rank(useful or compatible),
        rank(local or compatible, early), fifth,
    ]
    return slots, set(compatible).difference(state["collection"])


def grant_pack(state: dict, content: dict, choice: dict, pack_id: str, focus: str) -> None:
    number = len(state["packs"]) + 1
    slots, unowned = _pack_slots(state, content, choice, number, focus)
    cards = [_grant(state, content, card) for card in allocate_slots(slots, unowned)]
    new = sum(row["new"] and row["compatible"] for row in cards)
    shortfall = max(0, 2 - new)
    state["packs"].append({
        "id": pack_id, "kind": choice["kind"], "cards": cards, "presented": False, "focus": focus,
        "shortfall": shortfall, "seal": f"{content['refuge']} · {number:02d}" if shortfall else None,
    })


def offer_cards(state: dict, content: dict, choice: dict, offer_id: str, focus: str) -> None:
    count = choice["reward"]["choose"]
    liberation = choice["kind"] == "liberation"
    tier = "utility" if liberation else "signature"
    _, compatible = _pool(state, content)
    pool = [card for card in compatible if content["cards"][card]["tier"] == tier]
    if len(pool) < count:
        raise CampaignError("The campaign choice catalog is incomplete.")
    roles = content["towns"][choice["town"]]["roles"] if liberation else ()
    rng = stream(state["seed"], "offer", state["step"])
    options = _rank(pool, state, content, rng, focus)
    # Keep relevant utility near the front without replacing new cards with duplicates.
    options.sort(key=lambda c: (not _available(state, content, c), content["cards"][c]["role"] not in roles))
    state["pending"] = {
        "id": offer_id, "kind": "liberation" if liberation else "signature",
        "count": count, "options": options[:5 if liberation else 3],
    }


def claim(state: dict, content: dict, offer_id: str, cards: list[str]) -> None:
    if (type(offer_id) is not str or type(cards) is not list or not 1 <= len(cards) <= 2
            or any(type(card) is not str for card in cards) or len(set(cards)) != len(cards)):
        raise CampaignError("Select distinct cards from the offered choices.")
    existing = state["claimed"].get(offer_id)
    if existing is not None:
        if set(cards) == {grant["id"] for grant in existing}:
            return
        raise CampaignError("This reward was already claimed.")
    offer = state["pending"]
    if (not offer or offer["id"] != offer_id or offer["count"] != len(cards)
            or not set(cards).issubset(offer["options"])):
        raise CampaignError("Select the required number of cards from the current offer.")
    state["claimed"][offer_id] = [_grant(state, content, card) for card in cards]
    state["pending"] = None


def _leader_stock(state: dict, content: dict) -> list[dict]:
    cards = content["cards"]
    _, compatible = _pool(state, content)
    essentials = stream(state["seed"], "essentials")
    rotation = stream(state["seed"], "specialties", state["step"])
    stocked = set()
    items = []

    def stock(card: str, town: str | None) -> None:
        stocked.add(card)
        tier = cards[card]["tier"]
        items.append({"id": f"{state['step']}-{card}", "card": card, "price": PRICES[tier],
                      "town": town, "tier": tier})

    utility = [c for c in compatible if cards[c]["tier"] == "utility"]
    essentials.shuffle(utility)
    for role in UTILITY_ROLES:
        for card in [c for c in utility if cards[c]["role"] == role and _available(state, content, c)][:2]:
            stock(card, None)
    for town in TOWNS:
        if state["towns"][town]["occupied"]:
            continue
        candidates = [c for c in compatible if c not in stocked and _available(state, content, c)
                      and cards[c]["role"] in content["towns"][town]["roles"]]
        rotation.shuffle(candidates)
        for tier in ("specialist", "signature"):
            if not candidates:
                break
            card = next((c for c in candidates if cards[c]["tier"] == tier), candidates[0])
            candidates.remove(card)
            stock(card, town)
    return items


def shop_stock(state: dict, content: dict) -> list[dict]:
    """Refresh only at milestones. Stock a shared card once, in recruitment order."""
    origin = state.get("origin", state["starter"])
    stock = _leader_stock({**state, "starter": origin}, content)
    compatible = set(content["starters"][origin]["compatible"])
    for ally in state.get("recruits", ()):
        extra = _leader_stock({**state, "starter": ally}, content)
        stock.extend(item for item in extra if item["card"] not in compatible)
        compatible.update(content["starters"][ally]["compatible"])
    return stock


def available_stock(state: dict, content: dict) -> list[dict]:
    compatible = set(content["starters"][state["starter"]]["compatible"])
    return [item for item in state["stock"] if item["card"] in compatible and _available(state, content, item["card"])
            and (item["town"] is None or not state["towns"][item["town"]]["occupied"])]


def buy(state: dict, content: dict, item_id: str) -> None:
    item = next((row for row in available_stock(state, content) if row["id"] == item_id), None)
    if item is None:
        raise CampaignError("That item is no longer available.")
    if state["gold"] < item["price"]:
        raise CampaignError("You need more gold for that card.")
    state["gold"] -= item["price"]
    _grant(state, content, item["card"])
    state["stock"].remove(item)
