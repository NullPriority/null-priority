"""Project an affordable sequence of zone changes, resolving just one issued play."""
from __future__ import annotations

from collections import Counter
from .local_ai_budget import resources
from .local_ai_damage import dealt, modifier, shield

_LIMIT = 4


def _payoffs(board, body):
    """Count consequences of one departure and one return separately."""
    opponents = [s for s in board.players if s != board.seat]
    death, entry = Counter(), Counter()
    no_entry = any(v.get("silences_entry") for cards in board.boards.values() for c in cards
                   for v in c.get("forecast", {}).values())
    silenced = any(v.get("silences_creature_events") for cards in board.boards.values() for c in cards
                   for v in c.get("forecast", {}).values())
    for source in board.boards[board.seat]:
        if source["id"] == body["id"]:
            continue
        for note in source.get("forecast", {}).values():
            for event, colors, kind, amount in note.get("payoffs", ()):
                if colors and not set(colors).intersection(body.get("colors", ())):
                    continue
                if (silenced and event in ("dies", "return")) or (no_entry and event == "return"):
                    continue
                benefit = death if event in ("dies", "sacrifice") else entry
                for s in opponents:
                    if kind == "damage":
                        benefit[s] += dealt(amount, *modifier(board, source, board.seat, combat=False)) >> shield(board, s)
                    else:
                        benefit[s] += amount
    return death, entry


def _uses(board, price, body, remaining):
    cost = Counter(dict(price))
    if not cost or sum(cost.values()) <= 0:
        return 0
    budget = resources(board)
    for repetition in range(min(_LIMIT, max(0, remaining)), 0, -1):
        price = Counter({s: amount * repetition for s, amount in cost.items()})
        if budget.pay(price, {body["id"]}) is not None:
            return repetition
    return 0


def recycle(board, candidate, source, info):
    if board.stack or candidate.kind != "activate" or board.kind != "priority":
        return None
    returning = bool(info.get("return_price"))
    paid = candidate.choices.get("cost_cards", ())
    if returning:
        body = source
    elif info.get("sacrifice_outlet") and len(paid) == 1:
        body = board.cards.get(paid[0], {})
    else:
        return None
    if (body.get("zone") != ("gy" if returning else "bf") or "p" not in body or body.get("tok")
            or body.get("owner", board.seat) != board.seat or board.controller.get(body.get("id")) != board.seat):
        return None
    if not returning and (source["id"] == body["id"] or source.get("zone") != "bf"):
        return None
    ability = next(((k.removeprefix("ability:"), v["return_price"])
                    for k, v in body.get("forecast", {}).items() if v.get("return_price")), None)
    if not ability:
        return None
    if returning and not any(c["id"] != body["id"] and any(t.get("sacrifice_outlet")
            for t in c.get("forecast", {}).values()) for c in board.boards[board.seat]):
        return None
    death, entry = _payoffs(board, body)
    if not death and not entry:
        return None
    used = board.activations[body["id"], ability[0]]
    cycles = _uses(board, ability[1], body, _LIMIT - used)
    deaths = cycles + (not returning)
    rivals = [s for s in board.players if s != board.seat]
    damage = {s: death[s] * deaths + entry[s] * cycles for s in rivals}
    lethal = [s for s in rivals if damage[s] >= board.players[s]["life"]]
    if lethal and (not returning or cycles):
        if returning and cycles > 1:
            price = Counter(dict(ability[1]))
            board.reserve_prices[candidate.action["id"]] = price, Counter({
                k: n * (cycles - 1) for k, n in price.items()})
        score = 347. if len(lethal) == len(rivals) else 222.
        return score, "Combine death and return triggers using the mana still available"
    if not cycles:
        return None
    # Without a finish, spend leftover mana only in a quiet window. Do not
    # discard a blocker just before an opponent can attack.
    if board.turn.get("step") == "end_step" and board.turn.get("active") != board.seat:
        return 12. + min(8, sum(damage.values())), "Use spare mana to repeat a visible payoff"
    return None
