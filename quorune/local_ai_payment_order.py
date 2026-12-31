"""Preserve a known color requirement through a generic cost with a single granted mana action."""
from __future__ import annotations

from collections import Counter

from .local_ai_budget import resources


def tap_for_line(board, options, first, follow):
    if (board.stack or board.turn.get("active") != board.seat or board.turn.get("step") != "main"
            or not options or first["GENERIC"] <= 0 or not follow):
        return None
    funds = resources(board)
    if funds.pay(first + follow) is None or any(len(s.colors) != 1 for s in funds.now):
        return None
    # Only initiate a pure tap. The ordinary engine price, priority and
    # payment checks run again on the next grant.
    available = funds.pool + Counter(next(iter(s.colors)) for s in funds.now)
    exposed = [s for s in "WUBRGC" if follow[s] and first[s] + follow[s] >= available[s]]
    if not exposed or not any(available[s] > first[s] for s in exposed):
        return None
    free = sum(amount for s, amount in funds.pool.items() if not first[s] and not follow[s])
    if free >= first["GENERIC"]:
        return None
    for action in options:
        ref = action.action.get("source")
        card = board.cards.get(ref, {})
        tag = action.action.get("mana_tag") or {}
        colors = card.get("produced_mana", ())
        if (len(colors) != 1 or first[colors[0]] or follow[colors[0]] or card.get("tap")
                or ref not in board.mana_sources or "Basic" not in card.get("t", "").split()
                or "Land" not in card.get("t", "").split() or "p" in card or action.choices
                or tag.get("kind") != "pure_tap" or not tag.get("fixed_output")
                or tag.get("spends_mana") is not False or tag.get("has_side_effect") is not False
                or not tag.get("reversible_if_unspent")
                or (action.action.get("cost_summary") or {}) != {"tap": 1}):
            continue
        return action
    return None
