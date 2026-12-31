"""Estimate visible consequences without executing rules or touching a live snapshot."""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from .local_ai_observation import keywords, number, power, value
from .util import parse_mana_symbols


def visible_ops(card):
    effects = card.get("effects", {})
    if card.get("kind") == "spell":
        return effects.get("spell:front", {})
    return {k: v for abilities in effects.values() for k, v in abilities.items()}


def _stack_balance(board, suppressed=None):
    """Follow the visible LIFO chain. Unknown effects get only a small material estimate."""
    life = {s: p["life"] for s, p in board.players.items()}
    library = {s: p.get("lib_n", 99) for s, p in board.players.items()}
    ignored = {suppressed}
    score = 0.
    live = set(board.players)
    for item in board.stack:
        actor = item.get("ctl")
        if item["id"] in ignored or actor not in live:
            continue
        card = board.cards[item["id"]]
        ops = visible_ops(card)
        targets = item.get("targets", ())
        direction = 1 if actor == board.seat else -1
        if "counter_stack" in ops or "counter_stack_target" in ops:
            ignored.update(targets)
            continue
        if "draw" in ops:
            receiver = next((s for s in targets if s in live), actor)
            count = max(0, number(ops["draw"]))
            library[receiver] -= count
            score += (1 if receiver == board.seat else -1) * count * 2
        damage = number(ops.get("damage")) + number(ops.get("lose_life"))
        for seat in live:
            if seat in targets:
                life[seat] -= damage
            if seat != actor:
                life[seat] -= number(ops.get("damage_each_opponent"))
        for ref in targets:
            if ref in board.cards and {"destroy", "bounce", "exile", "exile_permanent"}.intersection(ops):
                scale = -1 if board.controller[ref] == board.seat else .25
                score += scale * value(board.cards[ref])
        if not targets and item.get("kind") == "spell":
            score += direction * min(8, value(card))
        live = {s for s in live if life[s] > 0 and library[s] >= 0}
        if board.seat not in live:
            return -1000.
        if len(live) == 1:
            return 1000.
    return score + 100 * (len(board.players) - len(live)) + life[board.seat] - board.me["life"]


def counter_value(board, ref):
    """Compare allowing and suppressing one stack object. No opponent simulation."""
    if not board.stack or len(board.stack) > 32:
        return None
    if not hasattr(board, "_counter_values"):
        normal = _stack_balance(board)
        board._counter_values = {
            item["id"]: _stack_balance(board, item["id"]) - normal for item in board.stack
        }
    return board._counter_values.get(ref)


def pump_value(board, ref, change):
    defender = board.combat.get("atk", {}).get(ref)
    if defender not in board.players or change <= 0:
        return 0
    card = board.cards[ref]
    blocked = board.combat.get("blk", {}).get(ref, ())
    if blocked and "trample" not in keywords(card):
        return 0
    needed = board.players[defender]["life"]
    cost = sum(number(board.cards.get(b, {}).get("q")) for b in blocked)
    before = max(0, power(card) - cost)
    after = max(0, power({**card, "p": number(card.get("p")) + change}) - cost)
    return 140 if before < needed <= after else (after - before) * 3


def payment_value(board, ref):
    """Preserve live answers and blockers while paying a mandatory cost."""
    card = board.cards.get(ref, {})
    if card.get("zone") == "hand":
        price = number(card.get("mv"))
        resources = max(board.available, board.lands)
        worth = board.keep_value(ref) - max(0, price - resources)
        ops = visible_ops(card)
        if "Instant" in card.get("t", "") and price <= resources:
            if {"counter_stack", "counter_stack_target", "counter_unless_pay"}.intersection(ops):
                if any(item.get("ctl") != board.seat and board.seat in item.get("targets", ()) for item in board.stack):
                    worth += 35
        return worth
    worth = value(card)
    if card.get("tap"):
        return worth
    for attack, defender in board.combat.get("atk", {}).items():
        attacker = board.cards.get(attack, {})
        if defender != board.seat or power(attacker) < board.me["life"]:
            continue
        if "flying" in keywords(attacker) and not keywords(card).intersection({"flying", "reach"}):
            continue
        absorbed = number(card.get("q")) - number(card.get("dmg"))
        if "trample" not in keywords(attacker) or power(attacker) - absorbed < board.me["life"]:
            worth += 30
    return worth


def land_utility(board, land):
    """Estimate which single missing color unlocks valuable cards after the land drop."""
    colors = set(land.get("produced_mana", ()))
    score = 0.
    burn = []
    sources = Counter(c for c in board.boards[board.seat] if not c.get("tap")
                      for c in c.get("produced_mana", ()))
    sources.update(board.me.get("mana", {}))
    potential = max(board.lands, board.available) + 1
    for card in board.hand:
        if not card.get("m") or number(card.get("mv")) > potential:
            continue
        pips = Counter(k for k in parse_mana_symbols(card["m"]) if k in {"W", "U", "B", "R", "G", "C"})
        short = pips - sources
        if sum(short.values()) > 1 or not set(short).issubset(colors):
            continue
        if short:
            score += 1 + .4 * value(card)
        ops = visible_ops(card)
        damage = number(ops.get("damage")) + number(ops.get("lose_life"))
        if damage > 0 and "Creature" not in card.get("t", ""):
            burn.append((damage, pips, number(card.get("mv"))))
    # A mana estimate for a possible line is not an offer. The engine must
    # subsequently issue a payable cost and the actual legal target.
    weakest = min((p["life"] for s, p in board.players.items() if s != board.seat), default=999)
    for left, right in combinations(sorted(burn, key=lambda r: -r[0])[:12], 2):
        if left[0] + right[0] < weakest or left[2] + right[2] > potential:
            continue
        short = left[1] + right[1] - sources
        if sum(short.values()) == 1 and set(short).issubset(colors):
            return score + 18
    return min(12, score)
