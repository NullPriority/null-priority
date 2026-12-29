"""Use mechanical links for tutor, response and alternative winning windows."""
from __future__ import annotations

from .local_ai_budget import resources
from .local_ai_combinations import _price
from .local_ai_disruption import entry_window
from .local_ai_forecast import visible_ops
from .local_ai_gameplan import signals as _roles, tags
from .local_ai_observation import number
from .local_ai_planning import _payment
from .local_ai_routes import repeat_draw


def _win_trigger(board):
    """The spell's caster alone cannot establish that an entry trigger actually exists."""
    return any(item.get("kind") == "triggered_ability" and item.get("ctl") == board.seat
               and "empty_win" in _roles(board.cards.get(item["id"], {}))
               for item in board.stack)


def _outside_name(board, spell):
    # A commander still in the command zone is a printed, publicly known
    # choice. For a single-copy spell already on the stack the same logic
    # applies. No query about membership in the actual library is needed.
    if board.profile.get("separate_commanders"):
        for row in board.me.get("cmd", ()):
            card = board.cards.get(row.get("id"), {})
            if card.get("n") and not card.get("fd") and card.get("cmd"):
                return card["n"].split(" // ")[0]
    if (board.profile.get("spell_singletons") and spell.get("owner", board.seat) == board.seat
            and spell.get("n") and not spell.get("fd") and "Land" not in spell.get("t", "")):
        return spell["n"].split(" // ")[0]
    return None


def _can_exile(board, card):
    roles = _roles(card)
    return (("name_exile" in roles and bool(_outside_name(board, card))) or
            ("repeated_exile" in roles and board.profile.get("all_singletons", False)))


def finish_choice(board, candidate):
    """Use only the currently issued scalar or optional reference field."""
    if board.kind != "semantic.choice" or not board.stack:
        return
    ref = board.context.get("stack")
    card = board.cards.get(ref, {})
    if not card or board.controller.get(ref) != board.seat:
        return
    fields = (candidate.action.get("form") or {}).get("fields", ())
    if len(fields) != 1:
        return
    field = fields[0]
    if "choice" in candidate.choices and (answer := repeat_draw(board, field, card)) is not None:
        candidate.choices["choice"] = answer
        return
    if not _win_trigger(board):
        return
    roles = _roles(card)
    if ("name_exile" in roles and field.get("name") == "card_name" and field.get("control") == "text"
            and "card_name" in candidate.choices):
        name = _outside_name(board, card)
        if name:
            candidate.choices["card_name"] = name
    elif ("repeated_exile" in roles and field.get("name") == "objects" and field.get("control") == "refs"
          and field.get("minimum") == 0 and board.profile.get("all_singletons") and "objects" in candidate.choices):
        candidate.choices["objects"] = []


def tutor_priority(board, card, destination):
    if destination not in ("hand", "library_top", "battlefield"):
        return 0.
    signals = _roles(card)
    if not signals.intersection(("empty_win", "name_exile", "repeated_exile")):
        return 0.
    if "empty_win" in signals and any(_can_exile(board, c) for c in board.hand):
        return 43.
    if destination != "battlefield" and _can_exile(board, card) and any("empty_win" in _roles(c) for c in board.hand):
        return 43.
    return 0.


def _library_line(board, candidate, card, signals):
    if "name_exile" in signals or "repeated_exile" in signals:
        if not _can_exile(board, card) or not _win_trigger(board):
            return -12., "Wait for an actual library payoff before exiling unknown cards"
        if not board.stack or board.stack[0].get("kind") != "triggered_ability" or not _win_trigger_top(board):
            return -4., "Resolve responses above the winning trigger first"
        return 342., "Reduce the library while our winning trigger is on the stack"
    if "empty_win" not in signals or board.stack:
        return None
    if any(n.get("silences_entry") or n.get("silences_creature_events") for group in board.boards.values()
           for c in group for n in c.get("forecast", {}).values()):
        return -5., "An entry prohibition prevents the library payoff"
    if board.me.get("lib_n", 1) == 0:
        return 345., "Resolve the library payoff with no cards left to draw"
    for effect in board.hand:
        if effect.get("id") == card.get("id") or "Instant" not in effect.get("t", "") or not _can_exile(board, effect):
            continue
        first = _payment(candidate, board)
        follow = _price(effect)
        if resources(board).pay(first + follow) is not None:
            board.reserve_prices[candidate.action["id"]] = first, follow
            return 304., "Establish the library payoff before using the instant"
    if board.profile.get("plans", {}).get("empty_library") and board.me.get("lib_n", 0) > 8:
        return -3., "Keep the library payoff until its partner is affordable"
    return None


def _win_trigger_top(board):
    row = board.stack[0]
    return row.get("ctl") == board.seat and "empty_win" in _roles(board.cards.get(row["id"], {}))


def objective(board, candidate, card, refs, ops):
    if candidate.kind != "cast":
        return None
    signals = _roles(card)
    if signals & {"empty_win", "name_exile", "repeated_exile"}:
        return _library_line(board, candidate, card, signals)
    if choice := entry_window(board, card):
        return choice
    if "blink" in signals and "linked_exile_return" in ops and len(refs) == 1 and board.controller.get(refs[0]) == board.seat:
        ally = board.cards.get(refs[0], {})
        if ally.get("tok"):
            return -8., "Avoid exiling a token that cannot return"
        if any(r.get("ctl") != board.seat and refs[0] in r.get("targets", ())
               and visible_ops(board.cards.get(r["id"], {})).keys() & {"destroy", "exile", "damage", "exile_permanent"}
               for r in board.stack):
            return 56., "Move a threatened permanent out of reach"
        if "enters" in tags(ally) and not board.stack:
            return 19., "Reuse an entry effect with a returning permanent"
    if "life_draw" in signals and board.me["life"] <= max(3, number(board.profile.get("maximum_cost"), 6)):
        return -3., "Avoid a costly draw with little life left"
    if not board.stack and "storm" in signals and len(board.hand) > 1:
        if any(c["id"] in board.castable and number(c.get("mv")) <= 1 and "Land" not in c.get("t", "")
               and tags(c) & {"draw", "early_body", "fast_mana", "find", "tokens"} and "storm" not in _roles(c)
               and c["id"] != card["id"] and resources(board).pay(_price(c) + _payment(candidate, board)) is not None
               for c in board.hand):
            return -1., "Develop the spell count before copying a spell"
    return None
