"""Projected self-discounts unlocked by another spell before this main phase ends."""
from __future__ import annotations

from collections import Counter

from .compiled_cast_costs import reduction_matches_cast_face
from .self_cast_reductions import CastReductionMetricKind, CastReductionTurnFact
from .semantic_runtime.cast_costs import SelfSpellCostReductionHandler
from .util import mana_cost_to_vector


def after_instant_or_sorcery(program) -> dict[str, int] | None:
    """Export one closed, front-face turn condition as mana quantities only."""
    if (program.active_zone != "all" or program.event != "cast.cost.modify"
            or not reduction_matches_cast_face(program)
            or len(program.handlers) != 1):
        return None
    try:
        reduction = SelfSpellCostReductionHandler().validate(program.handlers[0])
    except (ValueError, TypeError, KeyError):
        return None
    if len(reduction.terms) != 1:
        return None
    term, = reduction.terms
    if (term.metric.kind is CastReductionMetricKind.TURN_FACT
            and term.metric.turn_fact is CastReductionTurnFact.CONTROLLER_CAST_INSTANT_OR_SORCERY):
        return dict(term.reduction)
    return None


def _ordinary(play, card, price):
    """A discount may already be reflected in the issued quote. Never apply it twice."""
    action = play.candidate.action
    if (play.candidate.kind != "cast" or card.get("zone") != "hand" or action.get("from") != "hand"
            or not card.get("m") or card.get("fd") or "//" in card.get("t", "")
            or action.get("cost") != card["m"]
            or play.candidate.choices != {"cost_option": "normal"}):
        return False
    quote = next((o for o in action.get("cost_options", ()) if o["id"] == "normal"), None)
    if not quote or quote.get("kind") != "mana" or set(quote) != {"id", "kind", "requirements"}:
        return False
    if (not isinstance(quote["requirements"], dict)
            or any(type(n) is not int or n < 0 for n in quote["requirements"].values())):
        return False
    try:
        fixed, complex_symbols = mana_cost_to_vector(card["m"], printed=True)
    except (ValueError, TypeError):
        return False
    return not complex_symbols and price == Counter(fixed) == Counter(quote["requirements"])


def discounted_pairs(board, offers, prices, funds, budget):
    """Supplement the fixed-cost frontier without globally lowering any offer's price."""
    if not 2 <= len(offers) <= 12:
        return
    for later in offers:
        card = board.cards.get(later.candidate.action.get("card"), {})
        cuts = [note["after_instant_sorcery"] for note in card.get("forecast", {}).values()
                if "after_instant_sorcery" in note]
        if len(cuts) != 1 or not isinstance(cuts[0], dict) or not cuts[0]:
            continue
        price = prices[id(later)]
        if (not _ordinary(later, card, price)
                or any(type(n) is not int or n <= 0 or n > price[color] for color, n in cuts[0].items())):
            continue
        # A separate public cost rule can hide an already active reduction
        # behind an offsetting tax. Stay with the engine's actual quote.
        if any(note.get("trigger") == "cast.cost.modify" or "noncreature_cost" in note
               for group in board.boards.values() for permanent in group
               for note in permanent.get("forecast", {}).values()):
            return
        remaining = price - Counter(cuts[0])
        for first in offers:
            if first is later:
                continue
            lead = board.cards.get(first.candidate.action.get("card"), {})
            if not {"Instant", "Sorcery"}.intersection(lead.get("t", "").partition("—")[0].split()):
                continue
            if not budget.expand():
                return
            upfront = prices[id(first)]
            if _ordinary(first, lead, upfront) and funds.pay(upfront + price) is None:
                yield (first, later), True, upfront + remaining
