from __future__ import annotations

"""Turn-scoped tracking for spells cast with {X} in their mana cost."""

from collections.abc import Mapping
from typing import Any


FIRST_X_COST_STATIC_CAPABILITY = "casting.cost.modifier.first_x_spell"
FIRST_X_COST_TRIGGER_CAPABILITY = "trigger.event.first_x_cost_spell_cast"

X_COST_CAST_TURN_FIELD = "x_cost_spell_cast_turn_sequence"
X_COST_CAST_COUNT_FIELD = "x_cost_spell_cast_count"
X_COST_SPELL_NUMBER_CONTEXT = "caster_x_cost_spell_number"


def mana_cost_contains_x(mana_cost: object) -> bool:
    """Return True when the printed/effective mana cost contains {X}."""
    return isinstance(mana_cost, str) and "{X}" in mana_cost.upper()


def x_cost_spells_cast_this_turn(state: Any, seat: str) -> int:
    """Return how many spells with {X} in their mana cost `seat` has cast this turn."""
    player = state.players.get(seat)
    if player is None:
        return 0
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    if stats.get(X_COST_CAST_TURN_FIELD) != state.turn_sequence:
        return 0
    count = stats.get(X_COST_CAST_COUNT_FIELD, 0)
    return int(count) if isinstance(count, int) and count > 0 else 0


def record_x_cost_spell_cast(state: Any, seat: str, mana_cost: object) -> int | None:
    """Record a committed cast with {X} in its mana cost and return its 1-based ordinal."""
    if not mana_cost_contains_x(mana_cost):
        return None
    player = state.players[seat]
    prior = x_cost_spells_cast_this_turn(state, seat)
    ordinal = prior + 1
    player.stats[X_COST_CAST_TURN_FIELD] = state.turn_sequence
    player.stats[X_COST_CAST_COUNT_FIELD] = ordinal
    return ordinal


def first_x_cost_trigger_dependencies(value: object) -> tuple[str, ...]:
    """Return the capability dependency if an event condition references the {X}-spell ordinal."""
    found = False

    def visit(node: object) -> None:
        nonlocal found
        if found:
            return
        if isinstance(node, Mapping):
            if node.get("field") == X_COST_SPELL_NUMBER_CONTEXT:
                if node.get("op") != "eq" or type(node.get("value")) is not int or node["value"] <= 0:
                    raise ValueError("First {X}-spell ordinal condition requires a positive integer equality")
                found = True
                return
            for child in node.values():
                visit(child)
        elif isinstance(node, (list, tuple)):
            for child in node:
                visit(child)

    visit(value)
    return (FIRST_X_COST_TRIGGER_CAPABILITY,) if found else ()


__all__ = [
    "FIRST_X_COST_STATIC_CAPABILITY",
    "FIRST_X_COST_TRIGGER_CAPABILITY",
    "X_COST_CAST_COUNT_FIELD",
    "X_COST_CAST_TURN_FIELD",
    "X_COST_SPELL_NUMBER_CONTEXT",
    "first_x_cost_trigger_dependencies",
    "mana_cost_contains_x",
    "record_x_cost_spell_cast",
    "x_cost_spells_cast_this_turn",
]
