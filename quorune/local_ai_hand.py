"""Compare the next few usable plays lost to paying a discard cost."""
from __future__ import annotations

from collections import Counter

from .local_ai_combinations import burn_line
from .local_ai_forecast import visible_ops
from .local_ai_observation import number, value
from .local_ai_scoring import COUNTERS, REMOVAL
from .local_ai_strategy import goals
from .local_ai_routes import library_pair, send_to_grave
from .util import parse_mana_symbols


def _price(card):
    return Counter(s for s in parse_mana_symbols(card.get("m")) if s in tuple("WUBRGC"))


def _retention(board, card, rest, protected):
    if card["id"] in protected:
        return 100.
    land = "Land" in card.get("t", "")
    other_lands = [c for c in rest if "Land" in c.get("t", "")]
    colors = board.sources + Counter(c for ally in other_lands for c in ally.get("produced_mana", ()))
    mana = board.lands + len(other_lands)
    plan = goals(board)
    if land:
        needed = Counter()
        for spell in rest:
            if "Land" not in spell.get("t", ""):
                needed.update(_price(spell) - colors)
        unique = any(needed[c] > 0 for c in card.get("produced_mana", ()))
        return 11 * unique + (12 if mana < 3 else 6 if mana < plan.target_mana else 1)
    cost = number(card.get("mv"))
    shortage = sum((_price(card) - colors).values())
    ops = visible_ops(card)
    interaction = bool((REMOVAL | COUNTERS) & ops.keys())
    worth = 1. + min(7., value(card) * .52) + .55 * plan.affinity(card)
    if cost <= max(1, mana + 1):
        worth += 3 + 5 * interaction + 3 * ("draw" in ops)
    if plan.in_danger and interaction:
        worth += 4
    return worth - max(0, cost - mana - 1) * 2 - 2 * shortage - send_to_grave(board, card, rest)


def select_discard(board, candidate, budget):
    """Refine only a fixed, independent, unconditional selection from the current hand."""
    if board.kind == "priority" and candidate.kind == "cast":
        name = "discard_cards"
    elif board.kind in ("cleanup.discard", "choice.apnap"):
        name = "cards"
    else:
        return
    selected = candidate.choices.get(name)
    if not isinstance(selected, list) or not selected:
        return
    form = candidate.action.get("form") or {}
    fields = form.get("fields", ())
    spent = candidate.action.get("card")
    variants = form.get("variants")
    if name == "discard_cards":
        if fields or not variants or variants.get("field") != "cost_option":
            return
        option = candidate.choices.get("cost_option")
        quote = next((o for o in candidate.action.get("cost_options", ()) if o["id"] == option), {})
        spec = quote.get("choice_schema") or {}
        if (set(spec) != {name} or spec[name].get("payment") != "discard" or
                spec[name].get("zone") != "hand" or set(candidate.choices) - {name, "cost_option"}):
            return
        fields = next((v.get("fields", ()) for v in variants.get("options", ()) if v["value"] == option), ())
    elif variants:
        return
    if len(fields) != 1:
        return
    field = fields[0]
    if (field.get("name") != name or field.get("control") != "refs" or
            field.get("minimum") != len(selected) or field.get("maximum") != len(selected) or
            set(field) - {"name", "label", "required", "control", "options", "minimum", "maximum", "distinct"}):
        return
    hand = {c["id"]: c for c in board.hand if c["id"] != spent}
    offered = [o["value"] for o in field.get("options", ()) if o.get("available", True)]
    if (len(hand) > 20 or not set(offered) <= set(hand) or not set(selected) <= set(offered)
            or len(set(offered)) != len(offered) or len(offered) <= len(selected)):
        return
    protected = set(burn_line(board) or ()) | set(library_pair(board, list(hand.values())))
    result = []
    for _ in selected:
        prices = []
        for ref in offered:
            if not budget.expand():
                return
            rest = [c for r, c in hand.items() if r != ref]
            prices.append((_retention(board, hand[ref], rest, protected), ref))
        lose = min(prices, key=lambda row: row[0])[1]
        result.append(lose)
        del hand[lose]
        offered.remove(lose)
    candidate.choices[name] = result
