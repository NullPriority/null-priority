from __future__ import annotations

"""Closed capability shapes for fixed cumulative-upkeep triggers."""

from typing import Any, Iterable, Mapping, Sequence

from .rdup_5_common import (
    fixed_mana_upkeep_node_capabilities,
    match_single_upkeep_effect,
)

_CONTROLLER_UPKEEP_CONDITION: dict[str, Any] = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "upkeep"},
    ]
}


def fixed_mana_cumulative_upkeep_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership only for one fixed-mana cumulative-upkeep trigger."""

    return fixed_mana_upkeep_node_capabilities(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic="cumulative upkeep", op="cumulative_upkeep", cost_key="cost_per_counter",
        expected_condition=_CONTROLLER_UPKEEP_CONDITION,
        capability="counter.producer.cumulative_upkeep_fixed_mana", require_nonzero=True,
    )


def fixed_life_cumulative_upkeep_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership only for one fixed-life cumulative-upkeep trigger."""

    effect = match_single_upkeep_effect(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic="cumulative upkeep", expected_condition=_CONTROLLER_UPKEEP_CONDITION,
    )
    if (
        effect is None
        or set(effect) != {"op", "player", "source", "life_per_counter"}
        or effect.get("op") != "cumulative_upkeep_life"
        or effect.get("player") != "$controller"
        or effect.get("source") != "$source"
        or type(effect.get("life_per_counter")) is not int
        or effect["life_per_counter"] <= 0
    ):
        return ()
    return ("counter.producer.cumulative_upkeep_fixed_life",)


__all__ = [
    "fixed_life_cumulative_upkeep_node_capabilities",
    "fixed_mana_cumulative_upkeep_node_capabilities",
]


def cumulative_upkeep_covered_mechanics(supplied):
    """Keep fixed upkeep producers behind their existing counter/keyword coverage."""
    producers={
        'counter.producer.cumulative_upkeep_fixed_life',
        'counter.producer.cumulative_upkeep_fixed_mana',
        'counter.producer.cumulative_upkeep_fixed_objects',
        'counter.producer.cumulative_upkeep_counter_costs',
        'counter.producer.cumulative_upkeep_alternative_mana',
        'counter.producer.cumulative_upkeep_effect_costs',
        'counter.producer.cumulative_upkeep_graveyard_library',
    }
    return {'cr-122-counters','cumulative upkeep'} if producers.intersection(supplied) else set()
