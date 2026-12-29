"""Identify a visible threat before spending a permanent's delayed removal effect.

Casting such a permanent selects no target. Only a later, independently
projected target request can tell us which objects are still available.
"""
from __future__ import annotations

from collections.abc import Mapping

from .local_ai_forecast import visible_ops
from .local_ai_observation import keywords, number, power, value

_KINDS = {"artifact", "creature", "enchantment", "planeswalker", "battle", "permanent", "land"}
_DOMAIN = {"categories", "count", "source_exclusion", "zones", "controller_relation", "types_none"}


def entry_answer(program):
    """Restrict the forecast to simple single-permanent entry requests."""
    schema = program.target_schema
    if (program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or not isinstance(schema, Mapping) or set(schema) - _DOMAIN
            or schema.get("count") != 1 or tuple(schema.get("zones", ())) != ("battlefield",)
            or schema.get("controller_relation") not in (None, "opponent")):
        return None
    categories = tuple(schema.get("categories", ()))
    excluded = tuple(schema.get("types_none", ()))
    if not categories or not _KINDS.issuperset((*categories, *excluded)):
        return None
    for effect in program.effects:
        op = effect.get("op")
        if op == "linked_exile_return":
            spec = effect.get("spec") or {}
            if (effect.get("phase") != "exile" or effect.get("cards") != "$targets"
                    or spec.get("timing") not in ("source_departure", "linked_ability")):
                continue
            op = "exile_permanent"
        elif (op not in ("exile_permanent", "bounce", "destroy")
              or effect.get("card", effect.get("target")) not in ("$target.0", "$target")):
            continue
        return op, categories, excluded
    return None


def _entry(card):
    matches = [data["entry_answer"] for data in card.get("forecast", {}).values() if data.get("entry_answer")]
    return matches[0] if len(matches) == 1 else None


def _priority(board, card):
    """Score the threat to the currently acting seat, including the separate commander clock."""
    seat = board.controller.get(card.get("id"))
    if seat == board.seat or seat not in board.players:
        return -100.
    size = power(card)
    recurring = bool(visible_ops(card).get("_engine"))
    priority = min(16., .75 * value(card) + size) + 9 * recurring
    if card.get("cmd"):
        priority += 5
        identities = {card.get("cmd_id"), card.get("cid")} - {None}
        damage = sum(number(r.get("amount")) for r in board.me.get("cmd_dmg", ()) if r.get("cid") in identities)
        # Commander damage applies even when our life total looks healthy.
        # A possible follow-up hit earns urgency, never a guaranteed win.
        if damage > 0 and size > 0:
            if size + damage >= 21:
                return priority + 100.
            if size * 2 + damage >= 21:
                bypass = any("unblockable" in visible_ops(c) for c in board.boards[seat])
                priority += 41 if bypass else 22
    return priority


def bounce_value(board, target):
    """Returning a token removes it. Returning a cheap entry payoff can give away its effect again."""
    if target.get("zone") != "bf" or board.controller.get(target["id"]) == board.seat:
        return 0.
    if target.get("tok"):
        return min(16., 4. * power(target)) + 2. * bool(keywords(target) & {"flying", "trample"})
    cost = number(target.get("mv"), 4)
    bonus = min(5., max(0., cost - 3))
    if power(target) == 0 and "defender" in keywords(target):
        attackers = [c for c in board.boards[board.seat] if power(c) and "defender" not in keywords(c)]
        if ("reach" not in keywords(target) and "flying" not in keywords(target)
                and all("flying" in keywords(c) for c in attackers)):
            bonus -= 5.
    for key, note in target.get("forecast", {}).items():
        if note.get("trigger") != "permanent.enter.self":
            continue
        effects = target.get("effects", {}).get(key, {})
        if effects.keys() & {"draw", "create_token", "search_basic_land", "destroy", "exile_permanent"}:
            return bonus - max(4., 19. - 2 * cost)
    return bonus


def target_impact(board, ref):
    card = board.cards.get(ref, {})
    if card.get("zone") == "bf" and card.get("cmd") and board.controller.get(ref) != board.seat:
        return max(0., _priority(board, card) - 18.)
    return 0.


def entry_window(board, card):
    """Prefer live opposing engines. A blink, sacrifice, or leave trigger gets no such credit."""
    spec = _entry(card)
    if not spec or board.stack:
        return None
    if any(h.get("silences_entry") or "Creature" in card.get("t", "") and h.get("silences_creature_events")
           for group in board.boards.values() for permanent in group for h in permanent.get("forecast", {}).values()):
        return None
    op, categories, excluded = spec
    best = 0.
    for seat, group in board.boards.items():
        if seat == board.seat:
            continue
        for target in group:
            types = set(target.get("t", "").lower().split())
            if not types or types.intersection(excluded) or (
                    "permanent" not in categories and not types.intersection(categories)):
                continue
            keys = keywords(target)
            if keys & {"shroud", "hexproof"} or op == "destroy" and "indestructible" in keys:
                continue
            best = max(best, _priority(board, target))
    if best >= 45:
        return min(155., 80 + best), "Answer a commander before the next attack"
    if best >= 17:
        return 22. + best, "Use an entry ability to answer an opposing threat"
    if best == 0 and "Creature" not in card.get("t", ""):
        return -3., "Keep the entry ability until there is a useful target"
    return None


def target_effect(board):
    """Use a typed trigger only from the current stack object, never a remembered target."""
    ref = board.context.get("stack")
    if not isinstance(ref, str) or board.controller.get(ref) != board.seat:
        return None
    card = board.cards.get(ref, {})
    if card.get("kind") != "triggered_ability":
        return None
    spec = _entry(card)
    if spec:
        return spec[0]
    return None
