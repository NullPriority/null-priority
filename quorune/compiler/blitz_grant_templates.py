from __future__ import annotations

"""Closed printings of own-mana-cost Blitz and command-zone-cast reduction."""

from . import regex_working_set as re
from ..semantic_runtime.battlefield_blitz import BattlefieldBlitzHandler, BattlefieldBlitzKind


_GRANT = re.compile(
    r"Each creature spell you cast with mana value ([1-9][0-9]*) or greater has blitz\. "
    r"The blitz cost is equal to its mana cost\.?",
    re.IGNORECASE,
)
_REDUCTION = re.compile(
    r"Blitz costs you pay cost \{([1-9][0-9]*)\} less for each time you've cast "
    r"your commander from the command zone this game\.?",
    re.IGNORECASE,
)


def battlefield_blitz_handler(text):
    """Recognize either full source line after ordinary reminder lexing."""
    for pattern, kind in (
        (_GRANT, BattlefieldBlitzKind.PRINTED_COST_GRANT),
        (_REDUCTION, BattlefieldBlitzKind.COMMANDER_HISTORY_REDUCTION),
    ):
        match = pattern.fullmatch(text)
        if match is not None:
            handler = BattlefieldBlitzHandler(kind)
            return "battlefield-blitz-" + kind.value.replace("_", "-") + "-v1", (
                handler.descriptor(int(match[1]))
            ), handler.capability_dependencies
    return None
