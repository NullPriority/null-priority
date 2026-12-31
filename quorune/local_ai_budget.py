"""Price a possible sequence using only this seat's public and granted resources.

The resulting allocation is an estimate for comparing plans. Actual payments
are always quoted and made by the game. Unobserved draws supply nothing.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .local_ai_intent import mana_source
from .local_ai_observation import keywords, number, value

_SYMBOLS = frozenset("WUBRGC")


@dataclass(frozen=True, slots=True)
class Source:
    ref: str
    colors: frozenset
    loss: float


def _available(card):
    return "Land" in card.get("t", "") or mana_source(card) or bool(card.get("produced_mana"))


def _source(card):
    # Needing a mana creature can rule out an otherwise safe attack or block.
    loss = value(card) if "p" in card else 0.
    return Source(card["id"], frozenset(card.get("produced_mana", ())) & _SYMBOLS, loss)


def _rank(source):
    return source.loss, len(source.colors)


def _assign(required, sources):
    """Small bipartite matching. Reroute a flexible land instead of using it twice."""
    matched = {}
    links = {s: [i for i, source in enumerate(sources) if s in source.colors] for s in set(required)}

    def claim(symbol, visited):
        for i in links[symbol]:
            if i in visited:
                continue
            visited.add(i)
            if i not in matched or claim(matched[i], visited):
                matched[i] = symbol
                return True
        return False

    for symbol in sorted(required, key=lambda s: len(links[s])):
        if not claim(symbol, set()):
            return None
    return set(matched)


def _spend(sources, floating, price):
    if any(n < 0 or k not in _SYMBOLS | {"GENERIC"} for k, n in price.items() if n):
        return None
    required = []
    for symbol in "WUBRGC":
        n = max(0, price.get(symbol, 0) - floating.get(symbol, 0))
        if n > len(sources):
            return None
        required.extend([symbol] * n)
    count = max(len(required), sum(price.values()) - sum(floating.values()))
    if count > len(sources):
        return None
    assigned = _assign(required, sources)
    if assigned is None:
        return None
    # Prefer expendable sources for generic costs. Fixed colors may be better
    # preserved by the engine, so verify the next grant after every play.
    for i in range(len(sources)):
        if len(assigned) == count:
            break
        assigned.add(i)
    return frozenset(sources[i].ref for i in assigned)


class Resources:
    """One pre-payment view. Distinguish tapped sources, sacrifices and the next untap."""
    def __init__(self, board):
        self.pool = Counter({s: n for s, amount in board.me.get("mana", {}).items()
                             if (n := number(amount)) > 0})
        self.now, self.later = [], []
        for card in board.boards[board.seat]:
            ref = card["id"]
            granted = ref in board.mana_sources
            if not granted and not _available(card):
                continue
            source = _source(card)
            self.later.append(source)
            sick = "p" in card and card.get("summoning_sick") and "haste" not in keywords(card)
            if card.get("tap") or sick:
                continue
            if granted or (not board.mana_sources and "Land" in card.get("t", "")):
                self.now.append(source)
        self.now.sort(key=_rank)
        self.later.sort(key=_rank)
        self.land_drops = [_source(c) for c in board.hand if "Land" in c.get("t", "")
                           and not any(n.get("enters_tapped") for n in c.get("forecast", {}).values())][:5]
        self.cache = {}

    def pay(self, price, blocked=frozenset()):
        key = tuple(sorted((s, n) for s, n in price.items() if n)), frozenset(blocked)
        if key not in self.cache:
            free = [s for s in self.now if s.ref not in blocked]
            self.cache[key] = _spend(free, self.pool, price)
        return self.cache[key]

    def can_untap_into(self, price, spent=frozenset(), added=()):
        """Untap surviving resources and allow at most one known land drop."""
        return self.next_payment(price, spent, added) is not None

    def next_payment(self, price, spent=frozenset(), added=()):
        future = [s for s in self.later if s.ref not in spent]
        future.extend(_source(c) for c in added if _available(c))
        for drop in [None, *self.land_drops]:
            if drop and drop.ref in spent:
                continue
            paid = _spend(sorted([*future, drop] if drop else future, key=_rank), {}, price)
            if paid is not None:
                return paid
        return None


def resources(board):
    if not hasattr(board, "_resources"):
        board._resources = Resources(board)
    return board._resources
