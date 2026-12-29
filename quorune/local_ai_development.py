"""Two-turn resource checks, based only on own hand and public sources."""
from __future__ import annotations

from .local_ai_combinations import _price
from .local_ai_dynamics import body_value
from .local_ai_forecast import visible_ops
from .local_ai_intent import facts, gear_value, mana_source, matches
from .local_ai_observation import number
from .local_ai_planning import _fits, _pool
from .local_ai_reserve import develop_colors, guard_bonus, scarce_land
from .local_ai_strategy import anthem_power, goals


def entry_size(board, card, x):
    """Approximate counters on arrival. An amount can be known even when the card prints 0/0."""
    growth = sum(number(note.get("entry_counters")) + number(note.get("x_counters")) * x
                 + number(note.get("counter_offset")) for note in facts(card))
    from_others = sum(max(0, number(ally.get("p"))) for ally in board.boards[board.seat]
                      if any(note.get("entry_power") for note in facts(ally)))
    return growth + from_others


def _checked_tap(board, card):
    for note in facts(card):
        if not note.get("enters_tapped"):
            continue
        if note.get("minimum_opponents") is not None and len(board.players) - 1 >= note["minimum_opponents"]:
            continue
        types = note.get("check_types")
        if types and any(set(types).intersection(c.get("t", "").lower().split())
                         for c in board.boards[board.seat] if "Land" in c.get("t", "")):
            continue
        return True
    return False


def _spending_options(board, pool, flexible):
    spells = [*board.hand, *(board.cards[c["id"]] for c in board.me.get("cmd", ()) if c.get("id") in board.cards)]
    best = 0
    for card in spells:
        if "Land" in card.get("t", "") or not card.get("m"):
            continue
        if _fits(_price(card), pool, flexible):
            best = max(best, number(card.get("mv")) + bool(card.get("cmd")))
    return best


def land_timing(board, candidate):
    """Buy an untapped land only for a known use. Prefer slow lands on genuinely spare turns."""
    card = board.cards.get(candidate.action.get("card"), {})
    colors = set(card.get("produced_mana", ()))
    if not colors:
        return 0.
    pool, flex = _pool(board)
    before = _spending_options(board, pool, flex)
    gain = _spending_options(board, pool, [*flex, colors]) - before
    tapped = _checked_tap(board, card)
    rule = (candidate.action.get("choice_schema") or {}).get("pay_life", {})
    if tapped and "pay_life" in candidate.choices and isinstance(rule, dict):
        cost = number(rule.get("life"))
        safe = board.me["life"] - cost > max(4, goals(board).worst)
        if cost > 0 and gain > 0 and safe and True in rule.get("legal_values", (True, False)):
            candidate.choices["pay_life"] = True
            tapped = False
    if tapped:
        bonus = develop_colors(board, card, tapped, pool, flex, _checked_tap)
        return bonus + (-9. if gain > 0 else (2. if not before else -1.))
    return min(8., gain * 2.)


def _known_payoff(board, card):
    """Value the additional trigger a cheap spell could earn if delayed one turn."""
    if board.turn.get("active") != board.seat or board.stack or goals(board).in_danger:
        return False
    price = number(card.get("mv"))
    if not 0 < price <= 3 or "Land" in card.get("t", ""):
        return False
    spells = [*board.hand, *(board.cards[r["id"]] for r in board.me.get("cmd", ()) if r.get("id") in board.cards)]
    resources = board.lands + sum("Land" not in c.get("t", "") and mana_source(c)
                                  for c in board.boards[board.seat])
    drops = sum("Land" in c.get("t", "") for c in board.hand)
    for engine in spells:
        if engine.get("id") == card.get("id"):
            continue
        cost = number(engine.get("mv"))
        if cost < 1 or cost > resources + min(1, drops):
            continue
        if any(v > board.sources[color] for color, v in _price(engine).items() if color != "GENERIC"):
            continue
        for name, trigger in engine.get("forecast", {}).items():
            if not trigger.get("own_cast") or not matches(trigger, card):
                continue
            ops = engine.get("effects", {}).get(name, {})
            if not ops.keys() & {"draw", "create_token", "damage_each_opponent", "place_counters"}:
                continue
            # Respect shortages. Do not delay a cantrip indefinitely on the basis of a commander
            # whose actual cost, restrictions or taxes make casting impossible.
            if cost == resources + 1 and drops:
                return True
    return False


def resource_value(board, candidate, card, ops):
    """The first item is a score adjustment, or an explicit reason for holding."""
    if candidate.kind != "cast" or board.stack:
        return 0., ""
    if ("draw" in ops and not any(k in ops for k in ("damage", "lose_life", "destroy", "counter_stack"))
            and "Creature" not in card.get("t", "") and _known_payoff(board, card)):
        return -100., "Save a draw spell for an engine we can cast on the next land"
    if "Creature" not in card.get("t", ""):
        return scarce_land(board, card), ""
    x = number(candidate.choices.get("x"))
    increase = entry_size(board, card, x)
    if any("x_counters" in f for f in facts(card)):
        if (not increase and number(card.get("q")) <= 0
                and not anthem_power(board.boards[board.seat], card)):
            return -100., "Keep a creature that would enter with zero toughness"
        if x <= 1 and not goals(board).in_danger and board.lands <= 4:
            return -100., "Grow mana before committing a variable-size creature"
    defense = guard_bonus(board, card, increase)
    payoff = sum("Creature" in actor.get("t", "") and actor.get("id") != card.get("id") for actor in board.hand)
    if any(note.get("entry_power") for note in facts(card)):
        increase += min(3, payoff) * 2
    if "ramp" in goals(board).hand and any(n.get("destination") == "battlefield" for n in facts(card)):
        increase += int(board.lands < goals(board).target_mana)
    return min(15., increase * 1.9) + defense + scarce_land(board, card), ""


def deploy_value(board, info, candidate):
    """A permanent can deploy a card from hand at a lower price than casting it."""
    needed = info.get("deploy")
    if not needed:
        return None
    possible = [c for c in board.hand if set(needed).issubset(c.get("t", "").lower().split())]
    if not possible:
        return -7., "Hold an activation without a valid card in hand"
    cost = candidate.action.get("cost_summary") or {}
    price = sum(number(v) for v in (cost.get("m") or {}).values())
    best = max(possible, key=lambda c: body_value(c) + gear_value(board, c))
    saved = number(best.get("mv")) - price
    if saved <= 0:
        return None
    return 12 + 3 * saved + max(0, gear_value(board, best)), "Deploy a useful card for less mana"


def can_cash_attachment(board, card, ref):
    body = board.cards.get(ref, {})
    if not body or "p" not in body or card.get("at") == ref:
        return None
    reduction = -sum(number(note.get("add_toughness")) for note in facts(card))
    if reduction <= 0 or number(body.get("q")) > reduction:
        return None
    draws = sum(number(card.get("effects", {}).get(key, {}).get("draw"))
                for key, note in card.get("forecast", {}).items() if note.get("attached_death"))
    if draws > 0 and not body.get("cmd") and board.me.get("lib_n", 99) >= draws:
        if (body.get("tok") or body_value(body) < 5) and not goals(board).in_danger:
            return 16 + 2 * draws - .5 * body_value(body), "Trade an expendable creature for additional cards"
    return -8., "Avoid a lethal attachment on a valuable creature"
