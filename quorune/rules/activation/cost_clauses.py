"""Pure clause splitting and source-cost tables for activated ability costs."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable


_COMPOUND_SELF_SACRIFICE = re.compile(
    r"(?P<self>Sacrifice this (?:artifact|creature|enchantment|land|permanent))\s+and\s+"
    r"(?P<rest>(?:two|three|four|five|six|seven|eight|nine|ten|thirteen|[2-9]|1[0-9]|20)\s+"
    r"(?:Blood|Clue|Food|Treasure)\s+tokens)",
    re.I,
)


def activation_source_costs(exile_payment_origins: Iterable[str]) -> dict[str, set[str]]:
    """Return canonical self-referential discard, sacrifice, and exile cost phrases."""
    return {
        "discard": {"discard this card"},
        "sacrifice": {
            "sacrifice this permanent", "sacrifice this artifact",
            "sacrifice this battle", "sacrifice this creature",
            "sacrifice this enchantment", "sacrifice this equipment",
            "sacrifice this aura", "sacrifice this land",
            "sacrifice this planeswalker", "sacrifice this token",
            "sacrifice this card",
        },
        "exile": {
            *exile_payment_origins, "exile this card",
            "exile this permanent", "exile this artifact",
            "exile this battle", "exile this creature",
            "exile this enchantment", "exile this land",
            "exile this planeswalker", "exile this token",
        },
    }


def split_activation_cost_clauses(
    actual_cost: str,
    card_name: str,
    *,
    split_clauses: Callable[[str], list[str]],
    source_counter_removal_cost: Callable[..., object],
) -> list[str]:
    """Recognize joined and fractional-life activation cost clauses."""
    joined = re.fullmatch(r"(?P<removal>Remove .+?) and sacrifice it", actual_cost.strip(), re.I)
    if joined is not None and source_counter_removal_cost(joined["removal"], card_name=card_name) is not None:
        return [joined["removal"], "Sacrifice this permanent"]
    clauses: list[str] = []
    for clause in split_clauses(actual_cost):
        compound = _COMPOUND_SELF_SACRIFICE.fullmatch(clause.strip())
        if compound is not None:
            clauses.append(compound.group("self"))
            clauses.append(f"Sacrifice {compound.group('rest')}")
            continue
        clauses.append(clause)
    from .fractional_life_cost import merge_fractional_life_clauses

    return merge_fractional_life_clauses(clauses)
