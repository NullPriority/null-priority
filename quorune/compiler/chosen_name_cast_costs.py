from __future__ import annotations

"""Closed Oracle grammar for static chosen-name spell cost increases."""

from . import regex_working_set as re

from ..cast_cost_modifiers import CastCostAffectedController
from ..semantic_runtime.chosen_name_cast_costs import (
    CHOSEN_NAME_CAST_COST_CAPABILITY,
    CHOSEN_NAME_CAST_COST_TEMPLATE,
    chosen_name_cost_descriptor,
)


_CLAUSE = re.compile(
    r"^Spells(?P<relation> you cast| your opponents cast)? with the chosen name "
    r"cost \{(?P<amount>[1-9][0-9]*)\} more to cast\.?$",
    re.IGNORECASE,
)


def chosen_name_spell_cost_handler(text: str):
    match = _CLAUSE.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    relation = (match["relation"] or "").strip().casefold()
    if relation == "you cast":
        scope = CastCostAffectedController.SOURCE_CONTROLLER
    elif relation == "your opponents cast":
        scope = CastCostAffectedController.SOURCE_OPPONENTS
    else:
        scope = CastCostAffectedController.ALL_PLAYERS
    try:
        descriptor = chosen_name_cost_descriptor(amount=int(match["amount"]), player_scope=scope)
    except ValueError:
        return None
    return CHOSEN_NAME_CAST_COST_TEMPLATE, descriptor, CHOSEN_NAME_CAST_COST_CAPABILITY
