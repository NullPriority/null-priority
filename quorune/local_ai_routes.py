"""A short resource and event forecast from the current seat's projected position.

Only visible partners qualify. This module changes preferences among already
legal moves. The next actual grant, including the costs, takes precedence.
"""
from __future__ import annotations

from .local_ai_budget import resources
from .local_ai_combinations import _price
from .local_ai_forecast import visible_ops
from .local_ai_gameplan import CONNECTIONS, signals, tags
from .local_ai_observation import number


def _could_empty(board, card):
    roles = signals(card)
    return bool("name_exile" in roles and (board.profile.get("spell_singletons") or
                board.profile.get("separate_commanders") and board.me.get("cmd")) or
                "repeated_exile" in roles and board.profile.get("all_singletons"))


def library_pair(board, cards):
    """Prefer a currently affordable pair, then one reachable with a known land drop."""
    if not board.profile.get("plans", {}).get("empty_library"):
        return ()
    payoffs = [c for c in cards if "empty_win" in signals(c)]
    if not payoffs:
        return ()
    partners = [c for c in cards if "Instant" in c.get("t", "") and _could_empty(board, c)]
    best, grade = (), 0
    for payoff in payoffs[:4]:
        for partner in partners[:4]:
            if payoff["id"] == partner["id"]:
                continue
            price = _price(payoff) + _price(partner)
            ready = resources(board)
            score = 3 if ready.pay(price) is not None else 2 if ready.can_untap_into(price) else 1
            if score > grade:
                best, grade = (payoff["id"], partner["id"]), score
    return best


def repeat_draw(board, field, card):
    """Budget an unknown next reveal against the registered curve and public crackback."""
    if ("life_draw" not in signals(card) or field.get("name") != "choice" or field.get("control") != "select"
            or {o["value"] for o in field.get("options", ()) if o.get("available", True)} != {"repeat", "stop"}):
        return None
    highest = number(board.profile.get("maximum_cost"), 9)
    threat = max((d for s, d in board.future_damage.items() if s != board.seat), default=0)
    safe = board.me["life"] > max(3, highest) + min(8, threat)
    if not safe or board.me.get("lib_n", 0) <= 2 or len(board.hand) >= 16 or library_pair(board, board.hand):
        return "stop"
    return "repeat"


def send_to_grave(board, card, rest):
    """Reward an accessible graveyard cast or a body with a real return spell in hand."""
    if card.get("zone") not in ("hand", None) or "Land" in card.get("t", ""):
        return 0.
    plans = board.profile.get("plans", {})
    if not plans:
        return 0.
    data = tags(card)
    if "replay" in data and "yard_engine" not in data and resources(board).can_untap_into(_price(card)):
        return 3.
    if "large_body" not in data or not plans.get("reanimation"):
        return 0.
    if any(visible_ops(other).keys() & {"reanimate", "reanimate_targets"}
           and resources(board).can_untap_into(_price(other)) for other in rest if other["id"] != card["id"]):
        return 7.
    return 0.


def _opportunity(board, held, available):
    """Count distinct, present partners without using a card as its own enabler."""
    strongest, second = 0., 0.
    for key in ("empty_library", "wide_board", "token_engine", "reanimation", "repeatable_death", "landfall",
                "instant_sorcery", "blink", "counters", "sacrifice", "lifegain", "equipment", "draw_payoffs"):
        supply, _, payoff, _ = CONNECTIONS[key]
        confidence = board.profile.get("plans", {}).get(key, 0)
        if confidence <= 0:
            continue
        if any(supply in a and payoff in b and i != j and cost + other <= available
               for i, (a, cost) in enumerate(held) for j, (b, other) in enumerate(held)):
            score = confidence * (5 if key == "empty_library" else 2)
            if score > strongest:
                strongest, second = score, strongest
            elif score > second:
                second = score
    return strongest + .5 * second


def hand_opportunity(board, cards, commanders, lands):
    """Lightweight preference during mulligans, after mana and colors have been evaluated."""
    if not board.profile.get("plans") or lands < 2 or lands > 5:
        return 0.
    if not hasattr(board, "_opening_roles"):
        board._opening_roles = {}
    held = []
    for c in (*cards, *commanders):
        if "Land" in c.get("t", ""):
            continue
        if c["id"] not in board._opening_roles:
            board._opening_roles[c["id"]] = tags(c), number(c.get("mv"))
        held.append(board._opening_roles[c["id"]])
    return _opportunity(board, held[:10], lands + 2)
