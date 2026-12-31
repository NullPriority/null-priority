"""Small, public-price checks on possible follow-ups and linked payments."""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_observation import number
from .local_ai_planning import _fits, _payment, _pool
from .util import parse_mana_symbols


def _price(card):
    pips = Counter(c for c in parse_mana_symbols(card.get("m")) if c in set("WUBRGC"))
    pips["GENERIC"] = max(0, number(card.get("mv")) - sum(pips.values()))
    return pips


def burn(card, available):
    if "Creature" in card.get("t", "") or not card.get("m"):
        return 0
    ops = visible_ops(card)
    facts = description(card)
    if (facts.get("damage_sacrifice") or "pay_mana_value" in facts or facts.get("life_payment")
            or facts.get("targets_players") is False):
        return 0
    if facts.get("damage_x"):
        return max(0, available - number(card.get("mv"))) * facts["damage_x"]
    return max(0, number(ops.get("damage")) + number(ops.get("lose_life")) +
               number(ops.get("damage_each_opponent")))


def finishes_from_hand(board, card):
    """Only a ranking hint for explicitly disclosed search and look-at menus."""
    if not card.get("m"):
        return False
    pool, flexible = _pool(board)
    total = sum(pool.values()) + len(flexible)
    damage = burn(card, total)
    return (damage > 0 and any(s != board.seat and damage >= p["life"] for s, p in board.players.items())
            and _fits(_price(card), pool, flexible))


def burn_line(board, *, needed=None):
    """Return one affordable lethal group in the known hand. Offers are still required."""
    pool, flexible = _pool(board)
    total = sum(pool.values()) + len(flexible)
    if needed is None:
        needed = min((p["life"] for s, p in board.players.items() if s != board.seat), default=1000)
    spells = []
    for card in board.hand:
        amount = burn(card, total)
        if not amount or description(card).get("damage_x"):
            continue
        spells.append((card["id"], _price(card), amount))
    spells.sort(key=lambda row: -row[2])
    for depth in range(1, 4):
        for line in combinations(spells[:8], depth):
            if sum(n for _, _, n in line) < needed:
                continue
            if _fits(sum((p for _, p, _ in line), start=Counter()), pool, flexible):
                return {ref for ref, _, _ in line}
    return set()


def ritual_value(board, candidate, info):
    """A temporary mana spell has to unlock something before the step ends."""
    pool, flexible = _pool(board)
    cost = _payment(candidate, board)
    size = sum(pool.values()) + len(flexible)
    amount = number(info.get("quantity"))
    extra = amount - sum(cost.values())
    if extra <= 0 or board.stack or board.turn.get("active") != board.seat:
        return -2., "Keep temporary mana for a useful continuation"
    expanded = pool + Counter({info["produce"]: amount})
    left = size + extra
    rival = min((p["life"] for s, p in board.players.items() if s != board.seat), default=1000)
    spells = []
    best = 0
    commanders = [board.cards[c["id"]] for c in board.me.get("cmd", ()) if c.get("id") in board.cards]
    for card in (*board.hand, *commanders):
        if card["id"] == candidate.action.get("card") or "Land" in card.get("t", ""):
            continue
        price = _price(card)
        if not _fits(price + cost, expanded, flexible):
            continue
        amount = burn(card, left)
        if amount >= rival:
            return 287., "Create the mana for a finishing spell"
        if amount and not description(card).get("damage_x"):
            spells.append((price, amount))
        if not _fits(price, pool, flexible) and any(t in card.get("t", "") for t in (
            "Creature", "Planeswalker", "Artifact", "Enchantment",
        )):
            best = max(best, 15 + number(card.get("mv")))
    for depth in (2, 3):
        for line in combinations(spells[:7], depth):
            payment = sum((p for p, _ in line), start=Counter())
            if sum(n for _, n in line) < rival or not _fits(payment + cost, expanded, flexible):
                continue
            if not _fits(payment, pool, flexible):
                return 287., "Unlock enough mana to combine finishing spells"
    if best:
        return best, "Accelerate a permanent we can develop this turn"
    return -3., "Hold temporary mana until it unlocks a play"


def consumes_last_source(board, candidate):
    """Avoid using our only ready mana producer as another part of the cost."""
    if candidate.kind != "activate":
        return False
    price = candidate.action.get("cost_summary") or {}
    mana = price.get("m", {})
    if not isinstance(mana, dict) or not any(number(v) > 0 for v in mana.values()):
        return False
    reserved = set(candidate.choices.get("cost_cards", ()))
    reserved.update(candidate.choices.get("tap_cost_cards", ()))
    if price.get("tap") or price.get("sac_self"):
        reserved.add(candidate.action.get("source"))
    if not board.mana_sources or not board.mana_sources.issubset(reserved):
        return False
    floating = sum(number(v) for v in board.me.get("mana", {}).values())
    return sum(number(v) for v in mana.values()) > floating
