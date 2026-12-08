from __future__ import annotations

"""Closed cost and independently owned result binding for payment v2."""

from typing import Any, Iterable, Mapping, Sequence

from _quorune_rules_native import FixedPaymentShapes


SOURCE_COUNTER_UPKEEP_DRAW_COVERAGE = "source-counter-upkeep-draw"
_MANDATORY_COUNTER_DAMAGE_SCHEMA = {
    "zones": ["player", "battlefield"], "categories": ["player", "permanent"],
    "predicate": "damageable", "count": 1,
}


def fixed_payment_result_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                      target_schema: Mapping[str, Any] | None,
                                      mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    return FixedPaymentShapes.result(effects, target_schema, mechanic_ids)


def fixed_effect_payment_node_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                          target_schema: Mapping[str, Any] | None,
                                          mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    return FixedPaymentShapes.node(effects, target_schema, mechanic_ids)


def fixed_payment_event_player_runtime_dependencies(program):
    return FixedPaymentShapes.runtime(program)


def source_counter_upkeep_draw_condition():
    return FixedPaymentShapes.source_counter_upkeep()
